"""core/room.py：房間量測（牆的方向、長寬高）、平面圖格點、可走範圍、walkable.json、檢查圖（M7d）。

合成教室：8 × 6 × 3 m 的四面牆、地板、天花板，兩排桌子（障礙）、少量窗外的點與幾乎透明的點，整個房間可以旋轉。
GPU 與 CPU 的格點計數比較在 tests/gpu/test_gpu_room.py。

程式來源：
  ① pytest（monkeypatch）；NumPy；PyTorch（未安裝時跳過 CPU 備案的測試）
  ③ 自行撰寫（M7d，2026-12-16）
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from gs3d_pipeline.core import room as R

FLOOR_Y = -0.0024
MIN_ALPHA = 0.5
BOX_MIN, BOX_MAX = (-4.5, -3.5), (4.5, 3.5)       # 平面圖格點範圍（房間沒有旋轉時）


def classroom(yaw_deg: float = 0.0, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """合成教室的高斯中心與不透明度：房間座標 u ∈ ±4、v ∈ ±3、高 3 m，轉 yaw_deg 度放到 align 座標。

    桌子：u ∈ [−3, −1] ∪ [1, 3]、v ∈ [1.0, 1.6]、高 0–0.75 m；窗外 100 點（u 6–7）；幾乎透明的點 2000 顆。
    每面牆 9000 顆、桌子 24000 顆：5 cm 格子平均約 20 顆，障礙的格子都 ≥ 5 顆。
    """
    rng = np.random.default_rng(seed)

    def wall_u(u: float) -> np.ndarray:
        return np.c_[u + rng.normal(0, 0.003, 9000), rng.uniform(0, 3, 9000), rng.uniform(-3, 3, 9000)]

    def wall_v(v: float) -> np.ndarray:
        return np.c_[rng.uniform(-4, 4, 9000), rng.uniform(0, 3, 9000), v + rng.normal(0, 0.003, 9000)]

    floor = np.c_[rng.uniform(-4, 4, 8000), np.zeros(8000), rng.uniform(-3, 3, 8000)]
    ceiling = np.c_[rng.uniform(-4, 4, 8000), np.full(8000, 3.0), rng.uniform(-3, 3, 8000)]
    du = np.where(rng.random(24000) < 0.5, -1.0, 1.0) * rng.uniform(1, 3, 24000)
    desks = np.c_[du, rng.uniform(0, 0.75, 24000), rng.uniform(1.0, 1.6, 24000)]
    window = np.c_[rng.uniform(6, 7, 100), rng.uniform(1, 2, 100), rng.uniform(-3, 3, 100)]
    clear = np.c_[rng.uniform(9, 10, 2000), rng.uniform(0, 3, 2000), rng.uniform(-3, 3, 2000)]
    pts = np.vstack([wall_u(-4), wall_u(4), wall_v(-3), wall_v(3), floor, ceiling, desks, window, clear])
    alpha = np.r_[np.full(len(pts) - len(clear), 0.98), np.full(len(clear), 0.01)]
    xz = R.unrotate_uv(pts[:, [0, 2]], yaw_deg)
    return np.c_[xz[:, 0], pts[:, 1] + FLOOR_Y, xz[:, 1]], alpha


def _measure(means: np.ndarray, alpha: np.ndarray, sample: int = 200000) -> dict[str, Any]:
    return R.measure_room(means, alpha, FLOOR_Y, min_alpha=MIN_ALPHA, wall_y=(0.3, 2.0), pct=(1.0, 99.0),
                          yaw_step_deg=0.5, sample=sample)


def _grid(means: np.ndarray, alpha: np.ndarray) -> tuple[np.ndarray, dict[str, Any]]:
    return R.floor_grid(means, alpha, FLOOR_Y, BOX_MIN, BOX_MAX, cell=0.05, obstacle_y=(0.1, 1.8),
                        min_alpha=MIN_ALPHA, use_gpu=False)


def test_rotate_roundtrip() -> None:
    xz = np.random.default_rng(1).uniform(-5, 5, (100, 2))
    np.testing.assert_allclose(R.unrotate_uv(R.rotate_xz(xz, 23.5), 23.5), xz, atol=1e-12)
    np.testing.assert_allclose(R.rotate_xz([[1.0, 0.0]], 90.0), [[0.0, -1.0]], atol=1e-12)


@pytest.mark.parametrize("yaw", [0.0, 10.0, -30.0])
def test_measure_room(yaw: float) -> None:
    means, alpha = classroom(yaw)
    r = _measure(means, alpha)
    assert abs(r["yaw_deg"] - yaw) <= 0.5
    assert r["length_m"] == pytest.approx(8.0, abs=0.02) and r["width_m"] == pytest.approx(6.0, abs=0.02)
    assert r["height_m"] == pytest.approx(3.0, abs=0.02) and r["floor_y_m"] == FLOOR_Y
    assert r["long_axis"] == "u" and r["percentile"] == [1.0, 99.0]
    np.testing.assert_allclose(r["center_xz_m"], [0.0, 0.0], atol=0.02)
    corners = np.asarray(r["corners_xz_m"])
    np.testing.assert_allclose(R.rotate_xz(corners, yaw), [[-4, -3], [4, -3], [4, 3], [-4, 3]], atol=0.02)
    assert r["n_gaussians"] == len(means) - 2000                                     # 幾乎透明的點不算


def test_measure_room_sample_is_deterministic() -> None:
    means, alpha = classroom(10.0)
    a = _measure(means, alpha, sample=5000)
    b = _measure(means, alpha, sample=5000)
    assert a == b and abs(a["yaw_deg"] - 10.0) <= 1.0


def test_measure_room_errors() -> None:
    means, alpha = classroom()
    with pytest.raises(ValueError, match="沒有不透明度"):
        _measure(means, np.zeros(len(means)))
    low = np.c_[means[:, 0], np.full(len(means), FLOOR_Y + 0.05), means[:, 2]]      # 全部貼在地板上：沒有牆
    with pytest.raises(ValueError, match="找不到牆"):
        _measure(low, alpha)


def test_room_dims_err() -> None:
    room = {"length_m": 8.08, "width_m": 5.94, "height_m": 3.03}
    np.testing.assert_allclose(R.room_dims_err([6.0, 8.0, 3.0], room), [1.0, 1.0, 1.0])   # 長寬依大小配對
    np.testing.assert_allclose(R.room_dims_err([8.0, 6.0, 3.0], room), [1.0, 1.0, 1.0])


def _cell(info: dict[str, Any], x: float, z: float) -> tuple[int, int]:
    ij, inside = R.cells_of([[x, z]], info)
    assert inside[0]
    return int(ij[0, 0]), int(ij[0, 1])


def test_floor_grid_and_walkable() -> None:
    means, alpha = classroom()
    counts, info = _grid(means, alpha)
    assert counts.shape == (140, 180) and (info["nx"], info["nz"], info["gpu"]) == (180, 140, False)
    assert info["origin_xz"] == [-4.5, -3.5] and info["cell_m"] == 0.05
    obstacle = counts >= 5
    seed, _ = R.cells_of([[0.02, -0.68]], info)                                    # 相機位置（走道上）
    walk = R.walkable_cells(obstacle, 0.05, 0.25, seed)
    assert walk.shape == obstacle.shape and not (walk & obstacle).any()

    def at(x: float, z: float) -> tuple[bool, bool]:
        i, j = _cell(info, x, z)
        return bool(obstacle[i, j]), bool(walk[i, j])

    assert at(-2.02, 1.32) == (True, False)          # 桌子
    assert at(3.99, 0.02) == (True, False)           # 牆
    assert at(0.02, 0.02) == (False, True)           # 房間中間
    assert at(0.02, 1.32) == (False, True)           # 兩排桌子中間的走道（寬 2 m）
    assert at(-2.02, 2.22) == (False, True)          # 桌子後面（離桌子 0.6 m、離牆 0.8 m）
    assert at(-2.02, 1.72) == (False, False)         # 離桌子 0.15 m < 0.25 m
    assert at(3.87, 0.02) == (False, False)          # 離牆 0.1 m
    assert at(4.32, 0.02) == (False, False)          # 牆外：和相機位置不連通
    assert counts[_cell(info, 0.02, 0.02)] == 0      # 地板（0.1 m 以下）、天花板（1.8 m 以上）不算障礙


def test_floor_grid_cpu_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    means, alpha = classroom()
    counts, info = R.floor_grid(means, alpha, FLOOR_Y, BOX_MIN, BOX_MAX, cell=0.05, obstacle_y=(0.1, 1.8),
                                min_alpha=MIN_ALPHA)
    assert info["gpu"] is False
    np.testing.assert_array_equal(counts, _grid(means, alpha)[0])


def test_floor_grid_ignores_points_outside_box() -> None:
    means = np.array([[0.01, 0.5, 0.01], [9.0, 0.5, 0.0], [0.01, 0.5, -9.0], [0.01, 0.05, 0.01], [0.01, 1.9, 0.01]])
    counts, info = R.floor_grid(means, np.ones(5), 0.0, (-1, -1), (1, 1), cell=0.5, obstacle_y=(0.1, 1.8),
                                min_alpha=0.5, use_gpu=False)
    assert counts.shape == (4, 4) and counts.sum() == 1 and counts[2, 2] == 1
    assert (info["nx"], info["nz"], info["gpu"]) == (4, 4, False)


def test_walkable_connectivity() -> None:
    """一道牆把格點分成左右兩半：只有和種子連通的一邊可走；種子在離牆太近的格子時，以周圍可走的格子為準。"""
    obs = np.zeros((20, 30), bool)
    obs[:, 15] = True
    w = R.walkable_cells(obs, 0.05, 0.0, [[10, 5]])
    assert w[:, :15].all() and not w[:, 15:].any()
    w = R.walkable_cells(obs, 0.05, 0.1, [[10, 5]])                    # 外擴 2 格
    assert w[10, 12] and not w[10, 13] and not w[10, 14] and not w[:, 15:].any()
    w = R.walkable_cells(obs, 0.05, 0.1, [[10, 14]])                   # 種子貼著牆
    assert w[10, 5] and w[10, 12] and not w[:, 13:].any()
    assert not R.walkable_cells(obs, 0.05, 0.1, np.zeros((0, 2), int)).any()          # 沒有相機位置
    assert not R.walkable_cells(obs, 0.05, 0.1, [[-1, 5], [10, 99]]).any()            # 種子在格點外


def test_walkable_json() -> None:
    walk = np.array([[True, False, True], [False, False, True]])
    info = {"origin_xz": [-1.0, -2.0], "cell_m": 0.05, "nx": 3, "nz": 2, "gpu": False}
    j = R.walkable_json(walk, info, floor_y=FLOOR_Y, clearance_m=0.25, scene="room_x", evaluate_run="run_b",
                        cleanup_run="run_a")
    assert j == {"schema_version": 1, "scene": "room_x", "cell_m": 0.05, "origin_xz": [-1.0, -2.0], "nx": 3, "nz": 2,
                 "floor_y": FLOOR_Y, "clearance_m": 0.25, "evaluate_run": "run_b", "cleanup_run": "run_a",
                 "rows": ["101", "001"]}


def test_drawings() -> None:
    means, alpha = classroom(10.0)
    r = _measure(means, alpha)
    box_lo, box_hi = (-5.0, -4.5), (5.0, 4.5)
    counts, info = R.floor_grid(means, alpha, FLOOR_Y, box_lo, box_hi, cell=0.05, obstacle_y=(0.1, 1.8),
                                min_alpha=MIN_ALPHA, use_gpu=False)
    obstacle = counts >= 5
    cams = np.c_[np.linspace(-1, 1, 20), np.full(20, -0.7)]
    walk = R.walkable_cells(obstacle, 0.05, 0.25, R.cells_of(cams, info)[0])
    board = np.array([[-0.2, -0.15], [0.2, -0.15], [0.2, 0.15], [-0.2, 0.15]])
    img = R.draw_floorplan(obstacle, walk, info, r, cams, board)
    assert img.ndim == 3 and img.shape[2] == 3 and img.dtype == np.uint8 and img.shape[1] >= 760
    assert (img == R.WALK_COLOR).all(axis=2).any() and (img == R.OBSTACLE_COLOR).all(axis=2).any()
    assert R.draw_floorplan(obstacle, walk, info, None).shape == img.shape       # 量不到房間時也畫得出來
    # 格點範圍外的相機不畫（不蓋到標題、比例尺）
    far = np.array([[0.0, -4.8], [0.0, 4.8], [-5.2, 0.0], [5.2, 0.0]])
    no_cam = R.draw_floorplan(obstacle, walk, info, None)
    assert np.array_equal(R.draw_floorplan(obstacle, walk, info, None, far), no_cam)
    side = R.draw_room_check(means, alpha, r, min_alpha=MIN_ALPHA, n_sample=20000)
    assert side.shape == (700, 1406, 3) and side.dtype == np.uint8
