# BISA — Bengkel Integrated Service Application

Aplikasi web (SPA) untuk bengkel kendaraan: pelanggan mendeskripsikan keluhan, sistem
mengestimasi kerusakan + biaya, mekanik mengerjakan tiket, dan admin mengelola stok,
pegawai, kasir, sampai laporan pendapatan.

Tugas Besar mata kuliah **IPPL** — Semester 5.

- **Backend**: Python 3.12 + Flask 3.1 + SQLAlchemy (MariaDB/MySQL, SQLite untuk dev)
- **AI/ML**: TF-IDF (1–2 gram) + Multinomial Naive Bayes (scikit-learn), artefak `damage_model.joblib`, cadangan rule-based
- **Frontend**: SPA vanilla JavaScript (ES Modules, hash router, tanpa framework)
- **Auth**: JWT (HS256) + Bcrypt (12 rounds)
- **UI**: neo-brutalism (border hitam 4px, hard shadow, krem `#FFFDF5`, font Space Grotesk)
- **Total API**: 49 endpoint, semuanya terdokumentasi otomatis di Swagger UI

> Penjelasan arsitektur lengkap, alasan pemilihan teknologi, dan riwayat revisi
> dari versi awal sampai sekarang ada di [`docs/ARSITEKTUR.md`](docs/ARSITEKTUR.md).

---

## 1. Cara Menjalankan

### A. Cara tercepat (Windows)

Double-click **`Jalankan BISA.bat`** — skrip ini menyalakan server lalu membuka browser.
Pastikan dependensi sudah terpasang sekali saja:

```powershell
pip install -r requirements.txt
```

### B. Manual

```powershell
python run.py
```

Buka <http://127.0.0.1:5000>. Untuk server yang lebih tahan banyak koneksi
(Waitress, multi-thread, tanpa reloader):

```powershell
pip install waitress
$env:USE_WAITRESS="1"; $env:HOST="0.0.0.0"; python run.py
```

Model AI dimuat lebih awal saat startup (`WARMUP_MODEL=1`, default) agar
permintaan analisis pertama tidak menunggu impor scikit-learn.

### C. Mode basis data

| Mode | Konfigurasi `.env` | Kapan dipakai |
| --- | --- | --- |
| **MariaDB/MySQL** (sesuai SRS) | `DB_ENGINE=mysql` + `DB_HOST/PORT/NAME/USER/PASSWORD` | Demo & penilaian |
| **SQLite** (praktis) | `DB_ENGINE=sqlite` | Ngoding cepat, tanpa server DB |

`.env.example` kini berisi template **produksi** untuk PythonAnywhere. Untuk
pengembangan lokal, salin menjadi `.env` lalu ubah `APP_ENV=development`,
`AUTO_SEED=true`, `SKIP_BOOTSTRAP=0`, dan `TRUST_PROXY=0`, serta isi
`SECRET_KEY` dan `JWT_SECRET` dengan string acak. Untuk MySQL, ubah
`DB_ENGINE=mysql` dan isi `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, serta
`DB_PASSWORD`. Data master (jasa, sparepart) dan akun demo dibuat otomatis
saat database masih kosong (`AUTO_SEED=true`).

Untuk menyiapkan database MySQL dari nol:

```powershell
mysql -u root -p -e "CREATE DATABASE bisa CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
python run.py
```

`schema_mysql.sql` tersedia sebagai rujukan struktur 9 tabel bila dosen meminta DDL eksplisit.

### D. Deploy produksi (PythonAnywhere)

Untuk deploy ke PythonAnywhere dengan SQLite persisten, ikuti
[`PANDUAN_DEPLOY.md`](PANDUAN_DEPLOY.md). Ringkasnya: clone repo, buat
virtualenv, install `requirements.txt`, isi `.env` produksi, jalankan
`flask --app run.py init-db` sekali, lalu arahkan file WSGI PythonAnywhere ke
`wsgi.py` proyek.

### Akun demo

| Peran | Email | Password |
| --- | --- | --- |
| Admin | `admin@bisa.id` | `Admin#123` |
| Mekanik | `andi@bisa.id` | `Mekanik#123` |
| Customer | `budi@bisa.id` | `Customer#123` |

---

## 2. Alur Bisnis Singkat

```
Customer                    Mekanik                     Admin
────────                    ───────                     ─────
daftar kendaraan
ketik keluhan
  → estimasi AI   ─┐
  → buat tiket    ─┤
                   └→  tiket MASUK  →  klaim tiket
                                        kerjakan
                                        tambah sparepart ─┐
                                          → tiket MENUNGGU ═╡ customer
                                                             ║ setuju / tolak
                                        selesai kerja        ║
                                          → tiket SELESAI    ║
                                                             ║
                                                     kasir: bayar
                                                     status LUNAS
                                                     → nota digital
                                                     → stok terpotong
```

Inti nilai jualnya: **tidak ada tagihan kejutan**. Setiap sparepart tambahan wajib disetujui
customer dulu, dan tagihan akhir dihitung ulang otomatis berdasarkan keputusan itu.

---

## 3. Struktur Proyek

```
Tubes_ippl_bisa/
├─ run.py                    # entry point (python run.py)
├─ wsgi.py                   # entry point WSGI (PythonAnywhere/server WSGI)
├─ PANDUAN_DEPLOY.md         # panduan deploy PythonAnywhere + SQLite
├─ Jalankan BISA.bat         # launcher Windows
├─ requirements.txt
├─ schema_mysql.sql          # DDL 9 tabel (rujukan)
├─ .env.example
├─ app/
│  ├─ __init__.py            # app factory, error handler, SPA fallback
│  ├─ config.py              # konfigurasi + pemilihan engine DB
│  ├─ extensions.py          # instance SQLAlchemy
│  ├─ models.py              # User, Vehicle, Ticket, TicketItem, Part, TicketEvent, Analysis
│  ├─ security.py            # Bcrypt, JWT, guard per peran, ApiError
│  ├─ queries.py             # eager loading tiket (anti N+1)
│  ├─ pagination.py          # limit/offset + meta pada endpoint daftar
│  ├─ timeutils.py           # konversi UTC ↔ WITA untuk laporan
│  ├─ seed.py                # data master + akun demo
│  ├─ utils.py               # helper parsing/validasi
│  ├─ openapi.py             # spec OpenAPI otomatis + Swagger UI lokal
│  ├─ ai/
│  │  ├─ engine.py           # ML (TF-IDF + Naive Bayes) → fallback rule-based → estimasi
│  │  ├─ train_model.py      # pelatihan: bangkitkan korpus → latih → evaluasi → simpan artefak
│  │  ├─ damage_model.joblib # artefak model terlatih (306 KB, wajib ikut saat distribusi)
│  │  └─ catalog.py          # kamus gejala, kerusakan, jasa, sparepart
│  └─ api/
│     ├─ auth.py             # RF-01..03
│     ├─ customer.py         # RF-04,05,06 (kendaraan, analisis, ringkasan)
│     ├─ tickets.py          # RF-06,10,15,16 (buat, tolak/setuju, nota, riwayat)
│     ├─ workshop.py         # RF-07,08,13,14 (antrean, klaim, tambah item, selesai)
│     ├─ admin.py            # RF-11,12,13,14,17 (master data, kasir, laporan, CSV)
│     └─ notifications.py    # RF-09 (polling kursor)
├─ static/
│  ├─ css/app.css            # design system + ornamen bengkel
│  ├─ js/
│  │  ├─ app.js              # router, shell, polling notifikasi
│  │  ├─ api.js              # fetch wrapper + penyimpanan token
│  │  ├─ ui.js               # ikon, modal, toast, formatter, loading
│  │  └─ pages/              # landing, auth, customer, mechanic, admin, nota
│  └─ vendor/                # Swagger UI + font Space Grotesk (offline)
├─ templates/index.html
├─ docs/
│  ├─ ARSITEKTUR.md          # penjelasan sistem end-to-end + riwayat revisi
│  └─ bukti/                 # tangkapan layar untuk laporan
├─ tests/
│  ├─ smoke.py               # 25 uji alur end-to-end API
│  ├─ fitur_check.py         # 98 uji mandiri 17 RF (happy/bad/blocker)
│  ├─ testcase_10_fitur.py   # 30 uji sesuai TEST_CASE.txt (normal/anomaly/blocker)
│  ├─ security_smoke.py      # uji keamanan auth (JWT, rate limit, header, CSV)
│  ├─ optimization_check.py  # WAL, N+1, pagination, agregasi, aset lokal
│  └─ gen_schema.py          # bangkitkan schema_mysql.sql dari model
├─ .github/workflows/ci.yml  # lint + 5 skrip uji tiap push/PR
└─ scripts/
   ├─ backup.py              # backup SQLite/MySQL harian (NFR-13)
   ├─ backup.bat
   └─ register_backup_task.ps1
```

---

## 4. Matriks Kepatuhan SRS

### 4.1 Kebutuhan Fungsional (17/17 terpenuhi)

| ID | Kebutuhan | Implementasi | Bukti |
| --- | --- | --- | --- |
| RF-01 | Registrasi pengguna | `POST /api/auth/register`, validasi email + nomor HP, cek duplikat | `app/api/auth.py` |
| RF-02 | Login & autentikasi per peran | `POST /api/auth/login` → JWT berisi `sub`, `role`, `exp` | `app/api/auth.py`, `app/security.py` |
| RF-03 | Logout | `POST /api/auth/logout`, token dibuang di klien, sesi dikosongkan | `app/api/auth.py`, `static/js/api.js` |
| RF-04 | Analisis keluhan | `POST /api/customer/analyze` → klasifikasi **TF-IDF + Multinomial Naive Bayes** → kerusakan; fallback rule-based bila model tidak yakin (rata-rata < 50 ms) | `app/ai/engine.py`, `app/ai/train_model.py`, `app/ai/damage_model.joblib` |
| RF-05 | Estimasi biaya | Hasil analisis menyertakan rentang harga sparepart + jasa dari database | `app/ai/engine.py`, `app/models.py` |
| RF-06 | Membuat tiket servis | `POST /api/tickets` dari analisis atau pilih manual | `app/api/tickets.py` |
| RF-07 | Daftar antrean mekanik | `GET /api/workshop/board` dikelompokkan masuk/dikerjakan/selesai | `app/api/workshop.py`, `pages/mechanic.js` |
| RF-08 | Ajukan tambahan item | `POST /api/workshop/tickets/<id>/items` → item masuk `pending`; status tetap `dikerjakan` dan `finish` ditolak 409 sampai semua item diputuskan | `app/api/workshop.py` |
| RF-09 | Notifikasi approval | `GET /api/notifications?after=<kursor>` dipoll 8 detik; badge + toast + kartu "Butuh keputusanmu" | `app/api/notifications.py`, `static/js/app.js` |
| RF-10 | Respon setuju/tolak | `POST /api/tickets/<id>/decision` menghitung ulang total tagihan | `app/api/tickets.py` |
| RF-11 | Kelola sparepart (CRUD) | `GET/POST /api/admin/parts`, `PUT/DELETE /api/admin/parts/<id>` | `app/api/admin.py`, `pages/admin.js` |
| RF-12 | Kelola akun mekanik | `GET/POST /api/admin/mechanics`, `PUT /api/admin/mechanics/<id>` (aktif/nonaktif) | `app/api/admin.py` |
| RF-13 | Kasir / selesaikan transaksi (+ pembayaran online Midtrans Snap) | `GET /api/admin/cashier`, `POST /api/admin/cashier/<id>/pay` (`tunai`/`qris` langsung lunas, `midtrans` membuat transaksi Snap), `POST /api/tickets/<id>/payment/midtrans`, webhook `POST /api/payments/midtrans/notification` (verifikasi signature SHA-512 → lunas + potong stok lewat satu jalur `finalize_ticket_payment()`) | `app/api/admin.py`, `app/api/payments.py`, `app/payments.py` |
| RF-14 | Pembaruan stok otomatis | Stok dipotong saat pembayaran, dengan `SELECT … FOR UPDATE` agar aman dari race condition | `app/api/admin.py:289` |
| RF-15 | Nota digital | `GET /api/tickets/<id>/nota` + halaman `#/nota/<id>` siap cetak | `app/api/tickets.py`, `pages/nota.js` |
| RF-16 | Riwayat servis | `GET /api/customer/summary` + halaman `#/customer/riwayat` berisi total biaya per kendaraan | `pages/customer.js` |
| RF-17 | Laporan pendapatan | `GET /api/admin/dashboard?period=harian/bulanan` + ekspor `…/export.csv` | `app/api/admin.py`, `pages/admin.js` |

### 4.2 Kebutuhan Non-Fungsional (15/15)

| ID | Kebutuhan | Status | Catatan bukti |
| --- | --- | --- | --- |
| NFR-01 | Estimasi < 4 detik | ✅ | Klasifikasi lokal (Naive Bayes, cadangan rule-based), terukur ± 40–120 ms |
| NFR-02 | Cari/filter sparepart < 2 detik | ✅ | Filter di server + indeks pada kolom kunci |
| NFR-03 | Fallback bila AI timeout | ✅ | Model berjalan lokal (tanpa API eksternal); bila tidak yakin atau artefak gagal dimuat → fallback rule-based, plus mode "Pilih Manual" di UI |
| NFR-04 | Uptime 24/7 | ⚠️ | Di luar kendali aplikasi — bergantung hosting; arsitektur stateless sudah siap |
| NFR-05 | Row-level locking inventaris | ✅ | `with_for_update()` pada transaksi pembayaran |
| NFR-06 | Validasi JWT di backend | ✅ | Dekorator `@require_auth` / `@require_role` |
| NFR-07 | Password Bcrypt | ✅ | `bcrypt.hashpw(..., rounds=12)` |
| NFR-08 | Masking nomor HP di layar mekanik | ✅ | `User.masked_phone` → `0812-****-1234` |
| NFR-09 | High contrast + tombol ≥ 44×44 px | ✅ | `.btn` `min-height: 48px`, `.btn--sm` & `.btn--icon` 44 px |
| NFR-10 | Tipografi notifikasi jelas | ✅ | Kartu approval font besar, tombol setuju/tolak kontras tinggi |
| NFR-11 | SPA responsif di mobile | ✅ | Layout adaptif < 720 px (tabel antrean jadi kartu), sudah diuji di viewport 390 px |
| NFR-12 | ≥ 50 koneksi bersamaan | ⚠️ | Flask dev server single-process; siap dijalankan di Waitress/Gunicorn untuk uji beban nyata |
| NFR-13 | Auto-backup 23:59 WITA | ✅ | `scripts/backup.py` + `register_backup_task.ps1` (Task Scheduler), retensi 14 hari |
| NFR-14 | Dokumentasi API otomatis | ✅ | Swagger UI di `/api/docs`, spec JSON di `/api/openapi.json` |
| NFR-15 | Pertukaran data JSON | ✅ | Seluruh endpoint mengembalikan `application/json`; harga selalu integer rupiah |

Keterangan: ✅ terpenuhi dan bisa dibuktikan saat demo · ⚠️ terpenuhi sebagian, alasannya dijelaskan jujur di bawah.

### 4.3 Deviasi & Trade-off (jujur, siap ditanya penguji)

1. **RF-04 "AI/NLP Machine Learning" → TF-IDF + Multinomial Naive Bayes, dengan cadangan (fallback) rule-based.**
   Sistem menggunakan TF-IDF + Multinomial Naive Bayes, dengan cadangan (fallback) rule-based.
   Pipeline-nya `TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)` + `MultinomialNB(alpha=0.3)`
   dari scikit-learn; model dilatih oleh `app/ai/train_model.py` dan disimpan sebagai artefak
   `app/ai/damage_model.joblib`. Saat permintaan masuk, `engine.py` menghitung probabilitas tiap
   kelas kerusakan, lalu:
   - label teratas `INSPEKSI` atau probabilitas < 0,45 → model dianggap tidak yakin dan sistem
     beralih ke mesin rule-based (kamus gejala berskoring pada `catalog.py`);
   - artefak model tidak tersedia → fallback yang sama aktif otomatis, sehingga layanan tetap
     berjalan meski model gagal dimuat.

   Akurasi uji yang tercatat pada artefak: **99,35%** (validasi silang 5 lipat 99,41%, 1.535 sampel).
   **Catatan jujur:** angka ini diukur pada **korpus sintetis** yang dibangkitkan dari kamus gejala
   di `catalog.py`, **bukan** pada keluhan pelanggan sungguhan. Artinya angka tersebut mengukur
   konsistensi internal model terhadap kosakata yang sudah dikenal, bukan performa di lapangan.
   Konsekuensi praktisnya: variasi kalimat dari gejala yang ada di kamus dikenali sangat baik,
   sedangkan keluhan dengan istilah baru di luar kamus akan dipetakan ke `INSPEKSI` dan diteruskan
   ke mekanik. Jalur peningkatan berikutnya adalah mengumpulkan keluhan berlabel asli lalu melatih
   ulang dengan skrip yang sama, tanpa mengubah kontrak API.
2. **RF-14 "trigger/stored procedure database" → pemotongan stok di level aplikasi.**
   Alasan: dengan trigger DB ditambah pengurangan di aplikasi, stok bisa terpotong dua kali.
   Yang dipakai adalah transaksi tunggal + `SELECT … FOR UPDATE`, sehingga jaminan
   konsistensinya setara row-level locking yang diminta NFR-05.
3. **NFR-04 & NFR-12 adalah properti deployment, bukan kode.**
   Aplikasi sudah stateless (JWT, tanpa session server), jadi tinggal dijalankan di belakang
   Waitress/Gunicorn + Nginx untuk memenuhi konkurensi dan uptime.
4. **HTTPS tidak aktif di lingkungan lokal.** Untuk demo cukup `http://127.0.0.1:5000`; di produksi
   wajib TLS di reverse proxy.

---

### 4.4 Pembayaran online Midtrans Snap (RF-13)

Selain tunai/QRIS manual di kasir, pelanggan bisa membayar sendiri lewat
**Midtrans Snap** khusus **Virtual Account** (BCA, BNI, BRI, Mandiri, Permata,
CIMB — dibatasi lewat `enabled_payments` di `app/payments.py`):

1. Tiket berstatus `selesai_pengerjaan` tanpa item pending → customer menekan
   **Bayar via Virtual Account** di detail tiket (atau admin memilih metode
   `midtrans` di kasir).
2. Server membuat transaksi di `POST /snap/v1/transactions` dengan Basic Auth
   Server Key, menyimpan baris `payments` (order_id unik per percobaan), dan
   mengembalikan `snap_token` + `redirect_url`.
3. Browser membuka popup Snap. **Tiket tidak pernah lunas berdasarkan popup** —
   ia lunas setelah webhook `POST /api/payments/midtrans/notification`
   terverifikasi (signature SHA-512 + nominal persis), atau setelah status
   disinkronkan dari API Midtrans (`GET /api/tickets/<id>/payment?sync=1`,
   tombol "Cek status pembayaran" — jalur ini yang dipakai saat demo lokal
   karena webhook Midtrans tidak bisa menjangkau `127.0.0.1`).
4. Pelunasan, pemotongan stok, dan penerbitan nota memakai satu fungsi yang
   sama dengan jalur tunai (`finalize_ticket_payment()` di `app/payments.py`),
   dan idempoten: webhook settlement yang datang dua kali tidak memotong stok
   dua kali.
5. **Ganti metode pembayaran**: bila pelanggan ingin mengganti bank Virtual
   Account di halaman Snap, tekan **Ganti metode pembayaran** di detail tiket
   (atau tombol batalkan di kasir). Transaksi pending di-expire ke Midtrans
   dan ditandai `cancel` (`POST /api/tickets/<id>/payment/midtrans/cancel`)
   — nomor VA lama tidak berlaku lagi — lalu transaksi baru dengan `order_id`
   baru dibuat.
6. **Polling status** (tetap berlaku untuk semua status): halaman detail tiket
   memeriksa status otomatis tiap 4 detik selama transaksi pending — dimulai
   setelah transaksi dibuat/popup Snap dibuka atau saat tiket masih punya
   transaksi pending (webhook tidak bisa menjangkau localhost saat demo).
   Interval dihentikan (`clearInterval`) begitu status final
   (`settlement`/`capture`, `expire`, `cancel`, `deny`, `failure`) dan juga
   saat pengguna pindah halaman. Frontend juga memanggil
   `POST /api/payments/sync-pending` secara berkala dari polling notifikasi,
   sehingga status berubah jadi lunas walaupun pelanggan sudah berpindah
   halaman setelah membayar di tab Midtrans.

Konfigurasi (`.env`):

```dotenv
MIDTRANS_SERVER_KEY=SB-Server-Key-...     # dari dashboard Midtrans > Settings > Access Keys
MIDTRANS_CLIENT_KEY=SB-Midtrans-Client-Key-...
MIDTRANS_IS_PRODUCTION=false              # false = sandbox, true = production
MIDTRANS_MOCK=1                           # hanya demo offline; ditolak di production
```

- **Demo tanpa akun/internet:** biarkan `MIDTRANS_MOCK=1` (sudah terisi di
  `.env` lokal). Transaksi dibuat di lokal dan tombol simulasi melunasi tiket
  lewat alur webhook yang sama.
- **Sandbox sungguhan:** daftar di <https://dashboard.sandbox.midtrans.com>,
  isi kedua kunci, ubah `MIDTRANS_MOCK=0`, restart server. Untuk webhook
  otomatis, server harus bisa dijangkau publik (mis. tunnel `ngrok http 5000`
  saat demo lokal) lalu daftarkan URL
  `https://<domain-publik>/api/payments/midtrans/notification` di dashboard
  (Settings → Configuration → Payment Notification URL).
- Uji khusus: `python tests/midtrans_check.py` (46 pemeriksaan: signature,
  webhook palsu/salah nominal, expire → buat ulang, settlement idempoten,
  payload Snap asli dengan `urlopen` ter-patch, `enabled_payments` VA-only,
  endpoint `?sync=1&order_id=...` memanggil Status API, self-heal tiket lama).

---

## 5. Fitur Pendukung untuk Demo

| Fitur | Cara akses |
| --- | --- |
| Swagger UI | <http://127.0.0.1:5000/api/docs> |
| Spec OpenAPI JSON | <http://127.0.0.1:5000/api/openapi.json> |
| Health check | <http://127.0.0.1:5000/api/health> |
| Ekspor laporan CSV | Tombol **Unduh CSV** di dashboard admin, atau `GET /api/admin/dashboard/export.csv?period=bulanan` |
| Jejak aktivitas tiket | Kartu "Jejak aktivitas" di detail tiket customer & mekanik (model `TicketEvent`) |
| Notifikasi | Badge lonceng di navigasi + toast, polling 8 detik |

### Tema visual bengkel

Ornamen tidak berhenti di landing page — dipakai konsisten di dalam aplikasi:

| Lokasi | Ornamen |
| --- | --- |
| Navbar semua halaman | hazard tape tipis (kuning–hitam) di kaki navbar |
| Landing `#/` | marquee berjalan, ban berputar, cipratan oli, papan 6 layanan, hazard di atas footer |
| Login / Registrasi `#/login` | ban & cipratan oli versi latar gelap di panel kiri, hazard di dasarnya |
| Beranda customer `#/customer` | baris chip **keluhan cepat** berikon bengkel (oli, ban, rem, kelistrikan, AC, tune up) yang sekali klik mengisi kolom keluhan |
| Papan mekanik `#/mekanik` | hazard tape sebagai pembatas header papan tugas |
| Loading state | ban berputar, bukan spinner generik |

### Menjalankan uji cepat

```powershell
python tests\smoke.py           # 25 pemeriksaan alur end-to-end (tanpa perlu server hidup)
python tests\fitur_check.py     # 98 pemeriksaan 17 RF: happy / bad / blocker
python tests\testcase_10_fitur.py  # 30 kasus sesuai TEST_CASE.txt: normal / anomaly / blocker
python tests\security_smoke.py  # uji keamanan autentikasi (JWT, rate limit, header, CSV)
python tests\optimization_check.py  # WAL, N+1, pagination, agregasi SQL, aset lokal
python tests\regression_check.py  # 21 uji regresi: klaim admin, ringkasan, is_active, katalog nonaktif
python tests\midtrans_check.py    # 46 uji Midtrans Snap: signature, webhook, settlement idempoten, ganti metode, payload API + enabled_payments VA, sync=1, self-heal
python tests\gen_schema.py      # regenerasi schema_mysql.sql dari model SQLAlchemy
```

Ketujuh skrip uji memakai basis data SQLite terpisah di folder `tests/`, jadi tidak
mengubah data demo di `bisa.db` dan hasilnya konsisten walau dijalankan berulang.
CI GitHub Actions (`.github/workflows/ci.yml`) menjalankan `ruff` + ketujuh skrip
tersebut pada setiap push/PR.

### Optimasi yang sudah diterapkan

| Area | Perubahan | Efek |
| --- | --- | --- |
| Query tiket | `joinedload`/`selectinload` di `app/queries.py` | board 35+ tiket tetap ±10–15 query, bukan ratusan |
| Dashboard | `SUM`/`COUNT`/`GROUP BY` di SQL (`app/api/admin.py`) | tidak lagi memuat semua tiket ke memori |
| Index | `paid_at`, `created_at`, `(status, created_at)`, `(ticket_id, approval_status)` | laporan & antrean tetap cepat |
| SQLite | `journal_mode=WAL`, `busy_timeout=5000` (`app/extensions.py`) | tidak mudah "database is locked" saat demo multi-peran |
| Pagination | `limit`/`offset` + `meta` di endpoint daftar | aman saat data ribuan |
| Concurrency | lock baris tiket saat bayar, klaim atomik, update approval bersyarat, retry nomor tiket | tidak ada double payment/klaim ganda |
| Aset | Swagger UI + font Space Grotesk di `static/vendor/` | demo tetap jalan tanpa internet |
| Frontend | timeout fetch, cegah double submit, polling berhenti saat tab disembunyikan | UI lebih tahan jaringan lambat |
| AI | reload artefak otomatis saat `damage_model.joblib` berubah | hasil retrain langsung dipakai tanpa restart |

### Backup manual & penjadwalan

```powershell
python scripts\backup.py --keep 14     # buat backup, simpan 14 terakhir
python scripts\backup.py --list        # daftar backup yang ada
powershell -ExecutionPolicy Bypass -File scripts\register_backup_task.ps1   # daftar 23:59 harian
```

Hasil backup berupa `backups/bisa-YYYYMMDD-HHMMSS.sql.gz`
(SQLite memakai `sqlite3.backup()`, MySQL memakai `mysqldump`).

---

## 6. Daftar 49 Endpoint API

**Publik / auth**

```
POST   /api/auth/register        POST  /api/auth/login        POST /api/auth/logout
GET    /api/auth/me              GET   /api/health
GET    /api/openapi.json         GET   /api/docs
GET    /api/notifications
```

**Customer**

```
POST   /api/customer/analyze                 GET    /api/customer/analyses
DELETE /api/customer/analyses/<id>           GET    /api/customer/damage-options
GET    /api/customer/summary                 GET    /api/customer/vehicles
POST   /api/customer/vehicles                DELETE /api/customer/vehicles/<id>
GET    /api/tickets                          POST   /api/tickets
GET    /api/tickets/<id>                     POST   /api/tickets/<id>/decision
GET    /api/tickets/<id>/nota
```

**Mekanik**

```
GET    /api/workshop/board                   GET    /api/workshop/catalog/parts
GET    /api/workshop/catalog/services        POST   /api/workshop/tickets/<id>/claim
POST   /api/workshop/tickets/<id>/items      POST   /api/workshop/tickets/<id>/finish
```

**Admin**

```
GET    /api/admin/dashboard                  GET    /api/admin/dashboard/export.csv
GET    /api/admin/cashier                    POST   /api/admin/cashier/<id>/pay
GET    /api/admin/parts                      POST   /api/admin/parts
PUT    /api/admin/parts/<id>                 DELETE /api/admin/parts/<id>
GET    /api/admin/services                   POST   /api/admin/services
PUT    /api/admin/services/<id>              GET    /api/admin/mechanics
POST   /api/admin/mechanics                  PUT    /api/admin/mechanics/<id>
GET    /api/admin/customers
```

**Pembayaran Midtrans (RF-13)**

```
GET    /api/payments/midtrans/config
POST   /api/payments/midtrans/notification        (webhook, tanpa JWT)
POST   /api/tickets/<id>/payment/midtrans         (customer pemilik / admin)
POST   /api/tickets/<id>/payment/midtrans/cancel  (batalkan pending → ganti metode)
GET    /api/tickets/<id>/payment?sync=1
POST   /api/payments/sync-pending                 (sinkronisasi latar belakang)
POST   /api/tickets/<id>/payment/midtrans/mock-settle   (hanya MIDTRANS_MOCK=1)
```

---

## 7. Panduan Demo / Presentasi (7–8 menit)

Siapkan dua jendela browser: satu **mode normal**, satu **mode incognito** (untuk pindah peran
tanpa logout berulang).

| Waktu | Adegan | Yang ditunjukkan |
| --- | --- | --- |
| 0:00 | Landing page `#/` | Ornamen bengkel (ban berputar, cipratan oli, hazard tape), papan layanan, marquee, nilai "tanpa drama" |
| 0:40 | Daftar akun customer baru | RF-01, validasi form + pesan error per field |
| 1:10 | Customer: tambah kendaraan → ketik keluhan "rem bunyi berdecit saat ngerem" | RF-04, RF-05: estimasi muncul seketika beserta rincian harga |
| 2:00 | Buat tiket dari hasil analisis | RF-06, tiket jadi `MASUK` |
| 2:20 | Pindah ke incognito, login mekanik | RF-02, NFR-08: nomor HP pelanggan sudah ter-mask |
| 2:50 | Mekanik klaim tiket → tambah sparepart | RF-07, RF-08, tiket masuk `MENUNGGU APPROVAL` |
| 3:20 | Kembali ke customer | **RF-09**: badge lonceng + toast muncul < 10 detik; kartu "Butuh keputusanmu" |
| 3:50 | Customer tekan **Setuju** | RF-10: total tagihan berubah otomatis, tampil bedanya |
| 4:20 | Mekanik tandai selesai | RF-13 alur status |
| 4:40 | Login admin → Kasir → bayar | RF-13 + RF-14: stok sparepart berkurang di menu Inventaris |
| 5:20 | Buka nota digital, tekan Cetak | RF-15 |
| 5:50 | Dashboard: periode harian/bulanan → **Unduh CSV** | RF-17 |
| 6:20 | Buka `/api/docs` | NFR-14: 49 endpoint terdokumentasi otomatis |
| 6:40 | Detail tiket → "Jejak aktivitas" | Audit trail seluruh transisi status |
| 7:00 | Jalankan `scripts\backup.py` di terminal | NFR-13: file `.sql.gz` terbentuk |
| 7:30 | Persempit jendela ke lebar HP | NFR-11: layout tetap rapi, tabel antrean jadi kartu |

### Pertanyaan yang sering muncul

- **"AI-nya beneran machine learning?"** → Ya. `app/ai/engine.py` memuat pipeline
  **TF-IDF (1–2 gram) + Multinomial Naive Bayes** dari `damage_model.joblib`; mesin rule-based
  hanya cadangan saat model tidak yakin (probabilitas < 0,45 atau label `INSPEKSI`). Tunjukkan
  `python -m app.ai.train_model` sebagai bukti proses pelatihan, dan sampaikan apa adanya bahwa
  akurasi 99,35% diukur pada korpus sintetis dari kamus gejala — bukan data lapangan.
- **"Kenapa stok tidak pakai trigger DB?"** → Hindari pemotongan ganda; gantinya transaksi +
  `SELECT … FOR UPDATE` yang setara row-level locking.
- **"Kenapa notifikasinya polling, bukan WebSocket?"** → Tanpa broker tambahan, cukup untuk beban
  bengkel, dan tetap near-real-time (8 detik). Jalur peningkatan: SSE/WebSocket.
- **"Data uji di mana?"** → `app/seed.py` mengisi jasa, sparepart, akun demo, dan beberapa tiket historis.

---

## 8. Troubleshooting

| Gejala | Penyebab & solusi |
| --- | --- |
| `Can't connect to MySQL` | MariaDB/MySQL belum jalan, atau kredensial `.env` salah. Untuk demo cepat: `DB_ENGINE=sqlite` |
| Halaman putih / 404 aset | Server dijalankan dari folder lain. Jalankan `python run.py` dari root proyek |
| Login gagal padahal password benar | Database lama dari skema sebelumnya. Hapus `bisa.db` (mode SQLite), jalankan ulang agar seed baru dibuat |
| Notifikasi tidak muncul | Pastikan dua akun berbeda (customer & mekanik) aktif di dua jendela; polling berjalan 8 detik |
| `python` tidak dikenali | Gunakan `py run.py`, atau pastikan Python 3.12 masuk PATH |
| Port 5000 dipakai | Set `PORT=5001` di `.env` lalu buka port tersebut |

---

## 9. Catatan Keamanan

- `.env` berisi `SECRET_KEY` dan `JWT_SECRET` — **jangan** di-commit/di-zip ke publik.
- Di belakang Nginx/Waitress/Gunicorn set `TRUST_PROXY=1` (dan pastikan proxy mengirim
  `X-Forwarded-For`/`X-Forwarded-Proto`). Tanpa itu semua klien terlihat berasal dari satu
  IP proxy, sehingga kuota rate limit per IP jadi bersama dan HSTS tidak terkirim.
- `JWT_EXPIRES_HOURS` default 12 jam; token disimpan di `localStorage` dan dikirim sebagai
  header `Authorization: Bearer <token>`.
- Semua endpoint non-publik melewati guard peran; percobaan akses lintas peran menghasilkan 403.
- Ekspor CSV hanya untuk admin (403 untuk peran lain).

### 9.1 Kontrol yang sudah diterapkan

| Kontrol | Implementasi |
| --- | --- |
| Logout benar-benar mencabut token | Claim `jti` + tabel `revoked_tokens`; token yang sudah logout ditolak 401 |
| Ganti kata sandi / akun dinonaktifkan | Claim `pwh` (sidik jari hash Bcrypt) + cek `is_active` pada setiap request |
| Brute force | Maksimal 5 gagal / 60 detik per email **dan** 30 gagal / 5 menit per IP, respons 429 + `Retry-After` |
| IP asli di belakang proxy | `TRUST_PROXY=1` mengaktifkan `ProxyFix` (X-Forwarded-For) agar rate limit per IP tidak memakai IP proxy dan HSTS ikut aktif |
| Spam registrasi & enumerasi email | Maksimal 20 percobaan pendaftaran / jam per IP |
| Kebijakan kata sandi | Minimal 8 karakter, wajib huruf + angka, maksimal 72 byte (batas Bcrypt), kata sandi umum ditolak |
| User enumeration lewat timing | Email tak terdaftar tetap melewati verifikasi Bcrypt tiruan |
| JWT | HS256 eksplisit, `sub` wajib string numerik, signature diverifikasi, `alg=none` ditolak |
| Header pertahanan | CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` untuk API |
| CSV formula injection | Sel yang diawali `= + - @` diberi awalan `'` sebelum diekspor |
| Integritas harga tiket | Item tiket wajib merujuk sparepart/jasa katalog; harga, nama, dan estimasi dihitung server dari basis data, bukan dari body request |
| Konfigurasi produksi | `APP_ENV=production` menolak start bila secret masih placeholder atau `AUTO_SEED=true` |

> **Penting setelah update:** token lama tidak memiliki `jti` sehingga otomatis ditolak.
> Semua pengguna (termasuk akun demo) perlu **login ulang** sekali.

### 9.2 Sisa risiko yang perlu diketahui penguji

- Token disimpan di `localStorage`, sehingga tetap rentan bila ada XSS. Mitigasinya: seluruh
  output pengguna di-escape (`esc()`), CSP membatasi skrip, dan API mengirim `nosniff`.
  Jalur peningkatan: cookie `HttpOnly` + `SameSite=Strict` + CSRF token.
- Penghitung rate limit disimpan di memori proses. Untuk deployment multi-worker
  (Waitress/Gunicorn), pindahkan ke Redis atau tabel database agar konsisten antar proses.
- Registrasi masih memberi tahu bila email sudah terdaftar (409). Sudah dibatasi rate limit,
  tetapi solusi penuh memerlukan verifikasi email.
- HTTPS belum aktif di lingkungan lokal; di produksi wajib TLS di reverse proxy agar
  kredensial dan token tidak lewat jaringan dalam bentuk plaintext.
- Akun demo dengan kata sandi publik hanya untuk demo. Di produksi set `AUTO_SEED=false`
  dan `APP_ENV=production`.

### 9.3 Menjalankan uji keamanan

```powershell
python tests\security_smoke.py
```

Mencakup: SQL injection login, JWT palsu/`alg=none`/`sub` invalid, pencabutan token saat
logout dan ganti password, akun nonaktif, lockout per akun dan per IP, perilaku `TRUST_PROXY`
di belakang proxy, kebijakan kata sandi, mass assignment role, header keamanan, kepatuhan
frontend terhadap CSP, serta sanitasi CSV.
