"""Mengirim email pengumuman lewat Gmail SMTP (SSL, port 465).

Hanya dipanggil dari rute POST /api/announce/email, yaitu setelah pengguna
melihat pratinjau dan menekan tombol "Kirim email".
App Password TIDAK PERNAH dicetak, dicatat, atau dikirim ke tampilan.
"""
import re
import smtplib
import socket
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from otomasi import data
from otomasi.pengaturan import (
    EMAIL_PENGIRIM, NAMA_PENGIRIM, SMTP_HOST, SMTP_PORT,
    ambil_app_password, cek_mode_uji, cek_pengaturan_email,
)

BATAS_WAKTU_SMTP = 30  # detik


def kumpulkan_penerima(db, anggota_ids, email_tambahan):
    """Gabungkan email anggota aktif yang dicentang + kolom email tambahan.

    Alamat anggota diambil dari database (bukan dari browser).
    Hasil: list alamat huruf kecil tanpa duplikat. Format salah tetap diteruskan
    supaya dilaporkan dengan jelas oleh kirim_email().
    """
    penerima = []

    for anggota_id in anggota_ids or []:
        row = db.execute(
            "SELECT email FROM members WHERE id = ? AND active = 1", (anggota_id,)
        ).fetchone()
        if row:
            penerima.append(row["email"])

    # Email tambahan dipisah koma, titik koma, atau baris baru
    for alamat in re.split(r"[,;\n]+", email_tambahan or ""):
        if alamat.strip():
            penerima.append(alamat)

    hasil = []
    for alamat in penerima:
        alamat = alamat.strip().lower()
        if alamat and alamat not in hasil:
            hasil.append(alamat)
    return hasil


def _pesan_error_smtp(exc):
    """Ubah error SMTP menjadi pesan ramah. Sengaja tidak memakai str(exc)."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return ("Login Gmail ditolak (535). Periksa GMAIL_APP_PASSWORD di .env: "
                "harus App Password 16 huruf, bukan password biasa.")
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "Alamat ditolak oleh server Gmail."
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return "Koneksi ke Gmail terputus sebelum email ini terkirim."
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return f"Waktu habis saat menghubungi {SMTP_HOST}. Periksa koneksi internet."
    if isinstance(exc, smtplib.SMTPException):
        return "Server Gmail menolak email ini."
    if isinstance(exc, (socket.gaierror, ConnectionError, OSError)):
        return f"Tidak bisa terhubung ke {SMTP_HOST}. Periksa koneksi internet."
    return "Email gagal dikirim karena kesalahan tak terduga."


def _buat_pesan(penerima, subjek, isi, lampiran_ics):
    """Satu email untuk satu penerima (alamat orang lain tidak terlihat)."""
    pesan = EmailMessage()
    pesan["From"] = formataddr((NAMA_PENGIRIM, EMAIL_PENGIRIM))
    pesan["To"] = penerima
    pesan["Subject"] = subjek
    pesan["Date"] = formatdate(localtime=True)
    pesan["Message-ID"] = make_msgid(domain=EMAIL_PENGIRIM.split("@")[-1])
    pesan.set_content(isi)

    if lampiran_ics:
        if isinstance(lampiran_ics, str):
            lampiran_ics = lampiran_ics.encode("utf-8")
        pesan.add_attachment(lampiran_ics, maintype="text", subtype="calendar",
                             filename="undangan.ics")
    return pesan


def kirim_email(daftar_penerima, subjek, isi, decision_id, db, lampiran_ics=None, kirim_ulang=False):
    """Kirim satu email per penerima lewat satu koneksi SMTP.

    Hasil: {"terkirim": [alamat...], "gagal": [{"email", "pesan"}...]}
    Setiap hasil dicatat di tabel notifications. Satu gagal tidak menghentikan yang lain.
    """
    # ---- Pemeriksaan awal: kalau gagal, tidak ada yang dikirim ----
    masalah = cek_pengaturan_email()
    if masalah:
        raise ValueError(" ".join(masalah))

    subjek = " ".join((subjek or "").split())[:150]  # satu baris saja
    isi = (isi or "").strip()
    if not subjek:
        raise ValueError("Subjek email wajib diisi.")
    if not isi:
        raise ValueError("Isi email wajib diisi.")
    if not daftar_penerima:
        raise ValueError("Pilih minimal satu penerima.")

    # Pernah terkirim? Harus ada centang "Kirim ulang" (dicek di server)
    pernah = [p for p in daftar_penerima if data.sudah_pernah_dikirim(db, decision_id, p)]
    if pernah and not kirim_ulang:
        raise ValueError("Sudah pernah dikirim ke: " + ", ".join(pernah)
                         + ". Centang \"Kirim ulang\" untuk mengirim lagi.")

    terkirim = []
    gagal = []

    def catat(alamat, status, error=""):
        data.catat_notifikasi(db, decision_id, "email", alamat, subjek, status, error)
        db.commit()  # langsung simpan, supaya catatan tidak hilang
        if status == "Terkirim":
            terkirim.append(alamat)
        else:
            gagal.append({"email": alamat, "pesan": error})

    # ---- Saring dengan mode uji ----
    boleh_kirim = []
    for alamat in daftar_penerima:
        boleh, alasan = cek_mode_uji(alamat)
        if boleh:
            boleh_kirim.append(alamat)
        else:
            catat(alamat, "Gagal", alasan)

    if not boleh_kirim:
        return {"terkirim": terkirim, "gagal": gagal}

    # ---- Satu koneksi, satu login, satu email per penerima ----
    try:
        server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=BATAS_WAKTU_SMTP)
    except Exception as exc:
        for alamat in boleh_kirim:
            catat(alamat, "Gagal", _pesan_error_smtp(exc))
        return {"terkirim": terkirim, "gagal": gagal}

    try:
        try:
            server.login(EMAIL_PENGIRIM, ambil_app_password())
        except Exception as exc:
            for alamat in boleh_kirim:
                catat(alamat, "Gagal", _pesan_error_smtp(exc))
            return {"terkirim": terkirim, "gagal": gagal}

        koneksi_putus = False
        for alamat in boleh_kirim:
            if koneksi_putus:
                catat(alamat, "Gagal", "Tidak dikirim karena koneksi ke Gmail terputus.")
                continue
            try:
                server.send_message(_buat_pesan(alamat, subjek, isi, lampiran_ics))
                catat(alamat, "Terkirim")
            except Exception as exc:
                catat(alamat, "Gagal", _pesan_error_smtp(exc))
                # Error jaringan (bukan penolakan satu alamat) = koneksi tidak bisa dipakai lagi.
                # Catatan: semua SMTPException juga turunan OSError, jadi dibedakan di sini.
                if isinstance(exc, smtplib.SMTPServerDisconnected) or \
                        (isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException)):
                    koneksi_putus = True
    finally:
        try:
            server.quit()
        except Exception:
            pass

    return {"terkirim": terkirim, "gagal": gagal}
