"""
Uji prakiraan hujan dalam mm (Open-Meteo) terhadap penakar Gandekan, 1 Maret - 26 Juli 2024.
Dijalankan SEKALI secara manual. Hasilnya hanya untuk uji, belum dipakai dashboard.

  - ecmwf_ifs (9 km), rangkaian prakiraan jam-jam awal tiap run
  - ecmwf_ifs025, icon_global, gfs_global: prakiraan yang dibuat sekitar 1 hari sebelumnya (previous_day1)

Waktu = akhir jam (WIB); nilai = hujan satu jam sebelumnya (mm).
Sumber: Open-Meteo.com (CC BY 4.0), pemakaian nonkomersial.
"""
import csv
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

LAT, LON = -7.574959, 110.838293          # sensor Gandekan
AWAL, AKHIR = "2024-03-01", "2024-07-26"
HIST = "https://historical-forecast-api.open-meteo.com/v1/forecast"
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
DAFTAR = [(HIST, "ecmwf_ifs", "precipitation", 0)] + [
    (PREV, m, "precipitation_previous_day1", 1) for m in ("ecmwf_ifs025", "icon_global", "gfs_global")]


def main():
    baris, gagal = [], []
    for host, model, var, hari in DAFTAR:
        q = urllib.parse.urlencode(dict(latitude=LAT, longitude=LON, hourly=var, models=model,
                                        start_date=AWAL, end_date=AKHIR, timezone="Asia/Jakarta"))
        try:
            with urllib.request.urlopen(f"{host}?{q}", timeout=90) as r:
                d = json.load(r)
            h = d["hourly"]
            kol = next(k for k in h if k != "time")
            isi = [(t, v) for t, v in zip(h["time"], h[kol])]
            baris += [[t, model, hari, d["latitude"], d["longitude"], "" if v is None else v] for t, v in isi]
            print(model, len(isi), "jam;", sum(v is None for _, v in isi), "kosong; jumlah",
                  round(sum(v or 0 for _, v in isi), 1), "mm")
        except urllib.error.HTTPError as e:
            gagal.append(f"{model}: HTTP {e.code} {e.read()[:300]!r}")
        except Exception as e:
            gagal.append(f"{model}: {e}")
    for g in gagal:
        print("GALAT", g)
    if not baris:
        sys.exit("Tidak ada data yang terbaca")
    with open(sys.argv[1] if len(sys.argv) > 1 else "openmeteo_gandekan_2024.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Waktu_WIB", "Model", "Hari_sebelumnya", "Lat_sel", "Lon_sel", "Hujan_mm"])
        w.writerows(baris)


if __name__ == "__main__":
    main()
