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
    ec_f{lead}.png / ec_s_f{lead}.png              EC 10 m 風 (內插到 AI 模式的 2 km 網格)，風羽 / 流線
    ai_{site}_f{lead}.png / ai_{site}_s_f{lead}.png 以該點平均風為上游風的 AI 局地環流，風羽 / 流線
    (樣式同網站上方天氣圖：風速底色 kt；紅星為上游點，在範圍內才標)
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


# ---- 與網站上方天氣圖相同的樣式 (plot_ecmwf.py)：風速底色 (kt) + 風羽或流線 ----
from matplotlib.colors import LinearSegmentedColormap, BoundaryNorm  # noqa: E402
import matplotlib.patheffects as pe  # noqa: E402
MS2KT = 1.0 / 0.514444
INK, MUTED, FRAME = "#1d2b3a", "#5b6b7b", "#a9b4bf"
LEVELS = [0, 2, 4, 6, 8, 10, 12, 15, 20, 25, 30, 35]
CMAP = LinearSegmentedColormap.from_list(
    "wspd", ["#f7fbf6", "#e3f1df", "#c9e6c4", "#a9d8c2", "#8ccbc8",
             "#72b7d3", "#5e9fcb", "#4f84bd", "#4b68a8", "#4d5197"], N=256)
CMAP.set_over("#4a3d7d")
NORM = BoundaryNorm(LEVELS, CMAP.N, extend="max")
BARB_SKIP = 16   # 2 km 網格每 16 點一支風羽 (約 0.3°)


def panel(lf, data, path, title, sub, style="barb", mark=None):
    """畫一張圖：風速底色 (kt) + 風羽 (style="barb") 或流線 (style="stream")；mark=(lat, lon) 標出上游點。"""
    import cartopy.crs as ccrs
    import cartopy.feature as cfeature
    from cartopy.mpl.ticker import LongitudeFormatter, LatitudeFormatter
    pc = ccrs.PlateCarree()
    lon, lat = lf.lon, lf.lat
    u, v = data[0], data[1]
    fig = plt.figure(figsize=(6.2, 7.6), facecolor="white")
    ax = fig.add_axes([0.11, 0.17, 0.84, 0.69], projection=pc)
    ax.set_extent([lon[0], lon[-1], lat[0], lat[-1]], crs=pc)
    ax.spines["geo"].set_edgecolor(FRAME)
    pm = ax.pcolormesh(lon, lat, np.hypot(u, v) * MS2KT, cmap=CMAP, norm=NORM, shading="nearest",
                       transform=pc, zorder=1)
    ax.add_feature(cfeature.COASTLINE.with_scale("10m"), edgecolor="#111111", linewidth=1.1, zorder=4.5,
                   path_effects=[pe.withStroke(linewidth=2.4, foreground="white")])
    ax.gridlines(linewidth=0.4, color="#9aa6b2", alpha=0.35, linestyle=":",
                 xlocs=range(117, 123), ylocs=range(22, 28), zorder=2)
    if style == "barb":
        k = slice(BARB_SKIP // 2, None, BARB_SKIP)
        ax.barbs(lon[k], lat[k], u[k, k] * MS2KT, v[k, k] * MS2KT, length=4.6, linewidth=0.55, color=INK,
                 sizes=dict(emptybarb=0.12, spacing=0.18, height=0.45),
                 barb_increments=dict(half=5, full=10, flag=50), transform=pc, zorder=5)
    else:
        ax.streamplot(lon, lat, u, v, density=1.6, color="#4a6680", linewidth=0.7, arrowsize=0.9,
                      arrowstyle="->", minlength=0.08, maxlength=6.0, transform=pc, zorder=5)
    if mark is not None:
        la, lo = mark
        if lat[0] <= la <= lat[-1] and lon[0] <= lo <= lon[-1]:
            ax.plot(lo, la, marker="*", ms=17, mfc="#e8443a", mec="white", mew=1.4, transform=pc, zorder=6)
    ax.set_xticks(range(117, 123), crs=pc)
    ax.set_yticks(range(22, 28), crs=pc)
    ax.xaxis.set_major_formatter(LongitudeFormatter())
    ax.yaxis.set_major_formatter(LatitudeFormatter())
    ax.tick_params(labelsize=9, colors=INK, length=3, color=FRAME)
    x0 = ax.get_position().x0
    fig.text(x0, 0.975, title, fontsize=14, fontweight="bold", color=INK, va="top")
    fig.text(x0, 0.935, sub, fontsize=10, color=MUTED, va="top", linespacing=1.4)
    pos = ax.get_position()
    cax = fig.add_axes([pos.x0, 0.095, pos.width, 0.018])
    cb = fig.colorbar(pm, cax=cax, orientation="horizontal", ticks=LEVELS, extend="max",
                      extendfrac=0.05, spacing="uniform")
    cb.outline.set_edgecolor(FRAME)
    cb.ax.tick_params(labelsize=9, colors=INK, length=0)
    cb.set_label("Wind speed (kt)", fontsize=10, color=INK)
    fig.text(pos.x0, 0.035, "Wind barbs (kt)  ·  Half 5  Full 10  Flag 50" if style == "barb"
             else "Streamlines  ·  Shading: wind speed (kt)", fontsize=9.5, color=INK, va="top")
    fig.savefig(path, dpi=80, facecolor="white")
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
        head = f"EC {run[:8]} {run[8:]}Z +{lead}h  ·  valid {tpe(valid)}"
        if lead in ec:
            for style, sfx in (("barb", ""), ("stream", "_s")):
                panel(lf, ec[lead], os.path.join(outdir, f"ec{sfx}_f{lead:03d}.png"), "ECMWF IFS 10 m wind",
                      head, style=style)
        wind = {}
        for st in sites:
            r = rr.get(st["id"])
            if not r or r["wspd_ms"] in ("", "nan"):
                continue
            wd, ws = float(r["wdir_deg"]), float(r["wspd_ms"])
            flow = lf(wd, ws)
            if a.npy:
                np.save(os.path.join(outdir, f"ai_{st['id']}_f{lead:03d}.npy"), flow)
            for style, sfx in (("barb", ""), ("stream", "_s")):
                panel(lf, flow, os.path.join(outdir, f"ai_{st['id']}{sfx}_f{lead:03d}.png"),
                      f"AI local flow  ·  upstream {st['name']}",
                      head + f"\nupstream sfc-925 hPa wind {wd:03.0f}° {ws * MS2KT:.0f} kt ({ws:.1f} m/s)",
                      style=style, mark=(st["lat"], st["lon"]))
            wind[st["id"]] = [round(wd, 1), round(ws, 2)]
        items.append({"lead": lead, "ec": lead in ec, "wind": wind})
        print(f"+{lead:3d}h  EC {'有' if lead in ec else '無'}  " +
              "  ".join(f"{k} {v[0]:.0f}°/{v[1]:.1f}" for k, v in wind.items()))

    with open(os.path.join(outdir, "localflow_meta.json"), "w", encoding="utf-8") as fh:
        json.dump({"init": run, "version": 3, "sites": [x["id"] for x in sites],
                   "csv": os.path.basename(path), "items": items}, fh, ensure_ascii=False)
    print("輸出 ->", outdir)


if __name__ == "__main__":
    main()
