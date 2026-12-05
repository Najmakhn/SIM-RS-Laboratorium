"""Order & Antrian: daftar, order baru, panggil/lewati/batal."""
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import get_db, query
from ..services import (ASAL, ICD10, PRIORITAS, UNIT_SARAN, audit, log_status, next_order_numbers, now_str, tarif_for)
from .auth import roles_required

bp = Blueprint("orders", __name__, url_prefix="/orders")
PER_PAGE = 8

BASE = """
    SELECT o.*, p.nama pasien, p.no_rm, p.penjamin, p.jenis_kelamin, d.nama dokter,
           (SELECT GROUP_CONCAT(t.nama, ', ') FROM order_test ot JOIN lab_test t ON t.id=ot.test_id WHERE ot.order_id=o.id) tests
    FROM lab_order o JOIN patient p ON p.id=o.patient_id JOIN doctor d ON d.id=o.doctor_id
"""


def get_order(oid):
    o = query(BASE + " WHERE o.id=?", (oid,), one=True)
    if o is None:
        abort(404, "Order tidak ditemukan.")
    return o


def queue_snapshot():
    """Panggilan aktif + antrean berikut per prioritas (untuk kartu & layar TV)."""
    like = date.today().isoformat() + "%"
    current = query(BASE + """ WHERE o.tgl_order LIKE ? AND o.status='dipanggil'
                              ORDER BY o.waktu_panggil DESC LIMIT 1""", (like,), one=True)
    nxt = {}
    for k in ("stat", "cito", "rutin"):
        nxt[k] = query(BASE + """ WHERE o.tgl_order LIKE ? AND o.status='menunggu' AND o.prioritas=?
                                 ORDER BY o.jumlah_panggil, o.tgl_order LIMIT 1""", (like, k), one=True)
    waiting = query("SELECT COUNT(*) c FROM lab_order WHERE tgl_order LIKE ? AND status='menunggu'", (like,), one=True)["c"]
    return current, nxt, waiting


def tabs(active):
    return [("daftar", "Daftar Order & Antrian", url_for("orders.index")),
            ("baru", "+ Tambah Order Baru", url_for("orders.baru"))], active


@bp.route("/")
def index():
    q = request.args.get("q", "").strip()
    f = {k: request.args.get(k, "") for k in ("status", "prioritas", "asal")}
    hal = max(request.args.get("hal", 1, type=int), 1)
    where, args = ["1=1"], []
    if q:
        where.append("(p.nama LIKE ? OR p.no_rm LIKE ? OR o.no_order LIKE ? OR o.kode_antrian LIKE ? OR d.nama LIKE ?)")
        args += [f"%{q}%"] * 5
    for col, key in (("o.status", "status"), ("o.prioritas", "prioritas"), ("o.asal", "asal")):
        if f[key]:
            where.append(f"{col}=?"); args.append(f[key])
    w = " AND ".join(where)
    total = query(f"""SELECT COUNT(*) c FROM lab_order o JOIN patient p ON p.id=o.patient_id
                      JOIN doctor d ON d.id=o.doctor_id WHERE {w}""", args, one=True)["c"]
    rows = query(f"{BASE} WHERE {w} ORDER BY o.tgl_order DESC, o.id DESC LIMIT ? OFFSET ?", (*args, PER_PAGE, (hal - 1) * PER_PAGE))
    current, nxt, waiting = queue_snapshot()
    return render_template("orders/list.html", rows=rows, q=q, f=f, hal=hal, total=total, per_page=PER_PAGE,
                           current=current, nxt=nxt, waiting=waiting)


@bp.route("/baru", methods=["GET", "POST"])
@roles_required("admin", "dokter", "analis", "kasir")
def baru():
    db = get_db()
    tests = query("SELECT * FROM lab_test WHERE aktif=1 ORDER BY kategori, kode")
    doctors = query("SELECT * FROM doctor WHERE aktif=1 ORDER BY nama")
    pkgs = []
    for p in query("SELECT * FROM lab_package ORDER BY id"):
        ids = [r["test_id"] for r in query("SELECT test_id FROM package_test WHERE package_id=?", (p["id"],))]
        pkgs.append({**dict(p), "ids": ids})
    ctx = dict(tests=tests, doctors=doctors, pkgs=pkgs, icd=ICD10, units=UNIT_SARAN, form={}, picked=set(), selected=None)
    pre = request.args.get("patient_id", type=int)
    if pre:
        ctx["selected"] = query("SELECT * FROM patient WHERE id=?", (pre,), one=True)

    if request.method == "POST":
        f = request.form
        pid, did = f.get("patient_id", type=int), f.get("doctor_id", type=int)
        picked = {int(x) for x in f.getlist("test_id") if x.isdigit()}
        pt = query("SELECT * FROM patient WHERE id=?", (pid,), one=True) if pid else None
        err = []
        if not pt: err.append("Pilih pasien dari hasil pencarian (nama, NIK, atau No. RM).")
        if not did: err.append("Pilih dokter pengirim.")
        if not picked: err.append("Pilih minimal satu pemeriksaan atau paket.")
        pr = f.get("prioritas") if f.get("prioritas") in PRIORITAS else "rutin"
        asal = f.get("asal") if f.get("asal") in ASAL else ASAL[0]
        if err:
            for e in err: flash(e, "danger")
            ctx.update(form=f, picked=picked, selected=pt)
            return render_template("orders/new.html", **ctx)
        no_order, kode = next_order_numbers(db, pr)
        oid = db.execute(
            """INSERT INTO lab_order(no_order,kode_antrian,patient_id,doctor_id,asal,unit_asal,prioritas,persiapan,diagnosa,
               catatan_klinis,status,tgl_order) VALUES (?,?,?,?,?,?,?,?,?,?,'menunggu',?)""",
            (no_order, kode, pid, did, asal, f.get("unit_asal", "").strip() or None, pr,
             f.get("persiapan") or "Non-Puasa", f.get("diagnosa", "").strip() or None,
             f.get("catatan", "").strip() or None, now_str())).lastrowid
        subtotal = 0
        for t in query(f"SELECT * FROM lab_test WHERE id IN ({','.join('?' * len(picked))})", tuple(picked)):
            tarif = tarif_for(t, pt["penjamin"])
            subtotal += tarif
            db.execute("INSERT INTO order_test(order_id,test_id,tarif) VALUES (?,?,?)", (oid, t["id"], tarif))
        db.execute("INSERT INTO billing(order_id,subtotal,total) VALUES (?,?,?)", (oid, subtotal, subtotal))
        log_status(db, oid, "menunggu", g.user["id"], "Order masuk dari dokter")
        audit(db, g.user["id"], "order_baru", f"{no_order} {pt['nama']}")
        db.commit()
        flash(f"Order {no_order} tersimpan (antrian {kode}) dan diteruskan ke modul Billing.", "success")
        return redirect(url_for("orders.index"))
    return render_template("orders/new.html", **ctx)


@bp.route("/<int:oid>")
def detail(oid):
    o = get_order(oid)
    if o["status"] in ("menunggu", "dipanggil"):
        return redirect(url_for("samples.form", oid=oid))
    return redirect(url_for("results.form", oid=oid))


def _back(oid):
    return redirect(request.referrer or url_for("orders.index"))


@bp.route("/<int:oid>/panggil", methods=["POST"])
@roles_required("admin", "analis")
def panggil(oid):
    o = get_order(oid)
    if o["status"] not in ("menunggu", "dipanggil"):
        flash("Order ini sudah tidak dalam antrian panggilan.", "warning")
        return _back(oid)
    db = get_db()
    first = o["status"] == "menunggu"
    db.execute("UPDATE lab_order SET status='dipanggil', waktu_panggil=?, jumlah_panggil=jumlah_panggil+1 WHERE id=?",
               (now_str(), oid))
    log_status(db, oid, "dipanggil", g.user["id"], "Pasien dipanggil ke lab" if first else "Panggilan diulang")
    db.commit()
    flash(f"Memanggil antrian {o['kode_antrian']} — {o['pasien']}.", "success")
    return redirect(url_for("orders.index", speak=oid))


@bp.route("/<int:oid>/lewati", methods=["POST"])
@roles_required("admin", "analis")
def lewati(oid):
    o = get_order(oid)
    if o["status"] == "dipanggil":
        db = get_db()
        db.execute("UPDATE lab_order SET status='menunggu' WHERE id=?", (oid,))
        log_status(db, oid, "menunggu", g.user["id"], "Antrian dilewati (pasien belum hadir)")
        db.commit()
        flash(f"Antrian {o['kode_antrian']} dilewati dan dipindah ke belakang antrean.", "info")
    return _back(oid)


@bp.route("/<int:oid>/batal", methods=["POST"])
@roles_required("admin", "dokter")
def batal(oid):
    o = get_order(oid)
    if o["status"] in ("menunggu", "dipanggil"):
        db = get_db()
        db.execute("UPDATE lab_order SET status='batal' WHERE id=?", (oid,))
        log_status(db, oid, "batal", g.user["id"], "Order dibatalkan")
        audit(db, g.user["id"], "order_batal", o["no_order"])
        db.commit()
        flash("Order dibatalkan.", "info")
    return _back(oid)
