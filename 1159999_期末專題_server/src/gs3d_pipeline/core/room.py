"""教室的房間量測、平面圖與可走範圍（M7d：evaluate 的教室模式；PLAN.md 第 5.21 節、docs/steps/evaluate.md）。

座標：align 後的公尺、Y 朝上；地板高度 floor_y 由呼叫者給（板子平放在地板上 = −板厚）。
輸入是清理後的高斯中心與不透明度（呼叫者讀 cleaned.ply）。

做法：
  1. 牆的方向（wall_yaw）：地板以上 wall_y 範圍的不透明高斯（抽樣），旋轉角 −45°～+45° 每 step 度
     算一次 x、z 百分位方框的面積，取面積最小的角度。
  2. 長、寬（measure_room）：轉正後 x、z 的百分位範圍（長邊叫長）；高：不透明高斯 y 的上百分位 − 地板。
  3. 平面圖格點（floor_grid）：裁切框的 x、z 範圍內、cell 大小的俯視格子；每格數地板以上 obstacle_y 範圍內的
     不透明高斯（GPU 的 torch.bincount；沒有 GPU 時 np.bincount，結果相同）。
  4. 可走範圍（walkable_cells）：不是障礙、離障礙 ≥ clearance，且和相機位置連通的格子。
純函式；抽樣用固定種子，同一組高斯一定得到同一個結果。

程式來源：
  ① NumPy（np.percentile、np.bincount）；PyTorch torch.bincount（GPU 計數）；
     OpenCV（cv2.getStructuringElement、cv2.dilate、cv2.connectedComponents、cv2.resize、繪圖函式）
  ③ 自行撰寫（M7d，2026-12-16）
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import cv2
import numpy as np
from numpy.typing import ArrayLike

SAMPLE_SEED = 0                    # 抽樣的固定種子
ROOM_COLOR = (220, 120, 0)         # BGR：藍（量到的房間方框、牆）
CAMERA_COLOR = (30, 140, 255)      # BGR：橘（相機路線）
BOARD_COLOR = (0, 170, 0)          # BGR：綠（板子）
WALK_COLOR = (200, 235, 200)       # BGR：淺綠（可走）
OBSTACLE_COLOR = (80, 80, 80)      # BGR：深灰（障礙）


# ---------------------------------------------------------------- 方向與量測
def rotate_xz(xz: ArrayLike, yaw_deg: float) -> np.ndarray:
    """align 的 (x, z) → 房間座標 (u, v)：轉 −yaw 度，牆與 u、v 軸平行。"""
    p = np.asarray(xz, float).reshape(-1, 2)
    a = np.radians(yaw_deg)
    c, s = np.cos(a), np.sin(a)
    return np.c_[p[:, 0] * c + p[:, 1] * s, -p[:, 0] * s + p[:, 1] * c]


def unrotate_uv(uv: ArrayLike, yaw_deg: float) -> np.ndarray:
    """rotate_xz 的反轉換：房間座標 (u, v) → align 的 (x, z)。"""
    p = np.asarray(uv, float).reshape(-1, 2)
    a = np.radians(yaw_deg)
    c, s = np.cos(a), np.sin(a)
    return np.c_[p[:, 0] * c - p[:, 1] * s, p[:, 0] * s + p[:, 1] * c]


def wall_yaw(xz: ArrayLike, pct: Sequence[float], step_deg: float) -> float:
    """牆的方向（度，−45 ≤ yaw < 45）：轉正後 x、z 百分位方框面積最小的角度（面積相同時取先試到的）。"""
    p = np.asarray(xz, float).reshape(-1, 2)
    best_a, best_area = 0.0, np.inf
    for a in np.arange(-45.0, 45.0, step_deg):
        lo, hi = np.percentile(rotate_xz(p, float(a)), list(pct), axis=0)
        area = float(np.prod(hi - lo))
        if area < best_area - 1e-12:
            best_a, best_area = float(a), area
    return best_a


def measure_room(means: ArrayLike, alpha: ArrayLike, floor_y: float, *, min_alpha: float,
                 wall_y: Sequence[float], pct: Sequence[float], yaw_step_deg: float,
                 sample: int) -> dict[str, Any]:
    """房間的長、寬、高與牆的方向。高斯不足時 ValueError。

    means：高斯中心 (N, 3)；alpha：不透明度 (N,)；wall_y：找牆用的高度範圍（地板以上，公尺）；pct：百分位。
    """
    m = np.asarray(means, float).reshape(-1, 3)
    op = m[np.asarray(alpha, float).reshape(-1) >= min_alpha]
    if len(op) == 0:
        raise ValueError(f"沒有不透明度 ≥ {min_alpha} 的高斯")
    h = op[:, 1] - floor_y
    wall = op[(h >= wall_y[0]) & (h <= wall_y[1])]
    if len(wall) < 10:
        raise ValueError(f"地板以上 {wall_y[0]}–{wall_y[1]} m 的不透明高斯只有 {len(wall)} 顆（找不到牆）")
    xz = wall[:, [0, 2]]
    sub = xz
    if len(xz) > sample:
        sub = xz[np.random.default_rng(SAMPLE_SEED).choice(len(xz), sample, replace=False)]
    yaw = wall_yaw(sub, pct, yaw_step_deg)
    lo, hi = np.percentile(rotate_xz(xz, yaw), list(pct), axis=0)
    span = hi - lo
    ceiling = float(np.percentile(op[:, 1], pct[1]))
    corners_uv = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
    center = unrotate_uv(((lo + hi) / 2)[None], yaw)[0]
    return {"length_m": float(span.max()), "width_m": float(span.min()), "height_m": ceiling - float(floor_y),
            "yaw_deg": yaw, "floor_y_m": float(floor_y), "ceiling_y_m": ceiling,
            "center_xz_m": [float(center[0]), float(center[1])],
            "corners_xz_m": unrotate_uv(corners_uv, yaw).tolist(),
            "u_range": [float(lo[0]), float(hi[0])], "v_range": [float(lo[1]), float(hi[1])],
            "long_axis": "u" if span[0] >= span[1] else "v",
            "percentile": [float(pct[0]), float(pct[1])], "n_gaussians": len(op), "n_wall": len(wall)}


def room_dims_err(measured_m: Sequence[float], room: Mapping[str, Any]) -> list[float]:
    """量到的長、寬、高 vs 實測 [長, 寬, 高] 的誤差（%）。長寬依大小配對（實測的前兩個由大到小），高另外比。"""
    ref_lw = sorted((float(measured_m[0]), float(measured_m[1])), reverse=True)
    got = [float(room["length_m"]), float(room["width_m"])]
    errs = [abs(g - r) / r * 100 for g, r in zip(got, ref_lw, strict=True)]
    errs.append(abs(float(room["height_m"]) - float(measured_m[2])) / float(measured_m[2]) * 100)
    return errs


# ---------------------------------------------------------------- 平面圖格點與可走範圍
def floor_grid(means: ArrayLike, alpha: ArrayLike, floor_y: float, box_min_xz: Sequence[float],
               box_max_xz: Sequence[float], *, cell: float, obstacle_y: Sequence[float], min_alpha: float,
               use_gpu: bool = True) -> tuple[np.ndarray, dict[str, Any]]:
    """俯視格點的障礙計數 (nz, nx)：每格是地板以上 obstacle_y 範圍內的不透明高斯數。

    格子 (i, j) 的範圍：x ∈ [x0 + j·cell, x0 + (j+1)·cell)、z ∈ [z0 + i·cell, z0 + (i+1)·cell)；
    (x0, z0) = box_min_xz。
    回傳（計數, info{origin_xz, nx, nz, cell_m, gpu}）；gpu = 是否以 GPU 計數。
    """
    m = np.asarray(means, float).reshape(-1, 3)
    a = np.asarray(alpha, float).reshape(-1)
    x0, z0 = float(box_min_xz[0]), float(box_min_xz[1])
    nx = max(1, int(np.ceil((float(box_max_xz[0]) - x0) / cell - 1e-9)))
    nz = max(1, int(np.ceil((float(box_max_xz[1]) - z0) / cell - 1e-9)))
    h = m[:, 1] - floor_y
    sel = (a >= min_alpha) & (h >= obstacle_y[0]) & (h <= obstacle_y[1])
    ix = np.floor((m[sel, 0] - x0) / cell).astype(np.int64)
    iz = np.floor((m[sel, 2] - z0) / cell).astype(np.int64)
    ok = (ix >= 0) & (ix < nx) & (iz >= 0) & (iz < nz)
    flat = iz[ok] * nx + ix[ok]
    counts: np.ndarray | None = None
    gpu = False
    if use_gpu:
        try:
            import torch

            if torch.cuda.is_available():
                t = torch.as_tensor(flat, device="cuda")
                # [引用] PyTorch torch.bincount：GPU 上計算每格的高斯數
                counts = torch.bincount(t, minlength=nx * nz).cpu().numpy()
                gpu = True
        except Exception:  # GPU 不可用或記憶體不足 → CPU（結果相同）
            counts = None
    if counts is None:
        counts = np.bincount(flat, minlength=nx * nz)
    info = {"origin_xz": [x0, z0], "nx": nx, "nz": nz, "cell_m": float(cell), "gpu": gpu}
    return np.asarray(counts, np.int64).reshape(nz, nx), info


def cells_of(xz: ArrayLike, info: Mapping[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """點 (x, z) 所在的格子 (i, j)（(K, 2)）與是否在格點範圍內 (K,)。"""
    p = np.asarray(xz, float).reshape(-1, 2)
    x0, z0 = info["origin_xz"]
    cell = info["cell_m"]
    j = np.floor((p[:, 0] - x0) / cell).astype(np.int64)
    i = np.floor((p[:, 1] - z0) / cell).astype(np.int64)
    inside = (i >= 0) & (i < info["nz"]) & (j >= 0) & (j < info["nx"])
    return np.c_[i, j], inside


def walkable_cells(obstacle: np.ndarray, cell: float, clearance_m: float, seeds_ij: ArrayLike) -> np.ndarray:
    """可走的格子 (nz, nx)：不是障礙、離障礙 ≥ clearance_m，且和種子（相機位置的格子）4 連通。

    相機旁邊就是桌椅時，相機格子本身可能在離障礙的距離內：以相機周圍 clearance_m 內的可走格子為準。
    """
    obs = np.asarray(obstacle, bool)
    r = int(np.ceil(clearance_m / cell - 1e-9))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)) if r > 0 else None
    # [引用] OpenCV cv2.dilate：障礙外擴 clearance（橢圓核 ≈ 圓）
    blocked = cv2.dilate(obs.astype(np.uint8), kernel) > 0 if kernel is not None else obs
    cand = ~blocked
    # [引用] OpenCV cv2.connectedComponents：可走候選格子的 4 連通區域（非候選格子的標籤為 0）
    _, labels = cv2.connectedComponents(cand.astype(np.uint8), connectivity=4)
    seed = np.zeros(obs.shape, bool)
    ij = np.asarray(seeds_ij, np.int64).reshape(-1, 2)
    ok = (ij[:, 0] >= 0) & (ij[:, 0] < obs.shape[0]) & (ij[:, 1] >= 0) & (ij[:, 1] < obs.shape[1])
    seed[ij[ok, 0], ij[ok, 1]] = True
    if kernel is not None:
        seed = cv2.dilate(seed.astype(np.uint8), kernel) > 0
    keep = np.unique(labels[seed & cand])
    out: np.ndarray = np.isin(labels, keep) & cand
    return out


def walkable_json(walkable: np.ndarray, info: Mapping[str, Any], *, floor_y: float, clearance_m: float,
                  scene: str, evaluate_run: str, cleanup_run: str) -> dict[str, Any]:
    """walkable.json 的內容（docs/data_contracts.md 第 20 節）：rows[i][j] = "1" 為可走。"""
    w = np.asarray(walkable, bool)
    rows = ["".join("1" if v else "0" for v in r) for r in w]
    return {"schema_version": 1, "scene": scene, "cell_m": info["cell_m"], "origin_xz": list(info["origin_xz"]),
            "nx": int(w.shape[1]), "nz": int(w.shape[0]), "floor_y": float(floor_y), "clearance_m": float(clearance_m),
            "evaluate_run": evaluate_run, "cleanup_run": cleanup_run, "rows": rows}


# ---------------------------------------------------------------- 檢查圖（OpenCV 不能畫中文：圖上只用英文與數字）
def draw_floorplan(obstacle: np.ndarray, walkable: np.ndarray, info: Mapping[str, Any],
                   room: Mapping[str, Any] | None, cameras_xz: ArrayLike | None = None,
                   board_xz: ArrayLike | None = None, size: int = 900) -> np.ndarray:
    """俯視平面圖（x 向右、z 向下）：障礙深灰、可走淺綠、相機橘點、板子綠框、量到的房間方框藍、1 m 比例尺。"""
    obs = np.asarray(obstacle, bool)
    nz, nx = obs.shape
    s = max(1, size // max(nx, nz))                       # 每格幾個像素
    margin, top = 30, 50
    base = np.full((nz, nx, 3), 255, np.uint8)
    base[np.asarray(walkable, bool)] = WALK_COLOR
    base[obs] = OBSTACLE_COLOR
    # [引用] OpenCV cv2.resize（INTER_NEAREST）：格子放大成方塊
    big = cv2.resize(base, (nx * s, nz * s), interpolation=cv2.INTER_NEAREST)
    width = max(nx * s + 2 * margin, 760)
    img = np.full((nz * s + top + 50, width, 3), 255, np.uint8)
    img[top:top + nz * s, margin:margin + nx * s] = big
    cv2.rectangle(img, (margin - 1, top - 1), (margin + nx * s, top + nz * s), (160, 160, 160), 1)
    x0, z0 = info["origin_xz"]
    cell = info["cell_m"]

    def px(q: Sequence[float]) -> tuple[int, int]:
        return (int(np.rint(margin + (q[0] - x0) / cell * s)), int(np.rint(top + (q[1] - z0) / cell * s)))

    if board_xz is not None:
        b = np.asarray(board_xz, float).reshape(-1, 2)
        cv2.polylines(img, [np.array([px(q) for q in np.vstack([b, b[:1]])], np.int32)], False, BOARD_COLOR, 2)
    if cameras_xz is not None:                            # 只畫格點範圍內的相機（範圍外的數量由 evaluate 寫在 log）
        for q in np.asarray(cameras_xz, float).reshape(-1, 2):
            u, v = px(q)
            if margin <= u < margin + nx * s and top <= v < top + nz * s:
                cv2.circle(img, (u, v), 2, CAMERA_COLOR, -1)
    title = "floor plan (top view: x right, z down; gray = obstacle, green = walkable, orange = cameras)"
    if room is not None:
        c = np.asarray(room["corners_xz_m"], float)
        cv2.polylines(img, [np.array([px(q) for q in np.vstack([c, c[:1]])], np.int32)], False, ROOM_COLOR, 2)
        dims = (f"room {room['length_m']:.2f} x {room['width_m']:.2f} x {room['height_m']:.2f} m, "
                f"yaw {room['yaw_deg']:+.1f} deg (blue box)")
        cv2.putText(img, dims, (margin, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(img, title, (margin, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    bar = int(np.rint(1.0 / cell * s))                    # 1 m 比例尺
    y_bar = top + nz * s + 30
    cv2.line(img, (margin, y_bar), (margin + bar, y_bar), (0, 0, 0), 2)
    cv2.putText(img, "1 m", (margin + bar + 6, y_bar + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    return img


def draw_room_check(means: ArrayLike, alpha: ArrayLike, room: Mapping[str, Any], *, min_alpha: float,
                    n_sample: int = 100000, panel: int = 700) -> np.ndarray:
    """轉正後的兩個側視圖（左：長或 u 軸–高；右：另一軸–高）：不透明高斯（抽樣）灰點、地板綠、天花板紅、牆藍。"""
    m = np.asarray(means, float).reshape(-1, 3)
    op = m[np.asarray(alpha, float).reshape(-1) >= min_alpha]
    if len(op) > n_sample:
        op = op[np.random.default_rng(SAMPLE_SEED).choice(len(op), n_sample, replace=False)]
    uv = rotate_xz(op[:, [0, 2]], float(room["yaw_deg"]))
    floor_y, ceil_y = float(room["floor_y_m"]), float(room["ceiling_y_m"])
    panels = []
    for k, (name, rng_) in enumerate((("u", room["u_range"]), ("v", room["v_range"]))):
        lo, hi = float(rng_[0]), float(rng_[1])
        pad = 0.1 * (hi - lo) + 0.2
        h0, h1 = lo - pad, hi + pad
        v0, v1 = floor_y - 0.3, ceil_y + 0.3
        sc = (panel - 60) / max(h1 - h0, v1 - v0, 1e-9)
        img = np.full((panel, panel, 3), 255, np.uint8)

        def px(h: float, y: float, h0: float = h0, v0: float = v0, sc: float = sc) -> tuple[int, int]:
            return int(np.rint(30 + (h - h0) * sc)), int(np.rint(panel - 30 - (y - v0) * sc))

        cu = np.rint(30 + (uv[:, k] - h0) * sc).astype(np.int64)
        cv_ = np.rint(panel - 30 - (op[:, 1] - v0) * sc).astype(np.int64)
        ok = (cu >= 0) & (cu < panel) & (cv_ >= 0) & (cv_ < panel)
        img[cv_[ok], cu[ok]] = (170, 170, 170)
        cv2.line(img, px(h0, floor_y), px(h1, floor_y), BOARD_COLOR, 1)
        cv2.line(img, px(h0, ceil_y), px(h1, ceil_y), (0, 0, 220), 1)
        for w in (lo, hi):
            cv2.line(img, px(w, v0), px(w, v1), ROOM_COLOR, 1)
        text = (f"side view along {name}: {hi - lo:.2f} m wide, height {ceil_y - floor_y:.2f} m "
                "(green floor, red ceiling, blue walls)")
        cv2.putText(img, text, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 0, 0), 1, cv2.LINE_AA)
        panels.append(img)
    out: np.ndarray = np.hstack([panels[0], np.full((panel, 6, 3), 90, np.uint8), panels[1]])
    return out
