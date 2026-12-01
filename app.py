"""JejakKeputusan: local meeting-decision tracker backed by Ollama and SQLite."""
from __future__ import annotations

import json
import io
from email import policy
from email.parser import BytesParser
import os
import re
import sqlite3
import urllib.error
import urllib.request
import uuid
import zipfile
from datetime import datetime
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree

from otomasi import data as otomasi_data  # [OTOMASI] tabel dan data anggota tim
from otomasi import pengumuman as otomasi_pengumuman  # [OTOMASI] draf pengumuman (LLM)
from otomasi import surel as otomasi_surel  # [OTOMASI] kirim email Gmail
from otomasi import kalender as otomasi_kalender  # [OTOMASI] Google Calendar + .ics (library Google opsional)
from urllib.parse import parse_qs  # [OTOMASI] membaca ?decision_id=... untuk unduhan .ics
import threading  # [OTOMASI] kunci bersama unggahan manual + pemantau folder
from otomasi import pemantau as otomasi_pemantau  # [OTOMASI] pemantau folder catatan_masuk

ROOT = Path(__file__).parent
DB_PATH = Path(os.environ.get("JEJAK_DB", ROOT / "data" / "jejakkeputusan.db"))
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def connect():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS meetings (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, meeting_date TEXT, source TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'Selesai', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS decisions (
          id TEXT PRIMARY KEY, meeting_id TEXT NOT NULL REFERENCES meetings(id), topic TEXT NOT NULL,
          text TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Aktif', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS alerts (
          id TEXT PRIMARY KEY, new_decision_id TEXT NOT NULL REFERENCES decisions(id),
          old_decision_id TEXT NOT NULL REFERENCES decisions(id), label TEXT NOT NULL,
          reason TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Terbuka', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS confirmations (
          id TEXT PRIMARY KEY, new_decision_id TEXT NOT NULL REFERENCES decisions(id),
          old_decision_id TEXT NOT NULL REFERENCES decisions(id), status TEXT NOT NULL DEFAULT 'Menunggu konfirmasi'
        );
        CREATE TABLE IF NOT EXISTS affirmations (
          id TEXT PRIMARY KEY, decision_id TEXT NOT NULL REFERENCES decisions(id), meeting_id TEXT NOT NULL REFERENCES meetings(id),
          text TEXT NOT NULL
        );
        """)
        otomasi_data.buat_tabel(db)  # [OTOMASI] tabel baru, aman untuk database lama
        if db.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 0:
            _seed(db)


def _seed(db):
    meetings = [
      ("demo-1", "Rapat Panitia #1", "2026-11-03", "Rapat 1 · 3 Nov"),
      ("demo-2", "Rapat Panitia #2", "2026-11-10", "Rapat 2 · 10 Nov"),
      ("demo-3", "Rapat Panitia #3", "2026-11-24", "Rapat 3 · 24 Nov"),
    ]
    for m in meetings:
        db.execute("INSERT INTO meetings(id,title,meeting_date,source) VALUES(?,?,?,?)", m)
    decisions = [
      ("d1a", "demo-1", "Waktu acara", "Acara diadakan pada 13 Desember."),
      ("d1b", "demo-1", "Konsumsi", "Konsumsi menggunakan Katering A."),
      ("d2a", "demo-2", "Publikasi", "Publikasi mulai 1 Desember."),
      ("d2b", "demo-2", "Dekorasi", "Anggaran dekorasi sebesar Rp5 juta."),
    ]
    for d in decisions:
        db.execute("INSERT INTO decisions(id,meeting_id,topic,text) VALUES(?,?,?,?)", d)
    # Seed the third meeting through the same agent pipeline as uploaded notes.
    process_decisions(db, "demo-3", [
      {"topic":"Waktu acara", "text":"Acara diadakan pada 20 Desember."},
      {"topic":"Konsumsi", "text":"Konsumsi tetap menggunakan Katering A."},
      {"topic":"Dekorasi", "text":"Anggaran dekorasi menjadi Rp7 juta, menggantikan keputusan Rapat 2."},
    ])


def _ollama(path, payload, timeout=90):
    req = urllib.request.Request(OLLAMA_URL.rstrip("/") + path,
        data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read())


def _chat(prompt, system="Kamu adalah analis keputusan rapat. Jawab ringkas dan faktual."):
    result = _ollama("/api/chat", {"model": OLLAMA_MODEL, "stream": False,
      "format": "json", "messages": [{"role":"system","content":system},{"role":"user","content":prompt}]})
    return json.loads(result["message"]["content"])


def baca_catatan(filename, file_data=None):
    """Read TXT, Markdown or DOCX from bytes, a path, or a binary file object."""
    if file_data is None:
        file_data = filename
        filename = getattr(file_data, "name", file_data if isinstance(file_data, (str, os.PathLike)) else "upload.txt")
    ext = Path(str(filename)).suffix.lower()
    if ext not in {".txt", ".md", ".docx"}:
        raise ValueError("Format tidak didukung. Gunakan .txt, .md, atau .docx.")

    close_stream = False
    if isinstance(file_data, bytes):
        stream = io.BytesIO(file_data)
    elif isinstance(file_data, bytearray):
        stream = io.BytesIO(bytes(file_data))
    elif isinstance(file_data, (str, os.PathLike)):
        stream = open(file_data, "rb")
        close_stream = True
    elif hasattr(file_data, "read"):
        stream = file_data
        if hasattr(stream, "seek"):
            stream.seek(0)
    else:
        raise TypeError("Data unggahan harus berupa bytes, lokasi file, atau objek file.")

    try:
        if ext == ".docx":
            with zipfile.ZipFile(stream) as zf:
                root = ElementTree.fromstring(zf.read("word/document.xml"))
            ns = {"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            text = "\n".join("".join(t.text or "" for t in p.findall(".//w:t", ns)) for p in root.findall(".//w:p", ns))
        else:
            raw = stream.read()
            text = raw.decode("utf-8-sig", errors="replace") if isinstance(raw, bytes) else str(raw)
    finally:
        if close_stream:
            stream.close()
    sections, current = [], {"agenda":"Umum", "text":[]}
    for line in text.splitlines():
        heading = re.match(r"^\s*(?:#{1,6}\s*|(?:agenda|topik)\s*\d*\s*[:.-]\s*)(.+)$", line, re.I)
        if heading:
            if current["text"]: sections.append({"agenda":current["agenda"],"text":"\n".join(current["text"])})
            current = {"agenda":heading.group(1).strip(), "text":[]}
        elif line.strip(): current["text"].append(line.strip())
    if current["text"]: sections.append({"agenda":current["agenda"],"text":"\n".join(current["text"])})
    return sections or [{"agenda":"Umum","text":text}]


def ekstrak_keputusan(sections):
    """Extract explicit decisions with Ollama; use a conservative sentence fallback."""
    full = "\n".join(f"[{s['agenda']}]\n{s['text']}" for s in sections)
    try:
        result = _chat("Ekstrak hanya keputusan konkret yang disepakati. Pertahankan kutipan setepat mungkin. "
          "Kelompokkan dengan topik singkat. Keluarkan JSON {decisions:[{topic,text}]} dari catatan berikut:\n" + full)
        decisions = result.get("decisions", [])
        if decisions: return decisions
    except Exception:
        pass
    cues = re.compile(r"\b(keputusan|diputuskan|disepakati|menetapkan|akan|mulai|diadakan|menggunakan|tetap|anggaran|biaya|tanggal|ganti|menggantikan)\b", re.I)
    out = []
    for s in sections:
        for sentence in re.split(r"(?<=[.!?])\s+|\n", s["text"]):
            if cues.search(sentence) and len(sentence.strip()) > 8:
                out.append({"topic": infer_topic(sentence, s["agenda"]), "text":sentence.strip()})
    return out


def infer_topic(text, agenda="Umum"):
    low = text.lower()
    for keys, topic in [(["acara","desember","tanggal"],"Waktu acara"),(["katering","konsumsi","makanan"],"Konsumsi"),
      (["dekorasi","anggaran","rp"],"Dekorasi"),(["publikasi","promosi"],"Publikasi"),(["lokasi","tempat","venue"],"Lokasi")]:
        if any(k in low for k in keys): return topic
    return agenda[:60]


def _embedding(text):
    try:
        result = _ollama("/api/embed", {"model": OLLAMA_MODEL, "input": text}, timeout=20)
        return result.get("embeddings", [[]])[0]
    except Exception:
        return []


def cari_keputusan_lama(db, decision, limit=5):
    """Semantic candidate search with Ollama embeddings and lexical fallback."""
    rows = db.execute("""SELECT d.*,m.title,m.meeting_date,m.source FROM decisions d JOIN meetings m ON m.id=d.meeting_id
      WHERE d.status IN ('Aktif','Perlu dicek')""").fetchall()
    if not rows: return []
    query_vec = _embedding(decision["text"] + " Topik: " + decision["topic"])
    if query_vec:
        import math
        scored=[]
        for row in rows:
            vec=_embedding(row["text"] + " Topik: " + row["topic"])
            if not vec or len(vec)!=len(query_vec): continue
            dot=sum(a*b for a,b in zip(query_vec,vec)); norm=math.sqrt(sum(a*a for a in query_vec)*sum(b*b for b in vec)) or 1
            scored.append((dot/norm,row))
        if scored:
            ranked=[(score,r) for score,r in scored if score >= .38]
            known={r["id"] for _,r in ranked}
            ranked.extend((.5,r) for r in rows if r["topic"].casefold()==decision["topic"].casefold() and r["id"] not in known)
            return [dict(r, similarity=score) for score,r in sorted(ranked,key=lambda x:x[0],reverse=True)[:limit]]
    terms=lambda s:set(re.findall(r"[a-z0-9]+",s.lower())) - {"dan","yang","pada","untuk","dengan","dari","menjadi","adalah","sebesar","akan"}
    q=terms(decision["topic"]+" "+decision["text"])
    ranked=[]
    for row in rows:
        cand=terms(row["topic"]+" "+row["text"])
        score=len(q&cand)/max(1,len(q|cand))
        if row["topic"].lower()==decision["topic"].lower(): score=max(score,.45)
        if score>=.15: ranked.append((score,row))
    return [dict(r,similarity=s) for s,r in sorted(ranked,key=lambda x:x[0],reverse=True)[:limit]]


def cek_kontradiksi(new, old):
    """Return one of Baru, Sama, Memperbarui, Bertentangan plus explanation."""
    a,b=new["text"].lower(),old["text"].lower()
    cues=("ganti","menggantikan","mengubah","dibatalkan","revisi","menjadi pengganti","diganti")
    if any(x in a for x in cues): return "Memperbarui", "Catatan baru secara eksplisit menyebut penggantian keputusan sebelumnya."
    if re.sub(r"[^a-z0-9]","",a)==re.sub(r"[^a-z0-9]","",b) or ((set(re.findall(r"[a-z0-9]+",a)) & set(re.findall(r"[a-z0-9]+",b))) and ("tetap" in a or "sama" in a)):
        return "Sama", "Keputusan baru mengulang pilihan yang telah disepakati sebelumnya."
    nums=lambda s:set(re.findall(r"\d+(?:[.,]\d+)?",s))

    if nums(a) and nums(b) and nums(a)!=nums(b): return "Bertentangan", "Nilai atau tanggal berbeda dari keputusan lama, tanpa penyebutan penggantian yang eksplisit."
    try:
        result = _chat("Bandingkan dua keputusan. Pilih tepat satu label: Baru (tidak terkait), Sama (isinya sama), "
          "Memperbarui (eksplisit mengganti keputusan lama), Bertentangan (mustahil berlaku bersama dan penggantian tak disebut). "
          "Jangan anggap topik berbeda terkait. JSON {label,reason}.\nBARU: " + new["text"] + "\nLAMA: " + old["text"])
        label=result.get("label", "")
        if label in {"Baru","Sama","Memperbarui","Bertentangan"}: return label,result.get("reason","")
    except Exception: pass
    return "Bertentangan", "Keputusan pada topik yang sama berbeda dan tidak menyebutkan pembatalan atau penggantian keputusan lama."

def simpan_keputusan(db, meeting_id, topic, text):
    did=uuid.uuid4().hex
    db.execute("INSERT INTO decisions(id,meeting_id,topic,text,status) VALUES(?,?,?,?, 'Aktif')",(did,meeting_id,topic,text))
    return did


def process_decisions(db, meeting_id, decisions):
    """Agent loop: find, compare, save/affirm/flag each decision; never auto-replace."""
    events=[]
    for item in decisions:
        item={"topic":(item.get("topic") or infer_topic(item.get("text","")))[:100], "text":item.get("text","").strip()}
        if not item["text"]: continue
        old_candidates=cari_keputusan_lama(db,item)
        related=old_candidates[0] if old_candidates else None
        label,reason=(cek_kontradiksi(item,related) if related else ("Baru","Belum ada keputusan lama yang relevan."))
        new_id=simpan_keputusan(db,meeting_id,item["topic"],item["text"])
        if label=="Sama":
            db.execute("UPDATE decisions SET status='Penegasan' WHERE id=?",(new_id,))
            db.execute("INSERT INTO affirmations VALUES(?,?,?,?)",(uuid.uuid4().hex,related["id"],meeting_id,item["text"]))
        elif label=="Memperbarui":
            db.execute("UPDATE decisions SET status='Menunggu konfirmasi' WHERE id=?",(new_id,))
            db.execute("INSERT INTO confirmations(id,new_decision_id,old_decision_id) VALUES(?,?,?)",(uuid.uuid4().hex,new_id,related["id"]))
        elif label=="Bertentangan":
            db.execute("UPDATE decisions SET status='Perlu dicek' WHERE id=?",(new_id,))
            db.execute("UPDATE decisions SET status='Perlu dicek' WHERE id=?",(related["id"],))
            db.execute("INSERT INTO alerts(id,new_decision_id,old_decision_id,label,reason) VALUES(?,?,?,?,?)",(uuid.uuid4().hex,new_id,related["id"],label,reason))
        events.append({"label":label,"text":item["text"],"topic":item["topic"],"reason":reason})
    return events


def buat_laporan(db):
    rows=db.execute("""SELECT d.*,m.title,m.meeting_date,m.source FROM decisions d JOIN meetings m ON m.id=d.meeting_id
      WHERE d.status IN ('Aktif','Perlu dicek','Menunggu konfirmasi') ORDER BY d.topic,m.meeting_date""").fetchall()
    grouped={}
    for row in rows: grouped.setdefault(row["topic"],[]).append(dict(row))
    return grouped


def api_state():
    with connect() as db:
        meetings=[dict(r) for r in db.execute("SELECT * FROM meetings ORDER BY meeting_date DESC")]
        decisions=[dict(r) for r in db.execute("""SELECT d.*,m.title,m.meeting_date,m.source FROM decisions d JOIN meetings m ON m.id=d.meeting_id
          WHERE d.status!='Penegasan' ORDER BY d.topic,m.meeting_date""")]
        alerts=[dict(r) for r in db.execute("""SELECT a.*,n.text new_text,n.topic new_topic,nm.title new_source,nm.meeting_date new_date,
          o.text old_text,om.title old_source,om.meeting_date old_date FROM alerts a JOIN decisions n ON n.id=a.new_decision_id
          JOIN meetings nm ON nm.id=n.meeting_id JOIN decisions o ON o.id=a.old_decision_id JOIN meetings om ON om.id=o.meeting_id
          WHERE a.status='Terbuka' ORDER BY a.created_at""")]
        confirmations=[dict(r) for r in db.execute("""SELECT c.*,n.text new_text,n.topic new_topic,nm.title new_source,nm.meeting_date new_date,
          o.text old_text,om.title old_source,om.meeting_date old_date FROM confirmations c JOIN decisions n ON n.id=c.new_decision_id
          JOIN meetings nm ON nm.id=n.meeting_id JOIN decisions o ON o.id=c.old_decision_id JOIN meetings om ON om.id=o.meeting_id
          WHERE c.status='Menunggu konfirmasi'""")]
        return {"meetings":meetings,"decisions":decisions,"alerts":alerts,"confirmations":confirmations,
          "ollama_model":OLLAMA_MODEL,"report":buat_laporan(db)}


def resolve_alert(payload):
    with connect() as db:
        row=db.execute("SELECT * FROM alerts WHERE id=?",(payload.get("id"),)).fetchone()
        if not row: raise ValueError("Peringatan tidak ditemukan.")
        action=payload.get("action")
        if action=="new": db.execute("UPDATE decisions SET status='Aktif' WHERE id=?",(row["new_decision_id"],)); db.execute("UPDATE decisions SET status='Digantikan' WHERE id=?",(row["old_decision_id"],))
        elif action=="old": db.execute("UPDATE decisions SET status='Aktif' WHERE id=?",(row["old_decision_id"],)); db.execute("UPDATE decisions SET status='Ditolak' WHERE id=?",(row["new_decision_id"],))
        elif action=="false": db.execute("UPDATE decisions SET status='Aktif' WHERE id IN (?,?)",(row["old_decision_id"],row["new_decision_id"]))
        else: raise ValueError("Aksi tidak dikenal.")
        db.execute("UPDATE alerts SET status='Selesai' WHERE id=?",(row["id"],))


def resolve_confirmation(payload):
    with connect() as db:
        row=db.execute("SELECT * FROM confirmations WHERE id=?",(payload.get("id"),)).fetchone()
        if not row: raise ValueError("Konfirmasi tidak ditemukan.")
        if payload.get("action")=="confirm":
            db.execute("UPDATE decisions SET status='Digantikan' WHERE id=?",(row["old_decision_id"],))
            db.execute("UPDATE decisions SET status='Aktif' WHERE id=?",(row["new_decision_id"],))
        else:
            db.execute("UPDATE decisions SET status='Aktif' WHERE id=?",(row["old_decision_id"],))
            db.execute("UPDATE decisions SET status='Ditolak' WHERE id=?",(row["new_decision_id"],))
        db.execute("UPDATE confirmations SET status='Selesai' WHERE id=?",(row["id"],))


def process_upload(filename, content, meeting_date, title):
    if len(content)>20*1024*1024: raise ValueError("Ukuran file melebihi batas 20 MB.")
    sections=baca_catatan(filename,content)
    decisions=ekstrak_keputusan(sections)
    if not decisions: raise ValueError("Tidak ada poin keputusan yang berhasil ditemukan di catatan ini.")
    mid=uuid.uuid4().hex
    with connect() as db:
        db.execute("INSERT INTO meetings(id,title,meeting_date,source) VALUES(?,?,?,?)",(mid,title or Path(filename).stem,meeting_date or datetime.now().date().isoformat(),filename))
        events=process_decisions(db,mid,decisions)
    return {"events":events,"count":len(events)}


# [OTOMASI] Rute anggota tim. Isi logikanya ada di otomasi/data.py.
def api_members(path, payload):
    with connect() as db:
        if path == "/api/members":
            otomasi_data.tambah_anggota(db, payload.get("name"), payload.get("email"), payload.get("role"))
        elif path == "/api/members/toggle":
            otomasi_data.ubah_aktif_anggota(db, payload.get("id"), bool(payload.get("active")))
        elif path == "/api/members/delete":
            otomasi_data.hapus_anggota(db, payload.get("id"))
        # Kirim balik daftar terbaru supaya tampilan langsung diperbarui
        return {"ok": True, "members": otomasi_data.daftar_anggota(db)}


# [OTOMASI] Susun draf pengumuman. TIDAK mengirim apa pun.
def api_announce_draft(payload):
    decision_id = payload.get("decision_id")
    db = connect()
    try:
        perubahan = otomasi_data.ambil_perubahan(db, decision_id)
        sudah_terkirim = otomasi_data.penerima_terkirim(db, decision_id)
        # Acara kalender yang sudah ada (untuk keputusan baru atau lama), kalau ada
        kalender = otomasi_data.cari_acara_kalender(db, [decision_id, perubahan["old_decision_id"]])
    finally:
        db.close()  # tutup dulu: panggilan LLM bisa lama, database jangan ikut terkunci
    draf = otomasi_pengumuman.susun_pengumuman(perubahan)
    return {"ok": True, "draf": draf, "perubahan": perubahan, "sudah_terkirim": sudah_terkirim,
            "kalender": kalender}


# [OTOMASI] Buat teks .ics untuk satu perubahan (UID tetap sepanjang rantai keputusan).
def buat_ics_perubahan(db, decision_id, acara):
    uid, urutan = otomasi_kalender.uid_acara(db, decision_id)
    keterangan = otomasi_kalender.keterangan_keputusan(db, decision_id)
    return otomasi_kalender.buat_ics(acara, uid, urutan, keterangan)


# [OTOMASI] Kirim email. Hanya dipanggil oleh tombol "Kirim email" di tampilan.
def api_announce_email(payload):
    with connect() as db:
        decision_id = payload.get("decision_id")
        otomasi_data.ambil_perubahan(db, decision_id)  # pastikan memang perubahan yang siap diumumkan
        penerima = otomasi_surel.kumpulkan_penerima(db, payload.get("anggota_ids"), payload.get("email_tambahan"))
        lampiran = None
        if payload.get("lampirkan_ics"):
            lampiran = buat_ics_perubahan(db, decision_id, payload.get("acara"))
        hasil = otomasi_surel.kirim_email(penerima, payload.get("subjek"), payload.get("isi"), decision_id, db,
                                          lampiran_ics=lampiran, kirim_ulang=bool(payload.get("kirim_ulang")))
    return {"ok": True, **hasil}


# [OTOMASI] Perbarui Google Calendar. Hanya dipanggil oleh tombol "Perbarui Google Calendar".
def api_announce_calendar(payload):
    with connect() as db:
        decision_id = payload.get("decision_id")
        perubahan = otomasi_data.ambil_perubahan(db, decision_id)  # keputusan lama diambil server
        peserta = otomasi_surel.kumpulkan_penerima(db, payload.get("anggota_ids"), payload.get("email_tambahan"))
        hasil = otomasi_kalender.sinkron_kalender(db, decision_id, perubahan["old_decision_id"],
                                                  payload.get("acara"), peserta)
    return {"ok": True, **hasil}


# [OTOMASI] Unduh .ics. Data acara ikut di alamat karena bisa sudah diedit di pratinjau.
def api_announce_ics(query):
    nilai = {kunci: isi[0] for kunci, isi in parse_qs(query).items()}
    acara = {"ada_acara": True, "judul": nilai.get("judul", ""), "tanggal": nilai.get("tanggal", ""),
             "jam_mulai": nilai.get("jam_mulai", ""), "jam_selesai": nilai.get("jam_selesai", ""),
             "lokasi": nilai.get("lokasi", "")}
    with connect() as db:
        otomasi_data.ambil_perubahan(db, nilai.get("decision_id"))
        return buat_ics_perubahan(db, nilai.get("decision_id"), acara).encode("utf-8")


# [OTOMASI] Satu kunci untuk SEMUA pemrosesan catatan: unggahan manual dan pemantau folder
# tidak boleh berjalan bersamaan (keduanya memanggil LLM dan menulis ke database).
KUNCI_PROSES = threading.Lock()
BATAS_TUNGGU_KUNCI = 300  # detik


# [OTOMASI] process_upload yang sama, tetapi menunggu giliran memegang kunci dulu.
def process_upload_terkunci(filename, content, meeting_date, title):
    if not KUNCI_PROSES.acquire(timeout=BATAS_TUNGGU_KUNCI):
        raise ValueError("Masih ada catatan lain yang sedang diproses (pemantau folder). Coba lagi sebentar.")
    try:
        return process_upload(filename, content, meeting_date, title)
    finally:
        KUNCI_PROSES.release()


# [OTOMASI] Status pemantau + riwayat folder masuk.
def api_inbox():
    with connect() as db:
        return {"status": otomasi_pemantau.status(), "files": otomasi_data.daftar_inbox(db)}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def send_json(self,code,obj):
        payload=json.dumps(obj,ensure_ascii=False).encode(); self.send_response(code); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(payload))); self.end_headers(); self.wfile.write(payload)
    def do_GET(self):
        if self.path.startswith("/api/state"):
            return self.send_json(200,api_state())
        # [OTOMASI] daftar anggota tim
        if urlparse(self.path).path == "/api/members":
            with connect() as db:
                return self.send_json(200, {"members": otomasi_data.daftar_anggota(db)})
        # [OTOMASI] perubahan siap diumumkan dan riwayat notifikasi
        if urlparse(self.path).path == "/api/changes":
            with connect() as db:
                return self.send_json(200, {"changes": otomasi_data.daftar_perubahan(db)})
        if urlparse(self.path).path == "/api/notifications":
            with connect() as db:
                return self.send_json(200, {"notifications": otomasi_data.daftar_notifikasi(db)})
        # [OTOMASI] unduh file .ics
        if urlparse(self.path).path == "/api/announce/ics":
            try:
                isi_ics = api_announce_ics(urlparse(self.path).query)
            except Exception as exc:
                return self.send_json(400, {"error": str(exc)})
            self.send_response(200)
            self.send_header("Content-Type", "text/calendar; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="acara.ics"')
            self.send_header("Content-Length", str(len(isi_ics)))
            self.end_headers()
            return self.wfile.write(isi_ics)
        # [OTOMASI] status pemantau folder dan riwayatnya
        if urlparse(self.path).path == "/api/inbox":
            return self.send_json(200, api_inbox())
        path=urlparse(self.path).path
        if path=="/": path="/index.html"
        target=(ROOT/"static"/path.lstrip("/")).resolve()
        if not target.is_relative_to((ROOT/"static").resolve()) or not target.exists(): return self.send_error(404)
        data=target.read_bytes(); mime="text/html; charset=utf-8" if target.suffix==".html" else "text/css; charset=utf-8" if target.suffix==".css" else "application/javascript; charset=utf-8"
        self.send_response(200); self.send_header("Content-Type",mime); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_POST(self):
        try:
            length=int(self.headers.get("Content-Length","0")); raw=self.rfile.read(length)
            if self.path=="/api/process":
                message=BytesParser(policy=policy.default).parsebytes((f"Content-Type: {self.headers.get('Content-Type','')}\r\nMIME-Version: 1.0\r\n\r\n").encode()+raw)
                parts={part.get_param("name",header="content-disposition"):part for part in message.iter_parts()}
                filepart=parts.get("file")
                if filepart is None or not filepart.get_filename(): raise ValueError("Pilih file catatan rapat terlebih dahulu.")
                result=process_upload_terkunci(filepart.get_filename(),filepart.get_payload(decode=True),
                  parts.get("date").get_content().strip() if parts.get("date") else "",
                  parts.get("title").get_content().strip() if parts.get("title") else "")
                return self.send_json(200,{"ok":True,**result})
            payload=json.loads(raw or b"{}")
            if self.path=="/api/resolve": resolve_alert(payload)
            elif self.path=="/api/confirm": resolve_confirmation(payload)
            # [OTOMASI] tambah / aktif-nonaktif / hapus anggota tim
            elif self.path in ("/api/members", "/api/members/toggle", "/api/members/delete"):
                return self.send_json(200, api_members(self.path, payload))
            # [OTOMASI] draf pengumuman dan kirim email
            elif self.path == "/api/announce/draft":
                return self.send_json(200, api_announce_draft(payload))
            elif self.path == "/api/announce/email":
                return self.send_json(200, api_announce_email(payload))
            # [OTOMASI] Google Calendar
            elif self.path == "/api/announce/calendar":
                return self.send_json(200, api_announce_calendar(payload))
            # [OTOMASI] pemantau folder: saklar dan "Cek sekarang"
            elif self.path == "/api/inbox/toggle":
                if payload.get("aktif"):
                    otomasi_pemantau.nyalakan()
                else:
                    otomasi_pemantau.matikan()
                return self.send_json(200, {"ok": True, **api_inbox()})
            elif self.path == "/api/inbox/check":
                # process_upload ASLI: kuncinya dipegang oleh proses_satu sendiri
                hasil = otomasi_pemantau.proses_satu(process_upload, KUNCI_PROSES, connect)
                return self.send_json(200, {"ok": True, "hasil": hasil, **api_inbox()})
            else: return self.send_json(404,{"error":"Rute tidak ditemukan."})
            return self.send_json(200,{"ok":True})
        except Exception as exc: return self.send_json(400,{"error":str(exc)})


if __name__=="__main__":
    init_db()
    otomasi_pemantau.mulai_thread(process_upload, KUNCI_PROSES, connect)  # [OTOMASI] saklar default MATI
    port=int(os.environ.get("PORT","7860"))
    print(f"JejakKeputusan berjalan di http://127.0.0.1:{port} | Ollama: {OLLAMA_URL} ({OLLAMA_MODEL})")
    ThreadingHTTPServer(("127.0.0.1",port),Handler).serve_forever()
