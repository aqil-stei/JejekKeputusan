"""Pengaturan otomasi: membaca .env, konstanta, dan pemeriksaan mode uji.

Aturan penting: nilai rahasia (App Password) TIDAK PERNAH dicetak.
Pesan error hanya menyebut NAMA kunci, bukan isinya.
"""
import os
import re
from pathlib import Path

# Folder utama proyek (satu tingkat di atas folder otomasi/)
ROOT = Path(__file__).resolve().parent.parent
FILE_ENV = ROOT / ".env"

# Nilai contoh dari .env.contoh. Kalau masih sama, berarti .env belum diisi.
NILAI_CONTOH = {
    "EMAIL_PENGIRIM": "alamat-gmail-anda@gmail.com",
    "GMAIL_APP_PASSWORD": "xxxx xxxx xxxx xxxx",
}


def baca_env(path=FILE_ENV):
    """Baca file .env sederhana (KEY=VALUE per baris) menjadi dict.

    Baris kosong dan baris yang diawali '#' dilewati.
    Kalau file tidak ada, hasilnya dict kosong (tidak error).
    """
    hasil = {}
    path = Path(path)
    if not path.exists():
        return hasil

    for baris in path.read_text(encoding="utf-8-sig").splitlines():
        baris = baris.strip()
        if not baris or baris.startswith("#") or "=" not in baris:
            continue
        kunci, nilai = baris.split("=", 1)
        kunci = kunci.strip()
        nilai = nilai.strip()
        # Buang tanda kutip di ujung, mis. NAMA="Jejak Keputusan"
        if len(nilai) >= 2 and nilai[0] == nilai[-1] and nilai[0] in "\"'":
            nilai = nilai[1:-1]
        hasil[kunci] = nilai
    return hasil


# Isi .env dibaca sekali saat modul di-import
_ENV = baca_env()


def ambil(kunci, bawaan=""):
    """Ambil pengaturan: os.environ didahulukan, lalu .env, lalu nilai bawaan.

    os.environ didahulukan supaya script uji bisa mengganti nilai
    tanpa menyentuh file .env asli.
    """
    if kunci in os.environ:
        return os.environ[kunci].strip()
    return _ENV.get(kunci, bawaan).strip()


# ---------- Konstanta otomasi ----------

EMAIL_PENGIRIM = ambil("EMAIL_PENGIRIM").lower()
NAMA_PENGIRIM = ambil("NAMA_PENGIRIM", "JejakKeputusan")
MODE_UJI = ambil("MODE_UJI", "1") != "0"          # default: aktif
ZONA_WAKTU = ambil("ZONA_WAKTU", "Asia/Jakarta")

try:
    INTERVAL_PANTAU_DETIK = int(ambil("INTERVAL_PANTAU_DETIK", "30"))
except ValueError:
    INTERVAL_PANTAU_DETIK = 30

# Gmail SMTP dengan SSL
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

# Folder rahasia (credentials.json dan token.json Google)
FOLDER_RAHASIA = ROOT / "rahasia"
FILE_CREDENTIALS = FOLDER_RAHASIA / "credentials.json"
FILE_TOKEN = FOLDER_RAHASIA / "token.json"

# Izin Google yang diminta: hanya mengelola acara kalender (bukan seluruh akun)
SCOPE_KALENDER = ["https://www.googleapis.com/auth/calendar.events"]

# Folder pemantau catatan (dibuat nanti di Tahap 4)
FOLDER_MASUK = ROOT / "data" / "catatan_masuk"
FOLDER_DIPROSES = ROOT / "data" / "catatan_diproses"
FOLDER_GAGAL = ROOT / "data" / "catatan_gagal"


def ambil_app_password():
    """Ambil App Password Gmail hanya saat akan dipakai.

    Sengaja tidak disimpan sebagai konstanta supaya tidak ikut tercetak.
    """
    return ambil("GMAIL_APP_PASSWORD")


# ---------- Pemeriksaan ----------

POLA_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[a-zA-Z]{2,}$")


def email_valid(email):
    """True kalau format email masuk akal (pemeriksaan sederhana)."""
    return bool(POLA_EMAIL.match((email or "").strip()))


def cek_mode_uji(email):
    """Periksa apakah email boleh menjadi penerima.

    Hasil: (True, "") kalau boleh, atau (False, pesan) kalau ditolak.
    Saat MODE_UJI aktif, hanya EMAIL_PENGIRIM dan variasi +alias-nya yang boleh,
    mis. nama+andi@gmail.com untuk pengirim nama@gmail.com.
    """
    email = (email or "").strip().lower()
    if not email_valid(email):
        return False, f"Format email tidak valid: {email or '(kosong)'}"

    if not MODE_UJI:
        return True, ""

    if not EMAIL_PENGIRIM or EMAIL_PENGIRIM == NILAI_CONTOH["EMAIL_PENGIRIM"]:
        return False, "Mode uji aktif, tetapi EMAIL_PENGIRIM di .env belum diisi."

    # Pisahkan bagian lokal dan domain, lalu buang bagian +alias
    lokal, domain = email.split("@", 1)
    lokal_dasar = lokal.split("+", 1)[0]
    pengirim_lokal, pengirim_domain = EMAIL_PENGIRIM.split("@", 1)

    if lokal_dasar == pengirim_lokal and domain == pengirim_domain:
        return True, ""
    return False, (f"Mode uji aktif: {email} ditolak. Email hanya boleh dikirim ke "
                   "alamat pengirim atau variasi +alias-nya.")


def cek_pengaturan_email():
    """Kembalikan daftar masalah pengaturan email (list kosong = siap).

    Hanya menyebut NAMA kunci, tidak pernah menampilkan isinya.
    """
    masalah = []
    if not FILE_ENV.exists():
        masalah.append("File .env belum ada. Salin .env.contoh menjadi .env lalu isi.")

    for kunci in ["EMAIL_PENGIRIM", "GMAIL_APP_PASSWORD"]:
        nilai = ambil(kunci)
        if not nilai or nilai == NILAI_CONTOH[kunci]:
            masalah.append(f"{kunci} di .env belum diisi.")

    if EMAIL_PENGIRIM and not email_valid(EMAIL_PENGIRIM):
        masalah.append("EMAIL_PENGIRIM di .env formatnya tidak valid.")
    return masalah
