"""core/geometry.py：四元數、Umeyama、DLT 三角化、位姿轉換（合成資料）。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core import geometry as G


def _unit_q(rng: np.random.Generator) -> np.ndarray:
    q = rng.normal(size=4)
    q /= np.linalg.norm(q)
    return -q if q[0] < 0 else q


def test_qvec_to_R_is_rotation_and_roundtrips() -> None:
    rng = np.random.default_rng(0)
    for _ in range(50):
        q = _unit_q(rng)
        R = G.qvec_to_R(q)
        assert np.allclose(R @ R.T, np.eye(3), atol=1e-12)
        assert np.linalg.det(R) == pytest.approx(1.0, abs=1e-12)
        assert np.allclose(G.R_to_qvec(R), q, atol=1e-9)


def test_qvec_to_R_normalizes_input() -> None:
    q = np.array([0.9, 0.1, -0.3, 0.2])
    assert np.allclose(G.qvec_to_R(q * 7.5), G.qvec_to_R(q), atol=1e-12)


def test_R_to_qvec_returns_non_negative_w() -> None:
    R = G.qvec_to_R([-0.2, 0.5, 0.5, 0.6])          # w < 0 的四元數與 -q 是同一個旋轉
    q = G.R_to_qvec(R)
    assert q[0] >= 0
    assert np.allclose(G.qvec_to_R(q), R, atol=1e-12)


def test_quat_multiply_matches_matrix_product() -> None:
    rng = np.random.default_rng(1)
    a = np.stack([_unit_q(rng) for _ in range(20)])
    b = np.stack([_unit_q(rng) for _ in range(20)])
    ab = G.quat_multiply(a, b)                       # (N, 4)
    assert ab.shape == (20, 4)
    for i in range(20):
        assert np.allclose(G.qvec_to_R(ab[i]), G.qvec_to_R(a[i]) @ G.qvec_to_R(b[i]), atol=1e-12)
        assert np.allclose(G.quat_multiply(a[i], b[i]), ab[i])       # (4,) 與 (N, 4) 結果相同


def test_umeyama_recovers_similarity() -> None:
    rng = np.random.default_rng(2)
    src = rng.normal(size=(30, 3))
    s, R, t = 0.154, G.qvec_to_R(_unit_q(rng)), np.array([0.3, -1.2, 2.0])
    dst = s * src @ R.T + t
    s2, R2, t2 = G.umeyama(src, dst)
    assert s2 == pytest.approx(s, rel=1e-12)
    assert np.allclose(R2, R, atol=1e-12)
    assert np.allclose(t2, t, atol=1e-12)


def test_umeyama_never_returns_reflection() -> None:
    """dst 是 src 的鏡像時，SVD 直接組出的矩陣是反射（det = −1）；Umeyama 式 (39) 修正後一律是旋轉。"""
    rng = np.random.default_rng(3)
    src = rng.normal(size=(30, 3))
    dst = src @ np.diag([1.0, 1.0, -1.0])
    _, R, _ = G.umeyama(src, dst)
    assert np.linalg.det(R) == pytest.approx(1.0, abs=1e-12)
    assert np.allclose(R @ R.T, np.eye(3), atol=1e-12)


def _cameras(rng: np.random.Generator, n: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """看向原點附近的相機（cam_from_world），點在相機前方約 3 公尺。"""
    cams = []
    for _ in range(n):
        q = np.array([1.0, *rng.normal(scale=0.15, size=3)])
        cams.append((G.qvec_to_R(q), np.array([*rng.normal(scale=0.3, size=2), 3.0])))
    return cams


K = np.array([[1500.0, 0, 1000.0], [0, 1500.0, 750.0], [0, 0, 1.0]])


def test_triangulate_dlt_recovers_point() -> None:
    rng = np.random.default_rng(4)
    cams = _cameras(rng, 4)
    Ps = [K @ np.hstack([R, t.reshape(3, 1)]) for R, t in cams]
    for _ in range(20):
        X = rng.uniform(-0.3, 0.3, size=3)
        xy = [G.project(P, X) for P in Ps]
        assert np.allclose(G.triangulate_dlt(Ps, xy), X, atol=1e-8)


def test_triangulate_dlt_requires_matching_lengths() -> None:
    P = K @ np.hstack([np.eye(3), np.array([[0.0], [0.0], [3.0]])])
    with pytest.raises(ValueError):
        G.triangulate_dlt([P, P], [np.array([1000.0, 750.0])])


def test_transform_pose_keeps_projection() -> None:
    """世界座標套用相似轉換後，以 transform_pose 的新位姿投影，像素位置不變。"""
    rng = np.random.default_rng(5)
    s, Rs, ts = 0.154, G.qvec_to_R(_unit_q(rng)), np.array([0.5, -0.2, 1.0])
    for R, t in _cameras(rng, 3):
        R2, t2 = G.transform_pose(R, t, s, Rs, ts)
        assert np.allclose(R2 @ R2.T, np.eye(3), atol=1e-12)
        P1 = K @ np.hstack([R, t.reshape(3, 1)])
        P2 = K @ np.hstack([R2, t2.reshape(3, 1)])
        for X in rng.uniform(-0.3, 0.3, size=(10, 3)):
            assert np.allclose(G.project(P2, s * Rs @ X + ts), G.project(P1, X), atol=1e-8)


def test_board_to_yup() -> None:
    """板子座標 z（指向板子背面 = 桌面下方）→ 世界 −y；板子 x → 世界 x；板子 y → 世界 z。"""
    B = G.BOARD_TO_YUP
    assert np.linalg.det(B) == pytest.approx(1.0)
    assert np.allclose(B @ [0, 0, 1], [0, -1, 0])
    assert np.allclose(B @ [1, 0, 0], [1, 0, 0])
    assert np.allclose(B @ [0, 1, 0], [0, 0, 1])
