"""core/alignment.py：去畸變相機的內參、角點三角化（剔除離群觀測、深度檢查）、模型座標轉換。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core.alignment import intrinsics, transform_model, triangulate_corner
from gs3d_pipeline.core.colmap_model import Camera, Image, Model, Point3D
from gs3d_pipeline.core.geometry import R_to_qvec, project, qvec_to_R

K = np.array([[800.0, 0, 400.0], [0, 800.0, 300.0], [0, 0, 1.0]])


def _rot(axis: int, deg: float) -> np.ndarray:
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    i, j = [(1, 2), (0, 2), (0, 1)][axis]
    R = np.eye(3)
    R[i, i], R[i, j], R[j, i], R[j, j] = c, -s, s, c
    return R


def _cams(n: int = 5) -> tuple[dict[int, np.ndarray], dict[int, tuple[np.ndarray, np.ndarray]]]:
    """n 台相機排成一圈看向原點附近（距離約 3）。"""
    P, Rt = {}, {}
    for k in range(n):
        R = _rot(1, -20 + 10 * k)
        t = np.array([0.0, 0.0, 3.0])
        P[k + 1] = K @ np.hstack([R, t[:, None]])
        Rt[k + 1] = (R, t)
    return P, Rt


def test_intrinsics() -> None:
    np.testing.assert_allclose(intrinsics(Camera(1, "PINHOLE", 800, 600, np.array([800.0, 800, 400, 300]))), K)
    with pytest.raises(ValueError, match="PINHOLE"):
        intrinsics(Camera(1, "OPENCV", 800, 600, np.zeros(8)))


def test_triangulate_drops_outlier() -> None:
    P, Rt = _cams()
    X = np.array([0.1, -0.05, 0.2])
    obs = [(i, project(P[i], X)) for i in P]
    obs[2] = (obs[2][0], obs[2][1] + np.array([15.0, -9.0]))          # 一個離群觀測
    r = triangulate_corner(obs, P, Rt, min_views=3, max_err=2.0)
    assert r is not None
    Xh, errs, used = r
    np.testing.assert_allclose(Xh, X, atol=1e-6)
    assert len(used) == 4 and 3 not in [i for i, _ in used] and errs.max() < 1e-4


def test_triangulate_fails_with_too_few_good_views() -> None:
    P, Rt = _cams(3)
    X = np.array([0.0, 0.0, 0.0])
    obs = [(i, project(P[i], X) + (np.array([20.0, 0.0]) if i == 1 else 0)) for i in P]
    assert triangulate_corner(obs, P, Rt, min_views=3, max_err=2.0) is None


def test_transform_model_keeps_projection() -> None:
    R0 = _rot(0, 10) @ _rot(1, 25)
    t0 = np.array([0.2, -0.1, 2.5])
    im = Image(1, R_to_qvec(R0), t0, 1, "cam0/group_00001.jpg")
    X = np.array([0.3, 0.1, 0.4])
    model = Model({1: Camera(1, "PINHOLE", 800, 600, np.array([800.0, 800, 400, 300]))}, {1: im},
                  {7: Point3D(7, X, np.array([1, 2, 3]), 0.5, [(1, 0)])})
    s, R, t = 0.15, _rot(2, 30), np.array([1.0, 2.0, 3.0])
    out = transform_model(model, s, R, t, rename=lambda n: n.replace("/", "__"))
    im2, p2 = out.images[1], out.points[7]
    assert im2.name == "cam0__group_00001.jpg"
    np.testing.assert_allclose(p2.xyz, s * R @ X + t)
    before = project(K @ np.hstack([R0, t0[:, None]]), X)
    after = project(K @ np.hstack([qvec_to_R(im2.qvec), im2.tvec[:, None]]), p2.xyz)
    np.testing.assert_allclose(after, before, atol=1e-9)
    assert model.images[1].name == "cam0/group_00001.jpg"          # 原模型不變
