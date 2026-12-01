"""Ringkasan HANYA-BACA untuk mengisi tabel hasil di tests/UJI_OTOMASI.md.

Jalankan dari folder proyek (aplikasi boleh sedang berjalan):
    python tests/ringkasan_uji.py

Membaca data/jejakkeputusan.db tanpa mengubah apa pun, lalu (kalau sudah login Google)
mengambil link acara dari Google Calendar. Alamat email ditampilkan tersamar.
"""
import os
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DB_PATH = Path(os.environ.get("JEJAK_DB", ROOT / "data" / "jejakkeputusan.db"))
ZONA = ZoneInfo("Asia/Jakarta")


def samarkan(alamat):
    lokal, _, domain = (alamat or "").partition("@")
    if "+" in lokal:
        dasar, _, alias = lokal.partition("+")
        return f"{dasar[:1]}***+{alias}@{domain}"
    return f"{lokal[:1]}***@{domain}"


def jam_lokal(utc_teks):
    """'2026-12-01 01:02:03' (UTC dari SQLite) -> '08:02:03' WIB"""
    if not utc_teks:
        return "-"
    waktu = datetime.fromisoformat(utc_teks).replace(tzinfo=timezone.utc).astimezone(ZONA)
    return waktu.strftime("%H:%M:%S")


def main():
    if not DB_PATH.exists():
        print(f"Database belum ada: {DB_PATH}")
        return 1

    # mode=ro: dibuka hanya-baca, tidak mungkin mengubah data
    db = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row

    tabel = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if not {"members", "notifications", "calendar_events", "inbox_files"} <= tabel:
        print("Database ini belum punya tabel otomasi (dibuat sebelum Tahap 1).")
        print("Jalankan python app.py sekali (atau ikuti Langkah 1: hapus database lalu jalankan app).")
        db.close()
        return 1

    print("=== Rapat ===")
    for r in db.execute("SELECT title, meeting_date, source, created_at FROM meetings ORDER BY meeting_date"):
        print(f"  {r['meeting_date']}  {r['title']:<20} sumber={r['source']:<34} dibuat {jam_lokal(r['created_at'])}")
    terbuka = db.execute("SELECT COUNT(*) FROM alerts WHERE status = 'Terbuka'").fetchone()[0]
    print(f"  Peringatan terbuka: {terbuka}")

    print("\n=== Keputusan 'Waktu acara' ===")
    for r in db.execute("SELECT d.text, d.status, m.title FROM decisions d JOIN meetings m ON m.id = d.meeting_id"
                        " WHERE d.topic LIKE '%acara%' OR d.text LIKE '%acara%' ORDER BY m.meeting_date"):
        print(f"  {r['status']:<20} {r['text']:<45} ({r['title']})")

    print("\n=== Anggota aktif ===")
    for r in db.execute("SELECT name, email FROM members WHERE active = 1 ORDER BY name"):
        print(f"  {r['name']:<10} {samarkan(r['email'])}")

    print("\n=== Notifikasi per keputusan ===")
    kelompok = defaultdict(list)
    for r in db.execute("SELECT n.*, d.text FROM notifications n LEFT JOIN decisions d ON d.id = n.decision_id"
                        " ORDER BY n.created_at"):
        kelompok[(r["text"], r["channel"])].append(r)
    if not kelompok:
        print("  (belum ada)")
    for (teks, kanal), baris in kelompok.items():
        terkirim = [b for b in baris if b["status"] == "Terkirim"]
        gagal = [b for b in baris if b["status"] == "Gagal"]
        penerima = [b["recipient"] for b in terkirim]
        dobel = len(penerima) != len(set(penerima))
        print(f"  [{kanal}] {teks}")
        print(f"     terkirim {len(terkirim)}, gagal {len(gagal)}, "
              f"waktu {jam_lokal(baris[0]['created_at'])}-{jam_lokal(baris[-1]['created_at'])}"
              f"{'  <-- ADA KIRIMAN DOBEL' if dobel else ''}")
        for b in baris:
            alasan = f" ({b['error']})" if b["error"] else ""
            print(f"       {b['status']:<9} {samarkan(b['recipient'])}{alasan}")

    print("\n=== Acara kalender (calendar_events) ===")
    acara = db.execute("SELECT c.*, d.text FROM calendar_events c LEFT JOIN decisions d ON d.id = c.decision_id").fetchall()
    if not acara:
        print("  (belum ada)")
    print(f"  Jumlah baris: {len(acara)} (harus 1 setelah langkah 4)")

    layanan = None
    if acara:
        try:
            from otomasi.kalender import ambil_layanan
            layanan, petunjuk = ambil_layanan()
            if petunjuk:
                print(f"  (link tidak diambil: {petunjuk})")
        except Exception:
            layanan = None

    for r in acara:
        print(f"  event_id={r['google_event_id']}  tanggal={r['event_date']}  diperbarui {jam_lokal(r['updated_at'])}")
        print(f"     menunjuk keputusan: {r['text']}")
        if layanan:
            try:
                e = layanan.events().get(calendarId="primary", eventId=r["google_event_id"]).execute()
                mulai = e["start"].get("date") or e["start"].get("dateTime")
                print(f"     Google: status={e.get('status')}  mulai={mulai}  peserta={len(e.get('attendees', []))}")
                print(f"     link  : {e.get('htmlLink')}")
            except Exception as exc:
                print(f"     (gagal membaca dari Google: {type(exc).__name__})")

    print("\n=== Folder masuk (inbox_files) ===")
    baris = db.execute("SELECT * FROM inbox_files ORDER BY created_at").fetchall()
    if not baris:
        print("  (belum ada)")
    for r in baris:
        print(f"  {jam_lokal(r['created_at'])}  {r['status']:<9} {r['filename']:<34} {r['message']}")

    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
