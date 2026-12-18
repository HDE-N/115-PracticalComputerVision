"""自動調整相機參數（PLAN.md 第 10.5 節）：B0397 的白平衡與類比增益，4 顆共用一組值。

- 白平衡（先調）：自動白平衡 awb_settle_s 秒後，讀最新影格的 ColourGains 並固定（AwbEnable False）。
- 增益（後調）：曝光時間不變，依序設定 analogue_gains，等影格的 metadata 顯示新增益後，取 gain_frames 張
  （感光元件時間晚於生效那張）以 1/2 尺寸解碼、切成 4 格，各格算亮度與過曝的中位數。
  4 格合成：亮度 = 4 格的中位數、過曝 = 4 格中最大的（2026-12-18 使用者同意）；
  亮度在 brightness_min–max 且過曝 < saturated_max_pct 的增益中取最小（增益越小雜訊越少）。
  不用清晰度挑增益：增益越高雜訊越多，Laplacian 變異數也越高。
- 對焦是手動轉鏡頭，程式不調；網頁顯示每格的清晰度與峰值供對焦時參考。

判斷規則（choose_gain、tile_metrics、combine_tiles）是純函式；QuadTuner 透過 QuadCamera 的
set_controls / readback / wait_controls / frames_after 操作，測試時用假相機。

程式來源：
  ① numpy median；OpenCV（經 cameras.decode_reduced、image_stats）；
     libcamera 控制項 AwbEnable、ColourGains、AnalogueGain
  ② choose_gain 的規則來自原資料夾 S1/README.md 第 4 步（原本是手動調整），P1 起自動化（USB 相機的 gain）；
     split_tiles 來自 pi_rig.quadcam
  ③ 自行撰寫：4 格合成、QuadTuner（等 metadata 生效再取影格、白平衡固定）

P5a（2026-12-18）：改成 B0397。刪除 USB 相機的對焦掃描（best_point、focus_warnings、Tuner）；
  增益改成浮點數（AnalogueGain）；加 4 格合成與白平衡固定。choose_gain 的判斷不變。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from pi_rig.cameras import Frame, decode_reduced, image_stats
from pi_rig.quadcam import split_tiles

FRAME_TIMEOUT_S = 3.0          # 5 fps：取 3 張約 0.6 秒


class TunableQuad(Protocol):
    wanted: dict[str, Any]

    def set_controls(self, controls: Mapping[str, Any]) -> list[str]: ...
    def readback(self, md: Mapping[str, Any] | None = None) -> dict[str, Any]: ...
    def wait_controls(self, wanted: Mapping[str, Any], timeout: float = 3.0
                      ) -> tuple[dict[str, Any], float | None, list[str]]: ...
    def frames_after(self, t_mono: float, n: int, timeout: float, min_t_buf: float | None = None
                     ) -> list[Frame]: ...


@dataclass(frozen=True)
class TuneParams:
    analogue_gains: tuple[float, ...]
    brightness_min: float
    brightness_max: float
    saturated_max_pct: float
    gain_settle_s: float
    gain_frames: int
    min_brightness_span: float
    awb_settle_s: float

    @classmethod
    def from_cfg(cls, t: dict[str, Any]) -> TuneParams:
        return cls(
            analogue_gains=tuple(sorted(float(v) for v in t["analogue_gains"])),
            brightness_min=float(t["brightness_min"]), brightness_max=float(t["brightness_max"]),
            saturated_max_pct=float(t["saturated_max_pct"]), gain_settle_s=float(t["gain_settle_s"]),
            gain_frames=int(t["gain_frames"]), min_brightness_span=float(t["min_brightness_span"]),
            awb_settle_s=float(t["awb_settle_s"]),
        )


# ---------------------------------------------------------------- 判斷規則（純函式）
@dataclass(frozen=True)
class GainSample:
    gain: float
    brightness: float | None
    saturated_pct: float | None


def choose_gain(samples: Sequence[GainSample], P: TuneParams) -> tuple[float, list[str]]:
    """依亮度規則選增益，回傳 (增益, 警告)。

    1. 亮度在範圍內且過曝 < 上限的增益中取最小；
    2. 沒有時，在過曝 < 上限的增益中取亮度最接近範圍的，並警告；
    3. 每個增益都過曝時取最小的增益，並警告；
    另外，各增益的亮度差 < min_brightness_span 時警告（可能仍在自動曝光）。
    """
    # (增益, 亮度, 過曝 %)：只用有取得影格的
    valid = sorted((float(s.gain), float(s.brightness), float(s.saturated_pct)) for s in samples
                   if s.brightness is not None and s.saturated_pct is not None)
    if not valid:
        return (min(s.gain for s in samples) if samples else 1.0), ["沒有取得影格，無法判斷亮度（增益不變更）"]
    warns: list[str] = []
    bs = [b for _, b, _ in valid]
    if max(bs) - min(bs) < P.min_brightness_span:
        warns.append(f"亮度不隨增益改變（{min(bs):.0f}–{max(bs):.0f}），可能仍在自動曝光")
    lo, hi, sat = P.brightness_min, P.brightness_max, P.saturated_max_pct
    not_sat = [v for v in valid if v[2] < sat]
    good = [v for v in not_sat if lo <= v[1] <= hi]
    if good:
        return good[0][0], warns
    if not_sat:
        def dist(v: tuple[float, float, float]) -> float:
            return lo - v[1] if v[1] < lo else v[1] - hi

        g, b, _ = min(not_sat, key=lambda v: (dist(v), v[0]))
        hint = "太暗，請加強照明或加長曝光" if b < lo else "太亮，請調暗照明或縮短曝光"
        warns.append(f"沒有亮度 {lo:g}–{hi:g} 且過曝 < {sat:g}% 的增益；取最接近的 {g:g}（亮度 {b:.0f}，{hint}）")
        return g, warns
    g, _, s = valid[0]
    warns.append(f"增益 {g:g} 仍過曝 {s:.1f}%（≥ {sat:g}%），請調暗照明、縮短曝光或避開強光")
    return g, warns


def tile_metrics(frames: Sequence[Frame], tiles: Mapping[int, Sequence[int]]) -> dict[int, dict[str, float]] | None:
    """多張 4 合 1 影格 → 每格的亮度、過曝、清晰度中位數（1/2 尺寸解碼）。"""
    per: dict[int, list[dict[str, float]]] = {int(rx): [] for rx in tiles}
    for f in frames:
        img = decode_reduced(f.data, 2)
        if img is None:
            continue
        for rx, t in split_tiles(img, tiles).items():
            per[rx].append(image_stats(t))
    if not any(per.values()):
        return None
    return {rx: {k: round(float(np.median([s[k] for s in ss])), 2) for k in ss[0]} for rx, ss in per.items() if ss}


def combine_tiles(stats: Mapping[int, Mapping[str, float]] | None) -> tuple[float | None, float | None]:
    """4 格合成：(亮度 = 各格的中位數, 過曝 = 各格中最大的)。"""
    if not stats:
        return None, None
    return (round(float(np.median([s["brightness"] for s in stats.values()])), 1),
            round(float(max(s["saturated_pct"] for s in stats.values())), 2))


# ---------------------------------------------------------------- 執行
ProgressFn = Callable[[int, int, str], None]


class QuadTuner:
    """白平衡 → 增益；run() 回傳結果（增益與白平衡已設定在相機上，儲存由網頁的「儲存」按鈕）。"""

    def __init__(self, cam: TunableQuad, P: TuneParams, tiles: Mapping[int, Sequence[int]], *,
                 progress: ProgressFn | None = None, sleep: Callable[[float], None] = time.sleep):
        self.cam = cam
        self.P = P
        self.tiles = {int(k): tuple(v) for k, v in tiles.items()}
        self.progress = progress or (lambda done, total, text: None)
        self.sleep = sleep
        self.total = len(P.analogue_gains) + 2
        self.done = 0

    def _step(self, text: str) -> None:
        self.done += 1
        self.progress(min(self.done, self.total), self.total, text)

    def _measure(self, gain: float) -> tuple[dict[int, dict[str, float]] | None, list[str]]:
        """設定增益 → 等 metadata 生效 → 取生效之後的影格，回傳 (每格統計, 警告)。"""
        self.cam.set_controls({"AnalogueGain": gain})
        _, t_sensor, bad = self.cam.wait_controls({"AnalogueGain": gain}, self.P.gain_settle_s)
        if t_sensor is None:
            return None, [f"增益 {gain:g} 在 {self.P.gain_settle_s:g} 秒內沒有生效（{'；'.join(bad)}），略過"]
        frames = self.cam.frames_after(0.0, self.P.gain_frames, FRAME_TIMEOUT_S, min_t_buf=t_sensor)
        if not frames:
            return None, [f"增益 {gain:g} 沒有取得影格"]
        return tile_metrics(frames, self.tiles), []

    def run(self) -> dict[str, Any]:
        P, cam = self.P, self.cam
        warns: list[str] = []
        cam.set_controls({"AeEnable": False})

        # ---- 1. 白平衡：自動一段時間後固定
        cam.set_controls({"AwbEnable": True})
        self.sleep(P.awb_settle_s)
        cg = cam.readback().get("ColourGains")
        if cg:
            cg = [round(float(v), 4) for v in cg]
            cam.set_controls({"AwbEnable": False, "ColourGains": tuple(cg)})
        else:
            warns.append("讀不到白平衡增益（ColourGains），白平衡維持自動")
        self._step("白平衡")

        # ---- 2. 增益
        samples: list[GainSample] = []
        rows: list[dict[str, Any]] = []
        for g in P.analogue_gains:
            stats, w = self._measure(g)
            warns += w
            b, s = combine_tiles(stats)
            samples.append(GainSample(g, b, s))
            rows.append({"gain": g, "brightness": b, "saturated_pct": s, "tiles": stats})
            self._step(f"增益 {g:g}")
        best, g_warns = choose_gain(samples, P)
        warns += g_warns

        # ---- 3. 固定並驗證
        final, w = self._measure(best)
        warns += w
        rb = cam.readback()
        self._step("固定並驗證")
        self.done = self.total
        self.progress(self.total, self.total, "完成")
        b, s = combine_tiles(final)
        return {"gain": best, "colour_gains": cg, "samples": rows,
                "final": {"brightness": b, "saturated_pct": s, "tiles": final},
                "readback": rb, "controls": cam.wanted, "warnings": warns}
