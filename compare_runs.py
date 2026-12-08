"""逐 run 比較：準備「有效時間 = 本報初始時間」的前幾報 (同一時次) 預報圖。

例：本報 2026-11-13 00Z → 需要
    11/12 00Z +24h、11/11 +48h、11/10 +72h、11/09 +96h、11/08 +120h
    本報 12Z 時，有效時間改為 12 h 後的 00Z (台北早上 08 時)：
    12/07 12Z → 12/08 00Z：12/07 12Z +12h、12/06 12Z +36h … 12/03 12Z +108h
已經有圖的就直接用，沒有的才只下載那一個時次再畫 (地面 + 850 hPa，風羽與流線)。

用法: python3 compare_runs.py 20261113  (或 2026120712)
接著執行 python3 build_site.py 20261113 放進網站。
"""
import datetime as dt
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from runid import parse, key, compare_target  # noqa: E402
DATE, HH, RUN, KEY = parse(sys.argv)
SUBS = ["mslp_10m", "850hPa", "mslp_10m_stream", "850hPa_stream"]

VALID, PAIRS = compare_target(RUN)
print(f"比較的有效時間: {VALID[:8]} {VALID[8:]}Z")
need = {}
for run, lead in PAIRS:
    have = all(os.path.exists(os.path.join(HERE, "figures", key(run), sub, f"{sub}_{run}_f{lead:03d}.png"))
               for sub in SUBS)
    print(f"{run[:8]} {run[8:]}Z +{lead}h:", "已有圖" if have else "需要下載")
    if not have:
        need.setdefault(run, []).append(lead)

for run, steps in need.items():
    env = dict(os.environ, STEPS=",".join(map(str, steps)))
    print(f"== {run[:8]} {run[8:]}Z steps {steps}")
    subprocess.run([sys.executable, os.path.join(HERE, "download_ecmwf.py"), run], env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([sys.executable, os.path.join(HERE, "plot_ecmwf.py"), run], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print("Done.")
