"""B0397（Arducam 4 顆 IMX477 + Camarray HAT）評估工具的共用計算（PLAN.md 第 9 節）。

只用 numpy 與標準函式庫，不依賴 picamera2：伺服器可以跑單元測試，Pi 上的 b0397_preview、b0397_bench 共用。

- HAT 輸出模式：寫 i2c-10 位址 0x24 的暫存器 0x24（4 合 1 / 單顆）
- 4 合 1 畫面的切格（2×2：0 左上、1 右上、2 左下、3 右下），每格的亮度、過曝比例、中央清晰度
- 放大（ScalerCrop）的裁切框：以某一格的中心為準、1:1 像素
- 測試設定（感光元件模式、輸出尺寸、裁切）、影格時間間隔統計（fps、掉幀估計）、pts 檔解析
- /proc/stat 的整機 CPU 使用率、結果的 Markdown 表

程式來源：
  ① numpy；Arducam CamArray 文件「Switch Composition Mode」（i2cset 的模式值）；
     picamera2 FileOutput 的 pts 檔格式（每行 `毫秒.微秒`，見 picamera2/outputs/output.py）
  ② 清晰度用中央一半區域的 Laplacian 變異數，同 pi_rig.cameras.sharpness
     （核心同 cv2.Laplacian ksize=1，只取內部像素）；
     過曝門檻 250 同 pi_rig.cameras.image_stats
  ③ 自行撰寫：tile_rects、tile_stats、zoom_crop、BenchConfig、fps_plan、frame_stats、cpu_percent、markdown_table

P4（2026-12-18）：加 parse_fps_list、fps_plan、frame_duration_us、start_with_retry
  （Pi 實測：fps 高時 HAT 啟動容易逾時，要重試、要掃 fps）；
  Markdown 表加位元、要求 fps、重試次數。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

# ---------------------------------------------------------------- HAT 模式
I2C_BUS = 10            # Pi 4 的相機 I2C（i2cdetect -l：i2c-22-mux chan_id 1；2026-12-17 實測）
HAT_ADDR = 0x24
HAT_REG = 0x24
# [引用] Arducam CamArray quick start「Switch Composition Mode」：
#        0x00 四合一（預設）、0x02 / 0x12 / 0x22 / 0x32 單顆 0–3
HAT_MODES: dict[str, int] = {"all": 0x00, "0": 0x02, "1": 0x12, "2": 0x22, "3": 0x32}


def hat_mode_value(view: str | int) -> int:
    """view：'all'（4 合 1）或 0–3（單顆）→ 暫存器值。"""
    key = str(view)
    if key not in HAT_MODES:
        raise ValueError(f"不支援的畫面：{view}（可用 all、0、1、2、3）")
    return HAT_MODES[key]


def i2cset_args(value: int, bus: int = I2C_BUS) -> list[str]:
    return ["i2cset", "-y", str(bus), f"0x{HAT_ADDR:02x}", f"0x{HAT_REG:02x}", f"0x{value:02x}"]


def parse_size(text: str) -> tuple[int, int]:
    """'4056x3040' → (4056, 3040)。"""
    try:
        w, h = (int(v) for v in text.lower().split("x"))
    except ValueError as e:
        raise ValueError(f"尺寸格式要像 4056x3040：{text}") from e
    if w <= 0 or h <= 0:
        raise ValueError(f"尺寸要大於 0：{text}")
    return w, h


# ---------------------------------------------------------------- 切格與每格統計
Rect = tuple[int, int, int, int]   # (x, y, w, h)


def tile_rects(width: int, height: int, layout: str) -> list[Rect]:
    """layout 'quad'：2×2（0 左上、1 右上、2 左下、3 右下）；'single'：整張一格。"""
    if layout == "single":
        return [(0, 0, width, height)]
    if layout != "quad":
        raise ValueError(f"不支援的排列：{layout}")
    w2, h2 = width // 2, height // 2
    return [(0, 0, w2, h2), (w2, 0, width - w2, h2), (0, h2, w2, height - h2), (w2, h2, width - w2, height - h2)]


def y_plane(arr: np.ndarray, width: int, height: int) -> np.ndarray:
    """picamera2 的 YUV420 陣列（形狀 (h*3//2, stride)）→ 亮度平面 (h, w)。"""
    return arr[:height, :width]


def laplacian_var(gray: np.ndarray) -> float:
    """Laplacian（核心 [[0,1,0],[1,-4,1],[0,1,0]]）的變異數，只算內部像素；影像小於 3×3 回傳 0。"""
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    f = gray.astype(np.float32)
    lap = f[1:-1, :-2] + f[1:-1, 2:] + f[:-2, 1:-1] + f[2:, 1:-1] - 4.0 * f[1:-1, 1:-1]
    return float(lap.var())


def tile_stats(gray: np.ndarray, rects: Sequence[Rect], saturate: int = 250) -> list[dict[str, float]]:
    """每格：亮度平均、過曝比例（亮度 >= saturate，%）、中央一半區域的清晰度。"""
    out = []
    for x, y, w, h in rects:
        t = gray[y:y + h, x:x + w]
        center = t[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
        out.append({"brightness": round(float(t.mean()), 1),
                    "saturated_pct": round(float((t >= saturate).mean()) * 100, 2),
                    "sharpness": round(laplacian_var(center), 1)})
    return out


def zoom_crop(full: Rect, out_size: tuple[int, int], layout: str, tile: int) -> Rect:
    """放大用的 ScalerCrop：以第 tile 格的中心為準，裁切大小 = 輸出尺寸（1:1），超出該格就縮到格內並維持長寬比。

    full：未放大時的 ScalerCrop（感光元件座標，4 合 1 時涵蓋整張合成畫面）。
    """
    fx, fy, fw, fh = full
    tx, ty, tw, th = tile_rects(fw, fh, layout)[tile]
    ow, oh = out_size
    scale = min(1.0, tw / ow, th / oh)
    cw, ch = int(ow * scale) // 2 * 2, int(oh * scale) // 2 * 2
    cx, cy = fx + tx + tw // 2, fy + ty + th // 2
    x = min(max(cx - cw // 2, fx + tx), fx + tx + tw - cw)
    y = min(max(cy - ch // 2, fy + ty), fy + ty + th - ch)
    return (x, y, cw, ch)


# ---------------------------------------------------------------- 測試設定
@dataclass(frozen=True)
class BenchConfig:
    name: str
    sensor: tuple[int, int]      # 感光元件模式（4 合 1 時 = 合成畫面的大小）
    main: tuple[int, int]        # ISP 輸出（要編碼存檔的大小）
    crop: str | None             # None：整張；'top'：只取上排（RX0、RX1）
    desc: str

    def tile_size(self) -> tuple[int, int]:
        """每顆相機在輸出裡的大小（4 合 1 → 2×2；只取上排 → 1×2）。"""
        w, h = self.main
        return (w // 2, h if self.crop == "top" else h // 2)


BENCH_CONFIGS: dict[str, BenchConfig] = {c.name: c for c in [
    BenchConfig("full", (4056, 3040), (4056, 3040), None, "4 格各 2028×1520"),
    BenchConfig("top", (4056, 3040), (4056, 1520), "top", "只取上排（RX0、RX1），各 2028×1520"),
    BenchConfig("half", (4056, 3040), (2028, 1520), None, "全解析度讀出、ISP 縮小，4 格各 1014×760"),
    BenchConfig("binned", (2028, 1520), (2028, 1520), None, "感光元件 2×2 合併，4 格各 1014×760"),
]}


def parse_fps_list(text: str) -> list[float | None]:
    """'8,10,max' → [8.0, 10.0, None]；None = 該感光元件模式的上限。"""
    out: list[float | None] = []
    for tok in (t.strip().lower() for t in text.split(",")):
        if not tok:
            continue
        if tok == "max":
            out.append(None)
            continue
        v = float(tok)
        if v <= 0:
            raise ValueError(f"fps 要大於 0：{tok}")
        out.append(v)
    if not out:
        raise ValueError("fps 清單是空的")
    return out


def fps_plan(requested: Sequence[float | None], mode_max: float | None) -> list[float | None]:
    """要測的 fps：超過模式上限的改成上限，重複的去掉；回傳 None 表示不限制（模式上限也不知道時）。"""
    out: list[float | None] = []
    for r in requested:
        v = mode_max if r is None else (min(r, mode_max) if mode_max else r)
        if v not in out:
            out.append(v)
    return out


def frame_duration_us(fps: float) -> int:
    return round(1e6 / fps)


def start_with_retry(start: Callable[[], None], stop: Callable[[], None], first_frame: threading.Event,
                     tries: int = 3, wait_s: float = 3.0) -> int:
    """啟動相機並等第一張影格；沒有影格就停止再啟動，回傳重試次數。

    Pi 實測（2026-12-18）：fps 高時 HAT 在啟動時偶爾逾時（Camera frontend has timed out）。
    rpicam 會自己重新啟動，picamera2 不會，會一直等不到影格，所以由這裡重試。
    first_frame 由 post_callback 在收到影格時 set。
    """
    for attempt in range(tries):
        first_frame.clear()
        start()
        if first_frame.wait(wait_s):
            return attempt
        stop()
    raise RuntimeError(f"啟動 {tries} 次都沒有影格（Camera frontend timeout）；試試較低的 fps")


def crop_for(config: BenchConfig, full: Rect) -> Rect | None:
    """測試設定的 ScalerCrop；不裁切回傳 None。"""
    if config.crop is None:
        return None
    if config.crop == "top":
        x, y, w, h = full
        return (x, y, w, h // 2)
    raise ValueError(f"不支援的裁切：{config.crop}")


# ---------------------------------------------------------------- 統計
def frame_stats(timestamps_ns: Sequence[int]) -> dict[str, Any]:
    """影格時間戳（ns，遞增）→ 張數、時間、fps、間隔中位數與最大值、估計掉幀（間隔約為中位數的 k 倍 → 掉 k-1 張）。"""
    ts = np.asarray(sorted(timestamps_ns), dtype=np.int64)
    n = int(ts.size)
    if n < 2:
        return {"frames": n, "duration_s": 0.0, "fps": None, "interval_median_ms": None,
                "interval_max_ms": None, "dropped": 0, "dropped_pct": 0.0}
    d = np.diff(ts).astype(np.float64) / 1e6
    med = float(np.median(d))
    dropped = int(np.maximum(np.rint(d / med) - 1, 0).sum()) if med > 0 else 0
    duration = float(ts[-1] - ts[0]) / 1e9
    return {"frames": n, "duration_s": round(duration, 3),
            "fps": round((n - 1) / duration, 2) if duration > 0 else None,
            "interval_median_ms": round(med, 2), "interval_max_ms": round(float(d.max()), 2),
            "dropped": dropped, "dropped_pct": round(100.0 * dropped / (n - 1 + dropped), 2)}


def parse_pts(text: str) -> list[float]:
    """picamera2 的 pts 檔（每行 `毫秒.微秒`）→ 毫秒；空行與 # 開頭略過。"""
    return [float(s) for line in text.splitlines() if (s := line.strip()) and not s.startswith("#")]


def pts_fps(pts_ms: Sequence[float]) -> float | None:
    if len(pts_ms) < 2 or pts_ms[-1] <= pts_ms[0]:
        return None
    return round((len(pts_ms) - 1) / ((pts_ms[-1] - pts_ms[0]) / 1000.0), 2)


def cpu_times(proc_stat: str) -> tuple[int, int]:
    """/proc/stat 第一行（cpu 合計）→ (忙碌, 合計)；閒置 = idle + iowait。"""
    first = proc_stat.splitlines()[0].split()
    if first[0] != "cpu":
        raise ValueError("不是 /proc/stat 的格式")
    vals = [int(v) for v in first[1:]]
    total = sum(vals[:8])             # user nice system idle iowait irq softirq steal（guest 已含在 user）
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return total - idle, total


def cpu_percent(a: tuple[int, int], b: tuple[int, int]) -> float | None:
    """兩次 cpu_times 之間的整機使用率（%，100 = 全部核心滿載）。"""
    dt = b[1] - a[1]
    return round(100.0 * (b[0] - a[0]) / dt, 1) if dt > 0 else None


def value_range(values: Sequence[float]) -> dict[str, float] | None:
    vals = [float(v) for v in values if v is not None]
    if not vals:
        return None
    return {"min": round(min(vals), 3), "max": round(max(vals), 3), "mean": round(sum(vals) / len(vals), 3)}


def is_locked(r: dict[str, float] | None, tol: float = 0.01) -> bool | None:
    """數值的範圍在平均的 ±tol 以內 → 視為鎖住（手動曝光檢查用）。"""
    if r is None:
        return None
    return (r["max"] - r["min"]) <= tol * max(abs(r["mean"]), 1e-9)


def markdown_table(results: Sequence[dict[str, Any]]) -> str:
    """bench 結果 → Markdown 表（summary.md）。"""
    head = ("| 設定 | 位元 | 編碼 | 每格 | 要求 fps | 感光元件 fps | 掉幀 % | 重試 | 存檔 fps | 每張 MB | MB/s | "
            "CPU 平均 / 最高 % | 最高溫度 | 曝光 µs | 增益 | 錯誤 |")
    rows = [head, "|" + "---|" * 16]

    def f(v: Any, nd: int = 1) -> str:
        return "—" if v is None else (f"{v:.{nd}f}" if isinstance(v, float) else str(v))

    for r in results:
        fr, cpu, exp, gain = r.get("frames") or {}, r.get("cpu") or {}, r.get("exposure_us"), r.get("gain")
        rows.append("| " + " | ".join([
            r["config"], f(r.get("bit_depth")), r["encoder"], "×".join(str(v) for v in r.get("tile_size", [])),
            f(r.get("requested_fps"), 2), f(fr.get("fps")), f(fr.get("dropped_pct"), 2), f(r.get("retries")),
            f(r.get("saved_fps")),
            f(r.get("bytes_per_frame_mb"), 2), f(r.get("mb_per_s")),
            f"{f(cpu.get('mean'))} / {f(cpu.get('max'))}" if cpu else "—", f(r.get("temp_max_c")),
            f"{f(exp['min'], 0)}–{f(exp['max'], 0)}" if exp else "—",
            f"{f(gain['min'], 2)}–{f(gain['max'], 2)}" if gain else "—",
            (r.get("error") or "").replace("|", "/")[:80],
        ]) + " |")
    return "\n".join(rows) + "\n"
