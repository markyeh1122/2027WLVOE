"""把 figures/{KEY}/ 的圖轉成 WebP 放到 site/runs/{YYYYMMDDHH}/，並重建 site/index.html。
(KEY: 00Z 為 YYYYMMDD，12Z 為 YYYYMMDD12，見 runid.py)

用法:
  python3 build_site.py 20261113      加入 / 更新這一報 (00Z)
  python3 build_site.py 2026120712    加入 / 更新 12Z 報
  python3 build_site.py               只重建網頁 (不轉圖)

網站結構:
  site/index.html            完整網頁 (可直接開啟或放到靜態網頁空間)
  site/artifact.html         給 Claude Artifact 發佈用
  site/runs/{YYYYMMDDHH}/manifest.json
  site/runs/{YYYYMMDDHH}/img/{mslp,850,mslp_s,850_s,sounding,localflow}/*.webp
網頁的「初始時間」選單會列出 site/runs/ 底下所有的報。

保留規則 (以網站上最新一報為基準，可用環境變數調整)：
  KEEP_FULL=14  最近 14 天保留完整內容 (KEEP_LITE=0 時更早的報直接從網站刪除，只留封存)
  KEEP_LITE=30  之後 30 天只留比較圖 (含初始場)、探空圖與文字檔 (刪掉其餘動畫圖)，再舊的整報刪除
  (GitHub Actions 上設為 KEEP_FULL=7、KEEP_LITE=0：網站只放最近一週，見 .github/workflows/daily.yml)
  --run-only    只轉圖不重建網頁 (GitHub Actions 平行產圖用)
"""
import datetime as dt
import glob
import json
import os
import re
import shutil
import sys
import zipfile

from runid import key as run_key, compare_target


HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "site")
TEMPLATE = os.path.join(HERE, "site_template.html")

PRODUCTS = {"mslp": "mslp_10m", "850": "850hPa",                  # 風羽
            "mslp_s": "mslp_10m_stream", "850_s": "850hPa_stream"}  # 流線
# 只放動畫、不做逐 run 比較，精簡版時整個刪除；畫質略低以節省網站容量
EXTRA = {"lcc": "mslp_lcc"}                                       # 海平面氣壓 + 10 m 風 + 低雲
EXTRA_Q = 80
KEEP_FULL = int(os.environ.get("KEEP_FULL", 14))
KEEP_LITE = int(os.environ.get("KEEP_LITE", 30))
# 網站起始日：比這天早的報從網站移除 (完整封存仍在 GitHub Releases 與本機 archive)
SITE_START = os.environ.get("SITE_START", "")


def to_webp(src, dst, q=88):
    from PIL import Image
    Image.open(src).convert("RGB").save(dst, quality=q, method=6)


def add_run(run):
    figdir = os.path.join(HERE, "figures", run_key(run))
    rundir = os.path.join(SITE, "runs", run)
    steps = None
    for key, sub in PRODUCTS.items():
        outdir = os.path.join(rundir, "img", key)
        os.makedirs(outdir, exist_ok=True)
        for old in glob.glob(os.path.join(outdir, "*.webp")):
            os.remove(old)
        s = []
        for f in sorted(glob.glob(os.path.join(figdir, sub, "*.png"))):
            h = int(re.search(r"_f(\d{3})\.png$", f).group(1))
            to_webp(f, os.path.join(outdir, f"f{h:03d}.webp"))
            s.append(h)
        steps = s if steps is None else sorted(set(steps) & set(s))
        print(f"{run} {key}: {len(s)} frames")

    extra = []
    for key, sub in EXTRA.items():
        outdir = os.path.join(rundir, "img", key)
        shutil.rmtree(outdir, ignore_errors=True)
        pngs = sorted(glob.glob(os.path.join(figdir, sub, "*.png")))
        if not pngs:
            continue
        os.makedirs(outdir)
        for f in pngs:
            h = int(re.search(r"_f(\d{3})\.png$", f).group(1))
            to_webp(f, os.path.join(outdir, f"f{h:03d}.webp"), q=EXTRA_Q)
        extra.append(key)
        print(f"{run} {key}: {len(pngs)} frames")

    sounding = None
    meta = os.path.join(figdir, "sounding", "sounding_meta.json")
    if os.path.exists(meta):
        outdir = os.path.join(rundir, "img", "sounding")
        os.makedirs(outdir, exist_ok=True)
        for old in glob.glob(os.path.join(outdir, "*.webp")):
            os.remove(old)
        for f in sorted(glob.glob(os.path.join(figdir, "sounding", "*.png"))):
            to_webp(f, os.path.join(outdir, os.path.basename(f)[:-4] + ".webp"), q=80)
        with open(meta, encoding="utf-8") as fh:
            sounding = json.load(fh)
        # 探空文字檔 (.edt.txt) 與整報打包 zip
        txts = sorted(glob.glob(os.path.join(figdir, "sounding", "txt", "*.edt.txt")))
        if txts:
            txtdir = os.path.join(rundir, "txt")
            os.makedirs(txtdir, exist_ok=True)
            for old in glob.glob(os.path.join(txtdir, "*")):
                os.remove(old)
            zname = f"ECMWF_IFS_sounding_{run}.zip"
            with zipfile.ZipFile(os.path.join(txtdir, zname), "w", zipfile.ZIP_DEFLATED) as zf:
                for t in txts:
                    shutil.copy2(t, txtdir)
                    zf.write(t, os.path.basename(t))
            sounding["zip"] = zname
            print(f"{run} sounding txt: {len(txts)} files + {zname}")
        # 地面–925 hPa 整層平均風 (CSV，給其他程式畫圖與比較用)
        lay = sounding.get("layer") or {}
        if lay.get("csv"):
            src = os.path.join(figdir, "sounding", "txt", lay["csv"])
            if os.path.exists(src):
                os.makedirs(os.path.join(rundir, "txt"), exist_ok=True)
                shutil.copy2(src, os.path.join(rundir, "txt"))
            else:
                sounding.pop("layer", None)
        print(f"{run} sounding: {len(sounding['sites'])} sites x {len(sounding['steps'])} times")

    # AI 局地環流 vs EC 10 m 風 (work/local_flow_ec.py 產生)
    localflow = None
    lfmeta = os.path.join(figdir, "localflow", "localflow_meta.json")
    outdir = os.path.join(rundir, "img", "localflow")
    shutil.rmtree(outdir, ignore_errors=True)
    if os.path.exists(lfmeta):
        with open(lfmeta, encoding="utf-8") as fh:
            localflow = json.load(fh)
        os.makedirs(outdir)
        for it in localflow["items"]:
            src = os.path.join(figdir, "localflow", f"localflow_{run}_f{it['lead']:03d}.png")
            if os.path.exists(src):
                to_webp(src, os.path.join(outdir, f"f{it['lead']:03d}.webp"), q=80)
        print(f"{run} localflow: {len(localflow['items'])} times ({localflow['name']})")

    # 逐 run 比較：有效時間 = 本報初始時間 的前幾報預報 (compare_runs.py 準備的圖)
    compare = []
    # 有效時間一律為 00Z (台北 08 時)：00Z 報 = 本報初始時間；12Z 報 = 12 h 後
    cmp_valid, pairs = compare_target(run)
    for old, lead in pairs:
        srcs = {key: os.path.join(HERE, "figures", run_key(old), sub, f"{sub}_{old}_f{lead:03d}.png")
                for key, sub in PRODUCTS.items()}
        if not all(os.path.exists(s) for s in srcs.values()):
            continue
        for key, src in srcs.items():
            outdir = os.path.join(rundir, "cmp", key)
            os.makedirs(outdir, exist_ok=True)
            to_webp(src, os.path.join(outdir, f"{old}_f{lead:03d}.webp"))
        compare.append({"init": old, "lead": lead})
    print(f"{run} compare: " + ", ".join(f"{c['init']}+{c['lead']}h" for c in compare))

    with open(os.path.join(rundir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"init": run, "steps": steps, "extra": extra, "sounding": sounding, "compare": compare,
                   "cmp_valid": cmp_valid, "localflow": localflow},
                  fh, ensure_ascii=False)


def prune():
    """依保留規則把舊報改成精簡版或刪除。"""
    runs = sorted(os.path.basename(d) for d in glob.glob(os.path.join(SITE, "runs", "??????????")))
    if not runs:
        return
    newest = dt.datetime.strptime(runs[-1], "%Y%m%d%H")
    for run in runs:
        rundir = os.path.join(SITE, "runs", run)
        age = (newest - dt.datetime.strptime(run, "%Y%m%d%H")).days
        if SITE_START and run[:8] < SITE_START:
            shutil.rmtree(rundir)
            print(f"{run}: 刪除 (早於網站起始日 {SITE_START})")
        elif age >= KEEP_FULL + KEEP_LITE:
            shutil.rmtree(rundir)
            print(f"{run}: 刪除 ({age} 天前)")
        elif age >= KEEP_FULL:
            mf = os.path.join(rundir, "manifest.json")
            with open(mf, encoding="utf-8") as fh:
                m = json.load(fh)
            if m.get("lite"):
                continue
            for key in PRODUCTS:  # 刪掉動畫圖，但保留初始場 f000 給逐 run 比較的「分析場」
                for f in glob.glob(os.path.join(rundir, "img", key, "*.webp")):
                    if os.path.basename(f) != "f000.webp":
                        os.remove(f)
            for key in EXTRA:
                shutil.rmtree(os.path.join(rundir, "img", key), ignore_errors=True)
            m.update(lite=True, steps=[], extra=[])
            with open(mf, "w", encoding="utf-8") as fh:
                json.dump(m, fh, ensure_ascii=False)
            print(f"{run}: 改為精簡版 ({age} 天前)")


def build_html():
    runs = []
    for m in sorted(glob.glob(os.path.join(SITE, "runs", "*", "manifest.json")), reverse=True):
        with open(m, encoding="utf-8") as fh:
            runs.append(json.load(fh))
    with open(TEMPLATE, encoding="utf-8") as fh:
        html = fh.read().replace("/*__MANIFEST__*/null",
                                 json.dumps({"runs": runs}, ensure_ascii=False))
    # Google 雲端硬碟封存資料夾的分享連結 (環境變數 DRIVE_URL，空白則不顯示)
    html = html.replace("/*__DRIVE_URL__*/", os.environ.get("DRIVE_URL", "").replace('"', ""))
    if not os.environ.get("GITHUB_ACTIONS"):
        with open(os.path.join(SITE, "artifact.html"), "w", encoding="utf-8") as fh:
            fh.write(html)
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as fh:
        fh.write('<!doctype html>\n<html lang="zh-Hant">\n<head>\n<meta charset="utf-8">\n'
                 '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
                 '<style>body{margin:0}img{max-width:100%}[hidden]{display:none!important}</style>\n'
                 '</head>\n<body>\n' + html + '\n</body>\n</html>\n')
    print("Runs on site:", ", ".join(r["init"] for r in runs))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        from runid import parse
        add_run(parse(sys.argv)[2])
        if "--run-only" in sys.argv:
            sys.exit()
    prune()
    build_html()
