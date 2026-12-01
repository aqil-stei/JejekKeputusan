"""Pemantau folder data/catatan_masuk.

Setiap INTERVAL_PANTAU_DETIK, thread latar mengambil SATU file catatan rapat,
memprosesnya dengan process_upload yang sama seperti unggahan manual, lalu
memindahkannya ke catatan_diproses (berhasil) atau catatan_gagal (gagal).

Pemantau TIDAK mengirim email dan TIDAK menyentuh kalender.
Modul ini tidak meng-import app.py: process_upload, kunci, dan koneksi db dioper sebagai parameter.
"""
import re
import threading
import time
import traceback
from collections import Counter
from datetime import date, datetime

from otomasi import data
from otomasi import pengaturan

# Folder dibaca dari pengaturan. Script uji boleh menggantinya ke folder sementara.
FOLDER_MASUK = pengaturan.FOLDER_MASUK
FOLDER_DIPROSES = pengaturan.FOLDER_DIPROSES
FOLDER_GAGAL = pengaturan.FOLDER_GAGAL

EKSTENSI_DIDUKUNG = {".txt", ".md", ".docx"}
JEDA_SALIN_DETIK = 10  # file yang diubah < 10 detik lalu mungkin masih disalin
FILE_DIABAIKAN = {"desktop.ini", "thumbs.db"}

POLA_NAMA = re.compile(r"^(\d{4}-\d{2}-\d{2})_(.+)$")


# =====================================================================
# Nama file dan antrean
# =====================================================================

def baca_nama_file(nama):
    """'2026-12-01_rapat-panitia-4.txt' -> ('2026-12-01', 'Rapat panitia 4').

    Hasil None kalau nama tidak sesuai pola atau ekstensinya tidak didukung.
    """
    dasar, titik, ekstensi = nama.rpartition(".")
    if not titik or "." + ekstensi.lower() not in EKSTENSI_DIDUKUNG:
        return None

    cocok = POLA_NAMA.match(dasar)
    if not cocok:
        return None

    try:
        tanggal = date.fromisoformat(cocok.group(1))
    except ValueError:
        return None  # mis. 2026-02-31

    judul = " ".join(re.split(r"[-_\s]+", cocok.group(2))).strip()
    if not judul:
        return None
    judul = judul[0].upper() + judul[1:]
    return tanggal.isoformat(), judul


def siapkan_folder():
    for folder in (FOLDER_MASUK, FOLDER_DIPROSES, FOLDER_GAGAL):
        folder.mkdir(parents=True, exist_ok=True)


def _diabaikan(path):
    """File tersembunyi, file sementara Word, atau file sistem Windows."""
    nama = path.name
    return nama.startswith(".") or nama.startswith("~$") or nama.lower() in FILE_DIABAIKAN


def daftar_antrean():
    """File yang siap diproses di catatan_masuk, dalam urutan giliran.

    - File bernama salah / format tidak didukung lebih dulu (langsung dipindah, tanpa LLM).
    - Sisanya urut tanggal di nama file, paling lama dulu.
    - File yang diubah kurang dari 10 detik lalu dilewati (mungkin masih disalin).
    """
    siapkan_folder()
    sekarang = time.time()
    salah = []
    benar = []

    for path in FOLDER_MASUK.iterdir():
        if not path.is_file() or _diabaikan(path):
            continue
        if sekarang - path.stat().st_mtime < JEDA_SALIN_DETIK:
            continue

        hasil = baca_nama_file(path.name)
        if hasil is None:
            salah.append(path)
        else:
            benar.append((hasil[0], path.name, path))

    salah.sort(key=lambda p: p.name)
    benar.sort()
    return salah + [item[2] for item in benar]


# =====================================================================
# Memindahkan file
# =====================================================================

def _nama_unik(folder, nama):
    """Nama di folder tujuan yang belum dipakai: rapat.txt -> rapat_2.txt -> rapat_3.txt."""
    target = folder / nama
    if not target.exists():
        return target
    dasar, titik, ekstensi = nama.rpartition(".")
    if not titik:
        dasar, ekstensi = nama, ""
    nomor = 2
    while True:
        calon = f"{dasar}_{nomor}.{ekstensi}" if ekstensi else f"{dasar}_{nomor}"
        target = folder / calon
        if not target.exists():
            return target
        nomor += 1


def _pindahkan(path, folder):
    """Pindahkan file tanpa menimpa file bernama sama. Hasil: path baru."""
    folder.mkdir(parents=True, exist_ok=True)
    target = _nama_unik(folder, path.name)
    path.rename(target)
    return target


def _tulis_log(path_gagal, pesan, detail=""):
    """Tulis <nama file>.log di sebelah file yang gagal."""
    isi = (
        f"Waktu : {datetime.now().isoformat(timespec='seconds')}\n"
        f"File  : {path_gagal.name}\n"
        f"Alasan: {pesan}\n"
    )
    if detail:
        isi += "\nDetail teknis:\n" + detail
    log = path_gagal.with_name(path_gagal.name + ".log")
    log.write_text(isi, encoding="utf-8")


# =====================================================================
# Memproses SATU file
# =====================================================================

# Status yang dibaca tampilan (diubah oleh thread pemantau)
_status = {
    "aktif": False,
    "terakhir_cek": None,
    "sedang_memproses": None,
    "hasil_terakhir": None,
}


def _catat(db_fn, nama, meeting_id, tanggal, status, pesan):
    db = db_fn()
    try:
        data.catat_inbox(db, nama, meeting_id, tanggal, status, pesan)
        db.commit()
    finally:
        db.close()


def _ringkas(hasil):
    """{'count': 3, 'events': [...]} -> '3 keputusan: 1 Baru, 1 Sama, 1 Bertentangan'"""
    hitung = Counter(e.get("label", "?") for e in hasil.get("events", []))
    rincian = ", ".join(f"{jumlah} {label}" for label, jumlah in hitung.items())
    return f"{hasil.get('count', 0)} keputusan" + (f": {rincian}" if rincian else "")


def proses_satu(proses_fn, kunci, db_fn):
    """Proses SATU file dari catatan_masuk.

    proses_fn : process_upload ASLI dari app.py (bukan versi berkunci)
    kunci     : threading.Lock bersama dengan unggahan manual
    db_fn     : fungsi connect() dari app.py
    Hasil     : {"status": kosong/sibuk/Diproses/Gagal, "file": ..., "pesan": ...}
    """
    hasil = _ambil_dan_proses(proses_fn, kunci, db_fn)
    if hasil["status"] in ("Diproses", "Gagal"):
        _status["hasil_terakhir"] = hasil  # ditampilkan di tab Folder masuk
    return hasil


def _ambil_dan_proses(proses_fn, kunci, db_fn):
    # Jangan menunggu: kalau unggahan manual sedang berjalan, coba lagi giliran berikutnya
    if not kunci.acquire(blocking=False):
        return {"status": "sibuk", "file": None,
                "pesan": "Ada catatan lain yang sedang diproses. Dicoba lagi nanti."}

    try:
        _status["terakhir_cek"] = datetime.now().isoformat(timespec="seconds")
        antrean = daftar_antrean()

        for path in antrean:
            nama = path.name
            info = baca_nama_file(nama)

            # ---- Nama salah / format tidak didukung: langsung ke catatan_gagal ----
            if info is None:
                if "." + nama.rpartition(".")[2].lower() not in EKSTENSI_DIDUKUNG:
                    pesan = "Format tidak didukung. Gunakan .txt, .md, atau .docx."
                else:
                    pesan = "Nama file tidak sesuai. Gunakan YYYY-MM-DD_nama-rapat.txt (mis. 2026-12-01_rapat-panitia-4.txt)."
                try:
                    tujuan = _pindahkan(path, FOLDER_GAGAL)
                except OSError:
                    continue  # file sedang dipakai program lain, coba file berikutnya
                _tulis_log(tujuan, pesan)
                _catat(db_fn, nama, None, None, "Gagal", pesan)
                return {"status": "Gagal", "file": nama, "pesan": pesan}

            tanggal, judul = info

            # ---- Ambil file: baca isi, lalu PINDAHKAN DULU ke catatan_diproses ----
            # Dipindah sebelum diproses supaya file tidak pernah diproses dua kali.
            try:
                isi = path.read_bytes()
                tujuan = _pindahkan(path, FOLDER_DIPROSES)
            except OSError:
                continue  # mis. masih dibuka Word, coba file berikutnya

            _status["sedang_memproses"] = nama
            try:
                hasil = proses_fn(nama, isi, tanggal, judul)
            except Exception as exc:
                # Gagal: pindahkan dari catatan_diproses ke catatan_gagal + .log
                pesan = str(exc) or type(exc).__name__
                tujuan_gagal = _pindahkan(tujuan, FOLDER_GAGAL)
                _tulis_log(tujuan_gagal, pesan, traceback.format_exc())
                _catat(db_fn, nama, None, tanggal, "Gagal", pesan)
                return {"status": "Gagal", "file": nama, "pesan": pesan}
            finally:
                _status["sedang_memproses"] = None

            # Berhasil: file tetap di catatan_diproses
            db = db_fn()
            try:
                meeting_id = data.rapat_terbaru_dari_file(db, nama)
            finally:
                db.close()
            pesan = _ringkas(hasil)
            _catat(db_fn, nama, meeting_id, tanggal, "Diproses", pesan)
            return {"status": "Diproses", "file": nama, "pesan": pesan}

        return {"status": "kosong", "file": None, "pesan": "Tidak ada file baru di folder masuk."}
    finally:
        kunci.release()


# =====================================================================
# Thread latar dan saklar
# =====================================================================

_thread = None
_bangunkan = threading.Event()


def _putaran(proses_fn, kunci, db_fn):
    """Isi thread latar: selama saklar aktif, proses satu file setiap interval."""
    while True:
        if _status["aktif"]:
            try:
                proses_satu(proses_fn, kunci, db_fn)
            except Exception as exc:
                # Jangan biarkan thread mati diam-diam
                _status["hasil_terakhir"] = {"status": "Gagal", "file": None,
                                             "pesan": f"Kesalahan pemantau: {exc}"}
        # Tunggu interval, atau bangun lebih cepat kalau saklar baru dinyalakan
        _bangunkan.wait(timeout=pengaturan.INTERVAL_PANTAU_DETIK)
        _bangunkan.clear()


def mulai_thread(proses_fn, kunci, db_fn):
    """Mulai thread pemantau (sekali saja). Saklar tetap MATI sampai dinyalakan."""
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    siapkan_folder()
    _thread = threading.Thread(target=_putaran, args=(proses_fn, kunci, db_fn),
                               name="pemantau-folder", daemon=True)
    _thread.start()


def nyalakan():
    _status["aktif"] = True
    _bangunkan.set()  # langsung cek tanpa menunggu interval


def matikan():
    _status["aktif"] = False


def status():
    """Ringkasan untuk tampilan."""
    try:
        jumlah = len(daftar_antrean())
    except OSError:
        jumlah = 0
    return {
        "aktif": _status["aktif"],
        "thread_berjalan": _thread is not None and _thread.is_alive(),
        "interval": pengaturan.INTERVAL_PANTAU_DETIK,
        "terakhir_cek": _status["terakhir_cek"],
        "sedang_memproses": _status["sedang_memproses"],
        "hasil_terakhir": _status["hasil_terakhir"],
        "jumlah_antrean": jumlah,
        "folder_masuk": str(FOLDER_MASUK),
    }
