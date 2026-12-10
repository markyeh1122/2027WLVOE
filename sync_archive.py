"""把 GitHub Releases 上的完整封存下載到本機 archive/ (每天由 launchd 自動執行)。

每次執行都會比對 Releases 清單與本機資料夾，把還沒下載的報全部補齊，
所以筆電幾天沒開也不會漏；GitHub 上重做過的報 (zip 較新) 也會重新下載換掉舊的。
若今天的報還沒產生 (GitHub 排程沒觸發)，會用本機已登入的 gh 啟動 GitHub 流程。
下載只用 Python 標準函式庫，不需要登入。

~/2027WLVOE_archive 由 Google 雲端硬碟電腦版直接同步到雲端 (網站封存區有分享連結)。
排程 (launchd)：
  10:00        下載 (雲端硬碟同步)：把前一晚的 00Z 與當天早上的 12Z 封存下載到本機
  08:05、20:05 只檢查：GitHub 排程 (08:00 畫 12Z、20:00 畫 00Z) 漏跑時從本機啟動
  登入時       下載一次，補齊關機期間漏掉的報
連不上網路時 (例如剛從睡眠醒來) 每 30 分鐘重試一次，最多 3 次 (約 1.5 小時，08:05 那次在 10:00 下載排程前結束)。

用法: python3 sync_archive.py
輸出: ~/2027WLVOE_archive/{YYYYMMDDHH}/ (桌面 2027WLVOE/archive 是它的捷徑)
       (img/、cmp/、txt/、manifest.json)
      archive/sync.log      執行紀錄
"""
import datetime as dt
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
TWELVE_START = "20261201"  # 從這天起也有 12Z 報
GH = "/usr/local/bin/gh"


def expected_runs(now):
    """此刻應該已經做好的最近一報 00Z 與 12Z (00Z 約 UTC 10 時、12Z 約 UTC 22 時前完成)。"""
    out = []
    for hh, ready in (("00", 10), ("12", 22)):
        t = now.replace(hour=int(hh), minute=0, second=0, microsecond=0)
        if now < t + dt.timedelta(hours=ready - int(hh)):
            t -= dt.timedelta(days=1)
        run = t.strftime("%Y%m%d") + hh
        if run[:8] <= END_DATE and (hh == "00" or run[:8] >= TWELVE_START):
            out.append(run)
    return out


def trigger_if_missing(rels):
    """備援：GitHub 排程沒觸發時，若最近的 00Z / 12Z 報還沒產生，就從本機啟動 GitHub 流程 (自動補齊缺的報)。"""
    if not os.path.exists(GH):
        return
    have = {r["tag_name"][4:] for r in rels}
    missing = [r for r in expected_runs(dt.datetime.now(dt.timezone.utc)) if r not in have]
    if not missing:
        return
    busy = subprocess.run([GH, "run", "list", "-R", REPO, "-w", "daily.yml", "-L", "5",
                           "--json", "status", "--jq", '[.[] | select(.status != "completed")] | length'],
                          capture_output=True, text=True, timeout=60)
    if busy.returncode == 0 and busy.stdout.strip() not in ("", "0"):
        log(f"{', '.join(missing)} 尚未產生，GitHub 流程正在執行中，不重複啟動")
        return
    r = subprocess.run([GH, "workflow", "run", "daily.yml", "-R", REPO],
                       capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        log(f"{', '.join(missing)} 尚未產生，已從本機啟動 GitHub 流程 (約 20 分鐘後完成，下次排程會再下載)")
    else:
        log(f"{', '.join(missing)} 尚未產生，但無法啟動 GitHub 流程：{(r.stderr or r.stdout).strip()}")


RETRY_WAIT = int(os.environ.get("WLVOE_RETRY_WAIT", 1800))  # 連不上網路時每 30 分鐘重試
RETRY_MAX = int(os.environ.get("WLVOE_RETRY_MAX", 3))       # 最多重試 3 次 (共約 1.5 小時，不會撞到 10:00 的排程)


def releases_with_retry():
    """電腦剛從睡眠醒來時網路常還沒接上：失敗就等一下再試，避免錯過漏跑檢查。"""
    import time
    for i in range(RETRY_MAX + 1):
        try:
            rels = releases()
            if i:
                log(f"第 {i} 次重試成功，已連上網路")
            return rels
        except Exception as e:
            if i == RETRY_MAX:
                raise
            log(f"無法取得 Releases 清單：{e}；{RETRY_WAIT // 60} 分鐘後重試 ({i + 1}/{RETRY_MAX})")
            time.sleep(RETRY_WAIT)


def main():
    os.makedirs(ARCHIVE, exist_ok=True)
    hour = dt.datetime.now().hour   # 以啟動時間判斷排程種類 (重試等待後時間會變)
    try:
        rels = releases_with_retry()
    except Exception as e:  # 重試後仍沒網路：記錄後結束，下次排程再補
        log(f"無法取得 Releases 清單 (已重試 {RETRY_MAX} 次，放棄)：{e}")
        return 1
    # 08 時與 20 時的排程只做「漏跑檢查」，下載留到 10:00 (加 --download 可強制下載)
    if hour in (8, 20) and "--download" not in sys.argv:
        try:
            trigger_if_missing(rels)
        except Exception as e:
            log(f"檢查/啟動 GitHub 流程失敗：{e}")
        return 0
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
    log(f"完成：新增/更新 {new} 報，本機共 {sum(1 for d in os.listdir(ARCHIVE) if d.isdigit())} 報")
    return 0


if __name__ == "__main__":
    sys.exit(main())
