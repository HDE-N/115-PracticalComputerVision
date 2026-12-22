"""後段步驟（train、cleanup、evaluate、export、dense）以合成資料端對端執行（M3）。

- train：假的 gsplat simple_trainer.py（本檔寫出的小腳本，照 gsplat v1.5.3 的檔名寫出 PLY、stats JSON、cfg.yml、
  renders、checkpoint；`<策略> --help` 列出 options.txt 的參數名稱）；GPU 檢查以 monkeypatch 通過。
- cleanup / export / dense：GPU 的渲染比較與點投影以 monkeypatch 關掉（cuda_available → False），只測 CPU 的部分；
  kNN 在有 GPU 的機器上照常用 GPU（結果精確，與 CPU 相同）。
- dense 用 --reuse-dense（合成的 fused.ply 與網格，不執行 COLMAP）與 --dry-run（conftest 的假 COLMAP）。
所有輸出都在 tmp_path。

程式來源：
  ① pytest；NumPy；OpenCV（cv2.imencode 產生合成影像）
  ③ 自行撰寫；M6d（2026-12-15）：多段錄影各段各自整段留出；
     M6e（2026-12-16）：evaluate 的錄影摘要、多段 ingest 的追溯、流程自動採用的文字；camera_centers；
     M7b（2026-12-16）：教室（type: room）的 crop: auto；
     M7c（2026-12-16）：場景檔的 train_preset（教室的設定組 room）
"""

from __future__ import annotations

import dataclasses
import json
import logging
import shlex
import shutil
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from conftest import BOARD, REPO_ROOT, SCENE
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.config.schema import VideoHoldoutParams
from gs3d_pipeline.core.colmap_model import Camera, Image, Model, Point3D, read_model_bin, write_model, write_model_bin
from gs3d_pipeline.core.gs_ply import SH_C0, Gaussians, read_ply, write_ply
from gs3d_pipeline.core.image_table import INPUT_TABLE, ImageRow, save_table
from gs3d_pipeline.core.pointcloud import read_ply_any, write_ply_any
from gs3d_pipeline.core.splat import read_splat, to_splat
from gs3d_pipeline.core.views import flat_name
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import load_csv, read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import read_latest, set_latest
from gs3d_pipeline.steps import _runs
from gs3d_pipeline.steps import evaluate as EV
from gs3d_pipeline.steps import export as EX
from gs3d_pipeline.steps.train import session_offsets, session_windows

W, H = 32, 24
N_IMG = 16                                  # 2 台相機 × 8 組 → test_every 8 → 2 張測試影像
FAKE_GPU = {"torch": "test", "torch_cuda": "test", "cuda": True, "name": "FakeGPU", "memory_gb": 1.0,
            "capability": "0.0", "n_gpus": 1}


def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def _sdir(project: ProjectPaths, step: str) -> Path:
    return step_dir(project.runs_dir, step, SCENE)


def _latest(project: ProjectPaths, step: str) -> Path:
    name = read_latest(_sdir(project, step))
    assert name is not None, f"{step} 沒有 latest.txt"
    return _sdir(project, step) / name


def _last_run(project: ProjectPaths, step: str) -> Path:
    return max(d for d in _sdir(project, step).iterdir() if d.is_dir())


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _finish_run(run: Path, stats: dict[str, Any], passed: bool = True, total_s: float = 10.0) -> Path:
    _write_json(run / "stats.json", stats)
    _write_json(run / "checks.json", {"passed": passed, "checks": []})
    _write_json(run / "timing.json", {"total_s": total_s, "stages_s": {}})
    return run


def _gaussians(means: np.ndarray, *, scale: float = 0.002, logit: float = 4.0, rgb: float = 0.8) -> Gaussians:
    n = len(means)
    return Gaussians(means=means.astype(np.float32), sh0=np.full((n, 3), (rgb - 0.5) / SH_C0, np.float32),
                     shN=np.zeros((n, 0), np.float32), opacities=np.full(n, logit, np.float32),
                     scales=np.full((n, 3), np.log(scale), np.float32),
                     quats=np.tile(np.array([1.0, 0.0, 0.0, 0.0], np.float32), (n, 1)))


def _cat(*gs: Gaussians) -> Gaussians:
    return Gaussians(*(np.concatenate([getattr(g, f) for g in gs]) for f in
                       ("means", "sh0", "shN", "opacities", "scales", "quats")))


def _box_points(rng: np.random.Generator, n: int, center_z: float = 0.0) -> np.ndarray:
    """桌上的盒子（長 210、寬 140、高 105 mm），體積內均勻分布。"""
    return np.c_[rng.uniform(-0.105, 0.105, n), rng.uniform(0.0, 0.105, n), rng.uniform(-0.07, 0.07, n) + center_z]


def _table_sparse(rng: np.random.Generator) -> np.ndarray:
    """crop: auto（M6c）用的稀疏點：桌面 0.6 × 0.6 m（y ≈ 0）+ 盒子。

    自動裁切框約 x、z ±0.344、y −0.03～0.154 m。
    """
    table = np.c_[rng.uniform(-0.3, 0.3, 1000), rng.normal(0.0, 0.001, 1000), rng.uniform(-0.3, 0.3, 1000)]
    return np.vstack([table, _box_points(rng, 300)])


def _small_box_points(rng: np.random.Generator, n: int, center_z: float) -> np.ndarray:
    """小盒子（長 80、寬 60、高 52 mm），體積內均勻分布。"""
    return np.c_[rng.uniform(-0.04, 0.04, n), rng.uniform(0.0, 0.052, n), rng.uniform(-0.03, 0.03, n) + center_z]


def _classroom_sparse(rng: np.random.Generator) -> np.ndarray:
    """教室的 crop: auto（M7b）用的稀疏點：牆 x = ±2.0、z = ±1.5（高 0～2.5 m）+ 天花板 y = 2.5 + 桌面 y = 0.7。

    共 2200 點；教室的自動裁切框 = x ±2.1、z ±1.6、y −0.05～2.6 m（牆上的點佔 18%，百分位正好落在牆上）。
    """
    def wall_x(x: float) -> np.ndarray:
        return np.c_[np.full(400, x), rng.uniform(0.0, 2.5, 400), rng.uniform(-1.5, 1.5, 400)]

    def wall_z(z: float) -> np.ndarray:
        return np.c_[rng.uniform(-2.0, 2.0, 400), rng.uniform(0.0, 2.5, 400), np.full(400, z)]

    ceiling = np.c_[rng.uniform(-2.0, 2.0, 300), np.full(300, 2.5), rng.uniform(-1.5, 1.5, 300)]
    desks = np.c_[rng.uniform(-1.8, 1.8, 300), np.full(300, 0.7), rng.uniform(-1.3, 1.3, 300)]
    return np.vstack([wall_x(-2.0), wall_x(2.0), wall_z(-1.5), wall_z(1.5), ceiling, desks])


# ---------------------------------------------------------------- 合成的上游 run
def _align_run(project: ProjectPaths, name: str = "run_20261212_090000", pts: np.ndarray | None = None) -> Path:
    """align 的輸出：dataset/images（攤平檔名）、dataset/sparse/0（二進位）、sparse_aligned（文字）、alignment.json。

    pts：稀疏點（預設 50 個隨機點；crop: auto 的測試傳入桌面 + 盒子的點）。
    """
    run = _sdir(project, "align") / name
    img_dir = run / "dataset" / "images"
    img_dir.mkdir(parents=True)
    rng = np.random.default_rng(0)
    cams = {1: Camera(1, "PINHOLE", W, H, np.array([30.0, 30.0, 16.0, 12.0]))}
    images: dict[int, Image] = {}
    for k in range(N_IMG):
        c, grp = k % 2, k // 2 + 1
        name_k = f"cam{c}/group_{grp:05d}.jpg"
        ok, buf = cv2.imencode(".jpg", rng.integers(0, 256, (H, W, 3), dtype=np.uint8))
        assert ok
        (img_dir / f"cam{c}__group_{grp:05d}.jpg").write_bytes(buf.tobytes())
        images[k + 1] = Image(k + 1, np.array([1.0, 0.0, 0.0, 0.0]), np.array([0.0, -0.2, 0.6 + 0.01 * k]), 1, name_k)
    if pts is None:
        pts = rng.uniform(-0.1, 0.1, (50, 3))
    points = {i + 1: Point3D(i + 1, p, np.array([128, 128, 128]), 0.5, []) for i, p in enumerate(pts)}
    model = Model(cams, images, points)
    (run / "dataset" / "sparse" / "0").mkdir(parents=True)
    write_model_bin(model, run / "dataset" / "sparse" / "0")
    write_model(model, run / "sparse_aligned")
    _write_json(run / "alignment.json", {"mode": "none", "s": 1.0})
    board = {k: BOARD[k] for k in ("name", "dictionary", "squares_x", "squares_y", "square_length_mm",
                                   "marker_length_mm")}
    _finish_run(run, {"input_run": "run_20261212_080000", "dataset_dir": "dataset", "sparse_aligned": "sparse_aligned",
                      "mode": "none", "board": board, "square_err_pct": 0.1, "baseline_err_pct": 0.9})
    set_latest(run.parent, run)
    return run


def _train_run(project: ProjectPaths, align: Path, g: Gaussians, name: str = "run_20261212_100000",
               passed: bool = True, input_run: str | None = None) -> Path:
    run = _sdir(project, "train") / name
    run.mkdir(parents=True)
    write_ply(run / "point_cloud.ply", g)
    _finish_run(run, {"input_run": input_run or align.name, "test_every": 8, "psnr": 22.0, "ssim": 0.9, "lpips": 0.2,
                      "ply": "point_cloud.ply", "rasterize_mode": "classic", "num_gaussians": len(g)}, passed=passed)
    set_latest(run.parent, run)
    return run


def _cleanup_run(project: ProjectPaths, train: Path, align: Path, g: Gaussians,
                 name: str = "run_20261212_110000") -> Path:
    run = _sdir(project, "cleanup") / name
    run.mkdir(parents=True)
    write_ply(run / "cleaned.ply", g)
    _finish_run(run, {"input_run": train.name, "align_run": align.name, "ply": "cleaned.ply", "n_cleaned": len(g),
                      "keep_ratio": 0.5, "splat_mb_estimate": len(g) * 32 / 1e6, "rasterize_mode": "classic"})
    set_latest(run.parent, run)
    return run


# ---------------------------------------------------------------- steps/_runs.py
def test_runs_helpers(project: ProjectPaths, tmp_path: Path) -> None:
    align = _align_run(project)
    assert _runs.board_outline_of_run(BOARD, align) is None                       # mode: none
    _write_json(align / "alignment.json", {"mode": "charuco", "origin": "board_center"})
    outline = _runs.board_outline_of_run(BOARD, align)
    assert outline is not None and outline.shape == (4, 3)
    np.testing.assert_allclose(np.abs(outline[:, [0, 2]]).max(0), [0.18, 0.135])
    views = _runs.test_views(align, 8)          # 攤平後排序：cam0__group_00001…00008、cam1__group_00001…
    assert [v.name for v in views] == ["cam0/group_00001.jpg", "cam1/group_00001.jpg"]
    assert views[0].path == align / "dataset" / "images" / "cam0__group_00001.jpg" and views[0].gt().shape == (H, W, 3)

    tr = tmp_path / "train_run"
    (tr / "gsplat").mkdir(parents=True)
    assert _runs.render_mode_of(tr) == "classic"
    (tr / "gsplat" / "cfg.yml").write_text("antialiased: true\n", encoding="utf-8")
    assert _runs.render_mode_of(tr) == "antialiased"
    _write_json(tr / "stats.json", {"rasterize_mode": "classic"})
    assert _runs.render_mode_of(tr) == "classic"


# ---------------------------------------------------------------- train（假的 gsplat）
FAKE_TRAINER = """
# 測試用的假 gsplat simple_trainer.py：--help 列出 options.txt；訓練時照 gsplat v1.5.3 的檔名寫出結果
import json, os, shutil, sys
from pathlib import Path
args = sys.argv[1:]
tpl = Path(os.environ["GS3D_FAKE_GSPLAT"])
if "--help" in args:
    print("usage: simple_trainer.py " + args[0] + " [-h] [OPTIONS]")
    for name in (tpl / "options.txt").read_text().split():
        print("  --" + name + " VALUE   help text")
    sys.exit(0)
mode = (tpl / "mode.txt").read_text().strip()
if mode == "fail":
    print("RuntimeError: CUDA out of memory", file=sys.stderr)
    sys.exit(1)
val = lambda flag: args[args.index(flag) + 1]
res = Path(val("--result-dir"))
scaler = float(val("--steps-scaler")) if "--steps-scaler" in args else 1.0
last = int(int(val("--max-steps")) * scaler) - 1
for sub in ("ply", "ckpts", "stats", "renders"):
    (res / sub).mkdir(parents=True, exist_ok=True)
aa = "true" if "--antialiased" in args else "false"
(res / "cfg.yml").write_text("normalize_world_space: false\\nantialiased: " + aa + "\\n")
print("[Parser] 16 images, taken by 2 cameras.")
print("Scene scale: 0.5")
print("Model initialized. Number of GS: 50")
for i in (0, last // 2, last + 1):
    print(f"{i}/{last + 1} [00:01<00:02, 10.00it/s]", flush=True)
if mode == "broken":                      # MCMC：每次都有 99% 的高斯失效（第 5.30 節）
    import time
    for k in range(1, 11):
        print(f"Step {k * 10}: Relocated 990 GSs.")
        print(f"Step {k * 10}: Added 0 GSs. Now having 1000 GSs.", flush=True)
    time.sleep(60)
k = args.index("--ply-steps") + 1         # 中途存檔：--ply-steps 可以有多個步數
steps = []
while k < len(args) and not args[k].startswith("--"):
    steps.append(int(int(args[k]) * scaler) - 1)
    k += 1
for n, s in enumerate(steps[:-1]):
    shutil.copy(tpl / "point_cloud.ply", res / "ply" / f"point_cloud_{s}.ply")
    shutil.copy(tpl / "render.png", res / "renders" / f"val_step{s}_0000.png")
    (res / "ckpts" / f"ckpt_{s}_rank0.pt").write_bytes(b"ckpt")
    (res / "stats" / f"val_step{s:04d}.json").write_text(json.dumps(
        {"psnr": 20.0 + n, "ssim": 0.8, "lpips": 0.3, "num_GS": 500 + n}))
    if mode == "crash_mid" and n == 1:
        print("RuntimeError: CUDA out of memory", file=sys.stderr)
        sys.exit(1)
if mode == "ckpt_only":
    shutil.copy(tpl / "ckpt.pt", res / "ckpts" / f"ckpt_{last}_rank0.pt")
else:
    shutil.copy(tpl / "point_cloud.ply", res / "ply" / f"point_cloud_{last}.ply")
    for s in (last // 2, last):
        (res / "ckpts" / f"ckpt_{s}_rank0.pt").write_bytes(b"ckpt")
(res / "stats" / f"val_step{last:04d}.json").write_text(json.dumps(
    {"psnr": 30.0, "ssim": 0.9, "lpips": 0.1, "ellipse_time": 0.05, "num_GS": 1000, "cc_psnr": 31.0, "cc_ssim": 0.91,
     "cc_lpips": 0.09}))
(res / "stats" / f"train_step{last:04d}_rank0.json").write_text(json.dumps(
    {"mem": 1.5, "ellipse_time": 60.0, "num_GS": 1000}))
for i in range(2):
    shutil.copy(tpl / "render.png", res / "renders" / f"val_step{last}_{i:04d}.png")
"""
TRAINER_OPTIONS = ["data-dir", "data-factor", "result-dir", "test-every", "normalize-world-space",
                   "no-normalize-world-space", "max-steps", "eval-steps", "save-steps", "save-ply", "ply-steps",
                   "disable-viewer", "disable-video", "use-bilateral-grid", "antialiased", "steps-scaler",
                   "strategy.cap-max"]


@pytest.fixture
def fake_gsplat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """假的 gsplat 資料夾（examples/simple_trainer.py）與它的範本（options.txt、mode.txt、PLY、render.png）。"""
    gs = tmp_path / "fake_gsplat"
    (gs / "examples").mkdir(parents=True)
    (gs / "examples" / "simple_trainer.py").write_text(FAKE_TRAINER, encoding="utf-8")
    tpl = tmp_path / "fake_gsplat_tpl"
    tpl.mkdir()
    (tpl / "options.txt").write_text("\n".join(TRAINER_OPTIONS), encoding="utf-8")
    (tpl / "mode.txt").write_text("normal", encoding="utf-8")
    rng = np.random.default_rng(3)
    means = np.c_[rng.uniform(-0.1, 0.1, 1000), rng.uniform(0.0, 0.1, 1000), rng.uniform(-0.1, 0.1, 1000)]
    write_ply(tpl / "point_cloud.ply", _gaussians(means))                # 全部在合成場景的裁切框內
    ok, buf = cv2.imencode(".png", rng.integers(0, 256, (H, 2 * W, 3), dtype=np.uint8))
    assert ok
    (tpl / "render.png").write_bytes(buf.tobytes())
    monkeypatch.setenv("GS3D_FAKE_GSPLAT", str(tpl))
    return gs


def _train_args(project: ProjectPaths, gs: Path, *extra: str) -> list[str]:
    return [*_g(project), "run", "train", "--scene", SCENE, "--set", f"pipeline.trainer.gsplat_dir={gs}",
            "--set", "pipeline.trainer.max_steps=10", *extra]


def _gpu(monkeypatch: pytest.MonkeyPatch, ok: bool = True) -> None:
    monkeypatch.setattr("gs3d_pipeline.steps.train.gpu_info",
                        lambda: dict(FAKE_GPU) if ok else {"cuda": False, "error": "測試：沒有 GPU"})


def test_train_with_fake_gsplat(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    align = _align_run(project)
    _gpu(monkeypatch)
    assert main(_train_args(project, fake_gsplat)) == 0
    run = _latest(project, "train")
    st = read_json(run / "stats.json")
    assert st["input_run"] == align.name and st["dataset_dir"] == f"runs/09_align/{SCENE}/{align.name}/dataset"
    assert (st["n_images"], st["n_train"], st["n_val"], st["test_every"]) == (N_IMG, 14, 2, 8)
    assert (st["preset"], st["strategy"], st["max_steps"], st["max_steps_effective"]) == ("bilagrid_aa", "default",
                                                                                          10, 10)
    assert st["rasterize_mode"] == "antialiased" and st["normalize_world_space"] is False
    assert (st["psnr"], st["cc_psnr"], st["num_gaussians"], st["num_gaussians_gsplat"]) == (30.0, 31.0, 1000, 1000)
    assert (st["n_init_gaussians"], st["scene_scale"], st["peak_gpu_mem_gb"]) == (50, 0.5, 1.5)
    assert st["train_minutes"] == pytest.approx(1.0) and st["ply_from"] == "gsplat/ply/point_cloud_9.ply"
    assert st["val_compare_images"] == 2 and st["gsplat_exit_code"] == 0 and st["gpu"]["name"] == "FakeGPU"
    assert st["command"][0] == sys.executable and st["command"][-2:] == ["--use-bilateral-grid", "--antialiased"]
    assert st["in_crop_ratio"] == pytest.approx(1.0)
    assert (run / "point_cloud.ply").samefile(run / "gsplat" / "ply" / "point_cloud_9.ply")
    assert sorted(p.name for p in (run / "gsplat" / "ckpts").iterdir()) == ["ckpt_9_rank0.pt"]   # 只留最後一個
    assert (run / "val_compare.jpg").is_file() and (run / "gaussians_check.jpg").is_file()
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["gsplat 參數名稱"]["ok"] and checks["座標未正規化"]["ok"] and checks["訓練時間"]["ok"]
    assert "相機模型" not in checks
    assert (run / "logs" / "help_simple_trainer.log").is_file() and (run / "logs" / "gsplat_train.log").is_file()
    # M6b：照片模式也寫測試清單，內容 = 每 8 張取 1 張（同 gsplat）；不另建 dataset/、不放大步數
    assert _runs.read_test_list(run) == ["cam0/group_00001.jpg", "cam1/group_00001.jpg"]
    assert [v.name for v in _runs.views_of_train(run, align)[0]] == [v.name for v in _runs.test_views(align, 8)]
    assert not (run / "dataset").exists() and "holdout" not in st and "steps_auto" not in st


def test_train_dry_run_needs_no_gpu(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _align_run(project)
    _gpu(monkeypatch, ok=False)
    assert main(_train_args(project, fake_gsplat, "--dry-run", "--set", "pipeline.trainer.preset=long")) == 0
    run = _last_run(project, "train")
    assert read_latest(run.parent) is None and read_json(run / "status.json")["state"] == "dry_run"
    st = read_json(run / "stats.json")
    cmd = shlex.split((run / "commands.txt").read_text(encoding="utf-8").strip())
    assert st["dry_run"] is True and cmd == st["command"] and cmd[-2:] == ["--steps-scaler", "2"]
    assert (st["preset"], st["max_steps_effective"], st["data_factor"]) == ("long", 20, 1)
    assert not (run / "gsplat").exists() and not (run / "logs" / "gsplat_train.log").exists()
    assert "preset_source" not in st                    # 場景檔沒有 train_preset 時不加鍵（M7c）


def test_train_room_preset_dry_run(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M7c：場景檔的 train_preset: room → gsplat 的 mcmc 子指令 + 上限 300 萬 + 雙邊網格 + 抗鋸齒；--set 優先。"""
    _align_run(project)
    _gpu(monkeypatch, ok=False)
    assert main(_train_args(project, fake_gsplat, "--dry-run", "--set", "scene.train_preset=room")) == 0
    st = read_json(_last_run(project, "train") / "stats.json")
    cmd = st["command"]
    script = next(i for i, a in enumerate(cmd) if a.endswith("simple_trainer.py"))
    assert cmd[script + 1] == "mcmc" and (st["preset"], st["strategy"]) == ("room", "mcmc")
    assert " --strategy.cap-max 3000000 --use-bilateral-grid --antialiased" in " ".join(cmd)
    assert st["preset_source"] == "scene"
    assert main(_train_args(project, fake_gsplat, "--dry-run", "--set", "scene.train_preset=room",
                            "--set", "pipeline.trainer.preset=long")) == 0
    st = read_json(_last_run(project, "train") / "stats.json")
    assert (st["preset"], st["preset_source"]) == ("long", "--set") and "mcmc" not in st["command"]


def test_train_help_mismatch_stops(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _align_run(project)
    _gpu(monkeypatch)
    opts = [o for o in TRAINER_OPTIONS if o != "antialiased"]
    (Path(str(fake_gsplat) + "_tpl") / "options.txt").write_text("\n".join(opts), encoding="utf-8")
    assert main(_train_args(project, fake_gsplat)) == 1
    run = _last_run(project, "train")
    checks = read_json(run / "checks.json")
    assert checks["passed"] is False and "--antialiased" in json.dumps(checks, ensure_ascii=False)
    assert not (run / "gsplat").exists()                         # 沒有開始訓練


def test_train_no_gpu_and_failure(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _align_run(project)
    _gpu(monkeypatch, ok=False)
    assert main(_train_args(project, fake_gsplat)) == 1
    assert "GPU" in read_json(_last_run(project, "train") / "manifest.json")["error"]
    _gpu(monkeypatch)
    (Path(str(fake_gsplat) + "_tpl") / "mode.txt").write_text("fail", encoding="utf-8")
    assert main(_train_args(project, fake_gsplat)) == 1
    assert "沒有 PLY 也沒有 checkpoint" in read_json(_last_run(project, "train") / "manifest.json")["error"]
    assert read_latest(_sdir(project, "train")) is None


def test_train_crop_auto(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M6c：crop: auto 在訓練前由 align run 計算；算不出來時不開始訓練。"""
    _gpu(monkeypatch)
    _align_run(project)                                      # 50 個隨機點：桌面點不足
    assert main(_train_args(project, fake_gsplat, "--set", "scene.crop=auto")) == 1
    run = _last_run(project, "train")
    assert "crop: auto 無法計算" in read_json(run / "manifest.json")["error"] and not (run / "gsplat").exists()
    align = _align_run(project, "run_20261212_090001", pts=_table_sparse(np.random.default_rng(9)))
    assert main(_train_args(project, fake_gsplat, "--set", "scene.crop=auto")) == 0
    st = read_json(_latest(project, "train") / "stats.json")
    assert st["input_run"] == align.name and st["crop_auto"]["align_run"] == align.name
    assert st["crop"]["min"][1] == -0.03 and st["in_crop_ratio"] == pytest.approx(1.0)


def test_train_checkpoint_fallback(project: ProjectPaths, fake_gsplat: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    torch = pytest.importorskip("torch")
    _align_run(project)
    _gpu(monkeypatch)
    tpl = Path(str(fake_gsplat) + "_tpl")
    n = 600
    splats = {"means": torch.rand(n, 3) * 0.2 - 0.1, "scales": torch.full((n, 3), -6.0),
              "quats": torch.tensor([[1.0, 0.0, 0.0, 0.0]] * n), "opacities": torch.full((n,), 4.0),
              "sh0": torch.zeros(n, 1, 3), "shN": torch.zeros(n, 15, 3)}
    torch.save({"step": 9, "splats": splats}, tpl / "ckpt.pt")
    (tpl / "mode.txt").write_text("ckpt_only", encoding="utf-8")
    assert main(_train_args(project, fake_gsplat)) == 0
    run = _latest(project, "train")
    assert read_json(run / "stats.json")["ply_from"] == "gsplat/ckpts/ckpt_9_rank0.pt"
    assert len(read_ply(run / "point_cloud.ply")) == n


# ---------------------------------------------------------------- train 錄影模式（M6b：整段留出、步數）
def _video_align_run(project: ProjectPaths, n_frames: int = 100, name: str = "run_20261213_090000",
                     split: int | None = None, gap_s: float = 600.0) -> Path:
    """錄影的 align 輸出：2 台 × n_frames 張，每 0.5 秒 1 張（cam1 晚 3 ms），檔名 cam<i>/<毫秒>.jpg；
    input_images.csv 有 t_s；部分 3D 點的軌跡指向影像（檢查訓練資料夾的模型篩選）。

    預設 100 張（0–49.5 秒）：測試段 [15, 16)、[45, 46) → 測試 8 張；前後 0.5 秒 8 張；訓練 184 張
    → m = 23、test_every 24、挑掉 0 張，訓練資料夾 192 張。
    split（M6d）：第 split 張起是第 2 段錄影（session s2），時間往後 gap_s 秒；stats 的 sessions 記各段位移。
    """
    def shift(i: int) -> float:
        return gap_s if split is not None and i >= split else 0.0

    def sess(i: int) -> str | None:
        return None if split is None else ("s2" if i >= split else "s1")

    run = _sdir(project, "align") / name
    img_dir = run / "dataset" / "images"
    img_dir.mkdir(parents=True)
    rng = np.random.default_rng(0)
    cams = {1: Camera(1, "PINHOLE", W, H, np.array([30.0, 30.0, 16.0, 12.0]))}
    images: dict[int, Image] = {}
    rows: list[ImageRow] = []
    for i in range(n_frames):
        for c in (0, 1):
            ms = 500 * i + 3 * c + round(shift(i) * 1000)
            name_k = f"cam{c}/{ms:09d}.jpg"
            ok, buf = cv2.imencode(".jpg", rng.integers(0, 256, (H, W, 3), dtype=np.uint8))
            assert ok
            (img_dir / f"cam{c}__{ms:09d}.jpg").write_bytes(buf.tobytes())
            iid = len(images) + 1
            images[iid] = Image(iid, np.array([1.0, 0.0, 0.0, 0.0]), np.array([0.0, -0.2, 0.6]), 1, name_k)
            rows.append(ImageRow(name_k, c, ms / 1000, segment=1, frame=i, session=sess(i)))
    points = {i + 1: Point3D(i + 1, p, np.array([128, 128, 128]), 0.5, [(1 + 2 * i, 0), (2 + 2 * i, 0)])
              for i, p in enumerate(rng.uniform(-0.1, 0.1, (50, 3)))}
    model = Model(cams, images, points)
    # 同 align：dataset/ 的模型用攤平的檔名（cam0__<毫秒>.jpg），sparse_aligned 用原名
    flat = {i: dataclasses.replace(im, name=flat_name(im.name)) for i, im in images.items()}
    write_model_bin(Model(cams, flat, points), run / "dataset" / "sparse" / "0")
    write_model(model, run / "sparse_aligned")
    save_table(run / INPUT_TABLE, rows)
    _write_json(run / "alignment.json", {"mode": "none", "s": 1.0})
    stats: dict[str, Any] = {"input_run": "run_20261213_080000", "dataset_dir": "dataset",
                             "sparse_aligned": "sparse_aligned", "mode": "none"}
    if split is not None:
        stats["sessions"] = [{"session": "s1", "n_images": 2 * split, "offset_s": 0.0},
                             {"session": "s2", "n_images": 2 * (n_frames - split), "offset_s": split * 0.5 + gap_s}]
    _finish_run(run, stats)
    set_latest(run.parent, run)
    return run


def test_train_video_holdout_dry_run(project: ProjectPaths, fake_gsplat: Path,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    align = _video_align_run(project)
    _gpu(monkeypatch, ok=False)
    assert main(_train_args(project, fake_gsplat, "--dry-run", "--set", "params.train.steps_per_image=200")) == 0
    run = _last_run(project, "train")
    st = read_json(run / "stats.json")
    ho = st["holdout"]
    assert ho["applied"] and (ho["n_windows"], ho["n_test"], ho["n_guard"], ho["n_train"]) == (2, 8, 8, 184)
    assert (ho["test_every"], ho["n_dropped"], st["test_every"]) == (24, 0, 24)
    cmd = st["command"]
    assert cmd[cmd.index("--test-every") + 1] == "24" and cmd[cmd.index("--data-dir") + 1] == str(run / "dataset")
    # 步數：200 × 184 = 36,800 步，max_steps 10 → 倍率 3680，上限 20
    assert cmd[-2:] == ["--steps-scaler", "20"] and st["max_steps_effective"] == 200
    # 測試清單：測試段內的影格
    tests = _runs.read_test_list(run)
    assert tests is not None and len(tests) == 8
    assert all(15.0 <= int(n[5:14]) / 1000 < 16.0 or 45.0 <= int(n[5:14]) / 1000 < 46.0 for n in tests)
    # 訓練資料夾：192 張（硬連結），gsplat 的切分（依名稱排序，% 24 == 0）剛好是測試清單
    files = sorted(p.name for p in (run / "dataset" / "images").iterdir())
    assert len(files) == 192 and files[0].startswith("000000__cam")
    assert (run / "dataset" / "images" / files[1]).samefile(align / "dataset" / "images" / files[1][8:])
    assert sorted((f[8:].replace("__", "/") for f in files[::24]), key=flat_name) == tests
    m = read_model_bin(run / "dataset" / "sparse" / "0")
    assert sorted(im.name for im in m.images.values()) == files
    assert all(int(t[0]) in m.images for p in m.points.values() for t in p.track) and len(m.points) == 50
    # 下游（cleanup、export…）依清單取測試視角
    assert [v.name for v in _runs.views_of_train(run, align)[0]] == tests


def test_train_video_holdout_per_session(project: ProjectPaths, fake_gsplat: Path,
                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """多段錄影（M6d）：每段各自從該段的開始（align stats 的 sessions[].offset_s）起算測試段。

    s1：0–24.5 秒 → [15, 16)；s2：625–649.5 秒（位移 625）→ [640, 641)。
    若照 M6d 之前從 0 起算，第 2 段的測試段會是 [645, 646)。張數與單段的例子相同（8 / 8 / 184）。
    """
    _video_align_run(project, split=50, gap_s=600.0)
    _gpu(monkeypatch, ok=False)
    assert main(_train_args(project, fake_gsplat, "--dry-run")) == 0
    run = _last_run(project, "train")
    ho = read_json(run / "stats.json")["holdout"]
    assert ho["applied"] and (ho["n_windows"], ho["n_test"], ho["n_guard"], ho["n_train"]) == (2, 8, 8, 184)
    assert ho["windows"] == [[15.0, 16.0], [640.0, 641.0]]
    assert ho["sessions"] == [{"session": "s1", "start_s": 0.0, "end_s": 24.503, "n_windows": 1},
                              {"session": "s2", "start_s": 625.0, "end_s": 649.503, "n_windows": 1}]
    tests = _runs.read_test_list(run)
    assert tests is not None and len(tests) == 8
    assert all(15.0 <= int(n[5:14]) / 1000 < 16.0 or 640.0 <= int(n[5:14]) / 1000 < 641.0 for n in tests)


def test_train_session_windows_fallback() -> None:
    """session_windows（M6d）：沒有位移紀錄時，多段用該段最早影格、單段用 0（同 M6d 之前）。"""
    HP = VideoHoldoutParams(every_s=30, length_s=1, offset_s=15, guard_s=0.5)
    imgs = [(f"a{i}", i * 0.5) for i in range(100)] + [(f"b{i}", 700 + i * 0.5) for i in range(100)]
    of = {n: n[0] for n, _t in imgs}
    w, per = session_windows(imgs, of, {}, HP)
    assert w == [(15, 16), (45, 46), (715, 716), (745, 746)] and [d["start_s"] for d in per] == [0.0, 700.0]
    w, _ = session_windows(imgs, of, {"a": 0.0, "b": 690.0}, HP)
    assert w == [(15, 16), (45, 46), (705, 706), (735, 736)]
    one = [(f"a{i}", 2 + i * 0.5) for i in range(100)]                 # 單段：從 0 起算（不是第一張影格）
    w, per = session_windows(one, {}, {}, HP)
    assert w == [(15, 16), (45, 46)] and per == [{"session": "", "start_s": 0.0, "end_s": 51.5, "n_windows": 2}]
    assert session_offsets({"sessions": [{"session": "s1", "offset_s": 0}, {"session": "s2"}, "x"]}) == {"s1": 0.0}
    assert session_offsets({}) == {}


def test_train_video_runs_and_time_warn_only(project: ProjectPaths, fake_gsplat: Path,
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    _video_align_run(project)
    _gpu(monkeypatch)
    # 假的訓練記錄 60 秒 = 1 分鐘 > 0.5 分鐘：只警告（錄影場景的範本設定）
    assert main(_train_args(project, fake_gsplat, "--set", "params.train.max_minutes=0.5",
                            "--set", "params.train.max_minutes_warn_only=true")) == 0
    run = _latest(project, "train")
    st = read_json(run / "stats.json")
    assert st["mode"] == "video" and st["n_val"] == 8 and st["n_images"] == 192 and st["test_every"] == 24
    assert "steps_auto" not in st and "--steps-scaler" not in st["command"]       # 預設 steps_per_image 0
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert not checks["訓練時間"]["ok"] and checks["訓練時間"]["warn_only"]


LONG = ("--set", "params.train.steps_per_image=200")               # 倍率 20：10 × 20 = 200 步，中途 40、100、140


def test_train_saves_and_evaluates_midway(project: ProjectPaths, fake_gsplat: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """拉長的訓練（第 5.30 節）：中途存檔並評估；跑完後只留最後的模型，評估的數字保留。"""
    _video_align_run(project)
    _gpu(monkeypatch)
    assert main(_train_args(project, fake_gsplat, *LONG, "--set", "params.train.max_minutes_warn_only=true")) == 0
    run = _latest(project, "train")
    st = read_json(run / "stats.json")
    cmd = st["command"]
    for flag in ("--eval-steps", "--save-steps", "--ply-steps"):
        i = cmd.index(flag)
        assert cmd[i + 1:i + 5] == ["2", "5", "7", "10"], flag
    assert [(e["step"], e["psnr"], e["num_GS"]) for e in st["progress_eval"]] == [
        (40, 20.0, 500), (100, 21.0, 501), (140, 22.0, 502), (200, 30.0, 1000)]
    assert st["psnr"] == 30.0 and st["ply_from"].endswith("point_cloud_199.ply")
    assert [p.name for p in (run / "gsplat" / "ply").iterdir()] == ["point_cloud_199.ply"]
    assert {p.name for p in (run / "gsplat" / "renders").iterdir()} == {"val_step199_0000.png", "val_step199_0001.png"}
    # 次數 0 = 不要中途存檔：指令同以前
    assert main(_train_args(project, fake_gsplat, *LONG, "--dry-run", "--set", "params.train.mid_evals=0")) == 0
    cmd = read_json(_last_run(project, "train") / "stats.json")["command"]
    assert cmd[cmd.index("--ply-steps") + 1:][:2] == ["10", "--disable-viewer"]


def test_train_crash_keeps_last_saved_model(project: ProjectPaths, fake_gsplat: Path,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """中途中斷：留下最後一次存的模型，run 是未通過（可以看過後採用），流程不會自動繼續。"""
    _video_align_run(project)
    _gpu(monkeypatch)
    (Path(str(fake_gsplat) + "_tpl") / "mode.txt").write_text("crash_mid", encoding="utf-8")
    assert main(_train_args(project, fake_gsplat, *LONG)) == 2
    run = _last_run(project, "train")
    st = read_json(run / "stats.json")
    assert st["ply_from"].endswith("point_cloud_99.ply") and st["psnr"] == 21.0
    assert (run / "point_cloud.ply").is_file() and st["gsplat_exit_code"] == 1
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert not checks["gsplat 結束碼與 PLY"]["ok"] and checks["gsplat 結束碼與 PLY"]["required"]
    assert read_latest(run.parent) is None
    assert "可用的模型是第 100 步" in (run / "run.log").read_text(encoding="utf-8")


def test_train_stops_when_model_is_broken(project: ProjectPaths, fake_gsplat: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    _video_align_run(project)
    _gpu(monkeypatch)
    (Path(str(fake_gsplat) + "_tpl") / "mode.txt").write_text("broken", encoding="utf-8")
    t0 = time.monotonic()
    assert main(_train_args(project, fake_gsplat, *LONG)) == 1
    assert time.monotonic() - t0 < 40                                          # 沒有等到假程式睡完 60 秒
    error = read_json(_last_run(project, "train") / "manifest.json")["error"]
    assert "訓練中止" in error and "第 50 步" in error and "99%" in error


def test_train_video_too_short_falls_back(project: ProjectPaths, fake_gsplat: Path,
                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """錄影 < 15 秒：沒有測試段 → 警告，改回每 test_every 張取 1 張（不另建 dataset/）。"""
    align = _video_align_run(project, n_frames=20)
    _gpu(monkeypatch, ok=False)
    assert main(_train_args(project, fake_gsplat, "--dry-run")) == 0
    run = _last_run(project, "train")
    st = read_json(run / "stats.json")
    assert st["holdout"]["applied"] is False and st["test_every"] == 8 and not (run / "dataset").exists()
    cmd = st["command"]
    assert cmd[cmd.index("--data-dir") + 1] == str(align / "dataset")
    assert _runs.read_test_list(run) == [v.name for v in _runs.test_views(align, 8)]


# ---------------------------------------------------------------- cleanup
N_BOX, N_OUT, N_CLEAR, N_BIG, N_ISO = 3000, 50, 40, 30, 5


def _dirty_model(rng: np.random.Generator) -> Gaussians:
    """盒子 + 裁切框下方的點 + 幾乎透明的點 + 過大的點 + 孤立的點。"""
    box = _gaussians(_box_points(rng, N_BOX))
    below = _gaussians(np.c_[rng.uniform(-0.1, 0.1, N_OUT), rng.uniform(-0.06, -0.04, N_OUT),
                             rng.uniform(-0.1, 0.1, N_OUT)])
    clear = _gaussians(_box_points(rng, N_CLEAR), logit=-8.0)
    big = _gaussians(_box_points(rng, N_BIG), scale=0.2)
    iso = _gaussians(np.array([[0.3, 0.3, 0.3], [-0.3, 0.3, 0.3], [0.3, 0.3, -0.3], [-0.3, 0.3, -0.3],
                               [0.0, 0.35, 0.3]]))
    return _cat(box, below, clear, big, iso)


def _no_gpu(monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    monkeypatch.setattr(f"gs3d_pipeline.steps.{step}.cuda_available", lambda: False)


def test_cleanup_without_gpu(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "cleanup")
    align = _align_run(project)
    g = _dirty_model(np.random.default_rng(5))
    train = _train_run(project, align, g)
    assert main([*_g(project), "run", "cleanup", "--scene", SCENE,
                 "--set", "params.cleanup.knn_verify_samples=50"]) == 0
    run = _latest(project, "cleanup")
    rows = load_csv(run / "filter_steps.csv")
    assert [r["step"] for r in rows] == ["輸入", "裁切", "不透明度", "尺度", "統計式離群點"]
    assert [int(r["removed"]) for r in rows[:4]] == [0, N_OUT, N_CLEAR, N_BIG]
    assert int(rows[4]["removed"]) >= N_ISO and "psnr_full_db" not in rows[0]
    st = read_json(run / "stats.json")
    assert st["input_run"] == train.name and st["align_run"] == align.name and st["rasterize_mode"] == "classic"
    assert st["n_input"] == len(g)
    assert st["n_cleaned"] == len(read_ply(run / "cleaned.ply")) == int(rows[4]["remaining"])
    assert st["n_cleaned"] >= 0.9 * N_BOX
    assert sum(b["n"] for b in st["below_crop"]["bins"]) == N_OUT
    assert st["psnr_opaque_before"] is None and st["gpu_used"]["render"] is False
    assert st["knn"]["sor"]["removed"] >= N_ISO
    cl = read_ply(run / "cleaned.ply")
    assert not np.any(np.all(np.isclose(cl.means, [0.3, 0.3, 0.3], atol=1e-6), 1))
    assert (run / "cleanup_check.jpg").is_file() and not (run / "render_compare.jpg").exists()
    man = read_json(run / "manifest.json")
    assert man["upstream"]["train"]["run"] == train.name and man["upstream"]["align"]["run"] == align.name
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["清理前後渲染比較"]["warn_only"] and not checks["清理前後渲染比較"]["ok"]


def test_cleanup_missing_recorded_align(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "cleanup")
    align = _align_run(project)
    _train_run(project, align, _gaussians(np.zeros((10, 3))), input_run="run_20991231_000000")
    assert main([*_g(project), "run", "cleanup", "--scene", SCENE]) == 1
    err = read_json(_last_run(project, "cleanup") / "manifest.json")["error"]
    assert "run_20991231_000000" in err and "gs3d runs import" in err


def test_cleanup_crop_auto(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """M6c：crop: auto 由 train 使用的 align run 的稀疏點計算；高處的孤立點在裁切時就被去掉。"""
    _no_gpu(monkeypatch, "cleanup")
    align = _align_run(project, pts=_table_sparse(np.random.default_rng(9)))
    _train_run(project, align, _dirty_model(np.random.default_rng(5)))
    assert main([*_g(project), "run", "cleanup", "--scene", SCENE, "--set", "scene.crop=auto",
                 "--set", "params.cleanup.knn_verify_samples=0"]) == 0
    run = _latest(project, "cleanup")
    st = read_json(run / "stats.json")
    assert st["crop_auto"]["source"] == "auto" and st["crop_auto"]["align_run"] == align.name
    lo, hi = np.array(st["crop"]["min"]), np.array(st["crop"]["max"])
    np.testing.assert_allclose([lo[0], hi[0], lo[2], hi[2]], [-0.344, 0.344, -0.344, 0.344], atol=0.01)
    assert lo[1] == -0.03 and 0.145 < hi[1] < 0.165
    rows = load_csv(run / "filter_steps.csv")
    assert int(rows[1]["removed"]) == N_OUT + N_ISO                       # 框下方的點 + 高處的孤立點
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["裁切框邊界"]["ok"]


def test_cleanup_crop_auto_without_table_points(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "cleanup")
    align = _align_run(project)                              # 50 個隨機點：桌面點不足
    _train_run(project, align, _gaussians(np.zeros((10, 3))))
    assert main([*_g(project), "run", "cleanup", "--scene", SCENE, "--set", "scene.crop=auto"]) == 1
    err = read_json(_last_run(project, "cleanup") / "manifest.json")["error"]
    assert "crop: auto 無法計算" in err and align.name in err and "手填方框" in err


def test_cleanup_crop_auto_room(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """M7b：type: room 的 crop: auto 用教室的做法（全部稀疏點的百分位），框包住整間教室。"""
    _no_gpu(monkeypatch, "cleanup")
    align = _align_run(project, pts=_classroom_sparse(np.random.default_rng(9)))
    _train_run(project, align, _dirty_model(np.random.default_rng(5)))
    assert main([*_g(project), "run", "cleanup", "--scene", SCENE, "--set", "scene.crop=auto",
                 "--set", "scene.type=room", "--set", "params.cleanup.knn_verify_samples=0"]) == 0
    st = read_json(_latest(project, "cleanup") / "stats.json")
    ca = st["crop_auto"]
    assert ca["source"] == "auto" and ca["method"] == "room" and ca["align_run"] == align.name
    assert ca["n_points"] == 2200 and "reach_m" in ca
    np.testing.assert_allclose(st["crop"]["min"], [-2.1, -0.05, -1.6], atol=1e-9)
    np.testing.assert_allclose(st["crop"]["max"], [2.1, 2.6, 1.6], atol=1e-9)


def test_auto_crop_of_points_scene_type(project: ProjectPaths) -> None:
    """M7b：auto_crop_of_points 依 scene_type 選做法；教室的點用物品的做法會因桌面點不足而失敗。"""
    P = load_config(project, SCENE).model.params.crop_auto
    pts = _classroom_sparse(np.random.default_rng(3))
    crop, info = _runs.auto_crop_of_points(pts, P, "測試", scene_type="room")
    assert info["source"] == "auto" and info["method"] == "room" and "reach_m" not in info
    np.testing.assert_allclose(crop["max"], [2.1, 2.6, 1.6], atol=1e-9)
    text = _runs.describe_crop(crop, info)
    assert "教室" in text and "0.5–99.5" in text and "2200" in text
    with pytest.raises(InputError, match="桌面附近"):
        _runs.auto_crop_of_points(pts, P, "測試", scene_type="object")
    with pytest.raises(InputError, match="只有 10 個"):
        _runs.auto_crop_of_points(pts[:10], P, "測試", scene_type="room")


# ---------------------------------------------------------------- evaluate
def _chain(project: ProjectPaths, *, train_passed: bool = False) -> tuple[Path, Path, Path]:
    """ingest → preprocess → sfm → align → train → cleanup 的 run 鏈（cleanup 有合成盒子的 cleaned.ply）。"""
    prev = None
    for step, name, stats in [
        ("ingest", "run_20261212_060000", {"n_groups": 60, "n_images": 120, "n_images_bad": 0, "n_images_missing": 0,
                                           "skew_ms": {"max": 3.0}}),
        ("preprocess", "run_20261212_070000", {"n_kept": 60, "n_groups": 60, "keep_ratio": 1.0}),
        ("sfm", "run_20261212_080000", {"n_registered": 120, "n_input_images": 120, "registered_ratio": 1.0,
                                        "mean_reproj_px": 0.8, "n_models": 1, "n_points3D": 5000}),
    ]:
        run = _sdir(project, step) / name
        run.mkdir(parents=True)
        _finish_run(run, {**stats, **({"input_run": prev} if prev else {})})
        set_latest(run.parent, run)
        prev = name
    align = _align_run(project)
    rng = np.random.default_rng(7)
    table = np.c_[rng.uniform(-0.3, 0.3, 5000), rng.normal(0.0, 0.0005, 5000), rng.uniform(-0.3, 0.3, 5000)]
    g = _cat(_gaussians(_box_points(rng, 20000)), _gaussians(table))
    train = _train_run(project, align, g, passed=train_passed)
    cleanup = _cleanup_run(project, train, align, g)
    return align, train, cleanup


def test_evaluate_chain_and_measure(project: ProjectPaths) -> None:
    align, train, cleanup = _chain(project)
    assert main([*_g(project), "run", "evaluate", "--scene", SCENE]) == 0
    run = _latest(project, "evaluate")
    m = read_json(run / "metrics.json")
    assert m["runs"] == {"S12": cleanup.name, "S10": train.name, "S9": align.name, "S8": "run_20261212_080000",
                         "S7": "run_20261212_070000", "S6": "run_20261212_060000"}
    assert m["s11_run"] == run.name and m["pipeline_total_s"] == pytest.approx(60.0)
    o = m["object"]
    np.testing.assert_allclose([o["length_mm"], o["width_mm"], o["height_mm"]], [210, 140, 105], rtol=0.03)
    assert o["measured_mm"] == [210, 140, 105] and max(o["err_pct"]) <= 3.0 and o["table_ring"]["n"] >= 50
    targets = {t["item"]: t for t in m["targets"]}
    assert len(targets) == 9 and targets["SfM 註冊率"]["result"] == "達成"
    assert targets["測試視角 PSNR"]["result"] == "未達" and targets["測試視角 PSNR"]["goal"] == "≥ 28.0 dB"
    assert targets["測試視角 PSNR"]["note"] == "S10 未達門檻，latest 由使用者採用"
    assert targets["網頁模型大小"]["goal"] == "< 100 MB" and targets["物體尺寸誤差"]["result"] == "達成"
    steps = {s["tag"]: s for s in m["steps"]}
    assert steps["S10"]["status"] == "未達門檻，使用者採用" and steps["S9"]["status"] == "通過"
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["上游各步通過門檻"]["warn_only"] and "S10" in checks["上游各步通過門檻"]["detail"]
    assert checks["找到物體"]["ok"] and checks["物體尺寸"]["ok"]
    summary = (run / "summary.md").read_text(encoding="utf-8")
    assert summary.startswith(f"# {SCENE} 評估摘要") and "| 測試視角 PSNR | 22.00 dB | ≥ 28.0 dB | 未達 |" in summary
    assert load_csv(run / "components.csv")[0]["measured"] == "True" and (run / "measure_check.jpg").is_file()
    st = read_json(run / "stats.json")
    assert st["input_run"] == cleanup.name and st["object"]["n_gaussians"] == o["n_gaussians"]


def test_evaluate_multi_objects(project: ProjectPaths) -> None:
    """M6c：場景檔 measured.objects —— 兩個盒子各自配對與檢查；尺寸寫錯、多列一個物體時不通過。"""
    _, _, cleanup = _chain(project)
    rng = np.random.default_rng(13)
    write_ply(cleanup / "cleaned.ply", _cat(read_ply(cleanup / "cleaned.ply"),
                                            _gaussians(_small_box_points(rng, 8000, 0.25))))
    base = [*_g(project), "run", "evaluate", "--scene", SCENE, "--set", "scene.measured.object_dims_mm=null"]
    # 實測高度含板子厚度（合成板子 thickness_mm 2.4 → table_y_m = −2.4 mm）：小盒子 52 + 2.4 ≈ 54 mm
    objs = "[{name: big, dims_mm: [210, 140, 105]}, {name: small, dims_mm: [60, 80, 54]}]"
    assert main([*base, "--set", f"scene.measured.objects={objs}"]) == 0
    run = _latest(project, "evaluate")
    m = read_json(run / "metrics.json")
    out = {o["name"]: o for o in m["objects"]}
    assert (out["big"]["component"], out["small"]["component"]) == (1, 2)
    assert out["big"]["ok"] and out["small"]["ok"] and max(out["small"]["err_pct"]) < 2.0
    assert m["object"]["measured_mm"] is None and m["object"]["n_gaussians"] > 10000      # 側視圖仍是最大的一團
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["物體尺寸：big"]["ok"] and checks["物體尺寸：small"]["ok"] and "物體尺寸" not in checks
    assert [r["name"] for r in load_csv(run / "components.csv")] == ["big", "small"]
    target = next(t for t in m["targets"] if t["item"] == "物體尺寸誤差")
    assert target["result"] == "達成" and "配對 2/2" in target["value"]
    summary = (run / "summary.md").read_text(encoding="utf-8")
    assert "## 各物體" in summary and "| small | #2 |" in summary and "未提供" not in summary

    objs = ("[{name: big, dims_mm: [210, 140, 105]}, {name: small, dims_mm: [60, 80, 80]}, "
            "{name: ghost, dims_mm: [30, 30, 30]}]")
    assert main([*base, "--set", f"scene.measured.objects={objs}"]) == 2
    run = _last_run(project, "evaluate")
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["物體尺寸：big"]["ok"] and not checks["物體尺寸：small"]["ok"]
    assert not checks["物體尺寸：ghost"]["ok"] and "沒有配對到" in checks["物體尺寸：ghost"]["detail"]
    m = read_json(run / "metrics.json")
    assert next(o for o in m["objects"] if o["name"] == "ghost")["component"] is None
    target = next(t for t in m["targets"] if t["item"] == "物體尺寸誤差")
    assert target["result"] == "未達" and "配對 2/3" in target["value"]


def _room_gaussians(rng: np.random.Generator) -> Gaussians:
    """合成教室（M7d）：x ±4、z ±3、高 3 m 的四面牆、地板、天花板，兩排桌子（x ±1～±3、z 1.0–1.6、高 0.75 m）。

    地板 y = −0.0024（合成板子的厚度）；_align_run 的相機位置（x 0、z −0.6～−0.75）在走道上。
    """
    fy = -0.0024

    def wall_x(x: float) -> np.ndarray:
        return np.c_[x + rng.normal(0, 0.003, 9000), rng.uniform(0, 3, 9000) + fy, rng.uniform(-3, 3, 9000)]

    def wall_z(z: float) -> np.ndarray:
        return np.c_[rng.uniform(-4, 4, 9000), rng.uniform(0, 3, 9000) + fy, z + rng.normal(0, 0.003, 9000)]

    floor = np.c_[rng.uniform(-4, 4, 8000), np.full(8000, fy), rng.uniform(-3, 3, 8000)]
    ceiling = np.c_[rng.uniform(-4, 4, 8000), np.full(8000, 3.0 + fy), rng.uniform(-3, 3, 8000)]
    dx = np.where(rng.random(24000) < 0.5, -1.0, 1.0) * rng.uniform(1, 3, 24000)
    desks = np.c_[dx, rng.uniform(0, 0.75, 24000) + fy, rng.uniform(1.0, 1.6, 24000)]
    return _gaussians(np.vstack([wall_x(-4), wall_x(4), wall_z(-3), wall_z(3), floor, ceiling, desks]))


def test_evaluate_room(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """M7d：場景 type: room —— 量房間的長寬高、平面圖、可走範圍；不寫 components.csv、measure_check.jpg。"""
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)      # 單元測試不用 GPU（GPU 版在 tests/gpu）
    _, _, cleanup = _chain(project)
    write_ply(cleanup / "cleaned.ply", _room_gaussians(np.random.default_rng(21)))
    base = [*_g(project), "run", "evaluate", "--scene", SCENE, "--set", "scene.type=room",
            "--set", "scene.crop={min: [-4.5, -0.1, -3.5], max: [4.5, 3.2, 3.5]}"]
    assert main([*base, "--set", "scene.measured.room_dims_m=[6.0, 8.0, 3.0]"]) == 0
    run = _latest(project, "evaluate")
    m = read_json(run / "metrics.json")
    r = m["room"]
    assert m["object"] is None and m["components"] == [] and abs(r["yaw_deg"]) <= 0.5
    np.testing.assert_allclose([r["length_m"], r["width_m"], r["height_m"]], [8.0, 6.0, 3.0], atol=0.02)
    assert r["measured_m"] == [6.0, 8.0, 3.0] and max(r["err_pct"]) < 0.5 and r["floor_y_m"] == pytest.approx(-0.0024)
    w = r["walkable"]
    assert (w["nx"], w["nz"], w["cell_m"], w["n_cameras"], w["camera_free_ratio"]) == (180, 140, 0.05, 16, 1.0)
    assert w["area_m2"] == pytest.approx(w["n_cells"] * 0.05 ** 2) and 20 < w["area_m2"] < 48
    targets = {t["item"]: t for t in m["targets"]}
    assert len(targets) == 9 and "物體尺寸誤差" not in targets
    assert targets["房間尺寸誤差"]["result"] == "只列出" and targets["房間尺寸誤差"]["goal"] == "只列出（不當門檻）"
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["找到房間"]["ok"] and not checks["找到房間"]["warn_only"] and "找到物體" not in checks
    assert checks["房間尺寸"]["ok"] and checks["房間尺寸"]["warn_only"] and "只列出" in checks["房間尺寸"]["detail"]
    assert checks["相機位置在空地上"]["ok"] and "16/16" in checks["相機位置在空地上"]["detail"]
    assert all((run / f).is_file() for f in ("floorplan.png", "room_check.jpg", "walkable.json"))
    assert not (run / "components.csv").exists() and not (run / "measure_check.jpg").exists()
    wj = read_json(run / "walkable.json")
    assert (wj["nx"], wj["nz"], wj["cleanup_run"], wj["evaluate_run"]) == (180, 140, cleanup.name, run.name)
    assert len(wj["rows"]) == 140 and {len(s) for s in wj["rows"]} == {180}
    assert sum(s.count("1") for s in wj["rows"]) == w["n_cells"] and wj["rows"][56][90] == "1"   # 相機位置
    st = read_json(run / "stats.json")
    assert st["gpu_used"] == {"floor_grid": False} and st["object"] is None and st["room"] == r
    summary = (run / "summary.md").read_text(encoding="utf-8")
    assert "## 房間尺寸" in summary and "## 可走範圍" in summary and "## 物體尺寸" not in summary
    assert "| 實測（m，長寬由大到小） | 8.00 | 6.00 | 3.00 |" in summary

    # 沒有實測值：「房間尺寸」只警告，提醒填入
    assert main(base) == 0
    run = _last_run(project, "evaluate")
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert not checks["房間尺寸"]["ok"] and "measured.room_dims_m" in checks["房間尺寸"]["detail"]
    m = read_json(run / "metrics.json")
    assert m["room"]["measured_m"] is None and m["room"]["err_pct"] is None
    target = next(t for t in m["targets"] if t["item"] == "房間尺寸誤差")
    assert (target["result"], target["note"]) == ("未量測", "沒有實測值")
    assert "| 實測（m） | 未提供 | 未提供 | 未提供 |" in (run / "summary.md").read_text(encoding="utf-8")

    # 量不到房間（只有貼著地板的點）：「找到房間」未過，仍輸出平面圖與 walkable.json
    rng = np.random.default_rng(22)
    write_ply(cleanup / "cleaned.ply", _gaussians(np.c_[rng.uniform(-1, 1, 500), np.full(500, 0.05),
                                                       rng.uniform(-1, 1, 500)]))
    assert main(base) == 2
    run = _last_run(project, "evaluate")
    m = read_json(run / "metrics.json")
    assert m["room"] is None and m["object"] is None
    assert next(t for t in m["targets"] if t["item"] == "房間尺寸誤差")["note"] == "沒有量到房間"
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert not checks["找到房間"]["ok"] and "找不到牆" in checks["找到房間"]["detail"]
    assert (run / "floorplan.png").is_file() and (run / "walkable.json").is_file()
    assert not (run / "room_check.jpg").exists()
    assert "沒有量到房間" in (run / "summary.md").read_text(encoding="utf-8")


def test_evaluate_broken_chain(project: ProjectPaths) -> None:
    _, _, cleanup = _chain(project, train_passed=True)
    st = read_json(cleanup / "stats.json")
    _write_json(cleanup / "stats.json", {**st, "input_run": "run_20991231_000000"})
    assert main([*_g(project), "run", "evaluate", "--scene", SCENE]) == 0          # 只警告
    m = read_json(_latest(project, "evaluate") / "metrics.json")
    assert list(m["runs"]) == ["S12"]
    detail = next(c for c in read_json(_latest(project, "evaluate") / "checks.json")["checks"]
                  if c["name"] == "上游各步通過門檻")["detail"]
    assert "追溯不到" in detail and "S10" in detail
    assert next(t for t in m["targets"] if t["item"] == "測試視角 PSNR")["result"] == "未量測"


def test_evaluate_pure_functions() -> None:
    assert EV.fmt(None) == "—" and EV.fmt(0.12345, ".1%") == "12.3%" and EV.fmt("x", ".2f", " s") == "x s"
    assert EV.step_metrics("S7", {"n_kept": 8, "n_groups": 10, "keep_ratio": 0.8}) == "保留 8/10 組（80.0%）"
    assert EV.step_metrics("S99", {}) == ""
    by_tag = {"S10": {"checks": {"passed": False}, "is_latest": False}}
    assert EV.adopted_note(by_tag, "S10") == "S10 未達門檻，此 run 不是 latest" and EV.adopted_note(by_tag, "S9") == ""
    m = {"scene": "s", "generated": "t", "s11_run": "r", "runs": {"S12": "a"}, "targets": [], "object": None,
         "steps": [{"tag": "S12", "run": "a", "status": "通過", "metrics_line": "", "total_s": None}],
         "pipeline_total_s": 120.0}
    text = EV.summary_text(m)
    assert "沒有量到物體。" in text and "| S12 | a | 通過 |  | — |" in text and "合計 2.0 分鐘" in text
    # M6e：流程自動採用
    by_tag = {"S10": {"checks": {"passed": False}, "is_latest": True, "adopted_by": "pipeline"}}
    assert EV.adopted_note(by_tag, "S10") == "S10 未達門檻，latest 由流程自動採用"
    by_tag = {"S10": {"checks": {"passed": False}, "is_latest": True}}
    assert EV.adopted_note(by_tag, "S10") == "S10 未達門檻，latest 由使用者採用"


def test_evaluate_video_step_metrics() -> None:
    """M6e：錄影模式的 S6 / S7 用錄影的鍵（不再出現「None 組」）；照片模式不變。"""
    s6 = {"mode": "video", "session": "20261214_140136", "n_segments": 9, "n_frames": 28534, "duration_s": 501.2,
          "n_frames_bad": 0, "overlap_ratio": 0.998}
    assert EV.step_metrics("S6", s6) == ("20261214_140136：9 個片段 / 28534 張影格（501.2 秒），有問題 0，"
                                         "兩台重疊 99.8%")
    s7 = {"mode": "video", "n_kept": 1558, "n_frames": 28534, "keep_ratio": 0.0546,
          "n_kept_per_cam": {"cam0": 711, "cam1": 847}, "sessions": [{}, {}]}
    assert EV.step_metrics("S7", s7) == "保留 1558/28534 張影格（5.5%；cam0 711、cam1 847），合併 2 段錄影"
    assert "合併" not in EV.step_metrics("S7", {**s7, "sessions": [{}]})
    assert "None" not in EV.step_metrics("S6", s6) + EV.step_metrics("S7", s7)


def test_evaluate_trace_multi_session(project: ProjectPaths) -> None:
    """M6e：preprocess 合併多段錄影（stats 有 input_runs）時，每一段的 ingest run 各一筆，依時間排序。"""
    names = {"cleanup": "run_20261216_120000", "train": "run_20261216_110000", "align": "run_20261216_100000",
             "sfm": "run_20261216_090000", "preprocess": "run_20261216_080000"}
    ups = {"cleanup": "train", "train": "align", "align": "sfm", "sfm": "preprocess"}
    for step, name in names.items():
        _finish_run(_sdir(project, step) / name, {"input_run": names.get(ups.get(step, ""), "run_20261216_060000")})
    pre = _sdir(project, "preprocess") / names["preprocess"]
    i1, i2 = "run_20261216_060000", "run_20261216_070000"
    _finish_run(pre, {"mode": "video", "input_run": i1, "input_runs": [i1, i2]})
    _finish_run(_sdir(project, "ingest") / i1, {"mode": "video", "session": "a"}, passed=False, total_s=5.0)
    _write_json(_sdir(project, "ingest") / i1 / "manifest.json", {"status": "failed", "adopted": {"by": "pipeline"}})
    _finish_run(_sdir(project, "ingest") / i2, {"mode": "video", "session": "b"}, total_s=7.0)
    set_latest(_sdir(project, "ingest"), _sdir(project, "ingest") / i2)
    chain = EV.trace_runs(project.runs_dir, SCENE, _sdir(project, "cleanup") / names["cleanup"],
                          logging.getLogger("test"))
    assert [c["tag"] for c in chain] == ["S12", "S10", "S9", "S8", "S7", "S6", "S6"]
    assert [c["run_dir"].name for c in chain[-2:]] == [i2, i1]          # summary.md 由後往前列 → i1、i2
    assert chain[-1]["adopted_by"] == "pipeline" and not chain[-1]["is_latest"] and chain[-2]["is_latest"]
    # 單段：同 M6e 之前（input_runs 只有一個或沒有時只追 input_run）
    _finish_run(pre, {"mode": "video", "input_run": i1})
    chain = EV.trace_runs(project.runs_dir, SCENE, _sdir(project, "cleanup") / names["cleanup"],
                          logging.getLogger("test"))
    assert [c["run_dir"].name for c in chain if c["tag"] == "S6"] == [i1]


def test_camera_centers(project: ProjectPaths) -> None:
    """M6e：自動裁切框用的相機中心 = −Rᵀt（合成的 align run：R = I、t = (0, −0.2, 0.6 + 0.01k)）。"""
    align = _align_run(project)
    c = _runs.camera_centers(read_model_bin(align / "dataset" / "sparse" / "0"))
    assert c.shape == (N_IMG, 3)
    np.testing.assert_allclose(c[:, :2], np.tile([0.0, 0.2], (N_IMG, 1)))
    np.testing.assert_allclose(c[:, 2], -(0.6 + 0.01 * np.arange(N_IMG)))


# ---------------------------------------------------------------- export
def _web_dir(tmp_path: Path) -> Path:
    web = tmp_path / "web"
    web.mkdir()
    shutil.copy(REPO_ROOT / "web" / "index.html", web / "index.html")
    return web


def test_export_without_gpu(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "export")
    _, _, cleanup = _chain(project)
    web = _web_dir(tmp_path)
    assert main([*_g(project), "run", "export", "--scene", SCENE, "--set", f"params.export.web_dir={web}"]) == 0
    run = _latest(project, "export")
    g = read_ply(cleanup / "cleaned.ply")
    arr, _, _, _ = to_splat(g, True)
    back = read_splat(run / f"{SCENE}.splat")
    assert back.tobytes() == arr.tobytes()
    st = read_json(run / "stats.json")
    assert st["input_run"] == cleanup.name and st["n_gaussians"] == len(g) and st["readback"]["pos_err_m"] == 0.0
    assert st["render_compare"] == {} and st["gpu_used"] == {"render": False} and st["rasterize_mode"] == "classic"
    assert st["web_assets"] == (web / "assets").as_posix() and st["site"].endswith(f"{run.name}/site")
    cfg = read_json(web / "assets" / f"{SCENE}.json")
    assert cfg == st["web_config"] == read_json(run / f"{SCENE}.json")
    assert cfg["position"] == [0.45, 0.35, 0.45] and cfg["antialiased"] is False and cfg["object_dims_mm"] is None
    assert not {"type", "room", "walk", "tour"} & set(cfg) and "room_web" not in st      # 物品場景不加教室的鍵（M7e）
    assert (web / "assets" / f"{SCENE}.splat").samefile(run / f"{SCENE}.splat")
    html = (run / "site" / "index.html").read_text(encoding="utf-8")
    assert f'<meta name="default-scene" content="{SCENE}">' in html and (run / "site" / ".nojekyll").is_file()
    assert EX.check_site(run / "site", SCENE, run / f"{SCENE}.splat")[0]


def test_export_fails_size_keeps_web(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "export")
    _chain(project)
    web = _web_dir(tmp_path)
    assert main([*_g(project), "run", "export", "--scene", SCENE, "--set", f"params.export.web_dir={web}",
                 "--set", "params.export.max_size_mb=0.0001", "--set", "params.export.trim_to_max_size=false"]) == 2
    run = _last_run(project, "export")
    assert not (web / "assets").exists() and not (run / "site").exists()
    st = read_json(run / "stats.json")
    assert st["web_assets"] is None and st["site"] is None and (run / f"{SCENE}.json").is_file()
    assert read_latest(run.parent) is None


def test_export_no_latest_keeps_web(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M7e：--no-latest 不更新 web/assets/，只產生 run 內的 site/。"""
    _no_gpu(monkeypatch, "export")
    _chain(project)
    web = _web_dir(tmp_path)
    assert main([*_g(project), "run", "export", "--scene", SCENE, "--set", f"params.export.web_dir={web}",
                 "--no-latest"]) == 0
    run = _last_run(project, "export")
    assert not (web / "assets").exists() and (run / "site" / "assets" / f"{SCENE}.splat").is_file()
    st = read_json(run / "stats.json")
    assert st["web_assets"] is None and st["site"].endswith(f"{run.name}/site") and read_latest(run.parent) is None


def test_export_room(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M7e：教室場景 —— 網頁設定的 type、room、walk、tour；可走範圍放進 run、site/、web/assets/；三項只警告的檢查。"""
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    _no_gpu(monkeypatch, "export")
    _, _, cleanup = _chain(project)
    write_ply(cleanup / "cleaned.ply", _room_gaussians(np.random.default_rng(21)))
    room = ["--set", "scene.type=room", "--set", "scene.crop={min: [-4.5, -0.1, -3.5], max: [4.5, 3.2, 3.5]}"]
    assert main([*_g(project), "run", "evaluate", "--scene", SCENE, *room]) == 0
    ev = _latest(project, "evaluate")
    r = read_json(ev / "metrics.json")["room"]
    web = _web_dir(tmp_path)
    base = [*_g(project), "run", "export", "--scene", SCENE, "--set", f"params.export.web_dir={web}", *room]
    tour = ("scene.viewer.tour=[{name: 走道, position: [0.02, -0.68], look_at: [0.0, 1.2, -3.0]}, "
            "{name: 桌子, position: [2.0, 1.3], look_at: [0.0, 1.2, 0.0]}]")
    assert main([*base, "--set", tour, "--set", "scene.viewer.eye_height_m=1.6"]) == 0
    run = _latest(project, "export")
    wf = f"{SCENE}_walkable.json"
    cfg = read_json(run / f"{SCENE}.json")
    assert cfg["type"] == "room" and cfg["room"] == {k: r[k] for k in EX.ROOM_WEB_KEYS}
    assert cfg["walk"] == {"file": wf, "floor_y": pytest.approx(-0.0024), "eye_height_m": 1.6, "speed_mps": 1.2,
                           "fov_deg": 60.0, "evaluate_run": ev.name, "crop_xz": [[-4.5, -3.5], [4.5, 3.5]]}
    assert cfg["tour"] == [{"name": "走道", "position": [0.02, -0.68], "look_at": [0.0, 1.2, -3.0]},
                           {"name": "桌子", "position": [2.0, 1.3], "look_at": [0.0, 1.2, 0.0]}]
    assert (run / wf).read_text(encoding="utf-8") == (ev / "walkable.json").read_text(encoding="utf-8")
    assert (web / "assets" / wf).is_file() and read_json(web / "assets" / f"{SCENE}.json") == cfg
    ok, detail = EX.check_site(run / "site", SCENE, run / f"{SCENE}.splat")
    assert ok and "5 個檔案" in detail and f"assets/{wf}" in detail
    st = read_json(run / "stats.json")
    assert st["room_web"] == {"evaluate_run": ev.name, "walkable": wf, "walkable_cleanup_run": cleanup.name,
                              "n_walkable": r["walkable"]["n_cells"], "tour_not_walkable": ["桌子"]}
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["可走範圍"]["ok"] and checks["可走範圍"]["warn_only"] and checks["可走範圍與模型一致"]["ok"]
    tc = checks["導覽點在可走範圍內"]
    assert not tc["ok"] and tc["warn_only"] and "1/2" in tc["detail"] and "桌子" in tc["detail"]
    (run / "site" / "assets" / wf).unlink()                       # site/ 少了可走範圍：檢查不通過（部署也會擋）
    assert EX.check_site(run / "site", SCENE, run / f"{SCENE}.splat") == (False, f"缺少 ['assets/{wf}']")

    # 指定別的 evaluate run（--no-latest：web/assets/ 不變）：可走範圍由別的 cleanup run 算出 → 只警告、照樣使用
    other = ev.parent / "run_20991231_000000"
    shutil.copytree(ev, other)
    wj = read_json(other / "walkable.json")
    _write_json(other / "walkable.json", {**wj, "cleanup_run": "run_20000101_000000"})
    pick = ["--no-latest", "--set", f"params.export.evaluate_run={other.name}"]
    assert main([*base, *pick]) == 0
    run2 = _last_run(project, "export")
    cfg2 = read_json(run2 / f"{SCENE}.json")
    assert cfg2["walk"]["evaluate_run"] == other.name and cfg2["walk"]["file"] == wf and cfg2["tour"] == []
    assert read_json(web / "assets" / f"{SCENE}.json") == cfg and (run2 / "site" / "assets" / wf).is_file()
    checks = {c["name"]: c for c in read_json(run2 / "checks.json")["checks"]}
    mc = checks["可走範圍與模型一致"]
    assert not mc["ok"] and mc["warn_only"] and "run_20000101_000000" in mc["detail"]
    assert "導覽點在可走範圍內" not in checks

    # 沒有可走的格子：網頁只限制在裁切框內（walk.file = null，不複製）
    _write_json(other / "walkable.json", {**wj, "rows": ["0" * wj["nx"]] * wj["nz"]})
    assert main([*base, *pick]) == 0
    run3 = _last_run(project, "export")
    cfg3 = read_json(run3 / f"{SCENE}.json")
    assert cfg3["walk"]["file"] is None and not (run3 / wf).exists() and not (run3 / "site" / "assets" / wf).exists()
    checks = {c["name"]: c for c in read_json(run3 / "checks.json")["checks"]}
    assert not checks["可走範圍"]["ok"] and "沒有可走的格子" in checks["可走範圍"]["detail"]
    assert "可走範圍與模型一致" not in checks and read_json(run3 / "stats.json")["room_web"]["n_walkable"] == 0

    # 指定的 evaluate run 不存在：執行錯誤
    assert main([*base, "--no-latest", "--set", "params.export.evaluate_run=run_20990101_000000"]) == 1


def test_export_trims_to_max_size(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M6c：超過大小上限時依重要度只保留前 ⌊上限 / 32 bytes⌋ 顆（只警告）；不依重要度排序時不裁減。"""
    _no_gpu(monkeypatch, "export")
    _, _, cleanup = _chain(project)
    web = _web_dir(tmp_path)
    args = [*_g(project), "run", "export", "--scene", SCENE, "--set", f"params.export.web_dir={web}",
            "--set", "params.export.max_size_mb=0.32"]
    assert main(args) == 0
    run = _latest(project, "export")
    g = read_ply(cleanup / "cleaned.ply")
    arr, _, _, _ = to_splat(g, True)
    assert len(g) == 25000 and (run / f"{SCENE}.splat").stat().st_size == 320000
    assert read_splat(run / f"{SCENE}.splat").tobytes() == arr[:10000].tobytes()
    st = read_json(run / "stats.json")
    assert st["trim"] == {"n_before": 25000, "n_after": 10000, "dropped": 15000, "dropped_ratio": pytest.approx(0.6),
                          "max_size_mb": 0.32}
    assert st["n_gaussians"] == st["web_config"]["n_gaussians"] == 10000 and st["readback"]["pos_err_m"] == 0.0
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["裁減到大小上限"]["warn_only"] and not checks["裁減到大小上限"]["ok"]
    assert checks[".splat 大小"]["ok"] and checks["讀回：檔案長度"]["ok"] and checks["讀回：位置"]["ok"]

    assert main([*args, "--set", "params.export.sort_by_importance=false"]) == 2
    st = read_json(_last_run(project, "export") / "stats.json")
    assert "trim" not in st and st["n_gaussians"] == 25000


def test_export_site_helpers(tmp_path: Path) -> None:
    splat = tmp_path / "x.splat"
    splat.write_bytes(b"\0" * 64)
    index = tmp_path / "index.html"
    index.write_text('<head><meta name="default-scene" content="old"></head>', encoding="utf-8")
    site = EX.build_site(index, tmp_path / "run", "s1", splat, {"scene": "s1"})
    ok, detail = EX.check_site(site, "s1", splat)
    assert ok and "4 個檔案" in detail
    (site / "assets" / "s1.json").unlink()
    assert EX.check_site(site, "s1", splat) == (False, "缺少 ['assets/s1.json']")
    # M7e：網頁設定有 walk.file 時多一個可走範圍；檔名要是 <場景>_walkable.json
    walk = tmp_path / "walk.json"
    walk.write_text('{"rows": ["1"]}', encoding="utf-8")
    site3 = EX.build_site(index, tmp_path / "run3", "s1", splat, {"walk": {"file": "s1_walkable.json"}},
                          {"s1_walkable.json": walk})
    ok, detail = EX.check_site(site3, "s1", splat)
    assert ok and "5 個檔案" in detail
    assert (site3 / "assets" / "s1_walkable.json").read_text(encoding="utf-8") == '{"rows": ["1"]}'
    assert EX.site_files("s1", {"walk": {"file": None}}) == EX.site_files("s1", {})
    (site3 / "assets" / "s1.json").write_text('{"walk": {"file": "../x.json"}}', encoding="utf-8")
    assert not EX.check_site(site3, "s1", splat)[0]
    index.write_text("<head></head>", encoding="utf-8")
    with pytest.raises(InputError, match="default-scene"):
        EX.build_site(index, tmp_path / "run2", "s1", splat, {})


def test_viewer_html_room_mode() -> None:
    """M7e：檢視器只有一個 default-scene（build_site 依賴）；教室模式用 OrbitControls、讀 walk 與 tour。"""
    html = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert len(EX.META_RE.findall(html)) == 1
    assert '"three/addons/": "https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/"' in html
    assert 'import("three/addons/controls/OrbitControls.js")' in html and "useBuiltInControls: false" in html
    for key in ("cfg.type === \"room\"", "W.file", "W.floor_y", "W.eye_height_m", "W.speed_mps", "W.fov_deg",
                "W.crop_xz", "cfg.tour", "cfg.room"):
        assert key in html, key


# ---------------------------------------------------------------- dense
def _dense_ws(project: ProjectPaths, align: Path, name: str = "run_20261212_061123") -> Path:
    """之前的 dense run：dense/fused.ply（板子平面 + 盒子 + 框外的點）與 dense/meshed-poisson.ply。"""
    run = _sdir(project, "dense") / name
    ws = run / "dense"
    ws.mkdir(parents=True)
    rng = np.random.default_rng(11)
    board = np.c_[rng.uniform(-0.17, 0.17, 4000), rng.normal(0.0, 0.0003, 4000), rng.uniform(-0.125, 0.125, 4000)]
    box = _box_points(rng, 6000, center_z=0.25)
    outside = np.c_[np.full(300, 0.6), rng.uniform(0, 0.1, 300), rng.uniform(-0.1, 0.1, 300)]
    pts = np.vstack([board, box, outside])
    dt = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("nx", "<f4"), ("ny", "<f4"), ("nz", "<f4"),
                   ("red", "u1"), ("green", "u1"), ("blue", "u1")])
    v = np.zeros(len(pts), dt)
    v["x"], v["y"], v["z"] = pts.T
    v["ny"], v["red"], v["green"], v["blue"] = 1.0, 200, 180, 160
    write_ply_any(ws / "fused.ply", v)
    mv = np.zeros(5, np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4")]))
    mv["x"], mv["y"], mv["z"] = [0.0, 0.1, 0.0, 0.6, 0.7], [0.0, 0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.1, 0.0, 0.0]
    write_ply_any(ws / "meshed-poisson.ply", mv, np.array([[0, 1, 2], [1, 3, 4]]))
    _finish_run(run, {"input_run": align.name, "gpu_used": {"patch_match_stereo": True}})
    return run


def test_dense_reuse(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "dense")
    align = _align_run(project)
    prev = _dense_ws(project, align)
    assert main([*_g(project), "run", "dense", "--scene", SCENE, "--reuse-dense", prev.name,
                 "--set", "params.dense.min_points_in_crop=100"]) == 0
    run = _latest(project, "dense")
    st = read_json(run / "stats.json")
    assert st["reuse_dense"] == prev.name and st["input_run"] == align.name
    assert st["workspace"] == f"runs/11_dense/{SCENE}/{prev.name}/dense"
    assert st["dataset"] == f"runs/09_align/{SCENE}/{align.name}/dataset"
    assert (st["n_fused"], st["n_crop"]) == (10300, 10000)                   # 框外的 300 點裁掉
    assert len(read_ply_any(run / "fused_crop.ply")["vertex"]) == 10000
    assert st["meshes"]["poisson"]["ok"] and st["meshes"]["poisson"]["crop_faces"] == 1
    assert st["meshes"]["delaunay"] == {"ok": False, "reason": "沒有輸出檔"}
    assert (run / "mesh_poisson_crop.ply").is_file() and not (prev / "mesh_poisson_crop.ply").exists()
    o = st["object"]
    np.testing.assert_allclose([o["length_mm"], o["width_mm"]], [210, 140], rtol=0.03)
    assert abs(st["board_plane"]["y_median_mm"]) < 0.1 and st["board_plane"]["n"] >= 1000
    assert st["vs_3dgs"] is None and st["nn"] is None and st["gpu_used"]["patch_match_stereo"] is True
    assert st["gpu_used"]["render"] is False and (run / "dense_measure.jpg").is_file()
    checks = {c["name"]: c for c in read_json(run / "checks.json")["checks"]}
    assert checks["板子平面高度（S9 對齊驗證）"]["ok"] and checks["網格"]["ok"] and checks["找到物體"]["ok"]
    assert "COLMAP 參數名稱" not in checks


def test_dense_reuse_crop_auto(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """M6c：crop: auto 由 align run 計算（約 ±0.344 m、高 0.154 m），同樣裁掉框外的 300 點。"""
    _no_gpu(monkeypatch, "dense")
    align = _align_run(project, pts=_table_sparse(np.random.default_rng(9)))
    prev = _dense_ws(project, align)
    assert main([*_g(project), "run", "dense", "--scene", SCENE, "--reuse-dense", prev.name,
                 "--set", "params.dense.min_points_in_crop=100", "--set", "scene.crop=auto"]) == 0
    st = read_json(_latest(project, "dense") / "stats.json")
    assert (st["n_fused"], st["n_crop"]) == (10300, 10000)
    assert st["crop_auto"]["align_run"] == align.name and st["crop"]["min"][1] == -0.03


def test_dense_reuse_errors(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_gpu(monkeypatch, "dense")
    align = _align_run(project)
    prev = _dense_ws(project, align)
    (prev / "dense" / "fused.ply").unlink()
    assert main([*_g(project), "run", "dense", "--scene", SCENE, "--reuse-dense", prev.name]) == 1
    assert "無法沿用" in read_json(_last_run(project, "dense") / "manifest.json")["error"]
    assert main([*_g(project), "run", "dense", "--scene", SCENE, "--reuse-dense", prev.name, "--dry-run"]) == 1


def test_dense_dry_run(project: ProjectPaths, fake_colmap: Path) -> None:
    align = _align_run(project)
    assert main([*_g(project), "run", "dense", "--scene", SCENE, "--dry-run",
                 "--set", f"pipeline.colmap.bin={fake_colmap}"]) == 0
    run = _last_run(project, "dense")
    assert read_latest(run.parent) is None and read_json(run / "manifest.json")["status"] == "dry_run"
    cmds = [shlex.split(x) for x in (run / "commands.txt").read_text(encoding="utf-8").splitlines()]
    assert [c[1] for c in cmds] == ["image_undistorter", "patch_match_stereo", "stereo_fusion", "poisson_mesher",
                                    "delaunay_mesher"]
    assert cmds[0][cmds[0].index("--image_path") + 1] == str(align / "dataset" / "images")
    assert cmds[3][cmds[3].index("--input_path") + 1] == str(run / "fused_crop.ply")
    st = read_json(run / "stats.json")
    assert st["dry_run"] is True and st["meshers"] == ["poisson", "delaunay"] and len(st["commands"]) == 5
    assert (run / "logs" / "help_patch_match_stereo.log").is_file() and not (run / "dense").exists()
