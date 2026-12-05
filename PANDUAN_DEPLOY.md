# Panduan Deploy BISA ke PythonAnywhere

Panduan ini khusus untuk aplikasi **BISA** (Flask + SQLite) yang akan
dijalankan di **PythonAnywhere**. PythonAnywhere dipilih karena menyediakan
filesystem persisten, sehingga file `bisa.db` tidak hilang saat web app
di-reload.

> **Penting:** PythonAnywhere menjalankan aplikasi lewat **WSGI (uWSGI)**,
> bukan lewat `python run.py`. Jangan gunakan `python run.py` sebagai proses
> utama di web app PythonAnywhere.

---

## 0. Ringkasan yang akan dibuat

| Komponen | Lokasi |
| --- | --- |
| Kode proyek | `/home/<USERNAME>/BISA` |
| Virtualenv | `/home/<USERNAME>/.virtualenvs/bisa-venv` |
| Database SQLite | `/home/<USERNAME>/BISA/bisa.db` |
| File WSGI PythonAnywhere | `/var/www/<USERNAME>_pythonanywhere_com_wsgi.py` |
| URL aplikasi | `https://<USERNAME>.pythonanywhere.com` |

Ganti `<USERNAME>` dengan username PythonAnywhere kamu dan `<NAMA_REPO>`
dengan nama repository GitHub.

---

## 1. Prasyarat

1. Akun PythonAnywhere sudah dibuat.
2. Repository proyek sudah ada di GitHub (public atau private).
3. Proyek sudah memiliki:
   - `run.py`
   - `app/__init__.py` dengan factory `create_app()`
   - `requirements.txt`
   - `wsgi.py` (sudah disiapkan di root proyek)
   - `.env.example`
4. File `app/ai/damage_model.joblib` ikut ter-commit. Tanpa file ini aplikasi
   tetap jalan dengan fallback rule-based, tetapi model ML tidak aktif.

---

## 2. Clone repository dari GitHub

Buka **Bash console** dari dashboard PythonAnywhere, lalu jalankan:

```bash
cd ~
git clone https://github.com/<USERNAME>/<NAMA_REPO>.git BISA
cd BISA
```

Kalau repository private, gunakan GitHub Personal Access Token saat diminta,
atau upload ZIP proyek lewat **Files** lalu extract di `/home/<USERNAME>/BISA`.

Kalau proyek sudah pernah di-clone dan hanya ingin memperbarui kode:

```bash
cd ~/BISA
git pull
```

Pastikan posisi direktori benar:

```bash
pwd
# /home/<USERNAME>/BISA

ls
# harus terlihat run.py, app/, static/, templates/, requirements.txt, wsgi.py
```

---

## 3. Buat virtualenv

PythonAnywhere menyediakan `mkvirtualenv`. Gunakan Python 3.12 (proyek memakai
scikit-learn 1.8 yang membutuhkan Python modern):

```bash
mkvirtualenv --python=/usr/bin/python3.12 bisa-venv
```

Kalau Python 3.12 tidak tersedia, cek versi yang ada:

```bash
ls /usr/bin/python3*
```

lalu gunakan versi 3.11/3.12/3.13 yang tersedia. Setelah perintah berhasil,
prompt terminal akan berubah dan virtualenv langsung aktif.

Untuk masuk kembali ke virtualenv di sesi berikutnya:

```bash
workon bisa-venv
```

Alternatif tanpa `mkvirtualenv`:

```bash
python3.12 -m venv ~/.virtualenvs/bisa-venv
source ~/.virtualenvs/bisa-venv/bin/activate
```

---

## 4. Install requirements

Pastikan virtualenv aktif, lalu:

```bash
cd ~/BISA
pip install --upgrade pip
pip install -r requirements.txt
```

Cek dependensi utama:

```bash
python -c "import flask, flask_sqlalchemy, pymysql, jwt, bcrypt, sklearn, joblib; print('dependensi OK')"
```

Catatan:

- **Gunicorn tidak diperlukan di PythonAnywhere** karena PythonAnywhere sudah
  memakai uWSGI sebagai WSGI server.
- `waitress` tetap ada di `requirements.txt` untuk menjalankan
  `python run.py` di lokal atau di VPS.
- `PyMySQL` adalah driver MySQL/MariaDB. Untuk SQLite, driver sudah bawaan
  Python.

---

## 5. Buat file `.env` produksi

### 5.1 Generate dua secret

Jalankan perintah berikut **dua kali** dan simpan hasilnya:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Contoh hasil (jangan pakai contoh ini):

```text
Qm3...panjang...9x
```

Nilai `SECRET_KEY` dan `JWT_SECRET` harus:

- minimal 32 karakter;
- berbeda satu sama lain;
- tidak memakai nilai placeholder dari `.env.example`.

### 5.2 Salin template

```bash
cd ~/BISA
cp .env.example .env
nano .env
```

Isi minimal:

```env
APP_ENV=production
SECRET_KEY=<hasil-generate-pertama>
JWT_SECRET=<hasil-generate-kedua>
AUTO_SEED=false
SKIP_BOOTSTRAP=1
TRUST_PROXY=1
DB_ENGINE=sqlite
WARMUP_MODEL=1
JWT_EXPIRES_HOURS=12
```

Simpan (`Ctrl+O`, Enter, `Ctrl+X`), lalu amankan:

```bash
chmod 600 .env
```

> **Mengapa `AUTO_SEED=false` dan `SKIP_BOOTSTRAP=1`?**
> Di mode production, aplikasi menolak start bila `AUTO_SEED=true`. Bootstrap
> otomatis juga dimatikan agar beberapa worker tidak membuat tabel/seed
> bersamaan. Tabel dan data demo dibuat sekali lewat `flask init-db`.

### 5.3 Environment variables lewat dashboard (opsional)

Selain `.env`, PythonAnywhere punya bagian **Environment variables** di tab
**Web**. Kamu bisa menambahkan key/value yang sama di sana.

Urutan prioritas:

- environment variable dari dashboard yang sudah ada tidak ditimpa oleh
  `load_dotenv()`;
- file `.env` tetap dipakai untuk nilai yang belum ada di dashboard.

Untuk pemula, **cukup pakai `.env`** karena kode proyek memang membaca file
`/home/<USERNAME>/BISA/.env`. Jangan menyimpan secret di dalam file WSGI.

---

## 6. Inisialisasi database (sekali saja)

Masih di Bash console, dengan virtualenv aktif:

```bash
cd ~/BISA
workon bisa-venv
flask --app run.py init-db
```

Kalau perintah `flask` tidak ditemukan:

```bash
python -m flask --app run.py init-db
```

Output yang diharapkan:

```text
Tabel dibuat dan data demo dimuat.
```

Kalau tabel sudah ada, outputnya:

```text
Tabel sudah ada; data demo tidak diubah.
```

Cek file database:

```bash
ls -lh ~/BISA/bisa.db
```

Akun demo yang dibuat oleh seed (untuk keperluan demo):

| Peran | Email | Password |
| --- | --- | --- |
| Admin | `admin@bisa.id` | `Admin#123` |
| Mekanik | `andi@bisa.id` | `Mekanik#123` |
| Customer | `budi@bisa.id` | `Customer#123` |

> Untuk deployment yang benar-benar publik, ganti password akun demo atau
> hapus akun demo setelah presentasi.

---

## 7. Buat web app di dashboard PythonAnywhere

1. Buka tab **Web**.
2. Klik **Add a new web app**.
3. Pilih **Manual configuration** (jangan pilih Flask otomatis).
4. Pilih **Python 3.12** (sesuaikan dengan virtualenv).
5. Setelah web app dibuat, isi:

| Field | Nilai |
| --- | --- |
| Source code | `/home/<USERNAME>/BISA` |
| Working directory | `/home/<USERNAME>/BISA` |
| Virtualenv | `/home/<USERNAME>/.virtualenvs/bisa-venv` |

6. Kalau tersedia, aktifkan **Force HTTPS** di bagian **Security**.
7. Buka link **WSGI configuration file**. Lokasinya kira-kira:
   `/var/www/<USERNAME>_pythonanywhere_com_wsgi.py`.

---

## 8. Isi file WSGI PythonAnywhere

Hapus seluruh isi file WSGI default, lalu ganti dengan:

```python
import sys

project_home = "/home/<USERNAME>/BISA"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

from wsgi import application  # noqa: E402,F401
```

Simpan file, lalu klik **Reload** pada web app.

Kalau muncul error `ModuleNotFoundError: No module named 'wsgi'`, gunakan
versi yang langsung memanggil factory:

```python
import sys

project_home = "/home/<USERNAME>/BISA"
if project_home not in sys.path:
    sys.path.insert(0, project_home)

from app import create_app

application = create_app()
```

Keduanya valid. File `wsgi.py` di root proyek tetap berguna untuk deploy ke
server WSGI lain, misalnya:

```bash
gunicorn wsgi:application
```

---

## 9. Static files (opsional)

Flask sudah bisa menyajikan `/static/...`. Kalau ingin PythonAnywhere
menyajikan aset statis secara langsung:

1. Buka tab **Web**.
2. Bagian **Static files**.
3. Tambahkan:

| URL | Directory |
| --- | --- |
| `/static/` | `/home/<USERNAME>/BISA/static/` |

Ini opsional. Jangan mapping `/` ke folder proyek karena halaman SPA dan
fallback route ditangani oleh Flask.

---

## 10. Reload dan verifikasi

Klik **Reload** di tab Web, lalu buka:

```text
https://<USERNAME>.pythonanywhere.com
```

Cek health check:

```text
https://<USERNAME>.pythonanywhere.com/api/health
```

Contoh respons yang diharapkan:

```json
{
  "status": "ok",
  "database": "ok",
  "engine": "SQLite (bisa.db)",
  "model": {
    "classifier": "tfidf+naive_bayes",
    "loaded": true
  }
}
```

Lalu uji manual:

1. Buka landing page.
2. Login admin, mekanik, dan customer.
3. Customer: analisis keluhan → buat tiket.
4. Mekanik: klaim tiket → tambah sparepart.
5. Customer: setujui/tolak item.
6. Admin: kasir → bayar → nota.
7. Cek stok berkurang setelah pembayaran.
8. Buka `/api/docs` untuk Swagger UI.
9. Coba akses endpoint admin memakai token customer → harus `403`.

Kalau ada error, buka **Web → Error log** dan **Server log** di
PythonAnywhere.

---

## 11. Cara update kode setelah deploy

Setiap kali ada perubahan dari GitHub:

```bash
cd ~/BISA
workon bisa-venv
git pull
pip install -r requirements.txt
```

Kalau hanya mengubah kode/template/static, cukup **Reload** web app.

Kalau ada perubahan skema database:

1. Backup dulu:
   ```bash
   cp ~/BISA/bisa.db ~/BISA/bisa-backup-$(date +%Y%m%d-%H%M%S).db
   ```
2. Jalankan init-db (tidak menghapus data yang sudah ada):
   ```bash
   flask --app run.py init-db
   ```
3. Untuk perubahan kolom yang serius, tangani migrasi secara manual atau
   gunakan Alembic. Proyek ini belum memakai Alembic.

---

## 12. Checklist bukti deploy untuk dokumen testing

Tambahkan bagian **Bukti Deploy** di `LAPORAN_UJI.md` (atau file terpisah
`docs/BUKTI_DEPLOY.md`) berisi:

- URL publik: `https://<USERNAME>.pythonanywhere.com`
- Tanggal deploy
- Commit hash: `git rev-parse --short HEAD`
- Host: PythonAnywhere
- Database: SQLite (`bisa.db`)
- Python version: `python --version`
- Hasil 5 suite uji lokal:
  ```bash
  python tests/smoke.py
  python tests/fitur_check.py
  python tests/testcase_10_fitur.py
  python tests/security_smoke.py
  python tests/optimization_check.py
  ```
- Hasil health check dari URL publik
- Screenshot: landing, login, customer, mekanik, admin, nota
- Catatan bug yang ditemukan saat deploy dan perbaikannya
- Batasan yang diketahui: polling notifikasi, stok di level aplikasi,
  SQLite single-writer, rate limiter in-memory

Contoh potongan:

```markdown
## Bukti Deploy

- URL: https://<USERNAME>.pythonanywhere.com
- Tanggal: 2026-12-XX
- Commit: <hash>
- Host: PythonAnywhere (Python 3.12, uWSGI)
- Database: SQLite persisten
- Health check: status=ok, database=ok
- Uji lokal: 25/25, 98/98, 30/30, 49/49, 10/10 PASS
- Uji publik: login 3 peran, alur tiket lengkap, nota, 403 lintas peran
```

---

## 13. Troubleshooting

| Gejala | Penyebab umum | Solusi |
| --- | --- | --- |
| `502 Bad Gateway` | WSGI error, path salah, atau venv salah | Buka Error log; cek `project_home` dan path virtualenv |
| `RuntimeError: Konfigurasi keamanan belum layak...` | Secret < 32 karakter, secret sama, atau `AUTO_SEED=true` | Generate dua secret baru, set `AUTO_SEED=false` |
| `no such table: users` | `flask init-db` belum dijalankan | Jalankan `flask --app run.py init-db` |
| `ModuleNotFoundError` | Virtualenv tidak aktif atau dependency belum terpasang | `workon bisa-venv`, lalu `pip install -r requirements.txt` |
| `database is locked` | SQLite menangani banyak tulisan bersamaan | Untuk demo kecil reload; untuk beban nyata pindah ke MySQL |
| `flask: command not found` | Virtualenv belum aktif | `workon bisa-venv` |
| Halaman putih / static 404 | Mapping static atau path proyek salah | Cek Source code, Working directory, dan mapping `/static/` |
| Login gagal setelah deploy | Seed belum jalan atau `.env` salah | Cek jumlah user, jalankan init-db, cek Error log |
| Perubahan `.env` tidak terbaca | File tidak di root proyek | Pastikan `/home/<USERNAME>/BISA/.env` ada |
| `git clone` private repo gagal | Butuh autentikasi GitHub | Gunakan Personal Access Token atau upload ZIP |

---

## 14. Catatan keamanan dan batasan

- Jangan commit `.env`; file ini sudah di-`.gitignore`.
- Jangan memakai placeholder `ganti_dengan_string_acak` di production.
- `TRUST_PROXY=1` hanya dipakai karena PythonAnywhere berada di belakang
  reverse proxy. Jangan aktifkan saat aplikasi diakses langsung tanpa proxy.
- Akun demo dari seed hanya untuk presentasi. Ganti password atau hapus
  setelah demo.
- Rate limiter masih disimpan di memori proses. Di PythonAnywhere biasanya
  satu proses web, tetapi untuk multi-worker gunakan Redis/DB.
- SQLite hanya cocok untuk beban kecil. NFR-12 (50 koneksi bersamaan) belum
  dibuktikan; gunakan MySQL/MariaDB bila perlu uji beban serius.
- PythonAnywhere free memiliki batas CPU dan bukan jaminan uptime 24/7.
  Untuk demo tugas besar biasanya cukup, tetapi jangan klaim NFR-04 sebagai
  sudah terbukti.
- Backup `bisa.db` secara berkala:
  ```bash
  cp ~/BISA/bisa.db ~/BISA/backup/bisa-$(date +%Y%m%d-%H%M%S).db
  ```

---

## 15. Perintah singkat dari nol

Untuk yang sudah paham, urutannya:

```bash
cd ~
git clone https://github.com/<USERNAME>/<NAMA_REPO>.git BISA
cd BISA
mkvirtualenv --python=/usr/bin/python3.12 bisa-venv
pip install --upgrade pip
pip install -r requirements.txt
python -c "import secrets; print(secrets.token_urlsafe(48))"
# jalankan dua kali, lalu isi .env
cp .env.example .env
nano .env
chmod 600 .env
flask --app run.py init-db
```

Lalu di tab **Web**:

1. Add a new web app → Manual configuration → Python 3.12.
2. Source code: `/home/<USERNAME>/BISA`.
3. Working directory: `/home/<USERNAME>/BISA`.
4. Virtualenv: `/home/<USERNAME>/.virtualenvs/bisa-venv`.
5. Isi WSGI file seperti Bagian 8.
6. Reload.
7. Buka `https://<USERNAME>.pythonanywhere.com/api/health`.
