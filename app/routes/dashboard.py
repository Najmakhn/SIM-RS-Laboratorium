from datetime import date, timedelta

from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from ..db import query
from ..services import age_of, greeting, shift_name

bp = Blueprint("dashboard", __name__)


def today_like():
    return date.today().isoformat() + "%"


@bp.route("/")
def index():
    like = today_like()
    c = lambda where: query(f"SELECT COUNT(*) c FROM lab_order WHERE tgl_order LIKE ? AND {where}", (like,), one=True)["c"]
    stat = {
        "total": c("status!='batal'"), "menunggu": c("status='menunggu'"), "dipanggil": c("status='dipanggil'"),
        "analisa": c("status IN ('sampel_diambil','diperiksa','validasi1')"), "selesai": c("status='selesai'"),
    }
    stat["proses"] = stat["dipanggil"] + stat["analisa"]
    stat["kritis"] = query("""SELECT COUNT(DISTINCT o.id) c FROM lab_order o JOIN order_result r ON r.order_id=o.id
                              WHERE o.tgl_order LIKE ? AND r.flag IN ('HH','LL') AND o.status IN ('diperiksa','validasi1')""",
                           (like,), one=True)["c"]
    tat = query("""SELECT AVG((julianday(waktu_validasi2)-julianday(tgl_order))*1440) m FROM lab_order
                   WHERE status='selesai' AND tgl_order >= ?""", ((date.today() - timedelta(days=14)).isoformat(),), one=True)["m"]
    stat["tat"] = round(tat) if tat else 0
    recent = query("""SELECT o.*, p.nama pasien, p.no_rm, p.penjamin,
                      (SELECT GROUP_CONCAT(t.nama, ', ') FROM order_test ot JOIN lab_test t ON t.id=ot.test_id WHERE ot.order_id=o.id) tests
                      FROM lab_order o JOIN patient p ON p.id=o.patient_id WHERE o.tgl_order LIKE ?
                      ORDER BY o.id DESC LIMIT 5""", (like,))
    from datetime import datetime
    return render_template("dashboard.html", stat=stat, recent=recent, salam=greeting(), shift=shift_name(),
                           now=datetime.now())


@bp.route("/search")
def search():
    q = request.args.get("q", "").strip()
    if not q:
        return redirect(url_for("dashboard.index"))
    hit = query("""SELECT o.id FROM lab_order o LEFT JOIN specimen s ON s.order_id=o.id
                   WHERE o.no_order=? OR s.kode=? LIMIT 1""", (q, q), one=True)
    if hit:
        return redirect(url_for("orders.detail", oid=hit["id"]))
    like = f"%{q}%"
    pasien = query("""SELECT * FROM patient WHERE nama LIKE ? OR no_rm LIKE ? OR nik LIKE ? OR no_hp LIKE ?
                      ORDER BY nama LIMIT 15""", (like,) * 4)
    orders = query("""SELECT o.id, o.no_order, o.kode_antrian, o.status, o.tgl_order, p.nama pasien, p.no_rm
                      FROM lab_order o JOIN patient p ON p.id=o.patient_id
                      WHERE o.no_order LIKE ? OR o.kode_antrian LIKE ? OR p.nama LIKE ? OR p.no_rm LIKE ?
                      ORDER BY o.tgl_order DESC LIMIT 15""", (like,) * 4)
    tests = query("SELECT * FROM lab_test WHERE nama LIKE ? OR kode LIKE ? ORDER BY nama LIMIT 10", (like, like))
    return render_template("search.html", q=q, pasien=pasien, orders=orders, tests=tests)


@bp.route("/api/patients")
def api_patients():
    q = request.args.get("q", "").strip()
    rows = query("""SELECT id, no_rm, nik, nama, jenis_kelamin, tgl_lahir, penjamin FROM patient
                    WHERE nama LIKE ? OR no_rm LIKE ? OR nik LIKE ? ORDER BY nama LIMIT 8""", (f"%{q}%",) * 3)
    return jsonify([{**dict(r), "umur": age_of(r["tgl_lahir"])} for r in rows])
