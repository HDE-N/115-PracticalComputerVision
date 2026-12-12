"""尺度與座標對齊（align）的計算：去畸變相機的內參、角點三角化（逐次剔除最差觀測）、模型座標轉換。

程式來源：
  ① NumPy
     方法：多視角 DLT 三角化（Hartley & Zisserman, Multiple View Geometry）——實作在 core/geometry.py
  ② 移植自原資料夾 S9/align.py（2026-12-12，判斷與數值不變，只補型別）：intrinsics、triangulate_corner、transform_model
     core/geometry.py（triangulate_dlt、project、transform_pose、R_to_qvec）、core/colmap_model.py（Camera、Model）
  ③ 自行撰寫（原資料夾撰寫）：逐一剔除最大誤差觀測的三角化、模型轉換
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from gs3d_pipeline.core.colmap_model import Camera, Image, Model, Point3D
from gs3d_pipeline.core.geometry import R_to_qvec, project, transform_pose, triangulate_dlt

Observation = tuple[int, np.ndarray]           # (image_id, 像素座標 (2,)，COLMAP 慣例)


def intrinsics(cam: Camera) -> np.ndarray:
    """去畸變後的 PINHOLE / SIMPLE_PINHOLE 相機的 K；其他模型丟出 ValueError。"""
    if cam.model not in ("PINHOLE", "SIMPLE_PINHOLE"):
        raise ValueError(f"align 需要去畸變後的 PINHOLE 模型，收到 {cam.model}（請用 sfm 的 sparse_txt/）")
    return cam.K()


def triangulate_corner(obs: Sequence[Observation], P: Mapping[int, np.ndarray],
                       Rt: Mapping[int, tuple[np.ndarray, np.ndarray]], min_views: int,
                       max_err: float) -> tuple[np.ndarray, np.ndarray, list[Observation]] | None:
    """多視角 DLT；每次剔除重投影誤差最大的觀測，直到全部 ≤ max_err 或剩不到 min_views 張。

    回傳（3D 點, 各觀測的重投影誤差, 採用的觀測）；失敗時回傳 None。點必須在每台採用的相機前方。
    """
    use = list(obs)
    while len(use) >= min_views:
        X = triangulate_dlt([P[i] for i, _ in use], [xy for _, xy in use])
        errs = np.array([np.linalg.norm(project(P[i], X) - xy) for i, xy in use])
        depth_ok = all((Rt[i][0] @ X + Rt[i][1])[2] > 0 for i, _ in use)      # 點要在每台相機前方
        w = int(np.argmax(errs))
        if depth_ok and errs[w] <= max_err:
            return X, errs, use
        use.pop(w)
    return None


def transform_model(model: Model, s: float, R: np.ndarray, t: np.ndarray,
                    rename: Callable[[str], str] | None = None) -> Model:
    """X' = s·R·X + t 套用到相機位姿與 3D 點；rename(name) 可同時改影像名稱。"""
    images: dict[int, Image] = {}
    for iid, im in model.images.items():
        R_new, t_new = transform_pose(im.R(), im.tvec, s, R, t)
        images[iid] = dataclasses.replace(im, qvec=R_to_qvec(R_new), tvec=np.asarray(t_new, np.float64),
                                          name=rename(im.name) if rename else im.name)
    points: dict[int, Point3D] = {pid: dataclasses.replace(p, xyz=s * (R @ p.xyz) + t)
                                  for pid, p in model.points.items()}
    return Model(dict(model.cameras), images, points)
