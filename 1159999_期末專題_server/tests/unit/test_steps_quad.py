"""B0397 四鏡頭相機的照片（M9a）：ingest → preprocess → sfm --dry-run 以合成 session 端對端執行。

合成 session（Pi 專案 P5b 格式，docs/data_contracts.md 第 22 節）：
  4 組，每組一個 128×96 的 quad.jpg（品質 90、4:2:0，同 Pi）；每格 64×48，各格是不同底色 + 雜訊紋理，
  格的位置不是預設順序（RX0 在右下），顯示旋轉 4 格各不同。
  rig.yaml 是 conftest 的（USB、只有 cam0、2048×1536）→ 不算已標定，sfm 讓 COLMAP 自行估內參。
  M9b：test_quad_calibrated 換成 B0397 的設定檔（4 顆、格的大小、tiles 同 session）→ 已標定、sfm 使用 rig；
  tiles 不同時不算已標定。
各測試以參數做出不同的問題：缺 quad.jpg、大小不符、解析度不符、rect 超出畫面。所有輸出都在 tmp_path。

程式來源：
  ① pytest；OpenCV（cv2.imencode 產生合成 JPEG）；NumPy；PyYAML
  ③ 自行撰寫（2026-12-18，PLAN.md 第 5.23 節「M9a 細節」第 4 項；第 5.24 節「M9b 細節」第 6 項）；
     M9c（2026-12-19）：mode video 不再是「不支援」（錄影的測試在 test_steps_quad_video.py），
     本檔的常數與 _rect、_write_quad_rig 也給錄影的測試用
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml

from conftest import SCENE
from gs3d_pipeline.cli import main
from gs3d_pipeline.core.image_table import IMAGE_TABLE, read_table
from gs3d_pipeline.runtime.io import load_csv, read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps.ingest import MANIFEST_FIELDS, QUAD_MANIFEST_FIELDS
from gs3d_pipeline.steps.preprocess import FRAMES_FIELDS

SESSION = "20261218_100000"
QW, QH = 128, 96
TW, TH = 64, 48
TILES = {0: (1, 1), 1: (0, 0), 2: (1, 0), 3: (0, 1)}           # RX: (列, 行)
ROT = {0: 90, 1: 0, 2: 180, 3: 270}
COLORS = {0: (200, 60, 60), 1: (60, 200, 60), 2: (60, 60, 200), 3: (200, 200, 60)}   # BGR
GROUPS = [f"group_{i:05d}" for i in range(1, 5)]
FAST = ["--set", "params.preprocess.thumb_width=64", "--set", "params.ingest.contact_thumb_width=32"]
READBACK = {"ExposureTime": 8333, "AnalogueGain": 2.0, "ColourGains": [1.8, 2.1], "Lux": 120.0,
            "ColourTemperature": 4100}


def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def _rect(pos: tuple[int, int]) -> list[int]:
    r, c = pos
    return [c * TW, r * TH, TW, TH]


def _quad_image(rng: np.random.Generator, h: int = QH, w: int = QW) -> np.ndarray:
    img = np.zeros((h, w, 3), np.int16)
    for rx, pos in TILES.items():
        x, y, tw, th = _rect(pos)
        img[y:y + th, x:x + tw] = np.array(COLORS[rx], np.int16)
    img += rng.integers(-40, 41, img.shape, dtype=np.int16)      # 紋理：清晰度夠、每組不同（不算重複）
    return np.clip(img, 0, 255).astype(np.uint8)


def _jpeg(img: np.ndarray) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return buf.tobytes()


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _session_json(cameras: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {"created": "2026-12-18T10:00:00", "mode": "scene", "scene": SCENE, "session": SESSION,
            "profile": "object", "format_version": 2, "camera": "B0397",
            "quad": {"size": [QW, QH], "tile": [TW, TH], "bit_depth": 12, "frame_duration_us": 200000,
                     "expected_fps": 5.0, "jpeg_quality": 90,
                     "tiles": {str(k): list(v) for k, v in TILES.items()},
                     "display_rotation": {str(k): v for k, v in ROT.items()}},
            "cameras": cameras or [{"id": k, "name": f"RX{k}", "tile": list(v), "rect": _rect(v)}
                                   for k, v in TILES.items()],
            "controls": {"wanted": {"ExposureTime": 8333}, "readback": READBACK, "mismatch": []}}


def _make_session(base: Path) -> Path:
    src = base / "pi" / SCENE / SESSION
    src.mkdir(parents=True)
    _write_json(src / "session.json", _session_json())
    rng = np.random.default_rng(0)
    for i, g in enumerate(GROUPS, 1):
        data = _jpeg(_quad_image(rng))
        (src / g).mkdir()
        (src / g / "quad.jpg").write_bytes(data)
        _write_json(src / g / "group.json", {
            "group": g, "time": f"2026-12-18T10:00:{i:02d}",
            "frames": [{"cam": "quad", "file": "quad.jpg", "t_mono": 10.0 + i, "t_wall": 1000.0 + i,
                        "t_sensor": 20.0 + i, "bytes": len(data), "raw_mjpeg": False}],
            "controls_wanted": {"ExposureTime": 8333}, "controls_readback": READBACK,
            "throttled": 0, "temp_c": 55.0, "retake": False, "retake_reasons": []})
    _write_json(src / "session_summary.json", {"n_groups": len(GROUPS)})
    return src


def _newest(project: ProjectPaths, step: str) -> Path:
    return max(d for d in step_dir(project.runs_dir, step, SCENE).iterdir() if d.is_dir())


def _checks(run: Path) -> dict[str, dict[str, Any]]:
    return {c["name"]: c for c in read_json(run / "checks.json")["checks"]}


def _failed(run: Path) -> list[str]:
    return [n for n, c in _checks(run).items() if not c["ok"] and not c["warn_only"]]


def _ingest(project: ProjectPaths, src: Path) -> int:
    return main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(src), *FAST])


@pytest.fixture
def quad_src(project: ProjectPaths, tmp_path: Path) -> Path:
    return _make_session(tmp_path)


def test_quad_ingest(project: ProjectPaths, quad_src: Path) -> None:
    assert _ingest(project, quad_src) == 0
    run = _newest(project, "ingest")
    checks = _checks(run)
    assert read_json(run / "checks.json")["passed"] is True
    assert checks["4 格的位置（session.json 的 rect）"]["ok"] is True
    assert checks["4 格的位置（session.json 的 rect）"].get("required") is True
    assert not [n for n in checks if n.startswith("時間差") or n == "對焦讀回與標定相同"]     # 決定 3：不列
    assert checks["設定檔已標定"]["ok"] is False and checks["設定檔已標定"]["warn_only"] is True
    assert "是 USB 相機的標定，這個 session 是 B0397" in checks["設定檔已標定"]["detail"]   # 原因同 sfm（M9b）

    st = read_json(run / "stats.json")
    assert st["camera"] == "B0397" and st["image_size"] == [TW, TH] and st["cameras"] == [0, 1, 2, 3]
    assert (st["n_groups"], st["n_images"], st["n_groups_ok"], st["n_images_bad"]) == (4, 16, 4, 0)
    assert "skew_ms" not in st and st["calibrated"] is False and st["duplicates"] == []
    assert st["quad"]["size"] == [QW, QH] and st["quad"]["rects"]["cam0"] == [TW, TH, TW, TH]
    assert st["quad"]["display_rotation"] == {f"cam{k}": v for k, v in ROT.items()}
    sizes = [(quad_src / g / "quad.jpg").stat().st_size for g in GROUPS]
    assert st["total_mb"] == round(sum(sizes) / 1e6, 2)                       # 以檔案計，不是 4 倍
    assert st["mean_kb_per_image"] == round(sum(sizes) / 4 / 1024, 1)

    head = (run / "manifest.csv").read_bytes().split(b"\r\n", 1)[0]
    assert head == b"\xef\xbb\xbf" + ",".join(QUAD_MANIFEST_FIELDS).encode()
    assert [*MANIFEST_FIELDS, "crop"] == QUAD_MANIFEST_FIELDS
    rows = load_csv(run / "manifest.csv")
    assert len(rows) == 16 and {r["status"] for r in rows} == {"ok"}
    for r in rows:
        assert r["file"] == f"{r['group']}/quad.jpg" and r["skew_ms"] == "" and r["focus_readback"] == ""
        assert r["crop"] == ",".join(map(str, _rect(TILES[int(r["cam"])])))
        assert (r["width"], r["height"]) == (str(QW), str(QH))
    groups = load_csv(run / "groups.csv")
    assert [g["group"] for g in groups] == GROUPS and "skew_ms" not in groups[0]
    assert (groups[0]["exposure_us"], groups[0]["analogue_gain"], groups[0]["colour_gains"]) == ("8333", "2.0",
                                                                                                "1.8 2.1")
    # 縮圖總覽：1 列 4 組，每組 4 格 32×32（格的轉正與位置由 test_core_quad 逐像素檢查；這裡的組名文字會蓋過格的中央）
    sheet = cv2.imread(str(run / "contact_sheet_p01.jpg"))
    assert st["contact_sheets"] == ["contact_sheet_p01.jpg"] and sheet.shape == (32, 4 * 4 * 32, 3)


def test_quad_preprocess_then_sfm_dry_run(project: ProjectPaths, quad_src: Path, fake_colmap: Path) -> None:
    assert _ingest(project, quad_src) == 0
    assert main([*_g(project), "run", "preprocess", "--scene", SCENE, *FAST]) == 0
    pre = _newest(project, "preprocess")
    st = read_json(pre / "stats.json")
    assert st["camera"] == "B0397" and st["image_size"] == [TW, TH]
    assert (st["n_groups"], st["n_kept"], st["n_images_kept"]) == (4, 4, 16) and st["kept_groups"] == GROUPS
    tj = st["tile_jpeg"]
    assert (tj["quality"], tj["sampling"], tj["n"]) == (100, "4:4:4", 16)
    assert tj["psnr_db"]["min"] >= 40.0 and tj["psnr_db"]["mean"] >= tj["psnr_db"]["min"]
    head = (pre / "frames.csv").read_bytes().split(b"\r\n", 1)[0]
    assert head == b"\xef\xbb\xbf" + ",".join(FRAMES_FIELDS).encode()
    assert {r["cam"] for r in load_csv(pre / "frames.csv")} == {"0", "1", "2", "3"}

    for g in GROUPS:
        src = cv2.imdecode(np.fromfile(str(quad_src / g / "quad.jpg"), np.uint8), cv2.IMREAD_COLOR)
        for rx, pos in TILES.items():
            p = pre / "images" / f"cam{rx}" / f"{g}.jpg"
            tile = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
            x, y, w, h = _rect(pos)
            ref = src[y:y + h, x:x + w]
            assert tile.shape == (TH, TW, 3)                                    # 不轉正
            assert not p.samefile(quad_src / g / "quad.jpg")
            mse = float(np.mean((tile.astype(np.float64) - ref.astype(np.float64)) ** 2))
            assert mse == 0 or 10 * math.log10(255 ** 2 / mse) >= 40.0, (g, rx)
            assert np.abs(tile.reshape(-1, 3).mean(axis=0) - np.array(COLORS[rx])).max() < 12, (g, rx)

    table = read_table(pre / IMAGE_TABLE)
    assert [r.file for r in table] == [f"cam{c}/{g}.jpg" for c in (0, 1, 2, 3) for g in GROUPS]
    assert {r.cam for r in table} == {0, 1, 2, 3} and table[0].t_s == 0.0

    # sfm --dry-run：沒有 4 顆的標定 → COLMAP 自行估內參，每台一次 feature_extractor
    assert main([*_g(project), "run", "sfm", "--scene", SCENE, "--dry-run",
                 "--set", f"pipeline.colmap.bin={fake_colmap}"]) == 0
    sfm = _newest(project, "sfm")
    sst = read_json(sfm / "stats.json")
    assert sst["dry_run"] is True and sst["calibrated"] is False
    cmds = (sfm / "commands.txt").read_text(encoding="utf-8").splitlines()
    assert sum(" feature_extractor " in c for c in cmds) == 4
    assert (sfm / "image_list_cam3.txt").read_text(encoding="utf-8").splitlines() == [f"cam3/{g}.jpg" for g in GROUPS]


def _write_quad_rig(project: ProjectPaths, tiles: dict[int, tuple[int, int]]) -> None:
    """B0397 的 rig.yaml（M9b，Pi P5c 的格式）：4 顆、解析度 = 格的大小、cam_b 的外參是它和 cam0 那一對的。"""
    params = [60.0, 60.0, TW / 2, TH / 2, *([0.0] * 8)]
    t = {0: [0.0, 0.0, 0.0], 1: [0.1, 0.0, 0.0], 2: [0.0, 0.1, 0.0], 3: [0.1, 0.1, 0.0]}
    eye = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    prof = {"calibrated": "2026-12-18T12:00:00", "camera": "B0397", "image_size": [TW, TH],
            "tiles": {k: list(v) for k, v in tiles.items()},
            "cameras": {c: {"model": "FULL_OPENCV", "params": params, "image_size": [TW, TH],
                            "cam_from_rig": {"R": eye, "t": t[c]}} for c in TILES},
            "baseline_measured_mm": {1: 100.0, 2: 100.0, 3: None}, "passed": True}
    (project.config_dir / "rig.yaml").write_text(yaml.safe_dump({"profiles": {"object": prof}}), encoding="utf-8")


def test_quad_calibrated(project: ProjectPaths, quad_src: Path, fake_colmap: Path) -> None:
    """M9b：B0397 的設定檔相符 → ingest 已標定、sfm 固定內參並使用 rig（4 個 sensor）；tiles 不同 → 不用標定。"""
    _write_quad_rig(project, TILES)
    assert _ingest(project, quad_src) == 0
    run = _newest(project, "ingest")
    checks = _checks(run)
    assert "設定檔已標定" not in checks and checks["解析度與標定相同"]["ok"] is True
    st = read_json(run / "stats.json")
    assert st["calibrated"] is True and st["quad"]["tiles"] == {str(k): list(v) for k, v in TILES.items()}
    assert main([*_g(project), "run", "preprocess", "--scene", SCENE, *FAST]) == 0
    assert read_json(_newest(project, "preprocess") / "stats.json")["tiles"] == st["quad"]["tiles"]
    assert main([*_g(project), "run", "sfm", "--scene", SCENE, "--dry-run", "--set", "params.sfm.use_rig=true",
                 "--set", f"pipeline.colmap.bin={fake_colmap}"]) == 0
    sst = read_json(_newest(project, "sfm") / "stats.json")
    assert sst["calibrated"] is True and sst["use_rig"] is True
    assert sum(" rig_configurator " in c for c in
               (_newest(project, "sfm") / "commands.txt").read_text(encoding="utf-8").splitlines()) == 1

    _write_quad_rig(project, {0: (0, 0), 1: (0, 1), 2: (1, 0), 3: (1, 1)})          # 和 session 的 TILES 不同
    assert _ingest(project, quad_src) == 0
    c = _checks(_newest(project, "ingest"))["設定檔已標定"]
    assert c["ok"] is False and c["warn_only"] is True and "4 格的位置" in c["detail"]


def _break(src: Path, kind: str) -> None:
    g = src / "group_00002"
    if kind == "missing":
        (g / "quad.jpg").unlink()
    elif kind == "bytes":
        gj = read_json(g / "group.json")
        gj["frames"][0]["bytes"] += 1
        _write_json(g / "group.json", gj)
    elif kind == "resolution":
        data = _jpeg(_quad_image(np.random.default_rng(9), h=QH - 16))
        (g / "quad.jpg").unlink()
        (g / "quad.jpg").write_bytes(data)
        gj = read_json(g / "group.json")
        gj["frames"][0]["bytes"] = len(data)
        _write_json(g / "group.json", gj)
    elif kind == "rect":
        s = read_json(src / "session.json")
        s["cameras"][3]["rect"] = [100, 0, TW, TH]
        _write_json(src / "session.json", s)


@pytest.mark.parametrize(("kind", "failed", "text"), [
    ("missing", "每組都有所有相機的影像與 group.json", "缺少影像 4 張、不完整的組 1"),
    ("bytes", "影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度）", "≠ group.json 記錄"),
    ("resolution", "影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度）", f"≠ session quad.size {QW}x{QH}"),
    ("rect", "4 格的位置（session.json 的 rect）", f"超出畫面 {QW}x{QH}"),
])
def test_quad_ingest_problems(project: ProjectPaths, quad_src: Path, kind: str, failed: str, text: str) -> None:
    _break(quad_src, kind)
    assert _ingest(project, quad_src) == 2
    run = _newest(project, "ingest")
    assert _failed(run) == [failed]
    assert text in _checks(run)[failed]["detail"]


def test_quad_unsupported_format_version(project: ProjectPaths, quad_src: Path) -> None:
    # M9c（2026-12-19）：B0397 的錄影（mode video）已支援，見 test_steps_quad_video.py；這裡只剩未知的格式版本
    s = read_json(quad_src / "session.json")
    s["format_version"] = 3
    _write_json(quad_src / "session.json", s)
    assert _ingest(project, quad_src) == 1
    man = read_json(_newest(project, "ingest") / "manifest.json")
    assert man["status"] == "error" and "format_version" in man["error"]


def test_quad_session_missing_layout_fields(project: ProjectPaths, quad_src: Path) -> None:
    s = read_json(quad_src / "session.json")
    del s["quad"]["size"]
    _write_json(quad_src / "session.json", s)
    assert _ingest(project, quad_src) == 1
    assert "quad / cameras" in read_json(_newest(project, "ingest") / "manifest.json")["error"]
