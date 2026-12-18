"""檢查圖（ingest、preprocess、sfm、align、train、cleanup、export、dense）。

相機顏色與「板子外框的世界座標」原本各步驟各寫一次，原資料夾 P1 時統一。
俯視 / 側視圖本身各步驟的畫法不同（背景色、點的畫法、標示），合併會改變檢查圖，所以各自一個函式。
畫圖函式只回傳影像（BGR uint8），由步驟寫檔（core 不知道 run 資料夾的檔名）。

程式來源：
  ① NumPy；OpenCV（opencv-python 4.11）cv2.resize、cv2.cvtColor、cv2.rectangle、cv2.putText、cv2.circle、cv2.line、
     cv2.polylines、cv2.drawMarker；Python 標準函式庫 itertools.pairwise（相機軌跡的相鄰兩點）
  ② 移植自原資料夾（2026-12-12，畫法不變，改成回傳影像）：
     common/core/plots.py 的 CAM_COLORS、board_outline_world；
     S6/ingest.py 的 draw_contact_sheets、S7/preprocess.py 的 draw_sheet（改名 draw_rejected_sheets）、
     S8/sfm.py 的 draw_camera_path、S9/align.py 的 draw_check（改名 draw_align_check）；
     board_outline_of_run（讀 align run 的 alignment.json）屬於 run 資料夾結構，M3 移到 steps/_runs.py；
     M3（2026-12-12）：S10/train.py 的 draw_val_compare、draw_gaussians；S12/cleanup.py 的 draw_views；
     S12/cleanup.py 與 S14/export.py 的 draw_compare（只差標籤，合併成 draw_render_compare）；
     S11/dense.py 的 compose_rows、to_bgr8；
     M5（2026-12-13）：tools/train_sweep.py 的 draw_compare（改名 draw_sweep_compare）；core/compare.py（mask_bbox）；
     core/images.py（imread）、core/charuco.py（CharucoBoard：外框、中心）、core/geometry.py（BOARD_TO_YUP）、
     core/colmap_model.py（Model）
  ③ 自行撰寫（原資料夾撰寫）：各檢查圖的排版；draw_timeline（M6a，2026-12-13：錄影模式的清晰度時間軸）；
     M7b（2026-12-16）：draw_align_check 的範圍包含超出的裁切框（教室）、比例尺依範圍改 10 cm / 1 m；
     M9a（2026-12-18）：draw_contact_sheets 的組可以沒有 skew_ms（B0397）
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.core.charuco import CharucoBoard
from gs3d_pipeline.core.colmap_model import Model
from gs3d_pipeline.core.compare import mask_bbox
from gs3d_pipeline.core.geometry import BOARD_TO_YUP

CAM_COLORS = [(200, 110, 30), (30, 140, 255), (60, 170, 60), (170, 60, 170)]   # BGR：cam0 藍、cam1 橘、cam2 綠、cam3 紫


def board_outline_world(board_cfg: Mapping[str, Any], origin: str = "board_center") -> np.ndarray:
    """板子外框四角在世界座標（align 後：公尺、Y 朝上），(4, 3)。

    origin：board_center | board_corner（同場景檔 align.origin）。
    """
    board = CharucoBoard(board_cfg)
    o = board.center_mm if origin == "board_center" else board.obj_all[0]
    out: np.ndarray = (BOARD_TO_YUP @ ((board.outline_mm() - o) / 1000.0).T).T
    return out


# ---------------------------------------------------------------- ingest：縮圖總覽
def draw_contact_sheets(groups: Sequence[Mapping[str, Any]], thumbs: Mapping[tuple[str, int], np.ndarray],
                        cam_ids: Sequence[int], thumb_w: int, per_page: int, per_row: int = 4) -> list[np.ndarray]:
    """每組一格（cam0 | cam1 橫排），每列 per_row 組；邊框：綠 = 正常、橘 = 待重拍、紅 = 檔案有問題。

    groups 的每一項需要 group、status；有 skew_ms 時標在組名後（B0397 沒有，M9a）。回傳每頁一張影像（第 1 頁在前）。
    """
    import cv2

    if not groups or not thumbs:
        return []
    th = next(iter(thumbs.values())).shape[0]
    cell_w, cell_h = thumb_w * len(cam_ids), th
    colors = {"ok": (60, 170, 60), "retake": (0, 140, 255), "bad": (0, 0, 230)}
    pages: list[np.ndarray] = []
    for start in range(0, len(groups), per_page):
        chunk = groups[start:start + per_page]
        rows = (len(chunk) + per_row - 1) // per_row
        sheet = np.full((rows * cell_h, per_row * cell_w, 3), 40, np.uint8)
        for k, g in enumerate(chunk):
            y0, x0 = (k // per_row) * cell_h, (k % per_row) * cell_w
            for j, cid in enumerate(cam_ids):
                t = thumbs.get((g["group"], cid))
                if t is not None:
                    hh = min(t.shape[0], cell_h)
                    sheet[y0:y0 + hh, x0 + j * thumb_w:x0 + (j + 1) * thumb_w] = t[:hh]
            kind = "bad" if g["status"] == "bad" else ("retake" if g["status"] == "retake" else "ok")
            cv2.rectangle(sheet, (x0 + 1, y0 + 1), (x0 + cell_w - 2, y0 + cell_h - 2), colors[kind], 3)  # [引用] OpenCV
            label = (f"{g['group'].replace('group_', 'g')}  {g['skew_ms']} ms" if g.get("skew_ms") is not None
                     else g["group"])
            for color, width in (((0, 0, 0), 4), ((255, 255, 255), 1)):          # 黑底白字，任何背景都看得到
                cv2.putText(sheet, label, (x0 + 8, y0 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, width,
                            cv2.LINE_AA)  # [引用] OpenCV
        pages.append(sheet)
    return pages


# ---------------------------------------------------------------- preprocess：剔除 / 標記的影像
def draw_rejected_sheets(items: Sequence[Mapping[str, Any]], per_row: int = 6, per_page: int = 48) -> list[np.ndarray]:
    """被剔除 / 被標記的影像縮圖（灰階 thumb）：紅框 = 剔除、橘框 = 只標記；左上角寫組名、相機與原因代碼。

    items 的每一項需要 group、cam、keep、thumb、codes；回傳每頁一張影像。
    """
    import cv2

    if not items:
        return []
    tw = 320
    pages: list[np.ndarray] = []
    for start in range(0, len(items), per_page):
        chunk = items[start:start + per_page]
        per_row = min(per_row, len(chunk))             # 同原版：改寫 per_row（只有最後一頁可能較少，之後沒有下一頁）
        th = round(chunk[0]["thumb"].shape[0] * tw / chunk[0]["thumb"].shape[1])
        rows = (len(chunk) + per_row - 1) // per_row
        sheet = np.full((rows * th, per_row * tw, 3), 40, np.uint8)
        for k, it in enumerate(chunk):
            y0, x0 = (k // per_row) * th, (k % per_row) * tw
            t = cv2.cvtColor(cv2.resize(it["thumb"], (tw, th), interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)
            sheet[y0:y0 + th, x0:x0 + tw] = t
            color = (0, 0, 230) if not it["keep"] else (0, 140, 255)
            cv2.rectangle(sheet, (x0 + 1, y0 + 1), (x0 + tw - 2, y0 + th - 2), color, 3)  # [引用] OpenCV
            label = f"{it['group'].replace('group_', 'g')} cam{it['cam']} {it['codes']}"
            for c, wd in (((0, 0, 0), 4), ((255, 255, 255), 1)):
                cv2.putText(sheet, label, (x0 + 6, y0 + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, c, wd,
                            cv2.LINE_AA)  # [引用] OpenCV
        pages.append(sheet)
    return pages


# ---------------------------------------------------------------- preprocess（錄影模式）：清晰度時間軸
def draw_timeline(per_cam: Mapping[int, Mapping[str, np.ndarray]], spans: Sequence[tuple[float, float]],
                  gap_warn_s: float, width: int = 1600, row_h: int = 220) -> np.ndarray | None:
    """每台相機一列，橫軸時間（秒）：灰點 = 每張影格的清晰度、橘點 = 候選的模糊門檻（局部中位數 × 比例）、
    綠線 = 保留的影格；紅底 = 連續 ≥ gap_warn_s 秒沒有保留影格；深灰底 = 沒有錄影的空檔。

    per_cam[c] 需要 t（秒）、lap（清晰度）、keep（bool）、thr（模糊門檻，非候選為 nan）；縱軸依該台 99 百分位正規化。
    """
    import cv2

    if not per_cam:
        return None
    t_all = np.concatenate([np.asarray(d["t"], float) for d in per_cam.values()])
    if not len(t_all):
        return None
    t_end = max(float(t_all.max()), max((b for _a, b in spans), default=0.0), 1e-6)
    left, right, top, bottom = 60, 20, 24, 28
    pw = width - left - right
    img = np.full((row_h * len(per_cam), width, 3), 255, np.uint8)

    def x_of(t: np.ndarray | float) -> np.ndarray:
        return (left + np.asarray(t, float) / t_end * pw).astype(np.int32)

    for k, (cid, d) in enumerate(sorted(per_cam.items())):
        y0 = k * row_h
        ph = row_h - top - bottom
        cv2.rectangle(img, (left, y0 + top), (left + pw, y0 + top + ph), (60, 60, 60), 1)  # [引用] OpenCV
        # 沒有錄影的空檔（片段之間）
        cover = sorted((float(a), float(b)) for a, b in spans)
        prev = 0.0
        for a, b in [*cover, (t_end, t_end)]:
            if a > prev:
                cv2.rectangle(img, (int(x_of(prev)), y0 + top), (int(x_of(a)), y0 + top + ph), (200, 200, 200), -1)
            prev = max(prev, b)
        t, lap = np.asarray(d["t"], float), np.asarray(d["lap"], float)
        keep, thr = np.asarray(d["keep"], bool), np.asarray(d["thr"], float)
        # 連續 ≥ gap_warn_s 秒沒有保留影格（只看錄影區間內）
        tk = np.sort(t[keep])
        for a, b in cover:
            pts = np.concatenate([[a], tk[(tk >= a) & (tk <= b)], [b]])
            for p, q in itertools.pairwise(pts):
                if q - p >= gap_warn_s:
                    cv2.rectangle(img, (int(x_of(p)), y0 + top), (int(x_of(q)), y0 + top + ph), (210, 210, 255), -1)
        scale = float(np.nanpercentile(lap, 99)) if len(lap) else 1.0
        scale = scale if scale > 0 else 1.0

        def y_of(v: np.ndarray, base: int = y0, h: int = ph, s: float = scale) -> np.ndarray:
            return (base + top + h - np.clip(v / s, 0, 1) * h).astype(np.int32)

        xs, ys = x_of(t), y_of(lap)
        for x, y in zip(xs, ys, strict=True):
            img[max(y0, y - 1):y + 1, max(0, x - 1):x + 1] = (150, 150, 150)
        for x in xs[keep]:
            cv2.line(img, (int(x), y0 + top + ph - 10), (int(x), y0 + top + ph), (60, 170, 60), 1)  # [引用] OpenCV
        ok = ~np.isnan(thr)
        for x, y in zip(xs[ok], y_of(thr[ok]), strict=True):
            cv2.circle(img, (int(x), int(y)), 2, (0, 140, 255), -1)  # [引用] OpenCV
        label = f"cam{cid}  kept {int(keep.sum())} / {len(t)}"
        cv2.putText(img, label, (left, y0 + 17), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
        step = next((s for s in (1, 2, 5, 10, 20, 30, 60, 120, 300, 600) if t_end / s <= 12), 1200)   # 最多約 12 格
        for s in range(0, int(t_end) + 1, step):
            x = int(x_of(float(s)))
            cv2.line(img, (x, y0 + top + ph), (x, y0 + top + ph + 4), (0, 0, 0), 1)
            cv2.putText(img, f"{s}s", (x - 10, y0 + top + ph + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 0), 1,
                        cv2.LINE_AA)  # [引用] OpenCV
    return img


# ---------------------------------------------------------------- sfm：相機軌跡
def draw_camera_path(model: Model, size: int = 1000) -> np.ndarray | None:
    """俯視圖：垂直方向取所有相機「影像向上」方向（相機座標 −y）在世界座標的平均（手持 rig 時相機大致保持水平），
    水平面上再以相機中心的 PCA 決定 x 軸。align 之前沒有真正的重力方向，這只是方便人工檢查的近似。

    影像名稱為 cam<i>/<group>.jpg；少於 3 張影像時回傳 None。
    """
    import cv2

    ims = sorted(model.images.values(), key=lambda im: im.name)
    if len(ims) < 3:
        return None
    C = np.array([im.center() for im in ims])
    mu = C.mean(0)
    up = np.mean([im.R().T @ np.array([0.0, -1.0, 0.0]) for im in ims], axis=0)
    up /= np.linalg.norm(up) + 1e-15
    H = (C - mu) - np.outer((C - mu) @ up, up)              # 相機中心投影到水平面
    _, _, Vt = np.linalg.svd(H)
    ax = Vt[0] - (Vt[0] @ up) * up
    ax /= np.linalg.norm(ax) + 1e-15
    A = np.vstack([ax, np.cross(up, ax)])                   # 水平面上的兩個軸
    pc = (C - mu) @ A.T
    pts = np.array([p.xyz for p in model.points.values()]) if model.points else np.zeros((0, 3))
    if len(pts) > 30000:
        pts = pts[np.random.default_rng(0).choice(len(pts), 30000, replace=False)]
    pp = (pts - mu) @ A.T if len(pts) else np.zeros((0, 2))
    # 顯示範圍 = 相機分布外擴 30%（遠處背景的稀疏點不撐大畫面）
    lo, hi = pc.min(0), pc.max(0)
    pad = 0.3 * (hi - lo).max()
    lo, hi = lo - pad, hi + pad
    if len(pp):
        pp = pp[np.all((pp >= lo) & (pp <= hi), 1)]
    scale = (size - 80) / max(float((hi - lo).max()), 1e-9)

    def px(q: np.ndarray) -> tuple[int, int]:
        return int(40 + (q[0] - lo[0]) * scale), int(size - 40 - (q[1] - lo[1]) * scale)

    img = np.full((size, size, 3), 255, np.uint8)
    for q in pp:
        cv2.circle(img, px(q), 1, (185, 185, 185), -1)
    by_cam: dict[int, list[tuple[str, np.ndarray]]] = {}
    for im, q in zip(ims, pc, strict=True):
        cam_dir, fname = im.name.split("/", 1)
        by_cam.setdefault(int(cam_dir[3:]), []).append((Path(fname).stem, q))
    for cam in sorted(by_cam):
        col = CAM_COLORS[cam % len(CAM_COLORS)]
        seq = by_cam[cam]
        for (_, a), (_, b) in itertools.pairwise(seq):
            cv2.line(img, px(a), px(b), col, 1, cv2.LINE_AA)
        for k, (g, q) in enumerate(seq):
            cv2.circle(img, px(q), 4, col, -1, cv2.LINE_AA)
            if cam == min(by_cam) and k % 10 == 0:
                cv2.putText(img, g.replace("group_", ""), (px(q)[0] + 6, px(q)[1] - 6),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
    for k, cam in enumerate(sorted(by_cam)):
        cv2.circle(img, (20, 20 + 22 * k), 6, CAM_COLORS[cam % len(CAM_COLORS)], -1)
        cv2.putText(img, f"cam{cam}", (32, 25 + 22 * k), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(img, f"{len(ims)} images, {len(model.points)} points (top view, up = mean camera up)",
                (20, size - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (80, 80, 80), 1, cv2.LINE_AA)
    return img


# ---------------------------------------------------------------- align：對齊檢查圖
def draw_align_check(model: Model, corners_w: np.ndarray, outline_w: np.ndarray,
                     crop: Mapping[str, Any] | None, panel: int = 700) -> np.ndarray:
    """左：俯視圖（x 向右、z 向下）；右：側視圖（x 向右、y 向上）。單位公尺。

    影像名稱為 cam<i>/... 或 cam<i>__...（決定相機顏色）；crop 為 {"min": [x, y, z], "max": [...]} 或 None。
    """
    import cv2

    ims = sorted(model.images.values(), key=lambda im: im.name)
    C = np.array([im.center() for im in ims]) if ims else np.zeros((0, 3))
    pts = np.array([p.xyz for p in model.points.values()]) if model.points else np.zeros((0, 3))
    ref = np.vstack([C, outline_w]) if len(C) else outline_w
    lo, hi = ref.min(0), ref.max(0)
    pad = 0.15 * float((hi - lo).max())
    lo, hi = lo - pad, hi + pad
    if crop:          # M7b：框超出相機與板子的範圍（教室）時把範圍擴大到包含框；物品的框在範圍內，圖不變
        c0, c1 = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
        if np.any(c0 < lo) or np.any(c1 > hi):
            lo, hi = np.minimum(lo, c0), np.maximum(hi, c1)
            pad2 = 0.05 * float((hi - lo).max())
            lo, hi = lo - pad2, hi + pad2
    if len(pts):
        pts = pts[np.all((pts >= lo) & (pts <= hi), 1)]
        if len(pts) > 40000:
            pts = pts[np.random.default_rng(0).choice(len(pts), 40000, replace=False)]

    def make(axes: tuple[int, int], flip_v: bool, title: str) -> np.ndarray:
        a, b = axes
        span = max(hi[a] - lo[a], hi[b] - lo[b])
        sc = (panel - 60) / max(span, 1e-9)

        def px(q: np.ndarray) -> tuple[int, int]:
            u = 30 + (q[a] - lo[a]) * sc
            v = (q[b] - lo[b]) * sc
            v = panel - 30 - v if flip_v else 30 + v
            return int(np.rint(u)), int(np.rint(v))         # 原版 int(round(·))；np.rint 同樣四捨六入五成雙

        img = np.full((panel, panel, 3), 255, np.uint8)
        for q in pts:
            cv2.circle(img, px(q), 1, (180, 180, 180), -1)
        if crop:
            q0, q1 = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
            cv2.rectangle(img, px(q0), px(q1), (220, 120, 0), 1)
        poly = np.array([px(q) for q in np.vstack([outline_w, outline_w[:1]])], np.int32)
        cv2.polylines(img, [poly], False, (0, 170, 0), 2)
        for q in corners_w:
            cv2.circle(img, px(q), 2, (0, 0, 230), -1)
        for im, c in zip(ims, C, strict=True):
            cam = int(im.name.split("/")[0].split("__")[0].replace("cam", "") or 0)
            cv2.circle(img, px(c), 4, CAM_COLORS[cam % len(CAM_COLORS)], -1, cv2.LINE_AA)
        origin = px(np.zeros(3))
        cv2.drawMarker(img, origin, (0, 0, 0), cv2.MARKER_CROSS, 14, 1)
        unit, unit_text = (1.0, "1 m") if span > 3.0 else (0.1, "10 cm")   # 比例尺（M7b：範圍 > 3 m 時 1 m）
        bar = int(np.rint(unit * sc))
        cv2.line(img, (30, panel - 12), (30 + bar, panel - 12), (0, 0, 0), 2)
        cv2.putText(img, unit_text, (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(img, title, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 1, cv2.LINE_AA)
        return img

    top = make((0, 2), False, "top view: x right, z down (green = board, blue box = crop, red = corners)")
    side = make((0, 1), True, "side view: x right, y up (table = y 0)")
    out: np.ndarray = np.hstack([top, np.full((panel, 6, 3), 90, np.uint8), side])
    return out


# ---------------------------------------------------------------- 共用：縮放與標籤
def _fit_width(img: np.ndarray, tile_w: int) -> np.ndarray:
    import cv2

    h = int(np.rint(img.shape[0] * tile_w / img.shape[1]))          # 原版 int(round(·))
    out: np.ndarray = cv2.resize(img, (tile_w, h), interpolation=cv2.INTER_AREA)  # [引用] OpenCV
    return out


def _label(img: np.ndarray, text: str, org: tuple[int, int], scale: float, thick: int) -> None:
    """黑框白字（任何背景都看得到）。"""
    import cv2

    for color, width in (((0, 0, 0), thick + 2), ((255, 255, 255), thick)):
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, width, cv2.LINE_AA)  # [引用] OpenCV


def to_bgr8(rgb01: np.ndarray) -> np.ndarray:
    """RGB 0–1 浮點 → BGR uint8（OpenCV 寫檔用）。"""
    out: np.ndarray = (np.clip(rgb01, 0, 1)[..., ::-1] * 255).astype(np.uint8)
    return out


# ---------------------------------------------------------------- train：測試視角對照、高斯分布
def draw_val_compare(pngs: Sequence[Path], n_max: int = 6, tile_w: int = 1000) -> tuple[np.ndarray | None, int]:
    """gsplat renders/val_step*_i.png（左實拍、右渲染）平均取 n_max 張，縮小後排成 2 欄。

    回傳（影像, 用了幾張）；沒有 png 時（None, 0）。
    """
    from gs3d_pipeline.core.images import imread

    if not pngs:
        return None, 0
    pick = [pngs[i] for i in np.linspace(0, len(pngs) - 1, min(n_max, len(pngs))).round().astype(int)]
    tiles = []
    for p in pick:
        src = imread(p)
        if src is None:
            raise OSError(f"無法讀取影像：{p}")
        img = _fit_width(src, tile_w)
        for x, text in ((10, f"GT  ({p.stem.split('_')[-1]})"), (tile_w // 2 + 10, "render")):
            _label(img, text, (x, 30), 0.8, 2)
        tiles.append(img)
    h = max(t.shape[0] for t in tiles)
    tiles = [np.pad(t, ((0, h - t.shape[0]), (0, 0), (0, 0)), constant_values=255) for t in tiles]
    if len(tiles) % 2:
        tiles.append(np.full_like(tiles[0], 255))
    rows = [np.hstack([tiles[i], np.full((h, 8, 3), 255, np.uint8), tiles[i + 1]]) for i in range(0, len(tiles), 2)]
    out = np.vstack([np.vstack([r, np.full((8, r.shape[1], 3), 255, np.uint8)]) for r in rows])
    return out, len(pick)


def _views_frame(lo: np.ndarray, hi: np.ndarray, panel: int) -> Any:
    """俯視 / 側視共用：回傳 make(a, b, flip_v) → (scale, uv(q))。"""

    def make(a: int, b: int, flip_v: bool) -> tuple[float, Any]:
        sc = (panel - 60) / max(hi[a] - lo[a], hi[b] - lo[b], 1e-9)

        def uv(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            u = 30 + (q[..., a] - lo[a]) * sc
            v = (q[..., b] - lo[b]) * sc
            v = panel - 30 - v if flip_v else 30 + v
            return np.round(u).astype(int), np.round(v).astype(int)

        return sc, uv

    return make


def draw_gaussians(means: np.ndarray, rgb: np.ndarray, outline_w: np.ndarray | None,
                   crop: Mapping[str, Any] | None, panel: int = 800) -> np.ndarray:
    """train：左俯視（x 右、z 下）、右側視（x 右、y 上），白底。點依顏色著色，範圍 = 裁切框與板子外擴 30%。"""
    import cv2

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
    frame = _views_frame(lo, hi, panel)

    def make(a: int, b: int, flip_v: bool, order_key: np.ndarray, title: str) -> np.ndarray:
        sc, uv = frame(a, b, flip_v)
        img = np.full((panel, panel, 3), 255, np.uint8)
        o = np.argsort(order_key)                         # 後畫的蓋住先畫的
        u, v = uv(means[o])
        ok = (u >= 0) & (u < panel) & (v >= 0) & (v < panel)
        img[v[ok], u[ok]] = bgr[o][ok]
        if crop:
            p0, p1 = uv(np.asarray(crop["min"], float)), uv(np.asarray(crop["max"], float))
            cv2.rectangle(img, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), (220, 120, 0), 1)  # [引用] OpenCV
        if outline_w is not None:
            uu, vv = uv(np.vstack([outline_w, outline_w[:1]]))
            cv2.polylines(img, [np.stack([uu, vv], 1).astype(np.int32)], False, (0, 170, 0), 1)  # [引用] OpenCV
        bar = int(np.rint(0.1 * sc))
        cv2.line(img, (30, panel - 12), (30 + bar, panel - 12), (0, 0, 0), 2)
        cv2.putText(img, "10 cm", (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
        cv2.putText(img, title, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
        return img

    top = make(0, 2, False, means[:, 1], "top: x right, z down (green = board, blue = crop)")
    side = make(0, 1, True, means[:, 2], "side: x right, y up (table = y 0)")
    out: np.ndarray = np.hstack([top, np.full((panel, 6, 3), 90, np.uint8), side])
    return out


# ---------------------------------------------------------------- cleanup：清理後分布
def draw_views(means: np.ndarray, rgb: np.ndarray, cut: np.ndarray, outline_w: np.ndarray | None,
               crop: Mapping[str, Any] | None, panel: int = 800) -> np.ndarray:
    """cleanup：深色背景（白色物體才看得到）的俯視（x 右、z 下）/ 側視（x 右、y 上）；紅 = 被裁切框切到的高斯。"""
    import cv2

    if crop:
        lo, hi = np.asarray(crop["min"], float), np.asarray(crop["max"], float)
    else:
        lo, hi = np.percentile(means, 1, axis=0), np.percentile(means, 99, axis=0)
    pad = 0.1 * float((hi - lo).max())
    lo, hi = lo - pad, hi + pad
    bgr = (np.clip(rgb, 0, 1)[:, ::-1] * 255).astype(np.uint8)
    bgr[cut] = (0, 0, 255)
    frame = _views_frame(lo, hi, panel)

    def make(a: int, b: int, flip_v: bool, order_key: np.ndarray, title: str) -> np.ndarray:
        sc, uv = frame(a, b, flip_v)
        img = np.full((panel, panel, 3), 40, np.uint8)
        o = np.argsort(order_key)
        u, v = uv(means[o])
        ok = (u >= 0) & (u < panel) & (v >= 0) & (v < panel)
        img[v[ok], u[ok]] = bgr[o][ok]
        if crop:
            p0, p1 = uv(np.asarray(crop["min"], float)), uv(np.asarray(crop["max"], float))
            cv2.rectangle(img, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), (255, 170, 60), 1)  # [引用] OpenCV
        if outline_w is not None:
            uu, vv = uv(np.vstack([outline_w, outline_w[:1]]))
            cv2.polylines(img, [np.stack([uu, vv], 1).astype(np.int32)], False, (0, 200, 0), 1)  # [引用] OpenCV
        bar = int(np.rint(0.1 * sc))
        cv2.line(img, (30, panel - 12), (30 + bar, panel - 12), (255, 255, 255), 2)
        cv2.putText(img, "10 cm", (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1,
                    cv2.LINE_AA)
        cv2.putText(img, title, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        return img

    top = make(0, 2, False, means[:, 1], "top: x right, z down (blue = crop, green = board, red = cut by crop)")
    side = make(0, 1, True, means[:, 2], "side: x right, y up (table = y 0)")
    out: np.ndarray = np.hstack([top, np.full((panel, 6, 3), 120, np.uint8), side])
    return out


# ---------------------------------------------------------------- cleanup / export：渲染對照
CLEANUP_COMPARE_LABELS = ("before", "after cleanup")
EXPORT_COMPARE_LABELS = ("cleaned.ply (SH 3)", ".splat (SH 0, 8-bit)")


def draw_render_compare(rows: Sequence[tuple[str, np.ndarray, np.ndarray, np.ndarray]],
                        labels: tuple[str, str], tile_w: int = 600) -> np.ndarray:
    """每列「GT | a | b」（RGB 0–1）。cleanup 與 export 的 draw_compare 只差標籤文字，合併成一個函式。"""
    out = []
    for name, gt, a, b in rows:
        tiles = []
        for img, label in ((gt, f"GT {name}"), (a, labels[0]), (b, labels[1])):
            t = _fit_width(to_bgr8(img), tile_w)
            _label(t, label, (10, 28), 0.7, 2)
            tiles.append(t)
        sep = np.full((tiles[0].shape[0], 6, 3), 255, np.uint8)
        out.append(np.hstack([tiles[0], sep, tiles[1], sep, tiles[2]]))
        out.append(np.full((6, out[-1].shape[1], 3), 255, np.uint8))
    res: np.ndarray = np.vstack(out)
    return res


# ---------------------------------------------------------------- train_sweep：物體周邊的對照（M5）
def draw_sweep_compare(rows: Sequence[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
                       labels: tuple[str, str], tile_w: int = 520) -> np.ndarray | None:
    """每列「實拍 | 基準組 | 本組」（RGB uint8），裁到遮罩外框（物體周邊放大）；rows 是 (名稱, 實拍, a, b, 遮罩)。

    移植自原資料夾 tools/train_sweep.py 的 draw_compare（畫法不變，改成回傳影像；沒有列時回傳 None）。
    """
    import cv2

    out = []
    for name, gt, a, b, m in rows:
        y0, y1, x0, x1 = mask_bbox(m)
        tiles = []
        for img, lab in zip((gt, a, b), (f"GT {name}", *labels), strict=True):
            c = img[y0:y1, x0:x1, ::-1]                                       # RGB → BGR
            h = max(1, round(c.shape[0] * tile_w / c.shape[1]))
            t = cv2.resize(np.ascontiguousarray(c), (tile_w, h), interpolation=cv2.INTER_AREA)  # [引用] OpenCV
            _label(t, lab, (8, 24), 0.6, 2)
            tiles.append(t)
        sep = np.full((tiles[0].shape[0], 6, 3), 255, np.uint8)
        out.append(np.hstack([tiles[0], sep, tiles[1], sep, tiles[2]]))
        out.append(np.full((6, out[-1].shape[1], 3), 255, np.uint8))
    if not out:
        return None
    res: np.ndarray = np.vstack(out)
    return res


# ---------------------------------------------------------------- dense：多列影像
def compose_rows(rows: Sequence[Sequence[tuple[np.ndarray, str]]], tile_w: int = 640) -> np.ndarray:
    """每列若干張（BGR uint8, 標籤），縮到同寬後橫排；各列寬度不同時右側補白。"""
    out = []
    for row in rows:
        tiles = []
        for img, lab in row:
            t = _fit_width(img, tile_w)
            _label(t, lab, (8, 24), 0.6, 2)
            tiles.append(t)
        sep = np.full((tiles[0].shape[0], 6, 3), 255, np.uint8)
        line = tiles[0]
        for t in tiles[1:]:
            line = np.hstack([line, sep, t])
        out += [line, np.full((6, line.shape[1], 3), 255, np.uint8)]
    width = max(r.shape[1] for r in out)
    out = [np.pad(r, ((0, 0), (0, width - r.shape[1]), (0, 0)), constant_values=255) for r in out]
    res: np.ndarray = np.vstack(out)
    return res
