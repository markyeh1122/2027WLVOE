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


def compare_target(run):
    """逐 run 比較的有效時間與各報預報時數 (有效時間一律為 00Z = 台北早上 08 時)。

    00Z 報：有效時間 = 本報初始時間，比較前 24/48/72/96/120 h 的 00Z 報
    12Z 報：有效時間 = 12 h 後的 00Z，比較本報 +12 h 與前幾天 12Z 報的 +36/60/84/108 h
    回傳 (有效時間 YYYYMMDDHH, [(報次, 預報時數), ...])
    """
    import datetime as _dt
    t0 = _dt.datetime.strptime(run, "%Y%m%d%H")
    if run[8:10] == "00":
        valid, leads = t0, [24, 48, 72, 96, 120]
    else:
        valid, leads = t0 + _dt.timedelta(hours=12), [12, 36, 60, 84, 108]
    return (valid.strftime("%Y%m%d%H"),
            [((valid - _dt.timedelta(hours=h)).strftime("%Y%m%d%H"), h) for h in leads])
