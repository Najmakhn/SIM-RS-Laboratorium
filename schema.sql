-- =====================================================================
-- SIMRS Modul Laboratorium  |  Skema database v2 (SQLite)
-- Alur: Order -> Panggil -> Sampel (per tabung, barcode) -> Input hasil
--       -> Validasi tahap 1 (Analis) -> Validasi tahap 2 (Sp.PK) -> Terkirim
-- =====================================================================
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS qc_result;
DROP TABLE IF EXISTS reagent;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS status_log;
DROP TABLE IF EXISTS payment;
DROP TABLE IF EXISTS billing;
DROP TABLE IF EXISTS order_result;
DROP TABLE IF EXISTS specimen;
DROP TABLE IF EXISTS order_test;
DROP TABLE IF EXISTS lab_order;
DROP TABLE IF EXISTS package_test;
DROP TABLE IF EXISTS lab_package;
DROP TABLE IF EXISTS test_parameter;
DROP TABLE IF EXISTS lab_test;
DROP TABLE IF EXISTS doctor;
DROP TABLE IF EXISTS patient;
DROP TABLE IF EXISTS user;

-- Pengguna (RBAC: admin, analis, dokter, kasir, patologi = dokter Sp.PK)
CREATE TABLE user (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    nama          TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('admin','analis','dokter','kasir','patologi')),
    aktif         INTEGER NOT NULL DEFAULT 1,
    last_login    TEXT
);

-- Pasien (No. RM 00-12-01, NIK 16 digit, penjamin)
CREATE TABLE patient (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    no_rm          TEXT NOT NULL UNIQUE,
    nik            TEXT UNIQUE,
    nama           TEXT NOT NULL,
    jenis_kelamin  TEXT NOT NULL CHECK (jenis_kelamin IN ('L','P')),
    tgl_lahir      TEXT NOT NULL,
    alamat         TEXT,
    no_hp          TEXT,
    penjamin       TEXT NOT NULL DEFAULT 'Umum' CHECK (penjamin IN ('BPJS','Umum','Asuransi')),
    created_at     TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- Dokter pengirim
CREATE TABLE doctor (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    nama       TEXT NOT NULL,
    spesialis  TEXT NOT NULL,
    unit_asal  TEXT,
    aktif      INTEGER NOT NULL DEFAULT 1
);

-- Katalog pemeriksaan (sumber: dataset_master_lab.csv) + tarif per penjamin
CREATE TABLE lab_test (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    kode            TEXT NOT NULL UNIQUE,         -- LAB001
    nama            TEXT NOT NULL,
    kategori        TEXT NOT NULL,
    jenis_sampel    TEXT NOT NULL,                -- Darah EDTA, Serum, Urin
    tabung          TEXT NOT NULL,                -- EDTA (Ungu) 3 mL
    tarif           INTEGER NOT NULL DEFAULT 0,   -- tarif dasar (Umum)
    tarif_bpjs      INTEGER,                      -- NULL = sama dengan tarif dasar
    tarif_asuransi  INTEGER,                      -- NULL = sama dengan tarif dasar
    aktif           INTEGER NOT NULL DEFAULT 1
);

-- Parameter + nilai rujukan. tipe 'angka' | 'pilihan'. rumus = parameter turunan
CREATE TABLE test_parameter (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    test_id      INTEGER NOT NULL REFERENCES lab_test(id) ON DELETE CASCADE,
    kode         TEXT NOT NULL,                   -- HB, HCT, WBC ...
    nama         TEXT NOT NULL,
    satuan       TEXT,
    tipe         TEXT NOT NULL DEFAULT 'angka' CHECK (tipe IN ('angka','pilihan')),
    ref_min_l    REAL, ref_max_l REAL,
    ref_min_p    REAL, ref_max_p REAL,
    krit_min     REAL, krit_max  REAL,
    pilihan      TEXT,
    nilai_normal TEXT,
    desimal      INTEGER NOT NULL DEFAULT 1,
    rumus        TEXT,                            -- mis. HB/HCT*100 (kode parameter)
    urutan       INTEGER NOT NULL DEFAULT 0
);

-- Paket pemeriksaan (memilih paket mencentang banyak tes sekaligus)
CREATE TABLE lab_package (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    nama      TEXT NOT NULL,
    deskripsi TEXT
);
CREATE TABLE package_test (
    package_id INTEGER NOT NULL REFERENCES lab_package(id) ON DELETE CASCADE,
    test_id    INTEGER NOT NULL REFERENCES lab_test(id) ON DELETE CASCADE,
    PRIMARY KEY (package_id, test_id)
);

-- Order laboratorium
CREATE TABLE lab_order (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    no_order        TEXT NOT NULL UNIQUE,         -- LAB-20261205-001
    kode_antrian    TEXT NOT NULL,                -- B-02 rutin, C-01 cito, S-01 STAT
    patient_id      INTEGER NOT NULL REFERENCES patient(id),
    doctor_id       INTEGER NOT NULL REFERENCES doctor(id),
    asal            TEXT NOT NULL DEFAULT 'Rawat Jalan' CHECK (asal IN ('Rawat Jalan','Rawat Inap','IGD')),
    unit_asal       TEXT,
    prioritas       TEXT NOT NULL DEFAULT 'rutin' CHECK (prioritas IN ('rutin','cito','stat')),
    persiapan       TEXT NOT NULL DEFAULT 'Non-Puasa',
    diagnosa        TEXT,                         -- ICD-10
    catatan_klinis  TEXT,
    status          TEXT NOT NULL DEFAULT 'menunggu'
                    CHECK (status IN ('menunggu','dipanggil','sampel_diambil','diperiksa','validasi1','selesai','batal')),
    tgl_order       TEXT NOT NULL,                -- YYYY-MM-DD HH:MM
    waktu_panggil   TEXT,
    jumlah_panggil  INTEGER NOT NULL DEFAULT 0,
    waktu_hasil     TEXT,
    petugas_hasil   INTEGER REFERENCES user(id),
    validator1_id   INTEGER REFERENCES user(id),
    waktu_validasi1 TEXT,
    validator2_id   INTEGER REFERENCES user(id),
    waktu_validasi2 TEXT,
    catatan_hasil   TEXT,
    versi           INTEGER NOT NULL DEFAULT 0,
    kritis_lapor_at TEXT,
    kritis_lapor_ke TEXT
);
CREATE INDEX idx_order_status  ON lab_order(status);
CREATE INDEX idx_order_tgl     ON lab_order(tgl_order);
CREATE INDEX idx_order_patient ON lab_order(patient_id);

CREATE TABLE order_test (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id  INTEGER NOT NULL REFERENCES lab_order(id) ON DELETE CASCADE,
    test_id   INTEGER NOT NULL REFERENCES lab_test(id),
    tarif     INTEGER NOT NULL,                   -- snapshot tarif sesuai penjamin
    UNIQUE (order_id, test_id)
);

-- Sampel per tabung (barcode SMP-20261205-004-A)
CREATE TABLE specimen (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL REFERENCES lab_order(id) ON DELETE CASCADE,
    kode         TEXT NOT NULL UNIQUE,
    tabung       TEXT NOT NULL,
    jenis_sampel TEXT NOT NULL,
    volume_ml    REAL,
    status       TEXT NOT NULL CHECK (status IN ('dikumpulkan','diterima','diproses','ditolak')),
    alasan_tolak TEXT,
    petugas_id   INTEGER REFERENCES user(id),
    waktu        TEXT NOT NULL
);
CREATE INDEX idx_specimen_order ON specimen(order_id);

CREATE TABLE order_result (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id      INTEGER NOT NULL REFERENCES lab_order(id) ON DELETE CASCADE,
    parameter_id  INTEGER NOT NULL REFERENCES test_parameter(id),
    nilai         TEXT,
    flag          TEXT NOT NULL DEFAULT 'N' CHECK (flag IN ('N','H','L','HH','LL','A')),
    rujukan_teks  TEXT,
    sumber        TEXT NOT NULL DEFAULT 'manual' CHECK (sumber IN ('manual','alat','rumus')),
    UNIQUE (order_id, parameter_id)
);

-- Billing: tagihan otomatis dari tarif, diskon, pembayaran bertahap (DP)
CREATE TABLE billing (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL UNIQUE REFERENCES lab_order(id) ON DELETE CASCADE,
    subtotal   INTEGER NOT NULL DEFAULT 0,
    diskon     INTEGER NOT NULL DEFAULT 0,
    total      INTEGER NOT NULL DEFAULT 0,
    dibayar    INTEGER NOT NULL DEFAULT 0,
    status     TEXT NOT NULL DEFAULT 'belum' CHECK (status IN ('belum','sebagian','lunas')),
    metode     TEXT
);
CREATE TABLE payment (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    billing_id INTEGER NOT NULL REFERENCES billing(id) ON DELETE CASCADE,
    jumlah     INTEGER NOT NULL,
    metode     TEXT NOT NULL,
    waktu      TEXT NOT NULL,
    user_id    INTEGER REFERENCES user(id),
    catatan    TEXT
);

CREATE TABLE status_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL REFERENCES lab_order(id) ON DELETE CASCADE,
    status     TEXT NOT NULL,
    waktu      TEXT NOT NULL,
    user_id    INTEGER REFERENCES user(id),
    keterangan TEXT
);
CREATE INDEX idx_log_order ON status_log(order_id);

CREATE TABLE audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    waktu   TEXT NOT NULL,
    user_id INTEGER REFERENCES user(id),
    aksi    TEXT NOT NULL,
    detail  TEXT
);

-- Inventaris reagen / bahan habis pakai
CREATE TABLE reagent (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    nama        TEXT NOT NULL,
    satuan      TEXT NOT NULL,
    stok        INTEGER NOT NULL DEFAULT 0,
    stok_min    INTEGER NOT NULL DEFAULT 0,
    catatan     TEXT,
    reorder_at  TEXT
);

-- Kontrol kualitas harian (Levey-Jennings)
CREATE TABLE qc_result (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT NOT NULL,
    analit  TEXT NOT NULL,
    nilai   REAL NOT NULL,
    mean    REAL NOT NULL,
    sd      REAL NOT NULL,
    user_id INTEGER REFERENCES user(id)
);
CREATE INDEX idx_qc ON qc_result(analit, tanggal);
