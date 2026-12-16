"""步驟清單：名稱、輸出資料夾編號、主要上游、主要指標與產出。

資料夾編號沿用原資料夾（common/core/io_utils.py 的 STEP_DIRS），原資料夾的 output/ 可以直接匯入工作區。
上游關係給 `gs3d runs import`、`gs3d runs list` 與流程執行（M4，`gs3d pipeline run`）使用；
metrics / outputs 給 `gs3d catalog`（M4，docs/data_contracts.md 第 11 節）。

程式來源：
  ② STEP_DIRS 的名稱與編號沿用原資料夾 common/core/io_utils.py
  ③ 自行撰寫（StepInfo、上游關係、主要指標與產出；對應原 REFACTOR_PLAN P3-1 的步驟清單）；
     M7d（2026-12-16）：evaluate 的教室模式指標（room.*）與產出（floorplan.png、room_check.jpg、walkable.json）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# catalog 的產出類型（docs/data_contracts.md 第 11 節）
OUTPUT_KINDS = frozenset({"image", "table", "data", "text", "gaussians", "point_cloud", "mesh", "model", "folder",
                          "web"})


@dataclass(frozen=True)
class StepInfo:
    name: str                 # 步驟名稱（CLI：gs3d run <name>）
    dir_name: str             # 輸出資料夾：runs/<dir_name>/<scene>/
    upstream: str | None      # 主要上游步驟（--input-run 指定的就是它）；None = 讀原始資料
    title: str                # 中文名稱（log、前端顯示）
    experimental: bool = False
    metrics: tuple[str, ...] = ()               # M4：catalog 列出的 stats.json 鍵（a.b = 巢狀）
    outputs: tuple[tuple[str, str], ...] = ()   # M4：catalog 列出的主要產出（相對於 run 資料夾，可用 *；類型）


STEPS: tuple[StepInfo, ...] = (
    StepInfo("ingest", "06_ingest", None, "匯入",
             # 照片模式：n_groups…；錄影模式（M6a）：n_segments、duration_s、n_frames、overlap_ratio（沒有的鍵不列）
             metrics=("n_groups", "n_images", "n_groups_ok", "n_images_bad", "total_mb",
                      "n_segments", "duration_s", "n_frames", "overlap_ratio"),
             outputs=(("contact_sheet_*.jpg", "image"), ("manifest.csv", "table"), ("groups.csv", "table"),
                      ("segments.csv", "table"))),
    StepInfo("preprocess", "07_preprocess", "ingest", "前處理",
             metrics=("n_groups", "n_frames", "n_kept", "keep_ratio"),
             outputs=(("rejected_*.jpg", "image"), ("timeline.jpg", "image"), ("frames.csv", "table"),
                      ("groups.csv", "table"), ("images.csv", "table"), ("images", "folder"))),
    StepInfo("sfm", "08_sfm", "preprocess", "SfM 位姿估計",
             metrics=("n_registered", "n_input_images", "registered_ratio", "n_models", "n_points3D",
                      "mean_reproj_px"),
             outputs=(("camera_path.jpg", "image"), ("images.csv", "table"), ("input_images.csv", "table"),
                      ("sparse_txt", "model"))),
    StepInfo("sfm_sweep", "08_sweep", "preprocess", "SfM 設定實驗", experimental=True,
             metrics=("ref_preset", "presets", "noise_corner_reproj_px"),
             outputs=(("sfm_sweep_summary.md", "text"), ("sfm_sweep_summary.csv", "table"),
                      ("sweep_state.json", "data"))),
    StepInfo("align", "09_align", "sfm", "尺度與座標對齊",
             metrics=("n_corners_triangulated", "scale", "resid_rms_mm", "baseline_err_pct"),
             outputs=(("align_check.jpg", "image"), ("detect_sample.jpg", "image"), ("alignment.json", "data"),
                      ("corners.csv", "table"), ("dataset", "folder"), ("input_images.csv", "table"))),
    StepInfo("train", "10_train", "align", "3DGS 訓練",
             metrics=("preset", "psnr", "ssim", "lpips", "num_gaussians", "train_minutes", "max_steps_effective",
                      "holdout.n_test", "holdout.test_every"),
             outputs=(("point_cloud.ply", "gaussians"), ("val_compare.jpg", "image"),
                      ("gaussians_check.jpg", "image"), ("test_views.txt", "text"), ("dataset", "folder"))),
    StepInfo("train_sweep", "10_sweep", "align", "訓練設定實驗", experimental=True,
             metrics=("ref_preset", "presets", "s9_run", "mask_mode", "mask_ratio"),
             outputs=(("sweep_summary.md", "text"), ("sweep_summary.csv", "table"), ("compare_*.jpg", "image"),
                      ("sweep_state.json", "data"))),
    StepInfo("dense", "11_dense", "align", "稠密重建",
             metrics=("n_fused", "n_crop", "object.length_mm", "object.width_mm", "object.height_mm",
                      "board_plane.y_median_mm"),
             outputs=(("fused_crop.ply", "point_cloud"), ("mesh_poisson_crop.ply", "mesh"),
                      ("mesh_delaunay_crop.ply", "mesh"), ("dense_measure.jpg", "image"),
                      ("dense_compare.jpg", "image"), ("components.csv", "table"))),
    StepInfo("evaluate", "11_eval", "cleanup", "評估",
             # 教室模式（M7d）：object 為 null，改列 room 的鍵與三個檔案（沒有的鍵、檔案不列）
             metrics=("object.length_mm", "object.width_mm", "object.height_mm", "object.err_pct",
                      "object.n_gaussians", "room.length_m", "room.width_m", "room.height_m", "room.err_pct",
                      "room.walkable.area_m2"),
             outputs=(("summary.md", "text"), ("measure_check.jpg", "image"), ("metrics.json", "data"),
                      ("components.csv", "table"), ("floorplan.png", "image"), ("room_check.jpg", "image"),
                      ("walkable.json", "data"))),
    StepInfo("cleanup", "12_cleanup", "train", "清理",
             metrics=("n_input", "n_cleaned", "keep_ratio"),
             outputs=(("cleaned.ply", "gaussians"), ("cleanup_check.jpg", "image"), ("render_compare.jpg", "image"),
                      ("filter_steps.csv", "table"))),
    StepInfo("export", "14_export", "cleanup", "網頁匯出",
             metrics=("n_gaussians", "splat_mb", "render_compare.psnr_opaque_splat_vs_ply",
                      "render_compare.psnr_opaque_splat_vs_gt"),
             outputs=(("*.splat", "web"), ("site", "web"), ("render_compare.jpg", "image"))),
)

STEPS_BY_NAME: dict[str, StepInfo] = {s.name: s for s in STEPS}
STEPS_BY_DIR: dict[str, StepInfo] = {s.dir_name: s for s in STEPS}

# 正式流程的執行順序（M4 的 gs3d pipeline run 使用；dense 與實驗工具不在其中）
PIPELINE_ORDER: tuple[str, ...] = ("ingest", "preprocess", "sfm", "align", "train", "cleanup", "evaluate", "export")


def step_info(name: str) -> StepInfo:
    try:
        return STEPS_BY_NAME[name]
    except KeyError:
        raise KeyError(f"未知的步驟：{name}（可用：{', '.join(STEPS_BY_NAME)}）") from None


def step_dir(runs_dir: Path, step: str, scene: str) -> Path:
    """runs/<NN_步驟>/<scene>/"""
    return Path(runs_dir) / step_info(step).dir_name / scene
