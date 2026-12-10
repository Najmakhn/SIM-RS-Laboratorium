"""Tes alur utama SIMRS Lab v2:  python -m pytest -q"""
import csv
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import create_app  # noqa: E402
from app.catalog import MASTER_CSV, import_master  # noqa: E402
from app.db import daftar_migrasi, jalankan_migrasi, query  # noqa: E402
from app.services import eval_formula, evaluate, next_no_rm, qc_status  # noqa: E402

PW = {"admin": "admin123", "analis": "analis123", "dokter": "dokter123", "kasir": "kasir123", "patologi": "patologi123"}


def make(role="admin"):
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    c = app.test_client()
    login(c, role)
    return app, c


make_client = make


def tok(c, url="/"):
    return re.search(r'name="csrf_token" value="([^"]+)"', c.get(url).get_data(as_text=True)).group(1)


def login(c, role):
    t = re.search(r'name="csrf_token" value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    assert c.post("/login", data={"username": role, "password": PW[role], "csrf_token": t}).status_code == 302


def tid(app, *kodes):
    with app.app_context():
        m = {r["kode"]: r["id"] for r in query("SELECT id, kode FROM lab_test")}
    return [m[k] for k in kodes]


def order_today(app, kode):
    with app.app_context():
        return query("SELECT * FROM lab_order WHERE kode_antrian=? AND tgl_order LIKE date('now','localtime')||'%'", (kode,), one=True)


def status(app, oid):
    with app.app_context():
        return query("SELECT status FROM lab_order WHERE id=?", (oid,), one=True)["status"]


def test_semua_halaman_terbuka():
    app, c = make()
    for u in ["/", "/orders/", "/orders/?status=menunggu&q=Rina", "/orders/baru", "/samples/", "/results/", "/patients/", "/patients/?q=3273",
              "/patients/baru", "/patients/1", "/patients/1/edit", "/master/tests", "/master/tests/1", "/master/tests/baru", "/master/doctors", "/master/users",
              "/billing/", "/billing/?periode=semua&status=lunas", "/billing/1", "/reports/", "/reports/?periode=7hari", "/reports/export.xlsx",
              "/search?q=Budi", "/orders/1/laporan", "/antrian", "/api/queue", "/api/patients?q=a"]:
        assert c.get(u).status_code == 200, u
    assert c.get("/orders/999/hasil").status_code == 404


def test_asisten_dr_labi_tersedia_offline_di_dock():
    app, c = make()
    html = c.get("/").get_data(as_text=True)
    assert 'id="btn-dr-assistant"' in html
    assert ">Asisten</span>" in html
    assert "launcherSelector: '#btn-dr-assistant'" in html
    assert "endpoint: ''" in html
    assistant_js = c.get("/static/js/dr-assistant.js")
    assert assistant_js.status_code == 200
    assistant_js = assistant_js.get_data(as_text=True)
    assert "Siap Membantu dan Siap Menolong" in assistant_js
    assert "mix-blend-mode:multiply" in assistant_js


def test_login_csrf_dan_halaman_publik():
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    c = app.test_client()
    assert c.get("/orders/").status_code == 302
    assert c.get("/antrian").status_code == 200 and c.get("/api/queue").status_code == 200
    t = re.search(r'value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    assert "salah" in c.post("/login", data={"username": "admin", "password": "x", "csrf_token": t}).get_data(as_text=True)
    login(c, "admin")
    assert c.post("/orders/1/panggil", data={}).status_code == 400


def test_flag_rumus_dan_rujukan():
    app, c = make()
    with app.app_context():
        P = lambda k: query("SELECT * FROM test_parameter WHERE kode=? LIMIT 1", (k,), one=True)
        assert evaluate(P("HB"), "10.2", "L")[0] == "L" and evaluate(P("HB"), "12.5", "P")[0] == "N"
        assert evaluate(P("K"), "6.8", "L")[0] == "HH" and evaluate(P("GDS"), "210", "L")[0] == "H"
        assert evaluate(P("PRO"), "+2", "L")[0] == "A" and evaluate(P("PRO"), "Negatif", "L")[0] == "N"
        assert abs(eval_formula("HB/HCT*100", {"HB": 13.5, "HCT": 41.0}) - 32.93) < 0.01
        conn = sqlite3.connect(app.config["DATABASE"]); conn.row_factory = sqlite3.Row
        assert next_no_rm(conn).startswith("00-12-")
    assert qc_status([0.2, 3.4])[1] == "critical" and qc_status([0.5, 0.1])[1] == "success"


def test_data_hari_ini_sesuai_desain():
    app, c = make()
    with app.app_context():
        assert query("SELECT COUNT(*) c FROM lab_order WHERE tgl_order LIKE date('now','localtime')||'%'", one=True)["c"] == 8
        o = order_today(app, "S-01")
        assert o["status"] == "validasi1"
        r = {x["kode"]: (x["nilai"], x["flag"]) for x in query(
            "SELECT p.kode, r.nilai, r.flag FROM order_result r JOIN test_parameter p ON p.id=r.parameter_id WHERE r.order_id=?", (o["id"],))}
        assert r["K"] == ("6.8", "HH") and r["HB"] == ("10.2", "L") and r["WBC"] == ("14800", "H") and r["MCHC"] == ("33.1", "N")
    html = c.get(f"/orders/{o['id']}/hasil").get_data(as_text=True)
    assert "KRITIS (Panic)" in html and "11.4 (-10.5%)" in html            # delta check dari kunjungan lalu


def test_alur_lengkap_order_sampai_validasi_2_tahap():
    app, c = make()
    t = tok(c, "/orders/baru")
    r = c.post("/orders/baru", data={"csrf_token": t, "patient_id": 7, "doctor_id": 1, "asal": "Rawat Jalan", "unit_asal": "Poli Umum",
                                     "prioritas": "stat", "persiapan": "Non-Puasa", "test_id": tid(app, "HEM-DL", "KIM-GDS"), "diagnosa": "I10 — Hipertensi esensial"})
    assert r.status_code == 302
    with app.app_context():
        o = query("SELECT * FROM lab_order ORDER BY id DESC LIMIT 1", one=True)
        oid = o["id"]
        assert o["kode_antrian"] == "S-02" and o["status"] == "menunggu"
        b = query("SELECT * FROM billing WHERE order_id=?", (oid,), one=True)
        assert b["subtotal"] == 55000 + 20000      # pasien 7 = Umum; tarif dari dataset_master_lab.csv
    c.post(f"/orders/{oid}/panggil", data={"csrf_token": t})
    assert status(app, oid) == "dipanggil"
    # identitas belum dicentang -> ditolak
    c.post(f"/orders/{oid}/sampel", data={"csrf_token": t, "aksi": "simpan", "status_0": "dikumpulkan", "status_1": "dikumpulkan"})
    assert status(app, oid) == "dipanggil"
    # tolak sampel (hemolisis) lalu ambil ulang
    c.post(f"/orders/{oid}/sampel", data={"csrf_token": t, "aksi": "tolak", "alasan": "Hemolisis"})
    with app.app_context():
        assert query("SELECT COUNT(*) c FROM specimen WHERE order_id=? AND status='ditolak'", (oid,), one=True)["c"] == 2
    c.post(f"/orders/{oid}/sampel", data={"csrf_token": t, "aksi": "simpan", "v_nama": "1", "v_lahir": "1",
                                          "status_0": "dikumpulkan", "status_1": "diterima", "vol_0": "3", "vol_1": "5"})
    assert status(app, oid) == "sampel_diambil"
    assert c.get(f"/orders/{oid}/label").status_code == 200
    # hasil
    with app.app_context():
        ids = {x["kode"]: x["id"] for x in query("""SELECT p.kode, p.id FROM test_parameter p JOIN order_test ot ON ot.test_id=p.test_id
                                                   WHERE ot.order_id=?""", (oid,))}
    c.post(f"/orders/{oid}/hasil/validasi1", data={"csrf_token": t})              # belum ada hasil
    assert status(app, oid) == "sampel_diambil"
    c.post(f"/orders/{oid}/hasil/simpan", data={"csrf_token": t, f"nilai_{ids['HB']}": "13.5", f"nilai_{ids['HCT']}": "41",
          f"nilai_{ids['WBC']}": "7800", f"nilai_{ids['PLT']}": "250000", f"nilai_{ids['RBC']}": "4.8", f"nilai_{ids['RDW']}": "13",
          f"nilai_{ids['GDS']}": "210"})
    assert status(app, oid) == "diperiksa"
    with app.app_context():
        res = {x["kode"]: (x["nilai"], x["flag"], x["sumber"]) for x in query(
            "SELECT p.kode, r.nilai, r.flag, r.sumber FROM order_result r JOIN test_parameter p ON p.id=r.parameter_id WHERE r.order_id=?", (oid,))}
        assert res["MCHC"] == ("32.9", "N", "rumus") and res["MCV"][0] == "85.4" and res["GDS"][1] == "H"
    c.post(f"/orders/{oid}/hasil/validasi2", data={"csrf_token": t})              # lompati tahap 1 -> ditolak
    assert status(app, oid) == "diperiksa"
    c.post(f"/orders/{oid}/hasil/validasi1", data={"csrf_token": t})
    assert status(app, oid) == "validasi1"
    assert c.get(f"/orders/{oid}/cetak").status_code == 302                       # belum final
    c.post(f"/orders/{oid}/hasil/validasi2", data={"csrf_token": t})
    assert status(app, oid) == "selesai"
    html = c.get(f"/orders/{oid}/cetak").get_data(as_text=True)
    assert "LAPORAN HASIL PEMERIKSAAN" in html
    sig = re.search(r"/verify/([^/]+)/([0-9a-f]{16})", html)
    assert sig and "Dokumen Valid" in c.get(sig.group(0)).get_data(as_text=True)
    assert "Dokumen Tidak Valid" in c.get(f"/verify/{sig.group(1)}/{'0' * 16}").get_data(as_text=True)
    # hasil terkunci
    c.post(f"/orders/{oid}/hasil/simpan", data={"csrf_token": t, f"nilai_{ids['HB']}": "5"})
    with app.app_context():
        assert query("SELECT nilai FROM order_result WHERE order_id=? AND parameter_id=?", (oid, ids["HB"]), one=True)["nilai"] == "13.5"
    # barcode sampel -> buka order
    with app.app_context():
        code = query("SELECT kode FROM specimen WHERE order_id=? AND status!='ditolak' LIMIT 1", (oid,), one=True)["kode"]
    r = c.get(f"/search?q={code}")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/orders/{oid}")


def test_nilai_kritis_wajib_dilaporkan_saat_validasi_1():
    app, c = make("analis")
    t = tok(c, "/orders/")
    # order STAT hari ini sudah validasi1; buat order baru bernilai kritis
    ca = app.test_client(); login(ca, "admin"); ta = tok(ca, "/orders/baru")
    ca.post("/orders/baru", data={"csrf_token": ta, "patient_id": 7, "doctor_id": 1, "test_id": tid(app, "KIM-ELE")})
    with app.app_context():
        oid = query("SELECT id FROM lab_order ORDER BY id DESC LIMIT 1", one=True)["id"]
    c.post(f"/orders/{oid}/panggil", data={"csrf_token": t})
    c.post(f"/orders/{oid}/sampel", data={"csrf_token": t, "aksi": "simpan", "v_nama": "1", "v_lahir": "1", "status_0": "dikumpulkan"})
    with app.app_context():
        ids = {x["kode"]: x["id"] for x in query("SELECT p.kode, p.id FROM test_parameter p JOIN order_test ot ON ot.test_id=p.test_id WHERE ot.order_id=?", (oid,))}
    c.post(f"/orders/{oid}/hasil/simpan", data={"csrf_token": t, f"nilai_{ids['NA']}": "140", f"nilai_{ids['K']}": "7.2", f"nilai_{ids['CL']}": "100"})
    c.post(f"/orders/{oid}/hasil/validasi1", data={"csrf_token": t})
    assert status(app, oid) == "diperiksa"
    c.post(f"/orders/{oid}/hasil/validasi1", data={"csrf_token": t, "lapor_ke": "dr. jaga IGD", "kritis_ok": "1"})
    assert status(app, oid) == "validasi1"
    with app.app_context():
        assert query("SELECT kritis_lapor_ke FROM lab_order WHERE id=?", (oid,), one=True)["kritis_lapor_ke"] == "dr. jaga IGD"
    assert c.post(f"/orders/{oid}/hasil/validasi2", data={"csrf_token": t}).status_code == 403   # analis tak boleh tahap 2


def test_billing_dp_diskon_lunas():
    app, c = make("kasir")
    t = tok(c, "/billing/")
    with app.app_context():
        b = query("""SELECT b.* FROM billing b JOIN lab_order o ON o.id=b.order_id WHERE o.kode_antrian='B-04'
                     AND o.tgl_order LIKE date('now','localtime')||'%'""", one=True)
    bid, total = b["id"], b["total"]
    c.post(f"/billing/{bid}/bayar", data={"csrf_token": t, "jumlah": "10000", "metode": "QRIS"})
    with app.app_context():
        assert query("SELECT status FROM billing WHERE id=?", (bid,), one=True)["status"] == "sebagian"
    c.post(f"/billing/{bid}/diskon", data={"csrf_token": t, "diskon": "5000"})
    c.post(f"/billing/{bid}/bayar", data={"csrf_token": t, "jumlah": str(total * 2), "metode": "Tunai"})       # melebihi sisa
    c.post(f"/billing/{bid}/bayar", data={"csrf_token": t, "jumlah": str(total - 5000 - 10000), "metode": "Tunai"})
    with app.app_context():
        x = query("SELECT * FROM billing WHERE id=?", (bid,), one=True)
        assert x["status"] == "lunas" and x["dibayar"] == total - 5000
    assert c.get(f"/billing/{bid}/kuitansi").status_code == 200


def test_hak_akses_peran():
    for role, denied in [("dokter", ["/billing/", "/samples/", "/master/users", "/master/tests/baru"]),
                         ("analis", ["/billing/", "/master/users"]), ("kasir", ["/samples/", "/results/"]),
                         ("patologi", ["/billing/", "/samples/", "/orders/baru"])]:
        app, c = make(role)
        for u in denied:
            assert c.get(u).status_code == 403, (role, u)
    app, c = make("patologi")
    assert c.get("/results/").status_code == 200


def test_pasien_nik_duplikat_dan_validasi():
    app, c = make()
    t = tok(c, "/patients/baru")
    base = {"csrf_token": t, "nama": "Uji Coba", "jenis_kelamin": "P", "tgl_lahir": "1999-05-05", "penjamin": "Umum", "alamat": "-", "no_hp": "0811"}
    assert "terdeteksi duplikat" in c.post("/patients/baru", data={**base, "nik": "3273015405950002"}).get_data(as_text=True)
    assert "16 digit" in c.post("/patients/baru", data={**base, "nik": "123"}).get_data(as_text=True)
    assert c.post("/patients/baru", data={**base, "nik": "3273999999999999"}).status_code == 302
    assert "Uji Coba" in c.get("/patients/?q=3273999").get_data(as_text=True)


def test_laporan_master_dan_inventaris():
    app, c = make()
    html = c.get("/reports/").get_data(as_text=True)
    assert "Stok menipis" in html and "In-Control" in html and "Levey" in html
    t = tok(c, "/reports/")
    c.post("/reports/reagent/1/reorder", data={"csrf_token": t})
    c.post("/reports/reagent/1/stok", data={"csrf_token": t, "tambah": "10"})
    with app.app_context():
        assert query("SELECT stok FROM reagent WHERE id=1", one=True)["stok"] == 12
    c.post("/master/users/simpan", data={"csrf_token": t, "username": "baru1", "nama": "Petugas Baru", "role": "kasir", "password": "rahasia1"})
    with app.app_context():
        assert query("SELECT role FROM user WHERE username='baru1'", one=True)["role"] == "kasir"
    x = c.get("/reports/export.xlsx")
    assert x.headers["Content-Type"].startswith("application/vnd.openxmlformats") and x.data[:2] == b"PK"


def test_login_dikunci_setelah_5_kali_gagal():
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    c = app.test_client()
    tok = re.search(r'value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    for _ in range(5):
        c.post("/login", data={"username": "analis2", "password": "salah", "csrf_token": tok})
    # percobaan ke-6 ditolak walaupun password-nya benar
    r = c.post("/login", data={"username": "analis2", "password": "analis123", "csrf_token": tok})
    assert r.status_code == 429
    assert "Terlalu banyak percobaan" in r.get_data(as_text=True)
    # username lain tidak ikut terkunci
    r = c.post("/login", data={"username": "dokter", "password": "dokter123", "csrf_token": tok})
    assert r.status_code == 302


def test_sesi_login_punya_batas_waktu():
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    c = app.test_client()
    tok = re.search(r'value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    r = c.post("/login", data={"username": "admin", "password": "admin123", "csrf_token": tok})
    cookie = r.headers.get("Set-Cookie", "")
    assert "session=" in cookie and "Expires=" in cookie
    assert app.permanent_session_lifetime.total_seconds() == 8 * 3600


def test_galat_server_tampil_halaman_ramah():
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": False})

    @app.route("/uji-galat")
    def uji_galat():
        raise RuntimeError("galat uji")

    c = app.test_client()
    login(c, "admin")
    r = c.get("/uji-galat")
    assert r.status_code == 500
    html = r.get_data(as_text=True)
    assert "Terjadi kesalahan di server" in html
    assert "galat uji" not in html  # detail galat tidak bocor ke pengguna


def test_database_baru_langsung_di_versi_migrasi_terbaru():
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    conn = sqlite3.connect(app.config["DATABASE"])
    terbaru = max((n for n, _ in daftar_migrasi()), default=0)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == terbaru
    indeks = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"idx_param_test", "idx_result_param"} <= indeks


def test_migrasi_baru_tidak_menghapus_data_lama():
    folder = Path(tempfile.mkdtemp())
    (folder / "0001_buat_tabel.sql").write_text("CREATE TABLE contoh (nama TEXT);")
    conn = sqlite3.connect(":memory:")
    assert jalankan_migrasi(conn, folder) == ["0001_buat_tabel.sql"]
    conn.execute("INSERT INTO contoh VALUES ('data lama')")
    conn.commit()
    # anggota tim menambah migrasi baru: kolom baru masuk, data lama tetap ada
    (folder / "0002_tambah_kolom.sql").write_text("ALTER TABLE contoh ADD COLUMN catatan TEXT;")
    assert jalankan_migrasi(conn, folder) == ["0002_tambah_kolom.sql"]
    assert conn.execute("SELECT nama, catatan FROM contoh").fetchall() == [("data lama", None)]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
    assert jalankan_migrasi(conn, folder) == []  # dijalankan ulang: tidak ada yang dobel


def test_migrasi_gagal_dibatalkan_seluruhnya():
    folder = Path(tempfile.mkdtemp())
    (folder / "0001_rusak.sql").write_text("CREATE TABLE contoh (nama TEXT); INI BUKAN SQL;")
    conn = sqlite3.connect(":memory:")
    with pytest.raises(RuntimeError, match="0001_rusak.sql"):
        jalankan_migrasi(conn, folder)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 0
    assert conn.execute("SELECT name FROM sqlite_master WHERE name='contoh'").fetchone() is None


def test_nomor_migrasi_dobel_ditolak():
    folder = Path(tempfile.mkdtemp())
    (folder / "0003_punya_budi.sql").write_text("SELECT 1;")
    (folder / "0003_punya_sari.sql").write_text("SELECT 1;")
    with pytest.raises(RuntimeError, match="dobel"):
        daftar_migrasi(folder)


def test_contoh_nilai_di_dataset_menghasilkan_flag_yang_benar():
    app, c = make_client()
    with app.app_context():
        for r in csv.DictReader(open(MASTER_CSV, encoding="utf-8-sig")):
            p = query("""SELECT tp.* FROM test_parameter tp JOIN lab_test t ON t.id=tp.test_id
                         WHERE t.kode=? AND tp.nama=?""", (r["test_kode"], r["param_nama"]), one=True)
            for jk in ("L", "P"):
                assert evaluate(p, r["contoh_normal"], jk)[0] == "N", (r["param_nama"], jk)
                assert evaluate(p, r["contoh_abnormal_kritis"], jk)[0] != "N", (r["param_nama"], jk)


def test_import_master_memperbarui_tanpa_data_dobel():
    conn = sqlite3.connect(":memory:")
    conn.executescript((Path(__file__).resolve().parent.parent / "schema.sql").read_text(encoding="utf-8"))
    pertama = import_master(conn)
    assert pertama["tes_baru"] == 20 and pertama["param_baru"] == 45
    # CSV diubah (tarif naik), lalu diimport ulang: data diperbarui, tidak ada baris dobel
    folder = Path(tempfile.mkdtemp())
    teks = Path(MASTER_CSV).read_text(encoding="utf-8").replace(",Darah Lengkap,Hematologi,Darah EDTA,55000,",
                                                               ",Darah Lengkap,Hematologi,Darah EDTA,60000,")
    (folder / "master.csv").write_text(teks, encoding="utf-8")
    kedua = import_master(conn, folder / "master.csv")
    assert kedua["tes_baru"] == 0 and kedua["param_baru"] == 0 and kedua["tes_diperbarui"] == 20
    assert conn.execute("SELECT COUNT(*) FROM test_parameter").fetchone()[0] == 45
    assert conn.execute("SELECT tarif FROM lab_test WHERE kode='HEM-DL'").fetchone()[0] == 60000


def test_import_master_menolak_csv_tidak_valid():
    folder = Path(tempfile.mkdtemp())
    baris = Path(MASTER_CSV).read_text(encoding="utf-8").splitlines()
    (folder / "rusak.csv").write_text(baris[0] + "\n" + baris[1].replace(",angka,", ",teks,") + "\n", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    with pytest.raises(ValueError, match="Baris 2: tipe"):
        import_master(conn, folder / "rusak.csv")


def test_aplikasi_jalan_di_clone_baru_tanpa_folder_instance(monkeypatch):
    """Clone baru dari GitHub tidak punya folder instance/ (di-.gitignore): aplikasi harus membuatnya sendiri."""
    folder = Path(tempfile.mkdtemp()) / "belum" / "ada" / "instance"
    monkeypatch.delenv("SECRET_KEY", raising=False)
    app = create_app({"DATABASE": str(folder / "simrs_lab.db"), "TESTING": True})
    assert (folder / "simrs_lab.db").exists() and (folder / "simrs_lab.verify-key").exists()
    assert app.test_client().get("/login").status_code == 200


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))


def test_pelaporan_resmi_draf_kirim_dan_cetak():
    app, c = make("patologi")
    with app.app_context():
        o = order_today(app, "S-01")                     # validasi1: siap divalidasi akhir
    oid = o["id"]
    assert c.get(f"/orders/{oid}/cetak").status_code == 302          # belum selesai -> tidak bisa cetak
    html = c.get(f"/orders/{oid}/laporan").get_data(as_text=True)
    assert "Pelaporan Hasil Resmi" in html and "UNIT INSTALASI LABORATORIUM" in html and "BELUM DIVALIDASI AKHIR" in html
    assert "Nilai kritis" in html                                      # kesimpulan otomatis dari flag HH
    t = tok(c, f"/orders/{oid}/laporan")
    r = c.post(f"/orders/{oid}/laporan", data={"csrf_token": t, "aksi": "draf", "dpjp": "dr. Uji, Sp.PK", "kesimpulan1": "Kesimpulan uji",
                                               "kirim_rm": "1"})
    assert r.status_code == 302 and status(app, oid) == "validasi1"
    assert "dr. Uji, Sp.PK" in c.get(f"/orders/{oid}/laporan").get_data(as_text=True)
    # kirim ke pasien tanpa email valid ditolak
    c.post(f"/orders/{oid}/laporan", data={"csrf_token": t, "aksi": "kirim", "kirim_pasien": "1", "email_kirim": "salah"})
    assert status(app, oid) == "validasi1"
    c.post(f"/orders/{oid}/laporan", data={"csrf_token": t, "aksi": "kirim", "dpjp": "dr. Uji, Sp.PK", "kirim_rm": "1", "kirim_satusehat": "1"})
    assert status(app, oid) == "selesai"
    with app.app_context():
        assert query("SELECT status FROM laporan WHERE order_id=?", (oid,), one=True)["status"] == "terkirim"
        assert query("SELECT COUNT(*) c FROM audit_log WHERE aksi='laporan_kirim'", one=True)["c"] == 1
    # terkirim -> dikunci; cetak memakai isian laporan + QR verifikasi
    assert c.post(f"/orders/{oid}/laporan", data={"csrf_token": t, "aksi": "draf"}).status_code == 403
    cetak = c.get(f"/orders/{oid}/cetak").get_data(as_text=True)
    assert "dr. Uji, Sp.PK" in cetak and "data-qr=" in cetak and "TTE-VERIFIED" in cetak


def test_pelaporan_resmi_hak_akses():
    app, c = make("kasir")
    with app.app_context():
        oid = order_today(app, "S-01")["id"]
    assert c.get(f"/orders/{oid}/laporan").status_code == 403
    app, c = make("analis")
    with app.app_context():
        oid = order_today(app, "S-01")["id"]
    t = tok(c, f"/orders/{oid}/laporan")
    assert c.post(f"/orders/{oid}/laporan", data={"csrf_token": t, "aksi": "kirim"}).status_code == 403   # analis tidak boleh mengirim
    assert c.post(f"/orders/{oid}/laporan", data={"csrf_token": t, "aksi": "draf", "dpjp": "X"}).status_code == 302
