"""分層檢查：依賴方向只能往下（docs/architecture.md 第 1 節、CONTRIBUTING.md 第 2 節）。

    core → runtime → config → adapters → steps → pipeline → diagnostics / webui → cli / api → __main__

- 每個模組只能 import 層級比自己低的子套件，或同一個子套件。
- 套件最上層（gs3d_pipeline/__init__.py：版本號）任何層都可以 import。
- 套件內一律用絕對 import（from gs3d_pipeline.xxx import …）。

程式來源：
  ① Python 標準函式庫 ast
  ③ 自行撰寫
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[2] / "src" / "gs3d_pipeline"

RANK: dict[str, int] = {
    "core": 0,
    "runtime": 1,
    "config": 2,
    "adapters": 3,
    "steps": 4,
    "pipeline": 5,
    "diagnostics": 6,
    "webui": 6,          # M8a：gs3d serve 的網頁介面（與 diagnostics 同層，彼此不 import；cli 可以 import）
    "cli": 7,
    "api": 7,
    "__main__": 8,
}


def _unit(path: Path) -> str:
    """模組所屬的層：子套件名稱，或最上層模組的名稱（cli、diagnostics…）；__init__.py 回傳 ''。"""
    rel = path.relative_to(PKG)
    if len(rel.parts) == 1:
        return "" if rel.stem == "__init__" else rel.stem
    return rel.parts[0]


def _imports(path: Path) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [(a.name, node.lineno) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                out.append(("." * node.level + (node.module or ""), node.lineno))
            elif node.module:
                out.append((node.module, node.lineno))
    return out


MODULES = sorted(PKG.rglob("*.py"))


def test_all_units_have_rank() -> None:
    units = {_unit(p) for p in MODULES} - {""}
    assert units <= set(RANK), f"新的子套件或模組要加進 RANK：{sorted(units - set(RANK))}"


@pytest.mark.parametrize("path", MODULES, ids=lambda p: p.relative_to(PKG).as_posix())
def test_dependency_direction(path: Path) -> None:
    me = _unit(path)
    bad: list[str] = []
    for mod, line in _imports(path):
        if mod.startswith("."):
            bad.append(f"第 {line} 行：相對 import {mod}（請用絕對 import）")
            continue
        parts = mod.split(".")
        if parts[0] != "gs3d_pipeline" or len(parts) == 1:
            continue                                           # 外部套件，或套件最上層（版本號）
        target = parts[1]
        if me == "" or target == me:
            continue
        if target not in RANK:
            bad.append(f"第 {line} 行：未知的子套件 {mod}")
        elif RANK[target] >= RANK[me]:
            bad.append(f"第 {line} 行：{me}（層級 {RANK[me]}）不可 import {mod}（層級 {RANK[target]}）")
    assert not bad, "\n".join(bad)


def test_core_has_no_internal_imports() -> None:
    for path in (PKG / "core").rglob("*.py"):
        for mod, line in _imports(path):
            assert not (mod.startswith("gs3d_pipeline.") and not mod.startswith("gs3d_pipeline.core")), \
                f"{path.name} 第 {line} 行：core 不可 import {mod}"
