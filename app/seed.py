"""Data contoh: katalog, pasien, dokter, order 14 hari + antrian hari ini (mengikuti desain)."""
import random
from datetime import date, datetime, timedelta

from werkzeug.security import generate_password_hash

from .catalog import import_master
from .services import (PRIORITAS, eval_formula, evaluate, fmt_lab, int_to_rm, log_status, ref_text, tarif_for)

LIPID = ["KIM-KOL", "KIM-HDL", "KIM-LDL", "KIM-TG"]
GINJAL = ["KIM-UR", "KIM-KRE"]
HATI = ["KIM-SGOT", "KIM-SGPT"]
PAKET = [
    ("Paket Diabetes", "Gula puasa dan profil lipid", ["KIM-GDP"] + LIPID),
    ("Paket Fungsi Ginjal & Hati", "Ureum, kreatinin, SGOT, SGPT, asam urat", GINJAL + HATI + ["KIM-UA"]),
    ("Paket MCU Dasar", "Darah lengkap, urin lengkap, gula puasa, kolesterol, ginjal", ["HEM-DL", "URN-L", "KIM-GDP", "KIM-KOL"] + GINJAL),
]
# 8 pasien desain: rm, nama, nik, tgl lahir, jk, hp, alamat, penjamin
DESAIN = [
    ("00-12-01", "Aisyah Putri", "3273015405950002", "1995-04-12", "P", "0812-3456-7890", "Jl. Merdeka No. 12", "BPJS"),
    ("00-12-02", "Hendra Wijaya", "3273022007840003", "1984-07-20", "L", "0815-2211-3344", "Jl. Asia Afrika No. 3", "Umum"),
    ("00-12-03", "Dewi Lestari", "3273026108890004", "1989-08-21", "P", "0813-9988-7766", "Jl. Ahmad Yani No. 45", "Umum"),
    ("00-12-04", "Siti Aminah", "3273035405880001", "1988-05-14", "P", "0811-2233-4455", "Jl. Diponegoro No. 8", "Asuransi"),
    ("00-12-05", "Budi Hartono", "3273051003700009", "1970-03-10", "L", "0857-6655-4433", "Jl. Sudirman No. 102", "BPJS"),
    ("00-12-06", "Rizky Ramadhan", "3273061209990005", "1999-09-12", "L", "0819-1122-3344", "Jl. Pahlawan No. 21", "Umum"),
    ("00-12-07", "Ahmad Fauzi", "3273070502810006", "1981-02-05", "L", "0821-7788-9900", "Jl. Cendana No. 7", "Umum"),
    ("00-12-08", "Rina Marlina", "3273084406920007", "1992-06-04", "P", "0822-3344-5566", "Jl. Kenanga No. 15", "BPJS"),
]
LAIN = ["Siti Rahmawati", "Agus Prasetyo", "Ratna Sari", "Eko Nugroho", "Nur Aini", "Fajar Ramadhan", "Wulandari",
        "Yusuf Hidayat", "Putri Maharani", "Bambang Sutrisno", "Lilis Suryani", "Dimas Anggara", "Maya Kusumawati",
        "Teguh Santosa", "Sri Wahyuni", "Andika Putra", "Indah Permata", "Rudi Hermawan", "Kartika Dewi",
        "Samsul Arifin", "Fitriani", "Galih Saputra", "Tri Handayani", "Joko Kurniawan", "Mega Puspita"]
ALAMAT = ["Keputih, Surabaya", "Gubeng, Surabaya", "Rungkut, Surabaya", "Sukolilo, Surabaya", "Wonokromo, Surabaya",
          "Tegalsari, Surabaya", "Waru, Sidoarjo", "Gresik Kota"]
DOKTER = [
    ("dr. Andi Pratama, Sp.PD", "Penyakit Dalam", "Poli Penyakit Dalam"), ("dr. Siti Rahma, Sp.A", "Anak", "Poli Anak"),
    ("dr. Budi Santoso", "Umum", "IGD / Poli Umum"), ("dr. Rahmat Hidayat, Sp.JP", "Jantung", "Poli Jantung"),
    ("dr. Linda Kartika, Sp.OG", "Kandungan", "Poli Kandungan"),
]
REAGEN = [
    ("Diluent Sysmex (20L)", "jerigen", 2, 5, "Stok menipis"),
    ("Lyse Reagent Hematologi", "botol", 14, 6, None),
    ("Reagen Glukosa", "botol", 18, 10, None),
    ("Reagen Kolesterol", "botol", 12, 8, None),
    ("Tabung EDTA 3 mL Vacutainer", "pcs", 420, 200, "Kalibrasi Alat: 01/12/2026"),
    ("Tabung SST 5 mL", "pcs", 360, 200, None),
    ("Strip Urin 10 Parameter", "strip", 140, 100, None),
]


def _gen_value(p, jk, rng, abnormal):
    if p["tipe"] == "pilihan":
        opts = p["pilihan"].split("|")
        return rng.choice([o for o in opts if o != p["nilai_normal"]]) if abnormal else p["nilai_normal"]
    lo, hi = (p["ref_min_p"], p["ref_max_p"]) if jk == "P" else (p["ref_min_l"], p["ref_max_l"])
    lo_ = lo if lo is not None else hi * 0.5
    hi_ = hi if hi is not None else lo * 1.6
    span = hi_ - lo_
    if abnormal:
        up = lo is None or (hi is not None and rng.random() < 0.7)
        v = hi_ + span * rng.uniform(0.05, 0.5) if up else lo_ - span * rng.uniform(0.05, 0.4)
    else:
        v = rng.uniform(lo_ + span * 0.1, hi_ - span * 0.1)
    return fmt_lab(max(v, 0), p["desimal"])


def seed_all(conn):
    rng = random.Random(2026)
    today = date.today()
    now = datetime.now()

    # ---- pengguna -------------------------------------------------------------
    users = [("admin", "admin123", "Demo Pengguna", "admin"), ("analis", "analis123", "Rina Kusuma, A.Md.AK", "analis"),
             ("analis2", "analis123", "Doni Prasetyo, A.Md.AK", "analis"), ("dokter", "dokter123", "dr. Andi Pratama, Sp.PD", "dokter"),
             ("kasir", "kasir123", "Maya Kasir", "kasir"), ("patologi", "patologi123", "dr. Hendra Wijaya, Sp.PK", "patologi")]
    uid = {}
    for u, pw, nama, role in users:
        uid[u] = conn.execute("INSERT INTO user(username,password_hash,nama,role) VALUES (?,?,?,?)",
                              (u, generate_password_hash(pw), nama, role)).lastrowid
    analis_ids = [uid["analis"], uid["analis2"]]

    for nama, sp, unit in DOKTER:
        conn.execute("INSERT INTO doctor(nama,spesialis,unit_asal) VALUES (?,?,?)", (nama, sp, unit))
    doc_ids = [r["id"] for r in conn.execute("SELECT id FROM doctor ORDER BY id")]

    # ---- katalog pemeriksaan: sumber tunggal dataset_master_lab.csv -----------------
    import_master(conn)
    tests = {r["kode"]: r for r in conn.execute("SELECT * FROM lab_test")}
    params = {}
    for r in conn.execute("SELECT * FROM test_parameter ORDER BY test_id, urutan"):
        params.setdefault(r["test_id"], []).append(r)
    for nama, desk, kodes in PAKET:
        pid = conn.execute("INSERT INTO lab_package(nama,deskripsi) VALUES (?,?)", (nama, desk)).lastrowid
        for k in kodes:
            conn.execute("INSERT INTO package_test VALUES (?,?)", (pid, tests[k]["id"]))

    # ---- pasien -----------------------------------------------------------------
    for rm, nama, nik, lahir, jk, hp, alamat, pj in DESAIN:
        conn.execute("INSERT INTO patient(no_rm,nik,nama,jenis_kelamin,tgl_lahir,no_hp,alamat,penjamin) VALUES (?,?,?,?,?,?,?,?)",
                     (rm, nik, nama, jk, lahir, hp, alamat, pj))
    for i, nama in enumerate(LAIN):
        jk = "P" if i % 2 == 0 else "L"
        lahir = today - timedelta(days=rng.randint(20, 70) * 365 + rng.randint(0, 364))
        conn.execute("INSERT INTO patient(no_rm,nik,nama,jenis_kelamin,tgl_lahir,no_hp,alamat,penjamin) VALUES (?,?,?,?,?,?,?,?)",
                     (int_to_rm(1209 + i), "3578" + "".join(str(rng.randint(0, 9)) for _ in range(12)), nama, jk,
                      lahir.isoformat(), "0812" + "".join(str(rng.randint(0, 9)) for _ in range(8)), rng.choice(ALAMAT),
                      rng.choice(["BPJS", "BPJS", "Umum", "Asuransi"])))
    # pasien pada slide kuliah tamu
    conn.execute("INSERT INTO patient(no_rm,nik,nama,jenis_kelamin,tgl_lahir,no_hp,alamat,penjamin) VALUES (?,?,?,?,?,?,?,?)",
                 ("00-12-34", "3578071505810010", "Budi S.", "L", "1981-05-15", "0812-0000-1234", "Keputih, Surabaya", "Umum"))
    patients = {r["id"]: r for r in conn.execute("SELECT * FROM patient")}
    by_rm = {r["no_rm"]: r for r in patients.values()}

    counters = {}  # (hari, prefix) -> n ; (hari,'all') -> n

    def make_order(day, pt, kodes, status, dt, prioritas="rutin", asal="Rawat Jalan", unit="Poli Penyakit Dalam",
                   diag=None, catatan=None, fixed=None, pay=None, reject_first=False, dokter=None, kritis=False):
        """Buat satu order lengkap hingga `status`. pay: None/'full'/('dp', nominal)/'none'."""
        counters[(day, "all")] = counters.get((day, "all"), 0) + 1
        px = PRIORITAS[prioritas]["prefix"]
        counters[(day, px)] = counters.get((day, px), 0) + 1
        no_order = f"LAB-{day:%Y%m%d}-{counters[(day, 'all')]:03d}"
        kode_antrian = f"{px}-{counters[(day, px)]:02d}"
        t = lambda m: (dt + timedelta(minutes=m)).strftime("%Y-%m-%d %H:%M")
        oid = conn.execute(
            """INSERT INTO lab_order(no_order,kode_antrian,patient_id,doctor_id,asal,unit_asal,prioritas,persiapan,diagnosa,
               catatan_klinis,status,tgl_order) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (no_order, kode_antrian, pt["id"], dokter or rng.choice(doc_ids), asal, unit, prioritas,
             "Puasa (10–12 Jam)" if "KIM-GDP" in kodes else "Non-Puasa", diag, catatan, "menunggu",
             t(0))).lastrowid
        log_status(conn, oid, "menunggu", None, "Order masuk dari dokter", t(0))
        subtotal = 0
        for k in kodes:
            tarif = tarif_for(tests[k], pt["penjamin"])
            subtotal += tarif
            conn.execute("INSERT INTO order_test(order_id,test_id,tarif) VALUES (?,?,?)", (oid, tests[k]["id"], tarif))
        bid = conn.execute("INSERT INTO billing(order_id,subtotal,total) VALUES (?,?,?)", (oid, subtotal, subtotal)).lastrowid

        steps = ["menunggu", "dipanggil", "sampel_diambil", "diperiksa", "validasi1", "selesai"]
        reach = steps.index(status)
        analis = rng.choice(analis_ids)
        if reach >= 1:
            wp = dt + timedelta(minutes=8) if status != "dipanggil" else min(now - timedelta(minutes=3), dt + timedelta(minutes=30))
            conn.execute("UPDATE lab_order SET status='dipanggil', waktu_panggil=?, jumlah_panggil=1 WHERE id=?",
                         (wp.strftime("%Y-%m-%d %H:%M"), oid))
            log_status(conn, oid, "dipanggil", analis, "Pasien dipanggil ke lab", wp.strftime("%Y-%m-%d %H:%M"))
        if reach >= 2:
            tubes = {}
            for k in kodes:
                tubes.setdefault(tests[k]["tabung"], []).append(tests[k]["jenis_sampel"])
            letters = iter("ABCDEFGH")
            for tab, smp in tubes.items():
                vol = float("".join(c for c in tab.split()[-2] if c.isdigit() or c == ".") or 3)
                stt = "diproses" if reach >= 3 else "diterima"
                if reject_first and tab.startswith("EDTA"):
                    conn.execute("""INSERT INTO specimen(order_id,kode,tabung,jenis_sampel,volume_ml,status,alasan_tolak,petugas_id,waktu)
                                    VALUES (?,?,?,?,?,'ditolak','Hemolisis',?,?)""",
                                 (oid, f"SMP-{day:%Y%m%d}-{no_order[-3:]}-{next(letters)}", tab, smp[0], vol, analis, t(14)))
                conn.execute("""INSERT INTO specimen(order_id,kode,tabung,jenis_sampel,volume_ml,status,petugas_id,waktu)
                                VALUES (?,?,?,?,?,?,?,?)""",
                             (oid, f"SMP-{day:%Y%m%d}-{no_order[-3:]}-{next(letters)}", tab, smp[0], vol, stt, analis, t(18)))
            conn.execute("UPDATE lab_order SET status='sampel_diambil' WHERE id=?", (oid,))
            log_status(conn, oid, "sampel_diambil", analis, "Sampel diambil & diberi barcode", t(18))
        crit = False
        if reach >= 3:
            vals = {}
            for k in kodes:
                for p in params[tests[k]["id"]]:
                    if p["rumus"]:
                        continue
                    if fixed and p["kode"] in fixed:
                        v = fixed[p["kode"]]
                    else:
                        v = _gen_value(p, pt["jenis_kelamin"], rng, rng.random() < 0.16)
                    flag, v = evaluate(p, v, pt["jenis_kelamin"])
                    crit = crit or flag in ("HH", "LL")
                    vals[(k, p["kode"])] = float(v) if p["tipe"] == "angka" else None
                    conn.execute("""INSERT INTO order_result(order_id,parameter_id,nilai,flag,rujukan_teks,sumber)
                                    VALUES (?,?,?,?,?,?)""",
                                 (oid, p["id"], v, flag, ref_text(p, pt["jenis_kelamin"]), rng.choice(["alat", "alat", "manual"])))
                for p in params[tests[k]["id"]]:
                    if p["rumus"]:
                        kv = {c: x for (kk, c), x in vals.items() if kk == k and x is not None}
                        v = fmt_lab(eval_formula(p["rumus"], kv), p["desimal"])
                        flag, v = evaluate(p, v, pt["jenis_kelamin"])
                        conn.execute("""INSERT INTO order_result(order_id,parameter_id,nilai,flag,rujukan_teks,sumber)
                                        VALUES (?,?,?,?,?,'rumus')""", (oid, p["id"], v, flag, ref_text(p, pt["jenis_kelamin"])))
            conn.execute("UPDATE lab_order SET status='diperiksa', waktu_hasil=?, petugas_hasil=?, versi=0 WHERE id=?",
                         (t(35), analis, oid))
            log_status(conn, oid, "diperiksa", analis, "Hasil diinput / ditarik dari alat", t(35))
        if reach >= 4:
            conn.execute("UPDATE lab_order SET status='validasi1', validator1_id=?, waktu_validasi1=? WHERE id=?",
                         (analis, t(38), oid))
            log_status(conn, oid, "validasi1", analis, "Validasi tahap 1 (analis)", t(38))
            if crit:
                conn.execute("UPDATE lab_order SET kritis_lapor_at=?, kritis_lapor_ke=? WHERE id=?",
                             (t(42), "dr. jaga IGD", oid))
        if reach >= 5:
            tat = rng.randint(30, 58)
            conn.execute("UPDATE lab_order SET status='selesai', validator2_id=?, waktu_validasi2=? WHERE id=?",
                         (uid["patologi"], t(tat), oid))
            log_status(conn, oid, "selesai", uid["patologi"], "Validasi akhir Sp.PK, hasil terkirim ke dokter", t(tat))
        # pembayaran
        if pay is None:
            pay = "full" if reach >= 5 and rng.random() < 0.85 else "none"
        metode = {"BPJS": "Klaim BPJS", "Asuransi": "Asuransi"}.get(pt["penjamin"]) or rng.choice(["Tunai", "QRIS", "Transfer"])
        if pay == "full" or (isinstance(pay, tuple) and pay[0] == "full"):
            m = pay[1] if isinstance(pay, tuple) else metode
            conn.execute("INSERT INTO payment(billing_id,jumlah,metode,waktu,user_id) VALUES (?,?,?,?,?)",
                         (bid, subtotal, m, t(45), uid["kasir"]))
        elif isinstance(pay, tuple) and pay[0] == "dp":
            conn.execute("INSERT INTO payment(billing_id,jumlah,metode,waktu,user_id,catatan) VALUES (?,?,?,?,?,'DP')",
                         (bid, pay[1], "Transfer", t(20), uid["kasir"]))
        from .services import recalc_billing
        recalc_billing(conn, bid)
        return oid

    paket = [["HEM-DL"], ["KIM-GDS"], ["URN-L"], ["HEM-DL", "KIM-GDS"], LIPID, GINJAL, HATI, ["KIM-UA"],
             ["HEM-LED"], ["KIM-ELE"], ["HEM-DL"] + GINJAL, LIPID + ["KIM-GDP"], ["KIM-GDP", "KIM-UA"], ["HEM-DL", "URN-L"],
             ["HEM-DL", "HEM-HJ"], ["KIM-BIL", "KIM-ALB"]]
    diags = ["E11.9 — Diabetes Mellitus Tipe 2 tanpa komplikasi", "I10 — Hipertensi esensial", "R50.9 — Demam, tidak spesifik",
             "Z00.0 — Pemeriksaan kesehatan umum", "E78.5 — Dislipidemia", None]
    units = ["Poli Penyakit Dalam", "Poli Anak", "Poli Umum", "Poli Jantung"]
    pids = [p for p in patients if patients[p]["no_rm"] not in ("00-12-05",)]
    budi_h = by_rm["00-12-05"]

    # 14 hari ke belakang: selesai
    for back in range(14, 0, -1):
        day = today - timedelta(days=back)
        for i in range(rng.randint(5, 10)):
            pt = patients[rng.choice(pids)]
            dt = datetime.combine(day, datetime.min.time()) + timedelta(hours=7 + i // 2, minutes=rng.randint(0, 59))
            pr = rng.choices(["rutin", "cito", "stat"], [8, 1.2, 0.8])[0]
            make_order(day, pt, rng.choice(paket), "selesai", dt, prioritas=pr,
                       asal="IGD" if pr == "stat" else rng.choice(["Rawat Jalan"] * 3 + ["Rawat Inap"]),
                       unit="Instalasi Gawat Darurat" if pr == "stat" else rng.choice(units),
                       diag=rng.choice(diags), reject_first=rng.random() < 0.06)
    # Riwayat Budi Hartono (untuk delta check) & Budi S. pada slide kuliah tamu
    d7 = today - timedelta(days=7)
    make_order(d7, budi_h, ["HEM-DL", "KIM-ELE"], "selesai", datetime.combine(d7, datetime.min.time()) + timedelta(hours=8, minutes=10),
               fixed={"HB": "11.4", "HCT": "36.0", "WBC": "9200", "PLT": "230000", "RBC": "4.10", "RDW": "14.2", "NA": "139", "K": "4.9", "CL": "102"},
               diag="N18.9 — Penyakit ginjal kronik", pay="full", dokter=doc_ids[0])
    d1 = today - timedelta(days=1)
    make_order(d1, by_rm["00-12-34"], ["HEM-DL", "KIM-GDS"], "selesai", datetime.combine(d1, datetime.min.time()) + timedelta(hours=8, minutes=40),
               fixed={"HB": "13.5", "HCT": "41.0", "WBC": "7800", "PLT": "250000", "RBC": "4.80", "RDW": "13.0", "GDS": "210"},
               diag="E11.9 — Diabetes Mellitus Tipe 2 tanpa komplikasi", catatan="Kontrol rutin DM", pay="full", dokter=doc_ids[0])

    # ---- Antrian hari ini: mengikuti desain (8 order) --------------------------------
    def at(mins_ago):
        d = now - timedelta(minutes=mins_ago)
        return d if d.date() == today else datetime.combine(today, datetime.min.time()) + timedelta(minutes=5)
    plan = [
        ("00-12-01", ["HEM-DL"], "selesai", at(150), "rutin", "Rawat Jalan", "Poli Penyakit Dalam", "Z00.0 — Pemeriksaan kesehatan umum", None, "full"),
        ("00-12-02", ["HEM-DL"], "selesai", at(130), "rutin", "Rawat Jalan", "Poli Umum", "R50.9 — Demam, tidak spesifik", None, ("full", "QRIS")),
        ("00-12-03", ["KIM-KOL", "HEM-DL"], "selesai", at(115), "rutin", "Rawat Jalan", "Poli Penyakit Dalam", "E78.5 — Dislipidemia", None, ("full", "Tunai")),
        ("00-12-04", ["HEM-DL", "KIM-GDP"], "diperiksa", at(70), "cito", "Rawat Inap", "Ruang Melati", "E11.9 — Diabetes Mellitus Tipe 2 tanpa komplikasi", None, ("dp", 50000)),
        ("00-12-05", ["KIM-ELE", "HEM-DL"], "validasi1", at(60), "stat", "IGD", "Instalasi Gawat Darurat", "N18.9 — Penyakit ginjal kronik",
         {"HB": "10.2", "HCT": "30.8", "WBC": "14800", "PLT": "210000", "RBC": "3.90", "RDW": "14.0", "NA": "136", "K": "6.8", "CL": "101"}, "none"),
        ("00-12-06", ["KIM-GDS"], "dipanggil", at(25), "rutin", "Rawat Jalan", "Poli Penyakit Dalam", "E11.9 — Diabetes Mellitus Tipe 2 tanpa komplikasi", None, "none"),
        ("00-12-07", ["KIM-KOL"], "menunggu", at(15), "rutin", "Rawat Jalan", "Poli Umum", "E78.5 — Dislipidemia", None, "none"),
        ("00-12-08", ["HEM-DL", "URN-L"], "menunggu", at(8), "cito", "Rawat Jalan", "Poli Kandungan", "N39.0 — Infeksi saluran kemih", None, "none"),
    ]
    for rm, kodes, st, dt, pr, asal, unit, diag, fixed, pay in plan:
        make_order(today, by_rm[rm], kodes, st, dt, prioritas=pr, asal=asal, unit=unit, diag=diag, fixed=fixed, pay=pay,
                   reject_first=(rm == "00-12-04"), dokter=doc_ids[2] if asal == "IGD" else None)
    # pembayaran hasil seed yang 'full' pada order hari ini selesai mengikuti metode penjamin
    # (Aisyah -> Klaim BPJS) sudah ditangani oleh pay="full".

    # ---- inventaris & QC ---------------------------------------------------------------
    for nama, sat, stok, mn, cat in REAGEN:
        conn.execute("INSERT INTO reagent(nama,satuan,stok,stok_min,catatan) VALUES (?,?,?,?,?)", (nama, sat, stok, mn, cat))
    for analit, mean, sd in [("Glukosa", 100.0, 2.5), ("Kolesterol", 200.0, 4.0), ("Hemoglobin", 13.0, 0.25)]:
        for back in range(19, -1, -1):
            conn.execute("INSERT INTO qc_result(tanggal,analit,nilai,mean,sd,user_id) VALUES (?,?,?,?,?,?)",
                         ((today - timedelta(days=back)).isoformat(), analit,
                          round(rng.gauss(mean, sd * 0.7), 2), mean, sd, uid["analis"]))
