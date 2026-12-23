"""B0397 四鏡頭相機（PLAN.md 第 10.4、10.12 節）：picamera2 取 4 合 1 畫面、JpegEncoder 編碼，介面同 cameras.Camera。

- 設定：感光元件模式 = 4 合 1 畫面（4056×3040 12-bit），FrameDurationLimits 固定（100 ms，HAT 減半後實際 5 fps），
  main 串流 YUV420 全解析度，picamera2 JpegEncoder（軟體、多執行緒）編碼；mjpeg 硬體編碼器寬度上限 1920，不能用。
- 色彩格式：sYCC（亮度 0–255、BT.601，同 JPEG 的規定）。影片設定的預設是 Rec709（亮度 16–235），JpegEncoder 不轉換就存成
  JPEG，白色會變灰（PLAN.md 第 11.1 節）。設定後讀回相機實際採用的格式，不是 sYCC 時記一個事件。
- 啟動：i2cset 把 HAT 設成 4 合 1 → 啟動 → first_frame_wait_s 秒沒有影格就停止再啟動，最多 start_tries 次
  （fps 高時 HAT 啟動容易逾時，picamera2 不會自己重新啟動；2026-12-18 實測）。
- 執行中：監看執行緒每 0.5 秒檢查，超過 camera.reconnect_after_s 沒有影格就重新啟動（次數記在 info）。
- 時間戳：picamera2 編碼器給 Output 的 timestamp 是「SensorTimestamp / 1000 − 第一張」
  （微秒，原始碼 Encoder._timestamp）。
  post_callback 記下啟動後第一張的 SensorTimestamp，相加 = 每張的感光元件時間（Frame.t_buf，秒），
  再以此對回每張的 metadata（metadata_for）。start_recording 先啟動編碼器再啟動相機，兩者的第一張是同一張；
  picamera2 的 process_requests 對每張先呼叫 post_callback 再交給編碼器（原始碼，2026-12-18），
  所以第一張的時間一定先記下。
- 控制項：libcamera 的名稱；set_controls 記下所有設定過的值，重新啟動後重新套用。
  readback 讀最新影格的 metadata；wait_controls 等到 metadata 顯示新值（控制項要幾張影格後才生效）。
- 格：cam0–cam3 = RX0–RX3；quadcam.tiles 記每個 RX 在 4 合 1 的位置 [列, 行]，每格是畫面的 1/4。

純函式（i2cset_args、tile_rect、split_tiles、rotate、controls_mismatch、start_with_retry）可在伺服器測試；
QuadCamera 的 picamera2 由 backend 傳入（測試用假的 picamera2）。

程式來源：
  ① picamera2（Picamera2、create_video_configuration 的 sensor / controls、post_callback、start_recording、
     encoders.JpegEncoder、outputs.Output.outputframe；時間戳算法讀其原始碼 encoders/encoder.py 的 _timestamp，
     main 分支，2026-12-18）、libcamera 控制項（FrameDurationLimits、AeEnable、ExposureTime、AnalogueGain、
     AwbEnable、ColourGains、Sharpness；metadata 的 SensorTimestamp）；i2c-tools 的 i2cset；
     Arducam CamArray 文件（HAT 模式 0x00 = 4 合 1）；OpenCV rotate；
     色彩格式讀 picamera2 的 picamera2.py（create_video_configuration 的 colour_space、camera_configuration）、
     encoders/jpeg_encoder.py 與 libcamera 的 color_space.cpp、py_color_space.cpp（main 分支，2026-12-23）
  ② start_with_retry、i2cset 的參數同 tools/b0397_lib.py（P4）；Frame、now_iso 來自 pi_rig.cameras；
     fps() 的算法同 pi_rig.cameras.Camera；run_cmd 來自 pi_rig.system
  ③ 自行撰寫：QuadCamera（重新啟動、時間戳與 metadata 對應、wait_controls）、tile_rect、split_tiles、controls_mismatch
P6（2026-12-23）：指定色彩格式 sYCC，讀回並記在 info()（PLAN.md 第 11.1 節）。
"""

from __future__ import annotations

import collections
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

import cv2
import numpy as np

from pi_rig.cameras import Frame, now_iso
from pi_rig.config import QUAD_RX
from pi_rig.system import run_cmd

HAT_ADDR = 0x24
HAT_REG = 0x24
HAT_ALL = 0x00                       # 4 合 1
MODEL = "B0397"
COLOUR_SPACE = "sYCC"                # 要求的色彩格式：亮度 0–255、BT.601（JPEG 的規定）
# 網頁可手動設定的控制項與範圍（曝光上限 = 影格時間，見 QuadCamera.control_range）
GAIN_RANGE = (1.0, 16.0)
EXPOSURE_MIN_US = 100
READBACK_KEYS = ("ExposureTime", "AnalogueGain", "ColourGains", "Lux", "ColourTemperature")
NUMERIC_TOL = 0.02                   # 讀回值與設定值的容許相對差（曝光依感光元件的行時間量化，例：10000 → 9976）
MD_HISTORY = 64                      # 保留最近幾張影格的 metadata（以感光元件時間對應）

Rect = tuple[int, int, int, int]


# ---------------------------------------------------------------- 純函式
def i2cset_args(bus: int, value: int = HAT_ALL) -> list[str]:
    # [引用] Arducam CamArray 文件：i2cset -y <bus> 0x24 0x24 <模式>（同 tools/b0397_lib.i2cset_args）
    return ["i2cset", "-y", str(int(bus)), f"0x{HAT_ADDR:02x}", f"0x{HAT_REG:02x}", f"0x{int(value):02x}"]


def tile_size(frame_size: tuple[int, int] | list[int]) -> tuple[int, int]:
    w, h = (int(v) for v in frame_size)
    return w // 2, h // 2


def tile_rect(pos: tuple[int, int] | list[int], frame_size: tuple[int, int] | list[int]) -> Rect:
    """4 合 1 畫面中第 r 列第 c 行的格 → (x, y, 寬, 高)。"""
    tw, th = tile_size(frame_size)
    r, c = (int(v) for v in pos)
    return c * tw, r * th, tw, th


def split_tiles(img: np.ndarray, tiles: Mapping[int, tuple[int, int] | list[int]]) -> dict[int, np.ndarray]:
    """4 合 1 影像（任意縮小比例）→ {RX: 該格影像（view，不複製）}。"""
    h, w = img.shape[:2]
    out = {}
    for rx, pos in tiles.items():
        x, y, tw, th = tile_rect(pos, (w, h))
        out[int(rx)] = img[y:y + th, x:x + tw]
    return out


_ROTATE = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}


def rotate(img: np.ndarray, deg: int) -> np.ndarray:
    """順時針旋轉 0 / 90 / 180 / 270 度（只用於顯示）。"""
    if int(deg) % 360 == 0:
        return img
    return cv2.rotate(img, _ROTATE[int(deg) % 360])


def controls_mismatch(wanted: Mapping[str, Any], got: Mapping[str, Any], tol: float = NUMERIC_TOL) -> list[str]:
    """讀回值和設定值不同的項目（只比 ExposureTime、AnalogueGain、ColourGains；相對差 > tol）。"""
    out = []
    for k in ("ExposureTime", "AnalogueGain", "ColourGains"):
        if k not in wanted or wanted[k] is None:
            continue
        w = np.atleast_1d(np.asarray(wanted[k], float))
        g = got.get(k)
        if g is None:
            out.append(f"{k} 讀不到（設定 {wanted[k]}）")
            continue
        gv = np.atleast_1d(np.asarray(g, float))
        if gv.shape != w.shape or np.any(np.abs(gv - w) > tol * np.maximum(np.abs(w), 1e-9)):
            out.append(f"{k} 讀回 {g}（設定 {wanted[k]}）")
    return out


def start_with_retry(start: Callable[[], None], stop: Callable[[], None], first_frame: threading.Event,
                     tries: int = 3, wait_s: float = 3.0) -> int:
    """啟動並等第一張影格；沒有影格就停止再啟動，回傳重試次數（同 tools/b0397_lib.start_with_retry）。"""
    for attempt in range(tries):
        first_frame.clear()
        start()
        if first_frame.wait(wait_s):
            return attempt
        stop()
    raise RuntimeError(f"啟動 {tries} 次都沒有影格（Camera frontend timeout？HAT 的 4 個座都有接相機嗎？）")


def colour_space_name(cs: Any) -> str:
    """libcamera 的 ColorSpace → 名稱：str() 是 <libcamera.ColorSpace 'sYCC'>，取引號內的部分。"""
    parts = str(cs).split("'")
    return parts[1] if len(parts) >= 3 else str(cs)


def picamera2_backend() -> tuple[Any, Any, Any, Any]:
    """(Picamera2, JpegEncoder, Output, 色彩格式 sYCC)；picamera2 與 libcamera 只在 Pi 的系統 Python。"""
    try:
        from libcamera import ColorSpace
        from picamera2 import Picamera2
        from picamera2.encoders import JpegEncoder
        from picamera2.outputs import Output
    except ImportError as e:
        raise RuntimeError("找不到 picamera2：pi_rig 要用 Pi 的系統 Python 執行"
                           "（conda deactivate 後用 python3）") from e
    return Picamera2, JpegEncoder, Output, ColorSpace.Sycc()


def _plain(v: Any) -> Any:
    """metadata 的值轉成 JSON 可用的型別（tuple → list、numpy → float）。"""
    if isinstance(v, tuple | list):
        return [_plain(x) for x in v]
    if isinstance(v, np.floating | float):
        return round(float(v), 4)
    if isinstance(v, np.integer | int) and not isinstance(v, bool):
        return int(v)
    return v


# ---------------------------------------------------------------- 相機
class QuadCamera:
    """B0397 的 4 合 1 來源。cfg = load_config() 的結果（用 quadcam、camera 區塊）。"""

    cam_id = "quad"

    def __init__(self, cfg: dict[str, Any], *, backend: Callable[[], tuple[Any, Any, Any, Any]] = picamera2_backend,
                 run: Callable[[list[str]], tuple[int, str]] = run_cmd, watch_every_s: float = 0.5):
        q, c = cfg["quadcam"], cfg["camera"]
        self.q = q
        self.size = (int(q["sensor"][0]), int(q["sensor"][1]))
        self.tile = tile_size(self.size)
        self.tiles = {int(k): tuple(v) for k, v in q["tiles"].items()}
        self.frame_duration_us = int(q["frame_duration_us"])
        self.reconnect_after_s = float(c["reconnect_after_s"])
        self._backend = backend
        self._run = run
        self.watch_every_s = watch_every_s
        self.ring: collections.deque[Frame] = collections.deque(maxlen=int(c["ring_size"]))
        self.cond = threading.Condition()
        self._cam_lock = threading.RLock()          # 啟動 / 停止 / 設定控制項
        self._md_lock = threading.Lock()
        # 感光元件時間（µs）→ metadata
        self._md: collections.OrderedDict[int, dict[str, Any]] = collections.OrderedDict()
        self._first_us: int | None = None
        self._first_frame = threading.Event()
        self.latest_md: dict[str, Any] = {}
        self._wanted: dict[str, Any] = {}           # 設定過的控制項（重新啟動後重新套用）
        self._subs: list[Callable[[Frame], None]] = []
        self._times: collections.deque[float] = collections.deque(maxlen=61)
        self.picam2: Any = None
        self._encoder_cls: Any = None
        self._sink_cls: Any = None
        self.running = False                        # 相機正在輸出（啟動成功後）
        self.alive = True                           # stop() 之後 False
        self.frames = 0
        self.md_missing = 0                         # 對不到 metadata 的影格數（時間戳對應出問題時會增加）
        self.start_retries = 0                      # 累計的啟動重試次數
        self.restarts = 0                           # 執行中沒有影格而重新啟動的次數
        self.colour_space: str | None = None        # 相機實際採用的色彩格式（open() 之後）
        self.events: list[str] = []
        self.error: str | None = None
        self.last_frame_mono = 0.0
        self._watch: threading.Thread | None = None

    # -------------------------------------------------------- 開啟 / 關閉
    def open(self) -> None:
        """設定 HAT、開啟並設定 picamera2、啟動（重試）、開始監看；失敗時丟出 RuntimeError。"""
        picam2_cls, self._encoder_cls, output_cls, colour = self._backend()
        cam = self

        class _Sink(output_cls):   # type: ignore[misc, valid-type]
            """[引用] picamera2 Output：編碼器每編好一張就呼叫 outputframe（參數同 Output.outputframe）。"""

            def outputframe(self, frame: Any, keyframe: bool = True, timestamp: int | None = None,
                            packet: Any = None, audio: bool = False) -> None:
                cam._on_jpeg(bytes(frame), timestamp)

        self._sink_cls = _Sink
        self._set_hat()
        self.picam2 = picam2_cls()
        fd = self.frame_duration_us
        config = self.picam2.create_video_configuration(
            main={"size": self.size, "format": "YUV420"}, colour_space=colour,
            sensor={"output_size": self.size, "bit_depth": int(self.q["bit_depth"])},
            buffer_count=int(self.q["buffer_count"]), controls={"FrameDurationLimits": (fd, fd)})
        self.picam2.configure(config)
        # [引用] picamera2 _update_camera_config：configure 之後 colour_space 是 libcamera 檢查過、實際採用的值
        self.colour_space = colour_space_name(self.picam2.camera_configuration().get("colour_space"))
        if self.colour_space != COLOUR_SPACE:
            self._event(f"色彩格式是 {self.colour_space}，不是 {COLOUR_SPACE}：影像的亮度可能不是 0–255")
        self.picam2.post_callback = self._on_request
        self._start()
        self._watch = threading.Thread(target=self._watch_loop, name="quadcam-watch", daemon=True)
        self._watch.start()

    def _set_hat(self) -> None:
        code, out = self._run(i2cset_args(int(self.q["i2c_bus"]), HAT_ALL))
        if code != 0:
            raise RuntimeError(f"HAT 設成 4 合 1 失敗（i2cset）：{out}")

    def _start(self) -> None:
        """啟動並等第一張影格（重試）；呼叫前相機必須是停止的。"""
        def start() -> None:
            with self._md_lock:
                self._first_us = None
            if self._wanted:
                self.picam2.set_controls(dict(self._wanted))
            enc = self._encoder_cls(num_threads=int(self.q["jpeg_threads"]), q=int(self.q["jpeg_quality"]))
            self.picam2.start_recording(enc, self._sink_cls())

        with self._cam_lock:
            retries = start_with_retry(start, self.picam2.stop_recording, self._first_frame,
                                       int(self.q["start_tries"]), float(self.q["first_frame_wait_s"]))
            self.start_retries += retries
            self.running = True
            self.error = None
            self.last_frame_mono = time.monotonic()
            if retries:
                self._event(f"啟動時重試 {retries} 次")

    def _restart(self, why: str) -> None:
        with self._cam_lock:
            self._event(f"{why}，重新啟動相機")
            self.running = False
            try:
                self.picam2.stop_recording()
            except Exception as e:  # 停止失敗照樣嘗試啟動
                self._event(f"停止失敗：{type(e).__name__}: {e}")
            try:
                self._set_hat()
                self._start()
                self.restarts += 1
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                self._event(f"重新啟動失敗：{self.error}")

    def _watch_loop(self) -> None:
        while self.alive:
            time.sleep(self.watch_every_s)
            if not self.alive:
                break
            stalled = time.monotonic() - self.last_frame_mono > self.reconnect_after_s
            if stalled:
                self._restart(f"超過 {self.reconnect_after_s:g} 秒沒有影格" if self.running else "上次啟動失敗")

    def stop(self) -> None:
        """停止監看與相機、關閉 picamera2，HAT 留在 4 合 1。"""
        self.alive = False
        if self._watch is not None and self._watch is not threading.current_thread():
            self._watch.join(timeout=5.0)
        with self._cam_lock:
            if self.picam2 is not None:
                try:
                    if self.running:
                        self.picam2.stop_recording()
                finally:
                    self.running = False
                    self.picam2.close()
                    self.picam2 = None

    def join(self, timeout: float | None = None) -> None:   # 同 USB 時的 Camera 介面（P5d 起沒有呼叫者，保留）
        pass

    def _event(self, text: str) -> None:
        self.events.append(f"{now_iso()} {text}")
        del self.events[:-20]

    # -------------------------------------------------------- 影格與 metadata（picamera2 的執行緒）
    def _on_request(self, request: Any) -> None:
        """post_callback：每張影格的 metadata（以感光元件時間 µs 為鍵，算法同 picamera2 Encoder._timestamp）。"""
        md = request.get_metadata()
        ts = md.get("SensorTimestamp")
        with self._md_lock:
            if ts is not None:
                us = int(ts / 1000)
                if self._first_us is None:
                    self._first_us = us
                self._md[us] = md
                while len(self._md) > MD_HISTORY:
                    self._md.popitem(last=False)
        with self.cond:
            self.latest_md = md
            self.cond.notify_all()

    def _on_jpeg(self, data: bytes, rel_us: int | None) -> None:
        """編碼器輸出一張 JPEG：rel_us = 相對第一張的微秒。"""
        t = time.monotonic()
        with self._md_lock:
            sensor_us = self._first_us + int(rel_us) if self._first_us is not None and rel_us is not None else None
            if sensor_us is not None and sensor_us not in self._md:
                self.md_missing += 1
        f = Frame(t, time.time(), data, True, sensor_us / 1e6 if sensor_us is not None else 0.0)
        with self.cond:
            self.ring.append(f)
            self.frames += 1
            self.last_frame_mono = t
            self._times.append(t)
            self.cond.notify_all()
            subs = list(self._subs)
        self._first_frame.set()
        for fn in subs:
            fn(f)

    def metadata_for(self, f: Frame) -> dict[str, Any] | None:
        """這張影格的 metadata（感光元件時間對應；太舊或對不到時 None）。"""
        if not f.t_buf:
            return None
        with self._md_lock:
            return self._md.get(round(f.t_buf * 1e6))

    # -------------------------------------------------------- 取影格（同 Camera 的介面）
    def subscribe(self, fn: Callable[[Frame], None]) -> None:
        with self.cond:
            self._subs.append(fn)

    def unsubscribe(self, fn: Callable[[Frame], None]) -> None:
        with self.cond:
            if fn in self._subs:
                self._subs.remove(fn)

    def latest(self) -> Frame | None:
        with self.cond:
            return self.ring[-1] if self.ring else None

    def recent(self) -> list[Frame]:
        with self.cond:
            return list(self.ring)

    def frames_after(self, t_mono: float, n: int, timeout: float, min_t_buf: float | None = None) -> list[Frame]:
        """等待收到時間晚於 t_mono（且感光元件時間 ≥ min_t_buf）的 n 張影格；逾時回傳目前已收到的。"""
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                got = [f for f in self.ring if f.t_mono > t_mono and (min_t_buf is None or f.t_buf >= min_t_buf)]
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
        """最近約 3 秒的實際 fps；超過 1 秒沒有新影格時為 0（算法同 Camera.fps，視窗加長：只有 5 fps）。"""
        with self.cond:
            ts = list(self._times)
        if len(ts) < 2 or time.monotonic() - ts[-1] > 1.0:
            return 0.0
        ts = [t for t in ts if t >= ts[-1] - 3.0]
        return round((len(ts) - 1) / (ts[-1] - ts[0]), 1) if len(ts) >= 2 and ts[-1] > ts[0] else 0.0

    # -------------------------------------------------------- 控制項
    def control_range(self, name: str) -> tuple[float, float]:
        if name == "ExposureTime":
            return EXPOSURE_MIN_US, self.frame_duration_us
        if name == "AnalogueGain":
            return GAIN_RANGE
        raise ValueError(f"只能手動設定 ExposureTime、AnalogueGain（收到 {name}）")

    def set_controls(self, controls: Mapping[str, Any]) -> list[str]:
        """設定 libcamera 控制項（記下來，重新啟動後重新套用），回傳錯誤訊息列表。"""
        ctrls = {k: (tuple(v) if isinstance(v, list) else v) for k, v in controls.items() if v is not None}
        if ctrls.get("AwbEnable") is True:
            self._wanted.pop("ColourGains", None)
        self._wanted.update(ctrls)
        try:
            with self._cam_lock:
                if self.picam2 is not None:
                    self.picam2.set_controls(ctrls)
        except Exception as e:
            return [f"{type(e).__name__}: {e}"]
        return []

    @property
    def wanted(self) -> dict[str, Any]:
        return {k: _plain(v) for k, v in self._wanted.items()}

    def readback(self, md: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """最新影格（或指定 metadata）的曝光、增益、白平衡等實際值。"""
        if md is None:
            with self.cond:
                md = self.latest_md
        return {k: _plain(md[k]) for k in READBACK_KEYS if k in md}

    def wait_controls(self, wanted: Mapping[str, Any], timeout: float = 3.0
                      ) -> tuple[dict[str, Any], float | None, list[str]]:
        """等到最新影格的 metadata 符合 wanted（數值相對差 ≤ 2%）。

        回傳 (讀回值, 符合時那張的感光元件時間（秒；逾時 None）, 不符合的項目)。
        """
        deadline = time.monotonic() + timeout
        with self.cond:
            while True:
                md = self.latest_md
                rb = self.readback(md)
                bad = controls_mismatch(wanted, rb)
                if not bad:
                    ts = md.get("SensorTimestamp")
                    return rb, (int(ts / 1000) / 1e6 if ts is not None else None), []
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return rb, None, bad
                self.cond.wait(remaining)

    # -------------------------------------------------------- 狀態
    def info(self) -> dict[str, Any]:
        return {"model": MODEL, "size": list(self.size), "tile": list(self.tile), "bit_depth": int(self.q["bit_depth"]),
                "frame_duration_us": self.frame_duration_us, "expected_fps": float(self.q["expected_fps"]),
                "jpeg_quality": int(self.q["jpeg_quality"]), "colour_space": self.colour_space,
                "fps": self.fps(), "frames": self.frames,
                "running": self.running, "start_retries": self.start_retries, "restarts": self.restarts,
                "md_missing": self.md_missing, "error": self.error, "events": self.events[-5:]}


__all__ = ["QUAD_RX", "QuadCamera", "colour_space_name", "controls_mismatch", "i2cset_args", "rotate", "split_tiles",
           "start_with_retry", "tile_rect", "tile_size"]
