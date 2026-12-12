"""與原資料夾 box_001 結果對照（pytest -m parity）：core 移植後，相同輸入得到相同輸出。

對照的 run 見 tests/conftest.py 的 PARITY_RUNS（PLAN.md 第 6 節）。只讀原資料夾的 output/，輸出一律寫到 tmp_path。
參數從原版 run 的 config_used.yaml 讀取，不在測試中另寫一份。

程式來源：
  ① pytest；NumPy；PyYAML；Python 標準函式庫 filecmp、json
  ③ 自行撰寫
"""

from __future__ import annotations

import filecmp
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml

from conftest import PARITY_RUNS
from gs3d_pipeline.core import colmap_model as cm
from gs3d_pipeline.core.gs_ply import Gaussians, read_ply, write_ply
from gs3d_pipeline.core.measure import segment_objects
from gs3d_pipeline.core.render import render_mode_from
from gs3d_pipeline.core.splat import read_splat, to_splat, write_splat
from gs3d_pipeline.core.views import flat_name, select_test_views

pytestmark = pytest.mark.parity


def _run(out: Path, step: str) -> Path:
    return out / PARITY_RUNS[step]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _params(run: Path) -> dict[str, Any]:
    """原版 run 的 config_used.yaml 中合併後的 params（已套用場景的 params_override）。"""
    with open(run / "config_used.yaml", encoding="utf-8") as f:
        params: dict[str, Any] = yaml.safe_load(f)["config"]["params"]
    return params


@pytest.fixture(scope="module")
def cleaned(parity_output: Path) -> Gaussians:
    return read_ply(_run(parity_output, "cleanup") / "cleaned.ply")


# ---------------------------------------------------------------- PLY / .splat
def test_cleaned_ply_roundtrip_is_byte_identical(parity_output: Path, cleaned: Gaussians, tmp_path: Path) -> None:
    src = _run(parity_output, "cleanup") / "cleaned.ply"
    assert len(cleaned) == 1_429_768
    write_ply(tmp_path / "cleaned.ply", cleaned)
    assert filecmp.cmp(src, tmp_path / "cleaned.ply", shallow=False)


def test_splat_is_byte_identical_to_export(parity_output: Path, cleaned: Gaussians, tmp_path: Path) -> None:
    run = _run(parity_output, "export")
    st = _json(run / "stats.json")
    assert st["input_run"] == Path(PARITY_RUNS["cleanup"]).name
    sort = bool(_params(run)["export"]["sort_by_importance"])
    arr, _, _, _ = to_splat(cleaned, sort)
    write_splat(tmp_path / "box_001.splat", arr)
    assert filecmp.cmp(run / st["splat"], tmp_path / "box_001.splat", shallow=False)
    assert read_splat(run / st["splat"]).tobytes() == arr.tobytes()


# ---------------------------------------------------------------- 物體量測（evaluate）
def test_object_measurement_matches_evaluate(parity_output: Path, cleaned: Gaussians) -> None:
    run = _run(parity_output, "evaluate")
    metrics = _json(run / "metrics.json")
    assert metrics["runs"]["S12"] == Path(PARITY_RUNS["cleanup"]).name
    P = _params(run)["evaluate"]
    table_y = float(P["table_y_m"])
    pct = (float(P["dim_percentile"][0]), float(P["dim_percentile"][1]))
    # 同原版 S11：不透明度 ≥ object_min_alpha、高於桌面 object_min_height_m 的高斯中心
    min_a, min_h = float(P["object_min_alpha"]), float(P["object_min_height_m"])
    sel = (cleaned.alpha() >= min_a) & (cleaned.means[:, 1] > table_y + min_h)
    comps, best, chosen = segment_objects(cleaned.means[sel], table_y, float(P["grid_cell_m"]),
                                          int(P["grid_min_count"]), int(P["list_components"]), pct)
    assert best is not None
    obj = metrics["object"]
    # 浮點運算相同，結果應逐位相同；容許 1e-9 的相對差（矩陣乘法的累加順序可能隨 BLAS 執行緒數改變最後一位）
    rel = 1e-9
    assert best["n"] == obj["n_gaussians"] == int(chosen.sum())
    assert best["length_m"] * 1000 == pytest.approx(obj["length_mm"], rel=rel)
    assert best["width_m"] * 1000 == pytest.approx(obj["width_mm"], rel=rel)
    assert best["height_m"] * 1000 == pytest.approx(obj["height_mm"], rel=rel)
    assert best["top_y_m"] == pytest.approx(obj["top_y_m"], rel=rel)
    assert best["yaw_deg"] == pytest.approx(obj["yaw_deg"], abs=1e-9)
    np.testing.assert_allclose(best["center_xz_m"], obj["center_xz_m"], rtol=rel)
    assert len(comps) == len(metrics["components"])
    for c, ref in zip(comps, metrics["components"], strict=True):
        assert c["n"] == ref["n"]
        assert c["length_m"] * 1000 == pytest.approx(ref["length_mm"], rel=rel)
        assert c["width_m"] * 1000 == pytest.approx(ref["width_mm"], rel=rel)
        assert c["height_m"] * 1000 == pytest.approx(ref["height_mm"], rel=rel)


# ---------------------------------------------------------------- align 的 COLMAP 模型與測試視角
def test_align_txt_and_bin_models_agree(parity_output: Path) -> None:
    """align 同一個模型存成 TXT（sparse_aligned/，人看與後續步驟用）與 BIN（dataset/sparse/0/，給 gsplat，檔名攤平）。

    TXT 的數值有格式精度（內參 10 位、位姿 12 位有效數字、2D 點 4 位小數），BIN 是 float64 原值。
    """
    run = _run(parity_output, "align")
    st = _json(run / "stats.json")
    txt = cm.read_model(run / st["sparse_aligned"])
    binm = cm.read_model_bin(run / st["dataset_dir"] / "sparse" / "0")
    assert len(txt.images) == st["n_images"] == 120
    assert len(txt.points) == st["n_points3D"]
    assert txt.cameras.keys() == binm.cameras.keys()
    for k, c in txt.cameras.items():
        b = binm.cameras[k]
        assert (c.model, c.width, c.height) == (b.model, b.width, b.height)
        np.testing.assert_allclose(c.params, b.params, rtol=1e-9)
    assert txt.images.keys() == binm.images.keys()
    for k, im in txt.images.items():
        b = binm.images[k]
        assert b.name == flat_name(im.name)
        assert b.camera_id == im.camera_id
        np.testing.assert_allclose(im.qvec, b.qvec, rtol=1e-11, atol=1e-15)
        np.testing.assert_allclose(im.tvec, b.tvec, rtol=1e-11, atol=1e-15)
        np.testing.assert_allclose(im.xys, b.xys, rtol=0, atol=6e-5)
        np.testing.assert_array_equal(im.point3D_ids, b.point3D_ids)
    assert list(txt.points) == list(binm.points)
    tp, bp = list(txt.points.values()), list(binm.points.values())
    np.testing.assert_allclose(np.array([p.xyz for p in tp]), np.array([p.xyz for p in bp]), rtol=1e-9, atol=1e-15)
    np.testing.assert_array_equal(np.array([p.rgb for p in tp]), np.array([p.rgb for p in bp]))
    np.testing.assert_allclose(np.array([p.error for p in tp]), np.array([p.error for p in bp]), rtol=1e-5)
    assert [[tuple(map(int, t)) for t in p.track] for p in tp] == [[tuple(map(int, t)) for t in p.track] for p in bp]
    assert cm.model_stats(binm)["mean_reproj_px"] == pytest.approx(st["mean_reproj_px"], rel=1e-12)


def test_test_views_match_cleanup(parity_output: Path) -> None:
    """測試視角：依攤平檔名排序、每 test_every 張取 1 張 → 120 / 8 = 15 張，與原版 cleanup 記錄的張數相同。"""
    align = _run(parity_output, "align")
    st = _json(align / "stats.json")
    test_every = int(_json(_run(parity_output, "train") / "stats.json")["test_every"])
    model = cm.read_model(align / st["sparse_aligned"])
    tv = select_test_views(model, align / st["dataset_dir"] / "images", test_every)
    assert len(tv) == _json(_run(parity_output, "cleanup") / "stats.json")["n_test_views"] == 15
    assert all(v.path.is_file() for v in tv)
    names = sorted(flat_name(im.name) for im in model.images.values())
    assert [flat_name(v.name) for v in tv] == names[::test_every]


def test_render_mode_matches_train(parity_output: Path) -> None:
    train = _run(parity_output, "train")
    st = _json(train / "stats.json")
    cfg = (train / "gsplat" / "cfg.yml").read_text(encoding="utf-8", errors="replace")
    expect = _json(_run(parity_output, "cleanup") / "stats.json")["rasterize_mode"]
    assert render_mode_from(st, None) == expect
    assert render_mode_from(None, cfg) == expect             # 舊 run 沒有 stats 記錄時，由 gsplat 的 cfg.yml 判斷
