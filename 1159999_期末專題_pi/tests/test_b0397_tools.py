"""B0397 評估工具（tools/）的單元測試：只測不需要相機的計算；預覽與 bench 只測能匯入、參數預設值。

程式來源：
  ① pytest、numpy、OpenCV（Laplacian：對照清晰度的算法）
  ③ 自行撰寫
"""

from __future__ import annotations

import threading

import cv2
import numpy as np
import pytest

from tools import b0397_bench, b0397_preview
from tools import b0397_lib as lib


def test_hat_modes_and_i2cset() -> None:
    assert lib.hat_mode_value("all") == 0x00
    assert [lib.hat_mode_value(i) for i in range(4)] == [0x02, 0x12, 0x22, 0x32]
    assert lib.i2cset_args(0x12) == ["i2cset", "-y", "10", "0x24", "0x24", "0x12"]
    with pytest.raises(ValueError):
        lib.hat_mode_value(4)


def test_parse_size() -> None:
    assert lib.parse_size("4056x3040") == (4056, 3040)
    for bad in ("4056", "0x10", "ax3"):
        with pytest.raises(ValueError):
            lib.parse_size(bad)


def test_tile_rects() -> None:
    assert lib.tile_rects(4056, 3040, "quad") == [(0, 0, 2028, 1520), (2028, 0, 2028, 1520),
                                                    (0, 1520, 2028, 1520), (2028, 1520, 2028, 1520)]
    assert lib.tile_rects(1440, 1080, "single") == [(0, 0, 1440, 1080)]
    # 奇數尺寸：4 格涵蓋整張、不重疊
    rects = lib.tile_rects(101, 51, "quad")
    assert sum(w * h for _, _, w, h in rects) == 101 * 51


def test_y_plane_from_yuv420() -> None:
    w, h, stride = 6, 4, 8
    arr = np.arange(h * 3 // 2 * stride, dtype=np.uint8).reshape(h * 3 // 2, stride)
    y = lib.y_plane(arr, w, h)
    assert y.shape == (h, w) and y[0, 0] == arr[0, 0] and y[-1, -1] == arr[h - 1, w - 1]


def test_laplacian_matches_opencv_interior() -> None:
    rng = np.random.default_rng(0)
    img = rng.integers(0, 256, (40, 50), dtype=np.uint8)
    ref = cv2.Laplacian(img, cv2.CV_64F)[1:-1, 1:-1].var()       # ksize=1 的核心，只比內部像素
    assert lib.laplacian_var(img) == pytest.approx(ref, rel=1e-5)
    assert lib.laplacian_var(np.full((10, 10), 128, np.uint8)) == 0.0
    assert lib.laplacian_var(np.zeros((2, 5), np.uint8)) == 0.0


def test_tile_stats_brightness_saturation_sharpness() -> None:
    h, w = 40, 60
    img = np.zeros((h, w), np.uint8)
    img[:20, :30] = 50                                   # 0：暗、平
    img[:20, 30:] = 255                                  # 1：全部過曝
    # 每格 4 px 的棋盤格（1 px 的棋盤格模糊後會變成均勻灰色，清晰度為 0，無法比較）
    board = ((np.indices((20, 30)) // 4).sum(axis=0) % 2 * 200).astype(np.uint8)
    img[20:, :30] = board                                  # 2：棋盤格（清晰）
    img[20:, 30:] = cv2.GaussianBlur(board, (0, 0), 1.5)   # 3：模糊的棋盤格
    s = lib.tile_stats(img, lib.tile_rects(w, h, "quad"))
    assert s[0]["brightness"] == 50.0 and s[0]["sharpness"] == 0.0 and s[0]["saturated_pct"] == 0.0
    assert s[1]["saturated_pct"] == 100.0
    assert s[2]["sharpness"] > s[3]["sharpness"] > 0


def test_zoom_crop_inside_tile_and_one_to_one() -> None:
    full = (8, 16, 4056, 3040)
    for tile in range(4):
        x, y, cw, ch = lib.zoom_crop(full, (1440, 1080), "quad", tile)
        tx, ty, tw, th = lib.tile_rects(4056, 3040, "quad")[tile]
        assert (cw, ch) == (1440, 1080)                                   # 格內放得下 → 1:1
        assert full[0] + tx <= x and x + cw <= full[0] + tx + tw
        assert full[1] + ty <= y and y + ch <= full[1] + ty + th
    # 輸出比格子大：縮到格內、維持長寬比
    x, y, cw, ch = lib.zoom_crop((0, 0, 2028, 1520), (1440, 1080), "quad", 3)
    assert cw <= 1014 and ch <= 760 and abs(cw / ch - 4 / 3) < 0.01 and x >= 1014 and y >= 760
    # 單顆：以中心為準
    x, y, cw, ch = lib.zoom_crop((0, 0, 4056, 3040), (1440, 1080), "single", 0)
    assert (x + cw // 2, y + ch // 2) == (2028, 1520)


def test_bench_configs_and_crop() -> None:
    c = lib.BENCH_CONFIGS
    assert c["full"].tile_size() == (2028, 1520)
    assert c["top"].tile_size() == (2028, 1520)
    assert c["half"].tile_size() == (1014, 760) and c["binned"].tile_size() == (1014, 760)
    assert lib.crop_for(c["full"], (8, 16, 4056, 3040)) is None
    # full = camera_controls["ScalerCrop"] 的最大值（整張感光元件）；上排 = 上半
    assert lib.crop_for(c["top"], (8, 16, 4056, 3040)) == (8, 16, 4056, 1520)
    # 只取上排時，裁切的長寬比和輸出相同（ISP 不會變形）
    _, _, cw, ch = lib.crop_for(c["top"], (0, 0, 4056, 3040))
    assert cw / ch == pytest.approx(c["top"].main[0] / c["top"].main[1])


def test_frame_stats_fps_and_drops() -> None:
    period = 100_000_000                                  # 10 fps
    ts = [i * period for i in range(11)]                  # 0 … 1.0 s
    ts += [13 * period, 14 * period]                      # 掉了第 11、12 張
    st = lib.frame_stats(ts)
    assert st["frames"] == 13 and st["dropped"] == 2
    assert st["interval_median_ms"] == 100.0 and st["interval_max_ms"] == 300.0
    assert st["fps"] == pytest.approx(12 / 1.4, abs=0.01)
    assert st["dropped_pct"] == pytest.approx(100 * 2 / 14, abs=0.01)
    assert lib.frame_stats([5])["fps"] is None


def test_pts() -> None:
    text = "0.000\n100.250\n\n# 註解\n200.500\n"
    pts = lib.parse_pts(text)
    assert pts == [0.0, 100.25, 200.5]
    assert lib.pts_fps(pts) == pytest.approx(2 / 0.2005, abs=0.01)
    assert lib.pts_fps([1.0]) is None


def test_cpu_percent() -> None:
    a = lib.cpu_times("cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 2 3 4\n")
    b = lib.cpu_times("cpu  200 0 200 1300 300 0 0 0 0 0\n")
    assert a == (200, 1000)
    assert lib.cpu_percent(a, b) == pytest.approx(100 * 200 / 1000)
    assert lib.cpu_percent(a, a) is None


def test_value_range_and_lock() -> None:
    r = lib.value_range([10000, 10000, 10050])
    assert r == {"min": 10000.0, "max": 10050.0, "mean": pytest.approx(10016.667, abs=1e-3)}
    assert lib.is_locked(r) is True
    assert lib.is_locked(lib.value_range([5000, 30000])) is False
    assert lib.value_range([]) is None and lib.is_locked(None) is None


def test_markdown_table() -> None:
    rows = [{"config": "full", "bit_depth": 12, "encoder": "jpeg", "tile_size": [2028, 1520], "requested_fps": 8.0,
             "frames": {"fps": 8.0, "dropped_pct": 0.0}, "retries": 1, "saved_fps": 7.9, "bytes_per_frame_mb": 1.8,
             "mb_per_s": 14.2, "cpu": {"mean": 80.0, "max": 95.0}, "temp_max_c": 70.0,
             "exposure_us": {"min": 10000.0, "max": 10000.0}, "gain": {"min": 2.0, "max": 2.0}, "error": None},
            {"config": "top", "encoder": "mjpeg", "tile_size": [2028, 1520], "frames": {},
             "error": "RuntimeError: x|y"}]
    md = lib.markdown_table(rows)
    lines = md.strip().splitlines()
    assert len(lines) == 4 and all(line.count("|") == 17 for line in lines)
    assert "| full | 12 | jpeg | 2028×1520 | 8.00 | 8.0 | 0.00 | 1 |" in lines[2]
    assert "RuntimeError: x/y" in lines[3]


def test_parse_fps_list_and_plan() -> None:
    assert lib.parse_fps_list("8, 10,max,") == [8.0, 10.0, None]
    for bad in ("", "0", "-5", "abc"):
        with pytest.raises(ValueError):
            lib.parse_fps_list(bad)
    # 超過模式上限 → 改成上限；重複的去掉；max → 上限
    assert lib.fps_plan([8.0, 12.0, 20.0, None], 11.72) == [8.0, 11.72]
    assert lib.fps_plan([8.0, None], None) == [8.0, None]     # 不知道上限：照要求，max = 不限制
    assert lib.frame_duration_us(8) == 125000 and lib.frame_duration_us(11.72) == 85324


class _FakeCam:
    """模擬 HAT 啟動逾時：前 n_bad 次啟動沒有影格。"""

    def __init__(self, n_bad: int, evt: threading.Event) -> None:
        self.n_bad, self.evt, self.starts, self.stops = n_bad, evt, 0, 0

    def start(self) -> None:
        self.starts += 1
        if self.starts > self.n_bad:
            self.evt.set()          # 相當於 post_callback 收到第一張影格

    def stop(self) -> None:
        self.stops += 1


def test_start_with_retry() -> None:
    evt = threading.Event()
    cam = _FakeCam(0, evt)
    assert lib.start_with_retry(cam.start, cam.stop, evt, wait_s=0.01) == 0 and (cam.starts, cam.stops) == (1, 0)
    evt = threading.Event()
    cam = _FakeCam(2, evt)
    assert lib.start_with_retry(cam.start, cam.stop, evt, wait_s=0.01) == 2 and (cam.starts, cam.stops) == (3, 2)
    evt = threading.Event()
    evt.set()                       # 上一次留下的 set 要被清掉，否則沒有影格也會當成成功
    cam = _FakeCam(5, evt)
    with pytest.raises(RuntimeError, match="啟動 3 次"):
        lib.start_with_retry(cam.start, cam.stop, evt, tries=3, wait_s=0.01)
    assert (cam.starts, cam.stops) == (3, 3)


def test_tools_import_and_defaults() -> None:
    """伺服器沒有 picamera2：兩支工具照樣能匯入，參數預設值正確（picamera2 只在執行時才匯入）。"""
    a = b0397_preview.build_parser().parse_args([])
    assert (a.port, a.size, a.sensor, a.bit_depth, a.fps, a.view) == (8001, "1440x1080", "4056x3040", 12, 8.0, "all")
    b = b0397_bench.build_parser().parse_args([])
    assert b.configs.split(",") == list(lib.BENCH_CONFIGS) and b.encoders.split(",") == list(b0397_bench.ENCODERS)
    assert (b.bit_depths, b.fps_list, b.start_tries) == ("12", "8,max", 3)
    assert b.exposure_us is None and b.out == "/mnt/ssd/3dgs_capture/bench"


def test_bench_helpers(tmp_path) -> None:
    modes = [{"size": (4056, 3040), "bit_depth": 10, "fps": 14.0},
             {"size": (4056, 3040), "bit_depth": 12, "fps": 11.72}]
    assert b0397_bench.mode_fps(modes, (4056, 3040), 12) == 11.72
    assert b0397_bench.mode_fps(modes, (2028, 1520), 10) is None
    p = tmp_path / "v.mjpeg"
    p.write_bytes(b"xx\xff\xd8AAA\xff\xd9\xff\xd8BBB\xff\xd9")
    assert b0397_bench.first_jpeg(p) == b"\xff\xd8AAA\xff\xd9"
    with pytest.raises(SystemExit):
        b0397_bench.check_out_root(tmp_path / "missing", allow_sd=True)
    full = lib.BENCH_CONFIGS["full"]
    assert b0397_bench.run_tag(full, 12, 8.0, "jpeg") == "full_12b_8fps_jpeg"
    assert b0397_bench.run_tag(full, 10, 11.72, "none") == "full_10b_11.72fps_none"
    assert b0397_bench.run_tag(full, 10, None, "none") == "full_10b_freefps_none"
