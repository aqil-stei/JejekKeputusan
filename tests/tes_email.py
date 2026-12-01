"""Kirim SATU email uji ke EMAIL_PENGIRIM (alamat Anda sendiri dari .env).

Jalankan dari folder proyek:  python tests/tes_email.py

- Penerima hanya EMAIL_PENGIRIM. Tidak ada alamat lain di file ini.
- App Password tidak pernah dicetak. Alamat email ditampilkan tersamar.
- Riwayat dicatat di database SEMENTARA, bukan di data/jejakkeputusan.db.
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

# ---------- Persiapan: WAJIB sebelum "import app" ----------
FOLDER_SEMENTARA = tempfile.mkdtemp(prefix="jejak_uji_")
os.environ["JEJAK_DB"] = os.path.join(FOLDER_SEMENTARA, "uji.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
from otomasi import data, surel  # noqa: E402
from otomasi.pengaturan import EMAIL_PENGIRIM, MODE_UJI, cek_pengaturan_email  # noqa: E402


def samarkan(alamat):
    """nama@gmail.com -> n***@gmail.com"""
    if "@" not in alamat:
        return "***"
    lokal, domain = alamat.split("@", 1)
    return lokal[:1] + "***@" + domain


def main():
    masalah = cek_pengaturan_email()
    if masalah:
        print("Pengaturan email belum lengkap, tidak ada email yang dikirim:")
        for m in masalah:
            print(f"  - {m}")
        return 1

    print(f"Mode uji: {'aktif' if MODE_UJI else 'MATI'}")
    print(f"Mengirim 1 email uji ke {samarkan(EMAIL_PENGIRIM)} ...")

    # Database sementara dengan data demo (tanpa LLM supaya cepat)
    app.OLLAMA_URL = "http://127.0.0.1:9"
    app.init_db()
    decision_id = "d1a"  # keputusan demo "Acara diadakan pada 13 Desember."

    subjek = "[Uji JejakKeputusan] Email uji"
    isi = ("Halo,\n\nIni email uji dari JejakKeputusan (tests/tes_email.py).\n"
           "Kalau email ini sampai, pengaturan Gmail SMTP sudah benar.\n\nSalam,\nJejakKeputusan")

    db = app.connect()
    try:
        hasil = surel.kirim_email([EMAIL_PENGIRIM], subjek, isi, decision_id, db)

        for alamat in hasil["terkirim"]:
            print(f"  TERKIRIM  {samarkan(alamat)}")
        for g in hasil["gagal"]:
            print(f"  GAGAL     {samarkan(g['email'])}: {g['pesan']}")

        catatan = data.daftar_notifikasi(db)
        print(f"  Tercatat di notifications: {len(catatan)} baris, status {catatan[0]['status'] if catatan else '-'}")

        if not hasil["terkirim"]:
            return 1

        # Kirim kedua TANPA "Kirim ulang" harus ditolak sebelum mengirim
        try:
            surel.kirim_email([EMAIL_PENGIRIM], subjek, isi, decision_id, db)
            print("  GAGAL     pengiriman kedua tidak ditolak!")
            return 1
        except ValueError:
            print("  OK        pengiriman kedua tanpa 'Kirim ulang' ditolak (tidak ada email kedua)")
    finally:
        db.close()

    print("\nSelesai. Periksa inbox Gmail Anda.")
    return 0


if __name__ == "__main__":
    try:
        kode = main()
    finally:
        shutil.rmtree(FOLDER_SEMENTARA, ignore_errors=True)
    sys.exit(kode)
