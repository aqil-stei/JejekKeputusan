"""Uji Google Calendar dan file .ics.

Jalankan dari folder proyek:
    python tests/tes_kalender.py          # uji offline + buat acara uji besok, lalu ubah ke lusa
    python tests/tes_kalender.py --hapus  # hapus HANYA acara uji buatan script ini

- Bagian offline (validasi acara, format .ics, rantai keputusan) selalu jalan.
- Bagian online butuh login Google (python login_google.py). Kalau belum, dilewati.
- Peserta hanya alias Anda sendiri: <nama>+uji@<domain> dari EMAIL_PENGIRIM.
  Alias ini akan menerima undangan, lalu "Updated invitation".
- Database yang dipakai adalah database sementara.
"""
import os
import shutil
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

# ---------- Persiapan: WAJIB sebelum "import app" ----------
FOLDER_SEMENTARA = tempfile.mkdtemp(prefix="jejak_uji_")
os.environ["JEJAK_DB"] = os.path.join(FOLDER_SEMENTARA, "uji.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
from otomasi import data, kalender  # noqa: E402
from otomasi.pengaturan import EMAIL_PENGIRIM  # noqa: E402

JUDUL_UJI = "[UJI JejakKeputusan] Acara uji"
jumlah_gagal = 0


def periksa(nama, kondisi):
    global jumlah_gagal
    print(f"  {'OK   ' if kondisi else 'GAGAL'}  {nama}")
    if not kondisi:
        jumlah_gagal += 1


def harus_error(nama, fungsi):
    try:
        fungsi()
    except ValueError as e:
        periksa(f"{nama} ({e})", True)
        return
    periksa(nama + " (tidak ada error)", False)


def samarkan(alamat):
    lokal, _, domain = alamat.partition("@")
    return lokal[:1] + "***@" + domain


# =====================================================================
# Bagian offline
# =====================================================================

def uji_validasi():
    print("1. Validasi data acara")
    a = kalender.validasi_acara({"ada_acara": True, "judul": "Acara", "tanggal": "2026-12-20"})
    periksa("tanpa jam -> sehari penuh, selesai = hari berikutnya",
            a["sehari_penuh"] and a["selesai"] == date(2026, 12, 21))

    a = kalender.validasi_acara({"ada_acara": True, "judul": "Acara", "tanggal": "2026-12-20", "jam_mulai": "09:00"})
    periksa("jam selesai kosong -> +2 jam (11:00)", a["jam_selesai"] == "11:00")

    a = kalender.validasi_acara({"ada_acara": True, "judul": "Acara", "tanggal": "2026-12-20", "jam_mulai": "23:00"})
    periksa("+2 jam boleh lewat tengah malam", a["selesai"] == datetime(2026, 12, 21, 1, 0))

    harus_error("tanggal tidak sah ditolak",
                lambda: kalender.validasi_acara({"ada_acara": True, "judul": "A", "tanggal": "2026-02-31"}))
    harus_error("jam selesai sebelum jam mulai ditolak",
                lambda: kalender.validasi_acara({"ada_acara": True, "judul": "A", "tanggal": "2026-12-20",
                                                 "jam_mulai": "10:00", "jam_selesai": "09:00"}))
    harus_error("'Ada acara' tidak dicentang ditolak",
                lambda: kalender.validasi_acara({"ada_acara": False, "judul": "A", "tanggal": "2026-12-20"}))


def uji_ics():
    print("2. Format file .ics")
    teks = kalender.buat_ics({"ada_acara": True, "judul": "Acara, tahunan; panitia", "tanggal": "2026-12-20"},
                             "jejak-d1a@jejakkeputusan", 1, "Keterangan panjang " * 10)
    periksa("baris diakhiri CRLF", "\r\n" in teks and "\n" not in teks.replace("\r\n", ""))
    periksa("UID tetap", "UID:jejak-d1a@jejakkeputusan\r\n" in teks)
    periksa("SEQUENCE:1", "SEQUENCE:1\r\n" in teks)
    periksa("sehari penuh: DTSTART;VALUE=DATE:20261220", "DTSTART;VALUE=DATE:20261220" in teks)
    periksa("DTEND hari berikutnya", "DTEND;VALUE=DATE:20261221" in teks)
    periksa("koma dan titik koma di-escape", "SUMMARY:Acara\\, tahunan\\; panitia" in teks)
    periksa("tidak ada baris lebih dari 75 byte",
            all(len(b.encode("utf-8")) <= 75 for b in teks.split("\r\n")))

    teks = kalender.buat_ics({"ada_acara": True, "judul": "Rapat", "tanggal": "2026-12-20",
                              "jam_mulai": "09:00"}, "uid-uji", 0)
    periksa("09:00 WIB -> 02:00 UTC", "DTSTART:20261220T020000Z" in teks)
    periksa("selesai +2 jam -> 04:00 UTC", "DTEND:20261220T040000Z" in teks)


def uji_rantai():
    print("3. Rantai keputusan untuk UID")
    app.OLLAMA_URL = "http://127.0.0.1:9"  # data demo tanpa LLM supaya cepat
    app.init_db()
    with app.connect() as db:
        peringatan = db.execute(
            "SELECT a.id, a.new_decision_id FROM alerts a JOIN decisions n ON n.id = a.new_decision_id"
            " WHERE n.topic = 'Waktu acara'"
        ).fetchone()
    app.resolve_alert({"id": peringatan["id"], "action": "new"})
    with app.connect() as db:
        akar, langkah = data.akar_keputusan(db, peringatan["new_decision_id"])
        periksa("20 Des berakar di keputusan 13 Des (d1a), 1 langkah", akar == "d1a" and langkah == 1)
        akar, langkah = data.akar_keputusan(db, "d2a")
        periksa("keputusan tanpa perubahan berakar di dirinya sendiri", akar == "d2a" and langkah == 0)


# =====================================================================
# Bagian online (Google Calendar sungguhan)
# =====================================================================

def uji_google():
    print("4. Google Calendar (sungguhan)")
    layanan, petunjuk = kalender.ambil_layanan()
    if petunjuk:
        print(f"  DILEWATI  {petunjuk}")
        return

    lokal, _, domain = EMAIL_PENGIRIM.partition("@")
    peserta = [f"{lokal}+uji@{domain}"]
    print(f"  Peserta: {samarkan(peserta[0])}")

    besok = (date.today() + timedelta(days=1)).isoformat()
    lusa = (date.today() + timedelta(days=2)).isoformat()

    db = app.connect()
    try:
        # Buat: besok jam 10:00 (selesai otomatis 12:00)
        acara_besok = {"ada_acara": True, "judul": JUDUL_UJI, "tanggal": besok,
                       "jam_mulai": "10:00", "jam_selesai": "", "lokasi": "Ruang uji"}
        hasil1 = kalender.sinkron_kalender(db, "d1a", None, acara_besok, peserta)
        print(f"  Dibuat     : aksi={hasil1['aksi']}  id={hasil1['google_event_id']}")
        print(f"               {hasil1['link']}")
        periksa("aksi = dibuat", hasil1["aksi"] == "dibuat")

        # Ubah: pindah ke lusa, sehari penuh, seolah keputusan d1a digantikan d1b
        acara_lusa = {"ada_acara": True, "judul": JUDUL_UJI, "tanggal": lusa,
                      "jam_mulai": "", "jam_selesai": "", "lokasi": "Ruang uji"}
        hasil2 = kalender.sinkron_kalender(db, "d1b", "d1a", acara_lusa, peserta)
        print(f"  Diubah     : aksi={hasil2['aksi']}  id={hasil2['google_event_id']}")
        print(f"               {hasil2['link']}")
        periksa("aksi = diperbarui", hasil2["aksi"] == "diperbarui")
        periksa("google_event_id SAMA (tidak jadi dua acara)",
                hasil1["google_event_id"] == hasil2["google_event_id"])

        baris = data.cari_acara_kalender(db, ["d1b"])
        periksa("calendar_events pindah ke keputusan baru (d1b)", baris is not None and baris["event_date"] == lusa)
        periksa("tidak ada lagi baris untuk d1a", data.cari_acara_kalender(db, ["d1a"]) is None)

        # Cek langsung ke Google: sekarang acara sehari penuh di lusa
        di_google = layanan.events().get(calendarId="primary", eventId=hasil2["google_event_id"]).execute()
        periksa(f"di Google: sehari penuh tanggal {lusa}",
                di_google["start"].get("date") == lusa and "dateTime" not in di_google["start"])

        catatan = [n for n in data.daftar_notifikasi(db) if n["channel"] == "kalender"]
        periksa("2 catatan kalender 'Terkirim'", len(catatan) == 2 and all(n["status"] == "Terkirim" for n in catatan))
    finally:
        db.close()

    print("  Hapus acara uji nanti dengan: python tests/tes_kalender.py --hapus")


def hapus_acara_uji():
    """Hapus HANYA acara bertanda JejakKeputusan yang judulnya diawali [UJI JejakKeputusan]."""
    layanan, petunjuk = kalender.ambil_layanan()
    if petunjuk:
        print(petunjuk)
        return 1

    mulai = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    hasil = layanan.events().list(
        calendarId="primary",
        privateExtendedProperty="jejakkeputusan=1",
        timeMin=mulai,
        singleEvents=True,
        maxResults=50,
    ).execute()

    acara_uji = [e for e in hasil.get("items", []) if e.get("summary", "").startswith("[UJI JejakKeputusan]")]
    if not acara_uji:
        print("Tidak ada acara uji yang perlu dihapus.")
        return 0

    for e in acara_uji:
        # sendUpdates="none": tidak mengirim email pembatalan
        layanan.events().delete(calendarId="primary", eventId=e["id"], sendUpdates="none").execute()
        tanggal = e["start"].get("date") or e["start"].get("dateTime")
        print(f"Dihapus: {e['summary']} ({tanggal}) id={e['id']}")
    print(f"{len(acara_uji)} acara uji dihapus.")
    return 0


if __name__ == "__main__":
    try:
        if "--hapus" in sys.argv:
            sys.exit(hapus_acara_uji())

        uji_validasi()
        uji_ics()
        uji_rantai()
        try:
            uji_google()
        except ValueError as e:
            periksa(f"Google Calendar: {e}", False)
    finally:
        shutil.rmtree(FOLDER_SEMENTARA, ignore_errors=True)

    print()
    if jumlah_gagal == 0:
        print("Semua uji lolos.")
    else:
        print(f"{jumlah_gagal} uji GAGAL.")
        sys.exit(1)
