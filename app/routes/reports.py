"""Laporan, inventaris reagen, dan quality control (Levey-Jennings)."""
import io
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for

from ..db import get_db, query
from ..services import STATUS, audit, now_str, qc_status
from .auth import roles_required

bp = Blueprint("reports", __name__, url_prefix="/reports")


def period_from(key):
    t = date.today()
    return {"hari_ini": t, "7hari": t - timedelta(days=6), "bulan": t.replace(day=1)}.get(key, t)


def filters():
    per = request.args.get("periode", "hari_ini")
    return per, request.args.get("status", ""), request.args.get("dokter", type=int)


def order_rows(per, st, dok):
    where, args = ["substr(o.tgl_order,1,10) >= ?", "o.status!='batal'"], [period_from(per).isoformat()]
    if st:
        where.append("o.status=?"); args.append(st)
    if dok:
        where.append("o.doctor_id=?"); args.append(dok)
    return query(f"""SELECT o.*, p.nama pasien, p.no_rm, p.penjamin, d.nama dokter, b.total, b.status bayar,
        (SELECT GROUP_CONCAT(t.nama, ', ') FROM order_test ot JOIN lab_test t ON t.id=ot.test_id WHERE ot.order_id=o.id) tests
        FROM lab_order o JOIN patient p ON p.id=o.patient_id JOIN doctor d ON d.id=o.doctor_id
        LEFT JOIN billing b ON b.order_id=o.id WHERE {' AND '.join(where)} ORDER BY o.tgl_order DESC""", args), where, args


def lj_chart(analit):
    pts = query("SELECT * FROM qc_result WHERE analit=? ORDER BY tanggal DESC, id DESC LIMIT 20", (analit,))[::-1]
    if not pts:
        return None
    z = [(p["nilai"] - p["mean"]) / p["sd"] for p in pts]
    W, H, pad = 300, 110, 8
    X = lambda i: pad + i * (W - 2 * pad) / max(len(pts) - 1, 1)
    Y = lambda zz: H / 2 - max(min(zz, 3.4), -3.4) * (H / 2 - pad) / 3.4
    label, kind = qc_status(z)
    return {"analit": analit, "label": label, "kind": kind, "W": W, "H": H, "last": pts[-1]["nilai"], "mean": pts[-1]["mean"],
            "lines": {k: round(Y(k), 1) for k in (-3, -2, -1, 0, 1, 2, 3)},
            "points": [(round(X(i), 1), round(Y(v), 1), abs(v) > 2) for i, v in enumerate(z)],
            "path": " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(z))}


@bp.route("/")
def index():
    per, st, dok = filters()
    rows, where, args = order_rows(per, st, dok)
    sel = [r for r in rows if r["status"] == "selesai"]
    tat = [(datetime.strptime(r["waktu_validasi2"], "%Y-%m-%d %H:%M") - datetime.strptime(r["tgl_order"], "%Y-%m-%d %H:%M")).total_seconds() / 60
           for r in sel if r["waktu_validasi2"]]
    ids = [r["id"] for r in rows]
    mark = ",".join("?" * len(ids)) or "NULL"
    spec = query(f"SELECT status, alasan_tolak FROM specimen WHERE order_id IN ({mark})", ids)
    rej = [s for s in spec if s["status"] == "ditolak"]
    alasan = {}
    for s in rej:
        alasan[s["alasan_tolak"]] = alasan.get(s["alasan_tolak"], 0) + 1
    top_alasan = max(alasan, key=alasan.get) if alasan else None
    crit = query(f"""SELECT o.waktu_hasil, o.kritis_lapor_at FROM lab_order o WHERE o.id IN ({mark}) AND EXISTS
                     (SELECT 1 FROM order_result r WHERE r.order_id=o.id AND r.flag IN ('HH','LL'))""", ids)
    lap = [(datetime.strptime(c["kritis_lapor_at"], "%Y-%m-%d %H:%M") - datetime.strptime(c["waktu_hasil"], "%Y-%m-%d %H:%M")).total_seconds() / 60
           for c in crit if c["kritis_lapor_at"] and c["waktu_hasil"]]
    kpi = {
        "order": len(rows), "pendapatan": sum(r["total"] or 0 for r in rows),
        "tat": round(sum(tat) / len(tat)) if tat else 0,
        "tolak": len(rej), "tolak_pct": round(len(rej) / len(spec) * 100, 1) if spec else 0, "top_alasan": top_alasan,
        "kritis": len(crit), "lapor": round(sum(lap) / len(lap)) if lap else None,
    }
    top = query(f"""SELECT t.kode, t.nama, COUNT(*) n FROM order_test ot JOIN lab_test t ON t.id=ot.test_id
                    WHERE ot.order_id IN ({mark}) GROUP BY t.id ORDER BY n DESC LIMIT 5""", ids)
    reagents = query("SELECT * FROM reagent ORDER BY (stok<=stok_min) DESC, nama")
    charts = [c for c in (lj_chart(a) for a in ("Glukosa", "Kolesterol", "Hemoglobin")) if c]
    doctors = query("SELECT id, nama FROM doctor ORDER BY nama")
    return render_template("reports.html", per=per, st=st, dok=dok, rows=rows, kpi=kpi, top=top, reagents=reagents, charts=charts,
                           doctors=doctors, now=datetime.now())


@bp.route("/export.xlsx")
def export():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    per, st, dok = filters()
    rows, _, _ = order_rows(per, st, dok)
    wb = Workbook(); ws = wb.active; ws.title = "Laporan Lab"
    head = ["No. Order", "Antrian", "Tanggal", "No. RM", "Pasien", "Penjamin", "Dokter Pengirim", "Prioritas", "Pemeriksaan",
            "Status", "Total (Rp)", "Pembayaran"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="2D4CC8")
    for r in rows:
        ws.append([r["no_order"], r["kode_antrian"], r["tgl_order"], r["no_rm"], r["pasien"], r["penjamin"], r["dokter"],
                   r["prioritas"].upper(), r["tests"], STATUS[r["status"]]["label"], r["total"], r["bayar"]])
    for col, w in zip("ABCDEFGHIJKL", (19, 9, 17, 10, 22, 10, 26, 10, 38, 15, 12, 12)):
        ws.column_dimensions[col].width = w
    buf = io.BytesIO(); wb.save(buf)
    return Response(buf.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=laporan-lab-{period_from(per)}_{date.today()}.xlsx"})


@bp.route("/reagent/<int:rid>/reorder", methods=["POST"])
@roles_required("admin", "analis")
def reorder(rid):
    db = get_db()
    r = db.execute("SELECT nama FROM reagent WHERE id=?", (rid,)).fetchone()
    if r:
        db.execute("UPDATE reagent SET reorder_at=? WHERE id=?", (now_str(), rid))
        audit(db, g.user["id"], "reagen_pesan", r["nama"])
        db.commit()
        flash(f"Permintaan pesan ulang '{r['nama']}' dicatat.", "success")
    return redirect(request.referrer or url_for("reports.index"))


@bp.route("/reagent/<int:rid>/stok", methods=["POST"])
@roles_required("admin", "analis")
def stok(rid):
    try:
        tambah = int(request.form.get("tambah", "0"))
    except ValueError:
        tambah = 0
    if tambah == 0:
        flash("Isi jumlah stok yang diterima.", "danger")
    else:
        db = get_db()
        db.execute("UPDATE reagent SET stok=MAX(stok+?,0), reorder_at=NULL WHERE id=?", (tambah, rid))
        audit(db, g.user["id"], "reagen_stok", f"{rid} {tambah:+d}")
        db.commit()
        flash("Stok diperbarui.", "success")
    return redirect(request.referrer or url_for("reports.index"))


@bp.route("/qc/simpan", methods=["POST"])
@roles_required("admin", "analis")
def qc_simpan():
    analit = request.form.get("analit")
    last = query("SELECT mean, sd FROM qc_result WHERE analit=? ORDER BY id DESC LIMIT 1", (analit,), one=True)
    try:
        nilai = float(request.form.get("nilai", "").replace(",", "."))
    except ValueError:
        nilai = None
    if not last or nilai is None:
        flash("Pilih analit dan isi nilai QC dengan angka.", "danger")
    else:
        db = get_db()
        db.execute("INSERT INTO qc_result(tanggal,analit,nilai,mean,sd,user_id) VALUES (?,?,?,?,?,?)",
                   (date.today().isoformat(), analit, nilai, last["mean"], last["sd"], g.user["id"]))
        audit(db, g.user["id"], "qc", f"{analit} {nilai}")
        db.commit()
        flash("Hasil QC dicatat.", "success")
    return redirect(url_for("reports.index") + "#qc")
