"""S11 第 2 版：稠密重建（伺服器端，GPU）—— COLMAP MVS 稠密點雲與網格，作為 3DGS 之外的獨立幾何參考

用途（HQ_PLAN.md E 階段，2026-12-12 使用者同意）：
  3DGS 適合看，幾何不一定準（桌面多層半透明、S11 量到桌面在 −3.7 mm）。以 COLMAP 的 PatchMatch 多視角立體產生稠密點雲與網格：
  1. 第二個物體尺寸量測來源（和 S11 的 3DGS 量測互相驗證）；
  2. 獨立驗證 S9 對齊（板子範圍的稠密點應在 y = 0）；
  3. 網格（古蹟紀錄、之後碰撞網格的基礎）。
  不是 S11 的門檻，不影響 S12 / S14。

輸入：
  S9 run（預設 latest.txt，可用 --input-run 指定）：dataset/（去畸變 PINHOLE 影像 + 公尺、Y 朝上的二進位模型）、sparse_aligned/、stats.json
  （比較用，沒有也能執行）S11 latest 的 metrics.json（3DGS 量到的尺寸）、S12 latest 的 cleaned.ply
  config/pipeline.yaml 的 colmap.bin 與 dense；config/params.yaml 的 dense 與 evaluate（量測參數同 S11）；場景檔的 crop

輸出（output/11_dense/<scene>/run_*/）：
  dense/                         COLMAP 工作區（images、sparse、stereo/ 深度圖與法向量圖、fused.ply、meshed-*.ply）
  fused_crop.ply                 crop 內的稠密點（公尺、Y 朝上，含法向量與顏色）
  mesh_poisson_crop.ply、mesh_delaunay_crop.ply   crop 內的網格
  dense_measure.jpg、dense_compare.jpg、components.csv
  stats.json、checks.json、timing.json、config_used.yaml、run.log、logs/*.log（含 help_<指令>.log）

範例：
  python S11/dense.py --scene box_001
  python S11/dense.py --scene box_001 --reuse-dense run_20261212_101500    # 沿用之前的 dense/（不重跑 COLMAP），只重做裁切與分析
  python S11/dense.py --scene box_001 --set "pipeline.dense.meshers=[poisson]"

結束碼：0 = 通過（crop 內稠密點數、找到物體、至少一種網格）；2 = 未通過；1 = 執行錯誤（COLMAP 參數名稱不符、patch match / 融合失敗）。
GPU：patch_match_stereo（COLMAP CUDA，沒有 CPU 版）、3DGS ↔ 稠密點最近鄰、點投影檢查圖（PyTorch）。
     image_undistorter、stereo_fusion、poisson_mesher、delaunay_mesher 是 COLMAP 的 CPU 實作（沒有 GPU 版）。

程式來源：
  ① 外部套件 / GitHub 倉庫（以子行程呼叫或呼叫函式，未複製外部原始碼）
     - COLMAP 4.2.1（github.com/colmap/colmap，conda-forge CUDA 版，BSD）：image_undistorter、patch_match_stereo、
       stereo_fusion、poisson_mesher、delaunay_mesher（流程依 COLMAP 文件的 dense reconstruction 步驟）
     - 方法：PatchMatch MVS（Schönberger et al., "Pixelwise View Selection for Unstructured Multi-View Stereo," ECCV 2016）；
       Screened Poisson（Kazhdan & Hoppe, ACM TOG 2013）；Delaunay 網格（COLMAP 實作，引用待以原始碼確認）
     - PyTorch（GPU 最近鄰、點投影，經 common/core/pointcloud.py）；NumPy；OpenCV（cv2.resize、cv2.putText）；Python re
  ② 本專題既有模組（先前階段撰寫）
     - common/core/step.py、common/core/io_utils.py、common/core/gs_ply.py（read_ply）
     - common/core/views.py（REFACTOR_PLAN P1 新增）：test_views、pick_evenly（測試視角與實拍，取代本檔原本的 read_model + imread）
     - common/core/knn.py（P1 自 pointcloud.py 移出）：nn_dist_gpu
     - common/core/colmap_cli.py（check_plan：`colmap <指令> -h` 參數名稱比對；原本寫在本檔，B 階段移出與 S8 共用）
     - common/core/measure.py（segment_objects、box_distance、draw_check：S11 evaluate.py 的量測，第 2 版移出共用）
     - common/core/pointcloud.py（本階段新增：PLY 讀寫、裁切、點投影、網格取樣）
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - 流程與進度顯示、裁切、板子平面與桌面高度檢查（含板子外圍桌面）、3DGS ↔ 稠密點距離統計、檢查圖
     - test_every_for（P1 修正：測試視角的 test_every 以 S10 latest run 為準，原本讀 pipeline.yaml）
"""
from __future__ import annotations

import re
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.colmap_cli import check_plan  # noqa: E402
from common.core.gs_ply import read_ply  # noqa: E402
from common.core.io_utils import imwrite, load_json, rel, resolve_path, resolve_run, save_csv, step_dir  # noqa: E402
from common.core.knn import nn_dist_gpu  # noqa: E402
from common.core.measure import box_distance, draw_check, segment_objects  # noqa: E402
from common.core.pointcloud import (colors01, crop_mesh, headlight_shade, in_box, read_ply_any,  # noqa: E402
                                    render_points, sample_mesh, write_ply_any, xyz)
from common.core.step import Step, main_guard  # noqa: E402
from common.core.views import pick_evenly, test_views  # noqa: E402

MESHERS = ("poisson", "delaunay")


def test_every_for(root: Path, key: str, s9_name: str, cfg: dict) -> tuple[int, str]:
    """測試視角的 test_every（REFACTOR_PLAN P1 修正）：
    以 S10 latest run 實際用的值為準（它的 input_run 必須是同一個 S9 run）；找不到時才用 pipeline.yaml 的 trainer.test_every。
    原本直接讀 pipeline.yaml，若 S10 run 是以 --set 改過 test_every 訓練的，檢查圖會挑到訓練視角。"""
    try:
        s10 = resolve_run(step_dir(root, "train", key), None)
        st = load_json(s10 / "stats.json")
        if st.get("input_run") == s9_name and st.get("test_every"):
            return int(st["test_every"]), f"S10 {s10.name}"
    except (FileNotFoundError, ValueError, KeyError):
        pass
    return int((cfg["pipeline"].get("trainer") or {}).get("test_every", 8)), "pipeline.yaml trainer.test_every（S10 latest 不是用本次 S9）"


def add_args(ap) -> None:
    ap.add_argument("--reuse-dense", metavar="RUN",
                    help="沿用 output/11_dense/<scene>/RUN/dense/（不重跑 COLMAP 與網格），只重做裁切與分析")


# ---------------------------------------------------------------- COLMAP
def progress_printer(label: str, pattern: str, every: int):
    """COLMAP 進度行（例：Processing view 12 / 120）每 every 個印一次；編號變小時視為下一輪（patch match 的幾何一致性輪）。"""
    rx = re.compile(pattern)
    st = {"round": 1, "last": 0, "t0": time.time()}

    def on_line(line: str) -> None:
        m = rx.search(line)
        if not m:
            return
        i, n = int(m.group(1)), int(m.group(2))
        if i < st["last"]:
            st["round"] += 1
        st["last"] = i
        if i == 1 or i % every == 0 or i == n:
            print(f"   │ {label} 第 {st['round']} 輪 {i}/{n}（已 {(time.time() - st['t0']) / 60:.1f} 分鐘）", flush=True)
    return on_line


# ---------------------------------------------------------------- 小工具
def dist_summary(d: np.ndarray) -> dict:
    d = d[np.isfinite(d)]
    if len(d) == 0:
        return {"n": 0}
    return {"n": int(len(d)), "median_mm": float(np.median(d) * 1000), "p90_mm": float(np.percentile(d, 90) * 1000),
            "mean_mm": float(d.mean() * 1000)}


def fmt_dist(s: dict) -> str:
    return "—" if not s.get("n") else f"中位數 {s['median_mm']:.2f} mm、90% {s['p90_mm']:.2f} mm（{s['n']:,} 點）"


def to_bgr8(rgb01: np.ndarray) -> np.ndarray:
    return (np.clip(rgb01, 0, 1)[..., ::-1] * 255).astype(np.uint8)


def compose_rows(rows: list[list[tuple[np.ndarray, str]]], tile_w: int = 640) -> np.ndarray:
    out = []
    for row in rows:
        tiles = []
        for img, lab in row:
            t = cv2.resize(img, (tile_w, int(round(img.shape[0] * tile_w / img.shape[1]))), interpolation=cv2.INTER_AREA)
            cv2.putText(t, lab, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(t, lab, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
            tiles.append(t)
        sep = np.full((tiles[0].shape[0], 6, 3), 255, np.uint8)
        line = tiles[0]
        for t in tiles[1:]:
            line = np.hstack([line, sep, t])
        out += [line, np.full((6, line.shape[1], 3), 255, np.uint8)]
    width = max(r.shape[1] for r in out)
    out = [np.pad(r, ((0, 0), (0, width - r.shape[1]), (0, 0)), constant_values=255) for r in out]
    return np.vstack(out)


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("dense", __doc__, extra_args=add_args)
    log, P_, root, run, key, a = step.log, step.params, step.root, step.run_dir, step.key, step.args
    cfg = step.cfg
    dp = cfg["pipeline"].get("dense") or {}
    cp = cfg["pipeline"].get("colmap") or {}
    ev = cfg["params"].get("evaluate") or {}
    scene = cfg["scene"]
    crop = scene.get("crop")
    if not crop:
        return step.fail("場景檔沒有 crop（dense.py 以它裁切稠密點與網格）")
    meshers = [str(m) for m in (dp.get("meshers") or [])]
    if any(m not in MESHERS for m in meshers):
        return step.fail(f"pipeline.dense.meshers 只支援 {list(MESHERS)}：{meshers}")

    s9 = step.upstream("align")
    s9st = load_json(s9 / "stats.json")
    ds = s9 / s9st.get("dataset_dir", "dataset")
    if not (ds / "images").is_dir() or not (ds / "sparse" / "0").is_dir():
        return step.fail(f"{rel(ds, root)} 沒有 images/ 或 sparse/0/（S9 的 dataset/）")
    try:
        import torch
        has_gpu = torch.cuda.is_available()
    except ImportError:
        has_gpu = False
    gpu_used: dict = {"patch_match_stereo": None, "nn": False, "render": False,
                      "cpu_only_colmap": ["image_undistorter", "stereo_fusion"] + [f"{m}_mesher" for m in meshers]}

    # ---- 1–4. COLMAP（或沿用之前的工作區）
    ws = run / "dense"
    reused = None
    if a.reuse_dense:
        prev = resolve_run(step.sdir, a.reuse_dense)
        ws = prev / "dense"
        if not (ws / "fused.ply").exists():
            return step.fail(f"{rel(ws / 'fused.ply', root)} 不存在，無法沿用")
        pst = load_json(prev / "stats.json") if (prev / "stats.json").exists() else {}
        if pst.get("input_run") and pst["input_run"] != s9.name:
            log.warning(f"沿用的 {prev.name} 是用 S9 {pst['input_run']} 做的，本次 S9 是 {s9.name}；稠密點以沿用的工作區為準")
        gpu_used["patch_match_stereo"] = (pst.get("gpu_used") or {}).get("patch_match_stereo")
        reused = prev.name
        log.info(f"沿用 {rel(ws, root)}：不重跑 COLMAP 與網格，只重做裁切與分析")
    else:
        colmap = resolve_path(cp.get("bin", "colmap"), root)
        if not colmap.exists() and shutil.which(str(cp.get("bin", "colmap"))) is None:
            return step.fail(f"找不到 COLMAP：{colmap}（config/pipeline.yaml 的 colmap.bin）")

        def cmd(sub: str, *args) -> list:
            return [colmap, sub, *args, "--log_target", "stderr"]

        fused = ws / "fused.ply"
        poisson_in = run / "fused_crop.ply" if str(dp.get("poisson_input", "crop")) == "crop" else fused
        plan = {
            "image_undistorter": ["--image_path", ds / "images", "--input_path", ds / "sparse" / "0", "--output_path", ws,
                                  "--output_type", "COLMAP", *[str(x) for x in dp.get("undistorter_args") or []]],
            "patch_match_stereo": ["--workspace_path", ws, "--workspace_format", "COLMAP",
                                   *[str(x) for x in dp.get("patch_match_args") or []]],
            "stereo_fusion": ["--workspace_path", ws, "--workspace_format", "COLMAP",
                              "--input_type", str(dp.get("fusion_input_type", "geometric")), "--output_path", fused,
                              *[str(x) for x in dp.get("fusion_args") or []]],
        }
        if "poisson" in meshers:
            plan["poisson_mesher"] = ["--input_path", poisson_in, "--output_path", ws / "meshed-poisson.ply",
                                      *[str(x) for x in dp.get("poisson_args") or []]]
        if "delaunay" in meshers:
            plan["delaunay_mesher"] = ["--input_path", ws, "--input_type", "dense", "--output_path", ws / "meshed-delaunay.ply",
                                       *[str(x) for x in dp.get("delaunay_args") or []]]

        # 0. 參數名稱檢查（CLAUDE.md：COLMAP 參數名稱要以 -h 確認）
        with step.stage("COLMAP 參數檢查（-h）"):
            bad_map = check_plan(colmap, plan, run / "logs")
            if "delaunay_mesher" in bad_map:                # 選用的網格：只警告並略過
                log.warning(f"delaunay_mesher 參數不符，略過 Delaunay 網格：{bad_map.pop('delaunay_mesher')}"
                            "（logs/help_delaunay_mesher.log）")
                meshers.remove("delaunay")
                plan.pop("delaunay_mesher")
            bad = [f"{sub}：{hint}" for sub, hint in bad_map.items()]
            if not step.check("COLMAP 參數名稱", not bad,
                              "全部存在（" + "、".join(plan) + "）" if not bad else "不存在：" + "｜".join(bad)):
                return step.fail("COLMAP 參數名稱不符（見上方；-h 輸出在 logs/help_<指令>.log），請修改 config/pipeline.yaml 的 dense")

        # 1. 工作區
        with step.stage("工作區（image_undistorter，CPU）"):
            if step.run_cmd(cmd("image_undistorter", *plan["image_undistorter"]), "image_undistorter", check=False) != 0:
                return step.fail("image_undistorter 失敗，詳見 logs/image_undistorter.log")
        n_img = len([p for p in (ws / "images").iterdir() if p.is_file()]) if (ws / "images").is_dir() else 0
        log.info(f"工作區：{rel(ws, root)}，{n_img} 張影像")

        # 2. 深度圖（GPU）
        with step.stage("深度圖（patch_match_stereo，GPU）"):
            code = step.run_cmd(cmd("patch_match_stereo", *plan["patch_match_stereo"]), "patch_match_stereo", check=False,
                                on_line=progress_printer("patch match", r"Processing view (\d+)\s*/\s*(\d+)", 10))
            if code != 0:
                return step.fail("patch_match_stereo 失敗（沒有 CPU 版）。常見原因：COLMAP 沒有編入 CUDA、GPU 記憶體不足"
                                 "（可改 PatchMatchStereo.max_image_size 1024）；詳見 logs/patch_match_stereo.log")
            gpu_used["patch_match_stereo"] = True
        dm = ws / "stereo" / "depth_maps"
        n_depth = len(list(dm.glob("*.bin"))) if dm.is_dir() else 0
        log.info(f"深度圖檔案：{n_depth} 個（{rel(dm, root)}）")

        # 3. 融合
        with step.stage("融合（stereo_fusion，CPU）"):
            code = step.run_cmd(cmd("stereo_fusion", *plan["stereo_fusion"]), "stereo_fusion", check=False,
                                on_line=progress_printer("fusion", r"Fusing image \[(\d+)\s*/\s*(\d+)\]", 20))
            if code != 0 or not fused.exists():
                return step.fail("stereo_fusion 失敗或沒有輸出 fused.ply，詳見 logs/stereo_fusion.log")

    # ---- 5. 讀取與裁切稠密點
    with step.stage("讀取與裁切稠密點"):
        fv = read_ply_any(ws / "fused.ply")["vertex"]
        keep = in_box(xyz(fv), crop)
        cv_ = fv[keep]
        write_ply_any(run / "fused_crop.ply", cv_)
    n_fused, n_crop = len(fv), int(keep.sum())
    del fv, keep
    min_pts = int(P_.get("min_points_in_crop", 100000))
    step.check("crop 內稠密點數", n_crop >= min_pts,
               f"{n_crop:,}（≥ {min_pts:,}）；fused.ply 全部 {n_fused:,} 點；欄位 {list(cv_.dtype.names)}")
    Pc = xyz(cv_)
    Cc = colors01(cv_)
    if Cc is None:
        Cc = np.full((len(Pc), 3), 0.7, np.float32)

    # ---- 6. 網格
    meshes: dict[str, dict] = {}
    if not reused:
        for m in meshers:
            with step.stage(f"網格（{m}_mesher，CPU）"):
                code = step.run_cmd(cmd(f"{m}_mesher", *plan[f"{m}_mesher"]), f"{m}_mesher", check=False)
            if code != 0:
                log.warning(f"{m}_mesher 失敗（結束碼 {code}），略過；詳見 logs/{m}_mesher.log"
                            + ("（Delaunay 需要 COLMAP 編入 CGAL）" if m == "delaunay" else ""))
                meshes[m] = {"ok": False, "exit_code": code}
    with step.stage("裁切網格"):
        for m in meshers:
            src = ws / f"meshed-{m}.ply"
            if not src.exists():
                meshes.setdefault(m, {"ok": False, "reason": "沒有輸出檔"})
                continue
            mp = read_ply_any(src)
            if mp["faces"] is None or mp["vertex"] is None:
                meshes[m] = {"ok": False, "reason": "PLY 沒有 vertex / face"}
                continue
            kv = in_box(xyz(mp["vertex"]), crop)
            cvtx, cf = crop_mesh(mp["vertex"], mp["faces"], kv)
            out = run / f"mesh_{m}_crop.ply"
            write_ply_any(out, cvtx, cf)
            meshes[m] = {"ok": True, "vertices": int(len(mp["vertex"])), "faces": int(len(mp["faces"])),
                         "crop_vertices": int(len(cvtx)), "crop_faces": int(len(cf)), "file": out.name,
                         "mb": round(out.stat().st_size / 1e6, 1)}
            log.info(f"   {m}：{len(mp['faces']):,} 面 → crop 內 {len(cf):,} 面、{len(cvtx):,} 頂點（{out.name}，{meshes[m]['mb']} MB）")
    ok_mesh = [m for m in meshers if meshes.get(m, {}).get("crop_faces", 0) > 0]
    step.check("網格", bool(ok_mesh),
               (f"成功：{ok_mesh}" if ok_mesh else "沒有可用的網格")
               + (f"；失敗：{[m for m in meshers if m not in ok_mesh]}" if len(ok_mesh) < len(meshers) else ""),
               warn_only=not meshers)
    if not reused and not P_.get("keep_depth_maps", True):
        for sub in ("depth_maps", "normal_maps", "consistency_graphs"):
            shutil.rmtree(ws / "stereo" / sub, ignore_errors=True)
        log.info("keep_depth_maps: false → 已刪除 dense/stereo/ 的深度圖、法向量圖、一致性圖")

    # ---- 7. 物體量測（同 S11 evaluate.py 的做法）
    min_h, table_y = float(ev.get("object_min_height_m", 0.01)), float(ev.get("table_y_m", 0.0))
    cell, min_cnt = float(ev.get("grid_cell_m", 0.005)), int(ev.get("grid_min_count", 3))
    n_list = int(ev.get("list_components", 5))
    pct = tuple(float(x) for x in ev.get("dim_percentile", [0.5, 99.5]))
    with step.stage("量測物體（稠密點）"):
        sel = Pc[:, 1] > table_y + min_h
        pts, rgb = Pc[sel], Cc[sel]
        log.info(f"   高於桌面 {min_h * 100:.0f} cm 的稠密點：{len(pts):,}")
        comps, best, chosen = segment_objects(pts, table_y, cell, min_cnt, n_list, pct)
        ok_obj = step.check("找到物體", best is not None and best["n"] >= 100,
                            f"最大的一團 {best['n']:,} 點（≥ 100）；共 {len(comps)} 團列入" if best
                            else "高於桌面的稠密點不足 100 或沒有連通區域")
    rows = []
    for i, c in enumerate(comps):
        rows.append({"rank": i + 1, "n": c["n"], "center_x_m": c["center_xz_m"][0], "center_z_m": c["center_xz_m"][1],
                     "length_mm": c["length_m"] * 1000, "width_mm": c["width_m"] * 1000, "height_mm": c["height_m"] * 1000,
                     "yaw_deg": c["yaw_deg"], "measured": c is best})
        log.info(f"   #{i + 1}：{c['n']:,} 點，中心 x {c['center_xz_m'][0]:+.3f}、z {c['center_xz_m'][1]:+.3f} m，"
                 f"{c['length_m'] * 1000:.1f} × {c['width_m'] * 1000:.1f} × 高 {c['height_m'] * 1000:.1f} mm"
                 + ("  ← 量測對象" if c is best else ""))
    save_csv(run / "components.csv", rows)

    obj, vs_gs, ring, board = None, None, None, None
    dmax = None
    if ok_obj:
        dims = [best["length_m"] * 1000, best["width_m"] * 1000, best["height_m"] * 1000]
        obj = {"length_mm": dims[0], "width_mm": dims[1], "height_mm": dims[2], "n_points": best["n"],
               "center_xz_m": best["center_xz_m"], "yaw_deg": best["yaw_deg"], "top_y_m": best["top_y_m"]}
        log.info(f"物體尺寸（稠密點）：長 {dims[0]:.1f}、寬 {dims[1]:.1f}、高 {dims[2]:.1f} mm（俯視方向 {best['yaw_deg']:.1f}°）")
        # 和 S11（3DGS）的量測比較
        try:
            s11 = resolve_run(step_dir(root, "evaluate", key), None)
            s11o = load_json(s11 / "metrics.json").get("object")
        except Exception:  # noqa: BLE001  沒有 S11 結果時只略過比較
            s11, s11o = None, None
        if s11o:
            gs = [s11o["length_mm"], s11o["width_mm"], s11o["height_mm"]]
            diff = [d - g for d, g in zip(dims, gs)]
            dpct = [abs(x) / g * 100 for x, g in zip(diff, gs)]
            vs_gs = {"s11_run": s11.name, "gs_mm": gs, "diff_mm": diff, "diff_pct": dpct}
            lim = float(P_.get("max_dim_diff_pct", 3.0))
            step.check("物體尺寸 vs S11（3DGS）", max(dpct) <= lim,
                       f"稠密點 {dims[0]:.1f} × {dims[1]:.1f} × {dims[2]:.1f} vs 3DGS {gs[0]:.1f} × {gs[1]:.1f} × {gs[2]:.1f} mm"
                       f"（S11 {s11.name}），差 " + " / ".join(f"{x:+.1f} mm" for x in diff)
                       + f"，最大 {max(dpct):.2f}%（≤ {lim}%；兩者都不是真值）", warn_only=True)
        else:
            log.info("   （沒有 S11 的量測結果，略過與 3DGS 的比較）")
        ref = (scene.get("measured") or {}).get("object_dims_mm")
        if ref:
            r = sorted([float(x) for x in ref], reverse=True)
            mm = sorted(dims, reverse=True)
            obj["err_vs_measured_pct"] = [abs(x - y) / y * 100 for x, y in zip(mm, r)]
            log.info("   （只列出）與實測尺寸的誤差：" + " / ".join(f"{e:.2f}%" for e in obj["err_vs_measured_pct"]))
        # 物體周圍 1–3 cm 的桌面高度（同 S11 的定義）
        dmax = box_distance(Pc[:, [0, 2]], best)
        rm = (dmax > 0.01) & (dmax <= 0.03) & (Pc[:, 1] <= table_y + min_h) & (Pc[:, 1] >= table_y - 0.03)
        if rm.sum() >= 50:
            ring = {"n": int(rm.sum()), "y_median_mm": float(np.median(Pc[rm, 1]) * 1000)}
            log.info(f"   （只列出）物體周圍 1–3 cm 桌面稠密點 {ring['n']:,} 點，y 中位數 {ring['y_median_mm']:+.2f} mm")

    # ---- 8. 板子平面（獨立於 S9 的對齊驗證）
    b = s9st.get("board") or {}
    origin = (scene.get("align") or {}).get("origin", "board_center")
    if b and origin == "board_center":
        margin, band = float(P_.get("board_margin_m", 0.01)), float(P_.get("board_band_m", 0.02))
        hx = b["squares_x"] * b["square_length_mm"] / 2000 - margin      # 世界 x = 板子 x（squares_x 方向）
        hz = b["squares_y"] * b["square_length_mm"] / 2000 - margin      # 世界 z = 板子 y（squares_y 方向）
        bm = (np.abs(Pc[:, 0]) <= hx) & (np.abs(Pc[:, 2]) <= hz) & (np.abs(Pc[:, 1]) < band)
        if bm.sum() >= 1000:
            yb = Pc[bm, 1]
            med = float(np.median(yb))
            mad = float(1.4826 * np.median(np.abs(yb - med)))
            A = np.c_[Pc[bm, 0], Pc[bm, 2], np.ones(int(bm.sum()))]
            coef, *_ = np.linalg.lstsq(A, yb, rcond=None)                 # 平面 y = a·x + b·z + c
            tilt = float(np.degrees(np.arctan(np.hypot(coef[0], coef[1]))))
            board = {"n": int(bm.sum()), "y_median_mm": med * 1000, "y_robust_std_mm": mad * 1000, "tilt_deg": tilt,
                     "region_m": [2 * hx, 2 * hz]}
            # 板子外圍 1–3 cm 的桌面（只列出）：和板面比，分辨「板子有厚度」（外圍桌面也低）與「桌面不平」（外圍桌面 ≈ 板面）
            fx, fz = hx + margin, hz + margin                                  # 板子實際外框的半寬
            ox = np.maximum(np.abs(Pc[:, 0]) - fx, np.abs(Pc[:, 2]) - fz)      # 到板子外框的距離（外為正）
            om = (ox > 0.01) & (ox <= 0.03) & (Pc[:, 1] > -0.03) & (Pc[:, 1] < 0.01)
            if dmax is not None:
                om &= dmax > 0.03                                              # 排除物體周圍
            if om.sum() >= 1000:
                board["outside_ring"] = {"n": int(om.sum()), "y_median_mm": float(np.median(Pc[om, 1]) * 1000)}
                log.info(f"   （只列出）板子外圍 1–3 cm 桌面稠密點 {int(om.sum()):,} 點，y 中位數 "
                         f"{board['outside_ring']['y_median_mm']:+.2f} mm（板面 {med * 1000:+.2f} mm；"
                         "兩者差 ≈ 板子厚度，若接近 0 則是桌面本身不平）")
            lim_b = float(P_.get("board_plane_max_offset_mm", 2.0))
            step.check("板子平面高度（S9 對齊驗證）", abs(med) * 1000 <= lim_b,
                       f"板子範圍 {2 * hx * 1000:.0f} × {2 * hz * 1000:.0f} mm 內 {bm.sum():,} 點：y 中位數 {med * 1000:+.2f} mm"
                       f"（|·| ≤ {lim_b} mm）、離散（1.4826·MAD）{mad * 1000:.2f} mm、平面傾斜 {tilt:.3f}°", warn_only=True)
        else:
            log.info(f"   （板子範圍內稠密點只有 {int(bm.sum())} 點，略過板子平面檢查）")
    else:
        log.info("   （S9 沒有板子資訊或原點不是板子中心，略過板子平面檢查）")

    # 量測檢查圖
    if ok_obj:
        ctx = (dmax <= 0.03) & (Pc[:, 1] >= table_y - 0.03) & (Pc[:, 1] <= best["top_y_m"] + 0.04)
        chosen_full = np.zeros(len(Pc), bool)
        chosen_full[np.flatnonzero(sel)[chosen]] = True
        ctx &= ~chosen_full
        draw_check(pts, rgb, chosen, comps, best, Pc[ctx], Cc[ctx], table_y, crop, run / "dense_measure.jpg",
                   unit="dense points")

    # ---- 9. 3DGS ↔ 稠密點距離（GPU）
    nn = None
    if has_gpu and ok_obj:
        try:
            s12 = resolve_run(step_dir(root, "cleanup", key), None)
            s12st = load_json(s12 / "stats.json")
        except Exception:  # noqa: BLE001
            s12 = None
        if s12 is not None:
            try:
                with step.stage("3DGS ↔ 稠密點距離（GPU）"):
                    if s12st.get("align_run") and s12st["align_run"] != s9.name:
                        log.warning(f"S12 {s12.name} 的 S9 是 {s12st['align_run']}，本次 S9 是 {s9.name}（座標可能不同）")
                    g = read_ply(s12 / s12st.get("ply", "cleaned.ply"))
                    m = (g.alpha() >= float(ev.get("object_min_alpha", 0.5))) & in_box(g.means, crop)
                    Q = np.asarray(g.means[m], np.float64)
                    rad = float(P_.get("nn_radius_m", 0.01))
                    d_gs = nn_dist_gpu(Q, Pc, rad)              # 3DGS 高斯中心 → 最近稠密點
                    d_mvs = nn_dist_gpu(Pc, Q, rad)             # 稠密點 → 最近高斯中心
                    q_box = (box_distance(Q[:, [0, 2]], best) <= 0.02) & (Q[:, 1] > table_y + min_h)
                    p_box = (dmax <= 0.02) & (Pc[:, 1] > table_y + min_h)
                    nn = {"s12_run": s12.name, "n_gaussians": int(len(Q)),
                          "gs_to_dense": {"all": dist_summary(d_gs), "box": dist_summary(d_gs[q_box])},
                          "dense_to_gs": {"all": dist_summary(d_mvs), "box": dist_summary(d_mvs[p_box])}}
                    gpu_used["nn"] = True
                    log.info(f"   S12 {s12.name}：alpha ≥ 0.5、crop 內的高斯 {len(Q):,} 顆")
                    log.info(f"   （只列出）3DGS → 稠密點：全部 {fmt_dist(nn['gs_to_dense']['all'])}；物體 {fmt_dist(nn['gs_to_dense']['box'])}")
                    log.info(f"   （只列出）稠密點 → 3DGS：全部 {fmt_dist(nn['dense_to_gs']['all'])}；物體 {fmt_dist(nn['dense_to_gs']['box'])}")
            except Exception as e:  # noqa: BLE001  分析圖表性質，失敗只警告
                log.warning(f"3DGS ↔ 稠密點距離失敗（{type(e).__name__}: {e}），略過")
    elif not has_gpu:
        log.warning("沒有 CUDA GPU：略過 3DGS ↔ 稠密點距離與投影檢查圖")

    # ---- 10. 測試視角檢查圖（GPU 點投影）
    if has_gpu:
        try:
            with step.stage("檢查圖（GPU 點投影）"):
                te, te_src = test_every_for(root, key, s9.name, cfg)
                tests = test_views(s9, te)
                ids = pick_evenly(len(tests), int(P_.get("compare_views", 3)))
                log.info(f"   測試視角 {len(tests)} 張（test_every {te}，來源：{te_src}），檢查圖取 {len(ids)} 張")
                mk = next((m for m in MESHERS if meshes.get(m, {}).get("crop_faces", 0) > 0), None)
                mesh_pts = mesh_n = None
                if mk:
                    mp = read_ply_any(run / f"mesh_{mk}_crop.ply")
                    mesh_pts, mesh_n = sample_mesh(xyz(mp["vertex"]), mp["faces"], float(P_.get("mesh_sample_mm", 0.7)) / 1000)
                rows_img = []
                for j in ids:
                    v_ = tests[j]
                    K, R, t = v_.K, v_.R, v_.t
                    gt = v_.gt_bgr()
                    H, W = gt.shape[:2]
                    rgb_d, _ = render_points(Pc, Cc, K, R, t, W, H, 1)
                    row = [(gt, f"GT {v_.name}"), (to_bgr8(rgb_d), "dense points (crop)")]
                    if mesh_pts is not None and len(mesh_pts):
                        rgb_m, _ = render_points(mesh_pts, headlight_shade(mesh_pts, mesh_n, R, t), K, R, t, W, H, 1)
                        row.append((to_bgr8(rgb_m), f"{mk} mesh (crop, shaded)"))
                    rows_img.append(row)
                imwrite(run / "dense_compare.jpg", compose_rows(rows_img))
                gpu_used["render"] = True
        except Exception as e:  # noqa: BLE001
            log.warning(f"檢查圖失敗（{type(e).__name__}: {e}），略過")

    ws_gb = sum(f.stat().st_size for f in ws.rglob("*") if f.is_file()) / 1e9 if ws.exists() else None
    log.info(f"GPU 使用：patch match {'GPU' if gpu_used['patch_match_stereo'] else '—'}、最近鄰 {'GPU' if gpu_used['nn'] else '—'}、"
             f"檢查圖 {'GPU' if gpu_used['render'] else '—'}；COLMAP 的融合與網格為 CPU 實作")
    log.info(f"輸出：{rel(run, root)}（fused_crop.ply、mesh_*_crop.ply、dense_measure.jpg、dense_compare.jpg）；"
             f"工作區 {rel(ws, root)} {ws_gb:.1f} GB" if ws_gb is not None else "")
    return step.finish({"input_run": s9.name, "dataset": rel(ds, root), "reuse_dense": reused, "workspace": rel(ws, root),
                        "workspace_gb": ws_gb, "n_fused": n_fused, "n_crop": n_crop, "meshes": meshes,
                        "object": obj, "vs_3dgs": vs_gs, "table_ring": ring, "board_plane": board, "nn": nn,
                        "components": rows, "gpu_used": gpu_used, "keep_depth_maps": bool(P_.get("keep_depth_maps", True))})


if __name__ == "__main__":
    main_guard(main)
