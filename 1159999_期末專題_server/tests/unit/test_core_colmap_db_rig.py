"""core/colmap_db.py 與 core/rig.py：讀合成的 COLMAP 資料庫、外參一致性檢查（已知相對位姿）、設定檔選用、配對清單。

合成資料：一組 3D 點以兩台相機（已知 cam1_from_cam0）投影成像素，寫成 COLMAP 資料庫的 keypoints 與
two_view_geometries（像素座標依 COLMAP 慣例 +0.5）；兩視幾何估出的相對位姿應與給定的外參一致。

程式來源：
  ① pytest；NumPy；Python 標準函式庫 sqlite3
     [引用] COLMAP database 的資料表欄位（images、keypoints、two_view_geometries）
  ③ 自行撰寫
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from gs3d_pipeline.core.colmap_db import (
    PAIR_ID_FACTOR,
    db_feature_stats,
    db_inlier_matches,
    db_keypoints,
    db_names,
    pair_id,
)
from gs3d_pipeline.core.colmap_model import Camera, Image, Model
from gs3d_pipeline.core.geometry import R_to_qvec
from gs3d_pipeline.core.rig import (
    cam_from_ref,
    dir_angle_deg,
    model_rig_check,
    rig_config_entries,
    rot_angle_deg,
    select_rig_profile,
    sequential_pairs,
    time_pairs,
    two_view_rig_check,
)

K = np.array([[500.0, 0, 320.0], [0, 500.0, 240.0], [0, 0, 1.0]])
PARAMS = [500.0, 500.0, 320.0, 240.0, *([0.0] * 8)]          # FULL_OPENCV，無畸變


def _rot_y(deg: float) -> np.ndarray:
    a = np.radians(deg)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


R1 = _rot_y(5.0)                       # cam1_from_cam0
T1 = np.array([-0.34, 0.0, 0.02])


def _profile() -> dict[str, Any]:
    return {"image_size": [640, 480], "passed": True, "cameras": {
        0: {"params": PARAMS, "cam_from_rig": {"R": np.eye(3).tolist(), "t": [0.0, 0.0, 0.0]}},
        1: {"params": PARAMS, "cam_from_rig": {"R": R1.tolist(), "t": T1.tolist()}}}}


def _make_db(path: Path, groups: list[str], n_pts: int = 200) -> None:
    rng = np.random.default_rng(0)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE images (image_id INTEGER PRIMARY KEY, name TEXT)")
    c.execute("CREATE TABLE keypoints (image_id INTEGER, rows INTEGER, cols INTEGER, data BLOB)")
    c.execute("CREATE TABLE two_view_geometries (pair_id INTEGER, rows INTEGER, cols INTEGER, data BLOB)")
    iid = 0
    for g in groups:
        X = np.column_stack([rng.uniform(-1, 1, n_pts), rng.uniform(-0.7, 0.7, n_pts), rng.uniform(3, 5, n_pts)])
        ids = []
        for cam, (R, t) in enumerate([(np.eye(3), np.zeros(3)), (R1, T1)]):
            x = (K @ (R @ X.T + t[:, None])).T
            px = x[:, :2] / x[:, 2:] + 0.5                    # COLMAP 像素慣例
            kp = np.zeros((n_pts, 6), np.float32)
            kp[:, :2] = px
            iid += 1
            ids.append(iid)
            c.execute("INSERT INTO images VALUES (?, ?)", (iid, f"cam{cam}/{g}.jpg"))
            c.execute("INSERT INTO keypoints VALUES (?, ?, 6, ?)", (iid, n_pts, kp.tobytes()))
        m = np.column_stack([np.arange(n_pts), np.arange(n_pts)]).astype(np.uint32)
        c.execute("INSERT INTO two_view_geometries VALUES (?, ?, 2, ?)", (pair_id(*ids), n_pts, m.tobytes()))
    c.execute("INSERT INTO two_view_geometries VALUES (?, 0, 2, NULL)", (pair_id(1, 3),))   # 沒有通過驗證的對
    c.commit()
    c.close()


def test_pair_id() -> None:
    assert pair_id(3, 7) == pair_id(7, 3) == 3 * PAIR_ID_FACTOR + 7


def test_db_reads(tmp_path: Path) -> None:
    db = tmp_path / "database.db"
    _make_db(db, ["group_00001", "group_00002"], n_pts=50)
    names = db_names(db)
    assert names == {"cam0/group_00001.jpg": 1, "cam1/group_00001.jpg": 2,
                     "cam0/group_00002.jpg": 3, "cam1/group_00002.jpg": 4}
    with sqlite3.connect(db) as c:
        kp = db_keypoints(c, 1)
        raw = np.frombuffer(c.execute("SELECT data FROM keypoints WHERE image_id=1").fetchone()[0], np.float32)
        assert kp.shape == (50, 2)
        np.testing.assert_allclose(kp, raw.reshape(50, 6)[:, :2].astype(np.float64) - 0.5)
        m12, m21 = db_inlier_matches(c, 1, 2), db_inlier_matches(c, 2, 1)
        assert m12 is not None and m21 is not None
        np.testing.assert_array_equal(m21, m12[:, ::-1])
        assert db_inlier_matches(c, 1, 3) is None and db_inlier_matches(c, 1, 4) is None
    st = db_feature_stats(db)
    assert st == {"n_images_db": 4, "keypoints_mean": 50.0, "keypoints_min": 50, "n_verified_pairs": 2}


def test_two_view_rig_check_recovers_extrinsics(tmp_path: Path) -> None:
    db = tmp_path / "database.db"
    groups = ["group_00001", "group_00002", "group_00003"]
    _make_db(db, groups)
    pairs = {g: {0: f"cam0/{g}.jpg", 1: f"cam1/{g}.jpg"} for g in [*groups, "group_09999"]}
    pairs["only_cam0"] = {0: "cam0/group_00001.jpg"}           # 缺一台：照樣列出、沒有匹配
    rows = two_view_rig_check(db, _profile(), [0, 1], pairs)
    assert len(rows) == 5 and [r["group"] for r in rows][:3] == groups
    for r in rows[:3]:
        assert r["n_inliers"] > 150
        assert r["rot_diff_deg"] < 0.05 and r["dir_diff_deg"] < 0.5
        assert r["rot_deg"] == pytest.approx(5.0, abs=0.05)
    assert rows[3]["n_inliers"] == 0 and rows[3]["rot_deg"] is None
    assert rows[4]["n_inliers"] == 0


def test_two_view_rig_check_video_pairs(tmp_path: Path) -> None:
    """錄影的影像對（M6b）：鍵與檔名都不是組名，照樣找到匹配。"""
    db = tmp_path / "database.db"
    _make_db(db, ["group_00001"])
    with sqlite3.connect(db) as c:                                # 改成錄影的檔名（兩台的毫秒不同）
        c.execute("UPDATE images SET name = 'cam0/000001000.jpg' WHERE image_id = 1")
        c.execute("UPDATE images SET name = 'cam1/000001003.jpg' WHERE image_id = 2")
    pairs = {"000001000": {0: "cam0/000001000.jpg", 1: "cam1/000001003.jpg"}}
    rows = two_view_rig_check(db, _profile(), [0, 1], pairs)
    assert rows[0]["group"] == "000001000" and rows[0]["n_inliers"] > 150
    assert rows[0]["rot_deg"] == pytest.approx(5.0, abs=0.05)


def test_cam_from_ref_and_angles() -> None:
    prof = _profile()
    R, t = cam_from_ref(prof, 0, 1)
    np.testing.assert_allclose(R, R1)
    np.testing.assert_allclose(t, T1)
    assert rot_angle_deg(R1) == pytest.approx(5.0)
    assert dir_angle_deg(np.array([1.0, 0, 0]), np.array([0, 2.0, 0])) == pytest.approx(90.0)


def test_model_rig_check() -> None:
    rng = np.random.default_rng(1)
    images = {}
    for k in range(4):
        R0 = _rot_y(rng.uniform(-30, 30))
        t0 = rng.normal(size=3)
        Rc, tc = R1 @ R0, R1 @ t0 + T1              # cam1_from_world = cam1_from_cam0 · cam0_from_world
        g = f"group_{k:05d}"
        images[2 * k + 1] = Image(2 * k + 1, R_to_qvec(R0), t0, 1, f"cam0/{g}.jpg")
        images[2 * k + 2] = Image(2 * k + 2, R_to_qvec(Rc), tc, 1, f"cam1/{g}.jpg")
    model = Model({1: Camera(1, "PINHOLE", 640, 480, np.array([500.0, 500, 320, 240]))}, images, {})
    res = model_rig_check(model, _profile(), [0, 1])["cam1"]
    assert res["n_groups"] == 4
    # arccos 在 1 附近的數值誤差約 1e-6°，容許 1e-4°
    assert res["rot_diff_deg_max"] < 1e-4 and res["dir_diff_deg_median"] < 1e-4
    assert res["baseline_spread_pct"] < 1e-6
    # 傳入影像對（M6b）：照片模式的組 → 結果相同；只給 2 對 → 只用 2 對
    pairs = {f"group_{k:05d}": {0: f"cam0/group_{k:05d}.jpg", 1: f"cam1/group_{k:05d}.jpg"} for k in range(4)}
    same = model_rig_check(model, _profile(), [0, 1], pairs)["cam1"]
    assert same["n_groups"] == 4 and same["rot_deg_median"] == pytest.approx(res["rot_deg_median"])
    two = model_rig_check(model, _profile(), [0, 1], {k: pairs[k] for k in list(pairs)[:2]})["cam1"]
    assert two["n_groups"] == 2


def test_select_rig_profile() -> None:
    rig = {"profiles": {"object": _profile(), "bad": dict(_profile(), passed=False)}}
    prof, why = select_rig_profile(rig, "object", [0, 1], [640, 480])
    assert prof is not None and why == "" and set(prof["cameras"]) == {0, 1}
    for args, needle in [(("nope", [0, 1], [640, 480]), "沒有設定檔"),
                         ((None, [0, 1], [640, 480]), "沒有設定檔"),
                         (("object", [0, 2], [640, 480]), "缺少相機 [2]"),
                         (("object", [0, 1], [320, 240]), "解析度"),
                         (("bad", [0, 1], [640, 480]), "未通過")]:
        prof, why = select_rig_profile(rig, *args)
        assert prof is None and needle in why


def test_rig_config_entries() -> None:
    cfg = rig_config_entries(_profile(), [0, 1])
    cams = cfg[0]["cameras"]
    assert cams[0] == {"image_prefix": "cam0/", "ref_sensor": True}
    assert cams[1]["image_prefix"] == "cam1/"
    np.testing.assert_allclose(cams[1]["cam_from_rig_rotation"], R_to_qvec(R1))
    np.testing.assert_allclose(cams[1]["cam_from_rig_translation"], T1)


def test_sequential_pairs() -> None:
    pairs = sequential_pairs(["g1", "g2", "g3"], [0, 1], overlap=1)
    # 同組：1 對（cam0–cam1）；相鄰組：2 × 2 對
    assert len(pairs) == 3 * 1 + 2 * 4
    assert ("cam0/g1.jpg", "cam1/g1.jpg") in pairs and ("cam1/g1.jpg", "cam0/g2.jpg") in pairs
    assert ("cam0/g1.jpg", "cam0/g3.jpg") not in pairs


def test_time_pairs() -> None:
    """錄影的配對清單（M6b）：同一台前後 overlap 張、兩台之間 ±cross_window_s；空檔不斷開。"""
    imgs = [(f"cam0/{i:09d}.jpg", 0, i / 1000) for i in (0, 250, 500, 5000)]    # 0.5 → 5.0 秒是空檔
    imgs += [(f"cam1/{i:09d}.jpg", 1, i / 1000) for i in (10, 1600)]
    pairs = time_pairs(imgs, overlap=1, cross_window_s=1.0)
    assert pairs == sorted(set(pairs)) and all(a < b for a, b in pairs)
    same0 = [p for p in pairs if p[0].startswith("cam0") and p[1].startswith("cam0")]
    assert same0 == [("cam0/000000000.jpg", "cam0/000000250.jpg"), ("cam0/000000250.jpg", "cam0/000000500.jpg"),
                     ("cam0/000000500.jpg", "cam0/000005000.jpg")]         # 空檔前後照樣相鄰
    assert ("cam1/000000010.jpg", "cam1/000001600.jpg") in pairs
    cross = {p for p in pairs if p[0][:4] != p[1][:4]}
    # cam1 10 ms：cam0 0、250、500 ms 都在 1 秒內；cam1 1600 ms：沒有（和 cam0 500 ms 差 1.1 秒）
    assert cross == {("cam0/000000000.jpg", "cam1/000000010.jpg"), ("cam0/000000250.jpg", "cam1/000000010.jpg"),
                     ("cam0/000000500.jpg", "cam1/000000010.jpg")}
    assert len(time_pairs(imgs, overlap=3, cross_window_s=0.0)) == 6 + 1      # cam0 4 張兩兩 + cam1 1 對
    # 多段錄影（M6d）：全部同一段 = 沒給 sessions；分兩段時配對不跨段（cam0 500 → 5000 ms 斷開）
    assert time_pairs(imgs, 1, 1.0, sessions={n: "s1" for n, _c, _t in imgs}) == pairs
    two = {n: ("s2" if t >= 5.0 else "s1") for n, _c, t in imgs}
    split = time_pairs(imgs, overlap=1, cross_window_s=1.0, sessions=two)
    assert set(split) == set(pairs) - {("cam0/000000500.jpg", "cam0/000005000.jpg")}
    assert split == sorted(split)
