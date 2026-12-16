"""前段步驟與原資料夾 box_001 結果對照（pytest -m parity，M2）：ingest、preprocess、sfm 的指令、align。

- ingest：從原資料夾的拍攝 session 匯入到 tmp 工作區（link_mode=copy，不建立指向原資料夾的硬連結），
  manifest.csv、groups.csv 逐位元組相同；stats.json 除了 source、import（複製 vs 原版的硬連結）以外相同。
- preprocess：接著上面的 ingest 執行，frames.csv、groups.csv 逐位元組相同；stats.json 除了 input_run 以外相同。
- sfm：不執行 COLMAP。以原版 run 的路徑組出指令，與原版 run.log 的「$ 」行逐字（shlex 切分後）比對。
- align：把原版 sfm run 匯入 tmp 工作區（符號連結，唯讀）後執行，stats.json、alignment.json 相同，
  corners.csv、detections.csv、sparse_aligned/、dataset/sparse/0/ 逐位元組相同。

設定用本專案 configs/ 的副本（複製到 tmp）。只讀原資料夾的 output/ 與 data/，輸出一律寫到 tmp。

程式來源：
  ① pytest；Python 標準函式庫 filecmp、shlex
  ③ 自行撰寫
"""

from __future__ import annotations

import filecmp
import json
import shlex
from pathlib import Path
from typing import Any

import pytest

from conftest import PARITY_RUNS, copy_parity_configs
from gs3d_pipeline.adapters.colmap import SfmCommands, sfm_settings
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.core.rig import select_rig_profile
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import import_runs, read_latest

pytestmark = pytest.mark.parity

SESSION_DIR = "data/box_001/20261202_175718"      # 原資料夾根目錄下的拍攝 session（原版 S6 的 --source）
LOG_CMD = "[INFO] $ "                             # 原版 run.log 記錄外部指令的行


def _run(out: Path, step: str) -> Path:
    return out / PARITY_RUNS[step]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _g(p: ProjectPaths) -> list[str]:
    return ["--root", str(p.root), "--workspace", str(p.workspace)]


def _latest(p: ProjectPaths, step: str) -> Path:
    sdir = step_dir(p.runs_dir, step, "box_001")
    name = read_latest(sdir)
    assert name is not None, f"{step} 沒有 latest.txt"
    return sdir / name


def _check_marks(run: Path) -> list[tuple[str, bool, bool]]:
    return [(c["name"], c["ok"], c["warn_only"]) for c in _json(run / "checks.json")["checks"]]


def _same_files(a: Path, b: Path, names: list[str]) -> None:
    for n in names:
        assert filecmp.cmp(a / n, b / n, shallow=False), f"{n} 與原版不同"


@pytest.fixture(scope="module")
def real_project(tmp_path_factory: pytest.TempPathFactory) -> ProjectPaths:
    """本專案 configs/ 的副本 + tmp 工作區。"""
    base = tmp_path_factory.mktemp("parity_front")
    root = base / "proj"
    copy_parity_configs(root / "configs")          # rig.yaml = box_001 拍攝時的標定
    (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    return ProjectPaths.discover(root, base / "workspace")


@pytest.fixture(scope="module")
def ingested(parity_output: Path, real_project: ProjectPaths) -> Path:
    src = parity_output.parent / SESSION_DIR
    if not (src / "session.json").is_file():
        pytest.skip(f"找不到原資料夾的拍攝 session：{src}")
    assert main([*_g(real_project), "run", "ingest", "--scene", "box_001", "--source", str(src),
                 "--set", "params.ingest.link_mode=copy"]) == 0
    return _latest(real_project, "ingest")


@pytest.fixture(scope="module")
def preprocessed(ingested: Path, real_project: ProjectPaths) -> Path:
    assert main([*_g(real_project), "run", "preprocess", "--scene", "box_001"]) == 0
    return _latest(real_project, "preprocess")


# ---------------------------------------------------------------- ingest
def test_ingest_matches_original(parity_output: Path, ingested: Path) -> None:
    orig = _run(parity_output, "ingest")
    _same_files(ingested, orig, ["manifest.csv", "groups.csv"])
    new, old = _json(ingested / "stats.json"), _json(orig / "stats.json")
    assert new["import"] == {"linked": 0, "copied": old["import"]["linked"], "exists": 0, "updated": 0}
    skip = {"source", "import"}
    assert {k: v for k, v in new.items() if k not in skip} == {k: v for k, v in old.items() if k not in skip}
    assert _check_marks(ingested) == _check_marks(orig)


# ---------------------------------------------------------------- preprocess
def test_preprocess_matches_original(parity_output: Path, preprocessed: Path) -> None:
    orig = _run(parity_output, "preprocess")
    _same_files(preprocessed, orig, ["frames.csv", "groups.csv"])
    new, old = _json(preprocessed / "stats.json"), _json(orig / "stats.json")
    assert new["input_run"] != old["input_run"]
    assert {k: v for k, v in new.items() if k != "input_run"} == {k: v for k, v in old.items() if k != "input_run"}
    assert _check_marks(preprocessed) == _check_marks(orig)
    for c in new["cameras"]:
        files = sorted(p.name for p in (preprocessed / "images" / f"cam{c}").iterdir())
        assert files == sorted(p.name for p in (orig / "images" / f"cam{c}").iterdir())


# ---------------------------------------------------------------- sfm（指令）
def test_sfm_commands_match_original_log(parity_output: Path, real_project: ProjectPaths) -> None:
    orig = _run(parity_output, "sfm")
    logged = [shlex.split(ln.split(LOG_CMD, 1)[1]) for ln in (orig / "run.log").read_text(encoding="utf-8").splitlines()
              if LOG_CMD in ln]
    stats = _json(orig / "stats.json")
    img_dir = Path(logged[0][logged[0].index("--image_path") + 1])            # 原版 preprocess 的 images/
    run_dir = Path(logged[0][logged[0].index("--database_path") + 1]).parent  # 原版記錄的 run 路徑

    cfg = load_config(real_project, "box_001")
    cc = cfg.model.pipeline.colmap
    cams = list(stats["cameras"])
    prof, why = select_rig_profile(cfg.data.get("rig"), "object", cams, [2048, 1536])
    assert prof is not None, why
    s = sfm_settings(cc, colmap=real_project.in_root(cc.bin), scene_type="object", calibrated=True,
                     use_rig=False, vocab_tree=None)
    cmds = SfmCommands(s, run_dir, img_dir, cams, {c: prof["cameras"][c]["params"] for c in cams})
    planned = [cmd for _, cmd in cmds.planned(stats["model_used"])]
    assert len(planned) == len(logged) == 7
    for new, old in zip(planned, logged, strict=True):
        assert new == old


# ---------------------------------------------------------------- align
def test_align_matches_original(parity_output: Path, real_project: ProjectPaths) -> None:
    orig_sfm = _run(parity_output, "sfm")
    import_runs(real_project, parity_output, "box_001", steps=["sfm"], runs=[orig_sfm.name])
    assert main([*_g(real_project), "run", "align", "--scene", "box_001", "--input-run", orig_sfm.name]) == 0
    new = _latest(real_project, "align")
    orig = _run(parity_output, "align")

    assert _json(new / "stats.json") == _json(orig / "stats.json")
    assert _json(new / "alignment.json") == _json(orig / "alignment.json")
    assert _check_marks(new) == _check_marks(orig)
    _same_files(new, orig, ["corners.csv", "detections.csv"])
    _same_files(new / "sparse_aligned", orig / "sparse_aligned", ["cameras.txt", "images.txt", "points3D.txt"])
    _same_files(new / "dataset" / "sparse" / "0", orig / "dataset" / "sparse" / "0",
                ["cameras.bin", "images.bin", "points3D.bin"])
    names = sorted(p.name for p in (new / "dataset" / "images").iterdir())
    assert names == sorted(p.name for p in (orig / "dataset" / "images").iterdir())
    some = names[0]
    assert filecmp.cmp(new / "dataset" / "images" / some, orig / "dataset" / "images" / some, shallow=False)
    assert not (new / "dataset" / "images" / some).samefile(orig / "dataset" / "images" / some)   # 複製，不是硬連結
