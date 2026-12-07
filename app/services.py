"""Logika bisnis laboratorium: rujukan & flag, rumus turunan, penomoran, status, billing, QC."""
import ast
import hmac
import hashlib
import operator
from datetime import date, datetime

# ---------------------------------------------------------------------------
# Status order & tampilan (kelas chip mengikuti desain)
# ---------------------------------------------------------------------------
CHIP = "px-2.5 py-0.5 rounded-full font-label text-label-sm "
STATUS = {
    "menunggu":       {"label": "Menunggu",       "chip": CHIP + "bg-warning-container text-on-warning-container"},
    "dipanggil":      {"label": "Dipanggil",      "chip": CHIP + "bg-info-container text-on-info-container"},
    "sampel_diambil": {"label": "Sampel Diambil", "chip": CHIP + "bg-light-secondary-container text-light-on-secondary-container"},
    "diperiksa":      {"label": "Diproses",       "chip": CHIP + "bg-light-secondary-container text-light-on-secondary-container"},
    "validasi1":      {"label": "Validasi Sp.PK", "chip": CHIP + "bg-light-tertiary-container text-light-on-tertiary-container"},
    "selesai":        {"label": "Selesai",        "chip": CHIP + "bg-success-container text-on-success-container"},
    "batal":          {"label": "Batal",          "chip": CHIP + "bg-light-surface-container-high text-light-on-surface-variant"},
}
PAY_CHIP = {
    "lunas":    ("Lunas", CHIP + "bg-success-container text-on-success-container"),
    "sebagian": ("Sebagian", CHIP + "bg-info-container text-on-info-container"),
    "belum":    ("Belum dibayar", CHIP + "bg-warning-container text-on-warning-container"),
}
PRIORITAS = {
    "rutin": {"prefix": "B", "label": "Rutin", "opsi": "Rutin (Antrian B)"},
    "cito":  {"prefix": "C", "label": "Cito", "opsi": "Cito / Urgent (Antrian C)"},
    "stat":  {"prefix": "S", "label": "STAT", "opsi": "STAT — Darurat IGD (Antrian S)"},
}
ASAL = ["Rawat Jalan", "Rawat Inap", "IGD"]
UNIT_SARAN = ["Poli Penyakit Dalam", "Poli Anak", "Poli Umum", "Poli Jantung", "Poli Kandungan",
              "Ruang Melati", "Ruang Mawar", "Ruang Anggrek", "Instalasi Gawat Darurat"]
PENJAMIN = ["BPJS", "Umum", "Asuransi"]
PENJAMIN_LABEL = {"BPJS": "BPJS Kesehatan", "Umum": "Umum / Pribadi", "Asuransi": "Asuransi Swasta"}
METODE_BAYAR = ["Tunai", "QRIS", "Transfer", "Klaim BPJS", "Asuransi"]
ALASAN_TOLAK = ["Hemolisis", "Volume Kurang", "Sampel Beku", "Salah Tabung"]
STATUS_SAMPEL = [("dikumpulkan", "Dikumpulkan (Flebotomi Selesai)"), ("diterima", "Diterima di Meja Analisa"),
                 ("diproses", "Diproses di Alat"), ("ditolak", "Ditolak (Perlu Pengambilan Ulang)")]
ROLE_LABEL = {"admin": "Administrator Lab", "analis": "Analis Laboratorium", "dokter": "Dokter Pengirim",
              "kasir": "Kasir", "patologi": "Dokter Patologi Klinik (Sp.PK)"}
# Hak akses menu dock: menu -> peran yang boleh membuka
MENU_ROLES = {
    "order":  {"admin", "analis", "dokter", "kasir", "patologi"},
    "sampel": {"admin", "analis"},
    "hasil":  {"admin", "analis", "dokter", "patologi"},
    "billing": {"admin", "kasir"},
    "master": {"admin", "analis", "dokter", "kasir", "patologi"},
}
HOSPITAL = "RSUD Harapan"
HOSPITAL_ALAMAT = "Jl. Contoh Raya No. 1, Kota Contoh"
HOSPITAL_KOTA = "Kota Contoh"

ICD10 = [
    "E11.9 — Diabetes Mellitus Tipe 2 tanpa komplikasi", "E11.65 — DM Tipe 2 dengan hiperglikemia",
    "E78.5 — Dislipidemia", "I10 — Hipertensi esensial", "N18.9 — Penyakit ginjal kronik",
    "A09 — Gastroenteritis & kolitis infeksi", "A91 — Demam berdarah dengue", "A01.0 — Demam tifoid",
    "D64.9 — Anemia, tidak spesifik", "N39.0 — Infeksi saluran kemih", "K76.0 — Perlemakan hati",
    "M10.9 — Gout (asam urat)", "J18.9 — Pneumonia", "E87.5 — Hiperkalemia", "Z00.0 — Pemeriksaan kesehatan umum",
    "Z01.8 — Pemeriksaan pra-operasi", "R50.9 — Demam, tidak spesifik",
]


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def greeting(h=None):
    h = datetime.now().hour if h is None else h
    return "Pagi" if h < 11 else "Siang" if h < 15 else "Sore" if h < 18 else "Malam"


def shift_name(h=None):
    h = datetime.now().hour if h is None else h
    return "Pagi" if 7 <= h < 14 else "Siang" if 14 <= h < 21 else "Malam"


# ---------------------------------------------------------------------------
# Format angka
# ---------------------------------------------------------------------------
def fmt_num(v, dec=0):
    """Format Indonesia: 1.234.567 (titik ribuan)."""
    if v is None or v == "":
        return "-"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f"{f:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_rp(v):
    return "Rp " + fmt_num(v or 0, 0)


def fmt_lab(v, dec=1):
    """Nilai laboratorium bergaya desain: 13.0 / 10.2 (titik desimal)."""
    if v is None or v == "":
        return "-"
    try:
        return f"{float(v):.{int(dec)}f}"
    except (TypeError, ValueError):
        return str(v)


def parse_num(text):
    t = str(text).strip().replace(" ", "").replace(",", ".")
    if t == "":
        raise ValueError("kosong")
    return float(t)


def age_of(tgl_lahir, today=None):
    today = today or date.today()
    y, m, d = map(int, tgl_lahir.split("-"))
    return today.year - y - ((today.month, today.day) < (m, d))


def tgl_dmy(v):
    return datetime.strptime(v[:10], "%Y-%m-%d").strftime("%d-%m-%Y") if v else "-"


BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
BULAN_PANJANG = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus",
                 "September", "Oktober", "November", "Desember"]


def tgl_indo(d, panjang=False):
    if isinstance(d, str):
        d = datetime.strptime(d[:10], "%Y-%m-%d")
    return f"{d.day} {(BULAN_PANJANG if panjang else BULAN)[d.month - 1]} {d.year}"


# ---------------------------------------------------------------------------
# Nilai rujukan, flag, rumus turunan
# ---------------------------------------------------------------------------
def ref_range(p, jk):
    if jk == "P":
        lo, hi = p["ref_min_p"], p["ref_max_p"]
        if lo is None and hi is None:
            lo, hi = p["ref_min_l"], p["ref_max_l"]
    else:
        lo, hi = p["ref_min_l"], p["ref_max_l"]
        if lo is None and hi is None:
            lo, hi = p["ref_min_p"], p["ref_max_p"]
    return lo, hi


def ref_text(p, jk):
    if p["tipe"] == "pilihan":
        return p["nilai_normal"] or "-"
    lo, hi = ref_range(p, jk)
    d = p["desimal"]
    if lo is not None and hi is not None:
        return f"{fmt_lab(lo, d)} – {fmt_lab(hi, d)}"
    if hi is not None:
        return f"< {fmt_lab(hi, d)}"
    if lo is not None:
        return f"> {fmt_lab(lo, d)}"
    return "-"


def evaluate(p, nilai, jk):
    """Return (flag, nilai_normalisasi). N normal, H/L, HH/LL kritis, A abnormal kualitatif."""
    if p["tipe"] == "pilihan":
        return ("N" if nilai == p["nilai_normal"] else "A"), nilai
    v = parse_num(nilai)
    lo, hi = ref_range(p, jk)
    if p["krit_min"] is not None and v < p["krit_min"]:
        flag = "LL"
    elif p["krit_max"] is not None and v > p["krit_max"]:
        flag = "HH"
    elif lo is not None and v < lo:
        flag = "L"
    elif hi is not None and v > hi:
        flag = "H"
    else:
        flag = "N"
    return flag, fmt_lab(v, p["desimal"])


FLAG_KET = {"N": "N (Normal)", "H": "H (High)", "L": "L (Low)", "HH": "H (KRITIS)", "LL": "L (KRITIS)", "A": "A (Abnormal)"}

FLAG_UI = {  # kode -> (label, kelas chip)
    "N": ("Normal", CHIP + "bg-success-container text-on-success-container"),
    "H": ("H (High)", CHIP + "bg-warning-container text-on-warning-container"),
    "L": ("L (Low)", CHIP + "bg-warning-container text-on-warning-container"),
    "A": ("Abnormal", CHIP + "bg-warning-container text-on-warning-container"),
    "HH": ("KRITIS (Panic)", CHIP + "bg-critical text-on-critical"),
    "LL": ("KRITIS (Panic)", CHIP + "bg-critical text-on-critical"),
}

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def eval_formula(expr, values):
    """Evaluasi rumus aritmatika aman (hanya + - * / dan kode parameter)."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.Name):
            return values[n.id]
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        raise ValueError("rumus tidak valid")
    return ev(ast.parse(expr, mode="eval"))


# ---------------------------------------------------------------------------
# Penomoran, tarif, status, audit
# ---------------------------------------------------------------------------
def rm_to_int(no_rm):
    return int(no_rm.replace("-", ""))


def int_to_rm(n):
    return f"{n // 10000:02d}-{(n // 100) % 100:02d}-{n % 100:02d}"


def next_no_rm(db):
    rows = db.execute("SELECT no_rm FROM patient").fetchall()
    top = max((rm_to_int(r["no_rm"]) for r in rows), default=1200)
    return int_to_rm(max(top, 1200) + 1)


def next_order_numbers(db, prioritas="rutin", day=None):
    """(no_order, kode_antrian). Antrian terpisah per prioritas: B rutin, C cito, S stat."""
    day = day or date.today()
    pre = day.strftime("%Y-%m-%d")
    n = db.execute("SELECT COUNT(*) c FROM lab_order WHERE tgl_order LIKE ?", (pre + "%",)).fetchone()["c"] + 1
    while db.execute("SELECT 1 FROM lab_order WHERE no_order=?", (f"LAB-{day:%Y%m%d}-{n:03d}",)).fetchone():
        n += 1
    px = PRIORITAS[prioritas]["prefix"]
    q = db.execute("SELECT COUNT(*) c FROM lab_order WHERE tgl_order LIKE ? AND kode_antrian LIKE ?",
                   (pre + "%", px + "-%")).fetchone()["c"] + 1
    return f"LAB-{day:%Y%m%d}-{n:03d}", f"{px}-{q:02d}"


def tarif_for(test, penjamin):
    """Tarif sesuai penjamin; bila tarif khusus BPJS/Asuransi kosong, pakai tarif dasar."""
    kol = {"BPJS": "tarif_bpjs", "Asuransi": "tarif_asuransi"}.get(penjamin)
    v = test[kol] if kol else None
    return test["tarif"] if v is None else v


def log_status(db, order_id, status, user_id=None, ket=None, waktu=None):
    db.execute("INSERT INTO status_log(order_id,status,waktu,user_id,keterangan) VALUES (?,?,?,?,?)",
               (order_id, status, waktu or now_str(), user_id, ket))


def audit(db, user_id, aksi, detail=""):
    db.execute("INSERT INTO audit_log(waktu,user_id,aksi,detail) VALUES (?,?,?,?)",
               (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_id, aksi, detail))


def recalc_billing(db, billing_id):
    b = db.execute("SELECT * FROM billing WHERE id=?", (billing_id,)).fetchone()
    paid = db.execute("SELECT COALESCE(SUM(jumlah),0) s FROM payment WHERE billing_id=?", (billing_id,)).fetchone()["s"]
    total = max(b["subtotal"] - b["diskon"], 0)
    status = "lunas" if total > 0 and paid >= total else "sebagian" if paid > 0 else "belum"
    last = db.execute("SELECT metode FROM payment WHERE billing_id=? ORDER BY id DESC LIMIT 1", (billing_id,)).fetchone()
    db.execute("UPDATE billing SET total=?, dibayar=?, status=?, metode=? WHERE id=?",
               (total, paid, status, last["metode"] if last else b["metode"], billing_id))


def sign_order(secret, no_order, waktu):
    return hmac.new(secret.encode(), f"{no_order}|{waktu}".encode(), hashlib.sha256).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Kontrol kualitas (aturan Westgard sederhana)
# ---------------------------------------------------------------------------
def qc_status(values):
    """values: list nilai z-score (terlama -> terbaru). Return (label, tingkat)."""
    if not values:
        return "Belum ada data", "info"
    z = values[-1]
    if abs(z) > 3:
        return "Out-of-Control (1-3s)", "critical"
    if len(values) > 1 and abs(z) > 2 and abs(values[-2]) > 2 and (z > 0) == (values[-2] > 0):
        return "Out-of-Control (2-2s)", "critical"
    if abs(z) > 2:
        return "Peringatan (1-2s)", "warning"
    return "In-Control (1-2s)", "success"
