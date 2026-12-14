"""core/holdout.py：錄影模式的整段留出（M6b，PLAN.md 第 5.9 節第 4 項）。

排列的驗證直接用 gsplat 的切分規則（依名稱排序，索引 % test_every == 0 是測試），各種張數都測。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫（2026-12-13）
"""

from __future__ import annotations

import numpy as np
import pytest

from gs3d_pipeline.core.colmap_model import Camera, Image, Model, Point3D
from gs3d_pipeline.core.holdout import holdout_name, holdout_windows, interleave, split_by_time, subset_model


def _gsplat_split(names: list[str], test_every: int) -> tuple[list[str], list[str]]:
    """[引用] gsplat v1.5.3 examples/datasets/colmap.py：Parser 依名稱排序，Dataset 以 i % test_every == 0 當測試。"""
    s = sorted(names)
    return ([n for i, n in enumerate(s) if i % test_every == 0], [n for i, n in enumerate(s) if i % test_every != 0])


def test_windows() -> None:
    assert holdout_windows(100.0, 30, 1, 15) == [(15, 16), (45, 46), (75, 76)]
    assert holdout_windows(15.0, 30, 1, 15) == []                     # 開始時間要 < 錄影長度
    assert holdout_windows(15.5, 30, 1, 15) == [(15, 16)]


def test_split_by_time() -> None:
    imgs = [(f"cam0/{ms:09d}.jpg", ms / 1000) for ms in range(0, 50000, 250)]       # 每 0.25 秒 1 張，50 秒
    sp = split_by_time(imgs, holdout_windows(50.0, 30, 1, 15), 0.5)
    assert sp.windows == [(15, 16), (45, 46)]
    # 測試：[15, 16)、[45, 46) 各 4 張；前後 0.5 秒：[14.5, 15) 與 [16, 16.5) 各 2 張 → 每段 4 張
    assert len(sp.test) == 8 and len(sp.guard) == 8 and len(sp.train) == 200 - 16
    assert sp.test[0] == "cam0/000015000.jpg" and sp.test[3] == "cam0/000015750.jpg"
    assert "cam0/000014500.jpg" in sp.guard and "cam0/000016250.jpg" in sp.guard
    assert "cam0/000014250.jpg" in sp.train and "cam0/000016500.jpg" in sp.train


@pytest.mark.parametrize(("n_test", "n_train"), [(1, 1), (1, 50), (3, 3), (7, 50), (10, 99), (160, 2680),
                                                 (158, 2680), (50, 51), (49, 2500), (13, 1000), (100, 101)])
def test_interleave_matches_gsplat_split(n_test: int, n_train: int) -> None:
    test = [f"cam{i % 2}/{i:09d}.jpg" for i in range(n_test)]
    train = [f"cam{i % 2}/{10**8 + i:09d}.jpg" for i in range(n_train)]
    lay = interleave(test, train)
    renamed = [holdout_name(i, n) for i, n in enumerate(lay.order)]
    g_test, g_train = _gsplat_split(renamed, lay.test_every)
    back = {holdout_name(i, n): n for i, n in enumerate(lay.order)}
    assert [back[n] for n in g_test] == lay.test                     # gsplat 的測試 = 實際用的測試影格
    assert sorted(back[n] for n in g_train) == sorted(train)         # 訓練影格全部用到
    assert set(lay.test) | set(lay.dropped) == set(test) and not set(lay.test) & set(lay.dropped)
    assert len(lay.dropped) <= max(1, n_test * n_test // n_train + 1)


def test_interleave_example_from_plan() -> None:
    """PLAN.md 第 5.9 節的例子：測試 160、訓練 2,680 張 → m = 17、k = 158，挑掉 2 張。"""
    lay = interleave([f"t{i:04d}" for i in range(160)], [f"r{i:05d}" for i in range(2680)])
    assert lay.test_every == 18 and len(lay.test) == 158 and len(lay.dropped) == 2


def test_interleave_needs_both() -> None:
    with pytest.raises(ValueError, match="0 張"):
        interleave([], ["a"])
    with pytest.raises(ValueError, match="0 張"):
        interleave(["a"], [])


def test_holdout_name_sorts_by_position() -> None:
    assert holdout_name(3, "cam1/000001234.jpg") == "000003__cam1__000001234.jpg"
    assert sorted([holdout_name(10, "cam0/b.jpg"), holdout_name(9, "cam1/a.jpg")])[0].startswith("000009")


def test_subset_model_renames_and_filters_tracks() -> None:
    cams = {1: Camera(1, "PINHOLE", 8, 6, np.array([5.0, 5.0, 4.0, 3.0]))}
    images = {i: Image(i, np.array([1.0, 0, 0, 0]), np.zeros(3), 1, f"cam0__{i:03d}.jpg") for i in (1, 2, 3)}
    points = {1: Point3D(1, np.zeros(3), np.array([1, 2, 3]), 0.1, [(1, 0), (2, 0), (3, 1)]),
              2: Point3D(2, np.ones(3), np.array([1, 2, 3]), 0.1, [(2, 1)])}
    m = Model(cams, images, points)
    sub = subset_model(m, {"cam0__001.jpg": "000000__cam0__001.jpg", "cam0__003.jpg": "000001__cam0__003.jpg"})
    assert {i: im.name for i, im in sub.images.items()} == {1: "000000__cam0__001.jpg", 3: "000001__cam0__003.jpg"}
    assert sub.points[1].track == [(1, 0), (3, 1)] and sub.points[2].track == []     # 3D 點不刪
    assert set(sub.points) == {1, 2} and m.images[1].name == "cam0__001.jpg"          # 原模型不變
