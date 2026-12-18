"""後段步驟與原資料夾 box_001 結果對照（pytest -m parity，M3）：train 的指令、cleanup、evaluate、export、dense。

- train：不訓練（30000 步要 27 分鐘，且結果有隨機性）。
  - 以設定組出指令，與原版 stats.json 的 command 逐字比對（Python 執行檔以 samefile 比對）。
  - 另以 gsplat 的 `--help` 確認指令中的參數名稱都存在（需要 ~/gsplat；不需要 GPU）。
- cleanup（GPU）：匯入原版 train、align run 後執行。
  - cleaned.ply 逐位元組相同。
  - filter_steps.csv 的刪除數、剩餘數、規則相同；PSNR 差 < 0.001 dB。
  - stats.json 同上（PSNR 以外的數值相對差 < 1e-6）。
- evaluate：以 `--latest` 匯入整條鏈（ingest … cleanup）後執行。
  - metrics.json、stats.json 除了 generated、s11_run 以外相同（相對差 < 1e-9）。
  - components.csv 逐位元組相同。
  - summary.md 把產生時間與 run 名稱換掉後相同。
- export（GPU）：匯入原版 cleanup（+ 它記錄的 train、align）與 evaluate 後執行。
  - .splat 逐位元組相同。
  - site/index.html：原版的每一行（檔頭註解以外；預設場景那一行換成 M6a 決定 6 的寫法）都依原順序出現在新版，
    也就是新版只多出行、沒有改或刪原版的行（M7e 加教室的走動模式後，2026-12-18 使用者同意改成這個比法；
    原本是「M6a 的兩行換回原版後逐位元組相同」）。
  - 網頁設定除了 created、export_run 以外相同。
- dense：匯入原版的 dense 工作區 run，以 `--reuse-dense` 執行（不跑 COLMAP；同原版加 `params.evaluate.table_y_m=0.0`）。
  - fused_crop.ply、mesh_*_crop.ply、components.csv 逐位元組相同。
  - stats.json 除了 dataset、workspace（原版是 output/… 路徑）以外相同。
  - 沒有 GPU 時不比 nn 與 gpu_used。
- pipeline（M4，GPU）：匯入原版 ingest … train 後執行 `pipeline run --from cleanup --to export`。
  - 流程傳遞的上游 run 正確；cleaned.ply、components.csv、.splat 與原版位元組相同。

設定用本專案 configs/ 的副本（複製到 tmp）；網頁用本專案 web/index.html 的副本。
只讀原資料夾的 output/，輸出一律寫到 tmp。

程式來源：
  ① pytest；Python 標準函式庫 csv、filecmp、shutil
  ③ 自行撰寫
"""

from __future__ import annotations

import csv
import filecmp
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

from conftest import PARITY_RUNS, REPO_ROOT, copy_parity_configs
from gs3d_pipeline.adapters.gsplat import check_help, plan_training
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.core.gpu import cuda_available
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import import_runs, read_latest

pytestmark = pytest.mark.parity

SCENE = "box_001"


def _run(out: Path, step: str) -> Path:
    return out / PARITY_RUNS[step]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _g(p: ProjectPaths) -> list[str]:
    return ["--root", str(p.root), "--workspace", str(p.workspace)]


def _latest(p: ProjectPaths, step: str) -> Path:
    sdir = step_dir(p.runs_dir, step, SCENE)
    name = read_latest(sdir)
    assert name is not None, f"{step} 沒有 latest.txt"
    return sdir / name


def _check_marks(run: Path) -> list[tuple[str, bool, bool]]:
    return [(c["name"], c["ok"], c["warn_only"]) for c in _json(run / "checks.json")["checks"]]


def _same_files(a: Path, b: Path, names: list[str]) -> None:
    for n in names:
        assert filecmp.cmp(a / n, b / n, shallow=False), f"{n} 與原版不同"


# M6a 決定 6：web/index.html 拿掉 box_001 預設場景（改了 1 行、加了 1 行；site/ 的 meta 一定有場景，加的那行不會執行）
WEB_DEFAULT_NEW = b"""?.content || "";\n"""
WEB_DEFAULT_ORIG = b"""?.content || "box_001";\n"""
WEB_HINT_LINE_START = b"""    if (!scene) throw new Error("""


def _without_header(data: bytes) -> list[bytes]:
    """去掉檔頭的註解（第一個 `<!--` 行到第一個 `-->` 行，含）後的各行。"""
    lines = data.split(b"\n")
    start, end = lines.index(b"<!--"), lines.index(b"-->")
    return lines[:start] + lines[end + 1:]


def _original_lines_missing(new_index: Path, orig_index: Path) -> list[bytes]:
    """原版 site/index.html 的哪些行沒有依原順序出現在新版（空串列 = 新版只多出行）。

    比較前：兩邊都去掉檔頭註解（程式來源說明，M7e 改寫）；原版的預設場景那一行換成 M6a 決定 6 的寫法。
    M6a 的兩行各必須剛好出現一次。比法：依序在新版中找原版的每一行（子序列；貪婪地找最早的相符行即可判定）。
    """
    data = new_index.read_bytes()
    assert data.count(WEB_DEFAULT_NEW) == 1, "預設場景那一行不是 M6a 的寫法"
    assert sum(s.startswith(WEB_HINT_LINE_START) for s in data.split(b"\n")) == 1, \
        "沒有場景時顯示提示的那一行不是剛好一行"
    new = _without_header(data)
    orig = _without_header(orig_index.read_bytes().replace(WEB_DEFAULT_ORIG, WEB_DEFAULT_NEW))
    missing: list[bytes] = []
    i = 0
    for line in orig:
        j = i
        while j < len(new) and new[j] != line:
            j += 1
        if j == len(new):
            missing.append(line)
        else:
            i = j + 1
    return missing


def _drop(d: dict[str, Any], keys: set[str]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if k not in keys}


def _is_num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _close(new: Any, old: Any, where: str = "$", *, rel: float = 1e-9, loose: tuple[str, ...] = (),
           loose_abs: float = 1e-3, _in_loose: bool = False) -> None:
    """遞迴比較 JSON 值：數值以相對差 rel 比較。

    鍵名含 loose 中字串的（整個子樹）改以絕對差 loose_abs 比較（GPU 渲染的 PSNR）。
    """
    if isinstance(old, dict):
        assert isinstance(new, dict), f"{where}：型別不同"
        assert sorted(new) == sorted(old), f"{where}：鍵不同 {sorted(set(new) ^ set(old))}"
        for k in old:
            _close(new[k], old[k], f"{where}.{k}", rel=rel, loose=loose, loose_abs=loose_abs,
                   _in_loose=_in_loose or any(s in k for s in loose))
        return
    if isinstance(old, list):
        assert isinstance(new, list) and len(new) == len(old), f"{where}：長度不同"
        for i, (a, b) in enumerate(zip(new, old, strict=True)):
            _close(a, b, f"{where}[{i}]", rel=rel, loose=loose, loose_abs=loose_abs, _in_loose=_in_loose)
        return
    if _is_num(old) and _is_num(new):
        if isinstance(old, int) and isinstance(new, int):
            assert new == old, f"{where}：{new} ≠ {old}"
        elif _in_loose:
            assert new == pytest.approx(old, abs=loose_abs, nan_ok=True), f"{where}：{new} vs {old}"
        else:
            assert new == pytest.approx(old, rel=rel, abs=0.0, nan_ok=True), f"{where}：{new} vs {old}"
        return
    assert new == old, f"{where}：{new!r} ≠ {old!r}"


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture
def project(tmp_path: Path) -> ProjectPaths:
    """本專案 configs/ 與 web/index.html 的副本 + tmp 工作區（每個測試各自一份，latest.txt 互不影響）。"""
    root = tmp_path / "proj"
    copy_parity_configs(root / "configs")          # rig.yaml = box_001 拍攝時的標定
    (root / "web").mkdir()
    shutil.copy2(REPO_ROOT / "web" / "index.html", root / "web" / "index.html")
    (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    return ProjectPaths.discover(root, tmp_path / "workspace")


def _import(p: ProjectPaths, out: Path, keys: list[str], *, latest: bool = True) -> None:
    runs = [Path(PARITY_RUNS[k]).name for k in keys]
    steps = sorted({k.removesuffix("_ws") for k in keys})
    res = import_runs(p, out, SCENE, steps=steps, runs=runs, latest=latest)
    got = {r.run for r in res if r.action in ("imported", "exists")}
    assert set(runs) <= got, f"匯入不完整：{sorted(set(runs) - got)}"


# ---------------------------------------------------------------- train（指令）
def _orig_train_cmd(parity_output: Path) -> list[str]:
    return [str(a) for a in _json(_run(parity_output, "train") / "stats.json")["command"]]


def _plan_like_original(parity_output: Path, project: ProjectPaths) -> tuple[Any, list[str]]:
    old = _orig_train_cmd(parity_output)
    cfg = load_config(project, SCENE)
    tc = cfg.model.pipeline.trainer
    assert tc.preset == "bilagrid_aa"                     # 原版 run 以 --set pipeline.trainer.preset=bilagrid_aa 執行
    plan = plan_training(tc, python=sys.executable, gsplat_dir=project.in_root(tc.gsplat_dir),
                         data_dir=Path(old[old.index("--data-dir") + 1]),
                         result_dir=Path(old[old.index("--result-dir") + 1]))
    return plan, old


def test_train_command_matches_original(parity_output: Path, project: ProjectPaths) -> None:
    plan, old = _plan_like_original(parity_output, project)
    assert plan.cmd[1:] == old[1:]
    if Path(old[0]).exists():                             # Python：原版記錄的是解析後的執行檔
        assert Path(plan.cmd[0]).resolve().samefile(Path(old[0]).resolve()), \
            f"pytest 用的 Python（{plan.cmd[0]}）不是原版的 gs3d 環境（{old[0]}）"


def test_train_command_passes_gsplat_help(parity_output: Path, project: ProjectPaths, tmp_path: Path) -> None:
    plan, _ = _plan_like_original(parity_output, project)
    if not plan.script.is_file():
        pytest.skip(f"找不到 {plan.script}")
    missing, hint = check_help(plan, tmp_path / "logs")
    assert missing == [], hint
    assert "--use-bilateral-grid" in (tmp_path / "logs" / "help_simple_trainer.log").read_text(encoding="utf-8")


# ---------------------------------------------------------------- cleanup（GPU）
def test_cleanup_matches_original(cuda: None, parity_output: Path, project: ProjectPaths) -> None:
    pytest.importorskip("gsplat")
    _import(project, parity_output, ["train", "align"])
    assert main([*_g(project), "run", "cleanup", "--scene", SCENE]) == 0
    new, orig = _latest(project, "cleanup"), _run(parity_output, "cleanup")

    _same_files(new, orig, ["cleaned.ply"])
    rn, ro = _csv_rows(new / "filter_steps.csv"), _csv_rows(orig / "filter_steps.csv")
    assert [(r["step"], r["removed"], r["remaining"], r["rule"]) for r in rn] == \
        [(r["step"], r["removed"], r["remaining"], r["rule"]) for r in ro]
    for a, b in zip(rn, ro, strict=True):
        for k in ("psnr_full_db", "psnr_object_db", "psnr_opaque_db"):
            assert float(a[k]) == pytest.approx(float(b[k]), abs=1e-3), f"{a['step']} {k}"
    _close(_json(new / "stats.json"), _json(orig / "stats.json"), rel=1e-6, loose=("psnr",))
    assert _check_marks(new) == _check_marks(orig)


# ---------------------------------------------------------------- evaluate
def test_evaluate_matches_original(parity_output: Path, project: ProjectPaths) -> None:
    _import(project, parity_output, ["ingest", "preprocess", "sfm", "align", "train", "cleanup"])
    assert main([*_g(project), "run", "evaluate", "--scene", SCENE]) == 0
    new, orig = _latest(project, "evaluate"), _run(parity_output, "evaluate")

    mn, mo = _json(new / "metrics.json"), _json(orig / "metrics.json")
    assert mn["s11_run"] == new.name
    skip = {"generated", "s11_run"}
    _close(_drop(mn, skip), _drop(mo, skip))
    _close(_json(new / "stats.json"), _json(orig / "stats.json"))
    _same_files(new, orig, ["components.csv"])
    sn = (new / "summary.md").read_text(encoding="utf-8")
    so = (orig / "summary.md").read_text(encoding="utf-8")
    sn = sn.replace(mn["generated"], "<generated>").replace(new.name, "<run>")
    so = so.replace(mo["generated"], "<generated>").replace(orig.name, "<run>")
    assert sn == so
    assert _check_marks(new) == _check_marks(orig)


# ---------------------------------------------------------------- export（GPU）
def test_export_matches_original(cuda: None, parity_output: Path, project: ProjectPaths) -> None:
    pytest.importorskip("gsplat")
    _import(project, parity_output, ["train", "align", "cleanup", "evaluate"])
    assert main([*_g(project), "run", "export", "--scene", SCENE]) == 0
    new, orig = _latest(project, "export"), _run(parity_output, "export")

    _same_files(new, orig, [f"{SCENE}.splat"])
    _same_files(new / "site", orig / "site", [f"assets/{SCENE}.splat"])
    missing = _original_lines_missing(new / "site" / "index.html", orig / "site" / "index.html")
    assert not missing, f"site/index.html 有 {len(missing)} 行原版的內容被改或刪，例：{missing[:3]}"
    skip_cfg = {"created", "export_run"}
    wn, wo = _json(new / f"{SCENE}.json"), _json(orig / f"{SCENE}.json")
    assert wn["export_run"] == new.name
    _close(_drop(wn, skip_cfg), _drop(wo, skip_cfg))
    _close(_drop(_json(new / "site" / "assets" / f"{SCENE}.json"), skip_cfg), _drop(wo, skip_cfg))

    sn, so = _json(new / "stats.json"), _json(orig / "stats.json")
    sn["web_config"], so["web_config"] = _drop(sn["web_config"], skip_cfg), _drop(so["web_config"], skip_cfg)
    _close(_drop(sn, {"site"}), _drop(so, {"site"}), rel=1e-6, loose=("psnr",))   # site：原版是 output/… 路徑
    assert sn["site"] == project.rel(new / "site")
    assert _check_marks(new) == _check_marks(orig)
    assert filecmp.cmp(project.root / "web" / "assets" / f"{SCENE}.splat", orig / f"{SCENE}.splat", shallow=False)


# ---------------------------------------------------------------- dense（--reuse-dense）
def test_dense_reuse_matches_original(parity_output: Path, project: ProjectPaths) -> None:
    _import(project, parity_output, ["align", "train", "cleanup", "evaluate", "dense_ws"])
    ws_run = Path(PARITY_RUNS["dense_ws"]).name
    assert main([*_g(project), "run", "dense", "--scene", SCENE, "--reuse-dense", ws_run,
                 "--set", "params.evaluate.table_y_m=0.0"]) == 0
    new, orig = _latest(project, "dense"), _run(parity_output, "dense")
    assert new.name != ws_run

    _same_files(new, orig, ["fused_crop.ply", "mesh_poisson_crop.ply", "mesh_delaunay_crop.ply", "components.csv"])
    sn, so = _json(new / "stats.json"), _json(orig / "stats.json")
    assert sn["reuse_dense"] == ws_run
    skip = {"dataset", "workspace"}
    if not cuda_available():                              # 沒有 GPU：3DGS ↔ 稠密點距離與檢查圖略過
        assert sn["nn"] is None
        assert sn["gpu_used"]["nn"] is False and sn["gpu_used"]["render"] is False
        skip |= {"nn", "gpu_used"}
    _close(_drop(sn, skip), _drop(so, skip), rel=1e-6)
    assert _check_marks(new) == _check_marks(orig)


# ---------------------------------------------------------------- pipeline（M4，GPU）
def test_pipeline_cleanup_to_export_matches_original(cuda: None, parity_output: Path, project: ProjectPaths) -> None:
    """匯入原版 ingest … train（含 latest）後執行 `pipeline run --from cleanup --to export`。

    流程把本次產生的 cleanup run 以 --input-run 傳給 evaluate、export；計算與 M3 的單步執行相同，
    所以 cleaned.ply、.splat、components.csv 要與原版位元組相同。
    """
    pytest.importorskip("gsplat")
    _import(project, parity_output, ["ingest", "preprocess", "sfm", "align", "train"])
    assert main([*_g(project), "pipeline", "run", "--scene", SCENE, "--from", "cleanup", "--to", "export"]) == 0
    rec_dirs = sorted((project.pipelines_dir / SCENE).glob("run_*"))
    assert len(rec_dirs) == 1
    data = _json(rec_dirs[0] / "pipeline.json")
    assert data["state"] == "passed" and data["steps"] == ["cleanup", "evaluate", "export"]
    res = data["results"]
    assert res["cleanup"]["input_run"] is None                     # 範圍外的上游 train：讀 latest（匯入的原版）
    assert res["evaluate"]["input_run"] == res["export"]["input_run"] == res["cleanup"]["run"]

    cl, ev, ex = (_latest(project, s) for s in ("cleanup", "evaluate", "export"))
    assert [cl.name, ev.name, ex.name] == [res[s]["run"] for s in ("cleanup", "evaluate", "export")]
    _same_files(cl, _run(parity_output, "cleanup"), ["cleaned.ply"])
    _same_files(ev, _run(parity_output, "evaluate"), ["components.csv"])
    _same_files(ex, _run(parity_output, "export"), [f"{SCENE}.splat"])
    assert _json(cl / "stats.json")["input_run"] == Path(PARITY_RUNS["train"]).name
