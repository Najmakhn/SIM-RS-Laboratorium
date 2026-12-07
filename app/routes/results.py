"""Input hasil, validasi 2 tahap (Analis -> Sp.PK), delta check, nilai kritis, cetak hasil."""
import random

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from ..db import get_db, query
from ..seed import _gen_value
from ..services import (audit, eval_formula, evaluate, fmt_lab, log_status, now_str, parse_num, ref_text, sign_order)
from .auth import roles_required
from .orders import BASE, get_order

bp = Blueprint("results", __name__)


def order_params(oid):
    """Parameter pada order, dikelompokkan per tes (urut kode tes)."""
    groups = []
    for t in query("""SELECT t.* FROM order_test ot JOIN lab_test t ON t.id=ot.test_id WHERE ot.order_id=? ORDER BY t.kode""", (oid,)):
        groups.append({"test": t, "params": query("SELECT * FROM test_parameter WHERE test_id=? ORDER BY urutan", (t["id"],))})
    return groups


def pct(cur, prev):
    try:
        c, p = float(cur), float(prev)
        return None if p == 0 else (c - p) / p * 100
    except (TypeError, ValueError):
        return None


@bp.route("/results/")
@roles_required("admin", "analis", "dokter", "patologi")
def index():
    q = request.args.get("q", "").strip()
    st = request.args.get("status", "")
    where, args = "o.status IN ('sampel_diambil','diperiksa','validasi1','selesai')", []
    if st:
        where, args = "o.status=?", [st]
    args += [f"%{q}%"] * 3
    rows = query(BASE + f""" WHERE {where} AND (p.nama LIKE ? OR o.no_order LIKE ? OR o.kode_antrian LIKE ?)
                    ORDER BY CASE o.status WHEN 'validasi1' THEN 0 WHEN 'diperiksa' THEN 1 WHEN 'sampel_diambil' THEN 2 ELSE 3 END,
                    (o.prioritas='stat') DESC, o.tgl_order DESC LIMIT 40""", args)
    return render_template("results/index.html", rows=rows, q=q, st=st)


@bp.route("/orders/<int:oid>/hasil")
def form(oid):
    o = get_order(oid)
    if o["status"] in ("menunggu", "dipanggil", "batal"):
        flash("Sampel belum diambil. Selesaikan pengambilan sampel terlebih dahulu.", "warning")
        return redirect(url_for("samples.form", oid=oid))
    pt = query("SELECT * FROM patient WHERE id=?", (o["patient_id"],), one=True)
    res = {r["parameter_id"]: r for r in query("SELECT * FROM order_result WHERE order_id=?", (oid,))}
    rows, total, filled, n_crit, n_abn = [], 0, 0, 0, 0
    for g_ in order_params(oid):
        for p in g_["params"]:
            r = res.get(p["id"])
            prev = query("""SELECT r.nilai FROM order_result r JOIN lab_order o ON o.id=r.order_id
                            WHERE o.patient_id=? AND r.parameter_id=? AND o.id!=? AND o.status='selesai'
                            ORDER BY o.tgl_order DESC LIMIT 1""", (o["patient_id"], p["id"], oid), one=True)
            lo, hi = (p["ref_min_p"], p["ref_max_p"]) if pt["jenis_kelamin"] == "P" else (p["ref_min_l"], p["ref_max_l"])
            rows.append({"p": p, "test": g_["test"], "res": r, "ref": ref_text(p, pt["jenis_kelamin"]), "lo": lo, "hi": hi,
                         "prev": prev["nilai"] if prev else None,
                         "delta": pct(r["nilai"], prev["nilai"]) if r and prev else None})
            total += 1
            if r:
                filled += 1
                n_crit += r["flag"] in ("HH", "LL")
                n_abn += r["flag"] != "N"
    role, st = g.user["role"], o["status"]
    sp = query("SELECT nama FROM user WHERE role='patologi' AND aktif=1 ORDER BY id LIMIT 1", one=True)
    u = lambda uid: (query("SELECT nama FROM user WHERE id=?", (uid,), one=True) or {"nama": "-"})["nama"] if uid else None
    stages = [
        {"judul": "1. Input & Tarik Alat", "ket": f"Selesai {o['waktu_hasil'][11:16]} WIB" if o["waktu_hasil"] else "Menunggu input hasil",
         "state": "done" if o["waktu_hasil"] else "active"},
        {"judul": "2. Validasi Tahap 1 (Analis)", "ket": f"Oleh: {u(o['validator1_id'])}" if o["validator1_id"] else "Menunggu analis",
         "state": "done" if o["validator1_id"] else ("active" if st == "diperiksa" else "todo")},
        {"judul": "3. Validasi Tahap 2 (Sp.PK)", "ket": f"Oleh: {u(o['validator2_id'])}" if o["validator2_id"] else f"Menunggu {sp['nama'] if sp else 'dokter Sp.PK'}",
         "state": "done" if o["validator2_id"] else ("active" if st == "validasi1" else "todo")},
        {"judul": "4. Terkirim ke Dokter", "ket": f"Dikirim ke {o['dokter']}" if st == "selesai" else "Notifikasi Nilai Kritis",
         "state": "done" if st == "selesai" else "todo"},
    ]
    return render_template(
        "orders/result.html", o=o, pt=pt, rows=rows, stages=stages, total=total, filled=filled, n_crit=n_crit, n_abn=n_abn,
        editable=role in ("admin", "analis") and st in ("sampel_diambil", "diperiksa"),
        can_v1=role in ("admin", "analis") and st == "diperiksa",
        can_v2=role in ("admin", "patologi") and st == "validasi1",
        validator2=u(o["validator2_id"]), validator1=u(o["validator1_id"]), sp=sp,
        sig=sign_order(current_app.config["VERIFY_KEY"], o["no_order"], o["waktu_validasi2"]) if o["waktu_validasi2"] else None,
        lapor=bool(o["kritis_lapor_at"]))


@bp.route("/orders/<int:oid>/hasil/simpan", methods=["POST"])
@roles_required("admin", "analis")
def simpan(oid):
    o = get_order(oid)
    if o["status"] not in ("sampel_diambil", "diperiksa"):
        flash("Hasil tidak dapat diubah pada status order saat ini.", "warning")
        return redirect(url_for("results.form", oid=oid))
    db, jk, f = get_db(), o["jenis_kelamin"], request.form
    rows, errors, vals = [], [], {}
    for g_ in order_params(oid):
        vals = {}
        for p in g_["params"]:
            if p["rumus"]:
                continue
            raw = f.get(f"nilai_{p['id']}", "").strip()
            if raw == "":
                continue
            try:
                if p["tipe"] == "pilihan" and raw not in (p["pilihan"] or "").split("|"):
                    raise ValueError
                flag, norm = evaluate(p, raw, jk)
            except ValueError:
                errors.append(f"Nilai '{p['nama']}' tidak valid.")
                continue
            vals[p["kode"]] = float(norm) if p["tipe"] == "angka" else None
            rows.append((oid, p["id"], norm, flag, ref_text(p, jk), "alat" if f.get(f"alat_{p['id']}") else "manual"))
        for p in g_["params"]:  # parameter turunan (rumus)
            if p["rumus"]:
                try:
                    v = fmt_lab(eval_formula(p["rumus"], {k: x for k, x in vals.items() if x is not None}), p["desimal"])
                except (KeyError, ZeroDivisionError, ValueError):
                    continue
                flag, v = evaluate(p, v, jk)
                rows.append((oid, p["id"], v, flag, ref_text(p, jk), "rumus"))
    if errors:
        for e in errors: flash(e, "danger")
        return redirect(url_for("results.form", oid=oid))
    if not rows:
        flash("Belum ada nilai yang diisi.", "warning")
        return redirect(url_for("results.form", oid=oid))
    db.execute("DELETE FROM order_result WHERE order_id=?", (oid,))
    db.executemany("INSERT INTO order_result(order_id,parameter_id,nilai,flag,rujukan_teks,sumber) VALUES (?,?,?,?,?,?)", rows)
    revisi = o["status"] == "diperiksa"
    db.execute("""UPDATE lab_order SET status='diperiksa', waktu_hasil=?, petugas_hasil=?, catatan_hasil=?, versi=versi+? WHERE id=?""",
               (now_str(), g.user["id"], f.get("catatan", "").strip() or None, 1 if revisi else 0, oid))
    log_status(db, oid, "diperiksa", g.user["id"], "Hasil diperbarui" if revisi else "Hasil diinput / ditarik dari alat")
    audit(db, g.user["id"], "hasil_simpan", o["no_order"])
    db.commit()
    crit = sum(1 for r in rows if r[3] in ("HH", "LL"))
    flash(f"{len(rows)} nilai tersimpan, flag dihitung otomatis." + (f" ⚠ {crit} nilai KRITIS terdeteksi — wajib dilaporkan ke dokter." if crit else ""),
          "warning" if crit else "success")
    return redirect(url_for("results.form", oid=oid))


@bp.route("/orders/<int:oid>/hasil/alat")
@roles_required("admin", "analis")
def alat(oid):
    o = get_order(oid)
    if o["status"] not in ("sampel_diambil", "diperiksa"):
        abort(400, "Sampel belum diambil.")
    rng = random.Random()
    out = {}
    for g_ in order_params(oid):
        for p in g_["params"]:
            if not p["rumus"]:
                out[p["id"]] = _gen_value(p, o["jenis_kelamin"], rng, rng.random() < 0.15)
    return jsonify(out)


@bp.route("/orders/<int:oid>/hasil/validasi1", methods=["POST"])
@roles_required("admin", "analis")
def validasi1(oid):
    o = get_order(oid)
    db, f = get_db(), request.form
    if o["status"] != "diperiksa":
        flash("Validasi tahap 1 hanya untuk hasil yang sudah disimpan.", "warning")
        return redirect(url_for("results.form", oid=oid))
    need = sum(len(g_["params"]) for g_ in order_params(oid))
    have = db.execute("SELECT COUNT(*) c FROM order_result WHERE order_id=?", (oid,)).fetchone()["c"]
    if have < need:
        flash(f"Hasil belum lengkap ({have}/{need} parameter). Lengkapi lalu simpan sebelum validasi.", "danger")
        return redirect(url_for("results.form", oid=oid))
    crit = db.execute("SELECT COUNT(*) c FROM order_result WHERE order_id=? AND flag IN ('HH','LL')", (oid,)).fetchone()["c"]
    if crit:
        ke = f.get("lapor_ke", "").strip()
        if not ke or not f.get("kritis_ok"):
            flash("Terdapat nilai kritis: isi nama penerima laporan dan centang konfirmasi pelaporan sebelum validasi.", "danger")
            return redirect(url_for("results.form", oid=oid))
        db.execute("UPDATE lab_order SET kritis_lapor_at=?, kritis_lapor_ke=? WHERE id=?", (now_str(), ke, oid))
    db.execute("UPDATE lab_order SET status='validasi1', validator1_id=?, waktu_validasi1=?, catatan_hasil=COALESCE(?, catatan_hasil) WHERE id=?",
               (g.user["id"], now_str(), f.get("catatan", "").strip() or None, oid))
    log_status(db, oid, "validasi1", g.user["id"], "Validasi tahap 1 (analis)" + (f"; nilai kritis dilaporkan ke {ke}" if crit else ""))
    audit(db, g.user["id"], "validasi1", o["no_order"])
    db.commit()
    flash("Validasi tahap 1 selesai. Menunggu validasi akhir dokter Sp.PK.", "success")
    return redirect(url_for("results.form", oid=oid))


def _validasi_akhir(db, o, catatan=None):
    db.execute("""UPDATE lab_order SET status='selesai', validator2_id=?, waktu_validasi2=?,
                  catatan_hasil=COALESCE(?, catatan_hasil) WHERE id=?""", (g.user["id"], now_str(), catatan, o["id"]))
    log_status(db, o["id"], "selesai", g.user["id"], f"Validasi akhir Sp.PK, hasil terkirim ke {o['dokter']}")
    audit(db, g.user["id"], "validasi2", o["no_order"])


@bp.route("/orders/<int:oid>/hasil/validasi2", methods=["POST"])
@roles_required("admin", "patologi")
def validasi2(oid):
    o = get_order(oid)
    if o["status"] != "validasi1":
        flash("Hasil belum melalui validasi tahap 1.", "warning")
        return redirect(url_for("results.form", oid=oid))
    db = get_db()
    _validasi_akhir(db, o, request.form.get("catatan", "").strip() or None)
    db.commit()
    flash(f"Hasil divalidasi akhir dan dikirim ke {o['dokter']}.", "success")
    return redirect(url_for("results.form", oid=oid))


@bp.route("/orders/<int:oid>/hasil/revisi", methods=["POST"])
@roles_required("admin", "patologi")
def revisi(oid):
    o = get_order(oid)
    if o["status"] == "validasi1":
        db = get_db()
        db.execute("""UPDATE lab_order SET status='diperiksa', validator1_id=NULL, waktu_validasi1=NULL, versi=versi+1 WHERE id=?""", (oid,))
        log_status(db, oid, "diperiksa", g.user["id"], "Dikembalikan ke analis untuk revisi: " + (request.form.get("alasan") or "-"))
        db.commit()
        flash("Hasil dikembalikan ke analis untuk direvisi.", "info")
    return redirect(url_for("results.form", oid=oid))


# ---------------------------------------------------------------------------
# Pelaporan hasil resmi ber-kop RS
# ---------------------------------------------------------------------------
LAPORAN_TEKS = ["dpjp", "pemeriksa", "petugas", "analis", "konsultan", "asisten", "tgl_periksa", "tgl_hasil", "no_spesimen",
                "jenis_spesimen", "jumlah_spesimen", "diagnosa", "faktor_risiko", "makroskopik", "proses",
                "kesimpulan1", "kesimpulan2", "kesimpulan3", "email_kirim"]


def _nama(uid):
    r = query("SELECT nama FROM user WHERE id=?", (uid,), one=True) if uid else None
    return r["nama"] if r else None


def _dmy_slash(v):
    return f"{v[8:10]}/{v[5:7]}/{v[0:4]}" if v else "-"


def _kesimpulan(o, groups):
    """Kesimpulan otomatis dari flag hasil (bisa diedit). Hanya menyebut fakta dari data, bukan diagnosis."""
    krit, abn = [], []
    for gr in groups:
        for r in gr["rows"]:
            res, p = r["res"], r["p"]
            if not res or res["flag"] == "N":
                continue
            arah = {"H": "di atas", "HH": "di atas", "L": "di bawah", "LL": "di bawah"}.get(res["flag"])
            teks = f"{p['nama']} {res['nilai']} {p['satuan'] or ''}".strip()
            teks += f" ({arah} nilai rujukan)" if arah else " (abnormal)"
            (krit if res["flag"] in ("HH", "LL") else abn).append(teks)
    out = []
    if krit:
        out.append("Nilai kritis: " + "; ".join(krit) + ".")
    if abn:
        out.append("Di luar nilai rujukan: " + "; ".join(abn[:4]) + (" dan lainnya." if len(abn) > 4 else "."))
    if not krit and not abn:
        out.append("Seluruh parameter yang diperiksa dalam batas nilai rujukan.")
    if o["kritis_lapor_at"]:
        out.append(f"Nilai kritis telah dilaporkan kepada {o['kritis_lapor_ke']} pukul {o['kritis_lapor_at'][11:16]} WIB.")
    return (out + ["", "", ""])[:3]


def laporan_data(o, groups):
    """Isian laporan: baris tersimpan (jika ada) di atas nilai bawaan yang diturunkan dari order."""
    sp = query("SELECT nama FROM user WHERE role='patologi' AND aktif=1 ORDER BY id LIMIT 1", one=True)
    specs = query("SELECT * FROM specimen WHERE order_id=? ORDER BY kode", (o["id"],))
    dpjp = _nama(o["validator2_id"]) or (sp["nama"] if sp else "-")
    jenis = ", ".join(dict.fromkeys(s["jenis_sampel"] for s in specs)) or "-"
    kons = _kesimpulan(o, groups)
    d = {"dpjp": dpjp, "pemeriksa": dpjp, "petugas": _nama(o["petugas_hasil"]) or "-", "analis": _nama(o["validator1_id"]) or "-",
         "konsultan": "-", "asisten": "-", "tgl_periksa": _dmy_slash(o["waktu_hasil"] or o["tgl_order"]),
         "tgl_hasil": _dmy_slash(o["waktu_validasi2"] or now_str()),
         "no_spesimen": ", ".join(s["kode"] for s in specs[:2]) + (" dst." if len(specs) > 2 else "") if specs else "-",
         "jenis_spesimen": jenis,
         "jumlah_spesimen": (f"{len(specs)} tabung (" + ", ".join((s["tabung"] if "mL" in s["tabung"] or not s["volume_ml"] else f"{s['tabung']} {s['volume_ml']:g} mL") for s in specs) + ")") if specs else "-",
         "diagnosa": o["diagnosa"] or "-", "faktor_risiko": o["catatan_klinis"] or "-",
         "makroskopik": f"Spesimen {jenis} diterima dan lolos verifikasi identitas pasien serta kriteria penerimaan sampel." if specs else "-",
         "proses": "Pemeriksaan: " + (o["tests"] or "-") + ". Parameter turunan dihitung otomatis dengan rumus.",
         "kesimpulan1": kons[0], "kesimpulan2": kons[1], "kesimpulan3": kons[2], "email_kirim": "",
         "kirim_rm": 1, "kirim_satusehat": 1, "kirim_pasien": 0, "status": "draf", "dikirim_at": None, "dikirim_oleh": None}
    row = query("SELECT * FROM laporan WHERE order_id=?", (o["id"],), one=True)
    if row:
        d.update({k: row[k] for k in d if k in row.keys() and (row[k] is not None or k in ("dikirim_at", "dikirim_oleh"))})
    return d


def _groups(oid):
    res = {r["parameter_id"]: r for r in query("SELECT * FROM order_result WHERE order_id=?", (oid,))}
    return [{"test": g_["test"], "rows": [{"p": p, "res": res.get(p["id"])} for p in g_["params"]]} for g_ in order_params(oid)]


def _sig(o):
    return sign_order(current_app.config["VERIFY_KEY"], o["no_order"], o["waktu_validasi2"]) if o["waktu_validasi2"] else None


@bp.route("/orders/<int:oid>/laporan", methods=["GET", "POST"])
@roles_required("admin", "analis", "dokter", "patologi")
def laporan(oid):
    o = get_order(oid)
    if o["status"] not in ("validasi1", "selesai"):
        flash("Pelaporan resmi tersedia setelah validasi tahap 1 (analis).", "warning")
        return redirect(url_for("results.form", oid=oid))
    pt = query("SELECT * FROM patient WHERE id=?", (o["patient_id"],), one=True)
    groups = _groups(oid)
    L = laporan_data(o, groups)
    role = g.user["role"]
    terkirim = L["status"] == "terkirim"
    can_edit = role in ("admin", "analis", "patologi") and not terkirim
    can_kirim = role in ("admin", "patologi") and not terkirim
    if request.method == "POST":
        if not can_edit:
            abort(403)
        f, db = request.form, get_db()
        vals = {k: (f.get(k, "").strip()[:500] or "-") if k != "email_kirim" else f.get(k, "").strip()[:120] for k in LAPORAN_TEKS}
        chk = {k: 1 if f.get(k) else 0 for k in ("kirim_rm", "kirim_satusehat", "kirim_pasien")}
        kirim = f.get("aksi") == "kirim"
        if kirim and not can_kirim:
            abort(403)
        if kirim and chk["kirim_pasien"] and "@" not in vals["email_kirim"]:
            flash("Isi alamat email yang valid untuk mengirim salinan ke pasien.", "danger")
            return redirect(url_for("results.laporan", oid=oid))
        cols = LAPORAN_TEKS + list(chk)
        data = {**vals, **chk, "updated_at": now_str(), "updated_by": g.user["id"]}
        db.execute(f"""INSERT INTO laporan(order_id,{','.join(data)}) VALUES (?,{','.join('?' * len(data))})
                       ON CONFLICT(order_id) DO UPDATE SET {','.join(f'{k}=excluded.{k}' for k in data)}""", (oid, *data.values()))
        if kirim:
            if o["status"] == "validasi1":
                _validasi_akhir(db, o, None)
            saluran = [n for k, n in (("kirim_rm", "RME"), ("kirim_satusehat", "SATUSEHAT"), ("kirim_pasien", "pasien")) if chk[k]]
            db.execute("UPDATE laporan SET status='terkirim', dikirim_at=?, dikirim_oleh=? WHERE order_id=?", (now_str(), g.user["id"], oid))
            audit(db, g.user["id"], "laporan_kirim", f"{o['no_order']} -> {', '.join(saluran) or '-'}")
            flash("Laporan resmi divalidasi akhir dan dikirim (" + (", ".join(saluran) or "tanpa kanal") + ").", "success")
        else:
            audit(db, g.user["id"], "laporan_draf", o["no_order"])
            flash("Draf laporan tersimpan.", "success")
        db.commit()
        return redirect(url_for("results.laporan", oid=oid))
    return render_template("orders/laporan.html", o=o, pt=pt, groups=groups, L=L, sig=_sig(o), terkirim=terkirim,
                           can_edit=can_edit, can_kirim=can_kirim, kop=False)


@bp.route("/orders/<int:oid>/cetak")
def cetak(oid):
    o = get_order(oid)
    if o["status"] != "selesai":
        flash("Hasil hanya dapat dicetak setelah validasi akhir (Sp.PK).", "warning")
        return redirect(url_for("results.form", oid=oid))
    pt = query("SELECT * FROM patient WHERE id=?", (o["patient_id"],), one=True)
    groups = _groups(oid)
    return render_template("orders/cetak.html", o=o, pt=pt, groups=groups, L=laporan_data(o, groups), sig=_sig(o))
