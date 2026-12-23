"""quadcam.py：純函式、用假的 picamera2 測 QuadCamera（設定、重試、時間戳與 metadata 對應、控制項、重新啟動、停止）。

假的 picamera2：start_recording 時（沒有設定成失敗的話）立刻送出一張影格；之後由測試呼叫 emit() 送影格。
每張影格先呼叫 post_callback（metadata 含 SensorTimestamp，ns），再呼叫 Output.outputframe，
timestamp = SensorTimestamp / 1000 − 這次啟動第一張的（µs），同 picamera2 Encoder._timestamp。
控制項立即生效，下一張影格的 metadata 才看得到；曝光依行時間量化（× 0.9976，同實機 10000 → 9976）。
色彩格式（P6）：camera_configuration() 回傳設定時的值；測試以 adjusted 模擬 libcamera 改成別的格式。

程式來源：① pytest、numpy ② 假 picamera2 的介面依 picamera2 原始碼（Picamera2、JpegEncoder、Output）③ 自行撰寫
"""

from __future__ import annotations

import threading
import time
from typing import Any, ClassVar

import numpy as np
import pytest

from pi_rig.quadcam import (
    QuadCamera,
    colour_space_name,
    controls_mismatch,
    i2cset_args,
    rotate,
    split_tiles,
    start_with_retry,
    tile_rect,
    tile_size,
)

JPEG = b"\xff\xd8fake\xff\xd9"


# ---------------------------------------------------------------- 純函式
def test_i2cset_and_tiles() -> None:
    assert i2cset_args(10) == ["i2cset", "-y", "10", "0x24", "0x24", "0x00"]
    assert tile_size((4056, 3040)) == (2028, 1520)
    assert tile_rect((0, 0), (4056, 3040)) == (0, 0, 2028, 1520)
    assert tile_rect((1, 0), (4056, 3040)) == (0, 1520, 2028, 1520)
    assert tile_rect([0, 1], [4056, 3040]) == (2028, 0, 2028, 1520)
    img = np.zeros((6, 8), np.uint8)
    img[0:3, 4:8] = 1
    img[3:6, 0:4] = 2
    img[3:6, 4:8] = 3
    parts = split_tiles(img, {0: (0, 0), 1: (0, 1), 2: (1, 0), 3: (1, 1)})
    assert all(p.shape == (3, 4) and (p == rx).all() for rx, p in parts.items())
    parts = split_tiles(img, {0: (1, 1), 1: (0, 1), 2: (1, 0), 3: (0, 0)})       # RX0 在右下
    assert (parts[0] == 3).all() and (parts[3] == 0).all()


def test_rotate() -> None:
    img = np.arange(6, dtype=np.uint8).reshape(2, 3)
    assert rotate(img, 0) is img
    assert rotate(img, 90).shape == (3, 2) and rotate(img, 90)[0, 1] == img[0, 0]    # 順時針：左上 → 右上
    assert (rotate(img, 180) == img[::-1, ::-1]).all()
    assert rotate(img, 270)[2, 0] == img[0, 0]                                        # 逆時針 90：左上 → 左下


def test_controls_mismatch() -> None:
    assert controls_mismatch({"ExposureTime": 10000, "AnalogueGain": 4.0},
                             {"ExposureTime": 9976, "AnalogueGain": 4.0}) == []
    bad = controls_mismatch({"ExposureTime": 10000, "AnalogueGain": 4.0, "ColourGains": (1.9, 1.5)},
                            {"ExposureTime": 5000, "AnalogueGain": 4.05, "ColourGains": [2.2, 1.5]})
    assert len(bad) == 2 and bad[0].startswith("ExposureTime") and bad[1].startswith("ColourGains")
    assert controls_mismatch({"AnalogueGain": 2.0}, {}) == ["AnalogueGain 讀不到（設定 2.0）"]
    assert controls_mismatch({"AeEnable": False, "Sharpness": 0.0, "ColourGains": None}, {}) == []   # 不比的項目


def test_start_with_retry() -> None:
    ev = threading.Event()
    calls: list[str] = []

    def start() -> None:
        calls.append("start")
        if calls.count("start") == 3:
            ev.set()

    assert start_with_retry(start, lambda: calls.append("stop"), ev, tries=3, wait_s=0.01) == 2
    assert calls == ["start", "stop", "start", "stop", "start"]
    with pytest.raises(RuntimeError, match="啟動 2 次都沒有影格"):
        start_with_retry(lambda: None, lambda: None, threading.Event(), tries=2, wait_s=0.01)


# ---------------------------------------------------------------- 假 picamera2
class FakeRequest:
    def __init__(self, md: dict[str, Any]):
        self.md = md

    def get_metadata(self) -> dict[str, Any]:
        return dict(self.md)


class FakeOutput:
    """picamera2.outputs.Output 的替身（QuadCamera 繼承它）。"""

    def __init__(self, pts: Any = None):
        self.recording = False


class FakeEncoder:
    def __init__(self, num_threads: int = 4, q: int | None = None):
        self.num_threads, self.q = num_threads, q


class FakeColourSpace:
    """libcamera.ColorSpace 的替身：str() 的格式同 py_color_space.cpp。"""

    def __init__(self, name: str):
        self.name = name

    def __str__(self) -> str:
        return f"<libcamera.ColorSpace '{self.name}'>"


SYCC = FakeColourSpace("sYCC")


class FakePicam2:
    fail_starts = 0             # 接下來幾次啟動沒有影格（HAT 逾時）
    adjusted: ClassVar[FakeColourSpace | None] = None      # configure 後實際採用的色彩格式（None = 同設定的值）
    instances: ClassVar[list[FakePicam2]] = []

    def __init__(self) -> None:
        FakePicam2.instances.append(self)
        self.config: dict[str, Any] | None = None
        self.post_callback: Any = None
        self.output: Any = None
        self.encoders: list[FakeEncoder] = []
        self.controls_log: list[dict[str, Any]] = []
        self.current = {"ExposureTime": 10000, "AnalogueGain": 1.0, "ColourGains": (1.9, 1.5)}
        self.starts = self.stops = 0
        self.closed = False
        self.ts_ns = 5_000_000_000
        self.first_us: int | None = None
        self.lock = threading.Lock()

    def create_video_configuration(self, **kw: Any) -> dict[str, Any]:
        return kw

    def configure(self, config: dict[str, Any]) -> None:
        self.config = config

    def camera_configuration(self) -> dict[str, Any]:
        assert self.config is not None
        return {**self.config, "colour_space": FakePicam2.adjusted or self.config["colour_space"]}

    def set_controls(self, controls: dict[str, Any]) -> None:
        self.controls_log.append(dict(controls))
        self.current.update({k: v for k, v in controls.items() if k in ("ExposureTime", "AnalogueGain", "ColourGains")})

    def start_recording(self, encoder: FakeEncoder, output: Any) -> None:
        self.starts += 1
        self.encoders.append(encoder)
        self.output = output
        self.first_us = None
        if FakePicam2.fail_starts > 0:
            FakePicam2.fail_starts -= 1
            return
        self.emit()

    def stop_recording(self) -> None:
        self.stops += 1
        self.output = None

    def close(self) -> None:
        self.closed = True

    def emit(self, n: int = 1) -> list[int]:
        """送出 n 張影格，回傳它們的 SensorTimestamp（ns）。"""
        out = []
        for _ in range(n):
            with self.lock:
                self.ts_ns += 200_000_000 + 37        # 5 fps；加一點零頭（µs 以下會被捨去）
                ts = self.ts_ns
                md = {"SensorTimestamp": ts, "ExposureTime": int(self.current["ExposureTime"] * 0.9976),
                      "AnalogueGain": float(self.current["AnalogueGain"]),
                      "ColourGains": tuple(self.current["ColourGains"]), "Lux": 250.0, "ColourTemperature": 4300}
                us = int(ts / 1000)
                if self.first_us is None:
                    self.first_us = us
                rel = us - self.first_us
            if self.post_callback:
                self.post_callback(FakeRequest(md))
            if self.output is not None:
                self.output.outputframe(JPEG, True, rel)
            out.append(ts)
        return out


def _backend() -> tuple[Any, Any, Any, Any]:
    return FakePicam2, FakeEncoder, FakeOutput, SYCC


@pytest.fixture
def qcfg() -> dict[str, Any]:
    from pi_rig.config import load_config

    c = load_config()
    c["quadcam"].update(first_frame_wait_s=0.05)
    c["camera"].update(reconnect_after_s=60.0)
    FakePicam2.fail_starts = 0
    FakePicam2.adjusted = None
    FakePicam2.instances.clear()
    return c


def _open(cfg: dict[str, Any], **kw: Any) -> tuple[QuadCamera, list[list[str]]]:
    runs: list[list[str]] = []

    def run(args: list[str]) -> tuple[int, str]:
        runs.append(list(args))
        return 0, ""

    q = QuadCamera(cfg, backend=_backend, run=run, **kw)
    q.open()
    return q, runs


# ---------------------------------------------------------------- QuadCamera
def test_open_configures_and_starts(qcfg: dict[str, Any]) -> None:
    q, runs = _open(qcfg)
    try:
        cam = q.picam2
        assert runs == [i2cset_args(10)]                                        # 先把 HAT 設成 4 合 1
        assert cam.config == {"main": {"size": (4056, 3040), "format": "YUV420"}, "colour_space": SYCC,
                              "sensor": {"output_size": (4056, 3040), "bit_depth": 12}, "buffer_count": 4,
                              "controls": {"FrameDurationLimits": (100000, 100000)}}
        assert cam.post_callback is not None and (cam.encoders[0].q, cam.encoders[0].num_threads) == (90, 4)
        f = q.latest()
        assert f is not None and f.data == JPEG and f.raw is True
        i = q.info()
        assert i["running"] and i["start_retries"] == 0 and i["restarts"] == 0 and i["frames"] == 1
        assert i["size"] == [4056, 3040] and i["tile"] == [2028, 1520] and i["error"] is None
        assert i["colour_space"] == "sYCC" and i["events"] == []
    finally:
        q.stop()


def test_colour_space_adjusted_by_libcamera(qcfg: dict[str, Any]) -> None:
    """相機改用別的色彩格式：照樣啟動，記下實際的格式並顯示事件（PLAN.md 第 11.1 節）。"""
    assert colour_space_name(SYCC) == "sYCC" and colour_space_name(None) == "None"
    FakePicam2.adjusted = FakeColourSpace("Rec709")
    q, _ = _open(qcfg)
    try:
        i = q.info()
        assert i["running"] and i["colour_space"] == "Rec709"
        assert len(i["events"]) == 1 and "色彩格式是 Rec709" in i["events"][0]
    finally:
        q.stop()


def test_open_retries_and_fails(qcfg: dict[str, Any]) -> None:
    FakePicam2.fail_starts = 2
    q, _ = _open(qcfg)
    assert q.start_retries == 2 and q.picam2.starts == 3 and q.picam2.stops == 2 and q.running
    q.stop()
    FakePicam2.fail_starts = 5
    with pytest.raises(RuntimeError, match="啟動 3 次都沒有影格"):
        _open(qcfg)


def test_hat_failure(qcfg: dict[str, Any]) -> None:
    q = QuadCamera(qcfg, backend=_backend, run=lambda a: (1, "Error: Read failed"))
    with pytest.raises(RuntimeError, match="i2cset"):
        q.open()


def test_sensor_time_and_metadata(qcfg: dict[str, Any]) -> None:
    q, _ = _open(qcfg)
    try:
        ts = q.picam2.emit(3)
        frames = q.recent()
        assert len(frames) == 4
        for f, t in zip(frames[1:], ts, strict=True):
            assert f.t_buf == int(t / 1000) / 1e6                              # 感光元件時間（µs 精度）
            md = q.metadata_for(f)
            assert md is not None and md["SensorTimestamp"] == t
        assert q.md_missing == 0
        got = q.frames_after(0.0, 2, 0.1, min_t_buf=frames[2].t_buf)
        assert [f.t_buf for f in got] == [frames[2].t_buf, frames[3].t_buf]
        assert len(q.frames_after(0.0, 1, 0.05, min_t_buf=frames[3].t_buf + 1)) == 0   # 逾時：沒有更新的影格
    finally:
        q.stop()


def test_controls_and_wait(qcfg: dict[str, Any]) -> None:
    q, _ = _open(qcfg)
    try:
        assert q.set_controls({"AnalogueGain": 2.0, "ExposureTime": 20000}) == []
        assert q.picam2.controls_log[-1] == {"AnalogueGain": 2.0, "ExposureTime": 20000}
        rb, t, bad = q.wait_controls({"AnalogueGain": 2.0, "ExposureTime": 20000}, timeout=0.05)
        assert t is None and len(bad) == 2 and rb["AnalogueGain"] == 1.0            # 還沒有新的影格
        tm = threading.Timer(0.05, q.picam2.emit)
        tm.start()
        rb, t, bad = q.wait_controls({"AnalogueGain": 2.0, "ExposureTime": 20000}, timeout=2.0)
        tm.join()                                                                   # 影格也進了 ring 再比較
        assert bad == [] and rb["ExposureTime"] == int(20000 * 0.9976) and t == q.latest().t_buf
        assert set(rb) == {"ExposureTime", "AnalogueGain", "ColourGains", "Lux", "ColourTemperature"}
        assert rb["ColourGains"] == [1.9, 1.5]                                      # tuple → list（JSON）
        q.set_controls({"AwbEnable": False, "ColourGains": [2.0, 1.4]})
        assert q.wanted["ColourGains"] == [2.0, 1.4] and q.picam2.controls_log[-1]["ColourGains"] == (2.0, 1.4)
        q.set_controls({"AwbEnable": True})                                         # 自動白平衡：不再記 ColourGains
        assert "ColourGains" not in q.wanted and q.wanted["AwbEnable"] is True
        assert q.control_range("ExposureTime") == (100, 100000) and q.control_range("AnalogueGain") == (1.0, 16.0)
        with pytest.raises(ValueError):
            q.control_range("Sharpness")
    finally:
        q.stop()


def test_restart_when_stalled(qcfg: dict[str, Any]) -> None:
    qcfg["camera"]["reconnect_after_s"] = 0.15
    q, runs = _open(qcfg, watch_every_s=0.02)
    try:
        q.set_controls({"AnalogueGain": 3.0})
        deadline = time.monotonic() + 3.0
        while q.restarts < 1 and time.monotonic() < deadline:                      # 之後不送影格 → 重新啟動
            time.sleep(0.02)
        assert q.restarts >= 1 and q.picam2.starts >= 2 and q.picam2.stops >= 1
        assert len(runs) >= 2                                                       # 重新啟動前再設一次 HAT
        assert {"AnalogueGain": 3.0} in q.picam2.controls_log[1:]                  # 重新套用設定過的控制項
        assert any("重新啟動" in e for e in q.info()["events"])
        # 重新啟動後時間戳重新從 0 算：感光元件時間仍正確（拿著相機的鎖，監看執行緒不會在中途重新啟動）
        q.reconnect_after_s = 60.0
        with q._cam_lock:
            t = q.picam2.emit()[0]
            f = q.latest()
        assert f.t_buf == int(t / 1000) / 1e6 and q.metadata_for(f)["SensorTimestamp"] == t
    finally:
        q.stop()


def test_stop(qcfg: dict[str, Any]) -> None:
    q, _ = _open(qcfg, watch_every_s=0.02)
    cam = q.picam2
    q.stop()
    assert cam.stops == 1 and cam.closed and q.picam2 is None and not q.running and not q.alive
    assert q._watch is not None and not q._watch.is_alive()
