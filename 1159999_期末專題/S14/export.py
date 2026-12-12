"""S14：網頁匯出（伺服器端）—— cleaned.ply → .splat，讀回驗證、GPU 渲染比較，輸出到 web/assets/

用途：
  把 S12 的 3DGS 模型轉成瀏覽器可直接載入的 .splat（每顆 32 bytes），檢查大小 < 100 MB 並讀回驗證，
  以 gsplat 在 GPU 上比較 cleaned.ply 與 .splat 的渲染（.splat 只有 0 階顏色），最後放到 web/assets/ 給 web/index.html。

輸入：
  output/12_cleanup/<scene>/<run>/cleaned.ply（預設 latest.txt，可用 --input-run 指定）
  S12 stats.json 的 align_run（S9 相機與實拍）與 input_run（S10 的 test_every）；S11 latest 的物體尺寸（有的話）
  config/scenes/<scene>.yaml 的 viewer；config/params.yaml 的 export（cleanup.opaque_alpha 沿用 S12 的定義）

輸出：
  output/14_export/<scene>/run_*/<scene>.splat、render_compare.jpg、stats.json、checks.json、timing.json、config_used.yaml、run.log
  web/assets/<scene>.splat（硬連結，失敗時複製）、web/assets/<scene>.json（網頁設定：初始視角、資訊）——只在門檻通過時更新
  run_*/site/：可直接部署的靜態網站（index.html 預設場景改為本場景、.nojekyll、assets/<scene>.json、assets/<scene>.splat 硬連結）
              ——export.site: true 且門檻通過時產生；複製到課程 repo 以外的地方，再放上 GitHub Pages 等靜態主機

範例：
  python S14/export.py --scene box_001
  cd web && python -m http.server 8080      # 瀏覽器開 http://localhost:8080/?scene=box_001（遠端用 ssh -L 8080:localhost:8080）

結束碼：0 = 通過（大小與讀回驗證都通過，更新 latest.txt 與 web/assets/）；2 = 未通過；1 = 執行錯誤。
GPU：cleaned.ply / .splat 的渲染比較用 GPU（gsplat）；沒有 GPU 時跳過比較並警告。.splat 轉換與驗證是 NumPy 向量運算（CPU，約 1 秒）。
第 3 版（2026-12-12，HQ_PLAN.md C 階段）：渲染比較用 S10 訓練時的光柵化模式（S12 stats.json 的 rasterize_mode，沒有時由 S10 run 判斷）；
  網頁設定 json 加 antialiased（true = 以 --antialiased 訓練），web/index.html 依此開 GaussianSplats3D 的 antialiased 選項。

程式來源：
  ① 外部套件 / GitHub 倉庫（呼叫函式，未複製外部原始碼）
     - .splat 格式：antimatter15/splat convert.py（github.com/antimatter15/splat，MIT）的欄位排列與重要度排序，本檔以 NumPy 重寫
       （顏色改為四捨五入，原程式為無條件捨去）
     - gsplat v1.5.3 gsplat.rasterization（經 common/core/gs_render.py，Apache-2.0）
     - NumPy；OpenCV：cv2.resize、cv2.putText（檢查圖）
  ② 本專題既有模組（先前階段撰寫）
     - common/core/gs_ply.py：read_ply、Gaussians、SH_C0；common/core/gs_render.py：GaussianRenderer、psnr（S12 新增）、
       RENDER_MODES、render_mode_of（第 3 版）
     - common/core/views.py（REFACTOR_PLAN P1 新增）：test_views、pick_evenly（測試視角與實拍，取代本檔原本的 read_model + imread）
     - common/core/step.py、common/core/io_utils.py
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - .splat 寫出與讀回驗證、.splat → Gaussians 轉換、渲染比較、網頁設定 json、site/ 靜態網站打包與檢查
"""
from __future__ import annotations

import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.gs_ply import SH_C0, Gaussians, read_ply  # noqa: E402
from common.core.gs_render import RENDER_MODES, render_mode_of  # noqa: E402
from common.core.io_utils import (imwrite, link_or_copy, load_json, rel, resolve_path, resolve_run,  # noqa: E402
                                  save_json, step_dir)
from common.core.step import Step, main_guard  # noqa: E402
from common.core.views import pick_evenly, test_views  # noqa: E402

# [引用] antimatter15/splat convert.py 的 .splat 排列：位置 f32×3、尺度 f32×3、RGBA u8×4、四元數 u8×4（共 32 bytes，little-endian）
SPLAT_DTYPE = np.dtype([("pos", "<f4", (3,)), ("scale", "<f4", (3,)), ("rgba", "u1", (4,)), ("rot", "u1", (4,))])
assert SPLAT_DTYPE.itemsize == 32


# ---------------------------------------------------------------- .splat
def unit_quats(q: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(q, axis=1, keepdims=True)
    out = np.where(n > 1e-12, q / np.maximum(n, 1e-12), np.array([1.0, 0.0, 0.0, 0.0]))
    return out.astype(np.float64)


def to_splat(g: Gaussians, sort: bool):
    """回傳 (.splat 陣列, 排序索引, 排序後的 RGBA 浮點值 0–255, 排序後的單位四元數)。"""
    alpha = g.alpha().astype(np.float64)
    # [引用] antimatter15 convert.py：重要度 = exp(三軸 log 尺度和) × sigmoid(opacity)，由大到小
    order = np.argsort(-(np.exp(g.scales.astype(np.float64).sum(1)) * alpha), kind="stable") if sort else np.arange(len(g))
    rgba = np.concatenate([np.clip(g.rgb().astype(np.float64), 0, 1), alpha[:, None]], 1)[order] * 255.0
    q = unit_quats(g.quats)[order]
    arr = np.zeros(len(g), SPLAT_DTYPE)
    arr["pos"] = g.means[order]
    arr["scale"] = np.exp(g.scales[order])                          # PLY 存 log 尺度
    arr["rgba"] = np.clip(np.round(rgba), 0, 255).astype(np.uint8)
    arr["rot"] = np.clip(np.round(q * 128.0 + 128.0), 0, 255).astype(np.uint8)
    return arr, order, rgba, q


def splat_to_gaussians(b: np.ndarray) -> Gaussians:
    """讀回的 .splat → Gaussians（0 階 SH，給 gsplat 渲染；sigmoid / exp 的反函數）。"""
    rgba = b["rgba"].astype(np.float32) / 255.0
    a = np.clip(rgba[:, 3], 1e-6, 1 - 1e-6)
    q = unit_quats((b["rot"].astype(np.float64) - 128.0) / 128.0).astype(np.float32)
    return Gaussians(means=b["pos"].astype(np.float32), sh0=((rgba[:, :3] - 0.5) / SH_C0).astype(np.float32),
                     shN=np.zeros((len(b), 0), np.float32), opacities=np.log(a / (1 - a)).astype(np.float32),
                     scales=np.log(np.maximum(b["scale"].astype(np.float32), 1e-12)), quats=q)


def draw_compare(rows, path: Path, tile_w: int = 600) -> None:
    out = []
    for name, gt, a, b in rows:
        tiles = []
        for img, label in ((gt, f"GT {name}"), (a, "cleaned.ply (SH 3)"), (b, ".splat (SH 0, 8-bit)")):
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
    step = Step("export", __doc__)
    log, P_, root, run, key = step.log, step.params, step.root, step.run_dir, step.key
    scene, params = step.cfg["scene"], step.cfg["params"]

    s12 = step.upstream("cleanup")
    s12st = load_json(s12 / "stats.json")
    ply = s12 / s12st.get("ply", "cleaned.ply")
    with step.stage("讀取 PLY"):
        g = read_ply(ply)
    log.info(f"輸入：{rel(ply, root)}，{len(g)} 顆高斯，{ply.stat().st_size / 1e6:.1f} MB")
    # 第 3 版：光柵化模式（S12 stats.json 的 rasterize_mode；舊的 S12 run 沒有時，從 S10 run 判斷）
    rmode = s12st.get("rasterize_mode")
    if rmode not in RENDER_MODES:
        s10_run = step_dir(root, "train", key) / str(s12st.get("input_run"))
        rmode = render_mode_of(s10_run)
        log.info(f"   S12 沒有記錄渲染模式，依 S10 {s10_run.name} 判斷")
    log.info(f"渲染模式：{rmode}（同 S10 訓練；網頁 antialiased = {'true' if rmode == 'antialiased' else 'false'}）")

    # ---- 1. 轉成 .splat
    out = run / f"{key}.splat"
    sort = bool(P_.get("sort_by_importance", True))
    with step.stage("轉成 .splat"):
        arr, order, rgba_ref, q_ref = to_splat(g, sort)
        arr.tofile(out)
    size_mb = out.stat().st_size / 1e6
    log.info(f".splat：{len(arr)} 顆、{size_mb:.1f} MB（{'依重要度排序' if sort else '原順序'}；高階 SH 捨棄）")
    max_mb = float(P_.get("max_size_mb", 100))
    ok_size = step.check(".splat 大小", size_mb <= max_mb, f"{size_mb:.1f} MB（≤ {max_mb} MB）")

    # ---- 2. 讀回驗證
    with step.stage("讀回驗證"):
        back = np.fromfile(out, SPLAT_DTYPE)
        ok_len = step.check("讀回：檔案長度", out.stat().st_size == len(g) * 32 and len(back) == len(g),
                            f"{out.stat().st_size} bytes = {len(back)} 顆 × 32（應為 {len(g)} 顆）")
        pos_err = col_err = None
        rot_med = rot_max = None
        if ok_len:
            pos_err = float(np.abs(back["pos"].astype(np.float64) - g.means[order].astype(np.float64)).max())
            col_err = float(np.abs(back["rgba"].astype(np.float64) - rgba_ref).max())
            qb = unit_quats((back["rot"].astype(np.float64) - 128.0) / 128.0)
            ang = np.degrees(2 * np.arccos(np.clip(np.abs((qb * q_ref).sum(1)), 0, 1)))
            rot_med, rot_max = float(np.median(ang)), float(ang.max())
        lim_p, lim_c = float(P_.get("max_pos_err_m", 1e-6)), float(P_.get("max_color_err", 0.5))
        ok_pos = step.check("讀回：位置", pos_err is not None and pos_err <= lim_p,
                            f"最大差 {fmt_e(pos_err)} m（≤ {lim_p:g} m；float32 原樣寫入應為 0）")
        ok_col = step.check("讀回：顏色與不透明度", col_err is not None and col_err <= lim_c + 1e-6,
                            f"RGBA 最大差 {fmt_e(col_err)}（0–255，≤ {lim_c}；8 bit 量化）")
        if rot_med is not None:
            log.info(f"   （只列出）四元數 8 bit 量化的旋轉誤差：中位數 {rot_med:.2f}°、最大 {rot_max:.2f}°")

    # ---- 3. GPU 渲染比較
    cmp = {}
    try:
        import torch
        has_gpu = torch.cuda.is_available()
    except ImportError:
        has_gpu = False
    if not ok_len:
        log.warning("讀回失敗，跳過渲染比較")
    elif not has_gpu:
        step.check("渲染比較", False, "沒有 CUDA GPU，gsplat 無法渲染，跳過比較", warn_only=True)
    else:
        from common.core.gs_render import GaussianRenderer, psnr
        s9 = resolve_run(step_dir(root, "align", key), s12st.get("align_run"))
        s10st = load_json(resolve_run(step_dir(root, "train", key), s12st.get("input_run")) / "stats.json")
        tests = test_views(s9, int(s10st.get("test_every", 8)))      # 同 gsplat / S12：依檔名排序，每 test_every 張取 1 張
        show = set(pick_evenly(len(tests), int(P_.get("render_views", 4))))
        op_a = float((params.get("cleanup") or {}).get("opaque_alpha", 0.99))
        vals, fig = [], []
        with step.stage("GPU 渲染比較"):
            r_ply, r_spl = GaussianRenderer(g, mode=rmode), GaussianRenderer(splat_to_gaussians(back), mode=rmode)
            for i, v_ in enumerate(tests):
                gt = v_.gt().astype(np.float32) / 255.0
                h, w = gt.shape[:2]
                a, alpha_a = r_ply.render(v_.K, v_.R, v_.t, w, h)
                b, _ = r_spl.render(v_.K, v_.R, v_.t, w, h)
                m = alpha_a > op_a                                    # 不透明區域（同 S12）
                vals.append((psnr(a, gt, m), psnr(b, gt, m), psnr(b, a, m), psnr(b, a), float(m.mean())))
                if i in show:
                    fig.append((v_.label(), gt, a, b))
            del r_ply, r_spl
            torch.cuda.empty_cache()
        v = np.nanmean(np.array(vals, float), 0)
        cmp = {"n_views": len(tests), "psnr_opaque_ply_vs_gt": v[0], "psnr_opaque_splat_vs_gt": v[1],
               "psnr_opaque_splat_vs_ply": v[2], "psnr_full_splat_vs_ply": v[3], "opaque_ratio": v[4], "opaque_alpha": op_a}
        log.info(f"   （只列出）不透明區域 PSNR（vs 實拍）：cleaned.ply {v[0]:.2f} dB → .splat {v[1]:.2f} dB（差 {v[1] - v[0]:+.2f} dB）；"
                 f".splat vs cleaned.ply：不透明區域 {v[2]:.2f} dB、整張 {v[3]:.2f} dB（{len(tests)} 張測試視角，"
                 f"不透明區域平均佔畫面 {v[4]:.1%}；差異來自捨棄高階 SH 與 8 bit 量化）")
        draw_compare(fig, run / "render_compare.jpg")

    # ---- 4. 輸出到網頁（只在門檻通過時）
    passed = ok_size and ok_len and ok_pos and ok_col
    web_assets = resolve_path(P_.get("web_dir", "web"), root) / "assets"
    s11_obj = None
    try:
        s11_obj = load_json(resolve_run(step_dir(root, "evaluate", key)) / "metrics.json").get("object")
    except FileNotFoundError:
        log.info("   S11 沒有 latest，網頁不顯示物體尺寸")
    viewer = scene.get("viewer") or {}
    web_cfg = {
        "scene": key, "description": scene.get("description", ""), "splat": f"{key}.splat",
        "n_gaussians": int(len(arr)), "size_mb": round(size_mb, 1), "export_run": run.name, "source_run": s12.name,
        "created": datetime.now().isoformat(timespec="seconds"),
        "camera_up": viewer.get("camera_up", [0, 1, 0]), "position": viewer.get("position", [0.5, 0.4, 0.5]),
        "look_at": viewer.get("look_at", [0, 0, 0]), "alpha_threshold": int(P_.get("splat_alpha_threshold", 5)),
        "antialiased": rmode == "antialiased",          # GaussianSplats3D 的 antialiased 選項（只對以抗鋸齒訓練的模型正確）
        "object_dims_mm": None if not s11_obj else [round(s11_obj["length_mm"], 1), round(s11_obj["width_mm"], 1),
                                                     round(s11_obj["height_mm"], 1)],
        "object_measured_mm": None if not s11_obj else s11_obj.get("measured_mm"),
    }
    save_json(run / f"{key}.json", web_cfg)
    if passed:
        web_assets.mkdir(parents=True, exist_ok=True)
        link_or_copy(out, web_assets / f"{key}.splat")
        save_json(web_assets / f"{key}.json", web_cfg)
        log.info(f"網頁：{rel(web_assets / (key + '.splat'), root)}、{key}.json 已更新"
                 f"（cd {rel(web_assets.parent, root)} && python -m http.server 8080，開 http://localhost:8080/?scene={key}）")
    else:
        log.warning("門檻未通過：不更新 web/assets/")

    # ---- 5. 靜態網站 site/（可直接部署；只在門檻通過時）
    site_dir = None
    if passed and P_.get("site", True):
        with step.stage("產生 site/"):
            site_dir = build_site(web_assets.parent / "index.html", run, key, out, web_cfg)
        ok_site, detail = check_site(site_dir, key, out)
        step.check("site/ 輸出", ok_site, detail)
        if ok_site:
            log.info(f"靜態網站：{rel(site_dir, root)}/（{size_mb:.1f} MB）。部署：cp -r {rel(site_dir, root)} ~/{key}-site，"
                     f"再放到 GitHub Pages 等靜態主機（步驟見 S14/README.md「分享」；不要放進課程 repo）")

    return step.finish({"input_run": s12.name, "n_gaussians": int(len(arr)), "splat": out.name, "splat_mb": size_mb,
                        "sorted_by_importance": sort, "readback": {"pos_err_m": pos_err, "rgba_err": col_err,
                                                                   "rot_err_deg_median": rot_med, "rot_err_deg_max": rot_max},
                        "render_compare": cmp, "web_assets": rel(web_assets, root) if passed else None, "web_config": web_cfg,
                        "site": rel(site_dir, root) if site_dir else None, "rasterize_mode": rmode,
                        "gpu_used": {"render": bool(has_gpu and ok_len)}})


META_RE = re.compile(r'(<meta name="default-scene" content=")[^"]*(">)')


def build_site(index_src: Path, run: Path, key: str, splat: Path, web_cfg: dict) -> Path:
    """run/site/：index.html（預設場景改成 key）、.nojekyll、assets/<key>.json、assets/<key>.splat（硬連結）。"""
    site = run / "site"
    (site / "assets").mkdir(parents=True, exist_ok=True)
    html = index_src.read_text(encoding="utf-8")
    html, n = META_RE.subn(rf"\g<1>{key}\g<2>", html)
    if n != 1:
        raise RuntimeError(f"{index_src} 中找不到唯一的 <meta name=\"default-scene\">（找到 {n} 個）")
    (site / "index.html").write_text(html, encoding="utf-8")
    (site / ".nojekyll").write_text("", encoding="utf-8")
    save_json(site / "assets" / f"{key}.json", web_cfg)
    link_or_copy(splat, site / "assets" / f"{key}.splat")
    return site


def check_site(site: Path, key: str, splat: Path) -> tuple[bool, str]:
    need = [site / "index.html", site / ".nojekyll", site / "assets" / f"{key}.json", site / "assets" / f"{key}.splat"]
    missing = [rel(p, site) for p in need if not p.exists()]
    if missing:
        return False, f"缺少 {missing}"
    if (site / "assets" / f"{key}.splat").stat().st_size != splat.stat().st_size:
        return False, ".splat 大小與匯出檔不同"
    m = META_RE.search((site / "index.html").read_text(encoding="utf-8"))
    if not m or f'content="{key}"' not in m.group(0):
        return False, "index.html 的預設場景沒有改成本場景"
    files = sum(1 for p in site.rglob("*") if p.is_file())
    return True, f"{files} 個檔案（index.html、.nojekyll、assets/{key}.json、assets/{key}.splat），預設場景 {key}"


def fmt_e(v) -> str:
    return "—" if v is None else f"{v:.3g}"


if __name__ == "__main__":
    main_guard(main)
