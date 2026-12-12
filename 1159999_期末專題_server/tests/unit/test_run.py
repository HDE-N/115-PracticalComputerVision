"""runtime/run.py：run 資料夾、latest.txt、--input-run 解析、列出、匯入、上游記錄的路徑。

程式來源：
  ① pytest
  ③ 自行撰寫
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from conftest import make_old_run
from gs3d_pipeline.runtime import run as R
from gs3d_pipeline.runtime.errors import InputError, RunStateError
from gs3d_pipeline.runtime.io import read_json
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths

NOW = datetime(2026, 12, 12, 11, 6, 37)


def test_create_run_dir_unique_names(tmp_path: Path) -> None:
    a = R.create_run_dir(tmp_path / "s", NOW)
    b = R.create_run_dir(tmp_path / "s", NOW)
    c = R.create_run_dir(tmp_path / "s", NOW)
    assert [a.name, b.name, c.name] == ["run_20261212_110637", "run_20261212_110637_2", "run_20261212_110637_3"]
    assert all(R.RUN_NAME_RE.match(p.name) for p in (a, b, c))


def test_latest_roundtrip(tmp_path: Path) -> None:
    sdir = tmp_path / "s"
    run = R.create_run_dir(sdir, NOW)
    assert R.read_latest(sdir) is None
    R.set_latest(sdir, run)
    assert (sdir / "latest.txt").read_text(encoding="utf-8") == f"{run.name}\n"
    assert R.read_latest(sdir) == run.name


def test_set_latest_refuses_other_dir(tmp_path: Path) -> None:
    run = R.create_run_dir(tmp_path / "a", NOW)
    with pytest.raises(RunStateError):
        R.set_latest(tmp_path / "b", run)


def test_resolve_run(tmp_path: Path) -> None:
    sdir = tmp_path / "s"
    with pytest.raises(InputError, match=r"latest\.txt"):
        R.resolve_run(sdir)
    r1 = R.create_run_dir(sdir, NOW)
    r2 = R.create_run_dir(sdir, NOW)
    R.set_latest(sdir, r1)
    assert R.resolve_run(sdir) == r1
    assert R.resolve_run(sdir, "latest") == r1
    assert R.resolve_run(sdir, r2.name) == r2
    assert R.resolve_run(sdir, str(r2)) == r2                     # 路徑
    with pytest.raises(InputError, match="run_x"):
        R.resolve_run(sdir, "run_x")
    (sdir / "latest.txt").write_text("run_gone\n", encoding="utf-8")
    with pytest.raises(InputError, match="不存在"):
        R.resolve_run(sdir)


def test_run_status_old_format(tmp_path: Path) -> None:
    ok = make_old_run(tmp_path, "run_20261212_000001", passed=True)
    bad = make_old_run(tmp_path, "run_20261212_000002", passed=False)
    err = make_old_run(tmp_path, "run_20261212_000003", passed=False, error="壞了")
    unk = make_old_run(tmp_path, "run_20261212_000004", passed=None)
    assert R.run_status(ok)[:2] == ("passed", 0)
    assert R.run_status(bad)[:2] == ("failed", 2)
    assert R.run_status(err)[:2] == ("error", 1)
    assert R.run_status(unk)[:2] == ("unknown", None)
    assert R.run_status(ok)[2] == "2026-12-12T00:00:01"


def test_import_and_list(project: ProjectPaths, fake_output: Path) -> None:
    res = R.import_runs(project, fake_output, "box_001", latest=True)
    actions = {(r.step, r.run, r.action) for r in res}
    assert ("train", "run_20261212_080000", "imported") in actions
    assert ("train", "run_20261212_092212", "latest_set") in actions
    assert ("cleanup", "run_20261212_110637", "latest_set") in actions
    assert ("export", "run_20261212_111303", "imported") in actions
    assert not any(r.scene != "box_001" for r in res)

    tr = step_dir(project.runs_dir, "train", "box_001")
    link = tr / "run_20261212_092212"
    assert link.is_symlink() and R.is_imported(link)
    assert link.resolve() == (fake_output / "10_train" / "box_001" / "run_20261212_092212").resolve()
    assert R.read_latest(tr) == "run_20261212_092212"
    assert R.resolve_run(tr) == link
    with pytest.raises(RunStateError):
        R.ensure_writable(link)

    rec = read_json(project.imports_file)
    assert len(rec["imports"]) == 4
    assert {e["step"] for e in rec["imports"]} == {"train", "cleanup", "export"}

    runs = R.list_runs(project, scene="box_001")
    by_name = {r.run: r for r in runs}
    assert by_name["run_20261212_092212"].is_latest and by_name["run_20261212_092212"].imported
    assert by_name["run_20261212_092212"].status == "passed"
    assert by_name["run_20261212_080000"].status == "failed"
    assert by_name["run_20261212_111303"].status == "unknown"
    assert [r.step for r in R.list_runs(project, step="cleanup")] == ["cleanup"]


def test_import_again_skips_and_keeps_latest(project: ProjectPaths, fake_output: Path) -> None:
    R.import_runs(project, fake_output, "box_001", latest=True)
    tr = step_dir(project.runs_dir, "train", "box_001")
    R.set_latest(tr, tr / "run_20261212_080000")                 # 使用者在工作區改了 latest
    res = R.import_runs(project, fake_output, "box_001", latest=True)
    assert {r.action for r in res if r.action != "latest_kept"} == {"exists"}
    assert R.read_latest(tr) == "run_20261212_080000"
    assert len(read_json(project.imports_file)["imports"]) == 4    # 沒有重複紀錄


def test_import_filters(project: ProjectPaths, fake_output: Path) -> None:
    res = R.import_runs(project, fake_output, "box_001", steps=["train"], runs=["run_20261212_080000"], latest=True)
    assert [(r.run, r.action) for r in res] == [("run_20261212_080000", "imported"),
                                                ("run_20261212_092212", "latest_skipped")]
    assert R.read_latest(step_dir(project.runs_dir, "train", "box_001")) is None


def test_recorded_path_workspace_and_imported(project: ProjectPaths, fake_output: Path, tmp_path: Path) -> None:
    """上游 stats.json 的路徑（M2，docs/data_contracts.md 第 8 節）。"""
    own = make_old_run(step_dir(project.runs_dir, "ingest", "box_001"), "run_20261212_100000")
    assert R.recorded_path(project, own, "data/raw/box_001/s1") == project.workspace / "data/raw/box_001/s1"
    assert R.recorded_path(project, own, tmp_path / "abs") == tmp_path / "abs"      # 絕對路徑照原樣

    R.import_runs(project, fake_output, "box_001", steps=["train"])
    link = step_dir(project.runs_dir, "train", "box_001") / "run_20261212_092212"
    root = fake_output.parent.resolve()                     # <根目錄>/output/10_train/box_001/run → <根目錄>
    assert R.imported_source_root(link) == root
    assert R.recorded_path(project, link, "data/raw/box_001/s1") == root / "data/raw/box_001/s1"
    assert R.recorded_path(project, link, "/x/y") == Path("/x/y")


def test_imported_source_root_too_short() -> None:
    with pytest.raises(RunStateError):
        R.imported_source_root(Path("/a/b"))


def test_import_missing_source(project: ProjectPaths, tmp_path: Path) -> None:
    with pytest.raises(InputError):
        R.import_runs(project, tmp_path / "nope", "box_001")
