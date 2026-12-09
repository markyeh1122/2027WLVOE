#!/usr/bin/env python3
"""用 EC 預報 5 個點 (新北、彭佳嶼、石垣島、SETW、SWTW) 的地面–925 hPa 整層平均風，分別當上游風驅動 AI-TaiwanVVM 局地環流模式，
並和同一時間 EC 的 10 m 風場並排比較。

用法 (在 repo 根目錄):
    python work/local_flow_ec.py 2026120800          # 00Z 報
    python work/local_flow_ec.py 2026120812          # 12Z 報
    python work/local_flow_ec.py --csv path/to/ECMWF_layer_wind_sfc-925hPa_XXXX.csv --outdir out/

輸入:
    figures/{KEY}/sounding/txt/ECMWF_layer_wind_sfc-925hPa_{RUN}.csv  (plot_sounding.py 產生)
    data/{KEY}/ifs_0p1_{RUN}_sfc.grib2                                 (download_ecmwf.py 產生；沒有則只畫 AI)
輸出 (預設 figures/{KEY}/localflow/):
    ec_f{lead}.png                EC 10 m 風 (內插到 AI 模式的 2 km 網格)
    ai_{site}_f{lead}.png         以該點平均風為上游風的 AI 局地環流 (紅星為上游點，在範圍內才標)
    localflow_meta.json           每個時間各點的上游風向風速 (build_site.py 讀取)
    --npy 時另存 ai_{site}_f{lead}.npy (2, 320, 320)
"""
import argparse
import csv
import glob
import json
import os
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

# 模型是整個物件 pickle 存的，類別必須出現在 __main__ 命名空間才能 torch.load
from local_circulation_from_args import *  # noqa: F401,F403
from local_circulation_from_args import wind2xy, plotStreamLine, np, torch, griddata, plt  # noqa: E402
from runid import key as run_key  # noqa: E402

MODEL = os.path.join(HERE, "leevortex.vae64x64_ldim2_b0.0100_1125_t6to54_seed3_norm9.pth")
THD = 9
XS, XE, YS, YE = 18, 338, 133, 453
STEP = 5
VMAX = 12.0   # 比較圖兩邊共用的風速色階上限 (m/s)


class LocalFlow:
    def __init__(self):
        self.lon = np.load(os.path.join(HERE, "tw_s_lon.npy"))[XS:XE]
        self.lat = np.load(os.path.join(HERE, "tw_s_lat.npy"))[YS:YE]
        self.topo = np.load(os.path.join(HERE, "topodata.npy"))[YS:YE, XS:XE]
        self.xx, self.yy = np.meshgrid(self.lon, self.lat)
        xf, yf = np.meshgrid(self.lon[::STEP], self.lat[::STEP])
        self.pts = (xf.ravel(), yf.ravel())
        self.model = torch.load(MODEL, weights_only=False, map_location="cpu")
        self.model.eval()

    def __call__(self, wd, ws):
        x, y = wind2xy(wd, ws)
        with torch.no_grad():
            f = self.model.decode(torch.Tensor([x, y])).squeeze().numpy() * THD
        out = []
        for k in range(2):  # cubic 內插到 2 km，外緣 cubic 算不到的地方用 nearest 補
            c = griddata(self.pts, f[k].ravel(), (self.xx, self.yy), method="cubic")
            n = griddata(self.pts, f[k].ravel(), (self.xx, self.yy), method="nearest")
            out.append(np.where(np.isnan(c), n, c))
        return np.array(out)


def ec_10m(path, lon, lat):
    """讀 EC 10 m 風，內插到 AI 模式的 2 km 網格；回傳 {lead_h: (2, ny, nx)}。"""
    import xarray as xr
    ds = xr.open_dataset(path, engine="cfgrib", backend_kwargs={
        "filter_by_keys": {"typeOfLevel": "heightAboveGround", "level": 10}, "indexpath": ""})
    if "step" not in ds.dims:
        ds = ds.expand_dims("step")
    ds = ds.sel(latitude=slice(lat.max() + 0.2, lat.min() - 0.2),
                longitude=slice(lon.min() - 0.2, lon.max() + 0.2)).sortby("latitude").load()
    out = {}
    for st in ds.step.values:
        h = int(st / np.timedelta64(1, "h"))
        d = ds.sel(step=st).interp(latitude=lat, longitude=lon)
        out[h] = np.array([d.u10.values, d.v10.values])
    return out


def tpe(valid):
    t = datetime.strptime(valid, "%Y%m%d%H") + timedelta(hours=8)
    return t.strftime("%m/%d %H LST")


def panel(lf, data, path, ltitle, rtitle, mark=None):
    """畫一張流線圖 (含水平色階)，mark=(lat, lon) 時在圖上標出上游點 (在範圍內才畫)。"""
    fig, ax = plt.subplots(figsize=(6, 7))
    s = plotStreamLine(ax, lf.topo, data, "", rtitle, ltitle, vmax=VMAX)
    if mark is not None:
        la, lo = mark
        if lf.lat[0] <= la <= lf.lat[-1] and lf.lon[0] <= lo <= lf.lon[-1]:
            ax.plot(np.interp(lo, lf.lon, np.arange(lf.lon.size)), np.interp(la, lf.lat, np.arange(lf.lat.size)),
                    marker="*", ms=18, mfc="#e8443a", mec="white", mew=1.5, zorder=5)
    fig.colorbar(s.lines, ax=ax, orientation="horizontal", shrink=0.8, pad=0.03, label="wind speed (m/s)")
    fig.savefig(path, dpi=90, bbox_inches="tight")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", nargs="?", help="YYYYMMDD (00Z) 或 YYYYMMDDHH")
    ap.add_argument("--csv")
    ap.add_argument("--grib")
    ap.add_argument("--outdir")
    ap.add_argument("--npy", action="store_true", help="另存 AI 風場 npy")
    a = ap.parse_args()
    if not (a.run or a.csv):
        ap.error("需要 run 或 --csv")
    run = a.run if (a.run and len(a.run) == 10) else (a.run + "00" if a.run else None)

    path = a.csv
    if not path:
        hit = sorted(glob.glob(os.path.join(ROOT, "figures", run_key(run), "sounding", "txt",
                                            f"ECMWF_layer_wind_*_{run}.csv")))
        hit += sorted(glob.glob(os.path.expanduser(f"~/2027WLVOE_archive/{run}/txt/ECMWF_layer_wind_*_{run}.csv")))
        if not hit:
            sys.exit(f"找不到 {run} 的 layer-wind CSV，請用 --csv 指定")
        path = hit[0]
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    run = rows[0]["init_utc"]
    sites, leads = [], []
    for r in rows:  # 保持 CSV 的順序
        if r["site"] not in [x["id"] for x in sites]:
            sites.append({"id": r["site"], "name": r["name"], "lat": float(r["lat"]), "lon": float(r["lon"])})
        if int(r["lead_h"]) not in leads:
            leads.append(int(r["lead_h"]))
    outdir = a.outdir or os.path.join(ROOT, "figures", run_key(run), "localflow")
    os.makedirs(outdir, exist_ok=True)
    for old in glob.glob(os.path.join(outdir, "*.png")) + glob.glob(os.path.join(outdir, "*.npy")):
        os.remove(old)
    print("CSV:", path)

    lf = LocalFlow()
    grib = a.grib or os.path.join(ROOT, "data", run_key(run), f"ifs_0p1_{run}_sfc.grib2")
    ec = {}
    if os.path.exists(grib):
        try:
            ec = ec_10m(grib, lf.lon, lf.lat)
        except Exception as e:  # 讀不到 EC 也照樣畫 AI
            print("EC 10 m 風讀取失敗，只畫 AI:", e)
    else:
        print("找不到", grib, "，只畫 AI")

    items = []
    for lead in leads:
        rr = {r["site"]: r for r in rows if int(r["lead_h"]) == lead}
        valid = next(iter(rr.values()))["valid_utc"]
        head = f"EC {run[:8]} {run[8:]}Z +{lead}h\nvalid {tpe(valid)}"
        if lead in ec:
            panel(lf, ec[lead], os.path.join(outdir, f"ec_f{lead:03d}.png"), head, "ECMWF IFS\n10 m wind")
        wind = {}
        for st in sites:
            r = rr.get(st["id"])
            if not r or r["wspd_ms"] in ("", "nan"):
                continue
            wd, ws = float(r["wdir_deg"]), float(r["wspd_ms"])
            flow = lf(wd, ws)
            if a.npy:
                np.save(os.path.join(outdir, f"ai_{st['id']}_f{lead:03d}.npy"), flow)
            panel(lf, flow, os.path.join(outdir, f"ai_{st['id']}_f{lead:03d}.png"), head,
                  f"AI local flow, upstream {st['name']}\nWD {wd:.0f}°  WS {ws:.1f} m/s", mark=(st["lat"], st["lon"]))
            wind[st["id"]] = [round(wd, 1), round(ws, 2)]
        items.append({"lead": lead, "ec": lead in ec, "wind": wind})
        print(f"+{lead:3d}h  EC {'有' if lead in ec else '無'}  " +
              "  ".join(f"{k} {v[0]:.0f}°/{v[1]:.1f}" for k, v in wind.items()))

    with open(os.path.join(outdir, "localflow_meta.json"), "w", encoding="utf-8") as fh:
        json.dump({"init": run, "version": 2, "sites": [x["id"] for x in sites],
                   "csv": os.path.basename(path), "items": items}, fh, ensure_ascii=False)
    print("輸出 ->", outdir)


if __name__ == "__main__":
    main()
