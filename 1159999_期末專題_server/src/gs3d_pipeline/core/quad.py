"""B0397 四鏡頭相機的 4 合 1 影像（M9a）：session.json 的版面、切格、縮圖轉正、重新壓縮與 PSNR。

- 版面（docs/data_contracts.md 第 22 節）：
  - `quad.size` = 4 合 1 畫面的 [寬, 高]；`quad.tile` = 每格的 [寬, 高]（= size 的一半）。
  - `cameras[{id, rect: [x, y, 寬, 高]}]`：cam<id> 在 quad.jpg 中的位置（x、y 是左上角）。
  - `quad.display_rotation{"<id>": 0 | 90 | 180 | 270}`：順時針角度，只給人看（縮圖總覽）；切出的格不轉正。
- 切出的格重新壓成 JPEG：品質 100、色彩不降取樣 4:4:4（PLAN.md 第 5.23 節決定 1）。
  不能無損裁切原 JPEG：寬 2028 不是 16 的倍數，右邊兩格的起點不在 JPEG 區塊邊界上。

程式來源：
  ① OpenCV（opencv-python 4.11）cv2.imdecode、cv2.imencode、cv2.rotate、cv2.resize（INTER_AREA）；
     JPEG 編碼參數 IMWRITE_JPEG_QUALITY、IMWRITE_JPEG_SAMPLING_FACTOR、IMWRITE_JPEG_SAMPLING_FACTOR_444
     （名稱依 gs3d 環境 cv2 的 __init__.pyi，與 OpenCV 文件的 ImwriteFlags、
     ImwriteJPEGSamplingFactorParams 相同）；NumPy
  ② core/capture.py（measure_gray：清晰度、亮度、過曝的算法同 USB）；
     格的位置與順時針旋轉的定義同 Pi 專案 pi_rig/quadcam.py 的 tile_rect、rotate（本檔另寫，不 import Pi 的程式）
  ③ 自行撰寫（M9a，2026-12-18）：版面解析與檢查、縮圖總覽的轉正排列、切格後重新壓縮與 PSNR；
     M9b（2026-12-18）：quad_tiles（4 格位置，標定比對用）
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.capture import measure_gray

QUAD_FORMAT = 2                     # session.json 的 format_version（沒有這個欄位 = USB 相機）
MODEL = "B0397"
QUAD_FILE = "quad.jpg"
TILE_JPEG_QUALITY = 100
TILE_JPEG_SAMPLING = "4:4:4"
CONTACT_BG = 40                     # 縮圖總覽格子的底色（同 core/plots.py 的總覽底色）

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class QuadLayout:
    """4 合 1 畫面的版面：size、tile 為 (寬, 高)；rects {相機: (x, y, 寬, 高)}；rotation {相機: 順時針角度}。"""

    size: tuple[int, int]
    tile: tuple[int, int]
    rects: dict[int, Rect]
    rotation: dict[int, int]
    duplicate_ids: tuple[int, ...] = ()

    @property
    def cams(self) -> list[int]:
        return sorted(self.rects)


def is_quad_session(session: Mapping[str, Any]) -> bool:
    return session.get("format_version") == QUAD_FORMAT


def _pair(v: Any) -> tuple[int, int]:
    a, b = (int(x) for x in v)
    return a, b


def parse_layout(session: Mapping[str, Any]) -> QuadLayout:
    """session.json → QuadLayout。欄位缺少或格式不對時 ValueError（訊息給使用者看）。

    位置是否合理另由 layout_problems 檢查。
    """
    try:
        q = session["quad"]
        size, tile = _pair(q["size"]), _pair(q["tile"])
        rects: dict[int, Rect] = {}
        dup: list[int] = []
        for c in session["cameras"]:
            cid = int(c["id"])
            x, y, w, h = (int(v) for v in c["rect"])
            if cid in rects:
                dup.append(cid)
            rects[cid] = (x, y, w, h)
        rot = {int(k): int(v) for k, v in (q.get("display_rotation") or {}).items()}
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"session.json 的 quad / cameras 欄位不完整或格式不對（{type(e).__name__}: {e}）") from e
    return QuadLayout(size, tile, rects, rot, tuple(dup))


def quad_tiles(session: Mapping[str, Any]) -> dict[str, list[int]] | None:
    """session.json 的 quad.tiles（{"<id>": [列, 行]}；M9b：和 rig.yaml 標定時的 tiles 比對）。

    沒有或格式不對時 None。
    """
    t = (session.get("quad") or {}).get("tiles")
    if not isinstance(t, Mapping):
        return None
    try:
        return {str(int(k)): [int(x) for x in v] for k, v in t.items()}
    except (TypeError, ValueError):
        return None


def layout_problems(layout: QuadLayout) -> list[str]:
    """版面的問題（空串列 = 正常）：每格在畫面內、大小 = tile、相機編號與位置不重複、tile = size 的一半。"""
    W, H = layout.size
    out: list[str] = []
    if layout.tile != (W // 2, H // 2):
        out.append(f"quad.tile {list(layout.tile)} ≠ quad.size 的一半 {[W // 2, H // 2]}")
    if not layout.rects:
        out.append("cameras 是空的")
    if layout.duplicate_ids:
        out.append(f"cameras 的 id 重複：{list(layout.duplicate_ids)}")
    seen: dict[tuple[int, int], int] = {}
    for c, (x, y, w, h) in sorted(layout.rects.items()):
        if (w, h) != layout.tile:
            out.append(f"cam{c} 的大小 {w}x{h} ≠ quad.tile {layout.tile[0]}x{layout.tile[1]}")
        if x < 0 or y < 0 or x + w > W or y + h > H:
            out.append(f"cam{c} 的 rect {[x, y, w, h]} 超出畫面 {W}x{H}")
        if (x, y) in seen:
            out.append(f"cam{c} 與 cam{seen[(x, y)]} 的位置相同")
        seen.setdefault((x, y), c)
    return out


def format_rect(r: Rect) -> str:
    """manifest.csv 的 crop 欄：`x,y,寬,高`。"""
    return ",".join(str(int(v)) for v in r)


def parse_rect(text: str) -> Rect:
    x, y, w, h = (int(v) for v in str(text).split(","))
    return x, y, w, h


def crop(img: np.ndarray, r: Rect) -> np.ndarray:
    x, y, w, h = r
    return img[y:y + h, x:x + w]


def rotate_cw(img: np.ndarray, deg: int) -> np.ndarray:
    """順時針旋轉 90 / 180 / 270 度；其他角度不轉（同 Pi 的 rotate）。"""
    import cv2

    codes = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}
    d = int(deg) % 360
    return cv2.rotate(img, codes[d]) if d in codes else img  # [引用] OpenCV cv2.rotate


def tile_thumbs(thumb: np.ndarray, layout: QuadLayout, box: int) -> dict[int, np.ndarray]:
    """4 合 1 的縮圖 → {相機: 依 display_rotation 轉正、放在 box × box 格子中央的縮圖}（縮圖總覽用，只給人看）。

    格依縮圖與原畫面的寬度比例切出；轉正後比格子大時等比縮小。切出來是空的格（rect 超出畫面）略過。
    """
    import cv2

    s = thumb.shape[1] / layout.size[0]
    th_h, th_w = thumb.shape[:2]
    out: dict[int, np.ndarray] = {}
    for c, (x, y, w, h) in layout.rects.items():
        x0, y0 = max(0, round(x * s)), max(0, round(y * s))
        x1, y1 = min(th_w, round((x + w) * s)), min(th_h, round((y + h) * s))
        if x1 <= x0 or y1 <= y0:
            continue
        t = rotate_cw(thumb[y0:y1, x0:x1], layout.rotation.get(c, 0))
        hh, ww = t.shape[:2]
        k = min(1.0, box / ww, box / hh)
        if k < 1.0:
            t = cv2.resize(t, (max(1, int(ww * k)), max(1, int(hh * k))),
                           interpolation=cv2.INTER_AREA)  # [引用] OpenCV：面積平均縮圖
            hh, ww = t.shape[:2]
        cell = np.full((box, box, *t.shape[2:]), CONTACT_BG, np.uint8)
        cy, cx = (box - hh) // 2, (box - ww) // 2
        cell[cy:cy + hh, cx:cx + ww] = t
        out[c] = cell
    return out


def measure_tiles(path: Path, rects: Mapping[int, Rect], thumb_w: int) -> dict[int, dict[str, Any]]:
    """quad.jpg 灰階解碼一次，各格的清晰度、亮度、過曝（同 USB 的 measure_image）。無法解碼時每格 {"error": …}。"""
    import cv2

    data = np.fromfile(str(path), dtype=np.uint8)
    gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)  # [引用] OpenCV：JPEG 解碼為灰階
    if gray is None:
        return {c: {"error": "無法解碼"} for c in rects}
    return {c: measure_gray(np.ascontiguousarray(crop(gray, r)), thumb_w) for c, r in rects.items()}


def encode_tile(tile: np.ndarray, quality: int = TILE_JPEG_QUALITY) -> bytes:
    """切出的格 → JPEG（品質 quality、4:4:4）。"""
    import cv2

    params = [cv2.IMWRITE_JPEG_QUALITY, int(quality),
              cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444]
    ok, buf = cv2.imencode(".jpg", np.ascontiguousarray(tile), params)  # [引用] OpenCV：JPEG 編碼參數
    if not ok:
        raise OSError("切格的 JPEG 編碼失敗")
    return bytes(buf.tobytes())


def psnr_u8(a: np.ndarray, b: np.ndarray) -> float | None:
    """兩張 uint8 影像的 PSNR（dB，峰值 255）；完全相同時 None。"""
    d = a.astype(np.float64) - b.astype(np.float64)
    mse = float(np.mean(d * d))
    return None if mse == 0 else 10.0 * math.log10(255.0 ** 2 / mse)


def split_tiles(data: bytes, rects: Mapping[int, Rect],
                quality: int = TILE_JPEG_QUALITY) -> dict[int, tuple[bytes, float | None]] | None:
    """quad.jpg 的位元組 → {相機: (重新壓縮的 JPEG, 與原圖切格的 PSNR)}；無法解碼時 None。"""
    import cv2

    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)  # [引用] OpenCV：JPEG 解碼
    if img is None:
        return None
    out: dict[int, tuple[bytes, float | None]] = {}
    for c, r in rects.items():
        t = crop(img, r)
        enc = encode_tile(t, quality)
        dec = cv2.imdecode(np.frombuffer(enc, np.uint8), cv2.IMREAD_COLOR)  # [引用] OpenCV：寫出的格再解碼比對
        if dec is None or dec.shape != t.shape:
            raise OSError(f"cam{c} 重新壓縮的 JPEG 無法解碼或尺寸不同")
        out[c] = (enc, psnr_u8(t, dec))
    return out
