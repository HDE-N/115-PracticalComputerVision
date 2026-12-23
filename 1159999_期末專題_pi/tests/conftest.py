"""共用的 pytest fixture：假相機（不需要實際相機與 Pi）、設定檔副本、合成的標定照片。

FakeQuad（P5a）：與 quadcam.QuadCamera 介面相同的假 B0397；4 格棋盤格，各格亮度 = 基準亮度 × 類比增益；
  控制項立即生效；曝光讀回值依感光元件的行時間量化（10000 → 9976，同實機）；白平衡自動時讀回固定的 AWB_GAINS。
  P5b：metadata_for 回傳目前設定的讀回值（測試以 md_override 替換其中的值、md_missing 模擬對不到 metadata）。
  P5d（錄影）：不會自己產生影格；測試以 emit() 把指定時間戳的影格送給 subscribe() 登記的回呼。
  recent() 的影格帶感光元件時間 = 收到時間 − sensor_lag_s（實機約 0.35 秒）；restarts 可改（模擬相機重新啟動）。
ImageQuad（P5c）：拍照時依序送出指定的 4 合 1 JPEG（合成的 B0397 標定照片）。

程式來源：
  ① pytest（fixture）、OpenCV（imencode）、numpy、PyYAML
  ② synth_calib（合成標定照片）；pi_rig.quadcam（tile_rect、controls_mismatch、控制項範圍）
  ③ 自行撰寫
P5c（2026-12-18）：新增 ImageQuad 與 synth_quad（4 顆的合成標定照片）；刪除 ImageCamera（USB 的標定測試改用 B0397）。
P5d（2026-12-19）：刪除假 USB 相機（FakeCamera、fake_cams）；FakeQuad 加 emit、restarts、帶感光元件時間的 recent()。
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from pi_rig.cameras import Frame
from pi_rig.config import DEFAULT_CONFIG, QUAD_RX, load_config
from pi_rig.quadcam import (
    COLOUR_SPACE,
    EXPOSURE_MIN_US,
    GAIN_RANGE,
    READBACK_KEYS,
    controls_mismatch,
    tile_rect,
    tile_size,
)

PROJECT_DIR = Path(__file__).resolve().parents[1]
QUAD_SENSOR = [512, 384]          # 測試用的小畫面（每格 256×192）


def checker(w: int = 256, h: int = 192, block: int = 8) -> np.ndarray:
    """0.5 ± 0.3 的棋盤格（平均 0.5）。"""
    yy, xx = np.mgrid[0:h, 0:w]
    return 0.5 + 0.3 * np.where(((yy // block) + (xx // block)) % 2 == 0, 1.0, -1.0)


class FakeQuad:
    """與 quadcam.QuadCamera 介面相同的假 B0397（見模組說明）。"""

    cam_id = "quad"
    AWB_GAINS = (1.9, 1.5)

    def __init__(self, cfg: dict[str, Any], base: tuple[float, ...] = (30.0, 35.0, 40.0, 45.0)):
        q = cfg["quadcam"]
        self.size = (int(q["sensor"][0]), int(q["sensor"][1]))
        self.tile = tile_size(self.size)
        self.tiles = {int(k): tuple(v) for k, v in q["tiles"].items()}
        self.frame_duration_us = int(q["frame_duration_us"])
        self.base = dict(zip(QUAD_RX, base, strict=True))
        self.tex = checker(*self.tile)
        self._wanted: dict[str, Any] = {}
        self.set_log: list[dict[str, Any]] = []
        self.frames = 0
        self.t_sensor = 100.0
        self.stopped = False
        self.subs: list[Any] = []
        self.md_override: dict[str, Any] = {}      # metadata_for 回傳前替換的值（模擬讀回不同）
        self.md_missing = False                    # True：metadata_for 回傳 None（對不到 metadata）
        self.no_frames = False                     # True：frames_after 回傳空（逾時沒有影格）
        self.restarts = 0                          # 執行中重新啟動的次數（錄影測試改它）
        self.sensor_lag_s = 0.35                   # recent() 的感光元件時間比收到時間早多少（實機約 0.35 秒）

    # -- 控制項
    def control_range(self, name: str) -> tuple[float, float]:
        if name == "ExposureTime":
            return EXPOSURE_MIN_US, self.frame_duration_us
        if name == "AnalogueGain":
            return GAIN_RANGE
        raise ValueError(f"只能手動設定 ExposureTime、AnalogueGain（收到 {name}）")

    def set_controls(self, controls: dict[str, Any]) -> list[str]:
        self.set_log.append(dict(controls))
        if controls.get("AwbEnable") is True:
            self._wanted.pop("ColourGains", None)
        self._wanted.update({k: (tuple(v) if isinstance(v, list) else v) for k, v in controls.items()})
        return []

    @property
    def wanted(self) -> dict[str, Any]:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in self._wanted.items()}

    def gain(self) -> float:
        return float(self._wanted.get("AnalogueGain", 1.0))

    def readback(self, md: dict[str, Any] | None = None) -> dict[str, Any]:
        if md is not None:          # 同 QuadCamera.readback(md)：只取讀回的項目，tuple 轉成 list
            return {k: (list(v) if isinstance(v, tuple) else v) for k, v in md.items() if k in READBACK_KEYS}
        w = self._wanted
        cg = w.get("ColourGains") if w.get("AwbEnable") is False else self.AWB_GAINS
        return {"ExposureTime": int(int(w.get("ExposureTime", 10000)) * 0.9976), "AnalogueGain": self.gain(),
                "ColourGains": [float(x) for x in cg], "Lux": 300.0, "ColourTemperature": 4500}

    def wait_controls(self, wanted: dict[str, Any], timeout: float = 3.0
                      ) -> tuple[dict[str, Any], float | None, list[str]]:
        rb = self.readback()
        bad = controls_mismatch(wanted, rb)
        return rb, (None if bad else self.t_sensor), bad

    # -- 影格
    def image(self) -> np.ndarray:
        w, h = self.size
        img = np.zeros((h, w), np.uint8)
        for rx, pos in self.tiles.items():
            x, y, tw, th = tile_rect(pos, self.size)
            img[y:y + th, x:x + tw] = np.clip(self.tex * 2.0 * self.base[rx] * self.gain(), 0, 255).astype(np.uint8)
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

    def _frame(self) -> Frame:
        ok, buf = cv2.imencode(".jpg", self.image(), [cv2.IMWRITE_JPEG_QUALITY, 95])
        assert ok
        self.frames += 1
        self.t_sensor += 0.2
        return Frame(time.monotonic(), time.time(), buf.tobytes(), True, self.t_sensor)

    def frames_after(self, t_mono: float, n: int, timeout: float, min_t_buf: float | None = None) -> list[Frame]:
        if self.no_frames:
            return []
        return [self._frame() for _ in range(n)]

    def metadata_for(self, f: Frame) -> dict[str, Any] | None:
        """這張的 metadata（libcamera 的型別：ColourGains 是 tuple）；值 = 目前設定的讀回值。"""
        if self.md_missing:
            return None
        md: dict[str, Any] = {**self.readback(), "SensorTimestamp": int(f.t_buf * 1e9)}
        md["ColourGains"] = tuple(md["ColourGains"])
        md.update(self.md_override)
        return md

    def latest(self) -> Frame | None:
        return self._frame()

    def recent(self) -> list[Frame]:
        """最近 3 張（間隔 0.2 秒），感光元件時間 = 收到時間 − sensor_lag_s（同實機的時鐘關係）。"""
        now = time.monotonic()
        out = []
        for k in range(3):
            f = self._frame()
            t = now - (2 - k) * 0.2
            out.append(f._replace(t_mono=t, t_buf=round(t - self.sensor_lag_s, 6)))
        return out

    def subscribe(self, fn: Any) -> None:
        self.subs.append(fn)

    def unsubscribe(self, fn: Any) -> None:
        if fn in self.subs:
            self.subs.remove(fn)

    def emit(self, f: Frame) -> None:
        """把指定的影格送給錄影的回呼（同 QuadCamera 的編碼器輸出）。"""
        for fn in list(self.subs):
            fn(f)

    def fps(self) -> float:
        return 5.0

    def info(self) -> dict[str, Any]:
        return {"model": "B0397", "size": list(self.size), "tile": list(self.tile), "bit_depth": 12,
                "frame_duration_us": self.frame_duration_us, "expected_fps": 5.0, "jpeg_quality": 90,
                "colour_space": COLOUR_SPACE, "fps": 5.0, "frames": self.frames, "running": not self.stopped,
                "start_retries": 0, "restarts": self.restarts, "md_missing": 0, "error": None, "events": []}

    def stop(self) -> None:
        self.stopped = True


class ImageQuad(FakeQuad):
    """拍照時依序送出 images 的 4 合 1 JPEG（每次 frames_after 換下一張，用完後重複最後一張）。
    cfg 的 quadcam.sensor 要先改成這些影像的大小（session.json 的切格位置依此計算）。"""

    def __init__(self, cfg: dict[str, Any], images: list[bytes]):
        super().__init__(cfg)
        self.images = images
        self.shots = 0

    def frames_after(self, t_mono: float, n: int, timeout: float, min_t_buf: float | None = None) -> list[Frame]:
        if self.no_frames:
            return []
        data = self.images[min(self.shots, len(self.images) - 1)]
        self.shots += 1
        self.t_sensor += 0.2
        return [Frame(time.monotonic(), time.time(), data, True, self.t_sensor)]


@pytest.fixture
def fake_quad(cfg: dict[str, Any]) -> FakeQuad:
    return FakeQuad(cfg)


@pytest.fixture(scope="session")
def synth_quad() -> Any:
    """B0397 的合成標定照片（16 組 quad.jpg + 1 張近距離；整個測試只產生一次）。"""
    from synth_calib import make_synth_quad  # 用到時才產生（約數秒）

    return make_synth_quad()


@pytest.fixture
def pi_yaml(tmp_path: Path) -> Path:
    """config/ 的副本（pi.yaml 與標定用的 board.yaml、calib.yaml；寫入測試用）。

    rig.yaml 用固定的測試檔 tests/fixtures/rig_focus150.yaml（舊標定，對焦 150 / 150），
    不用 config/rig.yaml：實機重新標定後它的對焦值會變，「對焦不一致」的測試就會失效（2026-12-17）。
    """
    dst = tmp_path / "config" / "pi.yaml"
    dst.parent.mkdir()
    shutil.copy2(DEFAULT_CONFIG, dst)
    for name in ("board.yaml", "calib.yaml"):
        shutil.copy2(DEFAULT_CONFIG.parent / name, dst.parent / name)
    shutil.copy2(PROJECT_DIR / "tests" / "fixtures" / "rig_focus150.yaml", dst.parent / "rig.yaml")
    return dst


@pytest.fixture(scope="session")
def synth() -> Any:
    """合成的標定照片（16 組 + 1 張近距離；整個測試只產生一次）。"""
    from synth_calib import make_synth  # 用到時才產生（約數秒）

    return make_synth()


@pytest.fixture
def cfg(pi_yaml: Path, tmp_path: Path) -> dict[str, Any]:
    """讀入副本，資料根目錄改到 tmp（允許和根檔案系統同一個裝置），自動調整的等待時間改成 0，
    B0397 的畫面改成 QUAD_SENSOR（小畫面，測試快）。"""
    c = load_config(pi_yaml)
    root = tmp_path / "ssd"
    root.mkdir()
    c["storage"].update(root=str(root), allow_sd_card=True, min_free_gb=0)
    c["tuning"].update(gain_settle_s=0.0, awb_settle_s=0.0)
    c["quadcam"]["sensor"] = list(QUAD_SENSOR)
    return c
