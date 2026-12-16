"""實驗步驟 sfm_sweep、train_sweep 與共用的 steps/_sweep.py（M5）。

- 子行程以假的 launch 取代（monkeypatch `_sweep.launch`）：建立假的 sfm / align / train run（manifest.json 的 pid、
  stats、checks），不執行 COLMAP / gsplat。每次「執行」後另建一個其他行程的 run（pid 不同、名稱較新），
  確認是以 pid 找出該組的 run，而不是「最新的 run」。
- train_sweep 的物體區域比較需要 GPU 與真的模型：單元測試中關掉（cuda_available = False），
  比較本身在 parity 測試（接續原版的 sweep run，tests/parity/test_parity_sweep.py）驗證。
- 比較表的格式：以原版 box_001 sweep run 的數值（CSV 的值）產生 CSV 與 md，與原版的文字逐字相同。

程式來源：
  ① pytest（monkeypatch、capsys）
  ③ 自行撰寫；M7c（2026-12-16）：場景檔的 train_preset 不影響各組的設定組
"""

from __future__ import annotations

import argparse
import itertools
import json
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from conftest import SCENE
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.runtime.commands import CommandResult
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import load_csv, read_json, save_csv
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import create_run_dir, read_latest, set_latest
from gs3d_pipeline.steps import _sweep, sfm_sweep, train_sweep

CORNER = {"default": 0.515, "feat16k": 0.523, "guided": 0.541, "affine_dsp": 0.510, "hq": 0.597}
PSNR = {"baseline": 21.0, "mcmc": 22.5, "bilagrid": 22.4, "bilagrid_aa": 22.5}


def _g(p: ProjectPaths) -> list[str]:
    return ["--root", str(p.root), "--workspace", str(p.workspace)]


def _sdir(p: ProjectPaths, step: str) -> Path:
    return step_dir(p.runs_dir, step, SCENE)


def _wjson(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _make_run(p: ProjectPaths, step: str, *, pid: int, preset: str | None, input_run: str | None,
              outputs: bool = True, passed: bool = True) -> Path:
    """假的 sfm / align / train run（新格式：有 manifest.json 的 pid）。"""
    run = create_run_dir(_sdir(p, step))
    _wjson(run / "manifest.json", {"pid": pid, "status": "passed" if passed else "failed"})
    stats: dict[str, Any] = {"input_run": input_run}
    if step == "sfm":
        stats.update(preset=preset, n_registered=120, n_input_images=120, n_models=1, mean_reproj_px=0.8,
                     n_points3D=32000, mean_track_length=10.0, features={"keypoints_mean": 10000.0,
                                                                          "n_verified_pairs": 6000},
                     gpu_used={"feature_extractor": True}, mapper="incremental")
        if outputs:
            (run / "sparse_txt").mkdir()
            (run / "sparse_txt" / "images.txt").write_text("", encoding="utf-8")
    elif step == "align":
        up = read_json(_sdir(p, "sfm") / str(input_run) / "stats.json")
        stats.update(corner_reproj_mean_px=CORNER.get(up.get("preset"), 0.6), resid_rms_mm=0.057,
                     board_flatness_mm=0.033, baseline_err_pct=0.89, square_err_pct=0.0005, n_corners_triangulated=88)
    elif step == "train":
        stats.update(preset=preset, psnr=PSNR.get(str(preset), 20.0), ssim=0.89, lpips=0.17, cc_psnr=None,
                     test_every=8, rasterize_mode="classic", num_gaussians=1000, ply_mb=1.0, train_minutes=1.0,
                     peak_gpu_mem_gb=1.0)
        if outputs:
            (run / "point_cloud.ply").write_bytes(b"ply\n")
    if outputs:
        _wjson(run / "stats.json", stats)
    _wjson(run / "checks.json", {"passed": passed, "checks": []})
    _wjson(run / "timing.json", {"total_s": 12.5})
    return run


class FakeChildren:
    """假的子行程。behavior[(步驟, 設定組)] 或 behavior[步驟]：
    0 通過、2 未過門檻（有產出）、1 錯誤（有 run、沒有產出）、"norun"（結束碼 1、沒有 run）、
    "crash"（launch 丟例外）、"interrupt"（Ctrl+C）。
    """

    def __init__(self, project: ProjectPaths, behavior: dict[Any, Any] | None = None) -> None:
        self.p = project
        self.behavior = behavior or {}
        self.calls: list[list[str]] = []
        self.on_call: Callable[[list[str]], None] | None = None
        self._pid = itertools.count(50000)

    def __call__(self, ctx: Any, cmd: Any, log_name: str, show_keys: Any) -> CommandResult:
        cmd = [str(c) for c in cmd]
        self.calls.append(cmd)
        if self.on_call is not None:
            self.on_call(cmd)
        step = cmd[cmd.index("run") + 1]
        sets = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--set"]
        preset = next((s.split("=", 1)[1] for s in reversed(sets) if ".preset=" in s), None)
        inp = cmd[cmd.index("--input-run") + 1] if "--input-run" in cmd else None
        how = self.behavior.get((step, preset), self.behavior.get(step, 0))
        if how == "interrupt":
            raise KeyboardInterrupt
        if how == "crash":
            raise RuntimeError("boom")
        pid = next(self._pid)
        if how != "norun":
            _make_run(self.p, step, pid=pid, preset=preset, input_run=inp, outputs=how in (0, 2), passed=how == 0)
        # 同時間其他行程建立的 run：名稱較新、pid 不同（以「最新的 run」找會抓錯）
        _make_run(self.p, step, pid=next(self._pid), preset="decoy", input_run=inp)
        code = 1 if how == "norun" else int(how)
        return CommandResult(code, 0.0, ctx.run_dir / "logs" / f"{log_name}.log", [], pid=pid)


@pytest.fixture
def fake(project: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> FakeChildren:
    f = FakeChildren(project)
    monkeypatch.setattr(_sweep, "launch", f)
    monkeypatch.setattr(train_sweep, "cuda_available", lambda: False)    # 比較需要真的模型與 GPU，見 parity 測試
    return f


def _upstream(p: ProjectPaths, step: str) -> Path:
    run = create_run_dir(_sdir(p, step))
    _wjson(run / "stats.json", {})
    set_latest(_sdir(p, step), run)
    return run


def _sweep_run(p: ProjectPaths, step: str) -> Path:
    runs = sorted(_sdir(p, step).glob("run_*"))
    assert runs, f"{step} 沒有 run"
    return runs[-1]


def _state(run: Path) -> dict[str, Any]:
    return read_json(run / "sweep_state.json")


def _checks(run: Path) -> dict[str, tuple[bool, bool]]:
    return {c["name"]: (c["ok"], c["warn_only"]) for c in read_json(run / "checks.json")["checks"]}


def _arg(cmd: list[str], flag: str) -> str | None:
    return cmd[cmd.index(flag) + 1] if flag in cmd else None


# ---------------------------------------------------------------- 共用：_sweep
def test_add_arguments_shared_once() -> None:
    p = argparse.ArgumentParser()
    _sweep.add_arguments(p)
    _sweep.add_arguments(p)                                 # 兩個實驗步驟都會呼叫：第二次略過，不衝突
    a = p.parse_args(["--presets", "a,b", "--resume", "run_x", "--reuse", "a=r1", "--reuse", "b=r2"])
    assert (a.presets, a.resume, a.reuse) == ("a,b", "run_x", ["a=r1", "b=r2"])
    assert p.parse_args([]).reuse == []


def test_preset_names_and_check() -> None:
    assert _sweep.preset_names(" a, b ,,c ", ["x"]) == ["a", "b", "c"]
    assert _sweep.preset_names(None, ["x", "y"]) == ["x", "y"]
    _sweep.check_presets(["a"], ["a", "b"], "colmap.presets")
    with pytest.raises(InputError, match="未知的設定組"):
        _sweep.check_presets(["a", "z"], ["a"], "colmap.presets")
    with pytest.raises(InputError, match="（空）"):
        _sweep.check_presets([], ["a"], "colmap.presets")
    with pytest.raises(InputError, match="設定組重複"):
        _sweep.check_presets(["a", "a"], ["a"], "colmap.presets")
    with pytest.raises(InputError, match=r"沒有 colmap\.presets"):
        _sweep.check_presets(["a"], [], "colmap.presets")


def test_child_command(project: ProjectPaths) -> None:
    ctx = SimpleNamespace(paths=project, scene=SCENE)
    cmd = _sweep.child_command(ctx, "train", input_run="run_a", overrides=["x.y=1", "pipeline.trainer.preset=zz"],
                               preset=("pipeline.trainer.preset", "mcmc"))
    assert cmd[1:3] == ["-m", "gs3d_pipeline"]
    assert cmd[3:7] == ["--root", str(project.root), "--workspace", str(project.workspace)]
    assert cmd[7:12] == ["run", "train", "--scene", SCENE, "--no-latest"]
    assert cmd[12:] == ["--input-run", "run_a", "--set", "x.y=1", "--set", "pipeline.trainer.preset=zz",
                        "--set", "pipeline.trainer.preset=mcmc"]          # 設定組放最後（以本次的設定組為準）
    assert "--input-run" not in _sweep.child_command(ctx, "align", input_run=None, overrides=[])


def test_find_child_run_by_pid(project: ProjectPaths) -> None:
    sdir = _sdir(project, "train")
    old = _make_run(project, "train", pid=1, preset="a", input_run=None)
    before = _sweep.existing_runs(sdir)
    mine = _make_run(project, "train", pid=42, preset="a", input_run=None)
    _make_run(project, "train", pid=43, preset="b", input_run=None)       # 其他行程（較新）
    (sdir / "run_99999999_999999").mkdir()                                  # 沒有 manifest 的資料夾
    assert _sweep.find_child_run(sdir, 42, before) == mine.name
    assert _sweep.find_child_run(sdir, 1, before) is None                   # 執行前就存在的 run 不算
    assert _sweep.find_child_run(sdir, 7, before) is None
    assert _sweep.find_child_run(sdir, None, before) is None
    assert old.name in before


def test_show_filter(project: ProjectPaths) -> None:
    got: list[str] = []
    ctx = SimpleNamespace(log=SimpleNamespace(info=got.append))
    show = _sweep.show_filter(ctx, ("[OK]", "訓練 "))
    for line in ("   [OK] 註冊率：…\n", "訓練 100/30000\n", "PSNR 22.5 [OK]\n", "其他\n"):
        show(line)
    assert got == ["   │    [OK] 註冊率：…", "   │ 訓練 100/30000"]   # 含 PSNR 的行 run_command 已顯示，不重複


# ---------------------------------------------------------------- sfm_sweep
def test_sfm_sweep_runs_presets(project: ProjectPaths, fake: FakeChildren) -> None:
    prep = _upstream(project, "preprocess")
    fake.behavior = {("sfm", "guided"): 2}
    args = [*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k,guided",
            "--set", "params.align.min_views=4"]
    assert main(args) == 0
    run = _sweep_run(project, "sfm_sweep")
    steps = [(c[c.index("run") + 1], _arg(c, "--input-run")) for c in fake.calls]
    st = _state(run)
    assert st["order"] == ["default", "feat16k", "guided"]
    assert [s for s, _ in steps] == ["sfm", "align"] * 3
    for i, n in enumerate(st["order"]):
        e = st["presets"][n]
        sfm_cmd, align_cmd = fake.calls[2 * i], fake.calls[2 * i + 1]
        assert e["status"] == "done" and e["s8_exit"] == (2 if n == "guided" else 0) and e["s9_exit"] == 0
        assert _arg(sfm_cmd, "--input-run") == prep.name and "--no-latest" in sfm_cmd
        assert sfm_cmd[-4:] == ["--set", "params.align.min_views=4", "--set", f"pipeline.colmap.preset={n}"]
        assert _arg(align_cmd, "--input-run") == e["s8_run"] and align_cmd[-2:] == ["--set", "params.align.min_views=4"]
        # 以 pid 找到的是該組的 run（不是較新的其他行程的 run）
        assert read_json(_sdir(project, "sfm") / e["s8_run"] / "manifest.json")["pid"] == e["s8_pid"]
        assert read_json(_sdir(project, "sfm") / e["s8_run"] / "stats.json")["preset"] == n
        assert read_json(_sdir(project, "align") / e["s9_run"] / "manifest.json")["pid"] == e["s9_pid"]
    assert read_latest(_sdir(project, "sfm")) is None and read_latest(_sdir(project, "align")) is None
    assert read_latest(_sdir(project, "sfm_sweep")) == run.name
    rows = load_csv(run / "sfm_sweep_summary.csv")
    assert [r["preset"] for r in rows] == ["default", "feat16k", "guided"]          # 沒有既有 latest：不列
    assert list(rows[0]) == SFM_HEADER
    assert float(rows[1]["d_corner_reproj_px"]) == pytest.approx(0.008)
    stats = read_json(run / "stats.json")
    assert stats["ref_preset"] == "default" and stats["noise_corner_reproj_px"] is None
    assert stats["compared"] == ["default", "feat16k", "guided"]
    md = (run / "sfm_sweep_summary.md").read_text(encoding="utf-8")
    assert "| guided | done | 120/120 |" in md and "- feat16k：" in md
    assert _checks(run)["各設定組完成"] == (True, True)
    man = read_json(run / "manifest.json")
    assert man["upstream"]["preprocess"]["run"] == prep.name


def test_sfm_sweep_compares_latest(project: ProjectPaths, fake: FakeChildren) -> None:
    """既有的 sfm / align latest（align 由 sfm latest 產生）另列一列，並計算雜訊底線。"""
    _upstream(project, "preprocess")
    l8 = _make_run(project, "sfm", pid=1, preset="default", input_run="run_p")
    l9 = _make_run(project, "align", pid=2, preset=None, input_run=l8.name)
    set_latest(_sdir(project, "sfm"), l8)
    set_latest(_sdir(project, "align"), l9)
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default"]) == 0
    run = _sweep_run(project, "sfm_sweep")
    rows = load_csv(run / "sfm_sweep_summary.csv")
    assert [r["preset"] for r in rows] == ["default", "latest（既有）"]
    assert rows[1]["settings"] == "既有 run" and rows[1]["s8_run"] == l8.name
    stats = read_json(run / "stats.json")
    assert stats["noise_corner_reproj_px"] == pytest.approx(0.0)
    assert read_latest(_sdir(project, "sfm")) == l8.name                    # latest 不變
    # compare_latest: false 時不列
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default",
                 "--set", "params.sfm_sweep.compare_latest=false"]) == 0
    rows = load_csv(_sweep_run(project, "sfm_sweep") / "sfm_sweep_summary.csv")
    assert [r["preset"] for r in rows] == ["default"]


def test_sfm_sweep_failures_continue(project: ProjectPaths, fake: FakeChildren) -> None:
    _upstream(project, "preprocess")
    fake.behavior = {("sfm", "feat16k"): 1, ("sfm", "guided"): "norun", ("sfm", "hq"): "crash"}
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE,
                 "--presets", "default,feat16k,guided,hq"]) == 0
    run = _sweep_run(project, "sfm_sweep")
    st = _state(run)["presets"]
    assert st["default"]["status"] == "done"
    assert st["feat16k"]["status"] == "failed" and st["feat16k"]["s8_exit"] == 1 and st["feat16k"]["s8_run"]
    assert st["feat16k"]["s9_run"] is None and st["feat16k"]["s9_exit"] is None
    assert st["guided"]["s8_run"] is None and st["guided"]["s8_exit"] == 1
    assert st["hq"]["s8_exit"] == -1 and st["hq"]["s8_run"] is None              # 例外只影響這一組
    assert sum(c[c.index("run") + 1] == "align" for c in fake.calls) == 1           # 只有 default 跑 align
    assert _checks(run)["各設定組完成"] == (False, True)
    rows = load_csv(run / "sfm_sweep_summary.csv")
    assert [r["status"] for r in rows] == ["done", "failed", "failed", "failed"]
    assert rows[1]["corner_reproj_px"] == ""


def test_sfm_sweep_none_done_exit_2(project: ProjectPaths, fake: FakeChildren) -> None:
    _upstream(project, "preprocess")
    fake.behavior = {"sfm": 1}
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k"]) == 2
    run = _sweep_run(project, "sfm_sweep")
    assert _checks(run)["有完成的設定組"] == (False, False)
    assert not (run / "sfm_sweep_summary.csv").exists()
    assert read_latest(_sdir(project, "sfm_sweep")) is None


def test_sfm_sweep_interrupt_and_resume(project: ProjectPaths, fake: FakeChildren) -> None:
    prep = _upstream(project, "preprocess")
    fake.behavior = {("sfm", "feat16k"): "interrupt"}
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k,guided"]) == 130
    first = _sweep_run(project, "sfm_sweep")
    assert read_json(first / "manifest.json")["exit_code"] == 130
    st = _state(first)["presets"]
    assert st["default"]["status"] == "done" and "guided" not in st      # 中斷的組（feat16k）與之後的組沒有完成
    fake.behavior = {}
    fake.calls.clear()
    set_latest(_sdir(project, "preprocess"), _upstream(project, "preprocess"))   # latest 換了也沒關係（各組用指定的）
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k,guided",
                 "--resume", first.name, "--input-run", prep.name]) == 0
    second = _sweep_run(project, "sfm_sweep")
    assert second != first
    sfm_calls = [c for c in fake.calls if c[c.index("run") + 1] == "sfm"]
    assert [c[-1] for c in sfm_calls] == ["pipeline.colmap.preset=feat16k", "pipeline.colmap.preset=guided"]
    assert all(_arg(c, "--input-run") == prep.name for c in sfm_calls)
    st2 = _state(second)["presets"]
    assert st2["default"]["source"] == f"resume {first.name}"
    assert st2["default"]["s8_run"] == st["default"]["s8_run"]
    assert [r["status"] for r in load_csv(second / "sfm_sweep_summary.csv")] == ["done"] * 3


def test_sweep_resume_skips_missing_runs(project: ProjectPaths, fake: FakeChildren) -> None:
    """接續時，對應的 run 已不存在的組要重跑。"""
    _upstream(project, "preprocess")
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k"]) == 0
    first = _sweep_run(project, "sfm_sweep")
    st = _state(first)["presets"]
    (_sdir(project, "align") / st["feat16k"]["s9_run"] / "stats.json").unlink()
    fake.calls.clear()
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k",
                 "--resume", first.name]) == 0
    assert [c[-1] for c in fake.calls if "sfm" in c] == ["pipeline.colmap.preset=feat16k"]


def test_sweep_input_errors(project: ProjectPaths, fake: FakeChildren, capsys: pytest.CaptureFixture[str]) -> None:
    _upstream(project, "preprocess")
    base = [*_g(project), "run", "sfm_sweep", "--scene", SCENE]
    assert main([*base, "--presets", "default,nope"]) == 1
    assert "未知的設定組" in capsys.readouterr().err
    assert main([*base, "--presets", "default,default"]) == 1
    assert "設定組重複" in capsys.readouterr().err
    assert main([*base, "--presets", "default", "--reuse", "default=run_x"]) == 1
    assert "只有 train_sweep" in capsys.readouterr().err
    assert main([*base, "--presets", "default", "--resume", "run_nope"]) == 1
    assert "找不到指定的 run" in capsys.readouterr().err
    assert fake.calls == []


def test_sweep_no_upstream(project: ProjectPaths, fake: FakeChildren, capsys: pytest.CaptureFixture[str]) -> None:
    """沒有 preprocess 的 latest：第一組執行前就停止（結束碼 1），不啟動任何子行程。"""
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default"]) == 1
    assert "latest.txt" in capsys.readouterr().err and fake.calls == []


def test_sweep_disk_full(project: ProjectPaths, fake: FakeChildren, monkeypatch: pytest.MonkeyPatch) -> None:
    _upstream(project, "preprocess")
    monkeypatch.setattr(_sweep, "free_space_gb", lambda path: 1.0)
    assert main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--presets", "default,feat16k"]) == 2
    st = _state(_sweep_run(project, "sfm_sweep"))["presets"]
    assert {e["status"] for e in st.values()} == {"skipped"} and "1.0 GB" in st["default"]["reason"]
    assert fake.calls == []


# ---------------------------------------------------------------- train_sweep
def test_train_sweep_runs_presets(project: ProjectPaths, fake: FakeChildren) -> None:
    align = _upstream(project, "align")
    other = _upstream(project, "align")
    set_latest(_sdir(project, "align"), align)
    fake.behavior = {("train", "mcmc"): 2}

    def change_latest(cmd: list[str]) -> None:                   # 執行中 latest 改變：之後的組仍用同一個 align run
        set_latest(_sdir(project, "align"), other)

    fake.on_call = change_latest
    assert main([*_g(project), "run", "train_sweep", "--scene", SCENE, "--presets", "baseline,mcmc,bilagrid"]) == 0
    run = _sweep_run(project, "train_sweep")
    assert [_arg(c, "--input-run") for c in fake.calls] == [align.name] * 3
    assert [c[-1] for c in fake.calls] == [f"pipeline.trainer.preset={n}" for n in ("baseline", "mcmc", "bilagrid")]
    st = _state(run)["presets"]
    for n, e in st.items():
        assert e["status"] == "done" and e["source"] == "this sweep"
        assert read_json(_sdir(project, "train") / e["s10_run"] / "manifest.json")["pid"] == e["pid"]
        assert read_json(_sdir(project, "train") / e["s10_run"] / "stats.json")["preset"] == n
    assert st["mcmc"]["exit_code"] == 2
    assert read_latest(_sdir(project, "train")) is None
    rows = load_csv(run / "sweep_summary.csv")
    assert list(rows[0]) == TRAIN_HEADER
    assert [float(r["d_psnr"]) for r in rows] == pytest.approx([0.0, 1.5, 1.4])
    assert rows[0]["roi_psnr"] == "" and rows[0]["s10_passed"] == "True" and rows[1]["s10_passed"] == "False"
    checks = _checks(run)
    assert checks["物體區域比較"] == (False, True) and checks["各組使用相同的資料"] == (True, True)
    stats = read_json(run / "stats.json")
    assert stats["s9_run"] == align.name and stats["eval_scales"] == [1.0, 0.5, 0.25]
    assert stats["gpu_used"]["compare"] is False and stats["rasterize_modes"] == {}
    md = (run / "sweep_summary.md").read_text(encoding="utf-8")
    assert "| mcmc | done | classic | 22.50 | +1.50 |" in md and "train run" in md and "盒子" not in md


def test_train_sweep_overrides_scene_train_preset(project: ProjectPaths, fake: FakeChildren) -> None:
    """M7c：場景檔有 train_preset 時，各組的 --set pipeline.trainer.preset 仍優先（各組用各自的設定組）。"""
    _upstream(project, "align")
    assert main([*_g(project), "run", "train_sweep", "--scene", SCENE, "--presets", "baseline,mcmc",
                 "--set", "scene.train_preset=room"]) == 0
    assert len(fake.calls) == 2
    for c, n in zip(fake.calls, ("baseline", "mcmc"), strict=True):
        sets = [c[i + 1] for i, a in enumerate(c) if a == "--set"]
        assert sets == ["scene.train_preset=room", f"pipeline.trainer.preset={n}"]
        assert load_config(project, SCENE, sets).model.pipeline.trainer.preset == n


def test_train_sweep_reuse_and_resume(project: ProjectPaths, fake: FakeChildren,
                                      capsys: pytest.CaptureFixture[str]) -> None:
    align = _upstream(project, "align")
    reused = _make_run(project, "train", pid=1, preset="baseline", input_run=align.name)
    elsewhere = _make_run(project, "train", pid=2, preset="mcmc", input_run="run_other_align")
    base = [*_g(project), "run", "train_sweep", "--scene", SCENE]
    assert main([*base, "--presets", "baseline,mcmc", "--reuse", "baseline=run_missing"]) == 1
    assert "找不到" in capsys.readouterr().err
    # 原版格式的 sweep run（沒有 pid、source）：mcmc 完成（對應的 run 存在）、bilagrid 失敗
    old = create_run_dir(_sdir(project, "train_sweep"))
    _wjson(old / "sweep_state.json", {"order": ["mcmc", "bilagrid"], "presets": {
        "mcmc": {"status": "done", "s10_run": elsewhere.name, "exit_code": 2, "minutes": 27.7},
        "bilagrid": {"status": "failed", "s10_run": None, "exit_code": 1, "minutes": 0.1}}})
    assert main([*base, "--presets", "baseline,mcmc,bilagrid", "--resume", old.name,
                 "--reuse", f"baseline={reused.name}", "--reuse", f"long={reused.name}"]) == 0
    assert [c[-1] for c in fake.calls] == ["pipeline.trainer.preset=bilagrid"]
    run = _sweep_run(project, "train_sweep")
    st = _state(run)["presets"]
    assert st["baseline"]["source"] == "reuse" and st["baseline"]["s10_run"] == reused.name
    assert st["mcmc"]["source"] == f"resume {old.name}" and st["mcmc"]["exit_code"] == 2
    assert st["bilagrid"]["source"] == "this sweep"
    assert "long 不在本次的設定組中" in (run / "run.log").read_text(encoding="utf-8")
    # mcmc 用的是別的 align run：不列入物體區域比較（警告）
    assert _checks(run)["各組使用相同的資料"] == (False, True)


def test_train_sweep_all_reused_needs_no_upstream(project: ProjectPaths, fake: FakeChildren) -> None:
    """全部沿用時不解析主要上游（沒有 align 的 latest 也可以只重算比較）。"""
    r = _make_run(project, "train", pid=1, preset="baseline", input_run="run_a")
    assert main([*_g(project), "run", "train_sweep", "--scene", SCENE, "--presets", "baseline",
                 "--reuse", f"baseline={r.name}"]) == 0
    assert fake.calls == []


# ---------------------------------------------------------------- 比較表：與原版逐字相同（原版 box_001 的數值）
SFM_HEADER = ["preset", "status", "settings", "s8_run", "s9_run", "s8_exit", "s9_exit", "minutes", "s8_passed",
              "s9_passed", "registered", "n_input", "n_models", "sfm_reproj_px", "points3d", "track_len",
              "keypoints_mean", "verified_pairs", "s8_seconds", "feature_gpu", "mapper", "corner_reproj_px",
              "resid_rms_mm", "board_flatness_mm", "baseline_err_pct", "square_err_pct", "corners",
              "d_corner_reproj_px", "d_resid_rms_mm", "d_baseline_err_pct"]
TRAIN_HEADER = ["preset", "status", "settings", "s10_run", "rasterize_mode", "exit_code", "s10_passed", "minutes",
                "psnr", "ssim", "lpips", "cc_psnr", "roi_psnr", "roi_cc_psnr", "coverage", "d_psnr", "d_roi_psnr",
                "d_roi_cc_psnr", "roi_cc_psnr_x0.5", "d_roi_cc_psnr_x0.5", "roi_cc_psnr_x0.25", "d_roi_cc_psnr_x0.25",
                "num_gaussians", "n_cropped", "ply_mb", "train_minutes", "peak_gpu_mem_gb"]

# 原資料夾 output/10_sweep/box_001/run_20261212_111742 的 sweep_summary.csv（資料列）與 sweep_summary.md（表格資料列）
ORIG_TRAIN_CSV = [
    "bilagrid,done,--use-bilateral-grid,run_20261211_101931,classic,,False,,22.52962875366211,0.8965590000152588,"
    "0.17697031795978546,24.119089126586914,24.936023095162486,26.342998937503825,0.48090734295770726,0.0,0.0,0.0,"
    "23.89070894721126,0.0,19.576800299551774,0.0,3051816,1558084,720.230054,27.034953276316326,4.804003715515137",
    "bilagrid_aa,done,--use-bilateral-grid --antialiased,run_20261212_092212,antialiased,2,False,27.7,"
    "22.5528621673584,0.8964372277259827,0.1730506718158722,24.152482986450195,24.88976639978637,"
    "26.296275835648803,0.4439180662495744,0.023233413696289062,-0.04625669537611543,-0.046723101855022264,"
    "24.474222438701762,0.5835134914905034,22.375003979342335,2.7982036797905607,3128563,1630132,738.342346,"
    "27.242349310715994,4.90836238861084",
]
ORIG_TRAIN_MD = [
    "| bilagrid | done | classic | 22.53 | +0.00 | 0.8966 | 0.1770 | 24.94 | +0.00 | 26.34 | +0.00 | 23.89 | +0.00 | "
    "19.58 | +0.00 | 48.1% | 3,051,816 | 27.0 | 4.8 | run_20261211_101931 |",
    "| bilagrid_aa | done | antialiased | 22.55 | +0.02 | 0.8964 | 0.1731 | 24.89 | -0.05 | 26.30 | -0.05 | 24.47 | "
    "+0.58 | 22.38 | +2.80 | 44.4% | 3,128,563 | 27.2 | 4.9 | run_20261212_092212 |",
]
# 原資料夾 output/08_sweep/box_001/run_20261212_075957 的 sfm_sweep_summary.md（default 列）
ORIG_SFM_MD = ("| default | done | 120/120 | 1 | 0.803 | 32,599 | 10.07 | 10,567 | **0.515** | +0.000 | 0.057 | "
               "+0.000 | 0.033 | 0.89 | +0.00 | GPU | 88 | run_20261212_075957 | run_20261212_080125 |")


def test_train_summary_matches_original_text(project: ProjectPaths, tmp_path: Path) -> None:
    cfg = load_config(project, SCENE)
    names = ["bilagrid", "bilagrid_aa"]
    state = {"bilagrid": {"status": "done", "s10_run": "run_20261211_101931", "exit_code": None, "minutes": None},
             "bilagrid_aa": {"status": "done", "s10_run": "run_20261212_092212", "exit_code": 2, "minutes": 27.7}}
    st10 = {
        "bilagrid": {"psnr": 22.52962875366211, "ssim": 0.8965590000152588, "lpips": 0.17697031795978546,
                     "cc_psnr": 24.119089126586914, "num_gaussians": 3051816, "ply_mb": 720.230054,
                     "train_minutes": 27.034953276316326, "peak_gpu_mem_gb": 4.804003715515137},
        "bilagrid_aa": {"psnr": 22.5528621673584, "ssim": 0.8964372277259827, "lpips": 0.1730506718158722,
                        "cc_psnr": 24.152482986450195, "num_gaussians": 3128563, "ply_mb": 738.342346,
                        "train_minutes": 27.242349310715994, "peak_gpu_mem_gb": 4.90836238861084}}
    roi = {
        "bilagrid": {"psnr": 24.936023095162486, "cc_psnr": 26.342998937503825, "coverage": 0.48090734295770726,
                     "n_cropped": 1558084, "scales": {1.0: {"cc_psnr": 26.342998937503825},
                                                      0.5: {"cc_psnr": 23.89070894721126},
                                                      0.25: {"cc_psnr": 19.576800299551774}}},
        "bilagrid_aa": {"psnr": 24.88976639978637, "cc_psnr": 26.296275835648803, "coverage": 0.4439180662495744,
                        "n_cropped": 1630132, "scales": {1.0: {"cc_psnr": 26.296275835648803},
                                                         0.5: {"cc_psnr": 24.474222438701762},
                                                         0.25: {"cc_psnr": 22.375003979342335}}}}
    modes = {"bilagrid": "classic", "bilagrid_aa": "antialiased"}
    settings = {n: train_sweep.describe(cfg.model, n) for n in names}
    assert settings == {"bilagrid": "--use-bilateral-grid", "bilagrid_aa": "--use-bilateral-grid --antialiased"}
    rows = train_sweep.summary_rows(names, state, st10, {n: False for n in names}, roi, modes, "bilagrid",
                                    [0.5, 0.25], settings)
    save_csv(tmp_path / "s.csv", rows)
    lines = (tmp_path / "s.csv").read_text(encoding="utf-8-sig").splitlines()
    assert lines[0].split(",") == TRAIN_HEADER
    assert lines[1:] == ORIG_TRAIN_CSV
    md = train_sweep.summary_md(SCENE, "run_x", "bilagrid", "run_20261203_085708", 8, cfg.model.params.sweep, 0.425,
                                [0.5, 0.25], names, rows, settings)
    h0 = next(i for i, x in enumerate(md) if x.startswith("| 設定組"))
    assert md[h0 + 2:h0 + 4] == ORIG_TRAIN_MD
    assert md[h0 + 1] == "|" + "------|" * 20
    assert "- bilagrid_aa：--use-bilateral-grid --antialiased" in md
    assert md[-1] == "gsplat 的顏色校正指標（只有雙邊網格會輸出）：bilagrid cc_psnr 24.12；bilagrid_aa cc_psnr 24.15"


def test_sfm_summary_matches_original_text(project: ProjectPaths) -> None:
    cfg = load_config(project, SCENE)
    assert sfm_sweep.describe(cfg.model, "default") == "（第 1 版設定）"
    assert sfm_sweep.describe(cfg.model, "feat16k") == \
        '{"feature_extractor": ["--SiftExtraction.max_num_features", "16384"]}'
    assert sfm_sweep.describe(cfg.model, "affine_dsp").startswith('{"feature_gpu": false, "feature_extractor": [')
    assert sfm_sweep.describe(cfg.model, "global") == '{"mapper_kind": "global"}'
    row = {"preset": "default", "status": "done", "s8_run": "run_20261212_075957", "s9_run": "run_20261212_080125",
           "registered": 120, "n_input": 120, "n_models": 1, "sfm_reproj_px": 0.8031946319182863, "points3d": 32599,
           "track_len": 10.069726065216724, "keypoints_mean": 10567.108333333334, "s8_seconds": 87.77,
           "feature_gpu": True, "corner_reproj_px": 0.5154192376311019, "resid_rms_mm": 0.05701330548652154,
           "board_flatness_mm": 0.03308415852766604, "baseline_err_pct": 0.8941537898869985,
           "d_corner_reproj_px": 0.0, "d_resid_rms_mm": 0.0, "d_baseline_err_pct": 0.0}
    lines, table = sfm_sweep.summary_md(SCENE, "run_x", "default", 0.005, ["default"], [row],
                                        {"default": "（第 1 版設定）"})
    assert table[2] == ORIG_SFM_MD
    assert table[1].count("------|") == 19
    assert "- 同設定重跑的差異（default vs 既有 latest）：角點重投影 0.005 px；差異小於此值的設定視為沒有改善" in lines
