"""sfm：COLMAP Structure-from-Motion，固定標定內參（可選 rig 約束），輸出去畸變模型（說明：docs/steps/sfm.md）。

    gs3d run sfm --scene box_001 [--input-run <preprocess 的 run>] [--dry-run]

GPU：特徵擷取、配對、重建的 BA 預設都先用 GPU（pipeline.colmap.use_gpu: auto），各步只在 GPU 失敗時各自改用 CPU；
COLMAP 的 Ceres 沒有編入 CUDA / cuDSS 時會自行改用 CPU 而不報錯，從 mapper 記錄判斷。
實際情形記在 stats.json 的 gpu_used。

--dry-run：組出所有指令寫到 commands.txt，並以 `colmap <指令> -h` 檢查參數名稱；不執行處理、不更新 latest。

程式來源：
  ① COLMAP 4.2.1（子行程，經 adapters/colmap.py）；NumPy；Python 標準函式庫 json、shutil
  ② 移植自原資料夾 S8/sfm.py 的 main()（2026-12-12，流程、檢查、門檻、CSV 欄位與 stats 鍵不變）；
     adapters/colmap.py（指令、-h 檢查、mapper 記錄）、core/colmap_db.py、core/rig.py、core/colmap_model.py、
     core/plots.py（draw_camera_path）、core/images.py、runtime（StepContext、save_csv、format_cmd）
  ③ 自行撰寫：--dry-run（commands.txt）、rig_configurator 失敗時以新的設定重建指令；
     影像與組改由影像清單 images.csv 取得並存為 input_images.csv（M6a，core/image_table.py；
     沒有清單時依檔名重建，結果同原版）；
     M6b（2026-12-13）：錄影模式（依時間的配對清單 core/rig.py time_pairs、詞彙樹迴路偵測、不使用 rig、
     外參一致性檢查改用 image_table.view_pairs 的影像對）、matcher: auto 依影像數；
     M6d（2026-12-15）：多段錄影時依時間配對只在同一段內、各段註冊張數（session_registration）；
     M6e（2026-12-16）：沒有產生任何模型時的「註冊比例」標為必要條件（required）；
     M9b（2026-12-18）：B0397 的標定比對多傳相機型號與 4 格位置（preprocess stats 的 camera、tiles）；
       4 台時 rig 設定與外參一致性檢查照原本的寫法逐台處理（cam0→cam1/2/3）；
     2026-12-22（PLAN.md 第 5.30 節）：鏡頭移位（check_drift；不用 rig 時才有，只警告）
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.adapters.colmap import (
    SfmCommands,
    check_plan,
    find_colmap,
    gpu_fell_back,
    is_uri,
    mapper_gpu_lines,
    sfm_settings,
    version_from_help,
)
from gs3d_pipeline.config.schema import Gs3dConfig
from gs3d_pipeline.core.colmap_db import db_feature_stats
from gs3d_pipeline.core.colmap_model import model_stats, num_registered_images, read_model
from gs3d_pipeline.core.image_table import (
    IMAGE_TABLE,
    INPUT_TABLE,
    ImageRow,
    by_cam,
    cams_of,
    groups_of,
    is_video,
    save_table,
    sessions_of,
    view_pairs,
)
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_camera_path
from gs3d_pipeline.core.rig import (
    cam_from_ref,
    model_rig_check,
    moved_lenses,
    rig_config_entries,
    rig_drift,
    rot_angle_deg,
    select_rig_profile,
    sequential_pairs,
    time_pairs,
    two_view_rig_check,
)
from gs3d_pipeline.runtime.commands import format_cmd
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import ExternalToolError, InputError
from gs3d_pipeline.runtime.io import read_json, save_csv, write_text_atomic
from gs3d_pipeline.steps._runs import image_table_of
from gs3d_pipeline.steps.base import StepDef

__all__ = ["INPUT_TABLE", "STEP", "run"]     # INPUT_TABLE：用到的影像清單檔名（定義在 core/image_table.py）


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.sfm
    cc = cfg.pipeline.colmap
    assert cfg.scene is not None
    scene = cfg.scene
    log = ctx.log
    run_dir = ctx.run_dir

    up = ctx.upstream("preprocess")
    pre = read_json(up / "stats.json")
    img_dir = up / pre.get("images_dir", "images")
    # 影像清單（M6a）：preprocess 的 images.csv；匯入的原版 run 沒有時依 images/ 重建，結果同原版依檔名分組
    table = image_table_of(up, pre.get("images_dir", "images"))
    save_table(run_dir / INPUT_TABLE, table)          # 給 align 沿上游讀（M6b）
    video = is_video(table)                           # 錄影模式（M6b）：沒有組，依時間配對
    sess_names = sessions_of(table) if video else []  # 錄影的各段（M6d；單段 = 1 個）
    cams = cams_of(table)
    lists = {c: [Path(r.file).name for r in rows] for c, rows in by_cam(table).items()}
    groups = list(groups_of(table))
    n_input = len(table)
    if n_input == 0:
        raise InputError(f"{ctx.paths.rel(img_dir)} 沒有影像")
    if video and any(r.t_s is None for r in table):
        raise InputError(f"{ctx.paths.rel(up / IMAGE_TABLE)} 是錄影模式，但有影像沒有 t_s（時間）")
    kind_text = (f"錄影 {len(sess_names)} 段" if len(sess_names) > 1 else "錄影") if video else f"{len(groups)} 組"
    log.info(f"影像：{ctx.paths.rel(img_dir)}（{kind_text}、相機 {cams}、共 {n_input} 張）")
    # 跨相機的影像對（外參一致性檢查用；照片 = 組，錄影 = 兩台時間差 ≤ baseline_pair_max_dt_ms 的影格）
    pair_max_dt_s = cfg.params.align.baseline_pair_max_dt_ms / 1000.0
    pairs = view_pairs(table, pair_max_dt_s)
    unit = "對" if video else "組"

    colmap = find_colmap(cc.bin, ctx.paths.in_root(cc.bin))
    if colmap is None:
        raise ExternalToolError(f"找不到 COLMAP：{cc.bin}（configs/pipeline.yaml 的 colmap.bin）")

    prof, why = select_rig_profile(ctx.config.get("rig"), scene.profile, cams, pre.get("image_size"),
                                   camera=pre.get("camera"), tiles=pre.get("tiles"))
    if why:
        ctx.warn(why)
    calibrated = prof is not None
    has_extr = calibrated and len(cams) >= 2
    use_rig = P.use_rig
    if use_rig and video:
        log.info("錄影模式：兩台相機沒有硬體同步、相機在移動，不使用 rig 約束（params.sfm.use_rig 不適用）")
        use_rig = False
    if use_rig and not has_extr:
        ctx.warn("params.sfm.use_rig 為 true，但沒有可用的 rig 標定（或只有 1 台相機）→ 不使用 rig")
        use_rig = False
    vt = cc.vocab_tree_path
    vocab: Path | str | None = (vt if is_uri(vt) else ctx.paths.in_root(vt)) if vt else None
    s = sfm_settings(cc, colmap=colmap, scene_type=scene.type, calibrated=calibrated, use_rig=use_rig, vocab_tree=vocab,
                     n_images=n_input)
    intr = f"固定標定內參，設定檔 {scene.profile}" if calibrated else "COLMAP 自行估計內參"
    log.info(f"相機模型：{s.camera_model}（{intr}）；rig 約束：{'使用' if use_rig else '不使用'}")
    pset_txt = json.dumps(s.preset_settings, ensure_ascii=False) if s.preset_settings else "第 1 版設定"
    log.info(f"設定組：{s.preset}（{pset_txt}）；配對 {s.matcher}、重建 {s.kind}")
    if s.use_gpu and not s.feature_gpu:
        log.info(f"設定組 {s.preset} 的特徵選項 COLMAP 的 GPU SIFT 不支援（feature_gpu: false）→ 特徵擷取用 CPU，"
                 "配對與重建照常先用 GPU")
    cam_params = {c: prof["cameras"][c]["params"] for c in cams} if prof is not None else None
    cmds = SfmCommands(s, run_dir, img_dir, cams, cam_params)
    db = cmds.db

    # 參數名稱檢查：本次會用到的每個指令都跑 `colmap <指令> -h`（路徑值只是佔位，只比對 --參數名稱）
    with ctx.stage("COLMAP 參數檢查（-h）"):
        plan = cmds.help_plan()
        bad = check_plan(colmap, plan, run_dir / "logs")
        if not ctx.check("COLMAP 參數名稱", not bad, "全部存在（" + "、".join(plan) + "）" if not bad
                         else "不存在：" + "｜".join(f"{k}：{h}" for k, h in bad.items())):
            raise ExternalToolError("COLMAP 參數名稱不符（見上方；-h 輸出在 logs/help_<指令>.log），"
                                    "請修改 configs/pipeline.yaml 的 colmap")
        help_log = run_dir / "logs" / "help_feature_extractor.log"
        ver = version_from_help(help_log.read_text(encoding="utf-8", errors="replace")) if help_log.exists() else None
        if ver:
            ctx.set_tool_version("colmap", ver)

    for c in cams:                       # 每台相機的影像清單（--image_list_path）
        cmds.image_list(c).write_text("".join(f"cam{c}/{n}\n" for n in lists[c]), encoding="utf-8")
    n_match_pairs = 0
    if s.matcher == "sequential":        # 配對清單（matches_importer）；dry-run 也寫出，方便檢查
        if video:
            mp = time_pairs([(r.file, r.cam, float(r.t_s or 0.0)) for r in table], cc.time_overlap,
                            cc.time_cross_window_s, sessions={r.file: r.session for r in table})
            how = f"同一台前後 {cc.time_overlap} 張、兩台之間 ±{cc.time_cross_window_s:g} 秒"
            if len(sess_names) > 1:
                how += f"；{len(sess_names)} 段錄影，只在同一段內配對（各段之間靠迴路偵測）"
        else:
            mp = sequential_pairs(groups, cams, s.sequential_overlap)
            how = f"前後 {s.sequential_overlap} 組 × 所有相機"
        cmds.match_pairs.write_text("".join(f"{a} {b}\n" for a, b in mp), encoding="utf-8")
        n_match_pairs = len(mp)
        log.info(f"sequential 配對清單：{len(mp)} 對（{how}）"
                 + (f"；再以詞彙樹做迴路偵測（vocab_tree_matcher，{s.vocab_tree}）" if s.vocab_tree is not None else
                    "；沒有詞彙樹（colmap.vocab_tree_path: null），不做迴路偵測"))

    # ---- dry-run：只輸出指令
    if ctx.options.dry_run:
        planned = cmds.planned()
        write_text_atomic(run_dir / "commands.txt", "".join(format_cmd(cmd) + "\n" for _, cmd in planned))
        for name, cmd in planned:
            log.info(f"[dry-run] {name}：{format_cmd(cmd)}")
        log.info(f"dry-run：{len(planned)} 個指令寫在 commands.txt（重建後的路徑以 sparse/0 列出）")
        dry = {"input_run": up.name, "dry_run": True, "commands": [cmd for _, cmd in planned],
               "preset": s.preset, "matcher": s.matcher, "mapper": s.kind, "calibrated": calibrated,
               "use_rig": use_rig, "camera_model": s.camera_model, "colmap": str(colmap)}
        if video:                                     # 錄影模式才加的鍵
            dry.update({"mode": "video", "n_match_pairs": n_match_pairs, "n_view_pairs": len(pairs),
                        "sessions": [{k: v for k, v in d.items() if k != "n_registered"}     # 還沒註冊（M6d）
                                     for d in session_registration(table, set(), sess_names,
                                                                   pre.get("sessions") or [])]})
        return dry

    # ---- 1. 特徵擷取：每台相機各跑一次，同一台相機的影像共用一組內參
    def extract(gpu: bool) -> bool:
        for f in run_dir.glob("database.db*"):
            f.unlink()
        for c in cams:
            if ctx.run_command(cmds.feature_extractor(c, gpu), f"feature_extractor_cam{c}", check=False).code != 0:
                return False
        return True

    # 盡量使用 GPU：每個步驟各自先試 GPU，只有該步驟失敗時才改用 CPU（不影響其他步驟）
    gpu_used = {"feature_extractor": s.feature_gpu, "matcher": s.use_gpu}
    with ctx.stage("特徵擷取"):
        ok = extract(s.feature_gpu)
        if not ok and s.feature_gpu and s.gpu_auto:
            ctx.warn("GPU 特徵擷取失敗 → 只有特徵擷取改用 CPU 重跑（配對仍先用 GPU）")
            gpu_used["feature_extractor"] = False
            ok = extract(False)
        if not ok:
            raise ExternalToolError("feature_extractor 失敗，詳見 logs/feature_extractor_cam*.log")

    # ---- 2. rig 設定
    rig_cfg_path: Path | None = None
    if use_rig and prof is not None:
        with ctx.stage("rig 設定"):
            rig_cfg_path = cmds.rig_config
            rig_cfg_path.write_text(json.dumps(rig_config_entries(prof, cams), indent=2), encoding="utf-8")
            if ctx.run_command(cmds.rig_configurator(), "rig_configurator", check=False).code != 0:
                ctx.warn("rig_configurator 失敗 → 改為不使用 rig")
                use_rig = False
                s = dataclasses.replace(s, use_rig=False)
                cmds = SfmCommands(s, run_dir, img_dir, cams, cam_params)
                ctx.check("rig 設定", False,
                          "rig_configurator 失敗，已改為不使用 rig（詳見 logs/rig_configurator.log）", warn_only=True)

    # ---- 3. 配對
    def match(gpu: bool) -> bool:
        return all(ctx.run_command(cmd, name, check=False).code == 0 for name, cmd in cmds.matchers(gpu))

    with ctx.stage("配對"):
        log.info(f"配對方式：{s.matcher}")
        ok = match(s.use_gpu)
        if not ok and s.use_gpu and s.gpu_auto:
            ctx.warn("GPU 配對失敗 → 配對改用 CPU 重跑")
            gpu_used["matcher"] = False
            ok = match(False)
        if not ok:
            raise ExternalToolError("特徵配對失敗，詳見 logs/matcher.log")
    feat = db_feature_stats(db)
    log.info(f"特徵：每張平均 {feat['keypoints_mean']:.0f} 點（最少 {feat['keypoints_min']}）；"
             f"幾何驗證通過的影像對 {feat['n_verified_pairs']}")

    # ---- 4. 外參一致性檢查（兩視幾何）
    rig_check: dict[str, Any] = {}
    if has_extr and prof is not None and P.rig_check:
        with ctx.stage("外參一致性檢查"):
            rows = two_view_rig_check(db, prof, cams, pairs)
            save_csv(run_dir / "rig_check.csv", rows)
            max_rot, max_dir = P.rig_check_max_rot_deg, P.rig_check_max_dir_deg
            for c in cams[1:]:
                v = [r for r in rows if r["cam"] == c and r["rot_diff_deg"] is not None]
                n_grp = len([r for r in rows if r["cam"] == c])
                if not v:
                    ctx.check(f"外參一致性 cam{cams[0]}→cam{c}", False, f"沒有可用的同{unit}匹配，無法檢查",
                              warn_only=not use_rig)
                    continue
                R_exp, _ = cam_from_ref(prof, cams[0], c)
                st = {"n_groups": len(v), "n_groups_total": n_grp,
                      "rot_deg_median": float(np.median([r["rot_deg"] for r in v])),
                      "rig_yaml_rot_deg": rot_angle_deg(R_exp),
                      "rot_diff_deg_median": float(np.median([r["rot_diff_deg"] for r in v])),
                      "dir_diff_deg_median": float(np.median([r["dir_diff_deg"] for r in v])),
                      "inliers_median": float(np.median([r["n_inliers"] for r in v]))}
                rig_check[f"cam{c}"] = st
                ok = st["rot_diff_deg_median"] <= max_rot and st["dir_diff_deg_median"] <= max_dir
                ctx.check(f"外參一致性 cam{cams[0]}→cam{c}（{'門檻' if use_rig else '只警告：本次不使用 rig'}）", ok,
                          f"{len(v)}/{n_grp} {unit}；拍攝時相對旋轉 {st['rot_deg_median']:.2f}°"
                          f"（rig.yaml {st['rig_yaml_rot_deg']:.2f}°），"
                          f"差異中位數 旋轉 {st['rot_diff_deg_median']:.2f}°（≤ {max_rot}）、"
                          f"平移方向 {st['dir_diff_deg_median']:.2f}°（≤ {max_dir}）"
                          + ("" if ok else " → rig.yaml 外參與拍攝時不符，請重新標定外參"),
                          warn_only=not use_rig)

    # ---- 5. 重建
    sparse = cmds.sparse

    def run_mapper(gpu: bool) -> tuple[int, str]:
        if sparse.exists():
            shutil.rmtree(sparse)
        sparse.mkdir()
        name, cmd = cmds.mapper(gpu)
        return ctx.run_command(cmd, name, check=False).code, name

    with ctx.stage(f"重建（{s.mapper_cmd}）"):
        log.info(f"重建方式：{s.kind}（colmap {s.mapper_cmd}），BA {'先用 GPU' if s.use_gpu else '用 CPU'}")
        code, log_name = run_mapper(s.use_gpu)
        gpu_used["mapper"] = s.use_gpu
        if code != 0 and s.use_gpu and s.gpu_auto:
            ctx.warn(f"GPU 重建失敗 → {s.mapper_cmd} 改用 CPU 重跑")
            gpu_used["mapper"] = False
            code, log_name = run_mapper(False)
        if code != 0:
            raise ExternalToolError(f"{s.mapper_cmd} 失敗，詳見 logs/{log_name}.log")
        # COLMAP 在 Ceres 沒有編入 CUDA 時不會失敗，而是印出警告後改用 CPU：從記錄找出與 GPU / CUDA 有關的行
        gpu_lines = mapper_gpu_lines((run_dir / "logs" / f"{log_name}.log").read_text(encoding="utf-8",
                                                                                         errors="replace"))
        if gpu_used["mapper"] and gpu_fell_back(gpu_lines):
            gpu_used["mapper"] = False
            ctx.warn("COLMAP 記錄顯示 BA 沒有使用 GPU（Ceres 沒有編入 CUDA / cuDSS），實際以 CPU 執行：\n   "
                     + "\n   ".join(gpu_lines[:5]))
    models = [sparse] if (sparse / "images.bin").exists() else []     # 模型直接寫在 sparse/ 的情形
    models += sorted((d for d in sparse.iterdir() if d.is_dir() and d.name.isdigit() and (d / "images.bin").exists()),
                     key=lambda d: int(d.name))
    if not models:
        ctx.check("註冊比例", False, f"{s.mapper_cmd} 沒有產生任何模型（看 logs/{log_name}.log：初始像對、匹配數）",
                  required=True)
        return {"input_run": up.name, "n_input_images": n_input, "n_models": 0, "features": feat,
                "rig_check": {"two_view": rig_check}, "use_rig": use_rig, "calibrated": calibrated}
    sizes = {d.name: num_registered_images(d) for d in models}
    best = max(models, key=lambda d: sizes[d.name])
    log.info(f"模型：{len(models)} 個（各自註冊 {sizes}），採用 {best.relative_to(run_dir).as_posix()}")

    # ---- 6. 文字格式、統計、去畸變
    with ctx.stage("去畸變與轉檔"):
        cmds.raw_txt.mkdir(exist_ok=True)
        ctx.run_command(cmds.to_text(best), "model_converter")
        ctx.run_command(cmds.undistort(best), "image_undistorter")
        cmds.sparse_txt.mkdir(exist_ok=True)
        ctx.run_command(cmds.undistorted_to_text(), "model_converter")

    model = read_model(cmds.raw_txt)
    ms = model_stats(model)
    reg_names = {im.name: im for im in model.images.values()}
    rows_img: list[dict[str, Any]] = []
    for c in cams:
        for n in lists[c]:
            name = f"cam{c}/{n}"
            im = reg_names.get(name)
            rows_img.append({"image": name, "cam": c, "group": Path(n).stem, "registered": im is not None,
                             "n_points3D": int((im.point3D_ids >= 0).sum()) if im is not None else 0})
    save_csv(run_dir / "images.csv", rows_img)
    per_cam = {f"cam{c}": sum(1 for r in rows_img if r["cam"] == c and r["registered"]) for c in cams}
    unreg = [r["image"] for r in rows_img if not r["registered"]]
    obs = [r["n_points3D"] for r in rows_img if r["registered"]]

    model_check = (model_rig_check(model, prof, cams, pairs if video else None)
                   if (has_extr and prof is not None and not use_rig) else {})
    for k, mc in model_check.items():
        log.info(f"重建模型中的外參（{k}，{mc['n_groups']} {unit}，不加 rig）：相對旋轉 {mc['rot_deg_median']:.2f}°"
                 f"（rig.yaml {mc['rig_yaml_rot_deg']:.2f}°），差異中位數 旋轉 {mc['rot_diff_deg_median']:.2f}°、"
                 f"平移方向 {mc['dir_diff_deg_median']:.2f}°，基線長散布 {mc['baseline_spread_pct']:.1f}%")
    drift: list[dict[str, Any]] = []
    if has_extr and prof is not None and not use_rig and P.rig_check:
        drift = rig_drift(model, prof, cams, pairs, {r.file: r.session or "" for r in table})
        if drift:
            save_csv(run_dir / "rig_drift.csv", drift)
        check_drift(ctx, drift, P.rig_drift_max_deg)
    path_img = draw_camera_path(model)
    if path_img is not None:
        imwrite(run_dir / "camera_path.jpg", path_img)
    und_model = read_model(cmds.sparse_txt)
    und_cams = {cid: {"model": cm.model, "width": cm.width, "height": cm.height,
                      "params": [round(float(v), 4) for v in cm.params]} for cid, cm in und_model.cameras.items()}

    # ---- 7. 門檻
    reg_ratio = ms["n_images"] / n_input
    min_reg = P.min_registered_ratio
    max_err = P.max_mean_reproj_px
    ctx.check("註冊比例", reg_ratio >= min_reg,
              f"{ms['n_images']}/{n_input} = {reg_ratio:.1%}（≥ {min_reg:.0%}）；各相機 {per_cam}"
              + (f"；未註冊：{', '.join(unreg[:8])}{' …' if len(unreg) > 8 else ''}" if unreg else ""))
    err = ms["mean_reproj_px"]
    ctx.check("平均重投影誤差", err is not None and err < max_err,
              f"{err:.3f} px（< {max_err} px）；3D 點 {ms['n_points']}、平均軌跡長度 {ms['mean_track_length']:.2f}"
              if err is not None else "沒有 3D 點")
    best_rel = best.relative_to(run_dir).as_posix()
    if P.require_single_model:
        ctx.check("模型數", len(models) == 1,
                  f"{len(models)} 個（需要 1 個）" + ("" if len(models) == 1 else
                                                    f"：拍攝不連續，各模型註冊 {sizes}；只採用最大的 {best_rel}"))

    stats: dict[str, Any] = {
        "input_run": up.name, "images_dir": ctx.paths.ws_rel(img_dir), "cameras": cams, "n_groups": len(groups),
        "n_input_images": n_input, "n_registered": ms["n_images"], "registered_ratio": reg_ratio,
        "registered_per_cam": per_cam, "unregistered": unreg,
        "n_models": len(models), "model_sizes": sizes, "model_used": best.name,
        "n_points3D": ms["n_points"], "mean_track_length": ms["mean_track_length"], "mean_reproj_px": err,
        "points_per_image_median": float(np.median(obs)) if obs else 0.0,
        "calibrated": calibrated, "profile": scene.profile, "camera_model": s.camera_model,
        "use_rig": use_rig, "rig_config": rig_cfg_path.name if rig_cfg_path is not None else None,
        "preset": s.preset, "preset_settings": s.preset_settings,
        "feature_cpu_by_preset": bool(s.use_gpu and not s.feature_gpu),
        "matcher": s.matcher, "mapper": s.kind, "gpu_used": gpu_used, "mapper_gpu_log": gpu_lines[:20],
        "features": feat,
        "rig_check": {"two_view": rig_check, "model": model_check},
        "undistorted_dir": "undistorted", "undistorted_cameras": und_cams, "sparse_txt": "sparse_txt",
        "colmap": str(colmap)}
    if drift:                                         # 不用 rig 時才加的鍵（第 5.30 節）
        stats["rig_drift"] = drift
    if video:                                         # 錄影模式才加的鍵（照片模式 stats 與原版相同）
        stats.update({"mode": "video", "n_view_pairs": len(pairs), "n_match_pairs": n_match_pairs,
                      "vocab_tree": str(s.vocab_tree or ""),
                      "sessions": session_registration(table, set(reg_names), sess_names,
                                                       pre.get("sessions") or [])})
        if len(sess_names) > 1:
            log.info("各段註冊：" + "、".join(f"{d['session']} {d['n_registered']}/{d['n_images']}"
                                          for d in stats["sessions"]))
    log.info("GPU 使用：" + "、".join(f"{k} {'GPU' if v else 'CPU'}" for k, v in gpu_used.items())
             + (f"（mapper 記錄中與 GPU 有關的行見 stats.json 的 mapper_gpu_log，共 {len(gpu_lines)} 行）"
                if gpu_lines else ""))
    err_txt = f"{err:.3f}" if err is not None else "-"
    log.info(f"註冊 {ms['n_images']}/{n_input}、3D 點 {ms['n_points']}、平均重投影誤差 {err_txt} px → "
             f"{ctx.paths.rel(cmds.undistorted)}（train）、{ctx.paths.rel(cmds.sparse_txt)}（align）")
    return stats


def check_drift(ctx: StepContext, drift: Sequence[Mapping[str, Any]], max_deg: float) -> None:
    """「鏡頭移位」檢查（只警告）：每一段錄影、每一顆鏡頭的角度和標定差多少（PLAN.md 第 5.30 節）。"""
    if not drift:
        return
    for r in drift:
        ctx.log.info(f"鏡頭角度（{r['session'] or '全部'} cam{r['cam']}）：和 rig.yaml 差 {r['offset_deg']:.2f}°，"
                     f"各組散布 {r['spread_deg']:.2f}°（{r['n']} 組，另有 {r['n_outlier']} 組算錯不計）")
    moved = moved_lenses(drift, max_deg)
    worst: dict[int, Mapping[str, Any]] = {}
    for r in moved:
        if r["cam"] not in worst or r["offset_deg"] > worst[r["cam"]]["offset_deg"]:
            worst[r["cam"]] = r
    if moved:
        detail = ("、".join(f"cam{c} 最多偏 {r['offset_deg']:.1f}°（{r['session'] or '全部'}）"
                           for c, r in sorted(worst.items()))
                  + f"，上限 {max_deg:g}°。鏡頭可能鬆動或被碰到：請鎖緊並重新標定；"
                    "這次的重建不使用鏡頭之間的角度，不受影響（rig_drift.csv）")
    else:
        top = max(drift, key=lambda r: r["offset_deg"])
        detail = f"和標定最多差 {top['offset_deg']:.2f}°（cam{top['cam']} {top['session']}；上限 {max_deg:g}°）"
    ctx.check("鏡頭移位", not moved, detail, warn_only=True)


def session_registration(table: Sequence[ImageRow], registered: set[str], sess_names: Sequence[str],
                         pre_sessions: Sequence[Any] = ()) -> list[dict[str, Any]]:
    """錄影各段的影像數與註冊張數（M6d，只列出）；沒有 session 欄的清單（單段）session 為空字串。

    pre_sessions = preprocess stats 的 sessions：有該段的 offset_s 就帶過去（align、train 用它切整段留出）。
    """
    offset = {str(d.get("session") or ""): float(d["offset_s"]) for d in pre_sessions
              if isinstance(d, dict) and d.get("offset_s") is not None}
    out = []
    for name in sess_names:
        files = [r.file for r in table if (r.session or "") == name]
        d: dict[str, Any] = {"session": name, "n_images": len(files),
                             "n_registered": sum(f in registered for f in files)}
        if name in offset:
            d["offset_s"] = offset[name]
        out.append(d)
    return out


STEP = StepDef("sfm", run, description="COLMAP 位姿估計（原 S8）", supports_dry_run=True)
