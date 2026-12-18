"""B0397 的 fps / 解析度測試（PLAN.md 第 9.3 節）：每種「設定 × 編碼器」錄 N 秒，量能拿到多少資料。

執行（Pi；picamera2 只裝在系統 Python，不在 conda 環境 rig）：
    conda deactivate
    cd 1159999_期末專題_pi
    python3 -m tools.b0397_bench                                 # 4 種設定 × 3 種編碼器，每項 20 秒（約 6 分鐘）
    python3 -m tools.b0397_bench --exposure-us 10000 --gain 2    # 加上手動曝光：檢查曝光與增益是否鎖住

設定（tools.b0397_lib.BENCH_CONFIGS；HAT 都是 4 合 1）：
  full    感光元件 4056×3040、輸出 4056×3040：4 格各 2028×1520
  top     感光元件 4056×3040、只取上排（ScalerCrop）輸出 4056×1520：RX0、RX1 各 2028×1520
  half    感光元件 4056×3040、ISP 縮小輸出 2028×1520：4 格各 1014×760
  binned  感光元件 2028×1520（2×2 合併）：4 格各 1014×760
編碼器：none（不存檔，只量感光元件 fps 上限）、jpeg（picamera2 JpegEncoder，CPU）、mjpeg（MJPEGEncoder，硬體）。

每項記錄：感光元件 fps 與估計掉幀（SensorTimestamp 間隔）、實際存檔 fps（pts 檔）、每張大小與 MB/s、
整機 CPU、最高溫度、電壓旗標、曝光與增益範圍（手動曝光時檢查是否鎖住）、第一張的樣張。
影格速率設為該感光元件模式的上限（FrameDurationLimits 固定），自動曝光時曝光時間受影格時間限制。

結果：<out>/bench_<時間>/results.json、summary.md、samples/<設定>_<編碼>.jpg；錄下的影片量完就刪（--keep-video 保留）。
寫入位置要在 SSD 上（量的是實際存檔的速度）。

程式來源：
  ① picamera2（Picamera2、create_video_configuration 的 sensor 設定、sensor_modes、post_callback、
     JpegEncoder、MJPEGEncoder、Quality、FileOutput 的 pts 檔）、libcamera 控制項（FrameDurationLimits、
     ScalerCrop、AeEnable、ExposureTime、AnalogueGain）；i2c-tools 的 i2cset；Arducam CamArray 文件（模式切換）
  ② pi_rig.system（run_cmd、get_throttled、read_temp_c）
  ③ 自行撰寫：run_one、SystemSampler、結果整理（統計在 tools.b0397_lib）
"""

from __future__ import annotations

import argparse
import json
import platform
import threading
import time
from pathlib import Path
from typing import Any

from pi_rig.system import get_throttled, read_temp_c, run_cmd
from tools import b0397_lib as lib

ENCODERS = ("none", "jpeg", "mjpeg")


class SystemSampler(threading.Thread):
    """每秒記錄整機 CPU 使用率與溫度。"""

    def __init__(self, every_s: float = 1.0) -> None:
        super().__init__(name="sampler", daemon=True)
        self.every_s = every_s
        self.cpu: list[float] = []
        self.temp: list[float] = []
        self._stop_evt = threading.Event()

    def run(self) -> None:
        prev = lib.cpu_times(Path("/proc/stat").read_text())
        while not self._stop_evt.wait(self.every_s):
            cur = lib.cpu_times(Path("/proc/stat").read_text())
            if (p := lib.cpu_percent(prev, cur)) is not None:
                self.cpu.append(p)
            prev = cur
            if (t := read_temp_c()) is not None:
                self.temp.append(t)

    def stop(self) -> None:
        self._stop_evt.set()
        self.join(timeout=3)


def mode_fps(sensor_modes: list[dict[str, Any]], size: tuple[int, int], bit_depth: int) -> float | None:
    """picamera2 sensor_modes 中符合大小與位元深度的模式的 fps 上限。"""
    for m in sensor_modes:
        if tuple(m.get("size", ())) == tuple(size) and m.get("bit_depth") == bit_depth:
            return float(m["fps"])
    return None


def first_jpeg(path: Path, limit: int = 64 * 1024 * 1024) -> bytes | None:
    """相接的 MJPEG 檔 → 第一張 JPEG（SOI 到 EOI）。"""
    with open(path, "rb") as f:
        data = f.read(limit)
    s = data.find(b"\xff\xd8")
    e = data.find(b"\xff\xd9", s + 2) if s >= 0 else -1
    return data[s:e + 2] if s >= 0 and e >= 0 else None


def run_one(picam2: Any, mods: dict[str, Any], cfg: lib.BenchConfig, encoder: str, args: argparse.Namespace,
            out_dir: Path, sensor_modes: list[dict[str, Any]]) -> dict[str, Any]:
    tag = f"{cfg.name}_{encoder}"
    res: dict[str, Any] = {"config": cfg.name, "desc": cfg.desc, "encoder": encoder, "sensor": list(cfg.sensor),
                           "main": list(cfg.main), "tile_size": list(cfg.tile_size()), "error": None}
    fps_max = mode_fps(sensor_modes, cfg.sensor, args.bit_depth)
    fps = min(fps_max, args.fps) if (fps_max and args.fps) else (fps_max or args.fps)
    res["mode_fps_max"], res["requested_fps"] = fps_max, fps
    controls: dict[str, Any] = {}
    if fps:
        frame_us = round(1e6 / fps)
        controls["FrameDurationLimits"] = (frame_us, frame_us)
    if args.exposure_us is not None:
        controls.update({"AeEnable": False, "ExposureTime": int(args.exposure_us),
                         "AnalogueGain": float(args.gain if args.gain is not None else 1.0)})
    res["controls"] = {k: list(v) if isinstance(v, tuple) else v for k, v in controls.items()}

    meta: list[tuple[int, Any, Any]] = []
    collecting = threading.Event()

    def on_request(req: Any) -> None:
        if collecting.is_set():
            md = req.get_metadata()
            meta.append((md.get("SensorTimestamp"), md.get("ExposureTime"), md.get("AnalogueGain")))

    video, pts = out_dir / f"{tag}.mjpeg", out_dir / f"{tag}.pts"
    sampler = SystemSampler()
    started = False
    try:
        config = picam2.create_video_configuration(
            main={"size": cfg.main, "format": "YUV420"},
            sensor={"output_size": cfg.sensor, "bit_depth": args.bit_depth},
            buffer_count=args.buffers, controls=controls)
        picam2.configure(config)
        picam2.post_callback = on_request
        if encoder == "none":
            picam2.start()
        elif encoder == "jpeg":
            picam2.start_recording(mods["JpegEncoder"](q=args.quality), mods["FileOutput"](str(video), pts=str(pts)))
        else:
            picam2.start_recording(mods["MJPEGEncoder"](), mods["FileOutput"](str(video), pts=str(pts)),
                                   quality=mods["Quality"].VERY_HIGH)
        started = True
        full = picam2.capture_metadata().get("ScalerCrop")
        if (crop := lib.crop_for(cfg, tuple(int(v) for v in full))) is not None:
            picam2.set_controls({"ScalerCrop": crop})
            res["scaler_crop"] = list(crop)
        time.sleep(args.warmup)
        res["throttled_start"] = hex(t) if (t := get_throttled()) is not None else None
        sampler.start()
        collecting.set()
        time.sleep(args.duration)
        collecting.clear()
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {e}"
    finally:
        collecting.clear()
        if sampler.is_alive():
            sampler.stop()
        if started:
            try:
                if encoder == "none":
                    picam2.stop()
                else:
                    picam2.stop_recording()
            except Exception as e:
                res["error"] = (res["error"] or "") + f"；停止時 {type(e).__name__}: {e}"
        picam2.post_callback = None

    res["throttled_end"] = hex(t) if (t := get_throttled()) is not None else None
    res["frames"] = lib.frame_stats([m[0] for m in meta if m[0] is not None])
    res["exposure_us"] = lib.value_range([m[1] for m in meta])
    res["gain"] = lib.value_range([m[2] for m in meta])
    if args.exposure_us is not None:
        res["exposure_locked"] = lib.is_locked(res["exposure_us"])
        res["gain_locked"] = lib.is_locked(res["gain"])
    res["cpu"] = lib.value_range(sampler.cpu)
    res["temp_max_c"] = max(sampler.temp) if sampler.temp else None
    if encoder != "none" and video.exists():
        pts_ms = lib.parse_pts(pts.read_text()) if pts.exists() else []
        size = video.stat().st_size
        res["saved_frames"] = len(pts_ms)
        res["saved_fps"] = lib.pts_fps(pts_ms)
        res["bytes_per_frame_mb"] = round(size / len(pts_ms) / 1e6, 3) if pts_ms else None
        res["mb_per_s"] = (round(res["bytes_per_frame_mb"] * res["saved_fps"], 1)
                           if res["bytes_per_frame_mb"] and res["saved_fps"] else None)
        if (jpg := first_jpeg(video)) is not None:
            (out_dir / "samples").mkdir(exist_ok=True)
            (out_dir / "samples" / f"{tag}.jpg").write_bytes(jpg)
        if not args.keep_video:
            video.unlink()
    return res


def check_out_root(root: Path, allow_sd: bool) -> None:
    if not root.is_dir():
        raise SystemExit(f"輸出資料夾不存在：{root}（SSD 有沒有掛載？或用 --out 指定）")
    if not allow_sd and root.stat().st_dev == Path("/").stat().st_dev:
        raise SystemExit(f"{root} 在 SD 卡上（和 / 同一個裝置）；要量 SSD 的寫入速度。只是試跑可加 --allow-sd")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="B0397 的 fps / 解析度測試")
    p.add_argument("--configs", default=",".join(lib.BENCH_CONFIGS), help=f"可用：{','.join(lib.BENCH_CONFIGS)}")
    p.add_argument("--encoders", default=",".join(ENCODERS), help=f"可用：{','.join(ENCODERS)}")
    p.add_argument("--duration", type=float, default=20.0, help="每項量測秒數（不含暖機）")
    p.add_argument("--warmup", type=float, default=3.0, help="每項開始後先等幾秒（自動曝光穩定）")
    p.add_argument("--bit-depth", type=int, default=10, choices=[8, 10, 12])
    p.add_argument("--fps", type=float, default=None, help="影格速率上限（預設用感光元件模式的上限）")
    p.add_argument("--quality", type=int, default=90, help="jpeg 編碼器的品質（q）")
    p.add_argument("--buffers", type=int, default=4, help="緩衝區數（全解析度 4 張約 74 MB）")
    p.add_argument("--exposure-us", type=int, default=None, help="手動曝光時間（µs）；不給就用自動曝光")
    p.add_argument("--gain", type=float, default=None, help="手動曝光時的類比增益（預設 1.0）")
    p.add_argument("--hat-mode", default="all", choices=list(lib.HAT_MODES), help="HAT 模式（預設 4 合 1）")
    p.add_argument("--i2c-bus", type=int, default=lib.I2C_BUS)
    p.add_argument("--out", default="/mnt/ssd/3dgs_capture/bench", help="輸出資料夾（要在 SSD 上）")
    p.add_argument("--allow-sd", action="store_true", help="允許寫在 SD 卡上（只供試跑）")
    p.add_argument("--keep-video", action="store_true", help="保留錄下的 .mjpeg（每項可能數百 MB）")
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    configs = [lib.BENCH_CONFIGS[c] for c in args.configs.split(",") if c]
    encoders = [e for e in args.encoders.split(",") if e]
    if bad := [e for e in encoders if e not in ENCODERS]:
        raise SystemExit(f"不支援的編碼器：{bad}")
    root = Path(args.out)
    check_out_root(root, args.allow_sd)
    try:  # picamera2 只在 Pi 的系統 Python 有；放在這裡，伺服器的單元測試才能匯入本模組
        from picamera2 import Picamera2
        from picamera2.encoders import JpegEncoder, MJPEGEncoder, Quality
        from picamera2.outputs import FileOutput
    except ImportError as e:
        raise SystemExit("找不到 picamera2：請先 conda deactivate，用系統的 python3 執行") from e
    mods = {"JpegEncoder": JpegEncoder, "MJPEGEncoder": MJPEGEncoder, "Quality": Quality, "FileOutput": FileOutput}

    out_dir = root / time.strftime("bench_%Y%m%d_%H%M%S")
    out_dir.mkdir(parents=True)
    code, msg = run_cmd(lib.i2cset_args(lib.hat_mode_value(args.hat_mode), args.i2c_bus))
    if code != 0:
        raise SystemExit(f"i2cset 失敗：{msg}")

    picam2 = Picamera2()
    results: list[dict[str, Any]] = []
    try:
        sensor_modes = picam2.sensor_modes
        info = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "host": platform.node(), "kernel": platform.release(),
                "args": vars(args),
                "sensor_modes": [{"size": list(m["size"]), "bit_depth": m.get("bit_depth"), "fps": m.get("fps")}
                                 for m in sensor_modes]}
        total = len(configs) * len(encoders)
        for i, cfg in enumerate(configs):
            for j, enc in enumerate(encoders):
                k = i * len(encoders) + j + 1
                print(f"[{k}/{total}] {cfg.name}（{cfg.desc}）× {enc} …", flush=True)
                r = run_one(picam2, mods, cfg, enc, args, out_dir, sensor_modes)
                fr = r.get("frames") or {}
                print(f"    感光元件 {fr.get('fps')} fps、掉幀 {fr.get('dropped_pct')}%、"
                      f"存檔 {r.get('saved_fps')} fps、每張 {r.get('bytes_per_frame_mb')} MB、"
                      f"CPU {r.get('cpu')}、錯誤 {r.get('error')}", flush=True)
                results.append(r)
                (out_dir / "results.json").write_text(
                    json.dumps({"info": info, "results": results}, ensure_ascii=False, indent=1))
    finally:
        picam2.close()
        run_cmd(lib.i2cset_args(lib.hat_mode_value("all"), args.i2c_bus))
    summary = (f"# B0397 bench {info['time']}\n\n感光元件模式（picamera2 sensor_modes）："
               + "、".join(f"{m['size'][0]}×{m['size'][1]} {m['bit_depth']}-bit {m['fps']} fps"
                          for m in info["sensor_modes"]) + "\n\n" + lib.markdown_table(results))
    (out_dir / "summary.md").write_text(summary)
    print(f"\n完成：{out_dir}\n\n{summary}", flush=True)


if __name__ == "__main__":
    main()
