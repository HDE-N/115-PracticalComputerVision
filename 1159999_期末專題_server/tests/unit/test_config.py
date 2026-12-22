"""config/：schema 驗證、場景覆寫、--set、錯誤訊息。

本專案 configs/ 的 pipeline.yaml、params.yaml、scenes/ 必須全部通過（PLAN.md M0 驗收條件；test_real_configs_valid）。
其他測試用 conftest 的合成場景 SCENE（M6a 第 0.3 項）。

程式來源：
  ① pytest；Python 標準函式庫 shutil
  ③ 自行撰寫；M7b（2026-12-16）：params.crop_auto 教室鍵（room_*）的錯誤訊息；
     M7c（2026-12-16）：場景檔的 train_preset 與優先順序
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from conftest import REAL_CONFIGS, SCENE, read_yaml, write_yaml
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
    assert m.params.evaluate.table_y_m is None                 # M6a：null = 由板子厚度推得（table_y_of）
    assert m.board.thickness_mm == 2.4
    assert set(cfg.sources) == {"pipeline", "params", "board", "rig"}
    assert len(cfg.hash) == 64


def test_scene_overrides_merged(project: ProjectPaths) -> None:
    cfg = load_config(project, SCENE)
    p = cfg.model.params
    assert p.train.psnr_min == 28.0 and p.train.max_minutes == 20
    assert p.train.ssim_min == 0.85                             # 沒覆寫的鍵保留
    assert p.cleanup.max_scale_m == 0.05
    assert p.evaluate.table_y_m is None                         # 合成場景不覆寫
    assert p.sfm.use_rig is False
    assert cfg.model.scene is not None
    assert cfg.model.scene.measured.object_dims_mm == (210, 140, 105)
    assert cfg.data["params"]["train"]["psnr_min"] == 28.0
    assert cfg.data["pipeline"]["colmap"]["mapper_gpu_args"]["global"][0] == "--GlobalMapper.gp_use_gpu"
    assert cfg.sources["scene"].path == f"configs/scenes/{SCENE}.yaml"


def test_list_scenes_skips_templates(project: ProjectPaths) -> None:
    assert list_scenes(project) == [SCENE]                      # 範本（_ 開頭）不列


def test_real_configs_valid(tmp_path: Path) -> None:
    """本專案實際的 configs/（board.yaml、rig.yaml、每個場景）都合法（PLAN.md M0 驗收條件）。

    M6a 起其他測試改用合成場景，這裡另外檢查實際設定檔；不檢查場景的數值內容。
    """
    root = tmp_path / "proj"
    shutil.copytree(REAL_CONFIGS, root / "configs")
    (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    real = ProjectPaths.discover(root, tmp_path / "workspace")
    load_config(real)
    scenes = list_scenes(real)
    assert scenes and not any(s.startswith("_") for s in scenes)
    for s in scenes:
        load_config(real, s)


@pytest.mark.parametrize(("template", "kind"), [("_template_tabletop", "object"),
                                                ("_template_room", "room")])     # M7a：教室範本
def test_template_valid_after_rename(project: ProjectPaths, template: str, kind: str) -> None:
    """範本改名、改 name 後即可使用（確認範本本身的內容合法）。"""
    data = read_yaml(scene_path(project, template))
    data["name"] = "new_001"
    write_yaml(scene_path(project, "new_001"), data)
    cfg = load_config(project, "new_001")
    assert cfg.model.scene is not None and cfg.model.scene.type == kind
    assert cfg.model.params.evaluate.table_y_m is None          # M6a：範本不覆寫，由板子厚度推得
    assert cfg.model.params.train.max_minutes_warn_only is True     # 兩個範本都是錄影場景的訓練設定
    if kind == "room":                                              # 2026-12-22 起教室範本不用 room（MCMC）
        assert cfg.model.scene.train_preset == cfg.model.pipeline.trainer.preset == "bilagrid_aa"
    else:
        assert cfg.model.scene.train_preset is None
    with pytest.raises(ConfigError, match="必須等於檔名"):
        load_config(project, template)


def test_scene_train_preset(project: ProjectPaths) -> None:
    """M7c：場景檔的 train_preset；--set pipeline.trainer.preset 優先（不論 --set 的順序）。"""
    default = load_config(project, SCENE).model.pipeline.trainer.preset
    assert default != "room"
    cfg = load_config(project, SCENE, ["scene.train_preset=room"])
    assert cfg.model.pipeline.trainer.preset == "room" and cfg.data["pipeline"]["trainer"]["preset"] == "room"
    for sets in (["scene.train_preset=room", "pipeline.trainer.preset=mcmc"],
                 ["pipeline.trainer.preset=mcmc", "scene.train_preset=room"]):
        assert load_config(project, SCENE, sets).model.pipeline.trainer.preset == "mcmc"
    data = read_yaml(scene_path(project, SCENE))                    # 寫在場景檔裡
    data["train_preset"] = "room"
    write_yaml(scene_path(project, SCENE), data)
    assert load_config(project, SCENE).model.pipeline.trainer.preset == "room"
    assert load_config(project, SCENE, ["scene.train_preset=null"]).model.pipeline.trainer.preset == default
    with pytest.raises(ConfigError, match="train_preset 'nope' 不在") as e:
        load_config(project, SCENE, ["scene.train_preset=nope"])
    assert f"{SCENE}.yaml" in str(e.value) and "room" in str(e.value)


def test_set_overrides(project: ProjectPaths) -> None:
    base = load_config(project, SCENE)
    cfg = load_config(project, SCENE, ["params.cleanup.max_scale_m=0.1", "pipeline.trainer.preset=mcmc",
                                           "scene.crop.max=[0.5, 0.5, 0.5]"])
    assert cfg.model.params.cleanup.max_scale_m == 0.1          # --set 在場景覆寫之後
    assert cfg.model.pipeline.trainer.preset == "mcmc"
    assert cfg.model.scene is not None and cfg.model.scene.crop.max == (0.5, 0.5, 0.5)
    assert cfg.overrides == ["params.cleanup.max_scale_m = 0.1", "pipeline.trainer.preset = 'mcmc'",
                             "scene.crop.max = [0.5, 0.5, 0.5]"]
    assert cfg.hash != base.hash
    assert load_config(project, SCENE).hash == base.hash      # 同設定 → 同雜湊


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
    p = scene_path(project, SCENE)
    data = read_yaml(p)
    data["params_override"]["cleanup"]["max_scale"] = 0.05
    write_yaml(p, data)
    with pytest.raises(ConfigError, match="params_override"):
        load_config(project, SCENE)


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
        load_config(project, SCENE, [over])


@pytest.mark.parametrize(("overs", "msg"), [
    (["scene.crop=box"], "crop"),
    (["scene.crop=auto", "scene.align.mode=none"], "charuco"),
    (["params.crop_auto.xz_percentile=[99, 1]"], "xz_percentile"),
    (["params.crop_auto.y_min_m=0.01"], "y_min_m < 0"),
    (["params.crop_auto.max_height_m=0.005"], "table_band_m < max_height_m"),
    (["params.crop_auto.room_xz_percentile=[99, 1]"], "room_xz_percentile"),          # M7b
    (["params.crop_auto.room_y_min_m=0.01"], "room_y_min_m"),
    (["scene.measured.objects=[{name: a, dims_mm: [1, 2, 3]}]"], "只能擇一"),
    (["scene.measured.objects=[]"], "空清單"),
    (["scene.measured.object_dims_mm=null", "scene.measured.objects=[{name: a, dims_mm: [1, 2, 3]}, "
      "{name: a, dims_mm: [4, 5, 6]}]"], "名稱重複"),
    (["scene.measured.object_dims_mm=null", "scene.measured.objects=[{name: a, dims_mm: [1, 2]}]"], "dims_mm"),
])
def test_m6c_scene_errors(project: ProjectPaths, overs: list[str], msg: str) -> None:
    """M6c 的設定檢查（crop: auto、crop_auto 參數、measured.objects）。"""
    with pytest.raises(ConfigError, match=msg):
        load_config(project, SCENE, overs)


@pytest.mark.parametrize(("overs", "msg"), [
    (["scene.measured.room_dims_m=[8, 6]"], "room_dims_m"),
    (["scene.measured.room_dims_m=[8, 6, -3]"], "room_dims_m"),
    (["params.evaluate.room_dim_percentile=[99, 1]"], "room_dim_percentile"),
    (["params.evaluate.room_wall_y_m=[-0.1, 2.0]"], "room_wall_y_m"),
    (["params.evaluate.obstacle_y_m=[1.8, 0.1]"], "obstacle_y_m"),
    (["params.evaluate.room_yaw_step_deg=0"], "room_yaw_step_deg"),
    (["params.evaluate.camera_free_min_ratio=1.5"], "camera_free_min_ratio"),
    (["params.evaluate.walk_clearance_m=-0.1"], "walk_clearance_m"),
])
def test_m7d_room_errors(project: ProjectPaths, overs: list[str], msg: str) -> None:
    """M7d 的設定檢查（場景的 measured.room_dims_m、params.evaluate 的教室模式鍵）。"""
    with pytest.raises(ConfigError, match=msg):
        load_config(project, SCENE, overs)


def test_m7d_room_defaults(project: ProjectPaths) -> None:
    cfg = load_config(project, SCENE, ["scene.type=room", "scene.measured.room_dims_m=[9.5, 7.2, 3.1]"])
    assert cfg.model.scene is not None and cfg.model.scene.measured.room_dims_m == (9.5, 7.2, 3.1)
    P = cfg.model.params.evaluate
    assert P.room_dim_percentile == (1.0, 99.0) and P.room_wall_y_m == (0.3, 2.0) and P.obstacle_y_m == (0.1, 1.8)
    assert (P.floor_cell_m, P.obstacle_min_count, P.walk_clearance_m, P.camera_free_min_ratio) == (0.05, 5, 0.25, 0.9)
    scene = load_config(project, SCENE).model.scene
    assert scene is not None and scene.measured.room_dims_m is None


@pytest.mark.parametrize(("overs", "msg"), [
    (["scene.viewer.eye_height_m=0.1"], "eye_height_m"),
    (["scene.viewer.walk_speed_mps=0"], "walk_speed_mps"),
    (["scene.viewer.fov_deg=150"], "fov_deg"),
    (["scene.viewer.tour=[{name: 講台, position: [0, 1, 2], look_at: [0, 1, 0]}]"], "position"),
    (["scene.viewer.tour=[{name: '', position: [0, 1], look_at: [0, 1, 0]}]"], "name"),
    (["scene.viewer.tour=[{name: 講台, position: [0, 1]}]"], "look_at"),
    (["scene.viewer.tour=[{name: 講台, position: [0, 1], look_at: [0, 1, 0]}, "
      "{name: 講台, position: [1, 1], look_at: [0, 1, 0]}]"], "名稱重複"),
])
def test_m7e_viewer_errors(project: ProjectPaths, overs: list[str], msg: str) -> None:
    """M7e 的設定檢查（場景 viewer 的走動模式鍵與導覽點）。"""
    with pytest.raises(ConfigError, match=msg):
        load_config(project, SCENE, overs)


def test_m7e_viewer_defaults(project: ProjectPaths) -> None:
    cfg = load_config(project, SCENE)
    v = cfg.model.scene.viewer if cfg.model.scene is not None else None
    assert v is not None and (v.eye_height_m, v.walk_speed_mps, v.fov_deg, v.tour) == (1.5, 1.2, 60.0, [])
    assert cfg.model.params.export.evaluate_run is None
    cfg = load_config(project, SCENE, ["scene.viewer.tour=[{name: 講台, position: [0.5, -3], look_at: [0, 1.2, 0]}]"])
    tour = cfg.data["scene"]["viewer"]["tour"]
    assert tour == [{"name": "講台", "position": (0.5, -3.0), "look_at": (0.0, 1.2, 0.0)}]


def test_m6c_scene_accepts_auto_and_objects(project: ProjectPaths) -> None:
    cfg = load_config(project, SCENE, ["scene.crop=auto", "scene.measured.object_dims_mm=null",
                                           "scene.measured.objects=[{name: 盒子, dims_mm: [210, 140, 105]}]"])
    assert cfg.model.scene is not None and cfg.model.scene.crop == "auto"
    assert cfg.data["scene"]["crop"] == "auto"
    objs = cfg.data["scene"]["measured"]["objects"]
    assert len(objs) == 1 and objs[0]["name"] == "盒子" and list(objs[0]["dims_mm"]) == [210.0, 140.0, 105.0]
    assert cfg.model.params.crop_auto.y_min_m == -0.03 and cfg.model.params.export.trim_to_max_size is True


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
