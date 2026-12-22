"""M9b：B0397 四鏡頭相機的 rig.yaml（4 顆，cam0 為 rig 原點，每一顆和 cam0 各一對外參，不串接）。

合成的設定檔：十字排列（cam0 在右，cam1 上、cam2 左、cam3 下，相鄰 100 mm），cam1、cam3 含 90° / 180° 滾轉
（同 Pi 專案 tests/synth_calib.py 的設計；數值在本檔另寫，不 import Pi 的程式）。
- core/rig.py：select_rig_profile 的 camera / tiles、rig_config_entries 4 個 sensor、兩種外參一致性檢查逐對。
- steps/align.py：quad_baselines（3 對的間距、缺一對實測值、baseline_err_pct 取最大、沒有 cam0）。
- config/loader.py：場景檔的 rig_file（讀指定的檔、超出 configs/、檔案不存在、--set 報錯）。
- steps/_import.py：calib_time_check（拍攝時的標定要和場景的相同；2026-12-22，PLAN.md 第 5.28 節）。

程式來源：
  ① pytest；NumPy；Python 標準函式庫 sqlite3、logging
     [引用] COLMAP database 的資料表欄位（images、keypoints、two_view_geometries），寫法同 test_core_colmap_db_rig.py
  ③ 自行撰寫（2026-12-18，PLAN.md 第 5.24 節「M9b 細節」第 6 項）
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import yaml

from conftest import RIG, SCENE, UNIT_SCENE, write_yaml
from gs3d_pipeline.config.loader import load_config, scene_path
from gs3d_pipeline.core.colmap_db import pair_id
from gs3d_pipeline.core.colmap_model import Camera, Image, Model
from gs3d_pipeline.core.geometry import R_to_qvec
from gs3d_pipeline.core.rig import (
    model_rig_check,
    moved_lenses,
    profile_calibration,
    rig_config_entries,
    rig_drift,
    rot_angle_deg,
    select_rig_profile,
    session_calibration,
    two_view_rig_check,
)
from gs3d_pipeline.runtime.errors import ConfigError
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps._import import calib_time_check
from gs3d_pipeline.steps.align import quad_baselines
from gs3d_pipeline.steps.sfm import check_drift

K = np.array([[500.0, 0, 320.0], [0, 500.0, 240.0], [0, 0, 1.0]])
PARAMS = [500.0, 500.0, 320.0, 240.0, *([0.0] * 8)]          # FULL_OPENCV，無畸變
SIZE = [640, 480]
CAMS = [0, 1, 2, 3]
TILES = {0: [0, 0], 1: [0, 1], 2: [1, 0], 3: [1, 1]}
SESSION_TILES = {str(k): v for k, v in TILES.items()}         # session.json 的鍵是字串


def _rot(rx: float, ry: float, rz: float) -> np.ndarray:
    """繞 x、y、z（度）依序旋轉：Rz · Ry · Rx。"""
    a, b, c = np.radians([rx, ry, rz])
    Rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    Ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    Rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


R = {1: _rot(-3, 4, 90), 2: _rot(0, 5, 2), 3: _rot(4, 3, 180)}              # cam_b_from_cam0
CENTER = {1: np.array([-0.1, -0.1, 0.0]), 2: np.array([-0.2, 0.0, 0.0]),    # cam_b 的位置（cam0 座標，公尺）
          3: np.array([-0.1, 0.1, 0.0])}
T = {b: -R[b] @ CENTER[b] for b in R}                                       # P_cam_b = R · P_cam0 + t
BASE_MM = {b: float(np.linalg.norm(CENTER[b])) * 1000 for b in R}           # 141.4、200、141.4 mm


def _quad_profile(**kw: Any) -> dict[str, Any]:
    cams: dict[int, Any] = {0: {"model": "FULL_OPENCV", "params": PARAMS, "image_size": SIZE,
                                "cam_from_rig": {"R": np.eye(3).tolist(), "t": [0.0, 0.0, 0.0]}}}
    for b in R:
        cams[b] = {"model": "FULL_OPENCV", "params": PARAMS, "image_size": SIZE,
                   "cam_from_rig": {"R": R[b].tolist(), "t": T[b].tolist()}}
    prof = {"camera": "B0397", "image_size": SIZE, "tiles": TILES, "cameras": cams, "passed": True,
            "baseline_measured_mm": {b: round(v, 1) for b, v in BASE_MM.items()}}
    prof.update(kw)
    return prof


def _usb_profile() -> dict[str, Any]:
    return {"image_size": SIZE, "passed": True, "cameras": {c: {"model": "FULL_OPENCV", "params": PARAMS,
                                                                  "image_size": SIZE} for c in (0, 1)}}


# ---------------------------------------------------------------- 標定比對
def test_select_quad_profile() -> None:
    rig = {"profiles": {"object": _quad_profile(), "usb": _usb_profile(),
                        "moved": _quad_profile(tiles={0: [0, 1], 1: [0, 0], 2: [1, 0], 3: [1, 1]})}}
    prof, why = select_rig_profile(rig, "object", CAMS, SIZE, camera="B0397", tiles=SESSION_TILES)
    assert prof is not None and why == "" and set(prof["cameras"]) == set(CAMS)     # 鍵是字串或數字都一樣
    for args, kw, needle in [
        (("object", [0, 1], SIZE), {}, "是 B0397 的標定，這個 session 是 USB 相機"),
        (("usb", CAMS, SIZE), {"camera": "B0397", "tiles": SESSION_TILES}, "是 USB 相機的標定，這個 session 是 B0397"),
        (("moved", CAMS, SIZE), {"camera": "B0397", "tiles": SESSION_TILES}, "4 格的位置"),
        (("object", CAMS, SIZE), {"camera": "B0397", "tiles": None}, "沒有 4 格位置"),
        (("object", CAMS, [2028, 1520]), {"camera": "B0397", "tiles": SESSION_TILES}, "解析度"),
    ]:
        prof, why = select_rig_profile(rig, *args, **kw)
        assert prof is None and needle in why, (args, why)
    prof, why = select_rig_profile(rig, "usb", [0, 1], SIZE)                       # USB 的呼叫照舊
    assert prof is not None and why == ""


def test_rig_config_entries_four_sensors() -> None:
    cams = rig_config_entries(_quad_profile(), CAMS)[0]["cameras"]
    assert [c["image_prefix"] for c in cams] == ["cam0/", "cam1/", "cam2/", "cam3/"]
    assert cams[0] == {"image_prefix": "cam0/", "ref_sensor": True}
    for b in R:
        np.testing.assert_allclose(cams[b]["cam_from_rig_rotation"], R_to_qvec(R[b]), atol=1e-12)
        np.testing.assert_allclose(cams[b]["cam_from_rig_translation"], T[b], atol=1e-12)


# ---------------------------------------------------------------- 外參一致性檢查（4 台）
def test_model_rig_check_four_cams() -> None:
    rng = np.random.default_rng(3)
    images: dict[int, Image] = {}
    iid = 0
    for k in range(5):
        R0, t0 = _rot(*rng.uniform(-30, 30, 3)), rng.normal(size=3)
        g = f"group_{k:05d}"
        for c in CAMS:
            Rc, tc = (R0, t0) if c == 0 else (R[c] @ R0, R[c] @ t0 + T[c])   # cam_from_world
            iid += 1
            images[iid] = Image(iid, R_to_qvec(Rc), tc, 1, f"cam{c}/{g}.jpg")
    model = Model({1: Camera(1, "PINHOLE", 640, 480, np.array([500.0, 500, 320, 240]))}, images, {})
    res = model_rig_check(model, _quad_profile(), CAMS)
    assert set(res) == {"cam1", "cam2", "cam3"}
    for b in R:
        r = res[f"cam{b}"]
        assert r["n_groups"] == 5 and r["rot_diff_deg_max"] < 1e-4 and r["dir_diff_deg_median"] < 1e-4
        assert r["rig_yaml_rot_deg"] == pytest.approx(rot_angle_deg(R[b]))
        assert r["rot_deg_median"] == pytest.approx(rot_angle_deg(R[b]), abs=1e-4)
    assert res["cam1"]["rig_yaml_rot_deg"] > 80 and res["cam3"]["rig_yaml_rot_deg"] > 170    # 滾轉照樣比對


# ---------------------------------------------------------------- 鏡頭移位（PLAN.md 第 5.30 節）
def _drift_model(moved: dict[str, float], noise_deg: float, n: int = 30, n_wrong: int = 4,
                 ) -> tuple[Model, dict[str, dict[int, str]], dict[str, str]]:
    """兩段錄影 a、b 各 n 組；moved[段] = 該段 cam1 多轉的角度；每組另加小誤差，前 n_wrong 組的 cam1 完全算錯。"""
    rng = np.random.default_rng(1)
    images: dict[int, Image] = {}
    pairs: dict[str, dict[int, str]] = {}
    session_of: dict[str, str] = {}
    for si, (session, deg) in enumerate(moved.items()):
        for k in range(n):
            R0, key = _rot(*rng.uniform(-40, 40, 3)), f"{si}{k:08d}"
            pairs[key] = {}
            for c in CAMS:
                extra = _rot(*rng.normal(0, noise_deg, 3)) if c else np.eye(3)
                if c == 1:
                    extra = extra @ _rot(0, 0, 90 if k < n_wrong else deg)
                name = f"cam{c}/{key}.jpg"
                Rc = R0 if c == 0 else extra @ R[c] @ R0
                images[len(images) + 1] = Image(len(images) + 1, R_to_qvec(Rc), np.zeros(3), 1, name)
                pairs[key][c], session_of[name] = name, session
    return Model({}, images, {}), pairs, session_of


def test_rig_drift_finds_the_moved_lens() -> None:
    model, pairs, session_of = _drift_model({"a": 0.0, "b": 4.0}, noise_deg=0.3)
    rows = {(r["session"], r["cam"]): r for r in rig_drift(model, _quad_profile(), CAMS, pairs, session_of)}
    assert set(rows) == {(s, c) for s in "ab" for c in (1, 2, 3)}
    assert rows["b", 1]["offset_deg"] == pytest.approx(4.0, abs=0.3) and rows["b", 1]["n_outlier"] == 4
    assert all(r["offset_deg"] < 0.4 for k, r in rows.items() if k != ("b", 1))
    assert [(r["session"], r["cam"]) for r in moved_lenses(list(rows.values()), 1.5)] == [("b", 1)]


def test_rig_drift_large_move_is_not_an_outlier() -> None:
    """鏡頭偏了 25 度（超過判定算錯的 15 度）：和其他組一致，仍然要算出來。"""
    model, pairs, session_of = _drift_model({"a": 25.0}, noise_deg=0.3)
    row = next(r for r in rig_drift(model, _quad_profile(), CAMS, pairs, session_of) if r["cam"] == 1)
    assert row["offset_deg"] == pytest.approx(25.0, abs=0.4) and row["n"] == 26


def test_moved_lenses_needs_evidence() -> None:
    base = {"session": "a", "cam": 1, "n": 100, "n_outlier": 0, "offset_deg": 3.0, "spread_deg": 0.5}
    assert moved_lenses([base], 1.5) == [base]
    for change in ({"n": 19}, {"spread_deg": 2.0}, {"offset_deg": 1.4}):       # 組數太少、散布太大、在上限內
        assert moved_lenses([{**base, **change}], 1.5) == []


def test_sfm_drift_check_warns_only() -> None:
    ctx: Any = _Ctx()
    rows = [{"session": "s1", "cam": 1, "n": 50, "n_outlier": 0, "offset_deg": 2.4, "spread_deg": 0.5},
            {"session": "s2", "cam": 1, "n": 50, "n_outlier": 0, "offset_deg": 6.0, "spread_deg": 0.8},
            {"session": "s2", "cam": 3, "n": 50, "n_outlier": 0, "offset_deg": 0.6, "spread_deg": 0.5}]
    check_drift(ctx, rows, 1.5)
    c = ctx.checks["鏡頭移位"]
    assert not c["ok"] and c["warn_only"] and "cam1 最多偏 6.0°（s2）" in c["detail"] and "cam3" not in c["detail"]
    check_drift(ctx, rows[2:], 1.5)
    assert ctx.checks["鏡頭移位"]["ok"]
    ctx.checks.clear()
    check_drift(ctx, [], 1.5)                                                    # 沒有可比的影像：不列檢查
    assert ctx.checks == {}


def _make_quad_db(path: Path, groups: list[str], n_pts: int = 200) -> None:
    """每組 4 張；只有 cam0–cam<b> 的匹配（外參一致性檢查只看這 3 對）。"""
    rng = np.random.default_rng(0)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE images (image_id INTEGER PRIMARY KEY, name TEXT)")
    c.execute("CREATE TABLE keypoints (image_id INTEGER, rows INTEGER, cols INTEGER, data BLOB)")
    c.execute("CREATE TABLE two_view_geometries (pair_id INTEGER, rows INTEGER, cols INTEGER, data BLOB)")
    iid = 0
    poses = {0: (np.eye(3), np.zeros(3)), **{b: (R[b], T[b]) for b in R}}
    for g in groups:
        # 桌上物體的距離（1.5–2.5 m），視差較大（3–5 m 時有一組兩視幾何估不出來，2026-12-18 第一次檢查）
        X = np.column_stack([rng.uniform(-0.6, 0.6, n_pts), rng.uniform(-0.45, 0.45, n_pts),
                             rng.uniform(1.5, 2.5, n_pts)])
        ids = {}
        for cam in CAMS:
            Rc, tc = poses[cam]
            x = (K @ (Rc @ X.T + tc[:, None])).T
            kp = np.zeros((n_pts, 6), np.float32)
            kp[:, :2] = x[:, :2] / x[:, 2:] + 0.5                 # COLMAP 像素慣例
            iid += 1
            ids[cam] = iid
            c.execute("INSERT INTO images VALUES (?, ?)", (iid, f"cam{cam}/{g}.jpg"))
            c.execute("INSERT INTO keypoints VALUES (?, ?, 6, ?)", (iid, n_pts, kp.tobytes()))
        m = np.column_stack([np.arange(n_pts), np.arange(n_pts)]).astype(np.uint32)
        for b in R:
            c.execute("INSERT INTO two_view_geometries VALUES (?, ?, 2, ?)",
                      (pair_id(ids[0], ids[b]), n_pts, m.tobytes()))
    c.commit()
    c.close()


def test_two_view_rig_check_four_cams(tmp_path: Path) -> None:
    db = tmp_path / "database.db"
    groups = ["group_00001", "group_00002", "group_00003"]
    _make_quad_db(db, groups)
    pairs = {g: {c: f"cam{c}/{g}.jpg" for c in CAMS} for g in groups}
    rows = two_view_rig_check(db, _quad_profile(), CAMS, pairs)
    assert [(r["cam"], r["group"]) for r in rows] == [(b, g) for b in (1, 2, 3) for g in groups]
    # sfm 取各組的中位數判斷；這裡要求每一對多數組（≥ 2/3）估得出來且和 rig.yaml 一致（RANSAC 偶爾有一組失敗）
    for b in R:
        ok = [r for r in rows if r["cam"] == b and r["n_inliers"] > 150]
        assert len(ok) >= 2, [r for r in rows if r["cam"] == b]
        for r in ok:
            assert r["rot_diff_deg"] < 0.05 and r["dir_diff_deg"] < 0.5, r
            assert r["rot_deg"] == pytest.approx(rot_angle_deg(R[b]), abs=0.05)


# ---------------------------------------------------------------- align 的相機間距
class _Ctx:
    """quad_baselines 只用到 ctx.check 與 ctx.log。"""

    def __init__(self) -> None:
        self.log = logging.getLogger("test_rig_quad")
        self.checks: dict[str, dict[str, Any]] = {}

    def check(self, name: str, ok: bool, detail: str = "", warn_only: bool = False, required: bool = False) -> bool:
        self.checks[name] = {"ok": ok, "detail": detail, "warn_only": warn_only}
        return ok


def _centers(n: int = 4) -> tuple[dict[str, np.ndarray], dict[str, dict[int, str]]]:
    """模型中（公尺）每組 4 台的相機位置：cam0 隨機擺放，其他依 CENTER（轉到世界座標）。"""
    rng = np.random.default_rng(5)
    C: dict[str, np.ndarray] = {}
    pairs: dict[str, dict[int, str]] = {}
    for k in range(n):
        g = f"group_{k:05d}"
        R0, P0 = _rot(*rng.uniform(-40, 40, 3)), rng.normal(size=3)
        pairs[g] = {c: f"cam{c}/{g}.jpg" for c in CAMS}
        C[f"cam0/{g}.jpg"] = P0
        for b in R:
            C[f"cam{b}/{g}.jpg"] = P0 + R0.T @ CENTER[b]
    return C, pairs


def test_quad_baselines() -> None:
    C, pairs = _centers()
    ctx, stats = _Ctx(), {}
    meas = {1: 141.42, "2": 196.0, 3: None}                       # cam2 誤差約 2.04%；cam3 沒有實測值
    quad_baselines(ctx, 2.0, C, pairs, ["cam0", "cam1", "cam2", "cam3"], meas, stats)  # type: ignore[arg-type]
    rows = stats["baselines"]
    assert set(rows) == {"cam1", "cam2", "cam3"}
    for b in R:
        assert rows[f"cam{b}"]["model_mm"] == pytest.approx(BASE_MM[b], abs=1e-6)
        assert rows[f"cam{b}"]["n_groups"] == 4
    assert rows["cam1"]["err_pct"] == pytest.approx(abs(BASE_MM[1] - 141.42) / 141.42 * 100)
    assert rows["cam2"]["err_pct"] == pytest.approx(4 / 196 * 100)
    assert "err_pct" not in rows["cam3"] and "measured_mm" not in rows["cam3"]
    assert stats["baseline_err_pct"] == pytest.approx(rows["cam2"]["err_pct"])           # 取各對中最大
    assert set(ctx.checks) == {"相機間距尺度 cam0–cam1（獨立檢查）", "相機間距尺度 cam0–cam2（獨立檢查）"}
    assert ctx.checks["相機間距尺度 cam0–cam1（獨立檢查）"]["ok"] is True
    c2 = ctx.checks["相機間距尺度 cam0–cam2（獨立檢查）"]
    assert c2["ok"] is False and c2["warn_only"] is True and "196.0 mm" in c2["detail"]


def test_quad_baselines_without_cam0_or_measurements() -> None:
    C, pairs = _centers()
    ctx, stats = _Ctx(), {}
    quad_baselines(ctx, 2.0, C, pairs, ["cam1", "cam2"], {1: 141.4}, stats)  # type: ignore[arg-type]
    assert stats == {} and ctx.checks == {}
    quad_baselines(ctx, 2.0, C, pairs, ["cam0", "cam1"], {1: None}, stats)  # type: ignore[arg-type]
    assert set(stats) == {"baselines"} and ctx.checks == {}                          # 沒有實測值：不比較、不寫誤差


# ---------------------------------------------------------------- 每個資料集用自己的標定（PLAN.md 第 5.28 節）
T1, T2 = "2026-12-19T14:10:00.5", "2026-12-19T16:07:19.713"


class _IngestCtx(_Ctx):
    """calib_time_check 用到的 ctx：設定、場景名稱、提醒。"""

    scene = SCENE

    def __init__(self, calibrated: Any) -> None:
        super().__init__()
        self.warnings: list[str] = []
        self.config = {"rig": {"profiles": {"object": {"cameras": {0: {}}, "calibrated": calibrated}}}}

    def check(self, name: str, ok: bool, detail: str = "", warn_only: bool = False, required: bool = False) -> bool:
        self.checks[name] = {"ok": ok, "detail": detail, "warn_only": warn_only, "required": required}
        return ok

    def warn(self, message: str) -> None:
        self.warnings.append(message)


def test_calibration_times() -> None:
    assert session_calibration({"rig_state": f"已標定（{T2}）"}) == T2
    assert session_calibration({"rig_state": f"已標定，對焦一致（{T1}）"}) == T1                # USB 的寫法
    assert session_calibration({"rig_state": None}) is session_calibration({}) is None
    rig = {"profiles": {"object": {"cameras": {0: {}}, "calibrated": datetime(2026, 12, 19, 16, 7, 19)},
                        "room": {"calibrated": T1}}}
    assert profile_calibration(rig, "object") == "2026-12-19T16:07:19"          # yaml 讀成 datetime 時
    assert profile_calibration(rig, "room") is None                             # 沒有相機 = 沒有標定
    assert profile_calibration(rig, "nope") is profile_calibration(None, "object") is None


@pytest.mark.parametrize(("strict", "shot", "expect"), [
    (True, T2, (True, False, True)), (True, T1, (False, False, True)), (False, T1, (False, True, False))])
def test_ingest_checks_calibration_time(strict: bool, shot: str, expect: tuple[bool, bool, bool]) -> None:
    ctx: Any = _IngestCtx(T2)
    P: Any = SimpleNamespace(require_calib_match=strict)
    calib_time_check(ctx, P, {"rig_state": f"已標定（{shot}）"}, "object")
    c = ctx.checks["拍攝時的標定與場景相同"]
    assert (c["ok"], c["warn_only"], c["required"]) == expect and ctx.warnings == []
    assert ("rig_file" in c["detail"]) is (shot != T2)


def test_ingest_without_calibration_record() -> None:
    """照片 session 沒有紀錄：只提醒，不加檢查項目（box_001 的 checks.json 和原版相同）。"""
    ctx: Any = _IngestCtx(T2)
    P: Any = SimpleNamespace(require_calib_match=True)
    calib_time_check(ctx, P, {"rig_state": None}, "object")
    assert ctx.checks == {} and len(ctx.warnings) == 1
    calib_time_check(ctx, P, {"rig_state": f"已標定（{T1}）"}, "room")   # 沒有這個設定檔的標定：不重複檢查
    assert ctx.checks == {} and len(ctx.warnings) == 1


# ---------------------------------------------------------------- 場景檔的 rig_file
def _scene(project: ProjectPaths, **kw: Any) -> None:
    write_yaml(scene_path(project, SCENE), dict(UNIT_SCENE, **kw))


def test_scene_rig_file(project: ProjectPaths) -> None:
    old = {"profiles": {"object": dict(RIG["profiles"]["object"], image_size=[1280, 720])}}
    (project.config_dir / "rig_history").mkdir()
    (project.config_dir / "rig_history" / "old.yaml").write_text(yaml.safe_dump(old), encoding="utf-8")
    assert list(load_config(project, SCENE).data["rig"]["profiles"]["object"]["image_size"]) == [2048, 1536]
    _scene(project, rig_file="rig_history/old.yaml")
    cfg = load_config(project, SCENE)
    assert list(cfg.data["rig"]["profiles"]["object"]["image_size"]) == [1280, 720]       # schema 驗證後是 tuple
    assert cfg.data["scene"]["rig_file"] == "rig_history/old.yaml"
    assert cfg.sources["rig"].path.endswith("configs/rig_history/old.yaml")
    assert load_config(project).sources["rig"].path.endswith("configs/rig.yaml")       # 沒有場景：照舊
    with pytest.raises(ConfigError, match=r"--set scene\.rig_file"):
        load_config(project, SCENE, ["scene.rig_file=rig.yaml"])


@pytest.mark.parametrize(("value", "msg"), [("../outside.yaml", "不在 configs/ 內"),
                                            ("rig_history/nope.yaml", "檔案不存在"),
                                            ("", "相對路徑"), (12, "相對路徑")])
def test_scene_rig_file_errors(project: ProjectPaths, value: object, msg: str) -> None:
    (project.root / "outside.yaml").write_text(yaml.safe_dump(RIG), encoding="utf-8")
    _scene(project, rig_file=value)
    with pytest.raises(ConfigError, match=msg):
        load_config(project, SCENE)
