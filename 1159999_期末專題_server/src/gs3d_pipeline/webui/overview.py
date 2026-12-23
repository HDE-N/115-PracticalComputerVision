"""新網站的排程、結果、資料三頁的內容（M10b，PLAN.md 第 5.27 節 H）。

- queue_view()：正在執行的步驟（含終端機啟動的）、終端機腳本、排隊中的工作、最近完成的步驟、GPU 與硬碟。
- results_view()：一個場景目前採用的結果：重點、每一步的檢查與圖、每次訓練的比較。
- data_view()：伺服器上的錄影與照片，以場景分組。
- 全部只讀檔案；唯一的子程序是 readers.system_info 的 nvidia-smi 查詢（不佔用 GPU 運算）。

程式來源：
  ① Python 標準函式庫 datetime、os、re、time；PyYAML（YAMLError）；
     Linux 的 /proc/<pid>/cmdline、cwd（找出正在執行的腳本）
  ② 本專題既有模組：runtime/run（list_runs）、pipeline/catalog（get_path）、pipeline/datasets（local_sessions）、
     webui/jobs（list_jobs）、webui/readers（read_json_safe、tail_lines、system_info）、webui/phrases、config/loader
  ③ 自行撰寫（M10b，2026-12-20）
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from gs3d_pipeline.config.loader import list_scenes
from gs3d_pipeline.pipeline.catalog import get_path
from gs3d_pipeline.pipeline.datasets import local_sessions
from gs3d_pipeline.runtime.io import load_yaml
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, STEPS_BY_NAME, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE, RunRecord, list_runs, read_latest
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import readers as RD
from gs3d_pipeline.webui.phrases import check_text, image_text, status_text, step_text

RECENT_MAX = 8
TAIL_BYTES = 65536                          # mapper.log 只讀最後一段（檔案可達數十 MB）
MAPPER_STAGE = "重建（mapper）"              # steps/sfm.py 的階段名稱
MAPPER_IDLE_S = 180.0                       # log 這麼久沒有新內容時，說明可能正在整體校正
MAPPER_LINE_RE =re.compile(r"num_reg_frames=(\d+)")      # [引用] COLMAP incremental_pipeline.cc 的 log
LOG_LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s*(.*)$")
SCRIPT_LOG_RE = re.compile(r"workspace/([\w-]+_logs)\b")  # 腳本寫 summary.txt 的資料夾
JOB_KIND_TEXT = {"pipeline": "重建", "resume": "接續重建", "step": "單一步驟", "fetch": "從樹莓派下載",
                 "deploy": "部署到網路", "adopt": "採用結果"}


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _tail_text(path: Path, size: int = TAIL_BYTES) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(f.tell() - size, 0))
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _seconds_since(iso: Any, now: datetime) -> float | None:
    try:
        return max((now - datetime.fromisoformat(str(iso))).total_seconds(), 0.0)
    except (TypeError, ValueError):              # TypeError：有時區的時間不能和本機時間相減
        return None


def scene_titles(paths: ProjectPaths) -> dict[str, str]:
    """場景 → 說明（場景檔的 description；讀不到時不列）。"""
    out: dict[str, str] = {}
    for name in list_scenes(paths):
        try:
            text = _dict(load_yaml(paths.config_dir / "scenes" / f"{name}.yaml")).get("description")
        except (OSError, ValueError, yaml.YAMLError):        # 例：使用者正在編輯、格式不完整；只影響標題
            continue
        if text:
            out[name] = str(text)
    return out


# ================================================================ 排程
def mapper_progress(run_dir: Path) -> dict[str, Any] | None:
    """計算相機位置時已加入的張數；還沒開始加入時 None。

    使用 rig 時 COLMAP 的 frame 是一組影像，不是一張，所以不給總數。
    """
    log = run_dir / "logs" / "mapper.log"
    found = MAPPER_LINE_RE.findall(_tail_text(log))
    if not found:
        return None
    idle_s = time.time() - log.stat().st_mtime
    total: int | None = None
    try:
        cfg = load_yaml(run_dir / "config_used.yaml")
        if get_path(cfg, "config.params.sfm.use_rig") is False:
            with open(run_dir / "input_images.csv", encoding="utf-8") as f:
                total = sum(1 for line in f if line.strip()) - 1          # 扣掉標題列
    except (OSError, ValueError, yaml.YAMLError):
        total = None
    done = int(found[-1])
    return {"done": done, "total": total if total and total >= done else None, "idle_s": idle_s}


def running_entry(paths: ProjectPaths, r: RunRecord, now: datetime) -> dict[str, Any]:
    rd = Path(r.path)
    st = _dict(RD.read_json_safe(rd / "status.json"))
    text = step_text(r.step)
    frac = st.get("progress")
    out: dict[str, Any] = {
        "scene": r.scene, "step": r.step, "title": text.title, "doing": text.doing, "run": r.run,
        "index": PIPELINE_ORDER.index(r.step) + 1 if r.step in PIPELINE_ORDER else None,
        "n_steps": len(PIPELINE_ORDER), "started": r.created, "elapsed_s": _seconds_since(r.created, now),
        "stage": st.get("stage"), "message": st.get("message") or "", "note": "",
        "progress": float(frac) if isinstance(frac, (int, float)) else None,
    }
    if r.step == "sfm" and st.get("stage") == MAPPER_STAGE:
        p = mapper_progress(rd)
        if p is None:
            out["message"] = "正在找第一組影像"
        elif p["total"]:
            out["progress"] = p["done"] / p["total"]
            out["message"] = f"已完成 {p['done']} / {p['total']} 張"
        else:
            out["message"] = f"已完成 {p['done']} 組"
        out["note"] = "影像越多，後面越慢，所以沒有預估剩餘時間。"
        if p is not None and p["idle_s"] > MAPPER_IDLE_S:      # 整體校正時 log 沒有新內容（實測一次可到 2 小時）
            out["note"] = (f"張數已經 {p['idle_s'] / 60:.0f} 分鐘沒有增加，通常是正在做整體校正；"
                           "影像很多時，一次可能要一兩個小時。")
    return out


def _script_of(proc: Path, workspace: Path) -> tuple[Path, str] | None:
    """/proc/<pid> 是「bash workspace/….sh」時回傳（腳本, 參數）；不是或讀不到時 None。"""
    try:
        argv = (proc / "cmdline").read_bytes().decode("utf-8", errors="replace").rstrip("\0").split("\0")
        if len(argv) < 2 or Path(argv[0]).name not in ("bash", "sh") or not argv[1].endswith(".sh"):
            return None
        script = Path(argv[1])
        if not script.is_absolute():
            script = (proc / "cwd").readlink() / script
    except OSError:                              # 程序剛結束，或不是自己的程序
        return None
    script = Path(os.path.normpath(script))
    return (script, " ".join(argv[2:])) if script.parent == workspace and script.is_file() else None


def running_scripts(paths: ProjectPaths, proc_root: Path = Path("/proc")) -> list[dict[str, Any]]:
    """工作區裡正在執行的終端機腳本（workspace/*.sh）：說明與 summary.txt 的最後一行。"""
    try:
        procs = sorted((p for p in proc_root.iterdir() if p.name.isdigit()), key=lambda p: int(p.name))
    except OSError:
        return []
    seen: dict[tuple[Path, str], dict[str, Any]] = {}
    for p in procs:
        hit = _script_of(p, paths.workspace)
        if hit is None or hit in seen:           # 管線（| tee）的子程序有相同的指令列
            continue
        script = hit[0]
        text = script.read_text(encoding="utf-8", errors="replace")
        comments = [ln.lstrip("# ").strip() for ln in text.splitlines()[:5] if ln.startswith("#")][1:]
        last, when = "", None
        m = SCRIPT_LOG_RE.search(text)
        if m:
            lines, _ = RD.tail_lines(paths.workspace / m.group(1) / "summary.txt", 1)
            hit_line = LOG_LINE_RE.match(lines[0]) if lines else None
            if hit_line:
                when, last = hit_line.group(1), hit_line.group(2)
        seen[hit] = {"name": script.name, "title": (comments[0] if comments else "").split("（PLAN")[0] or script.name,
                     "last": last, "when": when, "waiting": last.startswith("等待")}
    return list(seen.values())


def _queued_job(j: Mapping[str, Any]) -> dict[str, Any]:
    kind = str(j.get("kind") or "")
    step = str(j.get("step") or "")
    title = step_text(step).title if kind == "step" and step else JOB_KIND_TEXT.get(kind, kind)
    return {"job": j.get("job"), "scene": j.get("scene"), "title": title, "state": j.get("state"),
            "created": j.get("created")}


def _recent_entry(r: RunRecord) -> dict[str, Any]:
    timing = _dict(RD.read_json_safe(Path(r.path) / "timing.json"))
    return {"scene": r.scene, "step": r.step, "title": step_text(r.step).title, "run": r.run, "created": r.created,
            "status": r.status, "status_text": status_text(r.status), "seconds": timing.get("total_s")}


def queue_view(paths: ProjectPaths, now: datetime | None = None, proc_root: Path = Path("/proc")) -> dict[str, Any]:
    now = now or datetime.now()
    runs = list_runs(paths)
    done = sorted((r for r in runs if r.status in ("passed", "failed", "error", "interrupted") and not r.imported),
                  key=lambda r: str(r.created or ""), reverse=True)
    waiting = [j for j in JB.list_jobs(paths)
               if j["state"] == "queued" or (j["state"] == "running" and j.get("kind") == JB.FETCH)]
    return {
        "time": now.isoformat(timespec="seconds"), "titles": scene_titles(paths),
        "running": [running_entry(paths, r, now) for r in runs if r.status == "running"],
        "scripts": running_scripts(paths, proc_root), "queued": [_queued_job(j) for j in waiting],
        "recent": [_recent_entry(r) for r in done[:RECENT_MAX]],
        "system": RD.system_info(paths),
    }


# ================================================================ 結果
def _split_runs(ref: Any) -> list[str]:
    """「run_a,run_b」→ 合格的 run 名稱（多段錄影的 preprocess 有多個 ingest）。"""
    return [x for x in str(ref or "").split(",") if RUN_NAME_RE.match(x)]


def result_chain(paths: ProjectPaths, scene: str) -> dict[str, list[str]]:
    """目前網頁模型的來源：從最後一步往前，跟著每個 run 記錄的上游；沒有紀錄時用該步驟的 latest。"""
    chain: dict[str, list[str]] = {}
    upstream: dict[str, list[str]] = {}
    for step in reversed(PIPELINE_ORDER):
        sdir = step_dir(paths.runs_dir, step, scene)
        names = [n for n in upstream.get(step, []) if (sdir / n).is_dir()]
        if not names and sdir.is_dir():
            latest = read_latest(sdir)
            names = [latest] if latest and (sdir / latest).is_dir() else []
        if not names:
            continue
        chain[step] = names
        rd = sdir / names[0]
        for k, v in _dict(_dict(RD.read_json_safe(rd / "manifest.json")).get("upstream")).items():
            upstream.setdefault(k, _split_runs(_dict(v).get("run")))
        parent = STEPS_BY_NAME[step].upstream
        if parent:                               # 匯入的原版 run 沒有 manifest.json，只有 stats 的 input_run
            ref = _split_runs(_dict(RD.read_json_safe(rd / "stats.json")).get("input_run"))
            if ref and not upstream.get(parent):
                upstream[parent] = ref
    return chain


def _checks(run_dirs: Iterable[Path]) -> list[dict[str, Any]]:
    """檢查結果；同一步有多個 run（多段錄影）時合併同名的檢查，留下最差的。"""
    rank = {"ok": 0, "warn": 1, "fail": 2}
    out: dict[str, dict[str, Any]] = {}
    for rd in run_dirs:
        for c in _dict(RD.read_json_safe(rd / "checks.json")).get("checks") or []:
            if not isinstance(c, dict):
                continue
            name = str(c.get("name"))
            state = "ok" if c.get("ok") else "warn" if c.get("warn_only") else "fail"
            text = check_text(name)
            if name not in out or rank[state] > rank[out[name]["state"]]:
                out[name] = {"name": name, "title": text.title, "meaning": text.meaning, "state": state,
                             "detail": str(c.get("detail") or "")}
    return list(out.values())


def _step_entry(paths: ProjectPaths, scene: str, step: str, names: list[str]) -> dict[str, Any]:
    text, dirs = step_text(step), [step_dir(paths.runs_dir, step, scene) / n for n in names]
    seconds = [s for s in (_dict(RD.read_json_safe(d / "timing.json")).get("total_s") for d in dirs)
               if isinstance(s, (int, float))]
    images = [p for d in dirs for p in sorted(d.iterdir()) if p.suffix.lower() in RD.IMAGE_SUFFIXES]
    return {"step": step, "title": text.title, "what": text.what, "runs": names,
            "seconds": sum(seconds) if seconds else None, "checks": _checks(dirs),
            "images": [{"path": paths.ws_rel(p), "title": image_text(p.name)} for p in images]}


def _state_of(steps: Mapping[str, Mapping[str, Any]], step: str, name: str) -> dict[str, str]:
    for c in steps.get(step, {}).get("checks", []):
        if c["name"].startswith(name):
            return {"state": c["state"], "detail": c["detail"]}
    return {"state": "none", "detail": ""}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def highlights(stats: Mapping[str, Mapping[str, Any]], steps: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    """結果頁最上面的重點；沒有數值的不列。state 來自各步驟的檢查（門檻不在這裡決定）。"""
    out: list[dict[str, Any]] = []

    def add(title: str, value: str, meaning: str, step: str, check: str) -> None:
        out.append({"title": title, "value": value, "meaning": meaning, **_state_of(steps, step, check)})

    psnr = _num(stats.get("train", {}).get("psnr"))
    if psnr is not None:
        add("畫面還原度", f"{psnr:.1f} dB", "模型畫面和實拍有多接近，越高越好。", "train", "測試視角 PSNR")
    n, total = _num(stats.get("sfm", {}).get("n_registered")), _num(stats.get("sfm", {}).get("n_input_images"))
    if n is not None and total:
        add("找到位置的影像", f"{n / total:.0%}", f"{total:.0f} 張影像中有 {n:.0f} 張算出拍攝位置。", "sfm", "註冊比例")
    px = _num(stats.get("sfm", {}).get("mean_reproj_px"))
    if px is not None:
        add("相機位置誤差", f"{px:.2f} 像素", "相機位置算得多準，越小越好。", "sfm", "平均重投影誤差")
    sq = _num(stats.get("align", {}).get("square_err_pct"))
    if sq is not None:
        add("尺寸誤差", f"{sq:.2f}%", "模型裡的棋盤格和實際大小的差距。", "align", "方格邊長")
    room, obj = get_path(stats, "evaluate.room"), get_path(stats, "evaluate.object")
    dims = [_num(get_path(room, k)) for k in ("length_m", "width_m", "height_m")]
    if all(d is not None for d in dims):
        add("房間大小", " × ".join(f"{d:.2f}" for d in dims if d is not None) + " 公尺",
            "長 × 寬 × 高。", "evaluate", "房間尺寸")
    else:
        dims = [_num(get_path(obj, k)) for k in ("length_mm", "width_mm", "height_mm")]
        if all(d is not None for d in dims):
            add("最大物品的大小", " × ".join(f"{d / 10:.1f}" for d in dims if d is not None) + " 公分",
                "長 × 寬 × 高。", "evaluate", "物體尺寸")
    return out


def training_runs(paths: ProjectPaths, scene: str, current: list[str]) -> list[dict[str, Any]]:
    """同一場景每一次訓練的比較（新的在前）；沒有畫質數字的（試跑、失敗）不列。"""
    out: list[dict[str, Any]] = []
    for r in list_runs(paths, scene, "train"):
        st = _dict(RD.read_json_safe(Path(r.path) / "stats.json"))
        if _num(st.get("psnr")) is None:
            continue
        keys = ("n_images", "preset", "psnr", "ssim", "lpips", "num_gaussians", "train_minutes", "n_val")
        out.append({**{k: st.get(k) for k in keys}, "run": r.run, "created": r.created, "status": r.status,
                    "current": r.run in current})
    return sorted(out, key=lambda x: str(x["created"] or ""), reverse=True)


def result_scenes(paths: ProjectPaths) -> list[str]:
    """有任何一步結果的場景。"""
    return sorted({r.scene for r in list_runs(paths)})


def results_view(paths: ProjectPaths, scene: str) -> dict[str, Any]:
    if scene not in result_scenes(paths):
        raise RD.NotFound(f"沒有這個場景的結果：{scene}")
    chain = result_chain(paths, scene)
    entries = {s: _step_entry(paths, scene, s, chain[s]) for s in PIPELINE_ORDER if s in chain}
    stats = {s: _dict(RD.read_json_safe(step_dir(paths.runs_dir, s, scene) / names[0] / "stats.json"))
             for s, names in chain.items()}
    seconds = [e["seconds"] for e in entries.values() if e["seconds"] is not None]
    return {"scene": scene, "title": scene_titles(paths).get(scene, scene), "steps": list(entries.values()),
            "highlights": highlights(stats, entries), "total_s": sum(seconds) if seconds else None,
            "missing": [step_text(s).title for s in PIPELINE_ORDER if s not in chain],
            "trainings": training_runs(paths, scene, chain.get("train", []))}


# ================================================================ 資料
def _contact_sheet(paths: ProjectPaths, scene: str, ingested: list[dict[str, Any]]) -> str | None:
    """最近一次匯入的縮圖總覽（第一頁）。"""
    for e in reversed(ingested):
        p = step_dir(paths.runs_dir, "ingest", scene) / str(e["run"]) / "contact_sheet_p01.jpg"
        if p.is_file():
            return paths.ws_rel(p)
    return None


def data_view(paths: ProjectPaths) -> dict[str, Any]:
    titles = scene_titles(paths)
    groups: dict[str, dict[str, Any]] = {}
    for s in local_sessions(paths):              # 新的在前
        g = groups.setdefault(s["scene"], {"scene": s["scene"], "title": titles.get(s["scene"], s["scene"]),
                                           "has_config": s["has_scene_config"], "bytes": 0, "sessions": []})
        g["bytes"] += s["bytes"] or 0
        g["sessions"].append({
            **{k: s[k] for k in ("session", "mode", "created", "cameras", "duration_s", "segments", "groups", "bytes",
                                 "ended")},
            "ingested": bool(s["ingested"]), "contact_sheet": _contact_sheet(paths, s["scene"], s["ingested"])})
    return {"scenes": list(groups.values())}
