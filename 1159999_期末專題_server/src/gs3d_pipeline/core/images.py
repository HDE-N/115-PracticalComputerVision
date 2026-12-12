"""影像檔讀寫（支援中文路徑）。

cv2.imread / cv2.imwrite 在部分平台無法處理非 ASCII 路徑，因此以 NumPy 讀寫位元組、OpenCV 只做編解碼。

程式來源：
  ① OpenCV（opencv-python 4.11）cv2.imdecode、cv2.imencode；NumPy fromfile / tofile
  ② 移植自原資料夾 common/core/io_utils.py 的 imread、imwrite（2026-12-12，做法不變，只補型別；
     IOError 改寫為同義的 OSError）
  ③ 自行撰寫：無
"""

from __future__ import annotations

from pathlib import Path

import numpy as np


def imread(path: Path, flags: int | None = None) -> np.ndarray | None:
    """支援中文路徑的 cv2.imread（BGR uint8）。檔案為空或無法解碼時回傳 None；檔案不存在時丟出 FileNotFoundError。"""
    import cv2

    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    # [引用] OpenCV cv2.imdecode：由記憶體中的位元組解碼影像
    img: np.ndarray | None = cv2.imdecode(data, cv2.IMREAD_COLOR if flags is None else flags)
    return img


def imwrite(path: Path, image: np.ndarray) -> None:
    """支援中文路徑的 cv2.imwrite；格式依副檔名（沒有副檔名時用 PNG）。編碼失敗時丟出 OSError。"""
    import cv2

    # [引用] OpenCV cv2.imencode：依副檔名編碼成位元組
    ok, buf = cv2.imencode(Path(path).suffix or ".png", image)
    if not ok:
        raise OSError(f"影像編碼失敗：{path}")
    buf.tofile(str(path))
