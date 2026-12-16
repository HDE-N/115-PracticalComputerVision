"""實驗步驟與原資料夾 box_001 的 sweep run 對照（pytest -m parity，M5）。

以 --resume 接續原版 run，不啟動子行程。

- train_sweep（GPU）：原版當時的參數，
  `--resume run_20261212_111742 --presets bilagrid,bilagrid_aa --set params.sweep.ref_preset=bilagrid`。
  - sweep_summary.csv：欄位與順序相同；各列除了 GPU 渲染的欄位以外逐字相同；
    物體區域 PSNR、Δ、覆蓋率容許絕對差 0.001（同 cleanup）。
  - sweep_summary.md 表格的資料列：相同；GPU 渲染的格容許末位差 1（四捨五入的邊界，例：22.375 → 22.38 / 22.37）。
  - stats.json 的 ref_preset、s9_run、test_every、mask_mode、eval_scales、rasterize_modes 相同；mask_ratio 差 < 1e-4。
- sfm_sweep：`--resume run_20261212_075957 --presets default,feat16k,affine_dsp,guided,hq`。
  - 不列 global（原版這組失敗，接續時會重跑）。
  - 既有 latest：tmp 工作區匯入原版當時的 sfm / align latest（run_20261203_084228、run_20261203_085708）。
  - sfm_sweep_summary.csv 的這 6 列逐字相同；md 表格的這 6 列相同；雜訊底線（noise_corner_reproj_px）相同。
- 兩者都檢查：沒有子行程的 log（全部沿用）、sweep_state.json 的格式、latest.txt（sfm / align / train）不變。

設定用本專案 configs/ 的副本（複製到 tmp）。只讀原資料夾的 output/，輸出一律寫到 tmp。

程式來源：
  ① pytest；Python 標準函式庫 csv、json
  ③ 自行撰寫
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

from conftest import PARITY_RUNS, copy_parity_configs
from gs3d_pipeline.cli import main
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import import_runs, read_latest

pytestmark = pytest.mark.parity

SCENE = "box_001"

TRAIN_SWEEP = "run_20261212_111742"
TRAIN_RUNS = ["run_20261211_101931", "run_20261212_092212"]
TRAIN_PRESETS = ["bilagrid", "bilagrid_aa"]
# GPU 渲染的欄位（物體區域）：容許絕對差
TRAIN_LOOSE = ("roi_psnr", "roi_cc_psnr", "coverage", "d_roi_psnr", "d_roi_cc_psnr",
               "roi_cc_psnr_x0.5", "d_roi_cc_psnr_x0.5", "roi_cc_psnr_x0.25", "d_roi_cc_psnr_x0.25")
# md 表格中 GPU 渲染的格（0 起算）：物體區域 PSNR、Δ、校正、Δ、×0.5、Δ、×0.25、Δ、覆蓋率
TRAIN_MD_LOOSE = range(7, 16)

SFM_SWEEP = "run_20261212_075957"
SFM_PRESETS = ["default", "feat16k", "affine_dsp", "guided", "hq"]
SFM_RUNS = ["run_20261212_075957", "run_20261212_080127", "run_20261212_080331", "run_20261212_080554",
            "run_20261212_081141"]
ALIGN_RUNS = ["run_20261212_080125", "run_20261212_080328", "run_20261212_080551", "run_20261212_081045",
              "run_20261212_082220"]
LATEST_LABEL = "latest（既有）"


@pytest.fixture
def project(tmp_path: Path) -> ProjectPaths:
    """本專案 configs/ 的副本 + tmp 工作區。"""
    root = tmp_path / "proj"
    copy_parity_configs(root / "configs")          # rig.yaml = box_001 拍攝時的標定
    (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    return ProjectPaths.discover(root, tmp_path / "workspace")


def _g(p: ProjectPaths) -> list[str]:
    return ["--root", str(p.root), "--workspace", str(p.workspace)]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _csv(path: Path) -> tuple[list[str], dict[str, dict[str, str]]]:
    """(欄位, {preset: 列})。"""
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        rows = list(r)
        return list(r.fieldnames or []), {row["preset"]: row for row in rows}


def _md_rows(path: Path) -> dict[str, list[str]]:
    """md 表格的資料列：{設定組: [各格]}（表頭與分隔線不算）。"""
    out: dict[str, list[str]] = {}
    lines = path.read_text(encoding="utf-8").splitlines()
    i = next(k for k, x in enumerate(lines) if x.startswith("| 設定組"))
    for x in lines[i + 2:]:
        if not x.startswith("|"):
            break
        cells = [c.strip() for c in x.strip().strip("|").split("|")]
        out[cells[0]] = cells
    return out


def _md_num(cell: str) -> float:
    return float(cell.replace(",", "").replace("%", "").replace("+", ""))


def _import(p: ProjectPaths, out: Path, steps: list[str], runs: list[str]) -> None:
    res = import_runs(p, out, SCENE, steps=steps, runs=runs, latest=True)
    got = {r.run for r in res if r.action in ("imported", "exists")}
    assert set(runs) <= got, f"匯入不完整：{sorted(set(runs) - got)}"


def _new_run(p: ProjectPaths, step: str, orig_name: str) -> Path:
    """本次執行產生的 run（工作區中除了匯入的原版 run 以外唯一的一個）。"""
    sdir = step_dir(p.runs_dir, step, SCENE)
    new = [d for d in sdir.iterdir() if d.is_dir() and not d.is_symlink() and d.name != orig_name]
    assert len(new) == 1, f"{step}：預期 1 個新 run，實際 {[d.name for d in new]}"
    return new[0]


def _latests(p: ProjectPaths, steps: list[str]) -> dict[str, str | None]:
    return {s: read_latest(step_dir(p.runs_dir, s, SCENE)) for s in steps}


def _no_children(run: Path) -> None:
    logs = run / "logs"
    child_logs = sorted(x.name for x in logs.iterdir()) if logs.is_dir() else []
    assert not [n for n in child_logs if n.startswith(("sfm_", "align_", "train_"))], f"啟動了子行程：{child_logs}"


# ---------------------------------------------------------------- train_sweep（GPU）
def test_train_sweep_matches_original(cuda: None, parity_output: Path, project: ProjectPaths) -> None:
    pytest.importorskip("gsplat")
    _import(project, parity_output, ["train", "align", "train_sweep"],
            [*TRAIN_RUNS, Path(PARITY_RUNS["align"]).name, TRAIN_SWEEP])
    before = _latests(project, ["train", "align"])
    code = main([*_g(project), "run", "train_sweep", "--scene", SCENE, "--resume", TRAIN_SWEEP,
                 "--presets", ",".join(TRAIN_PRESETS), "--set", "params.sweep.ref_preset=bilagrid"])
    assert code == 0
    orig = parity_output / "10_sweep" / SCENE / TRAIN_SWEEP
    new = _new_run(project, "train_sweep", TRAIN_SWEEP)
    _no_children(new)
    assert _latests(project, ["train", "align"]) == before

    # sweep_state.json：沿用原版的兩組
    st = _json(new / "sweep_state.json")
    assert st["order"] == TRAIN_PRESETS
    for n in TRAIN_PRESETS:
        e, o = st["presets"][n], _json(orig / "sweep_state.json")["presets"][n]
        assert (e["status"], e["s10_run"], e["exit_code"], e["minutes"]) == \
            (o["status"], o["s10_run"], o["exit_code"], o["minutes"])
        assert e["source"] == f"resume {TRAIN_SWEEP}"

    # sweep_summary.csv
    hn, rn = _csv(new / "sweep_summary.csv")
    ho, ro = _csv(orig / "sweep_summary.csv")
    assert hn == ho
    assert list(rn) == TRAIN_PRESETS == list(ro)
    for n in TRAIN_PRESETS:
        for k in ho:
            a, b = rn[n][k], ro[n][k]
            if k in TRAIN_LOOSE:
                assert float(a) == pytest.approx(float(b), abs=1e-3), f"{n} {k}：{a} vs {b}"
            else:
                assert a == b, f"{n} {k}：{a!r} ≠ {b!r}"

    # sweep_summary.md 表格的資料列
    mn, mo = _md_rows(new / "sweep_summary.md"), _md_rows(orig / "sweep_summary.md")
    assert list(mn) == list(mo)
    for n, cells in mo.items():
        assert len(mn[n]) == len(cells), f"{n}：格數不同"
        for j, (a, b) in enumerate(zip(mn[n], cells, strict=True)):
            if a == b:
                continue
            assert j in TRAIN_MD_LOOSE, f"{n} 第 {j} 格：{a!r} ≠ {b!r}"
            unit = 0.1 if b.endswith("%") else 0.01          # 末位差 1（覆蓋率 .1%、PSNR .2f）
            assert abs(_md_num(a) - _md_num(b)) <= unit + 1e-9, f"{n} 第 {j} 格：{a!r} vs {b!r}"
    assert (new / "compare_bilagrid_aa.jpg").is_file()

    # stats.json
    sn, so = _json(new / "stats.json"), _json(orig / "stats.json")
    for k in ("presets", "ref_preset", "s9_run", "test_every", "mask_mode", "eval_scales", "rasterize_modes"):
        assert sn[k] == so[k], f"stats.{k}：{sn[k]!r} ≠ {so[k]!r}"
    assert sn["mask_ratio"] == pytest.approx(so["mask_ratio"], abs=1e-4)


# ---------------------------------------------------------------- sfm_sweep
def test_sfm_sweep_matches_original(parity_output: Path, project: ProjectPaths) -> None:
    latest8, latest9 = Path(PARITY_RUNS["sfm"]).name, Path(PARITY_RUNS["align"]).name
    _import(project, parity_output, ["sfm", "align", "sfm_sweep"],
            [*SFM_RUNS, *ALIGN_RUNS, latest8, latest9, SFM_SWEEP])
    assert _latests(project, ["sfm", "align"]) == {"sfm": latest8, "align": latest9}
    code = main([*_g(project), "run", "sfm_sweep", "--scene", SCENE, "--resume", SFM_SWEEP,
                 "--presets", ",".join(SFM_PRESETS)])
    assert code == 0
    orig = parity_output / "08_sweep" / SCENE / SFM_SWEEP
    new = _new_run(project, "sfm_sweep", SFM_SWEEP)
    _no_children(new)
    assert _latests(project, ["sfm", "align"]) == {"sfm": latest8, "align": latest9}

    # sweep_state.json：沿用原版的 5 組（global 不在本次的設定組中）
    st = _json(new / "sweep_state.json")
    assert st["order"] == SFM_PRESETS
    so_state = _json(orig / "sweep_state.json")["presets"]
    for n in SFM_PRESETS:
        e, o = st["presets"][n], so_state[n]
        for k in ("status", "s8_run", "s9_run", "s8_exit", "s9_exit", "minutes"):
            assert e[k] == o[k], f"{n} {k}：{e[k]!r} ≠ {o[k]!r}"
        assert e["source"] == f"resume {SFM_SWEEP}"

    # sfm_sweep_summary.csv：5 組 + 既有 latest 逐字相同
    want = [*SFM_PRESETS, LATEST_LABEL]
    hn, rn = _csv(new / "sfm_sweep_summary.csv")
    ho, ro = _csv(orig / "sfm_sweep_summary.csv")
    assert hn == ho
    assert list(rn) == want
    for n in want:
        diff = {k: (rn[n][k], ro[n][k]) for k in ho if rn[n][k] != ro[n][k]}
        assert not diff, f"{n}：（本專案, 原版）{diff}"

    # md 表格的資料列
    mn, mo = _md_rows(new / "sfm_sweep_summary.md"), _md_rows(orig / "sfm_sweep_summary.md")
    assert list(mn) == want
    for n in want:
        assert mn[n] == mo[n], f"{n}：{mn[n]} ≠ {mo[n]}"

    # stats.json
    sn, so = _json(new / "stats.json"), _json(orig / "stats.json")
    assert sn["ref_preset"] == so["ref_preset"]
    assert sn["compared"] == [n for n in so["compared"] if n != "global"]
    assert sn["noise_corner_reproj_px"] == pytest.approx(so["noise_corner_reproj_px"], rel=1e-12)
