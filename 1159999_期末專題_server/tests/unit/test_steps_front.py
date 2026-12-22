"""前段步驟（ingest → preprocess → sfm --dry-run；align）以合成資料端對端執行（M2）。

合成 session：10 組 × 2 台相機的 64×48 雜訊 JPEG（結尾補 0，同 Pi 的 MJPEG 填充）；
group_00004 是均勻灰色（模糊）、group_00007 與 group_00006 完全相同（重複按到）→ preprocess 保留 8/10 組。
COLMAP 用 conftest 的假執行檔（只回應 -h），所以 sfm 只測 --dry-run；align 用合成的 sfm run（align.mode: none）。
所有輸出都在 tmp_path。

程式來源：
  ① pytest；OpenCV（cv2.imencode 產生合成 JPEG）；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import json
import shlex
from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import SCENE, write_yaml
from gs3d_pipeline.cli import main
from gs3d_pipeline.core.colmap_model import Camera, Image, Model, Point3D, read_model_bin, write_model
from gs3d_pipeline.core.image_table import IMAGE_TABLE, read_table
from gs3d_pipeline.runtime.io import load_csv, read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import read_latest, set_latest
from gs3d_pipeline.steps.ingest import MANIFEST_FIELDS
from gs3d_pipeline.steps.preprocess import FRAMES_FIELDS
from gs3d_pipeline.steps.sfm import INPUT_TABLE

W, H = 64, 48
N_GROUPS = 10
SESSION = "20261212_100000"
BLUR, DUP = "group_00004", "group_00007"
KEPT = [f"group_{i:05d}" for i in (1, 2, 3, 5, 6, 8, 9, 10)]
FAST = ["--set", "params.preprocess.thumb_width=64", "--set", "params.ingest.contact_thumb_width=32"]
EYE = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
RIG2 = {
    "profiles": {
        "object": {
            "image_size": [W, H],
            "baseline_measured_mm": 340.0,
            "cameras": {
                c: {"model": "FULL_OPENCV", "params": [60.0, 60.0, 32.0, 24.0, *([0.0] * 8)], "image_size": [W, H],
                    "focus_absolute": 150, "cam_from_rig": {"R": EYE, "t": [-0.34 * c, 0.0, 0.0]}}
                for c in (0, 1)
            },
        }
    }
}


def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def _jpeg(img: np.ndarray, pad: int = 0) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    assert ok
    return buf.tobytes() + b"\x00" * pad


def _write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _make_session(base: Path) -> Path:
    """Pi 下載的 session 資料夾結構（session.json、session_summary.json、group_xxxxx/{cam0,cam1}.jpg + group.json）。"""
    src = base / "pi" / SCENE / SESSION
    src.mkdir(parents=True)
    _write_json(src / "session.json", {"mode": "scene", "scene": SCENE, "session": SESSION, "profile": "object",
                                       "stream": {"width": W, "height": H}, "cameras": [{"id": 0}, {"id": 1}]})
    rng = np.random.default_rng(0)
    prev: dict[int, bytes] = {}
    for i in range(1, N_GROUPS + 1):
        g = f"group_{i:05d}"
        if g == BLUR:
            data = {c: _jpeg(np.full((H, W, 3), 128, np.uint8)) for c in (0, 1)}
        elif g == DUP:
            data = prev
        else:
            data = {c: _jpeg(rng.integers(0, 256, (H, W, 3), dtype=np.uint8), pad=16) for c in (0, 1)}
        (src / g).mkdir()
        frames = []
        for c in (0, 1):
            (src / g / f"cam{c}.jpg").write_bytes(data[c])
            frames.append({"cam": c, "file": f"cam{c}.jpg", "t_wall": 1000.0 + i + 0.001 * c,
                           "bytes": len(data[c]), "raw_mjpeg": True})
        _write_json(src / g / "group.json", {
            "frames": frames, "skew_ms": 1.0, "throttled": 0, "temp_c": 50.0,
            "focus_readback": {"cam0": 150, "cam1": 150}, "retake": False, "retake_reasons": [],
            "time": f"2026-12-12T10:00:{i:02d}"})
        prev = data
    _write_json(src / "session_summary.json", {"n_groups": N_GROUPS})
    return src


def _latest(project: ProjectPaths, step: str) -> Path:
    sdir = step_dir(project.runs_dir, step, SCENE)
    name = read_latest(sdir)
    assert name is not None, f"{step} 沒有 latest.txt"
    return sdir / name


def _only_run(project: ProjectPaths, step: str) -> Path:
    runs = sorted(d for d in step_dir(project.runs_dir, step, SCENE).iterdir() if d.is_dir())
    assert len(runs) == 1
    return runs[0]


@pytest.fixture
def ingested(project: ProjectPaths, tmp_path: Path) -> Path:
    """寫入 2 台相機的 rig.yaml、建立合成 session、執行 ingest；回傳 session 資料夾。"""
    write_yaml(project.root / "configs" / "rig.yaml", RIG2)
    src = _make_session(tmp_path)
    assert main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(src), *FAST]) == 0
    return src


def test_ingest_outputs(project: ProjectPaths, ingested: Path) -> None:
    run = _latest(project, "ingest")
    assert read_json(run / "checks.json")["passed"] is True
    st = read_json(run / "stats.json")
    n_files = sum(1 for p in ingested.rglob("*") if p.is_file())
    assert st["raw_dir"] == f"data/raw/{SCENE}/{SESSION}" and st["source"] == str(ingested)
    assert (st["n_groups"], st["n_images"], st["n_groups_ok"], st["n_images_bad"]) == (N_GROUPS, 2 * N_GROUPS,
                                                                                       N_GROUPS, 0)
    assert st["import"] == {"linked": n_files, "copied": 0, "exists": 0, "updated": 0}
    assert st["calibrated"] is True and st["focus_mismatch"] == [] and st["pad_bytes_max"] == 16
    assert len(st["duplicates"]) == 3                          # 模糊組的 cam1 = cam0；重複組兩張
    assert st["contact_sheets"] == ["contact_sheet_p01.jpg"] and (run / "contact_sheet_p01.jpg").is_file()

    raw = project.workspace / st["raw_dir"]
    assert (raw / "group_00001" / "cam0.jpg").samefile(ingested / "group_00001" / "cam0.jpg")   # 硬連結
    head = (run / "manifest.csv").read_bytes().split(b"\r\n", 1)[0]
    assert head == b"\xef\xbb\xbf" + ",".join(MANIFEST_FIELDS).encode()
    rows = load_csv(run / "manifest.csv")
    assert len(rows) == 2 * N_GROUPS and {r["status"] for r in rows} == {"ok"}
    assert [r["group"] for r in load_csv(run / "groups.csv")] == [f"group_{i:05d}" for i in range(1, N_GROUPS + 1)]


def test_ingest_again_is_idempotent_and_conflict_stops(project: ProjectPaths, ingested: Path) -> None:
    first = _latest(project, "ingest")
    assert main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(ingested), *FAST]) == 0
    second = _latest(project, "ingest")
    assert second != first
    n_files = sum(1 for p in ingested.rglob("*") if p.is_file())
    assert read_json(second / "stats.json")["import"] == {"linked": 0, "copied": 0, "exists": n_files, "updated": 0}

    # 來源的影像換成不同內容（先刪除，避免改到同一個硬連結檔案）→ 衝突：整批停止、不覆寫、latest 不變
    p = ingested / "group_00001" / "cam0.jpg"
    old = p.read_bytes()
    p.unlink()
    p.write_bytes(_jpeg(np.zeros((H, W, 3), np.uint8)))
    assert main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(ingested), *FAST]) == 1
    assert _latest(project, "ingest") == second
    assert (project.workspace / "data/raw" / SCENE / SESSION / "group_00001" / "cam0.jpg").read_bytes() == old
    sdir = step_dir(project.runs_dir, "ingest", SCENE)
    failed = max(d for d in sdir.iterdir() if d.is_dir())
    man = read_json(failed / "manifest.json")
    assert man["status"] == "error" and man["exit_code"] == 1 and "原始資料不覆寫" in man["error"]


def test_ingest_requires_source(project: ProjectPaths) -> None:
    assert main([*_g(project), "run", "ingest", "--scene", SCENE]) == 1


def test_preprocess_then_sfm_dry_run(project: ProjectPaths, ingested: Path, fake_colmap: Path) -> None:
    # ---- preprocess：剔除模糊組與重複組
    assert main([*_g(project), "run", "preprocess", "--scene", SCENE, *FAST]) == 0
    pre = _latest(project, "preprocess")
    st = read_json(pre / "stats.json")
    assert st["input_run"] == _latest(project, "ingest").name
    assert st["raw_dir"] == f"data/raw/{SCENE}/{SESSION}"
    assert (st["n_groups"], st["n_kept"], st["n_images_kept"]) == (N_GROUPS, 8, 16)
    assert st["kept_groups"] == KEPT
    assert st["rejected"] == {"S6": 0, "待重拍": 0, "模糊": 1, "幾乎相同": 1}
    for c in (0, 1):
        assert sorted(p.stem for p in (pre / "images" / f"cam{c}").glob("*.jpg")) == KEPT
    assert (pre / "images" / "cam0" / "group_00001.jpg").samefile(ingested / "group_00001" / "cam0.jpg")
    head = (pre / "frames.csv").read_bytes().split(b"\r\n", 1)[0]
    assert head == b"\xef\xbb\xbf" + ",".join(FRAMES_FIELDS).encode()
    groups = {r["group"]: r for r in load_csv(pre / "groups.csv")}
    assert groups[BLUR]["keep"] == "False" and "模糊" in groups[BLUR]["reason"]
    assert groups[DUP]["keep"] == "False" and "group_00006" in groups[DUP]["reason"]
    # 影像清單（M6a）：t_s = t_wall − 最早的 t_wall（合成 session：組 i 的 t_wall = 1000 + i + 0.001 × 相機）
    table = read_table(pre / IMAGE_TABLE)
    assert [r.file for r in table] == [f"cam{c}/{g}.jpg" for c in (0, 1) for g in KEPT]
    first = {r.file: r for r in table}
    assert first["cam0/group_00001.jpg"].t_s == 0.0 and first["cam1/group_00001.jpg"].t_s == pytest.approx(0.001)
    assert first["cam0/group_00010.jpg"].t_s == pytest.approx(9.0) and first["cam0/group_00010.jpg"].group == \
        "group_00010"
    assert all(r.segment is None and r.frame is None for r in table)

    # ---- sfm --dry-run：組出 7 個指令，-h 檢查參數名稱，不執行、不更新 latest
    colmap = ["--set", f"pipeline.colmap.bin={fake_colmap}"]
    assert main([*_g(project), "run", "sfm", "--scene", SCENE, "--dry-run", *colmap]) == 0
    sfm = _only_run(project, "sfm")
    assert read_table(sfm / INPUT_TABLE) == table                  # sfm 把用到的影像清單存進自己的 run
    assert not (sfm / IMAGE_TABLE).exists()                        # sfm 的 images.csv 是註冊結果（dry-run 沒有）
    assert read_latest(sfm.parent) is None
    man = read_json(sfm / "manifest.json")
    assert man["status"] == "dry_run" and man["exit_code"] == 0 and man["tools"]["colmap"] == "4.2.1"
    assert read_json(sfm / "status.json")["state"] == "dry_run"
    lines = (sfm / "commands.txt").read_text(encoding="utf-8").splitlines()
    cmds = [shlex.split(x) for x in lines]
    assert [c[1] for c in cmds] == ["feature_extractor", "feature_extractor", "exhaustive_matcher", "mapper",
                                    "model_converter", "image_undistorter", "model_converter"]
    assert all(c[0] == str(fake_colmap) for c in cmds)
    assert "--Mapper.max_extra_param" in cmds[3]                    # 固定標定內參
    assert cmds[0][cmds[0].index("--ImageReader.camera_model") + 1] == "FULL_OPENCV"
    st = read_json(sfm / "stats.json")
    assert st["dry_run"] is True and st["calibrated"] is True and st["use_rig"] is False   # 合成場景覆寫 use_rig
    assert st["input_run"] == pre.name and len(st["commands"]) == 7
    listed = (sfm / "image_list_cam1.txt").read_text(encoding="utf-8").splitlines()
    assert listed == [f"cam1/{g}.jpg" for g in KEPT]
    assert (sfm / "logs" / "help_mapper.log").is_file()
    assert not (sfm / "database.db").exists()

    # ---- COLMAP 沒有某個參數 → 結束碼 1，checks.json 列出缺少的參數
    opts = fake_colmap.parent / "options.txt"
    opts.write_text(opts.read_text(encoding="utf-8").replace("Mapper.max_extra_param\n", ""), encoding="utf-8")
    assert main([*_g(project), "run", "sfm", "--scene", SCENE, "--dry-run", *colmap]) == 1
    bad = max(d for d in sfm.parent.iterdir() if d.is_dir())
    checks = read_json(bad / "checks.json")
    assert checks["passed"] is False and "Mapper.max_extra_param" in json.dumps(checks, ensure_ascii=False)
    assert read_latest(sfm.parent) is None


def test_dry_run_rejected_for_unsupported_step(project: ProjectPaths, tmp_path: Path) -> None:
    assert main([*_g(project), "run", "ingest", "--scene", SCENE, "--source", str(tmp_path), "--dry-run"]) == 1
    assert not step_dir(project.runs_dir, "ingest", SCENE).exists()     # 不建立 run


def test_sfm_missing_colmap(project: ProjectPaths, ingested: Path, tmp_path: Path) -> None:
    assert main([*_g(project), "run", "preprocess", "--scene", SCENE, *FAST]) == 0
    assert main([*_g(project), "run", "sfm", "--scene", SCENE, "--dry-run",
                 "--set", f"pipeline.colmap.bin={tmp_path / 'no_colmap'}"]) == 1


def _fake_sfm_run(project: ProjectPaths) -> Path:
    """sfm 的輸出（去畸變影像 + 文字模型，PINHOLE）：2 組 × 2 台相機。"""
    sdir = step_dir(project.runs_dir, "sfm", SCENE)
    run = sdir / "run_20261212_100000"
    img_dir = run / "undistorted" / "images"
    cams = {1: Camera(1, "PINHOLE", W, H, np.array([60.0, 60.0, 32.0, 24.0])),
            2: Camera(2, "PINHOLE", W, H, np.array([61.0, 61.0, 32.0, 24.0]))}
    images: dict[int, Image] = {}
    rng = np.random.default_rng(1)
    for k, (c, g) in enumerate([(c, g) for g in ("group_00001", "group_00002") for c in (0, 1)], 1):
        name = f"cam{c}/{g}.jpg"
        (img_dir / f"cam{c}").mkdir(parents=True, exist_ok=True)
        (img_dir / name).write_bytes(_jpeg(rng.integers(0, 256, (H, W, 3), dtype=np.uint8)))
        images[k] = Image(k, np.array([1.0, 0.0, 0.0, 0.0]), np.array([-0.34 * c, -0.3, 0.5 + 0.1 * k]), c + 1, name,
                          xys=np.array([[10.0, 12.0]]), point3D_ids=np.array([1], np.int64))
    points = {1: Point3D(1, np.array([0.0, 0.0, 1.0]), np.array([200, 100, 50]), 0.4,
                         [(i, 0) for i in images])}
    write_model(Model(cams, images, points), run / "sparse_txt")
    _write_json(run / "stats.json", {"input_run": "run_x", "undistorted_dir": "undistorted",
                                     "sparse_txt": "sparse_txt"})
    _write_json(run / "checks.json", {"passed": True, "checks": []})
    set_latest(sdir, run)
    return run


def test_align_searches_all_images_when_board_is_rare(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """抽樣中看到板子的影像太少時，其餘影像也找（PLAN.md 第 5.30 節；room_001 只在開頭拍到板子）。"""
    _fake_sfm_run(project)                                                   # 4 張影像
    monkeypatch.setattr("gs3d_pipeline.core.charuco.CharucoBoard.detect",
                        lambda self, gray: (np.zeros((0, 2)), np.zeros(0, int)))
    for need, n_images in ((20, 4), (0, 2)):                                 # 0 = 不要再找
        assert main([*_g(project), "run", "align", "--scene", SCENE, "--set", "params.align.max_images=2",
                     "--set", f"params.align.min_board_images={need}"]) == 2     # 沒有板子：必要條件未過
        runs = step_dir(project.runs_dir, "align", SCENE).glob("run_*")
        run = max(runs, key=lambda p: p.stat().st_mtime_ns)
        st = read_json(run / "stats.json")
        assert len(load_csv(run / "detections.csv")) == n_images
        assert st.get("board_search_expanded") == ({"sampled": 2, "found_in_sample": 0} if need else None)


def test_align_mode_none_writes_dataset(project: ProjectPaths) -> None:
    up = _fake_sfm_run(project)
    assert main([*_g(project), "run", "align", "--scene", SCENE, "--set", "scene.align.mode=none"]) == 0
    run = _latest(project, "align")
    st = read_json(run / "stats.json")
    assert st["input_run"] == up.name and st["mode"] == "none" and st["n_images"] == 4
    assert "scale" not in st and st["dataset_dir"] == "dataset"
    checks = read_json(run / "checks.json")
    assert checks["passed"] is True and [c["name"] for c in checks["checks"]] == ["對齊"]

    names = sorted(p.name for p in (run / "dataset" / "images").iterdir())
    assert names == ["cam0__group_00001.jpg", "cam0__group_00002.jpg", "cam1__group_00001.jpg",
                     "cam1__group_00002.jpg"]
    assert (run / "dataset" / "images" / "cam1__group_00002.jpg").samefile(
        up / "undistorted" / "images" / "cam1" / "group_00002.jpg")         # 上游不是匯入的 run：硬連結
    ds = read_model_bin(run / "dataset" / "sparse" / "0")
    assert sorted(im.name for im in ds.images.values()) == names
    np.testing.assert_allclose(ds.images[4].tvec, [-0.34, -0.3, 0.9])     # 不對齊：位姿不變
    al = read_json(run / "alignment.json")
    assert al["mode"] == "none" and al["s"] == 1.0 and al["n_corners_triangulated"] is None
    np.testing.assert_allclose(al["matrix_world_from_sfm"], np.eye(4))
    assert (run / "sparse_aligned" / "images.txt").is_file() and (run / "align_check.jpg").is_file()
    # M6b：影像清單存到 align run（sfm run 沒有 input_images.csv 時依去畸變影像重建：組 = 檔名主幹）
    table = read_table(run / INPUT_TABLE)
    assert [r.file for r in table] == [n.replace("__", "/") for n in names] and table[0].group == "group_00001"
    assert "baseline_pairs" not in st                                       # 照片模式 stats 不加錄影的鍵
