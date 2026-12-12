"""core/charuco.py 與 core/plots.py：ChArUco 板、合成影像的角點偵測、板子外框的世界座標。

程式來源：
  ① pytest；NumPy；OpenCV（cv2.aruco.CharucoBoard.generateImage 產生合成板子影像、cv2.findHomography）
  ③ 自行撰寫
"""

from __future__ import annotations

import numpy as np
import pytest

from conftest import BOARD
from gs3d_pipeline.core import plots
from gs3d_pipeline.core.charuco import CharucoBoard


@pytest.fixture(scope="module")
def board() -> CharucoBoard:
    return CharucoBoard(BOARD)


def test_board_geometry(board: CharucoBoard) -> None:
    assert board.n_corners == 11 * 8
    np.testing.assert_allclose(board.obj_all[0], [30, 30, 0])
    np.testing.assert_allclose(board.obj_all[1], [60, 30, 0])            # id 依列排列：x 方向先增加
    np.testing.assert_allclose(board.obj_all[11], [30, 60, 0])
    np.testing.assert_allclose(board.center_mm, [180, 135, 0])
    np.testing.assert_allclose(board.outline_mm(), [[0, 0, 0], [360, 0, 0], [360, 270, 0], [0, 270, 0]])


def test_neighbor_pairs(board: CharucoBoard) -> None:
    assert board.neighbor_pairs([12, 0, 11, 1]) == [(0, 1), (0, 11), (1, 12), (11, 12)]
    assert board.neighbor_pairs([0, 2]) == []


def test_detect_synthetic_board(board: CharucoBoard) -> None:
    """OpenCV 依同一塊板子設定產生的影像：偵測到全部 88 個角點，位置符合平面投影（單應性殘差 < 0.5 px）。"""
    import cv2

    img = board.board.generateImage((1440, 1080), marginSize=60)
    corners, ids = board.detect(img)
    assert sorted(ids.tolist()) == list(range(88))
    assert corners.shape == (88, 2)
    obj = board.obj_all[ids, :2]
    H, _ = cv2.findHomography(obj, corners)
    proj = cv2.perspectiveTransform(obj.reshape(-1, 1, 2), H).reshape(-1, 2)
    assert np.abs(proj - corners).max() < 0.5
    pos = {int(i): c for i, c in zip(ids, corners, strict=True)}
    assert pos[1][0] > pos[0][0]                                         # 板子 x → 影像右
    assert pos[11][1] > pos[0][1]                                        # 板子 y → 影像下


def test_detect_empty_image(board: CharucoBoard) -> None:
    corners, ids = board.detect(np.full((480, 640), 255, np.uint8))
    assert corners.shape == (0, 2)
    assert ids.shape == (0,)


def test_board_outline_world() -> None:
    """align 後（公尺、Y 朝上）：板子平放在 y = 0，板子 x → 世界 x、板子 y → 世界 z。"""
    np.testing.assert_allclose(plots.board_outline_world(BOARD, "board_center"),
                               [[-0.18, 0, -0.135], [0.18, 0, -0.135], [0.18, 0, 0.135], [-0.18, 0, 0.135]],
                               atol=1e-12)
    np.testing.assert_allclose(plots.board_outline_world(BOARD, "board_corner"),
                               [[-0.03, 0, -0.03], [0.33, 0, -0.03], [0.33, 0, 0.24], [-0.03, 0, 0.24]],
                               atol=1e-12)


def test_cam_colors() -> None:
    assert len(plots.CAM_COLORS) >= 2
    assert all(len(c) == 3 for c in plots.CAM_COLORS)
