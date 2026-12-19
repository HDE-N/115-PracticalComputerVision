"""共用的影格型別與影像函式：Frame、now_iso、JPEG 縮小解碼、清晰度與影像統計。

- Frame：相機來源（quadcam.QuadCamera）送出的一張影格；t_buf 是感光元件時間（B0397 的 SensorTimestamp，秒）。
- decode_reduced：JPEG 解碼時直接縮小（預覽、統計、縮圖、角點數）。
- image_stats：亮度、過曝比例、中央清晰度（自動調整、狀態列）。

程式來源：
  ① OpenCV（imdecode IMREAD_REDUCED_COLOR_*、Laplacian、cvtColor）、numpy
  ② 移植自原資料夾 common/pi_common.py：decode_reduced、sharpness；image_stats 移植自 S1/cam_web.py
     （算法同 S1/set_controls.py 掃描）
  ③ 自行撰寫：Frame、now_iso
P5d（2026-12-19）：刪除 USB 相機的程式（Camera、open_cameras、stop_cameras、v4l2_set / v4l2_get、is_valid_jpeg；
  PLAN.md 第 10.15 節），只留共用的影格型別與影像函式。
"""

from __future__ import annotations

from datetime import datetime
from typing import NamedTuple

import cv2
import numpy as np


class Frame(NamedTuple):
    t_mono: float      # 收到影格時的 time.monotonic()
    t_wall: float      # 收到影格時的 time.time()
    data: bytes        # 編碼器輸出的 JPEG bytes
    raw: bool          # True = 相機來源輸出的原始 JPEG（不重新壓縮）
    t_buf: float = 0.0  # 感光元件時間（秒，和 time.monotonic() 同一個時鐘；B0397 的 SensorTimestamp）；沒有時 0


def now_iso() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


# ---------------------------------------------------------------- JPEG 與影像統計
REDUCE_FLAGS = {1: cv2.IMREAD_COLOR, 2: cv2.IMREAD_REDUCED_COLOR_2,
                4: cv2.IMREAD_REDUCED_COLOR_4, 8: cv2.IMREAD_REDUCED_COLOR_8}


def decode_reduced(data: bytes, factor: int = 4) -> np.ndarray | None:
    """快速解碼成 1/factor 尺寸（1、2、4、8）；預覽與清晰度檢查用。"""
    # [引用] OpenCV imdecode IMREAD_REDUCED_COLOR_*：JPEG 解碼時直接縮小（DCT 縮放），比完整解碼再縮小快
    return cv2.imdecode(np.frombuffer(data, np.uint8), REDUCE_FLAGS[factor])


def sharpness(img: np.ndarray) -> float:
    """中央區域（寬高各一半）的 Laplacian 變異數：越大越清晰。"""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = g.shape
    roi = g[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
    # [引用] 變異數 of Laplacian（Pech-Pacheco et al., ICPR 2000）：常用的對焦清晰度指標
    return float(cv2.Laplacian(roi, cv2.CV_64F).var())


def image_stats(img: np.ndarray) -> dict[str, float]:
    """亮度（平均）、過曝比例（任一通道 >= 250，%）、中央清晰度；用 1/2 尺寸解碼的影像（同原版）。"""
    return {"brightness": round(float(img.mean()), 1),
            "saturated_pct": round(float((img.max(axis=2) >= 250).mean()) * 100, 2),
            "sharpness": round(sharpness(img), 1)}
