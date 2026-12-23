"""把教室地板壓平：偏低的高斯沿視線移回地板平面（cleanup 的「壓平地板」；PLAN.md 第 5.33 節）。

座標：align 後的公尺、Y 朝上。只從單側、低角度拍到的地板，訓練分不出高低，會被重建在實際地板下方。
這裡只修正高度與形狀，不重新訓練；顏色、不透明度不變。

做法：
  1. 地板平面（fit_floor）：稀疏點在 floor_y ± band 內的分格取中位數，最小平方擬合 y = a·x + b·z + c，
     去掉離群的格再算。格數太少、殘差太大或太斜時 problem 不是空字串，呼叫者不可壓平。
  2. 代表位置（representative_positions）：看得到該點的相機位置（距離內、在畫面中，不考慮遮擋）的加權平均，
     權重 1 / 距離²（和該點在照片上的面積成正比）。GPU 用 torch；沒有 GPU 時用 NumPy，算式相同。
  3. 壓平（flatten_floor）：低於平面 min_depth 以上的高斯，沿「代表位置 C → 點 p」移到平面下 e 的位置。
     h = C 的高度、d = p 的深度、n = 平面法向量、u = (p − C) / (h + d)（所以 n·u = −1）：
       位置  p' = p − (d − e)·u
       形狀  Σ' = J Σ Jᵀ + slab²·n nᵀ，J = t (I + u nᵀ)，t = (h + e) / (h + d)
     J 是投影到平面的一次微分，所以從 C 看過去的位置、大小、形狀都不變。沒有相機看到的點 u = −n（直接往上）。
     仰角低於 MIN_ELEVATION_DEG 時，只有形狀改用該角度計算，避免被拉得太長。
  4. 前後順序：e = m + w·x / (x + w)，x = d − m（m = min_depth、w = LAYER_M）。d 越大 e 越大，且 m < e < m + w，
     所以同一條視線上的前後順序不變，也都排在沒有移動的點（深度 ≤ m）後面。
  5. 俯視深度（floor_depth_map）：每格由上往下累積不透明度，到一半被擋住時的深度；沒有累積到 = 破洞（NaN）。
     sunken_ratio = 偏低超過門檻的格數比例；worst_spots = 偏低最嚴重的幾處（檢查圖用）。
純函式；不改輸入。

程式來源：
  ① NumPy（np.linalg.lstsq、np.linalg.eigh、np.bincount）；PyTorch（GPU 的代表位置）
     - [引用] Zwicker et al., "Surface Splatting", SIGGRAPH 2001；Kerbl et al., "3D Gaussian Splatting", 2023：
       以投影的一次微分 J 轉換共變異數 J Σ Jᵀ（原用於 3D → 畫面，這裡用於 3D → 地板平面）
     - [引用] 旋轉矩陣 → 四元數：Bar-Itzhack 2000（同 core/geometry.py 的 R_to_qvec，這裡改成一次算多個）
  ② core/gs_ply.py（Gaussians）、core/colmap_model.py（Model）、core/alignment.py（intrinsics）
  ③ 自行撰寫（2026-12-23）：平面擬合與判定、代表位置、沿視線壓平、前後順序、俯視深度
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import ArrayLike

from gs3d_pipeline.core.alignment import intrinsics
from gs3d_pipeline.core.colmap_model import Model
from gs3d_pipeline.core.gs_ply import Gaussians

# ---- 地板平面
BAND_M = 0.08                 # 只用 floor_y 上下這個範圍內的稀疏點
PLANE_CELL_M = 0.5            # 分格大小
MIN_CELL_POINTS = 5           # 一格至少幾點才採用
MIN_CELLS = 30                # 採用的格數下限
MAX_RMS_M = 0.02              # 殘差 RMS 上限
MAX_TILT_DEG = 2.0            # 傾斜上限
OUTLIER_MIN_M = 0.015         # 離群門檻 = max(3σ, 這個值)

# ---- 代表位置
MAX_VIEW_DIST_M = 5.0         # 只用這個距離內的相機
MIN_CAMERA_HEIGHT_M = 0.3     # 相機至少高於地板多少
MIN_WEIGHT_DIST_M = 0.5       # 權重 1 / 距離² 的距離下限，避免單一張很近的照片決定結果
MIN_CAMERA_Z_M = 0.05         # 點至少在相機前方多少
PAIRS_PER_CHUNK = 4_000_000   # 每批（點 × 相機）的數量

# ---- 壓平
MIN_DEPTH_M = 0.03            # 低於平面多少以上才移動
LAYER_M = 0.02                # 移動後的點排在平面下 MIN_DEPTH_M ～ MIN_DEPTH_M + LAYER_M
SLAB_M = 0.005                # 移動後的厚度（σ）
MIN_ELEVATION_DEG = 15.0      # 算形狀時的最低仰角
MIN_AXIS_M = 1e-5             # 軸長下限（避免 log(0)）


# ---------------------------------------------------------------- 地板平面
@dataclass(frozen=True)
class FloorPlane:
    """地板平面 y = a·x + b·z + c；problem 是空字串時才可以壓平。"""

    a: float
    b: float
    c: float
    n_cells: int               # 採用的格數
    n_dropped: int             # 去掉的離群格數
    rms_m: float               # 採用的格的殘差 RMS
    problem: str = ""

    @property
    def ok(self) -> bool:
        return not self.problem

    @property
    def tilt_deg(self) -> float:
        return float(np.degrees(np.arctan(np.hypot(self.a, self.b))))

    def normal(self) -> np.ndarray:
        """朝上的單位法向量。"""
        n = np.array([-self.a, 1.0, -self.b])
        return n / np.linalg.norm(n)

    def height(self, points: ArrayLike) -> np.ndarray:
        """點到平面的垂直距離（公尺；平面上方為正、下方為負）。"""
        p = np.asarray(points, float).reshape(-1, 3)
        return (p[:, 1] - (self.a * p[:, 0] + self.b * p[:, 2] + self.c)) / np.sqrt(1 + self.a ** 2 + self.b ** 2)

    def as_dict(self) -> dict[str, Any]:
        return {"a": self.a, "b": self.b, "c": self.c, "tilt_deg": self.tilt_deg, "rms_m": self.rms_m,
                "n_cells": self.n_cells, "n_dropped": self.n_dropped, "problem": self.problem}


def _cell_medians(p: np.ndarray, cell: float, min_points: int) -> np.ndarray:
    """每個 x、z 格子內的點取各軸中位數 (K, 3)；點數不足 min_points 的格不採用。"""
    if len(p) == 0:
        return np.zeros((0, 3))
    ij = np.floor(p[:, [0, 2]] / cell).astype(np.int64)
    _, inv, cnt = np.unique(ij, axis=0, return_inverse=True, return_counts=True)
    order = np.argsort(inv.reshape(-1), kind="stable")
    groups = np.split(p[order], np.cumsum(cnt)[:-1])
    med = [np.median(q, axis=0) for q in groups if len(q) >= min_points]
    return np.array(med, float).reshape(-1, 3)


def fit_floor(points: ArrayLike, floor_y: float, *, band_m: float = BAND_M, cell_m: float = PLANE_CELL_M,
              min_points: int = MIN_CELL_POINTS, min_cells: int = MIN_CELLS, max_rms_m: float = MAX_RMS_M,
              max_tilt_deg: float = MAX_TILT_DEG) -> FloorPlane:
    """以稀疏點擬合地板平面。points 由呼叫者先限制在相機活動範圍內（in_box），避免用到窗外的地面。"""
    p = np.asarray(points, float).reshape(-1, 3)
    med = _cell_medians(p[np.abs(p[:, 1] - floor_y) <= band_m], cell_m, min_points)
    if len(med) < 3:
        return FloorPlane(0.0, 0.0, float(floor_y), len(med), 0, 0.0,
                          f"地板高度附近的稀疏點太少（{len(med)} 格，至少 {min_cells} 格）")
    A = np.c_[med[:, 0], med[:, 2], np.ones(len(med))]
    y = med[:, 1]

    def solve(use: np.ndarray) -> np.ndarray:
        return np.linalg.lstsq(A[use], y[use], rcond=None)[0]

    use = np.ones(len(med), bool)
    for _ in range(10):
        r = y - A @ solve(use)
        sigma = 1.4826 * float(np.median(np.abs(r[use] - np.median(r[use]))))      # 中位數絕對偏差 → 標準差
        new = np.abs(r) <= max(3 * sigma, OUTLIER_MIN_M)
        if new.sum() < 3 or np.array_equal(new, use):
            break
        use = new
    a, b, c = (float(v) for v in solve(use))
    rms = float(np.sqrt(np.mean((y - A @ np.array([a, b, c]))[use] ** 2)))
    n = int(use.sum())
    plane = FloorPlane(a, b, c, n, len(med) - n, rms)
    if n < min_cells:
        return replace(plane, problem=f"採用的格數太少（{n} 格，至少 {min_cells} 格）")
    if rms > max_rms_m:
        return replace(plane, problem=f"地板不是平面（殘差 RMS {rms * 100:.1f} cm，上限 {max_rms_m * 100:g} cm）")
    if plane.tilt_deg > max_tilt_deg:
        return replace(plane, problem=f"地板太斜（傾斜 {plane.tilt_deg:.1f} 度，上限 {max_tilt_deg:g} 度）")
    return plane


# ---------------------------------------------------------------- 相機
@dataclass(frozen=True)
class Views:
    """M 張照片的相機：位置、cam_from_world 的 R 與 t、內參 (fx, fy, cx, cy)、影像 (寬, 高)。"""

    centers: np.ndarray        # (M, 3)
    R: np.ndarray              # (M, 3, 3)
    t: np.ndarray              # (M, 3)
    k: np.ndarray              # (M, 4)
    wh: np.ndarray             # (M, 2)

    def __len__(self) -> int:
        return len(self.centers)

    def subset(self, mask: np.ndarray) -> Views:
        return Views(self.centers[mask], self.R[mask], self.t[mask], self.k[mask], self.wh[mask])


def views_of_model(model: Model) -> Views:
    """COLMAP 模型（去畸變後的 PINHOLE）中所有照片的相機，依影像 id 排序。"""
    ims = [model.images[i] for i in sorted(model.images)]
    ks = {i: intrinsics(c) for i, c in model.cameras.items()}
    k = [[ks[im.camera_id][0, 0], ks[im.camera_id][1, 1], ks[im.camera_id][0, 2], ks[im.camera_id][1, 2]] for im in ims]
    wh = [[model.cameras[im.camera_id].width, model.cameras[im.camera_id].height] for im in ims]
    return Views(np.array([im.center() for im in ims], float).reshape(-1, 3),
                 np.array([im.R() for im in ims], float).reshape(-1, 3, 3),
                 np.array([im.tvec for im in ims], float).reshape(-1, 3),
                 np.array(k, float).reshape(-1, 4), np.array(wh, float).reshape(-1, 2))


def camera_box(centers: ArrayLike, margin_m: float = 1.0,
               pct: Sequence[float] = (1.0, 99.0)) -> tuple[np.ndarray, np.ndarray]:
    """相機活動範圍：x、z 的百分位範圍外擴 margin_m。回傳 (min_xz, max_xz)。"""
    c = np.asarray(centers, float).reshape(-1, 3)[:, [0, 2]]
    lo, hi = np.percentile(c, list(pct), axis=0)
    return lo - margin_m, hi + margin_m


def in_box(points: ArrayLike, box: tuple[ArrayLike, ArrayLike]) -> np.ndarray:
    """點的 x、z 是否在範圍內 (N,)。"""
    xz = np.asarray(points, float).reshape(-1, 3)[:, [0, 2]]
    inside: np.ndarray = np.all((xz >= np.asarray(box[0], float)) & (xz <= np.asarray(box[1], float)), axis=1)
    return inside


# ---------------------------------------------------------------- 代表位置
def _weighted_centers(xp: Any, p: Any, cams: Sequence[Any], max_dist: float) -> tuple[Any, Any, Any]:
    """一批點 (B, 3) 對全部相機：回傳（Σ w·C (B, 3), Σ w (B,), 看得到的相機數 (B,)）。

    xp = numpy 或 torch；cams = Views 的（centers, R, t, k, wh）。
    """
    c, R, t, k, wh = cams
    d2 = ((p[:, None, :] - c[None, :, :]) ** 2).sum(-1)
    x = xp.einsum("mij,bj->bmi", R, p) + t[None, :, :]
    z = x[..., 2]
    front = z > MIN_CAMERA_Z_M
    zs = xp.where(front, z, xp.ones_like(z))                     # 相機後方的點不採用，先避免除以 0
    u = k[:, 0] * x[..., 0] / zs + k[:, 2]
    v = k[:, 1] * x[..., 1] / zs + k[:, 3]
    seen = front & (u >= 0) & (u < wh[:, 0]) & (v >= 0) & (v < wh[:, 1]) & (d2 <= max_dist ** 2)
    near = xp.ones_like(d2) * MIN_WEIGHT_DIST_M ** 2
    w = xp.where(seen, 1.0 / xp.where(d2 > near, d2, near), xp.zeros_like(d2))
    return w @ c, w.sum(1), seen.sum(1)


def representative_positions(points: ArrayLike, plane: FloorPlane, views: Views, *,
                             max_dist_m: float = MAX_VIEW_DIST_M, min_camera_height_m: float = MIN_CAMERA_HEIGHT_M,
                             use_gpu: bool = True) -> tuple[np.ndarray, np.ndarray, bool]:
    """每個點的代表位置 (N, 3)、看得到它的照片數 (N,)、是否用 GPU。沒有照片看到的點，代表位置是 NaN。"""
    p = np.asarray(points, float).reshape(-1, 3)
    vs = views.subset(plane.height(views.centers) >= min_camera_height_m)
    total, weight, count = np.zeros((len(p), 3)), np.zeros(len(p)), np.zeros(len(p), np.int64)
    gpu = False
    if len(p) and len(vs):
        step = max(1, PAIRS_PER_CHUNK // len(vs))
        arrays = (vs.centers, vs.R, vs.t, vs.k, vs.wh)
        if use_gpu:
            try:
                import torch

                if torch.cuda.is_available():
                    on_gpu = [torch.as_tensor(np.ascontiguousarray(a), device="cuda") for a in arrays]
                    for i in range(0, len(p), step):
                        q = torch.as_tensor(p[i:i + step], device="cuda")
                        s, w, m = _weighted_centers(torch, q, on_gpu, max_dist_m)
                        total[i:i + step], weight[i:i + step] = s.cpu().numpy(), w.cpu().numpy()
                        count[i:i + step] = m.cpu().numpy()
                    gpu = True
            except Exception:  # GPU 不可用或記憶體不足 → CPU（算式相同）
                gpu = False
        if not gpu:
            for i in range(0, len(p), step):
                total[i:i + step], weight[i:i + step], count[i:i + step] = _weighted_centers(
                    np, p[i:i + step], arrays, max_dist_m)
    out = np.full((len(p), 3), np.nan)
    has = count > 0
    out[has] = total[has] / weight[has, None]
    return out, count, gpu


# ---------------------------------------------------------------- 壓平
def layer_depth(depth: ArrayLike, min_depth_m: float = MIN_DEPTH_M, layer_m: float = LAYER_M) -> np.ndarray:
    """原本的深度 → 移動後的深度：遞增，介於 min_depth_m 與 min_depth_m + layer_m 之間。"""
    x = np.asarray(depth, float) - min_depth_m
    return min_depth_m + layer_m * x / (x + layer_m)


def _rotations(quats: np.ndarray) -> np.ndarray:
    """四元數 (N, 4)（w x y z，未必正規化）→ 旋轉矩陣 (N, 3, 3)。"""
    q = np.asarray(quats, float)
    w, x, y, z = (q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)).T
    return np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y),
                     2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
                     2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1).reshape(-1, 3, 3)


def _quaternions(R: np.ndarray) -> np.ndarray:
    """旋轉矩陣 (N, 3, 3) → 四元數 (N, 4)（w x y z，w ≥ 0）。"""
    # [引用] Bar-Itzhack 2000：對稱矩陣 K 最大特徵值的特徵向量（同 core/geometry.py 的 R_to_qvec）
    K = np.zeros((len(R), 4, 4))
    K[:, 0, 0] = R[:, 0, 0] - R[:, 1, 1] - R[:, 2, 2]
    K[:, 1, 1] = R[:, 1, 1] - R[:, 0, 0] - R[:, 2, 2]
    K[:, 2, 2] = R[:, 2, 2] - R[:, 0, 0] - R[:, 1, 1]
    K[:, 3, 3] = R[:, 0, 0] + R[:, 1, 1] + R[:, 2, 2]
    K[:, 1, 0] = R[:, 1, 0] + R[:, 0, 1]
    K[:, 2, 0] = R[:, 2, 0] + R[:, 0, 2]
    K[:, 2, 1] = R[:, 2, 1] + R[:, 1, 2]
    K[:, 3, 0] = R[:, 2, 1] - R[:, 1, 2]
    K[:, 3, 1] = R[:, 0, 2] - R[:, 2, 0]
    K[:, 3, 2] = R[:, 1, 0] - R[:, 0, 1]
    _, vecs = np.linalg.eigh(K)                    # 只讀下三角；特徵值由小到大
    q = vecs[:, [3, 0, 1, 2], 3]
    return np.where(q[:, :1] < 0, -q, q)


def _spread(v: np.ndarray) -> dict[str, float]:
    return {"p50": float(np.median(v)), "p90": float(np.percentile(v, 90)), "max": float(v.max())}


def flatten_floor(g: Gaussians, plane: FloorPlane, views: Views, candidates: ArrayLike, *,
                  min_depth_m: float = MIN_DEPTH_M, slab_m: float = SLAB_M,
                  use_gpu: bool = True) -> tuple[Gaussians, np.ndarray, dict[str, Any]]:
    """把低於平面 min_depth_m 以上的高斯沿視線移回地板。

    candidates：可以移動的高斯 (N,) bool（呼叫者：裁切後保留、且在相機活動範圍內）。
    回傳（新的高斯, 移動的遮罩 (N,), info）。高斯的數量與順序不變；沒有移動任何點時回傳原本的 g。
    平面不可用（plane.problem）時不移動，info["reason"] 是原因。
    """
    moved = np.zeros(len(g), bool)
    info: dict[str, Any] = {"done": plane.ok, "reason": plane.problem, "n_moved": 0}
    if not plane.ok:
        return g, moved, info
    height = plane.height(g.means)
    moved = np.asarray(candidates, bool).reshape(-1) & (height < -min_depth_m)
    idx = np.flatnonzero(moved)
    if len(idx) == 0:
        return g, moved, info

    n = plane.normal()
    p, d = g.means[idx].astype(float), -height[idx]
    e = layer_depth(d, min_depth_m)
    c, n_views, gpu = representative_positions(p, plane, views, use_gpu=use_gpu)
    seen = n_views > 0
    u = np.tile(-n, (len(idx), 1))                                 # 沒有照片看到：直接往上
    t = np.ones(len(idx))
    if seen.any():
        h = plane.height(c[seen])
        u[seen] = (p[seen] - c[seen]) / (h + d[seen])[:, None]
        t[seen] = (h + e[seen]) / (h + d[seen])
    new_p = p - (d - e)[:, None] * u

    # 形狀：水平分量的長度 = cot(仰角)，超過上限時縮短
    side = u + n
    length = np.linalg.norm(side, axis=1)
    limit = 1.0 / np.tan(np.radians(MIN_ELEVATION_DEG))
    us = side * np.minimum(1.0, limit / np.maximum(length, 1e-12))[:, None] - n
    J = t[:, None, None] * (np.eye(3) + us[:, :, None] * n[None, None, :])
    # [引用] Zwicker 2001 / Kerbl 2023：共變異數經一次微分 J 轉換；Σ = A Aᵀ，A = R·diag(軸長)
    A = J @ (_rotations(g.quats[idx]) * np.exp(g.scales[idx].astype(float))[:, None, :])
    cov = A @ A.transpose(0, 2, 1) + slab_m ** 2 * np.outer(n, n)
    vals, vecs = np.linalg.eigh(cov)
    vecs[np.linalg.det(vecs) < 0, :, 0] *= -1.0                    # 反射 → 旋轉

    means, scales, quats = g.means.copy(), g.scales.copy(), g.quats.copy()
    means[idx] = new_p
    scales[idx] = 0.5 * np.log(np.maximum(vals, MIN_AXIS_M ** 2))
    quats[idx] = _quaternions(vecs)
    step = new_p - p
    info.update({"n_moved": len(idx), "n_unseen": int((~seen).sum()), "n_low_angle": int((length > limit).sum()),
                 "views_median": float(np.median(n_views)), "depth_m": _spread(d),
                 "shift_m": _spread(np.linalg.norm(step - (step @ n)[:, None] * n, axis=1)), "gpu": gpu})
    return replace(g, means=means, scales=scales, quats=quats), moved, info


# ---------------------------------------------------------------- 俯視深度
def floor_depth_map(g: Gaussians, plane: FloorPlane, box: tuple[ArrayLike, ArrayLike], *, cell: float = 0.2,
                    top_m: float = 0.08, bottom_m: float = 1.0,
                    bin_m: float = 0.04) -> tuple[np.ndarray, dict[str, Any]]:
    """俯視每格的地板表面低於平面多少公尺 (nz, nx)；沒有地板（破洞）= NaN。

    平面上方 top_m 到下方 bottom_m 的高斯，依深度每 bin_m 一層；每顆以俯視的大小 r（最大兩軸的幾何平均，上限 1 m）
    分到附近的格子，由上往下累積到一半被擋住（光學深度 ln 2）時的那一層中央，就是該格的深度。
    回傳（深度, info{origin_xz, nx, nz, cell_m}）；格子的排列同 core/room.py 的 floor_grid。
    """
    lo, hi = np.asarray(box[0], float), np.asarray(box[1], float)
    nx, nz = (max(1, int(np.ceil(v / cell - 1e-9))) for v in hi - lo)
    n_bins = max(1, round((top_m + bottom_m) / bin_m))
    height = plane.height(g.means)
    sel = (height <= top_m) & (height > -bottom_m)
    x, z = g.means[sel, 0].astype(float), g.means[sel, 2].astype(float)
    axes = np.sort(g.axis_lengths()[sel].astype(float), axis=1)
    r = np.minimum(np.sqrt(axes[:, 1] * axes[:, 2]), 1.0)
    reach = (2 * r / cell).astype(np.int64) + 1                       # 影響到旁邊幾格
    order = np.argsort(-reach, kind="stable")                         # 大的在前：每個位移只算前面一段
    x, z, r, reach = x[order], z[order], r[order], reach[order]
    alpha = g.alpha()[sel].astype(float)[order]
    layer = np.minimum(((top_m - height[sel][order]) / bin_m).astype(np.int64), n_bins - 1)
    j0, i0 = np.floor((x - lo[0]) / cell).astype(np.int64), np.floor((z - lo[1]) / cell).astype(np.int64)
    var = r ** 2 + cell ** 2 / 12                                     # 加上格子本身的大小（均勻分布的變異數）
    total = np.zeros(nz * nx * n_bins)
    r_max = int(reach[0]) if len(reach) else -1
    for di in range(-r_max, r_max + 1):
        for dj in range(-r_max, r_max + 1):
            m = int(np.count_nonzero(reach >= max(abs(di), abs(dj))))
            i, j = i0[:m] + di, j0[:m] + dj
            ok = (i >= 0) & (i < nz) & (j >= 0) & (j < nx)
            i, j = i[ok], j[ok]
            dist2 = (lo[0] + (j + 0.5) * cell - x[:m][ok]) ** 2 + (lo[1] + (i + 0.5) * cell - z[:m][ok]) ** 2
            total += np.bincount((i * nx + j) * n_bins + layer[:m][ok],
                                 weights=alpha[:m][ok] * np.exp(-0.5 * dist2 / var[:m][ok]), minlength=len(total))
    blocked = np.cumsum(total.reshape(nz, nx, n_bins), axis=2) > np.log(2.0)
    depth = np.where(blocked.any(2), (blocked.argmax(2) + 0.5) * bin_m - top_m, np.nan)
    return depth, {"origin_xz": [float(lo[0]), float(lo[1])], "nx": nx, "nz": nz, "cell_m": float(cell)}


def sunken_ratio(depth: ArrayLike, min_depth_m: float = 0.15) -> float:
    """低於平面 min_depth_m 以上的格數 ÷ 全部格數（破洞不算偏低，但算在全部格數內）。"""
    d = np.asarray(depth, float)
    return float(np.mean(d > min_depth_m)) if d.size else 0.0


def worst_spots(depth: ArrayLike, info: Mapping[str, Any], n: int = 3, *, min_depth_m: float = 0.15,
                block_m: float = 1.0, apart_m: float = 1.5) -> list[dict[str, float]]:
    """偏低最嚴重的幾處（x、z、depth_m）：每 block_m 見方取深度中位數，由深到淺，彼此至少相隔 apart_m。"""
    d = np.asarray(depth, float)
    size = max(1, round(block_m / info["cell_m"]))
    found: list[dict[str, float]] = []
    for i in range(0, d.shape[0], size):
        for j in range(0, d.shape[1], size):
            b = d[i:i + size, j:j + size]
            if np.isnan(b).mean() > 0.5 or (value := float(np.nanmedian(b))) <= min_depth_m:
                continue
            found.append({"x": info["origin_xz"][0] + (j + b.shape[1] / 2) * info["cell_m"],
                          "z": info["origin_xz"][1] + (i + b.shape[0] / 2) * info["cell_m"], "depth_m": value})
    out: list[dict[str, float]] = []
    for s in sorted(found, key=lambda v: -v["depth_m"]):
        if len(out) < n and all(np.hypot(s["x"] - o["x"], s["z"] - o["z"]) >= apart_m for o in out):
            out.append(s)
    return out
