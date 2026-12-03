"""伺服器端的 ChArUco 板與角點偵測（S9 尺度對齊用）。

依 config/board.yaml 建立板子；角點的板子座標單位為 mm（OpenCV 慣例：x 向右、y 向下、z 指向板子背面，z = 0 為板面）。

程式來源：
  ① 外部套件：OpenCV（opencv-python 4.11）cv2.aruco.getPredefinedDictionary、CharucoBoard、CharucoParameters、
     CharucoDetector.detectBoard、DetectorParameters（ChArUco：Garrido-Jurado et al., Pattern Recognition 2014）
  ② 本專題既有模組：與 common/pi_calib.py 的 CalibBoard 相同做法（Pi 端標定用，只依賴 pi_common）；
     此處另寫一份給伺服器用，避免 common.core 依賴 Pi 端模組
  ③ 本檔自行撰寫：板子中心 / 相鄰角點的計算、偵測結果整理
"""
from __future__ import annotations

import numpy as np


class CharucoBoard:
    def __init__(self, board_cfg: dict):
        import cv2
        self.cfg = board_cfg
        self.sx, self.sy = int(board_cfg["squares_x"]), int(board_cfg["squares_y"])
        self.square_mm = float(board_cfg["square_length_mm"])
        # [引用] OpenCV cv2.aruco：依字典與尺寸建立 ChArUco 板與偵測器（同 common/pi_calib.py CalibBoard）
        d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, board_cfg["dictionary"]))
        self.board = cv2.aruco.CharucoBoard((self.sx, self.sy), self.square_mm,
                                            float(board_cfg["marker_length_mm"]), d)
        self.board.setLegacyPattern(bool(board_cfg.get("legacy_pattern", False)))
        cp = cv2.aruco.CharucoParameters()
        cp.tryRefineMarkers = True
        self.detector = cv2.aruco.CharucoDetector(self.board, cp, cv2.aruco.DetectorParameters())
        self.obj_all = np.asarray(self.board.getChessboardCorners(), np.float64).reshape(-1, 3)   # (N, 3) mm
        self.n_corners = len(self.obj_all)

    @property
    def center_mm(self) -> np.ndarray:
        """板子中心（內角點的幾何中心 = 整塊板子的中心）。"""
        return self.obj_all.mean(axis=0)

    def outline_mm(self) -> np.ndarray:
        """板子外框四個角（mm，順序：左上、右上、右下、左下）。"""
        w, h = self.sx * self.square_mm, self.sy * self.square_mm
        return np.array([[0, 0, 0], [w, 0, 0], [w, h, 0], [0, h, 0]], np.float64)

    def neighbor_pairs(self, ids) -> list[tuple[int, int]]:
        """ids 之中，板子上相距一個方格（水平或垂直相鄰）的角點對。"""
        ids = sorted(int(i) for i in ids)
        out = []
        for a_i, a in enumerate(ids):
            for b in ids[a_i + 1:]:
                if abs(np.linalg.norm(self.obj_all[a] - self.obj_all[b]) - self.square_mm) < 1e-6:
                    out.append((a, b))
        return out

    def detect(self, gray) -> tuple[np.ndarray, np.ndarray]:
        """回傳 (corners (N, 2) OpenCV 像素座標（像素中心為整數）, ids (N,))。"""
        # [引用] OpenCV CharucoDetector.detectBoard：偵測 ArUco marker 後內插並次像素精修 ChArUco 角點
        corners, ids, _, _ = self.detector.detectBoard(gray)
        if ids is None or len(ids) == 0:
            return np.zeros((0, 2), np.float64), np.zeros((0,), np.int64)
        return corners.reshape(-1, 2).astype(np.float64), ids.reshape(-1).astype(np.int64)
