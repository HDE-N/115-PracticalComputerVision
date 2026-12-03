"""S12：模型清理（伺服器端）—— 裁切 → 不透明度 → 尺度 → 統計式離群點，輸出 cleaned.ply

用途：
  S10 的 3DGS 含整個房間的背景與漂浮雜點。依場景檔的 crop 只留物體周圍，再刪掉幾乎透明、過大、孤立的高斯。
  以 gsplat 在 GPU 上渲染 S10 的測試視角，比較清理前後「不透明區域」（清理後 alpha > opaque_alpha）的 PSNR，確認清理沒有傷到物體。
  （物體區域 alpha > 0.5 只列出：半透明處的顏色有一部分來自被裁掉的背景，清理後必然變暗。2026-12-03 使用者同意改用不透明區域。）

輸入：
  output/10_train/<scene>/<run>/point_cloud.ply（預設 latest.txt，可用 --input-run 指定）
  S10 使用的 S9 run：sparse_aligned/（相機）、dataset/images/（實拍）
  config/scenes/<scene>.yaml 的 crop、config/params.yaml 的 cleanup（場景可覆寫）

輸出（output/12_cleanup/<scene>/run_*/）：
  cleaned.ply、cleanup_check.jpg、render_compare.jpg、filter_steps.csv、stats.json、checks.json、timing.json、config_used.yaml、run.log

範例：
  python S12/cleanup.py --scene box_001
  python S12/cleanup.py --scene box_001 --set params.cleanup.sor_std_ratio=3.0
  python S12/cleanup.py --scene box_001 --set params.cleanup.sor_protect_sigma=0    # 關掉尺寸保護（對照用）

結束碼：0 = 通過（清理後高斯數 > 0，更新 latest.txt）；2 = 未通過；1 = 執行錯誤。
GPU：統計式離群點的 kNN 與清理前後渲染用 GPU；kNN 在 GPU 失敗時才改用 CPU（KD-tree），渲染沒有 CPU 版（沒有 GPU 時跳過比較並警告）。
  kNN（第 2 版）：Morton 排序 + 每批只和外框外擴 knn_radius_m 內的點比，第 k 鄰居超出的再放大範圍；結果與暴力法相同，並抽樣驗證。
  （第 1 版每批和全部點比，125 萬點花了 38 分鐘。）

程式來源：
  ① 外部套件 / GitHub 倉庫（呼叫函式，未複製外部原始碼）
     - gsplat v1.5.3 gsplat.rasterization（經 common/core/gs_render.py，github.com/nerfstudio-project/gsplat，Apache-2.0）
     - PyTorch：torch.cdist（精確模式）、torch.topk（GPU kNN）
     - SciPy cKDTree / scikit-learn NearestNeighbors（GPU kNN 失敗時的 CPU 備案）
     - OpenCV：cv2.resize、cv2.rectangle、cv2.polylines、cv2.putText（檢查圖）；NumPy
     - 方法：統計式離群點濾除 Rusu et al., RAS 2008（PCL StatisticalOutlierRemoval 的定義）
     - Morton 碼位元交錯的 magic number 寫法（F. Giesen, "Decoding Morton Codes", 2009，常見公開寫法）
  ② 本專題既有模組（先前階段撰寫）
     - common/core/gs_ply.py：read_ply、write_ply、Gaussians；common/core/gs_render.py（本階段新增）：GaussianRenderer、psnr
     - common/core/colmap_txt.py：read_model；common/core/charuco.py、common/core/geometry.py：板子外框、BOARD_TO_YUP
     - common/core/step.py、common/core/io_utils.py
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - 過濾流程、SOR 尺寸保護（自身 sor_protect_sigma × 最大軸長碰得到鄰居的不刪）、GPU kNN（Morton 排序 + 外擴候選 + 逐級放大 + 抽樣驗證）、物體區域 / 不透明區域 PSNR、逐步渲染診斷、
       裁切邊界檢查、裁切框下方診斷、檢查圖
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.charuco import CharucoBoard  # noqa: E402
from common.core.colmap_txt import read_model  # noqa: E402
from common.core.geometry import BOARD_TO_YUP  # noqa: E402
from common.core.gs_ply import Gaussians, read_ply, write_ply  # noqa: E402
from common.core.io_utils import imread, imwrite, load_json, rel, resolve_run, save_csv, step_dir  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

FACES = ("x_min", "x_max", "z_min", "z_max", "y_max")


# ---------------------------------------------------------------- kNN
CAND_BLOCK = 1 << 17          # 候選點每塊數量（cdist 輸出 = 批數 × 131072 × 4 bytes）


def _morton30(q):
    """q：(N, 3) int64、各軸 0–1023 → 30 bit Morton 碼（3 軸位元交錯：空間上相近的點，碼值也相近）。"""
    def spread(x):
        # [引用] 10 bit 位元交錯的常見 magic number 寫法（F. Giesen, "Decoding Morton Codes", 2009）
        x = (x | (x << 16)) & 0xFF0000FF
        x = (x | (x << 8)) & 0x0300F00F
        x = (x | (x << 4)) & 0x030C30C3
        x = (x | (x << 2)) & 0x09249249
        return x
    return spread(q[:, 0]) | (spread(q[:, 1]) << 1) | (spread(q[:, 2]) << 2)


def _knn_gpu(pts: np.ndarray, k: int, chunk: int, radius: float, n_verify: int, log) -> tuple[np.ndarray, dict]:
    """GPU 精確 kNN：Morton 排序 → 每批只和外框外擴 r 內的點比 → 第 k 鄰居 > r 的放大 r 重算（最後和全部點比）。

    正確性：查詢點在本批外框內，所以與它距離 ≤ r 的點必在「外框外擴 r」的候選中；
    若候選中的第 k 鄰居距離 ≤ r，最近的 k+1 個點（含自己）都在候選中，結果與暴力法相同。
    """
    import torch
    dev = "cuda"
    P = torch.from_numpy(np.ascontiguousarray(pts, np.float32)).to(dev)
    n = len(P)
    lo = P.min(0).values
    span = float((P.max(0).values - lo).max().clamp_min(1e-9))
    order = torch.argsort(_morton30(((P - lo) / span * 1023).long().clamp_(0, 1023)))
    S = P[order].contiguous()                         # Morton 順序
    del P

    def nearest(Q, C):
        """Q 到 C 的最近 k+1 個距離（含自己，由小到大）；C 分塊計算後合併。"""
        best = None
        for j in range(0, len(C), CAND_BLOCK):
            # [引用] torch.cdist 精確模式（不用矩陣乘法展開，避免 float32 在 mm 尺度的相消誤差）+ torch.topk
            d = torch.cdist(Q, C[j:j + CAND_BLOCK], compute_mode="donot_use_mm_for_euclid_dist")
            if best is not None:
                d = torch.cat([best, d], 1)
            best = torch.topk(d, min(k + 1, d.shape[1]), dim=1, largest=False).values
        return best

    md = torch.full((n,), float("nan"), device=dev)
    pending = torch.arange(n, device=dev)
    levels = []
    for r in (radius, 4 * radius, 16 * radius, None):  # None = 和全部點比
        if len(pending) == 0:
            break
        left = []
        for i in range(0, len(pending), chunk):
            ids = pending[i:i + chunk]
            Q = S[ids]
            if r is None:
                C = S
            else:
                bmin, bmax = Q.min(0).values - r, Q.max(0).values + r
                C = S[((S >= bmin) & (S <= bmax)).all(1)]
            best = nearest(Q, C)
            if best.shape[1] < k + 1:                 # 候選不足 k+1 個（含自己）
                left.append(ids)
                continue
            ok = torch.ones(len(ids), dtype=torch.bool, device=dev) if r is None else best[:, k] <= r
            md[ids[ok]] = best[ok, 1:].mean(1)
            if not bool(ok.all()):
                left.append(ids[~ok])
        n_left = sum(len(x) for x in left)
        levels.append({"radius_m": r, "queries": int(len(pending)), "resolved": int(len(pending) - n_left)})
        pending = torch.cat(left) if left else pending[:0]
    if len(pending):
        raise RuntimeError(f"{len(pending)} 點找不到 {k} 個鄰居")
    for lv in levels:
        rr = "全部點" if lv["radius_m"] is None else f"外擴 {lv['radius_m'] * 1000:.0f} mm"
        log.info(f"   GPU kNN {rr}：{lv['queries']} 點中 {lv['resolved']} 點確定")

    max_diff = None
    nv = min(int(n_verify), n)
    if nv > 0:                                        # 抽樣與全體暴力法比對
        sel = torch.randperm(n, generator=torch.Generator().manual_seed(0))[:nv].to(dev)
        ref = torch.cat([nearest(S[sel[i:i + chunk]], S)[:, 1:].mean(1) for i in range(0, nv, chunk)])
        max_diff = float((ref - md[sel]).abs().max())
    res = torch.empty(n, device=dev)
    res[order] = md
    out = res.cpu().numpy()
    del S, md, res
    torch.cuda.empty_cache()
    return out, {"levels": levels, "verify_samples": nv, "verify_max_diff_m": max_diff}


def knn_mean_dist(pts: np.ndarray, k: int, chunk: int, radius: float, n_verify: int, log) -> tuple[np.ndarray, str, dict]:
    """每點到最近 k 個鄰居（不含自己）的平均距離。先用 GPU（_knn_gpu），失敗才改 CPU KD-tree。"""
    try:
        import torch
        if not torch.cuda.is_available():
            raise RuntimeError("torch.cuda.is_available() = False")
        md, info = _knn_gpu(pts, k, chunk, radius, n_verify, log)
        return md, "GPU", info
    except Exception as e:  # noqa: BLE001  GPU 不可用或記憶體不足（torch.OutOfMemoryError）→ CPU
        log.warning(f"GPU kNN 失敗（{type(e).__name__}: {e}），改用 CPU KD-tree")
    try:
        from scipy.spatial import cKDTree
        # [引用] SciPy cKDTree.query：KD-tree 最近鄰（workers=-1 用全部 CPU 核心）
        d, _ = cKDTree(pts).query(pts, k=k + 1, workers=-1)
        return d[:, 1:].mean(1), "CPU (scipy)", {}
    except ImportError:
        from sklearn.neighbors import NearestNeighbors
        # [引用] scikit-learn NearestNeighbors：KD-tree 最近鄰
        d, _ = NearestNeighbors(n_neighbors=k + 1, n_jobs=-1).fit(pts).kneighbors(pts)
        return d[:, 1:].mean(1), "CPU (scikit-learn)", {}


# ---------------------------------------------------------------- 檢查圖
def draw_views(means: np.ndarray, rgb: np.ndarray, cut: np.ndarray, outline_w, crop, path: Path, panel: int = 800) -> None:
    """深色背景（白色物體才看得到）的俯視（x 右、z 下）/ 側視（x 右、y 上）；紅 = 被裁切框切到的高斯。"""
    if crop:
        lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
    else:
        lo, hi = np.percentile(means, 1, axis=0), np.percentile(means, 99, axis=0)
    pad = 0.1 * float((hi - lo).max())
    lo, hi = lo - pad, hi + pad
    bgr = (np.clip(rgb, 0, 1)[:, ::-1] * 255).astype(np.uint8)
    bgr[cut] = (0, 0, 255)

    def make(a: int, b: int, flip_v: bool, order_key: np.ndarray, title: str) -> np.ndarray:
        sc = (panel - 60) / max(hi[a] - lo[a], hi[b] - lo[b], 1e-9)

        def uv(q):
            u = 30 + (q[..., a] - lo[a]) * sc
            v = (q[..., b] - lo[b]) * sc
            return np.round(u).astype(int), np.round(panel - 30 - v if flip_v else 30 + v).astype(int)

        img = np.full((panel, panel, 3), 40, np.uint8)
        o = np.argsort(order_key)
        u, v = uv(means[o])
        ok = (u >= 0) & (u < panel) & (v >= 0) & (v < panel)
        img[v[ok], u[ok]] = bgr[o][ok]
        if crop:
            p0, p1 = uv(np.asarray(crop["min"], float)), uv(np.asarray(crop["max"], float))
            cv2.rectangle(img, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), (255, 170, 60), 1)
        if outline_w is not None:
            uu, vv = uv(np.vstack([outline_w, outline_w[:1]]))
            cv2.polylines(img, [np.stack([uu, vv], 1).astype(np.int32)], False, (0, 200, 0), 1)
        bar = int(round(0.1 * sc))
        cv2.line(img, (30, panel - 12), (30 + bar, panel - 12), (255, 255, 255), 2)
        cv2.putText(img, "10 cm", (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(img, title, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        return img

    top = make(0, 2, False, means[:, 1], "top: x right, z down (blue = crop, green = board, red = cut by crop)")
    side = make(0, 1, True, means[:, 2], "side: x right, y up (table = y 0)")
    imwrite(path, np.hstack([top, np.full((panel, 6, 3), 120, np.uint8), side]))


def draw_compare(rows: list[tuple[str, np.ndarray, np.ndarray, np.ndarray]], path: Path, tile_w: int = 600) -> None:
    out = []
    for name, gt, a, b in rows:
        tiles = []
        for img, label in ((gt, f"GT {name}"), (a, "before"), (b, "after cleanup")):
            t = cv2.resize((np.clip(img, 0, 1)[..., ::-1] * 255).astype(np.uint8),
                           (tile_w, int(round(img.shape[0] * tile_w / img.shape[1]))), interpolation=cv2.INTER_AREA)
            cv2.putText(t, label, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(t, label, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
            tiles.append(t)
        sep = np.full((tiles[0].shape[0], 6, 3), 255, np.uint8)
        out.append(np.hstack([tiles[0], sep, tiles[1], sep, tiles[2]]))
        out.append(np.full((6, out[-1].shape[1], 3), 255, np.uint8))
    imwrite(path, np.vstack(out))


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("cleanup", __doc__)
    log, P_, root, run = step.log, step.params, step.root, step.run_dir
    scene = step.cfg["scene"]
    crop = scene.get("crop")

    up = step.upstream("train")
    s10 = load_json(up / "stats.json")
    ply_in = up / s10.get("ply", "point_cloud.ply")
    s9 = resolve_run(step_dir(root, "align", step.key), s10.get("input_run"))
    log.info(f"S10 使用的 S9：{rel(s9, root)}")
    with step.stage("讀取 PLY"):
        g = read_ply(ply_in)
    log.info(f"輸入：{rel(ply_in, root)}，{len(g)} 顆高斯，{ply_in.stat().st_size / 1e6:.1f} MB")

    # ---- 1–3. 裁切、不透明度、尺度
    rows = [{"step": "輸入", "removed": 0, "remaining": len(g), "rule": ""}]
    keep = np.ones(len(g), bool)
    stage_keeps: list[tuple[str, np.ndarray]] = []    # 每一步之後保留的遮罩（逐步渲染診斷用）

    def apply(name: str, mask: np.ndarray, detail: str) -> None:
        nonlocal keep
        before = int(keep.sum())
        keep &= mask
        stage_keeps.append((name, keep.copy()))
        rows.append({"step": name, "removed": before - int(keep.sum()), "remaining": int(keep.sum()), "rule": detail})
        log.info(f"   {name}：刪 {before - int(keep.sum())}，剩 {int(keep.sum())}（{detail}）")

    with step.stage("裁切與過濾"):
        below_diag = None
        if crop:
            lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
            apply("裁切", np.all((g.means >= lo) & (g.means <= hi), 1), f"中心在 crop {lo.tolist()}–{hi.tolist()} m 內")
            # 診斷：x、z 在框內、y 在底面下方的高斯（桌面若被重建得比實際低，會在這裡被裁掉）
            bb = float(P_.get("below_crop_band_m", 0.05))
            m_xz = (g.means[:, 0] >= lo[0]) & (g.means[:, 0] <= hi[0]) & (g.means[:, 2] >= lo[2]) & (g.means[:, 2] <= hi[2])
            y = g.means[:, 1]
            a_in = g.alpha()
            bins, parts = [], []
            for j in range(int(round(bb / 0.01))):
                top, bot = lo[1] - 0.01 * j, lo[1] - 0.01 * (j + 1)
                m = m_xz & (y < top) & (y >= bot)
                bins.append({"y_from_m": bot, "y_to_m": top, "n": int(m.sum()), "n_alpha_gt_0.5": int((m & (a_in > 0.5)).sum())})
                parts.append(f"{bot * 100:+.0f}~{top * 100:+.0f} cm：{int(m.sum())}（alpha > 0.5：{int((m & (a_in > 0.5)).sum())}）")
            n_in = int((m_xz & (y >= lo[1]) & (y <= hi[1])).sum())
            below_diag = {"band_m": bb, "bins": bins, "n_inside_crop": n_in}
            log.info(f"   診斷（不是門檻）：框正下方被裁掉的高斯，依 y 分格 " + "、".join(parts)
                     + f"；框內共 {n_in}。若某一格很多，代表桌面被重建在比 y = 0 低的位置")
        else:
            log.warning("場景檔沒有 crop：不裁切")
        min_op, max_sc = float(P_.get("min_opacity", 0.005)), float(P_.get("max_scale_m", 0.5))
        apply("不透明度", g.alpha() >= min_op, f"sigmoid(opacity) ≥ {min_op}")
        apply("尺度", g.axis_lengths().max(1) <= max_sc, f"最大軸長 ≤ {max_sc} m")

    # ---- 4. 統計式離群點（GPU kNN）
    k, ratio = int(P_.get("sor_neighbors", 20)), float(P_.get("sor_std_ratio", 2.0))
    knn_device, knn_info = None, {}
    idx = np.flatnonzero(keep)
    if len(idx) > k + 1:
        with step.stage("統計式離群點（kNN）"):
            md, knn_device, knn_info = knn_mean_dist(g.means[idx], k, int(P_.get("knn_chunk", 1024)),
                                                     float(P_.get("knn_radius_m", 0.01)),
                                                     int(P_.get("knn_verify_samples", 2000)), log)
        if knn_info.get("verify_max_diff_m") is not None:
            dmax = knn_info["verify_max_diff_m"]
            step.check("kNN 抽樣驗證", dmax < 1e-6,
                       f"{knn_info['verify_samples']} 點與全體暴力法的最大差 {dmax * 1e6:.3f} µm（< 1 µm 代表分塊結果與暴力法相同）",
                       warn_only=True)
        thr = float(md.mean() + ratio * md.std())
        cand = md > thr                                       # SOR 候選（中心孤立）
        prot_sigma = float(P_.get("sor_protect_sigma", 0.0) or 0.0)
        smax = g.axis_lengths()[idx].max(1)                   # 自身最大軸長（σ）
        protect = cand & (md <= prot_sigma * smax) if prot_sigma > 0 else np.zeros_like(cand)
        drop_sor = cand & ~protect
        a_sub = g.alpha()[idx]

        def desc(m: np.ndarray) -> str:
            if not m.any():
                return "0 顆"
            return (f"{int(m.sum())} 顆（最大軸長中位數 {np.median(smax[m]) * 1000:.2f} mm、"
                    f"不透明度中位數 {np.median(a_sub[m]):.2f}）")
        log.info(f"   SOR 候選 {int(cand.sum())} 顆；尺寸保護（鄰居平均距離 ≤ {prot_sigma} × 最大軸長）：保留 {desc(protect)}；"
                 f"刪除 {desc(drop_sor)}")
        knn_info["sor"] = {"threshold_m": thr, "candidates": int(cand.sum()), "protected": int(protect.sum()),
                           "removed": int(drop_sor.sum()), "protect_sigma": prot_sigma}
        sor = np.ones(len(g), bool)
        sor[idx] = ~drop_sor
        apply("統計式離群點", sor, f"{k} 個鄰居平均距離 ≤ {thr * 1000:.2f} mm（平均 {md.mean() * 1000:.2f} + {ratio}σ；kNN {knn_device}）"
              + (f"，或 ≤ {prot_sigma} × 自身最大軸長（尺寸保護 {int(protect.sum())} 顆）" if prot_sigma > 0 else ""))
    gc = g.subset(keep)
    ok_n = step.check("清理後高斯數", len(gc) > 0, f"{len(gc)} 顆（原 {len(g)}，保留 {len(gc) / max(len(g), 1):.1%}）")
    save_csv(run / "filter_steps.csv", rows)
    if not ok_n:
        return step.finish({"input_run": up.name, "n_input": len(g), "n_cleaned": 0, "filter_steps": rows})
    write_ply(run / "cleaned.ply", gc)
    ply_mb = (run / "cleaned.ply").stat().st_size / 1e6

    # ---- 5. 裁切邊界
    alpha_c = gc.alpha()
    band, min_h = float(P_.get("crop_edge_band_m", 0.01)), float(P_.get("crop_edge_min_height_m", 0.02))
    cut = np.zeros(len(gc), bool)
    edge = {}
    if crop:
        lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
        above = (alpha_c > 0.5) & (gc.means[:, 1] > min_h)
        n_above = int(above.sum())
        near = {"x_min": gc.means[:, 0] < lo[0] + band, "x_max": gc.means[:, 0] > hi[0] - band,
                "z_min": gc.means[:, 2] < lo[2] + band, "z_max": gc.means[:, 2] > hi[2] - band,
                "y_max": gc.means[:, 1] > hi[1] - band}
        for f in FACES:
            m = above & near[f]
            cut |= m
            edge[f] = float(m.sum() / max(n_above, 1))
        worst = max(edge, key=edge.get)
        lim = float(P_.get("crop_edge_max_ratio", 0.01))
        step.check("裁切框邊界", edge[worst] <= lim,
                   f"桌面以上（y > {min_h} m）的 {n_above} 顆高斯中，貼在各面 {band * 100:.0f} cm 內的比例："
                   + "、".join(f"{f} {edge[f]:.2%}" for f in FACES) + f"（≤ {lim:.0%}；超過代表物體可能被切掉，放大 crop）",
                   warn_only=True)

    max_mb = float((step.cfg["params"].get("export") or {}).get("max_size_mb", 100))
    splat_mb = len(gc) * 32 / 1e6
    step.check("預估網頁模型大小", splat_mb <= max_mb, f".splat 約 {splat_mb:.1f} MB（每顆 32 bytes；≤ {max_mb} MB，正式門檻在 S14）",
               warn_only=True)

    # ---- 6. GPU 渲染比較（含逐步診斷）
    psnr_full = psnr_obj_before = psnr_obj_after = psnr_opq_before = psnr_opq_after = None
    by_step: list[dict] = []
    n_test = 0
    try:
        import torch
        has_gpu = torch.cuda.is_available()
    except ImportError:
        has_gpu = False
    if not has_gpu:
        step.check("清理前後渲染比較", False, "沒有 CUDA GPU，gsplat 無法渲染，跳過比較", warn_only=True)
    else:
        from common.core.gs_render import GaussianRenderer, psnr
        model = read_model(s9 / "sparse_aligned")
        img_dir = s9 / load_json(s9 / "stats.json").get("dataset_dir", "dataset") / "images"
        ims = sorted(model.images.values(), key=lambda im: im.name.replace("/", "__"))
        te = int(s10.get("test_every", 8))
        tests = ims[::te]                                    # 同 gsplat：依檔名排序，索引 % test_every == 0
        n_show = int(P_.get("render_views", 4))
        show = set(np.linspace(0, len(tests) - 1, min(n_show, len(tests))).round().astype(int).tolist())
        op_a = float(P_.get("opaque_alpha", 0.99))
        cams = [(model.cameras[im.camera_id].K(), im.R(), im.tvec) for im in tests]
        gts = [imread(img_dir / im.name.replace("/", "__"))[..., ::-1].copy() for im in tests]   # RGB uint8

        def score(gm: Gaussians, keep_show: bool):
            """渲染 gm 的所有測試視角 → 平均（整張、物體區域、不透明區域）PSNR 與要顯示的影像。"""
            r = GaussianRenderer(gm)
            vals, shown = [], {}
            for i, (K, R, t) in enumerate(cams):
                gt = gts[i].astype(np.float32) / 255.0
                rgb, _ = r.render(K, R, t, gt.shape[1], gt.shape[0])
                vals.append((psnr(rgb, gt), psnr(rgb, gt, masks[i]), psnr(rgb, gt, opaque[i])))
                if keep_show and i in show:
                    shown[i] = rgb
            del r
            torch.cuda.empty_cache()
            with warnings.catch_warnings():               # 某一欄全部是 NaN（沒有不透明像素）時不印警告
                warnings.simplefilter("ignore", RuntimeWarning)
                return np.nanmean(np.array(vals, float), 0), shown

        with step.stage("GPU 渲染比較"):
            # 物體區域 / 不透明區域遮罩 = 清理後模型的 alpha
            r = GaussianRenderer(gc)
            masks, opaque = [], []
            for i, (K, R, t) in enumerate(cams):
                _, alpha = r.render(K, R, t, gts[i].shape[1], gts[i].shape[0])
                masks.append(alpha > 0.5)
                opaque.append(alpha > op_a)
            del r
            # 清理前、每一步之後（最後一步 = cleaned.ply）各渲染一次
            plan = [("清理前", None)] + stage_keeps
            shown_before = shown_after = {}
            prev = None
            for j, (nm, km) in enumerate(plan):
                last = j == len(plan) - 1
                gm = g if km is None else (gc if last else g.subset(km))   # 中間步驟用到才建立，減少記憶體
                m, shown = score(gm, j == 0 or last)
                if j == 0:
                    shown_before = shown
                if last:
                    shown_after = shown
                by_step.append({"step": "輸入" if j == 0 else nm, "n": len(gm), "psnr_full_db": m[0],
                                "psnr_object_db": m[1], "psnr_opaque_db": m[2]})
                d = "" if prev is None else f"（較前一步：物體區域 {m[1] - prev[1]:+.2f}、不透明區域 {m[2] - prev[2]:+.2f} dB）"
                log.info(f"   診斷 {nm}{'' if j == 0 else '後'}（{len(gm)} 顆）：整張 {m[0]:.2f}、物體區域 {m[1]:.2f}、"
                         f"不透明區域 {m[2]:.2f} dB{d}")
                prev = m
                if gm is not g and gm is not gc:
                    del gm
        n_test = len(tests)
        log.info(f"   （物體區域 = 清理後 alpha > 0.5，平均佔畫面 {np.mean([x.mean() for x in masks]):.1%}；"
                 f"不透明區域 = alpha > {op_a}，平均佔畫面 {np.mean([x.mean() for x in opaque]):.1%}）")
        fig_rows = [(tests[i].name.split("/")[-1].replace(".jpg", "") + f" {tests[i].name.split('/')[0]}",
                     gts[i].astype(np.float32) / 255.0, shown_before[i], shown_after[i]) for i in sorted(show)]
        for row in rows:                                 # filter_steps.csv 加上各步之後的 PSNR
            row.update({kk: vv for kk, vv in next(b for b in by_step if b["step"] == row["step"]).items()
                        if kk.startswith("psnr")})
        save_csv(run / "filter_steps.csv", rows)
        psnr_full = float(by_step[0]["psnr_full_db"])
        psnr_obj_before, psnr_obj_after = float(by_step[0]["psnr_object_db"]), float(by_step[-1]["psnr_object_db"])
        mask_ratio = float(np.mean([x.mean() for x in masks]))
        s10_psnr = s10.get("psnr")
        if s10_psnr is not None:
            step.check("渲染一致性", abs(psnr_full - s10_psnr) < 0.1,
                       f"原始模型測試視角 PSNR {psnr_full:.2f} dB vs S10 {s10_psnr:.2f} dB（差 < 0.1 dB 代表相機與渲染設定一致）",
                       warn_only=True)
        opaque_ratio = float(np.mean([x.mean() for x in opaque]))
        psnr_opq_before, psnr_opq_after = float(by_step[0]["psnr_opaque_db"]), float(by_step[-1]["psnr_opaque_db"])
        drop = psnr_opq_before - psnr_opq_after
        lim = float(P_.get("max_psnr_drop_db", 0.3))
        # 2026-12-03 使用者同意：改用不透明區域（半透明處的顏色有一部分來自被裁掉的背景，清理後必然變暗，量不到物體受損）
        step.check("不透明區域 PSNR", drop <= lim,
                   f"清理前 {psnr_opq_before:.2f} dB → 清理後 {psnr_opq_after:.2f} dB（下降 {drop:+.2f} dB，≤ {lim} dB；"
                   f"不透明區域 = 清理後 alpha > {op_a}，平均佔畫面 {opaque_ratio:.1%}；{n_test} 張測試視角）", warn_only=True)
        log.info(f"   （只列出）物體區域 PSNR：清理前 {psnr_obj_before:.2f} dB → 清理後 {psnr_obj_after:.2f} dB"
                 f"（下降 {psnr_obj_before - psnr_obj_after:+.2f} dB；物體區域 = 清理後 alpha > 0.5，平均佔畫面 {mask_ratio:.1%}；"
                 "含半透明處，顏色有一部分來自被裁掉的背景，所以不判定）")
        draw_compare(fig_rows, run / "render_compare.jpg")

    # ---- 7. 檢查圖與統計
    outline_w = None
    align = load_json(s9 / "alignment.json") if (s9 / "alignment.json").exists() else {}
    if align.get("mode") == "charuco":
        board = CharucoBoard(step.cfg["board"])
        origin = board.center_mm if align.get("origin", "board_center") == "board_center" else board.obj_all[0]
        outline_w = (BOARD_TO_YUP @ ((board.outline_mm() - origin) / 1000.0).T).T
    vis = alpha_c > 0.5
    if vis.any():
        draw_views(gc.means[vis], gc.rgb()[vis], cut[vis], outline_w, crop, run / "cleanup_check.jpg")
    p1, p99 = np.percentile(gc.means, 1, axis=0), np.percentile(gc.means, 99, axis=0)
    log.info(f"cleaned.ply：{len(gc)} 顆、{ply_mb:.1f} MB；範圍（1–99 百分位）x {p1[0]:.3f}–{p99[0]:.3f}、"
             f"y {p1[1]:.3f}–{p99[1]:.3f}、z {p1[2]:.3f}–{p99[2]:.3f} m")
    log.info(f"GPU 使用：kNN {knn_device or '未執行'}、渲染 {'GPU' if has_gpu else '跳過（沒有 GPU）'}")
    stats = {"input_run": up.name, "align_run": s9.name, "n_input": len(g), "n_cleaned": len(gc),
             "keep_ratio": len(gc) / max(len(g), 1), "filter_steps": rows, "ply": "cleaned.ply", "ply_mb": ply_mb,
             "splat_mb_estimate": splat_mb, "crop": crop, "crop_edge_ratio": edge,
             "bounds_p1_m": p1, "bounds_p99_m": p99, "psnr_full_before": psnr_full,
             "psnr_object_before": psnr_obj_before, "psnr_object_after": psnr_obj_after,
             "psnr_opaque_before": psnr_opq_before, "psnr_opaque_after": psnr_opq_after, "n_test_views": n_test,
             "psnr_by_step": by_step, "below_crop": below_diag, "knn": knn_info,
             "gpu_used": {"knn": knn_device, "render": bool(has_gpu)}}
    log.info(f"輸出：{rel(run / 'cleaned.ply', root)}（S11 / S14）、cleanup_check.jpg、render_compare.jpg")
    return step.finish(stats)


if __name__ == "__main__":
    main_guard(main)
