"""讀 COLMAP 資料庫 database.db（sqlite，只讀）：影像名稱、特徵點、幾何驗證後的匹配、特徵統計。

座標慣例：COLMAP 影像座標以左上角為 (0, 0)、第一個像素中心為 (0.5, 0.5)；OpenCV 以像素中心為整數。
db_keypoints 回傳 OpenCV 慣例（減 0.5），給 cv2.undistortPoints 等使用。

程式來源：
  ① Python 標準函式庫 sqlite3；NumPy
     [引用] COLMAP database 格式（src/colmap/scene/database.cc）：
       pair_id = image_id1 × 2147483647 + image_id2（image_id1 < image_id2）；
       keypoints.data 為 float32、rows × cols（SIFT 為 6：x, y, a11, a12, a21, a22）；
       two_view_geometries.data 為 uint32、rows × 2（兩張影像的特徵點索引）
  ② 移植自原資料夾 S8/sfm.py（2026-12-12，查詢與數值不變，只補型別）：
     PAIR_ID_FACTOR、db_names、db_keypoints、db_inlier_matches、db_feature_stats
  ③ 自行撰寫：pair_id（原本寫在 db_inlier_matches 中的算式獨立成函式）
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import numpy as np

PAIR_ID_FACTOR = 2147483647      # [引用] COLMAP database：pair_id = image_id1 * 2147483647 + image_id2


def pair_id(id1: int, id2: int) -> int:
    a, b = min(id1, id2), max(id1, id2)
    return a * PAIR_ID_FACTOR + b


def db_names(db: Path) -> dict[str, int]:
    """{影像名稱: image_id}。"""
    with sqlite3.connect(db) as c:
        return {n: i for i, n in c.execute("SELECT image_id, name FROM images")}


def db_keypoints(c: sqlite3.Connection, image_id: int) -> np.ndarray:
    """影像的特徵點位置（N × 2，OpenCV 像素慣例）。"""
    # [引用] COLMAP database 格式：keypoints.data 為 float32、rows × cols
    rows, cols, data = c.execute("SELECT rows, cols, data FROM keypoints WHERE image_id=?", (image_id,)).fetchone()
    out: np.ndarray = np.frombuffer(data, np.float32).reshape(rows, cols)[:, :2].astype(np.float64) - 0.5
    return out


def db_inlier_matches(c: sqlite3.Connection, id1: int, id2: int) -> np.ndarray | None:
    """幾何驗證後的匹配（N × 2，第 0 欄屬於 id1）；沒有時回傳 None。"""
    row = c.execute("SELECT rows, cols, data FROM two_view_geometries WHERE pair_id=?",
                    (pair_id(id1, id2),)).fetchone()
    if not row or not row[0]:
        return None
    m: np.ndarray = np.frombuffer(row[2], np.uint32).reshape(row[0], row[1]).astype(np.int64)
    return m if id1 < id2 else m[:, ::-1]


def db_feature_stats(db: Path) -> dict[str, Any]:
    """影像數、每張特徵點數的平均與最小、幾何驗證通過的影像對數。"""
    with sqlite3.connect(db) as c:
        n_img = c.execute("SELECT COUNT(*) FROM images").fetchone()[0]
        kp = [r[0] for r in c.execute("SELECT rows FROM keypoints")]
        n_pairs = c.execute("SELECT COUNT(*) FROM two_view_geometries WHERE rows > 0").fetchone()[0]
    return {"n_images_db": n_img, "keypoints_mean": float(np.mean(kp)) if kp else 0.0,
            "keypoints_min": int(min(kp)) if kp else 0, "n_verified_pairs": int(n_pairs)}
