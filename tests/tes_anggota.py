"""Uji fondasi otomasi: tabel baru dan fungsi/rute anggota tim.

Jalankan dari folder proyek:  python tests/tes_anggota.py

Script ini memakai database SEMENTARA, jadi data/jejakkeputusan.db tidak tersentuh.
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

# ---------- Persiapan: WAJIB sebelum "import app" ----------

FOLDER_SEMENTARA = tempfile.mkdtemp(prefix="jejak_uji_")
os.environ["JEJAK_DB"] = os.path.join(FOLDER_SEMENTARA, "uji.db")
# Alamat Ollama dibuat mati supaya data demo langsung memakai cadangan regex (cepat)
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
# Alamat contoh, bukan alamat asli
os.environ["MODE_UJI"] = "1"
os.environ["EMAIL_PENGIRIM"] = "pengirim@example.com"

# Supaya "import app" menemukan app.py di folder induk
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
from otomasi import data  # noqa: E402

jumlah_gagal = 0


def periksa(nama, kondisi):
    """Cetak OK/GAGAL untuk satu langkah uji."""
    global jumlah_gagal
    if kondisi:
        print(f"  OK     {nama}")
    else:
        print(f"  GAGAL  {nama}")
        jumlah_gagal += 1


def harus_error(nama, fungsi, potongan_pesan):
    """Pastikan fungsi melempar ValueError yang pesannya memuat potongan_pesan."""
    try:
        fungsi()
    except ValueError as e:
        periksa(nama, potongan_pesan in str(e))
        return
    periksa(nama + " (tidak ada error)", False)


def uji_database():
    print("1. Database")
    periksa("JEJAK_DB memakai file sementara", str(app.DB_PATH).startswith(FOLDER_SEMENTARA))
    app.init_db()
    app.init_db()  # dipanggil dua kali tidak boleh error
    with app.connect() as db:
        tabel = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for nama in ["meetings", "decisions", "alerts", "confirmations", "affirmations",
                     "members", "notifications", "calendar_events", "inbox_files"]:
            periksa(f"tabel {nama} ada", nama in tabel)
        jumlah_rapat = db.execute("SELECT COUNT(*) FROM meetings").fetchone()[0]
        periksa("3 rapat demo tetap terisi", jumlah_rapat == 3)


def uji_database_lama():
    print("2. Database lama (tanpa tabel otomasi) tetap bisa dipakai")
    path_lama = os.path.join(FOLDER_SEMENTARA, "lama.db")
    db = sqlite3.connect(path_lama)
    db.execute("CREATE TABLE meetings (id TEXT PRIMARY KEY, title TEXT)")
    db.execute("INSERT INTO meetings VALUES ('x', 'Rapat lama')")
    db.commit()
    data.buat_tabel(db)
    tabel = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    periksa("tabel members ditambahkan", "members" in tabel)
    periksa("data lama masih ada", db.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 1)
    db.close()


def uji_fungsi_anggota():
    print("3. Fungsi anggota")
    with app.connect() as db:
        id_andi = data.tambah_anggota(db, "Andi", "  Pengirim+Andi@Example.com ", "Ketua")
        data.tambah_anggota(db, "Budi", "orang.lain@example.com", "")
        daftar = data.daftar_anggota(db)
        periksa("2 anggota tersimpan", len(daftar) == 2)

        andi = [a for a in daftar if a["id"] == id_andi][0]
        periksa("email disimpan huruf kecil tanpa spasi", andi["email"] == "pengirim+andi@example.com")
        periksa("alias pengirim lolos mode uji", andi["di_luar_mode_uji"] is False)
        budi = [a for a in daftar if a["name"] == "Budi"][0]
        periksa("alamat lain diberi tanda di luar mode uji", budi["di_luar_mode_uji"] is True)

        harus_error("email dobel ditolak",
                    lambda: data.tambah_anggota(db, "Andi 2", "PENGIRIM+andi@example.com"), "sudah terdaftar")
        harus_error("format email salah ditolak",
                    lambda: data.tambah_anggota(db, "Salah", "bukan-email"), "tidak valid")
        harus_error("nama kosong ditolak",
                    lambda: data.tambah_anggota(db, "  ", "x@example.com"), "Nama")

        data.ubah_aktif_anggota(db, id_andi, False)
        periksa("anggota bisa dinonaktifkan",
                db.execute("SELECT active FROM members WHERE id=?", (id_andi,)).fetchone()[0] == 0)
        data.ubah_aktif_anggota(db, id_andi, True)
        periksa("anggota bisa diaktifkan lagi",
                db.execute("SELECT active FROM members WHERE id=?", (id_andi,)).fetchone()[0] == 1)
        harus_error("ubah aktif id tidak dikenal ditolak",
                    lambda: data.ubah_aktif_anggota(db, "tidak-ada", True), "tidak ditemukan")

        for a in data.daftar_anggota(db):
            data.hapus_anggota(db, a["id"])
        periksa("semua anggota terhapus", data.daftar_anggota(db) == [])
        harus_error("hapus id tidak dikenal ditolak",
                    lambda: data.hapus_anggota(db, "tidak-ada"), "tidak ditemukan")


def panggil(alamat, data_json=None):
    """Panggil API server uji. Hasil: (kode HTTP, isi JSON)."""
    if data_json is None:
        req = urllib.request.Request(alamat)
    else:
        req = urllib.request.Request(alamat, data=json.dumps(data_json).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:
            return res.status, json.loads(res.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def uji_rute_http():
    print("4. Rute HTTP /api/members")
    server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)  # port 0 = port acak
    threading.Thread(target=server.serve_forever, daemon=True).start()
    dasar = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        kode, isi = panggil(dasar + "/api/members")
        periksa("GET daftar kosong", kode == 200 and isi["members"] == [])

        kode, isi = panggil(dasar + "/api/members", {"name": "Sari", "email": "pengirim+sari@example.com", "role": "Sekretaris"})
        periksa("POST tambah anggota", kode == 200 and len(isi["members"]) == 1)
        id_sari = isi["members"][0]["id"]

        kode, isi = panggil(dasar + "/api/members", {"name": "Sari", "email": "pengirim+sari@example.com"})
        periksa("POST email dobel -> 400 dengan pesan", kode == 400 and "sudah terdaftar" in isi["error"])

        kode, isi = panggil(dasar + "/api/members/toggle", {"id": id_sari, "active": False})
        periksa("POST toggle nonaktif", kode == 200 and isi["members"][0]["active"] == 0)

        kode, isi = panggil(dasar + "/api/members/delete", {"id": id_sari})
        periksa("POST hapus", kode == 200 and isi["members"] == [])

        kode, isi = panggil(dasar + "/api/state")
        periksa("API lama /api/state tetap jalan", kode == 200 and len(isi["meetings"]) == 3)
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    print(f"Database sementara: {app.DB_PATH}")
    try:
        uji_database()
        uji_database_lama()
        uji_fungsi_anggota()
        uji_rute_http()
    finally:
        shutil.rmtree(FOLDER_SEMENTARA, ignore_errors=True)

    print()
    if jumlah_gagal == 0:
        print("Semua uji lolos.")
    else:
        print(f"{jumlah_gagal} uji GAGAL.")
        sys.exit(1)
