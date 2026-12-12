"""幾何工具：四元數、相似轉換（Umeyama）、多視角三角化、相機位姿轉換。

COLMAP 位姿慣例：X_cam = R · X_world + t（cam_from_world），四元數順序 (w, x, y, z)。

程式來源：
  ① NumPy（np.linalg.svd、np.linalg.eigh）
     - [引用] Umeyama, "Least-squares estimation of transformation parameters between two point patterns", TPAMI 1991
     - [引用] 旋轉矩陣 → 四元數：Bar-Itzhack, "New method for extracting the quaternion from a rotation matrix", 2000
       （對稱矩陣 K 的最大特徵向量；同 COLMAP 文件的做法）
  ② 移植自原資料夾 common/core/geometry.py（2026-12-12，數值運算不變，只補型別）
  ③ 自行撰寫（原資料夾撰寫）：DLT 三角化、transform_pose、BOARD_TO_YUP
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike


def qvec_to_R(q: ArrayLike) -> np.ndarray:
    w, x, y, z = np.asarray(q, np.float64) / np.linalg.norm(q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
        [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
        [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
    ])


def R_to_qvec(R: ArrayLike) -> np.ndarray:
    """旋轉矩陣轉四元數 (w, x, y, z)，w >= 0。"""
    M = np.asarray(R, np.float64)
    K = np.array([
        [M[0, 0] - M[1, 1] - M[2, 2], 0, 0, 0],
        [M[1, 0] + M[0, 1], M[1, 1] - M[0, 0] - M[2, 2], 0, 0],
        [M[2, 0] + M[0, 2], M[2, 1] + M[1, 2], M[2, 2] - M[0, 0] - M[1, 1], 0],
        [M[2, 1] - M[1, 2], M[0, 2] - M[2, 0], M[1, 0] - M[0, 1], M[0, 0] + M[1, 1] + M[2, 2]],
    ]) / 3.0
    vals, vecs = np.linalg.eigh(K)
    q = vecs[[3, 0, 1, 2], np.argmax(vals)]
    return -q if q[0] < 0 else q


def quat_multiply(a: ArrayLike, b: ArrayLike) -> np.ndarray:
    """四元數乘法 a ⊗ b，支援 (4,) 與 (N, 4)，順序 (w, x, y, z)。"""
    qa, qb = np.asarray(a, np.float64), np.asarray(b, np.float64)
    aw, ax, ay, az = np.moveaxis(qa, -1, 0)
    bw, bx, by, bz = np.moveaxis(qb, -1, 0)
    return np.stack([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], axis=-1)


def umeyama(src: ArrayLike, dst: ArrayLike) -> tuple[float, np.ndarray, np.ndarray]:
    """求相似轉換 dst ≈ s · R · src + t（Umeyama 1991）。回傳 (s, R, t)。"""
    S_, D_ = np.asarray(src, np.float64), np.asarray(dst, np.float64)
    mu_s, mu_d = S_.mean(0), D_.mean(0)
    xs, xd = S_ - mu_s, D_ - mu_d
    cov = xd.T @ xs / len(S_)
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(3)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:          # [引用] Umeyama 1991 式 (39)：避免得到反射
        S[2, 2] = -1
    R = U @ S @ Vt
    var_s = (xs ** 2).sum() / len(S_)
    s = float(np.trace(np.diag(D) @ S) / var_s)
    t = mu_d - s * R @ mu_s
    return s, R, t


def triangulate_dlt(Ps: Sequence[np.ndarray], pts: Sequence[ArrayLike]) -> np.ndarray:
    """多視角 DLT 三角化：Ps 為 3x4 投影矩陣，pts 為對應的像素座標 (2,)。"""
    A: list[np.ndarray] = []
    for P, xy in zip(Ps, pts, strict=True):
        x, y = np.asarray(xy, np.float64)
        A.append(x * P[2] - P[0])
        A.append(y * P[2] - P[1])
    _, _, Vt = np.linalg.svd(np.asarray(A))
    X = Vt[-1]
    return X[:3] / X[3]


def project(P: np.ndarray, X: ArrayLike) -> np.ndarray:
    x = P @ np.append(X, 1.0)
    return x[:2] / x[2]


def transform_pose(R_cw: np.ndarray, t_cw: ArrayLike, s: float, R: np.ndarray,
                   t: ArrayLike) -> tuple[np.ndarray, np.ndarray]:
    """世界座標套用相似轉換 X' = s·R·X + t 後，相機位姿 (cam_from_world) 的新值。

    相機座標同時乘上 s（保持單位一致）：R' = R_cw · Rᵀ，t' = s·t_cw − R'·t
    """
    R_new = R_cw @ R.T
    t_new = s * np.asarray(t_cw) - R_new @ np.asarray(t)
    return R_new, t_new


# 板子座標（OpenCV：x 右、y 下、z 指向板子背面 = 桌面下方）→ 世界座標（x 同板子、y 朝上、z = 板子 y）
BOARD_TO_YUP = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])
