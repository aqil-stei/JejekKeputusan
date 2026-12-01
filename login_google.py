"""Login Google SEKALI JALAN untuk fitur Google Calendar.

Jalankan dari folder proyek:  python login_google.py

Browser akan terbuka. Login dengan akun Google Anda dan beri izin kalender.
Hasilnya disimpan di rahasia/token.json (folder rahasia/ tidak masuk Git).
Jalankan lagi kalau aplikasi meminta login ulang (mis. setelah invalid_grant).
Isi token TIDAK PERNAH dicetak.
"""
import sys

from otomasi.pengaturan import FILE_CREDENTIALS, FILE_TOKEN, FOLDER_RAHASIA, SCOPE_KALENDER


def main():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("Library Google belum terpasang. Jalankan: pip install -r requirements.txt")
        return 1

    if not FILE_CREDENTIALS.exists():
        print("File rahasia/credentials.json belum ada.")
        print("Unduh OAuth client (Desktop app) dari Google Cloud Console, ganti namanya menjadi")
        print("credentials.json, lalu simpan di folder rahasia/ (lihat Persiapan manual B).")
        return 1

    print("Membuka browser untuk login Google...")
    print("Kalau muncul 'Google hasn't verified this app', klik Continue (normal untuk app Testing).")

    flow = InstalledAppFlow.from_client_secrets_file(str(FILE_CREDENTIALS), SCOPE_KALENDER)
    try:
        # port=0: pilih port kosong otomatis untuk menerima jawaban login
        kredensial = flow.run_local_server(
            port=0,
            authorization_prompt_message="Kalau browser tidak terbuka, buka alamat ini: {url}",
            success_message="Login JejakKeputusan berhasil. Jendela ini boleh ditutup.",
            timeout_seconds=300,
        )
    except Exception:
        print("Login dibatalkan atau gagal. Coba jalankan lagi: python login_google.py")
        return 1

    FOLDER_RAHASIA.mkdir(exist_ok=True)
    FILE_TOKEN.write_text(kredensial.to_json(), encoding="utf-8")
    print("Berhasil login. Izin disimpan di rahasia/token.json.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
