"""S10：3DGS 訓練（伺服器端，GPU）—— 以 gsplat simple_trainer.py 訓練，輸出公尺座標的 point_cloud.ply

用途：
  讀 S9 的 dataset/（去畸變影像 + 公尺、Y 朝上的 COLMAP 二進位模型），以 gsplat 訓練 3D Gaussian Splatting，
  關閉 gsplat 的座標正規化（高斯留在 S9 座標），以測試視角（每 8 張取 1 張）的 PSNR / SSIM / LPIPS 驗收。

輸入：
  output/09_align/<scene>/<run>/（預設 latest.txt，可用 --input-run 指定）：dataset/、sparse_aligned/、alignment.json
  config/pipeline.yaml 的 trainer（gsplat 位置、策略、步數、指令樣板）、config/params.yaml 的 train（門檻）

輸出（output/10_train/<scene>/run_*/）：
  point_cloud.ply        3DGS PLY（公尺、Y 朝上），S12 / S14 的輸入
  gsplat/                gsplat 原始輸出（ckpts/ 只留最後一個、ply/、stats/、renders/、tb/、cfg.yml）
  val_compare.jpg        測試視角「實拍 | 渲染」對照
  gaussians_check.jpg    高斯中心的俯視 / 側視圖（綠 = 板子、藍 = S12 裁切範圍）
  data/                  只有 data_factor > 1 時產生（縮小的影像）
  logs/gsplat_train.log、stats.json、checks.json、timing.json、config_used.yaml、run.log

範例：
  python S10/train.py --scene box_001
  python S10/train.py --scene box_001 --input-run run_20261203_085708
  python S10/train.py --scene box_001 --set pipeline.trainer.data_factor=2     # 影像縮小一半（較快）
  python S10/train.py --scene box_001 --set pipeline.trainer.strategy=mcmc
  python S10/train.py --scene box_001 --set pipeline.trainer.preset=bilagrid        # 第 2 版：使用設定組（pipeline.yaml trainer.presets）
  python S10/train.py --scene box_001 --set pipeline.trainer.preset=mcmc --no-latest   # 實驗：不更新 latest.txt（tools/train_sweep.py 用）

設定組（第 2 版，2026-12-11，HQ_PLAN.md A 階段）：trainer.preset 選 trainer.presets 中的一組，該組可指定 strategy、額外的 gsplat 參數（args）、
  steps_scaler（gsplat --steps-scaler：步數與增密排程一起乘上倍率，本檔依實際步數讀取 val / ply 結果）。預設 baseline = 第 1 版的設定。
第 3 版（2026-12-12，HQ_PLAN.md C 階段）：stats.json 記錄 rasterize_mode（gsplat cfg.yml 的 antialiased → "antialiased"，否則 "classic"），
  S12 / S14 / 網頁依此選擇渲染模式（common/core/gs_render.py render_mode_of）。

結束碼：0 = 通過（PSNR、SSIM、LPIPS、訓練時間、座標未正規化，更新 latest.txt）；2 = 未通過；1 = 執行錯誤（含沒有 GPU）。
GPU：gsplat 的訓練與評估只能在 CUDA GPU 上執行（沒有 CPU 版），沒有 GPU 時直接報錯。

程式來源：
  ① 外部套件 / GitHub 倉庫（以子行程呼叫或呼叫函式，未複製外部原始碼）
     - gsplat v1.5.3（github.com/nerfstudio-project/gsplat，commit 937e29912570c372bed6747a5c9bf85fed877bae，Apache-2.0）：
       examples/simple_trainer.py（訓練、DefaultStrategy / MCMCStrategy 增密、評估 PSNR / SSIM / LPIPS、存 PLY 與 checkpoint）；
       輸出檔名與 JSON 欄位依該檔的 Runner.train / Runner.eval；data_factor > 1 的資料夾規則依 examples/datasets/colmap.py 的 Parser
     - PyTorch：torch.cuda（GPU 檢查）、torch.load（由 checkpoint 轉 PLY 的備案）
     - OpenCV：cv2.resize（縮圖、檢查圖）、cv2.putText / cv2.rectangle / cv2.polylines；NumPy；Python subprocess（git 版本）
     - 方法：3DGS（Kerbl et al., ACM TOG 2023）、gsplat（Ye et al., JMLR 2025）
  ② 本專題既有模組（先前階段撰寫）
     - common/core/step.py：Step（run_cmd 的 on_line / env 為本階段新增）、main_guard
     - common/core/io_utils.py：imread、imwrite、link_or_copy、load_json、rel、resolve_path
     - common/core/colmap_txt.py：read_model（S9 對齊後的稀疏點，座標檢查用）
     - common/core/plots.py（REFACTOR_PLAN P1 新增）：board_outline_of_run（檢查圖的板子外框，原本在本檔以 CharucoBoard + BOARD_TO_YUP 計算）
     - common/core/gs_ply.py（本階段新增）：read_ply、write_ply、from_splats
     - 設定組的 gsplat 參數名稱（--strategy.cap-max、--use-bilateral-grid、--random-bkgd、--strategy.absgrad、--strategy.grow-grad2d、
       --depth-loss、--pose-opt、--steps-scaler）依 simple_trainer.py 的 Config 與 examples/benchmarks/mcmc.sh；
       cc_psnr / cc_ssim / cc_lpips（雙邊網格時的顏色校正指標）依 Runner.eval 的 stats 欄位
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - GPU 檢查、縮小影像資料夾、指令樣板替換、設定組選用與實際步數換算、訓練進度顯示、結果 / 指標整理、checkpoint 備案、座標檢查、檢查圖
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.colmap_txt import read_model  # noqa: E402
from common.core.gs_ply import from_splats, read_ply, write_ply  # noqa: E402
from common.core.io_utils import imread, imwrite, link_or_copy, load_json, rel, resolve_path  # noqa: E402
from common.core.plots import board_outline_of_run  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

PROGRESS_RE = re.compile(r"(\d+)/(\d+) \[([\d:]+)<([\d:?]+)")      # tqdm：「 13500/30000 [05:00<06:00, 45.0it/s]」


# ---------------------------------------------------------------- 環境
def gpu_info() -> dict:
    try:
        import torch
    except ImportError as e:
        return {"cuda": False, "error": f"無法 import torch：{e}"}
    info = {"torch": torch.__version__, "torch_cuda": torch.version.cuda}
    # [引用] PyTorch torch.cuda：確認 GPU 可用並讀取裝置資訊
    if not torch.cuda.is_available():
        return {**info, "cuda": False, "error": "torch.cuda.is_available() = False"}
    p = torch.cuda.get_device_properties(0)
    return {**info, "cuda": True, "name": p.name, "memory_gb": round(p.total_memory / 1024 ** 3, 1),
            "capability": f"{p.major}.{p.minor}", "n_gpus": torch.cuda.device_count()}


def git_commit(repo: Path) -> str | None:
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def prepare_downscaled(src: Path, dst: Path, factor: int, workers: int = 8) -> Path:
    """data_factor > 1：建 dst/images（硬連結）、dst/sparse/0、dst/images_<f>/*.png（INTER_AREA 縮小）。

    gsplat Parser 要求 images_<f>/ 已存在；其中若是 .jpg 會自行另存 images_<f>_png（寫進資料夾），
    因此這裡直接給 PNG，gsplat 就只讀不寫。
    """
    (dst / "sparse" / "0").mkdir(parents=True, exist_ok=True)
    for b in sorted((src / "sparse" / "0").glob("*.bin")):
        link_or_copy(b, dst / "sparse" / "0" / b.name)
    small_dir = dst / f"images_{factor}"
    small_dir.mkdir(parents=True, exist_ok=True)

    def one(p: Path):
        link_or_copy(p, dst / "images" / p.name)
        img = imread(p)
        h, w = img.shape[:2]
        imwrite(small_dir / (p.stem + ".png"),
                cv2.resize(img, (int(round(w / factor)), int(round(h / factor))), interpolation=cv2.INTER_AREA))

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, sorted(p for p in (src / "images").iterdir() if p.is_file())))
    return dst


def step_of(p: Path) -> int:
    m = re.findall(r"\d+", p.stem)
    return int(m[0]) if m else -1


# ---------------------------------------------------------------- 檢查圖
def draw_val_compare(pngs: list[Path], path: Path, n_max: int = 6, tile_w: int = 1000) -> int:
    """gsplat renders/val_step*_i.png（左實拍、右渲染）縮小後排成 2 欄。"""
    if not pngs:
        return 0
    pick = [pngs[i] for i in np.linspace(0, len(pngs) - 1, min(n_max, len(pngs))).round().astype(int)]
    tiles = []
    for p in pick:
        img = imread(p)
        img = cv2.resize(img, (tile_w, int(round(img.shape[0] * tile_w / img.shape[1]))), interpolation=cv2.INTER_AREA)
        for x, text in ((10, f"GT  ({p.stem.split('_')[-1]})"), (tile_w // 2 + 10, "render")):
            cv2.putText(img, text, (x, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(img, text, (x, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2, cv2.LINE_AA)
        tiles.append(img)
    h = max(t.shape[0] for t in tiles)
    tiles = [np.pad(t, ((0, h - t.shape[0]), (0, 0), (0, 0)), constant_values=255) for t in tiles]
    if len(tiles) % 2:
        tiles.append(np.full_like(tiles[0], 255))
    rows = [np.hstack([tiles[i], np.full((h, 8, 3), 255, np.uint8), tiles[i + 1]]) for i in range(0, len(tiles), 2)]
    imwrite(path, np.vstack([np.vstack([r, np.full((8, r.shape[1], 3), 255, np.uint8)]) for r in rows]))
    return len(pick)


def draw_gaussians(means: np.ndarray, rgb: np.ndarray, outline_w: np.ndarray | None, crop: dict | None,
                   path: Path, panel: int = 800) -> None:
    """左：俯視（x 右、z 下）；右：側視（x 右、y 上）。點依顏色著色，範圍 = 裁切框與板子外擴 30%。"""
    refs = [np.percentile(means, [2, 98], axis=0)]
    if crop:
        refs.append(np.array([crop["min"], crop["max"]], float))
    if outline_w is not None:
        refs.append(np.array([outline_w.min(0), outline_w.max(0)]))
    ref = np.vstack(refs)
    lo, hi = ref.min(0), ref.max(0)
    pad = 0.3 * float((hi - lo).max())
    lo, hi = lo - pad, hi + pad
    bgr = (np.clip(rgb, 0, 1)[:, ::-1] * 255).astype(np.uint8)

    def make(a: int, b: int, flip_v: bool, order_key: np.ndarray, title: str) -> np.ndarray:
        span = max(hi[a] - lo[a], hi[b] - lo[b])
        sc = (panel - 60) / max(span, 1e-9)

        def uv(q):
            u = 30 + (q[..., a] - lo[a]) * sc
            v = (q[..., b] - lo[b]) * sc
            v = panel - 30 - v if flip_v else 30 + v
            return np.round(u).astype(int), np.round(v).astype(int)

        img = np.full((panel, panel, 3), 255, np.uint8)
        o = np.argsort(order_key)                         # 後畫的蓋住先畫的
        u, v = uv(means[o])
        ok = (u >= 0) & (u < panel) & (v >= 0) & (v < panel)
        img[v[ok], u[ok]] = bgr[o][ok]
        if crop:
            q0, q1 = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
            p0, p1 = uv(q0), uv(q1)
            cv2.rectangle(img, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), (220, 120, 0), 1)
        if outline_w is not None:
            uu, vv = uv(np.vstack([outline_w, outline_w[:1]]))
            cv2.polylines(img, [np.stack([uu, vv], 1).astype(np.int32)], False, (0, 170, 0), 1)
        bar = int(round(0.1 * sc))
        cv2.line(img, (30, panel - 12), (30 + bar, panel - 12), (0, 0, 0), 2)
        cv2.putText(img, "10 cm", (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(img, title, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        return img

    top = make(0, 2, False, means[:, 1], "top: x right, z down (green = board, blue = crop)")
    side = make(0, 1, True, means[:, 2], "side: x right, y up (table = y 0)")
    imwrite(path, np.hstack([top, np.full((panel, 6, 3), 90, np.uint8), side]))


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("train", __doc__)
    log, P_, root, run = step.log, step.params, step.root, step.run_dir
    pcfg, scene = step.cfg["pipeline"], step.cfg["scene"]
    tcfg = pcfg.get("trainer") or {}

    # ---- 1. 輸入
    up = step.upstream("align")
    s9 = load_json(up / "stats.json")
    ds = up / s9.get("dataset_dir", "dataset")
    missing = [f for f in ("sparse/0/cameras.bin", "sparse/0/images.bin", "sparse/0/points3D.bin") if not (ds / f).exists()]
    if missing or not (ds / "images").is_dir():
        return step.fail(f"S9 的 dataset 不完整（{rel(ds, root)}）：缺 {missing or ['images/']}")
    images = sorted(p for p in (ds / "images").iterdir() if p.is_file())
    test_every = int(tcfg.get("test_every", 8))
    n_val = len(range(0, len(images), test_every))
    log.info(f"資料：{rel(ds, root)}，{len(images)} 張（訓練 {len(images) - n_val}、測試 {n_val}，每 {test_every} 張取 1 張）")

    # ---- 2. GPU 與 gsplat
    gpu = gpu_info()
    if not gpu.get("cuda"):
        return step.fail(f"沒有可用的 CUDA GPU（{gpu.get('error')}）；gsplat 只能在 GPU 上訓練，沒有 CPU 備案")
    log.info(f"GPU：{gpu['name']}（{gpu['memory_gb']} GB，compute {gpu['capability']}），PyTorch {gpu['torch']}（CUDA {gpu['torch_cuda']}）")
    gsplat_dir = resolve_path(tcfg.get("gsplat_dir", "~/gsplat"))
    script = gsplat_dir / "examples" / "simple_trainer.py"
    if not script.exists():
        return step.fail(f"找不到 {script}（config/pipeline.yaml 的 trainer.gsplat_dir；PATH.md B5）")
    commit = git_commit(gsplat_dir)
    log.info(f"gsplat：{gsplat_dir}（commit {commit or '未知'}）")

    # ---- 3. 資料與指令
    factor = int(tcfg.get("data_factor", 1))
    data_dir = ds
    if factor > 1:
        with step.stage(f"縮小影像 1/{factor}"):
            data_dir = prepare_downscaled(ds, run / "data", factor)
        log.info(f"data_factor {factor}：縮小的影像在 {rel(data_dir, root)}/images_{factor}/")
    max_steps = int(tcfg.get("max_steps", 30000))
    # 設定組（第 2 版）：沒有 presets 時沿用第 1 版的行為
    presets = tcfg.get("presets") or {}
    pname = str(tcfg.get("preset") or "baseline")
    if presets and pname not in presets:
        return step.fail(f"找不到設定組 {pname!r}（config/pipeline.yaml 的 trainer.presets：{', '.join(presets)}）")
    pset = presets.get(pname) or {}
    strategy = str(pset.get("strategy") or tcfg.get("strategy", "default"))
    p_args = [str(a) for a in (pset.get("args") or [])]
    scaler = float(pset.get("steps_scaler") or 1.0)
    eff_steps = int(max_steps * scaler)                 # [引用] gsplat Config.adjust_steps：int(步數 × 倍率)
    result_dir = run / "gsplat"
    py = str(pcfg.get("python") or "python")
    python = sys.executable if py == "python" else str(resolve_path(py))
    subs = {"python": python, "gsplat_dir": gsplat_dir, "strategy": strategy,
            "data_dir": data_dir, "data_factor": factor, "result_dir": result_dir, "max_steps": max_steps,
            "test_every": test_every}

    def fill(a) -> str:
        a = str(a)
        for k, v in subs.items():
            a = a.replace("{" + k + "}", str(v))
        return a

    cmd = [fill(a) for a in tcfg["command"]]
    if tcfg.get("disable_video", True):
        cmd.append("--disable-video")
    cmd += [str(a) for a in (tcfg.get("extra_args") or [])]
    cmd += p_args
    if scaler != 1.0:
        cmd += ["--steps-scaler", f"{scaler:g}"]
    if "--no-normalize-world-space" not in cmd:
        log.warning("指令中沒有 --no-normalize-world-space：gsplat 會正規化座標，PLY 不會在 S9 的公尺座標（下方檢查會失敗）")

    # ---- 4. 訓練（GPU）
    every = float(P_.get("progress_every_s", 60))
    info: dict = {"t": time.time(), "not_pinhole": False}

    def on_line(line: str) -> None:
        m = PROGRESS_RE.search(line)
        if m:
            if time.time() - info["t"] >= every:
                info["t"] = time.time()
                i, n = int(m[1]), int(m[2])
                log.info(f"   訓練 {i}/{n}（{i / max(n, 1):.0%}），已 {m[3]}，預估剩 {m[4]}")
            return
        s = line.strip()
        if s.startswith("Scene scale:"):
            info["scene_scale"] = float(s.split(":", 1)[1])
            log.info(f"   gsplat scene_scale = {info['scene_scale']:.4f}（未正規化時單位 = 公尺）")
        elif s.startswith("Model initialized. Number of GS:"):
            info["n_init"] = int(s.rsplit(":", 1)[1])
            log.info(f"   初始高斯數 {info['n_init']}（= S9 稀疏點）")
        elif s.startswith("[Parser]"):
            log.info(f"   {s}")
        elif "is not PINHOLE" in s:
            info["not_pinhole"] = True

    log.info(f"開始訓練：設定組 {pname}（{strategy} 策略、{eff_steps} 步"
             + (f" = {max_steps} × {scaler:g}" if scaler != 1.0 else "")
             + (f"、額外參數 {' '.join(p_args)}" if p_args else "") + f"）、data_factor {factor}；"
             f"每 {every:.0f} 秒顯示進度，完整輸出在 logs/gsplat_train.log")
    with step.stage("gsplat 訓練"):
        t0 = time.time()
        code = step.run_cmd(cmd, "gsplat_train", check=False, on_line=on_line, env={"PYTHONUNBUFFERED": "1"})
        wall_s = time.time() - t0

    # ---- 5. 結果（gsplat 的檔名用「實際步數 − 1」）
    last = eff_steps - 1
    ply_out = run / "point_cloud.ply"
    plys = sorted(result_dir.glob("ply/point_cloud_*.ply"), key=step_of)
    ckpts = sorted(result_dir.glob("ckpts/ckpt_*_rank0.pt"), key=step_of)
    ply_from = None
    if plys:
        link_or_copy(plys[-1], ply_out)
        ply_from = rel(plys[-1], run)
    elif ckpts:
        log.warning(f"gsplat 沒有輸出 PLY，改由 checkpoint 轉出：{rel(ckpts[-1], run)}")
        import torch
        # [引用] gsplat simple_trainer.py 的 checkpoint 結構 {"step", "splats"}；torch.load 只讀張量
        ck = torch.load(ckpts[-1], map_location="cpu", weights_only=True)
        write_ply(ply_out, from_splats(ck["splats"]))
        ply_from = rel(ckpts[-1], run)
    if ply_from is None:
        return step.fail(f"gsplat 失敗（結束碼 {code}），沒有 PLY 也沒有 checkpoint；詳見 {rel(run / 'logs' / 'gsplat_train.log', root)}")
    if tcfg.get("keep_last_ckpt_only", True) and len(ckpts) > 1:
        for c in ckpts[:-1]:
            c.unlink()
        log.info(f"刪除較早的 checkpoint {len(ckpts) - 1} 個（trainer.keep_last_ckpt_only）")

    step.check("gsplat 結束碼與 PLY", code == 0 and ply_from is not None,
               f"結束碼 {code}，PLY 來源 {ply_from}" + ("" if code == 0 else "（非 0：見 logs/gsplat_train.log）"))
    cfg_txt = (result_dir / "cfg.yml").read_text(encoding="utf-8", errors="replace") if (result_dir / "cfg.yml").exists() else ""
    not_norm = bool(re.search(r"^normalize_world_space:\s*false\s*$", cfg_txt, re.M))
    step.check("座標未正規化", not_norm, "gsplat cfg.yml：normalize_world_space = false（高斯在 S9 的公尺座標）"
               if not_norm else "cfg.yml 不是 normalize_world_space: false（或沒有 cfg.yml），PLY 不在公尺座標")
    # 第 3 版（HQ_PLAN.md C 階段）：光柵化模式；antialiased 訓練的模型，S12 / S14 / 網頁都要用同樣的模式渲染
    rmode = "antialiased" if re.search(r"^antialiased:\s*true\s*$", cfg_txt, re.M) else "classic"
    log.info(f"光柵化模式：{rmode}（gsplat cfg.yml 的 antialiased；S12 / S14 / 網頁依此渲染）")
    if info["not_pinhole"]:
        step.check("相機模型", False, "gsplat 回報相機不是 PINHOLE（S8 去畸變應輸出 PINHOLE）", warn_only=True)

    def stat_json(pattern: str, exact: Path) -> dict:
        if exact.exists():
            return load_json(exact)
        c = sorted(result_dir.glob(pattern), key=step_of)
        return load_json(c[-1]) if c else {}

    val = stat_json("stats/val_step*.json", result_dir / "stats" / f"val_step{last:04d}.json")
    trn = stat_json("stats/train_step*_rank0.json", result_dir / "stats" / f"train_step{last:04d}_rank0.json")
    psnr, ssim, lpips = val.get("psnr"), val.get("ssim"), val.get("lpips")
    train_s = float(trn.get("ellipse_time", wall_s))
    psnr_min, ssim_min = float(P_.get("psnr_min", 25.0)), float(P_.get("ssim_min", 0.85))
    lpips_max, max_min = float(P_.get("lpips_max", 0.25)), float(P_.get("max_minutes", 30))
    step.check("測試視角 PSNR", psnr is not None and psnr >= psnr_min,
               f"{psnr:.2f} dB（≥ {psnr_min} dB；{n_val} 張測試影像）" if psnr is not None else "沒有評估結果（stats/val_step*.json）")
    step.check("測試視角 SSIM", ssim is not None and ssim >= ssim_min,
               f"{ssim:.4f}（≥ {ssim_min}）" if ssim is not None else "沒有評估結果")
    step.check("測試視角 LPIPS", lpips is not None and lpips <= lpips_max,
               f"{lpips:.4f}（≤ {lpips_max}，AlexNet）" if lpips is not None else "沒有評估結果")
    step.check("訓練時間", train_s / 60 <= max_min,
               f"{train_s / 60:.1f} 分鐘（≤ {max_min} 分鐘；含載入與評估的總時間 {wall_s / 60:.1f} 分鐘）")
    if val.get("cc_psnr") is not None:
        log.info(f"顏色校正後（雙邊網格，只列出）：PSNR {val['cc_psnr']:.2f} dB、SSIM {val.get('cc_ssim', float('nan')):.4f}、"
                 f"LPIPS {val.get('cc_lpips', float('nan')):.4f}")

    # ---- 6. PLY 統計與座標檢查
    with step.stage("PLY 統計與檢查圖"):
        g = read_ply(ply_out)
        alpha, axis = g.alpha(), g.axis_lengths().max(1)
        p1, p99 = np.percentile(g.means, 1, axis=0), np.percentile(g.means, 99, axis=0)
        sparse = read_model(up / s9.get("sparse_aligned", "sparse_aligned"))
        pts = np.array([p.xyz for p in sparse.points.values()])
        lo, hi = np.percentile(pts, 1, axis=0), np.percentile(pts, 99, axis=0)
        ext = 0.25 * (hi - lo)
        in_sparse = float(np.mean(np.all((g.means >= lo - ext) & (g.means <= hi + ext), 1)))
        crop = scene.get("crop")
        in_crop = None
        if crop:
            in_crop = float(np.mean(np.all((g.means >= np.asarray(crop["min"])) & (g.means <= np.asarray(crop["max"])), 1)))
        min_ratio = float(P_.get("coord_check_min_ratio", 0.8))
        step.check("高斯在 S9 座標範圍內", in_sparse >= min_ratio,
                   f"{in_sparse:.1%} 的高斯中心在 S9 稀疏點範圍內（≥ {min_ratio:.0%}；範圍 = 1–99 百分位外擴 25%）", warn_only=True)
        log.info(f"PLY：{len(g)} 顆高斯，{ply_out.stat().st_size / 1e6:.1f} MB；不透明度 > 0.5 的 {np.mean(alpha > 0.5):.1%}；"
                 f"最大軸長中位數 {np.median(axis) * 1000:.2f} mm、99 百分位 {np.percentile(axis, 99) * 1000:.1f} mm；"
                 f"中心 1–99 百分位 x {p1[0]:.2f}–{p99[0]:.2f}、y {p1[1]:.2f}–{p99[1]:.2f}、z {p1[2]:.2f}–{p99[2]:.2f} m"
                 + (f"；在 S12 裁切範圍內 {in_crop:.1%}" if in_crop is not None else ""))

        n_cmp = draw_val_compare(sorted(result_dir.glob(f"renders/val_step{last}_*.png")), run / "val_compare.jpg")
        outline_w = board_outline_of_run(step.cfg["board"], up)          # ChArUco 對齊時的板子外框（否則 None）
        sel =np.flatnonzero(alpha > 0.5)
        if len(sel) > 400000:
            sel = np.random.default_rng(0).choice(sel, 400000, replace=False)
        if len(sel):
            draw_gaussians(g.means[sel], g.rgb()[sel], outline_w, crop, run / "gaussians_check.jpg")

    stats = {"input_run": up.name, "dataset_dir": rel(data_dir, root), "n_images": len(images),
             "n_train": len(images) - n_val, "n_val": n_val, "test_every": test_every,
             "preset": pname, "preset_args": p_args, "steps_scaler": scaler, "max_steps_effective": eff_steps,
             "strategy": strategy, "max_steps": max_steps, "data_factor": factor, "rasterize_mode": rmode,
             "psnr": psnr, "ssim": ssim, "lpips": lpips, "cc_psnr": val.get("cc_psnr"), "cc_ssim": val.get("cc_ssim"),
             "cc_lpips": val.get("cc_lpips"), "num_gaussians": len(g), "num_gaussians_gsplat": val.get("num_GS"),
             "n_init_gaussians": info.get("n_init"), "scene_scale": info.get("scene_scale"),
             "train_minutes": train_s / 60, "wall_minutes": wall_s / 60, "peak_gpu_mem_gb": trn.get("mem"),
             "render_s_per_image": val.get("ellipse_time"), "ply": "point_cloud.ply", "ply_from": ply_from,
             "ply_mb": ply_out.stat().st_size / 1e6, "opacity_gt_0p5_ratio": float(np.mean(alpha > 0.5)),
             "axis_max_median_m": float(np.median(axis)), "axis_max_p99_m": float(np.percentile(axis, 99)),
             "means_p1_m": p1, "means_p99_m": p99, "in_sparse_bounds_ratio": in_sparse, "in_crop_ratio": in_crop,
             "normalize_world_space": not not_norm, "val_compare_images": n_cmp,
             "gpu": gpu, "gpu_used": {"train": True, "eval": True}, "gsplat_dir": str(gsplat_dir), "gsplat_commit": commit,
             "command": cmd, "gsplat_exit_code": code}
    log.info(f"GPU 使用：gsplat 訓練 / 評估 GPU（{gpu['name']}），記憶體峰值 "
             + (f"{trn['mem']:.1f} GB" if trn.get("mem") is not None else "未知"))
    log.info(f"輸出：{rel(ply_out, root)}（S12 / S14）、val_compare.jpg、gaussians_check.jpg")
    return step.finish(stats)


if __name__ == "__main__":
    main_guard(main)
