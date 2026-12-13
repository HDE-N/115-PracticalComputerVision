"""一般點雲 / 網格工具（dense 步驟用）。

- read_ply_any / write_ply_any：一般 PLY（COLMAP fused.ply、poisson / delaunay 網格），保留原本的欄位與型別
  （3DGS 的 PLY 請用 core/gs_ply.py）
- xyz / colors01 / in_box / crop_mesh / face_normals / sample_mesh：常用的點雲 / 網格運算（NumPy）
- render_points：點投影到相機（GPU z-buffer），給檢查圖用
- headlight_shade：以相機為光源的明暗，看網格形狀用
查詢點到參考點雲的最近距離請用 core/knn.py 的 nn_dist_gpu。

座標一律是 align 後的公尺、Y 朝上；相機用 COLMAP 慣例（x_cam = R·X + t，像素 (0, 0) 在左上角像素的左上角）。

程式來源：
  ① NumPy；PyTorch（scatter_reduce、GPU 運算）
     - PLY 格式：Paul Bourke, "PLY - Polygon File Format"（標頭 element / property / list 的定義）
  ② 移植自原資料夾 common/core/pointcloud.py（2026-12-12，計算不變；只補型別，不再轉出 nn_dist_gpu）；
     M3：S11/dense.py 的 dist_summary、fmt_dist
  ③ 自行撰寫（原資料夾 S11 dense.py 撰寫）：PLY 讀寫、裁切、網格法向量與表面取樣、點投影
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

# [引用] PLY 格式的純量型別名稱（Bourke）→ NumPy 型別
_PLY2NP = {"char": "i1", "int8": "i1", "uchar": "u1", "uint8": "u1", "short": "i2", "int16": "i2",
           "ushort": "u2", "uint16": "u2", "int": "i4", "int32": "i4", "uint": "u4", "uint32": "u4",
           "float": "f4", "float32": "f4", "double": "f8", "float64": "f8"}
_NP2PLY = {"i1": "char", "u1": "uchar", "i2": "short", "u2": "ushort", "i4": "int", "u4": "uint",
           "f4": "float", "f8": "double"}


# ---------------------------------------------------------------- PLY
def read_ply_any(path: Path) -> dict[str, Any]:
    """回傳 {"vertex": 結構化陣列（欄位同檔案）, "faces": (F, 3) int64 或 None}。

    支援 binary_little_endian / binary_big_endian / ascii；
    面只支援三角形（COLMAP 的 poisson / delaunay 輸出都是三角形）。
    """
    with open(path, "rb") as f:
        header: list[str] = []
        while True:
            line = f.readline()
            if not line:
                raise ValueError(f"{path}：PLY 標頭不完整（沒有 end_header）")
            s = line.decode("ascii", "replace").strip()
            header.append(s)
            if s == "end_header":
                break
        data = f.read()
    if not header or header[0] != "ply":
        raise ValueError(f"{path}：不是 PLY 檔")
    fmt: str | None = None
    elements: list[dict[str, Any]] = []
    for s in header[1:]:
        t = s.split()
        if not t:
            continue
        if t[0] == "format":
            fmt = t[1]
        elif t[0] == "element":
            elements.append({"name": t[1], "count": int(t[2]), "props": []})
        elif t[0] == "property":
            if t[1] == "list":
                elements[-1]["props"].append(("list", t[2], t[3], t[4]))
            else:
                elements[-1]["props"].append((t[2], t[1]))
    out: dict[str, Any] = {"vertex": None, "faces": None}
    arr: np.ndarray                   # 各 element 的陣列（欄位與型別依檔案而定）
    if fmt == "ascii":
        lines = data.decode("ascii", "replace").splitlines()
        pos = 0
        for el in elements:
            rows = lines[pos:pos + el["count"]]
            pos += el["count"]
            if any(p[0] == "list" for p in el["props"]):
                arr = np.array([[int(x) for x in r.split()[:4]] for r in rows], np.int64).reshape(-1, 4)
                if len(arr) and not np.all(arr[:, 0] == 3):
                    raise ValueError(f"{path}：只支援三角形面")
                out["faces" if el["name"] == "face" else el["name"]] = arr[:, 1:4]
            else:
                n_props = len(el["props"])
                dt = np.dtype([(n, "<" + _PLY2NP[t]) for n, t in el["props"]])
                vals = np.array([r.split()[:n_props] for r in rows], np.float64).reshape(-1, n_props)
                arr = np.empty(len(vals), dt)
                for k, (n, _) in enumerate(el["props"]):
                    arr[n] = vals[:, k]
                out[el["name"]] = arr
        return out
    if fmt not in ("binary_little_endian", "binary_big_endian"):
        raise ValueError(f"{path}：不支援的 PLY 格式 {fmt}")
    end = "<" if fmt == "binary_little_endian" else ">"
    pos = 0
    for el in elements:
        props = el["props"]
        if any(p[0] == "list" for p in props):
            if len(props) != 1:
                raise ValueError(f"{path}：元素 {el['name']} 除了 list 還有其他屬性，不支援")
            _, ct, it, _ = props[0]
            dt = np.dtype([("n", end + _PLY2NP[ct]), ("v", end + _PLY2NP[it], (3,))])
            arr = np.frombuffer(data, dt, count=el["count"], offset=pos)
            if el["count"] and not np.all(arr["n"] == 3):
                raise ValueError(f"{path}：只支援三角形面（{el['name']} 有非 3 個頂點的面）")
            out["faces" if el["name"] == "face" else el["name"]] = arr["v"].astype(np.int64)
        else:
            dt = np.dtype([(n, end + _PLY2NP[t]) for n, t in props])
            arr = np.frombuffer(data, dt, count=el["count"], offset=pos).copy()
            out[el["name"]] = arr
        pos += dt.itemsize * el["count"]
    return out


def write_ply_any(path: Path, vertex: np.ndarray, faces: np.ndarray | None = None) -> None:
    """寫 binary_little_endian PLY。

    頂點欄位與型別照 vertex 的結構化 dtype；faces (F, 3) 寫成 list uchar int vertex_indices。
    """
    names = vertex.dtype.names
    if names is None:
        raise ValueError("write_ply_any：vertex 必須是結構化陣列（有欄位名稱）")
    v = np.empty(len(vertex), np.dtype([(n, "<" + vertex.dtype[n].str[1:]) for n in names]))   # '<f4'、'|u1' → 小端序
    for n in names:
        v[n] = vertex[n]
    lines = ["ply", "format binary_little_endian 1.0", f"element vertex {len(v)}"]
    lines += [f"property {_NP2PLY[v.dtype[n].str[1:]]} {n}" for n in names]
    if faces is not None:
        lines += [f"element face {len(faces)}", "property list uchar int vertex_indices"]
    lines.append("end_header")
    with open(path, "wb") as f:
        f.write(("\n".join(lines) + "\n").encode("ascii"))
        f.write(v.tobytes())
        if faces is not None:
            fa = np.empty(len(faces), np.dtype([("n", "u1"), ("v", "<i4", (3,))]))
            fa["n"] = 3
            fa["v"] = faces
            f.write(fa.tobytes())


# ---------------------------------------------------------------- 點雲 / 網格運算
def xyz(vertex: np.ndarray) -> np.ndarray:
    return np.stack([vertex["x"], vertex["y"], vertex["z"]], 1).astype(np.float64)


def colors01(vertex: np.ndarray) -> np.ndarray | None:
    """頂點顏色（0–1）；沒有顏色欄位時回傳 None。"""
    names = vertex.dtype.names
    if names is None or not all(c in names for c in ("red", "green", "blue")):
        return None
    c = np.stack([vertex["red"], vertex["green"], vertex["blue"]], 1).astype(np.float32)
    return c / 255.0 if vertex.dtype["red"].kind in "ui" else c


def in_box(p: np.ndarray, crop: Mapping[str, Any]) -> np.ndarray:
    lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
    return np.all((p >= lo) & (p <= hi), 1)


def crop_mesh(vertex: np.ndarray, faces: np.ndarray, keep_v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """只留三個頂點都在 keep_v 內的面，並刪掉沒有被用到的頂點（重新編號）。"""
    kf = faces[np.all(keep_v[faces], 1)]
    used = np.zeros(len(vertex), bool)
    used[kf.ravel()] = True
    new_id = np.cumsum(used) - 1
    return vertex[used], new_id[kf]


def face_normals(V: np.ndarray, F: np.ndarray) -> np.ndarray:
    """未正規化的面法向量（長度 = 2 × 面積）。"""
    return np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])


def sample_mesh(V: np.ndarray, F: np.ndarray, spacing: float, max_points: int = 8_000_000,
                seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """在三角形上均勻取樣，回傳（點, 單位面法向量）。給檢查圖用。

    約每 spacing² 一點；超過 max_points 時放大間距。
    """
    fn = face_normals(V, F)
    area = 0.5 * np.linalg.norm(fn, axis=1)
    total = float(area.sum())
    if total <= 0 or len(F) == 0:
        return np.zeros((0, 3)), np.zeros((0, 3))
    spacing = max(spacing, float(np.sqrt(total / max_points)))
    rng = np.random.default_rng(seed)
    expect = area / spacing ** 2
    cnt = np.floor(expect).astype(np.int64) + (rng.random(len(F)) < (expect - np.floor(expect)))
    fi = np.repeat(np.arange(len(F)), cnt)
    r1, r2 = rng.random(len(fi)), rng.random(len(fi))
    s = np.sqrt(r1)                                   # 三角形內均勻取樣的重心座標（1 − √r1, √r1(1 − r2), √r1·r2）
    a, b, c = V[F[fi, 0]], V[F[fi, 1]], V[F[fi, 2]]
    pts = (1 - s)[:, None] * a + (s * (1 - r2))[:, None] * b + (s * r2)[:, None] * c
    n = fn[fi] / (np.linalg.norm(fn[fi], axis=1, keepdims=True) + 1e-15)
    return pts, n


# ---------------------------------------------------------------- GPU 點投影
def render_points(pts: np.ndarray, colors: np.ndarray, K: np.ndarray, R: np.ndarray, t: np.ndarray,
                  W: int, H: int, radius_px: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """點投影到相機（z-buffer，每點畫成 (2r+1)² 的方塊）。回傳（RGB 0–1 的 (H, W, 3) 影像, 有點的像素遮罩）。"""
    import torch

    dev = "cuda"
    P = torch.from_numpy(np.ascontiguousarray(pts, np.float32)).to(dev)
    col = torch.from_numpy(np.ascontiguousarray(colors, np.float32)).to(dev)
    Rt = torch.from_numpy(np.asarray(R, np.float32)).to(dev)
    tt = torch.from_numpy(np.asarray(t, np.float32).reshape(3)).to(dev)
    X = P @ Rt.T + tt
    keep = X[:, 2] > 1e-4
    X, col = X[keep], col[keep]
    z = X[:, 2]
    u = torch.floor(float(K[0, 0]) * X[:, 0] / z + float(K[0, 2])).long()
    v = torch.floor(float(K[1, 1]) * X[:, 1] / z + float(K[1, 2])).long()
    idx_all: list[Any] = []
    z_all: list[Any] = []
    c_all: list[Any] = []
    for dy in range(-radius_px, radius_px + 1):
        for dx in range(-radius_px, radius_px + 1):
            uu, vv = u + dx, v + dy
            ok = (uu >= 0) & (uu < W) & (vv >= 0) & (vv < H)
            idx_all.append(vv[ok] * W + uu[ok])
            z_all.append(z[ok])
            c_all.append(torch.nonzero(ok).squeeze(1))
    idx, zz, ci = torch.cat(idx_all), torch.cat(z_all), torch.cat(c_all)
    zbuf = torch.full((H * W,), float("inf"), device=dev)
    # [引用] torch.Tensor.scatter_reduce_(reduce="amin")：每個像素取最近的深度
    zbuf.scatter_reduce_(0, idx, zz, reduce="amin", include_self=True)
    win = zz <= zbuf[idx]
    img = torch.zeros((H * W, 3), device=dev)
    img[idx[win]] = col[ci[win]]
    mask = torch.isfinite(zbuf)
    out = img.view(H, W, 3).cpu().numpy(), mask.view(H, W).cpu().numpy()
    del P, col, X, idx, zz, ci, zbuf, img
    torch.cuda.empty_cache()
    return out


def headlight_shade(pts: np.ndarray, normals: np.ndarray, R: np.ndarray, t: np.ndarray,
                    base: float = 0.85) -> np.ndarray:
    """以相機位置為光源的明暗（灰階 RGB 0–1），看網格形狀用。

    亮度 = base ×（0.25 + 0.75 × |法向量 · 視線方向|）。
    """
    C = -np.asarray(R, float).T @ np.asarray(t, float).reshape(3)
    d = C[None, :] - pts
    d /= np.linalg.norm(d, axis=1, keepdims=True) + 1e-15
    s = base * (0.25 + 0.75 * np.abs(np.sum(normals * d, 1)))
    return np.repeat(s[:, None], 3, 1).astype(np.float32)


# ---------------------------------------------------------------- 距離統計
def dist_summary(d: np.ndarray) -> dict[str, Any]:
    """距離（公尺）的摘要：{"n", "median_mm", "p90_mm", "mean_mm"}；忽略 NaN / Inf，沒有有效值時 {"n": 0}。"""
    d = d[np.isfinite(d)]
    if len(d) == 0:
        return {"n": 0}
    return {"n": len(d), "median_mm": float(np.median(d) * 1000), "p90_mm": float(np.percentile(d, 90) * 1000),
            "mean_mm": float(d.mean() * 1000)}


def fmt_dist(s: Mapping[str, Any]) -> str:
    """dist_summary 的一行文字（log / summary 用）。"""
    return "—" if not s.get("n") else f"中位數 {s['median_mm']:.2f} mm、90% {s['p90_mm']:.2f} mm（{s['n']:,} 點）"
