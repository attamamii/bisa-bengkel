# Arsitektur & Perjalanan Sistem BISA

Dokumen ini menjelaskan **apa yang dipakai**, **bagaimana bagian-bagiannya
bekerja sama**, dan **bagaimana sistem berkembang dari versi paling kasar
sampai kondisi sekarang**. Untuk cara menjalankan harian, lihat `README.md`.
Untuk skor dan matriks pengujian, lihat `LAPORAN_UJI.md`.

---

## 0. Ringkasan dalam satu paragraf

BISA (Bengkel Integrated Service Application) adalah aplikasi web untuk bengkel
kendaraan. Pelanggan menuliskan keluhan, mesin diagnosis (TF-IDF + Multinomial
Naive Bayes, dengan cadangan rule-based) memperkirakan jenis kerusakan beserta
sparepart dan jasa yang dibutuhkan, pelanggan menyetujui item tambahan, mekanik
mengerjakan tiket, lalu admin/kasir menerima pembayaran, memotong stok, dan
melihat laporan pendapatan. Sistem terdiri dari **backend Flask REST API**,
**frontend SPA vanilla JavaScript**, dan **basis data relasional** (MariaDB/MySQL
untuk target SRS, SQLite untuk pengembangan). Semuanya berjalan dalam satu
proses Python, sehingga mudah didemokan di laptop tanpa infrastruktur berat.

---

## 1. Dari "kasaran" ke kondisi sekarang

### 1.1 Versi pertama (`fcc8034`, 21 Okt 2026)

Commit pertama sudah berupa aplikasi utuh, bukan potongan kode:

- Flask application factory + 6 blueprint API.
- SPA vanilla JS dengan hash router dan tema neo-brutalism.
- Autentikasi JWT + bcrypt, otorisasi tiga peran.
- Model data tiket servis, item, event audit, dan analisis AI.
- Mesin diagnosis masih **rule-based** (kamus gejala berskoring).
- SQLite sebagai jalur cepat pengembangan; MariaDB/MySQL sebagai target SRS.
- Data demo otomatis di-seed saat basis data kosong.

Pada titik ini fitur bisnisnya sudah lengkap (17 RF), tetapi kualitas
non-fungsionalnya masih "kasaran": belum ada pagination, query tiket rawan N+1,
dashboard menghitung di memori Python, belum ada CI, dan aset Swagger/font masih
mengandalkan internet.

### 1.2 Perapian struktur (`484a3f0`)

Skrip uji dan generator skema dipindahkan ke `tests/`, file sisa dibuang.
Tujuannya sederhana: root proyek hanya berisi hal yang benar-benar dipakai.

### 1.3 Dokumen SRS keluar dari repo publik (`0bb793e`, `f4a8264`)

Dokumen sumber tugas diabaikan lewat `.gitignore` agar repo publik tidak
memuat berkas pribadi/kampus.

### 1.4 Penguatan integritas & keamanan (`791acfb`, 29 Okt 2026)

- Harga dan nama item tiket **selalu diambil dari katalog server**, bukan dari
  body request. Klien tidak bisa menekan tagihan.
- Item tanpa referensi katalog ditolak.
- CSP diperbaiki; rate limit menghormati `X-Forwarded-For` hanya bila
  `TRUST_PROXY=1`.
- Ditambahkan `tests/testcase_10_fitur.py` (30 kasus normal/anomali/blocker).

### 1.5 Mesin diagnosis naik kelas (`44bc53c`, 5 Nov 2026)

- Pipeline **TF-IDF (unigram + bigram) + Multinomial Naive Bayes** dilatih dari
  korpus keluhan yang dibangkitkan katalog gejala.
- Artefak disimpan sebagai `app/ai/damage_model.joblib`.
- Rule-based tetap dipertahankan sebagai lapisan cadangan saat model tidak yakin,
  memprediksi kelas `INSPEKSI`, atau artefak tidak tersedia.
- README diselaraskan dengan implementasi sebenarnya (`1dc2dbe`).

### 1.6 Revisi optimasi & operasional (working tree saat dokumen ini ditulis)

Ini bagian yang membuat sistem terasa "siap demo serius", bukan hanya "jalan di
laptop pengembang":

| Masalah sebelumnya | Perbaikan sekarang |
| --- | --- |
| Board mekanik/dashboard memicu puluhan query (N+1) | `app/queries.py` memakai `joinedload`/`selectinload`; jumlah query datar |
| Dashboard memuat semua tiket ke memori | `SUM`/`COUNT`/`GROUP BY`/`CASE` di SQL (`app/api/admin.py`) |
| Daftar bisa mengembalikan ribuan baris | `limit`/`offset` + `meta` (`app/pagination.py`) |
| SQLite sering `database is locked` saat demo multi-peran | WAL, `busy_timeout=5000`, `foreign_keys=ON` (`app/extensions.py`) |
| Double payment / klaim ganda / approve ganda | Lock baris tiket, klaim atomik, update bersyarat, retry nomor tiket |
| Zona waktu laporan campur UTC/WITA | `app/timeutils.py`; simpan UTC, tampilkan WITA (UTC+8) |
| Swagger & font butuh internet | Aset di-host lokal di `static/vendor/` |
| Frontend menggantung saat jaringan lambat | Timeout 15 dtk + `AbortController`, cegah double submit |
| Polling notifikasi terus jalan di tab tersembunyi | Polling berhenti saat `document.hidden`, sinkron saat kembali |
| Retrain model butuh restart | Reload artefak berbasis `mtime` + lock thread |
| Tidak ada CI / deploy | `ruff`, GitHub Actions, Waitress, dan `schema_mysql.sql` sebagai rujukan DDL MySQL |

---

## 2. Tech stack dan alasan pemilihannya

| Lapisan | Teknologi | Versi | Alasan |
| --- | --- | --- | --- |
| Bahasa | Python | 3.12 | Ekosistem web + ML dalam satu bahasa |
| Web framework | Flask | 3.1 | Ringan, cocok untuk REST API dan tugas kuliah; tidak memaksa ORM/struktur |
| ORM | Flask-SQLAlchemy / SQLAlchemy | 3.1 / 2.1 | Model deklaratif, query portabel SQLite ↔ MySQL |
| Driver DB | PyMySQL | 1.2 | Pure Python, mudah dipasang di Windows |
| Basis data | MariaDB/MySQL 11 (target), SQLite (dev) | — | SRS meminta MariaDB; SQLite membuat demo tidak bergantung server |
| Autentikasi | PyJWT (HS256) + bcrypt | 2.15 / 5.0 | Token stateless, hash kata sandi lambat (12 rounds) |
| AI/ML | scikit-learn + joblib | 1.8 / 1.5 | TF-IDF + Multinomial NB klasik, artefak ringan (~300 KB) |
| Frontend | Vanilla JS ES Modules | — | Tanpa build step; mudah dibaca dosen; cukup untuk 6 halaman |
| Styling | CSS custom (neo-brutalism) | — | Identitas visual jelas, tanpa framework berat |
| Server produksi | Waitress | 3.0 | WSGI multi-thread, berjalan baik di Windows maupun Linux |
| CI | GitHub Actions + ruff | — | Regresi terdeteksi tiap push |
| Dokumentasi API | OpenAPI 3 + Swagger UI lokal | — | Kontrak API terbaca manusia dan mesin |

**Yang sengaja tidak dipakai:** React/Vue (butuh build tool), Redis (menambah
infrastruktur), Alembic (skema masih kecil dan dibuat dari model), dan ORM
async. Semua itu bisa ditambahkan nanti tanpa membongkar arsitektur.
Deployment produksi memakai PythonAnywhere + virtualenv; langkah lengkapnya
ada di `PANDUAN_DEPLOY.md`.

---

## 3. Peta arsitektur

```text
┌────────────────────────────────────────────────────────────────────┐
│  Browser (SPA vanilla JS)                                          │
│  templates/index.html + static/js/{app,api,ui}.js                  │
│  - hash router (#/customer, #/mekanik, #/admin, ...)               │
│  - fetch JSON + JWT di header Authorization                        │
│  - polling notifikasi /api/notifications                           │
└───────────────────────────────┬────────────────────────────────────┘
                                │ HTTPS/HTTP + JSON
┌───────────────────────────────▼────────────────────────────────────┐
│  Flask app (application factory: app/__init__.py)                  │
│                                                                    │
│  Middleware: ProxyFix (opsional), request-id + timing, CSP/header  │
│  Error handler: ApiError → JSON {error, fields}                    │
│                                                                    │
│  Blueprint:                                                        │
│   /api/auth          register, login, me, logout                   │
│   /api/customer      kendaraan, analisis AI, ringkasan             │
│   /api/tickets       buat tiket, detail, keputusan, nota           │
│   /api/workshop      board, klaim, item tambahan, selesai          │
│   /api/admin         master data, kasir, dashboard, CSV            │
│   /api/notifications event + item pending (polling)                │
│   /api/health        status DB + model                             │
│   /api/docs          Swagger UI (aset lokal)                       │
└───────────────┬───────────────────────────────┬────────────────────┘
                │                               │
┌───────────────▼──────────────┐   ┌────────────▼────────────────────┐
│  Lapisan domain              │   │  Mesin diagnosis (app/ai)       │
│  - security.py (JWT, bcrypt) │   │  - engine.py: ML → rule → manual│
│  - models.py (9 tabel)       │   │  - catalog.py: kamus kerusakan  │
│  - queries.py (eager load)   │   │  - train_model.py: latih ulang  │
│  - pagination.py, utils.py   │   │  - damage_model.joblib          │
│  - timeutils.py (UTC/WITA)   │   └────────────┬────────────────────┘
└───────────────┬──────────────┘                │
                │ SQLAlchemy                    │ baca harga
┌───────────────▼───────────────────────────────▼────────────────────┐
│  Basis data: MariaDB/MySQL (target) atau SQLite (dev)              │
│  users, vehicles, parts, services, tickets, ticket_items,          │
│  ticket_events, ai_analyses, revoked_tokens                        │
└────────────────────────────────────────────────────────────────────┘
```

Satu proses Flask melayani API **dan** halaman SPA. Tidak ada server terpisah
untuk frontend, sehingga demo cukup `python run.py`.

---

## 4. Struktur folder

```text
Tubes_ippl_bisa/
├── app/
│   ├── __init__.py        # application factory, header, error handler, health
│   ├── config.py          # env → konfigurasi DB/JWT/server
│   ├── extensions.py      # instance SQLAlchemy + PRAGMA SQLite
│   ├── models.py          # 9 tabel + aturan bisnis kecil (total, label)
│   ├── security.py        # JWT, bcrypt, rate limit, dekorator peran
│   ├── queries.py         # eager loading tiket (anti N+1)
│   ├── pagination.py      # limit/offset + meta
│   ├── timeutils.py       # UTC ↔ WITA
│   ├── utils.py           # validasi input, parsing angka, JSON body
│   ├── seed.py            # data demo + akun 3 peran
│   ├── openapi.py         # spec OpenAPI + halaman Swagger
│   ├── ai/
│   │   ├── catalog.py     # kamus kerusakan, sparepart, jasa
│   │   ├── engine.py      # ML + rule + manual, hot reload model
│   │   ├── train_model.py # pelatihan & evaluasi model
│   │   └── damage_model.joblib
│   └── api/               # 6 blueprint endpoint
├── static/
│   ├── css/app.css
│   ├── js/{app,api,ui}.js
│   └── vendor/            # Swagger UI + font Space Grotesk (offline)
├── templates/index.html
├── tests/                 # 5 skrip uji + generator skema
├── docs/ARSITEKTUR.md     # dokumen ini
├── scripts/backup.py
├── .github/workflows/ci.yml
├── requirements.txt, requirements-dev.txt
└── run.py                 # entry point Flask/Waitress + warmup model
```

---

## 5. Alur bisnis end-to-end

### 5.1 State machine tiket

```text
                 ┌──────────────┐
   customer buat │   menunggu   │
   tiket ───────►│              │
                 └──────┬───────┘
                        │ mekanik klaim (atomik)
                 ┌──────▼───────┐
                 │  dikerjakan  │◄──── mekanik menambah item
                 └──────┬───────┘      (pending → customer setuju)
                        │ mekanik selesai
                 ┌──────▼─────────────┐
                 │ selesai_pengerjaan │
                 └──────┬─────────────┘
                        │ kasir bayar (lock baris + potong stok)
                 ┌──────▼───────┐
                 │   selesai    │
                 └──────────────┘

   STATUS_DIBATALKAN sudah ada di model, tetapi belum diekspos sebagai endpoint.
```

Aturan penting:

- Item `pending` **tidak** dihitung ke total tagihan sampai disetujui.
- Pembayaran hanya boleh saat status `selesai_pengerjaan`; pembayaran kedua
  ditolak `409`.
- Stok dipotong saat pembayaran, bukan saat item diajukan.
- Setiap transisi menulis `ticket_events`, yang menjadi sumber timeline dan
  notifikasi.

### 5.2 Urutan pemakaian

1. **Pelanggan** daftar/masuk → tambah kendaraan → tulis keluhan di
   `POST /api/customer/analyze`.
2. Mesin diagnosis mengembalikan kerusakan, keyakinan, item sparepart/jasa, dan
   rentang estimasi (95%–115% dari subtotal, dibulatkan Rp5.000).
3. Pelanggan membuat tiket `POST /api/tickets`. Server **mengambil ulang harga**
   dari katalog dan mengabaikan harga kiriman klien.
4. **Mekanik** melihat papan antrean, mengklaim tiket, lalu menambah item baru
   bila menemukan kerusakan lain.
5. **Pelanggan** menyetujui/menolak item; total dihitung ulang.
6. Mekanik menandai selesai → **kasir** membayar (tunai/QRIS) → stok berkurang,
   nomor nota `INV-YYMMDD-XXXX` terbit.
7. **Admin** melihat dashboard, mengekspor CSV, mengelola stok/jasa/pegawai.

---

## 6. Model data

```text
users 1───* vehicles 1───* tickets *───1 users (mechanic)
  │                           │
  │                           ├──* ticket_items *──1 parts
  │                           │                 *──1 services
  │                           └──* ticket_events
  └──* ai_analyses
users 1───* revoked_tokens
```

| Tabel | Isi penting |
| --- | --- |
| `users` | nama, email unik, hash bcrypt, telepon, peran (`customer`/`mekanik`/`admin`), status aktif |
| `vehicles` | plat nomor, merek, model, tahun; milik satu user |
| `parts` | kode unik, nama, kategori, satuan, harga `NUMERIC(12,2)`, stok, stok minimum |
| `services` | kode unik, nama, kategori, harga jasa |
| `tickets` | kode unik `BISA-YYMMDD-NNN`, pelanggan, kendaraan, mekanik, keluhan, status, estimasi, total, metode bayar, `paid_at`, nomor nota |
| `ticket_items` | jenis (`part`/`service`), referensi katalog, nama snapshot, qty, harga satuan snapshot, sumber (`estimasi`/`tambahan`), status approval, alasan |
| `ticket_events` | tipe event, pesan, aktor, waktu — audit trail + notifikasi |
| `ai_analyses` | keluhan, payload JSON hasil analisis, user, waktu |
| `revoked_tokens` | `jti` token yang sudah logout, kedaluwarsa, alasan |

Detail desain:

- **Uang** disimpan `NUMERIC(12,2)` dan diserialisasi sebagai integer rupiah
  bila bulat (`money()` di `models.py`), sesuai NFR-15.
- **Waktu** disimpan UTC naive; laporan mengonversi ke WITA di `timeutils.py`.
- **Index** ditambahkan untuk pola query nyata: `(status, created_at)`,
  `(mechanic_id, status)`, `paid_at`, `(ticket_id, approval_status)`,
  `(user_id, created_at)` pada analisis.
- **Snapshot nama/harga** pada `ticket_items` membuat nota lama tidak berubah
  saat admin memperbarui harga katalog.

---

## 7. Lapisan API

Total **42 endpoint API** + 1 rute halaman SPA (`/`).

| Blueprint | Jumlah | Tanggung jawab |
| --- | ---: | --- |
| `auth` | 4 | register, login, profil, logout/revokasi token |
| `customer` | 8 | kendaraan, opsi kerusakan, analisis AI, riwayat analisis, ringkasan |
| `tickets` | 5 | daftar/detail tiket, buat tiket, keputusan item, nota |
| `workshop` | 6 | board, klaim, selesai, item tambahan, katalog baca |
| `admin` | 15 | master parts/services/mechanics, kasir+bayar, dashboard, pelanggan, CSV |
| `notifications` | 1 | event baru + item pending sejak kursor |
| app-level | 3 | `/api/health`, `/api/docs`, `/api/openapi.json` |

Konvensi respons:

```json
{ "message": "...", "ticket": { ... } }
{ "tickets": [ ... ], "meta": { "total": 120, "limit": 100, "offset": 0, "has_more": true } }
{ "error": "Pesan aman untuk pengguna", "fields": { "email": "..." } }
```

`ApiError(message, status, fields)` dipakai konsisten; error tak terduga
dikembalikan sebagai JSON 500 tanpa stack trace. Endpoint daftar memakai
`limit`/`offset` dengan batas atas 500.

---

## 8. Mesin diagnosis (RF-04/RF-05)

### 8.1 Dua lapis + mode manual

```text
teks keluhan
   │
   ├─ manual_code dikirim? ──► pakai entri katalog (confidence 96)
   │
   ├─ model tersedia? ──► TF-IDF + MultinomialNB
   │        │
   │        ├─ top prob ≥ 0,45 dan bukan INSPEKSI ──► hasil ML
   │        └─ ragu / artefak hilang ──► rule-based
   │
   └─ rule-based: skor kata kunci, minimal 2 poin, maksimal 3 kerusakan
            └─ tidak ada yang cocok ──► INSPEKSI (fallback)
```

- **Normalisasi** teks: NFKD, lowercase, buang tanda baca, rapikan spasi.
- **Kata kunci pendek** (≤3 huruf) harus cocok sebagai kata utuh agar `ac`
  tidak menangkap `macet`.
- **Pelatihan** membangkitkan korpus dari templat + kata kunci katalog, lalu
  evaluasi split tahan-uji dan cross-validation 5 lipat. Artefak menyimpan
  pipeline, akurasi, dan label `INSPEKSI`.
- **Hot reload**: `_load_model()` membandingkan `mtime`; setelah
  `python -m app.ai.train_model`, server langsung memakai model baru tanpa
  restart. Lock thread mencegah dua pemuatan bersamaan.
- **Harga tidak pernah dari teks**; engine hanya mengembalikan kode
  sparepart/jasa, lalu `Part`/`Service` dibaca dari basis data.

### 8.2 Output analisis

```json
{
  "complaint": "...",
  "fallback": false,
  "method": "ml",
  "damages": [{ "code": "REM", "name": "Sistem Rem", "severity": "tinggi",
                "advice": "...", "confidence": 87 }],
  "items": [{ "kind": "part", "part_id": 1, "name": "Kampas Rem Depan",
              "qty": 1, "unit_price": 185000, "available": true }],
  "estimate_min": 175000,
  "estimate_max": 215000,
  "engine": { "classifier": "TF-IDF + Multinomial Naive Bayes", "fallback_engine": "rule-based" }
}
```

Hasil disimpan ke `ai_analyses` agar bisa dilihat kembali di halaman riwayat.

---

## 9. Frontend SPA

- `templates/index.html` hanya cangkang: mount point `#page`, stylesheet lokal,
  modul JS.
- `static/js/api.js` — sesi (`localStorage` dengan parsing aman), `fetch`
  dengan timeout 15 detik, `AbortController`, penanganan 401 otomatis, dan
  guard double-submit untuk POST/PUT.
- `static/js/ui.js` — ikon SVG, format rupiah/tanggal, toast, modal, badge.
- `static/js/app.js` — hash router berbasis tabel rute, render per peran,
  navbar, polling notifikasi.
- Rute: landing, login, register; customer (beranda, tiket, detail, riwayat);
  mekanik (board, detail); admin (laporan, kasir, inventaris, jasa, pegawai,
  pelanggan); nota digital.
- Polling notifikasi berhenti saat tab disembunyikan dan menyinkronkan sekali
  saat tab aktif kembali. Refresh karena notifikasi mempertahankan posisi
  scroll.

Tidak ada framework dan tidak ada proses build: file statis langsung dilayani
Flask. Konsekuensinya, perubahan UI langsung terlihat setelah refresh.

---

## 10. Keamanan

| Aspek | Implementasi |
| --- | --- |
| Kata sandi | bcrypt 12 rounds; panjang 8–72 byte; tolak kata sandi lemah |
| Token | JWT HS256, masa berlaku 12 jam, `jti` unik |
| Logout | Token masuk tabel `revoked_tokens` dan ditolak saat dipakai lagi |
| Otorisasi | Dekorator `auth_required` / `roles_required`; cek kepemilikan resource (anti-IDOR) |
| Brute force | Batas per akun + per IP untuk login dan registrasi |
| Header | CSP ketat, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, HSTS bila HTTPS |
| Cache | Respons `/api/*` memakai `Cache-Control: no-store` |
| Integritas harga | Harga/nama item selalu dari katalog; estimasi diturunkan dari total resmi |
| Data pribadi | Nomor telepon dimasker pada respons umum |
| CSV | Sel yang diawali `= + - @` dinetralkan untuk mencegah CSV injection |
| Konfigurasi | Produksi menolak start bila secret placeholder/lemah atau `AUTO_SEED=true` |
| Proxy | `X-Forwarded-For` hanya dipercaya bila `TRUST_PROXY=1` |

---

## 11. Performa & konkurensi

### 11.1 Query

- Tiket selalu dimuat lewat `ticket_query()` sehingga relasi kendaraan,
  pelanggan, mekanik, item, dan event dimuat dengan jumlah query konstan.
- Dashboard, ringkasan pelanggan, dan statistik pelanggan memakai agregasi SQL
  (`SUM`, `COUNT`, `DISTINCT`, `CASE`, `GROUP BY`).
- `_today_done()` memakai rentang waktu, bukan `DATE(kolom)`, agar index tetap
  terpakai.
- Pagination mencegah respons membengkak; `meta.total` memberi info navigasi.
- SQLite memakai WAL + `busy_timeout`; MySQL memakai pool koneksi eksplisit.

### 11.2 Operasi yang rawan balapan

| Operasi | Mekanisme |
| --- | --- |
| Buat tiket | Nomor dari `MAX(kode)` + retry hingga 5 kali saat `IntegrityError` |
| Klaim tiket | `UPDATE ... WHERE status='menunggu'`; hanya satu yang dapat `rowcount=1` |
| Setujui/tolak item | `UPDATE ... WHERE approval_status='pending'`; klik kedua → `409` |
| Bayar | `SELECT ... FOR UPDATE` pada baris tiket, lalu kunci sparepart berurutan menaik (hindari deadlock) |
| Potong stok | Dilakukan setelah semua validasi lolos, dalam transaksi yang sama |

Catatan jujur: `FOR UPDATE` **tidak berefek di SQLite** (diabaikan). Di SQLite,
keamanan bergantung pada satu penulis dan update bersyarat. Jalur lock sebenarnya
baru terbukti saat dijalankan di MariaDB/MySQL (pasang server MariaDB/MySQL
secara manual lalu set `DB_ENGINE=mysql`; belum dieksekusi pada lingkungan
pengembangan ini).

---

## 12. Operasional

### 12.1 Mode jalan

| Mode | Perintah | Kapan dipakai |
| --- | --- | --- |
| Windows cepat | `Jalankan BISA.bat` | demo di laptop |
| Manual dev | `python run.py` | pengembangan |
| Waitress | `USE_WAITRESS=1 python run.py` | multi-thread, tanpa reloader |
| Multi-worker | `SKIP_BOOTSTRAP=1` + `flask init-db` sekali | produksi |

### 12.2 Konfigurasi penting

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `APP_ENV` | `development` | `production` mengaktifkan pemeriksaan ketat |
| `DB_ENGINE` | `mysql` | `sqlite` untuk dev |
| `DATABASE_URL` | — | Menimpa seluruh konfigurasi DB |
| `AUTO_SEED` | `true` | Isi data demo saat DB kosong |
| `SKIP_BOOTSTRAP` | `0` | Matikan create/seed otomatis |
| `USE_WAITRESS`, `HOST`, `PORT` | `0`, `127.0.0.1`, `5000` | Server |
| `TRUST_PROXY` | `0` | Percaya header proxy |
| `WARMUP_MODEL` | `1` | Muat model saat startup |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `10`, `20` | Pool MySQL |

### 12.3 Backup

`python scripts/backup.py --keep 14` membuat salinan basis data dan menyimpan
14 berkas terakhir.

### 12.4 Observability

- Setiap respons diberi `X-Request-ID`.
- Request ≥500 ms atau status ≥500 dicatat sebagai warning berisi method, path,
  status, dan durasi.
- `/api/health` melaporkan status DB, jenis engine, status model, dan akurasi.

---

## 13. Pengujian

Lima skrip, total **212 pemeriksaan otomatis**, semuanya memakai basis data
SQLite terpisah di `tests/` sehingga tidak mengubah data demo:

| Skrip | Jumlah | Fokus |
| --- | ---: | --- |
| `tests/smoke.py` | 25 | alur end-to-end: daftar → analisis → tiket → klaim → item → setujui → selesai → bayar → nota |
| `tests/fitur_check.py` | 98 | 17 RF, tiap kasus diberi label `happy` / `bad` / `blocker` |
| `tests/testcase_10_fitur.py` | 30 | matriks 10 fitur: normal / anomaly / blocker |
| `tests/security_smoke.py` | 49 | JWT, revokasi, rate limit, header, IDOR, integritas harga, CSV injection, konfigurasi produksi |
| `tests/optimization_check.py` | 10 | WAL, N+1, pagination, agregasi SQL, uang integer, aset lokal, keunikan kode tiket |

CI `.github/workflows/ci.yml` menjalankan `ruff check`, `compileall`, dan kelima
skrip pada setiap push/PR. Perintah lokal:

```powershell
python tests\smoke.py
python tests\fitur_check.py
python tests\testcase_10_fitur.py
python tests\security_smoke.py
python tests\optimization_check.py
```

Status terakhir di lingkungan pengembangan: **25/25, 98/98, 30/30, 49/49,
10/10 lulus**.

---

## 14. Batasan yang masih ada

1. **MariaDB/MySQL belum dieksekusi di mesin ini.** Jalur kode, dialek, pool,
   dan `FOR UPDATE` sudah disiapkan; pembuktiannya perlu memasang MariaDB/MySQL
   manual lalu menjalankan dengan `DB_ENGINE=mysql`.
2. **Uji beban ≥50 koneksi belum dijalankan.** Yang ada baru uji query count
   dan pagination, bukan benchmark konkurensi penuh.
3. **Rate limiter masih in-memory per proses.** Bila aplikasi dijalankan
   multi-worker, batas efektif menjadi N kali lipat. Solusi berikutnya:
   Redis atau tabel DB.
4. **Tanpa migrasi Alembic.** Skema dibuat dari model; perubahan kolom di
   produksi harus ditangani manual.
5. **Token disimpan di `localStorage`.** Rentan bila ada XSS; CSP ketat
   mengurangi risiko, tetapi cookie `httpOnly` + CSRF token lebih kuat.
6. **Model dilatih dari korpus sintetis** yang dibangkitkan katalog, bukan
   keluhan pelanggan nyata. Akurasinya cukup untuk demo, bukan untuk produksi.
7. **Pembatalan tiket belum diekspos** meski `STATUS_DIBATALKAN` sudah ada.
8. **Regresi visual belum menyeluruh.** Baru beberapa halaman diverifikasi
   lewat tangkapan layar di `docs/bukti/`.

---

## 15. Urutan membaca kode (untuk presentasi/dosen)

1. `app/__init__.py` — bagaimana aplikasi dirakit, header, error, health.
2. `app/config.py` — dari `.env` menjadi koneksi DB dan opsi runtime.
3. `app/models.py` — tabel dan aturan bisnis kecil.
4. `app/security.py` — JWT, bcrypt, rate limit, dekorator peran.
5. `app/api/auth.py` → `customer.py` → `tickets.py` → `workshop.py` →
   `admin.py` — alur bisnis berurutan.
6. `app/ai/engine.py` + `catalog.py` — mesin diagnosis.
7. `static/js/app.js` + `api.js` — bagaimana UI memanggil API.
8. `tests/fitur_check.py` — bukti setiap RF berjalan.

Dengan urutan ini, audiens melihat sistem dari "kerangka" ke "fitur", lalu ke
"bukti", bukan langsung tenggelam di detail satu endpoint.
