"""SIMRS - Modul Laboratorium (Flask + SQLite + Tailwind)."""
import os
import secrets
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import click
from dotenv import load_dotenv
from flask import Flask, abort, g, redirect, render_template, request, session, url_for

from . import db as database
from . import services as S

PUBLIC_ENDPOINTS = {"auth.login", "static", "public.queue_display", "public.queue_api", "public.verify"}


def _skema_lama(path):
    """True bila database dibuat dengan skema sebelum redesain (belum ada tabel specimen / kolom unit_asal)."""
    try:
        conn = sqlite3.connect(path)
        try:
            kolom = {r[1] for r in conn.execute("PRAGMA table_info(lab_order)")}
            tabel = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    return bool(kolom) and ("unit_asal" not in kolom or "specimen" not in tabel)


def _verify_key(db_path):
    """Kunci penanda tangan QR verifikasi hasil. Stabil antar-restart agar QR di kertas tetap valid."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    f = Path(db_path).with_suffix(".verify-key")
    f.parent.mkdir(parents=True, exist_ok=True)  # folder instance/ belum ada pada clone baru
    if not f.exists():
        f.write_text(secrets.token_hex(32))
    return f.read_text().strip()


def create_app(test_config=None):
    app = Flask(__name__)
    root = Path(__file__).resolve().parent.parent
    load_dotenv(root / ".env")  # baca SECRET_KEY dll. dari file .env (kalau ada)
    app.config.update(
        # Isi SECRET_KEY di file .env. Kalau kosong, dipakai kunci acak (semua user logout tiap restart).
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("SIMRS_DB", str(root / "instance" / "simrs_lab.db")),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),  # login otomatis habis setelah 8 jam tidak aktif
    )
    if test_config:
        app.config.update(test_config)
    app.config["VERIFY_KEY"] = _verify_key(app.config["DATABASE"])
    app.teardown_appcontext(database.close_db)

    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    db_path = Path(app.config["DATABASE"])
    if db_path.exists() and _skema_lama(db_path):
        # Database dari versi UI/skema sebelumnya: cadangkan lalu buat ulang (data contoh saja, aman)
        cadangan = db_path.with_name(f"{db_path.stem}.cadangan-{datetime.now():%Y%m%d-%H%M%S}{db_path.suffix}")
        shutil.copy2(db_path, cadangan)
        db_path.unlink()
        app.logger.warning("Skema database lama terdeteksi. Dicadangkan ke %s lalu dibuat ulang.", cadangan.name)
    if not db_path.exists():
        database.init_db(app.config["DATABASE"], seed=True)
    else:
        # Database lama tetap dipakai; cukup tambahkan perubahan dari migrasi yang belum dijalankan
        for nama in database.migrate(app.config["DATABASE"]):
            app.logger.warning("Migrasi dijalankan: %s", nama)

    @app.cli.command("init-db")
    def init_db_cmd():
        """Reset database dan isi data contoh."""
        database.init_db(app.config["DATABASE"], seed=True)
        print("Database direset:", app.config["DATABASE"])

    @app.cli.command("migrate")
    def migrate_cmd():
        """Jalankan migrasi database yang belum pernah dijalankan (data lama tidak dihapus)."""
        for nama in database.migrate(app.config["DATABASE"]):
            print("Dijalankan:", nama)
        terbaru = max((n for n, _ in database.daftar_migrasi()), default=0)
        print("Database sudah di versi terbaru:", terbaru)

    @app.cli.command("import-master")
    @click.argument("csv_path", required=False)
    def import_master_cmd(csv_path=None):
        """Masukkan/perbarui katalog pemeriksaan dari CSV (default: dataset_master_lab.csv)."""
        from .catalog import import_master
        conn = sqlite3.connect(app.config["DATABASE"])
        try:
            hasil = import_master(conn, csv_path)
        except (FileNotFoundError, ValueError) as e:
            raise click.ClickException(str(e))
        finally:
            conn.close()
        print(f"Pemeriksaan: {hasil['tes_baru']} baru, {hasil['tes_diperbarui']} diperbarui")
        print(f"Parameter  : {hasil['param_baru']} baru, {hasil['param_diperbarui']} diperbarui")

    # ---- sesi, peran, CSRF -------------------------------------------------
    @app.before_request
    def load_user():
        g.user = None
        if session.get("uid"):
            g.user = database.query("SELECT * FROM user WHERE id=? AND aktif=1", (session["uid"],), one=True)
        if request.endpoint and request.endpoint not in PUBLIC_ENDPOINTS and g.user is None:
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        if request.method == "POST" and request.endpoint != "static":
            tok = session.get("csrf")
            if not tok or tok != request.form.get("csrf_token"):
                abort(400, "Token CSRF tidak valid. Muat ulang halaman lalu coba lagi.")

    def csrf_token():
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        return session["csrf"]

    def can(menu):
        return bool(g.user) and g.user["role"] in S.MENU_ROLES[menu]

    @app.context_processor
    def inject():
        n_kritis = 0
        if g.get("user"):
            n_kritis = database.query(
                """SELECT COUNT(DISTINCT o.id) c FROM lab_order o JOIN order_result r ON r.order_id=o.id
                   WHERE r.flag IN ('HH','LL') AND o.status IN ('diperiksa','validasi1')""", one=True)["c"]
        now = datetime.now()

        def master_counts():
            from .routes.master import counts
            return counts()
        return {"master_counts": master_counts,
            "csrf_token": csrf_token, "can": can, "S": S, "STATUS": S.STATUS, "PRIORITAS": S.PRIORITAS,
            "ASAL": S.ASAL, "METODE_BAYAR": S.METODE_BAYAR, "PENJAMIN": S.PENJAMIN, "FLAG_UI": S.FLAG_UI,
            "ROLE_LABEL": S.ROLE_LABEL, "HOSPITAL": S.HOSPITAL, "HOSPITAL_ALAMAT": S.HOSPITAL_ALAMAT, "HOSPITAL_KOTA": S.HOSPITAL_KOTA, "FLAG_KET": S.FLAG_KET, "ref_range": S.ref_range, "n_kritis": n_kritis,
            "tgl_footer": f"{now.day} {S.BULAN[now.month - 1]} {now.year} • Shift {S.shift_name()}",
        }

    # ---- filter Jinja ----------------------------------------------------------
    f = app.jinja_env.filters
    f["rp"] = S.fmt_rp
    f["num"] = S.fmt_num
    f["lab"] = S.fmt_lab
    f["umur"] = S.age_of
    f["dmy"] = S.tgl_dmy
    f["tgl"] = lambda v, panjang=False: S.tgl_indo(v, panjang) if v else "-"
    f["jam"] = lambda v: v[11:16] if v and len(v) >= 16 else "-"
    f["inisial"] = lambda n: "".join(w[0] for w in (n or "?").replace(",", " ").split()[:2]).upper()

    from .routes import auth, billing, dashboard, master, orders, patients, public, reports, results, samples
    for m in (auth, dashboard, orders, samples, results, patients, master, billing, reports, public):
        app.register_blueprint(m.bp)

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def err(e):
        return render_template("error.html", e=e), e.code

    @app.errorhandler(500)
    def err_server(e):
        """Galat tak terduga: tampilkan halaman ramah, detailnya tetap tercatat di log server."""
        e.description = "Terjadi kesalahan di server. Silakan coba lagi atau hubungi admin."
        return render_template("error.html", e=e), 500

    return app
