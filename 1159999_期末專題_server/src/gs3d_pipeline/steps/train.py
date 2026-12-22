"""train：3DGS 訓練（gsplat simple_trainer.py），輸出公尺座標的 point_cloud.ply（說明：docs/steps/train.md）。

    gs3d run train --scene box_001 [--input-run <align 的 run>] [--dry-run] [--force-latest]

GPU：gsplat 的訓練與評估只能在 CUDA GPU 上執行（沒有 CPU 版），沒有 GPU 時結束碼 1。
參數名稱檢查（2026-12-12 使用者決定）：dry-run 與正式訓練前都執行 `simple_trainer.py <策略> --help`，
指令中的 `--參數` 不存在時停止（結束碼 1）。
--dry-run：組出指令寫到 commands.txt 並檢查參數名稱；不訓練、不需要 GPU、不更新 latest。

程式來源：
  ① gsplat v1.5.3 examples/simple_trainer.py（子行程，經 adapters/gsplat.py）；NumPy
     方法：3DGS（Kerbl et al., ACM TOG 2023）、gsplat（Ye et al., JMLR 2025）
  ② 移植自原資料夾 S10/train.py 的 main()（2026-12-12，流程、檢查、門檻與 stats 鍵不變；
     stats 的 dataset_dir 改成相對於工作區）；
     adapters/gsplat.py（指令、--help 檢查、記錄解析、輸出檔、checkpoint 轉 PLY、縮小影像）、core/gpu.py、
     core/gs_ply.py、core/colmap_model.py、core/plots.py（draw_val_compare、draw_gaussians）、core/images.py、
     steps/_runs.py（board_outline_of_run；crop_of、describe_crop：crop: auto，M6c）、
     runtime（StepContext、link_or_copy、format_cmd）
  ③ 自行撰寫：--dry-run（commands.txt）、--help 參數名稱檢查的登記、進度寫入 status.json；
     M6c（2026-12-13）：crop: auto 在訓練前由 align run 計算，stats.json 記 crop、crop_auto；
     M6b（2026-12-13）：測試清單 test_views.txt（兩種模式都寫）；錄影模式的整段留出（core/holdout.py：
     另建重新命名的 dataset/，--test-every 依排列）；步數依訓練影像數放大；訓練時間可設為只警告；
     M6d（2026-12-15）：多段錄影每段各自整段留出（session_windows；位移來自 align stats 的 sessions）；
     M6e（2026-12-16）：「gsplat 結束碼與 PLY」「座標未正規化」標為必要條件（required）；
     M7b（2026-12-16）：crop_of 傳入場景 type（room 用教室的自動裁切框）；
     M7c（2026-12-16）：場景檔有 train_preset 時 log 與 stats 記錄設定組的來源（preset_source）；
     2026-12-22（PLAN.md 第 5.30 節）：拉長的訓練中途存檔與評估（progress_eval）、模型壞掉時自動停止
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.adapters.gsplat import (
    GsplatOutputs,
    TrainHealth,
    TrainLogInfo,
    auto_steps_scaler,
    check_help,
    checkpoint_to_ply,
    git_commit,
    gpu_memory_ratio,
    mid_steps,
    parse_line,
    plan_training,
    prepare_downscaled,
    preset_scaler,
    step_of,
    world_not_normalized,
)
from gs3d_pipeline.config.schema import Gs3dConfig, VideoHoldoutParams
from gs3d_pipeline.core.colmap_model import Model, read_model, read_model_bin, write_model_bin
from gs3d_pipeline.core.gpu import gpu_info
from gs3d_pipeline.core.gs_ply import read_ply
from gs3d_pipeline.core.holdout import Layout, holdout_name, holdout_windows, interleave, split_by_time, subset_model
from gs3d_pipeline.core.image_table import INPUT_TABLE, ImageRow, is_video, read_table
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.core.plots import draw_gaussians, draw_val_compare
from gs3d_pipeline.core.render import render_mode_from
from gs3d_pipeline.core.views import every_nth_names, flat_name
from gs3d_pipeline.runtime.commands import format_cmd
from gs3d_pipeline.runtime.context import StepContext
from gs3d_pipeline.runtime.errors import ExternalToolError, InputError
from gs3d_pipeline.runtime.io import link_or_copy, read_json, write_text_atomic
from gs3d_pipeline.runtime.run import is_imported
from gs3d_pipeline.steps._runs import TEST_VIEWS, board_outline_of_run, crop_of, describe_crop
from gs3d_pipeline.steps.base import StepDef

STATUS_EVERY_S = 5.0                   # 進度寫入 status.json 的間隔（終端機仍每 progress_every_s 秒一行）
MEMORY_WARN_RATIO = 0.8                # 顯示卡記憶體用到這個比例時提醒（每 progress_every_s 秒查一次）


# ---------------------------------------------------------------- 錄影的整段留出（M6b）
def session_offsets(stats: Mapping[str, Any]) -> dict[str, float]:
    """上游 stats 的 sessions（M6d：preprocess 算、sfm 與 align 往下傳）→ {session: 位移秒}；沒有時空的。"""
    out: dict[str, float] = {}
    for d in stats.get("sessions") or []:
        if isinstance(d, Mapping) and d.get("offset_s") is not None:
            out[str(d.get("session") or "")] = float(d["offset_s"])
    return out


def session_windows(imgs: Sequence[tuple[str, float]], session_of: Mapping[str, str],
                    offsets: Mapping[str, float], HP: VideoHoldoutParams) -> tuple[list[tuple[float, float]],
                                                                                 list[dict[str, Any]]]:
    """各段各自的測試時段（M6d）：第 k 段從該段的開始（位移 offsets[k]）起算 offset_s，測試段不跨段。

    位移來自上游 stats 的 sessions（preprocess 合併時算的）；沒有記錄時：只有一段 → 0（同 M6d 之前），
    多段 → 該段最早影格的時間。單段時結果與 M6d 之前相同（從 0 起算、到全部影格的最後時間）。
    """
    by: dict[str, list[float]] = {}
    for name, t in imgs:
        by.setdefault(session_of.get(name, ""), []).append(t)
    names = sorted(by, key=lambda k: min(by[k]))
    windows: list[tuple[float, float]] = []
    per: list[dict[str, Any]] = []
    for k in names:
        base = float(offsets.get(k, 0.0 if len(names) == 1 else min(by[k])))
        t_end = max(by[k])
        w = [(base + a, base + b) for a, b in holdout_windows(t_end - base, HP.every_s, HP.length_s, HP.offset_s)]
        windows += w
        per.append({"session": k, "start_s": round(base, 3), "end_s": round(t_end, 3), "n_windows": len(w)})
    return windows, per


def plan_holdout(ctx: StepContext, aligned: Model, table: Sequence[ImageRow], HP: VideoHoldoutParams,
                 offsets: Mapping[str, float] | None = None) -> tuple[Layout | None, dict[str, Any]]:
    """依 t_s 切出測試段並排列（core/holdout.py）；沒有測試段或訓練影格時回傳 (None, 紀錄) 並警告。

    多段錄影（M6d）：每段各自切（session_windows）；offsets = 各段的位移（秒）。
    """
    t = {r.file: r.t_s for r in table}
    imgs = [(im.name, float(ts)) for im in aligned.images.values() if (ts := t.get(im.name)) is not None]
    info: dict[str, Any] = {"every_s": HP.every_s, "length_s": HP.length_s, "offset_s": HP.offset_s,
                            "guard_s": HP.guard_s, "n_images": len(aligned.images),
                            "n_no_time": len(aligned.images) - len(imgs), "applied": False}
    t_end = max((x[1] for x in imgs), default=0.0)
    windows, per_session = session_windows(imgs, {r.file: r.session or "" for r in table}, offsets or {}, HP)
    if len(per_session) > 1:
        info["sessions"] = per_session
    sp = split_by_time(imgs, windows, HP.guard_s)
    info.update({"n_windows": len(windows), "duration_s": t_end, "n_test_in_windows": len(sp.test),
                 "n_guard": len(sp.guard), "n_train": len(sp.train)})
    if not sp.test or not sp.train:
        ctx.warn(f"錄影 {t_end:.1f} 秒：測試段 {len(windows)} 段、測試影格 {len(sp.test)}、訓練影格 {len(sp.train)}，"
                 f"無法整段留出 → 改回每 test_every 張取 1 張")
        return None, info
    lay = interleave(sp.test, sp.train)
    info.update({"applied": True, "n_test": len(lay.test), "n_dropped": len(lay.dropped),
                 "dropped": lay.dropped, "test_every": lay.test_every,
                 "windows": [[round(a, 3), round(b, 3)] for a, b in windows]})
    ctx.log.info(f"整段留出：錄影 {t_end:.1f} 秒，第 {HP.offset_s:g} 秒起每 {HP.every_s:g} 秒取 {HP.length_s:g} 秒，"
                 f"共 {len(windows)} 段；測試 {len(lay.test)} 張、訓練 {len(sp.train)} 張、"
                 f"測試段前後 {HP.guard_s:g} 秒不用 {len(sp.guard)} 張"
                 + (f"、排列時挑掉測試影格 {len(lay.dropped)} 張" if lay.dropped else "")
                 + (f"、沒有時間的影像 {info['n_no_time']} 張不用" if info["n_no_time"] else "")
                 + ("；各段各自切：" + "、".join(f"{d['session']}（{d['start_s']:.1f}–{d['end_s']:.1f} 秒，"
                                                f"{d['n_windows']} 段）" for d in per_session)
                    if len(per_session) > 1 else ""))
    return lay, info


def build_holdout_dataset(src: Path, dst: Path, order: Sequence[str], allow_link: bool) -> None:
    """align 的 dataset/ → 本 run 的 dataset/：依 order 重新命名（硬連結），模型只留這些影像（images.bin 用新名）。"""
    rename = {flat_name(n): holdout_name(i, n) for i, n in enumerate(order)}
    for old, new in rename.items():
        link_or_copy(src / "images" / old, dst / "images" / new, allow_link=allow_link)
    write_model_bin(subset_model(read_model_bin(src / "sparse" / "0"), rename), dst / "sparse" / "0")


def run(ctx: StepContext, cfg: Gs3dConfig, args: argparse.Namespace) -> dict[str, Any]:
    P = cfg.params.train
    tc = cfg.pipeline.trainer
    log = ctx.log
    run_dir = ctx.run_dir
    dry = ctx.options.dry_run

    # ---- 1. 輸入
    up = ctx.upstream("align")
    s9 = read_json(up / "stats.json")
    # 裁切框只用在訓練後的統計與檢查圖；crop: auto 在訓練前先算，算不出來時不浪費訓練時間（M6c）
    crop, crop_info = crop_of(ctx.config["scene"]["crop"], up, cfg.params.crop_auto,
                              str(ctx.config["scene"].get("type", "object")))          # 教室另一種做法（M7b）
    if crop_info["source"] == "auto":
        log.info(describe_crop(crop, crop_info))
    ds = up / s9.get("dataset_dir", "dataset")
    missing = [f for f in ("sparse/0/cameras.bin", "sparse/0/images.bin", "sparse/0/points3D.bin")
               if not (ds / f).exists()]
    if missing or not (ds / "images").is_dir():
        raise InputError(f"align 的 dataset 不完整（{ctx.paths.rel(ds)}）：缺 {missing or ['images/']}")
    images = sorted(p for p in (ds / "images").iterdir() if p.is_file())
    test_every = tc.test_every
    n_val = len(range(0, len(images), test_every))
    aligned = read_model(up / s9.get("sparse_aligned", "sparse_aligned"))
    test_list = every_nth_names(aligned, test_every)      # 照片模式：同 gsplat 的每 test_every 張取 1 張
    holdout: dict[str, Any] | None = None
    table = read_table(up / INPUT_TABLE) if (up / INPUT_TABLE).exists() else []
    if is_video(table):
        # 錄影模式（M6b）：整段留出；train 另建 dataset/（重新命名），gsplat 的切分剛好是整段留出
        lay, holdout = plan_holdout(ctx, aligned, table, P.video_holdout, session_offsets(s9))
        if lay is not None:
            ds_h = run_dir / "dataset"
            build_holdout_dataset(ds, ds_h, lay.order, allow_link=not is_imported(up))
            # 清單依攤平後的檔名排序（同照片模式、data_contracts 第 16 節）
            ds, test_every, test_list = ds_h, lay.test_every, sorted(lay.test, key=flat_name)
            images = sorted(p for p in (ds / "images").iterdir() if p.is_file())
            n_val = len(lay.test)
    write_text_atomic(run_dir / TEST_VIEWS, "".join(f"{n}\n" for n in test_list))
    log.info(f"資料：{ctx.paths.rel(ds)}，{len(images)} 張（訓練 {len(images) - n_val}、測試 {n_val}，"
             + (f"整段留出，--test-every {test_every}）" if holdout and holdout.get("applied")
                else f"每 {test_every} 張取 1 張）") + f"；測試清單 {TEST_VIEWS}")

    # ---- 2. GPU 與 gsplat
    gpu: dict[str, Any] = {}
    if not dry:
        gpu = gpu_info()
        if not gpu.get("cuda"):
            raise ExternalToolError(f"沒有可用的 CUDA GPU（{gpu.get('error')}）；"
                                    "gsplat 只能在 GPU 上訓練，沒有 CPU 備案")
        log.info(f"GPU：{gpu['name']}（{gpu['memory_gb']} GB，compute {gpu['capability']}），"
                 f"PyTorch {gpu['torch']}（CUDA {gpu['torch_cuda']}）")
    gsplat_dir = ctx.paths.in_root(tc.gsplat_dir)
    commit = git_commit(gsplat_dir)
    if commit:
        ctx.set_tool_version("gsplat", commit)
    log.info(f"gsplat：{gsplat_dir}（commit {commit or '未知'}）")

    # ---- 3. 資料與指令
    factor = tc.data_factor
    data_dir = ds
    if factor > 1:
        data_dir = run_dir / "data"
        if dry:
            log.info(f"dry-run：data_factor {factor} 的縮小影像不產生（指令中的路徑照實際執行時列出）")
        else:
            with ctx.stage(f"縮小影像 1/{factor}"):
                prepare_downscaled(ds, data_dir, factor, allow_link=not is_imported(up))
            log.info(f"data_factor {factor}：縮小的影像在 {ctx.paths.rel(data_dir)}/images_{factor}/")
    py = cfg.pipeline.python
    python = sys.executable if py in (None, "python") else str(ctx.paths.in_root(py))
    # 步數（M6b）：總步數 = max(max_steps × 設定組倍率, steps_per_image × 訓練影像數)，上限 max_steps_scaler
    n_train = len(images) - n_val
    base_scaler = preset_scaler(tc)
    scaler = auto_steps_scaler(tc.max_steps, base_scaler, P.steps_per_image, n_train, P.max_steps_scaler)
    if scaler != base_scaler:
        need = P.steps_per_image * n_train
        log.info(f"步數依影像數放大：{P.steps_per_image} × 訓練 {n_train} 張 = {need} 步 → --steps-scaler {scaler:g}"
                 f"（上限 {P.max_steps_scaler:g}；增密排程跟著縮放）"
                 + ("；已達上限" if scaler < need / tc.max_steps else ""))
    # 中途存檔與評估（PLAN.md 第 5.30 節）：只用在依影像數拉長的訓練，box_001 的指令不變
    mid = mid_steps(tc.max_steps, P.mid_evals) if scaler != base_scaler else []
    plan = plan_training(tc, python=python, gsplat_dir=gsplat_dir, data_dir=data_dir,
                         result_dir=run_dir / "gsplat", steps_scaler=None if scaler == base_scaler else scaler,
                         test_every=None if test_every == tc.test_every else test_every, mid=mid)
    if mid:
        log.info("中途存檔與評估：第 " + "、".join(str(int(s * scaler)) for s in mid) + " 步"
                 "（中斷時保留最後一次的模型；gsplat 不能從中途接續訓練）")
    if not plan.script.exists():
        raise ExternalToolError(f"找不到 {plan.script}（configs/pipeline.yaml 的 trainer.gsplat_dir）")
    if plan.normalizes_world:
        ctx.warn("指令中沒有 --no-normalize-world-space：gsplat 會正規化座標，"
                 "PLY 不會在 align 的公尺座標（下方檢查會失敗）")

    # ---- 4. 參數名稱檢查（--help；2026-12-12 使用者決定）
    with ctx.stage("gsplat 參數檢查（--help）"):
        bad, hint = check_help(plan, run_dir / "logs")
        n_opts = sum(1 for a in plan.cmd if a.startswith("--"))
        if not ctx.check("gsplat 參數名稱", not bad,
                         f"全部存在（{n_opts} 個；simple_trainer.py {plan.strategy} --help）" if not bad
                         else "不存在：" + hint):
            raise ExternalToolError("gsplat 參數名稱不符（見上方；--help 輸出在 logs/help_simple_trainer.log），"
                                    "請修改 configs/pipeline.yaml 的 trainer")

    scaled = f" = {plan.max_steps} × {plan.steps_scaler:g}" if plan.steps_scaler != 1.0 else ""
    p_txt = f"、額外參數 {' '.join(plan.preset_args)}" if plan.preset_args else ""
    # 場景檔的設定組（M7c；生效的設定組已由 config/loader.py 放進 pipeline.trainer.preset）
    scene_preset = cfg.scene.train_preset if cfg.scene is not None else None
    preset_source = None if scene_preset is None else ("scene" if plan.preset == scene_preset else "--set")
    if preset_source == "scene":
        log.info(f"設定組 {plan.preset} 來自場景檔的 train_preset")
    elif preset_source == "--set":
        log.info(f"場景檔的 train_preset {scene_preset} 被 --set pipeline.trainer.preset 蓋過，用 {plan.preset}")
    if dry:
        write_text_atomic(run_dir / "commands.txt", format_cmd(plan.cmd) + "\n")
        log.info(f"[dry-run] gsplat_train：{format_cmd(plan.cmd)}")
        log.info(f"dry-run：設定組 {plan.preset}（{plan.strategy} 策略、{plan.eff_steps} 步{scaled}{p_txt}）、"
                 f"data_factor {factor}；指令寫在 commands.txt")
        dry_out: dict[str, Any] = {"input_run": up.name, "dry_run": True, "command": plan.cmd, "preset": plan.preset,
                                   "strategy": plan.strategy, "max_steps_effective": plan.eff_steps,
                                   "data_factor": factor, "test_every": test_every}
        if holdout is not None:
            dry_out["holdout"] = holdout
        if preset_source is not None:
            dry_out["preset_source"] = preset_source
        return dry_out

    # ---- 5. 訓練（GPU）
    every = P.progress_every_s
    info = TrainLogInfo()
    health = TrainHealth(plan.eff_steps)
    last_log = last_status = time.monotonic()
    memory_warned = False

    def on_line(line: str) -> None:
        nonlocal last_log, last_status, memory_warned
        kind = parse_line(line, info)
        health.n_init = info.n_init
        problem = health.feed(line)
        if problem is not None:
            level, text = problem
            if level == "stop" and P.abort_when_broken:       # 往外丟時 run_command 會先結束 gsplat
                raise ExternalToolError(f"訓練中止：{text}。請換設定組（pipeline.trainer.preset，例：bilagrid_aa）"
                                        "再訓練；詳見 logs/gsplat_train.log")
            ctx.warn(text)
        if kind == "progress" and info.progress is not None:
            i, n, used, left = info.progress
            now = time.monotonic()
            if now - last_status >= STATUS_EVERY_S:
                last_status = now
                ctx.progress(i / max(n, 1), f"訓練 {i}/{n}，已 {used}，預估剩 {left}")
            if now - last_log >= every:
                last_log = now
                log.info(f"   訓練 {i}/{n}（{i / max(n, 1):.0%}），已 {used}，預估剩 {left}")
                used_ratio = None if memory_warned else gpu_memory_ratio()
                if used_ratio is not None and used_ratio > MEMORY_WARN_RATIO:
                    memory_warned = True                      # 只提醒一次
                    ctx.warn(f"第 {i} 步時顯示卡記憶體已用 {used_ratio:.0%}（含其他程式）：用完時訓練會中斷")
        elif kind == "scene_scale":
            log.info(f"   gsplat scene_scale = {info.scene_scale:.4f}（未正規化時單位 = 公尺）")
        elif kind == "n_init":
            log.info(f"   初始高斯數 {info.n_init}（= align 的稀疏點）")
        elif kind == "parser":
            log.info(f"   {line.strip()}")

    log.info(f"開始訓練：設定組 {plan.preset}（{plan.strategy} 策略、{plan.eff_steps} 步{scaled}{p_txt}）、"
             f"data_factor {factor}；每 {every:.0f} 秒顯示進度，完整輸出在 logs/gsplat_train.log")
    with ctx.stage("gsplat 訓練"):
        t0 = time.monotonic()
        code = ctx.run_command(plan.cmd, "gsplat_train", check=False, on_line=on_line,
                               env={"PYTHONUNBUFFERED": "1"}).code
        wall_s = time.monotonic() - t0

    # ---- 6. 結果（gsplat 的檔名用「實際步數 − 1」）
    out = GsplatOutputs(plan.result_dir, plan.last_step)
    ply_out = run_dir / "point_cloud.ply"
    plys, ckpts = out.plys(), out.ckpts()
    if mid and plys and step_of(plys[-1]) != plan.last_step:     # 沒有跑完：用最後一次中途存檔的模型
        out = GsplatOutputs(plan.result_dir, step_of(plys[-1]))
        ctx.warn(f"訓練沒有跑完（結束碼 {code}）：可用的模型是第 {out.last + 1} 步（共 {plan.eff_steps} 步）。"
                 f"看過品質後要採用時：gs3d runs adopt --scene {ctx.scene} --step train {run_dir.name}")
    ply_from = None
    if plys:
        link_or_copy(plys[-1], ply_out)
        ply_from = plys[-1].relative_to(run_dir).as_posix()
    elif ckpts:
        ctx.warn(f"gsplat 沒有輸出 PLY，改由 checkpoint 轉出：{ckpts[-1].relative_to(run_dir).as_posix()}")
        checkpoint_to_ply(ckpts[-1], ply_out)
        ply_from = ckpts[-1].relative_to(run_dir).as_posix()
    if ply_from is None:
        raise ExternalToolError(f"gsplat 失敗（結束碼 {code}），沒有 PLY 也沒有 checkpoint；"
                                f"詳見 {ctx.paths.rel(run_dir / 'logs' / 'gsplat_train.log')}")
    if tc.keep_last_ckpt_only and len(ckpts) > 1:
        for c in ckpts[:-1]:
            c.unlink()
        log.info(f"刪除較早的 checkpoint {len(ckpts) - 1} 個（trainer.keep_last_ckpt_only）")

    evals = out.progress_evals() if mid else []
    if mid:
        n_old = out.drop_intermediate()
        log.info(f"刪除中途的模型與對照圖 {n_old} 個（每次評估的數字記在 stats 的 progress_eval）")
        for e in evals:
            quality = "、".join(f"{k.upper()} {e[k]:.4g}" for k in ("psnr", "ssim", "lpips") if e[k] is not None)
            log.info(f"   第 {e['step']} 步：{quality}、{e['num_GS']} 顆高斯")

    ctx.check("gsplat 結束碼與 PLY", code == 0,
              f"結束碼 {code}，PLY 來源 {ply_from}" + ("" if code == 0 else "（非 0：見 logs/gsplat_train.log）"),
              required=True)
    cfg_txt = out.cfg_text()
    not_norm = world_not_normalized(cfg_txt)
    ctx.check("座標未正規化", not_norm, "gsplat cfg.yml：normalize_world_space = false（高斯在 align 的公尺座標）"
              if not_norm else "cfg.yml 不是 normalize_world_space: false（或沒有 cfg.yml），PLY 不在公尺座標",
              required=True)
    rmode = render_mode_from(None, cfg_txt)          # 光柵化模式：cleanup / export / 網頁都用同樣的模式渲染
    log.info(f"光柵化模式：{rmode}（gsplat cfg.yml 的 antialiased；cleanup / export / 網頁依此渲染）")
    if info.not_pinhole:
        ctx.check("相機模型", False, "gsplat 回報相機不是 PINHOLE（sfm 去畸變應輸出 PINHOLE）", warn_only=True)

    val, trn = out.val_stats(), out.train_stats()
    psnr, ssim, lpips = val.get("psnr"), val.get("ssim"), val.get("lpips")
    train_s = float(trn.get("ellipse_time", wall_s))
    ctx.check("測試視角 PSNR", psnr is not None and psnr >= P.psnr_min,
              f"{psnr:.2f} dB（≥ {P.psnr_min} dB；{n_val} 張測試影像）" if psnr is not None
              else "沒有評估結果（stats/val_step*.json）")
    ctx.check("測試視角 SSIM", ssim is not None and ssim >= P.ssim_min,
              f"{ssim:.4f}（≥ {P.ssim_min}）" if ssim is not None else "沒有評估結果")
    ctx.check("測試視角 LPIPS", lpips is not None and lpips <= P.lpips_max,
              f"{lpips:.4f}（≤ {P.lpips_max}，AlexNet）" if lpips is not None else "沒有評估結果")
    ctx.check("訓練時間", train_s / 60 <= P.max_minutes,
              f"{train_s / 60:.1f} 分鐘（≤ {P.max_minutes} 分鐘；含載入與評估的總時間 {wall_s / 60:.1f} 分鐘）"
              + ("（只警告：train.max_minutes_warn_only）" if P.max_minutes_warn_only else ""),
              warn_only=P.max_minutes_warn_only)
    if val.get("cc_psnr") is not None:
        log.info(f"顏色校正後（雙邊網格，只列出）：PSNR {val['cc_psnr']:.2f} dB、"
                 f"SSIM {val.get('cc_ssim', float('nan')):.4f}、LPIPS {val.get('cc_lpips', float('nan')):.4f}")

    # ---- 7. PLY 統計與座標檢查
    with ctx.stage("PLY 統計與檢查圖"):
        g = read_ply(ply_out)
        alpha, axis = g.alpha(), g.axis_lengths().max(1)
        p1, p99 = np.percentile(g.means, 1, axis=0), np.percentile(g.means, 99, axis=0)
        pts = np.array([p.xyz for p in aligned.points.values()])
        lo, hi = np.percentile(pts, 1, axis=0), np.percentile(pts, 99, axis=0)
        ext = 0.25 * (hi - lo)
        in_sparse = float(np.mean(np.all((g.means >= lo - ext) & (g.means <= hi + ext), 1)))
        cmin, cmax = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
        in_crop = float(np.mean(np.all((g.means >= cmin) & (g.means <= cmax), 1)))
        min_ratio = P.coord_check_min_ratio
        ctx.check("高斯在 S9 座標範圍內", in_sparse >= min_ratio,
                  f"{in_sparse:.1%} 的高斯中心在 S9 稀疏點範圍內（≥ {min_ratio:.0%}；範圍 = 1–99 百分位外擴 25%）",
                  warn_only=True)
        log.info(f"PLY：{len(g)} 顆高斯，{ply_out.stat().st_size / 1e6:.1f} MB；"
                 f"不透明度 > 0.5 的 {np.mean(alpha > 0.5):.1%}；"
                 f"最大軸長中位數 {np.median(axis) * 1000:.2f} mm、99 百分位 {np.percentile(axis, 99) * 1000:.1f} mm；"
                 f"中心 1–99 百分位 x {p1[0]:.2f}–{p99[0]:.2f}、y {p1[1]:.2f}–{p99[1]:.2f}、"
                 f"z {p1[2]:.2f}–{p99[2]:.2f} m"
                 f"；在 cleanup 裁切範圍內 {in_crop:.1%}")

        cmp_img, n_cmp = draw_val_compare(out.val_renders())
        if cmp_img is not None:
            imwrite(run_dir / "val_compare.jpg", cmp_img)
        outline_w = board_outline_of_run(ctx.config["board"], up)      # ChArUco 對齊時的板子外框（否則 None）
        sel = np.flatnonzero(alpha > 0.5)
        if len(sel) > 400000:
            sel = np.random.default_rng(0).choice(sel, 400000, replace=False)
        if len(sel):
            imwrite(run_dir / "gaussians_check.jpg", draw_gaussians(g.means[sel], g.rgb()[sel], outline_w, crop))

    stats: dict[str, Any] = {
        "input_run": up.name, "dataset_dir": ctx.paths.ws_rel(data_dir), "n_images": len(images),
        "n_train": len(images) - n_val, "n_val": n_val, "test_every": test_every,
        "preset": plan.preset, "preset_args": plan.preset_args, "steps_scaler": plan.steps_scaler,
        "max_steps_effective": plan.eff_steps, "strategy": plan.strategy, "max_steps": plan.max_steps,
        "data_factor": factor, "rasterize_mode": rmode,
        "psnr": psnr, "ssim": ssim, "lpips": lpips, "cc_psnr": val.get("cc_psnr"), "cc_ssim": val.get("cc_ssim"),
        "cc_lpips": val.get("cc_lpips"), "num_gaussians": len(g), "num_gaussians_gsplat": val.get("num_GS"),
        "n_init_gaussians": info.n_init, "scene_scale": info.scene_scale,
        "train_minutes": train_s / 60, "wall_minutes": wall_s / 60, "peak_gpu_mem_gb": trn.get("mem"),
        "render_s_per_image": val.get("ellipse_time"), "ply": "point_cloud.ply", "ply_from": ply_from,
        "ply_mb": ply_out.stat().st_size / 1e6, "opacity_gt_0p5_ratio": float(np.mean(alpha > 0.5)),
        "axis_max_median_m": float(np.median(axis)), "axis_max_p99_m": float(np.percentile(axis, 99)),
        "means_p1_m": p1, "means_p99_m": p99, "in_sparse_bounds_ratio": in_sparse, "in_crop_ratio": in_crop,
        "normalize_world_space": not not_norm, "val_compare_images": n_cmp,
        "gpu": gpu, "gpu_used": {"train": True, "eval": True}, "gsplat_dir": str(gsplat_dir),
        "gsplat_commit": commit, "command": plan.cmd, "gsplat_exit_code": code}
    if crop_info["source"] == "auto":                    # 手填方框時不加鍵（stats 與原版相同）
        stats.update({"crop": crop, "crop_auto": crop_info})
    if holdout is not None:                              # 錄影模式才加的鍵（M6b）
        stats.update({"mode": "video", "holdout": holdout})
    if scaler != base_scaler:
        stats["steps_auto"] = {"steps_per_image": P.steps_per_image, "n_train": n_train,
                               "max_steps_scaler": P.max_steps_scaler, "preset_scaler": base_scaler}
    if evals:                                            # 有中途評估時才加（第 5.30 節）；最後一筆 = 最終的品質
        stats["progress_eval"] = evals
    stats["test_views"] = TEST_VIEWS
    if preset_source is not None:                        # 場景檔有 train_preset 時才加（M7c）
        stats["preset_source"] = preset_source
    log.info(f"GPU 使用：gsplat 訓練 / 評估 GPU（{gpu['name']}），記憶體峰值 "
             + (f"{trn['mem']:.1f} GB" if trn.get("mem") is not None else "未知"))
    log.info(f"輸出：{ctx.paths.rel(ply_out)}（cleanup / export）、val_compare.jpg、gaussians_check.jpg")
    return stats


STEP = StepDef("train", run, description="3DGS 訓練（gsplat，原 S10）", supports_dry_run=True)
