"""tuning.py：gain 與對焦的判斷規則、用假相機跑完整的自動調整。

程式來源：① pytest ③ 自行撰寫
"""

from __future__ import annotations

from typing import Any

import pytest

from conftest import FakeCamera
from pi_rig.config import load_config
from pi_rig.tuning import GainSample, TuneParams, Tuner, best_point, choose_gain, focus_warnings, frame_metrics

P = TuneParams.from_cfg(load_config()["tuning"])


def S(*rows: tuple[int, float | None, float | None]) -> list[GainSample]:
    return [GainSample(g, b, s) for g, b, s in rows]


# ---------------------------------------------------------------- gain
def test_choose_gain_smallest_in_range() -> None:
    g, w = choose_gain(S((0, 60, 0), (16, 80, 0), (32, 105, 0.2), (48, 130, 0.5), (64, 160, 2)), P)
    assert (g, w) == (32, [])


def test_choose_gain_order_independent_and_saturation_excluded() -> None:
    # gain 16 亮度在範圍內但過曝 ≥ 1%，不能選
    g, w = choose_gain(S((48, 140, 0.1), (16, 120, 1.5), (0, 90, 0)), P)
    assert (g, w) == (48, [])


def test_choose_gain_too_dark_takes_closest() -> None:
    g, w = choose_gain(S((0, 20, 0), (16, 40, 0), (32, 70, 0)), P)
    assert g == 32 and len(w) == 1 and "太暗" in w[0]


def test_choose_gain_too_bright_takes_closest() -> None:
    g, w = choose_gain(S((0, 170, 0.5), (16, 200, 0.9)), P)
    assert g == 0 and len(w) == 1 and "太亮" in w[0]


def test_choose_gain_all_saturated() -> None:
    g, w = choose_gain(S((0, 140, 12.0), (16, 160, 20.0)), P)
    assert g == 0 and len(w) == 1 and "仍過曝" in w[0]


def test_choose_gain_brightness_not_changing() -> None:
    g, w = choose_gain(S((0, 120, 0), (16, 121, 0), (32, 122, 0)), P)
    assert g == 0 and any("不隨 gain 改變" in x for x in w)


def test_choose_gain_no_frames() -> None:
    g, w = choose_gain(S((16, None, None), (0, None, None)), P)
    assert g == 0 and "沒有取得影格" in w[0]
    assert choose_gain([], P)[0] == 0


# ---------------------------------------------------------------- 對焦
def test_best_point() -> None:
    assert best_point([[0, 1.0], [50, None], [100, 5.0], [150, 3.0]], 0) == (100, 5.0)
    assert best_point([[0, None]], 7) == (7, 0.0)


def _fw(**kw: Any) -> list[str]:
    args = {"best": 435, "peak": 500.0, "final": 480.0, "coarse": [[0, 10.0], [450, 400.0]], "readback": 435, **kw}
    return focus_warnings(args["best"], args["peak"], args["final"], args["coarse"], args["readback"], P)


def test_focus_warnings() -> None:
    assert _fw() == []
    assert any("曲線太平" in w for w in _fw(coarse=[[0, 200.0], [450, 400.0]]))
    assert any("掃描邊界" in w for w in _fw(best=P.focus_max))
    assert any("低於掃描峰值" in w for w in _fw(final=100.0))
    assert any("無法驗證" in w for w in _fw(final=None))
    assert any("讀回" in w for w in _fw(readback=400))
    assert any("清晰度都是 0" in w for w in _fw(peak=0.0, final=0.0, coarse=[[0, 0.0], [50, 0.0]]))


def test_frame_metrics(fake_cams: list[FakeCamera]) -> None:
    c = fake_cams[0]
    c.set_controls({"gain": 48, "focus_absolute": 437})
    m = frame_metrics(c.frames_after(0.0, 3, 1.0))
    assert m is not None
    assert m["brightness"] == pytest.approx(108, abs=3)
    assert m["saturated_pct"] == 0
    c.set_controls({"focus_absolute": 0})
    blurred = frame_metrics(c.frames_after(0.0, 2, 1.0))
    assert blurred is not None and blurred["sharpness"] < m["sharpness"] / 10
    assert frame_metrics([]) is None


# ---------------------------------------------------------------- 完整的自動調整（假相機）
def test_tuner_run(fake_cams: list[FakeCamera]) -> None:
    progress: list[tuple[int, int, str]] = []
    res = Tuner(fake_cams, P, progress=lambda d, t, s: progress.append((d, t, s)), sleep=lambda s: None).run()
    assert set(res) == {0, 1}
    # gain：cam0 亮度 60 + gain → 48（亮度 108）；cam1 亮度 90 + gain → 16（亮度 106）
    assert res[0]["gain"]["best"] == 48 and res[1]["gain"]["best"] == 16
    # 對焦：各自取最清晰的值（目標 437、612，細掃間隔 5）
    assert abs(res[0]["focus"]["best"] - 437) <= 5
    assert abs(res[1]["focus"]["best"] - 612) <= 5
    for i, c in enumerate(fake_cams):
        r = res[i]
        assert r["warnings"] == [], r["warnings"]
        assert c.controls["focus_absolute"] == r["focus"]["best"]     # 固定在最佳值
        assert c.controls["gain"] == r["gain"]["best"]
        assert r["readback"] == {"focus_absolute": r["focus"]["best"], "gain": r["gain"]["best"]}
        assert len(r["gain"]["samples"]) == len(P.gain_values)
        assert len(r["focus"]["coarse"]) == len(range(P.focus_min, P.focus_max + 1, P.focus_coarse_step))
        assert r["focus"]["fine"]
        assert {"focus_automatic_continuous": 0} in c.set_log
    assert progress[-1][0] == progress[-1][1] and progress[-1][2] == "完成"
    assert [d for d, _, _ in progress] == sorted(d for d, _, _ in progress)


def test_tuner_warns_without_texture() -> None:
    cams = [FakeCamera(0, texture=False)]
    res = Tuner(cams, P, sleep=lambda s: None).run()
    assert any("清晰度" in w for w in res[0]["focus"]["warnings"])
