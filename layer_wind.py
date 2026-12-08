"""地面到某氣壓層 (預設 925 hPa) 的整層平均風。

做法：氣壓加權的向量平均 (等同質量加權)
    u_bar = ∫ u dp / (p_sfc - p_top),  v_bar 同理   (梯形積分，p 從地面到 p_top)
    平均風速 = sqrt(u_bar² + v_bar²)，平均風向 = 氣象風向 (風的來向，0° = 北風)
p_top 若不在剖面上，就在 log p 上內插出 p_top 的 u、v 再積分。

這支檔案可以單獨 import，給其他模式的資料用同一套算法，方便和 ECMWF 比較：
    from layer_wind import layer_mean_wind
    wd, ws, ubar, vbar = layer_mean_wind(p_hPa, u_ms, v_ms, p_top=925)
"""
import numpy as np


def wind_dir(u, v):
    """氣象風向 (度，0–360，風的來向)。"""
    return float((270.0 - np.degrees(np.arctan2(v, u))) % 360.0)


def layer_mean_wind(p, u, v, p_top=925.0):
    """p (hPa，由地面往上遞減)、u、v (m/s)。回傳 (風向°, 風速 m/s, u_bar, v_bar)。
    地面氣壓低於 p_top (高山) 時回傳 NaN。"""
    p, u, v = (np.asarray(a, dtype=float) for a in (p, u, v))
    order = np.argsort(-p)                     # 確保由高壓 (地面) 到低壓
    p, u, v = p[order], u[order], v[order]
    if not np.isfinite(p[0]) or p[0] <= p_top:
        return np.nan, np.nan, np.nan, np.nan
    lnp = np.log(p)
    # p_top 的 u、v：在 log p 上內插 (np.interp 需要遞增座標，所以用 -ln p)
    ut = np.interp(-np.log(p_top), -lnp, u)
    vt = np.interp(-np.log(p_top), -lnp, v)
    keep = p > p_top
    pp = np.concatenate([p[keep], [p_top]])
    uu = np.concatenate([u[keep], [ut]])
    vv = np.concatenate([v[keep], [vt]])
    dp = pp[:-1] - pp[1:]
    depth = pp[0] - p_top
    ubar = float(np.sum(0.5 * (uu[:-1] + uu[1:]) * dp) / depth)
    vbar = float(np.sum(0.5 * (vv[:-1] + vv[1:]) * dp) / depth)
    return wind_dir(ubar, vbar), float(np.hypot(ubar, vbar)), ubar, vbar


if __name__ == "__main__":
    # 簡單檢查：整層都是 10 m/s 東北風 → 平均也應該是 45°、10 m/s
    s = 10 / np.sqrt(2)
    print(layer_mean_wind([1012, 1000, 925], [-s, -s, -s], [-s, -s, -s]))
    # 地面 5 m/s 北風、925 hPa 15 m/s 東風
    print(layer_mean_wind([1010, 1000, 925], [0, -5, -15], [-5, -3, 0]))
