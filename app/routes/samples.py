"""Pengambilan sampel per tabung, verifikasi 2 identitas, label barcode, penolakan sampel."""
import re
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from ..db import get_db, query
from ..services import ALASAN_TOLAK, STATUS_SAMPEL, audit, log_status, now_str
from .auth import roles_required
from .orders import BASE, get_order

bp = Blueprint("samples", __name__)


def tube_volume(tabung):
    m = re.search(r"([\d.]+)\s*mL", tabung)
    return float(m.group(1)) if m else 3.0


def tubes_for(oid):
    """Kebutuhan tabung: dikelompokkan per jenis tabung, dengan sampel yang sudah diambil."""
    tubes = {}
    for t in query("""SELECT t.* FROM order_test ot JOIN lab_test t ON t.id=ot.test_id WHERE ot.order_id=? ORDER BY t.kode""", (oid,)):
        d = tubes.setdefault(t["tabung"], {"tabung": t["tabung"], "jenis": t["jenis_sampel"], "tests": [], "vol": tube_volume(t["tabung"])})
        d["tests"].append(t["nama"])
    specs = query("SELECT * FROM specimen WHERE order_id=? ORDER BY id", (oid,))
    for d in tubes.values():
        d["specs"] = [s for s in specs if s["tabung"] == d["tabung"]]
        d["ok"] = next((s for s in d["specs"] if s["status"] != "ditolak"), None)
    return list(tubes.values()), specs


@bp.route("/samples/")
@roles_required("admin", "analis")
def index():
    q = request.args.get("q", "").strip()
    rows = query(BASE + """ WHERE o.status IN ('menunggu','dipanggil') AND (p.nama LIKE ? OR o.no_order LIKE ? OR o.kode_antrian LIKE ?)
                           ORDER BY (o.prioritas='stat') DESC, (o.prioritas='cito') DESC, o.tgl_order""", (f"%{q}%",) * 3)
    return render_template("samples/index.html", rows=rows, q=q)


@bp.route("/orders/<int:oid>/sampel", methods=["GET", "POST"])
def form(oid):
    o = get_order(oid)
    tubes, specs = tubes_for(oid)
    pending = [t for t in tubes if not t["ok"]]
    can_edit = g.user["role"] in ("admin", "analis") and o["status"] in ("menunggu", "dipanggil")

    if request.method == "POST":
        if not can_edit:
            abort(403, "Pengambilan sampel hanya dapat dilakukan petugas lab untuk order yang belum diambil sampelnya.")
        f, db = request.form, get_db()
        aksi = f.get("aksi", "simpan")
        alasan = [a for a in f.getlist("alasan") if a in ALASAN_TOLAK]
        if aksi != "tolak" and not (f.get("v_nama") and f.get("v_lahir")):
            flash("Verifikasi minimal 2 identitas pasien (nama lengkap dan tanggal lahir / No. RM) wajib dicentang.", "danger")
            return redirect(url_for("samples.form", oid=oid))
        waktu = (f.get("waktu") or "").replace("T", " ")[:16] or now_str()
        rejected, saved = [], []
        n_exist = len(specs)
        for i, t in enumerate(pending):
            stt = "ditolak" if aksi == "tolak" else f.get(f"status_{i}", "dikumpulkan")
            if stt not in {k for k, _ in STATUS_SAMPEL}:
                stt = "dikumpulkan"
            if stt == "ditolak" and not alasan:
                flash("Pilih minimal satu kriteria penolakan sampel.", "danger")
                return redirect(url_for("samples.form", oid=oid))
            try:
                vol = float(str(f.get(f"vol_{i}", t["vol"])).replace(",", "."))
            except ValueError:
                vol = t["vol"]
            kode = f"SMP-{date.fromisoformat(o['tgl_order'][:10]):%Y%m%d}-{o['no_order'][-3:]}-{chr(65 + n_exist)}"
            n_exist += 1
            db.execute("""INSERT INTO specimen(order_id,kode,tabung,jenis_sampel,volume_ml,status,alasan_tolak,petugas_id,waktu)
                          VALUES (?,?,?,?,?,?,?,?,?)""",
                       (oid, kode, t["tabung"], t["jenis"], vol, stt, ", ".join(alasan) if stt == "ditolak" else None,
                        g.user["id"], waktu))
            (rejected if stt == "ditolak" else saved).append(kode)
        if rejected:
            db.execute("UPDATE lab_order SET status='dipanggil' WHERE id=? AND status='menunggu'", (oid,))
            log_status(db, oid, "dipanggil", g.user["id"], f"Sampel ditolak ({', '.join(alasan)}) — perlu pengambilan ulang")
            audit(db, g.user["id"], "sampel_ditolak", f"{o['no_order']} {', '.join(alasan)}")
            flash(f"Sampel ditolak ({', '.join(alasan)}). Lakukan pengambilan ulang.", "warning")
        remaining = len(pending) - len(saved)
        if saved and remaining == 0 and not rejected:
            db.execute("UPDATE lab_order SET status='sampel_diambil' WHERE id=?", (oid,))
            log_status(db, oid, "sampel_diambil", g.user["id"], "Sampel diambil: " + ", ".join(saved))
            flash("Sampel tersimpan. Lanjut ke analisa dan input hasil.", "success")
            db.commit()
            return redirect(url_for("results.form", oid=oid))
        db.commit()
        return redirect(url_for("samples.form", oid=oid))

    # data label yang ditampilkan di panel kanan
    kode_pilih = request.args.get("kode")
    label = next((s for s in specs if s["kode"] == kode_pilih), None) or next((s for s in reversed(specs) if s["status"] != "ditolak"), None)
    preview = None
    if not label and pending:
        preview = f"SMP-{date.fromisoformat(o['tgl_order'][:10]):%Y%m%d}-{o['no_order'][-3:]}-{chr(65 + len(specs))}"
    pt = query("SELECT * FROM patient WHERE id=?", (o["patient_id"],), one=True)
    return render_template("orders/sample.html", o=o, pt=pt, tubes=tubes, pending=pending, specs=specs, can_edit=can_edit,
                           label=label, preview=preview, alasan_opsi=ALASAN_TOLAK, status_opsi=STATUS_SAMPEL, now=now_str())


@bp.route("/orders/<int:oid>/label")
def label(oid):
    o = get_order(oid)
    kode = request.args.get("kode")
    specs = query("SELECT * FROM specimen WHERE order_id=? AND status!='ditolak' ORDER BY id", (oid,))
    if kode:
        specs = [s for s in specs if s["kode"] == kode]
    if not specs:
        abort(404, "Belum ada label sampel untuk order ini.")
    pt = query("SELECT * FROM patient WHERE id=?", (o["patient_id"],), one=True)
    return render_template("orders/label.html", o=o, pt=pt, specs=specs)
