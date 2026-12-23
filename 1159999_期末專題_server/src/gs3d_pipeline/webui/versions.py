"""場景的每一個版本（M10c-1，PLAN.md 第 5.27 節 I）：列出、進去看、採用。

- 一個版本 = 一個匯出成功、有 site/ 的 export run（從網頁排程的、從終端機跑的都算）。
- 目前展示的版本 = web/assets/<場景>.json 記錄的 export run。
- adopt_version()：把這個版本每一步的 run 設為 latest（同 `gs3d runs adopt`），再把 site/assets/ 的檔案放進 web/assets/
  （內容同 export 沒有 --no-latest 時更新的檔案）。原本的版本不會刪除，可以再換回去。

程式來源：
  ① Python 標準函式庫 pathlib
  ② 本專題既有模組：runtime/run（adopt_run、list_runs、run_status）、steps/export（check_site、site_files）、
     pipeline/record（PipelineLock）、runtime/io（link_or_copy、write_json_atomic）、webui/schedule（工作的名稱與調整）
  ③ 自行撰寫（M10c-1，2026-12-22；M11c，2026-12-23：recorded_runs，版本比較頁也用）
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from gs3d_pipeline.pipeline.record import PipelineLock
from gs3d_pipeline.runtime.io import link_or_copy, write_json_atomic
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, STEPS_BY_NAME, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE, adopt_run, is_imported, list_runs, run_status
from gs3d_pipeline.steps.export import check_site, site_files
from gs3d_pipeline.webui.readers import NotFound, read_json_safe
from gs3d_pipeline.webui.rebuild import RebuildError


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def export_dir(paths: ProjectPaths, scene: str, run: str) -> Path:
    """有 site/ 的 export run；名稱不對或沒有時 NotFound。scene 由呼叫端檢查過。"""
    rd = step_dir(paths.runs_dir, "export", scene) / run
    if not RUN_NAME_RE.match(run) or not (rd / "site" / "assets" / f"{scene}.json").is_file():
        raise NotFound(f"場景 {scene} 沒有這個版本：{run}")
    return rd


def current_export(assets: Path, scene: str) -> str | None:
    v = _dict(read_json_safe(assets / f"{scene}.json")).get("export_run")
    return str(v) if v else None


def version_chain(paths: ProjectPaths, scene: str, run: str, known: Mapping[str, str] | None = None) -> dict[str, str]:
    """這個版本每一步的 run（多段錄影以逗號連接）。known = 排程紀錄（version.json 的 runs）；
    其餘沿著每個 run 記錄的上游往前找。量測不是匯出的上游，所以找「由同一個清理結果算出」的最新一次。"""
    chain: dict[str, str] = {k: str(v) for k, v in (known or {}).items() if k in PIPELINE_ORDER and v}
    chain["export"] = run
    for step in reversed(PIPELINE_ORDER):
        if step not in chain:
            continue
        rd = step_dir(paths.runs_dir, step, scene) / chain[step].split(",")[0]
        for up, info in _dict(_dict(read_json_safe(rd / "manifest.json")).get("upstream")).items():
            name = _dict(info).get("run")
            if up in PIPELINE_ORDER and name:
                chain.setdefault(up, str(name))
        parent = STEPS_BY_NAME[step].upstream        # 匯入的原版 run 沒有 manifest.json，只有 stats 的 input_run
        ref = str(_dict(read_json_safe(rd / "stats.json")).get("input_run") or "")
        if parent and RUN_NAME_RE.match(ref):
            chain.setdefault(parent, ref)
    if "evaluate" not in chain and "cleanup" in chain:
        for r in sorted(list_runs(paths, scene, "evaluate"), key=lambda r: str(r.created or ""), reverse=True):
            ups = _dict(_dict(read_json_safe(Path(r.path) / "manifest.json")).get("upstream"))
            if r.status in ("passed", "failed") and _dict(ups.get("cleanup")).get("run") == chain["cleanup"]:
                chain["evaluate"] = r.run
                break
    return chain


def recorded_runs(jobs: Iterable[Mapping[str, Any]], scene: str, run: str) -> dict[str, str] | None:
    """排程紀錄裡，匯出成這個版本的工作每一步用的 run；不是從網頁排程的時候 None。"""
    for j in jobs:
        runs = _dict(_dict(j.get("version")).get("runs"))
        if j.get("scene") == scene and runs.get("export") == run:
            return runs
    return None


def list_versions(paths: ProjectPaths, assets: Path, scene: str, jobs: Iterable[Mapping[str, Any]] = (),
                  ) -> list[dict[str, Any]]:
    """新的在前。jobs：webui/schedule.py 的 Scheduler.jobs()，用來標示版本的名稱與調整的參數。"""
    by_export: dict[str, Mapping[str, Any]] = {}
    for j in jobs:
        name = _dict(_dict(j.get("version")).get("runs")).get("export")
        if j.get("scene") == scene and name:
            by_export[str(name)] = j
    now = current_export(assets, scene)
    out = []
    for r in list_runs(paths, scene, "export"):
        cfg = read_json_safe(Path(r.path) / "site" / "assets" / f"{scene}.json")
        if not isinstance(cfg, dict) or r.status != "passed":
            continue
        job = by_export.get(r.run)
        plan = _dict(job.get("plan")) if job else {}
        chain = version_chain(paths, scene, r.run, _dict(_dict(job.get("version")).get("runs")) if job else None)
        train = step_dir(paths.runs_dir, "train", scene) / chain["train"] if "train" in chain else None
        stats = _dict(read_json_safe(train / "stats.json")) if train is not None else {}
        out.append({"run": r.run, "created": r.created, "current": r.run == now, "name": plan.get("name"),
                    "changes": plan.get("changes", []), "n_images": stats.get("n_images"), "psnr": stats.get("psnr"),
                    "steps": stats.get("max_steps_effective"), "n_gaussians": cfg.get("n_gaussians"),
                    "size_mb": cfg.get("size_mb")})
    return sorted(out, key=lambda v: str(v["created"] or ""), reverse=True)


def adopt_version(paths: ProjectPaths, assets: Path, scene: str, run: str,
                  jobs: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """改用這個版本。先檢查完再動手：任何一步的 run 不能採用時什麼都不改。"""
    rd = export_dir(paths, scene, run)
    site = rd / "site"
    cfg = _dict(read_json_safe(site / "assets" / f"{scene}.json"))
    ok, detail = check_site(site, scene, site / "assets" / f"{scene}.splat")
    if not ok:
        raise RebuildError(f"這個版本的網頁檔案不完整：{detail}")
    known = recorded_runs(jobs, scene, run)
    chain = {s: v.split(",")[-1] for s, v in version_chain(paths, scene, run, known).items()}
    for step, name in chain.items():
        sdir = step_dir(paths.runs_dir, step, scene) / name
        if not sdir.is_dir() or run_status(sdir)[0] not in ("passed", "failed"):
            raise RebuildError(f"這個版本的 {step}（{name}）已經不在，或沒有正常結束，不能採用")
    lock, _ = PipelineLock.acquire(paths, scene)              # 正在重建這個場景時：RunStateError
    try:
        for step in PIPELINE_ORDER:
            if step in chain:
                adopt_run(paths, scene, step, chain[step], by="web")
        assets.mkdir(parents=True, exist_ok=True)
        for f in site_files(scene, cfg):
            if f.startswith("assets/") and f != f"assets/{scene}.json":
                # 匯入的 run 用複製：不讓 web/assets/ 和原資料夾共用同一個檔案
                link_or_copy(site / f, assets / Path(f).name, allow_link=not is_imported(rd))
        write_json_atomic(assets / f"{scene}.json", cfg)      # 最後才換：網頁讀到新設定時，模型已經就位
    finally:
        lock.release()
    return {"scene": scene, "run": run, "adopted": chain}
