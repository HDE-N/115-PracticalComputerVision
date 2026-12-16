"""資料集（M8c，PLAN.md 第 5.16 節）：伺服器上的 session（workspace/incoming/）、已匯入的 ingest run、Pi 上的 session。

`gs3d pi list` 與網頁的資料頁共用；格式見 docs/data_contracts.md 第 18 節。只讀取，不寫任何檔案。
- 伺服器上：`incoming/<場景>/<session>/` 中有 session.json 的資料夾；`.` 開頭的（`.partial_` 下載中）不列。
- 已匯入：ingest run 的 stats.json 記有 `scene`、`session`（steps/ingest.py）。
- Pi 上：adapters/pi.py 讀 Pi 網頁的 `/api/files`；讀不到時 `pi.ok` 為 false、`pi.error` 說明，不丟出錯誤。

程式來源：
  ① Python 標準函式庫 pathlib
  ② 本專題既有模組：adapters/pi（Pi 清單、名稱規則、路徑）、runtime/run（list_runs）、config/loader（list_scenes）；
     Pi 端 pi_rig/files.py 的 session 欄位（片段 seg_*、組 group_*、session_summary.json）
  ③ 自行撰寫（M8c，2026-12-16）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters import pi as PI
from gs3d_pipeline.config.loader import list_scenes
from gs3d_pipeline.config.schema import PiLinkConfig
from gs3d_pipeline.runtime.io import read_json_or
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import list_runs

SUMMARY_NAME = "session_summary.json"


def ingested_sessions(paths: ProjectPaths, scene: str | None = None) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """(場景, session) → 匯入它的 ingest run（舊的在前）。"""
    out: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in list_runs(paths, scene, step="ingest"):
        stats = read_json_or(Path(r.path) / "stats.json", None)
        if not isinstance(stats, dict) or not stats.get("session"):
            continue
        key = (str(stats.get("scene") or r.scene), str(stats["session"]))
        out.setdefault(key, []).append({"run": r.run, "status": r.status, "is_latest": r.is_latest})
    return out


def _count(d: Path, prefix: str) -> int:
    return sum(1 for p in d.iterdir() if p.is_dir() and p.name.startswith(prefix))


def local_sessions(paths: ProjectPaths) -> list[dict[str, Any]]:
    """伺服器上的 session（新的在前）。"""
    base = paths.workspace / "incoming"
    if not base.is_dir():
        return []
    scenes = set(list_scenes(paths))
    ingested = ingested_sessions(paths)
    out: list[dict[str, Any]] = []
    for sd in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")):
        for d in sorted(p for p in sd.iterdir() if p.is_dir() and not p.name.startswith(".")):
            sj = read_json_or(d / "session.json", None)
            if not isinstance(sj, dict):
                continue                                     # 不是 session（例：incoming/pi_config/）
            summary = read_json_or(d / SUMMARY_NAME, None)
            cams = sj.get("cameras")
            out.append({
                "scene": sd.name, "session": d.name, "mode": sj.get("mode"), "scene_in_json": sj.get("scene"),
                "profile": sj.get("profile"), "created": sj.get("created"),
                "cameras": len(cams) if isinstance(cams, list) else None,
                "duration_s": summary.get("duration_s") if isinstance(summary, dict) else None,
                "segments": _count(d, "seg_"), "groups": _count(d, "group_"), "bytes": PI.dir_size(d),
                "ended": isinstance(summary, dict), "has_scene_config": sd.name in scenes,
                "ingested": ingested.get((sd.name, d.name), [])})
    out.sort(key=lambda s: (s["session"], s["scene"]), reverse=True)
    return out


def remote_sessions(paths: ProjectPaths, sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pi 的 session 加上 downloadable、reason、local（伺服器上已有）、partial（有下載一半的資料夾）。"""
    out = []
    for s in sessions:
        ok, reason = PI.downloadable(s)
        scene, session = str(s.get("scene", "")), str(s.get("session", ""))
        named = bool(PI.SCENE_RE.match(scene) and PI.SESSION_RE.match(session))
        out.append({**s, "downloadable": ok, "reason": reason,
                    "local": named and PI.final_dir(paths, scene, session).is_dir(),
                    "partial": named and PI.partial_dir(paths, scene, session).is_dir()})
    return out


def pi_overview(paths: ProjectPaths, cfg: PiLinkConfig, get: PI.HttpGet = PI.http_get) -> dict[str, Any]:
    """gs3d pi list --json、網頁 /api/pi/sessions。"""
    info: dict[str, Any] = {"host": cfg.host, "data_root": cfg.data_root, "ok": False, "error": None}
    remote: list[dict[str, Any]] = []
    try:
        link = PI.PiLink.from_config(cfg)
        remote = remote_sessions(paths, PI.list_remote(link, get))
        info["ok"] = True
    except PI.PiError as e:
        info["error"] = str(e)
    return {"pi": info, "remote": remote, "local": local_sessions(paths)}
