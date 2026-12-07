-- Pelaporan hasil resmi ber-kop RS: isian tim pemeriksa, spesimen, kesimpulan, dan status pengiriman.
-- Satu baris per order; nilai hasil tetap diambil dari order_result (tidak disalin).
CREATE TABLE IF NOT EXISTS laporan (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        INTEGER NOT NULL UNIQUE REFERENCES lab_order(id) ON DELETE CASCADE,
    dpjp            TEXT, pemeriksa TEXT, petugas TEXT, analis TEXT, konsultan TEXT, asisten TEXT,
    tgl_periksa     TEXT, tgl_hasil TEXT, no_spesimen TEXT, jenis_spesimen TEXT, jumlah_spesimen TEXT,
    diagnosa        TEXT, faktor_risiko TEXT, makroskopik TEXT, proses TEXT,
    kesimpulan1     TEXT, kesimpulan2 TEXT, kesimpulan3 TEXT,
    kirim_rm        INTEGER NOT NULL DEFAULT 1,
    kirim_satusehat INTEGER NOT NULL DEFAULT 1,
    kirim_pasien    INTEGER NOT NULL DEFAULT 0,
    email_kirim     TEXT,
    status          TEXT NOT NULL DEFAULT 'draf' CHECK (status IN ('draf','terkirim')),
    dikirim_at      TEXT,
    dikirim_oleh    INTEGER REFERENCES user(id),
    updated_at      TEXT,
    updated_by      INTEGER REFERENCES user(id)
);
