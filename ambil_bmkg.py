"""
FFWS Surakarta - Jalur B: informasi hujan BMKG untuk dashboard.

Yang diambil (data terbuka BMKG, tanpa login):
  1. Prakiraan cuaca 3 hari untuk satu kelurahan di tiap kecamatan (selang 3 jam). Isinya KATEGORI, tanpa jumlah mm.
  2. Peringatan dini cuaca (nowcast) Jawa Tengah. Kota Surakarta dianggap terkena bila titik salah satu
     dari lima kelurahan berada di dalam poligon peringatan.

Keluaran: bmkg_surakarta.json, dibaca oleh dashboard.
Data ini TIDAK memilih skenario genangan dan TIDAK mengubah status siaga.
Bila salah satu sumber gagal dibaca, isi terakhir dipertahankan dengan waktu ambil yang lama, sehingga
dashboard dapat menandainya TERLAMBAT. Kegagalan tidak pernah ditulis sebagai "tidak ada peringatan".

[26 Des 2026] Arsip prediksi: sekali sehari, mulai pukul 07.00 WIB, prediksi H+1 sampai H+7 disimpan di
arsip_prediksi_gandekan.csv (cabang "data") supaya kelak dapat dibandingkan dengan hujan yang terjadi.
Hitungannya sama dengan dashboard index_14. Baris yang sudah tersimpan tidak pernah diubah.

Sumber: BMKG (Badan Meteorologi, Klimatologi, dan Geofisika), https://www.bmkg.go.id/data
        Open-Meteo.com (CC BY 4.0): ECMWF IFS 0,25 derajat dan DWD ICON global, pemakaian nonkomersial
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

WIB = dt.timezone(dt.timedelta(hours=7))
URL_CUACA = "https://www.bmkg.go.id/publik/cuaca/{}"
URL_RSS = "https://www.bmkg.go.id/alerts/nowcast/id"
AWAL_CAP = "https://www.bmkg.go.id/alerts/nowcast/"
# Kode wilayah tingkat IV; nama dicocokkan dengan jawaban BMKG setiap kali dijalankan.
KELURAHAN = {
    "33.72.05.1011": ("Manahan", "Banjarsari"),
    "33.72.04.1005": ("Sewu", "Jebres"),
    "33.72.03.1001": ("Joyosuran", "Pasar Kliwon"),
    "33.72.02.1003": ("Serengan", "Serengan"),
    "33.72.01.1011": ("Karangasem", "Laweyan"),
}
OUT = "bmkg_surakarta.json"

# ---- Arsip prediksi (sama dengan dashboard index_14) ----
ARSIP = "arsip_prediksi_gandekan.csv"
JAM_ARSIP, JAM_ARSIP_AKHIR = 7, 18      # mulai pukul 07; sejak pukul 18 disimpan walau satu sumber gagal
MODEL = ("ecmwf_ifs025", "icon_global")
URL_OM = ("https://api.open-meteo.com/v1/forecast?latitude=-7.574959&longitude=110.838293&hourly=precipitation"
          "&models=" + ",".join(MODEL) + "&timezone=Asia%2FJakarta&forecast_days=9")
MM_BMKG = {"Tidak ada hujan": 0, "Hujan Ringan": 6, "Hujan Sedang": 15, "Hujan Lebat": 30,
           "Hujan Sangat Lebat": 40, "Hujan Petir": 30}         # mm per 2 jam, ANGGAPAN menurut kategori
FRAKSI_2JAM = 0.82
DEBIT = ((0, 0), (20, 10.9), (40, 31.0), (60, 57.6), (80, 81.5), (100, 101.7))  # hujan 2 jam, m3/s; pintu terbuka
C, B, H, Y1 = 0.55, 3.4, 3.55, 4.0      # Bukaan Pintu Air_v3 dan ukuran DPUPR
KOLOM_ARSIP = ["Dibuat_WIB", "Tanggal_sasaran", "Hari_ke", "BMKG_kategori", "BMKG_mm_2jam_anggapan",
               "ECMWF_mm_hari", "ICON_mm_hari", "Rata2_model_mm_hari", "Hujan_2jam_dipakai_mm", "Sumber_dipakai",
               "Bukaan_Gandekan_persen"]


def ambil(url, coba=3):
    galat = None
    for i in range(coba):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ffws-surakarta (riset UNS; sumber data BMKG)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # jaringan atau HTTP
            galat = e
            if i < coba - 1:
                time.sleep(3 * (i + 1))
    raise RuntimeError(f"{url}: {galat}")


def kini():
    return dt.datetime.now(WIB).replace(microsecond=0)


def baca_prakiraan(kode, isi):
    d = json.loads(isi)
    blok = d["data"][0]
    lok = blok.get("lokasi") or d["lokasi"]
    nama, kec = KELURAHAN[kode]
    if lok["desa"].strip().lower() != nama.lower() or "surakarta" not in lok["kotkab"].lower():
        raise RuntimeError(f"Kode {kode} mengembalikan {lok['desa']}, {lok['kotkab']}; seharusnya {nama}")
    entri = []
    for hari in blok["cuaca"]:
        for e in hari:
            t = dt.datetime.strptime(e["local_datetime"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=WIB)
            entri.append({"waktu": t.isoformat(), "kode": int(e["weather"]), "ket": e["weather_desc"]})
    if not entri:
        raise RuntimeError(f"{kode}: tidak ada entri prakiraan")
    entri.sort(key=lambda x: x["waktu"])
    ad = str(blok["cuaca"][0][0].get("analysis_date") or "").rstrip("Z")
    return {"kode": kode, "kelurahan": nama, "kecamatan": kec, "lat": float(lok["lat"]), "lon": float(lok["lon"]),
            "analisis_utc": ad, "entri": entri}


def dalam_poligon(lat, lon, titik):
    di = False
    j = len(titik) - 1
    for i in range(len(titik)):
        yi, xi = titik[i]
        yj, xj = titik[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            di = not di
        j = i
    return di


def ln(el):
    return el.tag.rsplit("}", 1)[-1]


def teks(induk, nama):
    for e in induk.iter():
        if ln(e) == nama:
            return (e.text or "").strip()
    return ""


def baca_cap(isi, tempat):
    akar = ET.fromstring(isi)
    if teks(akar, "msgType").lower() == "cancel":
        return None
    poli = []
    for e in akar.iter():
        if ln(e) == "polygon" and e.text:
            p = [tuple(float(v) for v in s.split(",")) for s in e.text.split()]
            if len(p) >= 3:
                poli.append(p)
    if not poli:
        raise RuntimeError("peringatan tanpa poligon")
    kec = [k["kecamatan"] for k in tempat if any(dalam_poligon(k["lat"], k["lon"], p) for p in poli)]
    mulai, akhir = (dt.datetime.fromisoformat(teks(akar, n)) for n in ("effective", "expires"))
    return {"kejadian": teks(akar, "event"), "judul": teks(akar, "headline"), "keparahan": teks(akar, "severity"),
            "mulai": mulai.isoformat(), "berakhir": akhir.isoformat(), "kecamatan": kec}


def ambil_peringatan(tempat):
    akar = ET.fromstring(ambil(URL_RSS))
    item = [e for e in akar.iter() if ln(e) == "item"]
    if not any(ln(e) == "channel" for e in akar.iter()):
        raise RuntimeError("RSS nowcast tidak dikenali")
    aktif = []
    for it in item:
        if not re.search(r"jawa\s+tengah", teks(it, "title") + " " + teks(it, "description"), re.I):
            continue
        url = teks(it, "link")
        if not url.startswith(AWAL_CAP):
            raise RuntimeError(f"tautan CAP tidak dikenali: {url}")
        c = baca_cap(ambil(url), tempat)
        if c and c["kecamatan"] and dt.datetime.fromisoformat(c["berakhir"]) > kini():
            c["url"] = url
            aktif.append(c)
    return aktif


def kategori(e):
    k = e["kode"]
    if 95 <= k <= 99:
        return "Hujan Petir"
    dasar = {60: "Hujan Ringan", 61: "Hujan Ringan", 63: "Hujan Sedang", 65: "Hujan Lebat"}.get(k)
    if not dasar:
        return "Tidak ada hujan"
    return e["ket"] if e["ket"] in MM_BMKG else dasar


def bukaan(mm):
    """Bukaan Pintu Gandekan (0-1) untuk hujan 2 jam; pintu dianggap tidak ditutup karena Bengawan Solo."""
    mm = min(max(mm, 0), 100)
    q = next(q0 + (q1 - q0) * (mm - x0) / (x1 - x0) for (x0, q0), (x1, q1) in zip(DEBIT, DEBIT[1:]) if mm <= x1)
    v = (2 * 9.81 * Y1) ** 0.5
    if q >= min(C * B * H * v, 1.7 * B * Y1 ** 1.5):
        return 1.0
    return min(q / (C * B * v) / H, 1.0)


def hujan_model(isi):
    """{model: {tanggal WIB: mm}}, hanya hari dengan 24 jam lengkap. Nilai jam t = hujan satu jam sebelum t."""
    h = json.loads(isi)["hourly"]
    hasil = {}
    for m in MODEL:
        hari = {}
        for t, v in zip(h["time"], h[f"precipitation_{m}"]):
            if v is not None:
                hari.setdefault((dt.datetime.fromisoformat(t) - dt.timedelta(minutes=30)).date(), []).append(v)
        hasil[m] = {d: sum(x) for d, x in hari.items() if len(x) >= 24}
    if not any(hasil.values()):
        raise RuntimeError("Open-Meteo: tidak ada hari yang lengkap")
    return hasil


def baris_prediksi(lokasi, model, t):
    baris = []
    for n in range(1, 8):
        d = t.date() + dt.timedelta(days=n)
        kat = [kategori(e) for k in lokasi for e in k["entri"] if dt.datetime.fromisoformat(e["waktu"]).date() == d]
        kat = max(kat, key=MM_BMKG.get) if kat else None
        mm = [(model.get(m) or {}).get(d) for m in MODEL]
        ada = [x for x in mm if x is not None]
        rata = sum(ada) / len(ada) if ada else None
        pilih = [(MM_BMKG[kat], "BMKG")] if kat else []
        if rata is not None:
            pilih.append((rata * FRAKSI_2JAM, "model cuaca"))
        if not pilih:
            continue
        pakai, asal = max(pilih, key=lambda x: x[0])
        f = lambda x, k=2: "" if x is None else f"{x:.{k}f}"
        baris.append([t.isoformat(), d.isoformat(), n, kat or "", MM_BMKG[kat] if kat else "", f(mm[0]), f(mm[1]),
                      f(rata), f(pakai), asal, f(bukaan(pakai) * 100, 1)])
    return baris


def arsipkan(path, lokasi, bmkg_lengkap, t=None):
    t = t or kini()
    if t.hour < JAM_ARSIP:
        return "arsip prediksi: menunggu pukul 07.00 WIB"
    ada = os.path.exists(path)
    if ada:
        with open(path, newline="", encoding="utf-8") as f:
            if any(r["Dibuat_WIB"][:10] == t.date().isoformat() for r in csv.DictReader(f)):
                return "arsip prediksi: hari ini sudah tersimpan"
    try:
        model, catat = hujan_model(ambil(URL_OM)), ""
    except Exception as e:
        model, catat = {}, f" ({e})"
    if (not model or not bmkg_lengkap) and t.hour < JAM_ARSIP_AKHIR:
        return f"arsip prediksi: sumber belum lengkap, dicoba lagi{catat}"
    baris = baris_prediksi(lokasi if bmkg_lengkap else [], model, t)
    if not baris:
        return f"arsip prediksi: tidak ada data{catat}"
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if not ada:
            w.writerow(KOLOM_ARSIP)
        w.writerows(baris)
    return f"arsip prediksi: {len(baris)} hari tersimpan{catat}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lama", help="JSON sebelumnya, dipakai bila sumber gagal dibaca")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    # Cabang "data" ditulis ulang seluruhnya. Bila isi lamanya gagal diambil, berhenti tanpa menulis apa pun,
    # supaya arsip tidak hilang. Hapus dua baris ini hanya bila cabang "data" memang mau dimulai dari kosong.
    if a.lama and not os.path.exists(a.lama):
        sys.exit("Isi lama cabang data tidak terbaca; tidak ada yang ditulis supaya arsip tidak hilang")
    lama = {}
    if a.lama and os.path.exists(a.lama):
        try:
            with open(a.lama, encoding="utf-8") as f:
                lama = json.load(f)
        except ValueError:
            lama = {}
    galat = []
    pra_lama = {k["kode"]: k for k in (lama.get("prakiraan") or {}).get("lokasi", [])}
    lokasi, baru = [], 0
    for kode in KELURAHAN:
        try:
            k = baca_prakiraan(kode, ambil(URL_CUACA.format(kode)))
            k["diambil"] = kini().isoformat()
            baru += 1
        except Exception as e:
            galat.append(f"prakiraan {kode}: {e}")
            k = pra_lama.get(kode)
        if k:
            lokasi.append(k)
    out = {"sumber": "BMKG (Badan Meteorologi, Klimatologi, dan Geofisika)", "tautan": "https://www.bmkg.go.id",
           "catatan": "Kategori hujan tanpa jumlah mm. Tidak menentukan status siaga FFWS.",
           "dibuat": kini().isoformat(), "prakiraan": {"lokasi": lokasi}}
    try:
        if len(lokasi) < len(KELURAHAN):
            raise RuntimeError("titik kelurahan belum lengkap, poligon tidak dapat diperiksa untuk seluruh kota")
        out["peringatan"] = {"diperiksa": kini().isoformat(), "aktif": ambil_peringatan(lokasi)}
        ok = True
    except Exception as e:
        galat.append(f"peringatan dini: {e}")
        out["peringatan"] = lama.get("peringatan") or {"diperiksa": None, "aktif": []}
        ok = False
    out["galat"] = galat
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"prakiraan baru {baru}/{len(KELURAHAN)}; peringatan {'terbaca' if ok else 'GAGAL'}, "
          f"aktif di Surakarta: {len(out['peringatan']['aktif'])}")
    for g in galat:
        print("GALAT", g)
    try:
        print(arsipkan(os.path.join(os.path.dirname(a.out), ARSIP), lokasi, baru == len(KELURAHAN)))
    except Exception as e:               # arsip tidak boleh mengganggu data BMKG
        print("GALAT arsip prediksi:", e)
    if baru == 0 and not ok:
        sys.exit("Tidak ada sumber BMKG yang terbaca")


if __name__ == "__main__":
    main()
