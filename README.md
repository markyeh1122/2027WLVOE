# 2027冬季背風渦旋觀測實驗 — ECMWF IFS 0.1° 短期預報網站

每天由 GitHub Actions 自動下載 ECMWF IFS 0.1° 00Z 與 12Z (12/1 起) 預報 (Google Cloud open data)，
繪製 21–26°N、118–125°E 的天氣圖動畫、5 個點的預報探空與逐 run 比較，發佈到 GitHub Pages。

| 程式 | 用途 |
|---|---|
| `download_ecmwf.py` | 下載 MSLP、10 m 風、850 hPa 高度與風 (0–120 h，每 3 h) |
| `download_sounding.py` | 下載探空用多層資料 (有效時間為 00Z：00Z 報 0/24/…/120 h，12Z 報 12/36/…/108 h) |
| `plot_ecmwf.py` | 畫天氣圖 (風羽版與流線版)，畫完刪除 GRIB2 |
| `plot_sounding.py` | 畫 Skew-T 探空圖並輸出 `.edt.txt` |
| `compare_runs.py` | 準備前 24–120 h 同一時次各報在本報初始時間的預報圖 |
| `runid.py` | 報次參數：`YYYYMMDD` = 00Z、`YYYYMMDD12` = 12Z |
| `build_site.py` | 轉成 WebP、套用保留規則、產生 `site/index.html` |

- 手動補跑：Actions → Daily forecast → Run workflow，輸入報次 (`20261201` = 00Z、`2026120112` = 12Z，可用區間或逗號)。
- 保留規則：網站只放最近 7 天 (`KEEP_FULL=7`、`KEEP_LITE=0`)；更早的報在網頁「過去預報封存」下載 Releases 的完整 zip，
  本機 `sync_archive.py` 每天下載到 `~/2027WLVOE_archive`，可再用 Google 雲端硬碟電腦版同步分享 (連結填在 workflow 的 `DRIVE_URL`)。
- 本機執行：`conda env create -f environment.yml`，依上表順序執行，再 `python3 build_site.py YYYYMMDD`。

## AI 局地環流 (AI-TaiwanVVM)
`work/local_flow_ec.py` 在每報畫完探空、算完地面–925 hPa 平均風後執行：分別以**5 個點**（新北、彭佳嶼、石垣島、SETW、SWTW）的平均風為上游風，
驅動 `work/` 裡的 VAE 模式 (`leevortex.vae64x64_...pth`) 產生台灣 2 km 局地環流，並和同一時間 EC 10 m 風一起出圖，
放在網頁「EC 與 AI 局地環流比較」（含整層平均風表格；網頁順序：動畫、逐 run 比較、探空、局地環流、過去預報封存）。原始程式 `work/local_circulation_from_args.py` 已修正路徑與邊界 NaN。
本機測試：`.venv/bin/python work/local_flow_ec.py 2026120812`（需 torch、xarray、cfgrib）。
