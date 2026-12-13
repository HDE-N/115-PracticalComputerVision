"""config.py：讀取與預設值、控制項合併、寫回每台相機的值。

程式來源：① pytest、PyYAML ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pi_rig import config as config_mod
from pi_rig.config import ConfigError, load_config, load_yaml, wanted_controls, write_camera_controls


def test_load_real_config_and_defaults() -> None:
    cfg = load_config()
    assert [c["id"] for c in cfg["cameras"]] == [0, 1]
    assert cfg["default_profile"] == "object"
    for section, defaults in config_mod.DEFAULTS.items():
        assert set(defaults) <= set(cfg[section]), section
    assert cfg["tuning"]["brightness_min"] == 100 and cfg["tuning"]["brightness_max"] == 150
    assert cfg["tuning"]["saturated_max_pct"] == 1.0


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
