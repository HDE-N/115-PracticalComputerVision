"""3D Gaussian Splatting 的 PLY 讀寫（train、cleanup、export 共用）。

格式（binary_little_endian，全部 float32，每顆高斯一筆）：
  - x y z
  - f_dc_0..2：SH 0 階
  - f_rest_0..(3K-1)：高階 SH，依通道排列（先 R 的 K 個、再 G、再 B）
  - opacity：logit，sigmoid 後才是不透明度
  - scale_0..2：log，exp 後才是軸長（單位同座標）
  - rot_0..3：四元數 w x y z，未必正規化
與 Inria 原始 3DGS 及 gsplat `export_splats(format="ply")` 相同。

程式來源：
  ① NumPy；格式依 gsplat v1.5.3 `gsplat/exporter.py` 的 `splat2ply_bytes`
     （github.com/nerfstudio-project/gsplat，Apache-2.0）；
     checkpoint 結構依 `examples/simple_trainer.py`（`{"step", "splats"}`）
  ② 移植自原資料夾 common/core/gs_ply.py（2026-12-12，讀寫與換算不變，只補型別、lambda 改成內部函式）
  ③ 自行撰寫（原資料夾撰寫）：標頭解析、讀寫、checkpoint 轉換、數值換算
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

SH_C0 = 0.28209479177387814      # [引用] 0 階球諧函數常數（同 gsplat exporter.sh2rgb）


@dataclass
class Gaussians:
    means: np.ndarray        # (N, 3)
    sh0: np.ndarray          # (N, 3)
    shN: np.ndarray          # (N, 3K)，依通道排列（同 PLY 的 f_rest）
    opacities: np.ndarray    # (N,) logit
    scales: np.ndarray       # (N, 3) log
    quats: np.ndarray        # (N, 4) w x y z

    def __len__(self) -> int:
        return len(self.means)

    # ---------------------------------------------------------------- 換算
    def alpha(self) -> np.ndarray:
        """不透明度（sigmoid）。"""
        return 1.0 / (1.0 + np.exp(-self.opacities))

    def axis_lengths(self) -> np.ndarray:
        """各軸長度（exp(scale)，單位同座標）。"""
        return np.exp(self.scales)

    def rgb(self) -> np.ndarray:
        """0 階 SH 換成 RGB（0–1，未裁切）。"""
        return self.sh0 * SH_C0 + 0.5

    def subset(self, mask: np.ndarray) -> Gaussians:
        return Gaussians(self.means[mask], self.sh0[mask], self.shN[mask], self.opacities[mask],
                         self.scales[mask], self.quats[mask])


def _fields(n_rest: int) -> list[str]:
    return ["x", "y", "z", "f_dc_0", "f_dc_1", "f_dc_2", *(f"f_rest_{i}" for i in range(n_rest)),
            "opacity", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3"]


_PLY_TYPES = {"float": "<f4", "float32": "<f4", "double": "<f8", "float64": "<f8", "uchar": "u1", "uint8": "u1",
              "int": "<i4", "int32": "<i4", "uint": "<u4", "uint32": "<u4", "short": "<i2", "ushort": "<u2"}


def read_ply(path: Path) -> Gaussians:
    """讀 3DGS PLY（只支援 binary_little_endian、單一 vertex element）。"""
    path = Path(path)
    with open(path, "rb") as f:
        header: list[str] = []
        while True:
            raw = f.readline()
            if not raw:
                raise ValueError(f"{path}：PLY 標頭不完整")
            line = raw.decode("ascii", "replace").strip()
            header.append(line)
            if line == "end_header":
                break
        offset = f.tell()
    if header[0] != "ply" or "format binary_little_endian 1.0" not in header:
        raise ValueError(f"{path}：只支援 binary_little_endian 的 PLY")
    n = 0
    props: list[tuple[str, str]] = []
    elem: str | None = None
    for line in header:
        e = line.split()
        if e[0] == "element":
            elem = e[1]
            if elem == "vertex":
                n = int(e[2])
            elif int(e[2]) > 0:
                raise ValueError(f"{path}：不支援 vertex 以外的 element（{elem}），可能是壓縮版 PLY")
        elif e[0] == "property" and elem == "vertex":
            if e[1] == "list":
                raise ValueError(f"{path}：不支援 list 屬性")
            props.append((e[2], _PLY_TYPES[e[1]]))
    data = np.fromfile(path, dtype=np.dtype(props), count=n, offset=offset)
    names = [p for p, _ in props]
    for need in ("x", "y", "z", "f_dc_0", "opacity", "scale_0", "rot_0"):
        if need not in names:
            raise ValueError(f"{path}：缺少欄位 {need}（不是 3DGS PLY？）")

    def col(*ks: str) -> np.ndarray:
        return np.stack([data[k].astype(np.float32) for k in ks], 1)

    rest = sorted((k for k in names if k.startswith("f_rest_")), key=lambda k: int(k.split("_")[-1]))
    return Gaussians(col("x", "y", "z"), col("f_dc_0", "f_dc_1", "f_dc_2"),
                     col(*rest) if rest else np.zeros((n, 0), np.float32), data["opacity"].astype(np.float32),
                     col("scale_0", "scale_1", "scale_2"), col("rot_0", "rot_1", "rot_2", "rot_3"))


def write_ply(path: Path, g: Gaussians) -> None:
    """寫 3DGS PLY（欄位順序同 gsplat / Inria）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = _fields(g.shN.shape[1])
    arr = np.concatenate([g.means, g.sh0, g.shN, g.opacities.reshape(-1, 1), g.scales, g.quats], 1).astype("<f4")
    with open(path, "wb") as f:
        f.write(b"ply\nformat binary_little_endian 1.0\n")
        f.write(f"element vertex {len(arr)}\n".encode())
        for k in fields:
            f.write(f"property float {k}\n".encode())
        f.write(b"end_header\n")
        f.write(np.ascontiguousarray(arr).tobytes())


def from_splats(splats: Mapping[str, Any]) -> Gaussians:
    """gsplat checkpoint 的 `splats`（torch 張量或 numpy）轉成 Gaussians。

    sh0 (N, 1, 3)、shN (N, K, 3) → 依通道排列 (N, 3K)，同 gsplat exporter 的 `shN.permute(0, 2, 1).reshape(N, -1)`。
    """
    def np_(k: str) -> np.ndarray:
        v = splats[k]
        return (v.detach().cpu().numpy() if hasattr(v, "detach") else np.asarray(v)).astype(np.float32)

    means, sh0, shN = np_("means"), np_("sh0"), np_("shN")
    n = len(means)
    g = Gaussians(means, sh0.reshape(n, 3), shN.transpose(0, 2, 1).reshape(n, -1),
                  np_("opacities").reshape(n), np_("scales"), np_("quats"))
    ok = np.all(np.isfinite(np.concatenate([g.means, g.sh0, g.shN, g.opacities[:, None], g.scales, g.quats], 1)), 1)
    return g.subset(ok)                # 同 gsplat exporter：去掉 NaN / Inf
