"""Google Calendar (buat/perbarui acara) dan file .ics cadangan.

- Library Google di-import DI DALAM fungsi, jadi aplikasi tetap jalan walau
  library belum terpasang (tombol kalender hanya menampilkan petunjuk).
- Server tidak pernah membuka browser login. Login hanya lewat login_google.py.
- Hanya dipanggil dari tombol "Perbarui Google Calendar" setelah pratinjau.
"""
import re
from datetime import date, datetime, time, timedelta, timezone

from otomasi import data
from otomasi.pengaturan import (
    FILE_CREDENTIALS, FILE_TOKEN, SCOPE_KALENDER, ZONA_WAKTU, cek_mode_uji,
)

KALENDER = "primary"
DURASI_BAWAAN = timedelta(hours=2)  # jam selesai kosong -> jam mulai + 2 jam
POLA_JAM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


# =====================================================================
# Validasi data acara (dipakai Google Calendar dan .ics)
# =====================================================================

def validasi_acara(acara):
    """Periksa ulang data acara dari pratinjau (bisa sudah diedit pengguna).

    Hasil: dict rapi berisi juga 'mulai' dan 'selesai':
      - acara sehari penuh: date (selesai = hari berikutnya, aturan Google/iCalendar)
      - acara berjam: datetime tanpa zona (zona = ZONA_WAKTU)
    """
    acara = acara or {}
    if not acara.get("ada_acara"):
        raise ValueError("Centang \"Ada acara\" dan isi data acara terlebih dahulu.")

    judul = " ".join(str(acara.get("judul") or "").split())[:150]
    if not judul:
        raise ValueError("Judul acara wajib diisi.")

    try:
        tanggal = date.fromisoformat(str(acara.get("tanggal") or "").strip())
    except ValueError:
        raise ValueError("Tanggal acara tidak valid. Gunakan format YYYY-MM-DD.")

    jam_mulai = str(acara.get("jam_mulai") or "").strip()
    jam_selesai = str(acara.get("jam_selesai") or "").strip()
    lokasi = " ".join(str(acara.get("lokasi") or "").split())[:200]

    hasil = {
        "judul": judul,
        "tanggal": tanggal.isoformat(),
        "jam_mulai": "",
        "jam_selesai": "",
        "lokasi": lokasi,
    }

    # Tanpa jam -> acara sehari penuh
    if not jam_mulai:
        hasil["sehari_penuh"] = True
        hasil["mulai"] = tanggal
        hasil["selesai"] = tanggal + timedelta(days=1)
        return hasil

    if not POLA_JAM.match(jam_mulai):
        raise ValueError("Jam mulai tidak valid. Gunakan format HH:MM.")
    mulai = datetime.combine(tanggal, time.fromisoformat(jam_mulai))

    if jam_selesai:
        if not POLA_JAM.match(jam_selesai):
            raise ValueError("Jam selesai tidak valid. Gunakan format HH:MM.")
        selesai = datetime.combine(tanggal, time.fromisoformat(jam_selesai))
        if selesai <= mulai:
            raise ValueError("Jam selesai harus setelah jam mulai.")
    else:
        selesai = mulai + DURASI_BAWAAN  # boleh lewat tengah malam

    hasil["sehari_penuh"] = False
    hasil["jam_mulai"] = mulai.strftime("%H:%M")
    hasil["jam_selesai"] = selesai.strftime("%H:%M")
    hasil["mulai"] = mulai
    hasil["selesai"] = selesai
    return hasil


# =====================================================================
# Google Calendar
# =====================================================================

def ambil_layanan():
    """Siapkan layanan Google Calendar dari rahasia/token.json.

    Hasil: (layanan, None) kalau siap, atau (None, pesan_petunjuk) kalau belum.
    Token yang kedaluwarsa diperbarui otomatis dengan refresh_token.
    """
    try:
        import httplib2
        from google.auth.exceptions import RefreshError
        from google.oauth2.credentials import Credentials
        from google_auth_httplib2 import Request
        from googleapiclient.discovery import build
    except ImportError:
        return None, "Library Google Calendar belum terpasang. Jalankan: pip install -r requirements.txt"

    if not FILE_CREDENTIALS.exists():
        return None, "File rahasia/credentials.json belum ada. Lihat Persiapan manual B di panduan."
    if not FILE_TOKEN.exists():
        return None, "Belum login Google. Jalankan sekali di terminal: python login_google.py"

    pesan_login_ulang = ("Izin Google kedaluwarsa atau dicabut. Hapus rahasia/token.json, "
                         "lalu jalankan lagi: python login_google.py")
    try:
        kredensial = Credentials.from_authorized_user_file(str(FILE_TOKEN), SCOPE_KALENDER)
    except (ValueError, KeyError):
        return None, "File rahasia/token.json rusak. " + pesan_login_ulang

    if not kredensial.valid:
        if not (kredensial.expired and kredensial.refresh_token):
            return None, pesan_login_ulang
        try:
            kredensial.refresh(Request(httplib2.Http(timeout=30)))
        except RefreshError:
            # Biasanya invalid_grant: izin app "Testing" habis setelah ~7 hari
            return None, pesan_login_ulang
        except Exception:
            return None, "Tidak bisa terhubung ke Google untuk memperbarui izin. Periksa koneksi internet."
        # Simpan token yang sudah diperbarui (isinya tidak pernah dicetak)
        FILE_TOKEN.write_text(kredensial.to_json(), encoding="utf-8")

    # cache_discovery=False: tidak perlu cache; dokumen API sudah ikut dalam library
    layanan = build("calendar", "v3", credentials=kredensial, cache_discovery=False)
    return layanan, None


def _kode_http(exc):
    """Ambil kode status dari HttpError (None kalau bukan HttpError)."""
    try:
        from googleapiclient.errors import HttpError
    except ImportError:
        return None
    if isinstance(exc, HttpError):
        return exc.status_code
    return None


def _pesan_error_google(exc):
    """Ubah error Google menjadi pesan ramah. Sengaja tidak memakai str(exc)."""
    kode = _kode_http(exc)
    if kode in (401, 403):
        return ("Akses Google Calendar ditolak. Pastikan Google Calendar API aktif di project, "
                "lalu login ulang: python login_google.py")
    if kode == 400:
        return "Data acara ditolak Google. Periksa tanggal, jam, dan alamat peserta."
    if kode == 429 or (kode and kode >= 500):
        return "Google Calendar sedang sibuk. Coba lagi beberapa saat lagi."
    if kode:
        return f"Google Calendar menolak permintaan (kode {kode})."
    if type(exc).__name__ == "RefreshError":
        return "Izin Google kedaluwarsa. Hapus rahasia/token.json lalu jalankan: python login_google.py"
    return "Tidak bisa terhubung ke Google Calendar. Periksa koneksi internet."


def _waktu_google(nilai, sehari_penuh, untuk_patch):
    """Bentuk start/end untuk Google Calendar.

    Saat patch, bidang yang tidak dipakai dikirim None (null) supaya terhapus.
    Tanpa ini, mengubah acara berjam menjadi sehari penuh akan bertabrakan.
    """
    if sehari_penuh:
        hasil = {"date": nilai.isoformat()}
        if untuk_patch:
            hasil["dateTime"] = None
            hasil["timeZone"] = None
    else:
        hasil = {"dateTime": nilai.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": ZONA_WAKTU}
        if untuk_patch:
            hasil["date"] = None
    return hasil


def _isi_acara(acara, peserta, keterangan, decision_id, untuk_patch):
    """Susun body acara untuk events().insert / events().patch."""
    return {
        "summary": acara["judul"],
        "location": acara["lokasi"],
        "description": keterangan,
        "start": _waktu_google(acara["mulai"], acara["sehari_penuh"], untuk_patch),
        "end": _waktu_google(acara["selesai"], acara["sehari_penuh"], untuk_patch),
        "attendees": [{"email": alamat} for alamat in peserta],
        # Penanda acara buatan JejakKeputusan (dipakai juga oleh tes_kalender.py --hapus)
        "extendedProperties": {"private": {"jejakkeputusan": "1", "decision_id": decision_id}},
    }


def keterangan_keputusan(db, decision_id):
    """Teks deskripsi acara/ics: isi keputusan + rapat tempat diputuskan."""
    row = db.execute(
        "SELECT d.text, m.title, m.meeting_date FROM decisions d JOIN meetings m ON m.id = d.meeting_id"
        " WHERE d.id = ?",
        (decision_id,),
    ).fetchone()
    if not row:
        return "Dikirim lewat JejakKeputusan."
    return (f"Keputusan: {row['text']}\n"
            f"Diputuskan di {row['title']} ({row['meeting_date']}).\n"
            "Dikirim lewat JejakKeputusan.")


def sinkron_kalender(db, decision_id_baru, decision_id_lama, acara, peserta):
    """Buat atau perbarui SATU acara Google Calendar untuk semua peserta.

    - Kalau keputusan baru/lama sudah punya acara di calendar_events -> patch acara itu,
      lalu decision_id dipindah ke keputusan baru.
    - Kalau belum ada, atau acaranya sudah dihapus manual -> insert acara baru.
    Hasil: {aksi, link, google_event_id, peserta, gagal}
    """
    acara = validasi_acara(acara)
    if not peserta:
        raise ValueError("Pilih minimal satu peserta.")

    # Saring dengan mode uji: yang ditolak dikeluarkan dari daftar peserta
    lolos = []
    gagal = []
    for alamat in peserta:
        boleh, alasan = cek_mode_uji(alamat)
        if boleh:
            lolos.append(alamat)
        else:
            gagal.append({"email": alamat, "pesan": alasan})
    if not lolos:
        raise ValueError("Tidak ada peserta yang lolos mode uji. " + gagal[0]["pesan"])

    layanan, petunjuk = ambil_layanan()
    if petunjuk:
        raise ValueError(petunjuk)

    keterangan = keterangan_keputusan(db, decision_id_baru)
    baris = data.cari_acara_kalender(db, [decision_id_baru, decision_id_lama])
    acara_google = layanan.events()

    def catat_semua(status_lolos, pesan_lolos=""):
        for alamat in lolos:
            data.catat_notifikasi(db, decision_id_baru, "kalender", alamat, acara["judul"],
                                  status_lolos, pesan_lolos)
        for g in gagal:
            data.catat_notifikasi(db, decision_id_baru, "kalender", g["email"], acara["judul"],
                                  "Gagal", g["pesan"])
        db.commit()

    try:
        hasil = None
        aksi = "dibuat"

        if baris:
            # Cek dulu: acara yang dihapus manual tetap dikembalikan get() dengan
            # status "cancelled" (bukan 404), jadi keduanya dianggap "sudah dihapus".
            masih_ada = True
            try:
                lama = acara_google.get(calendarId=KALENDER, eventId=baris["google_event_id"]).execute()
                if lama.get("status") == "cancelled":
                    masih_ada = False
            except Exception as exc:
                if _kode_http(exc) in (404, 410):
                    masih_ada = False
                else:
                    raise

            if masih_ada:
                # PATCH: ubah acara yang sama (id tetap), kirim pembaruan ke peserta
                hasil = acara_google.patch(
                    calendarId=KALENDER,
                    eventId=baris["google_event_id"],
                    body=_isi_acara(acara, lolos, keterangan, decision_id_baru, untuk_patch=True),
                    sendUpdates="all",
                ).execute()
                aksi = "diperbarui"
            else:
                aksi = "dibuat ulang"

        if hasil is None:
            # INSERT: buat acara baru, kirim undangan ke peserta
            hasil = acara_google.insert(
                calendarId=KALENDER,
                body=_isi_acara(acara, lolos, keterangan, decision_id_baru, untuk_patch=False),
                sendUpdates="all",
            ).execute()
    except Exception as exc:
        pesan = _pesan_error_google(exc)
        catat_semua("Gagal", pesan)
        raise ValueError(pesan)

    # Simpan/pindahkan baris calendar_events ke keputusan baru
    data.simpan_acara_kalender(
        db, baris["id"] if baris else None, decision_id_baru, hasil["id"], acara, lolos,
    )
    catat_semua("Terkirim")

    return {
        "aksi": aksi,
        "link": hasil.get("htmlLink", ""),
        "google_event_id": hasil["id"],
        "peserta": lolos,
        "gagal": gagal,
    }


# =====================================================================
# File .ics (cadangan tanpa Google, bisa dilampirkan ke email)
# =====================================================================

def _zona_waktu():
    """Zona waktu acara. Cadangan UTC+7 kalau database zona waktu tidak ada."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(ZONA_WAKTU)
    except Exception:
        return timezone(timedelta(hours=7))


def _escape_ics(teks):
    """Escape karakter khusus iCalendar: \\ ; , dan baris baru."""
    teks = str(teks or "")
    teks = teks.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return teks.replace("\r\n", "\\n").replace("\n", "\\n")


def _lipat_baris(baris):
    """Lipat baris lebih dari 75 byte (aturan iCalendar). Lanjutan diawali spasi."""
    hasil = []
    sekarang = ""
    panjang = 0
    for huruf in baris:
        ukuran = len(huruf.encode("utf-8"))
        batas = 75 if not hasil else 74  # baris lanjutan punya 1 spasi di depan
        if panjang + ukuran > batas:
            hasil.append(sekarang)
            sekarang = ""
            panjang = 0
        sekarang += huruf
        panjang += ukuran
    hasil.append(sekarang)
    return "\r\n ".join(hasil)


def uid_acara(db, decision_id):
    """UID .ics yang tetap sama sepanjang rantai perubahan, plus nomor urutnya."""
    akar, langkah = data.akar_keputusan(db, decision_id)
    return f"jejak-{akar}@jejakkeputusan", langkah


def buat_ics(acara, uid, urutan=0, deskripsi=""):
    """Teks file .ics sederhana untuk satu acara.

    urutan (SEQUENCE) naik setiap kali acara berubah, supaya aplikasi kalender
    memperbarui acara yang sama (UID sama), bukan membuat acara kedua.
    """
    acara = validasi_acara(acara)
    sekarang = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    if acara["sehari_penuh"]:
        mulai = "DTSTART;VALUE=DATE:" + acara["mulai"].strftime("%Y%m%d")
        selesai = "DTEND;VALUE=DATE:" + acara["selesai"].strftime("%Y%m%d")
    else:
        # Ubah ke UTC (akhiran Z) supaya tidak perlu blok VTIMEZONE
        zona = _zona_waktu()
        mulai_utc = acara["mulai"].replace(tzinfo=zona).astimezone(timezone.utc)
        selesai_utc = acara["selesai"].replace(tzinfo=zona).astimezone(timezone.utc)
        mulai = "DTSTART:" + mulai_utc.strftime("%Y%m%dT%H%M%SZ")
        selesai = "DTEND:" + selesai_utc.strftime("%Y%m%dT%H%M%SZ")

    baris = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//JejakKeputusan//Pengumuman//ID",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        "UID:" + uid,
        "DTSTAMP:" + sekarang,
        "SEQUENCE:" + str(int(urutan)),
        mulai,
        selesai,
        "SUMMARY:" + _escape_ics(acara["judul"]),
    ]
    if acara["lokasi"]:
        baris.append("LOCATION:" + _escape_ics(acara["lokasi"]))
    if deskripsi:
        baris.append("DESCRIPTION:" + _escape_ics(deskripsi))
    baris += ["END:VEVENT", "END:VCALENDAR"]

    return "\r\n".join(_lipat_baris(b) for b in baris) + "\r\n"
