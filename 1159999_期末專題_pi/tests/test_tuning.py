"""tuning.py：增益的判斷規則、4 格合成、用假 B0397 跑完整的自動調整（白平衡 → 增益）。

程式來源：① pytest ③ 自行撰寫
P5a（2026-12-18）：刪 USB 對焦掃描的測試；增益改成小數；加 4 格合成與 QuadTuner。
"""

from __future__ import annotations

from typing import Any

import pytest

from conftest import FakeQuad
from pi_rig.config import load_config
from pi_rig.tuning import GainSample, QuadTuner, TuneParams, choose_gain, combine_tiles, tile_metrics

P = TuneParams.from_cfg(load_config()["tuning"])


def S(*rows: tuple[float, float | None, float | None]) -> list[GainSample]:
    return [GainSample(g, b, s) for g, b, s in rows]


# ---------------------------------------------------------------- 增益（規則同 USB 時，增益改成小數）
def test_params_from_real_config() -> None:
    assert P.analogue_gains == (1.0, 1.5, 2.0, 3.0, 4.0, 6.0, 8.0, 12.0, 16.0)
    assert (P.brightness_min, P.brightness_max, P.saturated_max_pct) == (100.0, 150.0, 1.0)


def test_choose_gain_smallest_in_range() -> None:
    g, w = choose_gain(S((1, 60, 0), (1.5, 80, 0), (2, 105, 0.2), (3, 130, 0.5), (4, 160, 2)), P)
    assert (g, w) == (2.0, [])


def test_choose_gain_order_independent_and_saturation_excluded() -> None:
    # 增益 1.5 亮度在範圍內但過曝 ≥ 1%，不能選
    g, w = choose_gain(S((3, 140, 0.1), (1.5, 120, 1.5), (1, 90, 0)), P)
    assert (g, w) == (3.0, [])


def test_choose_gain_too_dark_takes_closest() -> None:
    g, w = choose_gain(S((1, 20, 0), (1.5, 40, 0), (2, 70, 0)), P)
    assert g == 2.0 and len(w) == 1 and "太暗" in w[0]


def test_choose_gain_too_bright_takes_closest() -> None:
    g, w = choose_gain(S((1, 170, 0.5), (1.5, 200, 0.9)), P)
    assert g == 1.0 and len(w) == 1 and "太亮" in w[0]


def test_choose_gain_all_saturated() -> None:
    g, w = choose_gain(S((1, 140, 12.0), (1.5, 160, 20.0)), P)
    assert g == 1.0 and len(w) == 1 and "仍過曝" in w[0]


def test_choose_gain_brightness_not_changing() -> None:
    g, w = choose_gain(S((1, 120, 0), (1.5, 121, 0), (2, 122, 0)), P)
    assert g == 1.0 and any("不隨增益改變" in x for x in w)


def test_choose_gain_no_frames() -> None:
    g, w = choose_gain(S((1.5, None, None), (1, None, None)), P)
    assert g == 1.0 and "沒有取得影格" in w[0]
    assert choose_gain([], P)[0] == 1.0


# ---------------------------------------------------------------- 4 格
def test_tile_metrics_and_combine(fake_quad: FakeQuad) -> None:
    fake_quad.set_controls({"AnalogueGain": 2.0})
    st = tile_metrics(fake_quad.frames_after(0.0, 2, 1.0), fake_quad.tiles)
    assert st is not None and set(st) == {0, 1, 2, 3}
    for rx, base in fake_quad.base.items():                     # 亮度 ≈ 基準亮度 × 增益（JPEG 誤差）
        assert abs(st[rx]["brightness"] - base * 2.0) < 3, (rx, st[rx])
        assert st[rx]["saturated_pct"] == 0 and st[rx]["sharpness"] > 0
    b, s = combine_tiles(st)
    assert abs(b - 75.0) < 3 and s == 0                        # 中位數 (70 + 80) / 2
    b, s = combine_tiles({0: {"brightness": 10, "saturated_pct": 0.5}, 1: {"brightness": 200, "saturated_pct": 3.0},
                          2: {"brightness": 100, "saturated_pct": 0.0}})
    assert (b, s) == (100.0, 3.0)                              # 亮度取中位數、過曝取最大
    assert combine_tiles(None) == (None, None) and tile_metrics([], fake_quad.tiles) is None


# ---------------------------------------------------------------- QuadTuner
def _run(cam: FakeQuad, cfg: dict[str, Any]) -> tuple[dict[str, Any], list[tuple[int, int, str]]]:
    progress: list[tuple[int, int, str]] = []
    res = QuadTuner(cam, TuneParams.from_cfg(cfg["tuning"]), cam.tiles,
                    progress=lambda d, t, s: progress.append((d, t, s)), sleep=lambda s: None).run()
    return res, progress


def test_quad_tuner(fake_quad: FakeQuad, cfg: dict[str, Any]) -> None:
    fake_quad.set_controls({"ExposureTime": 10000, "AnalogueGain": 4.0, "AwbEnable": True})
    res, progress = _run(fake_quad, cfg)
    # 4 格基準亮度 30 / 35 / 40 / 45：增益 2 時中位數 75（太暗），增益 3 時 112.5 → 3
    assert res["gain"] == 3.0 and res["warnings"] == [], res["warnings"]
    assert res["colour_gains"] == [1.9, 1.5]
    assert [s["gain"] for s in res["samples"]] == list(P.analogue_gains)
    assert abs(res["final"]["brightness"] - 112.5) < 4 and res["final"]["saturated_pct"] == 0
    assert set(res["final"]["tiles"]) == {0, 1, 2, 3}
    # 手動曝光 → 白平衡先自動再固定；曝光不變；結果留在相機上
    assert fake_quad.set_log[1:4] == [{"AeEnable": False}, {"AwbEnable": True},
                                      {"AwbEnable": False, "ColourGains": (1.9, 1.5)}]
    assert res["controls"] == {"ExposureTime": 10000, "AnalogueGain": 3.0, "AwbEnable": False,
                               "ColourGains": [1.9, 1.5], "AeEnable": False}
    n = len(P.analogue_gains) + 2                                # 白平衡 + 每個增益 + 固定
    assert progress[-1] == (n, n, "完成")


def test_quad_tuner_too_dark(cfg: dict[str, Any]) -> None:
    cam = FakeQuad(cfg, base=(3.0, 3.0, 4.0, 4.0))
    res, _ = _run(cam, cfg)
    assert res["gain"] == 16.0 and any("太暗" in w for w in res["warnings"])


class _NoEffect(FakeQuad):
    """增益設定後讀回不變（相機沒有套用）、讀不到白平衡增益。"""

    def readback(self, md: dict[str, Any] | None = None) -> dict[str, Any]:
        return {**super().readback(), "AnalogueGain": 1.0, "ColourGains": None}


def test_quad_tuner_controls_not_applied(cfg: dict[str, Any]) -> None:
    res, _ = _run(_NoEffect(cfg), cfg)
    w = res["warnings"]
    assert any("讀不到白平衡增益" in x for x in w) and res["colour_gains"] is None
    # 增益 1 讀回相同 → 有量到；其他增益都沒有生效 → 略過；只剩增益 1 → 選 1（太暗、亮度不隨增益改變）
    assert sum("沒有生效" in x for x in w) == len(P.analogue_gains) - 1
    assert [s["brightness"] is not None for s in res["samples"]] == [True, *[False] * (len(P.analogue_gains) - 1)]
    assert res["gain"] == 1.0 and any("太暗" in x for x in w) and any("不隨增益改變" in x for x in w)


@pytest.mark.parametrize("gains", [[16, 1, 2], [2.0, 1.0]])
def test_params_sorted(gains: list[float]) -> None:
    t = {**load_config()["tuning"], "analogue_gains": gains}
    assert list(TuneParams.from_cfg(t).analogue_gains) == sorted(float(g) for g in gains)
