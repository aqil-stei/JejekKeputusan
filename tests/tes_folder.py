"""Uji pemantau folder catatan_masuk.

Jalankan dari folder proyek:  python tests/tes_folder.py

Memakai folder dan database SEMENTARA: data/ asli tidak tersentuh.
Ollama sengaja dimatikan supaya cepat (agen memakai cadangan regex).
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

# ---------- Persiapan: WAJIB sebelum "import app" ----------
FOLDER_SEMENTARA = Path(tempfile.mkdtemp(prefix="jejak_uji_"))
os.environ["JEJAK_DB"] = str(FOLDER_SEMENTARA / "uji.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
from otomasi import data, pemantau  # noqa: E402

app.OLLAMA_URL = "http://127.0.0.1:9"

# Arahkan pemantau ke folder sementara
MASUK = FOLDER_SEMENTARA / "catatan_masuk"
DIPROSES = FOLDER_SEMENTARA / "catatan_diproses"
GAGAL = FOLDER_SEMENTARA / "catatan_gagal"
pemantau.FOLDER_MASUK = MASUK
pemantau.FOLDER_DIPROSES = DIPROSES
pemantau.FOLDER_GAGAL = GAGAL

CATATAN = (
    "Agenda 1: Lokasi\n"
    "Disepakati lokasi acara di Aula Barat.\n"
    "Agenda 2: Konsumsi\n"
    "Diputuskan konsumsi tetap menggunakan Katering A.\n"
)

jumlah_gagal = 0


def periksa(nama, kondisi):
    global jumlah_gagal
    print(f"  {'OK   ' if kondisi else 'GAGAL'}  {nama}")
    if not kondisi:
        jumlah_gagal += 1


def taruh(nama, isi=CATATAN, umur_detik=60):
    """Buat file di catatan_masuk. umur_detik: seolah sudah diubah sekian detik lalu."""
    MASUK.mkdir(parents=True, exist_ok=True)
    path = MASUK / nama
    path.write_text(isi, encoding="utf-8")
    lalu = time.time() - umur_detik
    os.utime(path, (lalu, lalu))
    return path


def proses():
    """Satu giliran pemantau, memakai process_upload asli dan kunci bersama dari app.py."""
    return pemantau.proses_satu(app.process_upload, app.KUNCI_PROSES, app.connect)


def isi_folder(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


def uji_nama_file():
    print("1. Membaca nama file")
    periksa("nama benar", pemantau.baca_nama_file("2026-12-01_rapat-panitia-4.txt") == ("2026-12-01", "Rapat panitia 4"))
    periksa("ekstensi huruf besar .MD", pemantau.baca_nama_file("2026-12-01_evaluasi.MD") == ("2026-12-01", "Evaluasi"))
    periksa(".docx didukung", pemantau.baca_nama_file("2026-11-03_rapat_1.docx") == ("2026-11-03", "Rapat 1"))
    periksa("tanggal tidak sah ditolak", pemantau.baca_nama_file("2026-02-31_rapat.txt") is None)
    periksa("tanpa judul ditolak", pemantau.baca_nama_file("2026-12-01_.txt") is None)
    periksa("tanpa tanggal ditolak", pemantau.baca_nama_file("catatan-tanpa-tanggal.txt") is None)
    periksa(".pdf ditolak", pemantau.baca_nama_file("2026-12-01_rapat.pdf") is None)


def uji_dua_file():
    print("2. Satu file nama benar + satu nama salah, proses_satu dipanggil dua kali")
    app.init_db()
    taruh("2026-12-01_rapat-panitia-4.txt")
    taruh("catatan-tanpa-tanggal.txt")

    hasil1 = proses()
    print(f"     giliran 1: {hasil1}")
    periksa("giliran 1 = file nama salah -> Gagal", hasil1["status"] == "Gagal" and hasil1["file"] == "catatan-tanpa-tanggal.txt")
    periksa("file nama salah ada di catatan_gagal + .log",
            isi_folder(GAGAL) == ["catatan-tanpa-tanggal.txt", "catatan-tanpa-tanggal.txt.log"])

    hasil2 = proses()
    print(f"     giliran 2: {hasil2}")
    periksa("giliran 2 = file nama benar -> Diproses", hasil2["status"] == "Diproses")
    periksa("file pindah ke catatan_diproses", isi_folder(DIPROSES) == ["2026-12-01_rapat-panitia-4.txt"])
    periksa("catatan_masuk sekarang kosong", isi_folder(MASUK) == [])

    with app.connect() as db:
        rapat = db.execute("SELECT * FROM meetings WHERE source = ?", ("2026-12-01_rapat-panitia-4.txt",)).fetchone()
        periksa("rapat baru: judul & tanggal dari nama file",
                rapat is not None and rapat["title"] == "Rapat panitia 4" and rapat["meeting_date"] == "2026-12-01")
        riwayat = data.daftar_inbox(db)
        periksa("inbox_files mencatat 2 baris", len(riwayat) == 2)
        berhasil = [r for r in riwayat if r["status"] == "Diproses"][0]
        periksa("inbox_files menyimpan meeting_id yang benar", berhasil["meeting_id"] == rapat["id"])
        print(f"     pesan: {berhasil['message']}")

    hasil3 = proses()
    periksa("giliran 3 = kosong", hasil3["status"] == "kosong")


def uji_aturan_lain():
    print("3. Aturan lain")
    # Tidak menimpa file bernama sama
    taruh("2026-12-01_rapat-panitia-4.txt")
    proses()
    periksa("nama sama tidak ditimpa (_2)",
            isi_folder(DIPROSES) == ["2026-12-01_rapat-panitia-4.txt", "2026-12-01_rapat-panitia-4_2.txt"])

    # File yang baru diubah (< 10 detik) belum diambil
    taruh("2026-12-02_rapat-baru.txt", umur_detik=0)
    periksa("file baru (< 10 detik) diabaikan", proses()["status"] == "kosong")
    os.remove(MASUK / "2026-12-02_rapat-baru.txt")

    # Urutan: tanggal paling lama dulu
    taruh("2026-12-05_rapat-b.txt")
    taruh("2026-11-28_rapat-a.txt")
    periksa("tanggal paling lama dulu", [p.name for p in pemantau.daftar_antrean()][0] == "2026-11-28_rapat-a.txt")

    # Kunci sedang dipegang (unggahan manual berjalan) -> sibuk, file tetap di tempat
    app.KUNCI_PROSES.acquire()
    try:
        periksa("kunci dipegang -> pemantau 'sibuk'", proses()["status"] == "sibuk")
        periksa("file tetap di catatan_masuk", len(isi_folder(MASUK)) == 2)

        # Sisi unggahan manual: menunggu kunci, lalu menyerah dengan pesan jelas
        app.BATAS_TUNGGU_KUNCI = 0.2
        try:
            app.process_upload_terkunci("x.txt", b"Disepakati sesuatu.", "", "")
            periksa("unggahan manual menunggu kunci", False)
        except ValueError as e:
            periksa(f"unggahan manual ditolak saat kunci dipegang ({e})", True)
    finally:
        app.KUNCI_PROSES.release()
        app.BATAS_TUNGGU_KUNCI = 300

    proses()
    proses()
    periksa("setelah kunci dilepas, kedua file diproses", isi_folder(MASUK) == [])

    # Isi tanpa keputusan -> process_upload gagal -> catatan_gagal + .log
    taruh("2026-12-03_rapat-kosong.txt", isi="Halo semua.\n")
    hasil = proses()
    periksa(f"catatan tanpa keputusan -> Gagal ({hasil['pesan']})", hasil["status"] == "Gagal")
    periksa("file gagal + .log ada di catatan_gagal",
            "2026-12-03_rapat-kosong.txt" in isi_folder(GAGAL) and "2026-12-03_rapat-kosong.txt.log" in isi_folder(GAGAL))
    periksa("tidak tertinggal di catatan_diproses", "2026-12-03_rapat-kosong.txt" not in isi_folder(DIPROSES))

    # Pemantau tidak mengirim apa pun
    with app.connect() as db:
        jumlah = db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    periksa("tabel notifications tetap kosong (tidak ada email/kalender)", jumlah == 0)


def uji_rute_http():
    print("4. Rute HTTP /api/inbox")
    server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    dasar = f"http://127.0.0.1:{server.server_address[1]}"

    def panggil(alamat, isi=None):
        req = urllib.request.Request(dasar + alamat, data=None if isi is None else json.dumps(isi).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())

    try:
        hasil = panggil("/api/inbox")
        periksa("GET status: saklar default mati", hasil["status"]["aktif"] is False)
        periksa("GET riwayat terisi", len(hasil["files"]) >= 5)
        periksa("saklar bisa dinyalakan", panggil("/api/inbox/toggle", {"aktif": True})["status"]["aktif"] is True)
        periksa("saklar bisa dimatikan", panggil("/api/inbox/toggle", {"aktif": False})["status"]["aktif"] is False)
        periksa("Cek sekarang (folder kosong) -> kosong", panggil("/api/inbox/check", {})["hasil"]["status"] == "kosong")
    finally:
        server.shutdown()
        server.server_close()


def tampilkan_ringkasan():
    """Cetak isi ketiga folder, contoh .log, dan tabel inbox_files (sebelum dihapus)."""
    print()
    print("=== Ringkasan ===")
    for judul, folder in (("catatan_masuk", MASUK), ("catatan_diproses", DIPROSES), ("catatan_gagal", GAGAL)):
        isi = isi_folder(folder)
        print(f"{judul}/ ({len(isi)} file)")
        for nama in isi:
            print(f"   {nama}")

    print()
    for log in sorted(GAGAL.glob("*.log")):
        print(f"--- isi {log.name} (tanpa detail teknis) ---")
        for baris in log.read_text(encoding="utf-8").splitlines():
            if baris.startswith("Detail teknis"):
                break
            if baris.strip():
                print(f"   {baris}")

    print()
    print("--- tabel inbox_files (urut waktu) ---")
    with app.connect() as db:
        rows = db.execute(
            "SELECT f.filename, f.meeting_date, f.status, f.message, m.title, f.meeting_id"
            " FROM inbox_files f LEFT JOIN meetings m ON m.id = f.meeting_id ORDER BY f.rowid"
        ).fetchall()
    print(f"   {'No':<3}{'File':<34}{'Tgl rapat':<12}{'Status':<10}{'Rapat (meeting_id)':<34}Pesan")
    for i, r in enumerate(rows, 1):
        rapat = f"{r['title']} ({r['meeting_id'][:8]}…)" if r["meeting_id"] else "-"
        print(f"   {i:<3}{r['filename']:<34}{r['meeting_date'] or '-':<12}{r['status']:<10}{rapat:<34}{r['message']}")


if __name__ == "__main__":
    try:
        uji_nama_file()
        uji_dua_file()
        uji_aturan_lain()
        uji_rute_http()
        tampilkan_ringkasan()
    finally:
        shutil.rmtree(FOLDER_SEMENTARA, ignore_errors=True)

    print()
    if jumlah_gagal == 0:
        print("Semua uji lolos.")
    else:
        print(f"{jumlah_gagal} uji GAGAL.")
        sys.exit(1)
