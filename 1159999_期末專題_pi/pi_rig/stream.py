"""單一串流（PLAN.md 第 2.1 節）：同一時間只有一個連線送影格，新的連線接手，舊的在下一個影格就結束。

- 每次連線向 StreamHub 拿一個新序號（claim），只有最新序號的產生器會繼續送影格；
  重新整理或開第二個分頁時，舊連線的產生器結束、回應關閉，不會留下佔用資源的連線。
- 用戶端斷線時，網頁伺服器寫入失敗並關閉產生器（finally 照樣執行），開著的連線數會正確減少。
- 預覽在伺服器端合成：B0397 的 4 合 1 影格縮小解碼後切成 4 格，依顯示旋轉轉正排成 2×2，畫出清晰度計算的中央框。

程式來源：
  ① OpenCV（rectangle、putText、imencode）、numpy；MJPEG over HTTP（multipart/x-mixed-replace）
  ② 串流的回應格式同原資料夾 S1/cam_web.py；split_tiles、rotate 來自 pi_rig.quadcam
  ③ 自行撰寫：StreamHub（序號接手、連線數）、compose_quad

P5a（2026-12-18）：compose_preview（USB 兩台並排）改成 compose_quad（B0397 的 4 格）。
P5b（2026-12-18）：compose_quad 加 box 參數（檔案頁的縮圖共用，不畫中央框）。
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence

import cv2
import numpy as np

from pi_rig.quadcam import QUAD_RX, rotate, split_tiles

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


def _label(img: np.ndarray, text: str) -> None:
    cv2.putText(img, text, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4)
    cv2.putText(img, text, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)


def compose_quad(img: np.ndarray | None, tiles: Mapping[int, Sequence[int]], rotation: Mapping[int, int],
                 labels: Mapping[int, str], tile: tuple[int, int], quality: int = 75,
                 box: bool = True) -> bytes | None:
    """B0397 的縮小 4 合 1 影像 → 預覽 JPEG（PLAN.md 第 10.12 節；檔案頁的縮圖也用，第 10.13 節）。

    4 格依 RX 編號排成 2×2（RX0 RX1 / RX2 RX3）；每格依顯示旋轉轉正，放在正方形格子中央（不縮放，旁邊黑底）；
    box=True 時畫出清晰度計算的中央框（轉正後的框，與 image_stats 的範圍相同）；標上 labels。
    img 為 None（還沒有影格）時每格顯示灰底。tile = 縮小後每格的 (寬, 高)。
    """
    w, h = tile
    parts = split_tiles(img, tiles) if img is not None else {}
    side = max([w, h, *(max(p.shape[:2]) for p in parts.values())])
    cells = []
    for rx in QUAD_RX:
        cell = np.zeros((side, side, 3), np.uint8)
        t = parts.get(rx)
        if t is None:
            t = np.full((h, w, 3), 64, np.uint8)
            cv2.putText(t, "no frame", (w // 2 - 60, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
        t = np.ascontiguousarray(rotate(t, int(rotation.get(rx, 0))))
        th, tw = t.shape[:2]
        if box:
            cv2.rectangle(t, (tw // 4, th // 4), (3 * tw // 4, 3 * th // 4), (0, 220, 255), 1)
        y0, x0 = (side - th) // 2, (side - tw) // 2
        cell[y0:y0 + th, x0:x0 + tw] = t
        _label(cell, labels.get(rx, f"RX{rx}"))
        cells.append(cell)
    vsep = np.full((side, 4, 3), 255, np.uint8)
    rows = [np.hstack([cells[0], vsep, cells[1]]), np.hstack([cells[2], vsep, cells[3]])]
    out = np.vstack([rows[0], np.full((4, rows[0].shape[1], 3), 255, np.uint8), rows[1]])
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, int(quality)])
    return buf.tobytes() if ok else None
