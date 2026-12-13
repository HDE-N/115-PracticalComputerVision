"""相機：背景執行緒持續讀取 MJPEG 原始資料（不解碼）、V4L2 控制項、JPEG 檢查、縮小解碼與影像統計。

- OpenCV V4L2，`CAP_PROP_CONVERT_RGB = 0` 取得相機輸出的 JPEG bytes；後端不支援時以品質 95 重新壓縮並標記 raw=False。
- 控制項以 `v4l2-ctl` 子行程設定與讀回（OpenCV 的屬性對這台相機不可靠），開始串流之後再套用。
- 超過 reconnect_after_s 沒有新影格就重新開啟。
- 每張影格另記 V4L2 緩衝的時間戳（`CAP_PROP_POS_MSEC`，錄影的時鐘候選，PLAN.md 第 8.4 節）。
- 錄影（P3）以 subscribe() 登記回呼：每張有效影格都會送到回呼（不經過 ring，所以不會漏）；回呼不可等待。

程式來源：
  ① OpenCV（VideoCapture CAP_V4L2、CAP_PROP_POS_MSEC、imdecode IMREAD_REDUCED_COLOR_*、Laplacian、imencode）、numpy；
     v4l2-ctl（v4l-utils）：`-d <dev> -c name=value`、`-d <dev> -C name1,name2`
  ② 移植自原資料夾 common/pi_common.py：Camera、v4l2_set、v4l2_get、is_valid_jpeg、decode_reduced、sharpness；
     image_stats 移植自 S1/cam_web.py（算法同 S1/set_controls.py 掃描）
  ③ 自行撰寫：每秒 fps、set_controls / get_controls 方法（自動調整與網頁共用，測試時可用假相機替換）、info()、
     緩衝時間、subscribe / unsubscribe、recent
"""

from __future__ import annotations

import collections
import os
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

import cv2
import numpy as np

from pi_rig.system import run_cmd


class Frame(NamedTuple):
    t_mono: float      # 讀到影格時的 time.monotonic()
    t_wall: float      # 讀到影格時的 time.time()
    data: bytes        # 相機輸出的 JPEG bytes
    raw: bool          # True = 原始 MJPEG；False = 後端已解碼，重新壓縮
    t_buf: float = 0.0  # V4L2 緩衝的時間戳（秒；uvcvideo 預設是 CLOCK_MONOTONIC）；讀不到時 0


def now_iso() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


# ---------------------------------------------------------------- V4L2 控制項
def v4l2_set(device: str, controls: dict[str, Any]) -> list[str]:
    """依序設定控制項（順序很重要：先關自動，再設數值），回傳錯誤訊息列表。"""
    errors = []
    for name, value in controls.items():
        if value is None:
            continue
        code, out = run_cmd(["v4l2-ctl", "-d", device, "-c", f"{name}={int(value)}"])
        if code != 0:
            errors.append(f"{name}={value}: {out}")
    return errors


def v4l2_get(device: str, names: list[str]) -> dict[str, int]:
    """讀回控制項目前的值 {name: int}；讀不到的不列入。"""
    vals: dict[str, int] = {}
    if not names:
        return vals
    _, out = run_cmd(["v4l2-ctl", "-d", device, "-C", ",".join(names)])
    for line in out.splitlines():
        m = re.match(r"\s*(\w+):\s*(-?\d+)", line)
        if m:
            vals[m.group(1)] = int(m.group(2))
    return vals


# ---------------------------------------------------------------- JPEG 與影像統計
def is_valid_jpeg(data: bytes) -> bool:
    """MJPEG 影格完整性：開頭 SOI（FFD8），後半段有 EOI（FFD9；這批相機會在 EOI 後補 0）。"""
    if len(data) < 1024 or data[:2] != b"\xff\xd8":
        return False
    return data.rfind(b"\xff\xd9") > len(data) // 2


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


# ---------------------------------------------------------------- 相機執行緒
class Camera(threading.Thread):
    """以 OpenCV V4L2 讀取 MJPEG 原始資料，保留最近幾張影格。"""

    def __init__(self, cam_id: int, device: str, stream: dict[str, Any], name: str = "",
                 ring_size: int = 6, reconnect_after_s: float = 2.0):
        super().__init__(daemon=True, name=f"cam{cam_id}")
        self.cam_id = cam_id
        self.device = device
        self.cam_name = name
        self.stream = stream
        self.reconnect_after_s = reconnect_after_s
        self.ring: collections.deque[Frame] = collections.deque(maxlen=ring_size)
        self.cond = threading.Condition()
        self.cap: Any = None
        self.running = True
        self.frames = 0
        self.invalid = 0
        self.reconnects = 0
        self.disconnect_events: list[str] = []
        self.last_frame_mono = 0.0
        self.opened_size: tuple[int, int] | None = None
        self._times: collections.deque[float] = collections.deque(maxlen=61)   # 最近的影格時間（算 fps）
        self._subs: list[Callable[[Frame], None]] = []                          # 錄影的回呼

    # -- 開啟 / 關閉
    def open(self) -> bool:
        cap = cv2.VideoCapture(os.path.realpath(self.device), cv2.CAP_V4L2)
        if not cap.isOpened():
            return False
        s = self.stream
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*s.get("fourcc", "MJPG")))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(s["width"]))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(s["height"]))
        cap.set(cv2.CAP_PROP_FPS, int(s.get("fps", 30)))
        # [引用] OpenCV CAP_PROP_CONVERT_RGB = 0：V4L2 後端直接回傳 MJPEG 位元組，不解碼
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
        self.opened_size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        self.cap = cap
        return True

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def stop(self) -> None:
        self.running = False

    # -- 讀取迴圈
    @staticmethod
    def _to_bytes(frame: Any) -> tuple[bytes | None, bool]:
        if frame is None:
            return None, False
        if frame.ndim == 1 or (frame.ndim == 2 and frame.shape[0] == 1):
            return frame.reshape(-1).tobytes(), True
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        return (buf.tobytes(), False) if ok else (None, False)

    def run(self) -> None:
        if self.cap is None and not self.open():
            self.disconnect_events.append(f"{now_iso()} 無法開啟 {self.device}")
        while self.running:
            if self.cap is None:
                time.sleep(0.5)
                if self.open():
                    self.reconnects += 1
                continue
            ok, frame = self.cap.read()
            t = time.monotonic()
            if ok:
                data, raw = self._to_bytes(frame)
                if data is not None and is_valid_jpeg(data):
                    # [引用] OpenCV V4L2 後端：CAP_PROP_POS_MSEC 回傳最近一次取得的 V4L2 緩衝的 timestamp（ms）
                    f = Frame(t, time.time(), data, raw, self._buffer_time())
                    with self.cond:
                        self.ring.append(f)
                        self.frames += 1
                        self.last_frame_mono = t
                        self._times.append(t)
                        self.cond.notify_all()
                        subs = list(self._subs)
                    for fn in subs:
                        fn(f)
                    continue
                self.invalid += 1
            if self.last_frame_mono and t - self.last_frame_mono > self.reconnect_after_s:
                self.disconnect_events.append(f"{now_iso()} 超過 {self.reconnect_after_s}s 沒有影格，重新開啟")
                self.close()
                self.last_frame_mono = time.monotonic()
            elif not ok:
                time.sleep(0.01)
        self.close()

    def _buffer_time(self) -> float:
        try:
            ms = float(self.cap.get(cv2.CAP_PROP_POS_MSEC))
        except (cv2.error, TypeError, ValueError):
            return 0.0
        return ms / 1000.0 if ms > 0 else 0.0

    # -- 錄影的回呼
    def subscribe(self, fn: Callable[[Frame], None]) -> None:
        with self.cond:
            self._subs.append(fn)

    def unsubscribe(self, fn: Callable[[Frame], None]) -> None:
        with self.cond:
            if fn in self._subs:
                self._subs.remove(fn)

    # -- 取影格
    def latest(self) -> Frame | None:
        with self.cond:
            return self.ring[-1] if self.ring else None

    def recent(self) -> list[Frame]:
        """ring 裡的影格（舊到新；錄影開始時判斷時鐘用）。"""
        with self.cond:
            return list(self.ring)

    def frames_after(self, t_mono: float, n: int, timeout: float) -> list[Frame]:
        """等待時間戳晚於 t_mono 的 n 張影格（逾時則回傳目前已收到的）。"""
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                got = [f for f in self.ring if f.t_mono > t_mono]
                if len(got) >= n:
                    return got[:n]
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return got
                self.cond.wait(remaining)

    def wait_first_frame(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.latest() is not None:
                return True
            time.sleep(0.05)
        return False

    def fps(self) -> float:
        """最近約 2 秒的實際 fps；超過 1 秒沒有新影格時為 0。"""
        with self.cond:
            ts = list(self._times)
        if len(ts) < 2 or time.monotonic() - ts[-1] > 1.0:
            return 0.0
        ts = [t for t in ts if t >= ts[-1] - 2.0]
        return round((len(ts) - 1) / (ts[-1] - ts[0]), 1) if len(ts) >= 2 and ts[-1] > ts[0] else 0.0

    # -- 控制項
    def set_controls(self, controls: dict[str, Any]) -> list[str]:
        return v4l2_set(self.device, controls)

    def get_controls(self, names: list[str]) -> dict[str, int]:
        return v4l2_get(self.device, names)

    def info(self) -> dict[str, Any]:
        f = self.latest()
        return {"id": self.cam_id, "name": self.cam_name, "device": self.device,
                "size": list(self.opened_size) if self.opened_size else None, "fps": self.fps(),
                "frames": self.frames, "invalid": self.invalid, "reconnects": self.reconnects,
                "raw_mjpeg": f.raw if f else None, "buffer_time": bool(f and f.t_buf > 0),
                "disconnects": self.disconnect_events[-3:]}


def open_cameras(cfg: dict[str, Any]) -> list[Camera]:
    """依 pi.yaml 開啟所有相機並啟動讀取執行緒；裝置不存在或無法開啟時關閉已開的相機後丟出錯誤。"""
    cc = cfg["camera"]
    cams: list[Camera] = []
    try:
        for c in cfg["cameras"]:
            if not Path(c["device"]).exists():
                raise FileNotFoundError(f"cam{c['id']} 裝置不存在：{c['device']}（檢查 USB 是否插好、插孔是否正確）")
            cam = Camera(int(c["id"]), c["device"], cfg["stream"], c.get("name", ""),
                         int(cc["ring_size"]), float(cc["reconnect_after_s"]))
            if not cam.open():
                raise RuntimeError(f"cam{c['id']} 無法開啟：{c['device']}（是否有其他程式正在使用相機？）")
            cam.start()
            cams.append(cam)
    except Exception:
        stop_cameras(cams)
        raise
    return cams


def stop_cameras(cams: list[Any]) -> None:
    for c in cams:
        c.stop()
    for c in cams:
        c.join(timeout=2.0)
