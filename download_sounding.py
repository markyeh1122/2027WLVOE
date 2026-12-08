"""下載探空用的 ECMWF IFS 0.1° 多層資料 (Google Cloud)。

時間：120 h 內每天台北早上 08 時 (00Z) 的有效時間
  00Z 報: 0/24/48/72/96/120 h；12Z 報: 12/36/60/84/108 h
  pl : t, q, u, v, gh @ 1000–50 hPa (13 層)
  sfc: sp, 2t, 2d, 10u, 10v

用法: python3 download_sounding.py [YYYYMMDD 或 YYYYMMDD12]
"""
import datetime as dt
import os
import sys

from ecmwf.opendata import Client

from runid import parse  # noqa: E402
DATE, HH, RUN, KEY = parse(sys.argv)  # 例: 20261207 (00Z) 或 2026120712 (12Z)
STEPS = [0, 24, 48, 72, 96, 120] if HH == "00" else [12, 36, 60, 84, 108]
LEVELS = [1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50]
OUTDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", KEY)
os.makedirs(OUTDIR, exist_ok=True)

client = Client(source="google", model="ifs", resol="0p1")
common = dict(date=DATE, time=int(HH), stream="oper", type="fc", step=STEPS)

sfc_file = os.path.join(OUTDIR, f"ifs_0p1_{RUN}_sounding_sfc.grib2")
pl_file = os.path.join(OUTDIR, f"ifs_0p1_{RUN}_sounding_pl.grib2")

print("Downloading surface fields ->", sfc_file)
client.retrieve(**common, levtype="sfc", param=["sp", "2t", "2d", "10u", "10v"], target=sfc_file)
print("Downloading pressure-level fields ->", pl_file)
client.retrieve(**common, levtype="pl", levelist=LEVELS, param=["t", "q", "u", "v", "gh"],
                target=pl_file)
print("Done.")
