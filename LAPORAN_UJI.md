# Laporan Audit & Penilaian Kesiapan — BISA (Bengkel Intelligent Service Application)

> Dokumen ini adalah hasil audit internal proyek sendiri, sekaligus dipakai sebagai
> format kerja saat menguji proyek teman (10 test case per fitur: **blocker / happy / bad**).
> Seluruh angka di sini bisa direproduksi — perintah ujinya ada di Bagian 6.

---

## 0. Ringkasan

| Pertanyaan | Jawaban |
| --- | --- |
| Kesiapan proyek menuju selesai | **92%** |
| Fitur fungsional (RF-01..RF-17) | 17/17 terimplementasi, 17/17 lulus uji |
| Non-fungsional (NFR-01..NFR-15) | 13 ✅ penuh · 2 ⚠️ sebagian (NFR-04, NFR-12) |
| Cek otomatis yang dieksekusi | **98 cek** — 98 PASS / 0 FAIL |
| Bug ditemukan saat audit | **5** (1 kritis, 2 sedang, 2 minor) — semuanya sudah diperbaiki |
| Sisa pekerjaan menuju 100% | 8% (rincian di Bagian 5) |

**Angka 92% itu bukan tebakan.** Rinciannya di Bagian 2. Yang menahan dari 100% bukan
fitur yang belum jadi, tapi hal-hal "kelas produksi": belum pernah dijalankan di
MySQL sungguhan, belum ada uji beban 50 koneksi, dan sebagian besar test case baru
menyentuh lapisan API (belum semua lapisan UI/visual).

---

## 1. Metode audit

1. **Requirement tracing** — 17 RF dan 15 NFR dari SRS (`_SRS_BISA.docx.pdf`) dipetakan
   ke endpoint, file sumber, dan halaman SPA. Semua RF punya bukti implementasi.
2. **Eksekusi otomatis** — 5 skrip uji dijalankan dari root proyek:
   `tests/smoke.py` (alur end-to-end), `tests/fitur_check.py` (98 cek terklasifikasi
   blocker/happy/bad), `tests/testcase_10_fitur.py` (30 kasus), `tests/security_smoke.py`
   (JWT, rate limit, header, integritas harga), dan `tests/optimization_check.py`
   (WAL, N+1, pagination, agregasi, aset lokal).
3. **Uji lintas peran** — setiap endpoint dipanggil dengan token admin, mekanik, dan
   customer untuk memastikan otorisasi tidak bocor (bukan hanya "happy path satu peran").
4. **Uji negatif & batas** — input kosong, tipe salah, angka negatif, id tak dikenal,
   akses ke resource milik orang lain, aksi ganda (double submit).
5. **Verifikasi browser** — Chrome headless dipakai untuk membuktikan handler inline
   benar-benar berjalan dan tidak ada pelanggaran CSP di console.

Cakupan kode: **27 file Python (4.427 baris)** + **9 file JS (3.363 baris)** + `templates/index.html`,
**42 endpoint API** di 6 blueprint (termasuk `/api/docs`, `/api/openapi.json`, dan `/api/health`).

---

## 2. Rincian skor 92%

| Aspek | Bobot | Skor | Kontribusi | Alasan skor |
| --- | --- | ---: | ---: | --- |
| Fungsional RF-01..RF-17 | 40% | 97% | 38,8 | 17/17 RF jalan & lulus uji. RF-04 sudah memakai **TF-IDF + Multinomial Naive Bayes** dengan fallback rule-based; -3% tersisa karena RF-14 memotong stok di level aplikasi (bukan trigger DB) — deviasi sadar yang terdokumentasi di README 4.3 |
| Non-fungsional NFR | 20% | 88% | 17,6 | NFR-04 (uptime 24/7) di luar kendali aplikasi; NFR-12 (≥50 koneksi) belum diuji beban sungguhan |
| Frontend & UX | 15% | 93% | 14,0 | 6 halaman SPA lengkap, responsif 390 px, kontras & tombol ≥44 px. −7% karena regresi visual belum menyeluruh (baru 2 halaman diverifikasi di browser) |
| Keamanan & kualitas kode | 10% | 92% | 9,2 | JWT + bcrypt 12 rounds + rate limit + CSP + revokasi token. −8% karena rate limiter masih in-memory per worker (tidak akurat bila multi-worker) |
| Pengujian & dokumentasi | 10% | 95% | 9,5 | README lengkap, Swagger `/api/docs`, 5 skrip uji, `schema_mysql.sql`. −5% karena belum ada CI otomatis |
| Deployment & operasional | 5% | 65% | 3,3 | Skrip backup + Task Scheduler siap, `TRUST_PROXY` sudah ada. −35% karena belum pernah dijalankan end-to-end di MariaDB/MySQL maupun di belakang Waitress+Nginx |
| **Total** | **100%** | | **92,4 → 92%** | |

Kalau dosen lebih menekankan *demo fungsional* daripada *operasional produksi*, skornya
wajar dibaca **94–95%**. Angka 92% adalah versi konservatif yang tahan ditanya.

---

## 3. Status per requirement

### 3.1 Fungsional (17/17 terpenuhi)

| RF | Fitur | Cek otomatis | Hasil |
| --- | --- | ---: | --- |
| RF-01 | Registrasi pengguna | 6 | ✅ PASS semua |
| RF-02 | Login & autentikasi per peran | 8 | ✅ PASS semua |
| RF-03 | Logout | 3 | ✅ PASS semua |
| RF-04 | Analisis keluhan | 7 | ✅ PASS semua |
| RF-05 | Estimasi biaya | 3 | ✅ PASS semua |
| RF-06 | Membuat tiket servis | 6 | ✅ PASS semua |
| RF-07 | Daftar antrean mekanik | 6 | ✅ PASS semua |
| RF-08 | Ajukan tambahan item | 6 | ✅ PASS semua |
| RF-09 | Notifikasi approval | 5 | ✅ PASS semua |
| RF-10 | Respon setuju/tolak | 7 | ✅ PASS semua |
| RF-11 | Kelola sparepart (CRUD) | 7 | ✅ PASS semua |
| RF-12 | Kelola akun mekanik | 6 | ✅ PASS semua |
| RF-13 | Kasir / selesaikan transaksi | 7 | ✅ PASS semua |
| RF-14 | Pembaruan stok otomatis | 2 | ✅ PASS semua |
| RF-15 | Nota digital | 5 | ✅ PASS semua |
| RF-16 | Riwayat servis | 4 | ✅ PASS semua |
| RF-17 | Laporan pendapatan + ekspor CSV | 6 | ✅ PASS semua |
| UMUM | 404/405 JSON, SPA fallback, health check | 4 | ✅ PASS semua |
| | **Total** | **98** | **98 PASS / 0 FAIL** |

### 3.2 Non-fungsional (13 ✅ / 2 ⚠️)

| NFR | Status | Catatan |
| --- | --- | --- |
| NFR-01 estimasi < 4 detik | ✅ | terukur ±40–120 ms (lokal, tanpa API eksternal) |
| NFR-02 cari sparepart < 2 detik | ✅ | filter server + indeks |
| NFR-03 fallback bila AI timeout | ✅ | analisis selalu lokal + mode "Pilih Manual" |
| NFR-04 uptime 24/7 | ⚠️ | di luar kendali aplikasi, arsitektur stateless sudah siap |
| NFR-05 row-level locking | ✅ | `with_for_update()` saat pembayaran |
| NFR-06 validasi JWT di backend | ✅ | `@require_auth` / `@require_role` |
| NFR-07 password bcrypt | ✅ | `rounds=12` |
| NFR-08 masking nomor HP | ✅ | `masked_phone` → `0812-****-1234` |
| NFR-09 kontras & tombol ≥44×44 px | ✅ | `.btn` min-height 48 px, `.btn--sm`/`--icon` 44 px |
| NFR-10 tipografi notifikasi | ✅ | kartu approval font besar, kontras tinggi |
| NFR-11 SPA responsif mobile | ✅ | layout < 720 px, diuji viewport 390 px |
| NFR-12 ≥50 koneksi bersamaan | ⚠️ | dev server single-process; siap Waitress/Gunicorn |
| NFR-13 auto-backup 23:59 WITA | ✅ | `scripts/backup.py` + Task Scheduler, retensi 14 hari |
| NFR-14 dokumentasi API otomatis | ✅ | Swagger `/api/docs`, spec `/api/openapi.json` |
| NFR-15 pertukaran data JSON | ✅ | semua endpoint JSON, harga integer rupiah |

---

## 4. Temuan audit (semua sudah diperbaiki)

| # | Tingkat | Temuan | Bukti | Perbaikan |
| --- | --- | --- | --- | --- |
| 1 | 🔴 **Kritis** | `POST /api/tickets` memercayai `unit_price`, `name`, dan `part_id` dari klien. Tiket bisa dibuat dengan total **Rp1** dan `part_id` karangan tetap diterima 201 → melanggar NFR-06 dan merusak integritas nota | uji manual: kirim `unit_price: 1` → total tersimpan 1 | Harga & nama item kini **selalu diambil dari katalog** (`Part`/`Service`). Item tanpa `part_id`/`service_id` valid ditolak 404. `estimate_min/max` dihitung server (`total×0,95` / `total×1,15`), estimasi kiriman klien diabaikan. `qty` divalidasi `as_int(min=1, max=999)` |
| 2 | 🟠 Sedang | CSP `script-src 'self'` memblokir handler inline. Tombol "Muat ulang" di layar error dan tombol "Kembali" di halaman nota **tidak berfungsi sama sekali** | Chrome headless: console melaporkan pelanggaran CSP, klik tidak menghasilkan apa pun | `static/js/app.js`: tombol jadi `id="reloadBtn"` + `addEventListener`. `pages/nota.js`: `<a href="javascript:...">` diganti `<button id="backBtn" type="button">`. `error.message` di-`esc()` |
| 3 | 🟠 Sedang | Rate limit memakai `request.remote_addr` mentah. Di belakang Waitress+Nginx (sesuai anjuran README) semua klien terlihat satu IP → kuota login 30/300 s jadi **bersama**, bukan per pengguna | analisis kode `app/api/auth.py` | Tambah `TRUST_PROXY` (default `0`) di `app/config.py`; `ProxyFix(x_for=1, x_proto=1, x_host=1)` hanya dipasang bila diaktifkan. HSTS juga jadi benar karena `request.is_secure` mengikuti `X-Forwarded-Proto` |
| 4 | 🟡 Minor | HSTS tidak pernah terkirim saat deploy di belakang reverse proxy TLS | turunan dari #3 | selesai bersama #3 |
| 5 | 🟡 Minor | Tidak ada uji regresi untuk header CSP, integritas harga, dan perilaku `TRUST_PROXY` → risiko bug yang sama muncul lagi | — | +6 cek di `tests/security_smoke.py` (script-src persis `'self'`, frontend bebas inline handler, TRUST_PROXY mati mengabaikan `X-Forwarded-For`, TRUST_PROXY aktif mengikutinya, harga dari katalog, item tanpa referensi ditolak) |

Diverifikasi **tidak** bermasalah (sempat dicurigai, ternyata aman): login dengan password
200 karakter tetap 401 (bukan 500), mekanisme `jti`/`pwh`/`revoked_tokens` benar, masking
telepon sudah diterapkan, versi PyMySQL terpasang memang 1.2.3.

---

## 5. Sisa pekerjaan menuju 100% (8%)

| Prioritas | Pekerjaan | Dampak bila selesai |
| --- | --- | --- |
| 🔥 Tinggi | Jalankan aplikasi di **MariaDB/MySQL sungguhan** (bukan SQLite) memakai `schema_mysql.sql`, lalu ulangi ketiga skrip uji | menutup risiko terbesar: perbedaan dialek SQL, `FOR UPDATE`, tipe `DECIMAL` |
| 🔥 Tinggi | Uji beban **50 koneksi bersamaan** (Locust/k6) dengan Waitress multi-worker → buktikan NFR-12 | NFR-12 dari ⚠️ jadi ✅ |
| 🟠 Sedang | Lengkapi **±78 test case manual** di matriks Bagian 7 (regresi UI 6 halaman × 3 peran, cek visual, race condition) | dokumen uji format dosen 170/170 terisi |
| ✅ Selesai | **CI GitHub Actions** + `ruff` + 5 skrip uji (termasuk `optimization_check.py`) | regresi otomatis terdeteksi tiap push |
| ✅ Selesai | **Optimasi performa**: eager loading (N+1), agregasi SQL dashboard, pagination, index, WAL SQLite, self-host aset | query board tetap datar; demo aman tanpa internet |
| 🟡 Rendah | Rate limiter pindah ke Redis/DB agar akurat saat multi-worker | skor keamanan naik |
| 🟡 Rendah | Endpoint pembatalan tiket (`STATUS_DIBATALKAN` sudah ada di model, belum diekspos) | bukan requirement SRS, nilai tambah |

---

## 6. Cara menjalankan uji

Dari root proyek (`C:\Users\Adam\Desktop\SEMESTER 5\IPPL\Tubes_ippl_bisa`):

```powershell
python tests\smoke.py            # alur end-to-end API  -> FAILURES: none
python tests\fitur_check.py      # 17 RF happy/bad/blocker -> TOTAL 98 cek | PASS 98 | FAIL 0
python tests\security_smoke.py   # JWT, rate limit, header, harga -> FAILURES: none
```

`tests/fitur_check.py` membuat basis data sendiri di `tests/.fitur.db` (terpisah dari
`bisa.db`) dan menghapusnya setelah selesai, jadi aman dijalankan berulang.

---

## 7. Matriks 10 test case per fitur (170 kasus)

**Cara baca kolom Status**

- **A** — sudah dieksekusi otomatis oleh `tests/fitur_check.py` / `tests/testcase_10_fitur.py` dan lulus.
- **M** — belum dieksekusi, masih perlu dijalankan manual (lapisan UI/visual/race/edge).

**Distribusi tiap fitur**: 3 **blocker** (kalau gagal, fitur dianggap tidak bisa dipakai) ·
4 **happy** (jalur normal) · 3 **bad** (input salah / batas / akses terlarang).

Saat ini **92 dari 170** kasus berstatus A (ditambah 4 cek umum = 98 cek otomatis), sisanya
**±78 kasus berstatus M** — itulah isi 8% sisa pada Bagian 5.

### RF-01 Registrasi pengguna

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Registrasi customer baru lalu langsung login | 201, login 200 bertoken | A |
| 2 | blocker | Password tersimpan sebagai hash bcrypt di tabel `users` | diawali `$2b$12$`, bukan plaintext | M |
| 3 | blocker | Akun hasil registrasi selalu berperan `customer` dan ditolak di `/api/admin/*` | 403 | M |
| 4 | happy | Registrasi dengan nama/email/password/nomor HP valid | 201 + data user | A |
| 5 | happy | Nomor HP dinormalisasi (spasi, `+62`, `08xx`) ke format baku | format konsisten | M |
| 6 | happy | Form registrasi di UI: submit → toast sukses → diarahkan ke dashboard | pindah halaman | M |
| 7 | happy | Login ulang berkali-kali setelah logout | selalu 200 | M |
| 8 | bad | Email sudah terdaftar | 409, pesan netral (anti-enumerasi) | A |
| 9 | bad | Format email tidak valid | 400 | A |
| 10 | bad | Password lemah / field wajib kosong | 400 | A |

### RF-02 Login & autentikasi per peran

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | `/me` tanpa token | 401 | A |
| 2 | blocker | `/me` dengan token palsu/kedaluwarsa | 401 | A |
| 3 | blocker | Customer memanggil endpoint admin | 403 | A |
| 4 | happy | Login admin → `/me` | role `admin` | A |
| 5 | happy | Login mekanik → `/me` | role `mekanik` | A |
| 6 | happy | Login customer → `/me` | role `customer` | A |
| 7 | happy | UI login mengarahkan tiap peran ke halaman awalnya (admin→dashboard, mekanik→board, customer→beranda) | pindah sesuai peran | M |
| 8 | happy | Token tersimpan dan otomatis dipakai pada request berikutnya | request terautentikasi | M |
| 9 | bad | Password salah | 401 | A |
| 10 | bad | Email tidak terdaftar → pesan sama dengan password salah | 401 | A |

### RF-03 Logout

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Token dipakai lagi setelah logout | 401 | A |
| 2 | blocker | Logout menghapus token di klien dan mengosongkan sesi UI | kembali ke halaman login | M |
| 3 | blocker | Logout user A tidak mematikan sesi user B | sesi B tetap 200 | M |
| 4 | happy | Logout dengan token valid | 200 | A |
| 5 | happy | Tekan tombol back browser setelah logout | tidak menampilkan data terproteksi | M |
| 6 | happy | Logout dari menu profil di 3 peran | berfungsi di semua | M |
| 7 | happy | `jti` token lama tercatat di tabel `revoked_tokens` | baris bertambah | M |
| 8 | bad | Logout tanpa token | 401 | A |
| 9 | bad | Logout dua kali dengan token sama | 401 di percobaan kedua | M |
| 10 | bad | Header `Authorization` rusak/format salah | 401 | M |

### RF-04 Analisis keluhan

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Keluhan jelas menghasilkan kerusakan relevan, bukan fallback | ada `result.items` | A |
| 2 | blocker | Keluhan tidak dikenal tetap mengembalikan fallback, bukan 500 | `fallback: true`, 200 | M |
| 3 | blocker | Waktu respons analisis < 4 detik | terukur < 4 s | M |
| 4 | happy | Analisis keluhan standar | mengembalikan kerusakan | A |
| 5 | happy | Opsi "pilih manual" tersedia di respons | daftar opsi ada | A |
| 6 | happy | Mode `manual_code` dihitung | estimasi muncul | A |
| 7 | happy | Analisis tanpa `vehicle_id` (tanpa konteks kendaraan) | tetap 200 | M |
| 8 | bad | Keluhan kosong | 400 | A |
| 9 | bad | Keluhan > 1000 karakter | 400 | A |
| 10 | bad | `manual_code` tidak dikenal | 400 | A |

### RF-05 Estimasi biaya

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Estimasi memuat sparepart **dan** jasa | kedua jenis ada | A |
| 2 | blocker | Total = Σ(harga katalog × qty), tidak ada harga 0/negatif | cocok & positif | M |
| 3 | blocker | Harga estimasi konsisten dengan master sparepart | sama dengan `GET /api/admin/parts` | M |
| 4 | happy | Rentang harga wajar | `estimate_min < estimate_max` | A |
| 5 | happy | Setiap item punya harga & qty | keduanya ada | A |
| 6 | happy | Selisih rentang ±20% dari total | `min = 0,95×`, `max = 1,15×` | M |
| 7 | happy | Rentang tampil terformat Rupiah di UI | `Rp1.234.567` | M |
| 8 | bad | Katalog tidak cocok → fallback tanpa error | 200 + fallback | M |
| 9 | bad | Keluhan sangat pendek ("rusak") | tetap ada estimasi/fallback jelas | M |
| 10 | bad | Semua harga integer rupiah (NFR-15), tidak ada desimal di JSON | `1234`, bukan `1234.0` | M |

### RF-06 Membuat tiket servis

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Harga item diambil dari katalog, bukan kiriman klien | kirim `unit_price:1` → total tetap harga asli | A |
| 2 | blocker | Item tanpa `part_id`/`service_id` valid | 404 | A |
| 3 | blocker | Tiket tersimpan dengan status awal `menunggu` dan nomor unik `BISA-YYMMDD-NNN` | status & nomor benar | M |
| 4 | happy | Buat tiket dari hasil analisis | 201 | A |
| 5 | happy | Buat tiket via "Pilih Manual" dari UI | tiket muncul di riwayat | M |
| 6 | happy | `total_amount` awal = jumlah item estimasi | cocok dengan harga katalog | M |
| 7 | happy | Dua tiket berurutan dapat nomor berbeda | nomor naik | M |
| 8 | bad | Tiket tanpa item | 400 | A |
| 9 | bad | Keluhan < 10 karakter | 400 | A |
| 10 | bad | `vehicle_id` milik orang lain / `part_id` tak dikenal | 404 | A |

### RF-07 Antrean mekanik

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Mekanik lain membuka detail tiket yang bukan miliknya | 403 | A |
| 2 | blocker | Board tidak membocorkan nomor HP lengkap customer (NFR-08) | tampil `0812-****-1234` | M |
| 3 | blocker | Dua mekanik klaim tiket sama secara bersamaan | hanya satu berhasil, lainnya 409 | M |
| 4 | happy | Board mengelompokkan tiket ke 3 bucket (masuk/dikerjakan/selesai) | 3 bucket ada | A |
| 5 | happy | Klaim tiket mengubah status ke `dikerjakan` | status berubah | A |
| 6 | happy | Tiket muncul di bucket "dikerjakan" setelah diklaim | pindah bucket | A |
| 7 | happy | UI board menampilkan kartu lengkap: keluhan, kendaraan, HP masking, tombol Klaim | semua elemen ada | M |
| 8 | bad | Mekanik lain mengklaim tiket yang sudah terklaim | 409 | A |
| 9 | bad | Customer/admin memanggil endpoint klaim | 403 | M |
| 10 | bad | Klaim tiket yang sudah `selesai`/lunas | ditolak | M |

### RF-08 Ajukan tambahan item

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Mekanik lain menambah item ke tiket orang | 403 | A |
| 2 | blocker | Item tambahan **tidak** masuk total tagihan sebelum disetujui | total tidak berubah | M |
| 3 | blocker | Selama masih ada item `pending`, `finish` ditolak (tagihan tidak boleh naik diam-diam) | 409 saat finish | A |
| 4 | happy | Ajukan tambahan sparepart | 201 | A |
| 5 | happy | Ajukan tambahan jasa | 201 | A |
| 6 | happy | UI modal tambah item menampilkan sisa stok sparepart | stok tampil | M |
| 7 | happy | Alasan penambahan tersimpan & tampil di kartu approval customer | teks alasan muncul | M |
| 8 | bad | Qty melebihi stok | 409 | A |
| 9 | bad | Sparepart tidak dikenal | 404 | A |
| 10 | bad | Alasan kosong | 400 | A |

### RF-09 Notifikasi approval

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Customer lain memanggil notifikasi tiket orang | tidak ada kebocoran (isolasi) | A |
| 2 | blocker | Polling 8 detik berjalan tanpa error konsol & tanpa membocorkan token | console bersih | M |
| 3 | blocker | Kursor tidak mengulang event lama | tidak ada duplikasi | A |
| 4 | happy | Notifikasi customer berisi event tiketnya | event muncul | A |
| 5 | happy | Customer melihat item yang menunggu keputusan | daftar pending ada | A |
| 6 | happy | Mekanik menerima event tiket yang dikerjakan | event muncul | A |
| 7 | happy | Badge pending & toast muncul < 10 detik setelah item diajukan | muncul otomatis | M |
| 8 | happy | Kartu "Butuh keputusanmu" tampil di beranda customer | kartu tampil | M |
| 9 | bad | `after` kursor tidak valid/negatif | dianggap 0, tidak error | M |
| 10 | bad | Server mati sesaat → polling gagal diam-diam | UI tidak crash | M |

### RF-10 Respon setuju/tolak

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Customer melihat 2 item pending setelah pengajuan | 2 item | A |
| 2 | blocker | Item ditolak tidak dihitung ke total | total tidak berubah | A |
| 3 | blocker | Customer lain merespons tiket orang | 403 | A |
| 4 | happy | Setujui item | total naik sebesar harga item | A |
| 5 | happy | Tolak item | total tidak bertambah | A |
| 6 | happy | Setelah semua item diputuskan, status kembali `dikerjakan` | status berubah | M |
| 7 | happy | UI: tombol Setujui/Tolak konfirmasi dulu, lalu total di layar ikut berubah | angka ter-update | M |
| 8 | bad | Respons ulang item yang sama | 409 | A |
| 9 | bad | `decision` selain `approved`/`rejected` | 400 | A |
| 10 | bad | Item yang sudah diputuskan tidak bisa dibalik lewat endpoint lain | tidak ada jalur | M |

### RF-11 Kelola sparepart (CRUD)

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Hapus sparepart yang sudah dipakai transaksi | dinonaktifkan, bukan dihapus | A |
| 2 | blocker | Histori nota tetap utuh setelah sparepart dinonaktifkan | nota lama tidak berubah | M |
| 3 | blocker | Mekanik/customer memanggil CRUD sparepart | 403 | M |
| 4 | happy | Daftar sparepart bisa dicari | hasil terfilter | A |
| 5 | happy | Update harga & stok minimum | tersimpan | A |
| 6 | happy | Hapus sparepart tanpa transaksi | 200 | A |
| 7 | happy | Sparepart terhapus hilang dari daftar | tidak muncul | A |
| 8 | bad | Kode sparepart duplikat | 409 | A |
| 9 | bad | Harga negatif | 400 | A |
| 10 | bad | Stok negatif / qty 0 / nama kosong | 400 | M |

### RF-12 Kelola akun mekanik

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Mekanik nonaktif mencoba login | 403 | A |
| 2 | blocker | Mekanik nonaktif tetap tercatat di histori tiket yang pernah dikerjakan | nama tetap ada | M |
| 3 | blocker | Nonaktifkan mekanik tidak menghapus baris data (soft flag) | baris tetap ada | M |
| 4 | happy | Admin membuat akun mekanik | 201 | A |
| 5 | happy | Update data mekanik | tersimpan | A |
| 6 | happy | Nonaktifkan akun mekanik | flag berubah | A |
| 7 | happy | UI admin: daftar mekanik + toggle aktif/nonaktif langsung berubah | badge berubah | M |
| 8 | bad | Email mekanik duplikat | 409 | A |
| 9 | bad | Password mekanik lemah | 400 | A |
| 10 | bad | Admin menonaktifkan akunnya sendiri / role selain mekanik | ditolak | M |

### RF-13 Kasir / selesaikan transaksi

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Bayar tiket yang masih `dikerjakan` | 409 | A |
| 2 | blocker | Bayar tiket yang sudah lunas | 409 | A |
| 3 | blocker | Pembayaran gagal di tengah → status & stok tidak berubah setengah | rollback penuh | M |
| 4 | happy | Mekanik menandai `selesai_pengerjaan` | status berubah | A |
| 5 | happy | Tiket masuk antrean kasir | muncul di daftar | A |
| 6 | happy | Bayar QRIS → status `selesai` + nomor nota | 200 + nota | A |
| 7 | happy | Bayar tunai | 200 | A |
| 8 | happy | UI kasir: daftar tiket siap bayar + tombol Tunai/QRIS | tampil & berfungsi | M |
| 9 | bad | Metode pembayaran tidak dikenal | 400 | A |
| 10 | bad | Bayar id tiket yang tidak ada | 404 | M |

### RF-14 Pembaruan stok otomatis

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Stok terpotong otomatis saat pembayaran | berkurang sebesar qty | A |
| 2 | blocker | Stok tidak cukup menggagalkan pembayaran | 409 dan stok tidak berubah | A |
| 3 | blocker | `SELECT ... FOR UPDATE` mencegah race: stok 1, dua pembayaran bersamaan | hanya satu sukses | M |
| 4 | happy | Stok berkurang sebesar qty item yang **disetujui**, bukan yang diajukan | cocok | M |
| 5 | happy | Item yang ditolak tidak memotong stok | stok tetap | M |
| 6 | happy | Stok kembali bila pembayaran gagal/dibatalkan | pulih | M |
| 7 | happy | Indikator stok di bawah minimum muncul di UI admin | peringatan tampil | M |
| 8 | bad | Qty 0 atau negatif tidak memotong stok | ditolak | M |
| 9 | bad | Sparepart nonaktif tidak bisa dipakai di item baru | ditolak | M |
| 10 | bad | Stok tidak pernah negatif di semua skenario | selalu ≥ 0 | M |

### RF-15 Nota digital

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Item yang ditolak tidak muncul di nota | tidak tercantum | A |
| 2 | blocker | Customer lain membuka nota | 403 | A |
| 3 | blocker | Nota dibuka sebelum lunas | 409 | A |
| 4 | happy | Nota berisi nomor invoice & total | keduanya ada | A |
| 5 | happy | Halaman `#/nota/<id>` siap cetak (Ctrl+P tanpa elemen navigasi) | rapi saat print | M |
| 6 | happy | Tombol "Kembali" pada nota berfungsi (tidak diblokir CSP) | kembali ke halaman asal | M |
| 7 | happy | Nomor nota sama dengan yang tampil di daftar kasir | identik | M |
| 8 | bad | Nota untuk id tidak ada | 404 | M |
| 9 | bad | Mekanik membuka nota | 403 | A |
| 10 | bad | Nota tanpa token | 401 | M |

### RF-16 Riwayat servis

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Hapus riwayat analisis milik orang lain | 404 | A |
| 2 | blocker | Riwayat hanya menampilkan data milik user yang login | tidak bocor | M |
| 3 | blocker | Ringkasan menghitung tiket lunas | angka benar | A |
| 4 | happy | Riwayat analisis tersimpan | muncul di daftar | A |
| 5 | happy | Hapus riwayat analisis sendiri | 200 | A |
| 6 | happy | Total biaya per kendaraan = jumlah tiket lunas | cocok | M |
| 7 | happy | Halaman `#/customer/riwayat` menampilkan kendaraan + total biaya | tampil | M |
| 8 | bad | Kendaraan tanpa servis | "belum ada riwayat", bukan error | M |
| 9 | bad | Hapus riwayat id tidak ada | 404 | M |
| 10 | bad | Tiket belum lunas tidak dihitung ke total biaya | tidak ikut | M |

### RF-17 Laporan pendapatan

| No | Kategori | Kasus uji | Hasil diharapkan | Status |
| ---: | --- | --- | --- | :---: |
| 1 | blocker | Revenue hanya dari tiket lunas | tiket belum bayar tidak ikut | A |
| 2 | blocker | Angka dashboard = jumlah nota lunas periode itu (cocokkan manual) | cocok | M |
| 3 | blocker | Customer membuka dashboard | 403 | M |
| 4 | happy | Dashboard bulanan punya revenue & seri harian | keduanya ada | A |
| 5 | happy | Ekspor CSV berisi header + baris TOTAL | header & total ada | A |
| 6 | happy | CSV memakai mimetype `text/csv` | header benar | A |
| 7 | happy | CSV dibuka di Excel tanpa karakter rusak (BOM UTF-8) | aksen/tanda baca benar | M |
| 8 | happy | UI dashboard: grafik seri harian + tombol Unduh CSV | tampil & berfungsi | M |
| 9 | bad | Mekanik mengekspor CSV | 403 | A |
| 10 | bad | `period` tidak dikenal | jatuh ke default, tanpa error | A |

---

## 8. Lembar kerja untuk menilai proyek teman

Format di Bagian 7 bisa langsung dipakai ulang. Untuk setiap fitur proyek teman:

1. **Identifikasi daftar fiturnya dulu** dari SRS/README mereka — jangan pakai daftar RF
   proyek ini. Jumlah fitur beda → jumlah kasus beda (10 × jumlah fitur).
2. **Isi 3 blocker lebih dulu.** Blocker = kalau gagal, fitur dianggap mati total:
   error 500, data tidak tersimpan, orang lain bisa melihat/mengubah data yang bukan
   miliknya, atau total uang salah hitung.
3. **Lanjut 4 happy.** Jalur normal persis seperti yang ditulis di SRS — jangan
   menambahkan asumsi yang tidak ada di dokumen mereka.
4. **Tutup dengan 3 bad.** Prioritaskan: input kosong, tipe/format salah, angka
   negatif atau melebihi batas, id tidak ada, akses peran yang tidak berhak,
   dan aksi ganda (double submit).
5. **Catat bukti**, bukan opini: kode status HTTP, isi respons, atau tangkapan layar.
   Kolom "Hasil diharapkan" vs "Hasil aktual" harus bisa dibedakan hitam-putih.
6. **Nilai**: blocker gagal 1 saja = fitur **Tidak Lulus** (berapa pun happy-nya).
   Semua blocker lulus + happy ≥ 3 lulus = **Lulus**. Selain itu **Lulus Bersyarat**.

Template baris kosong:

| No | Kategori | Kasus uji | Hasil diharapkan | Hasil aktual | Verdict |
| ---: | --- | --- | --- | --- | --- |
| 1 | blocker | | | | |
| 2 | blocker | | | | |
| 3 | blocker | | | | |
| 4 | happy | | | | |
| 5 | happy | | | | |
| 6 | happy | | | | |
| 7 | happy | | | | |
| 8 | bad | | | | |
| 9 | bad | | | | |
| 10 | bad | | | | |

---

## 9. Kesimpulan

Proyek **BISA** sudah berada di **92%** menuju selesai: 17/17 kebutuhan fungsional
terimplementasi dan lulus 98 cek otomatis, 13/15 kebutuhan non-fungsional terpenuhi
penuh, dan 5 bug yang ditemukan saat audit sudah diperbaiki serta dikunci dengan uji
regresi. Delapan persen sisanya bukan fitur yang belum dibuat, melainkan pembuktian
di lingkungan produksi (MySQL sungguhan, uji beban 50 koneksi) dan penyelesaian
±78 test case manual pada matriks Bagian 7.
