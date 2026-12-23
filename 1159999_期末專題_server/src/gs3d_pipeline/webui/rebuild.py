"""新網站「建立」頁的後端（M10c-1，PLAN.md 第 5.27 節 I）：由使用者的選擇組出一次重建的計劃。

- form_view()：一個場景可以選的錄影、可以調整的參數與**目前的值**（場景檔的覆寫已套用）。
- make_plan()：檢查送出的內容，找出從哪一步開始、沿用哪些 run；不建立任何檔案。
- estimate()：依同一場景過去的耗時推估；訓練依步數換算。資料不足時寫明，不猜。
- 每個資料集用自己的標定（內外參）：錄影拍攝時的標定要和場景檔 rig_file 指到的相同；
  現有結果是用另一份標定算的時候，從那一步重跑，不混用。
- 可以調整的參數由 editable_params() 決定（白名單）：品質標準、實驗工具、路徑與執行檔、結構都不能從網頁改。

程式來源：
  ① Python 標準函式庫 math；PyYAML（safe_dump：--set 的值）
  ② 本專題既有模組：webui/param_help（說明與型別）、webui/jobs（場景、--set、incoming 的檢查）、
     webui/overview（result_chain）、config/loader（load_config）、pipeline/datasets（ingested_sessions）、
     adapters/gsplat（auto_steps_scaler、preset_scaler）
  ③ 自行撰寫（M10c-1，2026-12-22）；M11b（2026-12-23）：reference_time（第一次重建的參考時間）；
     M11c（同日）：change_plan（重新排入時調整設定）、step_seconds
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from gs3d_pipeline.adapters.gsplat import auto_steps_scaler, preset_scaler
from gs3d_pipeline.adapters.pi import incoming_dir
from gs3d_pipeline.config.loader import LoadedConfig, list_scenes, load_config
from gs3d_pipeline.core.rig import profile_calibration, session_calibration
from gs3d_pipeline.pipeline.catalog import get_path
from gs3d_pipeline.pipeline.datasets import SUMMARY_NAME, ingested_sessions
from gs3d_pipeline.runtime.errors import ConfigError
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, STEPS_BY_NAME, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import list_runs
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import overview as OV
from gs3d_pipeline.webui import param_help as PH
from gs3d_pipeline.webui.phrases import step_text
from gs3d_pipeline.webui.readers import read_json_safe

PRESET_KEY = "pipeline.trainer.preset"
EDITABLE_LEVELS = frozenset({"common", "advanced"})
EDITABLE_KINDS = frozenset({"bool", "int", "float", "choice"})
DENIED = frozenset({
    "scene.type",                           # 換類型等於另一個場景，要改場景檔
    "params.export.site",                   # 關閉後沒有 site/，版本就不能看也不能採用
})
QUALITY: dict[str, dict[str, Any]] = {"standard": {}, "quick": {"params.train.max_steps_scaler": 1}}
# 訓練方法的白話說明；沒有寫到的顯示設定組名稱（pipeline.yaml 的 trainer.presets）
PRESET_TEXT = {
    "bilagrid_aa": "校正每張影像的亮度與顏色差異，並減少鋸齒。桌面與大量影像的場景使用過，穩定。",
    "room": "固定模型點數上限（300 萬）。2026-12-22 用在教室時點數全部失效、記憶體不足，建議先不要用。",
    "baseline": "最基本的訓練方法，用來對照。",
    "bilagrid": "校正每張影像的亮度與顏色差異。",
    "mcmc": "固定模型點數上限（300 萬），不校正顏色。",
}
NAME_MAX = 60


class RebuildError(JB.JobError):
    """送出的內容不能用：網頁回 400，訊息直接給使用者看。"""


def _index(step: str) -> int:
    return PIPELINE_ORDER.index(step)


def _dict(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


# ================================================================ 參數
def editable_params(paths: ProjectPaths, cfg: LoadedConfig) -> list[dict[str, Any]]:
    """可以從網頁調整的參數（說明 + 這個場景目前的值）；常用的在前，其餘依說明檔的順序。"""
    out: list[dict[str, Any]] = []
    for sec in PH.help_payload(paths)["sections"]:
        for p in sec["params"]:
            key = p["key"]
            if key in DENIED or p["rerun"] not in PIPELINE_ORDER or p["level"] not in EDITABLE_LEVELS:
                continue
            item = {k: p[k] for k in ("key", "name", "what", "up", "down", "enabled", "disabled", "range", "options",
                                      "affects", "level", "kind", "min", "max", "optional", "rerun", "rerun_title")}
            if key == PRESET_KEY:
                names = list(cfg.model.pipeline.trainer.presets)
                item |= {"kind": "choice", "level": "common", "options": {n: PRESET_TEXT.get(n, n) for n in names}}
            elif p["kind"] not in EDITABLE_KINDS:
                continue
            out.append({**item, "section": sec["title"], "value": get_path(cfg.data, key)})
    return sorted(out, key=lambda x: x["level"] != "common")       # sorted 是穩定排序：同一類維持原本的順序


def _clean_value(p: Mapping[str, Any], v: Any) -> Any:
    """網頁送來的值 → 該參數的型別；範圍由 load_config 檢查。"""
    name, kind = p["name"], p["kind"]
    if v is None or v == "":
        if p["optional"]:
            return None
        raise RebuildError(f"「{name}」不能空白")
    if kind == "bool":
        if not isinstance(v, bool):
            raise RebuildError(f"「{name}」要是開或關")
        return v
    if kind == "choice":
        if str(v) not in (p["options"] or {}):
            raise RebuildError(f"「{name}」沒有這個選項：{v}")
        return {"true": True, "false": False}.get(str(v), str(v))
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise RebuildError(f"「{name}」要是數字")
    if kind == "int":
        if float(v) != int(v):
            raise RebuildError(f"「{name}」要是整數")
        return int(v)
    return float(v)


def _yaml_value(v: Any) -> str:
    """--set 的值。用 PyYAML 寫出：1e-05 會寫成 1.0e-05，讀回才是數字。"""
    return "null" if v is None else str(yaml.safe_dump(v)).splitlines()[0]


def read_changes(params: Sequence[Mapping[str, Any]], raw: Any) -> list[dict[str, Any]]:
    """送出的 {鍵: 值} → 真的有改變的項目。"""
    if not isinstance(raw, dict):
        raise RebuildError("changes 要是「參數: 值」的對照表")
    known = {p["key"]: p for p in params}
    out = []
    for key, v in raw.items():
        p = known.get(key)
        if p is None:
            raise RebuildError(f"這個參數不能從網頁修改：{key}")
        after = _clean_value(p, v)
        if after != p["value"]:
            out.append({"key": key, "name": p["name"], "before": p["value"], "after": after, "rerun": p["rerun"]})
    return out


# ================================================================ 標定：每個資料集用拍攝當時的內外參
def scene_calibration(cfg: LoadedConfig) -> dict[str, Any]:
    """這個場景會用的標定：檔案、SHA-256、標定時間、相機；場景沒有標定時 calibrated 為 None（COLMAP 自行估計內參）。"""
    src = cfg.sources.get("rig")
    profile = cfg.model.scene.profile if cfg.model.scene is not None else None
    profiles = _dict(_dict(cfg.data.get("rig")).get("profiles"))
    prof = _dict(profiles.get(profile)) if profile else {}
    has = bool(prof.get("cameras"))
    return {"file": src.path if src else None, "sha256": src.sha256 if src else None, "profile": profile,
            "calibrated": profile_calibration(cfg.data.get("rig"), profile),
            "camera": prof.get("camera") if has else None, "n_cameras": len(prof["cameras"]) if has else 0}


def _check_calibration(sessions: Sequence[Mapping[str, Any]], names: Sequence[str],
                       calib: Mapping[str, Any]) -> list[str]:
    """選到的錄影要和場景的標定相同；回傳提醒。不同時 RebuildError。"""
    picked = [s for s in sessions if s["session"] in names]
    bad = [s for s in picked if s["calibration_ok"] is False]
    if bad:
        raise RebuildError(
            f"錄影 {'、'.join(str(s['session']) for s in bad)} 是用 {bad[0]['calibrated']} 的標定拍的，"
            f"和這個場景的標定（{calib['calibrated'] or '沒有標定'}，{calib['file']}）不同。"
            "內外參不同的錄影不能一起重建：請分成另一個場景，在場景檔的 rig_file 指定它自己的標定。")
    unknown = [str(s["session"]) for s in picked if s["calibration_ok"] is None]
    if unknown and calib["calibrated"]:
        return [f"錄影 {'、'.join(unknown)} 沒有記錄拍攝當時的標定，會使用 {calib['calibrated']} 的標定；"
                "如果那之後相機移動過或重新對焦，結果會不準。"]
    return []


def _calibration_reasons(paths: ProjectPaths, scene: str, chain: Mapping[str, list[str]],
                         calib: Mapping[str, Any]) -> list[tuple[str, str]]:
    """現有的相機位置、對齊是用另一份標定算的：要從那一步重跑，不能和目前的標定混用。"""
    out = []
    for step in ("sfm", "align"):
        for run in chain.get(step, []):
            man = read_json_safe(step_dir(paths.runs_dir, step, scene) / run / "manifest.json")
            used = get_path(man, "config.sources.rig.sha256")
            if used and calib["sha256"] and used != calib["sha256"]:
                out.append((step, "這個場景的標定檔換過，現有的結果是用舊的標定算的"))
    return out


# ================================================================ 錄影
def scene_sessions(paths: ProjectPaths, scene: str, chain: Mapping[str, list[str]],
                   calib: Mapping[str, Any]) -> list[dict[str, Any]]:
    """這個場景在伺服器上的錄影（舊的在前）。used = 目前版本用的；run = 可以沿用的匯入結果；
    calibration_ok = 拍攝當時的標定和場景的相同（沒有紀錄時 None）。"""
    ingested = ingested_sessions(paths, scene)
    current = set(chain.get("ingest", []))
    out = []
    for name in JB.incoming_sessions(paths, scene):
        d = incoming_dir(paths, scene) / name
        info = read_json_safe(d / "session.json")
        if not isinstance(info, dict):
            continue
        runs = ingested.get((scene, name), [])
        mine = [r["run"] for r in runs if r["run"] in current]
        good = [r["run"] for r in runs if r["status"] == "passed"]
        shot_with = session_calibration(info)
        out.append({"calibrated": shot_with,
                    "calibration_ok": None if shot_with is None else shot_with == calib["calibrated"],
                    "session": name, "mode": info.get("mode"), "created": info.get("created"),
                    "duration_s": _dict(read_json_safe(d / SUMMARY_NAME)).get("duration_s"),
                    "used": bool(mine), "run": (mine or good or [None])[-1]})
    return out


def rebuildable_scenes(paths: ProjectPaths) -> list[dict[str, str]]:
    titles = OV.scene_titles(paths)
    return [{"scene": s, "title": titles.get(s, s)} for s in list_scenes(paths)]


def form_view(paths: ProjectPaths, scene: str) -> dict[str, Any]:
    """GET /api/next/rebuild/<場景>"""
    JB.check_scene(paths, scene)
    cfg, chain = load_config(paths, scene), OV.result_chain(paths, scene)
    calib = scene_calibration(cfg)
    return {"scene": scene, "title": OV.scene_titles(paths).get(scene, scene), "calibration": calib,
            "sessions": scene_sessions(paths, scene, chain, calib), "params": editable_params(paths, cfg),
            "steps": [{"step": s, "title": step_text(s).title, "ready": s in chain} for s in PIPELINE_ORDER]}


# ================================================================ 計劃
def _ingest_items(sessions: Sequence[Mapping[str, Any]], raw: Any) -> tuple[list[dict[str, Any]], bool]:
    """選到的錄影（舊的在前）與「和目前版本不同」；沒有送 sessions 時用目前版本的。"""
    used = [s["session"] for s in sessions if s["used"]]
    if raw is None:
        wanted = used
    else:
        if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
            raise RebuildError("sessions 要是錄影名稱的清單")
        unknown = sorted(set(raw) - {s["session"] for s in sessions})
        if unknown:
            raise RebuildError(f"伺服器上沒有這份錄影：{'、'.join(unknown)}")
        wanted = [s["session"] for s in sessions if s["session"] in set(raw)]
    if not wanted and sessions:
        raise RebuildError("請至少選一份錄影")
    items = [{"session": s["session"], "run": s["run"], "mode": s["mode"]} for s in sessions if s["session"] in wanted]
    if len(items) > 1 and any(x["mode"] != "video" for x in items):
        raise RebuildError("只有錄影可以合併多份；照片請只選一份")
    return [{"session": x["session"], "run": x["run"]} for x in items], set(wanted) != set(used)


def _start_step(chain: Mapping[str, list[str]], reasons: Sequence[tuple[str, str]], asked: str | None,
                ) -> tuple[str, list[tuple[str, str]]]:
    """最早要重跑的步驟與原因。"""
    why = list(reasons)
    done = [s for s in PIPELINE_ORDER if s in chain]
    todo = PIPELINE_ORDER[_index(done[-1]) + 1:] if done else PIPELINE_ORDER
    if todo:
        why.append((todo[0], "這一步還沒有完成過"))
    start = min((s for s, _ in why), key=_index) if why else None
    if asked is not None:
        if asked not in PIPELINE_ORDER:
            raise RebuildError(f"沒有這個步驟：{asked}")
        if start is not None and _index(asked) > _index(start):
            raise RebuildError(f"要從「{step_text(start).title}」開始，不能從後面的「{step_text(asked).title}」開始")
        if start != asked:
            why.append((asked, "你指定從這一步開始"))
            start = asked
    if start is None:
        raise RebuildError("還沒有任何改變。請調整參數、選擇不同的錄影，或指定從哪一步重跑。")
    if start == "export" and "evaluate" not in chain:              # 匯出要用同一次重建的量測結果
        start = "evaluate"
        why.append((start, "沒有可以沿用的量測結果"))
    while (up := STEPS_BY_NAME[start].upstream) is not None and up not in chain:
        why.append((up, f"沒有可以沿用的「{step_text(up).title}」結果"))
        start = up
    return start, why


def make_plan(paths: ProjectPaths, body: Mapping[str, Any]) -> dict[str, Any]:
    """送出的內容 → 計劃（存進工作的 job.json，由 webui/rebuild_run.py 執行）。"""
    raw_scene = body.get("scene")
    scene = JB.check_scene(paths, raw_scene if isinstance(raw_scene, str) else None)
    quality = body.get("quality") or "standard"
    if quality not in QUALITY:
        raise RebuildError(f"沒有這種品質：{quality}")
    label = body.get("name") or ""
    if not isinstance(label, str) or len(label) > NAME_MAX:
        raise RebuildError(f"名稱最多 {NAME_MAX} 個字")
    asked = body.get("from_step") or None
    if asked is not None and not isinstance(asked, str):
        raise RebuildError("from_step 要是步驟名稱")

    cfg = load_config(paths, scene)
    calib = scene_calibration(cfg)
    params = editable_params(paths, cfg)
    changes = read_changes(params, body.get("changes") or {})
    changed = {c["key"] for c in changes}
    preset = [f"{k}={_yaml_value(v)}" for k, v in QUALITY[quality].items() if k not in changed]
    sets = JB.check_sets(paths, scene, [*preset, *(f"{c['key']}={_yaml_value(c['after'])}" for c in changes)])

    chain = OV.result_chain(paths, scene)
    sessions = scene_sessions(paths, scene, chain, calib)
    items, different = _ingest_items(sessions, body.get("sessions"))
    warnings = _check_calibration(sessions, [x["session"] for x in items], calib)
    reasons = [(str(c["rerun"]), f"調整了「{c['name']}」") for c in changes]
    reasons += _calibration_reasons(paths, scene, chain, calib)
    if quality == "quick":
        reasons.append(("train", "快速預覽用較少的訓練步數"))
    if different:
        reasons.append(("preprocess", "選了和目前版本不同的錄影"))
    start, why = _start_step(chain, reasons, asked)

    if start == "ingest":
        items = [{**x, "run": None} for x in items]                # 匯入的設定改了，或指定從頭開始：全部重新匯入
    elif start == "preprocess" and any(x["run"] is None for x in items):
        start = "ingest"                                           # 只匯入還沒匯入過的
        why.append((start, "有錄影還沒有匯入"))
    if start == "ingest" and not items:
        raise RebuildError("要從匯入開始，但伺服器上沒有這個場景的原始錄影")
    steps = list(PIPELINE_ORDER[_index(start):])
    inputs = {s: ",".join(chain[s]) for s in PIPELINE_ORDER[:_index(start)] if s in chain}
    if start == "preprocess" and items:
        inputs["ingest"] = ",".join(str(x["run"]) for x in items)
    title = OV.scene_titles(paths).get(scene, scene)
    why.sort(key=lambda x: _index(x[0]))
    return {
        "scene": scene, "title": title, "name": label.strip() or ("快速預覽" if quality == "quick" else "重建"),
        "quality": quality, "from_step": start, "steps": steps, "sessions": [x["session"] for x in items],
        "ingest": items if start == "ingest" else [], "inputs": inputs, "sets": sets,
        "calibration": calib, "warnings": warnings if _index(start) <= _index("align") else [],
        "changes": [{k: c[k] for k in ("key", "name", "before", "after")} for c in changes],
        "reasons": [{"step": s, "title": step_text(s).title, "text": t} for s, t in why],
    }


def change_plan(paths: ProjectPaths, plan: Mapping[str, Any], raw: Any) -> dict[str, Any]:
    """沒有完成的計劃加上調整（重新排入時用建議的設定，M11c）。要重跑的步驟必須還沒完成，否則前面沿用的結果會不一致。"""
    scene = str(plan["scene"])
    added = read_changes(editable_params(paths, load_config(paths, scene, list(plan["sets"]))), raw)
    for c in added:
        if _index(c["rerun"]) < _index(plan["steps"][0]):
            raise RebuildError(f"調整「{c['name']}」要從「{step_text(c['rerun']).title}」重跑，請改用「新增重建」")
    keys = {c["key"] for c in added}
    sets = [s for s in plan["sets"] if s.split("=", 1)[0] not in keys]
    sets += [f"{c['key']}={_yaml_value(c['after'])}" for c in added]
    before = {c["key"]: c["before"] for c in plan["changes"]}                  # 同一個參數改兩次：保留最初的值
    changes = [c for c in plan["changes"] if c["key"] not in keys]
    changes += [{"key": c["key"], "name": c["name"], "before": before.get(c["key"], c["before"]), "after": c["after"]}
                for c in added]
    return {**plan, "sets": JB.check_sets(paths, scene, sets), "changes": changes}


# ================================================================ 預估時間
def _past_seconds(paths: ProjectPaths, scene: str, step: str, names: Sequence[str]) -> tuple[float, Path] | None:
    """這一步過去的耗時與 run：先看目前版本，沒有時看最近一次完成的。"""
    sdir = step_dir(paths.runs_dir, step, scene)
    groups = [[sdir / n for n in names]] if names else []
    done = sorted((r for r in list_runs(paths, scene, step) if r.status in ("passed", "failed")),
                  key=lambda r: str(r.created or ""), reverse=True)
    groups += [[Path(r.path)] for r in done]
    for dirs in groups:
        found = [_dict(read_json_safe(d / "timing.json")).get("total_s") for d in dirs]
        secs = [float(s) for s in found if isinstance(s, (int, float))]
        if secs and len(secs) == len(dirs):
            return sum(secs), dirs[0]
    return None


def _train_ratio(run_dir: Path, cfg: LoadedConfig) -> float | None:
    """新的訓練步數 / 過去那一次的步數；紀錄不全時 None。"""
    st = _dict(read_json_safe(run_dir / "stats.json"))
    n_train, old = st.get("n_train"), st.get("max_steps_effective")
    if not isinstance(n_train, int) or not isinstance(old, (int, float)) or old <= 0:
        return None
    tc, p = cfg.model.pipeline.trainer, cfg.model.params.train
    scaler = auto_steps_scaler(tc.max_steps, preset_scaler(tc), p.steps_per_image, n_train, p.max_steps_scaler)
    return tc.max_steps * scaler / float(old)


def reference_time(paths: ProjectPaths, scene: str, kind: str) -> dict[str, Any] | None:
    """同類型、每一步都有紀錄的另一個場景（最近匯出的）實際花的時間：{title, seconds, n_images}（M11b）。"""
    best: tuple[str, dict[str, Any]] | None = None
    for other in list_scenes(paths):
        if other == scene:
            continue
        try:
            sc = load_config(paths, other).model.scene
        except ConfigError:                                        # 別的場景檔有錯，不影響這個場景
            continue
        chain = OV.result_chain(paths, other)
        if sc is None or sc.type != kind or any(s not in chain for s in PIPELINE_ORDER):
            continue
        past = [_past_seconds(paths, other, s, chain[s]) for s in PIPELINE_ORDER]
        secs = [p[0] for p in past if p is not None]
        exported = chain["export"][0]
        if len(secs) == len(past) and (best is None or exported > best[0]):
            train = step_dir(paths.runs_dir, "train", other) / chain["train"][0]
            best = exported, {"title": OV.scene_titles(paths).get(other, other), "seconds": sum(secs),
                              "n_images": _dict(read_json_safe(train / "stats.json")).get("n_images")}
    return best[1] if best else None


def step_seconds(paths: ProjectPaths, scene: str, steps: Sequence[str], cfg: LoadedConfig) -> dict[str, float | None]:
    """每一步預計的秒數，依過去的耗時；訓練依步數換算。沒有紀錄的步驟為 None。"""
    chain = OV.result_chain(paths, scene)
    out: dict[str, float | None] = {}
    for s in steps:
        past = _past_seconds(paths, scene, s, chain.get(s, []))
        ratio = _train_ratio(past[1], cfg) if past is not None and s == "train" else 1.0
        out[s] = None if past is None or ratio is None else past[0] * ratio
    return out


def estimate(paths: ProjectPaths, plan: Mapping[str, Any]) -> dict[str, Any]:
    """{seconds, unknown, rough}：seconds 只加有紀錄的步驟；unknown 是沒有紀錄的步驟名稱；
    rough = 影像會重新挑選，張數可能不同，時間只能當參考。
    全部都沒有紀錄（第一次重建）時多一個 reference：同類型場景實際花的時間，不推估（M11b）。"""
    scene, steps = str(plan["scene"]), list(plan["steps"])
    cfg = load_config(paths, scene, list(plan["sets"]))
    each = step_seconds(paths, scene, steps, cfg)
    unknown = [step_text(s).title for s, v in each.items() if v is None]
    out: dict[str, Any] = {"seconds": sum(v or 0.0 for v in each.values()) if len(unknown) < len(steps) else None,
                           "unknown": unknown, "rough": "preprocess" in steps}
    if out["seconds"] is None and cfg.model.scene is not None:
        out["reference"] = reference_time(paths, scene, cfg.model.scene.type)
    return out


def plan_view(paths: ProjectPaths, plan: Mapping[str, Any]) -> dict[str, Any]:
    """給網頁的確認內容。"""
    return {**plan, "step_titles": [step_text(s).title for s in plan["steps"]],
            "reused": [step_text(s).title for s in PIPELINE_ORDER if s in plan["inputs"]],
            "estimate": estimate(paths, plan)}
