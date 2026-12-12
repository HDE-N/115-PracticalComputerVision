"""共用的 pytest fixture。

- project：在 tmp_path 建一個測試用專案（configs/ 複製自本專案；board.yaml、rig.yaml 用合成的值），工作區也在 tmp_path。
  測試只寫入 tmp_path，不碰本專案的 workspace/。
- fake_output：模擬原資料夾 output/ 的結構（給 runs import 測試）。

程式來源：
  ① pytest（fixture、monkeypatch）；Python 標準函式庫 shutil
  ③ 自行撰寫
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from gs3d_pipeline.runtime.paths import ENV_ROOT, ENV_WORKSPACE, ProjectPaths

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_CONFIGS = REPO_ROOT / "configs"

BOARD = {
    "name": "test-board", "dictionary": "DICT_5X5_100", "squares_x": 12, "squares_y": 9,
    "square_length_mm": 30.0, "marker_length_mm": 22.5, "legacy_pattern": False,
}
RIG = {
    "profiles": {
        "object": {
            "image_size": [2048, 1536],
            "calibrated": "2026-01-01T00:00:00",          # 額外欄位：rig.yaml 允許
            "cameras": {
                0: {"model": "FULL_OPENCV", "params": [2000.0, 2000.0, 1024.0, 768.0, *([0.0] * 8)],
                    "image_size": [2048, 1536],
                    "cam_from_rig": {"R": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "t": [0, 0, 0]}},
            },
        }
    }
}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_ROOT, raising=False)
    monkeypatch.delenv(ENV_WORKSPACE, raising=False)


@pytest.fixture
def project(tmp_path: Path) -> ProjectPaths:
    root = tmp_path / "proj"
    cdir = root / "configs"
    (cdir / "scenes").mkdir(parents=True)
    for name in ("pipeline.yaml", "params.yaml"):
        shutil.copy(REAL_CONFIGS / name, cdir / name)
    for p in (REAL_CONFIGS / "scenes").glob("*.yaml"):
        shutil.copy(p, cdir / "scenes" / p.name)
    (cdir / "board.yaml").write_text(yaml.safe_dump(BOARD), encoding="utf-8")
    (cdir / "rig.yaml").write_text(yaml.safe_dump(RIG), encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    return ProjectPaths.discover(root, root / "workspace")


def write_yaml(path: Path, data: object) -> None:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def read_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def make_old_run(sdir: Path, name: str, passed: bool | None = True, error: str | None = None) -> Path:
    """原資料夾格式的 run（沒有 manifest.json；checks.json 決定狀態）。passed=None 表示沒有 checks.json。"""
    run = sdir / name
    run.mkdir(parents=True)
    if passed is not None:
        checks: dict = {"passed": passed, "checks": []}
        if error is not None:
            checks["error"] = error
        (run / "checks.json").write_text(json.dumps(checks), encoding="utf-8")
    (run / "stats.json").write_text(json.dumps({"input_run": "run_x"}), encoding="utf-8")
    return run


@pytest.fixture
def fake_output(tmp_path: Path) -> Path:
    """原資料夾 output/：10_train 有兩個 run（latest = 第二個）、12_cleanup 一個、14_export 沒有 latest。"""
    out = tmp_path / "orig_output"
    tr = out / "10_train" / "box_001"
    make_old_run(tr, "run_20261212_080000", passed=False)
    make_old_run(tr, "run_20261212_092212", passed=True)
    (tr / "latest.txt").write_text("run_20261212_092212\n", encoding="utf-8")
    cl = out / "12_cleanup" / "box_001"
    make_old_run(cl, "run_20261212_110637", passed=True)
    (cl / "latest.txt").write_text("run_20261212_110637\n", encoding="utf-8")
    make_old_run(out / "14_export" / "box_001", "run_20261212_111303", passed=None)
    make_old_run(out / "10_train" / "other_scene", "run_20261212_000000")
    return out
