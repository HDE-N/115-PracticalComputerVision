"""設定檔的 schema（pydantic v2）：型別、範圍、未知的鍵，執行前就報錯。

- 數值只放在 configs/*.yaml 一處：pipeline.yaml、params.yaml 的鍵都是必填，schema 不重複放預設值。
  可省略的只有原本就可省略的（場景的 description、measured、viewer，設定組內的選項等）。
- 範圍只擋明顯不合理的值（比例在 0–1、數量 > 0、裁切框 min < max…），不代替門檻本身。
- extra="forbid"：拼錯的鍵直接報錯；rig.yaml 由 Pi 標定程式寫入，允許額外欄位。
- 指令參數（Args）可以寫字串或數字，一律轉成字串（與原資料夾 str(x) 相同）。

程式來源：
  ① pydantic v2（BaseModel、Field、model_validator、BeforeValidator）
  ② 鍵與其意義來自原資料夾 config/pipeline.yaml、params.yaml、board.yaml、rig.yaml、scenes/*.yaml；
     設定組的檢查（preset 必須在 presets 中）沿用 S8/sfm.py、S10/train.py 執行時的檢查
  ③ 自行撰寫（schema、範圍與交叉檢查）；M8c（2026-12-16）：pipeline.pi（Pi 連線，PiLinkConfig）
M8d（2026-12-16）：pipeline.deploy（部署到 GitHub Pages，DeployConfig）；
M7b（2026-12-16）：params.crop_auto 的教室鍵（room_*）；
M7c（2026-12-16）：場景的 train_preset（名稱檢查在 config/loader.py，訊息才能指出場景檔）；
M7d（2026-12-16）：params.evaluate 的教室模式鍵、場景的 measured.room_dims_m；
M7e（2026-12-16）：場景 viewer 的走動模式鍵與導覽點（TourPoint）、params.export.evaluate_run；
M9b（2026-12-18）：場景的 rig_file（讀哪一份 rig.yaml；路徑檢查與讀檔在 config/loader.py）；
M9c（2026-12-19）：params.ingest.video.min_fps_b0397
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def _to_str_list(v: Any) -> Any:
    if v is None:
        return []
    if not isinstance(v, (list, tuple)):
        raise ValueError("指令參數必須是清單，例：[\"--flag\", \"1\"]")
    out: list[str] = []
    for x in v:
        if isinstance(x, bool) or not isinstance(x, (str, int, float)):
            raise ValueError(f"指令參數只能是字串或數字：{x!r}")
        out.append(str(x))
    return out


Args = Annotated[list[str], BeforeValidator(_to_str_list)]
Ratio = Annotated[float, Field(ge=0.0, le=1.0)]
PosFloat = Annotated[float, Field(gt=0.0)]
NonNegFloat = Annotated[float, Field(ge=0.0)]
PosInt = Annotated[int, Field(gt=0)]
NonNegInt = Annotated[int, Field(ge=0)]
Vec3 = tuple[float, float, float]
MapperKind = Literal["incremental", "global"]
Strategy = Literal["default", "mcmc"]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# ================================================================ pipeline.yaml
class MapperArgs(Section):
    """依 mapper 種類分開的參數。"""

    incremental: Args = Field(default_factory=list)
    global_: Args = Field(default_factory=list, alias="global")

    def for_kind(self, kind: str) -> list[str]:
        return list(self.global_ if kind == "global" else self.incremental)


class SfmPreset(Section):
    feature_gpu: bool = True                     # false：該組的特徵選項 GPU SIFT 不支援，特徵擷取改用 CPU
    feature_extractor: Args = Field(default_factory=list)
    matcher: Args = Field(default_factory=list)
    mapper_args: Args = Field(default_factory=list)
    mapper_kind: MapperKind | None = None        # None = 用 colmap.mapper


class ColmapConfig(Section):
    bin: str
    use_gpu: Literal["auto"] | bool
    camera_model_calibrated: str
    camera_model_uncalibrated: str
    matcher: Literal["auto", "exhaustive", "sequential"]
    exhaustive_max_images: PosInt                # auto：object 場景影像數 ≤ 此值 exhaustive，超過改 sequential（M6b）
    sequential_overlap: PosInt
    time_overlap: PosInt                         # 錄影的 sequential：同一台前後張數（M6b）
    time_cross_window_s: NonNegFloat             # 錄影的 sequential：兩台之間的時間差上限（秒，M6b）
    vocab_tree_path: str | None                  # 本機路徑或 COLMAP URI（網址;檔名;sha256）；None = 不做迴路偵測
    mapper: MapperKind
    mapper_gpu_args: MapperArgs
    mapper_cpu_args: MapperArgs
    mapper_args_calibrated: MapperArgs
    mapper_args_rig: MapperArgs
    extra_args: dict[str, Args]                  # 鍵 = COLMAP 指令名稱；matcher 套用到所有配對指令
    preset: str
    presets: dict[str, SfmPreset]

    @model_validator(mode="after")
    def _preset_exists(self) -> ColmapConfig:
        # 沿用 S8/sfm.py：default 可以不在 presets 中（= 第 1 版設定）
        if self.preset != "default" and self.preset not in self.presets:
            raise ValueError(f"preset {self.preset!r} 不在 presets 中（可用：{', '.join(self.presets) or '無'}）")
        return self


class TrainPreset(Section):
    strategy: Strategy | None = None             # None = 用 trainer.strategy
    args: Args = Field(default_factory=list)
    steps_scaler: PosFloat | None = None         # gsplat --steps-scaler；None = 1


TRAINER_PLACEHOLDERS = frozenset({"python", "gsplat_dir", "strategy", "data_dir", "data_factor", "result_dir",
                                  "max_steps", "test_every"})
_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


class TrainerConfig(Section):
    gsplat_dir: str
    strategy: Strategy
    max_steps: PosInt
    data_factor: PosInt
    test_every: PosInt
    disable_video: bool
    command: Annotated[Args, Field(min_length=1)]
    extra_args: Args
    keep_last_ckpt_only: bool
    preset: str
    presets: dict[str, TrainPreset]

    @model_validator(mode="after")
    def _check(self) -> TrainerConfig:
        # 沿用 S10/train.py：沒有 presets 時不檢查
        if self.presets and self.preset not in self.presets:
            raise ValueError(f"preset {self.preset!r} 不在 presets 中（可用：{', '.join(self.presets)}）")
        unknown = sorted({m for a in self.command for m in _PLACEHOLDER_RE.findall(a)} - TRAINER_PLACEHOLDERS)
        if unknown:
            raise ValueError(f"command 有未定義的替換欄位 {unknown}（可用：{sorted(TRAINER_PLACEHOLDERS)}）")
        return self


class DenseToolConfig(Section):
    undistorter_args: Args
    patch_match_args: Args
    fusion_input_type: Literal["geometric", "photometric"]
    fusion_args: Args
    meshers: list[Literal["poisson", "delaunay"]]
    poisson_input: Literal["crop", "full"]
    poisson_args: Args
    delaunay_args: Args


class PiLinkConfig(Section):
    """Pi 拍攝機的連線（M8c：gs3d pi list / fetch）；不存密碼，下載用 ssh 金鑰。"""

    host: Annotated[str, Field(pattern=r"^[A-Za-z0-9.\-]+$")] | None   # None = 尚未設定
    user: Annotated[str, Field(pattern=r"^[a-z_][a-z0-9_\-]*$")]
    ssh_port: Annotated[int, Field(ge=1, le=65535)]
    web_port: Annotated[int, Field(ge=1, le=65535)]
    data_root: Annotated[str, Field(pattern=r"^/[^\s]*$")]   # Pi 的 storage.root（絕對路徑）
    timeout_s: PosFloat


class DeployConfig(Section):
    """部署到 GitHub Pages（M8d：gs3d deploy；docs/deploy.md）。push 由使用者執行。"""

    target_dir: Annotated[str, Field(min_length=1)] | None   # Pages 儲存庫的本機資料夾；None = 尚未設定
    base_url: Annotated[str, Field(pattern=r"^https?://\S+$")] | None   # 只用來印出網址

    @model_validator(mode="after")
    def _check(self) -> DeployConfig:
        if self.target_dir is not None and not (self.target_dir.startswith("/") or self.target_dir.startswith("~")):
            raise ValueError(f"deploy.target_dir 要是絕對路徑或 ~/…：{self.target_dir}")
        return self


class PipelineConfig(Section):
    python: str | None = None                    # None = 執行 gs3d 的同一個 Python（sys.executable）
    colmap: ColmapConfig
    trainer: TrainerConfig
    dense: DenseToolConfig
    pi: PiLinkConfig                             # M8c
    deploy: DeployConfig                         # M8d


# ================================================================ params.yaml
class IngestVideoParams(Section):
    """ingest 錄影模式（M6a；session.json 的 mode: video 時才讀）。"""

    min_fps: PosFloat                            # 每台每個片段的實際 fps 下限（門檻）
    min_fps_b0397: PosFloat                      # B0397 4 合 1 每個片段的實際 fps 下限（門檻，M9c）
    max_drop_ratio: Ratio                        # 每台掉幀比例上限（門檻）
    min_overlap_ratio: Ratio                     # 兩台錄影時間重疊比例下限（門檻）
    contact_every_s: PosFloat                    # 縮圖總覽每幾秒一列
    decode_batch: PosInt                         # GPU 批次解碼的張數


class IngestParams(Section):
    raw_root: str                                # 相對於工作區
    link_mode: Literal["hardlink", "copy"]
    require_all_cams: bool
    decode_check: bool
    max_skew_ms: NonNegFloat
    min_skew_ok_ratio: Ratio
    require_calib_match: bool
    workers: PosInt
    contact_sheet: bool
    contact_thumb_width: PosInt
    contact_groups_per_page: PosInt
    video: IngestVideoParams


class PreprocessVideoParams(Section):
    """preprocess 錄影模式挑影格（M6a；不是門檻的參數與兩項門檻）。"""

    window_s: PosFloat                           # 小窗長度：每窗取最清晰的一張
    diff_width: PosInt                           # 比較畫面差異的灰階小圖寬度
    local_window_s: PosFloat                     # 局部中位數的範圍（前後各此秒數）
    local_ratio: Ratio                           # 清晰度 < 局部中位數 × 此比例 = 模糊
    max_per_cam: PosInt                          # 每台保留上限（超過時小窗乘 1.25 倍重算）
    min_kept_per_cam: PosInt                     # 每台保留下限（門檻）
    max_gap_warn_s: PosFloat                     # 連續這麼久沒有保留影格時警告
    decode_batch: PosInt                         # GPU 批次解碼的張數


class PreprocessParams(Section):
    thumb_width: PosInt
    blur_abs_min: NonNegFloat
    blur_rel_ratio: NonNegFloat
    group_reject_bad: PosInt
    dedupe_min_diff: NonNegFloat
    saturated_max_ratio: Ratio
    dark_mean_min: NonNegFloat
    reject_flagged: bool
    min_keep_ratio: Ratio
    video: PreprocessVideoParams


class SfmParams(Section):
    min_registered_ratio: Ratio
    max_mean_reproj_px: PosFloat
    require_single_model: bool
    use_rig: bool
    rig_check: bool
    rig_check_max_rot_deg: PosFloat
    rig_check_max_dir_deg: PosFloat
    rig_drift_max_deg: PosFloat                  # 鏡頭移位的提醒角度（第 5.30 節）


class SfmSweepParams(Section):
    presets: Annotated[list[str], Field(min_length=1)]
    ref_preset: str
    compare_latest: bool
    min_free_gb: NonNegFloat


class AlignParams(Section):
    min_views: PosInt
    max_corner_reproj_px: PosFloat
    min_corners: PosInt
    max_square_err_pct: PosFloat
    max_rms_mm: PosFloat
    max_images: PosInt
    min_board_images: NonNegInt                  # 抽樣中看到板子的影像少於此數時，其餘影像也找（第 5.30 節）
    detect_workers: PosInt
    baseline_check_max_err_pct: PosFloat
    baseline_pair_max_dt_ms: NonNegFloat         # 錄影：兩台時間差 ≤ 此值的影格才配成一對（M6b；sfm 外參檢查共用）
    min_camera_height_m: float


class VideoHoldoutParams(Section):
    """train 錄影模式的整段留出測試（M6b）：從 offset_s 起每 every_s 秒取 length_s 秒，前後 guard_s 秒不用。"""

    every_s: PosFloat
    length_s: PosFloat
    offset_s: NonNegFloat
    guard_s: NonNegFloat

    @model_validator(mode="after")
    def _fits(self) -> VideoHoldoutParams:
        if self.length_s + 2 * self.guard_s >= self.every_s:
            raise ValueError(f"length_s + 2 × guard_s（{self.length_s + 2 * self.guard_s:g}）必須小於 every_s"
                             f"（{self.every_s:g}），否則沒有訓練影格")
        return self


class TrainParams(Section):
    max_minutes: PosFloat
    max_minutes_warn_only: bool                  # true：訓練時間只警告（錄影場景；M6b）
    psnr_min: float
    ssim_min: Ratio
    lpips_max: NonNegFloat
    coord_check_min_ratio: Ratio
    progress_every_s: PosFloat
    steps_per_image: NonNegInt                   # 總步數 ≥ 此值 × 訓練影像數（0 = 不縮放；M6b）
    max_steps_scaler: PosFloat                   # 自動縮放的倍率上限（M6b）
    mid_evals: Annotated[int, Field(ge=0, le=19)]    # 拉長的訓練中途存檔、評估幾次（第 5.30 節）
    abort_when_broken: bool                      # 模型壞掉（誤差 nan、高斯幾乎全部失效）時停止訓練（第 5.30 節）
    video_holdout: VideoHoldoutParams


class TrainSweepParams(Section):
    presets: Annotated[list[str], Field(min_length=1)]
    ref_preset: str
    opaque_alpha: Ratio
    mask_mode: Literal["intersect", "ref"]
    compare_views: PosInt
    eval_scales: Annotated[list[Annotated[float, Field(gt=0.0, le=1.0)]], Field(min_length=1)]
    min_free_gb: NonNegFloat


class CleanupParams(Section):
    min_opacity: Ratio
    max_scale_m: PosFloat
    sor_neighbors: PosInt
    sor_std_ratio: PosFloat
    sor_protect_sigma: NonNegFloat
    knn_chunk: PosInt
    knn_radius_m: PosFloat
    knn_verify_samples: NonNegInt
    max_psnr_drop_db: NonNegFloat
    opaque_alpha: Ratio
    below_crop_band_m: NonNegFloat
    crop_edge_band_m: NonNegFloat
    crop_edge_min_height_m: NonNegFloat
    crop_edge_max_ratio: Ratio
    render_views: PosInt


class EvaluateParams(Section):
    max_dim_err_pct: PosFloat
    object_min_alpha: Ratio
    object_min_height_m: NonNegFloat
    table_y_m: float | None                      # None（M6a）：由 board.yaml 的 thickness_mm 推得
    grid_cell_m: PosFloat
    grid_min_count: PosInt
    dim_percentile: tuple[float, float]
    list_components: PosInt
    # M7d：教室模式（場景 type: room，core/room.py）
    room_dim_percentile: tuple[float, float]
    room_wall_y_m: tuple[float, float]
    room_yaw_step_deg: Annotated[float, Field(gt=0.0, le=45.0)]
    room_sample: PosInt
    room_min_gaussians: PosInt
    room_min_side_m: PosFloat
    room_min_height_m: PosFloat
    floor_cell_m: PosFloat
    obstacle_y_m: tuple[float, float]
    obstacle_min_count: PosInt
    walk_clearance_m: NonNegFloat
    camera_free_min_ratio: Ratio

    @model_validator(mode="after")
    def _percentile(self) -> EvaluateParams:
        for key in ("dim_percentile", "room_dim_percentile"):
            lo, hi = getattr(self, key)
            if not 0.0 <= lo < hi <= 100.0:
                raise ValueError(f"{key} 必須 0 ≤ 下限 < 上限 ≤ 100：{[lo, hi]}")
        for key in ("room_wall_y_m", "obstacle_y_m"):
            lo, hi = getattr(self, key)
            if not 0.0 <= lo < hi:
                raise ValueError(f"{key} 必須 0 ≤ 下限 < 上限（地板以上的高度，公尺）：{[lo, hi]}")
        return self


class CropAutoParams(Section):
    """場景 crop: auto 的自動裁切框（M6c，core/crop.py；不是門檻）。"""

    table_band_m: PosFloat
    min_table_points: PosInt
    xz_percentile: tuple[float, float]
    xz_margin_m: NonNegFloat
    camera_inset_m: NonNegFloat                  # M6e：x、z 範圍 = 相機位置的範圍向內縮此值
    max_height_m: PosFloat
    height_percentile: Annotated[float, Field(ge=0.0, le=100.0)]
    height_margin_m: NonNegFloat
    y_min_m: float
    # M7b：教室（場景 type: room）的做法（core/crop.py 的 auto_crop_room）
    room_xz_percentile: tuple[float, float]
    room_y_percentile: Annotated[float, Field(ge=0.0, le=100.0)]
    room_margin_m: NonNegFloat
    room_y_min_m: float
    room_min_points: PosInt

    @model_validator(mode="after")
    def _ranges(self) -> CropAutoParams:
        for key in ("xz_percentile", "room_xz_percentile"):
            lo, hi = getattr(self, key)
            if not 0.0 <= lo < hi <= 100.0:
                raise ValueError(f"{key} 必須 0 ≤ 下限 < 上限 ≤ 100：{list(getattr(self, key))}")
        if not self.room_y_min_m < 0.0:
            raise ValueError(f"room_y_min_m 必須 < 0（板面以下）：{self.room_y_min_m}")
        if not self.y_min_m < 0.0 < self.table_band_m < self.max_height_m:
            raise ValueError(f"必須 y_min_m < 0 < table_band_m < max_height_m：{self.y_min_m}、{self.table_band_m}、"
                             f"{self.max_height_m}")
        return self


class DenseParams(Section):
    min_points_in_crop: NonNegInt
    max_dim_diff_pct: PosFloat
    board_plane_max_offset_mm: PosFloat
    board_margin_m: NonNegFloat
    board_band_m: PosFloat
    nn_radius_m: PosFloat
    compare_views: PosInt
    mesh_sample_mm: PosFloat
    keep_depth_maps: bool


class ExportParams(Section):
    max_size_mb: PosFloat
    sort_by_importance: bool
    web_dir: str                                 # 相對於專案根目錄
    max_pos_err_m: NonNegFloat
    max_color_err: NonNegFloat
    render_views: PosInt
    splat_alpha_threshold: Annotated[int, Field(ge=0, le=255)]
    site: bool
    trim_to_max_size: bool                       # M6c：超過 max_size_mb 時依重要度只保留上限內的高斯
    evaluate_run: str | None                     # M7e：網頁用的 evaluate run（None = latest）


class ParamsConfig(Section):
    ingest: IngestParams
    preprocess: PreprocessParams
    sfm: SfmParams
    sfm_sweep: SfmSweepParams
    align: AlignParams
    train: TrainParams
    sweep: TrainSweepParams
    cleanup: CleanupParams
    crop_auto: CropAutoParams
    evaluate: EvaluateParams
    dense: DenseParams
    export: ExportParams


# ================================================================ scenes/<scene>.yaml
class SceneAlign(Section):
    mode: Literal["charuco", "none"]
    origin: Literal["board_center", "board_corner"] = "board_center"


class Crop(Section):
    min: Vec3
    max: Vec3

    @model_validator(mode="after")
    def _order(self) -> Crop:
        if any(a >= b for a, b in zip(self.min, self.max, strict=True)):
            raise ValueError(f"每一軸都要 min < max：min {list(self.min)}、max {list(self.max)}")
        return self


class MeasuredObject(Section):
    """多物體量測的一個物體（M6c）：名稱與長、寬、高（mm，順序不限）。"""

    name: Annotated[str, Field(min_length=1)]
    dims_mm: tuple[PosFloat, PosFloat, PosFloat]


class Measured(Section):
    object_dims_mm: tuple[PosFloat, PosFloat, PosFloat] | None = None   # None = 跳過尺寸門檻（只警告）
    objects: list[MeasuredObject] | None = None  # M6c 多物體；與 object_dims_mm 擇一
    room_dims_m: tuple[PosFloat, PosFloat, PosFloat] | None = None   # M7d：教室的 [長, 寬, 高]（公尺；只列出誤差）

    @model_validator(mode="after")
    def _one_kind(self) -> Measured:
        if self.objects is not None:
            if not self.objects:
                raise ValueError("objects 不能是空清單（不量尺寸時寫 null）")
            if self.object_dims_mm is not None:
                raise ValueError("object_dims_mm 與 objects 只能擇一（多物體用 objects，單一物體可用任一種）")
            names = [o.name for o in self.objects]
            dup = sorted({n for n in names if names.count(n) > 1})
            if dup:
                raise ValueError(f"objects 的名稱重複：{dup}")
        return self


class TourPoint(Section):
    """網頁走動模式的導覽點（M7e）：名稱、地板上的位置 [x, z]、看的點 [x, y, z]（對齊後座標，公尺）。"""

    name: Annotated[str, Field(min_length=1, max_length=20)]
    position: tuple[float, float]
    look_at: Vec3


class Viewer(Section):
    camera_up: Vec3
    position: Vec3
    look_at: Vec3
    # M7e：教室的走動模式（物品場景不會用到）
    eye_height_m: Annotated[float, Field(ge=0.3, le=2.5)] = 1.5
    walk_speed_mps: Annotated[float, Field(ge=0.1, le=5.0)] = 1.2
    fov_deg: Annotated[float, Field(ge=30.0, le=110.0)] = 60.0
    tour: list[TourPoint] = Field(default_factory=list)

    @model_validator(mode="after")
    def _tour_names(self) -> Viewer:
        names = [t.name for t in self.tour]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise ValueError(f"tour 的名稱重複：{dup}")
        return self


class SceneConfig(Section):
    name: str
    type: Literal["object", "room", "outdoor"]
    profile: str | None = None                   # rig.yaml 的設定檔；None 或沒有標定 = COLMAP 自行估計內參
    rig_file: str | None = None                  # M9b：configs/ 底下的 rig.yaml（例：rig_history/…）；None = rig.yaml
    description: str = ""
    align: SceneAlign
    crop: Crop | Literal["auto"]                 # auto（M6c）：由 align 後的稀疏點自動計算（params.crop_auto）
    measured: Measured = Field(default_factory=Measured)
    params_override: dict[str, dict[str, Any]] = Field(default_factory=dict)   # 合併後以 ParamsConfig 驗證
    train_preset: str | None = None              # 訓練設定組（M7c）；None = pipeline.yaml 的（loader 處理）
    viewer: Viewer | None = None
    capture_plan: str = ""

    @model_validator(mode="after")
    def _crop_auto(self) -> SceneConfig:
        if self.crop == "auto" and self.align.mode != "charuco":
            raise ValueError("crop: auto 需要 align.mode: charuco（以板面 y = 0 找桌面）；"
                             "align.mode: none 時請手填方框")
        return self


# ================================================================ board.yaml、rig.yaml
class BoardConfig(Section):
    name: str
    dictionary: Annotated[str, Field(pattern=r"^DICT_")]
    squares_x: Annotated[int, Field(ge=2)]
    squares_y: Annotated[int, Field(ge=2)]
    square_length_mm: PosFloat
    marker_length_mm: PosFloat
    legacy_pattern: bool
    thickness_mm: NonNegFloat = 0.0              # 板子厚度（M6a，選填）：平放在桌上時桌面比板面低這麼多

    @model_validator(mode="after")
    def _marker(self) -> BoardConfig:
        if self.marker_length_mm >= self.square_length_mm:
            raise ValueError(f"marker_length_mm（{self.marker_length_mm}）必須小於 square_length_mm"
                             f"（{self.square_length_mm}）")
        return self


class Extrinsic(BaseModel):
    model_config = ConfigDict(extra="allow")
    R: tuple[Vec3, Vec3, Vec3]
    t: Vec3


class RigCamera(BaseModel):
    model_config = ConfigDict(extra="allow")
    model: str
    params: Annotated[list[float], Field(min_length=1)]
    image_size: tuple[PosInt, PosInt] | None = None
    cam_from_rig: Extrinsic | None = None


class RigProfile(BaseModel):
    model_config = ConfigDict(extra="allow")
    image_size: tuple[PosInt, PosInt] | None = None
    cameras: dict[int, RigCamera] = Field(default_factory=dict)


class RigConfig(BaseModel):
    model_config = ConfigDict(extra="allow")
    profiles: dict[str, RigProfile] = Field(default_factory=dict)


# ================================================================ 全部
class Gs3dConfig(Section):
    pipeline: PipelineConfig
    params: ParamsConfig
    scene: SceneConfig | None = None             # config check 沒有指定場景時為 None
    board: BoardConfig
    rig: RigConfig

    @model_validator(mode="after")
    def _cross(self) -> Gs3dConfig:
        sfm_presets = {"default", *self.pipeline.colmap.presets}
        bad = [p for p in self.params.sfm_sweep.presets if p not in sfm_presets]
        if bad:
            raise ValueError(f"params.sfm_sweep.presets 有 pipeline.colmap.presets 沒有的設定組：{bad}")
        if self.params.sfm_sweep.ref_preset not in sfm_presets:
            raise ValueError(f"params.sfm_sweep.ref_preset {self.params.sfm_sweep.ref_preset!r} 不在 "
                             "pipeline.colmap.presets 中")
        tr_presets = set(self.pipeline.trainer.presets)
        bad = [p for p in self.params.sweep.presets if p not in tr_presets]
        if bad:
            raise ValueError(f"params.sweep.presets 有 pipeline.trainer.presets 沒有的設定組：{bad}")
        if self.params.sweep.ref_preset not in tr_presets:
            raise ValueError(f"params.sweep.ref_preset {self.params.sweep.ref_preset!r} 不在 "
                             "pipeline.trainer.presets 中")
        return self


SECTIONS: tuple[str, ...] = ("pipeline", "params", "scene", "board", "rig")
