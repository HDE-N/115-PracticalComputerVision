"""網頁上的場景檔（M8c）：由範本新建、讀取、驗證、修改、刪除（PLAN.md 第 5.16、5.17 節，docs/webui.md 第 4 節）。

- 新建（M8c 決定 5）：從範本的文字改出新檔，只替換 name、description、profile、crop、measured.object_dims_mm
  這幾個鍵的那一行（crop 是整個區塊），其他內容與註解照範本；檔頭寫明由網頁建立。
  替換後再讀回比對，確認改到的是對的鍵（範本格式改了時停止，不寫出錯的檔案）。
  rig_file 寫明這個場景的標定檔（PLAN.md 第 5.28 節）：之後 configs/rig.yaml 換成新的標定時，舊場景不受影響。
- 修改：整個 YAML 文字（保留註解）；驗證、比對 SHA-256、備份（M8c 決定 6）後原子寫入。
- 驗證一律用 config/loader.load_config（同 `gs3d config check --scene`），以 scene_text 驗證還沒存檔的內容。
- 不能存：box_001（M8c 決定 7）；這個場景有排隊或執行中的網頁工作，或有執行中的 run / 流程；name 改了。
- 刪除（第 5.17 節，2026-12-16 使用者同意）：只限還沒有任何 run 或流程紀錄的場景檔，輸入場景名稱確認；
  檔案移到備份資料夾（<時間>_deleted.yaml），可以複製回去復原。box_001、範本、有工作執行中時不能刪。

程式來源：
  ① Python 標準函式庫 difflib（unified_diff）、hashlib、json（字串以 JSON 寫成 YAML 雙引號字串）、re、math；
     PyYAML safe_load（判斷名稱要不要加引號）
  ② 本專題既有模組：config/loader（load_config、parse_yaml_text、list_scenes、scene_path）、
     adapters/pi（場景名稱規則，同 Pi）、runtime/run（執行中的 run）、pipeline/record（執行中的流程）、webui/jobs
     core/rig（標定時間；2026-12-22）
  ③ 自行撰寫（M8c，2026-12-16；刪除：第 5.17 節，同日）；2026-12-22：calibration_file（第 5.28 節）；
     M11b（2026-12-23）：find_calibration、new_scene 的 overrides
"""

from __future__ import annotations

import difflib
import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from gs3d_pipeline.adapters.pi import SCENE_RE, incoming_dir
from gs3d_pipeline.config.loader import list_scenes, load_config, parse_yaml_text, scene_path
from gs3d_pipeline.core.rig import profile_calibration, session_calibration
from gs3d_pipeline.pipeline.record import list_pipelines, read_pipeline
from gs3d_pipeline.runtime.errors import ConfigError, Gs3dError
from gs3d_pipeline.runtime.io import write_text_atomic
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import list_runs
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui.readers import read_json_safe

TEMPLATES = {"tabletop": "_template_tabletop.yaml", "room": "_template_room.yaml"}
READONLY_SCENES = {"box_001": "box_001 是 parity 測試的基準，網頁上唯讀（M8c 決定 7）"}
PROFILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DESCRIPTION_MAX = 200
TEMPLATE_HEADER = "# 場景範本："
RIG_HISTORY = "rig_history"             # configs/ 底下放各次標定的資料夾


class SceneFileError(Exception):
    """場景檔不能建立或存檔：網頁回 400。"""


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def backup_dir(paths: ProjectPaths, scene: str) -> Path:
    return paths.workspace / "config_backups" / "scenes" / scene


# ---------------------------------------------------------------- 能不能改
def scene_busy(paths: ProjectPaths, scene: str,
               alive: Callable[[object, Path], bool] = JB.pid_alive) -> str | None:
    """這個場景有排隊或執行中的網頁工作，或有執行中的 run / 流程（含終端機）時，回傳說明。"""
    for j in JB.list_jobs(paths, alive):
        if j["scene"] == scene and j["kind"] != "fetch" and j["state"] in ("queued", "running"):
            return f"工作 {j['job']}（{j['command']}）排隊或執行中"
    for r in list_runs(paths, scene):
        if r.status == "running":
            return f"{r.step} 的 run {r.run} 執行中"
    for p in list_pipelines(paths, scene):
        try:
            state = read_pipeline(p).get("state")
        except (OSError, ValueError, Gs3dError):
            continue
        if state == "running":
            return f"流程 {p.name} 執行中"
    return None


def not_editable(paths: ProjectPaths, scene: str, alive: Callable[[object, Path], bool] = JB.pid_alive) -> str | None:
    if scene in READONLY_SCENES:
        return READONLY_SCENES[scene]
    busy = scene_busy(paths, scene, alive)
    return f"現在不能存：{busy}（設定會影響執行中的工作）" if busy else None


def _existing(paths: ProjectPaths, scene: str) -> Path:
    if scene not in list_scenes(paths):
        raise SceneFileError(f"沒有場景設定檔：{scene}")
    return scene_path(paths, scene)


# ---------------------------------------------------------------- 讀取、驗證、存檔
def delete_blocked(paths: ProjectPaths, scene: str,
                   alive: Callable[[object, Path], bool] = JB.pid_alive) -> str | None:
    """不能刪的原因（PLAN.md 第 5.17 節）；能刪時回傳 None。"""
    if scene.startswith("_"):
        return "範本不能刪"
    if scene in READONLY_SCENES:
        return READONLY_SCENES[scene]
    busy = scene_busy(paths, scene, alive)
    if busy:
        return f"現在不能刪：{busy}"
    runs = list_runs(paths, scene)
    if runs:
        return (f"已有 {len(runs)} 個 run（例：{runs[-1].step} {runs[-1].run}）：有結果的場景不能刪，"
                "只能刪還沒執行過的場景（決定 3）")
    pipes = list_pipelines(paths, scene)
    if pipes:
        return f"已有流程紀錄（{pipes[-1].name}）：有結果的場景不能刪，只能刪還沒執行過的場景（決定 3）"
    return None


def read_scene_file(paths: ProjectPaths, scene: str,
                    alive: Callable[[object, Path], bool] = JB.pid_alive) -> dict[str, Any]:
    text = _existing(paths, scene).read_text(encoding="utf-8")
    reason = not_editable(paths, scene, alive)
    why_not = delete_blocked(paths, scene, alive)
    return {"scene": scene, "text": text, "sha256": sha256_text(text), "editable": reason is None, "reason": reason,
            "deletable": why_not is None, "delete_reason": why_not}


def validate_text(paths: ProjectPaths, scene: str, text: str) -> str | None:
    """不合法時回傳錯誤訊息（同 gs3d config check）；合法回傳 None。"""
    try:
        data = parse_yaml_text(text, f"{scene}.yaml")
        if data.get("name") != scene:
            return f"name 要是 {scene!r}（場景名稱 = 檔名 = run 資料夾名稱，不能在這裡改）"
        load_config(paths, scene, scene_text=text)
    except ConfigError as e:
        return str(e)
    return None


def check_text(paths: ProjectPaths, scene: str, text: str) -> dict[str, Any]:
    """POST /api/scene-check：驗證與差異（不寫檔）。"""
    old = _existing(paths, scene).read_text(encoding="utf-8")
    error = validate_text(paths, scene, text)
    diff = list(difflib.unified_diff(old.splitlines(), text.splitlines(), "目前的檔案", "修改後", lineterm="", n=2))
    return {"ok": error is None, "error": error, "diff": diff}


def save_text(paths: ProjectPaths, scene: str, text: str, sha256: str, now: datetime | None = None,
              alive: Callable[[object, Path], bool] = JB.pid_alive) -> dict[str, Any]:
    """POST /api/scene-file/<場景>：驗證、比對 SHA-256、備份舊檔、原子寫入。"""
    path = _existing(paths, scene)
    reason = not_editable(paths, scene, alive)
    if reason:
        raise SceneFileError(reason)
    old = path.read_text(encoding="utf-8")
    if sha256_text(old) != sha256:
        raise SceneFileError("檔案在你打開之後被改過了（SHA-256 不同）：請重新載入再修改")
    error = validate_text(paths, scene, text)
    if error:
        raise SceneFileError(error)
    if text == old:
        return {"scene": scene, "sha256": sha256, "backup": None}
    backup = _backup_path(paths, scene, now)
    write_text_atomic(backup, old)
    write_text_atomic(path, text)
    return {"scene": scene, "sha256": sha256_text(text), "backup": paths.ws_rel(backup)}


def _backup_path(paths: ProjectPaths, scene: str, now: datetime | None, suffix: str = "") -> Path:
    """config_backups/scenes/<場景>/<時間><suffix>.yaml；同一秒已有時加 _2、_3…（M8c 決定 6）。"""
    bdir = backup_dir(paths, scene)
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    backup = bdir / f"{stamp}{suffix}.yaml"
    n = 2
    while backup.exists():
        backup = bdir / f"{stamp}{suffix}_{n}.yaml"
        n += 1
    return backup


def delete_scene(paths: ProjectPaths, scene: str, confirm: str, now: datetime | None = None,
                 alive: Callable[[object, Path], bool] = JB.pid_alive) -> dict[str, Any]:
    """POST /api/scene-delete/<場景>：把場景檔移到備份資料夾（<時間>_deleted.yaml，PLAN.md 第 5.17 節）。"""
    path = _existing(paths, scene)
    reason = delete_blocked(paths, scene, alive)
    if reason:
        raise SceneFileError(reason)
    if confirm != scene:
        raise SceneFileError(f"輸入的名稱和場景名稱不同：請輸入 {scene} 確認刪除")
    backup = _backup_path(paths, scene, now, "_deleted")
    # 先寫備份再刪原檔（configs/ 與 workspace/ 可能不在同一個檔案系統，不用 rename）
    write_text_atomic(backup, path.read_text(encoding="utf-8"))
    path.unlink()
    return {"scene": scene, "backup": paths.ws_rel(backup)}


# ---------------------------------------------------------------- 新建
def _yaml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)          # JSON 字串也是合法的 YAML 雙引號字串


def _yaml_name(s: str) -> str:
    """名稱照原樣寫；YAML 會讀成別的型別時（例：001、true）加引號。"""
    try:
        same = yaml.safe_load(s) == s
    except yaml.YAMLError:
        same = False
    return s if same else _yaml_str(s)


def _num(x: Any, what: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise SceneFileError(f"{what} 要是數字：{x!r}")
    return float(x)


def _vec(v: Any, what: str) -> list[float]:
    if not isinstance(v, list) or len(v) != 3:
        raise SceneFileError(f"{what} 要是 3 個數字")
    return [_num(x, what) for x in v]


def _flow(v: Sequence[float]) -> str:
    return "[" + ", ".join(repr(x) for x in v) + "]"


def _with_comment(new: str, old_line: str, comment: str | None) -> str:
    """換掉值後保留行尾註解（盡量對齊原本的欄位）。"""
    if not comment:
        return new
    col = old_line.index(comment.lstrip())
    return (new.ljust(col) if len(new) < col else new + "  ") + comment.strip()


def _set_scalar(text: str, key: str, value: str, indent: str = "") -> str:
    pat = re.compile(rf"^{re.escape(indent)}{re.escape(key)}:[ \t]*([^#\n]*?)([ \t]*#[^\n]*)?$", re.M)
    found = pat.findall(text)
    if len(found) != 1:
        raise SceneFileError(f"範本格式不符：找不到唯一的 {indent}{key}:（請改用文字編輯）")

    def repl(m: re.Match[str]) -> str:
        return _with_comment(f"{indent}{key}: {value}", m.group(0), m.group(2))

    return pat.sub(repl, text)


def _set_block(text: str, key: str, lines: Sequence[str]) -> str:
    """最上層的 key: 區塊（key 那一行 + 後面縮排的行）換成 lines；保留 key 那一行的註解。"""
    src = text.split("\n")
    pat = re.compile(rf"^{re.escape(key)}:(?:[ \t]*([^#]*?))?([ \t]*#.*)?$")
    idx = [i for i, ln in enumerate(src) if pat.match(ln)]
    if len(idx) != 1:
        raise SceneFileError(f"範本格式不符：找不到唯一的 {key}:（請改用文字編輯）")
    i = idx[0]
    j = i + 1
    while j < len(src) and src[j].startswith((" ", "\t")):
        j += 1
    m = pat.match(src[i])
    first = _with_comment(lines[0], src[i], m.group(2) if m else None)
    src[i:j] = [first, *lines[1:]]
    return "\n".join(src)


def build_scene_text(template_text: str, template_file: str, body: Mapping[str, Any],
                     today: str) -> tuple[str, dict[str, Any]]:
    """（新檔的文字, 預期讀回的值）。"""
    name = body.get("name")
    if not isinstance(name, str) or not SCENE_RE.match(name):
        raise SceneFileError(f"名稱不合規則（同 Pi：{SCENE_RE.pattern}）：{name!r}")
    desc = body.get("description") or ""
    if not isinstance(desc, str) or "\n" in desc or len(desc) > DESCRIPTION_MAX:
        raise SceneFileError(f"說明要是一行文字（最多 {DESCRIPTION_MAX} 字）")
    profile = body.get("profile") or ""
    if not isinstance(profile, str) or (profile and not PROFILE_RE.match(profile)):
        raise SceneFileError(f"設定檔名稱不合規則：{profile!r}")
    expect: dict[str, Any] = {"name": name}
    text = _set_scalar(template_text, "name", _yaml_name(name))
    if desc.strip():
        text = _set_scalar(text, "description", _yaml_str(desc.strip()))
        expect["description"] = desc.strip()
    if profile:
        text = _set_scalar(text, "profile", _yaml_name(profile))
        expect["profile"] = profile
    crop = body.get("crop", "auto")
    if crop == "auto":
        text = _set_block(text, "crop", ["crop: auto"])
        expect["crop"] = "auto"
    elif isinstance(crop, Mapping):
        lo, hi = _vec(crop.get("min"), "裁切框 min"), _vec(crop.get("max"), "裁切框 max")
        text = _set_block(text, "crop", ["crop:", f"  min: {_flow(lo)}", f"  max: {_flow(hi)}"])
        expect["crop"] = {"min": lo, "max": hi}
    else:
        raise SceneFileError("crop 要是 \"auto\" 或 {\"min\": [x, y, z], \"max\": [x, y, z]}")
    dims = body.get("object_dims_mm")
    if dims is not None:
        d = _vec(dims, "物品尺寸")
        if any(x <= 0 for x in d):
            raise SceneFileError("物品尺寸要大於 0（mm）")
        text = _set_scalar(text, "object_dims_mm", _flow(d), indent="  ")
    header = [f"# 場景：{name}" + (f"（{desc.strip()}）" if desc.strip() else ""),
              f"# 由網頁介面從 {template_file} 建立（{today}，M8c）；以下說明沿用範本。"]
    lines = text.split("\n")
    if lines and lines[0].startswith(TEMPLATE_HEADER):
        lines = lines[1:]
    text = "\n".join([*header, *lines])
    data = parse_yaml_text(text, f"{name}.yaml")
    got: dict[str, Any] = {k: data.get(k) for k in expect}
    crop_got = got.get("crop")
    if isinstance(crop_got, Mapping):
        got["crop"] = {k: [float(x) for x in crop_got.get(k) or []] for k in ("min", "max")}
    if got != expect or (dims is not None and (data.get("measured") or {}).get("object_dims_mm") is None):
        raise SceneFileError("範本格式不符：替換後讀回的值不對（請改用文字編輯）")
    return text, expect


# ---------------------------------------------------------------- 標定檔（PLAN.md 第 5.28 節）
def _calibrations(path: Path) -> set[str]:
    """一份 rig.yaml 裡各設定檔的標定時間；讀不到時為空。"""
    try:
        rig = parse_yaml_text(path.read_text(encoding="utf-8"), path.name)
    except (OSError, ConfigError):
        return set()
    profiles = rig.get("profiles")
    names = profiles if isinstance(profiles, Mapping) else {}
    return {t for t in (profile_calibration(rig, str(n)) for n in names) if t}


def _keep_in_history(paths: ProjectPaths, rig: Path) -> Path:
    """configs/rig.yaml 之後會換成新的標定：在 rig_history/ 留一份給這個場景用（已有相同內容的就用那一份）。"""
    history = paths.config_dir / RIG_HISTORY
    text = rig.read_text(encoding="utf-8")
    for p in sorted(history.glob("*.yaml")) if history.is_dir() else []:
        if p.read_text(encoding="utf-8") == text:
            return p
    stamp = re.sub(r"\D", "", max(_calibrations(rig)))              # 2026-12-19T16:07:19.713 → 20261219160719713
    dst = history / f"rig_{stamp[:8]}.yaml"
    if dst.exists():                                                # 同一天標定過兩次：檔名加上時間
        dst = history / f"rig_{stamp[:8]}_{stamp[8:]}.yaml"
    history.mkdir(parents=True, exist_ok=True)
    write_text_atomic(dst, text)
    return dst


def find_calibration(paths: ProjectPaths, when: str) -> Path | None:
    """標定時間是 when 的那一份 rig.yaml（目前的或 rig_history/ 裡的）；伺服器上沒有時 None。"""
    current, history = paths.config_dir / "rig.yaml", paths.config_dir / RIG_HISTORY
    files = [current, *(sorted(history.glob("*.yaml")) if history.is_dir() else [])]
    return next((p for p in files if p.is_file() and when in _calibrations(p)), None)


def calibration_file(paths: ProjectPaths, scene: str) -> str | None:
    """新場景的 rig_file（configs/ 底下的相對路徑）；伺服器上沒有任何標定時 None。

    伺服器上已經有這個場景的錄影時，用錄影記錄的那一份標定；還沒有時用目前的 configs/rig.yaml。
    """
    shot: set[str] = set()
    for s in JB.incoming_sessions(paths, scene):
        info = read_json_safe(incoming_dir(paths, scene) / s / "session.json")
        t = session_calibration(info) if isinstance(info, dict) else None
        if t:
            shot.add(t)
    if len(shot) > 1:
        raise SceneFileError(f"這個場景的錄影用了不同的標定（{'、'.join(sorted(shot))}）："
                             "內外參不同的錄影不能一起重建，請分成不同的場景")
    current = paths.config_dir / "rig.yaml"
    if not shot:
        found = current if current.is_file() and _calibrations(current) else None
    else:
        want = next(iter(shot))
        found = find_calibration(paths, want)
        if found is None:
            raise SceneFileError(f"錄影是用 {want} 的標定拍的，但伺服器上沒有這一份："
                                 f"請先把 Pi 的 rig.yaml 放進 configs/{RIG_HISTORY}/")
    if found is None:
        return None
    if found == current:
        found = _keep_in_history(paths, current)
    return found.relative_to(paths.config_dir).as_posix()


def _add_overrides(text: str, extra: Mapping[str, Any]) -> str:
    """把 extra（例：{"preprocess": {"video": {"max_per_cam": 500}}}）加在範本 params_override 的最前面。"""
    lines = text.split("\n")
    at = [i for i, ln in enumerate(lines) if ln.startswith("params_override:")]
    old = parse_yaml_text(text, "範本").get("params_override")
    if len(at) != 1 or not isinstance(old, Mapping) or set(old) & set(extra):
        raise SceneFileError("範本格式不符：params_override 不能加入設定（請改用文字編輯）")
    new = yaml.safe_dump(dict(extra), allow_unicode=True, sort_keys=False).splitlines()
    lines[at[0] + 1:at[0] + 1] = ["  # 由網頁依錄影的相機與標定板的高度帶入", *(f"  {ln}" for ln in new)]
    return "\n".join(lines)


def new_scene(paths: ProjectPaths, body: Mapping[str, Any], today: str | None = None,
              overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """POST /api/scene-new：由範本建立 configs/scenes/<name>.yaml；rig_file 寫明標定檔（calibration_file）。

    overrides（M11b）：另外加進 params_override 的設定，由 webui/intake.py 決定，不是使用者送來的內容。
    """
    tpl = body.get("template")
    if tpl not in TEMPLATES:
        raise SceneFileError(f"範本要是 {'、'.join(TEMPLATES)}")
    tfile = TEMPLATES[str(tpl)]
    tpath = paths.config_dir / "scenes" / tfile
    if not tpath.is_file():
        raise SceneFileError(f"找不到範本 {tfile}")
    name = body.get("name")
    if isinstance(name, str) and name in list_scenes(paths, include_templates=True):
        raise SceneFileError(f"場景 {name} 已經存在（修改請用「編輯設定檔」）")
    text, _ = build_scene_text(tpath.read_text(encoding="utf-8"), tfile, body,
                               today or datetime.now().strftime("%Y-%m-%d"))
    scene = str(name)
    path = scene_path(paths, scene)
    if path.exists():
        raise SceneFileError(f"場景 {scene} 已經存在")
    if overrides:
        text = _add_overrides(text, overrides)
    rig = calibration_file(paths, scene)
    if rig is not None:
        text = _set_scalar(text, "rig_file", rig)
    error = validate_text(paths, scene, text)
    if error:
        raise SceneFileError(error)
    write_text_atomic(path, text)
    return {"scene": scene, "path": paths.rel(path)}


def rig_profiles(paths: ProjectPaths) -> list[str]:
    """rig.yaml 的設定檔（新建場景的選項）；設定有錯時回傳空清單。"""
    try:
        profiles = load_config(paths).data.get("rig", {}).get("profiles", {})
    except ConfigError:
        return []
    return sorted(str(k) for k in profiles)
