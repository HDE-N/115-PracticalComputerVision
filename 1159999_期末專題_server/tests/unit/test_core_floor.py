"""core/floor.py：地板平面擬合與判定、代表位置、沿視線壓平、前後順序、俯視深度（PLAN.md 第 5.33 節）。

合成資料：地板在 y = 0 或 −0.52；高斯的方向、大小隨機。單側照片時，移動前後從同一台相機投影，
畫面上的位置與大小（2D 共變異數）必須相同。GPU 與 CPU 的比較在 tests/gpu/test_gpu_floor.py。

程式來源：
  ① pytest；NumPy
  ② core/geometry.py（qvec_to_R、R_to_qvec）、core/gs_ply.py、core/colmap_model.py
  ③ 自行撰寫（2026-12-23）
"""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import ArrayLike

from gs3d_pipeline.core import floor as F
from gs3d_pipeline.core.colmap_model import Camera, Image, Model
from gs3d_pipeline.core.geometry import R_to_qvec, qvec_to_R
from gs3d_pipeline.core.gs_ply import Gaussians

FLAT = F.FloorPlane(0.0, 0.0, 0.0, 100, 0, 0.0)              # y = 0 的地板
K4 = (600.0, 600.0, 1000.0, 750.0)                           # fx, fy, cx, cy
WH = (2000.0, 1500.0)


def look_at(eye: ArrayLike, target: ArrayLike) -> np.ndarray:
    """從 eye 看向 target 的 cam_from_world 旋轉（相機 x 右、y 下、z 前；世界 Y 朝上）。"""
    f = np.asarray(target, float) - np.asarray(eye, float)
    f /= np.linalg.norm(f)
    right = np.cross(f, [0.0, 1.0, 0.0])
    right /= np.linalg.norm(right)
    return np.stack([right, np.cross(f, right), f])


def views_at(eyes: ArrayLike, target: ArrayLike) -> F.Views:
    c = np.asarray(eyes, float).reshape(-1, 3)
    R = np.array([look_at(e, target) for e in c]).reshape(-1, 3, 3)
    return F.Views(c, R, -np.einsum("mij,mj->mi", R, c), np.tile(K4, (len(c), 1)), np.tile(WH, (len(c), 1)))


def ring(n: int = 36, radius: float = 2.5, height: float = 1.5) -> F.Views:
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return views_at(np.c_[radius * np.cos(a), np.full(n, height), radius * np.sin(a)], (0, 0, 0))


NO_VIEWS = ring().subset(np.zeros(36, bool))


def gaussians(means: ArrayLike, seed: int = 0, size: tuple[float, float] = (0.01, 0.1)) -> Gaussians:
    """指定中心的高斯：方向、軸長（size 範圍）、顏色隨機。"""
    rng = np.random.default_rng(seed)
    m = np.asarray(means, np.float32).reshape(-1, 3)
    n = len(m)
    return Gaussians(m, rng.normal(size=(n, 3)).astype(np.float32), rng.normal(size=(n, 45)).astype(np.float32),
                     rng.normal(size=n).astype(np.float32),
                     np.log(rng.uniform(*size, (n, 3))).astype(np.float32), rng.normal(size=(n, 4)).astype(np.float32))


def covariances(g: Gaussians) -> np.ndarray:
    A = np.array([qvec_to_R(q) for q in g.quats]) * np.exp(g.scales.astype(float))[:, None, :]
    return A @ A.transpose(0, 2, 1)


def on_screen(g: Gaussians, v: F.Views) -> tuple[np.ndarray, np.ndarray]:
    """從第 0 台相機投影：畫面位置 (N, 2) 與 2D 共變異數 (N, 2, 2)。"""
    x = g.means.astype(float) @ v.R[0].T + v.t[0]
    fx, fy, cx, cy = v.k[0]
    z = x[:, 2]
    J = np.zeros((len(x), 2, 3))
    J[:, 0, 0], J[:, 0, 2] = fx / z, -fx * x[:, 0] / z ** 2
    J[:, 1, 1], J[:, 1, 2] = fy / z, -fy * x[:, 1] / z ** 2
    J = J @ v.R[0]
    return np.c_[fx * x[:, 0] / z + cx, fy * x[:, 1] / z + cy], J @ covariances(g) @ J.transpose(0, 2, 1)


# ---------------------------------------------------------------- 地板平面
def _floor_points(n: int = 20000, seed: int = 0) -> np.ndarray:
    """8 × 10 m、稍微傾斜、雜訊 5 mm 的地板。"""
    rng = np.random.default_rng(seed)
    x, z = rng.uniform(-4, 4, n), rng.uniform(-5, 5, n)
    return np.c_[x, -0.52 + 0.005 * x - 0.004 * z + rng.normal(0, 0.005, n), z]


def test_fit_floor_with_tilt_and_outliers() -> None:
    p = _floor_points()
    low = (p[:, 0] >= 0) & (p[:, 0] < 1) & (p[:, 2] >= 0) & (p[:, 2] < 1)      # 4 格低 6 cm → 離群
    p[low, 1] -= 0.06
    rng = np.random.default_rng(1)
    legs = np.c_[rng.uniform(-3, -2, 60), rng.uniform(-0.5, -0.45, 60), rng.uniform(2, 3, 60)]
    ceiling = np.c_[rng.uniform(-4, 4, 5000), np.full(5000, 2.5), rng.uniform(-5, 5, 5000)]
    f = F.fit_floor(np.vstack([p, legs, ceiling]), -0.52)
    assert f.ok and f.problem == ""
    np.testing.assert_allclose([f.a, f.b, f.c], [0.005, -0.004, -0.52], atol=1e-3)
    assert f.n_dropped == 4 and f.n_cells == 316
    assert f.rms_m < 0.005
    assert f.tilt_deg == pytest.approx(np.degrees(np.arctan(np.hypot(0.005, 0.004))), abs=0.05)
    assert np.linalg.norm(f.normal()) == pytest.approx(1.0)
    assert f.height([[1.0, f.a - f.b * 2 + f.c, -2.0]])[0] == pytest.approx(0.0, abs=1e-12)
    assert f.as_dict()["n_cells"] == 316


def test_fit_floor_rejects_unusable_floor() -> None:
    p = _floor_points()
    small = p[(np.abs(p[:, 0]) < 1) & (np.abs(p[:, 2]) < 1)]
    assert "格數太少" in F.fit_floor(small, -0.52).problem
    assert "稀疏點太少" in F.fit_floor(p, 1.0).problem                          # 高度設錯：附近沒有點
    assert "稀疏點太少" in F.fit_floor(np.zeros((0, 3)), -0.52).problem

    tilted = p.copy()
    tilted[:, 1] = -0.52 + np.tan(np.radians(3.0)) * tilted[:, 0]
    assert "太斜" in F.fit_floor(tilted, -0.52).problem

    rough = p.copy()                                                            # 每格高低不同（±6 cm）
    ij = np.floor(rough[:, [0, 2]] / 0.5).astype(int)
    rough[:, 1] = -0.52 + np.random.default_rng(2).uniform(-0.06, 0.06, (16, 20))[ij[:, 0] + 8, ij[:, 1] + 10]
    assert "不是平面" in F.fit_floor(rough, -0.52).problem


# ---------------------------------------------------------------- 相機與代表位置
def test_views_of_model() -> None:
    R, eye = look_at((1, 1.5, -2), (0, 0, 1)), np.array([1, 1.5, -2.0])
    cams = {7: Camera(7, "PINHOLE", 2000, 1500, np.array(K4))}
    m = Model(cams, {3: Image(3, R_to_qvec(R), -R @ eye, 7, "cam0/a.jpg")}, {})
    v = F.views_of_model(m)
    assert len(v) == 1
    np.testing.assert_allclose(v.centers[0], eye, atol=1e-9)
    np.testing.assert_allclose(v.R[0], R, atol=1e-9)
    np.testing.assert_allclose(v.k[0], K4)
    np.testing.assert_allclose(v.wh[0], WH)


def test_camera_box() -> None:
    c = np.c_[np.linspace(-3, 3, 101), np.ones(101), np.linspace(-2, 2, 101)]
    box = F.camera_box(c, 1.0, (0, 100))
    np.testing.assert_allclose(box, [[-4, -3], [4, 3]])
    np.testing.assert_array_equal(F.in_box([[3.9, 9, 0], [4.1, 0, 0], [0, 0, -3.1]], box), [True, False, False])


def test_representative_position_uses_only_views_that_see_the_point() -> None:
    eyes = [(0, 1.5, -2), (0, 1.5, 2), (0, 1.5, -9), (0, 0.1, -2)]              # 後兩台：太遠、太低
    v = views_at(eyes, (0, 0, 0))
    away = views_at([(1, 1.5, 0)], (5, 1.5, 0))                                 # 背對
    allv = F.Views(*(np.concatenate([getattr(v, k), getattr(away, k)]) for k in ("centers", "R", "t", "k", "wh")))
    c, n, gpu = F.representative_positions([[0, 0, 0], [0, 0, 30]], FLAT, allv, use_gpu=False)
    assert n.tolist() == [2, 0] and gpu is False
    np.testing.assert_allclose(c[0], [0, 1.5, 0], atol=1e-12)                   # 兩側等距 → 正上方
    assert np.isnan(c[1]).all()


# ---------------------------------------------------------------- 壓平
def _sunken(n: int = 200, seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.c_[rng.uniform(-1.5, 1.5, n), -rng.uniform(0.05, 0.6, n), rng.uniform(0, 2, n)]


def test_one_sided_view_keeps_position_and_size_on_screen() -> None:
    g, v = gaussians(_sunken()), views_at([(0, 1.5, -2)], (0, 0, 1))
    out, moved, info = F.flatten_floor(g, FLAT, v, np.ones(len(g), bool), slab_m=1e-5, use_gpu=False)
    assert moved.all() and info["done"] and info["n_moved"] == 200
    assert info["n_unseen"] == 0 and info["n_low_angle"] == 0
    assert info["shift_m"]["max"] > 0.5                                          # 不是只往上移
    (p0, s0), (p1, s1) = on_screen(g, v), on_screen(out, v)
    np.testing.assert_allclose(p1, p0, atol=0.01)                                # 像素
    size = np.trace(s0, axis1=1, axis2=2)[:, None, None]
    np.testing.assert_allclose(s1 / size, s0 / size, atol=1e-3)


def test_surrounding_views_move_almost_straight_up() -> None:
    rng = np.random.default_rng(4)
    p = np.c_[rng.uniform(-0.1, 0.1, 50), np.full(50, -0.3), rng.uniform(-0.1, 0.1, 50)]
    g = gaussians(p)
    out, moved, info = F.flatten_floor(g, FLAT, ring(), np.ones(50, bool), use_gpu=False)
    assert moved.all() and info["views_median"] == 36
    assert np.abs(out.means[:, [0, 2]] - g.means[:, [0, 2]]).max() < 0.02
    assert ((out.means[:, 1] > -0.05) & (out.means[:, 1] < -0.03)).all()
    np.testing.assert_allclose(covariances(out)[:, 1, 1], F.SLAB_M ** 2, rtol=1e-3)    # 厚度


def test_unseen_points_move_straight_up() -> None:
    g = gaussians(_sunken())
    for v in (NO_VIEWS, views_at([(0, 1.5, -20)], (0, 0, 0))):
        out, moved, info = F.flatten_floor(g, FLAT, v, np.ones(len(g), bool), use_gpu=False)
        assert moved.all() and info["n_unseen"] == len(g)
        np.testing.assert_array_equal(out.means[:, [0, 2]], g.means[:, [0, 2]])
        before, after = covariances(g), covariances(out)                         # 俯視的大小不變
        np.testing.assert_allclose(after[:, [0, 2]][:, :, [0, 2]], before[:, [0, 2]][:, :, [0, 2]], atol=1e-7)


def test_low_angle_limits_stretching() -> None:
    v = views_at([(0, 0.4, -4)], (0, 0, 0))                                      # 仰角約 6–7 度
    g = gaussians([[0, -0.1, 0]], size=(0.05, 0.05001))
    out, _, info = F.flatten_floor(g, FLAT, v, [True], use_gpu=False)
    assert info["n_low_angle"] == 1
    limit = 0.0501 * np.hypot(1, 1 / np.tan(np.radians(F.MIN_ELEVATION_DEG)))
    assert 0.1 < out.axis_lengths().max() <= limit


def test_other_points_unchanged() -> None:
    """平面上方、深度不到 3 cm、不在候選範圍的點逐位元相同；顏色與不透明度全部不變；不改輸入。"""
    y = np.array([0.5, 0.01, 0.0, -0.02, -0.029, -0.3, -0.3])
    g = gaussians(np.c_[np.zeros(7), y, np.zeros(7)])
    m0, s0, q0 = g.means.copy(), g.scales.copy(), g.quats.copy()
    cand = np.array([1, 1, 1, 1, 1, 1, 0], bool)
    out, moved, _ = F.flatten_floor(g, FLAT, ring(), cand, use_gpu=False)
    assert moved.tolist() == [False] * 5 + [True, False]
    for a, b in ((out.means, m0), (out.scales, s0), (out.quats, q0)):
        np.testing.assert_array_equal(a[~moved], b[~moved])
        assert a.dtype == np.float32
    for k in ("sh0", "shN", "opacities"):
        np.testing.assert_array_equal(getattr(out, k), getattr(g, k))
    for a, b in ((g.means, m0), (g.scales, s0), (g.quats, q0)):
        np.testing.assert_array_equal(a, b)


def test_order_along_the_ray_is_kept() -> None:
    d = np.array([0.031, 0.04, 0.06, 0.1, 0.2, 0.4, 0.6])                        # 最遠 4.7 m，在 5 m 內
    e = F.layer_depth(d)
    assert (np.diff(e) > 0).all() and (e < d).all()
    assert e.min() > F.MIN_DEPTH_M and e.max() < F.MIN_DEPTH_M + F.LAYER_M

    eye = np.array([0, 1.5, -2.0])
    v = views_at([eye], (0, 0, 1))
    direction = np.array([0.1, -1.5, 3.0])                                       # 同一條視線上、不同深度
    p = eye + ((1.5 + d) / 1.5)[:, None] * direction
    out, moved, _ = F.flatten_floor(gaussians(p), FLAT, v, np.ones(len(d), bool), use_gpu=False)
    assert moved.all()
    assert (np.diff(np.linalg.norm(out.means - eye, axis=1)) > 0).all()


def test_tilted_plane() -> None:
    f = F.FloorPlane(0.01, -0.02, -0.52, 100, 0, 0.0)
    p = _sunken()
    p[:, 1] += f.a * p[:, 0] + f.b * p[:, 2] + f.c
    out, moved, _ = F.flatten_floor(gaussians(p), f, ring(), np.ones(len(p), bool), use_gpu=False)
    assert moved.all()
    h = f.height(out.means)
    assert h.min() > -0.0501 and h.max() < -0.0299
    n = f.normal()
    np.testing.assert_allclose(np.einsum("i,nij,j->n", n, covariances(out), n), F.SLAB_M ** 2, rtol=1e-2)


def test_not_run_when_floor_is_unusable_or_nothing_is_low() -> None:
    g = gaussians(_sunken())
    bad = F.FloorPlane(0.0, 0.0, 0.0, 5, 0, 0.0, "採用的格數太少")
    out, moved, info = F.flatten_floor(g, bad, ring(), np.ones(len(g), bool), use_gpu=False)
    assert out is g and not moved.any()
    assert info["done"] is False and info["reason"] == "採用的格數太少"
    out, moved, info = F.flatten_floor(g, FLAT, ring(), np.zeros(len(g), bool), use_gpu=False)
    assert out is g and not moved.any() and info["n_moved"] == 0


# ---------------------------------------------------------------- 俯視深度
def test_floor_depth_map_and_worst_spots() -> None:
    """4 × 4 m 地板：x、z ∈ [0, 2] 低 30 cm，x、z ∈ [−2, −1] 沒有地板。壓平後沒有偏低的格子。"""
    a = np.arange(-2, 2, 0.05) + 0.025
    x, z = (v.ravel() for v in np.meshgrid(a, a))
    y = np.where((x > 0) & (z > 0), -0.3, 0.0)
    has = ~((x < -1) & (z < -1))
    n = int(has.sum())
    g = Gaussians(np.c_[x, y, z][has].astype(np.float32), np.zeros((n, 3), np.float32), np.zeros((n, 45), np.float32),
                  np.full(n, 3.0, np.float32), np.tile(np.log([0.04, 0.005, 0.04]), (n, 1)).astype(np.float32),
                  np.tile([1.0, 0, 0, 0], (n, 1)).astype(np.float32))
    box = ([-2.0, -2.0], [2.0, 2.0])
    depth, info = F.floor_depth_map(g, FLAT, box)
    assert depth.shape == (20, 20) and info["origin_xz"] == [-2.0, -2.0]
    np.testing.assert_allclose(depth[12:19, 12:19], 0.30, atol=0.021)            # 每層 4 cm
    np.testing.assert_allclose(depth[12:19, 1:9], 0.0, atol=0.021)
    assert np.isnan(depth[:3, :3]).all()                                         # 破洞
    assert 64 / 400 <= F.sunken_ratio(depth) <= 100 / 400                        # 邊界的格子可能看到上面的地板
    spots = F.worst_spots(depth, info)
    assert spots and all(s["x"] > 0 and s["z"] > 0 for s in spots)
    assert spots[0]["depth_m"] == pytest.approx(0.30, abs=0.021)

    out, _, _ = F.flatten_floor(g, FLAT, ring(), np.ones(n, bool), use_gpu=False)
    after, info = F.floor_depth_map(out, FLAT, box)
    assert F.sunken_ratio(after) == 0.0
    assert F.worst_spots(after, info) == []


def test_floor_depth_map_without_floor() -> None:
    depth, info = F.floor_depth_map(gaussians([[0, 2.0, 0]]), FLAT, ([-1, -1], [1, 1]))
    assert np.isnan(depth).all() and info["nx"] == 10
    assert F.sunken_ratio(depth) == 0.0 and F.worst_spots(depth, info) == []
