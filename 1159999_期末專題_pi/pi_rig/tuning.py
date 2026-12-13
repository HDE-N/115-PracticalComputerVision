"""自動調整相機參數（PLAN.md 第 2.4 節）：每台相機各自調整 gain 與對焦，固定在最佳值並驗證。

- gain（先調）：亮度在 brightness_min–max 且過曝 < saturated_max_pct 的 gain 中取最小（gain 越小雜訊越少）。
  不用清晰度挑 gain：gain 越高雜訊越多，Laplacian 變異數也越高，會挑到畫質較差的值。
- 對焦（後調）：清晰度最高的 focus_absolute。所有相機同步粗掃，再各自在最佳值 ±fine_half 細掃，
  最後從略低的值回到最佳值並驗證（同原資料夾 software_autofocus）。
- 亮度、過曝、清晰度都以 1/2 尺寸解碼計算，每個設定取數張影格的中位數。
- 其他控制項（sharpness、曝光、白平衡）不調整，維持 pi.yaml 的值。

判斷規則（choose_gain、best_point、focus_warnings）是純函式；Tuner 透過相機物件的
set_controls / get_controls / frames_after 操作，測試時用假相機。

程式來源：
  ① numpy median；OpenCV（經 cameras.decode_reduced、image_stats）
  ② 對焦掃描的步驟、驗證與警告移植自原資料夾 common/pi_common.py 的 software_autofocus（數值與判斷不變）；
     gain 的規則來自原資料夾 S1/README.md 第 4 步（原本是手動調整）
  ③ 自行撰寫：gain 的自動判斷與警告、分成純函式、每台相機的結果整理
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from pi_rig.cameras import Frame, decode_reduced, image_stats

SETTLE_EXTRA_FIRST_S = 0.8     # 第一次設定後多等一下（鏡頭從遠處移動，同原版）
FRAME_TIMEOUT_S = 2.0


class TunableCamera(Protocol):
    cam_id: int

    def set_controls(self, controls: dict[str, Any]) -> list[str]: ...
    def get_controls(self, names: list[str]) -> dict[str, int]: ...
    def frames_after(self, t_mono: float, n: int, timeout: float) -> list[Frame]: ...


@dataclass(frozen=True)
class TuneParams:
    gain_values: tuple[int, ...]
    brightness_min: float
    brightness_max: float
    saturated_max_pct: float
    gain_settle_s: float
    gain_frames: int
    min_brightness_span: float
    focus_min: int
    focus_max: int
    focus_coarse_step: int
    focus_fine_half: int
    focus_fine_step: int
    focus_settle_s: float
    focus_frames: int
    final_min_ratio: float
    flat_curve_ratio: float

    @classmethod
    def from_cfg(cls, t: dict[str, Any]) -> TuneParams:
        return cls(
            gain_values=tuple(sorted(int(v) for v in t["gain_values"])),
            brightness_min=float(t["brightness_min"]), brightness_max=float(t["brightness_max"]),
            saturated_max_pct=float(t["saturated_max_pct"]), gain_settle_s=float(t["gain_settle_s"]),
            gain_frames=int(t["gain_frames"]), min_brightness_span=float(t["min_brightness_span"]),
            focus_min=int(t["focus_min"]), focus_max=int(t["focus_max"]),
            focus_coarse_step=int(t["focus_coarse_step"]), focus_fine_half=int(t["focus_fine_half"]),
            focus_fine_step=int(t["focus_fine_step"]), focus_settle_s=float(t["focus_settle_s"]),
            focus_frames=int(t["focus_frames"]), final_min_ratio=float(t["final_min_ratio"]),
            flat_curve_ratio=float(t["flat_curve_ratio"]),
        )


# ---------------------------------------------------------------- 判斷規則（純函式）
@dataclass(frozen=True)
class GainSample:
    gain: int
    brightness: float | None
    saturated_pct: float | None


def choose_gain(samples: Sequence[GainSample], P: TuneParams) -> tuple[int, list[str]]:
    """依亮度規則選 gain，回傳 (gain, 警告)。

    1. 亮度在範圍內且過曝 < 上限的 gain 中取最小；
    2. 沒有時，在過曝 < 上限的 gain 中取亮度最接近範圍的，並警告；
    3. 每個 gain 都過曝時取最小的 gain，並警告；
    另外，各 gain 的亮度差 < min_brightness_span 時警告（相機可能仍在自動曝光）。
    """
    # (gain, 亮度, 過曝 %)：只用有取得影格的
    valid = sorted((s.gain, float(s.brightness), float(s.saturated_pct)) for s in samples
                   if s.brightness is not None and s.saturated_pct is not None)
    if not valid:
        return (min(s.gain for s in samples) if samples else 0), ["沒有取得影格，無法判斷亮度（gain 不變更）"]
    warns: list[str] = []
    bs = [b for _, b, _ in valid]
    if max(bs) - min(bs) < P.min_brightness_span:
        warns.append(f"亮度不隨 gain 改變（{min(bs):.0f}–{max(bs):.0f}），相機可能仍在自動曝光")
    lo, hi, sat = P.brightness_min, P.brightness_max, P.saturated_max_pct
    not_sat = [v for v in valid if v[2] < sat]
    good = [v for v in not_sat if lo <= v[1] <= hi]
    if good:
        return good[0][0], warns
    if not_sat:
        def dist(v: tuple[int, float, float]) -> float:
            return lo - v[1] if v[1] < lo else v[1] - hi

        g, b, _ = min(not_sat, key=lambda v: (dist(v), v[0]))
        hint = "太暗，請加強照明" if b < lo else "太亮，請調暗照明"
        warns.append(f"沒有亮度 {lo:g}–{hi:g} 且過曝 < {sat:g}% 的 gain；取最接近的 gain {g}（亮度 {b:.0f}，{hint}）")
        return g, warns
    g, _, s = valid[0]
    warns.append(f"gain {g} 仍過曝 {s:.1f}%（≥ {sat:g}%），請調暗照明或避開強光")
    return g, warns


def best_point(points: Sequence[Sequence[float | None]], default: int) -> tuple[int, float]:
    """[(值, 清晰度)] 中清晰度最高的一點；沒有有效的點時回傳 (default, 0)。"""
    pts = [(int(v), float(s)) for v, s in points if v is not None and s is not None]
    if not pts:
        return default, 0.0
    v, s = max(pts, key=lambda p: p[1])
    return v, s


def focus_warnings(best: int, peak: float, final: float | None, coarse: Sequence[Sequence[float | None]],
                   readback: int | None, P: TuneParams) -> list[str]:
    """對焦結果的警告（同原版 software_autofocus）。"""
    warns = []
    coarse_vals = [float(s) for _, s in coarse if s is not None]
    if peak <= 0:   # 本專案新增：全部為 0 時原版的「曲線太平」判斷（峰值 < 3 × 最小值）不成立
        warns.append("清晰度都是 0（畫面全黑或完全沒有紋理）")
    elif coarse_vals and peak < P.flat_curve_ratio * min(coarse_vals):
        warns.append("清晰度曲線太平（畫面中央缺少紋理或物體太遠），結果可能不可靠")
    if best in (P.focus_min, P.focus_max):
        warns.append(f"最佳值在掃描邊界 {best}，物體可能超出對焦範圍")
    if final is not None and peak > 0 and final < P.final_min_ratio * peak:
        warns.append(f"固定後清晰度 {final:.0f} 低於掃描峰值 {peak:.0f} 的 {P.final_min_ratio:.0%}"
                     "（物體或相機移動？），建議重做")
    if final is None:
        warns.append("固定後沒有取得影格，無法驗證")
    if readback != best:
        warns.append(f"focus_absolute 讀回 {readback}，與設定 {best} 不同")
    return warns


def frame_metrics(frames: Sequence[Frame]) -> dict[str, float] | None:
    """多張影格的亮度、過曝、清晰度中位數（1/2 尺寸解碼）。"""
    stats = []
    for f in frames:
        img = decode_reduced(f.data, 2)
        if img is not None:
            stats.append(image_stats(img))
    if not stats:
        return None
    return {k: float(np.median([s[k] for s in stats])) for k in stats[0]}


# ---------------------------------------------------------------- 執行
ProgressFn = Callable[[int, int, str], None]


class Tuner:
    """依序調整 gain 與對焦；run() 回傳 {cam_id: 結果}。所有相機同時掃描、各自挑選。"""

    def __init__(self, cams: Sequence[TunableCamera], P: TuneParams, *, progress: ProgressFn | None = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.cams = list(cams)
        self.P = P
        self.progress = progress or (lambda done, total, text: None)
        self.sleep = sleep
        self.clock = clock
        coarse = range(P.focus_min, P.focus_max + 1, P.focus_coarse_step)
        n_fine = len(range(-P.focus_fine_half, P.focus_fine_half + 1, P.focus_fine_step))
        self.total = len(P.gain_values) + len(coarse) + n_fine + 2
        self.done = 0

    def _step(self, text: str) -> None:
        self.done += 1
        self.progress(min(self.done, self.total), self.total, text)

    def _measure(self, values: dict[int, dict[str, int]], settle: float, n: int) -> dict[int, dict[str, float] | None]:
        """設定各相機的控制項 → 等待 → 取 n 張影格的統計。"""
        for c in self.cams:
            if c.cam_id in values:
                c.set_controls(values[c.cam_id])
        self.sleep(settle)
        t = self.clock()
        return {c.cam_id: frame_metrics(c.frames_after(t, n, FRAME_TIMEOUT_S))
                for c in self.cams if c.cam_id in values}

    def run(self) -> dict[int, dict[str, Any]]:
        P = self.P
        ids = [c.cam_id for c in self.cams]
        for c in self.cams:
            c.set_controls({"focus_automatic_continuous": 0})

        # ---- 1. gain
        gain_samples: dict[int, list[GainSample]] = {i: [] for i in ids}
        for k, g in enumerate(P.gain_values):
            m = self._measure({i: {"gain": g} for i in ids}, P.gain_settle_s + (SETTLE_EXTRA_FIRST_S if k == 0 else 0),
                              P.gain_frames)
            for i in ids:
                s = m.get(i)
                gain_samples[i].append(GainSample(g, s["brightness"] if s else None, s["saturated_pct"] if s else None))
            self._step(f"gain {g}")
        gains = {i: choose_gain(gain_samples[i], P) for i in ids}
        for c in self.cams:
            c.set_controls({"gain": gains[c.cam_id][0]})

        # ---- 2. 對焦：同步粗掃
        curves: dict[int, dict[str, list[list[float | None]]]] = {i: {"coarse": [], "fine": []} for i in ids}
        for k, v in enumerate(range(P.focus_min, P.focus_max + 1, P.focus_coarse_step)):
            m = self._measure({i: {"focus_absolute": v} for i in ids},
                              P.focus_settle_s + (SETTLE_EXTRA_FIRST_S if k == 0 else 0), P.focus_frames)
            for i in ids:
                s = m.get(i)
                curves[i]["coarse"].append([v, s["sharpness"] if s else None])
            self._step(f"粗掃對焦 {v}")
        # 各自細掃（最佳值 ±fine_half）
        fine_lists: dict[int, list[int]] = {}
        for i in ids:
            b, _ = best_point(curves[i]["coarse"], P.focus_min)
            fine_lists[i] = list(range(max(P.focus_min, b - P.focus_fine_half),
                                       min(P.focus_max, b + P.focus_fine_half) + 1, P.focus_fine_step))
        n_fine = max((len(v) for v in fine_lists.values()), default=0)
        for k in range(n_fine):
            vals = {i: {"focus_absolute": lst[k]} for i, lst in fine_lists.items() if k < len(lst)}
            m = self._measure(vals, P.focus_settle_s + (SETTLE_EXTRA_FIRST_S if k == 0 else 0), P.focus_frames)
            for i, ctrl in vals.items():
                s = m.get(i)
                curves[i]["fine"].append([ctrl["focus_absolute"], s["sharpness"] if s else None])
            self._step("細掃對焦 " + "、".join(f"cam{i}={c['focus_absolute']}" for i, c in vals.items()))

        # ---- 3. 固定：從略低的值回到最佳值（減少鏡頭回差），再驗證
        best = {i: best_point(curves[i]["coarse"] + curves[i]["fine"], P.focus_min) for i in ids}
        for c in self.cams:
            c.set_controls({"focus_absolute": max(P.focus_min, best[c.cam_id][0] - P.focus_fine_half)})
        self.sleep(P.focus_settle_s)
        final = self._measure({i: {"focus_absolute": best[i][0]} for i in ids}, P.focus_settle_s + 0.5,
                              P.focus_frames + 1)
        self._step("固定並驗證")

        result: dict[int, dict[str, Any]] = {}
        for c in self.cams:
            i = c.cam_id
            rb = c.get_controls(["focus_absolute", "gain"])
            v, peak = best[i]
            fin = final.get(i)
            f_warns = focus_warnings(v, peak, None if fin is None else fin["sharpness"], curves[i]["coarse"],
                                     rb.get("focus_absolute"), P)
            g, g_warns = gains[i]
            if rb.get("gain") != g:
                g_warns = [*g_warns, f"gain 讀回 {rb.get('gain')}，與設定 {g} 不同"]
            result[i] = {
                "gain": {"best": g, "samples": [[s.gain, s.brightness, s.saturated_pct] for s in gain_samples[i]],
                         "warnings": g_warns},
                "focus": {"best": v, "peak_sharpness": round(peak, 1),
                          "final_sharpness": None if fin is None else round(fin["sharpness"], 1),
                          "coarse": curves[i]["coarse"], "fine": curves[i]["fine"], "warnings": f_warns},
                "final": fin, "readback": rb, "warnings": g_warns + f_warns,
            }
        self.done = self.total
        self.progress(self.total, self.total, "完成")
        return result
