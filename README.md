# SIMRS — Modul Laboratorium

Tugas EAS mata kuliah **Sistem Informasi Manajemen Rumah Sakit**.
Modul: **Laboratorium** · Kelompok: _Kelompok 8_ Kelas B
Anggota Kelompok:
1. Syalfa Azzahra Wahyudi (019)
2. Ziana Nawafila (021)
3. Kaila Nafisah Prisadira (025)
4. Charist Vincent Nathanael (028)
5. Najma Khoirun Nisa (034)

Aplikasi web untuk Instalasi Laboratorium yang mengikuti alur 6 langkah dari kuliah tamu:

| # | Langkah | Di aplikasi |
|---|---------|-------------|
| 1 | Order lab masuk dari dokter | **Order Baru** (pasien, dokter, pemeriksaan, cito/rutin) → nomor order, kode antrian `B-xx`, dan tagihan dibuat otomatis |
| 2 | Pasien dipanggil ke lab | Tombol **Panggil** pada halaman order |
| 3 | Cek identitas, ambil sampel | Form ambil sampel (wajib konfirmasi identitas, jenis sampel, waktu) |
| 4 | Label sampel dengan barcode | Barcode Code128 otomatis + **cetak label** |
| 5 | Periksa, input hasil per nilai | Form hasil: nilai rujukan per jenis kelamin, **flag H/L/HH/LL/A otomatis**, tombol *Ambil dari alat* (simulasi LIS) |
| 6 | Validasi, hasil terkirim ke dokter | Tombol **Validasi & kirim** → hasil terkunci, bisa **dicetak/PDF** |

Sesuai slide: petugas mengisi waktu & jenis sampel serta validasi; sistem otomatis mengisi nilai rujukan, flag, jenis pemeriksaan, dan **input billing (tarif pemeriksaan)**.

## Menjalankan

Butuh Python 3.9+.

```bash
git clone <url-repo-kelompok>
cd simrs-lab
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                    # buka http://127.0.0.1:5000
```

Database SQLite (`instance/simrs_lab.db`) dibuat otomatis beserta data contoh saat pertama dijalankan.
Reset data contoh: `flask --app run init-db`.


> **Catatan:** file database (`instance/*.db`) dan folder `__pycache__/` tidak disimpan di Git (lihat `.gitignore`).
> Setiap anggota membuat database sendiri di laptopnya, jadi jangan commit file `.db`.
> Perintah `init-db` **menghapus seluruh isi database** lalu mengisi ulang data contoh.

### Setelah menarik perubahan `.gitignore` (cukup sekali)

Kalau `git pull` gagal dengan pesan *"Your local changes ... would be overwritten"* pada `instance/simrs_lab.db`:

```bash
cp instance/simrs_lab.db ../backup_simrs.db   # opsional, kalau ada data yang mau disimpan
git restore instance/simrs_lab.db
git pull
python run.py                                 # database baru dibuat otomatis
```

### Konfigurasi rahasia (`.env`)

`SECRET_KEY` dipakai Flask untuk menandatangani cookie login, jadi nilainya harus rahasia dan tidak boleh ditulis di kode.

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Tempel hasil perintah kedua setelah `SECRET_KEY=` di file `.env`. File `.env` sudah ada di `.gitignore`, jadi tidak ikut ke GitHub.
Kalau `SECRET_KEY` dikosongkan, aplikasi memakai kunci acak setiap kali dijalankan, sehingga semua pengguna otomatis logout saat server restart.
Setelah menarik perubahan ini, jalankan lagi `pip install -r requirements.txt` karena ada library baru (`python-dotenv`).
Mode debug Flask sekarang mati secara bawaan. Untuk menyalakannya saat development, tambahkan `FLASK_DEBUG=1` di `.env`. Jangan dinyalakan saat aplikasi online, karena halaman debug bisa menampilkan isi kode.

**Akun demo**: `admin / admin123` · `analis / analis123` · `dokter / dokter123`

| Peran | Hak akses |
|-------|-----------|
| admin | semua fitur, master data, pembayaran |
| analis | panggil, ambil sampel, input hasil, validasi, order |
| dokter | buat/batalkan order, validasi hasil, lihat hasil |

## Pemetaan kriteria penilaian EAS

| Kriteria | Pemenuhan |
|----------|-----------|
| Front-End | Bootstrap 5 (lokal, tanpa CDN), layout sidebar, stepper alur 6 langkah, dashboard Chart.js, responsif, halaman cetak |
| Menu Pencarian | Pencarian global (pasien/No. RM/order/antrian/**scan barcode**), pencarian + filter di Order, Pasien, Pemeriksaan, Dokter, Billing, Laporan; autocomplete pasien di form order |
| Fungsionalitas | Alur 6 langkah dengan validasi urutan status, validasi input, kontrol peran, token CSRF, hasil terkunci setelah validasi, login dikunci 5 menit setelah 5 kali gagal, sesi login habis setelah 8 jam tidak aktif |
| Integrasi Database | SQLite, 11 tabel berelasi (`schema.sql`), semua halaman membaca/menulis database, audit trail status |
| Kompleksitas & Kelengkapan | Nilai rujukan per jenis kelamin, nilai kritis, hasil kualitatif, billing & pembayaran, riwayat nilai pasien, dashboard & TAT, laporan + ekspor CSV, CRUD pasien/pemeriksaan/dokter |

## Struktur proyek

```
simrs-lab/
├── run.py                # titik masuk
├── schema.sql            # skema database
├── migrations/          # perubahan skema bernomor (0001_..., 0002_...)
├── data/master_lab_test.csv  # master katalog pemeriksaan + parameter + nilai rujukan
├── requirements.txt
├── app/
│   ├── __init__.py       # app factory, CSRF, filter template
│   ├── db.py             # koneksi SQLite
│   ├── catalog.py        # import master katalog dari CSV
│   ├── services.py       # flag otomatis, penomoran, status
│   ├── seed.py           # data contoh (14 hari + antrian hari ini)
│   ├── routes/           # dashboard, orders, patients, master, billing, reports, auth
│   ├── templates/        # Jinja2 + Bootstrap
│   └── static/           # css, js, vendor (bootstrap, chart.js, jsbarcode)
└── tests/test_app.py     # tes alur 6 langkah
```

## Skema database (ERD ringkas)

```mermaid
erDiagram
  patient ||--o{ lab_order : "punya"
  doctor ||--o{ lab_order : "mengirim"
  lab_order ||--|{ order_test : "meminta"
  lab_test ||--o{ order_test : ""
  lab_test ||--|{ test_parameter : "memiliki"
  lab_order ||--o{ order_result : "hasil"
  test_parameter ||--o{ order_result : ""
  lab_order ||--|| billing : "tagihan"
  lab_order ||--o{ status_log : "jejak"
  user ||--o{ status_log : "oleh"
```

## Master katalog pemeriksaan (dataset CSV)

Daftar jenis pemeriksaan, parameter, dan nilai rujukan disimpan di `data/master_lab_test.csv` (satu baris = satu parameter).
File ini menjadi sumber tunggal katalog: `init-db` dan database baru otomatis membangun katalog dari file ini.

Untuk memperbarui katalog di database yang sudah ada **tanpa menghapus data order dan pasien**:

```bash
flask --app run import-master                      # pakai data/master_lab_test.csv
flask --app run import-master path/ke/file_lain.csv
```

Pemeriksaan dicocokkan berdasarkan `test_kode`, parameter berdasarkan `param_nama` di dalam pemeriksaannya. Yang sudah ada diperbarui, yang belum ada ditambahkan.
Sebelum disimpan, isi CSV dicek dulu (kolom wajib, tipe `angka`/`pilihan`, angka valid, `nilai_normal` termasuk pilihan). Kalau ada yang salah, import dibatalkan dan nomor barisnya ditampilkan.
Database yang dibuat sebelum katalog ini dipakai masih berisi katalog contoh lama (kode `DL`, `GDS`, dan seterusnya). Jalankan `flask --app run init-db` sekali supaya katalognya ikut berganti. Datanya memang data contoh, jadi aman di-reset.
Kolom `contoh_normal` dan `contoh_abnormal_kritis` tidak disimpan ke database, tetapi dipakai tes otomatis untuk memastikan flag H/L/HH/LL/A tetap benar.

## Mengubah struktur database (migration)

Jangan mengubah `schema.sql` untuk menambah tabel, kolom, atau indeks. Buat file migrasi baru di folder `migrations/`:

1. Beri nama dengan nomor urut berikutnya, misalnya `migrations/0002_tambah_kolom_email_pasien.sql`.
2. Isi dengan perintah SQL, misalnya `ALTER TABLE patient ADD COLUMN email TEXT;`. Jangan menulis `BEGIN` atau `COMMIT`, karena setiap file sudah otomatis dijalankan dalam satu transaksi.
3. Jalankan `python run.py` atau `flask --app run migrate`. Migrasi yang belum pernah dijalankan akan diterapkan, dan **data lama tidak dihapus**.

Versi database tersimpan di `PRAGMA user_version`. Setelah teman-teman menarik migrasi baru dari GitHub, database mereka otomatis ikut diperbarui saat aplikasi dijalankan.
Kalau dua branch sama-sama membuat nomor yang sama, aplikasi menolak jalan dengan pesan "Nomor migrasi dobel". Ganti nomor file di branch yang belakangan sebelum pull request di-merge.

## Tes

```bash
pip install pytest
python -m pytest -q
```

## Kolaborasi GitHub

Satu repository per kelompok. Tambahkan anggota di *Settings → Collaborators*, lalu bekerja dengan branch dan pull request.
Jangan membuka atau mengubah modul kelompok lain.

## Catatan

Nilai rujukan pada data contoh bersifat umum untuk keperluan pembelajaran, bukan acuan klinis.
