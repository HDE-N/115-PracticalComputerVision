"""實驗比較用的純計算（train_sweep：各訓練設定組的物體區域比較）。

- nanmean(values)：忽略 None 與 NaN 的平均；沒有值時 None
- crop_gaussians(g, crop)：只留中心在場景 crop 方框內的高斯（同 cleanup 的裁切）
- color_fit(rgb, gt, mask)：遮罩內以最小平方法擬合 3×4 顏色仿射轉換，套用到整張（排除亮度 / 白平衡差異）
- mask_bbox(mask, pad)：遮罩的外框（外擴 pad 比例），對照圖裁切用
- scale_K(K, s)、downscale(img, s)：多尺度比較的相機內參與實拍（K 等比例縮放；實拍以面積平均縮小）

程式來源：
  ① NumPy（np.linalg.lstsq、np.nanmean）；OpenCV（opencv-python 4.11）cv2.resize（INTER_AREA）
     多尺度測試的做法參考 Mip-Splatting（Yu et al., CVPR 2024）：以縮小的影像測試（只參考做法，未複製程式）
  ② 移植自原資料夾 tools/train_sweep.py（2026-12-13，計算不變）：nanmean、crop_gaussians、color_fit、mask_bbox；
     main() 中多尺度的 K 縮放與實拍縮小拆成 scale_K、downscale；core/gs_ply.py（Gaussians）
  ③ 自行撰寫（原資料夾撰寫）：上述函式
"""

from __future__ import annotations

import warnings
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np

from gs3d_pipeline.core.gs_ply import Gaussians


def nanmean(values: Iterable[float | None]) -> float | None:
    """忽略 None 與 NaN 的平均；全部是 None / NaN 時回傳 None。"""
    a = np.array([x for x in values if x is not None], float)
    if a.size == 0:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # 全部是 NaN 時 np.nanmean 會警告
        m = float(np.nanmean(a))
    return None if np.isnan(m) else m


def crop_gaussians(g: Gaussians, crop: Mapping[str, Any] | None) -> Gaussians:
    """只留中心在場景 crop 方框內的高斯（同 cleanup 的裁切）；crop 為空時原樣回傳。"""
    if not crop:
        return g
    lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
    return g.subset(np.all((g.means >= lo) & (g.means <= hi), 1))


def color_fit(rgb: np.ndarray, gt: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """遮罩內以最小平方法擬合 3×4 顏色仿射轉換（rgb → gt），套用到整張後裁到 0–1。

    排除整體亮度 / 白平衡差異（例：bilagrid 的 PLY 是「中性」顏色，實拍每張的曝光不同），只比較結構與細節。
    遮罩內少於 100 個像素時不校正，原樣回傳。
    """
    if mask.sum() < 100:
        return rgb
    x = rgb[mask].astype(np.float64)
    x1 = np.hstack([x, np.ones((len(x), 1))])
    # [引用] NumPy np.linalg.lstsq：線性最小平方
    A, *_ = np.linalg.lstsq(x1, gt[mask].astype(np.float64), rcond=None)    # (4, 3)
    out = rgb.reshape(-1, 3).astype(np.float64) @ A[:3] + A[3]
    res: np.ndarray = np.clip(out.reshape(rgb.shape), 0.0, 1.0).astype(np.float32)
    return res


def mask_bbox(mask: np.ndarray, pad: float = 0.15) -> tuple[int, int, int, int]:
    """遮罩的外框 (y0, y1, x0, x1)，四邊各外擴 pad × 外框邊長；遮罩是空的時回傳整張。"""
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return 0, h, 0, w
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
    py, px = int((y1 - y0) * pad), int((x1 - x0) * pad)
    return max(0, y0 - py), min(h, y1 + py), max(0, x0 - px), min(w, x1 + px)


def scale_K(K: np.ndarray, s: float) -> np.ndarray:
    """影像縮小為 s 倍時的內參：K' = diag(s, s, 1)·K（COLMAP 像素座標以左上角為原點）。"""
    out: np.ndarray = np.diag([s, s, 1.0]) @ K
    return out


def downscale(img: np.ndarray, s: float) -> np.ndarray:
    """影像縮小為 s 倍（寬高各自四捨五入，至少 1 像素），以面積平均（INTER_AREA）。"""
    import cv2

    size = (max(1, round(img.shape[1] * s)), max(1, round(img.shape[0] * s)))
    # [引用] OpenCV cv2.resize INTER_AREA：縮小時以面積平均（同 Mip-Splatting 論文以縮小的影像做多尺度測試）
    out: np.ndarray = cv2.resize(img, size, interpolation=cv2.INTER_AREA)
    return out
