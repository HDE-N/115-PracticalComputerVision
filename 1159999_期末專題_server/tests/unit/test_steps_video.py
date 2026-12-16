"""錄影模式（M6a）：ingest、preprocess 以合成的錄影 session 端對端執行；sfm --dry-run 的錄影配對（M6b）。

合成錄影 session（Pi 專案 P3 格式，../1159999_期末專題_pi/PLAN.md 第 8.3 節）：
  2 台相機 × 2 個片段 × 每段 60 張（30 fps、2 秒），64×48 雜訊 JPEG（結尾補 0，同 UVC MJPEG）；
  影格 30–37（t = 1.000–1.233 秒，整個 0.25 秒小窗）是均勻灰色 → 模糊，不保留。
  → 每台 16 個小窗，保留 15 張。
各測試以參數做出不同的問題：掉幀、fps 太低、時間戳不遞增、JPEG 損壞、SHA256SUMS 不符、片段沒有正常結束、片段之間的空檔。

單元測試一律用 CPU 解碼（把 pick_device 換成回傳 cpu）；GPU 與 CPU 結果一致另由 tests/gpu/test_jpeg_gpu.py 檢查。
所有輸出都在 tmp_path。

程式來源：
  ① pytest；OpenCV（cv2.imencode 產生合成 JPEG）；NumPy；Python 標準函式庫 hashlib
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節「測試」）；
     M6d（2026-12-15）：兩段錄影合併（位移、各段各自挑影格、不跨段的配對、合併前檢查）
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest
from test_steps_front import RIG2, H, W  # 同資料夾的測試：2 台相機、64×48 的 rig.yaml

from conftest import SCENE, write_yaml
from gs3d_pipeline.cli import main
from gs3d_pipeline.core.image_table import IMAGE_TABLE, INPUT_TABLE, read_table, sessions_of
from gs3d_pipeline.core.rig import time_pairs
from gs3d_pipeline.runtime.io import load_csv, read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import read_latest
from gs3d_pipeline.steps import ingest_video, preprocess_video
from gs3d_pipeline.steps.ingest_video import SEGMENT_FIELDS, VIDEO_MANIFEST_FIELDS
from gs3d_pipeline.steps.preprocess_video import VIDEO_FRAMES_FIELDS, image_name

SESSION_V = "20261213_100000"
T_NS = 1e9 / 30
T0 = 1_000_000_000_000
PER_SEG = 60
GRAY_K = range(30, 38)                       # 整個 1.00–1.25 秒的小窗是均勻灰色
KEPT_PER_CAM = 15                            # 2 段 × 8 個小窗 − 1 個模糊的小窗
FAST = ["--set", "params.preprocess.thumb_width=64", "--set", "params.ingest.contact_thumb_width=32"]
PRE = [*FAST, "--set", "params.preprocess.video.min_kept_per_cam=10"]


def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _jpeg(img: np.ndarray, pad: int = 16) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    assert ok
    return buf.tobytes() + b"\x00" * pad


def _break_eoi(data: bytes) -> bytes:
    k = data.rfind(b"\xff\xd9")
    return data[:k] + b"\x00\x00" + data[k + 2:]


def make_video_session(base: Path, *, n_seg: int = 2, period_ns: float = T_NS, skip: frozenset[int] = frozenset(),
                       corrupt: tuple[int, int, int] | None = None, swap: int | None = None,
                       unfinished_last: bool = False, bad_sums: bool = False, session: str = SESSION_V,
                       started: str | None = None, focus: int = 150) -> Path:
    """合成錄影 session（見模組說明）。k 是全域影格序號：片段 s 是 (s−1)×60 … s×60−1。

    skip：不寫的影格（掉幀）；corrupt =（片段, 相機, k）：拿掉 EOI；swap：片段 1 cam0 的第 swap 與 swap+1 張時間戳對調。
    session、started（session_summary.json 的開始時間）、focus（對焦讀回值）：多段錄影的測試用（M6d）。
    """
    src = base / "pi" / SCENE / session
    src.mkdir(parents=True)
    _write_json(src / "session.json", {
        "mode": "video", "scene": SCENE, "session": session, "profile": "object", "t0_ns": T0, "segment_s": 2,
        "clock": "v4l2_buffer", "clock_check": {"cam0": {"ok": True}, "cam1": {"ok": True}},
        "stream": {"width": W, "height": H, "fps": 30},
        "cameras": [{"id": c, "name": f"cam{c}", "device": f"/dev/v4l/by-path/cam{c}", "opened_size": [W, H]}
                    for c in (0, 1)],
        "controls": {f"cam{c}": {"readback": {"focus_absolute": focus}} for c in (0, 1)}})
    rng = np.random.default_rng(0)
    for s in range(1, n_seg + 1):
        seg = src / f"seg_{s:04d}"
        seg.mkdir()
        counts = {}
        for c in (0, 1):
            ks = [k for k in range((s - 1) * PER_SEG, s * PER_SEG) if k not in skip]
            ts = [T0 + round(k * period_ns) + 1_000_000 * c for k in ks]       # cam1 晚 1 ms
            if swap is not None and s == 1 and c == 0:
                ts[swap], ts[swap + 1] = ts[swap + 1], ts[swap]
            blob = bytearray()
            rows = ["frame,t_ns,t_read_ns,offset,bytes"]
            for i, (k, t) in enumerate(zip(ks, ts, strict=True)):
                img = (np.full((H, W, 3), 128, np.uint8) if k in GRAY_K
                       else rng.integers(0, 256, (H, W, 3), dtype=np.uint8))
                data = _jpeg(img)
                if corrupt == (s, c, k):
                    data = _break_eoi(data)
                rows.append(f"{i},{t},{t + 2_000_000},{len(blob)},{len(data)}")
                blob += data
            (seg / f"cam{c}.mjpeg").write_bytes(bytes(blob))
            (seg / f"cam{c}.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
            counts[f"cam{c}"] = {"frames": len(ks)}
        if unfinished_last and s == n_seg:
            continue                                  # 停電：沒有 segment.json、SHA256SUMS
        _write_json(seg / "segment.json", {"segment": s, "ended": "segment_s", "cameras": counts,
                                           "throttled_seen_hex": "0x0", "undervoltage_checks": []})
        names = ["cam0.mjpeg", "cam0.csv", "cam1.mjpeg", "cam1.csv", "segment.json"]
        lines = [f"{hashlib.sha256((seg / n).read_bytes()).hexdigest()}  {n}" for n in names]
        if bad_sums and s == 1:
            lines[0] = "0" * 64 + "  cam0.mjpeg"
        (seg / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write_json(src / "session_summary.json", {"segments": n_seg, **({"started": started} if started else {})})
    return src


@pytest.fixture
def video_project(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> ProjectPaths:
    """2 台相機的 rig.yaml；解碼一律用 CPU。"""
    write_yaml(project.root / "configs" / "rig.yaml", RIG2)
    for mod in (ingest_video, preprocess_video):
        monkeypatch.setattr(mod, "pick_device", lambda prefer_gpu=True: "cpu")
    return project


def _newest(project: ProjectPaths, step: str) -> Path:
    return max(d for d in step_dir(project.runs_dir, step, SCENE).iterdir() if d.is_dir())


def _checks(run: Path) -> dict[str, dict]:
    return {c["name"]: c for c in read_json(run / "checks.json")["checks"]}


def _failed(run: Path) -> list[str]:
    return [n for n, c in _checks(run).items() if not c["ok"] and not c["warn_only"]]


def _warned(run: Path) -> list[str]:
    return [n for n, c in _checks(run).items() if not c["ok"] and c["warn_only"]]


def _ingest(project: ProjectPaths, src: Path) -> int:
    return main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(src), *FAST])


# ---------------------------------------------------------------- ingest
def test_ingest_video_ok(video_project: ProjectPaths, tmp_path: Path) -> None:
    src = make_video_session(tmp_path)
    assert _ingest(video_project, src) == 0
    run = _newest(video_project, "ingest")
    assert read_latest(run.parent) == run.name and _failed(run) == [] and _warned(run) == []
    st = read_json(run / "stats.json")
    assert st["mode"] == "video" and st["raw_dir"] == f"data/raw/{SCENE}/{SESSION_V}"
    assert (st["n_segments"], st["n_frames"], st["n_frames_bad"]) == (2, 4 * PER_SEG, 0)
    assert st["segments"] == ["seg_0001", "seg_0002"] and st["gaps"] == [] and st["unfinished_segments"] == []
    assert st["overlap_ratio"] == pytest.approx(1.0, abs=0.01)
    assert st["duration_s"] == pytest.approx((2 * PER_SEG - 1) / 30 + 0.001, abs=1e-3)
    for c in (0, 1):
        pc = st["per_cam"][f"cam{c}"]
        assert pc["frames"] == 2 * PER_SEG and pc["drops"] == 0 and pc["fps_mean"] == pytest.approx(30.0, rel=1e-3)
    assert st["decode"] == {"checked": True, "device": "cpu", "cpu_retry": 0}
    assert st["sha256sums"]["segments_with_sums"] == 2 and st["sha256sums"]["mismatch"] == []
    assert st["pad_bytes_max"] == 16 and st["calibrated"] is True and st["focus_mismatch"] == []
    man = load_csv(run / "manifest.csv")
    assert list(man[0]) == VIDEO_MANIFEST_FIELDS and len(man) == 4 * PER_SEG
    assert all(m["status"] == "ok" for m in man)
    assert man[0]["segment"] == "seg_0001" and float(man[0]["t_s"]) == 0.0
    segs = load_csv(run / "segments.csv")
    assert list(segs[0]) == SEGMENT_FIELDS and len(segs) == 4
    assert all(float(r["fps"]) == pytest.approx(30.0, rel=1e-3) and r["drops"] == "0" for r in segs)
    seg2 = [r for r in segs if r["name"] == "seg_0002"]
    assert all(float(r["gap_from_prev_ms"]) == pytest.approx(33.3, abs=0.1) for r in seg2)   # 相鄰片段接續計算
    assert (run / "contact_sheet_p01.jpg").is_file()
    raw = video_project.workspace / st["raw_dir"]
    assert (raw / "seg_0002" / "cam1.mjpeg").read_bytes() == (src / "seg_0002" / "cam1.mjpeg").read_bytes()


@pytest.mark.parametrize(("kw", "failed"), [
    ({"skip": frozenset({10, 11, 40})}, "掉幀"),                     # 每台 3 / 120 = 2.5% > 1%
    ({"period_ns": 1e9 / 22}, "fps"),                                  # 22 fps < 24（間隔 < 1.5 T，不算掉幀）
    ({"swap": 5}, "時間戳遞增"),
    ({"corrupt": (2, 1, 70)}, "影像檔案完整"),
    ({"bad_sums": True}, "SHA256SUMS"),
])
def test_ingest_video_fails(video_project: ProjectPaths, tmp_path: Path, kw: dict, failed: str) -> None:
    src = make_video_session(tmp_path, **kw)
    assert _ingest(video_project, src) == 2
    run = _newest(video_project, "ingest")
    assert read_latest(run.parent) is None
    names = _failed(run)
    assert any(failed in n for n in names), names
    if "corrupt" in kw:
        st = read_json(run / "stats.json")
        bad = [m for m in load_csv(run / "manifest.csv") if m["status"] == "bad"]
        assert st["n_frames_bad"] == 1 and len(bad) == 1 and bad[0]["segment"] == "seg_0002"
        assert bad[0]["cam"] == "1" and "EOI" in bad[0]["reason"]


def test_ingest_video_warnings_only(video_project: ProjectPaths, tmp_path: Path) -> None:
    """最後一段沒有正常結束、中間的片段被刪除：只警告，仍然通過。"""
    src = make_video_session(tmp_path, n_seg=3, unfinished_last=True)
    shutil.rmtree(src / "seg_0002")
    assert _ingest(video_project, src) == 0
    run = _newest(video_project, "ingest")
    warned = _warned(run)
    assert any("正常結束" in n for n in warned) and any("空檔" in n for n in warned)
    st = read_json(run / "stats.json")
    assert st["unfinished_segments"] == ["seg_0003"] and st["segments"] == ["seg_0001", "seg_0003"]
    assert [g["before"] for g in st["gaps"]] == ["seg_0003", "seg_0003"]
    assert all(g["gap_s"] == pytest.approx(2.0 + 1 / 30, abs=1e-3) for g in st["gaps"])


# ---------------------------------------------------------------- preprocess
def test_preprocess_video_selects_frames(video_project: ProjectPaths, tmp_path: Path) -> None:
    assert _ingest(video_project, make_video_session(tmp_path)) == 0
    assert main([*_g(video_project), "run", "preprocess", "--scene", SCENE, *PRE]) == 0
    pre = _newest(video_project, "preprocess")
    assert read_latest(pre.parent) == pre.name
    st = read_json(pre / "stats.json")
    assert st["mode"] == "video" and st["raw_dir"] == f"data/raw/{SCENE}/{SESSION_V}"
    assert st["n_frames"] == 4 * PER_SEG and st["n_kept"] == 2 * KEPT_PER_CAM
    assert st["n_kept_per_cam"] == {"cam0": KEPT_PER_CAM, "cam1": KEPT_PER_CAM}
    assert st["rejected"]["blurry"] == 2 and st["rejected"]["decode"] == 0 and st["rejected"]["same"] == 0
    assert st["rejected"]["window"] == 4 * PER_SEG - 2 * KEPT_PER_CAM - 2
    assert st["measure"] == {"device": "cpu", "cpu_retry": 0, "n_decode_failed": 0}
    assert st["window_s"] == {"cam0": 0.25, "cam1": 0.25}
    # 單段也有 sessions（一筆，位移 0；M6d），沒有 input_runs
    assert [(d["session"], d["offset_s"], d["n_frames"]) for d in st["sessions"]] == [(SESSION_V, 0.0, 4 * PER_SEG)]
    assert "input_runs" not in st
    # 灰色小窗（1.00–1.25 秒）沒有保留影格；最長的空檔約 0.5 秒（< 5 秒，不警告）
    assert _failed(pre) == [] and _warned(pre) == []
    table = read_table(pre / IMAGE_TABLE)
    assert len(table) == 2 * KEPT_PER_CAM
    for r in table:
        assert r.t_s is not None and not 1.0 <= r.t_s < 1.25 and r.group is None and r.session == SESSION_V
        assert r.segment in (1, 2) and r.frame is not None
        assert r.file == f"cam{r.cam}/{image_name(r.t_s)}"
        assert (r.segment == 1) == (r.t_s < 2.0)
        img = cv2.imread(str(pre / "images" / r.file))
        assert img is not None and img.shape[:2] == (H, W)
    frames = load_csv(pre / "frames.csv")
    assert list(frames[0]) == VIDEO_FRAMES_FIELDS and len(frames) == 4 * PER_SEG
    gray = [f for f in frames if f["cam"] == "0" and f["reason"].startswith("模糊")]
    assert len(gray) == 1 and 1.0 <= float(gray[0]["t_s"]) < 1.25
    assert (pre / "timeline.jpg").is_file()
    # 影像是從 .mjpeg 原樣切出的 bytes（含結尾補的 0），不重新壓縮
    kept0 = next(f for f in frames if f["keep"] == "True" and f["cam"] == "0")
    man = {(m["segment"], m["cam"], m["frame"]): m for m in load_csv(_newest(video_project, "ingest") / "manifest.csv")}
    m = man[(kept0["segment"], "0", kept0["frame"])]
    raw = video_project.workspace / st["raw_dir"] / kept0["segment"] / "cam0.mjpeg"
    with open(raw, "rb") as f:
        f.seek(int(m["offset"]))
        assert (pre / "images" / kept0["file"]).read_bytes() == f.read(int(m["bytes"]))


def test_preprocess_video_min_kept_fails(video_project: ProjectPaths, tmp_path: Path) -> None:
    assert _ingest(video_project, make_video_session(tmp_path)) == 0
    assert main([*_g(video_project), "run", "preprocess", "--scene", SCENE, *FAST]) == 2   # 預設每台 ≥ 200 張
    pre = _newest(video_project, "preprocess")
    assert any("每台保留" in n for n in _failed(pre)) and read_latest(pre.parent) is None


def test_preprocess_video_cap_grows_window(video_project: ProjectPaths, tmp_path: Path) -> None:
    assert _ingest(video_project, make_video_session(tmp_path)) == 0
    assert main([*_g(video_project), "run", "preprocess", "--scene", SCENE, *PRE,
                 "--set", "params.preprocess.video.max_per_cam=12", "--set",
                 "params.preprocess.video.min_kept_per_cam=5"]) == 0
    st = read_json(_newest(video_project, "preprocess") / "stats.json")
    assert all(v <= 12 for v in st["n_kept_per_cam"].values())
    assert all(w > 0.25 for w in st["window_s"].values())


def test_sfm_video_dry_run(video_project: ProjectPaths, tmp_path: Path, fake_colmap: Path) -> None:
    """錄影的 sfm（M6b）：影像少時 exhaustive；超過 exhaustive_max_images 時依時間配對 + 詞彙樹迴路偵測。"""
    assert _ingest(video_project, make_video_session(tmp_path)) == 0
    assert main([*_g(video_project), "run", "preprocess", "--scene", SCENE, *PRE]) == 0
    pre = _newest(video_project, "preprocess")
    colmap = ["--set", f"pipeline.colmap.bin={fake_colmap}"]
    assert main([*_g(video_project), "run", "sfm", "--scene", SCENE, "--dry-run", *colmap,
                 "--set", "params.sfm.use_rig=true"]) == 0
    run = _newest(video_project, "sfm")
    st = read_json(run / "stats.json")
    assert st["mode"] == "video" and st["matcher"] == "exhaustive" and st["use_rig"] is False   # 錄影不用 rig
    assert read_table(run / INPUT_TABLE) == read_table(pre / IMAGE_TABLE)
    assert not (run / "match_pairs.txt").exists()

    assert main([*_g(video_project), "run", "sfm", "--scene", SCENE, "--dry-run", *colmap,
                 "--set", "pipeline.colmap.exhaustive_max_images=10"]) == 0
    run = _newest(video_project, "sfm")
    st = read_json(run / "stats.json")
    assert st["matcher"] == "sequential"
    table = read_table(pre / IMAGE_TABLE)
    expect = time_pairs([(r.file, r.cam, float(r.t_s or 0)) for r in table], 10, 1.0)
    lines = (run / "match_pairs.txt").read_text(encoding="utf-8").splitlines()
    assert lines == [f"{a} {b}" for a, b in expect] and st["n_match_pairs"] == len(expect)
    assert any(a.startswith("cam0") and b.startswith("cam1") for a, b in expect)      # 有跨相機的對
    cmds = {c[1]: c for c in st["commands"]}
    vt = cmds["vocab_tree_matcher"]
    assert vt[vt.index("--VocabTreeMatching.vocab_tree_path") + 1].startswith("https://github.com/colmap/")
    assert "matches_importer" in cmds and "exhaustive_matcher" not in cmds
    # 每張影像在同一台相機至少配到前後的影格（2 張以上的相機）
    names = {n for p in expect for n in p}
    assert names == {r.file for r in table}


# ---------------------------------------------------------------- 多段錄影（M6d）
S1, S2 = "20261213_100000", "20261213_100100"


def _two_sessions(project: ProjectPaths, tmp_path: Path, *, names: tuple[str, str] = (S1, S2),
                  started2: str = "2026-12-13T10:01:00.500", focus2: int = 150) -> tuple[str, str]:
    """兩段錄影各 ingest 一次 →（第 1 段、第 2 段的 ingest run 名稱）。預設第 2 段比第 1 段晚 60.5 秒開始。"""
    a = make_video_session(tmp_path, session=names[0], started="2026-12-13T10:00:00.000")
    b = make_video_session(tmp_path, session=names[1], started=started2, focus=focus2)
    assert _ingest(project, a) == 0
    r1 = _newest(project, "ingest").name
    # 對焦與標定不同時 ingest 預設不通過（require_calib_match）；這裡要測的是 preprocess 合併前的檢查
    loose = [] if focus2 == 150 else ["--set", "params.ingest.require_calib_match=false"]
    assert main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(b), *FAST, *loose]) == 0
    r2 = _newest(project, "ingest").name
    assert r1 != r2
    return r1, r2


def _pre_multi(project: ProjectPaths, *runs: str, extra: tuple[str, ...] = ()) -> int:
    ins = [x for r in runs for x in ("--input-run", r)]
    return main([*_g(project), "run", "preprocess", "--scene", SCENE, *ins, *PRE, *extra])


def test_preprocess_two_sessions_merge(video_project: ProjectPaths, tmp_path: Path, fake_colmap: Path) -> None:
    r1, r2 = _two_sessions(video_project, tmp_path)
    assert _pre_multi(video_project, r2, r1) == 0                 # 順序與 --input-run 無關：依開始時間
    pre = _newest(video_project, "preprocess")
    st = read_json(pre / "stats.json")
    assert st["input_run"] == r1 and st["input_runs"] == [r1, r2]
    assert [(d["session"], d["input_run"], d["offset_s"]) for d in st["sessions"]] == [(S1, r1, 0.0), (S2, r2, 60.5)]
    assert all(d["n_frames"] == 4 * PER_SEG and d["n_kept_per_cam"] == {"cam0": KEPT_PER_CAM, "cam1": KEPT_PER_CAM}
               for d in st["sessions"])
    assert st["n_frames"] == 8 * PER_SEG
    assert st["n_kept_per_cam"] == {"cam0": 2 * KEPT_PER_CAM, "cam1": 2 * KEPT_PER_CAM}
    assert st["rejected"]["blurry"] == 4 and _failed(pre) == []
    # 段與段之間沒有錄影：不算時間覆蓋的空檔
    assert all(v["gap_s"] < 5.0 for v in st["longest_gap_s"].values())
    table = read_table(pre / IMAGE_TABLE)
    assert len(table) == 4 * KEPT_PER_CAM and sessions_of(table) == [S1, S2]
    for r in table:
        assert r.t_s is not None and r.file == f"cam{r.cam}/{image_name(r.t_s)}"
        assert (r.session == S2) == (r.t_s >= 60.5) and r.t_s < 60.5 + 4.0
        assert (pre / "images" / r.file).is_file()
    frames = load_csv(pre / "frames.csv")
    assert list(frames[0]) == VIDEO_FRAMES_FIELDS and len(frames) == 8 * PER_SEG
    assert {f["session"] for f in frames} == {S1, S2}
    assert (pre / "timeline.jpg").is_file()
    man = read_json(pre / "manifest.json")["upstream"]["ingest"]
    assert man["run"] == f"{r2},{r1}" and [d["run"] for d in man["runs"]] == [r2, r1]

    # sfm：依時間配對不跨段；stats 的 sessions 帶 preprocess 的位移
    colmap = ["--set", f"pipeline.colmap.bin={fake_colmap}"]
    assert main([*_g(video_project), "run", "sfm", "--scene", SCENE, "--dry-run", *colmap,
                 "--set", "pipeline.colmap.exhaustive_max_images=10"]) == 0
    run = _newest(video_project, "sfm")
    sst = read_json(run / "stats.json")
    assert [(d["session"], d["n_images"], d["offset_s"]) for d in sst["sessions"]] == \
        [(S1, 2 * KEPT_PER_CAM, 0.0), (S2, 2 * KEPT_PER_CAM, 60.5)]
    sess = {r.file: r.session for r in table}
    lines = (run / "match_pairs.txt").read_text(encoding="utf-8").splitlines()
    pairs = [tuple(x.split()) for x in lines]
    assert pairs and all(sess[a] == sess[b] for a, b in pairs)
    assert pairs == time_pairs([(r.file, r.cam, float(r.t_s or 0)) for r in table], 10, 1.0, sessions=sess)


def test_preprocess_two_sessions_rejected(video_project: ProjectPaths, tmp_path: Path) -> None:
    """合併前檢查：同一個 run 兩次、時間重疊、對焦不同、其他步驟給多個 --input-run → 結束碼 1。"""
    r1, r2 = _two_sessions(video_project, tmp_path / "ok")
    assert _pre_multi(video_project, r1, r1) == 1
    assert main([*_g(video_project), "run", "sfm", "--scene", SCENE, "--input-run", "a", "--input-run", "b"]) == 1

    def errors() -> str:
        return str(read_json(_newest(video_project, "preprocess") / "manifest.json").get("error"))

    # 第 2 段只晚 1 秒開始：4 秒的錄影重疊
    r1, r2 = _two_sessions(video_project, tmp_path / "overlap", names=("20261213_110000", "20261213_110001"),
                           started2="2026-12-13T10:00:01.000")
    assert _pre_multi(video_project, r1, r2) == 1 and "重疊" in errors()
    # 對焦讀回值不同（內參不同）
    r1, r2 = _two_sessions(video_project, tmp_path / "focus", names=("20261213_120000", "20261213_120100"),
                           focus2=160)
    assert _pre_multi(video_project, r1, r2) == 1 and "對焦" in errors()
