"""自動裁切框（場景檔 crop: auto，M6c）：由 align 後的稀疏點找桌面範圍與物體高度。

座標：align 後的公尺、Y 朝上、板面 y = 0（ChArUco 對齊）。
  1. 桌面點：|y| ≤ table_band_m 的點（桌面與板子）；少於 min_table_points 時報錯（請改用手填方框）。
  2. x、z 範圍：桌面點的 xz_percentile 百分位，各邊外擴 xz_margin_m。
  3. 高度上限：x、z 在範圍內、y 在 (table_band_m, max_height_m] 的點取 height_percentile 百分位，再加 height_margin_m；
     沒有這種點時用 max_height_m。高於 max_height_m 的點（天花板、燈）不用。
  4. 底面固定 y_min_m（3DGS 常把桌面重建在板面以下 1–2 cm）。
純函式、沒有隨機：同一組稀疏點一定算出同一個框，所以各步驟可以各自從同一個 align run 算。

程式來源：
  ① NumPy（np.percentile）
  ② 底面 −0.03 m 的理由沿用原資料夾 box_001 場景檔的手填方框（2026-12-03 使用者決定）
  ③ 自行撰寫（M6c，2026-12-13 使用者同意的做法）：桌面點 → x、z 百分位範圍 → 高度百分位
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import ArrayLike


def auto_crop(points: ArrayLike, *, table_band_m: float, min_table_points: int, xz_percentile: tuple[float, float],
              xz_margin_m: float, max_height_m: float, height_percentile: float, height_margin_m: float,
              y_min_m: float) -> tuple[dict[str, list[float]], dict[str, Any]]:
    """回傳（裁切框 {"min": [x, y, z], "max": [x, y, z]}、計算紀錄）。桌面點不足時 ValueError。"""
    p = np.asarray(points, float).reshape(-1, 3)
    y = p[:, 1]
    table = np.abs(y) <= table_band_m
    n_table = int(table.sum())
    if n_table < min_table_points:
        raise ValueError(f"桌面附近（|y| ≤ {table_band_m} m）的稀疏點只有 {n_table} 個（需要 ≥ {min_table_points}）")
    xz = p[table][:, [0, 2]]
    lo = np.percentile(xz, xz_percentile[0], axis=0) - xz_margin_m
    hi = np.percentile(xz, xz_percentile[1], axis=0) + xz_margin_m
    inside = (p[:, 0] >= lo[0]) & (p[:, 0] <= hi[0]) & (p[:, 2] >= lo[1]) & (p[:, 2] <= hi[1])
    above = inside & (y > table_band_m) & (y <= max_height_m)
    n_above = int(above.sum())
    top_pct = float(np.percentile(y[above], height_percentile)) if n_above else None
    top = max_height_m if top_pct is None else top_pct + height_margin_m
    crop = {"min": [float(lo[0]), float(y_min_m), float(lo[1])], "max": [float(hi[0]), float(top), float(hi[1])]}
    info = {"n_points": len(p), "n_table": n_table, "n_above": n_above,
            "n_above_max_height": int(np.sum(y > max_height_m)), "height_percentile_m": top_pct}
    return crop, info
