"""檢查圖共用的小工具（S8、S9、S10、S12 共用）。

2026-12-12（REFACTOR_PLAN.md P1）：相機顏色與「板子外框的世界座標」原本各步驟各寫一次，統一到這裡。
俯視 / 側視圖本身各步驟的畫法不同（背景色、點的畫法、標示），合併會改變檢查圖，不在此合併。

程式來源：
  ① 外部套件：NumPy
  ② 本專題既有模組：common/core/charuco.py（CharucoBoard：外框、中心）、common/core/geometry.py（BOARD_TO_YUP）、
     common/core/io_utils.py（load_json）
  ③ 自行撰寫：board_outline_world、board_outline_of_run（原 S9 / S10 / S12 的寫法，P1 統一）
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .charuco import CharucoBoard
from .geometry import BOARD_TO_YUP
from .io_utils import load_json

CAM_COLORS = [(200, 110, 30), (30, 140, 255), (60, 170, 60), (170, 60, 170)]   # BGR：cam0 藍、cam1 橘、cam2 綠、cam3 紫


def board_outline_world(board_cfg: dict, origin: str = "board_center") -> np.ndarray:
    """板子外框四角在世界座標（S9 對齊後：公尺、Y 朝上），(4, 3)。origin：board_center | board_corner（同場景檔 align.origin）。"""
    board = CharucoBoard(board_cfg)
    o = board.center_mm if origin == "board_center" else board.obj_all[0]
    return (BOARD_TO_YUP @ ((board.outline_mm() - o) / 1000.0).T).T


def board_outline_of_run(board_cfg: dict, s9_run: Path) -> np.ndarray | None:
    """依 S9 run 的 alignment.json：ChArUco 對齊時回傳板子外框（世界座標），否則 None。"""
    p = Path(s9_run) / "alignment.json"
    align = load_json(p) if p.exists() else {}
    if align.get("mode") != "charuco":
        return None
    return board_outline_world(board_cfg, align.get("origin", "board_center"))
