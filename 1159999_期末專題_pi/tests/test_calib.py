"""calib.py：對照原版 pi_calib（數值必須相同）、合成資料的正確性、排除、寫入 rig.yaml、標定狀態。

程式來源：① pytest、OpenCV（Rodrigues）、numpy、PyYAML；Python 標準函式庫 importlib、json、sys、types
          ② synth_calib（合成標定照片）③ 自行撰寫
"""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from pi_rig import calib
from pi_rig.config import load_yaml
from synth_calib import BASELINE_MM, BOARD_YAML, CALIB_YAML, K0, K1, MISMATCH, R1, T1, SynthRig

ORIG_DIR = Path(__file__).resolve().parents[2] / "1159999_期末專題"
ORIG_COMMON = ORIG_DIR / "common"
ORIG_PKG = "orig_pi_common_pkg"
FOCUS = {"cam0": 130, "cam1": 140}
SESSION = "20261213_120000"


def _load_original() -> Any:
    """以檔案路徑唯讀載入原資料夾的 common/pi_calib.py（不執行 common/__init__.py、不寫 .pyc、不改原資料夾）。

    pi_calib 以相對路徑 import .pi_common，所以先建立一個只有 __path__ 的套件，再依序載入兩個模組。
    """
    if not (ORIG_COMMON / "pi_calib.py").is_file():
        pytest.skip(f"找不到原資料夾 {ORIG_COMMON}")
    name = f"{ORIG_PKG}.pi_calib"
    if name in sys.modules:
        return sys.modules[name]
    pkg = types.ModuleType(ORIG_PKG)
    pkg.__path__ = [str(ORIG_COMMON)]
    sys.modules[ORIG_PKG] = pkg
    old = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        for sub in ("pi_common", "pi_calib"):
            spec = importlib.util.spec_from_file_location(f"{ORIG_PKG}.{sub}", ORIG_COMMON / f"{sub}.py")
            assert spec and spec.loader
            mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = mod
            spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return sys.modules[name]


def _session(synth: Any, base: Path) -> Path:
    return synth.write_session(base / SESSION)


def _norm(summary: dict) -> dict:
    """比較用：轉成 json 再讀回，去掉時間與 run 名稱。"""
    out = json.loads(json.dumps(summary))
    for k in ("time", "run", "seconds"):
        out.pop(k)
    return out


@pytest.fixture
def board_cfg() -> dict:
    return load_yaml(BOARD_YAML)


@pytest.fixture
def params() -> dict:
    return load_yaml(CALIB_YAML)


def test_params_same_as_original(params: dict, board_cfg: dict) -> None:
    """config/calib.yaml 的門檻 = 原版的預設值 = 原資料夾 params.yaml 的 calib 段；board.yaml 的數值同原資料夾。"""
    assert calib.merged_params(params) == calib.DEFAULT_PARAMS == calib.merged_params(None)
    if not (ORIG_DIR / "config" / "params.yaml").is_file():
        pytest.skip("找不到原資料夾的 config/params.yaml")
    assert params == load_yaml(ORIG_DIR / "config" / "params.yaml")["calib"]
    assert board_cfg == load_yaml(ORIG_DIR / "config" / "board.yaml")


# ---------------------------------------------------------------- 對照原版
def test_matches_original(synth: Any, tmp_path: Path, board_cfg: dict, params: dict) -> None:
    orig = _load_original()
    a, b = _session(synth, tmp_path / "a"), _session(synth, tmp_path / "b")
    mine = calib.run_calibration(a, board_cfg, [0, 1], params, BASELINE_MM, FOCUS)
    ref = orig.run_calibration(b, board_cfg, [0, 1], params, BASELINE_MM, FOCUS)
    # K、dist、R、T、RMS、每組誤差、剔除順序、建議重拍、門檻判定都相同
    assert _norm(mine) == _norm(ref)
    # 輸出的檔案也相同（偵測快取、每組誤差表、角點分布圖）
    assert (a / "calib" / "detections_cache.json").read_bytes() == (b / "calib" / "detections_cache.json").read_bytes()
    for name in ("per_group_errors.csv", "coverage_cam0.png", "coverage_cam1.png", "summary.json"):
        ma = (a / "calib" / mine["run"] / name).read_bytes()
        rb = (b / "calib" / ref["run"] / name).read_bytes()
        if name == "summary.json":
            assert _norm(json.loads(ma)) == _norm(json.loads(rb))
        else:
            assert ma == rb, name
    # rig.yaml 的內容：同一份結果轉出來，只有 source.tool 的文字不同
    pm, po = calib.rig_profile_from_summary(ref, a), orig.rig_profile_from_summary(ref, a)
    assert pm["source"].pop("tool") == calib.SOURCE_TOOL
    po["source"].pop("tool")
    assert pm == po


def test_board_counter_matches_original(synth: Any, board_cfg: dict) -> None:
    _load_original()
    ref = sys.modules[f"{ORIG_PKG}.pi_common"].BoardCounter(BOARD_YAML)   # BoardCounter 在原版 pi_common
    mine = calib.BoardCounter(board_cfg)
    assert mine.max_corners == ref.max_corners == 88
    for data in (synth.near, synth.groups[0][0], synth.groups[5][1]):
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
        assert mine.count(img) == ref.count(img)
    img = cv2.imdecode(np.frombuffer(synth.near, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
    assert mine.count(img) >= 6
    assert mine.count(np.full((240, 320, 3), 128, np.uint8)) == 0


# ---------------------------------------------------------------- 合成資料的正確性
def _rot_deg(Ra: np.ndarray, Rb: np.ndarray) -> float:
    return float(np.degrees(np.linalg.norm(cv2.Rodrigues(Ra @ Rb.T)[0])))


def test_synthetic_accuracy_exclude_and_baseline(synth: Any, tmp_path: Path, board_cfg: dict, params: dict) -> None:
    d = _session(synth, tmp_path)
    s = calib.run_calibration(d, board_cfg, [0, 1], params, BASELINE_MM, FOCUS)
    assert s["passed"], s["problems"]
    for c, K_true in ((0, K0), (1, K1)):
        ic = s["intrinsic"][c]
        K = np.asarray(ic["K"])
        assert abs(K[0, 0] / K_true[0, 0] - 1) < 0.005 and abs(K[1, 1] / K_true[1, 1] - 1) < 0.005, (c, K)
        assert ic["rms_px"] < 0.5 and ic["n_used"] >= len(synth.groups) - 2, ic["n_used"]
    ext = s["extrinsic"]
    assert abs(ext["baseline_mm"] / BASELINE_MM - 1) < 0.005, ext["baseline_mm"]
    assert _rot_deg(np.asarray(ext["R"]), R1) < 0.2
    assert np.linalg.norm(np.asarray(ext["T_mm"]) - T1) < 0.01 * BASELINE_MM
    assert s["baseline"]["err_pct"] < 0.5

    # 配錯的組：外參第 1 輪就被剔除，並建議重拍；其他組都採用
    bad = f"group_{MISMATCH + 1:05d}"
    assert ext["history"][0]["worst"] == bad and ext["history"][0]["rms_px"] > 1.0
    assert ext["n_used"] == ext["n_pairs_valid"] - 1 and ext["rms_px"] < 1.0
    assert s["groups"][bad]["stereo"]["used"] is False and s["groups"][bad]["suggest_retake"] is True
    assert not any(row["suggest_retake"] for g, row in s["groups"].items() if g != bad)
    assert (d / "calib" / "latest.txt").read_text(encoding="utf-8").strip() == s["run"]
    run_dir = d / "calib" / s["run"]
    assert {p.name for p in run_dir.iterdir()} == {"summary.json", "per_group_errors.csv",
                                                     "coverage_cam0.png", "coverage_cam1.png"}

    # 排除：只記錄在 exclude.json，照片不刪；重算時不採用、也不建議重拍
    calib.save_excluded(d, {bad, "group_00001"})
    assert calib.load_excluded(d) == {bad, "group_00001"}
    s2 = calib.run_calibration(d, board_cfg, [0, 1], params, BASELINE_MM, FOCUS)
    assert s2["excluded"] == ["group_00001", bad] and (d / bad / "cam1.jpg").is_file()
    assert s2["groups"][bad]["excluded"] is True and s2["groups"][bad]["suggest_retake"] is False
    assert s2["groups"]["group_00001"]["cams"][0]["reason"] == "手動排除"
    assert s2["intrinsic"][0]["n_used"] == s["intrinsic"][0]["n_used"] - 2
    assert s2["extrinsic"]["history"][0]["rms_px"] < 1.0 and s2["passed"]

    # 實測間距差太多：未通過，latest.txt 不更新
    latest = (d / "calib" / "latest.txt").read_text(encoding="utf-8")
    s3 = calib.run_calibration(d, board_cfg, [0, 1], params, 300.0, FOCUS)
    assert not s3["passed"] and any("基線" in p for p in s3["problems"])
    assert (d / "calib" / "latest.txt").read_text(encoding="utf-8") == latest
    # 沒有實測間距：只警告
    s4 = calib.run_calibration(d, board_cfg, [0, 1], params, None, FOCUS)
    assert s4["passed"] and any("實測" in w for w in s4["warnings"])


def test_too_few_groups(synth: Any, tmp_path: Path, board_cfg: dict, params: dict) -> None:
    d = SynthRig(groups=synth.groups[:3]).write_session(tmp_path / SESSION)
    s = calib.run_calibration(d, board_cfg, [0, 1], params, BASELINE_MM, FOCUS)
    assert not s["passed"] and s["extrinsic"] is None
    assert any("可用照片只有 3 張" in p for p in s["problems"]) and "內參未完成，無法計算外參" in s["problems"]
    assert not (d / "calib" / "latest.txt").exists()


# ---------------------------------------------------------------- 寫入 rig.yaml
def _profile() -> dict:
    return {"calibrated": "2026-12-13T12:00:00.000", "source": {"session": "x", "run": "run_x", "tool": "t"},
            "image_size": [1280, 960],
            "cameras": {0: {"model": "FULL_OPENCV", "params": [1.0] * 12, "focus_absolute": 130,
                            "cam_from_rig": {"R": np.eye(3).tolist(), "t": [0.0, 0.0, 0.0]}},
                        1: {"model": "FULL_OPENCV", "params": [2.0] * 12, "focus_absolute": 140,
                            "cam_from_rig": {"R": np.eye(3).tolist(), "t": [-0.341, 0.0, 0.0]}}},
            "passed": True}


def test_write_rig_yaml_backup_and_keep_profiles(pi_yaml: Path) -> None:
    rig = pi_yaml.parent / "rig.yaml"
    before = rig.read_bytes()
    obj_before = load_yaml(rig)["profiles"]["object"]
    hist = pi_yaml.parent / "rig_history"

    b1 = calib.write_rig_yaml(rig, "room", _profile(), backup_dir=hist)
    assert b1 is not None and b1.parent == hist and b1.read_bytes() == before      # 先備份舊檔
    cur = load_yaml(rig)
    assert cur["profiles"]["object"] == obj_before                                 # 其他設定檔保留
    assert cur["profiles"]["room"]["cameras"][1]["focus_absolute"] == 140
    assert rig.read_text(encoding="utf-8").startswith(calib.RIG_HEADER)
    assert not (pi_yaml.parent / "rig.yaml.tmp").exists()

    b2 = calib.write_rig_yaml(rig, "object", _profile(), backup_dir=hist)            # 同一秒再寫一次
    assert b2 is not None and b2 != b1 and len(list(hist.iterdir())) == 2
    assert set(load_yaml(rig)["profiles"]) == {"object", "room"}


def test_write_rig_yaml_new_file(tmp_path: Path) -> None:
    rig = tmp_path / "rig.yaml"
    assert calib.write_rig_yaml(rig, "object", _profile(), backup_dir=tmp_path / "h") is None
    assert load_yaml(rig)["profiles"]["object"]["cameras"][0]["focus_absolute"] == 130
    assert not (tmp_path / "h").exists()


def test_write_rig_yaml_verify_failure_keeps_file(pi_yaml: Path) -> None:
    rig = pi_yaml.parent / "rig.yaml"
    before = rig.read_bytes()
    bad = _profile()
    bad["cameras"] = None
    with pytest.raises(ValueError, match="驗證失敗"):
        calib.write_rig_yaml(rig, "object", bad, backup_dir=pi_yaml.parent / "rig_history")
    assert rig.read_bytes() == before and not (pi_yaml.parent / "rig_history").exists()
    assert not (pi_yaml.parent / "rig.yaml.tmp").exists()


# ---------------------------------------------------------------- 標定狀態（對焦對照）
def test_rig_state(pi_yaml: Path, tmp_path: Path) -> None:
    rig = pi_yaml.parent / "rig.yaml"            # 原資料夾的標定：對焦 150 / 150
    st = calib.rig_state(rig, "object", {0: 130, 1: 140})
    assert st["state"] == "mismatch" and "cam0 130 ≠ 150" in st["text"] and "cam1 140 ≠ 150" in st["text"]
    assert "需要重新標定" in st["text"]
    assert calib.rig_state(rig, "object", {0: 150, 1: 150})["state"] == "ok"
    assert calib.rig_state(rig, "room", {0: 100, 1: 100})["state"] == "none"
    assert calib.rig_state(tmp_path / "missing.yaml", "object", {0: 150})["state"] == "none"
    assert calib.rig_state(rig, None, {})["state"] == "none"
    broken = tmp_path / "broken.yaml"
    broken.write_text("profiles: [\n", encoding="utf-8")
    assert calib.rig_state(broken, "object", {0: 150})["state"] == "error"


def test_config_files(pi_yaml: Path, cfg: dict[str, Any]) -> None:
    f = calib.config_files(pi_yaml, cfg)
    assert f["board"] == pi_yaml.parent.resolve() / "board.yaml" and f["board"].is_file()
    assert f["calib"].is_file() and f["rig"].is_file() and f["history"].name == "rig_history"
    assert cfg["rig_measured_baseline_mm"] == 341.0
