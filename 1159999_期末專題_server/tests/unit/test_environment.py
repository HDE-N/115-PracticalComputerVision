"""環境檔 envs/gs3d.yml、envs/colmap.yml（M6a 第 0.5 項）：已安裝的套件版本要和環境檔寫的一致。

環境檔的 pip 段寫 `名稱==版本` 的，用 importlib.metadata 比對目前（執行 pytest 的）環境；不一致時測試失敗，
請更新環境檔（換了版本）或重建環境（環境被改動）。

程式來源：
  ① pytest；PyYAML；Python 標準函式庫 importlib.metadata、sys
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 0.5 項）
"""

from __future__ import annotations

import sys
from importlib import metadata

import pytest
import yaml

from conftest import REPO_ROOT

ENVS = REPO_ROOT / "envs"


def _env(name: str) -> dict:
    data = yaml.safe_load((ENVS / f"{name}.yml").read_text(encoding="utf-8"))
    assert isinstance(data, dict) and data.get("name") == name
    return data


def _pip_pins(env: dict) -> dict[str, str]:
    """pip 段中 `名稱==版本` 的套件（略過 --extra-index-url 等選項）。"""
    pins: dict[str, str] = {}
    for dep in env["dependencies"]:
        if isinstance(dep, dict) and "pip" in dep:
            for line in dep["pip"]:
                if not line.startswith("-") and "==" in line:
                    name, ver = line.split("==", 1)
                    pins[name.strip()] = ver.strip()
    return pins


def _conda_spec(env: dict, name: str) -> str | None:
    for dep in env["dependencies"]:
        if isinstance(dep, str) and (dep == name or dep.startswith(f"{name}=")):
            return dep
    return None


def test_env_files_parse() -> None:
    gs3d = _env("gs3d")
    pins = _pip_pins(gs3d)
    assert pins["numpy"] == "1.26.4"            # CLAUDE.md 第 2 節：numpy 固定 1.26.4
    assert {"torch", "torchvision", "opencv-python", "pydantic", "pyyaml"} <= set(pins)
    assert _conda_spec(gs3d, "python") == "python=3.12"
    colmap = _env("colmap")
    assert (_conda_spec(colmap, "colmap") or "").startswith("colmap=4.2.1")


def test_python_version_matches_env() -> None:
    assert f"{sys.version_info.major}.{sys.version_info.minor}" == "3.12", "請在 conda 環境 gs3d 執行"


@pytest.mark.parametrize("name,version", sorted(_pip_pins(_env("gs3d")).items()))
def test_installed_version_matches_env(name: str, version: str) -> None:
    try:
        installed = metadata.version(name)
    except metadata.PackageNotFoundError:
        pytest.fail(f"{name} 沒有安裝（envs/gs3d.yml 要求 {version}）")
    assert installed == version, f"{name}：已安裝 {installed}，envs/gs3d.yml 寫 {version}"
