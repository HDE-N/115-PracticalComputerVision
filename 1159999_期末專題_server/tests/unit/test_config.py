"""config/：schema 驗證、場景覆寫、--set、錯誤訊息。

本專案 configs/ 的 pipeline.yaml、params.yaml、scenes/ 必須全部通過（PLAN.md M0 驗收條件）。

程式來源：
  ① pytest
  ③ 自行撰寫
"""

from __future__ import annotations

import pytest

from conftest import read_yaml, write_yaml
from gs3d_pipeline.config.loader import apply_overrides, deep_merge, list_scenes, load_config, scene_path
from gs3d_pipeline.config.schema import TrainerConfig
from gs3d_pipeline.runtime.errors import ConfigError
from gs3d_pipeline.runtime.paths import ProjectPaths


def test_shared_config_valid(project: ProjectPaths) -> None:
    cfg = load_config(project)
    m = cfg.model
    assert m.scene is None and "scene" not in cfg.data
    assert m.pipeline.python is None
    assert m.pipeline.colmap.preset == "default"
    assert m.pipeline.trainer.preset == "bilagrid_aa"
    assert m.params.train.psnr_min == 25.0
    assert m.params.evaluate.table_y_m == 0.0
    assert set(cfg.sources) == {"pipeline", "params", "board", "rig"}
    assert len(cfg.hash) == 64


def test_box_001_overrides_merged(project: ProjectPaths) -> None:
    cfg = load_config(project, "box_001")
    p = cfg.model.params
    assert p.train.psnr_min == 28.0 and p.train.max_minutes == 20
    assert p.train.ssim_min == 0.85                             # 沒覆寫的鍵保留
    assert p.cleanup.max_scale_m == 0.05
    assert p.evaluate.table_y_m == -0.0024
    assert p.sfm.use_rig is False
    assert cfg.model.scene is not None
    assert cfg.model.scene.measured.object_dims_mm == (210, 140, 105)
    assert cfg.data["params"]["train"]["psnr_min"] == 28.0
    assert cfg.data["pipeline"]["colmap"]["mapper_gpu_args"]["global"][0] == "--GlobalMapper.gp_use_gpu"
    assert cfg.sources["scene"].path == "configs/scenes/box_001.yaml"


def test_all_real_scenes_valid(project: ProjectPaths) -> None:
    scenes = list_scenes(project)
    assert "box_001" in scenes and "_template_tabletop" not in scenes
    for s in scenes:
        load_config(project, s)


def test_template_valid_after_rename(project: ProjectPaths) -> None:
    """範本改名、改 name 後即可使用（確認範本本身的內容合法）。"""
    data = read_yaml(scene_path(project, "_template_tabletop"))
    data["name"] = "table_001"
    write_yaml(scene_path(project, "table_001"), data)
    cfg = load_config(project, "table_001")
    assert cfg.model.params.evaluate.table_y_m == -0.0024
    with pytest.raises(ConfigError, match="必須等於檔名"):
        load_config(project, "_template_tabletop")


def test_set_overrides(project: ProjectPaths) -> None:
    base = load_config(project, "box_001")
    cfg = load_config(project, "box_001", ["params.cleanup.max_scale_m=0.1", "pipeline.trainer.preset=mcmc",
                                           "scene.crop.max=[0.5, 0.5, 0.5]"])
    assert cfg.model.params.cleanup.max_scale_m == 0.1          # --set 在場景覆寫之後
    assert cfg.model.pipeline.trainer.preset == "mcmc"
    assert cfg.model.scene is not None and cfg.model.scene.crop.max == (0.5, 0.5, 0.5)
    assert cfg.overrides == ["params.cleanup.max_scale_m = 0.1", "pipeline.trainer.preset = 'mcmc'",
                             "scene.crop.max = [0.5, 0.5, 0.5]"]
    assert cfg.hash != base.hash
    assert load_config(project, "box_001").hash == base.hash      # 同設定 → 同雜湊


@pytest.mark.parametrize(("item", "msg"), [
    ("params.cleanup.max_scale_m", "KEY=VALUE"),
    ("cleanup.max_scale_m=1", "開頭"),
    ("params=1", "開頭"),
    ("scene.crop.min=[0,0,0]", "沒有指定場景"),
    ("params.cleanup.max_scale_m.x=1", "不是一個區段"),
    ("params.cleanup.max_scale_m=[1,", "不是合法的 yaml"),
])
def test_set_errors(project: ProjectPaths, item: str, msg: str) -> None:
    with pytest.raises(ConfigError, match=msg):
        load_config(project, None, [item])


def test_unknown_key_reports_path_and_file(project: ProjectPaths) -> None:
    p = project.config_dir / "params.yaml"
    data = read_yaml(p)
    data["cleanup"]["max_scael_m"] = 0.1
    write_yaml(p, data)
    with pytest.raises(ConfigError) as ei:
        load_config(project)
    text = str(ei.value)
    assert "params.cleanup.max_scael_m" in text and "未知的鍵" in text and "configs/params.yaml" in text


def test_missing_key_and_range(project: ProjectPaths) -> None:
    p = project.config_dir / "params.yaml"
    data = read_yaml(p)
    del data["train"]["psnr_min"]
    data["sfm"]["min_registered_ratio"] = 1.5
    write_yaml(p, data)
    with pytest.raises(ConfigError) as ei:
        load_config(project)
    text = str(ei.value)
    assert "2 個錯誤" in text
    assert "params.train.psnr_min：缺少必要的鍵" in text
    assert "params.sfm.min_registered_ratio" in text and "1.5" in text


def test_scene_override_typo_is_caught(project: ProjectPaths) -> None:
    p = scene_path(project, "box_001")
    data = read_yaml(p)
    data["params_override"]["cleanup"]["max_scale"] = 0.05
    write_yaml(p, data)
    with pytest.raises(ConfigError, match="params_override"):
        load_config(project, "box_001")


@pytest.mark.parametrize(("over", "msg"), [
    ("scene.crop.min=[0.5, 0, 0]", "min < max"),
    ("board.marker_length_mm=30", "必須小於"),
    ("board.dictionary=5X5", "pattern"),
    ("pipeline.colmap.preset=nope", "不在 presets"),
    ("pipeline.trainer.preset=nope", "不在 presets"),
    ("params.sweep.presets=[baseline, nope]", "trainer.presets 沒有"),
    ("params.sfm_sweep.presets=[nope]", "colmap.presets 沒有"),
    ("params.evaluate.dim_percentile=[99, 1]", "dim_percentile"),
    ("pipeline.colmap.use_gpu=maybe", "use_gpu"),
    ("pipeline.trainer.command=['{pyhton}']", "未定義的替換欄位"),
    ("pipeline.dense.meshers=[poisson, marching]", "meshers"),
])
def test_cross_and_range_checks(project: ProjectPaths, over: str, msg: str) -> None:
    with pytest.raises(ConfigError, match=msg):
        load_config(project, "box_001", [over])


def test_colmap_default_preset_may_be_absent(project: ProjectPaths) -> None:
    """沿用 S8/sfm.py：colmap.preset = default 時可以不在 presets 中。"""
    cfg = load_config(project, None, ["pipeline.colmap.presets={}", "params.sfm_sweep.presets=[default]",
                                      "params.sfm_sweep.ref_preset=default"])
    assert cfg.model.pipeline.colmap.presets == {}


def test_args_coerced_to_str(project: ProjectPaths) -> None:
    cfg = load_config(project, None, ["pipeline.trainer.extra_args=['--x', 3, 0.5]"])
    assert cfg.model.pipeline.trainer.extra_args == ["--x", "3", "0.5"]
    with pytest.raises(ConfigError, match="字串或數字"):
        load_config(project, None, ["pipeline.trainer.extra_args=['--x', true]"])


def test_rig_optional_and_extra_allowed(project: ProjectPaths) -> None:
    cfg = load_config(project)
    prof = cfg.model.rig.profiles["object"]
    assert prof.cameras[0].model == "FULL_OPENCV"
    assert cfg.data["rig"]["profiles"]["object"]["calibrated"] == "2026-01-01T00:00:00"
    (project.config_dir / "rig.yaml").unlink()
    cfg = load_config(project)
    assert cfg.model.rig.profiles == {} and "rig" not in cfg.sources


def test_missing_files(project: ProjectPaths) -> None:
    with pytest.raises(ConfigError, match="找不到場景設定"):
        load_config(project, "nope")
    (project.config_dir / "board.yaml").unlink()
    with pytest.raises(ConfigError, match=r"board\.yaml"):
        load_config(project)


def test_bad_yaml(project: ProjectPaths) -> None:
    (project.config_dir / "params.yaml").write_text("a: [1,\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="不是合法的 yaml"):
        load_config(project)
    (project.config_dir / "params.yaml").write_text("- 1\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(project)


def test_deep_merge_and_apply_overrides_units() -> None:
    base = {"a": {"b": 1, "c": 2}, "d": [1]}
    out = deep_merge(base, {"a": {"b": 9}, "d": [2], "e": 3})
    assert out == {"a": {"b": 9, "c": 2}, "d": [2], "e": 3}
    assert base == {"a": {"b": 1, "c": 2}, "d": [1]}             # 不改原本的 dict
    cfg: dict = {"params": {}}
    assert apply_overrides(cfg, ["params.x.y=null", "params.z="]) == ["params.x.y = None", "params.z = None"]
    assert cfg == {"params": {"x": {"y": None}, "z": None}}


def test_trainer_presets_empty_allowed() -> None:
    TrainerConfig.model_validate({
        "gsplat_dir": "~/gsplat", "strategy": "default", "max_steps": 10, "data_factor": 1, "test_every": 8,
        "disable_video": True, "command": ["{python}"], "extra_args": [], "keep_last_ckpt_only": True,
        "preset": "whatever", "presets": {},
    })
