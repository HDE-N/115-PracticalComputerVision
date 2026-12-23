"""COLMAP 模型的讀寫：文字格式（cameras.txt / images.txt / points3D.txt）與二進位格式（*.bin）。

只處理這三個檔案（3DGS 訓練只需要它們）；COLMAP 3.12 以後的 rigs / frames 不讀取。
gsplat 依賴的 pycolmap（SceneManager）讀 TXT 的程式在 Python 3 下無法使用，因此給 gsplat 的模型一律寫二進位。

程式來源：
  ① NumPy；Python 標準函式庫 struct
     - [引用] 二進位格式依 COLMAP 文件「Output Format / Binary File Format」與 COLMAP scripts/python/read_write_model.py
       （github.com/colmap/colmap，BSD）的欄位順序；相機模型編號與參數個數依 src/colmap/sensor/models.h
  ② 移植自原資料夾 common/core/colmap_txt.py（2026-12-12）：Camera / Image / Point3D / Model、read_model、write_model、
     write_model_bin、model_stats，數值格式不變
     num_registered_images（M2）移植自原資料夾 S8/sfm.py 的 num_registered
  ③ 自行撰寫：read_model_bin（本專案新增，TXT ↔ BIN 往返測試與讀 COLMAP 原始輸出用）；
     iter_images_bin、read_cameras_bin、read_points_xyz_bin（M11c，2026-12-23：images.bin 可達數百 MB，逐張讀）
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.geometry import qvec_to_R


@dataclass
class Camera:
    id: int
    model: str
    width: int
    height: int
    params: np.ndarray

    def K(self) -> np.ndarray:
        p = self.params
        if self.model in ("SIMPLE_PINHOLE", "SIMPLE_RADIAL", "RADIAL", "SIMPLE_RADIAL_FISHEYE", "RADIAL_FISHEYE"):
            f, cx, cy = p[0], p[1], p[2]
            return np.array([[f, 0, cx], [0, f, cy], [0, 0, 1.0]])
        return np.array([[p[0], 0, p[2]], [0, p[1], p[3]], [0, 0, 1.0]])


@dataclass
class Image:
    id: int
    qvec: np.ndarray        # cam_from_world (w, x, y, z)
    tvec: np.ndarray
    camera_id: int
    name: str
    xys: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))
    point3D_ids: np.ndarray = field(default_factory=lambda: np.zeros((0,), np.int64))

    def R(self) -> np.ndarray:
        return qvec_to_R(self.qvec)

    def center(self) -> np.ndarray:
        return -self.R().T @ self.tvec

    def P(self, K: np.ndarray) -> np.ndarray:
        return K @ np.hstack([self.R(), self.tvec.reshape(3, 1)])


@dataclass
class Point3D:
    id: int
    xyz: np.ndarray
    rgb: np.ndarray
    error: float
    track: list[tuple[int, ...]]     # [(image_id, point2D_idx), ...]


@dataclass
class Model:
    cameras: dict[int, Camera]
    images: dict[int, Image]
    points: dict[int, Point3D]


# ---------------------------------------------------------------- 文字格式
def _lines(path: Path) -> Iterator[str]:
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            yield line


def _lines_keep_empty(path: Path) -> Iterator[str]:
    """images.txt 每張影像佔兩行，第二行（2D 點）可能是空行，因此不能跳過空行。"""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        yield line.rstrip("\n")


def read_model(folder: Path) -> Model:
    folder = Path(folder)
    cameras: dict[int, Camera] = {}
    for line in _lines(folder / "cameras.txt"):
        e = line.split()
        cameras[int(e[0])] = Camera(int(e[0]), e[1], int(e[2]), int(e[3]), np.array(e[4:], np.float64))
    images: dict[int, Image] = {}
    lines = list(_lines_keep_empty(folder / "images.txt"))
    for i in range(0, len(lines) - 1, 2):
        e = lines[i].split()
        if not e:
            continue
        pts = lines[i + 1].split()
        arr = np.array(pts, np.float64).reshape(-1, 3) if pts else np.zeros((0, 3))
        images[int(e[0])] = Image(int(e[0]), np.array(e[1:5], np.float64), np.array(e[5:8], np.float64),
                                  int(e[8]), " ".join(e[9:]), arr[:, :2], arr[:, 2].astype(np.int64))
    points: dict[int, Point3D] = {}
    if (folder / "points3D.txt").exists():
        for line in _lines(folder / "points3D.txt"):
            e = line.split()
            track = np.array(e[8:], np.int64).reshape(-1, 2)
            points[int(e[0])] = Point3D(int(e[0]), np.array(e[1:4], np.float64), np.array(e[4:7], np.int64),
                                        float(e[7]), [tuple(t) for t in track])
    return Model(cameras, images, points)


def write_model(model: Model, folder: Path) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "cameras.txt", "w", encoding="utf-8") as f:
        f.write("# CAMERA_ID, MODEL, WIDTH, HEIGHT, PARAMS[]\n")
        for c in model.cameras.values():
            f.write(f"{c.id} {c.model} {c.width} {c.height} " + " ".join(f"{v:.10g}" for v in c.params) + "\n")
    with open(folder / "images.txt", "w", encoding="utf-8") as f:
        f.write("# IMAGE_ID, QW, QX, QY, QZ, TX, TY, TZ, CAMERA_ID, NAME\n# POINTS2D[] as (X, Y, POINT3D_ID)\n")
        for im in model.images.values():
            f.write(f"{im.id} " + " ".join(f"{v:.12g}" for v in im.qvec) + " "
                    + " ".join(f"{v:.12g}" for v in im.tvec) + f" {im.camera_id} {im.name}\n")
            f.write(" ".join(f"{x:.4f} {y:.4f} {int(p)}"
                             for (x, y), p in zip(im.xys, im.point3D_ids, strict=True)) + "\n")
    with open(folder / "points3D.txt", "w", encoding="utf-8") as f:
        f.write("# POINT3D_ID, X, Y, Z, R, G, B, ERROR, TRACK[] as (IMAGE_ID, POINT2D_IDX)\n")
        for p in model.points.values():
            f.write(f"{p.id} " + " ".join(f"{v:.10g}" for v in p.xyz) + " "
                    + " ".join(str(int(v)) for v in p.rgb) + f" {p.error:.6g} "
                    + " ".join(f"{a} {b}" for a, b in p.track) + "\n")


# ---------------------------------------------------------------- 二進位格式
CAMERA_MODEL_IDS: dict[str, int] = {   # [引用] COLMAP src/colmap/sensor/models.h 的相機模型編號
    "SIMPLE_PINHOLE": 0, "PINHOLE": 1, "SIMPLE_RADIAL": 2, "RADIAL": 3, "OPENCV": 4,
    "OPENCV_FISHEYE": 5, "FULL_OPENCV": 6, "FOV": 7, "SIMPLE_RADIAL_FISHEYE": 8, "RADIAL_FISHEYE": 9,
    "THIN_PRISM_FISHEYE": 10,
}
CAMERA_MODEL_NAMES: dict[int, str] = {v: k for k, v in CAMERA_MODEL_IDS.items()}
CAMERA_MODEL_NUM_PARAMS: dict[str, int] = {   # [引用] COLMAP models.h 各模型的參數個數
    "SIMPLE_PINHOLE": 3, "PINHOLE": 4, "SIMPLE_RADIAL": 4, "RADIAL": 5, "OPENCV": 8,
    "OPENCV_FISHEYE": 8, "FULL_OPENCV": 12, "FOV": 5, "SIMPLE_RADIAL_FISHEYE": 4, "RADIAL_FISHEYE": 5,
    "THIN_PRISM_FISHEYE": 12,
}
_POINT2D_DTYPE = np.dtype([("x", "<f8"), ("y", "<f8"), ("id", "<i8")])


def write_model_bin(model: Model, folder: Path) -> None:
    """寫 COLMAP 二進位模型（cameras.bin / images.bin / points3D.bin）。

    # [引用] 格式依 COLMAP 文件「Output Format / Binary File Format」與 pycolmap SceneManager._load_*_bin 的讀法：
    #   cameras.bin ：uint64 數量；每台 int32 camera_id、int32 model_id、uint64 width、uint64 height、double params[]
    #   images.bin  ：uint64 數量；每張 uint32 image_id、double qvec[4]、double tvec[3]、uint32 camera_id、
    #                 名稱 + '\\0'、uint64 2D 點數、每點 double x、double y、int64 point3D_id（-1 = 無）
    #   points3D.bin：uint64 數量；每點 uint64 id、double xyz[3]、uint8 rgb[3]、double error、uint64 軌跡長度、
    #                 每個觀測 uint32 image_id、uint32 point2D_idx
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "cameras.bin", "wb") as f:
        f.write(struct.pack("<Q", len(model.cameras)))
        for c in model.cameras.values():
            f.write(struct.pack("<iiQQ", c.id, CAMERA_MODEL_IDS[c.model], c.width, c.height))
            f.write(struct.pack(f"<{len(c.params)}d", *[float(v) for v in c.params]))
    with open(folder / "images.bin", "wb") as f:
        f.write(struct.pack("<Q", len(model.images)))
        for im in model.images.values():
            f.write(struct.pack("<I4d3dI", im.id, *[float(v) for v in im.qvec], *[float(v) for v in im.tvec],
                                im.camera_id))
            f.write(im.name.encode("utf-8") + b"\x00")
            n = len(im.point3D_ids)
            f.write(struct.pack("<Q", n))
            if n:
                rec = np.zeros(n, dtype=_POINT2D_DTYPE)
                rec["x"], rec["y"], rec["id"] = im.xys[:, 0], im.xys[:, 1], im.point3D_ids
                f.write(rec.tobytes())
    with open(folder / "points3D.bin", "wb") as f:
        f.write(struct.pack("<Q", len(model.points)))
        for p in model.points.values():
            f.write(struct.pack("<Q3d3Bd", p.id, *[float(v) for v in p.xyz], *[int(v) for v in p.rgb], float(p.error)))
            f.write(struct.pack("<Q", len(p.track)))
            if p.track:
                f.write(np.asarray(p.track, dtype="<u4").reshape(-1, 2).tobytes())


def num_registered_images(folder: Path) -> int:
    """二進位模型的影像數（images.bin 開頭的 uint64；COLMAP 只寫入已註冊的影像）。"""
    # [引用] COLMAP images.bin 格式：開頭 uint64 = 影像數
    with open(Path(folder) / "images.bin", "rb") as f:
        n: int = struct.unpack("<Q", f.read(8))[0]
    return n


class _Reader:
    """依序讀取 bytes 的小工具。"""

    def __init__(self, data: bytes) -> None:
        self.data, self.pos = data, 0

    def unpack(self, fmt: str) -> tuple[Any, ...]:
        out = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += struct.calcsize(fmt)
        return out

    def array(self, dtype: Any, count: int) -> np.ndarray:
        dt = np.dtype(dtype)
        out = np.frombuffer(self.data, dt, count=count, offset=self.pos).copy()
        self.pos += dt.itemsize * count
        return out

    def cstring(self) -> str:
        end = self.data.index(b"\x00", self.pos)
        s = self.data[self.pos:end].decode("utf-8")
        self.pos = end + 1
        return s

    def done(self) -> bool:
        return self.pos == len(self.data)


def read_cameras_bin(path: Path) -> dict[int, Camera]:
    """只讀 cameras.bin。"""
    r = _Reader(Path(path).read_bytes())
    cameras: dict[int, Camera] = {}
    for _ in range(r.unpack("<Q")[0]):
        cid, mid, w, h = r.unpack("<iiQQ")
        if mid not in CAMERA_MODEL_NAMES:
            raise ValueError(f"{path}：不支援的相機模型編號 {mid}")
        name = CAMERA_MODEL_NAMES[mid]
        cameras[cid] = Camera(cid, name, int(w), int(h), r.array("<f8", CAMERA_MODEL_NUM_PARAMS[name]))
    if not r.done():
        raise ValueError(f"{path}：檔案長度與內容不符")
    return cameras


def iter_images_bin(path: Path) -> Iterator[Image]:
    """逐張讀 images.bin，不把整個檔案放進記憶體；只留下有對應三維點的二維點。"""
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        for _ in range(n):
            iid, *pose, cam = struct.unpack("<I7dI", f.read(64))
            name = bytearray()
            while (c := f.read(1)) not in (b"\x00", b""):
                name += c
            (n2,) = struct.unpack("<Q", f.read(8))
            rec = np.frombuffer(f.read(_POINT2D_DTYPE.itemsize * n2), _POINT2D_DTYPE)
            rec = rec[rec["id"] >= 0]
            yield Image(iid, np.array(pose[:4]), np.array(pose[4:]), cam, name.decode("utf-8"),
                        np.stack([rec["x"], rec["y"]], 1), rec["id"].astype(np.int64))


def read_points_xyz_bin(path: Path) -> tuple[np.ndarray, np.ndarray]:
    """只讀 points3D.bin 的（編號 (N,), 座標 (N, 3)），略過顏色、誤差與軌跡。"""
    data = Path(path).read_bytes()
    (n,) = struct.unpack_from("<Q", data, 0)
    ids, xyz = np.zeros(n, np.int64), np.zeros((n, 3))
    pos = 8
    for i in range(n):
        ids[i], *xyz[i], n_track = struct.unpack_from("<Q3d11xQ", data, pos)     # 11x：rgb 3 bytes、誤差 8 bytes
        pos += 51 + 8 * n_track
    if pos != len(data):
        raise ValueError(f"{path}：檔案長度與內容不符")
    return ids, xyz


def read_model_bin(folder: Path) -> Model:
    """讀 COLMAP 二進位模型（格式同 write_model_bin；COLMAP 3.x / 4.x 的 mapper、image_undistorter 輸出也可讀）。"""
    folder = Path(folder)
    cameras = read_cameras_bin(folder / "cameras.bin")

    r = _Reader((folder / "images.bin").read_bytes())
    images: dict[int, Image] = {}
    for _ in range(r.unpack("<Q")[0]):
        vals = r.unpack("<I4d3dI")
        iid, q, t, cam = vals[0], np.array(vals[1:5], np.float64), np.array(vals[5:8], np.float64), vals[8]
        name = r.cstring()
        n2 = r.unpack("<Q")[0]
        rec = r.array(_POINT2D_DTYPE, n2)
        xys = np.stack([rec["x"], rec["y"]], 1) if n2 else np.zeros((0, 2))
        images[iid] = Image(iid, q, t, cam, name, xys, rec["id"].astype(np.int64))
    if not r.done():
        raise ValueError(f"{folder / 'images.bin'}：檔案長度與內容不符")

    points: dict[int, Point3D] = {}
    p3 = folder / "points3D.bin"
    if p3.exists():
        r = _Reader(p3.read_bytes())
        for _ in range(r.unpack("<Q")[0]):
            vals = r.unpack("<Q3d3Bd")
            n_track = r.unpack("<Q")[0]
            track = r.array("<u4", 2 * n_track).reshape(-1, 2).astype(np.int64)
            points[vals[0]] = Point3D(vals[0], np.array(vals[1:4], np.float64), np.array(vals[4:7], np.int64),
                                      float(vals[7]), [tuple(x) for x in track])
        if not r.done():
            raise ValueError(f"{p3}：檔案長度與內容不符")
    return Model(cameras, images, points)


# ---------------------------------------------------------------- 統計
def model_stats(model: Model) -> dict[str, Any]:
    errs = np.array([p.error for p in model.points.values()]) if model.points else np.zeros(0)
    tracks = np.array([len(p.track) for p in model.points.values()]) if model.points else np.zeros(0)
    return {
        "n_cameras": len(model.cameras), "n_images": len(model.images), "n_points": len(model.points),
        "mean_reproj_px": float(errs.mean()) if errs.size else None,
        "mean_track_length": float(tracks.mean()) if tracks.size else None,
    }
