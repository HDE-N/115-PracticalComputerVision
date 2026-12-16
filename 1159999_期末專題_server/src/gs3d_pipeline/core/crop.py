"""自動裁切框（場景檔 crop: auto，M6c）：由 align 後的稀疏點與相機位置找物體範圍與高度。

座標：align 後的公尺、Y 朝上、板面 y = 0（ChArUco 對齊）。
  1. 桌面點：|y| ≤ table_band_m 的點（桌面與板子）；少於 min_table_points 時報錯（請改用手填方框）。
  2. x、z 範圍（M6e）：相機位置（cameras）的 x、z 範圍，各邊向內縮 camera_inset_m（物體在相機繞的圈內）。
     沒有給相機位置、相機少於 2 台，或內縮後沒有範圍時，改用 M6c 的做法：桌面點的 xz_percentile 百分位，
     各邊外擴 xz_margin_m（計算紀錄的 xz_source 說明用了哪一種）。
  3. 高度上限：x、z 在範圍內、y 在 (table_band_m, max_height_m] 的點取 height_percentile 百分位，再加 height_margin_m；
     沒有這種點時用 max_height_m。高於 max_height_m 的點（天花板、燈）不用。
  4. 底面固定 y_min_m（3DGS 常把桌面重建在板面以下 1–2 cm）。
純函式、沒有隨機：同一組稀疏點與相機一定算出同一個框，所以各步驟可以各自從同一個 align run 算。

教室（場景 type: room，M7b，auto_crop_room）：相機在房間中間，牆、桌椅、天花板都在相機範圍外面，
所以不用相機範圍與桌面點：
  1. x、z 範圍：全部稀疏點的 xz_percentile 百分位，各邊外擴 margin_m（窗外零星的點不會撐大框）。
  2. 高度上限：x、z 在範圍內的點，y 的 y_percentile 百分位 + margin_m。
  3. 底面固定 y_min_m（板面以下；地板在板面下約一個板厚）。
  4. 稀疏點少於 min_points 時報錯（請改用手填方框）。

程式來源：
  ① NumPy（np.percentile）
  ② 底面 −0.03 m 的理由沿用原資料夾 box_001 場景檔的手填方框（2026-12-03 使用者決定）
  ③ 自行撰寫（M6c，2026-12-13 使用者同意的做法）：桌面點 → x、z 百分位範圍 → 高度百分位；
     M6e（2026-12-16 使用者同意）：x、z 改用相機位置的範圍向內縮（桌面延伸到遠處時百分位會被撐大）；
     M7b（2026-12-16 使用者同意，PLAN.md 第 5.19 節）：教室的 auto_crop_room
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import ArrayLike


def auto_crop(points: ArrayLike, *, table_band_m: float, min_table_points: int, xz_percentile: tuple[float, float],
              xz_margin_m: float, max_height_m: float, height_percentile: float, height_margin_m: float,
              y_min_m: float, cameras: ArrayLike | None = None,
              camera_inset_m: float = 0.0) -> tuple[dict[str, list[float]], dict[str, Any]]:
    """回傳（裁切框 {"min": [x, y, z], "max": [x, y, z]}、計算紀錄）。桌面點不足時 ValueError。

    cameras：相機中心（N × 3，同一座標）；None = 不用相機位置（M6c 的做法）。
    """
    p = np.asarray(points, float).reshape(-1, 3)
    y = p[:, 1]
    table = np.abs(y) <= table_band_m
    n_table = int(table.sum())
    if n_table < min_table_points:
        raise ValueError(f"桌面附近（|y| ≤ {table_band_m} m）的稀疏點只有 {n_table} 個（需要 ≥ {min_table_points}）")
    cam = np.zeros((0, 3)) if cameras is None else np.asarray(cameras, float).reshape(-1, 3)
    xz_source = "table"
    if len(cam) >= 2:
        c_lo = cam[:, [0, 2]].min(0) + camera_inset_m
        c_hi = cam[:, [0, 2]].max(0) - camera_inset_m
        if np.all(c_hi > c_lo):
            lo, hi, xz_source = c_lo, c_hi, "cameras"
    if xz_source == "table":
        xz = p[table][:, [0, 2]]
        lo = np.percentile(xz, xz_percentile[0], axis=0) - xz_margin_m
        hi = np.percentile(xz, xz_percentile[1], axis=0) + xz_margin_m
    inside = (p[:, 0] >= lo[0]) & (p[:, 0] <= hi[0]) & (p[:, 2] >= lo[1]) & (p[:, 2] <= hi[1])
    above = inside & (y > table_band_m) & (y <= max_height_m)
    n_above = int(above.sum())
    top_pct = float(np.percentile(y[above], height_percentile)) if n_above else None
    top = max_height_m if top_pct is None else top_pct + height_margin_m
    crop = {"min": [float(lo[0]), float(y_min_m), float(lo[1])], "max": [float(hi[0]), float(top), float(hi[1])]}
    info: dict[str, Any] = {"n_points": len(p), "n_table": n_table, "n_above": n_above,
                            "n_above_max_height": int(np.sum(y > max_height_m)), "height_percentile_m": top_pct}
    if cameras is not None:                      # M6e：只在有給相機時才加鍵（M6c 的呼叫方式紀錄不變）
        info.update({"xz_source": xz_source, "n_cameras": len(cam), "camera_inset_m": camera_inset_m})
        if len(cam):
            info["camera_xz_range"] = {"min": [float(cam[:, 0].min()), float(cam[:, 2].min())],
                                       "max": [float(cam[:, 0].max()), float(cam[:, 2].max())]}
    return crop, info


def auto_crop_room(points: ArrayLike, *, xz_percentile: tuple[float, float], y_percentile: float, margin_m: float,
                   y_min_m: float, min_points: int,
                   cameras: ArrayLike | None = None) -> tuple[dict[str, list[float]], dict[str, Any]]:
    """教室的自動裁切框（M7b）：回傳（裁切框、計算紀錄）。稀疏點不足或高度上限不在底面以上時 ValueError。

    cameras：相機中心（N × 3）；只用來記錄框比相機範圍各邊多出幾公尺（reach_m），不影響框。
    """
    p = np.asarray(points, float).reshape(-1, 3)
    if len(p) < min_points:
        raise ValueError(f"稀疏點只有 {len(p)} 個（教室的自動裁切框需要 ≥ {min_points}）")
    xz = p[:, [0, 2]]
    lo = np.percentile(xz, xz_percentile[0], axis=0) - margin_m
    hi = np.percentile(xz, xz_percentile[1], axis=0) + margin_m
    inside = (p[:, 0] >= lo[0]) & (p[:, 0] <= hi[0]) & (p[:, 2] >= lo[1]) & (p[:, 2] <= hi[1])
    top_pct = float(np.percentile(p[inside, 1], y_percentile))
    top = top_pct + margin_m
    if top <= y_min_m:
        raise ValueError(f"稀疏點的高度上限 {top:.3f} m 不在底面 {y_min_m} m 以上（板子是否平放在地板上？）")
    crop = {"min": [float(lo[0]), float(y_min_m), float(lo[1])], "max": [float(hi[0]), float(top), float(hi[1])]}
    cam = np.zeros((0, 3)) if cameras is None else np.asarray(cameras, float).reshape(-1, 3)
    info: dict[str, Any] = {"method": "room", "n_points": len(p), "xz_percentile": [float(x) for x in xz_percentile],
                            "y_percentile": float(y_percentile), "margin_m": float(margin_m), "y_min_m": float(y_min_m),
                            "height_percentile_m": top_pct, "n_outside_xz": int((~inside).sum()),
                            "n_cameras": len(cam)}
    if len(cam):
        c_lo, c_hi = cam[:, [0, 2]].min(0), cam[:, [0, 2]].max(0)
        info["camera_xz_range"] = {"min": [float(c_lo[0]), float(c_lo[1])], "max": [float(c_hi[0]), float(c_hi[1])]}
        info["reach_m"] = {"x_min": float(c_lo[0] - lo[0]), "x_max": float(hi[0] - c_hi[0]),
                           "z_min": float(c_lo[1] - lo[1]), "z_max": float(hi[1] - c_hi[1])}
    return crop, info
