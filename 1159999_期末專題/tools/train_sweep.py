"""S10 訓練設定實驗（sweep，伺服器端，GPU）—— 依序以不同的 gsplat 設定組訓練，再以各組共同的盒子區域遮罩比較

用途（HQ_PLAN.md A 階段，2026-12-11 使用者同意）：
  在現有資料下找出畫質最好的訓練設定。依序以子行程執行 S10/train.py（每組一個設定組，--no-latest 不更新 latest.txt），
  全部訓練完後，以同一組測試視角比較：gsplat 的整張指標，以及「盒子區域 PSNR」與「不透明覆蓋率」。
  盒子區域 = 各組 PLY 以場景 crop 裁切後、alpha > opaque_alpha 的像素交集（sweep.mask_mode: intersect）。
  第 1 版只用基準組的不透明區域（mask_mode: ref）：基準組自己的破洞被排除、其他組的破洞被算進去，基準組必勝（2026-12-11 發現），只保留供對照。
  本步驟不是門檻：各組的 S10 門檻照常記錄（PSNR 未達 28 dB 的結束碼 2 屬預期），選定設定由使用者決定。
  第 3 版（2026-12-12，HQ_PLAN.md C 階段）：
    - 每組以自己訓練時的光柵化模式渲染（common/core/gs_render.render_mode_of：S10 stats.json 的 rasterize_mode / gsplat cfg.yml 的 antialiased）；
      以 --antialiased 訓練的模型若用 classic 渲染，不透明度補償不一致，比較不公平。
    - 多尺度評估（sweep.eval_scales，預設 1、0.5、0.25）：K 等比例縮放、實拍以 INTER_AREA 縮小，各尺度另取共同遮罩，
      列出縮小檢視的盒子區域（校正後）PSNR——抗鋸齒的差別主要出現在縮小 / 拉遠時，原解析度幾乎看不出來（Mip-Splatting 的多尺度測試）。

防崩潰：
  每組是獨立行程，失敗（結束碼 1 / 沒有 PLY）就記錄並繼續下一組；每組開始前確認硬碟剩餘 ≥ min_free_gb；
  每組結束就寫 sweep_state.json，中斷後以 --resume 接續（已完成的組直接沿用）；比較階段某一組出錯也只略過該組。

輸入：
  config/pipeline.yaml 的 trainer.presets（設定組）、config/params.yaml 的 sweep、場景檔的 crop
  S9 的 dataset/（由各組 train.py 讀取；預設 S9 的 latest.txt，可用 --input-run 指定）

輸出（output/10_sweep/<scene>/run_*/）：
  sweep_summary.md、sweep_summary.csv   各組指標比較（含與基準組的差）
  compare_<名稱>.jpg                   測試視角「實拍 | 基準 | 本組」（盒子周邊放大）
  sweep_state.json                     各組狀態、對應的 S10 run、結束碼
  logs/train_<名稱>.log                各組 train.py 的完整輸出
  stats.json、checks.json、timing.json、config_used.yaml、run.log
  各組的 S10 run 在 output/10_train/<scene>/run_*/（S10 的 latest.txt 不變）

範例（2026-12-12 REFACTOR_PLAN P1：本檔由 S10/sweep.py 移到 tools/train_sweep.py；輸出資料夾 output/10_sweep/ 不變）：
  python tools/train_sweep.py --scene box_001                                   # params.yaml 的 sweep.presets（8 組）
  python tools/train_sweep.py --scene box_001 --presets baseline,mcmc,bilagrid
  python tools/train_sweep.py --scene box_001 --resume run_20261211_130000       # 接續中斷的實驗（全部已完成時只重算比較）
  python tools/train_sweep.py --scene box_001 --reuse baseline=run_20261203_090816   # 沿用已訓練好的 S10 run

結束碼：0 = 至少一組完成（比較結果已輸出）；2 = 沒有任何一組完成；1 = 執行錯誤。
GPU：訓練由各組 train.py（gsplat）在 GPU 上執行；比較階段以 gsplat 在 GPU 上渲染。本行程在訓練期間不佔用 GPU。

程式來源：
  ① 外部套件 / GitHub 倉庫（呼叫函式，未複製外部原始碼）
     - gsplat v1.5.3 gsplat.rasterization（經 common/core/gs_render.py，rasterize_mode classic / antialiased，github.com/nerfstudio-project/gsplat，Apache-2.0）
     - PyTorch（torch.cuda 檢查、empty_cache）；NumPy（np.linalg.lstsq 顏色仿射擬合）；OpenCV（cv2.resize INTER_AREA 縮小實拍、cv2.putText，對照圖）
     - 多尺度測試的做法參考 Mip-Splatting（Yu et al., CVPR 2024）：以縮小的影像測試（只參考做法，未複製程式）
     - Python 標準函式庫：shutil.disk_usage（硬碟剩餘空間）
  ② 本專題既有模組（先前階段撰寫）
     - S10/train.py（以子行程執行）；common/core/step.py（Step、run_cmd、--no-latest）
     - common/core/gs_ply.py：read_ply；common/core/gs_render.py：GaussianRenderer、psnr、render_mode_of
     - common/core/io_utils.py：imwrite、load_json、save_json、save_csv、rel、resolve_run、step_dir
     - common/core/views.py（P1 新增）：test_views、pick_evenly（測試視角的取法與 S12 / S14 共用：依檔名排序、索引 % test_every == 0）
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - 設定組排程、接續 / 沿用、硬碟檢查、共同遮罩（交集）的盒子區域 PSNR 與覆蓋率、顏色仿射校正、比較表與對照圖
     - 第 3 版：各組渲染模式、多尺度（K 縮放、各尺度遮罩交集）比較
"""
from __future__ import annotations

import shutil
import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.gs_ply import Gaussians, read_ply  # noqa: E402
from common.core.io_utils import imwrite, load_json, rel, resolve_run, save_csv, save_json, step_dir  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402
from common.core.views import pick_evenly, test_views  # noqa: E402

STATE = "sweep_state.json"
RUN_CMD_KEYS = ("Error", "ERROR", "error:", "Traceback", "Elapsed time", "PSNR")   # step.run_cmd 本來就會印出的行
SHOW_KEYS = ("訓練 ", "開始訓練", "[OK]", "[!!]", "[??]", "=====")                  # 另外要顯示的 train.py 進度與檢查結果


def add_args(ap) -> None:
    ap.add_argument("--presets", help="逗號分隔的設定組名稱（預設 config/params.yaml 的 sweep.presets）")
    ap.add_argument("--resume", help="接續先前的 sweep run（output/10_sweep/<scene>/ 下的資料夾名稱）：已完成的組直接沿用")
    ap.add_argument("--reuse", action="append", default=[], metavar="名稱=S10_RUN",
                    help="沿用已訓練好的 S10 run，例：--reuse baseline=run_20261203_090816（可重複指定）")


# ---------------------------------------------------------------- 比較用的小工具
def nanmean(v) -> float | None:
    a = np.array([x for x in v if x is not None], float)
    if a.size == 0:
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        m = float(np.nanmean(a))
    return None if np.isnan(m) else m


def crop_gaussians(g: Gaussians, crop: dict | None) -> Gaussians:
    """只留中心在場景 crop 方框內的高斯（同 S12 的裁切），比較的是會留到 cleaned.ply 的部分。"""
    if not crop:
        return g
    lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
    return g.subset(np.all((g.means >= lo) & (g.means <= hi), 1))


def color_fit(rgb: np.ndarray, gt: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """遮罩內以最小平方法擬合 3×4 顏色仿射轉換（rgb → gt），套用到整張後裁到 0–1。

    排除整體亮度 / 白平衡差異（例：bilagrid 的 PLY 是「中性」顏色，實拍每張的曝光不同），只比較結構與細節。
    """
    if mask.sum() < 100:
        return rgb
    x = rgb[mask].astype(np.float64)
    x1 = np.hstack([x, np.ones((len(x), 1))])
    # [引用] NumPy np.linalg.lstsq：線性最小平方
    A, *_ = np.linalg.lstsq(x1, gt[mask].astype(np.float64), rcond=None)    # (4, 3)
    out = rgb.reshape(-1, 3).astype(np.float64) @ A[:3] + A[3]
    return np.clip(out.reshape(rgb.shape), 0.0, 1.0).astype(np.float32)


def mask_bbox(mask: np.ndarray, pad: float = 0.15) -> tuple[int, int, int, int]:
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        return 0, h, 0, w
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    py, px = int((y1 - y0) * pad), int((x1 - x0) * pad)
    return max(0, y0 - py), min(h, y1 + py), max(0, x0 - px), min(w, x1 + px)


def draw_compare(rows: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray]], labels: tuple[str, str, str],
                 path: Path, tile_w: int = 520) -> None:
    """每列：實拍 | 基準 | 本組（RGB uint8），裁到遮罩外框（盒子周邊放大）。"""
    out = []
    for name, gt, a, b, m in rows:
        y0, y1, x0, x1 = mask_bbox(m)
        tiles = []
        for img, lab in zip((gt, a, b), (f"GT {name}",) + labels[1:]):
            c = img[y0:y1, x0:x1, ::-1]
            t = cv2.resize(np.ascontiguousarray(c), (tile_w, max(1, int(round(c.shape[0] * tile_w / c.shape[1])))),
                           interpolation=cv2.INTER_AREA)
            cv2.putText(t, lab, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(t, lab, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
            tiles.append(t)
        sep = np.full((tiles[0].shape[0], 6, 3), 255, np.uint8)
        out.append(np.hstack([tiles[0], sep, tiles[1], sep, tiles[2]]))
        out.append(np.full((6, out[-1].shape[1], 3), 255, np.uint8))
    if out:
        imwrite(path, np.vstack(out))


def fmt(v, f: str = ".2f", signed: bool = False) -> str:
    if v is None:
        return "—"
    return format(v, ("+" if signed else "") + f)


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("sweep", __doc__, extra_args=add_args)
    log, P_, root, run, key, a = step.log, step.params, step.root, step.run_dir, step.key, step.args
    tcfg = step.cfg["pipeline"].get("trainer") or {}
    presets_cfg = tcfg.get("presets") or {}
    crop = step.cfg["scene"].get("crop")

    # ---- 1. 設定組
    names = ([s.strip() for s in a.presets.split(",") if s.strip()] if a.presets
             else [str(s) for s in (P_.get("presets") or presets_cfg)])
    if not presets_cfg:
        return step.fail("config/pipeline.yaml 沒有 trainer.presets")
    unknown = [n for n in names if n not in presets_cfg]
    if unknown or not names:
        return step.fail(f"未知的設定組 {unknown or '（空）'}；可用：{', '.join(presets_cfg)}")
    if len(set(names)) != len(names):
        return step.fail(f"設定組重複：{names}")
    mask_mode = str(P_.get("mask_mode", "intersect"))
    if mask_mode not in ("intersect", "ref"):
        return step.fail(f"sweep.mask_mode 只能是 intersect 或 ref（目前 {mask_mode}）")

    def describe(n: str) -> str:
        p = presets_cfg.get(n) or {}
        parts = [f"策略 {p['strategy']}"] if p.get("strategy") else []
        parts += [" ".join(str(x) for x in p.get("args") or [])] if p.get("args") else []
        parts += [f"步數 ×{p['steps_scaler']:g}"] if p.get("steps_scaler") else []
        return "、".join(parts) or "（第 1 版設定）"

    log.info(f"設定組（{len(names)} 組）：" + "；".join(f"{n} = {describe(n)}" for n in names))
    s10_dir = step_dir(root, "train", key)

    # ---- 2. 接續 / 沿用
    state: dict[str, dict] = {}
    if a.resume:
        prev = resolve_run(step.sdir, a.resume)
        if (prev / STATE).exists():
            for n, e in (load_json(prev / STATE).get("presets") or {}).items():
                if e.get("status") == "done" and e.get("s10_run") and (s10_dir / e["s10_run"] / "point_cloud.ply").exists():
                    state[n] = {**e, "source": f"resume {prev.name}"}
            log.info(f"接續 {prev.name}：沿用已完成的 {sorted(state) or '（無）'}")
        else:
            log.warning(f"{rel(prev, root)} 沒有 {STATE}，全部重新執行")
    for item in a.reuse:
        n, _, r = item.partition("=")
        n, r = n.strip(), r.strip()
        if not r or not (s10_dir / r / "point_cloud.ply").exists():
            return step.fail(f"--reuse {item}：找不到 {rel(s10_dir / r / 'point_cloud.ply', root)}")
        if n not in names:
            log.warning(f"--reuse {item}：{n} 不在本次的設定組中，忽略")
            continue
        state[n] = {"status": "done", "s10_run": r, "exit_code": None, "minutes": None, "source": "reuse"}
        log.info(f"沿用 {n} = {r}")

    def save_state() -> None:
        save_json(run / STATE, {"order": names, "presets": state})

    save_state()

    # ---- 3. 依序訓練（每組一個子行程）
    min_free = float(P_.get("min_free_gb", 20))

    def show(line: str) -> None:
        s = line.rstrip()
        if any(k in s for k in SHOW_KEYS) and not any(k in s for k in RUN_CMD_KEYS):
            print("   │ " + s)

    for i, n in enumerate(names, 1):
        if state.get(n, {}).get("status") == "done":
            log.info(f"[{i}/{len(names)}] {n}：沿用 {state[n]['s10_run']}（{state[n]['source']}）")
            continue
        free_gb = shutil.disk_usage(root).free / 1e9
        if free_gb < min_free:
            log.error(f"硬碟剩餘 {free_gb:.1f} GB < {min_free} GB（sweep.min_free_gb），停止；之後以 --resume {run.name} 接續")
            for m in names[i - 1:]:
                state.setdefault(m, {"status": "skipped", "reason": f"硬碟剩餘 {free_gb:.1f} GB"})
            save_state()
            break
        before = {p.name for p in s10_dir.glob("run_*")} if s10_dir.exists() else set()
        cmd = [sys.executable, str(root / "S10" / "train.py"), "--scene", key, "--root", str(root), "--no-latest"]
        if a.input_run:
            cmd += ["--input-run", a.input_run]
        for s in a.set:                                       # 使用者的 --set 先加，設定組放最後（以本次的設定組為準）
            cmd += ["--set", s]
        cmd += ["--set", f"pipeline.trainer.preset={n}"]
        log.info(f"[{i}/{len(names)}] 開始 {n}（{describe(n)}）；硬碟剩餘 {free_gb:.0f} GB；完整輸出 logs/train_{n}.log")
        t0 = time.time()
        try:
            with step.stage(f"訓練 {n}"):
                code = step.run_cmd(cmd, f"train_{n}", check=False, on_line=show, env={"PYTHONUNBUFFERED": "1"},
                                    ok_codes=(0, 2))           # 2 = S10 門檻未全過，屬預期，不印錯誤
        except Exception as e:  # noqa: BLE001  任何錯誤都只影響這一組
            log.error(f"{n} 執行失敗：{type(e).__name__}: {e}")
            code = -1
        new = sorted({p.name for p in s10_dir.glob("run_*")} - before) if s10_dir.exists() else []
        s10_run = new[-1] if new else None
        ok = code in (0, 2) and s10_run is not None and (s10_dir / s10_run / "point_cloud.ply").exists()
        state[n] = {"status": "done" if ok else "failed", "s10_run": s10_run, "exit_code": code,
                    "minutes": round((time.time() - t0) / 60, 1), "source": "this sweep"}
        save_state()
        log.info(f"[{i}/{len(names)}] {n}：" + (f"完成（結束碼 {code}{'，S10 門檻未全過，屬預期' if code == 2 else ''}）"
                                              if ok else f"失敗（結束碼 {code}），繼續下一組")
                 + f"，{state[n]['minutes']} 分鐘，S10 run {s10_run or '（無）'}")

    done = [n for n in names if state.get(n, {}).get("status") == "done"]
    not_done = [n for n in names if n not in done]
    undone_txt = ", ".join(f"{n}（{state.get(n, {}).get('status', '未執行')}）" for n in not_done)
    step.check("各設定組完成", not not_done,
               f"完成 {len(done)}/{len(names)}" + (f"；未完成：{undone_txt}" if not_done else ""), warn_only=True)
    if not step.check("有完成的設定組", bool(done), f"{len(done)} 組"):
        return step.finish({"presets": names, "state": state})

    # ---- 4. 比較
    runs = {n: s10_dir / state[n]["s10_run"] for n in done}
    st10 = {n: (load_json(runs[n] / "stats.json") if (runs[n] / "stats.json").exists() else {}) for n in done}
    passed10 = {n: (load_json(runs[n] / "checks.json").get("passed") if (runs[n] / "checks.json").exists() else None)
                for n in done}
    ref = str(P_.get("ref_preset", "baseline"))
    if ref not in done:
        log.warning(f"基準組 {ref} 沒有完成，改用 {done[0]} 當基準")
        ref = done[0]
    ref_s9, ref_te = st10[ref].get("input_run"), int(st10[ref].get("test_every", 8))
    comparable = [n for n in done if st10[n].get("input_run") == ref_s9 and int(st10[n].get("test_every", 8)) == ref_te]
    diff = [n for n in done if n not in comparable]
    step.check("各組使用相同的資料", not diff,
               f"S9 {ref_s9}、每 {ref_te} 張取 1 張測試" + (f"；不同而不比較盒子區域：{diff}" if diff else ""), warn_only=True)

    roi: dict[str, dict] = {}
    mask_ratio = None
    # 多尺度（第 3 版，HQ_PLAN.md C 階段）：1.0 = 原解析度（原本的指標）；0.5、0.25 = 縮小檢視（看鋸齒 / 抗鋸齒的差別）
    scales = sorted({1.0, *[float(s) for s in (P_.get("eval_scales") or [1.0])]}, reverse=True)
    sub_scales = [s for s in scales if s != 1.0]
    modes: dict[str, str] = {}
    try:
        import torch
        has_gpu = torch.cuda.is_available()
    except ImportError:
        has_gpu = False
    if not has_gpu:
        step.check("盒子區域比較", False, "沒有 CUDA GPU，gsplat 無法渲染，只列 gsplat 指標", warn_only=True)
    elif not ref_s9:
        step.check("盒子區域比較", False, f"基準組 {ref} 的 stats.json 沒有 input_run（S9 run）", warn_only=True)
    else:
        from common.core.gs_render import GaussianRenderer, psnr, render_mode_of
        modes = {n: render_mode_of(runs[n]) for n in comparable}
        with step.stage("盒子區域比較（GPU）"):
            s9 = resolve_run(step_dir(root, "align", key), ref_s9)
            tests = test_views(s9, ref_te)                         # 同 gsplat / S12：依檔名排序，索引 % test_every == 0
            cams = [(v.K, v.R, v.t) for v in tests]
            gts = [v.gt() for v in tests]                          # RGB uint8
            # 各尺度的相機與實拍：K 等比例縮放（COLMAP 像素座標以左上角為原點，K' = diag(s, s, 1)·K），實拍以面積平均縮小
            views = {1.0: (cams, gts)}
            for s in sub_scales:
                # [引用] OpenCV cv2.resize INTER_AREA：縮小時以面積平均（同 Mip-Splatting 論文以縮小的影像做多尺度測試）
                views[s] = ([(np.diag([s, s, 1.0]) @ K, R, t) for K, R, t in cams],
                            [cv2.resize(g8, (max(1, round(g8.shape[1] * s)), max(1, round(g8.shape[0] * s))),
                                        interpolation=cv2.INTER_AREA) for g8 in gts])
            op_a = float(P_.get("opaque_alpha", 0.99))
            show_ids = pick_evenly(len(tests), int(P_.get("compare_views", 3)))
            log.info(f"測試視角 {len(tests)} 張（S9 {s9.name}），尺度 {scales}；盒子區域 = "
                     + (f"各組以 crop 裁切後 alpha > {op_a} 的交集（每個尺度各自計算）" if mask_mode == "intersect"
                        else f"基準組 {ref} 以 crop 裁切後 alpha > {op_a}（ref 模式，基準組有利，只供對照）")
                     + "；渲染模式：" + "、".join(f"{n} {m}" for n, m in modes.items()))

            def cropped_renderer(n: str):
                g = crop_gaussians(read_ply(runs[n] / "point_cloud.ply"), crop)
                return GaussianRenderer(g, mode=modes[n]), len(g)      # 每組用自己訓練時的光柵化模式

            def opaque_masks(n: str) -> tuple[dict, int]:
                """第 1 次渲染：本組自己的不透明區域（{尺度: 每張測試視角的布林遮罩}，alpha > opaque_alpha）與裁切後顆數。"""
                r, n_g = cropped_renderer(n)
                own = {}
                for s in scales:
                    own[s] = []
                    for (K, R, t), gt8 in zip(*views[s]):
                        _, alpha = r.render(K, R, t, gt8.shape[1], gt8.shape[0])
                        own[s].append(alpha > op_a)
                del r
                torch.cuda.empty_cache()
                return own, n_g

            def evaluate(n: str, masks: dict):
                """第 2 次渲染：各尺度共用遮罩內的 PSNR、顏色校正後 PSNR（{尺度: (psnr, cc)}）、對照圖要顯示的影像（原尺度）。"""
                r, _ = cropped_renderer(n)
                res, shown = {}, {}
                for s in scales:
                    vals, ccs = [], []
                    for j, ((K, R, t), gt8) in enumerate(zip(*views[s])):
                        gt = gt8.astype(np.float32) / 255.0
                        rgb, _ = r.render(K, R, t, gt.shape[1], gt.shape[0])
                        vals.append(psnr(rgb, gt, masks[s][j]))
                        ccs.append(psnr(color_fit(rgb, gt, masks[s][j]), gt, masks[s][j]))
                        if s == 1.0 and j in show_ids:
                            shown[j] = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
                    res[s] = (nanmean(vals), nanmean(ccs))
                del r
                torch.cuda.empty_cache()
                return res, shown

            # 第 1 次渲染：各組自己的不透明區域
            order = [ref] + [n for n in comparable if n != ref]
            own_masks: dict[str, dict] = {}
            n_crop: dict[str, int] = {}
            for n in order:
                try:
                    own_masks[n], n_crop[n] = opaque_masks(n)
                except Exception as e:  # noqa: BLE001  某一組出錯只略過該組
                    log.error(f"   {n}：渲染失敗（{type(e).__name__}: {e}），略過")
            if ref not in own_masks:
                step.check("盒子區域比較", False, f"基準組 {ref} 渲染失敗，無法比較", warn_only=True)
            else:
                # 共用遮罩：intersect = 所有組都不透明的像素（交集）；ref = 只用基準組（第 1 版，有偏差，只供對照）
                members = list(own_masks) if mask_mode == "intersect" else [ref]
                masks = {s: [np.logical_and.reduce([own_masks[m][s][j] for m in members]) for j in range(len(tests))]
                         for s in scales}
                mask_ratio = float(np.mean([m.mean() for m in masks[1.0]]))
                cover = {n: float(np.mean([m.mean() for m in own_masks[n][1.0]])) for n in own_masks}
                del own_masks
                log.info(f"   遮罩（{mask_mode}，{len(members)} 組）平均佔畫面 {mask_ratio:.1%}；各組不透明覆蓋率："
                         + "、".join(f"{n} {v:.1%}" for n, v in cover.items()))
                if mask_mode == "intersect" and mask_ratio < 0.5 * cover[ref]:
                    low = min(cover, key=cover.get)
                    log.warning(f"共同遮罩不到基準組覆蓋率的一半（覆蓋率最低：{low} {cover[low]:.1%}），盒子區域 PSNR 只代表很小的範圍")

                # 第 2 次渲染：共用遮罩內的 PSNR
                shown_ref = None
                for n in order:
                    if n not in cover:
                        continue
                    try:
                        res, shown = evaluate(n, masks)
                    except Exception as e:  # noqa: BLE001  某一組出錯只略過該組
                        log.error(f"   {n}：渲染失敗（{type(e).__name__}: {e}），略過")
                        continue
                    p, cc = res[1.0]
                    roi[n] = {"psnr": p, "cc_psnr": cc, "coverage": cover[n], "n_cropped": n_crop[n],
                              "rasterize_mode": modes[n], "scales": {s: {"psnr": res[s][0], "cc_psnr": res[s][1]} for s in scales}}
                    sc_txt = "；".join(f"×{s:g} 校正後 {fmt(res[s][1])} dB" for s in sub_scales)
                    if n == ref:
                        shown_ref = shown
                        log.info(f"   {ref}（基準，{modes[n]}）：盒子區域 {fmt(p)} dB、校正後 {fmt(cc)} dB、覆蓋率 {cover[n]:.1%}"
                                 + (f"；{sc_txt}" if sc_txt else ""))
                        continue
                    rr = roi.get(ref) or {}

                    def dd(v, k_, s_=1.0):
                        r0 = (rr.get("scales") or {}).get(s_, {}).get(k_)
                        return fmt(None if v is None or r0 is None else v - r0, signed=True)
                    log.info(f"   {n}（{modes[n]}）：盒子區域 {fmt(p)} dB（{dd(p, 'psnr')}）、校正後 {fmt(cc)} dB（{dd(cc, 'cc_psnr')}）、"
                             f"覆蓋率 {cover[n]:.1%}"
                             + "".join(f"；×{s:g} 校正後 {fmt(res[s][1])} dB（{dd(res[s][1], 'cc_psnr', s)}）" for s in sub_scales))
                    if shown_ref is not None:
                        draw_compare([(tests[j].label(),
                                       gts[j], shown_ref[j], shown[j], masks[1.0][j]) for j in show_ids],
                                     ("GT", f"{ref} (ref)", n), run / f"compare_{n}.jpg")
                step.check("盒子區域比較", bool(roi),
                           f"{len(roi)} 組（遮罩 {mask_mode}，平均佔畫面 {mask_ratio:.1%}；尺度 {scales}）", warn_only=True)

    # ---- 5. 比較表
    def d(n: str, k: str, src: dict) -> float | None:
        v, r0 = (src.get(n) or {}).get(k), (src.get(ref) or {}).get(k)
        return None if v is None or r0 is None else v - r0

    def d_sc(n: str, s: float) -> float | None:
        v = ((roi.get(n) or {}).get("scales") or {}).get(s, {}).get("cc_psnr")
        r0 = ((roi.get(ref) or {}).get("scales") or {}).get(s, {}).get("cc_psnr")
        return None if v is None or r0 is None else v - r0

    rows = []
    for n in names:
        e, s, r_ = state.get(n, {}), st10.get(n, {}), roi.get(n, {})
        row = {
            "preset": n, "status": e.get("status", "未執行"), "settings": describe(n), "s10_run": e.get("s10_run"),
            "rasterize_mode": modes.get(n) or s.get("rasterize_mode"),
            "exit_code": e.get("exit_code"), "s10_passed": passed10.get(n), "minutes": e.get("minutes"),
            "psnr": s.get("psnr"), "ssim": s.get("ssim"), "lpips": s.get("lpips"), "cc_psnr": s.get("cc_psnr"),
            "roi_psnr": r_.get("psnr"), "roi_cc_psnr": r_.get("cc_psnr"), "coverage": r_.get("coverage"),
            "d_psnr": d(n, "psnr", st10), "d_roi_psnr": d(n, "psnr", roi), "d_roi_cc_psnr": d(n, "cc_psnr", roi),
        }
        for sc in sub_scales:                                  # 縮小檢視的盒子區域（校正後）PSNR 與基準組的差
            row[f"roi_cc_psnr_x{sc:g}"] = ((r_.get("scales") or {}).get(sc) or {}).get("cc_psnr")
            row[f"d_roi_cc_psnr_x{sc:g}"] = d_sc(n, sc)
        row.update({"num_gaussians": s.get("num_gaussians"), "n_cropped": r_.get("n_cropped"), "ply_mb": s.get("ply_mb"),
                    "train_minutes": s.get("train_minutes"), "peak_gpu_mem_gb": s.get("peak_gpu_mem_gb")})
        rows.append(row)
    save_csv(run / "sweep_summary.csv", rows)

    lines = [f"# S10 訓練設定實驗（{key}）", "",
             f"- sweep run：{run.name}；S9：{ref_s9}；測試視角每 {ref_te} 張取 1 張；基準組：{ref}",
             f"- 盒子區域 = " + ("各組以場景 crop 裁切後 alpha > {a} 的像素交集（所有組共用）" if mask_mode == "intersect"
                                else "基準組以場景 crop 裁切後 alpha > {a} 的像素（ref 模式：基準組有利，只供對照）").format(
                 a=P_.get("opaque_alpha", 0.99))
             + (f"，平均佔畫面 {mask_ratio:.1%}" if mask_ratio is not None else "（未計算）"),
             "- 覆蓋率 = 各組自己裁切後 alpha > opaque_alpha 的像素佔畫面比例（低 = 有破洞）",
             "- 整張 PSNR / SSIM / LPIPS = gsplat 的測試視角指標（同 S10 門檻）；Δ = 與基準組的差；校正 = 每張先做顏色仿射校正",
             "- 模式 = 渲染時的光柵化模式（classic / antialiased，依各組訓練設定）"
             + ("；×s = 測試視角縮小為 s 倍（K 等比例縮放、實拍以面積平均縮小）的盒子區域（校正）PSNR，遮罩在該尺度另取交集"
                if sub_scales else ""), "",
             "| 設定組 | 狀態 | 模式 | 整張 PSNR | Δ | SSIM | LPIPS | 盒子區域 PSNR | Δ | 盒子區域（校正） | Δ | "
             + "".join(f"×{sc:g}（校正） | Δ | " for sc in sub_scales)
             + "覆蓋率 | 高斯數 | 訓練分鐘 | GPU GB | S10 run |",
             "|" + "------|" * (16 + 2 * len(sub_scales))]
    for r_ in rows:
        ng = r_["num_gaussians"]
        lines.append(f"| {r_['preset']} | {r_['status']} | {r_['rasterize_mode'] or '—'} | {fmt(r_['psnr'])} | {fmt(r_['d_psnr'], signed=True)} | "
                     f"{fmt(r_['ssim'], '.4f')} | {fmt(r_['lpips'], '.4f')} | {fmt(r_['roi_psnr'])} | {fmt(r_['d_roi_psnr'], signed=True)} | "
                     f"{fmt(r_['roi_cc_psnr'])} | {fmt(r_['d_roi_cc_psnr'], signed=True)} | "
                     + "".join(f"{fmt(r_[f'roi_cc_psnr_x{sc:g}'])} | {fmt(r_[f'd_roi_cc_psnr_x{sc:g}'], signed=True)} | "
                               for sc in sub_scales)
                     + f"{'—' if r_['coverage'] is None else format(r_['coverage'], '.1%')} | "
                     f"{'—' if ng is None else f'{ng:,}'} | {fmt(r_['train_minutes'], '.1f')} | {fmt(r_['peak_gpu_mem_gb'], '.1f')} | "
                     f"{r_['s10_run'] or '—'} |")
    lines += ["", "設定內容：", ""] + [f"- {n}：{describe(n)}" for n in names]
    cc_g = [r_ for r_ in rows if r_["cc_psnr"] is not None]
    if cc_g:
        lines += ["", "gsplat 的顏色校正指標（只有雙邊網格會輸出）：" + "；".join(f"{r_['preset']} cc_psnr {fmt(r_['cc_psnr'])}" for r_ in cc_g)]
    (run / "sweep_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    h0 = next(i for i, x in enumerate(lines) if x.startswith("| 設定組"))
    log.info("比較表（sweep_summary.md）：\n" + "\n".join(lines[h0:h0 + 2 + len(rows)]))
    log.info(f"輸出：{rel(run, root)}（sweep_summary.md、compare_<名稱>.jpg）；各組 S10 run 在 {rel(s10_dir, root)}/，latest.txt 未改動")
    log.info("選定設定後，正式執行：python S10/train.py --scene " + key + " --set pipeline.trainer.preset=<名稱>")

    return step.finish({"presets": names, "ref_preset": ref, "s9_run": ref_s9, "test_every": ref_te,
                        "mask_mode": mask_mode, "mask_ratio": mask_ratio, "eval_scales": scales, "rasterize_modes": modes,
                        "state": state, "summary": rows,
                        "gpu_used": {"train": "各組 train.py（gsplat GPU）", "compare": bool(roi)}})


if __name__ == "__main__":
    main_guard(main)
