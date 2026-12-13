"""單一串流（PLAN.md 第 2.1 節）：同一時間只有一個連線送影格，新的連線接手，舊的在下一個影格就結束。

- 每次連線向 StreamHub 拿一個新序號（claim），只有最新序號的產生器會繼續送影格；
  重新整理或開第二個分頁時，舊連線的產生器結束、回應關閉，不會留下佔用資源的連線。
- 用戶端斷線時，網頁伺服器寫入失敗並關閉產生器（finally 照樣執行），開著的連線數會正確減少。
- 預覽在伺服器端合成：兩台各取最新影格，縮小解碼後並排（中間 4 px 分隔），畫出清晰度計算的中央框。

程式來源：
  ① OpenCV（resize、rectangle、putText、imencode）、numpy；MJPEG over HTTP（multipart/x-mixed-replace）
  ② 串流的回應格式同原資料夾 S1/cam_web.py
  ③ 自行撰寫：StreamHub（序號接手、連線數）、compose_preview
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator

import cv2
import numpy as np

BOUNDARY = "frame"
MIMETYPE = f"multipart/x-mixed-replace; boundary={BOUNDARY}"


def mjpeg_part(jpg: bytes) -> bytes:
    # [引用] MJPEG over HTTP：multipart/x-mixed-replace，每個部分是一張 JPEG
    return (f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpg)}\r\n\r\n".encode()
            + jpg + b"\r\n")


class StreamHub:
    """只允許一個串流：claim() 給新序號並記下分頁代號；舊序號的產生器在下一個影格結束。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._tab: str | None = None
        self._open = 0

    def claim(self, tab: str) -> int:
        with self._lock:
            self._seq += 1
            self._tab = tab
            return self._seq

    def is_current(self, sid: int) -> bool:
        with self._lock:
            return sid == self._seq

    @property
    def tab(self) -> str | None:
        with self._lock:
            return self._tab

    @property
    def open_count(self) -> int:
        with self._lock:
            return self._open

    def frames(self, sid: int, render: Callable[[], bytes | None], fps: float | Callable[[], float],
               stopping: Callable[[], bool], sleep: Callable[[float], None] = time.sleep) -> Iterator[bytes]:
        """串流的產生器：每 1/fps 秒送一張 render() 的 JPEG，直到被接手、程式結束或用戶端斷線。

        fps 可以是函式：每張都重新讀取（錄影中降到 record.preview_fps）。
        """
        with self._lock:
            self._open += 1
        try:
            while self.is_current(sid) and not stopping():
                t0 = time.monotonic()
                period = 1.0 / max(float(fps() if callable(fps) else fps), 0.1)
                jpg = render()
                if jpg:
                    yield mjpeg_part(jpg)
                sleep(max(0.0, period - (time.monotonic() - t0)))
        finally:
            with self._lock:
                self._open -= 1


def compose_preview(images: list[np.ndarray | None], labels: list[str], tile: tuple[int, int],
                    quality: int = 75) -> bytes | None:
    """把各相機的縮小影像並排成一張 JPEG；沒有影像的位置顯示灰底。tile = 每格 (寬, 高)。"""
    w, h = tile
    tiles = []
    for img, lab in zip(images, labels, strict=True):
        if img is None:
            t = np.full((h, w, 3), 64, np.uint8)
            cv2.putText(t, "no frame", (w // 2 - 60, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
        else:
            t = img if img.shape[:2] == (h, w) else cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA)
            t = np.ascontiguousarray(t)
        cv2.rectangle(t, (w // 4, h // 4), (3 * w // 4, 3 * h // 4), (0, 220, 255), 1)   # 清晰度計算的中央區域
        cv2.putText(t, lab, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
        cv2.putText(t, lab, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        tiles.append(t)
    if not tiles:
        return None
    sep = np.full((h, 4, 3), 255, np.uint8)
    row = tiles[0]
    for t in tiles[1:]:
        row = np.hstack([row, sep, t])
    ok, buf = cv2.imencode(".jpg", row, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return buf.tobytes() if ok else None
