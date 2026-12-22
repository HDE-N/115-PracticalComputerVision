"""adapters/gsplat.py：指令組成（各設定組、data_factor、steps_scaler）、--help 參數名稱比對、記錄解析、輸出檔（M3）。

不執行 gsplat；設定取自本專案 configs/（conftest 的 project 複製）。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from conftest import SCENE
from gs3d_pipeline.adapters import gsplat as G
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.config.schema import TrainerConfig
from gs3d_pipeline.core.gs_ply import Gaussians, read_ply
from gs3d_pipeline.runtime.paths import ProjectPaths

PY, GS = "/usr/bin/python3", Path("/opt/gsplat")
DATA, RES = Path("/w/align/dataset"), Path("/w/train/gsplat")


def _tc(project: ProjectPaths, *sets: str) -> TrainerConfig:
    return load_config(project, SCENE, list(sets)).model.pipeline.trainer


def _plan(tc: TrainerConfig, data: Path = DATA) -> G.TrainPlan:
    return G.plan_training(tc, python=PY, gsplat_dir=GS, data_dir=data, result_dir=RES)


BASE = [PY, "/opt/gsplat/examples/simple_trainer.py", "default", "--data-dir", str(DATA), "--data-factor", "1",
        "--result-dir", str(RES), "--test-every", "8", "--no-normalize-world-space", "--max-steps", "30000",
        "--eval-steps", "30000", "--save-steps", "30000", "--save-ply", "--ply-steps", "30000", "--disable-viewer",
        "--disable-video"]


def test_plan_bilagrid_aa_matches_original_layout(project: ProjectPaths) -> None:
    # 同原資料夾 run_20261212_092212 的 stats.json command（路徑不同）
    p = _plan(_tc(project))
    assert p.cmd == [*BASE, "--use-bilateral-grid", "--antialiased"]
    assert (p.preset, p.strategy, p.steps_scaler, p.eff_steps, p.last_step) == ("bilagrid_aa", "default", 1.0,
                                                                                30000, 29999)
    assert p.preset_args == ["--use-bilateral-grid", "--antialiased"]
    assert p.script == GS / "examples" / "simple_trainer.py" and not p.normalizes_world
    assert p.help_command() == [PY, str(p.script), "default", "--help"]


def test_plan_presets(project: ProjectPaths) -> None:
    p = _plan(_tc(project, "pipeline.trainer.preset=baseline"))
    assert p.cmd == BASE and p.preset_args == []
    p = _plan(_tc(project, "pipeline.trainer.preset=mcmc"))
    assert p.strategy == "mcmc" and p.cmd[2] == "mcmc" and p.cmd[-2:] == ["--strategy.cap-max", "3000000"]
    p = _plan(_tc(project, "pipeline.trainer.preset=long"))
    assert p.cmd[-2:] == ["--steps-scaler", "2"] and p.eff_steps == 60000 and p.last_step == 59999
    assert p.cmd[p.cmd.index("--max-steps") + 1] == "30000"           # 步數由 gsplat 乘上倍率
    p = _plan(_tc(project, "pipeline.trainer.preset=baseline", "pipeline.trainer.extra_args=[--packed]",
                  "pipeline.trainer.disable_video=false"))
    assert p.cmd[-1] == "--packed" and "--disable-video" not in p.cmd


def test_auto_steps_scaler() -> None:
    """M6b：總步數 = max(max_steps × 設定組倍率, steps_per_image × 訓練影像數)，上限 max(設定組倍率, max_scaler)。"""
    assert G.auto_steps_scaler(30000, 1.0, 0, 5000, 20) == 1.0                 # 0 = 不縮放
    assert G.auto_steps_scaler(30000, 1.0, 200, 105, 20) == 1.0                # 21000 < 30000：box_001 不變
    assert G.auto_steps_scaler(30000, 2.0, 200, 200, 20) == 2.0                # 40000 < 60000：設定組倍率
    s = G.auto_steps_scaler(30000, 1.0, 200, 2680, 20)
    assert s == pytest.approx(17.8667) and int(30000 * s) >= 200 * 2680       # 取到小數 4 位、無條件進位
    assert G.auto_steps_scaler(30000, 1.0, 200, 10000, 20) == 20.0             # 上限
    assert G.auto_steps_scaler(30000, 30.0, 200, 10000, 20) == 30.0            # 設定組倍率比上限大：不縮小


def test_plan_overrides(project: ProjectPaths) -> None:
    """M6b：steps_scaler / test_every 覆寫；都省略時同原版（上面的測試）。"""
    tc = _tc(project)
    p = G.plan_training(tc, python=PY, gsplat_dir=GS, data_dir=DATA, result_dir=RES, steps_scaler=17.8667,
                        test_every=18)
    assert p.cmd[-2:] == ["--steps-scaler", "17.8667"] and p.eff_steps == int(30000 * 17.8667)
    assert p.cmd[p.cmd.index("--test-every") + 1] == "18" and p.test_every == 18
    p = G.plan_training(tc, python=PY, gsplat_dir=GS, data_dir=DATA, result_dir=RES, steps_scaler=3.0)
    assert p.cmd[-2:] == ["--steps-scaler", "3"]


def test_plan_data_factor_and_no_normalize_warning(project: ProjectPaths) -> None:
    p = _plan(_tc(project, "pipeline.trainer.data_factor=2"), data=Path("/w/train/data"))
    assert p.cmd[p.cmd.index("--data-factor") + 1] == "2" and p.cmd[p.cmd.index("--data-dir") + 1] == "/w/train/data"
    cmd = [a for a in _tc(project).command if a != "--no-normalize-world-space"]
    tc = _tc(project).model_copy(update={"command": cmd})
    assert _plan(tc).normalizes_world


def test_help_option_matching() -> None:
    txt = ("\x1b[1musage:\x1b[0m simple_trainer.py default [-h] [--data-dir STR]\n"
           "│ --normalize-world-space, --no-normalize-world-space │\n"
           "│ --strategy.cap-max INT  --use-bilateral-grid, --no-use-bilateral-grid │\n")
    avail = G.help_options(txt)
    assert {"data-dir", "no-normalize-world-space", "strategy.cap-max", "use-bilateral-grid"} <= avail
    cmd = [PY, "x.py", "default", "--data-dir", "/a--b", "--no-normalize-world-space", "--antialiasd", "--data-dir"]
    assert G.used_options(cmd) == ["data-dir", "no-normalize-world-space", "antialiasd"]
    missing, _ = G.missing_options(txt, cmd)
    assert missing == ["antialiasd"]
    assert "--antialiasd" in G.close_hint(missing, avail)
    assert "gsplat 可能無法載入" in G.close_hint(["x"], set())


def test_parse_log_lines() -> None:
    info = G.TrainLogInfo()
    assert G.parse_line(" 13500/30000 [05:00<06:00, 45.0it/s]", info) == "progress"
    assert info.progress == (13500, 30000, "05:00", "06:00")
    assert G.parse_line("  0/30000 [00:00<?, ?it/s]", info) == "progress" and info.progress[3] == "?"
    assert G.parse_line("Scene scale: 0.7321\n", info) == "scene_scale" and info.scene_scale == pytest.approx(0.7321)
    assert G.parse_line("Model initialized. Number of GS: 41234", info) == "n_init" and info.n_init == 41234
    assert G.parse_line("[Parser] 120 images, taken by 2 cameras.", info) == "parser"
    assert G.parse_line("Warning: camera 1 is not PINHOLE", info) == "not_pinhole" and info.not_pinhole
    assert G.parse_line("random text", info) is None


def test_step_of() -> None:
    assert G.step_of(Path("ckpt_29999_rank0.pt")) == 29999
    assert G.step_of(Path("point_cloud_6999.ply")) == 6999
    assert G.step_of(Path("cfg.yml")) == -1


def test_outputs_exact_step_then_fallback(tmp_path: Path) -> None:
    res = tmp_path / "gsplat"
    (res / "stats").mkdir(parents=True)
    (res / "stats" / "val_step6999.json").write_text(json.dumps({"psnr": 20.0}), encoding="utf-8")
    (res / "stats" / "val_step29999.json").write_text(json.dumps({"psnr": 25.0}), encoding="utf-8")
    out = G.GsplatOutputs(res, 29999)
    assert out.val_stats()["psnr"] == 25.0
    assert G.GsplatOutputs(res, 59999).val_stats()["psnr"] == 25.0        # 指定步數沒有 → 步數最大的
    assert out.train_stats() == {} and out.cfg_text() == "" and out.plys() == [] and out.ckpts() == []
    (res / "cfg.yml").write_text("normalize_world_space: false\nantialiased: true\n", encoding="utf-8")
    assert G.world_not_normalized(out.cfg_text())
    assert not G.world_not_normalized("normalize_world_space: true\n")


def test_checkpoint_to_ply(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    n = 5
    splats = {"means": torch.rand(n, 3), "scales": torch.full((n, 3), -4.0),
              "quats": torch.tensor([[1.0, 0, 0, 0]] * n), "opacities": torch.zeros(n),
              "sh0": torch.rand(n, 1, 3), "shN": torch.rand(n, 15, 3)}
    torch.save({"step": 9, "splats": splats}, tmp_path / "ckpt_9_rank0.pt")
    G.checkpoint_to_ply(tmp_path / "ckpt_9_rank0.pt", tmp_path / "out.ply")
    g = read_ply(tmp_path / "out.ply")
    assert isinstance(g, Gaussians) and len(g) == n and g.shN.shape == (n, 45)
    np.testing.assert_allclose(g.means, splats["means"].numpy(), rtol=1e-6)


# ---------------------------------------------------------------- 中途存檔、異常判斷（PLAN.md 第 5.30 節）
def test_mid_steps() -> None:
    assert G.mid_steps(30000, 3) == [7500, 15000, 22500]
    assert G.mid_steps(30000, 0) == [] and G.mid_steps(2, 3) == [1]            # 步數太少：不重複、不含 0
    cmd = ["x", "--eval-steps", "30000", "--save-ply", "--ply-steps", "30000"]
    assert G.with_mid_steps(cmd, [10, 20]) == ["x", "--eval-steps", "10", "20", "30000", "--save-ply",
                                               "--ply-steps", "10", "20", "30000"]


def _mcmc(health: G.TrainHealth, step: int, dead: int, total: int) -> tuple[str, str] | None:
    """gsplat 實際的格式：第一行接在進度條後面。"""
    line = f"loss=0.095| sh degree=3| :  25%|██▌       | {step}/600000 [1:06:42<16:15:13,  7.69it/s]"
    assert health.feed(f"{line}Step {step}: Relocated {dead} GSs.") is None
    return health.feed(f"Step {step}: Added 0 GSs. Now having {total} GSs.")


def test_health_stops_only_when_gaussians_stay_dead() -> None:
    h = G.TrainHealth(600000)
    assert [_mcmc(h, s, 990, 1000) for s in range(12000, 28000, 2000)] == [None] * 8     # 總步數的 5% 之前不判斷
    got = _mcmc(h, 30000, 990, 1000)
    assert got is not None and got[0] == "stop" and "99%" in got[1]
    h = G.TrainHealth(600000)
    for k in range(40):                                                                  # 每 5 次有 1 次恢復：不停
        assert _mcmc(h, 40000 + 2000 * k, 300 if k % 5 == 4 else 990, 1000) is None
    h = G.TrainHealth(600000)
    assert all(_mcmc(h, 40000 + 2000 * k, 340, 1000) is None for k in range(40))         # 正常的 MCMC：約 34%


def test_gpu_memory_ratio(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(out: str) -> None:
        monkeypatch.setattr(G.subprocess, "run", lambda *a, **k: G.subprocess.CompletedProcess(a, 0, out, ""))

    fake("1000, 4000\n3000, 4000\n")
    assert G.gpu_memory_ratio() == 0.75
    for bad in ("", "[N/A], [N/A]\n"):                                                   # 查不到：不提醒
        fake(bad)
        assert G.gpu_memory_ratio() is None


def test_health_nan_and_low_count() -> None:
    h = G.TrainHealth(1000)
    assert h.feed("loss=0.123| sh degree=3| :  1%| | 10/1000 [00:01<00:02, 9.0it/s]") is None
    stop = h.feed("loss=nan| sh degree=3| :  1%| | 11/1000 [00:01<00:02, 9.0it/s]")
    assert stop is not None and stop[0] == "stop"
    assert h.feed("loss=nan| sh degree=3| :  1%| | 12/1000 [00:01<00:02, 9.0it/s]") is None      # 只回報一次
    h = G.TrainHealth(1000)
    h.n_init = 1000
    assert h.feed("Step 600: 5 GSs pruned. Now having 400 GSs.") is None
    warn = h.feed("Step 700: 5 GSs pruned. Now having 150 GSs.")
    assert warn is not None and warn[0] == "warn"
    assert h.feed("Step 800: 5 GSs pruned. Now having 140 GSs.") is None                 # 只提醒一次


def test_prepare_downscaled(tmp_path: Path) -> None:
    cv2 = pytest.importorskip("cv2")
    src = tmp_path / "dataset"
    (src / "images").mkdir(parents=True)
    (src / "sparse" / "0").mkdir(parents=True)
    for name in ("cameras.bin", "images.bin", "points3D.bin"):
        (src / "sparse" / "0" / name).write_bytes(b"x")
    cv2.imwrite(str(src / "images" / "cam0__group_00001.jpg"), np.full((48, 64, 3), 100, np.uint8))
    dst = G.prepare_downscaled(src, tmp_path / "data", 2, workers=1, allow_link=False)
    assert cv2.imread(str(dst / "images_2" / "cam0__group_00001.png")).shape == (24, 32, 3)
    assert (dst / "images" / "cam0__group_00001.jpg").is_file()
    assert not (dst / "images" / "cam0__group_00001.jpg").samefile(src / "images" / "cam0__group_00001.jpg")
    assert sorted(p.name for p in (dst / "sparse" / "0").iterdir()) == ["cameras.bin", "images.bin", "points3D.bin"]
