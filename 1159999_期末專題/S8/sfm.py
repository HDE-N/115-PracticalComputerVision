"""S8：位姿估計（伺服器端）—— COLMAP Structure-from-Motion，固定 S3 內參（可選 rig 約束），輸出去畸變模型

用途：
  讀 S7 保留的影像（images/cam{i}/<group>.jpg），以 COLMAP 估計每張影像的相機位姿與稀疏點雲，
  再輸出去畸變的 PINHOLE 影像與模型（3DGS 需要無畸變的針孔模型）。
  有 S3 標定（config/rig.yaml 的場景設定檔）時固定內參；params.sfm.use_rig 為 true 時再以 rig 外參固定同一組影像的相對位姿。
  rig.yaml 有外參時，另以同組 cam0 / cam{i} 的兩視幾何檢查外參是否仍符合（相機被轉動 / 碰到時會不符）。

輸入：
  output/07_preprocess/<scene>/<run>/（預設 latest.txt，可用 --input-run 指定）：images/cam{i}/、stats.json
  config/rig.yaml（profiles.<scene.profile>）、config/pipeline.yaml 的 colmap、config/params.yaml 的 sfm

輸出（output/08_sfm/<scene>/run_*/）：
  undistorted/images/、undistorted/sparse/   去畸變影像與模型（S10 gsplat 的 --data-dir）
  sparse_txt/                                 去畸變模型的文字格式（S9 讀取）
  sparse/<k>/、sparse_raw_txt/                原始（含畸變）模型
  database.db                                 COLMAP 資料庫
  images.csv、rig_check.csv、camera_path.jpg  每張影像的註冊結果、外參檢查、相機軌跡圖
  stats.json、checks.json、timing.json、config_used.yaml、run.log、logs/*.log

範例：
  python S8/sfm.py --scene box_001
  python S8/sfm.py --scene box_001 --input-run run_20261203_042856
  python S8/sfm.py --scene box_001 --set pipeline.colmap.mapper=global      # 改用全域式 SfM（GLOMAP）比較
  python S8/sfm.py --scene box_001 --no-latest --set pipeline.colmap.preset=guided   # 設定組（HQ_PLAN.md B 階段；tools/sfm_sweep.py 依序比較）

設定組（第 2 版，2026-12-12）：config/pipeline.yaml 的 colmap.preset 選用 colmap.presets 中的一組
  （feature_extractor / matcher / mapper_args：額外參數；feature_gpu: false：特徵擷取必須用 CPU；mapper_kind：incremental | global）。
  預設 default（空的設定組）= 第 1 版行為。執行前對本次會用到的每個 COLMAP 指令跑 `colmap <指令> -h` 確認參數名稱，不符就停止（結束碼 1）。

GPU：特徵擷取（SIFT）、配對、重建的 bundle adjustment（incremental：--Mapper.ba_use_gpu；
     global：--GlobalMapper.gp_use_gpu / ba_ceres_use_gpu）預設都用 GPU（config/pipeline.yaml 的 colmap.use_gpu: auto）。
     各步驟只有在 GPU 失敗時才各自改用 CPU；COLMAP 的 Ceres 沒有編入 CUDA 時會自行改用 CPU 而不報錯，
     本程式從 mapper 記錄判斷。實際使用情形記在 stats.json 的 gpu_used / mapper_gpu_log。

結束碼：0 = 通過（註冊率、平均重投影誤差、模型數、use_rig 時的外參一致性，更新 latest.txt）；2 = 未通過；1 = 執行錯誤。

程式來源：
  ① 外部套件 / GitHub 倉庫（只以子行程呼叫或呼叫函式，未複製外部原始碼）
     - COLMAP 4.2.1（github.com/colmap/colmap，conda-forge CUDA 版，BSD）：feature_extractor、rig_configurator、
       exhaustive_matcher、matches_importer、vocab_tree_matcher、mapper、global_mapper、image_undistorter、model_converter；
       rig 設定檔格式依 COLMAP 文件 rigs（image_prefix / ref_sensor / cam_from_rig_rotation [w,x,y,z] / cam_from_rig_translation）；
       資料庫 pair_id = image_id1 × 2147483647 + image_id2、keypoints / two_view_geometries 的欄位依 COLMAP database 格式
     - 方法：增量式 SfM（Schönberger & Frahm, "Structure-from-Motion Revisited," CVPR 2016）由 COLMAP mapper 執行；
       全域式 SfM（Pan et al., "Global Structure-from-Motion Revisited," ECCV 2024，GLOMAP）由 COLMAP global_mapper 執行
     - OpenCV（opencv-python 4.11）：cv2.undistortPoints、cv2.findEssentialMat、cv2.recoverPose（外參一致性檢查）、
       cv2.circle / cv2.line / cv2.putText（軌跡圖）
     - NumPy、Python sqlite3（讀 COLMAP 資料庫）
  ② 本專題既有模組（先前階段撰寫）
     - common/core/step.py：Step（共用參數、上游 run、run_cmd 執行外部指令並寫 logs/、計時、門檻、latest.txt）、main_guard
     - common/core/io_utils.py：load_json、save_csv、save_json、imwrite、resolve_path、rel
     - common/core/colmap_txt.py：read_model、model_stats（讀 COLMAP 文字模型、平均重投影誤差 / 軌跡長度）
     - common/core/geometry.py：R_to_qvec（旋轉矩陣 → 四元數 w,x,y,z）
     - common/core/colmap_cli.py：check_plan（第 2 版：`colmap <指令> -h` 參數名稱比對，與 S11/dense.py 共用）
     - common/core/plots.py：CAM_COLORS（REFACTOR_PLAN P1：與 S9 共用相機顏色）
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - P1 修正：extra_for（extra_args.matcher 套用到所有配對指令；原本以指令名稱查表而查不到）
     - 第 2 版：設定組合併（特徵 / 配對 / 重建參數、強制 CPU 特徵擷取、重建方式）、執行前參數名稱檢查的指令清單
     - 每台相機分開擷取特徵的流程、各步驟 GPU 失敗時各自退回 CPU、從 mapper 記錄判斷 BA 是否真的用到 GPU、
       incremental / global 兩種重建的參數切換、rig.yaml → rig_config.json 轉換、
       sequential 配對清單（前後 N 組 × 所有相機）、外參一致性檢查（兩視幾何與重建模型兩種）、
       多模型時挑選最大模型、images.csv / rig_check.csv / stats.json 格式、相機軌跡圖
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.colmap_cli import check_plan  # noqa: E402
from common.core.colmap_txt import read_model, model_stats  # noqa: E402
from common.core.geometry import R_to_qvec  # noqa: E402
from common.core.io_utils import imwrite, load_json, rel, resolve_path, save_csv, save_json  # noqa: E402
from common.core.plots import CAM_COLORS  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

PAIR_ID_FACTOR = 2147483647      # [引用] COLMAP database.h：pair_id = image_id1 * 2147483647 + image_id2（image_id1 < image_id2）
MAPPER_COMMANDS = {"incremental": "mapper", "global": "global_mapper"}
GPU_LOG_RE = re.compile(r"gpu|cuda", re.IGNORECASE)
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
GPU_FALLBACK_RE = re.compile(r"fall(ing)?\s*back|without\s+cuda|not\s+compiled|no\s+cuda|cpu", re.IGNORECASE)
# pipeline.yaml colmap.extra_args.matcher 套用到哪些 COLMAP 配對指令（REFACTOR_PLAN P1 修正：原本以指令名稱查表，
# extra_args.matcher 永遠查不到）
MATCHER_COMMANDS = ("exhaustive_matcher", "sequential_matcher", "matches_importer", "vocab_tree_matcher",
                    "spatial_matcher", "transitive_matcher")


def extra_for(extra: dict, name: str) -> list[str]:
    """colmap.extra_args 中要加在指令 name 後面的參數：配對指令先加共用的 extra_args.matcher，再加以指令名稱指定的。"""
    common = (extra.get("matcher") or []) if name in MATCHER_COMMANDS else []
    return [str(x) for x in [*common, *(extra.get(name) or [])]]


# ---------------------------------------------------------------- 設定整理
def rig_profile(cfg: dict, profile: str | None, cams: list[int], image_size, log) -> tuple[dict | None, bool]:
    """回傳 (rig.yaml 的設定檔, 是否可用來固定內參)。解析度或相機不符時不使用標定值。"""
    prof = (cfg.get("rig") or {}).get("profiles", {}).get(profile) if profile else None
    if not prof:
        log.warning(f"config/rig.yaml 沒有設定檔 {profile!r} 的標定結果 → COLMAP 自行估計內參")
        return None, False
    pcams = {int(k): v for k, v in (prof.get("cameras") or {}).items()}
    missing = [c for c in cams if c not in pcams]
    if missing:
        log.warning(f"rig.yaml 設定檔 {profile} 缺少相機 {missing} 的標定 → COLMAP 自行估計內參")
        return None, False
    if image_size and list(prof.get("image_size") or []) != list(image_size):
        log.warning(f"影像解析度 {image_size} ≠ 標定解析度 {prof.get('image_size')} → 標定無效，COLMAP 自行估計內參")
        return None, False
    if not prof.get("passed", True):
        log.warning(f"rig.yaml 設定檔 {profile} 標記為未通過 → COLMAP 自行估計內參")
        return None, False
    prof = dict(prof, cameras=pcams)
    return prof, True


def cam_from_ref(prof: dict, ref: int, cam: int) -> tuple[np.ndarray, np.ndarray]:
    """rig.yaml 的 cam_from_rig → cam_from_ref（ref = 參考相機；本專題 rig 座標 = cam0，結果即 cam_from_cam0）。"""
    def T(c):
        e = prof["cameras"][c]["cam_from_rig"]
        return np.asarray(e["R"], np.float64), np.asarray(e["t"], np.float64).reshape(3)
    Rr, tr = T(ref)
    Rc, tc = T(cam)
    R = Rc @ Rr.T
    return R, tc - R @ tr


def rot_angle_deg(R: np.ndarray) -> float:
    return float(np.degrees(np.arccos(np.clip((np.trace(R) - 1.0) / 2.0, -1.0, 1.0))))


def dir_angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.asarray(a, np.float64).ravel(), np.asarray(b, np.float64).ravel()
    return float(np.degrees(np.arccos(np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-15), -1.0, 1.0))))


# ---------------------------------------------------------------- COLMAP 資料庫（唯讀）
def db_names(db: Path) -> dict[str, int]:
    with sqlite3.connect(db) as c:
        return {n: i for i, n in c.execute("SELECT image_id, name FROM images")}


def db_keypoints(c: sqlite3.Connection, image_id: int) -> np.ndarray:
    # [引用] COLMAP database 格式：keypoints.data 為 float32、rows × cols（SIFT 為 6：x, y, a11, a12, a21, a22）
    rows, cols, data = c.execute("SELECT rows, cols, data FROM keypoints WHERE image_id=?", (image_id,)).fetchone()
    # COLMAP 影像座標以左上角為 (0, 0)、第一個像素中心為 (0.5, 0.5)；OpenCV 以像素中心為整數 → 減 0.5
    return np.frombuffer(data, np.float32).reshape(rows, cols)[:, :2].astype(np.float64) - 0.5


def db_inlier_matches(c: sqlite3.Connection, id1: int, id2: int) -> np.ndarray | None:
    """幾何驗證後的匹配（N × 2，第 0 欄屬於 id1）。"""
    a, b = min(id1, id2), max(id1, id2)
    row = c.execute("SELECT rows, cols, data FROM two_view_geometries WHERE pair_id=?",
                    (a * PAIR_ID_FACTOR + b,)).fetchone()
    if not row or not row[0]:
        return None
    m = np.frombuffer(row[2], np.uint32).reshape(row[0], row[1]).astype(np.int64)
    return m if id1 < id2 else m[:, ::-1]


def db_feature_stats(db: Path) -> dict:
    with sqlite3.connect(db) as c:
        n_img = c.execute("SELECT COUNT(*) FROM images").fetchone()[0]
        kp = [r[0] for r in c.execute("SELECT rows FROM keypoints")]
        n_pairs = c.execute("SELECT COUNT(*) FROM two_view_geometries WHERE rows > 0").fetchone()[0]
    return {"n_images_db": n_img, "keypoints_mean": float(np.mean(kp)) if kp else 0.0,
            "keypoints_min": int(min(kp)) if kp else 0, "n_verified_pairs": int(n_pairs)}


# ---------------------------------------------------------------- 外參一致性檢查
def two_view_rig_check(db: Path, prof: dict, cams: list[int], groups: list[str], min_inliers: int = 30) -> list[dict]:
    """每一組：以 cam0 與 cam{i} 的幾何驗證匹配估計相對位姿，和 rig.yaml 比較。"""
    ref = cams[0]
    names = db_names(db)
    out = []

    def K_D(cam):
        p = np.asarray(prof["cameras"][cam]["params"], np.float64)        # FULL_OPENCV：fx fy cx cy k1 k2 p1 p2 k3 k4 k5 k6
        return np.array([[p[0], 0, p[2]], [0, p[1], p[3]], [0, 0, 1.0]]), p[4:12]

    with sqlite3.connect(db) as c:
        for cam in cams[1:]:
            R_exp, t_exp = cam_from_ref(prof, ref, cam)
            K0, D0 = K_D(ref)
            K1, D1 = K_D(cam)
            for g in groups:
                row = {"group": g, "cam": cam, "n_inliers": 0, "rot_deg": None, "rot_diff_deg": None, "dir_diff_deg": None}
                out.append(row)
                i0, i1 = names.get(f"cam{ref}/{g}.jpg"), names.get(f"cam{cam}/{g}.jpg")
                m = db_inlier_matches(c, i0, i1) if i0 and i1 else None
                if m is None or len(m) < min_inliers:
                    row["n_inliers"] = 0 if m is None else len(m)
                    continue
                x0, x1 = db_keypoints(c, i0)[m[:, 0]], db_keypoints(c, i1)[m[:, 1]]
                # [引用] OpenCV：cv2.undistortPoints 以標定內參把像素座標轉成去畸變的正規化座標
                n0 = cv2.undistortPoints(x0.reshape(-1, 1, 2), K0, D0).reshape(-1, 2)
                n1 = cv2.undistortPoints(x1.reshape(-1, 1, 2), K1, D1).reshape(-1, 2)
                # [引用] OpenCV：cv2.findEssentialMat（RANSAC，門檻約 1 px）+ cv2.recoverPose（cheirality 選出 R、t）
                E, mask = cv2.findEssentialMat(n0, n1, np.eye(3), cv2.RANSAC, 0.9999, 1.0 / K0[0, 0])
                if E is None or E.shape != (3, 3):
                    continue
                n_ok, R, t, _ = cv2.recoverPose(E, n0, n1, np.eye(3), mask=mask)
                row.update({"n_inliers": int(n_ok), "rot_deg": rot_angle_deg(R),
                            "rot_diff_deg": rot_angle_deg(R @ R_exp.T), "dir_diff_deg": dir_angle_deg(t, t_exp)})
    return out


def model_rig_check(model, prof: dict, cams: list[int]) -> dict:
    """不加 rig 的重建中，每組 cam_i 相對 cam0 的位姿（BA 後，比兩視估計精確），和 rig.yaml 比較。"""
    ref = cams[0]
    by: dict[str, dict[int, object]] = {}
    for im in model.images.values():
        cam_dir, fname = im.name.split("/", 1)
        by.setdefault(Path(fname).stem, {})[int(cam_dir[3:])] = im
    res = {}
    for cam in cams[1:]:
        R_exp, t_exp = cam_from_ref(prof, ref, cam)
        rot, rdiff, ddiff, base = [], [], [], []
        for d in by.values():
            if ref not in d or cam not in d:
                continue
            R0, R1 = d[ref].R(), d[cam].R()
            R = R1 @ R0.T
            t = d[cam].tvec - R @ d[ref].tvec
            rot.append(rot_angle_deg(R))
            rdiff.append(rot_angle_deg(R @ R_exp.T))
            ddiff.append(dir_angle_deg(t, t_exp))
            base.append(float(np.linalg.norm(t)))
        if rot:
            res[f"cam{cam}"] = {"n_groups": len(rot), "rot_deg_median": float(np.median(rot)),
                                "rig_yaml_rot_deg": rot_angle_deg(R_exp),
                                "rot_diff_deg_median": float(np.median(rdiff)), "rot_diff_deg_max": float(np.max(rdiff)),
                                "dir_diff_deg_median": float(np.median(ddiff)),
                                "baseline_spread_pct": float(np.std(base) / np.median(base) * 100)}
    return res


# ---------------------------------------------------------------- 模型與輸出
def num_registered(model_dir: Path) -> int:
    # [引用] COLMAP images.bin 格式：開頭 uint64 = 影像數（只寫入已註冊的影像）
    with open(model_dir / "images.bin", "rb") as f:
        return struct.unpack("<Q", f.read(8))[0]


def sequential_pairs(groups: list[str], cams: list[int], overlap: int) -> list[tuple[str, str]]:
    """前後 overlap 組內、所有相機兩兩配對（含同一組的不同相機）。"""
    pairs = []
    for i, g in enumerate(groups):
        for j in range(i, min(len(groups), i + overlap + 1)):
            for ca in cams:
                for cb in cams:
                    if j == i and cb <= ca:
                        continue
                    pairs.append((f"cam{ca}/{g}.jpg", f"cam{cb}/{groups[j]}.jpg"))
    return pairs


def draw_camera_path(model, cams: list[int], path: Path, size: int = 1000) -> None:
    """俯視圖：垂直方向取所有相機「影像向上」方向（相機座標 −y）在世界座標的平均（手持 rig 時相機大致保持水平），
    水平面上再以相機中心的 PCA 決定 x 軸。S9 對齊之前沒有真正的重力方向，這只是方便人工檢查的近似。"""
    ims = sorted(model.images.values(), key=lambda im: im.name)
    if len(ims) < 3:
        return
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
    px = lambda q: (int(40 + (q[0] - lo[0]) * scale), int(size - 40 - (q[1] - lo[1]) * scale))  # noqa: E731
    img = np.full((size, size, 3), 255, np.uint8)
    for q in pp:
        cv2.circle(img, px(q), 1, (185, 185, 185), -1)
    by_cam: dict[int, list] = {}
    for im, q in zip(ims, pc):
        cam_dir, fname = im.name.split("/", 1)
        by_cam.setdefault(int(cam_dir[3:]), []).append((Path(fname).stem, q))
    for cam in sorted(by_cam):
        col = CAM_COLORS[cam % len(CAM_COLORS)]
        seq = by_cam[cam]
        for (_, a), (_, b) in zip(seq, seq[1:]):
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
    imwrite(path, img)


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("sfm", __doc__)
    log, P, root, run = step.log, step.params, step.root, step.run_dir
    pipe = step.cfg["pipeline"].get("colmap", {})
    scene = step.cfg["scene"]

    up = step.upstream("preprocess")
    pre = load_json(up / "stats.json")
    img_dir = up / pre.get("images_dir", "images")
    cams = sorted(int(d.name[3:]) for d in img_dir.iterdir() if d.is_dir() and d.name.startswith("cam"))
    lists = {c: sorted(p.name for p in (img_dir / f"cam{c}").glob("*.jpg")) for c in cams}
    groups = sorted({Path(n).stem for c in cams for n in lists[c]})
    n_input = sum(len(v) for v in lists.values())
    if n_input == 0:
        return step.fail(f"{rel(img_dir, root)} 沒有影像")
    log.info(f"影像：{rel(img_dir, root)}（{len(groups)} 組、相機 {cams}、共 {n_input} 張）")

    colmap = resolve_path(pipe.get("bin", "colmap"), root)
    if not colmap.exists() and shutil.which(str(pipe.get("bin", "colmap"))) is None:
        return step.fail(f"找不到 COLMAP：{colmap}（config/pipeline.yaml 的 colmap.bin）")
    extra = pipe.get("extra_args") or {}

    def cmd(name: str, *args) -> list:
        return [colmap, name, *args, *extra_for(extra, name), "--log_target", "stderr"]

    prof, calibrated = rig_profile(step.cfg, scene.get("profile"), cams, pre.get("image_size"), log)
    has_extr = calibrated and len(cams) >= 2
    use_rig = bool(P.get("use_rig", True))
    if use_rig and not has_extr:
        log.warning("params.sfm.use_rig 為 true，但沒有可用的 rig 標定（或只有 1 台相機）→ 不使用 rig")
        use_rig = False
    model_name = pipe.get("camera_model_calibrated", "FULL_OPENCV") if calibrated else \
        pipe.get("camera_model_uncalibrated", "OPENCV")
    log.info(f"相機模型：{model_name}（{'固定 S3 內參，設定檔 ' + scene.get('profile') if calibrated else 'COLMAP 自行估計內參'}）；"
             f"rig 約束：{'使用' if use_rig else '不使用'}")

    db = run / "database.db"
    gpu_mode = pipe.get("use_gpu", "auto")
    use_gpu = gpu_mode is True or str(gpu_mode).lower() in ("auto", "true", "1")

    # ---- 0. 設定組（第 2 版，HQ_PLAN.md B 階段）、配對與重建方式
    presets = pipe.get("presets") or {}
    preset = str(pipe.get("preset", "default"))
    if preset != "default" and preset not in presets:
        return step.fail(f"colmap.preset {preset!r} 不在 config/pipeline.yaml 的 colmap.presets（可用：{', '.join(presets) or '無'}）")
    pset = presets.get(preset) or {}
    p_fe = [str(x) for x in pset.get("feature_extractor") or []]
    p_match = [str(x) for x in pset.get("matcher") or []]
    p_map = [str(x) for x in pset.get("mapper_args") or []]
    fe_gpu = use_gpu and pset.get("feature_gpu", True) is not False
    kind = str(pset.get("mapper_kind") or pipe.get("mapper", "incremental"))
    if kind not in MAPPER_COMMANDS:
        return step.fail(f"重建方式只支援 {sorted(MAPPER_COMMANDS)}：{kind}（colmap.mapper 或設定組的 mapper_kind）")
    mapper_cmd = MAPPER_COMMANDS[kind]
    matcher = pipe.get("matcher", "auto")
    if matcher == "auto":
        matcher = "exhaustive" if scene.get("type", "object") == "object" else "sequential"
    if matcher not in ("exhaustive", "sequential"):
        return step.fail(f"colmap.matcher 只支援 auto / exhaustive / sequential：{matcher}")
    vt = pipe.get("vocab_tree_path") if matcher == "sequential" else None
    sparse = run / "sparse"
    log.info(f"設定組：{preset}（{json.dumps(pset, ensure_ascii=False) if pset else '第 1 版設定'}）；"
             f"配對 {matcher}、重建 {kind}")
    if use_gpu and not fe_gpu:
        log.info(f"設定組 {preset} 的特徵選項 COLMAP 的 GPU SIFT 不支援（feature_gpu: false）→ 特徵擷取用 CPU，配對與重建照常先用 GPU")

    def fe_args(c: int, gpu: bool, lst: Path) -> list:
        args = ["--database_path", db, "--image_path", img_dir, "--image_list_path", lst,
                "--ImageReader.single_camera", "1", "--ImageReader.camera_model", model_name,
                "--FeatureExtraction.use_gpu", int(gpu)]
        if calibrated:
            params = [float(v) for v in prof["cameras"][c]["params"]]
            args += ["--ImageReader.camera_params", ",".join(f"{v:.17g}" for v in params)]
        return args + p_fe

    def by_kind(key: str) -> list[str]:
        v = pipe.get(key) or {}
        return [str(a) for a in (v.get(kind) or [])] if isinstance(v, dict) else []

    def mapper_args(gpu: bool) -> list:
        margs = ["--database_path", db, "--image_path", img_dir, "--output_path", sparse]
        margs += by_kind("mapper_gpu_args" if gpu else "mapper_cpu_args")
        if calibrated:
            margs += by_kind("mapper_args_calibrated")
        if use_rig:
            margs += by_kind("mapper_args_rig")
        return margs + p_map

    # 參數名稱檢查：本次會用到的每個指令都跑 `colmap <指令> -h`（路徑值只是佔位，只比對 --參數名稱）
    match_g = ["--FeatureMatching.use_gpu", 1, *p_match]
    plan = {"feature_extractor": fe_args(cams[0], fe_gpu, run / "image_list.txt")}
    if matcher == "exhaustive":
        plan["exhaustive_matcher"] = ["--database_path", db, *match_g]
    else:
        plan["matches_importer"] = ["--database_path", db, "--match_list_path", "x", "--match_type", "pairs", *match_g]
        if vt:
            plan["vocab_tree_matcher"] = ["--database_path", db, "--VocabTreeMatching.vocab_tree_path", "x", *match_g]
    if use_rig:
        plan["rig_configurator"] = ["--database_path", db, "--rig_config_path", "x"]
    plan[mapper_cmd] = mapper_args(True) + by_kind("mapper_cpu_args")
    plan["model_converter"] = ["--input_path", "x", "--output_path", "x", "--output_type", "TXT"]
    plan["image_undistorter"] = ["--image_path", img_dir, "--input_path", "x", "--output_path", "x", "--output_type", "COLMAP"]
    for sub in plan:
        plan[sub] = list(plan[sub]) + extra_for(extra, sub)
    with step.stage("COLMAP 參數檢查（-h）"):
        bad = check_plan(colmap, plan, run / "logs")
        if not step.check("COLMAP 參數名稱", not bad, "全部存在（" + "、".join(plan) + "）" if not bad
                          else "不存在：" + "｜".join(f"{s}：{h}" for s, h in bad.items())):
            return step.fail("COLMAP 參數名稱不符（見上方；-h 輸出在 logs/help_<指令>.log），請修改 config/pipeline.yaml 的 colmap")

    # ---- 1. 特徵擷取：每台相機各跑一次，同一台相機的影像共用一組內參
    def extract(gpu: bool) -> bool:
        for f in run.glob("database.db*"):
            f.unlink()
        for c in cams:
            lst = run / f"image_list_cam{c}.txt"
            lst.write_text("".join(f"cam{c}/{n}\n" for n in lists[c]), encoding="utf-8")
            # [引用] COLMAP feature_extractor：SIFT 特徵（GPU / CPU）
            if step.run_cmd(cmd("feature_extractor", *fe_args(c, gpu, lst)), f"feature_extractor_cam{c}", check=False) != 0:
                return False
        return True

    # 盡量使用 GPU：每個步驟各自先試 GPU，只有該步驟失敗時才改用 CPU（不影響其他步驟）
    gpu_used = {"feature_extractor": fe_gpu, "matcher": use_gpu}
    with step.stage("特徵擷取"):
        ok = extract(fe_gpu)
        if not ok and fe_gpu and str(gpu_mode).lower() == "auto":
            log.warning("GPU 特徵擷取失敗 → 只有特徵擷取改用 CPU 重跑（配對仍先用 GPU）")
            gpu_used["feature_extractor"] = False
            ok = extract(False)
        if not ok:
            return step.fail("feature_extractor 失敗，詳見 logs/feature_extractor_cam*.log")

    # ---- 2. rig 設定
    rig_cfg_path = None
    if use_rig:
        with step.stage("rig 設定"):
            ref = cams[0]
            entries = [{"image_prefix": f"cam{ref}/", "ref_sensor": True}]
            for c in cams[1:]:
                R, t = cam_from_ref(prof, ref, c)
                # [引用] COLMAP rig 設定檔格式：cam_from_rig_rotation 為四元數 [w, x, y, z]、cam_from_rig_translation 為 [x, y, z]
                entries.append({"image_prefix": f"cam{c}/", "cam_from_rig_rotation": [float(v) for v in R_to_qvec(R)],
                                "cam_from_rig_translation": [float(v) for v in t]})
            rig_cfg_path = run / "rig_config.json"
            rig_cfg_path.write_text(json.dumps([{"cameras": entries}], indent=2), encoding="utf-8")
            # [引用] COLMAP rig_configurator：依檔名前綴把同名影像組成 frame，寫入 rig 外參
            if step.run_cmd(cmd("rig_configurator", "--database_path", db, "--rig_config_path", rig_cfg_path),
                            "rig_configurator", check=False) != 0:
                log.warning("rig_configurator 失敗 → 改為不使用 rig")
                use_rig = False
                step.check("rig 設定", False, "rig_configurator 失敗，已改為不使用 rig（詳見 logs/rig_configurator.log）",
                           warn_only=True)

    # ---- 3. 配對
    def match(gpu: bool) -> bool:
        g = ["--FeatureMatching.use_gpu", int(gpu), *p_match]
        if matcher == "exhaustive":
            # [引用] COLMAP exhaustive_matcher：所有影像兩兩配對 + 幾何驗證
            return step.run_cmd(cmd("exhaustive_matcher", "--database_path", db, *g), "matcher", check=False) == 0
        pairs = sequential_pairs(groups, cams, int(pipe.get("sequential_overlap", 10)))
        pl = run / "match_pairs.txt"
        pl.write_text("".join(f"{a} {b}\n" for a, b in pairs), encoding="utf-8")
        log.info(f"sequential 配對清單：{len(pairs)} 對（前後 {pipe.get('sequential_overlap', 10)} 組 × 所有相機）")
        # [引用] COLMAP matches_importer --match_type pairs：只配對清單中的影像對
        if step.run_cmd(cmd("matches_importer", "--database_path", db, "--match_list_path", pl,
                            "--match_type", "pairs", *g), "matcher", check=False) != 0:
            return False
        if vt:
            # [引用] COLMAP vocab_tree_matcher：以詞彙樹找外觀相似的影像（迴路偵測）
            return step.run_cmd(cmd("vocab_tree_matcher", "--database_path", db,
                                    "--VocabTreeMatching.vocab_tree_path", resolve_path(vt, root), *g),
                                "vocab_tree_matcher", check=False) == 0
        return True

    with step.stage("配對"):
        log.info(f"配對方式：{matcher}")
        ok = match(use_gpu)
        if not ok and use_gpu and str(gpu_mode).lower() == "auto":
            log.warning("GPU 配對失敗 → 配對改用 CPU 重跑")
            gpu_used["matcher"] = False
            ok = match(False)
        if not ok:
            return step.fail("特徵配對失敗，詳見 logs/matcher.log")
    feat = db_feature_stats(db)
    log.info(f"特徵：每張平均 {feat['keypoints_mean']:.0f} 點（最少 {feat['keypoints_min']}）；幾何驗證通過的影像對 {feat['n_verified_pairs']}")

    # ---- 4. 外參一致性檢查（兩視幾何）
    rig_check: dict = {}
    if has_extr and P.get("rig_check", True):
        with step.stage("外參一致性檢查"):
            rows = two_view_rig_check(db, prof, cams, groups)
            save_csv(run / "rig_check.csv", rows)
            max_rot, max_dir = float(P.get("rig_check_max_rot_deg", 2.0)), float(P.get("rig_check_max_dir_deg", 3.0))
            for c in cams[1:]:
                v = [r for r in rows if r["cam"] == c and r["rot_diff_deg"] is not None]
                n_grp = len([r for r in rows if r["cam"] == c])
                if not v:
                    step.check(f"外參一致性 cam{cams[0]}→cam{c}", False, "沒有可用的同組匹配，無法檢查",
                               warn_only=not use_rig)
                    continue
                R_exp, _ = cam_from_ref(prof, cams[0], c)
                s = {"n_groups": len(v), "n_groups_total": n_grp,
                     "rot_deg_median": float(np.median([r["rot_deg"] for r in v])),
                     "rig_yaml_rot_deg": rot_angle_deg(R_exp),
                     "rot_diff_deg_median": float(np.median([r["rot_diff_deg"] for r in v])),
                     "dir_diff_deg_median": float(np.median([r["dir_diff_deg"] for r in v])),
                     "inliers_median": float(np.median([r["n_inliers"] for r in v]))}
                rig_check[f"cam{c}"] = s
                ok = s["rot_diff_deg_median"] <= max_rot and s["dir_diff_deg_median"] <= max_dir
                step.check(f"外參一致性 cam{cams[0]}→cam{c}（{'門檻' if use_rig else '只警告：本次不使用 rig'}）", ok,
                           f"{len(v)}/{n_grp} 組；拍攝時相對旋轉 {s['rot_deg_median']:.2f}°（rig.yaml {s['rig_yaml_rot_deg']:.2f}°），"
                           f"差異中位數 旋轉 {s['rot_diff_deg_median']:.2f}°（≤ {max_rot}）、平移方向 {s['dir_diff_deg_median']:.2f}°（≤ {max_dir}）"
                           + ("" if ok else " → rig.yaml 外參與拍攝時不符，請重新標定 S3 外參"),
                           warn_only=not use_rig)

    # ---- 5. 重建
    def run_mapper(gpu: bool) -> tuple[int, str]:
        if sparse.exists():
            shutil.rmtree(sparse)
        sparse.mkdir()
        name = mapper_cmd if gpu else f"{mapper_cmd}_cpu"
        # [引用] COLMAP mapper：增量式 SfM（Schönberger & Frahm 2016）；global_mapper：全域式 SfM（GLOMAP，Pan et al. 2024）
        return step.run_cmd(cmd(mapper_cmd, *mapper_args(gpu)), name, check=False), name

    with step.stage(f"重建（{mapper_cmd}）"):
        log.info(f"重建方式：{kind}（colmap {mapper_cmd}），BA {'先用 GPU' if use_gpu else '用 CPU'}")
        code, log_name = run_mapper(use_gpu)
        gpu_used["mapper"] = use_gpu
        if code != 0 and use_gpu and str(gpu_mode).lower() == "auto":
            log.warning(f"GPU 重建失敗 → {mapper_cmd} 改用 CPU 重跑")
            gpu_used["mapper"] = False
            code, log_name = run_mapper(False)
        if code != 0:
            return step.fail(f"{mapper_cmd} 失敗，詳見 logs/{log_name}.log")
        # COLMAP 在 Ceres 沒有編入 CUDA 時不會失敗，而是印出警告後改用 CPU：從記錄找出與 GPU / CUDA 有關的行
        gpu_lines = [ANSI_RE.sub("", ln).strip()                          # 去掉終端機顏色碼
                     for ln in (run / "logs" / f"{log_name}.log").read_text(encoding="utf-8", errors="replace")
                     .splitlines() if GPU_LOG_RE.search(ln) and not ln.startswith("$ ")]   # 不含指令本身那一行
        if gpu_used["mapper"] and any(GPU_FALLBACK_RE.search(ln) for ln in gpu_lines):
            gpu_used["mapper"] = False
            log.warning("COLMAP 記錄顯示 BA 沒有使用 GPU（Ceres 沒有編入 CUDA / cuDSS），實際以 CPU 執行：\n   "
                        + "\n   ".join(gpu_lines[:5]))
    models = [sparse] if (sparse / "images.bin").exists() else []     # 模型直接寫在 sparse/ 的情形
    models += sorted((d for d in sparse.iterdir() if d.is_dir() and d.name.isdigit() and (d / "images.bin").exists()),
                     key=lambda d: int(d.name))
    if not models:
        step.check("註冊比例", False, f"{mapper_cmd} 沒有產生任何模型（看 logs/{log_name}.log：初始像對、匹配數）")
        return step.finish({"input_run": up.name, "n_input_images": n_input, "n_models": 0, "features": feat,
                            "rig_check": {"two_view": rig_check}, "use_rig": use_rig, "calibrated": calibrated})
    sizes = {d.name: num_registered(d) for d in models}
    best = max(models, key=lambda d: sizes[d.name])
    log.info(f"模型：{len(models)} 個（各自註冊 {sizes}），採用 {rel(best, run)}")

    # ---- 6. 文字格式、統計、去畸變
    raw_txt = run / "sparse_raw_txt"
    und = run / "undistorted"
    txt = run / "sparse_txt"
    with step.stage("去畸變與轉檔"):
        raw_txt.mkdir(exist_ok=True)
        # [引用] COLMAP model_converter：二進位模型 → 文字格式
        step.run_cmd(cmd("model_converter", "--input_path", best, "--output_path", raw_txt, "--output_type", "TXT"),
                     "model_converter")
        # [引用] COLMAP image_undistorter：依相機模型去畸變，輸出 PINHOLE 影像與模型
        step.run_cmd(cmd("image_undistorter", "--image_path", img_dir, "--input_path", best, "--output_path", und,
                         "--output_type", "COLMAP"), "image_undistorter")
        txt.mkdir(exist_ok=True)
        step.run_cmd(cmd("model_converter", "--input_path", und / "sparse", "--output_path", txt, "--output_type", "TXT"),
                     "model_converter")

    model = read_model(raw_txt)
    ms = model_stats(model)
    reg_names = {im.name: im for im in model.images.values()}
    rows = []
    for c in cams:
        for n in lists[c]:
            name = f"cam{c}/{n}"
            im = reg_names.get(name)
            rows.append({"image": name, "cam": c, "group": Path(n).stem, "registered": im is not None,
                         "n_points3D": int((im.point3D_ids >= 0).sum()) if im is not None else 0})
    save_csv(run / "images.csv", rows)
    per_cam = {f"cam{c}": sum(1 for r in rows if r["cam"] == c and r["registered"]) for c in cams}
    unreg = [r["image"] for r in rows if not r["registered"]]
    obs = [r["n_points3D"] for r in rows if r["registered"]]

    model_check = model_rig_check(model, prof, cams) if (has_extr and not use_rig) else {}
    for k, s in model_check.items():
        log.info(f"重建模型中的外參（{k}，{s['n_groups']} 組，不加 rig）：相對旋轉 {s['rot_deg_median']:.2f}°"
                 f"（rig.yaml {s['rig_yaml_rot_deg']:.2f}°），差異中位數 旋轉 {s['rot_diff_deg_median']:.2f}°、"
                 f"平移方向 {s['dir_diff_deg_median']:.2f}°，基線長散布 {s['baseline_spread_pct']:.1f}%")
    draw_camera_path(model, cams, run / "camera_path.jpg")
    und_model = read_model(txt)
    und_cams = {cid: {"model": cm.model, "width": cm.width, "height": cm.height,
                      "params": [round(float(v), 4) for v in cm.params]} for cid, cm in und_model.cameras.items()}

    # ---- 7. 門檻
    reg_ratio = ms["n_images"] / n_input
    min_reg = float(P.get("min_registered_ratio", 0.95))
    max_err = float(P.get("max_mean_reproj_px", 1.0))
    step.check("註冊比例", reg_ratio >= min_reg,
               f"{ms['n_images']}/{n_input} = {reg_ratio:.1%}（≥ {min_reg:.0%}）；各相機 {per_cam}"
               + (f"；未註冊：{', '.join(unreg[:8])}{' …' if len(unreg) > 8 else ''}" if unreg else ""))
    err = ms["mean_reproj_px"]
    step.check("平均重投影誤差", err is not None and err < max_err,
               f"{err:.3f} px（< {max_err} px）；3D 點 {ms['n_points']}、平均軌跡長度 {ms['mean_track_length']:.2f}"
               if err is not None else "沒有 3D 點")
    if P.get("require_single_model", True):
        step.check("模型數", len(models) == 1,
                   f"{len(models)} 個（需要 1 個）" + ("" if len(models) == 1 else
                                                     f"：拍攝不連續，各模型註冊 {sizes}；只採用最大的 {rel(best, run)}"))

    stats = {"input_run": up.name, "images_dir": rel(img_dir, root), "cameras": cams, "n_groups": len(groups),
             "n_input_images": n_input, "n_registered": ms["n_images"], "registered_ratio": reg_ratio,
             "registered_per_cam": per_cam, "unregistered": unreg,
             "n_models": len(models), "model_sizes": sizes, "model_used": best.name,
             "n_points3D": ms["n_points"], "mean_track_length": ms["mean_track_length"], "mean_reproj_px": err,
             "points_per_image_median": float(np.median(obs)) if obs else 0.0,
             "calibrated": calibrated, "profile": scene.get("profile"), "camera_model": model_name,
             "use_rig": use_rig, "rig_config": rig_cfg_path.name if rig_cfg_path else None,
             "preset": preset, "preset_settings": pset, "feature_cpu_by_preset": bool(use_gpu and not fe_gpu),
             "matcher": matcher, "mapper": kind, "gpu_used": gpu_used, "mapper_gpu_log": gpu_lines[:20], "features": feat,
             "rig_check": {"two_view": rig_check, "model": model_check},
             "undistorted_dir": "undistorted", "undistorted_cameras": und_cams, "sparse_txt": "sparse_txt",
             "colmap": str(colmap)}
    log.info("GPU 使用：" + "、".join(f"{k} {'GPU' if v else 'CPU'}" for k, v in gpu_used.items())
             + (f"（mapper 記錄中與 GPU 有關的行見 stats.json 的 mapper_gpu_log，共 {len(gpu_lines)} 行）" if gpu_lines else ""))
    log.info(f"註冊 {ms['n_images']}/{n_input}、3D 點 {ms['n_points']}、平均重投影誤差 {err:.3f} px → "
             f"{rel(und, root)}（S10）、{rel(txt, root)}（S9）")
    return step.finish(stats)


if __name__ == "__main__":
    main_guard(main)
