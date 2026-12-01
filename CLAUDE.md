# JejakKeputusan

Pelacak keputusan rapat yang berjalan lokal. Aplikasi membaca catatan rapat (`.txt`, `.md`, `.docx`),
mengekstrak keputusan dengan model Ollama lokal, membandingkan setiap keputusan dengan keputusan
sebelumnya, lalu menyimpan hasilnya di SQLite. Proyek tugas mata kuliah Infrastruktur dan Platform
Cerdas (Magister ITB).

Basis kode ini dibuat oleh rekan satu kelompok. Pengembang sekarang **melanjutkan** kode ini
dengan menambahkan **otomasi**: email blast, Google Calendar, dan pemrosesan otomatis dari folder.

## Tentang pengembang

- Pengembang masih pemula. Setiap selesai membuat atau mengubah file, jelaskan singkat dalam
  Bahasa Indonesia: apa isinya dan kenapa dibuat begitu.
- Utamakan kode yang sederhana dan mudah dibaca. Kode baru **tidak** perlu dipadatkan seperti
  `app.py` dan `static/` yang lama: tulis rapi, satu pernyataan per baris, dengan komentar singkat
  di bagian penting (kode ini akan dipresentasikan).
- Tampilan, prompt, status, dan pesan error memakai **Bahasa Indonesia**, konsisten dengan yang sudah ada.

## Aturan proyek (wajib)

1. **AI berjalan lokal** lewat Ollama. Tidak boleh memakai API berbayar atau layanan AI online.
   Pengecualian khusus otomasi: **Gmail SMTP** dan **Google Calendar API** boleh dipakai,
   **hanya untuk mengirim notifikasi**.
2. **Jangan merombak kode lama tanpa diminta.** Fitur otomasi ditulis di folder `otomasi/` dan
   file statis baru. Perubahan pada `app.py`, `static/index.html`, `static/app.js` dibatasi
   pada titik sambung (import, rute API baru, tombol/tempat baru). Sebutkan setiap baris lama
   yang diubah.
3. **Library:** kode inti tetap memakai standard library Python saja. Library tambahan yang
   sudah disetujui hanya untuk Google Calendar (lihat Teknologi). Library ini **opsional**:
   kalau belum terpasang, aplikasi tetap jalan dan tombol kalender menampilkan petunjuk.
   Tanyakan dulu sebelum menambah library lain.
4. Laptop: Windows 11, Intel i5-1235U, RAM 24 GB, tanpa GPU khusus. Model `qwen3:4b` berjalan di
   CPU dan lambat. Pada panggilan LLM baru, matikan thinking (`"think": false`) dan pakai
   `temperature` 0. Uji dengan data kecil.
5. **Agen tidak pernah mengganti atau menghapus keputusan.** Perubahan status hanya lewat tombol
   konfirmasi. Fungsi otomasi juga tidak boleh mengubah status keputusan.
6. **Rahasia tidak boleh masuk kode atau Git.** App Password Gmail ada di `.env`;
   `credentials.json` dan `token.json` ada di folder `rahasia/`. Keduanya masuk `.gitignore`.
   Jangan pernah mencetak nilai rahasia ke terminal, log, atau tampilan.
7. **Tidak ada pengiriman tanpa persetujuan.** Email dan undangan kalender hanya dikirim setelah
   pengguna melihat pratinjau dan menekan tombol kirim. Pemantau folder dan agen tidak pernah
   mengirim apa pun.
8. **Mode uji aktif secara default** (`MODE_UJI=1`): pengiriman hanya boleh ke `EMAIL_PENGIRIM`
   dan variasi `+alias`-nya (mis. `nama+andi@gmail.com`). Alamat lain ditolak dengan pesan jelas.
9. Kerjakan **satu tahap per sesi** (lihat `PANDUAN_PROMPT_OTOMASI.md`). Susun rencana dulu, tunggu
   persetujuan, baru menulis kode. Jangan mengerjakan tahap berikutnya tanpa diminta.
10. Semua perintah `python` dan `pip` dijalankan di environment Conda **base**. Jangan membuat
    virtual environment lain.

## Menjalankan

```powershell
conda activate base
$env:OLLAMA_MODEL="qwen3:4b"     # default di kode adalah qwen2.5:7b
python app.py                    # buka http://127.0.0.1:7860
```

- Variabel lingkungan lama: `OLLAMA_URL` (default `http://localhost:11434`), `OLLAMA_MODEL`,
  `PORT` (7860), `JEJAK_DB` (default `data/jejakkeputusan.db`).
- Ollama opsional: setiap panggilan LLM punya cadangan regex/leksikal.
- Reset data demo: hentikan aplikasi, hapus `data/jejakkeputusan.db`, jalankan lagi.
  `init_db()` membuat ulang tabel dan mengisi 3 rapat demo.
- `JEJAK_DB` dibaca **saat `app.py` di-import**. Script uji harus mengisi `os.environ["JEJAK_DB"]`
  ke file sementara **sebelum** `import app`, supaya database asli tidak tersentuh.

## Arsitektur yang sudah ada (jangan diubah tanpa diminta)

Seluruh backend ada di `app.py`: `http.server.ThreadingHTTPServer` dengan `Handler` buatan sendiri,
tanpa framework. Frontend `static/` adalah satu halaman tanpa dependensi (JS dan CSS dipadatkan).

**API lama:**
- `GET /api/state` → `api_state()`: rapat, keputusan (selain Penegasan), peringatan terbuka,
  konfirmasi tertunda, dan laporan per topik. Frontend menggambar ulang semuanya dari data ini.
- `POST /api/process` (multipart: `file`, `title`, `date`) → `process_upload()`.
- `POST /api/resolve` `{id, action: new|old|false}` → `resolve_alert()`.
- `POST /api/confirm` `{id, action: confirm|...}` → `resolve_confirmation()`.
- Path lain → file dari `static/` (ada cek path traversal; MIME hanya html/css/js).

**Alur agen (6 tools):** `baca_catatan` → `ekstrak_keputusan` → untuk setiap keputusan
(`process_decisions`): `cari_keputusan_lama` → `cek_kontradiksi` (kandidat teratas) →
`simpan_keputusan` → `buat_laporan`.

**Tabel lama:** `meetings`, `decisions`, `alerts`, `confirmations`, `affirmations`.
ID berupa teks `uuid4().hex` (data demo: `d1a`, `demo-1`, dst). Tidak ada migrasi: skema memakai
`CREATE TABLE IF NOT EXISTS` di `init_db()`.

**Status keputusan:**

| Label | Status keputusan baru | Efek |
|---|---|---|
| `Baru` | `Aktif` | - |
| `Sama` | `Penegasan` | baris di `affirmations` |
| `Memperbarui` | `Menunggu konfirmasi` | baris di `confirmations` |
| `Bertentangan` | `Perlu dicek` (yang lama juga) | baris di `alerts` (status `Terbuka`) |

Setelah diselesaikan manusia: keputusan menjadi `Aktif` / `Digantikan` / `Ditolak`,
dan alert/confirmation menjadi `Selesai`.

## Teknologi tambahan untuk otomasi

| Kebutuhan | Teknologi |
|---|---|
| Kirim email | `smtplib` + `email` (bawaan Python), Gmail SMTP SSL port 465 + App Password |
| Membaca `.env` | pembaca sederhana buatan sendiri (bawaan Python, tanpa python-dotenv) |
| Google Calendar | `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2` (opsional, di `requirements.txt`) |
| File kalender cadangan | `.ics` ditulis manual sebagai teks |
| Pemantau folder | thread latar (`threading`) + polling `pathlib` |
| Draf pengumuman | Ollama `/api/chat` dengan `format` JSON schema, `think: false` |

## Struktur folder (setelah otomasi)

```
JejekKeputusan/
  app.py               # backend lama + rute API otomasi (titik sambung saja)
  login_google.py      # sekali jalan: login OAuth Google, membuat rahasia/token.json
  requirements.txt     # hanya library Google Calendar (opsional)
  .env                 # RAHASIA (jangan di-commit)
  .env.contoh          # contoh isi .env tanpa nilai asli
  otomasi/
    __init__.py
    pengaturan.py      # baca .env, konstanta otomasi, cek_mode_uji()
    data.py            # tabel baru + fungsi baca/tulis (menerima koneksi db dari app.py)
    pengumuman.py      # LLM menyusun draf pengumuman + data acara (BUKAN tool agen)
    surel.py           # kirim email lewat Gmail SMTP
    kalender.py        # Google Calendar (buat/ubah acara) + buat file .ics
    pemantau.py        # pemantau folder catatan_masuk
  static/
    index.html, app.js, style.css   # lama
    otomasi.js, otomasi.css         # baru: panel otomasi
  rahasia/             # RAHASIA: credentials.json, token.json
  data/
    jejakkeputusan.db
    catatan_masuk/  catatan_diproses/  catatan_gagal/
  tests/               # script uji otomasi
```

Modul di `otomasi/` **tidak boleh** meng-import `app.py` (mencegah import melingkar).
Koneksi database dan fungsi seperti `process_upload` dioper sebagai parameter.

## Otomasi

```
Peringatan/konfirmasi diselesaikan  →  muncul di "Perubahan siap diumumkan"
        │
        ▼  tombol "Umumkan"
otomasi.pengumuman.susun_pengumuman()  (LLM lokal: subjek, isi, data acara)
        │
        ▼  pratinjau yang bisa diedit (penerima ☑, subjek, isi, judul/tanggal/jam/lokasi)
        ├── "Kirim email"              → otomasi.surel.kirim_email()        → tabel notifications
        └── "Perbarui Google Calendar" → otomasi.kalender.sinkron_kalender() → notifications + calendar_events
```

**Perubahan siap diumumkan** = alert atau confirmation berstatus `Selesai` yang keputusan barunya
`Aktif` dan keputusan lamanya `Digantikan`. Tampilkan tanda kalau sudah pernah diumumkan.

### Tabel baru (nama tabel/kolom bahasa Inggris seperti tabel lama, nilai status bahasa Indonesia)

| Tabel | Kolom |
|---|---|
| `members` | `id`, `name`, `email` (unik), `role`, `active` (1/0), `created_at` |
| `notifications` | `id`, `decision_id`, `channel` (`email`/`kalender`), `recipient`, `subject`, `status` (`Terkirim`/`Gagal`), `error`, `created_at` |
| `calendar_events` | `id`, `decision_id`, `google_event_id`, `title`, `event_date`, `start_time`, `end_time`, `location`, `attendees`, `updated_at` |
| `inbox_files` | `id`, `filename`, `meeting_id`, `meeting_date`, `status` (`Diproses`/`Gagal`), `message`, `created_at` |

Dibuat dengan `CREATE TABLE IF NOT EXISTS` dari `init_db()` (memanggil fungsi di `otomasi/data.py`),
sehingga database lama tetap bisa dipakai tanpa dihapus.

### 1. Email blast (`otomasi/surel.py`)
- Gmail SMTP `smtp.gmail.com:465` (SSL), `EMAIL_PENGIRIM` + `GMAIL_APP_PASSWORD` dari `.env`.
- Penerima = anggota aktif yang dicentang + kolom email tambahan (dipisah koma), divalidasi, tanpa duplikat.
- Satu email per penerima (alamat orang lain tidak terlihat), satu koneksi SMTP untuk semua.
- Cek `notifications`: kalau keputusan + penerima pernah `Terkirim`, minta centang "Kirim ulang".
- Setiap hasil dicatat. Satu gagal tidak menghentikan yang lain. Pesan error ramah (535 = App Password salah).
- Opsi lampiran `.ics`.

### 2. Google Calendar (`otomasi/kalender.py`, `login_google.py`)
- Akun penyelenggara = akun Google pribadi pengembang (pengujian). OAuth "Desktop app".
- Login dilakukan **sekali** lewat `python login_google.py` (membuka browser, menyimpan
  `rahasia/token.json`). Server tidak pernah membuka browser login.
- Scope: `https://www.googleapis.com/auth/calendar.events`. Kalender `primary`.
- **Satu acara untuk semua orang**: anggota sebagai `attendees`, `sendUpdates="all"`.
- Kalau keputusan lama sudah punya acara di `calendar_events` → **patch acara yang sama**, lalu
  pindahkan `decision_id` ke keputusan baru. Acara terhapus manual (404/410) → buat baru.
- Tanpa jam → acara sehari penuh. Dengan jam → `dateTime` zona `Asia/Jakarta`; jam selesai kosong → +2 jam.
- Library belum terpasang / `credentials.json` / `token.json` belum ada / token kedaluwarsa
  (`invalid_grant`) → pesan petunjuk singkat, bukan traceback.

### 3. Pemantau folder (`otomasi/pemantau.py`)
- Polling `data/catatan_masuk/` setiap `INTERVAL_PANTAU_DETIK` di thread latar (daemon) yang
  dijalankan dari `__main__` di `app.py`. Bisa dinyalakan/dimatikan dari tampilan (default mati).
- Nama file: `YYYY-MM-DD_nama-rapat.txt` (`.md`/`.docx` juga). Tanggal dan judul rapat diambil
  dari nama file. Nama tidak sesuai → `catatan_gagal/` + file `.log`.
- **Satu file per giliran**, tanggal paling lama dulu. Abaikan file yang diubah < 10 detik lalu.
- Pakai `process_upload` yang sama dengan unggahan manual, dijaga **satu `threading.Lock`
  bersama** (unggahan manual dan pemantau tidak boleh berjalan bersamaan).
- Berhasil → `catatan_diproses/`; gagal → `catatan_gagal/`. Jangan menimpa file bernama sama.
- Tidak mengirim email dan tidak menyentuh kalender.

### Isi `.env` (contoh di `.env.contoh`)
```
EMAIL_PENGIRIM=alamat-gmail-anda@gmail.com
GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx
NAMA_PENGIRIM=JejakKeputusan
MODE_UJI=1
ZONA_WAKTU=Asia/Jakarta
INTERVAL_PANTAU_DETIK=30
```

### Tambahan wajib di `.gitignore`
`.env`, `rahasia/`, `data/catatan_masuk/`, `data/catatan_diproses/`, `data/catatan_gagal/`

### Tampilan
Bagian baru di bawah tiga panel lama: **"04 / OTOMASI"**, dengan tiga tab:
1. **Pengumuman**: daftar "Perubahan siap diumumkan", pratinjau, tombol kirim, riwayat notifikasi.
2. **Anggota tim**: tabel anggota, form tambah (nama, email, peran), aktif/nonaktif, hapus.
3. **Folder masuk**: saklar pemantau, tombol "Cek sekarang", riwayat `inbox_files`.

Pakai variabel warna yang sudah ada di `style.css` (`--green`, `--line`, `--paper`, dst) supaya
tampilan menyatu. Saat pemantau aktif, `otomasi.js` memuat ulang data setiap 15 detik.

## Data uji

3 rapat demo (seed): Rapat 1 (3 Nov) acara 13 Desember, katering A; Rapat 2 (10 Nov) publikasi
1 Desember, dekorasi Rp5 juta; Rapat 3 (24 Nov) acara 20 Desember, katering A tetap, dekorasi
Rp7 juta menggantikan Rapat 2.

Anggota tim fiktif memakai alias Gmail pengembang (`nama+andi@gmail.com`, `nama+sari@gmail.com`,
...). Alamat asli hanya ada di `.env`, tidak ditulis di kode atau file uji.

## Git

Kode ini hasil clone dari repo rekan. Kerjakan otomasi di branch **`otomasi`**, bukan `main`.
Jangan `git push` tanpa diminta. Sebelum commit, pastikan `git status` tidak menampilkan `.env`
atau `rahasia/`.

## Di luar cakupan

Perekam suara, banyak tim/login, deployment ke server, pengiriman otomatis tanpa pratinjau,
WhatsApp/Telegram, sinkron kalender dua arah, dan perbaikan logika agen lama (embedding,
aturan angka, kandidat teratas). Jangan dibuat kecuali diminta.
