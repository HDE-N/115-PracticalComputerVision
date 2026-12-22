"""ingest 共用的小工具（照片模式 steps/ingest.py、錄影模式 steps/ingest_video.py）：
讀來源 session、只增不刪的匯入規劃與執行、與標定的比對。

- resolve_source(paths, source)：--source 的路徑（相對路徑先找目前目錄，再找專案根目錄）
- load_session(ctx, args)：來源資料夾與 session.json（場景、模式檢查）
- plan_import(...)：每個檔案「新增 / 已存在 / session 層級 json 更新」；同名但內容不同 → 整批停止
- do_import(...)：硬連結（失敗時複製）並驗證；session 層級 json 的舊版移到 _history/
- calib_profile、cam_calib：rig.yaml 的標定設定檔；calib_checks：解析度、對焦、設定檔與標定的比對；
  calib_time_check：拍攝當時的標定和場景的是不是同一份

程式來源：
  ① Python 標準函式庫 os.link（硬連結）、shutil.copy2（複製）、shutil.disk_usage（剩餘空間）
  ② 移植自原資料夾 S6/ingest.py 的 main()（2026-12-12，行為不變）；
     core/capture.py（HISTORY_DIR、SUMS_NAME、sha256_file）；runtime（StepContext、read_json）
  ③ 自行撰寫：M6a（2026-12-13）從 steps/ingest.py 拆出成函式，讓錄影模式共用（行為不變）；
     load_session 接受 mode: video；
     M9a（2026-12-18）：calib_checks 可以不做對焦的檢查（B0397）、可以指定沒有標定時的說明；
     2026-12-22（PLAN.md 第 5.28 節）：calib_time_check（拍攝時的標定要和場景的相同）
"""

from __future__ import annotations

import argparse
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.schema import IngestParams
from gs3d_pipeline.core.capture import HISTORY_DIR, SUMS_NAME, sha256_file
from gs3d_pipeline.core.rig import profile_calibration, session_calibration
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json
from gs3d_pipeline.runtime.paths import ProjectPaths

SESSION_MODES = ("scene", "video")


def resolve_source(paths: ProjectPaths, source: str) -> Path:
    """--source：相對路徑先找目前目錄，找不到再找專案根目錄（同原版）。"""
    src = Path(source).expanduser()
    if not src.is_absolute():
        src = (Path.cwd() / src) if (Path.cwd() / src).exists() else (paths.root / src)
    return src.resolve()


def calib_profile(rig_cfg: Mapping[str, Any] | None, profile: str | None) -> dict[str, Any] | None:
    prof = (rig_cfg or {}).get("profiles", {}).get(profile)
    return prof if prof and prof.get("cameras") else None


def cam_calib(prof: Mapping[str, Any], cam_id: int) -> Mapping[str, Any]:
    cams = prof.get("cameras", {})
    found: Mapping[str, Any] = cams.get(cam_id) or cams.get(str(cam_id)) or {}
    return found


def calib_checks(ctx: StepContext, P: IngestParams, prof: Mapping[str, Any] | None, profile: str | None,
                 scene_profile: str | None, want_wh: tuple[Any, Any], focus_mismatch: Sequence[str] | None,
                 no_calib: str | None = None) -> None:
    """解析度、對焦、設定檔與標定的比對（照片、錄影共用；require_calib_match = false 時只警告）。

    focus_mismatch 為 None 時不做對焦的檢查（B0397 讀不到對焦，M9a 決定 3）；
    no_calib：沒有標定時的說明（省略時用預設）。
    """
    strict = P.require_calib_match
    if prof:
        calib_wh = tuple(prof.get("image_size") or [])
        ctx.check("解析度與標定相同", tuple(want_wh) == calib_wh,
                  f"session {want_wh[0]}x{want_wh[1]}、rig.yaml {calib_wh}", warn_only=not strict)
        if focus_mismatch is not None:
            ctx.check("對焦讀回與標定相同", not focus_mismatch,
                      f"不同 {len(focus_mismatch)} 張" + (f"，例：{focus_mismatch[:3]}" if focus_mismatch else ""),
                      warn_only=not strict)
    else:
        ctx.check("設定檔已標定", False,
                  no_calib or f"configs/rig.yaml 沒有 {profile!r} 的標定結果，sfm 會讓 COLMAP 自行估內參",
                  warn_only=True)
    ctx.check("session 設定檔 = 場景設定檔", profile == scene_profile,
              f"session {profile!r}、configs/scenes/{ctx.scene}.yaml {scene_profile!r}", warn_only=not strict)


def calib_time_check(ctx: StepContext, P: IngestParams, session: Mapping[str, Any], profile: str | None) -> None:
    """拍攝當時的標定（session.json 的 rig_state）要和場景的標定（rig.yaml）是同一份（PLAN.md 第 5.28 節）。

    重新標定後解析度、相機型號、4 格位置都不變，calib_checks 看不出來；內外參不同時相機位置會算錯，所以是必要條件。
    沒有紀錄（照片、還沒標定時的錄影）時只提醒、不加檢查項目（box_001 的 checks.json 和原版相同）。
    """
    shot, used = session_calibration(session), profile_calibration(ctx.config.get("rig"), profile)
    if shot is None:
        if used is not None:
            ctx.warn(f"session 沒有記錄拍攝當時的標定，使用 {used} 的標定；拍攝後相機移動過或重新對焦時，結果會不準")
        return
    if used is None:                                         # rig.yaml 沒有這個設定檔：calib_checks 已經說明
        return
    strict = P.require_calib_match
    ctx.check("拍攝時的標定與場景相同", shot == used,
              f"拍攝時 {shot}、場景 {used}"
              + ("" if shot == used else f"；請在 configs/scenes/{ctx.scene}.yaml 的 rig_file 指定拍攝當時的標定檔"),
              warn_only=not strict, required=strict)


def load_session(ctx: StepContext, args: argparse.Namespace) -> tuple[Path, dict[str, Any], str]:
    """--source 指到的 session：（資料夾, session.json, session 名稱）。模式只能是 scene（拍照）或 video（錄影）。"""
    scene = ctx.scene
    if not getattr(args, "source", None):
        raise InputError("ingest 需要 --source <Pi 下載的 session 資料夾>（例：data/box_001/20261202_175718）")
    src = resolve_source(ctx.paths, args.source)
    if not (src / "session.json").exists():
        raise InputError(f"{src} 不是拍攝 session（找不到 session.json）。--source 要指到 <scene>/<session> 這一層。")
    session = read_json(src / "session.json")
    session_name = src.name
    if session.get("mode") not in SESSION_MODES:
        raise InputError(f"這個 session 的模式是 {session.get('mode')!r}，不是場景拍攝或錄影（標定照片不需要匯入）。")
    if session.get("scene") != scene:
        raise InputError(f"session.json 的場景是 {session.get('scene')!r}，與 --scene {scene!r} 不同；"
                         "請確認來源資料夾。")
    if session.get("session") and session["session"] != session_name:
        ctx.warn(f"資料夾名稱 {session_name} 與 session.json 的 session {session['session']} 不同，以資料夾名稱為準")
    return src, session, session_name


def plan_import(ctx: StepContext, src: Path, raw_dir: Path, files: Sequence[Path],
                info: Mapping[str, Mapping[str, Any]], same_place: bool) -> list[tuple[Path, str]]:
    """匯入規劃（只增不刪）：new / exists / update（session 層級 json 與 SHA256SUMS）。有衝突就整批停止。"""
    plan: list[tuple[Path, str]] = []
    conflicts: list[str] = []
    if not same_place:
        for r in files:
            s, d = src / r, raw_dir / r
            key = r.as_posix()
            if not d.exists():
                plan.append((r, "new"))
            elif s.samefile(d) or sha256_file(d) == info[key]["sha256"]:
                plan.append((r, "exists"))
            elif len(r.parts) == 1 and (r.suffix == ".json" or r.name == SUMS_NAME):
                plan.append((r, "update"))      # session.json / session_summary.json / SHA256SUMS：接續拍攝時會改寫
            else:
                conflicts.append(key)
    if conflicts:
        raise InputError(f"{len(conflicts)} 個檔案在 {ctx.paths.rel(raw_dir)} 已存在但內容不同（原始資料不覆寫），"
                         f"例：{conflicts[:5]}。請確認來源是否正確；確定要重新匯入時，請先自行把舊資料夾改名。")
    return plan


def do_import(ctx: StepContext, P: IngestParams, src: Path, raw_dir: Path, plan: Sequence[tuple[Path, str]],
              info: Mapping[str, Mapping[str, Any]], same_place: bool) -> tuple[dict[str, int], list[str]]:
    """執行匯入並驗證（硬連結 = 同一個檔案；複製 = 重新計算 SHA-256）→（計數, 驗證不符的檔案）。"""
    log = ctx.log
    counts = {"linked": 0, "copied": 0, "exists": 0, "updated": 0}
    verify_fail: list[str] = []
    with ctx.stage("匯入"):
        if same_place:
            log.info("來源就是工作區 data/raw 內的資料夾，只做檢查、不複製")
        else:
            need = sum(info[r.as_posix()]["bytes"] for r, a in plan if a != "exists")
            raw_dir.mkdir(parents=True, exist_ok=True)
            use_link = P.link_mode == "hardlink" and src.stat().st_dev == raw_dir.stat().st_dev
            if not use_link:
                free = shutil.disk_usage(raw_dir).free  # [引用] Python shutil：剩餘空間
                if free < need * 1.05 + 1e9:
                    raise InputError(f"{ctx.paths.rel(raw_dir)} 剩餘空間 {free / 1e9:.1f} GB，"
                                     f"不足以複製 {need / 1e9:.2f} GB")
            stamp = ctx.run_dir.name.replace("run_", "")
            for r, action in plan:
                s, d = src / r, raw_dir / r
                if action == "exists":
                    counts["exists"] += 1
                    continue
                if action == "update":
                    hist = raw_dir / HISTORY_DIR / f"{r.stem}_{stamp}{r.suffix}"
                    hist.parent.mkdir(exist_ok=True)
                    d.rename(hist)          # 舊版保留在 _history/，不刪
                    counts["updated"] += 1
                d.parent.mkdir(parents=True, exist_ok=True)
                linked = False
                if use_link:
                    try:
                        os.link(s, d)  # [引用] Python os.link：硬連結
                        linked = True
                    except OSError as e:
                        ctx.warn(f"硬連結失敗（{e}），改為複製：{r}")
                if not linked:
                    shutil.copy2(s, d)  # [引用] Python shutil.copy2：複製並保留時間戳
                counts["linked" if linked else "copied"] += action == "new"
                # 匯入後驗證：硬連結 = 同一個檔案；複製 = 重新計算 SHA-256
                ok = s.samefile(d) if linked else sha256_file(d) == info[r.as_posix()]["sha256"]
                if not ok:
                    verify_fail.append(r.as_posix())
        log.info(f"匯入到 {ctx.paths.rel(raw_dir)}：硬連結 {counts['linked']}、複製 {counts['copied']}、"
                 f"已存在 {counts['exists']}、session 層級 json 更新 {counts['updated']}")
    return counts, verify_fail
