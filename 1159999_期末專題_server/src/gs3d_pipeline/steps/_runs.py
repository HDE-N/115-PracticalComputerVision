"""步驟共用的小工具：讀上游 run 資料夾的固定檔案，交給 core 的純函式。

- board_outline_of_run(board_cfg, align_run)：ChArUco 對齊時的板子外框（世界座標），否則 None
- test_views(align_run, test_every)：測試視角（同 gsplat：依攤平後的檔名排序，每 test_every 張取 1 張）
- views_of_train(train_run, align_run)：train run 用的測試視角（有 test_views.txt 依清單，否則同上；M6b）
- render_mode_of(train_run)：train run 的光柵化模式（classic / antialiased）
- crop_of(scene_crop, align_run, P, scene_type)：場景的裁切框；crop: auto 時由 align run 的稀疏點與相機位置計算
  （M6c、M6e；教室另一種做法，M7b）
- table_y_of(cfg)：桌面高度與來源；params.evaluate.table_y_m 為 null 時由 board.yaml 的板子厚度推得（M6a）
- image_table_of(run)：preprocess run 的影像清單 images.csv（sfm run 是 input_images.csv）；沒有時依 images/ 重建（M6a）

前三個函式原本在原資料夾的 common/core/，但它們知道 run 資料夾的結構（alignment.json、stats.json 的鍵、
gsplat/cfg.yml），依本專案的分層屬於 steps/（core 不知道 run 資料夾）。匯入的原版 run 也照樣可讀。

程式來源：
  ② 移植自原資料夾（2026-12-12，行為不變）：common/core/plots.py 的 board_outline_of_run、
     common/core/views.py 的 test_views、common/core/gs_render.py 的 render_mode_of；
     本專題 core/plots.py（board_outline_world）、core/views.py（select_test_views）、
     core/render.py（render_mode_from）、core/colmap_model.py（read_model）、core/crop.py（auto_crop、auto_crop_room）
  ③ 自行撰寫：crop_of、auto_crop_of_points（M6c，2026-12-13）；table_y_of、image_table_of（M6a，2026-12-13）；
     read_test_list、views_of_train（M6b，2026-12-13）；
     camera_centers（M6e，2026-12-16：自動裁切框的 x、z 用相機位置）；
     M7b（2026-12-16）：crop_of、auto_crop_of_points 的 scene_type（room 用 core/crop.py 的 auto_crop_room）
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

from gs3d_pipeline.config.schema import CropAutoParams, Gs3dConfig
from gs3d_pipeline.core.colmap_model import Model, read_model
from gs3d_pipeline.core.crop import auto_crop, auto_crop_room
from gs3d_pipeline.core.image_table import IMAGE_TABLE, ImageRow, read_table, table_from_images
from gs3d_pipeline.core.plots import board_outline_world
from gs3d_pipeline.core.render import render_mode_from
from gs3d_pipeline.core.views import TestView, select_test_views, views_by_names
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import read_json

TEST_VIEWS = "test_views.txt"          # train run 的測試清單（M6b）


def _stats(run: Path) -> dict[str, Any]:
    p = Path(run) / "stats.json"
    return dict(read_json(p)) if p.exists() else {}


def board_outline_of_run(board_cfg: Mapping[str, Any], align_run: Path) -> np.ndarray | None:
    """依 align run 的 alignment.json：ChArUco 對齊時回傳板子外框（世界座標），否則 None。"""
    p = Path(align_run) / "alignment.json"
    align = read_json(p) if p.exists() else {}
    if align.get("mode") != "charuco":
        return None
    return board_outline_world(board_cfg, align.get("origin", "board_center"))


def test_views(align_run: Path, test_every: int) -> list[TestView]:
    """align run 的測試視角：模型 sparse_aligned/、影像 dataset/images/（路徑依 stats.json 的鍵）。"""
    align_run = Path(align_run)
    st = _stats(align_run)
    model = read_model(align_run / st.get("sparse_aligned", "sparse_aligned"))
    return select_test_views(model, align_run / st.get("dataset_dir", "dataset") / "images", test_every)


def read_test_list(train_run: Path) -> list[str] | None:
    """train run 的測試清單 test_views.txt（每行一個 COLMAP 影像名稱，M6b）；沒有這個檔時 None。"""
    p = Path(train_run) / TEST_VIEWS
    if not p.exists():
        return None
    return [ln.strip() for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def views_of_train(train_run: Path, align_run: Path) -> tuple[list[TestView], str]:
    """train run 用的測試視角與來源說明（cleanup、export、train_sweep、dense 共用，M6b）。

    - train run 有 test_views.txt：依清單從 align 模型取（錄影的整段留出；照片模式結果同下）。
    - 沒有（匯入的原版 run、M6b 之前的 run）：每 train 的 test_every 張取 1 張（同 gsplat，同原版）。
    """
    names = read_test_list(train_run)
    if names is None:
        te = int(_stats(train_run).get("test_every", 8))
        return test_views(align_run, te), f"每 {te} 張取 1 張（同 gsplat）"
    align_run = Path(align_run)
    st = _stats(align_run)
    model = read_model(align_run / st.get("sparse_aligned", "sparse_aligned"))
    try:
        views = views_by_names(model, align_run / st.get("dataset_dir", "dataset") / "images", names)
    except ValueError as e:
        raise InputError(f"train {Path(train_run).name} 的 {TEST_VIEWS} 與 align {align_run.name} 不符：{e}") from e
    return views, f"train {Path(train_run).name} 的 {TEST_VIEWS}（{len(names)} 張）"


def render_mode_of(train_run: Path) -> str:
    """train run 的光柵化模式。

    stats.json 的 rasterize_mode；沒有時讀 gsplat/cfg.yml 的 antialiased；都沒有 = classic。
    """
    train_run = Path(train_run)
    st = train_run / "stats.json"
    cfg = train_run / "gsplat" / "cfg.yml"
    return render_mode_from(_stats(train_run) if st.exists() else None,
                            cfg.read_text(encoding="utf-8", errors="replace") if cfg.exists() else None)


def camera_centers(model: Model) -> np.ndarray:
    """COLMAP 模型中各影像的相機中心（N × 3，依影像 id 排序；M6e 自動裁切框用）。"""
    return np.array([model.images[k].center() for k in sorted(model.images)], float).reshape(-1, 3)


def auto_crop_of_points(points: np.ndarray, P: CropAutoParams, where: str, cameras: np.ndarray | None = None,
                        scene_type: str = "object") -> tuple[dict[str, Any], dict[str, Any]]:
    """align 後的稀疏點（與相機中心，M6e）→ 自動裁切框與計算紀錄（info 含 source: auto）；點不足時 InputError。

    scene_type（M7b）：room = 教室的做法（core/crop.py 的 auto_crop_room）；其他（object、outdoor）= 物品的做法。
    """
    try:
        if scene_type == "room":
            crop, info = auto_crop_room(points, xz_percentile=P.room_xz_percentile, y_percentile=P.room_y_percentile,
                                        margin_m=P.room_margin_m, y_min_m=P.room_y_min_m,
                                        min_points=P.room_min_points, cameras=cameras)
        else:
            crop, info = auto_crop(points, table_band_m=P.table_band_m, min_table_points=P.min_table_points,
                                   xz_percentile=P.xz_percentile, xz_margin_m=P.xz_margin_m,
                                   max_height_m=P.max_height_m, height_percentile=P.height_percentile,
                                   height_margin_m=P.height_margin_m, y_min_m=P.y_min_m, cameras=cameras,
                                   camera_inset_m=P.camera_inset_m)
    except ValueError as e:
        raise InputError(f"crop: auto 無法計算（{where}）：{e}；請在場景檔改用手填方框（crop.min / crop.max）") from e
    return crop, {"source": "auto", **info}


def crop_of(scene_crop: Mapping[str, Any] | str, align_run: Path, P: CropAutoParams,
            scene_type: str = "object") -> tuple[dict[str, Any], dict[str, Any]]:
    """場景的裁切框與來源。

    - 手填方框：原樣回傳，info = {"source": "scene"}。
    - crop: auto：讀 align run 的 sparse_aligned 稀疏點與相機位置計算（同一個 align run 一定得到同一個框），
      info 含 source: auto、align_run 與 core/crop.py 的計算紀錄。scene_type = room 時用教室的做法（M7b）。
    """
    if not isinstance(scene_crop, str):
        return dict(scene_crop), {"source": "scene"}
    if scene_crop != "auto":
        raise InputError(f"不認得的 crop：{scene_crop!r}（只能是方框或 auto）")
    align_run = Path(align_run)
    model = read_model(align_run / _stats(align_run).get("sparse_aligned", "sparse_aligned"))
    pts = np.array([p.xyz for p in model.points.values()], float).reshape(-1, 3)
    crop, info = auto_crop_of_points(pts, P, f"align {align_run.name}", camera_centers(model), scene_type)
    return crop, {**info, "align_run": align_run.name}


def image_table_of(run: Path, images_dir: str | None = None, name: str = IMAGE_TABLE) -> list[ImageRow]:
    """run 資料夾的影像清單：有清單檔就讀它；沒有時（匯入的原版 run、M6a 之前的 run）依 images/ 重建。

    images_dir：影像資料夾（相對於 run）；None = stats.json 的 images_dir，沒有時 images。
    name：清單檔名；preprocess 是 images.csv，sfm 是 input_images.csv（sfm 的 images.csv 是原版的註冊結果）。
    """
    run = Path(run)
    p = run / name
    if p.exists():
        return read_table(p)
    return table_from_images(run / (images_dir or _stats(run).get("images_dir", "images")))


def table_y_of(cfg: Gs3dConfig) -> tuple[float, str]:
    """桌面高度（公尺，align 後座標）與來源說明（evaluate、dense 共用）。

    - params.evaluate.table_y_m 寫數值：用該數值。
    - null：align.mode: charuco 時 = −board.yaml 的 thickness_mm / 1000（板子平放在桌上，板面 y = 0）；
      align.mode: none（沒有場景時同）= 0。
    """
    v = cfg.params.evaluate.table_y_m
    if v is not None:
        return float(v), "params evaluate.table_y_m"
    if cfg.scene is not None and cfg.scene.align.mode == "charuco":
        return -cfg.board.thickness_mm / 1000.0, f"board.yaml 板子厚度 {cfg.board.thickness_mm:g} mm"
    return 0.0, "align.mode: none → 0"


def describe_crop(crop: Mapping[str, Any], info: Mapping[str, Any]) -> str:
    """log 用的一行：裁切框範圍與來源。"""
    lo, hi = crop["min"], crop["max"]
    box = f"x {lo[0]:+.3f}～{hi[0]:+.3f}、y {lo[1]:+.3f}～{hi[1]:+.3f}、z {lo[2]:+.3f}～{hi[2]:+.3f} m"
    if info.get("source") != "auto":
        return f"裁切框（場景檔）：{box}"
    src = f"align {info['align_run']}" if info.get("align_run") else "本次 align"
    if info.get("method") == "room":                    # M7b：教室
        lo_p, hi_p = info["xz_percentile"]
        reach = info.get("reach_m")
        far = ("；比相機範圍多出 " + "、".join(f"{k} {v:+.2f}" for k, v in reach.items()) + " m"
               if isinstance(reach, Mapping) else "")
        return (f"自動裁切框（教室，crop: auto，{src} 的稀疏點）：{box}；x、z = 全部 {info['n_points']} 點的 "
                f"{lo_p:g}–{hi_p:g} 百分位外擴 {info['margin_m']:g} m（框外 {info['n_outside_xz']} 點），"
                f"高度 = {info['y_percentile']:g} 百分位 {info['height_percentile_m']:+.3f} m + {info['margin_m']:g} m"
                f"{far}")
    xz = ""
    if info.get("xz_source") == "cameras":
        xz = f"；x、z = {info['n_cameras']} 個相機位置的範圍向內縮 {info['camera_inset_m']:g} m"
    elif info.get("xz_source") == "table":
        xz = f"；x、z = 桌面點百分位（相機 {info['n_cameras']} 個，內縮後沒有範圍）"
    return (f"自動裁切框（crop: auto，{src} 的稀疏點）：{box}；桌面點 {info['n_table']}、"
            f"框內桌面以上 {info['n_above']}、高於上限而不用 {info['n_above_max_height']}"
            f"（共 {info['n_points']} 點）{xz}")
