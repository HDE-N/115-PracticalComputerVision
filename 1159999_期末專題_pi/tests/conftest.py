"""共用的 pytest fixture：假相機（不需要實際相機與 Pi）、設定檔副本、合成的標定照片。

假相機產生棋盤格影像：
- 清晰度：與目標對焦值的距離越遠越模糊（GaussianBlur，sigma = 距離 / 5；只有目標值完全不模糊）。
- 亮度：基準亮度 + gain × gain_k；超過 255 的部分飽和（過曝）。
ImageCamera：拍照時依序送出指定的 JPEG（合成的 ChArUco 照片，標定測試用）。
錄影：假相機不會自己產生影格；測試以 emit() 把指定時間戳的影格送給 subscribe() 登記的回呼。

程式來源：
  ① pytest（fixture）、OpenCV（GaussianBlur、imencode）、numpy、PyYAML
  ② synth_calib（合成標定照片）
  ③ 自行撰寫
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
from pi_rig.config import DEFAULT_CONFIG, load_config

PROJECT_DIR = Path(__file__).resolve().parents[1]


def checker(w: int = 256, h: int = 192, block: int = 8) -> np.ndarray:
    """0.5 ± 0.3 的棋盤格（平均 0.5）。"""
    yy, xx = np.mgrid[0:h, 0:w]
    return 0.5 + 0.3 * np.where(((yy // block) + (xx // block)) % 2 == 0, 1.0, -1.0)


class FakeCamera:
    """與 cameras.Camera 介面相同的假相機。"""

    def __init__(self, cam_id: int, target_focus: int = 437, base_brightness: float = 60.0, gain_k: float = 1.0,
                 texture: bool = True):
        self.cam_id = cam_id
        self.cam_name = f"fake{cam_id}"
        self.device = f"/dev/fake{cam_id}"
        self.target_focus = target_focus
        self.base_brightness = base_brightness
        self.gain_k = gain_k
        self.tex = checker() if texture else np.full((192, 256), 0.5)
        self.controls: dict[str, int] = {"focus_absolute": 300, "gain": 0}
        self.set_log: list[dict[str, Any]] = []
        self.frames = 0
        self.invalid = 0
        self.reconnects = 0
        self.opened_size = (256, 192)
        self.stopped = False
        self.t_offset = 0.0              # 影格時間戳的偏移（秒）：測試拍照的時間差
        self.disconnect_events: list[str] = []
        self.buf_lag_s: float | None = None   # 不是 None 時，影格帶 V4L2 緩衝時間 = 讀到時間 − buf_lag_s
        self.subs: list[Any] = []

    # -- 控制項
    def set_controls(self, controls: dict[str, Any]) -> list[str]:
        self.set_log.append(dict(controls))
        self.controls.update({k: int(v) for k, v in controls.items() if v is not None})
        return []

    def get_controls(self, names: list[str]) -> dict[str, int]:
        return {k: self.controls[k] for k in names if k in self.controls}

    # -- 影格
    def image(self) -> np.ndarray:
        target = self.base_brightness + self.gain_k * self.controls.get("gain", 0)
        img = np.clip(self.tex * 2.0 * target, 0, 255).astype(np.uint8)
        sigma = abs(self.controls.get("focus_absolute", 0) - self.target_focus) / 5.0
        if sigma > 0:
            img = cv2.GaussianBlur(img, (0, 0), sigma)
        return cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

    def _frame(self, t: float) -> Frame:
        ok, buf = cv2.imencode(".jpg", self.image(), [cv2.IMWRITE_JPEG_QUALITY, 95])
        assert ok
        self.frames += 1
        t_buf = t - self.buf_lag_s if self.buf_lag_s is not None else 0.0
        return Frame(t, time.time(), buf.tobytes(), True, t_buf)

    def frames_after(self, t_mono: float, n: int, timeout: float) -> list[Frame]:
        # 時間戳以觸發時間為準（真的相機各自在執行緒收影格，兩台同時到；假相機是依序產生，
        # 若用產生當下的時間，後產生的那台會因為前一台模糊運算的時間而晚很多）
        base = t_mono + self.t_offset
        return [self._frame(base + (k + 1) * 1e-3) for k in range(n)]

    def latest(self) -> Frame | None:
        return self._frame(time.monotonic())

    def recent(self) -> list[Frame]:
        now = time.monotonic()
        return [self._frame(now - (3 - k) / 30.0) for k in range(3)]

    # -- 錄影的回呼
    def subscribe(self, fn: Any) -> None:
        self.subs.append(fn)

    def unsubscribe(self, fn: Any) -> None:
        if fn in self.subs:
            self.subs.remove(fn)

    def emit(self, f: Frame) -> None:
        for fn in list(self.subs):
            fn(f)

    def fps(self) -> float:
        return 30.0

    def info(self) -> dict[str, Any]:
        return {"id": self.cam_id, "name": self.cam_name, "device": self.device, "size": list(self.opened_size),
                "fps": 30.0, "frames": self.frames, "invalid": 0, "reconnects": 0, "raw_mjpeg": True,
                "disconnects": []}

    def stop(self) -> None:
        self.stopped = True

    def join(self, timeout: float | None = None) -> None:
        pass


class ImageCamera(FakeCamera):
    """拍照時依序送出 images 的 JPEG（每次 frames_after 換下一張，用完後重複最後一張）。"""

    def __init__(self, cam_id: int, images: list[bytes]):
        super().__init__(cam_id)
        self.images = images
        self.shots = 0

    def frames_after(self, t_mono: float, n: int, timeout: float) -> list[Frame]:
        data = self.images[min(self.shots, len(self.images) - 1)]
        self.shots += 1
        base = t_mono + self.t_offset
        return [Frame(base + (k + 1) * 1e-3, time.time(), data, True) for k in range(n)]


@pytest.fixture
def fake_cams() -> list[FakeCamera]:
    """cam0：對焦目標 437、基準亮度 60（預期 gain 48）；cam1：對焦目標 612、基準亮度 90（預期 gain 16）。"""
    return [FakeCamera(0, target_focus=437, base_brightness=60.0),
            FakeCamera(1, target_focus=612, base_brightness=90.0)]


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
    """讀入副本，資料根目錄改到 tmp（允許和根檔案系統同一個裝置），自動調整的等待時間改成 0。"""
    c = load_config(pi_yaml)
    root = tmp_path / "ssd"
    root.mkdir()
    c["storage"].update(root=str(root), allow_sd_card=True, min_free_gb=0)
    c["tuning"].update(gain_settle_s=0.0, focus_settle_s=0.0)
    return c
