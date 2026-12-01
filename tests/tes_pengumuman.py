"""Uji draf pengumuman untuk perubahan tanggal acara 13 Desember -> 20 Desember.

Jalankan dari folder proyek (Ollama menyala untuk bagian LLM):
    $env:OLLAMA_MODEL="qwen3:4b"; python tests/tes_pengumuman.py

Script ini TIDAK mengirim email apa pun. Database yang dipakai adalah database sementara.
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

# ---------- Persiapan: WAJIB sebelum "import app" ----------
FOLDER_SEMENTARA = tempfile.mkdtemp(prefix="jejak_uji_")
os.environ["JEJAK_DB"] = os.path.join(FOLDER_SEMENTARA, "uji.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
from otomasi import data, pengumuman  # noqa: E402

ALAMAT_MATI = "http://127.0.0.1:9"
jumlah_gagal = 0


def periksa(nama, kondisi):
    global jumlah_gagal
    print(f"  {'OK   ' if kondisi else 'GAGAL'}  {nama}")
    if not kondisi:
        jumlah_gagal += 1


def tampilkan_draf(draf):
    print("  ---------------------------------------------")
    print(f"  Sumber : {draf['sumber']}")
    for c in draf["catatan"]:
        print(f"  Catatan: {c}")
    print(f"  Subjek : {draf['subjek']}")
    print("  Isi    :")
    for baris in draf["isi"].splitlines():
        print(f"    {baris}")
    print(f"  Acara  : {draf['acara']}")
    print("  ---------------------------------------------")


def siapkan_perubahan():
    print("1. Siapkan data: selesaikan peringatan tanggal acara")
    # Data demo dibuat tanpa LLM supaya cepat dan hasilnya pasti
    url_asli = app.OLLAMA_URL
    app.OLLAMA_URL = ALAMAT_MATI
    app.init_db()
    app.OLLAMA_URL = url_asli

    with app.connect() as db:
        peringatan = db.execute(
            "SELECT a.id FROM alerts a JOIN decisions n ON n.id = a.new_decision_id"
            " WHERE a.status = 'Terbuka' AND n.topic = 'Waktu acara'"
        ).fetchone()
    periksa("ada peringatan 'Waktu acara'", peringatan is not None)
    app.resolve_alert({"id": peringatan["id"], "action": "new"})  # "Yang baru berlaku"

    with app.connect() as db:
        daftar = data.daftar_perubahan(db)
    acara = [p for p in daftar if p["topic"] == "Waktu acara"]
    periksa("perubahan 'Waktu acara' siap diumumkan", len(acara) == 1)
    p = acara[0]
    periksa("dari 13 Desember", "13 Desember" in p["old_text"])
    periksa("menjadi 20 Desember", "20 Desember" in p["new_text"])
    periksa("belum pernah diumumkan", p["sudah_diumumkan"] is False)
    return p


def uji_template(perubahan):
    print("2. Draf dari template (Ollama sengaja dimatikan)")
    url_asli = pengumuman.OLLAMA_URL
    pengumuman.OLLAMA_URL = ALAMAT_MATI
    try:
        draf = pengumuman.susun_pengumuman(perubahan)
    finally:
        pengumuman.OLLAMA_URL = url_asli
    tampilkan_draf(draf)
    periksa("sumber = template", draf["sumber"] == "template")
    periksa("tanggal acara 2026-12-20", draf["acara"]["tanggal"] == "2026-12-20")
    periksa("ada_acara = True", draf["acara"]["ada_acara"] is True)
    periksa("isi menyebut kedua keputusan", "13 Desember" in draf["isi"] and "20 Desember" in draf["isi"])


def uji_llm(perubahan):
    print(f"3. Draf dari LLM ({pengumuman.OLLAMA_MODEL} di {pengumuman.OLLAMA_URL})")
    mulai = time.time()
    draf = pengumuman.susun_pengumuman(perubahan)
    lama = time.time() - mulai

    if draf["sumber"] != "llm":
        print(f"  DILEWATI  Ollama tidak tersedia (dicoba {lama:.1f} detik). Jalankan Ollama lalu ulangi.")
        return
    tampilkan_draf(draf)
    print(f"  Waktu proses: {lama:.1f} detik")
    periksa("subjek tidak kosong", bool(draf["subjek"]))
    periksa("isi tidak kosong", bool(draf["isi"]))
    periksa("tanggal acara 2026-12-20", draf["acara"]["tanggal"] == "2026-12-20")


def uji_rapikan_acara():
    print("4. Validasi data acara oleh kode")
    dasar = {"topic": "Waktu acara", "new_text": "Acara diadakan pada 5 Januari.", "new_date": "2026-12-10"}

    hasil = pengumuman.rapikan_acara({"ada_acara": True, "tanggal": "2026-01-05"}, dasar, [])
    periksa("acara 5 Januari setelah rapat Desember -> 2027-01-05", hasil["tanggal"] == "2027-01-05")

    catatan = []
    hasil = pengumuman.rapikan_acara({"ada_acara": True, "tanggal": "2026-12-25"}, dasar, catatan)
    periksa("tanggal LLM yang beda dengan teks dikoreksi", hasil["tanggal"] == "2027-01-05" and catatan)

    hasil = pengumuman.rapikan_acara(
        {"ada_acara": True, "tanggal": "", "jam_mulai": "9.00", "jam_selesai": "08:00"}, dasar, [])
    periksa("jam 9.00 dirapikan jadi 09:00", hasil["jam_mulai"] == "09:00")
    periksa("jam selesai sebelum jam mulai dikosongkan", hasil["jam_selesai"] == "")

    hasil = pengumuman.rapikan_acara({"jam_mulai": "25:00"}, dasar, [])
    periksa("jam tidak sah dikosongkan", hasil["jam_mulai"] == "")

    tanpa_tanggal = {"topic": "Dekorasi", "new_text": "Anggaran dekorasi Rp7 juta.", "new_date": "2026-11-24"}
    hasil = pengumuman.rapikan_acara({"ada_acara": True, "tanggal": "2026-02-31"}, tanpa_tanggal, [])
    periksa("tanggal tidak sah -> ada_acara False", hasil["ada_acara"] is False and hasil["tanggal"] == "")


if __name__ == "__main__":
    try:
        p = siapkan_perubahan()
        uji_template(p)
        uji_llm(p)
        uji_rapikan_acara()
    finally:
        shutil.rmtree(FOLDER_SEMENTARA, ignore_errors=True)

    print()
    if jumlah_gagal == 0:
        print("Semua uji lolos. (Tidak ada email yang dikirim.)")
    else:
        print(f"{jumlah_gagal} uji GAGAL.")
        sys.exit(1)
