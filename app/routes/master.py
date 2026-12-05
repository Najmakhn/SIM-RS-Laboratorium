"""Master data: pemeriksaan (parameter, rujukan, tarif), dokter pengirim, pengguna & hak akses."""
import re

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from ..db import get_db, query
from ..services import ROLE_LABEL, audit, eval_formula
from .auth import roles_required

bp = Blueprint("master", __name__, url_prefix="/master")


def counts():
    c = lambda t: query(f"SELECT COUNT(*) c FROM {t}", one=True)["c"]
    return {"tests": c("lab_test"), "patients": c("patient"), "doctors": c("doctor"), "users": query(
        "SELECT COUNT(*) c FROM user WHERE aktif=1", one=True)["c"]}


def _f(v):
    v = (v or "").strip().replace(",", ".")
    return float(v) if v else None


@bp.route("/tests")
def tests():
    q = request.args.get("q", "").strip()
    kat = request.args.get("kategori", "")
    w, a = "(t.nama LIKE ? OR t.kode LIKE ?)", [f"%{q}%"] * 2
    if kat:
        w += " AND t.kategori=?"; a.append(kat)
    rows = query(f"""SELECT t.*, (SELECT COUNT(*) FROM test_parameter WHERE test_id=t.id) n_param,
                     (SELECT COUNT(*) FROM order_test WHERE test_id=t.id) n_order
                     FROM lab_test t WHERE {w} ORDER BY t.kode""", a)
    kats = [r["kategori"] for r in query("SELECT DISTINCT kategori FROM lab_test ORDER BY 1")]
    return render_template("master/tests.html", rows=rows, q=q, kat=kat, kats=kats, cnt=counts())


@bp.route("/tests/baru", methods=["GET", "POST"])
@bp.route("/tests/<int:tid>", methods=["GET", "POST"])
@roles_required("admin")
def test_form(tid=None):
    t = query("SELECT * FROM lab_test WHERE id=?", (tid,), one=True) if tid else None
    if tid and not t:
        abort(404)
    if request.method == "POST":
        db, f = get_db(), request.form
        try:
            data = (f["kode"].strip().upper(), f["nama"].strip(), f["kategori"].strip(), f["jenis_sampel"].strip(),
                    f["tabung"].strip(), int(f["tarif"] or 0), int(f["tarif_bpjs"]) if f.get("tarif_bpjs", "").strip() else None,
                    int(f["tarif_asuransi"]) if f.get("tarif_asuransi", "").strip() else None, 1 if f.get("aktif") else 0)
            if not all(data[:5]):
                raise ValueError("Kode, nama, kategori, jenis sampel, dan tabung wajib diisi.")
            names = [x.strip() for x in f.getlist("p_nama")]
            kodes = [x.strip().upper() for x in f.getlist("p_kode")]
            live = [k for k, n in zip(kodes, names) if n]
            if any(not re.fullmatch(r"[A-Z][A-Z0-9_]*", k) for k in live):
                raise ValueError("Kode parameter harus huruf besar/angka tanpa spasi (mis. HB, WBC).")
            if len(set(live)) != len(live):
                raise ValueError("Kode parameter tidak boleh sama dalam satu pemeriksaan.")
            for k, n, rm in zip(kodes, names, f.getlist("p_rumus")):
                if n and rm.strip():
                    try:
                        eval_formula(rm.strip().upper(), {c: 1.0 for c in live})
                    except Exception:  # noqa: BLE001
                        raise ValueError(f"Rumus '{rm}' pada parameter {n} tidak valid (gunakan kode parameter dan + - * /).")
            sql_t = """kode=?,nama=?,kategori=?,jenis_sampel=?,tabung=?,tarif=?,tarif_bpjs=?,tarif_asuransi=?,aktif=?"""
            if tid:
                db.execute(f"UPDATE lab_test SET {sql_t} WHERE id=?", (*data, tid))
            else:
                tid = db.execute("""INSERT INTO lab_test(kode,nama,kategori,jenis_sampel,tabung,tarif,tarif_bpjs,tarif_asuransi,aktif)
                                    VALUES (?,?,?,?,?,?,?,?,?)""", data).lastrowid
            keep, n_ = [], 0
            L = lambda k: f.getlist(k)
            for i, pid in enumerate(L("p_id")):
                if not names[i]:
                    continue
                n_ += 1
                vals = (kodes[i], names[i], L("p_satuan")[i].strip(), L("p_tipe")[i], _f(L("p_minl")[i]), _f(L("p_maxl")[i]),
                        _f(L("p_minp")[i]), _f(L("p_maxp")[i]), _f(L("p_kmin")[i]), _f(L("p_kmax")[i]),
                        L("p_pilihan")[i].strip() or None, L("p_normal")[i].strip() or None, int(L("p_desimal")[i] or 0),
                        L("p_rumus")[i].strip().upper() or None, n_)
                if pid:
                    db.execute("""UPDATE test_parameter SET kode=?,nama=?,satuan=?,tipe=?,ref_min_l=?,ref_max_l=?,ref_min_p=?,ref_max_p=?,
                                  krit_min=?,krit_max=?,pilihan=?,nilai_normal=?,desimal=?,rumus=?,urutan=? WHERE id=? AND test_id=?""",
                               (*vals, pid, tid))
                    keep.append(int(pid))
                else:
                    keep.append(db.execute("""INSERT INTO test_parameter(kode,nama,satuan,tipe,ref_min_l,ref_max_l,ref_min_p,ref_max_p,
                                krit_min,krit_max,pilihan,nilai_normal,desimal,rumus,urutan,test_id)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*vals, tid)).lastrowid)
            for r in db.execute("SELECT id FROM test_parameter WHERE test_id=?", (tid,)).fetchall():
                if r["id"] not in keep and not db.execute("SELECT 1 FROM order_result WHERE parameter_id=?", (r["id"],)).fetchone():
                    db.execute("DELETE FROM test_parameter WHERE id=?", (r["id"],))
            audit(db, g.user["id"], "master_tes", data[0])
            db.commit()
            flash("Pemeriksaan disimpan.", "success")
            return redirect(url_for("master.tests"))
        except Exception as e:  # noqa: BLE001 — tampilkan pesan ramah
            db.rollback()
            flash("Gagal menyimpan: " + ("kode sudah dipakai." if "UNIQUE" in str(e) else str(e)), "danger")
    params = query("SELECT * FROM test_parameter WHERE test_id=? ORDER BY urutan", (tid,)) if tid else []
    return render_template("master/test_form.html", t=t, params=params, cnt=counts())


@bp.route("/tests/<int:tid>/hapus", methods=["POST"])
@roles_required("admin")
def test_hapus(tid):
    db = get_db()
    if db.execute("SELECT 1 FROM order_test WHERE test_id=?", (tid,)).fetchone():
        db.execute("UPDATE lab_test SET aktif=0 WHERE id=?", (tid,))
        flash("Pemeriksaan sudah pernah dipesan, jadi dinonaktifkan (tidak dihapus).", "info")
    else:
        db.execute("DELETE FROM lab_test WHERE id=?", (tid,))
        flash("Pemeriksaan dihapus.", "info")
    audit(db, g.user["id"], "master_tes_hapus", str(tid))
    db.commit()
    return redirect(url_for("master.tests"))


@bp.route("/doctors")
def doctors():
    q = request.args.get("q", "").strip()
    rows = query("""SELECT d.*, (SELECT COUNT(*) FROM lab_order o WHERE o.doctor_id=d.id) n_order FROM doctor d
                    WHERE nama LIKE ? OR spesialis LIKE ? OR unit_asal LIKE ? ORDER BY nama""", (f"%{q}%",) * 3)
    return render_template("master/doctors.html", rows=rows, q=q, cnt=counts(), edit=request.args.get("edit", type=int))


@bp.route("/doctors/simpan", methods=["POST"])
@roles_required("admin")
def doctor_save():
    f, db = request.form, get_db()
    nama, sp, unit = (f.get(k, "").strip() for k in ("nama", "spesialis", "unit_asal"))
    if not nama or not sp:
        flash("Nama dan spesialisasi wajib diisi.", "danger")
    elif f.get("id"):
        db.execute("UPDATE doctor SET nama=?,spesialis=?,unit_asal=?,aktif=? WHERE id=?", (nama, sp, unit, 1 if f.get("aktif") else 0, f["id"]))
        flash("Dokter diperbarui.", "success")
    else:
        db.execute("INSERT INTO doctor(nama,spesialis,unit_asal) VALUES (?,?,?)", (nama, sp, unit))
        flash("Dokter ditambahkan.", "success")
    audit(db, g.user["id"], "master_dokter", nama)
    db.commit()
    return redirect(url_for("master.doctors"))


@bp.route("/doctors/<int:did>/hapus", methods=["POST"])
@roles_required("admin")
def doctor_hapus(did):
    db = get_db()
    if db.execute("SELECT 1 FROM lab_order WHERE doctor_id=?", (did,)).fetchone():
        db.execute("UPDATE doctor SET aktif=0 WHERE id=?", (did,))
        flash("Dokter memiliki riwayat order, jadi dinonaktifkan (tidak dihapus).", "info")
    else:
        db.execute("DELETE FROM doctor WHERE id=?", (did,))
        flash("Dokter dihapus.", "info")
    db.commit()
    return redirect(url_for("master.doctors"))


@bp.route("/users")
@roles_required("admin")
def users():
    rows = query("SELECT * FROM user ORDER BY id")
    log = query("""SELECT a.*, u.username FROM audit_log a LEFT JOIN user u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 12""")
    return render_template("master/users.html", rows=rows, log=log, cnt=counts(), roles=ROLE_LABEL)


@bp.route("/users/simpan", methods=["POST"])
@roles_required("admin")
def user_save():
    f, db = request.form, get_db()
    uid = f.get("id", type=int)
    nama, role, pw = f.get("nama", "").strip(), f.get("role"), f.get("password", "")
    if not nama or role not in ROLE_LABEL:
        flash("Nama dan peran wajib diisi.", "danger")
    elif uid:
        if uid == g.user["id"] and (role != "admin" or not f.get("aktif")):
            flash("Anda tidak dapat menurunkan peran atau menonaktifkan akun sendiri.", "danger")
        else:
            db.execute("UPDATE user SET nama=?, role=?, aktif=? WHERE id=?", (nama, role, 1 if f.get("aktif") else 0, uid))
            if pw:
                if len(pw) < 6:
                    flash("Password minimal 6 karakter.", "danger")
                    return redirect(url_for("master.users"))
                db.execute("UPDATE user SET password_hash=? WHERE id=?", (generate_password_hash(pw), uid))
            audit(db, g.user["id"], "user_ubah", nama)
            flash("Pengguna diperbarui.", "success")
    else:
        un = f.get("username", "").strip().lower()
        if not re.fullmatch(r"[a-z0-9_.]{3,20}", un) or len(pw) < 6:
            flash("Username 3–20 karakter (huruf kecil/angka) dan password minimal 6 karakter.", "danger")
        elif db.execute("SELECT 1 FROM user WHERE username=?", (un,)).fetchone():
            flash("Username sudah dipakai.", "danger")
        else:
            db.execute("INSERT INTO user(username,password_hash,nama,role) VALUES (?,?,?,?)", (un, generate_password_hash(pw), nama, role))
            audit(db, g.user["id"], "user_baru", un)
            flash("Pengguna ditambahkan.", "success")
    db.commit()
    return redirect(url_for("master.users"))
