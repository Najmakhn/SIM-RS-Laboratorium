from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import get_db, query
from ..services import METODE_BAYAR, audit, now_str, recalc_billing
from .auth import roles_required

bp = Blueprint("billing", __name__, url_prefix="/billing")
SEL = """SELECT b.*, o.no_order, o.kode_antrian, o.tgl_order, o.status ostatus, o.asal, p.nama pasien, p.no_rm, p.penjamin
         FROM billing b JOIN lab_order o ON o.id=b.order_id JOIN patient p ON p.id=o.patient_id"""


def period(key):
    t = date.today()
    return {"hari_ini": t, "7hari": t - timedelta(days=6), "bulan": t.replace(day=1)}.get(key)


@bp.route("/")
@roles_required("admin", "kasir")
def index():
    st, mt, per, q = (request.args.get(k, "") for k in ("status", "metode", "periode", "q"))
    per = per or "hari_ini"
    where, args = ["o.status!='batal'", "(p.nama LIKE ? OR o.no_order LIKE ? OR p.no_rm LIKE ?)"], [f"%{q.strip()}%"] * 3
    if period(per):
        where.append("substr(o.tgl_order,1,10) >= ?"); args.append(period(per).isoformat())
    if st:
        where.append("b.status=?"); args.append(st)
    if mt:
        where.append("EXISTS (SELECT 1 FROM payment y WHERE y.billing_id=b.id AND y.metode=?)"); args.append(mt)
    rows = query(f"{SEL} WHERE {' AND '.join(where)} ORDER BY o.tgl_order DESC, b.id DESC", args)
    sums = {"semua": [0, 0], "lunas": [0, 0], "sebagian": [0, 0], "belum": [0, 0]}
    for r in query(f"{SEL} WHERE o.status!='batal'" + (" AND substr(o.tgl_order,1,10) >= ?" if period(per) else ""),
                   [period(per).isoformat()] if period(per) else []):
        for k in ("semua", r["status"]):
            sums[k][0] += r["total"]; sums[k][1] += 1
    return render_template("billing/index.html", rows=rows, sums=sums, st=st, mt=mt, per=per, q=q)


@bp.route("/<int:bid>")
@roles_required("admin", "kasir")
def detail(bid):
    b = query(SEL + " WHERE b.id=?", (bid,), one=True) or abort(404, "Tagihan tidak ditemukan.")
    items = query("""SELECT t.kode, t.nama, ot.tarif FROM order_test ot JOIN lab_test t ON t.id=ot.test_id
                     WHERE ot.order_id=? ORDER BY t.kode""", (b["order_id"],))
    pays = query("SELECT y.*, u.nama kasir FROM payment y LEFT JOIN user u ON u.id=y.user_id WHERE billing_id=? ORDER BY y.id", (bid,))
    default_m = {"BPJS": "Klaim BPJS", "Asuransi": "Asuransi"}.get(b["penjamin"], "Tunai")
    return render_template("billing/detail.html", b=b, items=items, pays=pays, default_m=default_m)


@bp.route("/<int:bid>/bayar", methods=["POST"])
@roles_required("admin", "kasir")
def bayar(bid):
    b = query("SELECT * FROM billing WHERE id=?", (bid,), one=True) or abort(404)
    try:
        jumlah = int(request.form.get("jumlah", "0").replace(".", "").replace(",", ""))
    except ValueError:
        jumlah = 0
    metode = request.form.get("metode")
    sisa = b["total"] - b["dibayar"]
    if metode not in METODE_BAYAR or jumlah <= 0:
        flash("Isi nominal pembayaran dan pilih metode.", "danger")
    elif jumlah > sisa:
        flash(f"Nominal melebihi sisa tagihan (Rp {sisa:,}).".replace(",", "."), "danger")
    else:
        db = get_db()
        db.execute("INSERT INTO payment(billing_id,jumlah,metode,waktu,user_id,catatan) VALUES (?,?,?,?,?,?)",
                   (bid, jumlah, metode, now_str(), g.user["id"], request.form.get("catatan", "").strip() or None))
        recalc_billing(db, bid)
        audit(db, g.user["id"], "bayar", f"billing {bid} Rp{jumlah} {metode}")
        db.commit()
        flash("Pembayaran dicatat.", "success")
    return redirect(url_for("billing.detail", bid=bid))


@bp.route("/<int:bid>/diskon", methods=["POST"])
@roles_required("admin", "kasir")
def diskon(bid):
    b = query("SELECT * FROM billing WHERE id=?", (bid,), one=True) or abort(404)
    try:
        d = int(request.form.get("diskon", "0").replace(".", "") or 0)
    except ValueError:
        d = -1
    if d < 0 or d > b["subtotal"] or b["subtotal"] - d < b["dibayar"]:
        flash("Diskon tidak valid (tidak boleh melebihi subtotal atau membuat tagihan lebih kecil dari yang sudah dibayar).", "danger")
    else:
        db = get_db()
        db.execute("UPDATE billing SET diskon=? WHERE id=?", (d, bid))
        recalc_billing(db, bid)
        audit(db, g.user["id"], "diskon", f"billing {bid} Rp{d}")
        db.commit()
        flash("Diskon diperbarui.", "success")
    return redirect(url_for("billing.detail", bid=bid))


@bp.route("/<int:bid>/kuitansi")
@roles_required("admin", "kasir")
def kuitansi(bid):
    b = query(SEL + " WHERE b.id=?", (bid,), one=True) or abort(404)
    items = query("""SELECT t.kode, t.nama, ot.tarif FROM order_test ot JOIN lab_test t ON t.id=ot.test_id
                     WHERE ot.order_id=? ORDER BY t.kode""", (b["order_id"],))
    pays = query("SELECT y.*, u.nama kasir FROM payment y LEFT JOIN user u ON u.id=y.user_id WHERE billing_id=? ORDER BY y.id", (bid,))
    return render_template("billing/kuitansi.html", b=b, items=items, pays=pays)
