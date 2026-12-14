"""core/views.py：測試視角取法（同 gsplat）、實拍讀取、pick_evenly。

程式來源：
  ① pytest；NumPy；OpenCV（經 core/images.py 寫測試影像）
  ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.core import colmap_model as cm
from gs3d_pipeline.core import views
from gs3d_pipeline.core.images import imwrite


def _model(names: list[str]) -> cm.Model:
    cams = {1: cm.Camera(1, "PINHOLE", 64, 48, np.array([50.0, 51.0, 32.0, 24.0]))}
    images = {i + 1: cm.Image(i + 1, np.array([1.0, 0, 0, 0]), np.array([0.0, 0, float(i)]), 1, name)
              for i, name in enumerate(names)}
    return cm.Model(cams, images, {})


def test_flat_name() -> None:
    assert views.flat_name("cam0/group_00001.jpg") == "cam0__group_00001.jpg"
    assert views.flat_name("a.jpg") == "a.jpg"


def test_select_test_views_follows_gsplat_rule() -> None:
    """gsplat：影像依（攤平後的）檔名排序，索引 % test_every == 0 的是測試視角。"""
    names = [f"cam{c}/group_{g:05d}.jpg" for g in range(1, 11) for c in (1, 0)]     # 加入順序與檔名順序不同
    rng = np.random.default_rng(0)
    names = [names[i] for i in rng.permutation(len(names))]
    tv = views.select_test_views(_model(names), Path("imgs"), 3)
    flat_sorted = sorted(views.flat_name(n) for n in names)
    expect = [n for i, n in enumerate(flat_sorted) if i % 3 == 0]
    assert [views.flat_name(v.name) for v in tv] == expect
    assert [v.path for v in tv] == [Path("imgs") / n for n in expect]


def test_names_list_matches_select_test_views() -> None:
    """M6b：照片模式的測試清單 = every_nth_names；依清單取回的視角與 select_test_views 相同。"""
    names = [f"cam{c}/group_{g:05d}.jpg" for g in range(1, 11) for c in (1, 0)]
    m = _model(names)
    lst = views.every_nth_names(m, 4)
    tv = views.select_test_views(m, Path("imgs"), 4)
    assert lst == [v.name for v in tv]
    back = views.views_by_names(m, Path("imgs"), list(reversed(lst)))        # 清單順序不影響（依攤平檔名排序）
    assert [v.name for v in back] == lst and [v.path for v in back] == [v.path for v in tv]
    np.testing.assert_allclose(back[1].t, tv[1].t)
    with pytest.raises(ValueError, match="不在模型中"):
        views.views_by_names(m, Path("imgs"), ["cam9/nope.jpg"])


def test_select_test_views_sorts_by_flat_name() -> None:
    """排序用攤平後的檔名：'a/z.jpg' → 'a__z.jpg' 排在 'a0.jpg' 之後（'/' < '0' < '_'）。"""
    tv = views.select_test_views(_model(["a/z.jpg", "a0.jpg"]), Path("imgs"), 1)
    assert [v.name for v in tv] == ["a0.jpg", "a/z.jpg"]


def test_select_test_views_pose_and_intrinsics() -> None:
    m = _model(["cam0/b.jpg", "cam0/a.jpg"])
    (v,) = views.select_test_views(m, Path("imgs"), 2)
    assert v.name == "cam0/a.jpg"
    np.testing.assert_array_equal(v.K, [[50, 0, 32], [0, 51, 24], [0, 0, 1]])
    np.testing.assert_array_equal(v.R, np.eye(3))
    np.testing.assert_array_equal(v.t, [0, 0, 1.0])            # cam0/a.jpg 是第 2 張加入（tvec z = 1）


def test_select_test_views_every_zero_means_all() -> None:
    assert len(views.select_test_views(_model(["a.jpg", "b.jpg", "c.jpg"]), Path("imgs"), 0)) == 3


def test_test_view_reads_ground_truth(tmp_path: Path) -> None:
    img =np.zeros((48, 64, 3), np.uint8)
    img[..., 0] = 255                                            # BGR：藍色
    imwrite(tmp_path / "cam0__a.png", img)
    (v,) = views.select_test_views(_model(["cam0/a.png"]), tmp_path, 1)
    np.testing.assert_array_equal(v.gt_bgr(), img)
    rgb = v.gt()
    assert rgb.flags["C_CONTIGUOUS"]
    assert (rgb[0, 0] == [0, 0, 255]).all()
    assert v.label() == "a cam0"


def test_test_view_missing_file(tmp_path: Path) -> None:
    (v,) = views.select_test_views(_model(["cam0/a.png"]), tmp_path, 1)
    with pytest.raises(FileNotFoundError):
        v.gt_bgr()


def test_label_without_folder() -> None:
    (v,) = views.select_test_views(_model(["single.jpg"]), Path("imgs"), 1)
    assert v.label() == "single.jpg"


@pytest.mark.parametrize(("n", "k", "expect"), [
    (15, 4, [0, 5, 9, 14]),
    (3, 10, [0, 1, 2]),
    (1, 1, [0]),
    (0, 3, []),
    (5, 0, []),
])
def test_pick_evenly(n: int, k: int, expect: list[int]) -> None:
    assert views.pick_evenly(n, k) == expect
