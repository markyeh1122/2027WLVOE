"""把 GitHub Releases 上的完整封存下載到本機 archive/ (每天由 launchd 自動執行)。

每次執行都會比對 Releases 清單與本機資料夾，把還沒下載的報全部補齊，
所以筆電幾天沒開也不會漏；GitHub 上重做過的報 (zip 較新) 也會重新下載換掉舊的。
若今天的報還沒產生 (GitHub 排程沒觸發)，會用本機已登入的 gh 啟動 GitHub 流程。
下載只用 Python 標準函式庫，不需要登入。

下載完後會把每一報複製到 Google 雲端硬碟的「我的雲端硬碟/2027WLVOE_archive」
(需安裝 Google 雲端硬碟電腦版；資料夾已設為「知道連結的使用者」可檢視，網站封存區有連結)。

用法: python3 sync_archive.py              下載 + 複製到雲端硬碟
      python3 sync_archive.py --drive-only 只複製到雲端硬碟
輸出: ~/2027WLVOE_archive/{YYYYMMDDHH}/ (桌面 2027WLVOE/archive 是它的捷徑)
       (img/、cmp/、txt/、manifest.json)
      archive/sync.log      執行紀錄
"""
import datetime as dt
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

REPO = "markyeh1122/2027WLVOE"
HERE = os.path.dirname(os.path.abspath(__file__))
# launchd 排程無法讀寫「桌面」(macOS 隱私保護)，所以實際存在家目錄，桌面資料夾內的 archive 是捷徑
ARCHIVE = os.environ.get("WLVOE_ARCHIVE", os.path.expanduser("~/2027WLVOE_archive"))
# Google 雲端硬碟電腦版的本機資料夾 (中文介面為「我的雲端硬碟」，英文為「My Drive」)
DRIVE_DIR = os.environ.get("WLVOE_DRIVE") or next(iter(sorted(
    glob.glob(os.path.expanduser("~/Library/CloudStorage/GoogleDrive-*/我的雲端硬碟/2027WLVOE_archive"))
    + glob.glob(os.path.expanduser("~/Library/CloudStorage/GoogleDrive-*/My Drive/2027WLVOE_archive")))), "")
UA = {"User-Agent": "forecast-archive-sync", "Accept": "application/vnd.github+json"}


def log(msg):
    line = f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line)
    with open(os.path.join(ARCHIVE, "sync.log"), "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def releases():
    page, out = 1, []
    while True:
        batch = get_json(f"https://api.github.com/repos/{REPO}/releases?per_page=100&page={page}")
        out += batch
        if len(batch) < 100:
            return out
        page += 1


def safe_extract(zpath, run):
    """解壓到 archive/{run}/，只接受該報資料夾底下的檔案。"""
    tmp = tempfile.mkdtemp(dir=ARCHIVE, prefix=".tmp-")
    try:
        with zipfile.ZipFile(zpath) as zf:
            for m in zf.namelist():
                parts = m.replace("\\", "/").split("/")
                if parts[0] != run or ".." in parts or m.startswith("/"):
                    raise ValueError(f"zip 內有不預期的路徑: {m}")
            zf.extractall(tmp)
        dst = os.path.join(ARCHIVE, run)
        if os.path.exists(dst):
            shutil.rmtree(dst)
        os.replace(os.path.join(tmp, run), dst)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


END_DATE = "20270114"   # 實驗結束日
GH = "/usr/local/bin/gh"


def trigger_if_missing(rels):
    """備援：GitHub 排程沒觸發時，若今天 (UTC) 的報還沒產生，就從本機啟動 GitHub 流程。"""
    now = dt.datetime.now(dt.timezone.utc)
    today = now.strftime("%Y%m%d")
    if now.hour < 10 or today > END_DATE or not os.path.exists(GH):
        return
    if any(r["tag_name"] == f"run-{today}00" for r in rels):
        return
    r = subprocess.run([GH, "workflow", "run", "daily.yml", "-R", REPO],
                       capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        log(f"{today}00 尚未產生，已從本機啟動 GitHub 流程 (約 15 分鐘後完成，23:30 會再下載)")
    else:
        log(f"{today}00 尚未產生，但無法啟動 GitHub 流程：{(r.stderr or r.stdout).strip()}")


def stamp_of(d):
    p = os.path.join(d, ".release_updated")
    if not os.path.exists(p):
        return None
    with open(p) as fh:
        return fh.read().strip()


def copy_to_drive():
    """把本機 archive 的每一報複製到雲端硬碟資料夾 (沒有或版本較舊的才複製)。"""
    if not DRIVE_DIR or not os.path.isdir(DRIVE_DIR):
        log("找不到 Google 雲端硬碟的 2027WLVOE_archive 資料夾，略過上傳")
        return
    n = 0
    for run in sorted(d for d in os.listdir(ARCHIVE) if d.isdigit()):
        src, dst = os.path.join(ARCHIVE, run), os.path.join(DRIVE_DIR, run)
        if not os.path.exists(os.path.join(src, "manifest.json")):
            continue
        if os.path.exists(os.path.join(dst, "manifest.json")) and stamp_of(dst) == stamp_of(src):
            continue
        tmp = dst + ".copying"
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            shutil.copytree(src, tmp)
            if os.path.exists(dst):
                shutil.rmtree(dst)
            os.rename(tmp, dst)
            n += 1
        except Exception as e:
            log(f"{run}: 複製到雲端硬碟失敗，下次再試 ({e})")
            shutil.rmtree(tmp, ignore_errors=True)
            return
    log(f"雲端硬碟：複製 {n} 報 (由 Google 雲端硬碟電腦版在背景上傳)")


def main():
    if "--drive-only" in sys.argv:
        os.makedirs(ARCHIVE, exist_ok=True)
        copy_to_drive()
        return 0
    os.makedirs(ARCHIVE, exist_ok=True)
    try:
        rels = releases()
    except Exception as e:  # 沒網路等情況：記錄後結束，下次再補
        log(f"無法取得 Releases 清單：{e}")
        return 1
    new = 0
    for rel in sorted(rels, key=lambda r: r["tag_name"]):
        tag = rel["tag_name"]
        if not tag.startswith("run-"):
            continue
        run = tag[4:]
        asset = next((a for a in rel.get("assets", []) if a["name"].endswith("_full.zip")), None)
        if not asset:
            continue
        mf = os.path.join(ARCHIVE, run, "manifest.json")
        stamp = os.path.join(ARCHIVE, run, ".release_updated")
        if os.path.exists(mf):
            if os.path.exists(stamp):
                with open(stamp) as fh:
                    if fh.read().strip() >= asset["updated_at"]:
                        continue
            else:  # 舊版下載的沒有記錄：本機解壓時間比 zip 上傳時間晚就視為最新
                got = dt.datetime.fromtimestamp(os.path.getmtime(mf), dt.timezone.utc)
                if got.strftime("%Y-%m-%dT%H:%M:%SZ") >= asset["updated_at"]:
                    with open(stamp, "w") as fh:
                        fh.write(asset["updated_at"])
                    continue
        zpath = os.path.join(ARCHIVE, f".{asset['name']}")
        try:
            req = urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": UA["User-Agent"]})
            with urllib.request.urlopen(req, timeout=300) as r, open(zpath, "wb") as fh:
                shutil.copyfileobj(r, fh)
            redo = os.path.exists(mf)
            safe_extract(zpath, run)
            with open(stamp, "w") as fh:
                fh.write(asset["updated_at"])
            new += 1
            log(f"{run}: {'已更新 (GitHub 重做過)' if redo else '已下載'} ({asset['size'] / 1e6:.0f} MB)")
        except Exception as e:
            log(f"{run}: 下載失敗，下次再試 ({e})")
        finally:
            if os.path.exists(zpath):
                os.remove(zpath)
    try:
        trigger_if_missing(rels)
    except Exception as e:
        log(f"檢查/啟動 GitHub 流程失敗：{e}")
    try:
        copy_to_drive()
    except Exception as e:
        log(f"複製到雲端硬碟失敗：{e}")
    log(f"完成：新增/更新 {new} 報，本機共 {sum(1 for d in os.listdir(ARCHIVE) if d.isdigit())} 報")
    return 0


if __name__ == "__main__":
    sys.exit(main())
