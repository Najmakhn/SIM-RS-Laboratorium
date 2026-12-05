"""Import master katalog pemeriksaan (lab_test + test_parameter) dari file CSV.

Kolom wajib mengikuti dataset tim. Kolom OPSIONAL (boleh tidak ada / dikosongkan):
  kode_param      kode singkat parameter (HB, HCT, ...) untuk rumus & tampilan. Kosong = dibuat dari nama.
  rumus           parameter turunan dari kode parameter lain dalam tes yang sama, mis. HB/HCT*100
  tabung          jenis tabung. Kosong = ditentukan dari jenis_sampel.
  tarif_bpjs, tarif_asuransi   tarif khusus penjamin. Kosong = sama dengan `tarif`.
"""
import csv
import re
from pathlib import Path

from .services import eval_formula

ROOT = Path(__file__).resolve().parent.parent
MASTER_CSV = ROOT / "dataset_master_lab.csv"

KOLOM_WAJIB = ["test_kode", "test_nama", "kategori", "jenis_sampel", "tarif", "aktif", "urutan",
               "param_nama", "satuan", "tipe", "ref_min_l", "ref_max_l", "ref_min_p", "ref_max_p",
               "krit_min", "krit_max", "pilihan", "nilai_normal", "desimal"]
KOLOM_TES = ["test_nama", "kategori", "jenis_sampel", "tarif", "aktif"]
KOLOM_ANGKA = ["ref_min_l", "ref_max_l", "ref_min_p", "ref_max_p", "krit_min", "krit_max"]

# tabung bawaan menurut jenis sampel (dipakai bila kolom `tabung` kosong)
TABUNG_BAWAAN = {
    "Darah EDTA": "EDTA (Ungu) 3 mL", "Serum": "SST (Kuning) 5 mL", "Urin": "Pot Urin 30 mL",
    "Darah Kapiler": "Kapiler (lancet) 0.1 mL", "Darah Vena": "Tabung Polos (Merah) 3 mL",
}


def tabung_bawaan(jenis_sampel):
    return TABUNG_BAWAAN.get(jenis_sampel, f"Tabung {jenis_sampel}")


def kode_dari_nama(nama):
    """'Glukosa Sewaktu' -> 'GLUKOSA_SEWAKTU' (dipakai bila kolom kode_param kosong)."""
    kode = re.sub(r"[^A-Z0-9]+", "_", nama.upper()).strip("_") or "P"
    return kode if kode[0].isalpha() else "P_" + kode


def _angka(teks, baris, kolom):
    teks = (teks or "").strip()
    if teks == "":
        return None
    try:
        return float(teks)
    except ValueError:
        raise ValueError(f"Baris {baris}: kolom {kolom} harus angka, bukan '{teks}'.") from None


def _bulat(teks, baris, kolom):
    nilai = _angka(teks, baris, kolom)
    if nilai is None or nilai != int(nilai):
        raise ValueError(f"Baris {baris}: kolom {kolom} harus bilangan bulat, bukan '{teks}'.")
    return int(nilai)


def _bulat_opsional(teks, baris, kolom):
    return None if (teks or "").strip() == "" else _bulat(teks, baris, kolom)


def baca_master_csv(path=None):
    """Baca dan validasi CSV. Mengembalikan daftar tes, tiap tes berisi daftar parameternya."""
    path = Path(path or MASTER_CSV)
    if not path.exists():
        raise FileNotFoundError(f"File master katalog tidak ditemukan: {path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        kolom = reader.fieldnames or []
        kurang = [k for k in KOLOM_WAJIB if k not in kolom]
        if kurang:
            raise ValueError(f"Kolom wajib tidak ada di CSV: {', '.join(kurang)}")
        ada = {k: k in kolom for k in ("kode_param", "rumus", "tabung", "tarif_bpjs", "tarif_asuransi")}
        tes = {}
        for baris, r in enumerate(reader, start=2):  # baris 1 = header
            kode = r["test_kode"].strip().upper()
            nama_param = r["param_nama"].strip()
            if not kode or not nama_param:
                raise ValueError(f"Baris {baris}: test_kode dan param_nama wajib diisi.")
            tipe = r["tipe"].strip()
            if tipe not in ("angka", "pilihan"):
                raise ValueError(f"Baris {baris}: tipe harus 'angka' atau 'pilihan', bukan '{tipe}'.")
            pilihan = r["pilihan"].strip() or None
            normal = r["nilai_normal"].strip() or None
            if tipe == "pilihan" and (not pilihan or normal not in pilihan.split("|")):
                raise ValueError(f"Baris {baris}: nilai_normal '{normal}' harus salah satu dari pilihan.")
            data_tes = {k: r[k].strip() for k in KOLOM_TES}
            for k in ("tabung", "tarif_bpjs", "tarif_asuransi"):
                if ada[k]:
                    data_tes[k] = (r[k] or "").strip()
            if kode in tes:
                beda = [k for k in data_tes if tes[kode]["data"].get(k) != data_tes[k]]
                if beda:
                    raise ValueError(f"Baris {baris}: data tes {kode} tidak sama dengan baris sebelumnya ({', '.join(beda)}).")
            else:
                tes[kode] = {"data": data_tes, "baris": baris, "params": {}}
            if nama_param in tes[kode]["params"]:
                raise ValueError(f"Baris {baris}: parameter '{nama_param}' dobel di tes {kode}.")
            param = {k: _angka(r[k], baris, k) for k in KOLOM_ANGKA}
            kode_p = (r.get("kode_param") or "").strip().upper() if ada["kode_param"] else ""
            if kode_p and not re.fullmatch(r"[A-Z][A-Z0-9_]*", kode_p):
                raise ValueError(f"Baris {baris}: kode_param '{kode_p}' harus huruf besar/angka tanpa spasi.")
            param.update(nama=nama_param, satuan=r["satuan"].strip(), tipe=tipe, pilihan=pilihan,
                         nilai_normal=normal, desimal=_bulat(r["desimal"], baris, "desimal"),
                         urutan=_bulat(r["urutan"], baris, "urutan"), baris=baris,
                         kode=kode_p or kode_dari_nama(nama_param),
                         rumus=((r.get("rumus") or "").strip().upper() or None) if ada["rumus"] else None,
                         ada_kode=ada["kode_param"], ada_rumus=ada["rumus"])
            tes[kode]["params"][nama_param] = param
    hasil = []
    for kode, t in tes.items():
        d = t["data"]
        params = list(t["params"].values())
        kodes = [p["kode"] for p in params]
        dobel = sorted({k for k in kodes if kodes.count(k) > 1})
        if dobel:
            raise ValueError(f"Tes {kode}: kode_param dobel: {', '.join(dobel)}.")
        for p in params:
            if p["rumus"]:
                try:
                    eval_formula(p["rumus"], {k: 1.0 for k in kodes if k != p["kode"]})
                except Exception:  # noqa: BLE001
                    raise ValueError(f"Baris {p['baris']}: rumus '{p['rumus']}' tidak valid "
                                     f"(pakai kode parameter dalam tes {kode} dan operator + - * /).") from None
        hasil.append({"kode": kode, "nama": d["test_nama"], "kategori": d["kategori"],
                      "jenis_sampel": d["jenis_sampel"], "tarif": _bulat(d["tarif"], t["baris"], "tarif"),
                      "aktif": _bulat(d["aktif"], t["baris"], "aktif"), "params": params,
                      "tabung": d.get("tabung") or None,
                      "tarif_bpjs": _bulat_opsional(d.get("tarif_bpjs"), t["baris"], "tarif_bpjs"),
                      "tarif_asuransi": _bulat_opsional(d.get("tarif_asuransi"), t["baris"], "tarif_asuransi"),
                      "ada_bpjs": "tarif_bpjs" in d, "ada_asuransi": "tarif_asuransi" in d})
    return hasil


def import_master(conn, path=None):
    """Masukkan katalog dari CSV ke database tanpa menghapus data lain.

    Tes dicocokkan berdasarkan kode, parameter berdasarkan nama di dalam tesnya:
    yang sudah ada diperbarui, yang belum ada ditambahkan. Tarif BPJS/Asuransi, tabung, kode parameter,
    dan rumus yang diubah admin lewat aplikasi TIDAK ditimpa bila kolomnya kosong/tidak ada di CSV.
    """
    katalog = baca_master_csv(path)
    hitung = {"tes_baru": 0, "tes_diperbarui": 0, "param_baru": 0, "param_diperbarui": 0}
    for t in katalog:
        lama = conn.execute("SELECT id FROM lab_test WHERE kode=?", (t["kode"],)).fetchone()
        nilai_tes = (t["nama"], t["kategori"], t["jenis_sampel"], t["tarif"], t["aktif"])
        if lama:
            tid = lama[0]
            conn.execute("UPDATE lab_test SET nama=?,kategori=?,jenis_sampel=?,tarif=?,aktif=? WHERE id=?", (*nilai_tes, tid))
            for kol, nilai in (("tabung", t["tabung"]), ("tarif_bpjs", t["tarif_bpjs"]), ("tarif_asuransi", t["tarif_asuransi"])):
                if nilai is not None:
                    conn.execute(f"UPDATE lab_test SET {kol}=? WHERE id=?", (nilai, tid))
            hitung["tes_diperbarui"] += 1
        else:
            tid = conn.execute(
                "INSERT INTO lab_test(nama,kategori,jenis_sampel,tarif,aktif,kode,tabung,tarif_bpjs,tarif_asuransi) VALUES (?,?,?,?,?,?,?,?,?)",
                (*nilai_tes, t["kode"], t["tabung"] or tabung_bawaan(t["jenis_sampel"]), t["tarif_bpjs"], t["tarif_asuransi"])).lastrowid
            hitung["tes_baru"] += 1
        for p in t["params"]:
            nilai = (p["satuan"], p["tipe"], p["ref_min_l"], p["ref_max_l"], p["ref_min_p"], p["ref_max_p"],
                     p["krit_min"], p["krit_max"], p["pilihan"], p["nilai_normal"], p["desimal"], p["urutan"])
            ada = conn.execute("SELECT id FROM test_parameter WHERE test_id=? AND nama=?", (tid, p["nama"])).fetchone()
            if ada:
                conn.execute("""UPDATE test_parameter SET satuan=?,tipe=?,ref_min_l=?,ref_max_l=?,ref_min_p=?,
                                ref_max_p=?,krit_min=?,krit_max=?,pilihan=?,nilai_normal=?,desimal=?,urutan=?
                                WHERE id=?""", (*nilai, ada[0]))
                if p["ada_kode"]:
                    conn.execute("UPDATE test_parameter SET kode=? WHERE id=?", (p["kode"], ada[0]))
                if p["ada_rumus"]:
                    conn.execute("UPDATE test_parameter SET rumus=? WHERE id=?", (p["rumus"], ada[0]))
                hitung["param_diperbarui"] += 1
            else:
                conn.execute("""INSERT INTO test_parameter(satuan,tipe,ref_min_l,ref_max_l,ref_min_p,ref_max_p,
                                krit_min,krit_max,pilihan,nilai_normal,desimal,urutan,test_id,nama,kode,rumus)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*nilai, tid, p["nama"], p["kode"], p["rumus"]))
                hitung["param_baru"] += 1
    conn.commit()
    return hitung
