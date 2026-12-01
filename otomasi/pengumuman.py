"""Menyusun draf pengumuman perubahan keputusan dengan LLM lokal (Ollama).

Ini BUKAN tool agen: hanya dipanggil saat pengguna menekan tombol "Umumkan".
Hasilnya hanya draf; tidak ada yang dikirim dari modul ini.
Kalau Ollama tidak tersedia, draf dibuat dari template supaya tetap bisa dipakai.
"""
import json
import os
import re
import urllib.request
from datetime import date

from otomasi.pengaturan import NAMA_PENGIRIM

# Sama seperti app.py: dibaca dari environment
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")
BATAS_WAKTU_LLM = 180  # detik; qwen3:4b di CPU bisa lambat

NAMA_BULAN = ["januari", "februari", "maret", "april", "mei", "juni", "juli",
              "agustus", "september", "oktober", "november", "desember"]

# Singkatan bulan yang sering dipakai di catatan rapat
SINGKATAN_BULAN = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7,
                   "agu": 8, "agt": 8, "ags": 8, "sep": 9, "okt": 10, "nov": 11, "des": 12}

POLA_TANGGAL = re.compile(
    r"\b(\d{1,2})\s+(" + "|".join(NAMA_BULAN + list(SINGKATAN_BULAN)) + r")\.?(?:\s+(\d{4}))?\b",
    re.IGNORECASE,
)
POLA_JAM = re.compile(r"^([01]?\d|2[0-3])[:.]([0-5]\d)$")

# Bentuk JSON yang WAJIB dikembalikan Ollama (fitur "format" dengan JSON schema)
SKEMA_DRAF = {
    "type": "object",
    "properties": {
        "subjek": {"type": "string"},
        "isi": {"type": "string"},
        "acara": {
            "type": "object",
            "properties": {
                "ada_acara": {"type": "boolean"},
                "judul": {"type": "string"},
                "tanggal": {"type": "string"},
                "jam_mulai": {"type": "string"},
                "jam_selesai": {"type": "string"},
                "lokasi": {"type": "string"},
            },
            "required": ["ada_acara", "judul", "tanggal", "jam_mulai", "jam_selesai", "lokasi"],
        },
    },
    "required": ["subjek", "isi", "acara"],
}


# ---------- Bantuan tanggal ----------

def format_tanggal(teks_tanggal):
    """'2026-11-24' -> '24 November 2026'. Kalau tidak sah, dikembalikan apa adanya."""
    try:
        d = date.fromisoformat(teks_tanggal)
    except (TypeError, ValueError):
        return teks_tanggal or "tanggal tidak dicantumkan"
    return f"{d.day} {NAMA_BULAN[d.month - 1].capitalize()} {d.year}"


def _nomor_bulan(nama):
    nama = nama.lower()
    if nama in NAMA_BULAN:
        return NAMA_BULAN.index(nama) + 1
    return SINGKATAN_BULAN[nama]


def cari_tanggal_di_teks(teks):
    """Cari tanggal seperti '20 Desember' di teks. Hasil: list (hari, bulan, tahun/None)."""
    hasil = []
    for hari, bulan, tahun in POLA_TANGGAL.findall(teks or ""):
        item = (int(hari), _nomor_bulan(bulan), int(tahun) if tahun else None)
        if item not in hasil:
            hasil.append(item)
    return hasil


def tentukan_tahun(hari, bulan, tanggal_rapat):
    """Buat tanggal acara. Tahun diambil dari tanggal rapat; kalau hasilnya jatuh
    sebelum tanggal rapat, tambah satu tahun. Hasil: date, atau None kalau tidak sah."""
    try:
        rapat = date.fromisoformat(tanggal_rapat)
    except (TypeError, ValueError):
        rapat = date.today()
    try:
        hasil = date(rapat.year, bulan, hari)
        if hasil < rapat:
            hasil = date(rapat.year + 1, bulan, hari)
    except ValueError:
        return None  # mis. 31 Februari
    return hasil


def _rapikan_jam(teks):
    """'9.00' / '09:00' -> '09:00'. Kalau tidak sah, hasilnya kosong."""
    cocok = POLA_JAM.match((teks or "").strip())
    if not cocok:
        return ""
    return f"{int(cocok.group(1)):02d}:{cocok.group(2)}"


def rapikan_acara(acara, perubahan, catatan):
    """Validasi data acara dari LLM (atau template) memakai aturan kode.

    - Tanggal di teks keputusan baru didahulukan daripada tebakan LLM.
    - Tahun diambil dari tanggal rapat keputusan baru.
    - Jam harus HH:MM; jam selesai harus setelah jam mulai.
    """
    acara = acara if isinstance(acara, dict) else {}
    tanggal_rapat = perubahan.get("new_date") or ""

    # 1) Tanggal dari LLM: hanya hari dan bulannya yang dipakai
    dari_llm = None
    try:
        d = date.fromisoformat(str(acara.get("tanggal", "")).strip())
        dari_llm = (d.day, d.month)
    except ValueError:
        pass

    # 2) Tanggal yang tertulis di teks keputusan baru
    di_teks = cari_tanggal_di_teks(perubahan.get("new_text", ""))
    pilihan = None
    if len(di_teks) == 1:
        pilihan = di_teks[0]
        if dari_llm and dari_llm != pilihan[:2]:
            catatan.append("Tanggal acara disesuaikan dengan teks keputusan.")
    elif len(di_teks) > 1:
        # Beberapa tanggal: pakai pilihan LLM kalau ada di teks, kalau tidak pakai yang terakhir
        cocok = [t for t in di_teks if t[:2] == dari_llm]
        pilihan = cocok[0] if cocok else di_teks[-1]
        catatan.append("Teks keputusan menyebut beberapa tanggal. Periksa tanggal acara.")
    elif dari_llm:
        pilihan = (dari_llm[0], dari_llm[1], None)

    tanggal_acara = None
    if pilihan:
        hari, bulan, tahun_tertulis = pilihan
        if tahun_tertulis:
            # Tahun tertulis jelas di teks: dihormati
            try:
                tanggal_acara = date(tahun_tertulis, bulan, hari)
            except ValueError:
                tanggal_acara = None
        else:
            tanggal_acara = tentukan_tahun(hari, bulan, tanggal_rapat)

    # 3) Jam
    jam_mulai = _rapikan_jam(acara.get("jam_mulai"))
    jam_selesai = _rapikan_jam(acara.get("jam_selesai"))
    if not jam_mulai or (jam_selesai and jam_selesai <= jam_mulai):
        jam_selesai = ""

    ada_acara = bool(acara.get("ada_acara")) and tanggal_acara is not None

    return {
        "ada_acara": ada_acara,
        "judul": str(acara.get("judul") or "").strip()[:150] or perubahan.get("topic", "Acara"),
        "tanggal": tanggal_acara.isoformat() if tanggal_acara else "",
        "jam_mulai": jam_mulai,
        "jam_selesai": jam_selesai,
        "lokasi": str(acara.get("lokasi") or "").strip()[:200],
    }


# ---------- Template (cadangan tanpa LLM) ----------

def draf_template(perubahan):
    """Draf sederhana tanpa LLM. Selalu bisa dipakai."""
    topik = perubahan.get("topic", "")
    subjek = f"Perubahan keputusan: {topik}"
    isi = (
        "Halo tim,\n\n"
        f'Ada perubahan keputusan pada topik "{topik}".\n\n'
        f"Sebelumnya: {perubahan.get('old_text', '')} "
        f"({perubahan.get('old_title', '')}, {format_tanggal(perubahan.get('old_date'))})\n"
        f"Sekarang: {perubahan.get('new_text', '')} "
        f"({perubahan.get('new_title', '')}, {format_tanggal(perubahan.get('new_date'))})\n\n"
        "Mohon menyesuaikan rencana masing-masing.\n\n"
        f"Salam,\n{NAMA_PENGIRIM}"
    )
    # Template menganggap ada acara kalau teks keputusan baru menyebut tanggal
    acara = {"ada_acara": bool(cari_tanggal_di_teks(perubahan.get("new_text", ""))),
             "judul": topik, "tanggal": "", "jam_mulai": "", "jam_selesai": "", "lokasi": ""}
    return subjek, isi, acara


# ---------- LLM ----------

def _buat_prompt(perubahan):
    return (
        "Tulis draf email pengumuman perubahan keputusan rapat dalam Bahasa Indonesia.\n"
        "Email singkat dan sopan (3-6 kalimat), sapa 'Halo tim,'. Jelaskan apa yang berubah, "
        "dari apa menjadi apa, dan bahwa perubahan diputuskan pada rapat dan tanggal yang disebut. "
        f"Tutup dengan 'Salam,' lalu '{NAMA_PENGIRIM}'. Jangan menambah fakta yang tidak ada.\n\n"
        f"Topik: {perubahan.get('topic', '')}\n"
        f"Keputusan lama: {perubahan.get('old_text', '')} "
        f"(diputuskan di {perubahan.get('old_title', '')}, {format_tanggal(perubahan.get('old_date'))})\n"
        f"Keputusan baru: {perubahan.get('new_text', '')} "
        f"(diputuskan di {perubahan.get('new_title', '')}, {format_tanggal(perubahan.get('new_date'))})\n\n"
        "Isi juga data acara: ada_acara true HANYA jika keputusan baru menyebut tanggal sebuah "
        "kegiatan/acara. tanggal berformat YYYY-MM-DD (kosongkan jika tidak ada), jam_mulai dan "
        "jam_selesai berformat HH:MM (kosongkan jika tidak disebut), lokasi kosong jika tidak disebut, "
        "judul berupa nama singkat acara."
    )


def _panggil_ollama(perubahan):
    """Panggil Ollama /api/chat dan kembalikan dict sesuai SKEMA_DRAF."""
    payload = {
        "model": OLLAMA_MODEL,
        "stream": False,
        "think": False,                    # matikan mode berpikir (lebih cepat)
        "format": SKEMA_DRAF,              # paksa keluaran JSON sesuai skema
        "options": {"temperature": 0},     # jawaban stabil
        "messages": [
            {"role": "system", "content": "Kamu sekretaris panitia yang menulis pengumuman singkat dan akurat."},
            {"role": "user", "content": _buat_prompt(perubahan)},
        ],
    }
    req = urllib.request.Request(
        OLLAMA_URL.rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=BATAS_WAKTU_LLM) as res:
        hasil = json.loads(res.read())
    return json.loads(hasil["message"]["content"])


def susun_pengumuman(perubahan):
    """Susun draf pengumuman untuk satu perubahan.

    Hasil: {subjek, isi, acara:{...}, sumber: "llm"/"template", catatan:[...]}
    """
    catatan = []
    sumber = "llm"
    try:
        hasil = _panggil_ollama(perubahan)
        subjek = str(hasil.get("subjek", "")).strip()
        isi = str(hasil.get("isi", "")).strip()
        acara = hasil.get("acara", {})
        if not subjek or not isi:
            raise ValueError("Jawaban LLM kosong")
    except Exception:
        # Ollama mati, timeout, atau JSON rusak -> pakai template
        sumber = "template"
        catatan.append("Ollama tidak tersedia atau jawabannya tidak sah, draf dibuat dari template.")
        subjek, isi, acara = draf_template(perubahan)

    # Subjek satu baris saja (baris baru di header email berbahaya)
    subjek = " ".join(subjek.split())[:150]
    isi = isi[:5000]

    return {
        "subjek": subjek,
        "isi": isi,
        "acara": rapikan_acara(acara, perubahan, catatan),
        "sumber": sumber,
        "catatan": catatan,
    }
