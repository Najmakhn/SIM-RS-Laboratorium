import re
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import get_db, query
from ..services import PENJAMIN, audit, next_no_rm
from .auth import roles_required

bp = Blueprint("patients", __name__, url_prefix="/patients")
PER_PAGE = 8


def _read(pid=None):
    f = request.form
    d = {k: f.get(k, "").strip() for k in ("nama", "nik", "jenis_kelamin", "tgl_lahir", "alamat", "no_hp", "penjamin")}
    err = []
    if not d["nama"]: err.append("Nama wajib diisi.")
    if not re.fullmatch(r"\d{16}", d["nik"]): err.append("NIK harus 16 digit angka.")
    else:
        dup = query("SELECT nama, no_rm FROM patient WHERE nik=? AND id IS NOT ?", (d["nik"], pid), one=True)
        if dup: err.append(f"NIK sudah terdaftar atas nama {dup['nama']} (RM {dup['no_rm']}) — terdeteksi duplikat.")
    if d["jenis_kelamin"] not in ("L", "P"): err.append("Pilih jenis kelamin.")
    if d["penjamin"] not in PENJAMIN: err.append("Pilih penjamin.")
    try:
        if date.fromisoformat(d["tgl_lahir"]) > date.today(): err.append("Tanggal lahir tidak boleh di masa depan.")
    except ValueError:
        err.append("Tanggal lahir tidak valid.")
    return d, err


@bp.route("/")
def index():
    q = request.args.get("q", "").strip()
    pj = request.args.get("penjamin", "")
    hal = max(request.args.get("hal", 1, type=int), 1)
    w, a = "(nama LIKE ? OR no_rm LIKE ? OR nik LIKE ? OR no_hp LIKE ?)", [f"%{q}%"] * 4
    if pj in PENJAMIN:
        w += " AND penjamin=?"; a.append(pj)
    total = query(f"SELECT COUNT(*) c FROM patient WHERE {w}", a, one=True)["c"]
    rows = query(f"SELECT * FROM patient WHERE {w} ORDER BY no_rm LIMIT ? OFFSET ?", (*a, PER_PAGE, (hal - 1) * PER_PAGE))
    return render_template("patients/list.html", rows=rows, q=q, pj=pj, hal=hal, total=total, per_page=PER_PAGE)


@bp.route("/baru", methods=["GET", "POST"])
@roles_required("admin", "dokter", "analis", "kasir")
def baru():
    db = get_db()
    if request.method == "POST":
        d, err = _read()
        if not err:
            rm = next_no_rm(db)
            pid = db.execute("INSERT INTO patient(no_rm,nik,nama,jenis_kelamin,tgl_lahir,alamat,no_hp,penjamin) VALUES (?,?,?,?,?,?,?,?)",
                             (rm, d["nik"], d["nama"], d["jenis_kelamin"], d["tgl_lahir"], d["alamat"], d["no_hp"], d["penjamin"])).lastrowid
            audit(db, g.user["id"], "pasien_baru", f"{rm} {d['nama']}")
            db.commit()
            flash(f"Pasien {d['nama']} terdaftar dengan No. RM {rm}.", "success")
            return redirect(url_for("patients.index"))
        [flash(e, "danger") for e in err]
        return render_template("patients/form.html", p=d, mode="baru", no_rm=next_no_rm(db))
    return render_template("patients/form.html", p={"penjamin": "Umum"}, mode="baru", no_rm=next_no_rm(db))


@bp.route("/<int:pid>")
def detail(pid):
    p = query("SELECT * FROM patient WHERE id=?", (pid,), one=True) or abort(404, "Pasien tidak ditemukan.")
    orders = query("""SELECT o.*, d.nama dokter, b.total, b.status bayar,
                      (SELECT GROUP_CONCAT(t.nama, ', ') FROM order_test ot JOIN lab_test t ON t.id=ot.test_id WHERE ot.order_id=o.id) tests
                      FROM lab_order o JOIN doctor d ON d.id=o.doctor_id LEFT JOIN billing b ON b.order_id=o.id
                      WHERE o.patient_id=? ORDER BY o.tgl_order DESC""", (pid,))
    hist = query("""SELECT tp.nama, tp.satuan, tp.desimal, r.nilai, r.flag, substr(o.tgl_order,1,10) tgl
                    FROM order_result r JOIN lab_order o ON o.id=r.order_id JOIN test_parameter tp ON tp.id=r.parameter_id
                    WHERE o.patient_id=? AND o.status='selesai' AND tp.tipe='angka' ORDER BY o.tgl_order""", (pid,))
    trend = {}
    for h in hist:
        trend.setdefault(h["nama"], []).append(h)
    return render_template("patients/detail.html", p=p, orders=orders, trend=trend)


@bp.route("/<int:pid>/edit", methods=["GET", "POST"])
@roles_required("admin", "dokter", "analis", "kasir")
def edit(pid):
    p = query("SELECT * FROM patient WHERE id=?", (pid,), one=True) or abort(404)
    if request.method == "POST":
        d, err = _read(pid)
        if not err:
            db = get_db()
            db.execute("UPDATE patient SET nik=?,nama=?,jenis_kelamin=?,tgl_lahir=?,alamat=?,no_hp=?,penjamin=? WHERE id=?",
                       (d["nik"], d["nama"], d["jenis_kelamin"], d["tgl_lahir"], d["alamat"], d["no_hp"], d["penjamin"], pid))
            audit(db, g.user["id"], "pasien_ubah", p["no_rm"])
            db.commit()
            flash("Data pasien diperbarui.", "success")
            return redirect(url_for("patients.index"))
        [flash(e, "danger") for e in err]
        return render_template("patients/form.html", p={**d, "id": pid}, mode="edit", no_rm=p["no_rm"])
    return render_template("patients/form.html", p=dict(p), mode="edit", no_rm=p["no_rm"])


@bp.route("/<int:pid>/hapus", methods=["POST"])
@roles_required("admin")
def hapus(pid):
    n = query("SELECT COUNT(*) c FROM lab_order WHERE patient_id=?", (pid,), one=True)["c"]
    if n:
        flash("Pasien memiliki riwayat order laboratorium dan tidak dapat dihapus.", "danger")
    else:
        db = get_db()
        db.execute("DELETE FROM patient WHERE id=?", (pid,))
        audit(db, g.user["id"], "pasien_hapus", str(pid))
        db.commit()
        flash("Pasien dihapus.", "info")
    return redirect(url_for("patients.index"))


@bp.route("/sinkron", methods=["POST"])
@roles_required("admin", "kasir")
def sinkron():
    flash("Mode demo: sinkronisasi pendaftaran dengan SIMRS induk disimulasikan (tidak ada sumber data eksternal). "
          "Data pasien di database lab sudah terbaru.", "info")
    return redirect(url_for("patients.index"))
