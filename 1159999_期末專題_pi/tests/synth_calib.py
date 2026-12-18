"""合成 ChArUco 標定資料（測試用）：已知內參、畸變與兩台的相對位置，把 config/board.yaml 的板子投影成兩台相機的照片。

做法：
1. OpenCV generateImage 產生板子影像（紋理）。在紋理上偵測角點，擬合「板子座標 mm → 紋理像素」的仿射轉換，
   不依賴 OpenCV 版本對板子座標方向的定義；方向相反時板子位姿多轉 180°，相機看到的才不是鏡像。
2. 每台相機的每個像素：undistortPointsIter 得到正規化座標（含畸變）→ 與板子平面求交點 → 板子座標 → 紋理像素 → remap。
   紋理先模糊（減少取樣的鋸齒），成像後再輕微模糊（鏡頭），存成品質 95 的 JPEG（同相機的 MJPEG）。
3. 板子位姿以 cam0 座標給定；cam1：P_cam1 = R1 (P_cam0 - C1)，即 T1 = -R1 C1，基線 |T1| = 341 mm。
   第 MISMATCH 組的 cam1 用另一個位姿（模擬兩台不是同時拍到），外參計算時第 1 輪就要被剔除。

影像 1280×960（實機 2048×1536 的縮小版，測試較快）；fx ≈ 1300，板子在 0.68–1.0 m，ArUco 每格約 4–6 像素。

B0397（P5c，make_synth_quad）：4 顆十字排列（同支架：RX0 右、RX1 下、RX2 左、RX3 上，相鄰間距 QUAD_D_MM），
RX1 滾轉 90°、RX3 上下顛倒（滾轉 180°）、RX2 只轉一點；每格 1280×960（實機 2028×1520 的縮小版），
4 格依 QUAD_TILES 拼成一張 quad.jpg（2560×1920），session.json 同 photo.QuadShot（format_version 2）。
第 QUAD_MISMATCH 組的下排（RX2、RX3）用另一個板子位姿（模擬下排晚一幀、板子在動）：
cam0–cam2、cam0–cam3 兩對要剔除這組，cam0–cam1 不受影響。

程式來源：
  ① OpenCV（aruco CharucoBoard.generateImage、undistortPointsIter、remap、GaussianBlur、imencode、Rodrigues）、numpy；
     Python 標準函式庫 json
  ② pi_rig.calib.CalibBoard、pi_rig.config.load_yaml、pi_rig.quadcam.tile_rect
  ③ 自行撰寫
P5c（2026-12-18）：新增 B0397 的 4 顆合成資料（make_synth_quad、SynthQuad）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from pi_rig.calib import CalibBoard
from pi_rig.config import load_yaml
from pi_rig.quadcam import tile_rect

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


# ---------------------------------------------------------------- B0397（P5c）
QUAD_TILES = {0: (0, 0), 1: (0, 1), 2: (1, 0), 3: (1, 1)}      # 同 config/pi.yaml（2026-12-18 確認）；下排 = RX2、RX3
QUAD_SIZE = (2 * SIZE[0], 2 * SIZE[1])
QUAD_ROTATION = {0: 0, 1: 0, 2: 0, 3: 0}                       # session.json 記的顯示旋轉
QUAD_D_MM = 100.0
QUAD_K = {0: K0, 1: K1,
          2: np.array([[1310.0, 0.0, 640.0], [0.0, 1311.0, 482.0], [0.0, 0.0, 1.0]]),
          3: np.array([[1292.0, 0.0, 651.0], [0.0, 1294.0, 470.0], [0.0, 0.0, 1.0]])}
QUAD_DIST = {0: D0, 1: D1, 2: np.array([-0.09, 0.06, 0.0004, 0.0002, 0.0]),
             3: np.array([-0.075, 0.045, -0.0003, -0.0005, 0.0])}
# 鏡頭中心（cam0 座標，mm；x 右、y 下）：十字的中心在 (−D, 0)
QUAD_C = {1: np.array([-QUAD_D_MM, QUAD_D_MM, 0.0]), 2: np.array([-2 * QUAD_D_MM, 0.0, 0.0]),
          3: np.array([-QUAD_D_MM, -QUAD_D_MM, 0.0])}
QUAD_R = {1: rot(-3, 4, 90), 2: rot(0, 5, 2), 3: rot(4, 3, 180)}   # 最後的 Rz 是滾轉：90°、2°、180°
QUAD_T = {b: -QUAD_R[b] @ QUAD_C[b] for b in QUAD_C}
QUAD_BASELINE_MM = {b: float(np.linalg.norm(c)) for b, c in QUAD_C.items()}   # 141.4、200、141.4
QUAD_SUGGESTED = {0: 0, 1: 270, 2: 0, 3: 180}                   # 顯示旋轉全為 0 時的建議值（滾轉 90 → 270）
QUAD_POSES = [(x - 130 - QUAD_D_MM, *rest) for x, *rest in POSES]   # 板子移到十字中心的前方
QUAD_MISMATCH = 7                                                 # 第 8 組（group_00008）的下排


@dataclass
class SynthQuad:
    groups: list[bytes] = field(default_factory=list)   # 每組的 quad.jpg
    near: bytes = b""                                   # 每格的板子都在近處正前方（只用於數角點的測試）

    def write_session(self, d: Path, rotation: dict[int, int] | None = None) -> Path:
        """寫成 B0397 的標定 session（session.json 的 format_version 2、group_xxxxx/quad.jpg）。"""
        rot = QUAD_ROTATION if rotation is None else rotation
        d.mkdir(parents=True)
        sj = {"format_version": 2, "camera": "B0397", "mode": "calib", "scene": "calib_object", "profile": "object",
              "session": d.name,
              "quad": {"size": list(QUAD_SIZE), "tile": list(SIZE),
                       "tiles": {str(k): list(v) for k, v in QUAD_TILES.items()},
                       "display_rotation": {str(k): v for k, v in rot.items()}},
              "cameras": [{"id": rx, "name": f"RX{rx}", "tile": list(pos), "rect": list(tile_rect(pos, QUAD_SIZE))}
                          for rx, pos in QUAD_TILES.items()]}
        (d / "session.json").write_text(json.dumps(sj, ensure_ascii=False), encoding="utf-8")
        for i, data in enumerate(self.groups):
            g = d / f"group_{i + 1:05d}"
            g.mkdir()
            (g / "quad.jpg").write_bytes(data)
        return d


def _compose(tiles: dict[int, np.ndarray]) -> bytes:
    img = np.full((QUAD_SIZE[1], QUAD_SIZE[0]), 150, np.uint8)
    for rx, pos in QUAD_TILES.items():
        x, y, w, h = tile_rect(pos, QUAD_SIZE)
        img[y:y + h, x:x + w] = tiles[rx]
    return jpeg(img)


def make_synth_quad() -> SynthQuad:
    tex = Texture(load_yaml(BOARD_YAML))
    cams = {rx: SynthCamera(QUAD_K[rx], QUAD_DIST[rx]) for rx in QUAD_TILES}
    out = SynthQuad()
    for i, p in enumerate(QUAD_POSES):
        R, t = tex.pose(p)
        tiles = {0: cams[0].render(tex, R, t)}
        for b in (1, 2, 3):
            Rb, tb = R, t
            if i == QUAD_MISMATCH and b in (2, 3):     # 下排：板子已經移動
                Rb, tb = tex.pose(tuple(a + s for a, s in zip(p, MISMATCH_SHIFT, strict=True)))
            tiles[b] = cams[b].render(tex, QUAD_R[b] @ Rb, QUAD_R[b] @ tb + QUAD_T[b])
        out.groups.append(_compose(tiles))
    R, t = tex.pose(NEAR_POSE)
    out.near = _compose({rx: cam.render(tex, R, t) for rx, cam in cams.items()})
    return out
