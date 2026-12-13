"""runtime/layout.py（步驟清單）與 runtime/paths.py（專案根目錄、工作區）。

程式來源：
  ① pytest（monkeypatch）
  ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import pytest

from gs3d_pipeline.runtime.errors import ConfigError
from gs3d_pipeline.runtime.layout import (
    OUTPUT_KINDS,
    PIPELINE_ORDER,
    STEPS,
    STEPS_BY_DIR,
    STEPS_BY_NAME,
    step_dir,
    step_info,
)
from gs3d_pipeline.runtime.paths import ENV_ROOT, ENV_WORKSPACE, ProjectPaths, find_project_root


def test_steps_consistent() -> None:
    assert len(STEPS_BY_NAME) == len(STEPS) == len(STEPS_BY_DIR)
    for s in STEPS:
        assert s.upstream is None or s.upstream in STEPS_BY_NAME
    # 原資料夾的資料夾編號（可直接匯入 output/）
    assert step_info("cleanup").dir_name == "12_cleanup" and step_info("evaluate").dir_name == "11_eval"
    with pytest.raises(KeyError):
        step_info("nope")


def test_pipeline_order_respects_upstream() -> None:
    seen: set[str] = set()
    for name in PIPELINE_ORDER:
        info = STEPS_BY_NAME[name]
        assert not info.experimental
        assert info.upstream is None or info.upstream in seen, f"{name} 的上游 {info.upstream} 要排在前面"
        seen.add(name)


def test_catalog_metrics_and_outputs_defined() -> None:
    """M4：正式流程與 dense 都定義了 catalog 的主要指標與產出，產出類型在 OUTPUT_KINDS 內。"""
    for name in (*PIPELINE_ORDER, "dense"):
        info = STEPS_BY_NAME[name]
        assert info.metrics and info.outputs, name
        assert {k for _, k in info.outputs} <= OUTPUT_KINDS, name
        assert len({p for p, _ in info.outputs}) == len(info.outputs), name


def test_step_dir(tmp_path: Path) -> None:
    assert step_dir(tmp_path, "train", "box_001") == tmp_path / "10_train" / "box_001"


def test_discover_explicit_and_env(project: ProjectPaths, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = ProjectPaths.discover(project.root)
    assert p.workspace == project.root / "workspace"
    monkeypatch.setenv(ENV_WORKSPACE, str(tmp_path / "ws"))
    assert ProjectPaths.discover(project.root).workspace == (tmp_path / "ws").resolve()
    assert ProjectPaths.discover(project.root, Path("rel_ws")).workspace == project.root / "rel_ws"
    monkeypatch.setenv(ENV_ROOT, str(project.root))
    assert find_project_root() == project.root
    monkeypatch.setenv(ENV_ROOT, str(tmp_path / "nope"))
    with pytest.raises(ConfigError):
        find_project_root()


def test_discover_bad_root(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="configs/"):
        ProjectPaths.discover(tmp_path)


def test_path_helpers(project: ProjectPaths) -> None:
    assert project.in_root("web") == project.root / "web"
    assert project.in_root("~/x") == Path("~/x").expanduser()
    assert project.in_workspace("data/raw") == project.workspace / "data/raw"
    assert project.in_workspace("/abs/p") == Path("/abs/p")
    assert project.rel(project.root / "configs" / "a.yaml") == "configs/a.yaml"
    assert project.rel(Path("/elsewhere/x")) == "/elsewhere/x"
    assert project.runs_dir == project.workspace / "runs"
    assert project.imports_file == project.workspace / "imports.json"


def test_real_project_root_found() -> None:
    """editable 安裝時，套件位置往上 3 層就是本專案根目錄。"""
    root = find_project_root()
    assert (root / "configs" / "params.yaml").is_file() and (root / "pyproject.toml").is_file()


def test_ws_rel_relative_inside_workspace(project: ProjectPaths, tmp_path: Path) -> None:
    """stats.json 記錄的路徑（M2）：工作區內為相對路徑，工作區外為絕對路徑。"""
    assert project.ws_rel(project.workspace / "data" / "raw" / "box_001" / "s1") == "data/raw/box_001/s1"
    outside = tmp_path / "elsewhere" / "images"
    assert project.ws_rel(outside) == outside.as_posix()
