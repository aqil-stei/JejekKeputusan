# Uji Otomasi Ujung ke Ujung (Tahap 5)

Tujuan: membuktikan tiga otomasi bekerja bersama dengan data demo:
**email blast**, **Google Calendar**, dan **pemantau folder**. Keputusan tetap di tangan
manusia (tombol konfirmasi), dan **tidak ada pengiriman tanpa pratinjau**.

Skenario: tanggal acara berubah dua kali, 13 Des → 20 Des (Rapat 3, data demo) → 21 Des
(Rapat 4, lewat folder). Di akhir uji, Google Calendar harus berisi **satu** acara saja,
tanggal **21 Desember**.

> Alamat di dokumen ini memakai contoh `namakamu+andi@gmail.com`. Ganti `namakamu` dengan
> nama Gmail kamu sendiri. Alamat asli tidak ditulis di file mana pun yang masuk Git.

---

## 0. Persiapan (sekali)

| # | Cek | Perintah / cara | ✓ |
|---|---|---|---|
| 0.1 | Ollama menyala dan model ada | `ollama list` menampilkan `qwen3:4b` | ☐ |
| 0.2 | `.env` terisi, `MODE_UJI=1` | buka `.env` (jangan dibagikan) | ☐ |
| 0.3 | Login Google, ada `rahasia\token.json` | `python login_google.py` → "Berhasil login" | ☐ |
| 0.4 | Bersihkan acara uji lama di Google Calendar | `python tests\tes_kalender.py --hapus` | ☐ |
| 0.5 | Kode sudah di-commit | `git status` bersih (tidak ada `.env` / `rahasia/`) | ☐ |

Semua perintah dijalankan di folder proyek, setelah `conda activate base`.

---

## Langkah 1: Database baru + anggota tim

1. Hentikan aplikasi kalau sedang berjalan (Ctrl+C di terminalnya).
2. Hapus database: `Remove-Item data\jejakkeputusan.db`
3. Jalankan aplikasi:
   ```powershell
   $env:OLLAMA_MODEL="qwen3:4b"
   python app.py
   ```
   Saat pertama jalan, data demo diisi lewat agen (±20 detik dengan LLM).
4. Buka http://127.0.0.1:7860
5. Tab **04 / OTOMASI → Anggota tim**: tambah 3 anggota:
   `Andi` – `namakamu+andi@gmail.com`, `Sari` – `namakamu+sari@gmail.com`,
   `Budi` – `namakamu+budi@gmail.com`.

**Hasil yang diharapkan**
- [ ] "RAPAT TERCATAT" = 03
- [ ] Panel 03 berisi 1 peringatan (13 Des vs 20 Des) dan 1 konfirmasi (dekorasi)
- [ ] 3 anggota aktif, tanpa tanda "di luar mode uji"

---

## Langkah 2: Umumkan perubahan 13 Des → 20 Des

1. Panel 03, peringatan tanggal acara → klik **Yang baru berlaku**.
2. Tab **Pengumuman**: muncul kartu "Waktu acara · Dari 13 Des → Menjadi 20 Des".
   Klik **Umumkan**, lalu catat lama "LLM sedang menyusun draf… X detik".
3. Periksa draf: menyebut 13 dan 20 Desember, data acara tanggal `2026-12-20`.
   Boleh edit judul (mis. "Acara Tahunan Panitia") dan lokasi.
4. Pastikan 3 alias tercentang → **Kirim email**.
5. Klik **Perbarui Google Calendar**, lalu catat link "Buka di Google Calendar".
6. Jalankan `python tests\ringkasan_uji.py` untuk mengisi tabel hasil.

**Hasil yang diharapkan**
- [ ] Hasil kirim: 3 terkirim, 0 gagal
- [ ] Inbox: 3 email pengumuman, masing-masing hanya 1 penerima
- [ ] Hasil kalender: "Acara dibuat" + link
- [ ] Inbox: 3 undangan Google Calendar untuk alias
- [ ] Google Calendar: 1 acara pada 20 Desember
- [ ] Kartu perubahan berlabel "Sudah diumumkan"

---

## Langkah 3: Rapat 4 lewat folder masuk

1. Tab **Folder masuk** → nyalakan **Pantau folder otomatis**.
2. Salin catatan contoh ke folder masuk:
   ```powershell
   Copy-Item tests\contoh\2026-12-01_rapat-panitia-4.txt data\catatan_masuk\
   ```
   Isinya: *"Disepakati acara diadakan pada 21 Desember."*
3. Tunggu tanpa menyentuh apa pun. Status menampilkan "Sedang memproses…", lalu
   riwayat berisi "Diproses". Catat waktu dari menyalin sampai "Diproses" (±1–2 menit).
4. Matikan saklar setelah selesai (supaya tidak memuat ulang terus).

**Hasil yang diharapkan**
- [ ] File pindah ke `data\catatan_diproses\`
- [ ] Riwayat folder masuk: "Diproses · 1 keputusan: 1 Bertentangan"
- [ ] Tiga panel lama ikut terbarui tanpa klik ↻: 4 rapat, peringatan baru 20 Des vs 21 Des
- [ ] Tidak ada email atau undangan baru (pemantau tidak mengirim apa pun)

---

## Langkah 4: Umumkan perubahan 20 Des → 21 Des

1. Panel 03, peringatan baru → klik **Yang baru berlaku**.
2. Tab **Pengumuman**: kartu "Dari 20 Des → Menjadi 21 Des". Kartu lama (13 → 20)
   hilang dari daftar karena keputusan 20 Des sekarang sudah digantikan.
3. **Umumkan** → periksa draf (tanggal `2026-12-21`). Pratinjau menampilkan
   *"Acara kalender sudah ada … akan memperbarui acara yang sama"*.
4. **Kirim email** ke 3 alias. Tidak ada peringatan "sudah pernah dikirim", karena ini keputusan baru.
5. **Perbarui Google Calendar** → hasil harus **"Acara diperbarui"**.
6. Buka Google Calendar, lalu jalankan `python tests\ringkasan_uji.py`.

**Hasil yang diharapkan**
- [ ] Hasil kirim: 3 terkirim, 0 gagal
- [ ] Hasil kalender: "Acara diperbarui" (bukan "dibuat")
- [ ] Link acara **sama** dengan link di langkah 2
- [ ] Google Calendar: acara **pindah** ke 21 Desember, tidak ada lagi acara di 20 Desember
- [ ] Inbox alias: "Updated invitation" / "Undangan yang diperbarui"
- [ ] `ringkasan_uji.py`: `calendar_events` hanya 1 baris, menunjuk keputusan 21 Des

---

## Langkah 5: Tabel hasil

Waktu ditulis dalam jam WIB (lihat jam di layar atau `ringkasan_uji.py`).

| Langkah | Mulai | Selesai | Durasi | Email terkirim | Undangan kalender | Link acara | Hasil | Catatan |
|---|---|---|---|---|---|---|---|---|
| 1. DB baru + anggota | 08.24 | | | – | – | – | ✅ | Data demo dibuat 08:24:02 (3 rapat, 1 peringatan, 1 konfirmasi). Anggota awalnya bukan alias (ditolak mode uji), lalu diganti 3 alias |
| 2a. Draf 13→20 (LLM) | 09.21 | 09.23 | ±2 menit | – | – | – | ✅ | Draf dari LLM |
| 2b. Kirim email | | 09.24 | 3 detik (09:24:03–09:24:06) | 3/3 | – | – | ✅ | 0 gagal. Setelah terkirim, peringatan "Sudah pernah dikirim" muncul (perilaku yang benar) |
| 2c. Google Calendar | 09.24 | 09.24 | <1 menit (tercatat 09:24:13) | – | 3/3 | Acara 20 Des (link di ringkasan_uji.py) | ✅ | "Acara dibuat", event_id `3ce3v3gid5qe5n3i5tpu136h00`, sehari penuh 2026-12-20, status confirmed |
| 3. Rapat 4 via folder | (jam salin belum dicatat) | 09.30 (tercatat 09:30:31) | | 0 | 0 | – | ✅ | "1 keputusan: 1 Bertentangan". File di catatan_diproses, catatan_gagal kosong. Rapat panitia 4 (1 Des) dibuat 09:30:29. Peringatan baru 20 Des vs 21 Des. Panel lama terbarui sendiri. Tidak ada notifikasi baru |
| 4a. Draf 20→21 (LLM) | ±10.27 | ±10.27 | 31 detik | – | – | – | ✅ | Draf dari LLM, 20 → 21 Des, tanggal 21/12/2026. Info "Acara kalender sudah ada" muncul |
| 4b. Kirim email | 10.27 | 10.28 | 10 detik di layar (tercatat 10:27:57–10:28:00) | 3/3 | – | – | ✅ | 0 gagal, tanpa peringatan "Sudah pernah dikirim" (keputusan baru) |
| 4c. Google Calendar | 10.28 | 10.28 | 5 detik (tercatat 10:28:26) | – | 3/3 | Acara 21 Des (link sama, lihat ringkasan_uji.py) | ✅ | "Acara diperbarui." event_id **sama** `3ce3v3gid5qe5n3i5tpu136h00`, link sama dengan 2c. Google: confirmed, sehari penuh 2026-12-21, 3 peserta. Kalender: 21 Des ada, 20 Des kosong, hanya 1 acara |

**Total:** email pengumuman **6** (harapan 6), undangan/pembaruan kalender **6** (harapan 6),
acara di Google Calendar **1** (harapan **1**, tanggal 21 Des). ✅

---

## Cek akhir

- [x] Inbox berisi email pengumuman dan undangan kalender untuk alias *(Langkah 2: 3 email + undangan masuk; Langkah 4: 3 email baru masuk. "Updated invitation" belum dipastikan, tapi Google mencatat 3 peserta pada acara 21 Des)*
- [x] Setelah Rapat 4 hanya ada **satu** acara di Google Calendar, tanggal 21 Desember
- [x] Riwayat notifikasi lengkap, tidak ada kiriman dobel (`ringkasan_uji.py` tidak menampilkan "ADA KIRIMAN DOBEL")
- [x] `git status` bersih dari `.env` dan `rahasia/` (hanya 3 file uji baru)
- [x] Keputusan akhir: 13 Des dan 20 Des `Digantikan`, 21 Des `Aktif`, 0 peringatan terbuka. Semua diubah lewat tombol, bukan oleh otomasi

Setelah selesai, hapus acara uji kalau tidak diperlukan lagi langsung di Google Calendar.
(`tes_kalender.py --hapus` hanya menghapus acara berjudul `[UJI JejakKeputusan]`, bukan acara ini.)
