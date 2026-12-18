"""config.py：讀取與預設值、控制項合併、寫回每台相機的值；B0397 的 quadcam 檢查、quad_controls、write_yaml_value。

程式來源：① pytest、PyYAML ③ 自行撰寫
"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from pi_rig import config as config_mod
from pi_rig.config import (
    ConfigError,
    load_config,
    load_yaml,
    quad_controls,
    wanted_controls,
    write_camera_controls,
    write_yaml_value,
)


def test_load_real_config_and_defaults() -> None:
    cfg = load_config()
    assert [c["id"] for c in cfg["cameras"]] == [0, 1]
    assert cfg["default_profile"] == "object"
    for section, defaults in config_mod.DEFAULTS.items():
        assert set(defaults) <= set(cfg[section]), section
    assert cfg["tuning"]["brightness_min"] == 100 and cfg["tuning"]["brightness_max"] == 150
    assert cfg["tuning"]["saturated_max_pct"] == 1.0
    q = cfg["quadcam"]
    assert q["sensor"] == [4056, 3040] and q["bit_depth"] == 12 and q["jpeg_quality"] == 90
    assert sorted(q["tiles"]) == [0, 1, 2, 3] and set(q["display_rotation"]) == {0, 1, 2, 3}
    assert all(v in (0, 90, 180, 270) for v in q["display_rotation"].values())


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
    assert "controls" not in wanted_controls(cfg, "object", 0)            # USB 相機不收 B0397 的控制項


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
    value = {"ExposureTime": 20000, "AnalogueGain": 2.5, "ColourGains": [1.9, 1.5]}
    write_yaml_value(pi_yaml, ["profiles", "room", "controls"], value)     # 沒有 → 加在 room 的最後
    cfg = load_yaml(pi_yaml)
    assert cfg["profiles"]["room"] == {**orig["room"], "controls": value}
    assert cfg["profiles"]["outdoor"] == orig["outdoor"] and cfg["profiles"]["object"] == orig["object"]
    assert "    controls: {ExposureTime: 20000, AnalogueGain: 2.5, ColourGains: [1.9, 1.5]}" in pi_yaml.read_text(
        encoding="utf-8")
    # 多行的區塊（cameras）整個換成一行
    write_yaml_value(pi_yaml, ["profiles", "object", "cameras"], {0: {"gain": 1}})
    cfg = load_yaml(pi_yaml)
    assert cfg["profiles"]["object"]["cameras"] == {0: {"gain": 1}}
    assert cfg["profiles"]["object"]["controls"] == orig["object"]["controls"]   # 後面的鍵保留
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


BASE = {"cameras": [{"id": 0, "device": "/dev/a"}], "stream": {"width": 2048, "height": 1536, "fps": 30},
        "profiles": {"object": {"focus_absolute": 300}}}


def test_load_defaults_fill_missing_sections(tmp_path: Path) -> None:
    cfg = load_config(_write(tmp_path, BASE))
    assert cfg["web"]["port"] == 8000
    assert cfg["storage"]["allow_sd_card"] is False
    assert cfg["controls"] == {}


@pytest.mark.parametrize(("patch", "msg"), [
    ({"cameras": []}, "cameras"),
    ({"cameras": [{"id": 0}]}, "device"),
    ({"cameras": [{"id": 0, "device": "/a"}, {"id": 0, "device": "/b"}]}, "重複"),
    ({"stream": {"width": 1}}, "stream"),
    ({"profiles": {}}, "profiles"),
    ({"default_profile": "nope"}, "default_profile"),
])
def test_load_errors(tmp_path: Path, patch: dict, msg: str) -> None:
    with pytest.raises(ConfigError, match=msg):
        load_config(_write(tmp_path, {**BASE, **patch}))


def test_wanted_controls_merge_order() -> None:
    cfg = {"controls": {"gain": 0, "sharpness": 0, "focus_absolute": 1},
           "profiles": {"object": {"focus_absolute": 300, "cameras": {0: {"focus_absolute": 150, "gain": 16},
                                                                      "1": {"gain": 32}}}}}
    assert wanted_controls(cfg, None, 0) == {"gain": 0, "sharpness": 0, "focus_absolute": 1}
    assert wanted_controls(cfg, "object", 0) == {"gain": 16, "sharpness": 0, "focus_absolute": 150}
    assert wanted_controls(cfg, "object", 1) == {"gain": 32, "sharpness": 0, "focus_absolute": 300}   # 鍵是字串也可以
    assert wanted_controls(cfg, "object", 2) == {"gain": 0, "sharpness": 0, "focus_absolute": 300}
    with pytest.raises(ConfigError, match="nope"):
        wanted_controls(cfg, "nope", 0)


def test_write_camera_controls_merges_and_keeps_comments(pi_yaml: Path) -> None:
    before = pi_yaml.read_text(encoding="utf-8")
    orig = load_yaml(pi_yaml)["profiles"]["object"]["cameras"]          # 實際 pi.yaml 的值（會隨實機儲存改變）
    assert set(orig) == {0, 1} and all("focus_absolute" in v for v in orig.values())
    write_camera_controls(pi_yaml, "object", {0: {"gain": 48, "focus_absolute": 437}, 1: {"gain": 16}}, note="測試")
    after = pi_yaml.read_text(encoding="utf-8")
    cfg = load_yaml(pi_yaml)
    cams = cfg["profiles"]["object"]["cameras"]
    assert cams[0] == {"focus_absolute": 437, "gain": 48}
    assert cams[1] == {**orig[1], "gain": 16}                 # 原本的 focus_absolute 保留
    assert orig[1].get("gain") != 16                          # 確保 cam1 那一行確實改變（下面的 3 行）
    assert cfg["profiles"]["object"]["focus_absolute"] == 300
    assert cfg["profiles"]["room"] == {"focus_absolute": 100}
    assert "# 各相機個別覆寫（測試）" in after
    assert "    # B0397（2026-12-18 P5a 驗收" in after                 # cameras 區塊後、controls 前的註解保留
    # 其他行（含註解）不變：只有 cameras 區塊的 3 行不同
    diff = [(a, b) for a, b in zip(before.splitlines(), after.splitlines(), strict=True) if a != b]
    assert len(diff) == 3
    assert load_config(pi_yaml)["tuning"] == load_config(config_mod.DEFAULT_CONFIG)["tuning"]
    assert not pi_yaml.with_name("pi.yaml.tmp").exists()


def test_write_camera_controls_adds_block_when_missing(pi_yaml: Path) -> None:
    orig = load_yaml(pi_yaml)["profiles"]["object"]["cameras"]
    write_camera_controls(pi_yaml, "room", {0: {"focus_absolute": 90, "gain": 0}})
    cfg = load_yaml(pi_yaml)
    assert cfg["profiles"]["room"] == {"focus_absolute": 100, "cameras": {0: {"focus_absolute": 90, "gain": 0}}}
    assert cfg["profiles"]["outdoor"] == {"focus_absolute": 0}
    assert cfg["profiles"]["object"]["cameras"] == orig


def test_write_camera_controls_errors_keep_file(pi_yaml: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = pi_yaml.read_text(encoding="utf-8")
    with pytest.raises(ConfigError, match="沒有 nope"):
        write_camera_controls(pi_yaml, "nope", {0: {"gain": 1}})
    # 驗證失敗：讀回的值不同 → 不改原檔、刪除暫存檔
    monkeypatch.setattr(config_mod, "load_yaml", lambda p: {"profiles": {}})
    with pytest.raises(ConfigError, match="驗證失敗"):
        write_camera_controls(pi_yaml, "object", {0: {"gain": 1}})
    assert pi_yaml.read_text(encoding="utf-8") == before
    assert not pi_yaml.with_name("pi.yaml.tmp").exists()
