"""合成 ChArUco 標定資料（測試用）：已知內參、畸變與兩台的相對位置，把 config/board.yaml 的板子投影成兩台相機的照片。

做法：
1. OpenCV generateImage 產生板子影像（紋理）。在紋理上偵測角點，擬合「板子座標 mm → 紋理像素」的仿射轉換，
   不依賴 OpenCV 版本對板子座標方向的定義；方向相反時板子位姿多轉 180°，相機看到的才不是鏡像。
2. 每台相機的每個像素：undistortPointsIter 得到正規化座標（含畸變）→ 與板子平面求交點 → 板子座標 → 紋理像素 → remap。
   紋理先模糊（減少取樣的鋸齒），成像後再輕微模糊（鏡頭），存成品質 95 的 JPEG（同相機的 MJPEG）。
3. 板子位姿以 cam0 座標給定；cam1：P_cam1 = R1 (P_cam0 - C1)，即 T1 = -R1 C1，基線 |T1| = 341 mm。
   第 MISMATCH 組的 cam1 用另一個位姿（模擬兩台不是同時拍到），外參計算時第 1 輪就要被剔除。

影像 1280×960（實機 2048×1536 的縮小版，測試較快）；fx ≈ 1300，板子在 0.68–1.0 m，ArUco 每格約 4–6 像素。

程式來源：
  ① OpenCV（aruco CharucoBoard.generateImage、undistortPointsIter、remap、GaussianBlur、imencode、Rodrigues）、numpy
  ② pi_rig.calib.CalibBoard、pi_rig.config.load_yaml
  ③ 自行撰寫
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from pi_rig.calib import CalibBoard
from pi_rig.config import load_yaml

PROJECT_DIR = Path(__file__).resolve().parents[1]
BOARD_YAML = PROJECT_DIR / "config" / "board.yaml"
CALIB_YAML = PROJECT_DIR / "config" / "calib.yaml"

SIZE = (1280, 960)
K0 = np.array([[1300.0, 0.0, 646.0], [0.0, 1302.0, 474.0], [0.0, 0.0, 1.0]])
D0 = np.array([-0.08, 0.05, 0.0006, -0.0004, 0.0])
K1 = np.array([[1285.0, 0.0, 633.0], [0.0, 1288.0, 489.0], [0.0, 0.0, 1.0]])
D1 = np.array([-0.07, 0.04, -0.0005, 0.0003, 0.0])
C1 = np.array([341.0, 0.0, 0.0])               # cam1 的鏡頭中心（cam0 座標，mm）
BASELINE_MM = 341.0

# 板子中心在 cam0 座標的位置 (x, y, z mm) 與傾斜 (繞 x、y、z 軸的角度，度)；兩台都看得到
POSES = [
    (130, 0, 700, 0, 0, 0),
    (130, -100, 750, 20, 0, 5),
    (130, 100, 750, -20, 0, -5),
    (60, 0, 850, 0, 25, 0),
    (200, 0, 850, 0, -25, 0),
    (0, -150, 1000, 15, 20, 10),
    (250, -150, 1000, 15, -20, -10),
    (0, 150, 1000, -15, 20, -10),
    (250, 150, 1000, -15, -20, 10),
    (130, 0, 900, 25, 15, 20),
    (130, 0, 900, -25, -15, -20),
    (100, -50, 800, 10, 10, 30),
    (160, 50, 800, -10, -10, -30),
    (-50, 0, 1000, 0, 30, 0),
    (300, 0, 1000, 0, -30, 0),
    (130, 0, 680, 10, -10, 0),
]
MISMATCH = 7                                     # 第 8 組（group_00008）：cam1 拍到的板子位置不同
MISMATCH_SHIFT = (40.0, 20.0, 0.0, 0.0, 0.0, 6.0)
NEAR_POSE = (0, 0, 420, 0, 0, 0)                 # 拍照時數角點的測試：板子正對 cam0、整塊在畫面內


def rot(ax: float, ay: float, az: float) -> np.ndarray:
    """Rz · Ry · Rx（角度，度）。"""
    a, b, c = np.radians([ax, ay, az])
    rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    ry = np.array([[np.cos(b), 0, np.sin(b)], [0, 1, 0], [-np.sin(b), 0, np.cos(b)]])
    rz = np.array([[np.cos(c), -np.sin(c), 0], [np.sin(c), np.cos(c), 0], [0, 0, 1]])
    return rz @ ry @ rx


R1 = rot(0, 6, 1)                                # cam1 向內轉 6°（看向 cam0 那一側）、滾轉 1°
T1 = -R1 @ C1


class Texture:
    """板子影像與「板子座標 mm → 紋理像素」的仿射轉換。"""

    def __init__(self, board_cfg: dict, ppm: float = 4.0, margin: int = 40):
        cb = CalibBoard(board_cfg)
        sq = float(board_cfg["square_length_mm"])
        w, h = round(cb.sx * sq * ppm) + 2 * margin, round(cb.sy * sq * ppm) + 2 * margin
        img = cb.board.generateImage((w, h), marginSize=margin, borderBits=1)
        corners, ids = cb.detect(img)
        assert len(ids) >= cb.max_corners - 8, f"紋理上只偵測到 {len(ids)} 個角點"
        obj = cb.object_points(ids)[:, :2]
        X = np.column_stack([obj, np.ones(len(obj))])
        M, *_ = np.linalg.lstsq(X, corners, rcond=None)
        self.A = M.T                                         # (2, 3)：紋理像素 = A · [bx, by, 1]
        resid = np.abs(X @ M - corners).max()
        assert resid < 0.5, f"仿射擬合誤差 {resid:.3f} px"
        self.flipped = float(np.linalg.det(self.A[:, :2])) < 0   # 紋理的 y 和板子座標的 y 方向相反
        self.img = cv2.GaussianBlur(img, (0, 0), 1.0)
        self.center = np.array([cb.sx * sq / 2, cb.sy * sq / 2, 0.0])

    def pose(self, p: tuple[float, ...]) -> tuple[np.ndarray, np.ndarray]:
        """板子位姿（cam0 座標）：X_cam0 = R · X_board + t。"""
        x, y, z, ax, ay, az = p
        base = np.diag([1.0, -1.0, -1.0]) if self.flipped else np.eye(3)
        R = rot(ax, ay, az) @ base
        return R, np.array([x, y, z], float) - R @ self.center


class SynthCamera:
    """一台合成相機：每個像素的正規化座標（含畸變）預先算好，換板子位姿時只做平面交點與 remap。"""

    def __init__(self, K: np.ndarray, D: np.ndarray, size: tuple[int, int] = SIZE):
        self.size = size
        w, h = size
        u, v = np.meshgrid(np.arange(w, dtype=np.float64), np.arange(h, dtype=np.float64))
        pts = np.stack([u.ravel(), v.ravel()], axis=1).reshape(-1, 1, 2)
        crit = (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 100, 1e-12)
        # [引用] OpenCV undistortPointsIter：像素 → 去畸變的正規化座標（P = 單位矩陣）
        n = cv2.undistortPointsIter(pts, K, D, np.eye(3), np.eye(3), crit).reshape(-1, 2)
        self.rays = np.column_stack([n, np.ones(len(n))])

    def render(self, tex: Texture, R: np.ndarray, t: np.ndarray) -> np.ndarray:
        w, h = self.size
        H = np.column_stack([R[:, 0], R[:, 1], t])        # 板子平面（z=0）→ 相機座標
        q = self.rays @ np.linalg.inv(H).T                  # 每條光線與平面的交點（齊次板子座標）
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            bx, by = q[:, 0] / q[:, 2], q[:, 1] / q[:, 2]
            front = q[:, 2] > 1e-12                          # 交點在相機前方
            mx = np.where(front, tex.A[0, 0] * bx + tex.A[0, 1] * by + tex.A[0, 2], -100.0)
            my = np.where(front, tex.A[1, 0] * bx + tex.A[1, 1] * by + tex.A[1, 2], -100.0)
        mx = np.clip(np.nan_to_num(mx, nan=-100.0, posinf=-100.0, neginf=-100.0), -100, 1e5)
        my = np.clip(np.nan_to_num(my, nan=-100.0, posinf=-100.0, neginf=-100.0), -100, 1e5)
        img = cv2.remap(tex.img, mx.reshape(h, w).astype(np.float32), my.reshape(h, w).astype(np.float32),
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=150)
        return cv2.GaussianBlur(img, (0, 0), 0.7)


def jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    assert ok
    return buf.tobytes()


@dataclass
class SynthRig:
    groups: list[tuple[bytes, bytes]] = field(default_factory=list)   # 每組 (cam0.jpg, cam1.jpg)
    near: bytes = b""                                                  # 板子正對 cam0、距離 0.42 m

    def write_session(self, d: Path) -> Path:
        """寫成標定 session 的資料夾（group_xxxxx/cam0.jpg、cam1.jpg）。"""
        for i, (a, b) in enumerate(self.groups):
            g = d / f"group_{i + 1:05d}"
            g.mkdir(parents=True)
            (g / "cam0.jpg").write_bytes(a)
            (g / "cam1.jpg").write_bytes(b)
        return d


def make_synth() -> SynthRig:
    tex = Texture(load_yaml(BOARD_YAML))
    cam0, cam1 = SynthCamera(K0, D0), SynthCamera(K1, D1)
    out = SynthRig()
    for i, p in enumerate(POSES):
        R, t = tex.pose(p)
        img0 = cam0.render(tex, R, t)
        if i == MISMATCH:
            R, t = tex.pose(tuple(a + b for a, b in zip(p, MISMATCH_SHIFT, strict=True)))
        img1 = cam1.render(tex, R1 @ R, R1 @ t + T1)
        out.groups.append((jpeg(img0), jpeg(img1)))
    R, t = tex.pose(NEAR_POSE)
    out.near = jpeg(cam0.render(tex, R, t))
    return out
