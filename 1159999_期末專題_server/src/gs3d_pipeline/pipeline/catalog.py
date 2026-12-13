"""給前端的總表（M4：gs3d catalog）：場景、各步驟的 run、主要指標與產出、網頁模型、流程。

格式見 docs/data_contracts.md 第 11 節。只讀取，不寫任何檔案（寫檔由 CLI 的 --output 處理）。
- 每一步列出哪些指標、產出：runtime/layout.py 的 StepInfo.metrics、StepInfo.outputs。
- run 的狀態沿用 runtime/run.py 的 list_runs（含 interrupted 判斷、匯入、採用）。
- 不 import steps：evaluate 的 run 追溯不變。

程式來源：
  ① Python 標準函式庫 pathlib、datetime
  ③ 自行撰寫（原資料夾沒有；對應原 REFACTOR_PLAN P3-4）
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.loader import list_scenes, load_config
from gs3d_pipeline.pipeline.record import list_pipelines, read_pipeline
from gs3d_pipeline.runtime.errors import ConfigError, Gs3dError
from gs3d_pipeline.runtime.io import load_yaml, read_json_or, to_builtin
from gs3d_pipeline.runtime.layout import STEPS, StepInfo
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RunRecord, list_runs, read_latest

SCHEMA_VERSION = 1
DEFAULT_WEB_DIR = "web"


# ---------------------------------------------------------------- 小工具
def get_path(data: Any, dotted: str) -> Any:
    """stats 的巢狀鍵（a.b）；沒有時回傳 None。"""
    cur = data
    for part in dotted.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _read_dict(path: Path) -> dict[str, Any]:
    """讀 JSON 物件；不存在或格式錯誤時回傳 {}（catalog 不因單一 run 的檔案損壞而失敗）。"""
    try:
        data = read_json_or(path, None)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def extract_metrics(stats: Mapping[str, Any], keys: Sequence[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in keys:
        v = get_path(stats, k)
        if v is not None:
            out[k] = v
    return out


def list_outputs(paths: ProjectPaths, run_dir: Path, specs: Sequence[tuple[str, str]]) -> list[dict[str, Any]]:
    """存在的主要產出：路徑（相對於工作區）、類型、大小（資料夾為 None）。"""
    out: list[dict[str, Any]] = []
    for pattern, kind in specs:
        found = sorted(run_dir.glob(pattern)) if "*" in pattern else [run_dir / pattern]
        for p in found:
            if not p.exists():
                continue
            out.append({"path": paths.ws_rel(p), "kind": kind, "bytes": p.stat().st_size if p.is_file() else None})
    return out


def check_summary(run_dir: Path) -> tuple[list[str], str | None]:
    """（未通過的檢查名稱（不含 warn_only）, 錯誤訊息）。"""
    ck = _read_dict(run_dir / "checks.json")
    failed = [str(c.get("name")) for c in ck.get("checks", [])
              if isinstance(c, dict) and not c.get("ok") and not c.get("warn_only")]
    err = ck.get("error")
    return failed, (str(err) if err else None)


def scene_names(paths: ProjectPaths) -> list[str]:
    """configs/scenes/ 的場景（不含範本）+ 工作區中有 run 或流程紀錄的場景。"""
    names = set(list_scenes(paths))
    for info in STEPS:
        base = paths.runs_dir / info.dir_name
        if base.is_dir():
            names |= {p.name for p in base.iterdir() if p.is_dir()}
    if paths.pipelines_dir.is_dir():
        names |= {p.name for p in paths.pipelines_dir.iterdir() if p.is_dir()}
    return sorted(names)


# ---------------------------------------------------------------- 各部分
def _run_entry(paths: ProjectPaths, info: StepInfo, r: RunRecord) -> dict[str, Any]:
    rd = Path(r.path)
    failed, err = check_summary(rd)
    stats = _read_dict(rd / "stats.json")
    return {
        "run": r.run, "path": paths.ws_rel(rd), "status": r.status, "exit_code": r.exit_code,
        "created": r.created, "imported": r.imported, "is_latest": r.is_latest, "adopted": r.adopted,
        "failed_checks": failed, "error": err,
        "metrics": extract_metrics(stats, info.metrics),
        "outputs": list_outputs(paths, rd, info.outputs),
    }


def _steps(paths: ProjectPaths, scene: str) -> list[dict[str, Any]]:
    records = list_runs(paths, scene)
    out: list[dict[str, Any]] = []
    for info in STEPS:
        runs = [r for r in records if r.step == info.name]
        if not runs:
            continue
        out.append({"step": info.name, "title": info.title, "dir": info.dir_name, "experimental": info.experimental,
                    "latest": read_latest(paths.runs_dir / info.dir_name / scene),
                    "runs": [_run_entry(paths, info, r) for r in runs]})
    return out


def _web_model(paths: ProjectPaths, scene: str, web_dir: str) -> dict[str, Any] | None:
    assets = paths.in_root(web_dir) / "assets"
    splat = assets / f"{scene}.splat"
    if not splat.is_file():
        return None
    cfg_path = assets / f"{scene}.json"
    web_cfg = _read_dict(cfg_path)
    return {"splat": paths.rel(splat), "splat_bytes": splat.stat().st_size,
            "config": paths.rel(cfg_path) if cfg_path.is_file() else None,
            "export_run": web_cfg.get("export_run"), "created": web_cfg.get("created")}


def _pipelines(paths: ProjectPaths, scene: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in list_pipelines(paths, scene):
        try:
            d = read_pipeline(p)
        except (OSError, ValueError, Gs3dError) as e:     # 損壞的紀錄只列出錯誤
            out.append({"run": p.name, "path": paths.ws_rel(p), "state": "unknown", "error": str(e)})
            continue
        out.append({"run": p.name, "path": paths.ws_rel(p), "state": d.get("state"), "exit_code": d.get("exit_code"),
                    "stopped_at": d.get("stopped_at"), "steps": d.get("steps"), "created": d.get("created"),
                    "finished": d.get("finished")})
    return out


def scene_entry(paths: ProjectPaths, scene: str) -> dict[str, Any]:
    has_config = (paths.config_dir / "scenes" / f"{scene}.yaml").is_file()
    entry: dict[str, Any] = {"name": scene, "has_config": has_config, "config_error": None, "type": None,
                             "description": None, "measured": None, "viewer": None}
    web_dir = DEFAULT_WEB_DIR
    if has_config:
        try:
            cfg = load_config(paths, scene)
            sc = cfg.data.get("scene") or {}
            web_dir = str(get_path(cfg.data, "params.export.web_dir") or DEFAULT_WEB_DIR)
        except ConfigError as e:
            entry["config_error"] = str(e)
            raw = load_yaml(paths.config_dir / "scenes" / f"{scene}.yaml")
            sc = raw if isinstance(raw, dict) else {}
        entry.update(type=sc.get("type"), description=sc.get("description"), measured=sc.get("measured"),
                     viewer=sc.get("viewer"))
    entry["steps"] = _steps(paths, scene)
    entry["web_model"] = _web_model(paths, scene, web_dir)
    entry["pipelines"] = _pipelines(paths, scene)
    return entry


def build_catalog(paths: ProjectPaths, scene: str | None = None) -> dict[str, Any]:
    names = [scene] if scene else scene_names(paths)
    # 設定值經 pydantic 驗證後有 tuple：統一轉成 JSON 型別，讓記憶體中的結果與 --json 輸出一致
    return to_builtin({
        "schema_version": SCHEMA_VERSION,
        "generated": datetime.now().isoformat(timespec="seconds"),
        "root": paths.root.as_posix(), "workspace": paths.workspace.as_posix(),
        "scenes": [scene_entry(paths, s) for s in names],
    })


# ---------------------------------------------------------------- 給人看的格式
def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.4g}"
    if isinstance(v, (list, tuple)):
        return "/".join(_fmt(x) for x in v)
    return str(v)


def catalog_lines(cat: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for sc in cat.get("scenes", []):
        head = f"場景 {sc['name']}"
        if sc.get("type"):
            head += f"（{sc['type']}）"
        if sc.get("description"):
            head += f"：{sc['description']}"
        if not sc.get("has_config"):
            head += "（沒有設定檔）"
        out.append(head)
        if sc.get("config_error"):
            out.append(f"  設定錯誤：{sc['config_error']}")
        for st in sc.get("steps", []):
            latest = st.get("latest")
            lr = next((r for r in st["runs"] if r["run"] == latest), None)
            tags = []
            if lr is not None:
                tags.append(lr["status"])
                if lr.get("imported"):
                    tags.append("匯入")
                if lr.get("adopted"):
                    tags.append("採用")
            metrics = " ".join(f"{k}={_fmt(v)}" for k, v in (lr or {}).get("metrics", {}).items())
            out.append(f"  {st['step']:<11} latest {latest or '—':<24} {','.join(tags):<14} "
                       f"共 {len(st['runs'])} 個 run  {metrics}".rstrip())
        wm = sc.get("web_model")
        if wm:
            out.append(f"  網頁模型：{wm['splat']}（{wm['splat_bytes'] / 1e6:.1f} MB，export {wm.get('export_run')}）")
        else:
            out.append("  網頁模型：沒有")
        pls = sc.get("pipelines", [])
        if pls:
            last = pls[-1]
            out.append(f"  流程：共 {len(pls)} 個，最新 {last['run']} {last.get('state')}"
                       + (f"（停在 {last['stopped_at']}）" if last.get("stopped_at") else ""))
        out.append("")
    return out
