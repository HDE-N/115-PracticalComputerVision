"""cli.py：結束碼、config check / show、runs import / list、run（M0 尚無步驟）。

程式來源：
  ① pytest（capsys）
  ③ 自行撰寫
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gs3d_pipeline import __version__
from gs3d_pipeline.cli import main
from gs3d_pipeline.runtime.layout import STEPS_BY_NAME
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps import REGISTRY


def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as ei:
        main(["--version"])
    assert ei.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_usage_error_exits_1_not_2(capsys: pytest.CaptureFixture[str]) -> None:
    """argparse 預設用 2，會和「未達門檻」混淆。"""
    with pytest.raises(SystemExit) as ei:
        main(["run", "no_such_step", "--scene", "x"])
    assert ei.value.code == 1
    with pytest.raises(SystemExit) as ei:
        main([])
    assert ei.value.code == 1


def test_config_check(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*_g(project), "config", "check", "--scene", "box_001"]) == 0
    out = capsys.readouterr().out
    assert "[OK] 場景 box_001" in out and "configs/params.yaml" in out
    assert main([*_g(project), "config", "check", "--all"]) == 0
    out = capsys.readouterr().out
    assert "共用設定" in out and "box_001" in out and "_template" not in out


def test_config_check_reports_errors(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*_g(project), "config", "check", "--scene", "box_001",
                 "--set", "params.cleanup.max_scale_m=-1"]) == 1
    out = capsys.readouterr().out
    assert "params.cleanup.max_scale_m" in out and "--set" in out
    assert main([*_g(project), "config", "check", "--scene", "nope"]) == 1


def test_config_show(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*_g(project), "config", "show", "--scene", "box_001", "--section", "params.cleanup"]) == 0
    assert "max_scale_m: 0.05" in capsys.readouterr().out
    assert main([*_g(project), "config", "show", "--section", "params.nope"]) == 1
    assert "params.nope" in capsys.readouterr().err


def test_runs_import_and_list(project: ProjectPaths, fake_output: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*_g(project), "runs", "import", "--from", str(fake_output), "--scene", "box_001", "--latest"]) == 0
    out = capsys.readouterr().out
    assert "共匯入 4 個 run" in out
    assert main([*_g(project), "runs", "list", "--scene", "box_001", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert len(rows) == 4 and all(r["imported"] for r in rows)
    assert sum(r["is_latest"] for r in rows) == 2
    assert main([*_g(project), "runs", "list", "--step", "train"]) == 0
    out = capsys.readouterr().out
    assert "run_20261212_092212" in out and "latest" in out and "run_20261212_110637" not in out


def test_runs_import_missing_source(project: ProjectPaths, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*_g(project), "runs", "import", "--from", str(tmp_path / "nope"), "--scene", "box_001"]) == 1
    assert "找不到" in capsys.readouterr().err


def test_all_steps_ported() -> None:
    # M5 起 layout 的每一步（含實驗步驟 sfm_sweep、train_sweep）都已移植
    assert set(REGISTRY) == set(STEPS_BY_NAME)


def test_run_not_ported_yet(project: ProjectPaths, capsys: pytest.CaptureFixture[str],
                            monkeypatch: pytest.MonkeyPatch) -> None:
    # 新增步驟時：layout 已列出、尚未註冊的步驟以清楚的訊息拒絕（模擬 sfm_sweep 尚未註冊）
    monkeypatch.delitem(REGISTRY, "sfm_sweep")
    assert main([*_g(project), "run", "sfm_sweep", "--scene", "box_001"]) == 1
    assert "尚未移植" in capsys.readouterr().err
    assert not project.runs_dir.exists()                          # 沒有建立任何 run


def test_run_dry_run_not_supported(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    # cleanup / evaluate / export 沒有外部指令，不支援 --dry-run；train、dense 支援
    assert main([*_g(project), "run", "cleanup", "--scene", "box_001", "--dry-run"]) == 1
    err = capsys.readouterr().err
    assert "不支援 --dry-run" in err and "train" in err and "dense" in err
    assert not project.runs_dir.exists()


def test_bad_root(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--root", str(tmp_path), "config", "check"]) == 1
    assert "configs/" in capsys.readouterr().err
