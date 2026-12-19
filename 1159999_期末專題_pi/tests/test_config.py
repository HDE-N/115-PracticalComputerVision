"""config.py：讀取與預設值、B0397 的 quadcam 檢查、quad_controls、write_yaml_value。

程式來源：① pytest、PyYAML ③ 自行撰寫
P5d（2026-12-19）：刪除 USB 相機的測試（cameras、stream 的檢查、wanted_controls、write_camera_controls）；
  加 USB 時代的鍵留著時忽略、record 的新預設值（preview_fps、sensor_lag_max_ms）。
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from pi_rig import config as config_mod
from pi_rig.config import ConfigError, load_config, load_yaml, quad_controls, write_yaml_value


def test_load_real_config_and_defaults() -> None:
    cfg = load_config()
    assert cfg["default_profile"] == "object"
    assert set(cfg["profiles"]) == {"object", "room", "outdoor"}
    assert not {"cameras", "stream", "controls"} & set(cfg)                 # USB 的段落已刪除（P5d）
    for section, defaults in config_mod.DEFAULTS.items():
        assert set(defaults) <= set(cfg[section]), section
    assert cfg["tuning"]["brightness_min"] == 100 and cfg["tuning"]["brightness_max"] == 150
    assert cfg["tuning"]["saturated_max_pct"] == 1.0
    q = cfg["quadcam"]
    assert q["sensor"] == [4056, 3040] and q["bit_depth"] == 12 and q["jpeg_quality"] == 90
    assert sorted(q["tiles"]) == [0, 1, 2, 3] and set(q["display_rotation"]) == {0, 1, 2, 3}
    assert all(v in (0, 90, 180, 270) for v in q["display_rotation"].values())
    r = cfg["record"]                                                       # PLAN.md 第 10.15 節
    assert r["preview_fps"] == 2 and r["sensor_lag_max_ms"] == 1000 and r["segment_s"] == 60


# ---------------------------------------------------------------- quadcam（B0397）
@pytest.mark.parametrize(("patch", "msg"), [
    ({"sensor": [4055, 3040]}, "偶數"),
    ({"tiles": {0: [0, 0], 1: [0, 1], 2: [1, 0]}}, "RX 0–3"),
    ({"tiles": {0: [0, 0], 1: [0, 1], 2: [1, 0], 3: [1, 0]}}, "佔滿"),
    ({"tiles": {0: [0, 0], 1: [0, 1], 2: [1, 0], 3: [2, 2]}}, "佔滿"),
    ({"display_rotation": {0: 0, 1: 45, 2: 0, 3: 0}}, "display_rotation"),
    ({"display_rotation": {0: 0}}, "display_rotation"),
])
def test_quadcam_errors(tmp_path: Path, patch: dict, msg: str) -> None:
    with pytest.raises(ConfigError, match=msg):
        load_config(_write(tmp_path, {**BASE, "quadcam": patch}))


def test_quadcam_keys_normalized(tmp_path: Path) -> None:
    # 鍵寫成字串（'0':）也可以；safe_dump 會排序鍵，同一層不能混用字串與整數
    q = {"tiles": {"0": [1, 1], "1": [0, 1], "2": [1, 0], "3": [0, 0]},
         "display_rotation": {"0": 90, "1": 0, "2": 0, "3": 270}}
    cfg = load_config(_write(tmp_path, {**BASE, "quadcam": q}))
    assert cfg["quadcam"]["tiles"] == {0: [1, 1], 1: [0, 1], 2: [1, 0], 3: [0, 0]}
    assert cfg["quadcam"]["display_rotation"] == {0: 90, 1: 0, 2: 0, 3: 270}
    assert cfg["quadcam"]["jpeg_quality"] == 90                           # 其他鍵用預設值


def test_quad_controls() -> None:
    cfg = load_config()
    fixed = {"AeEnable": False, "Sharpness": 0.0}
    assert cfg["quadcam"]["default_controls"]["ExposureTime"] == 8333      # 60 Hz 燈光不產生光柵（2026-12-18）
    assert quad_controls(cfg, None) == {**fixed, "ExposureTime": 8333, "AnalogueGain": 1.0, "AwbEnable": True}
    assert cfg["profiles"]["room"] is None                                 # 還沒有設定值（room:）
    assert quad_controls(cfg, "room") == quad_controls(cfg, None)          # 沒有 controls：預設值
    obj = cfg["profiles"]["object"]["controls"]
    assert quad_controls(cfg, "object") == {**fixed, "ExposureTime": 8333, "AnalogueGain": 1.0, **obj,
                                            "AwbEnable": "ColourGains" not in obj,
                                            **({"ColourGains": tuple(obj["ColourGains"])} if "ColourGains" in obj
                                               else {})}
    c2 = copy.deepcopy(cfg)
    c2["profiles"]["object"]["controls"] = {"AnalogueGain": 2.0, "ColourGains": [1.8, 1.6]}
    assert quad_controls(c2, "object") == {**fixed, "ExposureTime": 8333, "AnalogueGain": 2.0,
                                           "ColourGains": (1.8, 1.6), "AwbEnable": False}
    with pytest.raises(ConfigError, match="nope"):
        quad_controls(cfg, "nope")


# ---------------------------------------------------------------- write_yaml_value
def _diff(before: str, after: str) -> list[tuple[str, str]]:
    return [(a, b) for a, b in zip(before.splitlines(), after.splitlines(), strict=True) if a != b]


def test_write_yaml_value_replace_line(pi_yaml: Path) -> None:
    before = pi_yaml.read_text(encoding="utf-8")
    write_yaml_value(pi_yaml, ["quadcam", "display_rotation"], {0: 0, 1: 90, 2: 180, 3: 270}, "測試")
    after = pi_yaml.read_text(encoding="utf-8")
    d = _diff(before, after)                                               # 只有那一行改變，其他行與註解不變
    assert len(d) == 1 and d[0][1] == "  display_rotation: {0: 0, 1: 90, 2: 180, 3: 270}  # 測試"
    assert load_config(pi_yaml)["quadcam"]["display_rotation"] == {0: 0, 1: 90, 2: 180, 3: 270}
    assert not pi_yaml.with_name("pi.yaml.tmp").exists()


def test_write_yaml_value_insert_and_replace_block(pi_yaml: Path) -> None:
    orig = load_yaml(pi_yaml)["profiles"]
    assert orig["room"] is None
    value = {"ExposureTime": 20000, "AnalogueGain": 2.5, "ColourGains": [1.9, 1.5]}
    write_yaml_value(pi_yaml, ["profiles", "room", "controls"], value)     # 沒有 → 加在 room（空的）之下
    cfg = load_yaml(pi_yaml)
    assert cfg["profiles"]["room"] == {"controls": value}
    assert cfg["profiles"]["outdoor"] == orig["outdoor"] and cfg["profiles"]["object"] == orig["object"]
    assert "    controls: {ExposureTime: 20000, AnalogueGain: 2.5, ColourGains: [1.9, 1.5]}" in pi_yaml.read_text(
        encoding="utf-8")
    # 多行的區塊（profiles.object：註解 + controls）整個換成一行；後面的鍵保留
    write_yaml_value(pi_yaml, ["profiles", "object"], {"controls": {"AnalogueGain": 2.0}})
    cfg = load_yaml(pi_yaml)
    assert cfg["profiles"]["object"] == {"controls": {"AnalogueGain": 2.0}}
    assert cfg["profiles"]["room"] == {"controls": value} and cfg["profiles"]["outdoor"] == orig["outdoor"]
    assert "  object: {controls: {AnalogueGain: 2.0}}" in pi_yaml.read_text(encoding="utf-8")
    assert load_config(pi_yaml)["profiles"]["room"]["controls"] == value


def test_write_yaml_value_errors_keep_file(pi_yaml: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = pi_yaml.read_text(encoding="utf-8")
    with pytest.raises(ConfigError, match=r"沒有 profiles\.nope"):
        write_yaml_value(pi_yaml, ["profiles", "nope", "controls"], {"AnalogueGain": 1.0})
    monkeypatch.setattr(config_mod, "load_yaml", lambda p: {"profiles": {}})
    with pytest.raises(ConfigError, match="驗證失敗"):
        write_yaml_value(pi_yaml, ["quadcam", "display_rotation"], {0: 90, 1: 0, 2: 0, 3: 0})
    assert pi_yaml.read_text(encoding="utf-8") == before
    assert not pi_yaml.with_name("pi.yaml.tmp").exists()


def _write(tmp_path: Path, data: dict) -> Path:
    p = tmp_path / "pi.yaml"
    p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return p


BASE = {"profiles": {"object": {"controls": {"AnalogueGain": 2.0}}}}


def test_load_defaults_fill_missing_sections(tmp_path: Path) -> None:
    cfg = load_config(_write(tmp_path, BASE))
    assert cfg["web"]["port"] == 8000
    assert cfg["storage"]["allow_sd_card"] is False
    assert cfg["record"]["preview_fps"] == 2 and cfg["record"]["sensor_lag_max_ms"] == 1000
    assert cfg["camera"] == {"ring_size": 6, "reconnect_after_s": 2.0}
    assert cfg["capture"] == {"timeout_s": 2.0, "controls_check": True}


def test_legacy_usb_keys_ignored(tmp_path: Path) -> None:
    """P5d 之前的 pi.yaml（USB 的 cameras、stream、controls、對焦）照樣讀得進來，這些鍵不檢查、不使用。"""
    old = {**BASE, "cameras": [], "stream": {"width": 1}, "controls": {"gain": 0},
           "profiles": {"object": {"focus_absolute": 300, "cameras": {0: {"gain": 16}},
                                   "controls": {"AnalogueGain": 2.0}}},
           "camera": {"ring_size": 4, "settle_before_controls_s": 0.5},
           "record": {"buffer_lag_max_ms": 200}}
    cfg = load_config(_write(tmp_path, old))
    assert cfg["camera"]["ring_size"] == 4 and cfg["record"]["sensor_lag_max_ms"] == 1000
    assert quad_controls(cfg, "object")["AnalogueGain"] == 2.0


@pytest.mark.parametrize(("patch", "msg"), [
    ({"profiles": {}}, "profiles"),
    ({"profiles": None}, "profiles"),
    ({"default_profile": "nope"}, "default_profile"),
])
def test_load_errors(tmp_path: Path, patch: dict, msg: str) -> None:
    with pytest.raises(ConfigError, match=msg):
        load_config(_write(tmp_path, {**BASE, **patch}))
