"""Import master katalog pemeriksaan (lab_test + test_parameter) dari file CSV."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER_CSV = ROOT / "data" / "master_lab_test.csv"

KOLOM_WAJIB = ["test_kode", "test_nama", "kategori", "jenis_sampel", "tarif", "aktif", "urutan",
               "param_nama", "satuan", "tipe", "ref_min_l", "ref_max_l", "ref_min_p", "ref_max_p",
               "krit_min", "krit_max", "pilihan", "nilai_normal", "desimal"]
KOLOM_TES = ["test_nama", "kategori", "jenis_sampel", "tarif", "aktif"]
KOLOM_ANGKA = ["ref_min_l", "ref_max_l", "ref_min_p", "ref_max_p", "krit_min", "krit_max"]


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


def baca_master_csv(path=None):
    """Baca dan validasi CSV. Mengembalikan daftar tes, tiap tes berisi daftar parameternya."""
    path = Path(path or MASTER_CSV)
    if not path.exists():
        raise FileNotFoundError(f"File master katalog tidak ditemukan: {path}")
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        kurang = [k for k in KOLOM_WAJIB if k not in (reader.fieldnames or [])]
        if kurang:
            raise ValueError(f"Kolom wajib tidak ada di CSV: {', '.join(kurang)}")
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
            if kode in tes:
                beda = [k for k in KOLOM_TES if tes[kode]["data"][k] != data_tes[k]]
                if beda:
                    raise ValueError(f"Baris {baris}: data tes {kode} tidak sama dengan baris sebelumnya ({', '.join(beda)}).")
            else:
                tes[kode] = {"data": data_tes, "baris": baris, "params": {}}
            if nama_param in tes[kode]["params"]:
                raise ValueError(f"Baris {baris}: parameter '{nama_param}' dobel di tes {kode}.")
            param = {k: _angka(r[k], baris, k) for k in KOLOM_ANGKA}
            param.update(nama=nama_param, satuan=r["satuan"].strip(), tipe=tipe, pilihan=pilihan,
                         nilai_normal=normal, desimal=_bulat(r["desimal"], baris, "desimal"),
                         urutan=_bulat(r["urutan"], baris, "urutan"))
            tes[kode]["params"][nama_param] = param
    hasil = []
    for kode, t in tes.items():
        d = t["data"]
        hasil.append({"kode": kode, "nama": d["test_nama"], "kategori": d["kategori"],
                      "jenis_sampel": d["jenis_sampel"], "tarif": _bulat(d["tarif"], t["baris"], "tarif"),
                      "aktif": _bulat(d["aktif"], t["baris"], "aktif"), "params": list(t["params"].values())})
    return hasil


def import_master(conn, path=None):
    """Masukkan katalog dari CSV ke database tanpa menghapus data lain.

    Tes dicocokkan berdasarkan kode, parameter berdasarkan nama di dalam tesnya:
    yang sudah ada diperbarui, yang belum ada ditambahkan.
    """
    katalog = baca_master_csv(path)
    hitung = {"tes_baru": 0, "tes_diperbarui": 0, "param_baru": 0, "param_diperbarui": 0}
    for t in katalog:
        lama = conn.execute("SELECT id FROM lab_test WHERE kode=?", (t["kode"],)).fetchone()
        nilai_tes = (t["nama"], t["kategori"], t["jenis_sampel"], t["tarif"], t["aktif"])
        if lama:
            tid = lama[0]
            conn.execute("UPDATE lab_test SET nama=?,kategori=?,jenis_sampel=?,tarif=?,aktif=? WHERE id=?",
                         (*nilai_tes, tid))
            hitung["tes_diperbarui"] += 1
        else:
            tid = conn.execute("INSERT INTO lab_test(nama,kategori,jenis_sampel,tarif,aktif,kode) VALUES (?,?,?,?,?,?)",
                               (*nilai_tes, t["kode"])).lastrowid
            hitung["tes_baru"] += 1
        for p in t["params"]:
            nilai = (p["satuan"], p["tipe"], p["ref_min_l"], p["ref_max_l"], p["ref_min_p"], p["ref_max_p"],
                     p["krit_min"], p["krit_max"], p["pilihan"], p["nilai_normal"], p["desimal"], p["urutan"])
            ada = conn.execute("SELECT id FROM test_parameter WHERE test_id=? AND nama=?", (tid, p["nama"])).fetchone()
            if ada:
                conn.execute("""UPDATE test_parameter SET satuan=?,tipe=?,ref_min_l=?,ref_max_l=?,ref_min_p=?,
                                ref_max_p=?,krit_min=?,krit_max=?,pilihan=?,nilai_normal=?,desimal=?,urutan=?
                                WHERE id=?""", (*nilai, ada[0]))
                hitung["param_diperbarui"] += 1
            else:
                conn.execute("""INSERT INTO test_parameter(satuan,tipe,ref_min_l,ref_max_l,ref_min_p,ref_max_p,
                                krit_min,krit_max,pilihan,nilai_normal,desimal,urutan,test_id,nama)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*nilai, tid, p["nama"]))
                hitung["param_baru"] += 1
    conn.commit()
    return hitung
