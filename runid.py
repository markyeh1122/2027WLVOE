"""報次 (run) 識別。

引數可寫 YYYYMMDD (= 00Z) 或 YYYYMMDDHH (HH = 00 或 12)。
回傳 (DATE, HH, RUN, KEY)：
  DATE = YYYYMMDD、HH = "00"/"12"、RUN = YYYYMMDDHH (檔名與網站用)
  KEY  = data/ 與 figures/ 底下的資料夾名稱 (00Z 沿用 YYYYMMDD，12Z 為 YYYYMMDD12)
"""
import datetime as dt


def parse(argv):
    args = [a for a in argv[1:] if not a.startswith("-")]
    a = args[0] if args else dt.datetime.utcnow().strftime("%Y%m%d")
    date, hh = a[:8], (a[8:10] or "00")
    if len(a) not in (8, 10) or not a.isdigit() or hh not in ("00", "12"):
        raise SystemExit(f"報次格式錯誤: {a} (請用 YYYYMMDD 或 YYYYMMDD00 / YYYYMMDD12)")
    return date, hh, date + hh, key(date + hh)


def key(run):
    """YYYYMMDDHH → figures/ 底下的資料夾名稱。"""
    return run[:8] if run[8:10] == "00" else run
