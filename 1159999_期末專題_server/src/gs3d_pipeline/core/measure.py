"""物體分割與尺寸量測（evaluate、dense 共用）。

做法：
  桌面以上的點 → 俯視（x–z）格點 → 閉運算 → 8 連通區域 → 依點數排序 → 最小外接矩形求方向 → 長寬高取百分位。
輸入可以是 3DGS 的高斯中心（evaluate）或 MVS 稠密點（dense），座標都是 align 後的公尺、Y 朝上。
多物體（M6c）：match_objects 把場景檔列出的物體與量到的區域依尺寸一對一配對。

程式來源：
  ① OpenCV cv2.morphologyEx、cv2.connectedComponentsWithStats、cv2.minAreaRect / cv2.boxPoints、繪圖函式；NumPy；
     scipy.optimize.linear_sum_assignment（多物體配對）
  ② 移植自原資料夾 common/core/measure.py（2026-12-12）：量測與分割的計算不變；
     draw_check 改成回傳影像（原版直接寫檔），由步驟以 core/images.py 的 imwrite 寫出
  ③ 自行撰寫（原資料夾 S11 撰寫）：物體分割、百分位尺寸量測、物體周圍桌面高度、量測檢查圖；
     M6c（2026-12-13）：dims_err_pct、match_objects、draw_check 的 matched 參數
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import cv2
import numpy as np
from numpy.typing import ArrayLike


def measure_component(pts: np.ndarray, cells_xz: np.ndarray, table_y: float,
                      pct: tuple[float, float]) -> dict[str, Any]:
    """pts：該團的點 (N, 3)；cells_xz：該團格子中心 (M, 2)。回傳長寬高（公尺）、方向與俯視四角。"""
    if len(cells_xz) >= 2:
        # [引用] cv2.minAreaRect / cv2.boxPoints：點集的最小面積外接矩形與四角
        box = cv2.boxPoints(cv2.minAreaRect(cells_xz.astype(np.float32))).astype(float)
        e1 = box[1] - box[0]
        n = np.linalg.norm(e1)
        e1 = e1 / n if n > 1e-12 else np.array([1.0, 0.0])
    else:
        e1 = np.array([1.0, 0.0])
    e2 = np.array([-e1[1], e1[0]])
    p = pts[:, [0, 2]]
    u, v = p @ e1, p @ e2
    u0, u1 = np.percentile(u, pct)
    v0, v1 = np.percentile(v, pct)
    if (v1 - v0) > (u1 - u0):                         # e1 一律是長邊：兩軸互換後重算範圍
        e1, e2 = e2.copy(), -e1
        u0, u1 = np.percentile(p @ e1, pct)
        v0, v1 = np.percentile(p @ e2, pct)
    top = float(np.percentile(pts[:, 1], pct[1]))
    L, W, H = float(u1 - u0), float(v1 - v0), top - table_y
    c = (u0 + u1) / 2 * e1 + (v0 + v1) / 2 * e2
    corners = np.array([c + sa * L / 2 * e1 + sb * W / 2 * e2 for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    return {"n": len(pts), "length_m": L, "width_m": W, "height_m": H, "top_y_m": top,
            "center_xz_m": c, "axis_long_xz": e1, "axis_short_xz": e2,
            "yaw_deg": float(np.degrees(np.arctan2(e1[1], e1[0]))),
            "u_range": (float(u0), float(u1)), "v_range": (float(v0), float(v1)), "corners_xz_m": corners}


def segment_objects(pts: np.ndarray, table_y: float, cell: float, min_cnt: int, n_list: int,
                    pct: tuple[float, float]) -> tuple[list[dict[str, Any]], dict[str, Any] | None, np.ndarray]:
    """pts：桌面以上的點 (N, 3)。回傳（前 n_list 大的物體量測、最大的一團、屬於最大一團的點的布林遮罩）。

    點數 < 100 時不分割（回傳空的列表、None）。
    """
    comps: list[dict[str, Any]] = []
    best: dict[str, Any] | None = None
    chosen_mask = np.zeros(len(pts), bool)
    if len(pts) < 100:
        return comps, best, chosen_mask
    xz = pts[:, [0, 2]]
    lo = xz.min(0)
    ij = np.floor((xz - lo) / cell).astype(int)
    cnt = np.zeros((ij[:, 1].max() + 1, ij[:, 0].max() + 1), np.int32)
    np.add.at(cnt, (ij[:, 1], ij[:, 0]), 1)
    occ = (cnt >= min_cnt).astype(np.uint8)
    # [引用] cv2.morphologyEx（閉運算補小洞）、cv2.connectedComponentsWithStats（8 連通區域）
    occ = cv2.morphologyEx(occ, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n_lab, lab, _, _ = cv2.connectedComponentsWithStats(occ, connectivity=8)
    lab_pt = lab[ij[:, 1], ij[:, 0]]
    counts = np.bincount(lab_pt, minlength=n_lab)
    counts[0] = 0
    for c_id in [int(c) for c in np.argsort(-counts)[:n_list] if counts[c] > 0]:
        cells = np.argwhere(lab == c_id)                     # (row = z, col = x)
        cells_xz = lo + (cells[:, ::-1] + 0.5) * cell
        m = measure_component(pts[lab_pt == c_id], cells_xz, table_y, pct)
        m["label"] = c_id
        comps.append(m)
    if comps:
        best = comps[0]
        chosen_mask = lab_pt == best["label"]
    return comps, best, chosen_mask


def dims_err_pct(measured_mm: Sequence[float], ref_mm: Sequence[float]) -> list[float]:
    """兩邊各自由大到小排序後逐一比較的誤差（%，相對於實測）。"""
    mm = sorted((float(x) for x in measured_mm), reverse=True)
    r = sorted((float(x) for x in ref_mm), reverse=True)
    return [abs(a - b) / b * 100 for a, b in zip(mm, r, strict=True)]


def match_objects(refs_mm: Sequence[Sequence[float]],
                  comps_mm: Sequence[Sequence[float]]) -> list[tuple[int | None, list[float] | None]]:
    """多物體配對（M6c）：每個實測物體對到一個量到的區域。

    成本 = 排序後三邊誤差的最大值（%）；以 scipy linear_sum_assignment 求總成本最小的一對一配對。
    回傳與 refs_mm 同順序的（區域索引, 三邊誤差 %）；區域比物體少時，沒配到的物體為（None, None）。
    """
    from scipy.optimize import linear_sum_assignment

    out: list[tuple[int | None, list[float] | None]] = [(None, None)] * len(refs_mm)
    if not refs_mm or not comps_mm:
        return out
    errs = [[dims_err_pct(c, r) for c in comps_mm] for r in refs_mm]
    cost = np.array([[max(e) for e in row] for row in errs], float)
    # [引用] scipy.optimize.linear_sum_assignment：矩形成本矩陣的最小總成本一對一配對（匈牙利法的變形）
    rows, cols = linear_sum_assignment(cost)
    for i, j in zip(rows, cols, strict=True):
        out[int(i)] = (int(j), errs[int(i)][int(j)])
    return out


def box_distance(xz: np.ndarray, best: Mapping[str, Any]) -> np.ndarray:
    """俯視平面上各點到量測外接矩形的距離（矩形外為正、矩形內為負或 0，以兩軸較大者計）。"""
    du = np.abs(xz @ best["axis_long_xz"] - np.mean(best["u_range"])) - best["length_m"] / 2
    dv = np.abs(xz @ best["axis_short_xz"] - np.mean(best["v_range"])) - best["width_m"] / 2
    return np.maximum(du, dv)


def draw_check(sel_pts: np.ndarray, sel_rgb: np.ndarray, chosen_mask: np.ndarray,
               comps: Sequence[Mapping[str, Any]], best: Mapping[str, Any], ctx_pts: np.ndarray,
               ctx_rgb: np.ndarray, table_y: float, crop: Mapping[str, Any] | None, panel: int = 800,
               unit: str = "gaussians", matched: Sequence[int] | None = None) -> np.ndarray:
    """量測檢查圖（BGR uint8），由呼叫端寫檔。

    左：俯視（x 右、z 下），所有物體灰色、選到的一團彩色 + 綠框；右：沿長邊的側視（含周圍桌面），桌面線與頂面線。
    matched（M6c 多物體）：配對到實測物體的區域索引（comps 的位置），這些區域也畫綠框；None = 同原版。
    """
    green = set(matched or ())
    # ---- 俯視
    if crop:
        lo = np.array([crop["min"][0], crop["min"][2]], float)
        hi = np.array([crop["max"][0], crop["max"][2]], float)
    else:
        lo, hi = np.percentile(sel_pts[:, [0, 2]], 1, axis=0), np.percentile(sel_pts[:, [0, 2]], 99, axis=0)
    pad = 0.05 * float((hi - lo).max())
    lo, hi = lo - pad, hi + pad
    sc = (panel - 60) / max(float((hi - lo).max()), 1e-9)

    def uv(xz: ArrayLike) -> tuple[np.ndarray, np.ndarray]:
        a = np.asarray(xz, float)
        return (np.round(30 + (a[..., 0] - lo[0]) * sc).astype(int),
                np.round(30 + (a[..., 1] - lo[1]) * sc).astype(int))

    top = np.full((panel, panel, 3), 40, np.uint8)
    bgr = (np.clip(sel_rgb, 0, 1)[:, ::-1] * 255).astype(np.uint8)
    u, v = uv(sel_pts[:, [0, 2]])
    ok = (u >= 0) & (u < panel) & (v >= 0) & (v < panel)
    top[v[ok & ~chosen_mask], u[ok & ~chosen_mask]] = (110, 110, 110)
    order = np.flatnonzero(ok & chosen_mask)
    order = order[np.argsort(sel_pts[order, 1])]          # 高的畫在上面
    top[v[order], u[order]] = bgr[order]
    for i, c in enumerate(comps):
        cu, cv_ = uv(np.vstack([c["corners_xz_m"], c["corners_xz_m"][:1]]))
        col = (0, 220, 0) if c is best or i in green else (0, 200, 255)
        cv2.polylines(top, [np.stack([cu, cv_], 1).astype(np.int32)], False, col, 2 if c is best or i in green else 1)
        cv2.putText(top, f"#{i + 1}", (int(cu[0]) + 3, int(cv_[0]) - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, col, 1,
                    cv2.LINE_AA)
    bar = round(0.1 * sc)
    cv2.line(top, (30, panel - 12), (30 + bar, panel - 12), (255, 255, 255), 2)
    cv2.putText(top, "10 cm", (36 + bar, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(top, f"top: x right, z down ({unit}; gray = other objects, green = measured, yellow = #2..)", (10, 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(top, f"L {best['length_m'] * 1000:.1f} mm  W {best['width_m'] * 1000:.1f} mm  "
                     f"H {best['height_m'] * 1000:.1f} mm",
                (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 0), 2, cv2.LINE_AA)

    # ---- 側視：橫軸 = 沿長邊（u），縱軸 = y
    e1 = best["axis_long_xz"]
    u0, u1 = best["u_range"]
    y_lo, y_hi = table_y - 0.03, best["top_y_m"] + 0.04
    h_lo, h_hi = u0 - 0.04, u1 + 0.04
    sc2 = (panel - 80) / max(h_hi - h_lo, y_hi - y_lo, 1e-9)

    def uv2(hh: ArrayLike, yy: ArrayLike) -> tuple[np.ndarray, np.ndarray]:
        return (np.round(40 + (np.asarray(hh) - h_lo) * sc2).astype(int),
                np.round(panel - 40 - (np.asarray(yy) - y_lo) * sc2).astype(int))

    side = np.full((panel, panel, 3), 40, np.uint8)
    for pts_, rgb_, chosen in ((ctx_pts, ctx_rgb, False), (sel_pts[chosen_mask], sel_rgb[chosen_mask], True)):
        if len(pts_) == 0:
            continue
        hu, hv = uv2(pts_[:, [0, 2]] @ e1, pts_[:, 1])
        okk = (hu >= 0) & (hu < panel) & (hv >= 0) & (hv < panel)
        if chosen:
            side[hv[okk], hu[okk]] = (np.clip(rgb_[okk], 0, 1)[:, ::-1] * 255).astype(np.uint8)
        else:
            side[hv[okk], hu[okk]] = (120, 120, 120)
    for yy, col, label in ((table_y, (255, 200, 0), f"table y = {table_y * 1000:.1f} mm"),
                           (best["top_y_m"], (0, 220, 0), f"top y = {best['top_y_m'] * 1000:.1f} mm")):
        _, vv = uv2(h_lo, yy)
        cv2.line(side, (0, int(vv)), (panel - 1, int(vv)), col, 1)
        cv2.putText(side, label, (10, int(vv) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1, cv2.LINE_AA)
    bar2 = round(0.05 * sc2)
    cv2.line(side, (40, panel - 12), (40 + bar2, panel - 12), (255, 255, 255), 2)
    cv2.putText(side, "5 cm", (46 + bar2, panel - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(side, "side along long axis (gray = table / nearby, color = measured object)", (10, 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.putText(side, f"H {best['height_m'] * 1000:.1f} mm", (10, 44), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 0), 2,
                cv2.LINE_AA)
    return np.hstack([top, np.full((panel, 6, 3), 120, np.uint8), side])
