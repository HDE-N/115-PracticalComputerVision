"""ingest：把 Pi 下載的拍攝 session 匯入工作區，逐張檢查影像，產生 manifest.csv（說明：docs/steps/ingest.md）。

    gs3d run ingest --scene box_001 --source <session 資料夾> [--set params.ingest.link_mode=copy]

原始資料只增不刪：已匯入的檔案不覆寫；同名但內容不同視為衝突，整批停止、不做任何變更；
session 層級的 json（接續拍攝時 Pi 會改寫）的舊版移到 _history/。

程式來源：
  ① Python 標準函式庫 os.link（硬連結）、shutil.copy2（複製）、shutil.disk_usage（剩餘空間）、
     concurrent.futures.ThreadPoolExecutor（平行檢查）；NumPy
  ② 移植自原資料夾 S6/ingest.py 的 main()（2026-12-12，檢查、門檻、CSV 欄位與 stats 鍵不變）；
     core/capture.py（檔案檢查）、core/plots.py（縮圖總覽）、core/images.py（imwrite）、
     runtime（StepContext、save_csv、read_json）
  ③ 自行撰寫（原資料夾撰寫）：session / group 結構檢查、只增不刪的匯入規劃、與標定的比對、時間差與旗標統計
"""

from __future__ import annotations

import argparse
import os
import shutil
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.capture import (
    HISTORY_DIR,
    JPEG_SUFFIXES,
    SUMS_NAME,
    analyze_image,
    list_files,
    read_sums,
    sha256_file,
)
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_contact_sheets
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json, save_csv
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps.base import StepDef

MANIFEST_FIELDS = ["group", "cam", "file", "status", "reason", "bytes", "bytes_expected", "pad_bytes", "sha256",
                   "jpeg_ok", "width", "height", "raw_mjpeg", "t_wall", "skew_ms", "retake", "throttled",
                   "group_status", "focus_readback", "focus_calib"]


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--source", help="（ingest）從 Pi 下載的 session 資料夾，例：data/box_001/20261202_175718")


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


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.ingest
    assert cfg.scene is not None
    scene = ctx.scene
    log = ctx.log

    # ---- 1. 來源 session ----
    if not getattr(args, "source", None):
        raise InputError("ingest 需要 --source <Pi 下載的 session 資料夾>（例：data/box_001/20261202_175718）")
    src = resolve_source(ctx.paths, args.source)
    if not (src / "session.json").exists():
        raise InputError(f"{src} 不是拍攝 session（找不到 session.json）。--source 要指到 <scene>/<session> 這一層。")
    session = read_json(src / "session.json")
    session_name = src.name
    if session.get("mode") != "scene":
        raise InputError(f"這個 session 的模式是 {session.get('mode')!r}，不是場景拍攝（標定照片不需要匯入）。")
    if session.get("scene") != scene:
        raise InputError(f"session.json 的場景是 {session.get('scene')!r}，與 --scene {scene!r} 不同；"
                         "請確認來源資料夾。")
    if session.get("session") and session["session"] != session_name:
        ctx.warn(f"資料夾名稱 {session_name} 與 session.json 的 session {session['session']} 不同，以資料夾名稱為準")
    cam_ids = [int(c["id"]) for c in session.get("cameras", [])]
    stream = session.get("stream", {})
    want_wh = (stream.get("width"), stream.get("height"))
    profile = session.get("profile")
    log.info(f"來源：{src}（場景 {scene}、session {session_name}、設定檔 {profile}、相機 {cam_ids}、"
             f"{want_wh[0]}x{want_wh[1]}）")

    raw_dir = ctx.paths.in_workspace(P.raw_root) / scene / session_name
    same_place = raw_dir.resolve() == src
    files = list_files(src)
    group_dirs = sorted({r.parts[0] for r in files if len(r.parts) == 2 and r.parts[0].startswith("group_")})
    log.info(f"來源共 {len(files)} 個檔案、{len(group_dirs)} 組")

    # ---- 2. 逐檔檢查（SHA-256、JPEG 結構、解碼、縮圖）----
    decode = P.decode_check
    thumb_w = P.contact_thumb_width if P.contact_sheet else 0
    info: dict[str, dict[str, Any]] = {}
    with ctx.stage("檢查影像（SHA-256、JPEG 結構、解碼）"):
        jpgs = [r for r in files if r.suffix.lower() in JPEG_SUFFIXES]
        jpg_set = set(jpgs)
        others = [r for r in files if r not in jpg_set]
        with ThreadPoolExecutor(max_workers=max(1, P.workers)) as ex:  # [引用] Python concurrent.futures
            for r, res in zip(jpgs, ex.map(lambda r: analyze_image(src / r, decode, thumb_w), jpgs), strict=True):
                info[r.as_posix()] = res
            for r, h in zip(others, ex.map(lambda r: sha256_file(src / r), others), strict=True):
                info[r.as_posix()] = {"bytes": (src / r).stat().st_size, "sha256": h}

    # 選用：Pi 端產生的 SHA256SUMS（傳輸前後端到端比對）
    sums_result: dict[str, Any] | None = None
    if (src / SUMS_NAME).exists():
        sums = read_sums(src / SUMS_NAME)
        mism = [n for n, h in sums.items() if n in info and info[n]["sha256"] != h]
        missing = [n for n in sums if n not in info]
        sums_result = {"listed": len(sums), "mismatch": mism, "missing": missing,
                       "not_listed": [k for k in info if k not in sums and k != SUMS_NAME]}
        log.info(f"{SUMS_NAME}：列出 {len(sums)} 個檔案，不符 {len(mism)}、缺少 {len(missing)}")

    # ---- 3. 匯入規劃（只增不刪；有衝突就整批停止）----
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

    # ---- 4. 執行匯入 ----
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

    # raw 中有、來源沒有的檔案（例如之前匯入過、後來來源被清掉的組）：保留不刪，一併檢查
    extra = [r for r in list_files(raw_dir) if r.as_posix() not in info] if not same_place else []
    if extra:
        ctx.warn(f"{ctx.paths.rel(raw_dir)} 有 {len(extra)} 個來源沒有的檔案（保留，一併檢查）")
        for r in extra:
            if r.suffix.lower() in JPEG_SUFFIXES:
                info[r.as_posix()] = analyze_image(raw_dir / r, decode, thumb_w)
            else:
                info[r.as_posix()] = {"bytes": (raw_dir / r).stat().st_size, "sha256": sha256_file(raw_dir / r)}
        group_dirs = sorted(set(group_dirs) | {r.parts[0] for r in extra
                                               if len(r.parts) == 2 and r.parts[0].startswith("group_")})

    # ---- 5. 逐組整理 ----
    prof = calib_profile(ctx.config.get("rig"), profile)
    scene_profile = cfg.scene.profile
    max_skew = P.max_skew_ms
    manifest: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []
    thumbs: dict[tuple[str, int], np.ndarray] = {}
    focus_mismatch: list[str] = []
    size_mismatch: list[str] = []
    sha_seen: dict[str, str] = {}
    duplicates: list[tuple[str, str]] = []
    for gname in group_dirs:
        gj_path = raw_dir / gname / "group.json"
        gj = read_json(gj_path) if gj_path.exists() else None
        reasons: list[str] = []
        if gj is None:
            reasons.append("缺少 group.json")
        frames = {int(f["cam"]): f for f in (gj or {}).get("frames", [])}
        focus_rb = (gj or {}).get("focus_readback", {}) or {}
        n_ok = 0
        files_present = gj is not None
        for cid in cam_ids:
            fname = frames.get(cid, {}).get("file", f"cam{cid}.jpg")
            key = f"{gname}/{fname}"
            row: dict[str, Any] = {"group": gname, "cam": cid, "file": key, "status": "ok", "reason": ""}
            fi = info.get(key)
            if fi is None:
                row.update(status="missing", reason="檔案不存在")
                reasons.append(f"cam{cid} 缺少影像")
                files_present = False
            else:
                exp = frames.get(cid, {}).get("bytes")
                row.update(bytes=fi["bytes"], bytes_expected=exp, sha256=fi["sha256"], jpeg_ok=fi.get("jpeg_ok"),
                           pad_bytes=fi.get("pad_bytes"), width=fi.get("width"), height=fi.get("height"),
                           raw_mjpeg=frames.get(cid, {}).get("raw_mjpeg"), t_wall=frames.get(cid, {}).get("t_wall"))
                bad: list[str] = []
                if exp is not None and exp != fi["bytes"]:
                    bad.append(f"大小 {fi['bytes']} ≠ group.json 記錄 {exp}（傳輸不完整？）")
                if not fi.get("jpeg_ok", True):
                    bad.append(fi.get("jpeg_reason", "JPEG 損壞"))
                if decode and fi.get("width") and (fi["width"], fi["height"]) != tuple(want_wh):
                    bad.append(f"解析度 {fi['width']}x{fi['height']} ≠ session {want_wh[0]}x{want_wh[1]}")
                    size_mismatch.append(key)
                if bad:
                    row.update(status="bad", reason="；".join(bad))
                    reasons.append(f"cam{cid}：" + "；".join(bad))
                else:
                    n_ok += 1
                if fi["sha256"] in sha_seen:
                    duplicates.append((key, sha_seen[fi["sha256"]]))
                    row["reason"] = ((row["reason"] + "；" if row["reason"] else "")
                                     + f"與 {sha_seen[fi['sha256']]} 完全相同")
                sha_seen.setdefault(fi["sha256"], key)
                if fi.get("thumb") is not None:
                    thumbs[(gname, cid)] = fi["thumb"]
            # 對焦讀回 vs 標定值
            rb = focus_rb.get(f"cam{cid}")
            calib_f = cam_calib(prof, cid).get("focus_absolute") if prof else None
            row.update(focus_readback=rb, focus_calib=calib_f)
            if prof and calib_f is not None and rb != calib_f:
                focus_mismatch.append(key)
                reasons.append(f"cam{cid} 對焦讀回 {rb} ≠ 標定 {calib_f}")
            manifest.append(row)

        retake = bool((gj or {}).get("retake"))
        throttled = int((gj or {}).get("throttled") or 0)
        skew = (gj or {}).get("skew_ms")
        complete = n_ok == len(cam_ids) and gj is not None
        status = "bad" if not complete else ("retake" if retake else "ok")
        for row in manifest[-len(cam_ids):]:
            row.update(skew_ms=skew, retake=retake, throttled=throttled, group_status=status)
        groups.append({"group": gname, "time": (gj or {}).get("time"), "n_images_ok": n_ok, "skew_ms": skew,
                       "skew_ok": skew is not None and skew <= max_skew, "retake": retake,
                       "retake_reasons": "；".join((gj or {}).get("retake_reasons", [])),
                       "throttled": hex(throttled), "temp_c": (gj or {}).get("temp_c"),
                       "files_present": files_present, "status": status, "reasons": "；".join(reasons)})

    # ---- 6. 縮圖總覽 ----
    sheets: list[Path] = []
    if thumb_w and thumbs:
        with ctx.stage("縮圖總覽"):
            for page, img in enumerate(draw_contact_sheets(groups, thumbs, cam_ids, thumb_w,
                                                           P.contact_groups_per_page), 1):
                p = ctx.run_dir / f"contact_sheet_p{page:02d}.jpg"
                imwrite(p, img)
                sheets.append(p)

    save_csv(ctx.run_dir / "manifest.csv", manifest, MANIFEST_FIELDS)
    save_csv(ctx.run_dir / "groups.csv", groups)

    # ---- 7. 門檻 ----
    n_groups = len(groups)
    bad_imgs = [m for m in manifest if m["status"] == "bad"]
    missing_imgs = [m for m in manifest if m["status"] == "missing"]
    incomplete = [g["group"] for g in groups if g["status"] == "bad"]           # 缺檔或有壞檔的組
    missing_groups = [g["group"] for g in groups if not g["files_present"]]     # 缺影像或缺 group.json 的組
    retakes = [g["group"] for g in groups if g["retake"]]
    throttled_g = [g["group"] for g in groups if g["throttled"] != "0x0"]
    skews = [g["skew_ms"] for g in groups if g["skew_ms"] is not None]
    skew_ok_ratio = (sum(g["skew_ok"] for g in groups) / n_groups) if n_groups else 0.0

    ctx.check("有影像組", n_groups > 0, f"{n_groups} 組")
    ctx.check("影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度）", not bad_imgs,
              f"有問題 {len(bad_imgs)} 張"
              + (f"，例：{bad_imgs[0]['file']}：{bad_imgs[0]['reason']}" if bad_imgs else ""))
    ctx.check("每組都有所有相機的影像與 group.json", not missing_groups or not P.require_all_cams,
              f"缺少影像 {len(missing_imgs)} 張、不完整的組 {len(missing_groups)}"
              + (f"：{missing_groups[:5]}" if missing_groups else ""),
              warn_only=not P.require_all_cams)
    if not same_place:
        ctx.check("匯入後 SHA-256 / 硬連結驗證", not verify_fail, f"不符 {len(verify_fail)}")
    if sums_result is not None:
        ctx.check(f"與 Pi 端 {SUMS_NAME} 比對", not sums_result["mismatch"] and not sums_result["missing"],
                  f"列出 {sums_result['listed']}、不符 {len(sums_result['mismatch'])}、"
                  f"缺少 {len(sums_result['missing'])}")
    ctx.check(f"時間差 ≤ {max_skew:g} ms 的組比例", skew_ok_ratio >= P.min_skew_ok_ratio,
              f"{skew_ok_ratio:.1%}（最大 {max(skews) if skews else '-'} ms）")

    strict = P.require_calib_match
    if prof:
        calib_wh = tuple(prof.get("image_size") or [])
        ctx.check("解析度與標定相同", tuple(want_wh) == calib_wh,
                  f"session {want_wh[0]}x{want_wh[1]}、rig.yaml {calib_wh}", warn_only=not strict)
        ctx.check("對焦讀回與標定相同", not focus_mismatch,
                  f"不同 {len(focus_mismatch)} 張" + (f"，例：{focus_mismatch[:3]}" if focus_mismatch else ""),
                  warn_only=not strict)
    else:
        ctx.check("設定檔已標定", False, f"configs/rig.yaml 沒有 {profile!r} 的標定結果，sfm 會讓 COLMAP 自行估內參",
                  warn_only=True)
    ctx.check("session 設定檔 = 場景設定檔", profile == scene_profile,
              f"session {profile!r}、configs/scenes/{scene}.yaml {scene_profile!r}", warn_only=not strict)
    ctx.check("Pi 標記待重拍的組（S7 會剔除）", not retakes,
              f"{len(retakes)} 組" + (f"：{retakes[:5]}" if retakes else ""), warn_only=True)
    ctx.check("電壓 / 降頻旗標", not throttled_g, f"{len(throttled_g)} 組", warn_only=True)
    ctx.check("完全相同的影像（相機卡住？）", not duplicates, f"{len(duplicates)} 張", warn_only=True)
    summary_path = raw_dir / "session_summary.json"
    ctx.check("session_summary.json（拍攝程式正常結束）", summary_path.exists(),
              "有" if summary_path.exists() else "沒有：拍攝程式可能沒有正常結束", warn_only=True)
    if extra:
        ctx.check("data/raw 中有來源沒有的檔案（保留）", False, f"{len(extra)} 個", warn_only=True)

    times = [g["time"] for g in groups if g["time"]]
    total_bytes = sum(m.get("bytes") or 0 for m in manifest)
    stats: dict[str, Any] = {
        "scene": scene, "session": session_name, "profile": profile,
        "source": str(src), "raw_dir": ctx.paths.ws_rel(raw_dir), "same_place": same_place,
        "cameras": cam_ids, "image_size": list(want_wh),
        "n_groups": n_groups, "n_images": len(manifest),
        "n_groups_ok": sum(g["status"] == "ok" for g in groups), "n_groups_retake": len(retakes),
        "n_groups_bad": len(incomplete), "n_images_bad": len(bad_imgs), "n_images_missing": len(missing_imgs),
        "skew_ms": {"mean": float(np.mean(skews)) if skews else None, "max": max(skews) if skews else None,
                    "ok_ratio": skew_ok_ratio},
        "throttled_groups": throttled_g, "duplicates": duplicates,
        "focus_mismatch": focus_mismatch, "calibrated": bool(prof),
        "total_mb": round(total_bytes / 1e6, 2),
        "mean_kb_per_image": round(total_bytes / max(1, len(manifest)) / 1024, 1),
        "pad_bytes_max": max((m.get("pad_bytes") or 0 for m in manifest), default=0),
        "capture_first": min(times) if times else None, "capture_last": max(times) if times else None,
        "session_summary": read_json(summary_path) if summary_path.exists() else None,
        "import": counts, "extra_files_in_raw": [r.as_posix() for r in extra],
        "sha256sums": sums_result, "contact_sheets": [p.name for p in sheets],
    }
    log.info(f"{n_groups} 組 / {len(manifest)} 張：正常 {stats['n_groups_ok']} 組、待重拍 {len(retakes)}、"
             f"有問題 {len(incomplete)}；時間差平均 {stats['skew_ms']['mean'] or 0:.1f} ms、"
             f"最大 {stats['skew_ms']['max']} ms；共 {stats['total_mb']} MB")
    if sheets:
        log.info(f"縮圖總覽：{', '.join(ctx.paths.rel(p) for p in sheets)}")
    return stats


STEP = StepDef("ingest", run, add_arguments=add_arguments, description="匯入與完整性檢查（原 S6）")
