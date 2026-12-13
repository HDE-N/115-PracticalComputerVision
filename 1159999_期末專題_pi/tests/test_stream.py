"""stream.py：單一串流（新的接手、舊的結束、連線數）與預覽合成。

程式來源：① pytest、OpenCV ③ 自行撰寫
"""

from __future__ import annotations

import cv2
import numpy as np

from pi_rig.stream import BOUNDARY, StreamHub, compose_preview, mjpeg_part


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


def test_compose_preview() -> None:
    img = np.full((96, 128, 3), 100, np.uint8)
    big = np.full((192, 256, 3), 50, np.uint8)
    jpg = compose_preview([img, None, big], ["cam0", "cam1", "cam2"], (128, 96))
    assert jpg is not None
    out = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    assert out.shape == (96, 3 * 128 + 2 * 4, 3)
    assert compose_preview([], [], (128, 96)) is None
