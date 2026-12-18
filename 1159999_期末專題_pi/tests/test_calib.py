"""calib.py：對照原版 pi_calib（數值必須相同）、合成資料的正確性、排除、寫入 rig.yaml、標定狀態。

程式來源：① pytest、OpenCV（Rodrigues）、numpy、PyYAML；Python 標準函式庫 importlib、json、sys、types
          ② synth_calib（合成標定照片）③ 自行撰寫
P5c（2026-12-18）：B0397 的 4 顆標定（切格偵測、3 對外參、下排晚一幀的組、滾轉角與建議旋轉、4 顆的 rig.yaml）；
  標定狀態改成 B0397 的條件（USB 的標定 = 需要重新標定）。USB（2 台）對照原版的測試照舊。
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
from synth_calib import (
    BASELINE_MM,
    BOARD_YAML,
    CALIB_YAML,
    K0,
    K1,
    MISMATCH,
    QUAD_BASELINE_MM,
    QUAD_K,
    QUAD_MISMATCH,
    QUAD_R,
    QUAD_SUGGESTED,
    QUAD_T,
    QUAD_TILES,
    R1,
    T1,
    SynthQuad,
    SynthRig,
    rot,
)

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


# ---------------------------------------------------------------- 標定狀態（B0397，P5c）
TILES = {k: list(v) for k, v in QUAD_TILES.items()}
TILE_SIZE = [1280, 960]                          # 合成資料一格的大小


def test_rig_state_usb_and_errors(pi_yaml: Path, tmp_path: Path) -> None:
    rig = pi_yaml.parent / "rig.yaml"            # 原資料夾的 USB 標定（2 台，對焦 150 / 150）
    st = calib.rig_state(rig, "object", TILES, [2028, 1520])
    assert st["state"] == "mismatch" and "USB" in st["text"] and "需要重新標定" in st["text"]
    assert calib.rig_state(rig, "room", TILES, TILE_SIZE)["state"] == "none"
    assert calib.rig_state(tmp_path / "missing.yaml", "object", TILES, TILE_SIZE)["state"] == "none"
    assert calib.rig_state(rig, None, TILES, TILE_SIZE)["state"] == "none"
    broken = tmp_path / "broken.yaml"
    broken.write_text("profiles: [\n", encoding="utf-8")
    assert calib.rig_state(broken, "object", TILES, TILE_SIZE)["state"] == "error"


def test_config_files(pi_yaml: Path, cfg: dict[str, Any]) -> None:
    f = calib.config_files(pi_yaml, cfg)
    assert f["board"] == pi_yaml.parent.resolve() / "board.yaml" and f["board"].is_file()
    assert f["calib"].is_file() and f["rig"].is_file() and f["history"].name == "rig_history"
    assert cfg["rig_measured_baseline_mm"] == {1: None, 2: None, 3: None}     # B0397 的 3 個實測值，第一版是空的


# ---------------------------------------------------------------- B0397 的 4 顆標定（P5c）
def test_roll_and_suggested_rotation() -> None:
    """rot(ax, ay, az) 的最後一步是繞光軸 az 度：算出的滾轉角就是 az；建議旋轉 = 參考的旋轉 − 滾轉（取 90° 倍數）。"""
    for roll in (0, 2, 90, -90, 179, -178):
        got = calib.roll_deg(rot(5, -3, roll))
        assert abs((got - roll + 180) % 360 - 180) < 1e-6, (roll, got)
    assert calib.suggest_rotation(0, 90) == 270 and calib.suggest_rotation(90, 90) == 0
    assert calib.suggest_rotation(90, 180) == 270 and calib.suggest_rotation(0, -88) == 90
    assert calib.suggest_rotation(270, 44) == 270 and calib.suggest_rotation(0, 2) == 0


def test_quad_layout_and_detection(synth_quad: Any, tmp_path: Path, board_cfg: dict) -> None:
    d = synth_quad.write_session(tmp_path / SESSION)
    layout = calib.session_layout(d)
    assert layout is not None and layout["camera"] == "B0397"
    assert layout["rects"][3] == [1280, 960, 1280, 960] and layout["tiles"][2] == [1, 0]
    assert layout["display_rotation"] == {0: 0, 1: 0, 2: 0, 3: 0}
    assert calib.session_layout(tmp_path) is None                                  # 沒有 session.json
    assert calib.crop_tile(np.zeros((10, 10), np.uint8), [0, 0, 20, 20]) is None   # 影像比切格位置小

    dets = calib.detect_session(d, calib.CalibBoard(board_cfg), [0, 1, 2, 3], layout=layout)
    cache = json.loads((d / "calib" / "detections_cache.json").read_text(encoding="utf-8"))
    assert set(cache["images"]) == {f"group_{i:05d}/quad.jpg#cam{c}" for i in range(1, 17) for c in range(4)}
    for c in range(4):                           # 第 1 組：4 格都看到整塊板子；座標是格內的像素
        g = dets["group_00001"][c]
        assert g["size"] == TILE_SIZE and len(g["ids"]) >= 60, (c, len(g["ids"]))
        xy = np.asarray(g["corners"])
        assert xy.min() >= 0 and xy[:, 0].max() < 1280 and xy[:, 1].max() < 960

    bad = d / "group_00002" / "quad.jpg"         # 換掉一組：只重新偵測這一組
    bad.write_bytes(b"not a jpeg")
    dets = calib.detect_session(d, calib.CalibBoard(board_cfg), [0, 1, 2, 3], layout=layout)
    assert all(dets["group_00002"][c]["size"] is None for c in range(4))
    assert dets["group_00001"][0]["ids"] == cache["images"]["group_00001/quad.jpg#cam0"]["ids"]


def test_quad_accuracy_pairs_and_rig_yaml(synth_quad: Any, tmp_path: Path, board_cfg: dict, params: dict) -> None:
    d = synth_quad.write_session(tmp_path / SESSION)
    measured = {1: QUAD_BASELINE_MM[1], "2": QUAD_BASELINE_MM[2], 3: QUAD_BASELINE_MM[3]}   # 鍵也可以是字串
    s = calib.run_calibration(d, board_cfg, [0, 1, 2, 3], params, measured)
    assert s["passed"], s["problems"]
    assert s["camera"] == "B0397" and s["tiles"] == TILES and s["focus_absolute"] == {}
    for c in range(4):
        ic = s["intrinsic"][c]
        K = np.asarray(ic["K"])
        assert abs(K[0, 0] / QUAD_K[c][0, 0] - 1) < 0.005 and abs(K[1, 1] / QUAD_K[c][1, 1] - 1) < 0.005, (c, K)
        assert ic["rms_px"] < 0.5 and ic["image_size"] == TILE_SIZE
    assert set(s["extrinsic"]) == {1, 2, 3} and set(s["baseline"]) == {1, 2, 3}
    for b in (1, 2, 3):
        e = s["extrinsic"][b]
        assert abs(e["baseline_mm"] / QUAD_BASELINE_MM[b] - 1) < 0.005, (b, e["baseline_mm"])
        assert _rot_deg(np.asarray(e["R"]), QUAD_R[b]) < 0.2
        assert np.linalg.norm(np.asarray(e["T_mm"]) - QUAD_T[b]) < 0.01 * QUAD_BASELINE_MM[b]
        assert e["rms_px"] < 1.0 and s["baseline"][b]["err_pct"] < 0.5
        assert e["suggested_rotation"] == QUAD_SUGGESTED[b]
    assert abs(s["extrinsic"][1]["roll_deg"] - 90) < 1 and abs(abs(s["extrinsic"][3]["roll_deg"]) - 180) < 1
    assert s["suggested_rotation"] == QUAD_SUGGESTED and s["display_rotation"] == {0: 0, 1: 0, 2: 0, 3: 0}

    # 下排晚一幀的組：cam0–cam2、cam0–cam3 被剔除（逐組剔除的某一輪；不一定是第 1 輪，板子在畫面邊緣的組
    # 誤差也可能較大），誤差 > 2 倍門檻而建議重拍；cam0–cam1 照常採用（PLAN.md 第 10.14 節第 6 項）
    bad = f"group_{QUAD_MISMATCH + 1:05d}"
    lim2 = 2 * float(params["extrinsic"]["max_rms_px"])
    for b in (2, 3):
        hist = s["extrinsic"][b]["history"]
        assert bad in [h["worst"] for h in hist[:-1]], (b, hist)          # 最後一輪沒有剔除
        st = s["groups"][bad]["stereo"][b]
        assert st["used"] is False and st["error_px"] > lim2, (b, st)
    assert s["groups"][bad]["stereo"][1]["used"] is True
    assert s["groups"][bad]["suggest_retake"] is True
    assert any(x.startswith("cam0–cam2 誤差") for x in s["groups"][bad]["issues"])
    assert not any(x.startswith("cam0–cam1") for x in s["groups"][bad]["issues"])

    run_dir = d / "calib" / s["run"]
    assert {p.name for p in run_dir.iterdir()} == {"summary.json", "per_group_errors.csv",
                                                     *[f"coverage_cam{c}.png" for c in range(4)]}
    header = (run_dir / "per_group_errors.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert header[-1] == "suggest_retake" and "cam0_cam3_error_px" in header and "stereo_used" not in header

    # rig.yaml 的內容：summary.json 讀回（字串鍵）和記憶體中的結果相同
    sj = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    prof = calib.rig_profile_from_summary(s, d)
    assert calib.rig_profile_from_summary(sj, d) == prof
    assert prof["camera"] == "B0397" and prof["image_size"] == TILE_SIZE and prof["tiles"] == TILES
    assert set(prof["cameras"]) == {0, 1, 2, 3} and "focus_absolute" not in prof["cameras"][1]
    assert prof["cameras"][0]["cam_from_rig"] == {"R": np.eye(3).tolist(), "t": [0.0, 0.0, 0.0]}
    for b in (1, 2, 3):
        t = np.asarray(prof["cameras"][b]["cam_from_rig"]["t"])
        assert np.linalg.norm(t - QUAD_T[b] / 1000.0) < 0.01 * QUAD_BASELINE_MM[b] / 1000.0
        assert prof["cameras"][b]["suggested_display_rotation"] == QUAD_SUGGESTED[b]
        assert prof["baseline_measured_mm"][b] == QUAD_BASELINE_MM[b] and prof["baseline_err_pct"][b] < 0.5

    # 寫入 rig.yaml → 標定狀態
    rig = tmp_path / "rig.yaml"
    calib.write_rig_yaml(rig, "object", prof)
    st = calib.rig_state(rig, "object", TILES, TILE_SIZE)
    assert st["state"] == "ok" and st["text"].startswith("已標定"), st
    st = calib.rig_state(rig, "object", TILES, [2028, 1520])
    assert st["state"] == "mismatch" and "解析度" in st["text"]
    st = calib.rig_state(rig, "object", {**TILES, 0: TILES[1], 1: TILES[0]}, TILE_SIZE)
    assert st["state"] == "mismatch" and "tiles" in st["text"]
    three = tmp_path / "rig3.yaml"
    calib.write_rig_yaml(three, "object", {**prof, "cameras": {c: v for c, v in prof["cameras"].items() if c != 3}})
    st = calib.rig_state(three, "object", TILES, TILE_SIZE)
    assert st["state"] == "mismatch" and "相機 [0, 1, 2]" in st["text"]

    # 實測間距：差太多的那一對未通過；沒有輸入的那一對只警告；latest.txt 不更新
    latest = (d / "calib" / "latest.txt").read_text(encoding="utf-8")
    s2 = calib.run_calibration(d, board_cfg, [0, 1, 2, 3], params, {1: QUAD_BASELINE_MM[1] * 1.05, 2: None})
    assert not s2["passed"] and any(p.startswith("cam0–cam1：基線") for p in s2["problems"])
    assert "cam0–cam2：尚未輸入游標卡尺實測的相機間距，無法驗證基線" in s2["warnings"]
    assert s2["baseline"][3]["measured_mm"] is None and s2["baseline"][3]["err_pct"] is None
    assert (d / "calib" / "latest.txt").read_text(encoding="utf-8") == latest


def test_quad_too_few_groups_and_bad_cams(synth_quad: Any, tmp_path: Path, board_cfg: dict, params: dict) -> None:
    d = SynthQuad(groups=synth_quad.groups[:3]).write_session(tmp_path / SESSION)
    s = calib.run_calibration(d, board_cfg, [0, 1, 2, 3], params, None)
    assert not s["passed"] and s["extrinsic"] == {1: None, 2: None, 3: None}
    assert s["baseline"] == {1: None, 2: None, 3: None}
    assert "cam0–cam3：內參未完成，無法計算外參" in s["problems"]
    assert not (d / "calib" / "latest.txt").exists()
    with pytest.raises(ValueError, match="cameras 沒有相機"):
        calib.run_calibration(d, board_cfg, [0, 4], params, None)
