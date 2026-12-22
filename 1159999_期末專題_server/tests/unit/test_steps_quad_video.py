"""B0397 四鏡頭相機的錄影（M9c）：ingest → preprocess → sfm --dry-run 以合成 session 端對端執行。

合成錄影 session（Pi 專案 P5d 格式，docs/data_contracts.md 第 24 節）：
  5 fps（T = 200 ms）、segment_s 2；第 1、2 段各 10 張、第 3 段只有 1 張（停止時剛好跨過切段點）。
  每張 128×96 的 4 合 1（格的位置、顏色、顯示旋轉同 test_steps_quad：RX0 在右下），各格是底色 + 雜訊紋理。
  - 影格 0 早於 t0（t_s = −0.2 秒，按下開始前已曝光）→ preprocess 不用；
  - 影格 5–8 完全相同（停下來）→ 只留一張（影格 5）；
  - 影格 12 的 cam2 那一格是均勻灰色 → 整張 4 合 1 模糊，不保留。
  → 保留 21 − 1 − 3 − 1 = 16 張 4 合 1，每台 16 張（小窗 window_s 設 0.1 秒，每張自成一個小窗）。
各測試以參數做出不同的問題：fps 太低、掉幀、SHA256SUMS 不符、rect 超出畫面、索引超過檔案長度、時鐘不是感光元件時間。
rig.yaml 是 conftest 的（USB）→ 不算已標定；test_quad_video_calibrated 換成 B0397 的設定檔。
單元測試一律用 CPU 解碼（pick_device 換成回傳 cpu）。所有輸出都在 tmp_path。

程式來源：
  ① pytest；OpenCV（cv2.imencode 產生合成 JPEG）；NumPy；Python 標準函式庫 hashlib
  ③ 自行撰寫（2026-12-19，PLAN.md 第 5.25 節「M9c 細節」第 9 項）
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from test_steps_quad import COLORS, QH, QW, ROT, TH, TILES, TW, _rect, _write_quad_rig  # 同資料夾：B0397 照片的測試

from conftest import SCENE
from gs3d_pipeline.cli import main
from gs3d_pipeline.core.image_table import IMAGE_TABLE, read_table, sessions_of
from gs3d_pipeline.core.video import quad_scores, select_frames
from gs3d_pipeline.runtime.io import load_csv, read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps import ingest_video, preprocess_video, preprocess_video_quad
from gs3d_pipeline.steps.ingest_video import QUAD_SEGMENT_FIELDS, QUAD_VIDEO_MANIFEST_FIELDS
from gs3d_pipeline.steps.preprocess_video import VIDEO_FRAMES_FIELDS, image_name

S1, S2 = "20261219_161721", "20261219_162713"
T = 200_000_000                              # 5 fps
T0 = 1_461_195_656_892
SEG_K = [range(0, 10), range(10, 20), range(20, 21)]
SAME_K = range(5, 9)                         # 停下來：完全相同
BLUR_K, BLUR_CAM = 12, 2
KEPT = 16
FAST = ["--set", "params.preprocess.thumb_width=64", "--set", "params.ingest.contact_thumb_width=32"]
PRE = [*FAST, "--set", "params.preprocess.video.min_kept_per_cam=10",
       "--set", "params.preprocess.video.window_s=0.1"]       # 每張自成一個小窗（間隔 0.2 秒），不因小窗剔除


def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _quad(rng: np.random.Generator, blur_cam: int | None = None) -> np.ndarray:
    img = np.zeros((QH, QW, 3), np.int16)
    for rx, pos in TILES.items():
        x, y, w, h = _rect(pos)
        img[y:y + h, x:x + w] = np.array(COLORS[rx], np.int16)
    img += rng.integers(-40, 41, img.shape, dtype=np.int16)
    if blur_cam is not None:
        x, y, w, h = _rect(TILES[blur_cam])
        img[y:y + h, x:x + w] = 128
    return np.clip(img, 0, 255).astype(np.uint8)


def _jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return buf.tobytes()


def make_quad_video(base: Path, *, session: str = S1, period: int = T, skip: frozenset[int] = frozenset(),
                    clock: str = "sensor", started: str = "2026-12-19T16:17:21.361", beyond: bool = False) -> Path:
    """合成 B0397 錄影 session（見模組說明）。影格 k 的時間 = t0 + (k − 1) × period（影格 0 早於 t0）。

    beyond：第 2 段的 quad.csv 多一列超過 quad.mjpeg 長度的索引（寫入中斷時的樣子；SHA256SUMS 照新的內容算）。
    """
    src = base / "pi" / SCENE / session
    src.mkdir(parents=True)
    _write_json(src / "session.json", {
        "created": started, "mode": "video", "format_version": 2, "camera": "B0397", "scene": SCENE,
        "session": session, "profile": "object", "segment_s": 2.0, "t0_ns": T0, "clock": clock,
        "clock_check": {"frames": 3, "ok": clock == "sensor", "reason": "", "lag_ms_median": 355.0},
        "quad": {"size": [QW, QH], "tile": [TW, TH], "bit_depth": 12, "frame_duration_us": 100000,
                 "expected_fps": 5.0, "jpeg_quality": 90, "tiles": {str(k): list(v) for k, v in TILES.items()},
                 "display_rotation": {str(k): v for k, v in ROT.items()}},
        "cameras": [{"id": k, "name": f"RX{k}", "tile": list(v), "rect": _rect(v)} for k, v in TILES.items()],
        "controls": {"wanted": {"ExposureTime": 8333}, "readback": {"ExposureTime": 8333}, "mismatch": []}})
    rng = np.random.default_rng(0)
    still = _jpeg(_quad(np.random.default_rng(99)))
    for s, ks in enumerate(SEG_K, 1):
        seg = src / f"seg_{s:04d}"
        seg.mkdir()
        blob = bytearray()
        rows = ["frame,t_ns,t_read_ns,offset,bytes"]
        n = 0
        for k in ks:
            data = still if k in SAME_K else _jpeg(_quad(rng, BLUR_CAM if k == BLUR_K else None))
            if k in skip:
                continue
            t = T0 + (k - 1) * period
            rows.append(f"{n},{t},{t + 355_000_000},{len(blob)},{len(data)}")
            blob += data
            n += 1
        if beyond and s == 2:
            t = T0 + ks[-1] * period
            rows.append(f"{n},{t},{t + 355_000_000},{len(blob)},5000")
        (seg / "quad.mjpeg").write_bytes(bytes(blob))
        (seg / "quad.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
        _write_json(seg / "segment.json", {
            "segment": s, "ended": "segment_s", "temp_max_c": 66.0, "throttled_seen_hex": "0x0",
            "undervoltage_checks": 0,
            "cameras": {"quad": {"frames": n, "controls_mismatch": 0, "md_missing": int(s == 1), "restarts": 0}}})
        names = ["quad.mjpeg", "quad.csv", "segment.json"]
        (seg / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((seg / x).read_bytes()).hexdigest()}  {x}\n"
                                                for x in names), encoding="utf-8")
    _write_json(src / "session_summary.json", {"started": started, "segments": len(SEG_K)})
    return src


@pytest.fixture
def qv_project(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> ProjectPaths:
    for mod in (ingest_video, preprocess_video, preprocess_video_quad):
        monkeypatch.setattr(mod, "pick_device", lambda prefer_gpu=True: "cpu")
    return project


def _newest(project: ProjectPaths, step: str) -> Path:
    return max(d for d in step_dir(project.runs_dir, step, SCENE).iterdir() if d.is_dir())


def _checks(run: Path) -> dict[str, dict[str, Any]]:
    return {c["name"]: c for c in read_json(run / "checks.json")["checks"]}


def _failed(run: Path) -> list[str]:
    return [n for n, c in _checks(run).items() if not c["ok"] and not c["warn_only"]]


def _ingest(project: ProjectPaths, src: Path) -> int:
    return main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(src), *FAST])


# ---------------------------------------------------------------- 核心
def test_quad_scores_and_blur() -> None:
    t = np.arange(10) * 0.2
    laps = np.full((10, 4), 100.0)
    laps[3, 2] = 5.0                                     # < 絕對下限
    laps[6, 1] = 30.0                                    # < 局部中位數 100 × 0.5
    laps[8, 0] = 80.0                                    # 不模糊，但分數 = 0.8（最差的一格）
    score, blur, med = quad_scores(t, laps, [0, 1, 2, 3], abs_min=15.0, local_window_s=10.0, local_ratio=0.5)
    assert med.shape == (10, 4) and med[0, 0] == 100.0
    assert blur[3].startswith("模糊（cam2") and "絕對下限" in blur[3]
    assert blur[6].startswith("模糊（cam1") and "中位數" in blur[6]
    assert [i for i, b in enumerate(blur) if b] == [3, 6]
    assert score[8] == pytest.approx(0.8) and score[0] == pytest.approx(1.0)
    sel = select_frames(t, score, None, window_s=0.1, abs_min=15.0, local_window_s=10.0, local_ratio=0.5,
                        dedupe_min_diff=0.0, max_keep=100, blur=blur)
    assert [i for i in range(10) if sel.keep[i]] == [0, 1, 2, 4, 5, 7, 8, 9]
    assert sel.reason[3] == blur[3]
    with pytest.raises(ValueError, match="blur"):
        select_frames(t, score, None, window_s=0.1, abs_min=15.0, local_window_s=10.0, local_ratio=0.5,
                      dedupe_min_diff=0.0, max_keep=100, blur=blur[:5])


# ---------------------------------------------------------------- ingest
def test_quad_video_ingest(qv_project: ProjectPaths, tmp_path: Path) -> None:
    src = make_quad_video(tmp_path)
    assert _ingest(qv_project, src) == 0
    run = _newest(qv_project, "ingest")
    checks = _checks(run)
    assert _failed(run) == []
    assert checks["4 格的位置（session.json 的 rect）"]["ok"] is True
    assert checks["4 格的位置（session.json 的 rect）"].get("required") is True
    fps = checks["每個片段 fps ≥ 4.5（B0397 4 合 1）"]
    assert fps["ok"] is True and "短於 1 秒不判定" in fps["detail"]           # 第 3 段只有 1 張
    assert checks["掉幀比例 ≤ 1.0%（B0397 4 合 1）"]["ok"] is True
    assert checks["時鐘是感光元件時間"]["ok"] is True
    for name in ("兩台錄影時間重疊 ≥ 95%", "對焦讀回與標定相同", "時鐘是 V4L2 緩衝時間"):     # 決定 5：不列
        assert name not in checks
    assert not [n for n in checks if n.startswith("每台")]
    assert checks["設定檔已標定"]["ok"] is False and "是 USB 相機的標定" in checks["設定檔已標定"]["detail"]

    st = read_json(run / "stats.json")
    assert st["camera"] == "B0397" and st["cameras"] == [0, 1, 2, 3] and st["image_size"] == [TW, TH]
    assert (st["n_segments"], st["n_frames"], st["n_images"], st["n_frames_bad"]) == (3, 21, 84, 0)
    assert st["fps_setting"] == 5.0 and "overlap_ratio" not in st and list(st["per_cam"]) == ["quad"]
    pq = st["per_cam"]["quad"]
    assert pq["frames"] == 21 and pq["drops"] == 0 and pq["fps_mean"] == pytest.approx(5.0, rel=1e-6)
    assert st["quad"]["frame_duration_us"] == 100000 and st["quad"]["tiles"] == {str(k): list(v)
                                                                                for k, v in TILES.items()}
    assert st["quad"]["rects"]["cam0"] == _rect(TILES[0]) and st["clock"] == "sensor"
    sizes = sum((src / f"seg_{s:04d}" / "quad.mjpeg").stat().st_size for s in (1, 2, 3))
    assert st["total_mb"] == round(sizes / 1e6, 2)                            # 以影格計，不是 4 倍

    man = load_csv(run / "manifest.csv")
    assert list(man[0]) == QUAD_VIDEO_MANIFEST_FIELDS and len(man) == 84
    first = [m for m in man if m["frame"] == "0" and m["segment"] == "seg_0001"]
    assert [int(m["cam"]) for m in first] == [0, 1, 2, 3] and float(first[0]["t_s"]) == pytest.approx(-0.2)
    assert all(m["crop"] == ",".join(map(str, _rect(TILES[int(m["cam"])]))) for m in man)
    assert {(m["width"], m["height"]) for m in man} == {(str(QW), str(QH))}
    segs = load_csv(run / "segments.csv")
    assert list(segs[0]) == QUAD_SEGMENT_FIELDS and [r["cam"] for r in segs] == ["quad"] * 3
    assert [r["md_missing"] for r in segs] == ["1", "0", "0"] and segs[1]["gap_from_prev_ms"] == "200.0"
    assert cv2.imread(str(run / "contact_sheet_p01.jpg")) is not None


def _break(src: Path, kind: str) -> None:
    if kind == "sums":                                   # Pi 端的 SHA256SUMS 和檔案不符
        p = src / "seg_0001" / "SHA256SUMS"
        lines = p.read_text(encoding="utf-8").splitlines()
        lines[0] = "0" * 64 + "  quad.mjpeg"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif kind == "rect":                                 # cam3 的 rect 超出畫面
        s = read_json(src / "session.json")
        s["cameras"][3]["rect"] = [100, 0, TW, TH]
        _write_json(src / "session.json", s)


@pytest.mark.parametrize(("kw", "kind", "name", "warn"), [
    ({"period": 250_000_000}, "", "每個片段 fps ≥ 4.5（B0397 4 合 1）", False),    # 4 fps（間隔 < 1.5 T，不算掉幀）
    ({"skip": frozenset({3, 4})}, "", "掉幀比例 ≤ 1.0%（B0397 4 合 1）", False),  # 2 / 21 > 1%
    ({}, "sums", "與 Pi 端 SHA256SUMS 比對（各片段）", False),
    ({}, "rect", "4 格的位置（session.json 的 rect）", False),
    ({"beyond": True}, "", "索引超過檔案長度或不完整而不用的影格", True),
    ({"clock": "monotonic"}, "", "時鐘是感光元件時間", True),
])
def test_quad_video_ingest_problems(qv_project: ProjectPaths, tmp_path: Path, kw: dict[str, Any], kind: str,
                                    name: str, warn: bool) -> None:
    src = make_quad_video(tmp_path, **kw)
    _break(src, kind)
    assert _ingest(qv_project, src) == (0 if warn else 2)
    run = _newest(qv_project, "ingest")
    c = _checks(run)[name]
    assert c["ok"] is False and c["warn_only"] is warn
    if warn:
        assert _failed(run) == []
    if kind == "rect":
        assert f"超出畫面 {QW}x{QH}" in c["detail"]
    if "beyond" in kw:
        st = read_json(run / "stats.json")
        assert st["n_frames"] == 21 and st["n_frames_unused_index"] == 1


# ---------------------------------------------------------------- preprocess、sfm
def test_quad_video_preprocess_then_sfm(qv_project: ProjectPaths, tmp_path: Path, fake_colmap: Path) -> None:
    src = make_quad_video(tmp_path)
    assert _ingest(qv_project, src) == 0
    assert main([*_g(qv_project), "run", "preprocess", "--scene", SCENE, *PRE]) == 0
    pre = _newest(qv_project, "preprocess")
    assert _failed(pre) == []
    st = read_json(pre / "stats.json")
    assert st["camera"] == "B0397" and st["tiles"] == {str(k): list(v) for k, v in TILES.items()}
    assert (st["n_quads"], st["n_quads_kept"], st["n_quads_before_t0"]) == (20, KEPT, 1)
    assert st["n_kept_per_cam"] == {f"cam{c}": KEPT for c in range(4)} and st["n_images_kept"] == 4 * KEPT
    assert st["rejected"] == {"window": 0, "blurry": 1, "same": 3, "decode": 0}
    tj = st["tile_jpeg"]
    assert (tj["quality"], tj["sampling"], tj["n"]) == (100, "4:4:4", 4 * KEPT) and tj["psnr_db"]["min"] >= 40.0

    table = read_table(pre / IMAGE_TABLE)
    assert len(table) == 4 * KEPT and sessions_of(table) == [S1]
    by_cam = {c: [r for r in table if r.cam == c] for c in range(4)}
    names = [Path(r.file).name for r in by_cam[0]]
    for c in range(4):                                   # 4 格同名、同時間（決定 1、2）
        assert [Path(r.file).name for r in by_cam[c]] == names
        assert [r.t_s for r in by_cam[c]] == [r.t_s for r in by_cam[0]]
    t_kept = [r.t_s for r in by_cam[0]]
    assert min(t_kept) == 0.0 and round(0.2 * (BLUR_K - 1), 6) not in t_kept          # 模糊那張整張不要
    assert [round(0.2 * (k - 1), 6) for k in SAME_K if round(0.2 * (k - 1), 6) in t_kept] == [0.8]   # 停下來只留一張
    for r in table:
        assert r.file == f"cam{r.cam}/{image_name(r.t_s)}"
        tile = cv2.imdecode(np.fromfile(str(pre / "images" / r.file), np.uint8), cv2.IMREAD_COLOR)
        assert tile.shape == (TH, TW, 3)                                       # 不轉正
        assert np.abs(tile.reshape(-1, 3).mean(axis=0) - np.array(COLORS[r.cam])).max() < 12, r.file

    frames = load_csv(pre / "frames.csv")
    assert list(frames[0]) == VIDEO_FRAMES_FIELDS and len(frames) == 4 * 20
    blur_rows = [f for f in frames if abs(float(f["t_s"]) - 0.2 * (BLUR_K - 1)) < 1e-6]
    assert len(blur_rows) == 4 and all(f["reason"].startswith(f"模糊（cam{BLUR_CAM}") for f in blur_rows)
    assert (pre / "timeline.jpg").is_file()

    # sfm --dry-run：錄影模式、沒有 4 顆的標定 → 每台一次 feature_extractor，依時間配對
    assert main([*_g(qv_project), "run", "sfm", "--scene", SCENE, "--dry-run",
                 "--set", f"pipeline.colmap.bin={fake_colmap}"]) == 0
    sst = read_json(_newest(qv_project, "sfm") / "stats.json")
    assert sst["dry_run"] is True and sst["calibrated"] is False and sst["mode"] == "video"
    cmds = (_newest(qv_project, "sfm") / "commands.txt").read_text(encoding="utf-8").splitlines()
    assert sum(" feature_extractor " in c for c in cmds) == 4


def test_quad_video_calibrated(qv_project: ProjectPaths, tmp_path: Path, fake_colmap: Path) -> None:
    """B0397 的設定檔相符 → ingest 已標定；sfm 固定內參、錄影不用 rig（決定 1）。"""
    _write_quad_rig(qv_project, TILES)
    assert _ingest(qv_project, make_quad_video(tmp_path)) == 0
    ing = _newest(qv_project, "ingest")
    assert "設定檔已標定" not in _checks(ing) and read_json(ing / "stats.json")["calibrated"] is True
    assert main([*_g(qv_project), "run", "preprocess", "--scene", SCENE, *PRE]) == 0
    assert main([*_g(qv_project), "run", "sfm", "--scene", SCENE, "--dry-run", "--set", "params.sfm.use_rig=true",
                 "--set", f"pipeline.colmap.bin={fake_colmap}"]) == 0
    sfm = _newest(qv_project, "sfm")
    sst = read_json(sfm / "stats.json")
    assert sst["calibrated"] is True and sst["use_rig"] is False
    assert not any(" rig_configurator " in c for c in (sfm / "commands.txt").read_text(encoding="utf-8").splitlines())


def test_quad_video_two_sessions(qv_project: ProjectPaths, tmp_path: Path) -> None:
    """兩段錄影（M6d）：各自 ingest，preprocess 給兩個 --input-run；第 2 段晚 600 秒開始。"""
    runs = []
    for name, started in ((S1, "2026-12-19T16:17:21.000"), (S2, "2026-12-19T16:27:21.000")):
        assert _ingest(qv_project, make_quad_video(tmp_path / name, session=name, started=started)) == 0
        runs.append(_newest(qv_project, "ingest").name)
    ins = [x for r in runs for x in ("--input-run", r)]
    assert main([*_g(qv_project), "run", "preprocess", "--scene", SCENE, *ins, *PRE]) == 0
    st = read_json(_newest(qv_project, "preprocess") / "stats.json")
    assert [(d["session"], d["offset_s"]) for d in st["sessions"]] == [(S1, 0.0), (S2, 600.0)]
    assert st["n_quads_kept"] == 2 * KEPT and st["n_quads_before_t0"] == 2
    table = read_table(_newest(qv_project, "preprocess") / IMAGE_TABLE)
    assert len(table) == 8 * KEPT and sessions_of(table) == [S1, S2]
    assert all((r.session == S2) == (r.t_s >= 600.0) for r in table)
