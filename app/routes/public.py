"""Halaman publik: layar antrian TV, API antrian, verifikasi dokumen hasil."""
from flask import Blueprint, current_app, jsonify, render_template

from ..db import query
from ..services import sign_order
from .orders import BASE, queue_snapshot

bp = Blueprint("public", __name__)


def _mask(nama):
    p = nama.split()
    return p[0] + (f" {p[1][0]}." if len(p) > 1 else "")


@bp.route("/antrian")
def queue_display():
    return render_template("public/queue.html")


@bp.route("/api/queue")
def queue_api():
    cur, nxt, waiting = queue_snapshot()
    one = lambda o: {"kode": o["kode_antrian"], "nama": _mask(o["pasien"]), "prioritas": o["prioritas"]} if o else None
    from datetime import date
    called = query(BASE + """ WHERE o.tgl_order LIKE ? AND o.status='dipanggil' ORDER BY o.waktu_panggil DESC LIMIT 5""",
                   (date.today().isoformat() + "%",))
    return jsonify({"current": one(cur), "next": {k: one(v) for k, v in nxt.items()}, "waiting": waiting,
                    "called": [one(o) for o in called]})


@bp.route("/verify/<no_order>/<sig>")
def verify(no_order, sig):
    o = query(BASE + " WHERE o.no_order=?", (no_order,), one=True)
    ok = bool(o and o["status"] == "selesai" and
              sign_order(current_app.config["VERIFY_KEY"], o["no_order"], o["waktu_validasi2"]) == sig)
    return render_template("public/verify.html", o=o, ok=ok)
