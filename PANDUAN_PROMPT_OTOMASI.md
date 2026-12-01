# Panduan Prompt Claude Code: Otomasi JejakKeputusan

Melanjutkan kode rekan (`JejekKeputusan`) dengan tiga otomasi:

1. **Email blast** ke anggota tim setelah perubahan keputusan diselesaikan.
2. **Google Calendar**: satu acara, semua anggota jadi tamu, diperbarui kalau tanggal berubah.
3. **Pemantau folder**: catatan yang ditaruh di folder diproses agen secara otomatis.

Selama pengujian semuanya memakai **akun Google pribadi kamu**. Anggota tim fiktif memakai alias
Gmail (`namakamu+andi@gmail.com`), jadi semua email dan undangan tetap masuk ke inbox kamu sendiri.

Setiap tahap: **Prompt Rencana → Prompt Kerjakan → Prompt Uji dan Jelaskan → Cek manual + commit**,
lalu ketik `/clear` di Claude Code sebelum tahap berikutnya.

```
Tahap 0  Persiapan: branch otomasi, jalankan app dengan qwen3:4b, pasang CLAUDE.md baru
Tahap 1  Fondasi: pengaturan + .env, tabel baru, panel Otomasi + tab Anggota tim
   ↓  Persiapan manual A: App Password Gmail
Tahap 2  Perubahan siap diumumkan + draf pengumuman (LLM) + kirim email
   ↓  Persiapan manual B: Google Cloud + credentials.json
Tahap 3  Google Calendar: login sekali, buat/ubah acara, file .ics
Tahap 4  Pemantau folder catatan_masuk
Tahap 5  Uji ujung ke ujung
```

---

## Tahap 0: Persiapan (manual, di terminal)

Buka folder `JejekKeputusan` di Antigravity, lalu di terminal:

**0.1 Buat branch sendiri** supaya `main` milik rekan tidak berubah:

```powershell
cd "C:\Users\HYPE-R T\Documents\Coding\infrra-jejakkeputusan\JejekKeputusan"
git status
git checkout -b otomasi
```

**0.2 Coba jalankan aplikasi rekan dengan model kamu:**

```powershell
conda activate base
$env:OLLAMA_MODEL="qwen3:4b"
python app.py
```

Buka http://127.0.0.1:7860. Harus terlihat 3 rapat demo, daftar keputusan, dan peringatan
"tanggal acara". Coba klik **Yang baru berlaku** pada peringatan itu. Hentikan dengan `Ctrl+C`.

Kalau ingin data demo kembali bersih: hentikan app, hapus `data\jejakkeputusan.db`, jalankan lagi.

**0.3 Pasang `CLAUDE.md` baru** (sudah diletakkan di folder ini, menggantikan versi bahasa
Inggris dari rekan; versi lama tetap ada di riwayat Git). Commit:

```powershell
git add CLAUDE.md PANDUAN_PROMPT_OTOMASI.md
git commit -m "docs: rencana otomasi di CLAUDE.md"
```

**0.4 Jalankan Claude Code** di terminal folder ini (`claude`), lalu mulai Tahap 1.

---

## Tahap 1: Fondasi otomasi

### Prompt Rencana

```text
Baca CLAUDE.md sampai habis, lalu baca app.py, static/index.html, dan static/app.js.
Jelaskan dulu dengan bahasa sederhana (maks. 10 poin) bagaimana aplikasi ini bekerja
dari unggah catatan sampai peringatan diselesaikan, supaya saya yakin kamu paham kodenya.

Lalu susun rencana Tahap 1: Fondasi otomasi. JANGAN menulis kode dulu. Rencana mencakup:
1. otomasi/__init__.py dan otomasi/pengaturan.py: pembaca .env sederhana (tanpa library),
   konstanta (MODE_UJI, ZONA_WAKTU, SMTP, folder rahasia/catatan_masuk/diproses/gagal,
   INTERVAL_PANTAU_DETIK), fungsi cek_mode_uji(email), dan fungsi yang memberi pesan jelas
   kalau .env belum diisi. Nilai rahasia tidak boleh pernah dicetak.
2. .env.contoh, tambahan .gitignore, dan requirements.txt berisi library Google Calendar
   (belum dipakai di tahap ini).
3. otomasi/data.py: membuat tabel members, notifications, calendar_events, inbox_files
   (CREATE TABLE IF NOT EXISTS) dan fungsi anggota: tambah, daftar, ubah aktif, hapus.
   Fungsi menerima koneksi db sebagai parameter dan tidak meng-import app.py.
4. app.py: titik sambung saja. init_db() memanggil pembuat tabel baru; rute
   GET /api/members, POST /api/members, POST /api/members/toggle, POST /api/members/delete.
   Tambahkan MIME untuk file lain kalau dibutuhkan. Sebutkan baris lama yang diubah.
5. Tampilan: bagian "04 / OTOMASI" di bawah tiga panel lama, dengan tab Pengumuman
   (kosong dulu), Anggota tim (berfungsi), Folder masuk (kosong dulu). Kode baru di
   static/otomasi.js dan static/otomasi.css, ditulis rapi (tidak dipadatkan), memakai
   variabel warna dari style.css. Di index.html cukup tambah wadah dan tag link/script.
6. tests/tes_anggota.py yang memakai database sementara (isi JEJAK_DB sebelum import app).

Tuliskan rencana per file dengan alasan singkat, lalu tunggu persetujuan saya.
```

### Prompt Kerjakan

```text
Rencananya sudah oke. Silakan kerjakan Tahap 1 sesuai rencana.
Pastikan database lama (data/jejakkeputusan.db) tetap bisa dibuka tanpa dihapus, dan
tampilan tiga panel lama tidak berubah. Setelah selesai, jelaskan singkat setiap perubahan per file.
```

### Prompt Uji dan Jelaskan

```text
Jalankan tests/tes_anggota.py. Uji juga cek_mode_uji dengan alamat contoh (bukan alamat
asli saya): alamat pengirim, alamat +alias, dan alamat orang lain (harus ditolak).
Tunjukkan hasilnya dan jelaskan dengan bahasa sederhana.
Terakhir jalankan `git status` dan pastikan .env tidak terdeteksi.
```

### Cek manual

- [ ] Salin `.env.contoh` menjadi `.env`, isi `EMAIL_PENGIRIM` dengan Gmail kamu
      (App Password diisi nanti di Persiapan A)
- [ ] `python app.py` → tiga panel lama masih normal, di bawahnya muncul **04 / OTOMASI**
- [ ] Tab **Anggota tim**: tambah 3 anggota alias, misalnya
      `namakamu+andi@gmail.com`, `namakamu+sari@gmail.com`, `namakamu+budi@gmail.com`
- [ ] Email dobel dan email salah format ditolak; nonaktifkan dan hapus berfungsi
- [ ] Refresh halaman → anggota tetap ada
- [ ] `git status` **tidak** menampilkan `.env`

```powershell
git add .
git commit -m "Otomasi tahap 1: fondasi, tabel baru, tab Anggota tim"
```

---

## Persiapan manual A: App Password Gmail (sekali saja, ±5 menit)

Gmail tidak mengizinkan aplikasi login dengan password biasa. Kita pakai **App Password**:
password khusus 16 huruf untuk satu aplikasi, yang bisa dicabut kapan saja.

1. Buka **myaccount.google.com → Security (Keamanan)**.
2. Pastikan **2-Step Verification (Verifikasi 2 Langkah)** sudah **aktif**.
   Menu App Password tidak muncul kalau ini belum aktif.
3. Buka **myaccount.google.com/apppasswords** (atau cari "App passwords" di pengaturan akun).
4. Isi nama aplikasi `JejakKeputusan` → **Create**.
5. Salin 16 huruf yang muncul ke `.env`:
   ```
   GMAIL_APP_PASSWORD=abcd efgh ijkl mnop
   ```
6. Jangan tempel password ini ke chat Claude Code, dokumen, atau screenshot.

---

## Tahap 2: Perubahan siap diumumkan + draf + email

### Prompt Rencana

```text
Baca CLAUDE.md bagian "Otomasi" poin 1 (Email blast) dan "Perubahan siap diumumkan",
lalu baca app.py, otomasi/, dan static/otomasi.js. Kita mulai Tahap 2. JANGAN menulis kode
dulu. Susun rencana untuk:

1. otomasi/data.py: fungsi daftar_perubahan(db) = alert/confirmation berstatus Selesai yang
   keputusan barunya Aktif dan keputusan lamanya Digantikan, lengkap dengan teks, topik, judul
   dan tanggal rapat keduanya, plus tanda sudah/belum pernah diumumkan. Juga fungsi
   catat_notifikasi, sudah_pernah_dikirim, daftar_notifikasi.
2. otomasi/pengumuman.py, susun_pengumuman(perubahan): panggil Ollama /api/chat langsung
   (urllib, OLLAMA_URL dan OLLAMA_MODEL dari environment seperti app.py) dengan format JSON
   schema, "think": false, temperature 0. Hasil: subjek, isi email (singkat, sopan,
   Bahasa Indonesia: apa yang berubah, dari apa menjadi apa, keputusan rapat tanggal berapa),
   dan data acara {ada_acara, judul, tanggal YYYY-MM-DD, jam_mulai, jam_selesai, lokasi}.
   Kode memvalidasi data acara; tahun diambil dari tanggal rapat (kalau tanggal acara jatuh
   sebelum tanggal rapat, tambah satu tahun). Kalau Ollama tidak tersedia, buat draf
   sederhana dari template agar tetap bisa dipakai. Ini BUKAN tool agen.
3. otomasi/surel.py, kirim_email(daftar_penerima, subjek, isi, decision_id, db, lampiran_ics=None):
   Gmail SMTP SSL 465, cek_mode_uji per penerima, satu email per penerima dengan satu
   koneksi, catat setiap hasil, pesan error ramah, kembalikan {terkirim, gagal}.
4. app.py: rute GET /api/changes, POST /api/announce/draft, POST /api/announce/email,
   GET /api/notifications. Hanya titik sambung.
5. Tab Pengumuman di static/otomasi.js: daftar perubahan dengan tombol "Umumkan", pratinjau
   yang bisa diedit (centang anggota aktif, kolom email tambahan, subjek, isi, data acara),
   tombol "Kirim email", peringatan + centang "Kirim ulang" bila pernah terkirim, hasil kirim,
   dan tabel riwayat notifikasi. Tampilkan status "LLM sedang menyusun draf…" karena lambat.
6. tests/tes_pengumuman.py (draf untuk perubahan 13 Des → 20 Des, tanpa kirim) dan
   tests/tes_email.py (kirim SATU email uji ke EMAIL_PENGIRIM saja).

Email TIDAK boleh terkirim tanpa tombol "Kirim email". Tulis rencana per file, lalu tunggu
persetujuan saya.
```

### Prompt Kerjakan

```text
Rencananya sudah oke. Silakan kerjakan Tahap 2 sesuai rencana.
Ingat: password tidak boleh dicetak atau ditampilkan. Setelah selesai, jelaskan alur dari
tombol "Umumkan" sampai email terkirim, dan sebutkan baris lama di app.py yang diubah.
```

### Prompt Uji dan Jelaskan

```text
Jalankan tests/tes_pengumuman.py dengan OLLAMA_MODEL=qwen3:4b. Tunjukkan draf dan data
acara setelah divalidasi, serta waktu prosesnya. Lalu jalankan tests/tes_email.py untuk
mengirim satu email uji ke alamat saya sendiri. Kalau gagal, jelaskan penyebabnya dengan
bahasa sederhana lalu perbaiki.
```

### Cek manual

- [ ] Inbox Gmail kamu menerima email dari `tes_email.py`
- [ ] Di aplikasi: klik **Yang baru berlaku** pada peringatan tanggal acara dan
      **Setujui penggantian** pada dekorasi → keduanya muncul di **Perubahan siap diumumkan**
- [ ] Klik **Umumkan** pada tanggal acara → draf menyebut 13 Desember → 20 Desember,
      data acara berisi tanggal `2026-12-20`
- [ ] Centang 3 anggota alias → **Kirim email** → 3 email masuk, masing-masing hanya satu penerima
- [ ] Kirim lagi → muncul peringatan "sudah pernah dikirim"
- [ ] Email orang lain di kolom tambahan → ditolak karena **mode uji**

```powershell
git status
git add .
git commit -m "Otomasi tahap 2: draf pengumuman dan email blast"
```

---

## Persiapan manual B: Google Calendar API (sekali saja, ±15 menit)

Dengan akun Google pribadi kamu, di **console.cloud.google.com**. Gratis.

1. **Buat project:** menu project kiri atas → **New Project** → nama `jejakkeputusan` → **Create**.
   Pastikan project ini yang aktif.
2. **Aktifkan API:** **APIs & Services → Library** → cari **Google Calendar API** → **Enable**.
3. **Layar persetujuan OAuth:** menu **Google Auth Platform** (di tampilan lama:
   **APIs & Services → OAuth consent screen**) → **Get started**:
   App name `JejakKeputusan`, support email = Gmail kamu, Audience **External**,
   contact email = Gmail kamu → setujui → **Create**.
4. **Test user:** bagian **Audience → Test users → Add users** → Gmail kamu → **Save**.
   Biarkan status app tetap **Testing**.
5. **OAuth client:** bagian **Clients → Create client** → type **Desktop app** →
   nama `jejakkeputusan-desktop` → **Create**.
6. **Unduh JSON**-nya, ganti nama menjadi `credentials.json`, simpan di
   `JejekKeputusan\rahasia\credentials.json`.
7. Pasang library: `pip install -r requirements.txt` (di Conda base).

Catatan:
- Saat login muncul **"Google hasn't verified this app"**: normal untuk app Testing milik
  sendiri, klik **Continue**.
- Selama status Testing, izin login berlaku sekitar **7 hari**. Kalau muncul `invalid_grant`,
  hapus `rahasia\token.json` lalu jalankan `python login_google.py` lagi.

---

## Tahap 3: Google Calendar

### Prompt Rencana

```text
Baca CLAUDE.md bagian "Otomasi" poin 2 (Google Calendar), lalu baca otomasi/ dan
static/otomasi.js. Kita mulai Tahap 3. JANGAN menulis kode dulu. Susun rencana untuk:

1. login_google.py: login OAuth Desktop sekali jalan (InstalledAppFlow.run_local_server),
   simpan rahasia/token.json, cetak "Berhasil login" tanpa menampilkan token.
2. otomasi/kalender.py:
   - ambil_layanan(): pakai token.json, refresh otomatis; kalau library belum terpasang,
     credentials/token belum ada, atau invalid_grant → kembalikan pesan petunjuk;
   - sinkron_kalender(db, decision_id_baru, decision_id_lama, acara, peserta):
     cek_mode_uji semua peserta; kalau keputusan lama punya baris di calendar_events →
     events().patch acara yang sama (sendUpdates="all") lalu pindahkan decision_id;
     kalau belum → events().insert di kalender primary dengan attendees (sendUpdates="all");
     404/410 → buat baru; sehari penuh bila tanpa jam, dateTime Asia/Jakarta bila ada jam
     (jam selesai kosong → +2 jam); catat ke notifications (channel kalender); kembalikan htmlLink;
   - buat_ics(acara, decision_id): teks .ics sederhana dengan UID tetap per acara.
3. app.py: rute POST /api/announce/calendar dan GET /api/announce/ics?decision_id=...
   (Content-Type text/calendar, unduhan bernama acara.ics).
4. Tab Pengumuman: tombol "Perbarui Google Calendar", "Unduh .ics", centang
   "Lampirkan .ics ke email", tampilkan link acara.
5. tests/tes_kalender.py: buat acara uji besok dengan peserta alias saya, ubah ke lusa,
   pastikan google_event_id sama, cetak link. Opsi --hapus untuk menghapus acara uji itu saja.

Tulis rencana per file, lalu tunggu persetujuan saya.
```

### Prompt Kerjakan

```text
Rencananya sudah oke. Silakan kerjakan Tahap 3 sesuai rencana. Cek dokumentasi resmi
google-api-python-client dan google-auth-oauthlib versi yang terpasang untuk cara login dan
parameter events().insert / events().patch. Setelah selesai, jelaskan beda insert dan patch
dengan bahasa sederhana.
```

### Prompt Uji dan Jelaskan

```text
Saya akan menjalankan `python login_google.py` sendiri dan login di browser.
Setelah itu jalankan tests/tes_kalender.py. Tunjukkan id acara saat dibuat, id setelah
diubah (harus sama), dan link-nya. Lalu buat contoh file .ics dan tunjukkan isinya.
Kalau gagal, jelaskan penyebabnya lalu perbaiki.
```

### Cek manual

- [ ] `python login_google.py` → layar "Google hasn't verified this app" → **Continue** →
      izinkan → muncul `rahasia\token.json`
- [ ] Acara uji muncul di Google Calendar, lalu **pindah** ke lusa (tidak jadi dua acara)
- [ ] Inbox menerima undangan untuk alias, lalu "Updated invitation"
- [ ] Di aplikasi: **Umumkan** tanggal acara → **Perbarui Google Calendar** → acara 20 Desember muncul
- [ ] File `.ics` hasil unduhan bisa dibuka di aplikasi kalender
- [ ] `python tests\tes_kalender.py --hapus` membersihkan acara uji
- [ ] `git status` **tidak** menampilkan `rahasia/`

```powershell
git add .
git commit -m "Otomasi tahap 3: sinkron Google Calendar dan file .ics"
```

---

## Tahap 4: Pemantau folder

### Prompt Rencana

```text
Baca CLAUDE.md bagian "Otomasi" poin 3 (Pemantau folder), lalu baca app.py (terutama
process_upload dan __main__), otomasi/, dan static/otomasi.js. Kita mulai Tahap 4.
JANGAN menulis kode dulu. Susun rencana untuk:

1. otomasi/pemantau.py:
   - baca_nama_file(nama) → (tanggal, judul) dari YYYY-MM-DD_nama-rapat.ext, atau None;
   - daftar_antrean() → file .txt/.md/.docx di catatan_masuk, urut tanggal, abaikan file
     yang diubah < 10 detik lalu;
   - proses_satu(proses_fn, kunci, db_fn) → proses SATU file dengan process_upload yang
     dioper dari app.py; berhasil → catatan_diproses, gagal → catatan_gagal + .log;
     catat ke inbox_files; jangan menimpa file bernama sama;
   - thread latar (daemon) yang memanggil proses_satu setiap INTERVAL_PANTAU_DETIK
     selama saklar aktif; fungsi nyalakan/matikan/status.
2. app.py: satu threading.Lock bersama untuk unggahan manual (/api/process) dan pemantau;
   jalankan thread pemantau di __main__ (saklar default mati); rute GET /api/inbox,
   POST /api/inbox/toggle, POST /api/inbox/check.
3. Tab Folder masuk: saklar "Pantau folder otomatis", tombol "Cek sekarang", status,
   riwayat inbox_files; saat saklar aktif, muat ulang /api/state setiap 15 detik supaya
   tiga panel lama ikut terbarui.
4. tests/tes_folder.py: folder dan database sementara, satu file nama benar + satu nama
   salah, panggil proses_satu dua kali, cek file pindah ke folder yang benar.

Pemantau TIDAK mengirim email dan TIDAK menyentuh kalender. Tulis rencana per file, lalu
tunggu persetujuan saya.
```

### Prompt Kerjakan

```text
Rencananya sudah oke. Silakan kerjakan Tahap 4 sesuai rencana. Setelah selesai, jelaskan
alur dari file ditaruh di folder sampai muncul di tampilan, dan kenapa perlu Lock.
```

### Prompt Uji dan Jelaskan

```text
Jalankan tests/tes_folder.py dan tunjukkan file mana yang diproses, mana yang gagal dan
kenapa, serta isi tabel inbox_files. Jelaskan dengan bahasa sederhana.
```

### Cek manual

- [ ] Hapus `data\jejakkeputusan.db`, jalankan app (data demo terisi lagi)
- [ ] Buat file `data\catatan_masuk\2026-12-01_rapat-panitia-4.txt` berisi:
      ```
      # Agenda 1: Waktu acara
      Disepakati acara diadakan pada 21 Desember.
      ```
- [ ] Nyalakan **Pantau folder otomatis** → dalam ±30 detik (+ waktu LLM) file pindah ke
      `catatan_diproses\`, rapat baru muncul di Riwayat rapat
- [ ] File `catatan-baru.txt` (tanpa tanggal) pindah ke `catatan_gagal\` bersama `.log`
- [ ] Tidak ada email atau undangan yang terkirim selama proses ini

```powershell
git add .
git commit -m "Otomasi tahap 4: pemantau folder catatan_masuk"
```

---

## Tahap 5: Uji ujung ke ujung

### Prompt Kerjakan

```text
Kita masuk Tahap 5: uji otomasi ujung ke ujung. Buat tests/UJI_OTOMASI.md berisi langkah
uji manual dan tabel hasil, lalu pandu saya menjalankannya satu per satu:

1. Hapus database, jalankan app (3 rapat demo terisi), tambahkan ulang 3 anggota alias.
2. Selesaikan peringatan tanggal acara (Yang baru berlaku) → Umumkan → Kirim email ke
   3 alias → Perbarui Google Calendar (acara 20 Desember).
3. Taruh catatan Rapat 4 (1 Des, acara 21 Desember) di catatan_masuk dengan pemantau aktif.
4. Selesaikan peringatan baru → Umumkan → Kirim email → Perbarui Google Calendar.
   Pastikan acara di Google Calendar BERPINDAH ke 21 Desember (tetap satu acara).
5. Catat waktu setiap langkah, jumlah email, dan link acara di tabel hasil.
```

### Prompt Jelaskan untuk presentasi

```text
Buatkan ringkasan 1 halaman untuk presentasi: tiga otomasi, jenis pemicunya
(event / jadwal / file), di mana manusia tetap memegang keputusan, bagian yang ditambahkan
ke kode rekan (dan yang tidak diubah), serta cara rahasia dijaga. Gunakan bahasa sederhana.
```

### Cek manual

- [ ] Inbox berisi email pengumuman dan undangan kalender untuk alias
- [ ] Setelah Rapat 4 hanya ada **satu** acara di Google Calendar, tanggal 21 Desember
- [ ] Riwayat notifikasi lengkap, tidak ada kiriman dobel
- [ ] `git status` bersih dari `.env` dan `rahasia/`

```powershell
git add .
git commit -m "Otomasi tahap 5: uji ujung ke ujung"
```

---

## Setelah pengujian: kirim ke orang sungguhan

1. Ubah `MODE_UJI=0` di `.env`.
2. Isi tab **Anggota tim** dengan email asli (dengan persetujuan mereka).
3. Selama app Google Cloud masih **Testing**, kamu tetap bisa mengundang siapa pun sebagai
   tamu. Test user hanya dibutuhkan untuk akun yang **login**, yaitu akun kamu.
4. Gmail pribadi punya batas kirim harian (sekitar 500 penerima per hari), cukup untuk panitia.
5. Kalau ingin menggabungkan ke `main` milik rekan, diskusikan dulu dengan rekanmu.

---

## Kalau ada masalah

**Error saat menjalankan kode:**

```text
Saat menjalankan [nama file / tombol], muncul error berikut:
[tempel seluruh pesan error]
Jelaskan penyebabnya dengan bahasa sederhana, lalu perbaiki tanpa mengubah logika agen lama.
```

**Email gagal dengan error 535 (`Username and Password not accepted`):**

```text
Pengiriman email gagal dengan error 535. Periksa (tanpa menampilkan isi password) apakah
.env terbaca, apakah spasi di App Password terbaca benar, dan apakah EMAIL_PENGIRIM sama
dengan akun pemilik App Password. Jelaskan lalu perbaiki.
```

**Kalender `invalid_grant`:** hapus `rahasia\token.json`, jalankan `python login_google.py` lagi.

**Kalender `access_denied`:** Gmail kamu belum ditambahkan sebagai **Test user** (Persiapan B langkah 4).

**Draf pengumuman tanggalnya salah:**

```text
Draf pengumuman untuk keputusan [isi keputusan] menghasilkan tanggal [X], seharusnya [Y].
Periksa prompt dan validasi tanggal di otomasi/pengumuman.py, lalu perbaiki.
```

**Pemantau folder tidak bereaksi:**

```text
File [nama file] di catatan_masuk tidak diproses setelah [X] menit. Periksa apakah thread
pemantau hidup, saklarnya aktif, nama file sesuai format, dan Lock tidak tertahan karena
error sebelumnya. Tambahkan log yang jelas di terminal lalu perbaiki.
```

**Tampilan lama berubah atau rusak:**

```text
Setelah perubahan terakhir, tampilan tiga panel lama berubah: [jelaskan]. Kembalikan
tampilan lama seperti semula; fitur otomasi cukup ada di bagian 04 / OTOMASI.
```
