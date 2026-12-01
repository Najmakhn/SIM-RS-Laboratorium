"""Tes alur utama SIMRS Lab:  python -m pytest -q   (atau: python tests/test_app.py)"""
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
from app.services import evaluate  # noqa: E402


def make_client(role="admin"):
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    c = app.test_client()
    login(c, role)
    return app, c


def csrf(c, url="/"):
    html = c.get(url).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(c, role):
    r = c.get("/login")
    tok = re.search(r'name="csrf_token" value="([^"]+)"', r.get_data(as_text=True)).group(1)
    pw = {"admin": "admin123", "analis": "analis123", "dokter": "dokter123"}[role]
    r = c.post("/login", data={"username": role, "password": pw, "csrf_token": tok})
    assert r.status_code == 302


def test_semua_halaman_terbuka():
    app, c = make_client()
    for url in ["/", "/orders/", "/orders/?q=Budi&status=diperiksa", "/orders/baru", "/patients/", "/patients/?q=00-12",
                "/patients/1", "/master/tests", "/master/tests/1", "/master/tests/baru", "/master/doctors",
                "/billing/", "/billing/?status=lunas", "/reports/", "/reports/export.csv", "/search?q=Budi"]:
        assert c.get(url).status_code == 200, url


def test_login_wajib_dan_salah_password():
    app = create_app({"DATABASE": str(Path(tempfile.mkdtemp()) / "t.db"), "TESTING": True})
    c = app.test_client()
    assert c.get("/orders/").status_code == 302
    tok = re.search(r'value="([^"]+)"', c.get("/login").get_data(as_text=True)).group(1)
    r = c.post("/login", data={"username": "admin", "password": "salah", "csrf_token": tok})
    assert "salah" in r.get_data(as_text=True)


def test_csrf_menolak_post_tanpa_token():
    app, c = make_client()
    assert c.post("/orders/1/panggil", data={}).status_code == 400


def test_flag_otomatis_sesuai_materi():
    app, c = make_client()
    with app.app_context():
        hb = query("SELECT * FROM test_parameter WHERE nama='Hemoglobin'", one=True)
        gds = query("SELECT * FROM test_parameter WHERE nama='Glukosa Sewaktu'", one=True)
        assert evaluate(hb, "13,5", "L")[0] == "N"
        assert evaluate(hb, "11", "L")[0] == "L" and evaluate(hb, "11", "P")[0] == "L"
        assert evaluate(hb, "12.5", "P")[0] == "N"        # rujukan beda per jenis kelamin
        assert evaluate(gds, "210", "L")[0] == "H"        # contoh GDS 210 -> H pada materi
        assert evaluate(gds, "35", "L")[0] == "LL"


def test_budi_b05_sesuai_gambar_materi():
    app, c = make_client()
    with app.app_context():
        o = query("""SELECT o.* FROM lab_order o JOIN patient p ON p.id=o.patient_id
                     WHERE p.no_rm='00-12-34' AND o.tgl_order LIKE date('now','localtime')||'%'""", one=True)
        assert o["kode_antrian"] == "B-05" and o["status"] == "diperiksa"
        r = query("""SELECT tp.nama, r.nilai, r.flag FROM order_result r JOIN test_parameter tp ON tp.id=r.parameter_id
                     WHERE r.order_id=?""", (o["id"],))
        d = {x["nama"]: (x["nilai"], x["flag"]) for x in r}
        assert d["Glukosa Sewaktu"] == ("210", "H") and d["Hemoglobin"] == ("13.5", "N")


def test_alur_enam_langkah_end_to_end():
    app, c = make_client()
    tok = csrf(c, "/orders/baru")
    with app.app_context():
        tes = {r["kode"]: r["id"] for r in query("SELECT id, kode FROM lab_test WHERE kode IN ('HEM-DL','KIM-GDS')")}
    # 1. order masuk
    r = c.post("/orders/baru", data={"csrf_token": tok, "patient_id": 2, "doctor_id": 1, "asal": "IGD",
                                     "prioritas": "cito", "test_id": [tes["HEM-DL"], tes["KIM-GDS"]],
                                     "catatan": "uji"})
    assert r.status_code == 302
    oid = int(r.headers["Location"].rstrip("/").split("/")[-1])
    with app.app_context():
        assert query("SELECT status FROM lab_order WHERE id=?", (oid,), one=True)["status"] == "menunggu"
        b = query("SELECT total FROM billing WHERE order_id=?", (oid,), one=True)
        assert b["total"] == 55000 + 20000            # tarif -> billing otomatis
    # langkah tidak berurutan ditolak
    c.post(f"/orders/{oid}/validasi", data={"csrf_token": tok})
    with app.app_context():
        assert query("SELECT status FROM lab_order WHERE id=?", (oid,), one=True)["status"] == "menunggu"
    # 2. panggil
    c.post(f"/orders/{oid}/panggil", data={"csrf_token": tok})
    # 3. tanpa cek identitas ditolak
    c.post(f"/orders/{oid}/sampel", data={"csrf_token": tok, "jenis_sampel": "Darah"})
    with app.app_context():
        assert query("SELECT status FROM lab_order WHERE id=?", (oid,), one=True)["status"] == "dipanggil"
    c.post(f"/orders/{oid}/sampel", data={"csrf_token": tok, "identitas_ok": "1", "jenis_sampel": "Darah EDTA"})
    with app.app_context():
        o = query("SELECT * FROM lab_order WHERE id=?", (oid,), one=True)
        assert o["status"] == "sampel_diambil" and o["barcode"]                    # 4. barcode
        pid = {r["nama"]: r["id"] for r in query("""SELECT tp.id, tp.nama FROM test_parameter tp
               JOIN order_test ot ON ot.test_id=tp.test_id WHERE ot.order_id=?""", (oid,))}
    assert c.get(f"/orders/{oid}/label").status_code == 200
    # 5. input hasil; validasi sebelum lengkap ditolak
    c.post(f"/orders/{oid}/hasil", data={"csrf_token": tok, f"nilai_{pid['Hemoglobin']}": "9,0"})
    c.post(f"/orders/{oid}/validasi", data={"csrf_token": tok})
    with app.app_context():
        assert query("SELECT status FROM lab_order WHERE id=?", (oid,), one=True)["status"] == "diperiksa"
    nilai = {"Hemoglobin": "9,0", "Hematokrit": "44", "Eritrosit": "4,90", "Leukosit": "7800",
             "Trombosit": "250000", "MCV": "90", "MCH": "29,5", "MCHC": "34", "RDW": "13",
             "Glukosa Sewaktu": "250"}
    data = {"csrf_token": tok, **{f"nilai_{pid[n]}": v for n, v in nilai.items()}}
    c.post(f"/orders/{oid}/hasil", data=data)
    with app.app_context():
        fl = {r["nama"]: r["flag"] for r in query("""SELECT tp.nama, r.flag FROM order_result r
              JOIN test_parameter tp ON tp.id=r.parameter_id WHERE r.order_id=?""", (oid,))}
        assert fl["Hemoglobin"] == "L" and fl["Glukosa Sewaktu"] == "H" and fl["Leukosit"] == "N"
    assert c.get(f"/orders/{oid}/cetak").status_code == 302   # belum divalidasi
    # 6. validasi
    c.post(f"/orders/{oid}/validasi", data={"csrf_token": tok})
    with app.app_context():
        o = query("SELECT * FROM lab_order WHERE id=?", (oid,), one=True)
        assert o["status"] == "selesai" and o["validator_id"]
    assert c.get(f"/orders/{oid}/cetak").status_code == 200
    # hasil terkunci setelah validasi
    c.post(f"/orders/{oid}/hasil", data={"csrf_token": tok, f"nilai_{pid['Hemoglobin']}": "15"})
    with app.app_context():
        assert query("SELECT nilai FROM order_result WHERE order_id=? AND parameter_id=?",
                     (oid, pid["Hemoglobin"]), one=True)["nilai"] == "9"
    # barcode scan -> langsung ke order
    r = c.get(f"/search?q={o['barcode']}")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/orders/{oid}")


def test_pencarian_dan_crud_pasien():
    app, c = make_client()
    tok = csrf(c, "/patients/baru")
    r = c.post("/patients/baru", data={"csrf_token": tok, "nama": "Uji Coba", "jenis_kelamin": "P",
                                       "tgl_lahir": "1999-05-05", "alamat": "Surabaya", "no_hp": "0811"})
    assert r.status_code == 302
    assert "Uji Coba" in c.get("/patients/?q=Uji").get_data(as_text=True)
    assert "Uji Coba" in c.get("/search?q=Uji").get_data(as_text=True)
    assert "Uji Coba" in c.get("/api/patients?q=Uji").get_data(as_text=True)
    bad = c.post("/patients/baru", data={"csrf_token": tok, "nama": "", "jenis_kelamin": "", "tgl_lahir": "2999-01-01"})
    assert bad.status_code == 200 and "wajib" in bad.get_data(as_text=True)


def test_hak_akses_peran():
    app, c = make_client("dokter")
    tok = csrf(c)
    assert c.get("/master/tests/baru").status_code == 403
    assert c.post("/orders/1/panggil", data={"csrf_token": tok}).status_code == 403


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


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
