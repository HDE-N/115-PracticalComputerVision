"""stream.py：單一串流（新的接手、舊的結束、連線數）與預覽合成。

程式來源：① pytest、OpenCV ③ 自行撰寫
P5a（2026-12-18）：預覽改成 B0397 的 4 格（compose_quad：排列、旋轉、格的對應、沒有影格）。
"""

from __future__ import annotations

import cv2
import numpy as np

from pi_rig.stream import BOUNDARY, StreamHub, compose_quad, mjpeg_part


def _gen(hub: StreamHub, sid: int, stop: list[bool] | None = None):
    flag = stop if stop is not None else [False]
    return hub.frames(sid, lambda: b"JPEG", fps=1000.0, stopping=lambda: flag[0], sleep=lambda s: None)


def test_new_connection_takes_over() -> None:
    hub = StreamHub()
    s1 = hub.claim("tabA")
    g1 = _gen(hub, s1)
    assert next(g1).endswith(b"JPEG\r\n")
    assert hub.open_count == 1 and hub.tab == "tabA"

    s2 = hub.claim("tabB")                       # 重新整理 / 第二個分頁
    g2 = _gen(hub, s2)
    assert next(g2)
    assert hub.open_count == 2                   # 舊的還沒送下一張
    assert list(g1) == []                        # 舊的在下一個影格結束
    assert hub.open_count == 1 and hub.tab == "tabB"
    assert not hub.is_current(s1) and hub.is_current(s2)
    g2.close()                                   # 用戶端斷線：伺服器關閉產生器
    assert hub.open_count == 0


def test_stops_when_program_stops() -> None:
    hub = StreamHub()
    stop = [False]
    g = _gen(hub, hub.claim("t"), stop)
    next(g)
    stop[0] = True
    assert list(g) == []
    assert hub.open_count == 0


def test_render_none_sends_nothing_but_keeps_running() -> None:
    hub = StreamHub()
    sid = hub.claim("t")
    calls = []

    def render() -> bytes | None:
        calls.append(1)
        return None if len(calls) < 3 else b"X"

    g = hub.frames(sid, render, fps=1000.0, stopping=lambda: False, sleep=lambda s: None)
    assert next(g).endswith(b"X\r\n")
    assert len(calls) == 3
    g.close()


def test_fps_function_read_every_frame() -> None:
    """fps 是函式時每張重新讀取（錄影中降到 5 fps）：等待時間依當下的 fps。"""
    hub = StreamHub()
    sid = hub.claim("t")
    rate = [10.0]
    waits: list[float] = []
    g = hub.frames(sid, lambda: b"J", fps=lambda: rate[0], stopping=lambda: False, sleep=waits.append)
    next(g)                                      # 第 1 張（10 fps）
    next(g)                                      # 第 1 張之後的等待；第 2 張（10 fps）
    rate[0] = 5.0
    next(g)                                      # 第 2 張之後的等待；第 3 張（5 fps）
    next(g)                                      # 第 3 張之後的等待
    g.close()
    assert len(waits) == 3
    assert 0.09 < waits[0] <= 0.1 and 0.09 < waits[1] <= 0.1 and 0.19 < waits[2] <= 0.2


def test_mjpeg_part_format() -> None:
    part = mjpeg_part(b"abc")
    assert part == f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: 3\r\n\r\n".encode() + b"abc\r\n"


TILES = {0: [0, 0], 1: [0, 1], 2: [1, 0], 3: [1, 1]}


def _quad_image() -> np.ndarray:
    """4 合 1（每格 128×96）：每格亮度不同（RX0 40、RX1 90、RX2 140、RX3 190），RX1 的左上角有白塊（看旋轉）。"""
    img = np.zeros((192, 256, 3), np.uint8)
    for rx, (r, c) in TILES.items():
        img[r * 96:(r + 1) * 96, c * 128:(c + 1) * 128] = 40 + 50 * rx
    img[0:20, 128:148] = 255
    return img


def _decode(jpg: bytes | None) -> np.ndarray:
    assert jpg is not None
    return cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)


def test_compose_quad_layout_and_rotation() -> None:
    rot = {0: 0, 1: 90, 2: 180, 3: 270}
    labels = {0: "", 1: "", 2: "", 3: ""}
    out = _decode(compose_quad(_quad_image(), TILES, rot, labels, (128, 96), quality=95))
    side = 128                                                  # 正方形格子：邊長 = 每格的長邊
    assert out.shape == (2 * side + 4, 2 * side + 4, 3)
    cells = {0: (0, 0), 1: (0, side + 4), 2: (side + 4, 0), 3: (side + 4, side + 4)}   # RX0 RX1 / RX2 RX3
    for rx, (y, x) in cells.items():                            # 格子中央的亮度 = 該 RX 的亮度
        assert abs(int(out[y + side // 2, x + side // 2].mean()) - (40 + 50 * rx)) < 8, rx
    # RX1 順時針轉 90°：原本左上角的白塊到右上角；轉後是 96×128，左右各留 16 px 黑邊
    y, x = cells[1]
    assert out[y + 5, x + side - 16 - 5].mean() > 230 and out[y + 5, x + 16 + 5].mean() < 120
    assert out[y + side // 2, x + 5].mean() < 10                # 左邊的黑邊


def test_compose_quad_tiles_mapping_and_no_frame() -> None:
    swapped = {0: [1, 1], 1: [0, 1], 2: [1, 0], 3: [0, 0]}      # RX0 在右下、RX3 在左上
    out = _decode(compose_quad(_quad_image(), swapped, {i: 0 for i in range(4)}, {}, (128, 96), quality=95))
    assert abs(int(out[64, 64].mean()) - 190) < 8               # 左上的格子顯示 RX0 → 原圖右下（190）
    gray = _decode(compose_quad(None, TILES, {i: 0 for i in range(4)}, {}, (128, 96)))
    assert gray.shape == (260, 260, 3) and abs(int(gray[105, 60].mean()) - 64) < 8   # 灰底（避開文字與中央框）
