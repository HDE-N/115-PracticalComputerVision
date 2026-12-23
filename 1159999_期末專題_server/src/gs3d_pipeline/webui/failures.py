"""失敗的說明（M11c，PLAN.md 第 5.31 節 O）：發生什麼事、有沒有可用的模型、接下來怎麼做。

- explain_run()：一個沒有完成的 run。explain_job()：排程裡沒有完成的工作（找到停下來的那一步；還沒開始時看訊息）。
- 只依紀錄判斷：錯誤訊息、log 的最後一段、checks.json。沒有對應的說明時照實寫，並附上原始訊息。
- 建議的設定（changes）只有換訓練設定組一種：room_001 用 room 設定組時模型壞掉，換成 bilagrid_aa 後正常（第 5.30 節）。
- 全部只讀檔案。

程式來源：
  ① Python 標準函式庫 re
     - [引用] 錯誤訊息的文字：PyTorch 的 torch.OutOfMemoryError（「CUDA out of memory」）、
       Linux 的 ENOSPC（「No space left on device」）；結束碼 −9、137 = SIGKILL
  ② 本專題既有模組：adapters/gsplat（RELOCATED_RE、COUNT_RE、NAN_LOSS_RE、DEAD_RATIO）、webui/phrases、
     webui/overview（尾段讀取）、webui/rebuild（PRESET_KEY）
  ③ 自行撰寫（M11c，2026-12-23）
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from gs3d_pipeline.adapters.gsplat import COUNT_RE, DEAD_RATIO, NAN_LOSS_RE, RELOCATED_RE
from gs3d_pipeline.pipeline.catalog import get_path
from gs3d_pipeline.runtime.errors import ExitCode
from gs3d_pipeline.runtime.io import load_yaml
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE, run_status
from gs3d_pipeline.webui.overview import _tail_text, scene_titles
from gs3d_pipeline.webui.phrases import check_text, step_text
from gs3d_pipeline.webui.readers import NotFound, read_json_safe
from gs3d_pipeline.webui.rebuild import PRESET_KEY

TAIL = 256 * 1024
RAW_LINES = 40
SAFE_PRESET = "bilagrid_aa"
KILLED_RE = re.compile(r"結束碼 (?:-9|137)(?!\d)")
DEAD_TEXT = "高斯已經失效"                          # adapters/gsplat 的 TrainHealth 寫的原因
ENDED = ("error", "failed", "interrupted")


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def _log_tail(run_dir: Path) -> str:
    """外部程式的 log（最後修改的那一個）最後一段；沒有時用 run.log。"""
    logs = [p for p in (run_dir / "logs").glob("*.log") if not p.name.startswith("help_")]
    path = max(logs, key=lambda p: p.stat().st_mtime) if logs else run_dir / "run.log"
    return _tail_text(path, TAIL).replace("\r", "\n")


def _dead_ratio(tail: str) -> float | None:
    """最後一次重新配置時，失效的點占全部的比例；沒有紀錄時 None。"""
    moved, counts = RELOCATED_RE.findall(tail), COUNT_RE.findall(tail)
    if not moved or not counts or int(counts[-1]) == 0:
        return None
    return int(moved[-1][1]) / int(counts[-1])


def _preset_of(run_dir: Path) -> str | None:
    try:
        used = load_yaml(run_dir / "config_used.yaml")
    except (OSError, yaml.YAMLError):
        return None
    name = get_path(used, "config.pipeline.trainer.preset")
    return str(name) if name else None


def _diagnose(text: str, tail: str, preset: str | None) -> tuple[str, str, str, dict[str, Any]]:
    """（標題, 說明, 建議, 建議的設定）。模型壞掉時也常把記憶體用完，所以先判斷模型。"""
    both = f"{text}\n{tail}"
    dead = _dead_ratio(tail)
    memory = "CUDA out of memory" in both
    if DEAD_TEXT in text or (dead is not None and dead > DEAD_RATIO):
        ratio = f"（最後一次檢查時有 {dead:.0%}）" if dead is not None else ""
        why = f"模型的點幾乎全部變成透明{ratio}，已經失去作用。"
        why += "這種情況也會把顯示卡的記憶體用完，所以訓練中斷。" if memory else "繼續訓練也不會恢復，所以停止。"
        if preset == SAFE_PRESET:
            return "模型壞掉了", why, "已經是建議的訓練方法，請把下面的原始訊息交給管理者。", {}
        return ("模型壞掉了", why,
                f"換成「{SAFE_PRESET}」訓練方法再試一次。直接用原本的設定重跑，很可能得到相同的結果。",
                {PRESET_KEY: SAFE_PRESET})
    if NAN_LOSS_RE.search(both) or "無效數值（nan）" in text:
        return ("訓練發散了", "訓練誤差變成無效的數值，之後的結果都不能用。",
                "換一種訓練方法再試一次。" if preset != SAFE_PRESET else "請把下面的原始訊息交給管理者。",
                {} if preset == SAFE_PRESET else {PRESET_KEY: SAFE_PRESET})
    if memory:
        return ("顯示卡的記憶體不夠", "計算途中，顯示卡的記憶體用完了。這裡的記憶體是所有使用者共用的。",
                "先到「工作」的「伺服器」確認沒有別人在用，再重新排入。還是不夠時，減少每顆相機的張數。", {})
    if "No space left on device" in both:
        return "硬碟滿了", "寫入檔案時，硬碟沒有空間了。", "請先清出空間，再重新排入。", {}
    if KILLED_RE.search(both):
        return ("程式被系統強制結束", "通常是電腦的主記憶體不夠。",
                "請等其他大型的工作結束，再重新排入。", {})
    return ("執行時發生錯誤", "這個錯誤沒有對應的說明，請看下面的原始訊息。",
            "可以先重新排入一次；同樣的錯誤再出現時，請交給管理者。", {})


def _failed_checks(run_dir: Path) -> list[dict[str, str]]:
    """未過的檢查；有必要條件未過時只列必要條件（流程因為它而停止）。"""
    checks = [c for c in _dict(read_json_safe(run_dir / "checks.json")).get("checks") or []
              if isinstance(c, dict) and not c.get("ok") and not c.get("warn_only")]
    checks = [c for c in checks if c.get("required")] or checks
    out = []
    for c in checks:
        t = check_text(str(c.get("name") or ""))
        out.append({"title": t.title, "meaning": t.meaning, "detail": str(c.get("detail") or "")})
    return out


def _model_text(step: str, run_dir: Path) -> str:
    if step == "train":
        if (run_dir / "point_cloud.ply").is_file() or any((run_dir / "gsplat" / "ply").glob("*.ply")):
            return "這次訓練有留下模型，但沒有接著做後面的步驟。"
        return "這次訓練沒有留下可以用的模型。目前使用的版本不受影響。"
    if step in PIPELINE_ORDER and PIPELINE_ORDER.index(step) > PIPELINE_ORDER.index("train"):
        return "訓練好的模型還在，重新排入時不用再訓練。"
    return "還沒有開始訓練，所以沒有模型。目前使用的版本不受影響。"


def explain_run(paths: ProjectPaths, scene: str, step: str, run: str) -> dict[str, Any]:
    """GET /api/next/failure/<場景>/<步驟>/<run>；scene 由呼叫端檢查過。"""
    if step not in PIPELINE_ORDER or not RUN_NAME_RE.match(run):
        raise NotFound(f"沒有這個紀錄：{step}/{run}")
    rd = step_dir(paths.runs_dir, step, scene) / run
    if not rd.is_dir():
        raise NotFound(f"場景 {scene} 沒有這個紀錄：{step}/{run}")
    status, code, _ = run_status(rd)
    if status not in ENDED:
        raise NotFound("這一步沒有失敗的紀錄")
    if code == ExitCode.INTERRUPTED:                   # Ctrl+C、按停止：manifest 記的是 error、結束碼 130
        status = "interrupted"
    man = _dict(read_json_safe(rd / "manifest.json"))
    error, tail = str(man.get("error") or ""), _log_tail(rd)
    checks: list[dict[str, str]] = []
    changes: dict[str, Any] = {}
    if status == "interrupted":
        what, why, advice = "中途停止了", "有人按了停止，或伺服器重新開機、程式被關閉。", "要繼續時，重新排入就可以。"
    elif status == "failed":
        checks = _failed_checks(rd)
        what, why = "有項目未達標", "計算有完成，但結果沒有達到下面的標準。"
        advice = "依下面每一項的說明處理。只是低於品質標準時，模型通常仍然可以觀看。"
    else:
        what, why, advice, changes = _diagnose(error, tail, _preset_of(rd) if step == "train" else None)
    raw = "\n".join([error, *[x for x in tail.splitlines() if x.strip()][-RAW_LINES:]]).strip()
    return {"scene": scene, "title": scene_titles(paths).get(scene, scene), "step": step, "run": run,
            "step_title": step_text(step).title, "created": man.get("created"), "what": what, "why": why,
            "advice": advice, "model": _model_text(step, rd), "checks": checks, "changes": changes, "raw": raw,
            "job": None}


def explain_job(paths: ProjectPaths, job: Mapping[str, Any]) -> dict[str, Any]:
    """排程的工作（Scheduler.read 的結果）：說明停下來的那一步。"""
    version = _dict(job.get("version"))
    scene, message = str(job["scene"]), str(version.get("message") or "")
    out: dict[str, Any] | None = None
    for step, r in reversed(list(_dict(version.get("results")).items())):
        runs = _dict(r).get("runs") or []
        if _dict(r).get("status") not in ("passed", "warned") and runs:
            try:
                out = explain_run(paths, scene, step, str(runs[-1]))
            except NotFound:                           # run 沒有結束的紀錄，或已經移走
                out = None
            break
    if out is None:
        what, why, advice, _ = _diagnose(message, "", None)
        if job.get("state") in ("interrupted", "lost", "cancelled"):
            what, why = "中途停止了", "工作在完成之前就結束了，例如按了停止，或伺服器重新開機。"
            advice = "要繼續時，重新排入就可以。"
        out = {"scene": scene, "title": scene_titles(paths).get(scene, scene), "step": None, "run": None,
               "step_title": "開始之前", "created": job.get("created"), "what": what, "why": why, "advice": advice,
               "model": "目前使用的版本不受影響。", "checks": [], "changes": {}, "raw": message}
    return {**out, "job": job["job"]}
