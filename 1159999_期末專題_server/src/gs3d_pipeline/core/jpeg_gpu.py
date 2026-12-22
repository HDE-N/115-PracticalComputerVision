"""JPEG 批次解碼與清晰度量測：GPU（nvJPEG，經 torchvision）優先，GPU 不能用時改用 CPU（OpenCV）（M6a）。

錄影一次有數萬張 2048×1536 的影格（10 分鐘兩台約 36,000 張），ingest 的解碼檢查與 preprocess 的清晰度量測都用這裡：
- check_decode(datas, device)：每張是否能解碼與尺寸（灰階解碼，比彩色快）。
- measure_jpegs(datas, thumb_w, diff_w, device)：每張的 Laplacian 變異數（縮到寬 thumb_w 後計算）、平均亮度、
  過曝比例（≥ 250，全解析度）、給去重複用的寬 diff_w 灰階小圖。
GPU 與 CPU 回傳相同欄位；數值不會完全相同（解碼器、縮圖的插值不同）。
只用在錄影模式（照片模式仍用 core/capture.py，parity 不變）。

GPU 批次解碼失敗時（有一張壞掉，整批都會失敗）改成逐張解碼；GPU 逐張也失敗的影格改用 CPU（OpenCV）再試，
CPU 也失敗才算壞（避免 nvJPEG 不支援的 JPEG 變體被誤判成壞檔）。改用 CPU 的張數記在結果的 "cpu_retry"。
torch / torchvision / cv2 在函式內才 import（沒有 GPU 的環境也能 import 本模組）。

程式來源：
  ① torchvision.io.decode_jpeg（device="cuda" 時使用 NVIDIA nvJPEG；傳入清單時批次解碼）；
     PyTorch（torch.nn.functional.interpolate mode="area"、conv2d、pad mode="reflect"）；
     OpenCV（cv2.imdecode、cv2.resize INTER_AREA、cv2.Laplacian）；NumPy
     「Laplacian 變異數」清晰度指標：Pech-Pacheco et al., ICPR 2000（同 core/capture.py 的 measure_image）
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節；CPU 版的算法同 core/capture.py 的 measure_image）；
     M9c（2026-12-19，PLAN.md 第 5.25 節）：measure_jpeg_tiles（B0397 的 4 合 1 解碼一次、切格後逐格量測）
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

DEVICE_GPU = "cuda"
DEVICE_CPU = "cpu"
SAT_LEVEL = 250                    # 過曝：灰階 ≥ 250（同 core/capture.py）


def pick_device(prefer_gpu: bool = True) -> str:
    """有可用的 CUDA GPU 且 torchvision 可以 import 時用 GPU，否則 CPU。"""
    if not prefer_gpu:
        return DEVICE_CPU
    try:
        import torch
        import torchvision  # noqa: F401
    except ImportError:
        return DEVICE_CPU
    return DEVICE_GPU if torch.cuda.is_available() else DEVICE_CPU


def _thumb_size(h: int, w: int, tw: int) -> tuple[int, int]:
    return max(1, round(h * tw / w)), tw


# ================================================================ CPU（OpenCV）
def _cpu_gray(data: bytes) -> np.ndarray | None:
    import cv2

    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)  # [引用] OpenCV：JPEG 解碼為灰階


def _cpu_measure(gray: np.ndarray, thumb_w: int, diff_w: int) -> dict[str, Any]:
    import cv2

    h, w = gray.shape
    small = cv2.resize(gray, _thumb_size(h, w, thumb_w)[::-1], interpolation=cv2.INTER_AREA)  # [引用] OpenCV
    lap = cv2.Laplacian(small, cv2.CV_64F)  # [引用] OpenCV：Laplacian；變異數作為清晰度（Pech-Pacheco 2000）
    diff = cv2.resize(gray, _thumb_size(h, w, diff_w)[::-1], interpolation=cv2.INTER_AREA)
    return {"ok": True, "error": "", "width": w, "height": h, "lap_var": float(lap.var()),
            "mean": float(gray.mean()), "sat_ratio": float(np.count_nonzero(gray >= SAT_LEVEL)) / gray.size,
            "small": diff}


# ================================================================ GPU（torchvision nvJPEG）
def _gpu_decode(datas: Sequence[bytes]) -> list[Any]:
    """批次灰階解碼到 GPU；整批失敗時逐張解碼，壞的那張回傳例外訊息字串。"""
    import torch
    from torchvision.io import ImageReadMode, decode_jpeg

    if not datas:
        return []
    tensors = [torch.frombuffer(bytearray(d), dtype=torch.uint8) for d in datas]
    try:
        # [引用] torchvision.io.decode_jpeg：device="cuda" 時用 nvJPEG，清單輸入為批次解碼
        return list(decode_jpeg(tensors, mode=ImageReadMode.GRAY, device=DEVICE_GPU))
    except (RuntimeError, ValueError):
        out: list[Any] = []
        for t in tensors:
            try:
                out.append(decode_jpeg(t, mode=ImageReadMode.GRAY, device=DEVICE_GPU))
            except (RuntimeError, ValueError) as e:
                out.append(f"GPU 無法解碼：{str(e).splitlines()[0] if str(e) else type(e).__name__}")
        return out


def _gpu_measure(img: Any, thumb_w: int, diff_w: int) -> dict[str, Any]:
    import torch
    import torch.nn.functional as F

    h, w = int(img.shape[-2]), int(img.shape[-1])
    g = img.reshape(1, 1, h, w).float()
    mean = float(g.mean())
    sat = float((g >= SAT_LEVEL).float().mean())
    # 縮圖：面積平均（同 cv2.INTER_AREA 的做法），再四捨五入成 8 bit（cv2 在 uint8 縮圖上算 Laplacian）
    small = F.interpolate(g, size=_thumb_size(h, w, thumb_w), mode="area").round().clamp(0, 255)  # [引用] PyTorch
    # Laplacian（同 cv2.Laplacian ksize=1：[[0,1,0],[1,-4,1],[0,1,0]]，邊界 BORDER_REFLECT_101 = torch reflect）
    k = torch.tensor([[0.0, 1.0, 0.0], [1.0, -4.0, 1.0], [0.0, 1.0, 0.0]], device=g.device).reshape(1, 1, 3, 3)
    lap = F.conv2d(F.pad(small, (1, 1, 1, 1), mode="reflect"), k)  # [引用] PyTorch conv2d / pad
    diff = F.interpolate(g, size=_thumb_size(h, w, diff_w), mode="area").round().clamp(0, 255)
    return {"ok": True, "error": "", "width": w, "height": h,
            "lap_var": float(lap.double().var(unbiased=False)), "mean": mean, "sat_ratio": sat,
            "small": diff.reshape(diff.shape[-2], diff.shape[-1]).to(torch.uint8).cpu().numpy()}


# ================================================================ 對外
def _bad(msg: str) -> dict[str, Any]:
    return {"ok": False, "error": msg, "width": None, "height": None, "lap_var": None, "mean": None,
            "sat_ratio": None, "small": None}


def _cpu_size(data: bytes, gpu_error: str = "") -> dict[str, Any]:
    gray = _cpu_gray(data)
    if gray is None:
        msg = "OpenCV 無法解碼" + (f"（{gpu_error}）" if gpu_error else "")
        return {"ok": False, "error": msg, "width": None, "height": None, "cpu_retry": bool(gpu_error)}
    return {"ok": True, "error": "", "width": int(gray.shape[1]), "height": int(gray.shape[0]),
            "cpu_retry": bool(gpu_error)}


def check_decode(datas: Sequence[bytes], device: str) -> list[dict[str, Any]]:
    """每張是否能解碼與尺寸：[{ok, error, width, height, cpu_retry}]。"""
    if device != DEVICE_GPU:
        return [_cpu_size(d) for d in datas]
    out: list[dict[str, Any]] = []
    for d, img in zip(datas, _gpu_decode(datas), strict=True):
        if isinstance(img, str):
            out.append(_cpu_size(d, img))           # GPU 不能解的改用 CPU 再試
        else:
            out.append({"ok": True, "error": "", "width": int(img.shape[-1]), "height": int(img.shape[-2]),
                        "cpu_retry": False})
    return out


def _cpu_one(data: bytes, thumb_w: int, diff_w: int, gpu_error: str = "") -> dict[str, Any]:
    gray = _cpu_gray(data)
    if gray is None:
        return {**_bad("OpenCV 無法解碼" + (f"（{gpu_error}）" if gpu_error else "")), "cpu_retry": bool(gpu_error)}
    return {**_cpu_measure(gray, thumb_w, diff_w), "cpu_retry": bool(gpu_error)}


def measure_jpegs(datas: Sequence[bytes], thumb_w: int, diff_w: int, device: str) -> list[dict[str, Any]]:
    """每張的清晰度與曝光：[{ok, error, width, height, lap_var, mean, sat_ratio, small, cpu_retry}]。"""
    if device != DEVICE_GPU:
        return [_cpu_one(d, thumb_w, diff_w) for d in datas]
    import torch

    out: list[dict[str, Any]] = []
    with torch.no_grad():
        for d, img in zip(datas, _gpu_decode(datas), strict=True):
            if isinstance(img, str):
                out.append(_cpu_one(d, thumb_w, diff_w, img))   # GPU 不能解的改用 CPU 再試
            else:
                out.append({**_gpu_measure(img, thumb_w, diff_w), "cpu_retry": False})
    return out


Rect = tuple[int, int, int, int]


def _cpu_tiles(data: bytes, rects: Mapping[int, Rect], thumb_w: int, diff_w: int,
               gpu_error: str = "") -> dict[str, Any]:
    gray = _cpu_gray(data)
    if gray is None:
        return {"ok": False, "error": "OpenCV 無法解碼" + (f"（{gpu_error}）" if gpu_error else ""),
                "width": None, "height": None, "tiles": {}, "cpu_retry": bool(gpu_error)}
    tiles = {c: _cpu_measure(np.ascontiguousarray(gray[y:y + h, x:x + w]), thumb_w, diff_w)
             for c, (x, y, w, h) in rects.items()}
    return {"ok": True, "error": "", "width": int(gray.shape[1]), "height": int(gray.shape[0]), "tiles": tiles,
            "cpu_retry": bool(gpu_error)}


def measure_jpeg_tiles(datas: Sequence[bytes], rects: Mapping[int, Rect], thumb_w: int, diff_w: int,
                       device: str) -> list[dict[str, Any]]:
    """B0397 的 4 合 1（M9c）：每張解碼一次、依 rects 切格，每格的清晰度與曝光（算法同 measure_jpegs）。

    回傳 [{ok, error, width, height（整張）, tiles: {相機: {lap_var, mean, sat_ratio, small, …}}, cpu_retry}]。
    """
    if device != DEVICE_GPU:
        return [_cpu_tiles(d, rects, thumb_w, diff_w) for d in datas]
    import torch

    out: list[dict[str, Any]] = []
    with torch.no_grad():
        for d, img in zip(datas, _gpu_decode(datas), strict=True):
            if isinstance(img, str):
                out.append(_cpu_tiles(d, rects, thumb_w, diff_w, img))   # GPU 不能解的改用 CPU 再試
                continue
            g = img.reshape(int(img.shape[-2]), int(img.shape[-1]))
            tiles = {c: _gpu_measure(g[y:y + h, x:x + w].contiguous(), thumb_w, diff_w)
                     for c, (x, y, w, h) in rects.items()}
            out.append({"ok": True, "error": "", "width": int(g.shape[1]), "height": int(g.shape[0]),
                        "tiles": tiles, "cpu_retry": False})
    return out
