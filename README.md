# SIMRS — Modul Laboratorium

Tugas EAS mata kuliah **Sistem Informasi Manajemen Rumah Sakit**.
Modul: **Laboratorium** · Kelompok: _Kelompok 8_ Kelas B
Anggota Kelompok:
1. Syalfa Azzahra Wahyudi (019)
2. Ziana Nawafila (021)
3. Kaila Nafisah Prisadira (025)
4. Charist Vincent Nathanael (028)
5. Najma Khoirun Nisa (034)

Aplikasi web Instalasi Laboratorium (Flask + SQLite + Tailwind CSS) dengan tampilan mengikuti desain UI kelompok:
header + dock menu setengah lingkaran, dashboard, antrian bersuara, sampel per tabung, validasi 2 tahap, billing, laporan & QC.

## Alur kerja

| Langkah | Fitur |
|---|---|
| 1. Order masuk | Order baru: pasien (autocomplete nama/NIK/RM), asal, dokter, prioritas **Rutin (B) / Cito (C) / STAT (S)**, puasa, diagnosa ICD-10, pilih tes atau **paket**; tarif otomatis per penjamin (BPJS/Umum/Asuransi) → Billing |
| 2. Panggil | Antrian terpisah per prioritas, **panggilan suara** (Web Speech API), ulang panggilan, lewati, **layar TV** `/antrian` |
| 3. Sampel | Verifikasi **2 identitas**, catat **tabung per jenis** (volume, status), **tolak sampel** (hemolisis, volume kurang, beku, salah tabung) + ambil ulang |
| 4. Label | Barcode Code128 + QR per tabung (`SMP-20261205-004-A`), cetak label; scan barcode di kolom pencarian |
| 5. Hasil | Nilai rujukan per jenis kelamin, **flag otomatis** H/L/KRITIS, **parameter turunan** (MCV, MCH, MCHC dari rumus), **delta check** vs kunjungan lalu, tombol *Tarik Hasil Alat (LIS)* (simulasi) |
| 6. Validasi | **Tahap 1 Analis** (nilai kritis wajib dilaporkan) → **Tahap 2 dokter Sp.PK** → terkirim ke dokter; hasil terkunci; cetak hasil ber-kop dengan **QR verifikasi keaslian** |
| 7. Pelaporan resmi | Halaman **Pelaporan Hasil Resmi (Kop RS)**: editor tim pemeriksa, spesimen, kesimpulan (draf otomatis dari flag), **pratinjau langsung** lembar ber-kop, simpan draf, *Validasi Akhir & Kirim* (dicatat di audit log; integrasi RME/SATUSEHAT masih simulasi). Cetak memakai lembar yang sama |

Tambahan: billing (diskon, bayar sebagian/DP, kuitansi), laporan (TAT, pendapatan, sampel ditolak, nilai kritis, ekspor **Excel**, cetak PDF), inventaris reagen, **QC Levey-Jennings** (aturan Westgard), master data (pemeriksaan + parameter + rumus, dokter, pasien dengan deteksi NIK ganda), **pengguna & hak akses (RBAC 5 peran)** dan audit log.

### Asisten penggunaan

Klik **Asisten** di dock bawah untuk bertanya tentang halaman, menu, dan alur kerja, atau pilih panduan interaktif untuk menyorot kontrol yang relevan. Asisten berjalan offline menggunakan panduan bawaan; pertanyaan tidak dikirim ke layanan AI eksternal. Jangan masukkan data pasien. Asisten hanya membantu penggunaan aplikasi dan bukan untuk saran klinis.

## Menjalankan

Butuh Python 3.9+.

```bash
git clone https://github.com/Najmakhn/SIM-RS-Laboratorium.git
cd SIM-RS-Laboratorium
python -m venv .venv
.venv\Scripts\activate           # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python run.py                    # buka http://127.0.0.1:5000
```

Database SQLite (`instance/simrs_lab.db`) dibuat otomatis beserta data contoh saat pertama dijalankan.
Semua aset (Tailwind, font, ikon, barcode, QR) sudah lokal: **tidak butuh internet dan tidak butuh Node**.
Reset data contoh: `flask --app run init-db` (**menghapus seluruh isi database**).

> **Database dari versi sebelum redesain?** Saat aplikasi dijalankan, skema lama otomatis terdeteksi: file lamanya
> dicadangkan (`instance/simrs_lab.cadangan-<waktu>.db`) lalu database baru dibuat. Datanya memang data contoh.

> **Catatan:** file database (`instance/*.db`), `.env`, dan `__pycache__/` tidak disimpan di Git (lihat `.gitignore`).
> Setiap anggota membuat database sendiri di laptopnya, jadi jangan commit file `.db`.

### Konfigurasi rahasia (`.env`)

`SECRET_KEY` dipakai Flask untuk menandatangani cookie login dan QR verifikasi hasil, jadi nilainya harus rahasia dan tidak boleh ditulis di kode.

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Tempel hasil perintah kedua setelah `SECRET_KEY=` di file `.env`. File `.env` ada di `.gitignore`, jadi tidak ikut ke GitHub.
Kalau `SECRET_KEY` dikosongkan, cookie memakai kunci acak setiap kali aplikasi dijalankan (semua pengguna logout saat restart).
Mode debug Flask mati secara bawaan. Untuk development, tambahkan `FLASK_DEBUG=1` di `.env`. Jangan dinyalakan saat aplikasi online.

### Akun demo

| Akun | Password | Peran |
|---|---|---|
| admin | admin123 | Administrator (semua fitur) |
| analis | analis123 | Analis: panggil, sampel, hasil, validasi tahap 1, stok & QC |
| dokter | dokter123 | Dokter pengirim: order, lihat hasil |
| kasir | kasir123 | Kasir: billing, pasien |
| patologi | patologi123 | Dokter Sp.PK: validasi akhir tahap 2 |

Keamanan login: akun dikunci 5 menit setelah 5 kali salah password, dan sesi login habis setelah 8 jam.

## Pemetaan kriteria penilaian EAS

| Kriteria | Pemenuhan |
|----------|-----------|
| Front-End | Tailwind CSS (lokal, tanpa CDN), header + dock menu setengah lingkaran, dashboard, stepper validasi 2 tahap, QC Levey-Jennings, responsif, halaman cetak |
| Menu Pencarian | Pencarian global (pasien/NIK/No. RM/order/antrian/**scan barcode**), pencarian + filter di Order, Pasien, Pemeriksaan, Dokter, Billing, Laporan; autocomplete pasien di form order |
| Fungsionalitas | Alur 6 langkah dengan validasi urutan status, validasi input, RBAC 5 peran, token CSRF, hasil terkunci setelah validasi, login dikunci setelah 5 kali gagal, sesi habis 8 jam |
| Integrasi Database | SQLite (`schema.sql` + `migrations/`), semua halaman membaca/menulis database, katalog dari CSV, audit trail |
| Kompleksitas & Kelengkapan | Penjamin & tarif per penjamin, nilai rujukan per jenis kelamin, nilai kritis, parameter turunan, delta check, sampel per tabung & penolakan, billing DP, inventaris, QC, laporan + ekspor Excel |

## Struktur proyek

```
simrs-lab/
├── run.py · schema.sql · requirements.txt · .env.example
├── dataset_master_lab.csv    # master katalog pemeriksaan + parameter + nilai rujukan
├── migrations/               # perubahan skema bernomor (0001_..., 0002_...)
├── app/
│   ├── __init__.py           # app factory, RBAC, CSRF, perintah CLI
│   ├── db.py                 # koneksi SQLite + migrasi
│   ├── catalog.py            # import master katalog dari CSV
│   ├── services.py           # flag, rumus turunan, penomoran, billing, QC
│   ├── seed.py               # data contoh (14 hari + antrian hari ini)
│   ├── routes/               # auth dashboard orders samples results patients master billing reports public
│   ├── templates/            # Jinja2 + kelas Tailwind
│   └── static/               # css (tailwind.css hasil build), js, fonts, vendor, img
├── tests/test_app.py         # python -m pytest -q
├── tailwind.config.js · package.json   # hanya untuk membangun ulang CSS
└── index.html · assets/ · README-UPLOAD.txt   # demo statis untuk GitHub Pages
```

## Master katalog pemeriksaan (dataset CSV)

Daftar jenis pemeriksaan, parameter, dan nilai rujukan disimpan di `dataset_master_lab.csv` (satu baris = satu parameter).
File ini menjadi sumber tunggal katalog: `init-db` dan database baru otomatis membangun katalog dari file ini.

Untuk memperbarui katalog di database yang sudah ada **tanpa menghapus data order dan pasien**:

```bash
flask --app run import-master                      # pakai dataset_master_lab.csv
flask --app run import-master path/ke/file_lain.csv
```

Pemeriksaan dicocokkan berdasarkan `test_kode`, parameter berdasarkan `param_nama` di dalam pemeriksaannya. Yang sudah ada diperbarui, yang belum ada ditambahkan.
Sebelum disimpan, isi CSV dicek dulu (kolom wajib, tipe `angka`/`pilihan`, angka valid, `nilai_normal` termasuk pilihan, rumus valid). Kalau ada yang salah, import dibatalkan dan nomor barisnya ditampilkan.
Kolom `contoh_normal` dan `contoh_abnormal_kritis` tidak disimpan ke database, tetapi dipakai tes otomatis untuk memastikan flag H/L/HH/LL/A tetap benar.

**Kolom opsional** (boleh tidak ada atau dikosongkan):

| Kolom | Fungsi |
|---|---|
| `kode_param` | Kode singkat parameter (HB, HCT, ...) untuk rumus. Kosong = dibuat dari nama |
| `rumus` | Parameter turunan dari kode lain dalam tes yang sama, mis. `HB/HCT*100` (MCHC) |
| `tabung` | Jenis tabung. Kosong = menurut `jenis_sampel` (Darah EDTA → EDTA ungu, Serum → SST kuning, Urin → pot urin) |
| `tarif_bpjs`, `tarif_asuransi` | Tarif khusus penjamin. Kosong = sama dengan `tarif` |

## Mengubah struktur database (migration)

Untuk menambah tabel, kolom, atau indeks, buat file migrasi baru di folder `migrations/`:

1. Beri nama dengan nomor urut berikutnya, misalnya `migrations/0002_tambah_kolom_email_pasien.sql`.
2. Isi dengan perintah SQL, misalnya `ALTER TABLE patient ADD COLUMN email TEXT;`. Jangan menulis `BEGIN` atau `COMMIT`, karena setiap file sudah otomatis dijalankan dalam satu transaksi.
3. Jalankan `python run.py` atau `flask --app run migrate`. Migrasi yang belum pernah dijalankan akan diterapkan, dan **data lama tidak dihapus**.

Versi database tersimpan di `PRAGMA user_version`. Kalau dua branch membuat nomor yang sama, aplikasi menolak jalan dengan pesan "Nomor migrasi dobel": ganti nomor file di branch yang belakangan sebelum pull request di-merge.
> Redesain ini mengubah `schema.sql` sekali (tabel `specimen`, `payment`, `qc_result`, dst.). Perubahan berikutnya sebaiknya lewat `migrations/`.

## Mengubah tampilan (opsional, butuh Node.js)

Template memakai kelas Tailwind (token desain di `tailwind.config.js`). Setelah mengubah template/kelas:

```bash
npm install
npm run build:css      # menghasilkan app/static/css/tailwind.css (file ini ikut di-commit)
```

Ikon memakai subset Material Symbols (`app/static/fonts/material-symbols-subset.woff2`). Bila menambah ikon baru, subset perlu dibuat ulang.

## Tes

```bash
pip install pytest
python -m pytest -q
```

## Kolaborasi GitHub

Satu repository per kelompok. Bekerja dengan branch dan pull request, jangan langsung ke `main`.
Jangan membuka atau mengubah modul kelompok lain.

## Catatan

`LIS & SATUSEHAT Aktif`, *Tarik Hasil Alat (LIS)* dan *Sinkron Pendaftaran SIMRS* **disimulasikan** (tidak terhubung ke alat/layanan nyata).
Nilai rujukan pada data contoh bersifat umum untuk keperluan pembelajaran, bukan acuan klinis.
Suara antrian memakai suara bawaan browser (butuh dukungan bahasa Indonesia di perangkat).
Halaman `index.html` + `assets/` adalah demo statis lama untuk GitHub Pages dan belum memakai tampilan baru.
