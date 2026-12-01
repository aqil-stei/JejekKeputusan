# JejakKeputusan

A local-first meeting decision tracker. It reads `.txt`, `.md`, and `.docx` notes, extracts decisions, searches earlier decisions, compares each one, and records active decisions, affirmations, replacement proposals, or conflicts in SQLite. The web interface runs on `127.0.0.1`; meeting content is sent only to the Ollama service configured on your machine.

The optional automation features (see [Automation](#automation)) can send change announcements by Gmail and Google Calendar, but only after a person reviews a preview and presses a send button.

## Run locally

1. Install [Ollama](https://ollama.com/download) and start it.
2. Download a model, for example:

   ```sh
   ollama pull qwen2.5:7b
   ```

3. Start JejakKeputusan with Python 3.10 or newer:

   ```sh
   python3 app.py
   ```

4. Open <http://127.0.0.1:7860>.

The first launch creates `data/jejakkeputusan.db` and loads the three sample committee meetings. To use another Ollama model or service address, set `OLLAMA_MODEL` or `OLLAMA_URL` before starting the app. `PORT` changes the local web port, and `JEJAK_DB` changes the SQLite file path.

## Agent tools

`app.py` exposes the six backend functions `baca_catatan`, `ekstrak_keputusan`, `cari_keputusan_lama`, `cek_kontradiksi`, `simpan_keputusan`, and `buat_laporan`. The processing loop searches and compares each extracted decision before saving it. Semantic retrieval uses Ollama embeddings when available and falls back to topical/token matching if embedding requests are unavailable. Extraction and comparison likewise have conservative local fallback logic if Ollama cannot be reached.

The agent never deletes or replaces a decision. Explicit updates remain pending until a person confirms them. Conflict cards let a person select the new decision, retain the old one, or mark the pair as not a conflict.

## Note format

Plain text and Markdown work best when agenda headings start with `#`, `##`, or `Agenda 1:`. Word `.docx` files are read from their document body. The extractor asks Ollama for concrete, agreed decisions; speaker remarks and unresolved suggestions should be clearly distinguished in the notes.

## Local data

SQLite data is stored in `data/jejakkeputusan.db`. The first run seeds the example meetings from 3, 10, and 24 November 2026. To reset the demonstration workspace, stop the app and remove that database file; it will be recreated on the next launch.

## Automation

The **04 / OTOMASI** section below the three original panels adds three tabs. All automation code lives in `otomasi/`, `static/otomasi.js`, and `static/otomasi.css`; the original agent flow is unchanged. Automation never changes a decision's status, and nothing is sent without a preview and a button click.

### Pengumuman (change announcements)

When a conflict or confirmation is resolved so that a new decision is `Aktif` and the old one `Digantikan`, the change appears under **Perubahan siap diumumkan**.

1. **Umumkan** asks the local Ollama model to draft a subject, message, and event details (title, date, time, location). If Ollama is unavailable, a simple template is used.
2. The preview can be edited: recipients, subject, body, and event fields.
3. **Kirim email** sends one email per recipient over Gmail SMTP (SSL, port 465), so recipients never see each other's addresses. An `.ics` attachment is optional. If a recipient already received this decision, a **Kirim ulang** checkbox must be ticked first.
4. **Perbarui Google Calendar** creates one event with the team as attendees (`sendUpdates="all"`). When a later decision replaces it, the **same event is updated** (moved), not duplicated. Events without a time are all-day; with a start time and no end time, they last two hours.
5. An `.ics` file can be downloaded as a fallback when Google Calendar is not set up.

Every send result (`Terkirim`/`Gagal`) is recorded and shown in the notification history.

### Anggota tim (team members)

Add, activate/deactivate, or delete members (name, email, role). Active members are pre-selected as recipients.

### Folder masuk (inbox folder)

When the **Pantau folder otomatis** switch is on, a background thread checks `data/catatan_masuk/` every `INTERVAL_PANTAU_DETIK` seconds (or immediately with **Cek sekarang**).

- File names must be `YYYY-MM-DD_meeting-name.txt` (`.md` and `.docx` also work); the meeting date and title come from the name.
- One file is processed at a time, oldest date first, using the same pipeline as a manual upload. A shared lock prevents a manual upload and the watcher from running at the same time.
- Processed files move to `data/catatan_diproses/`; failed files move to `data/catatan_gagal/` with a `.log` explaining why.
- The watcher never sends email and never touches the calendar. New conflicts still wait for a person.

### Setup

1. Copy `.env.contoh` to `.env` and fill in `EMAIL_PENGIRIM` and `GMAIL_APP_PASSWORD` (a 16-letter Gmail [App Password](https://myaccount.google.com/apppasswords), not your normal password).
2. Optional, for Google Calendar:

   ```sh
   pip install -r requirements.txt
   ```

   Create an OAuth client of type **Desktop app** in Google Cloud Console with the Calendar API enabled, save it as `rahasia/credentials.json`, then log in once:

   ```sh
   python login_google.py
   ```

   This saves `rahasia/token.json`. Without these libraries or files the app still runs; the calendar button shows a hint instead.

**Test mode** is on by default (`MODE_UJI=1`): email and invitations may only go to `EMAIL_PENGIRIM` and its `+alias` variants (for example `yourname+andi@gmail.com`). Other addresses are rejected with a clear message. Set `MODE_UJI=0` only when you intend to reach real recipients.

`.env` and `rahasia/` contain secrets and are ignored by Git, as are the three inbox folders.

### Tests

The `tes_*.py` scripts use a temporary database and never touch `data/jejakkeputusan.db`; `ringkasan_uji.py` opens the real database read-only:

| Script | Checks |
|---|---|
| `tes_anggota.py` | member table and test-mode address rules |
| `tes_pengumuman.py` | LLM announcement draft |
| `tes_email.py` | sending to `+alias` addresses |
| `tes_kalender.py` | create, then update the same Google Calendar event (`--hapus` removes test events) |
| `tes_folder.py` | inbox watcher: valid, invalid, and failed files |
| `ringkasan_uji.py` | read-only summary of the real database for the manual test |

`tests/UJI_OTOMASI.md` is the end-to-end manual test (dates changing 13 → 20 → 21 December) with its recorded results: 6 emails, 6 calendar invitations/updates, and a single calendar event that moved to 21 December.

### New tables

`members`, `notifications`, `calendar_events`, and `inbox_files` are created with `CREATE TABLE IF NOT EXISTS`, so an existing database keeps working without being deleted.
