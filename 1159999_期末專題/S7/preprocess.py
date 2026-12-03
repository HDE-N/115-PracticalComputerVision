"""S7：影像前處理（伺服器端）—— 模糊、重複、曝光檢查，挑出要給 SfM 的影像

用途：
  讀 S6 的 manifest.csv，逐張計算清晰度（Laplacian 變異數）、平均亮度、過曝比例；
  以「組」為單位決定保留或剔除（rig 約束需要整組），保留的影像以硬連結放到 images/cam{i}/<group>.jpg 給 S8。
  原始檔不動，所有決定與原因寫在 frames.csv。

輸入：
  output/06_ingest/<scene>/<run>/（預設 latest.txt，可用 --input-run 指定）：manifest.csv、stats.json（raw_dir）
  config/params.yaml 的 preprocess

輸出（output/07_preprocess/<scene>/run_*/）：
  images/cam{i}/<group>.jpg    保留的影像（硬連結到 data/raw，不佔空間；S8 每個資料夾 = 一台相機）
  frames.csv                   每張：清晰度、相對清晰度、亮度、過曝比例、各項旗標、是否保留、原因
  groups.csv                   每組：保留與否、原因、與上一個保留組的差異
  rejected_pNN.jpg             被剔除或被標記的影像縮圖（有才產生，方便人工確認）
  stats.json、checks.json、timing.json、config_used.yaml、run.log

範例：
  python S7/preprocess.py --scene box_001
  python S7/preprocess.py --scene box_001 --input-run run_20261203_042337 --set params.preprocess.blur_rel_ratio=0.4

結束碼：0 = 通過（保留比例 ≥ min_keep_ratio，更新 latest.txt）；2 = 未通過；1 = 執行錯誤。

判定規則（參數在 config/params.yaml preprocess）：
  1. S6 判定為有問題（缺檔 / 損壞）的組一律剔除；Pi 標記「待重拍」的組在 reject_flagged = true 時剔除。
  2. 模糊：縮圖（寬 thumb_width）的 Laplacian 變異數 < blur_abs_min，或 < 該相機中位數 × blur_rel_ratio。
  3. 同一組中模糊影像數 ≥ group_reject_bad 時整組剔除。
  4. 重複：與「上一個保留組」各相機縮圖的平均灰階絕對差 < dedupe_min_diff 時剔除（拍攝時連按兩次）。
  5. 曝光：過曝像素（≥ 250）比例 > saturated_max_ratio、平均亮度 < dark_mean_min 只標記、不剔除。

程式來源：
  ① 外部套件 / GitHub 倉庫（只呼叫函式，未複製外部原始碼）
     - OpenCV（opencv-python 4.11）：cv2.imdecode（灰階解碼）、cv2.resize（INTER_AREA 縮圖）、cv2.Laplacian（二階導數）、
       cv2.putText / cv2.rectangle（縮圖標註）
     - NumPy：變異數、中位數、平均絕對差；Python concurrent.futures.ThreadPoolExecutor（平行計算）
     - 方法：「Laplacian 變異數」清晰度指標出自 Pech-Pacheco et al., "Diatom autofocusing in brightfield microscopy:
       a comparative study," ICPR 2000（本檔依其定義自行實作：Laplacian 響應的變異數）
  ② 本專題既有模組（先前階段撰寫）
     - common/core/step.py：Step（共用參數、上游 run、計時、門檻、latest.txt）、main_guard
     - common/core/io_utils.py：load_csv、load_json、save_csv、link_or_copy（硬連結）、imwrite、resolve_path、rel
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - 以組為單位的判定流程（絕對 + 相對門檻、整組剔除、與上一個保留組比較的去重複）、曝光旗標、
       images/cam{i}/ 的輸出結構、frames.csv / groups.csv 格式、剔除影像總覽
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.io_utils import (imwrite, link_or_copy, load_csv, load_json, rel, resolve_path,  # noqa: E402
                                  save_csv)
from common.core.step import Step, main_guard  # noqa: E402


def measure(path: Path, thumb_w: int) -> dict:
    """灰階解碼一次：過曝比例、平均亮度（全解析度）；Laplacian 變異數與縮圖（縮小後計算，與解析度無關、較不受雜訊影響）。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)  # [引用] OpenCV：JPEG 解碼為灰階
    if gray is None:
        return {"error": "無法解碼"}
    h, w = gray.shape
    th = max(1, round(h * thumb_w / w))
    small = cv2.resize(gray, (thumb_w, th), interpolation=cv2.INTER_AREA)  # [引用] OpenCV：面積平均縮圖
    lap = cv2.Laplacian(small, cv2.CV_64F)  # [引用] OpenCV：Laplacian；變異數作為清晰度（Pech-Pacheco 2000）
    return {"lap_var": float(lap.var()), "mean": float(gray.mean()),
            "sat_ratio": float(np.count_nonzero(gray >= 250)) / gray.size,
            "thumb": small}


def draw_sheet(items: list[dict], out_dir: Path, per_row: int = 6, per_page: int = 48) -> list[Path]:
    """被剔除 / 被標記的影像縮圖：紅框 = 剔除、橘框 = 只標記；左上角寫組名、相機與原因代碼。"""
    if not items:
        return []
    tw = 320
    paths = []
    for page, start in enumerate(range(0, len(items), per_page), 1):
        chunk = items[start:start + per_page]
        per_row = min(per_row, len(chunk))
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
        p = out_dir / f"rejected_p{page:02d}.jpg"
        imwrite(p, sheet)
        paths.append(p)
    return paths


def main() -> int:
    step = Step("preprocess", __doc__)
    log, P, root = step.log, step.params, step.root
    up = step.upstream("ingest")
    ingest_stats = load_json(up / "stats.json")
    raw_dir = resolve_path(ingest_stats["raw_dir"], root)
    manifest = load_csv(up / "manifest.csv")
    cam_ids = [int(c) for c in ingest_stats["cameras"]]
    log.info(f"影像來源：{rel(raw_dir, root)}（{ingest_stats['n_groups']} 組、相機 {cam_ids}）")

    thumb_w = int(P.get("thumb_width", 640))
    abs_min = float(P.get("blur_abs_min", 15.0))
    rel_ratio = float(P.get("blur_rel_ratio", 0.35))
    group_bad = int(P.get("group_reject_bad", 1))
    dedupe = float(P.get("dedupe_min_diff", 1.5))
    sat_max = float(P.get("saturated_max_ratio", 0.05))
    dark_min = float(P.get("dark_mean_min", 25))
    reject_flagged = bool(P.get("reject_flagged", True))

    # 依組整理 manifest（S6 已確認的檔案狀態）
    groups: dict[str, dict] = {}
    for m in manifest:
        g = groups.setdefault(m["group"], {"group": m["group"], "status": m["group_status"], "frames": {}})
        g["frames"][int(m["cam"])] = m
    names = sorted(groups)

    # ---- 1. 逐張量測 ----
    rows: dict[tuple[str, int], dict] = {}
    with step.stage("量測清晰度與曝光"):
        jobs = [(g, c) for g in names for c in cam_ids
                if c in groups[g]["frames"] and groups[g]["frames"][c]["status"] == "ok"]
        with ThreadPoolExecutor(max_workers=8) as ex:  # [引用] Python concurrent.futures
            results = ex.map(lambda gc: measure(raw_dir / groups[gc[0]]["frames"][gc[1]]["file"], thumb_w), jobs)
            for (g, c), r in zip(jobs, results):
                rows[(g, c)] = r

    # 各相機清晰度中位數（只用 S6 判定正常的影像）
    med = {}
    for c in cam_ids:
        vals = [r["lap_var"] for (g, cc), r in rows.items() if cc == c and "lap_var" in r]
        med[c] = float(np.median(vals)) if vals else float("nan")
        log.info(f"cam{c} 清晰度中位數 {med[c]:.1f}（模糊門檻 {max(abs_min, med[c] * rel_ratio):.1f}）")

    # ---- 2. 逐組判定 ----
    frames_out, groups_out, sheet_items = [], [], []
    last_kept: str | None = None
    for g in names:
        info = groups[g]
        reasons, n_blur = [], 0
        if info["status"] == "bad":
            reasons.append("S6 判定檔案有問題")
        elif info["status"] == "retake" and reject_flagged:
            reasons.append("Pi 標記待重拍")
        per_cam = {}
        for c in cam_ids:
            r = rows.get((g, c), {})
            f = {"group": g, "cam": c, "file": info["frames"].get(c, {}).get("file", ""),
                 "lap_var": r.get("lap_var"), "lap_rel": None, "mean": r.get("mean"), "sat_ratio": r.get("sat_ratio"),
                 "blurry": False, "saturated": False, "dark": False}
            if "error" in r or not r:
                f["note"] = r.get("error", "S6 判定有問題，未量測")
            else:
                f["lap_rel"] = r["lap_var"] / med[c] if med[c] > 0 else None
                f["blurry"] = r["lap_var"] < abs_min or r["lap_var"] < med[c] * rel_ratio
                f["saturated"] = r["sat_ratio"] > sat_max
                f["dark"] = r["mean"] < dark_min
                n_blur += f["blurry"]
            per_cam[c] = f
        if n_blur >= group_bad:
            reasons.append(f"模糊 {n_blur} 張")

        # 去重複：與上一個保留組比較
        diff = None
        if not reasons and last_kept is not None and dedupe > 0:
            ds = [np.abs(rows[(g, c)]["thumb"].astype(np.float32) - rows[(last_kept, c)]["thumb"].astype(np.float32)).mean()
                  for c in cam_ids if "thumb" in rows.get((g, c), {}) and "thumb" in rows.get((last_kept, c), {})]
            diff = float(np.mean(ds)) if ds else None
            if diff is not None and diff < dedupe:
                reasons.append(f"與 {last_kept} 幾乎相同（差異 {diff:.2f}）")
        keep = not reasons
        if keep:
            last_kept = g
        for c, f in per_cam.items():
            codes = "".join(k for k, flag in (("B", f["blurry"]), ("S", f["saturated"]), ("D", f["dark"])) if flag)
            f.update(keep=keep, reason="；".join(reasons), flags=codes)
            frames_out.append(f)
            r = rows.get((g, c), {})
            if "thumb" in r and (not keep or codes):
                sheet_items.append({"group": g, "cam": c, "keep": keep, "thumb": r["thumb"],
                                    "codes": codes or ("X" if not keep else "")})
        groups_out.append({"group": g, "keep": keep, "reason": "；".join(reasons), "s6_status": info["status"],
                           "n_blurry": n_blur, "diff_prev_kept": None if diff is None else round(diff, 2)})

    # ---- 3. 輸出保留的影像（硬連結）----
    kept = [x["group"] for x in groups_out if x["keep"]]
    with step.stage("輸出 images/cam{i}/"):
        for g in kept:
            for c in cam_ids:
                link_or_copy(raw_dir / groups[g]["frames"][c]["file"], step.run_dir / "images" / f"cam{c}" / f"{g}.jpg")
    save_csv(step.run_dir / "frames.csv", frames_out,
             ["group", "cam", "file", "keep", "reason", "flags", "lap_var", "lap_rel", "mean", "sat_ratio",
              "blurry", "saturated", "dark", "note"])
    save_csv(step.run_dir / "groups.csv", groups_out)
    sheets = draw_sheet(sheet_items, step.run_dir)

    # ---- 4. 門檻 ----
    n = len(groups_out)
    keep_ratio = len(kept) / n if n else 0.0
    rej = {k: sum(1 for x in groups_out if k in x["reason"]) for k in ("S6", "待重拍", "模糊", "幾乎相同")}
    n_sat = sum(f["saturated"] for f in frames_out)
    n_dark = sum(f["dark"] for f in frames_out)
    step.check("保留比例", keep_ratio >= float(P.get("min_keep_ratio", 0.8)),
               f"{len(kept)}/{n} 組 = {keep_ratio:.1%}（剔除：S6 有問題 {rej['S6']}、待重拍 {rej['待重拍']}、"
               f"模糊 {rej['模糊']}、重複 {rej['幾乎相同']}）")
    step.check(f"過曝（≥250 的像素 > {sat_max:.0%}）的影像", n_sat == 0, f"{n_sat} 張（只標記）", warn_only=True)
    step.check(f"過暗（平均亮度 < {dark_min:g}）的影像", n_dark == 0, f"{n_dark} 張（只標記）", warn_only=True)

    lap = {f"cam{c}": {"median": med[c],
                       "min": min((f["lap_var"] for f in frames_out if f["cam"] == c and f["lap_var"] is not None),
                                  default=None),
                       "min_rel": min((f["lap_rel"] for f in frames_out if f["cam"] == c and f["lap_rel"] is not None),
                                      default=None)} for c in cam_ids}
    diffs = [x["diff_prev_kept"] for x in groups_out if x["diff_prev_kept"] is not None]
    stats = {"input_run": up.name, "raw_dir": ingest_stats["raw_dir"], "cameras": cam_ids,
             "image_size": ingest_stats.get("image_size"), "profile": ingest_stats.get("profile"),
             "n_groups": n, "n_kept": len(kept), "keep_ratio": keep_ratio, "rejected": rej,
             "kept_groups": kept, "n_images_kept": len(kept) * len(cam_ids),
             "sharpness": lap, "diff_prev_kept_min": min(diffs) if diffs else None,
             "n_saturated": n_sat, "n_dark": n_dark,
             "sat_ratio_max": max((f["sat_ratio"] for f in frames_out if f["sat_ratio"] is not None), default=None),
             "images_dir": "images", "sheets": [p.name for p in sheets]}
    log.info(f"保留 {len(kept)}/{n} 組（{len(kept) * len(cam_ids)} 張）→ {rel(step.run_dir / 'images', root)}")
    if sheets:
        log.info(f"剔除 / 標記的影像：{', '.join(p.name for p in sheets)}")
    return step.finish(stats)


if __name__ == "__main__":
    main_guard(main)
