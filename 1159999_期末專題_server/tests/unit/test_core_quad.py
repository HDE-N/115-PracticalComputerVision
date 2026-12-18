"""core/quad.py（M9a）：B0397 的版面解析與檢查、縮圖轉正、切格量測、重新壓縮（4:4:4）與 PSNR。

合成的 4 合 1 影像 128×96（每格 64×48）；每格左上角有一塊白色標記，用來確認切格的位置與轉正的方向。

程式來源：
  ① pytest；OpenCV（cv2.imencode 產生合成 JPEG）；NumPy
  ③ 自行撰寫（2026-12-18，PLAN.md 第 5.23 節「M9a 細節」第 4 項）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from gs3d_pipeline.core.capture import measure_gray, measure_image
from gs3d_pipeline.core.quad import (
    CONTACT_BG,
    QuadLayout,
    encode_tile,
    format_rect,
    is_quad_session,
    layout_problems,
    measure_tiles,
    parse_layout,
    parse_rect,
    psnr_u8,
    split_tiles,
    tile_thumbs,
)

SIZE, TILE = (128, 96), (64, 48)
TILES = {0: (1, 1), 1: (0, 0), 2: (1, 0), 3: (0, 1)}           # 不是預設順序（RX0 在右下）
ROT = {0: 90, 1: 0, 2: 180, 3: 270}


def _rect(pos: tuple[int, int]) -> list[int]:
    r, c = pos
    return [c * TILE[0], r * TILE[1], TILE[0], TILE[1]]


def _session(**quad_extra: Any) -> dict[str, Any]:
    return {"format_version": 2, "camera": "B0397",
            "quad": {"size": list(SIZE), "tile": list(TILE),
                     "tiles": {str(k): list(v) for k, v in TILES.items()},
                     "display_rotation": {str(k): v for k, v in ROT.items()}, **quad_extra},
            "cameras": [{"id": k, "name": f"RX{k}", "tile": list(v), "rect": _rect(v)} for k, v in TILES.items()]}


def _marked_quad() -> np.ndarray:
    """黑底，每格左上角 4×4 白色標記。"""
    img = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    for pos in TILES.values():
        x, y, _w, _h = _rect(pos)
        img[y:y + 4, x:x + 4] = 255
    return img


def test_parse_layout_and_rect_text() -> None:
    lay = parse_layout(_session())
    assert is_quad_session(_session()) and not is_quad_session({"stream": {}})
    assert lay.size == SIZE and lay.tile == TILE and lay.cams == [0, 1, 2, 3]
    assert lay.rects[0] == (64, 48, 64, 48) and lay.rects[1] == (0, 0, 64, 48)
    assert lay.rotation == ROT and layout_problems(lay) == []
    assert format_rect(lay.rects[3]) == "64,0,64,48" and parse_rect("64,0,64,48") == (64, 0, 64, 48)


@pytest.mark.parametrize("drop", ["quad", "cameras", "rect"])
def test_parse_layout_missing_fields(drop: str) -> None:
    s = _session()
    if drop == "rect":
        del s["cameras"][2]["rect"]
    else:
        del s[drop]
    with pytest.raises(ValueError, match="quad / cameras"):
        parse_layout(s)


def test_layout_problems() -> None:
    lay = parse_layout(_session())
    rects = dict(lay.rects)
    rects[3] = (100, 0, 64, 48)                      # 超出畫面
    rects[2] = (0, 0, 64, 48)                        # 與 cam1 的位置相同
    rects[0] = (64, 48, 60, 48)                      # 大小 ≠ tile
    bad = QuadLayout(SIZE, (60, 48), rects, {}, (1,))
    text = "；".join(layout_problems(bad))
    for part in ("quad.tile [60, 48]", "id 重複：[1]", "cam3 的 rect [100, 0, 64, 48] 超出畫面 128x96",
                 "cam2 與 cam1 的位置相同", "cam1 的大小 64x48 ≠ quad.tile 60x48"):
        assert part in text
    assert layout_problems(QuadLayout(SIZE, TILE, {}, {})) == ["cameras 是空的"]


def test_tile_thumbs_rotate_clockwise_and_center() -> None:
    lay = parse_layout(_session())
    cells = tile_thumbs(_marked_quad(), lay, 64)
    assert sorted(cells) == [0, 1, 2, 3] and all(c.shape == (64, 64, 3) for c in cells.values())
    # 轉正後的格放在 64×64 中央：0 / 180 度是 64×48（上下各 8 px 底色），90 / 270 度是 48×64（左右各 8 px 底色）
    assert (cells[1][8:12, 0:4] == 255).all() and (cells[1][0:8] == CONTACT_BG).all()           # 0 度：左上
    assert (cells[0][0:4, 52:56] == 255).all() and (cells[0][:, 0:8] == CONTACT_BG).all()       # 順時針 90：右上
    assert (cells[2][52:56, 60:64] == 255).all()                                                 # 180：右下
    assert (cells[3][60:64, 8:12] == 255).all()                                                  # 270：左下
    assert int(cells[0][0:4, 8:12].max()) == 0                                                   # 其他地方是黑的

    small = tile_thumbs(_marked_quad(), lay, 32)     # 比格子大 → 等比縮小（64×48 → 32×24）
    assert all(c.shape == (32, 32, 3) for c in small.values())
    assert (small[1][0:4] == CONTACT_BG).all() and int(small[1][4:28].max()) > 0


def test_tile_thumbs_skips_rect_outside_thumbnail() -> None:
    lay = parse_layout(_session())
    out = tile_thumbs(_marked_quad(), QuadLayout(SIZE, TILE, {**lay.rects, 3: (200, 0, 64, 48)}, {}), 64)
    assert sorted(out) == [0, 1, 2]


def test_measure_gray_same_as_measure_image(tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (48, 64, 3), dtype=np.uint8)
    p = tmp_path / "a.jpg"
    p.write_bytes(cv2.imencode(".jpg", img)[1].tobytes())
    a = measure_image(p, 32)
    b = measure_gray(cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_GRAYSCALE), 32)
    assert {k: v for k, v in a.items() if k != "thumb"} == {k: v for k, v in b.items() if k != "thumb"}
    assert np.array_equal(a["thumb"], b["thumb"])


def test_measure_tiles(tmp_path: Path) -> None:
    lay = parse_layout(_session())
    img = np.zeros((SIZE[1], SIZE[0], 3), np.uint8)
    x, y, w, h = lay.rects[2]
    img[y:y + h, x:x + w] = 255                     # 只有 cam2 那一格是白的
    p = tmp_path / "quad.jpg"
    p.write_bytes(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes())
    m = measure_tiles(p, lay.rects, 64)
    assert m[2]["mean"] > 250 and m[2]["sat_ratio"] > 0.99
    assert all(m[c]["mean"] < 5 for c in (0, 1, 3)) and m[0]["thumb"].shape == (48, 64)
    (tmp_path / "bad.jpg").write_bytes(b"\xff\xd8 not a jpeg")
    assert measure_tiles(tmp_path / "bad.jpg", lay.rects, 64) == {c: {"error": "無法解碼"} for c in lay.rects}


def _sampling_factors(data: bytes) -> list[int]:
    """JPEG 的 SOF 中每個色彩分量的取樣係數（高 4 位元 = 水平、低 4 位元 = 垂直；0x11 = 不降取樣）。"""
    i = 2
    while i + 4 <= len(data):
        marker, length = data[i + 1], int.from_bytes(data[i + 2:i + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2):
            n = data[i + 9]
            return [data[i + 10 + 3 * k + 1] for k in range(n)]
        i += 2 + length
    raise AssertionError("找不到 SOF")


def test_encode_tile_is_444_and_split_tiles_psnr() -> None:
    rng = np.random.default_rng(1)
    img = rng.integers(0, 256, (SIZE[1], SIZE[0], 3), dtype=np.uint8)
    quad = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()       # 同 Pi：品質 90、4:2:0
    assert _sampling_factors(quad)[0] == 0x22                                            # 確認比對方法有效
    lay = parse_layout(_session())
    out = split_tiles(quad, lay.rects)
    assert out is not None and sorted(out) == [0, 1, 2, 3]
    ref = cv2.imdecode(np.frombuffer(quad, np.uint8), cv2.IMREAD_COLOR)
    for c, (data, p) in out.items():
        assert _sampling_factors(data) == [0x11, 0x11, 0x11]
        dec = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        x, y, w, h = lay.rects[c]
        assert dec.shape == (h, w, 3)
        assert p is not None and p >= 40.0 and p == pytest.approx(psnr_u8(ref[y:y + h, x:x + w], dec))
    assert split_tiles(b"\xff\xd8 not a jpeg", lay.rects) is None
    assert _sampling_factors(encode_tile(img[:48, :64])) == [0x11, 0x11, 0x11]


def test_psnr_u8() -> None:
    a = np.zeros((4, 4), np.uint8)
    b = a.copy()
    assert psnr_u8(a, b) is None
    b[0, 0] = 16                                      # mse = 256 / 16 = 16 → 10 log10(255² / 16)
    assert psnr_u8(a, b) == pytest.approx(10 * np.log10(255.0 ** 2 / 16))
