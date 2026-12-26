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

Sumber: BMKG (Badan Meteorologi, Klimatologi, dan Geofisika), https://www.bmkg.go.id/data
"""
import argparse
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lama", help="JSON sebelumnya, dipakai bila sumber gagal dibaca")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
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
    if baru == 0 and not ok:
        sys.exit("Tidak ada sumber BMKG yang terbaca")


if __name__ == "__main__":
    main()
