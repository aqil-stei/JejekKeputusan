"""Tabel baru untuk otomasi dan fungsi baca/tulis data anggota tim.

Semua fungsi menerima koneksi database (db) dari app.py sebagai parameter.
Modul ini tidak meng-import app.py supaya tidak terjadi import melingkar.
Kesalahan input dilempar sebagai ValueError dengan pesan Bahasa Indonesia;
Handler di app.py otomatis mengubahnya menjadi respons 400.
"""
import uuid

from otomasi.pengaturan import cek_mode_uji, email_valid


def buat_tabel(db):
    """Buat 4 tabel otomasi kalau belum ada.

    CREATE TABLE IF NOT EXISTS membuat database lama tetap bisa dipakai
    tanpa dihapus: tabel lama tidak disentuh, hanya tabel baru yang ditambah.
    """
    db.executescript("""
    CREATE TABLE IF NOT EXISTS members (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      email TEXT NOT NULL UNIQUE,
      role TEXT NOT NULL DEFAULT '',
      active INTEGER NOT NULL DEFAULT 1,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS notifications (
      id TEXT PRIMARY KEY,
      decision_id TEXT NOT NULL REFERENCES decisions(id),
      channel TEXT NOT NULL,
      recipient TEXT NOT NULL,
      subject TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL,
      error TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS calendar_events (
      id TEXT PRIMARY KEY,
      decision_id TEXT NOT NULL REFERENCES decisions(id),
      google_event_id TEXT NOT NULL,
      title TEXT NOT NULL,
      event_date TEXT NOT NULL,
      start_time TEXT NOT NULL DEFAULT '',
      end_time TEXT NOT NULL DEFAULT '',
      location TEXT NOT NULL DEFAULT '',
      attendees TEXT NOT NULL DEFAULT '',
      updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS inbox_files (
      id TEXT PRIMARY KEY,
      filename TEXT NOT NULL,
      meeting_id TEXT REFERENCES meetings(id),
      meeting_date TEXT,
      status TEXT NOT NULL,
      message TEXT NOT NULL DEFAULT '',
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );
    """)


# ---------- Anggota tim ----------

def daftar_anggota(db):
    """Daftar semua anggota: yang aktif dulu, lalu urut nama."""
    rows = db.execute(
        "SELECT * FROM members ORDER BY active DESC, name COLLATE NOCASE"
    ).fetchall()

    anggota = []
    for row in rows:
        item = dict(row)
        # Tanda untuk tampilan: alamat ini akan ditolak saat mode uji aktif
        boleh, _ = cek_mode_uji(item["email"])
        item["di_luar_mode_uji"] = not boleh
        anggota.append(item)
    return anggota


def tambah_anggota(db, nama, email, peran=""):
    """Tambah anggota baru. Email disimpan huruf kecil dan harus unik."""
    nama = (nama or "").strip()
    email = (email or "").strip().lower()
    peran = (peran or "").strip()

    if not nama:
        raise ValueError("Nama anggota wajib diisi.")
    if not email:
        raise ValueError("Email anggota wajib diisi.")
    if not email_valid(email):
        raise ValueError(f"Format email tidak valid: {email}")

    sudah_ada = db.execute("SELECT 1 FROM members WHERE email = ?", (email,)).fetchone()
    if sudah_ada:
        raise ValueError("Email ini sudah terdaftar.")

    anggota_id = uuid.uuid4().hex
    db.execute(
        "INSERT INTO members (id, name, email, role, active) VALUES (?, ?, ?, ?, 1)",
        (anggota_id, nama[:100], email, peran[:100]),
    )
    return anggota_id


def ubah_aktif_anggota(db, anggota_id, aktif):
    """Set status aktif (True/False) secara eksplisit, bukan dibalik."""
    nilai = 1 if aktif else 0
    hasil = db.execute("UPDATE members SET active = ? WHERE id = ?", (nilai, anggota_id))
    if hasil.rowcount == 0:
        raise ValueError("Anggota tidak ditemukan.")


def hapus_anggota(db, anggota_id):
    """Hapus anggota. Riwayat notifikasi tetap utuh karena menyimpan alamat email."""
    hasil = db.execute("DELETE FROM members WHERE id = ?", (anggota_id,))
    if hasil.rowcount == 0:
        raise ValueError("Anggota tidak ditemukan.")


# ---------- Perubahan siap diumumkan ----------

# Kolom yang sama untuk peringatan (alerts) dan konfirmasi (confirmations).
# n = keputusan baru, o = keputusan lama, nm/om = rapat masing-masing.
_KOLOM_PERUBAHAN = """
    x.id, x.new_decision_id, x.old_decision_id,
    n.topic AS topic,
    n.text AS new_text, nm.title AS new_title, nm.meeting_date AS new_date,
    o.text AS old_text, om.title AS old_title, om.meeting_date AS old_date
"""

_GABUNG_PERUBAHAN = """
    JOIN decisions n ON n.id = x.new_decision_id
    JOIN meetings nm ON nm.id = n.meeting_id
    JOIN decisions o ON o.id = x.old_decision_id
    JOIN meetings om ON om.id = o.meeting_id
    WHERE x.status = 'Selesai' AND n.status = 'Aktif' AND o.status = 'Digantikan'
"""


def daftar_perubahan(db):
    """Perubahan siap diumumkan: peringatan/konfirmasi Selesai yang
    keputusan barunya Aktif dan keputusan lamanya Digantikan."""
    sql = (
        f"SELECT 'peringatan' AS sumber, {_KOLOM_PERUBAHAN} FROM alerts x {_GABUNG_PERUBAHAN}"
        " UNION ALL "
        f"SELECT 'konfirmasi' AS sumber, {_KOLOM_PERUBAHAN} FROM confirmations x {_GABUNG_PERUBAHAN}"
        " ORDER BY new_date DESC, topic"
    )

    perubahan = []
    for row in db.execute(sql).fetchall():
        item = dict(row)
        # Waktu terakhir keputusan ini terkirim (lewat saluran apa pun)
        terakhir = db.execute(
            "SELECT MAX(created_at) FROM notifications WHERE decision_id = ? AND status = 'Terkirim'",
            (item["new_decision_id"],),
        ).fetchone()[0]
        item["sudah_diumumkan"] = terakhir is not None
        item["terakhir_diumumkan"] = terakhir
        perubahan.append(item)
    return perubahan


def ambil_perubahan(db, decision_id):
    """Satu perubahan berdasarkan id keputusan baru. Dipakai server untuk validasi."""
    for item in daftar_perubahan(db):
        if item["new_decision_id"] == decision_id:
            return item
    raise ValueError("Perubahan tidak ditemukan atau belum siap diumumkan.")


# ---------- Notifikasi ----------

def catat_notifikasi(db, decision_id, channel, recipient, subject, status, error=""):
    """Catat satu hasil pengiriman (status: Terkirim / Gagal)."""
    db.execute(
        "INSERT INTO notifications (id, decision_id, channel, recipient, subject, status, error)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (uuid.uuid4().hex, decision_id, channel, recipient, subject, status, error),
    )


def sudah_pernah_dikirim(db, decision_id, recipient, channel="email"):
    """True kalau keputusan ini pernah Terkirim ke penerima ini."""
    row = db.execute(
        "SELECT 1 FROM notifications WHERE decision_id = ? AND recipient = ?"
        " AND channel = ? AND status = 'Terkirim'",
        (decision_id, recipient, channel),
    ).fetchone()
    return row is not None


def penerima_terkirim(db, decision_id, channel="email"):
    """Daftar alamat yang sudah Terkirim untuk keputusan ini."""
    rows = db.execute(
        "SELECT DISTINCT recipient FROM notifications WHERE decision_id = ?"
        " AND channel = ? AND status = 'Terkirim' ORDER BY recipient",
        (decision_id, channel),
    ).fetchall()
    return [r[0] for r in rows]


# ---------- Acara kalender ----------

def akar_keputusan(db, decision_id):
    """Telusuri rantai perubahan ke belakang (baru -> lama -> lebih lama).

    Hasil: (id keputusan paling awal, jumlah langkah).
    Dipakai untuk UID .ics yang tetap sama walau keputusannya berganti
    (13 Des -> 20 Des -> 27 Des tetap satu acara).
    """
    sekarang = decision_id
    langkah = 0
    sudah_dilihat = {decision_id}
    while True:
        row = db.execute(
            "SELECT old_decision_id FROM alerts WHERE new_decision_id = ? AND status = 'Selesai'"
            " UNION ALL "
            "SELECT old_decision_id FROM confirmations WHERE new_decision_id = ? AND status = 'Selesai'",
            (sekarang, sekarang),
        ).fetchone()
        if row is None or row[0] in sudah_dilihat:
            return sekarang, langkah
        sekarang = row[0]
        sudah_dilihat.add(sekarang)
        langkah += 1


def cari_acara_kalender(db, decision_ids):
    """Cari baris calendar_events untuk salah satu keputusan (urutan = prioritas)."""
    for decision_id in decision_ids:
        if not decision_id:
            continue
        row = db.execute(
            "SELECT * FROM calendar_events WHERE decision_id = ? ORDER BY updated_at DESC LIMIT 1",
            (decision_id,),
        ).fetchone()
        if row:
            return dict(row)
    return None


def simpan_acara_kalender(db, id_baris, decision_id, google_event_id, acara, peserta):
    """Buat atau perbarui baris calendar_events.

    Kalau id_baris diisi, baris lama diperbarui dan decision_id-nya
    dipindah ke keputusan baru. Kalau kosong, baris baru dibuat.
    """
    nilai = (
        decision_id, google_event_id, acara["judul"], acara["tanggal"],
        acara["jam_mulai"], acara["jam_selesai"], acara["lokasi"], ", ".join(peserta),
    )
    if id_baris:
        db.execute(
            "UPDATE calendar_events SET decision_id = ?, google_event_id = ?, title = ?, event_date = ?,"
            " start_time = ?, end_time = ?, location = ?, attendees = ?, updated_at = CURRENT_TIMESTAMP"
            " WHERE id = ?",
            nilai + (id_baris,),
        )
        return id_baris

    id_baru = uuid.uuid4().hex
    db.execute(
        "INSERT INTO calendar_events (decision_id, google_event_id, title, event_date,"
        " start_time, end_time, location, attendees, id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        nilai + (id_baru,),
    )
    return id_baru


# ---------- Folder masuk ----------

def catat_inbox(db, filename, meeting_id, meeting_date, status, message):
    """Catat hasil pemrosesan satu file dari folder catatan_masuk."""
    db.execute(
        "INSERT INTO inbox_files (id, filename, meeting_id, meeting_date, status, message)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (uuid.uuid4().hex, filename, meeting_id, meeting_date, status, message),
    )


def daftar_inbox(db, batas=50):
    """Riwayat folder masuk terbaru, lengkap dengan judul rapat (kalau berhasil)."""
    rows = db.execute(
        "SELECT f.*, m.title AS meeting_title FROM inbox_files f"
        " LEFT JOIN meetings m ON m.id = f.meeting_id"
        " ORDER BY f.created_at DESC, f.rowid DESC LIMIT ?",
        (batas,),
    ).fetchall()
    return [dict(r) for r in rows]


def rapat_terbaru_dari_file(db, filename):
    """ID rapat terakhir yang dibuat dari file ini.

    process_upload tidak mengembalikan ID rapat, jadi dicari lewat kolom source.
    Aman karena dipanggil selagi kunci proses masih dipegang.
    """
    row = db.execute(
        "SELECT id FROM meetings WHERE source = ? ORDER BY rowid DESC LIMIT 1", (filename,)
    ).fetchone()
    return row[0] if row else None


def daftar_notifikasi(db, batas=50):
    """Riwayat notifikasi terbaru, lengkap dengan topik keputusannya."""
    rows = db.execute(
        "SELECT nt.*, d.topic FROM notifications nt"
        " LEFT JOIN decisions d ON d.id = nt.decision_id"
        " ORDER BY nt.created_at DESC, nt.rowid DESC LIMIT ?",
        (batas,),
    ).fetchall()
    return [dict(r) for r in rows]
