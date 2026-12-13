"""adapters/colmap.py：extra_args、-h 參數檢查（假的 COLMAP）、mapper 記錄解析、各種設定組合產生的指令；
M3：dense 的 DenseCommands（指令、meshers 選擇、進度行）。

指令的期望值依原資料夾 S8/sfm.py 的參數順序（box_001 的實際指令另由 tests/parity/ 與原版 run.log 逐字比對）。

程式來源：
  ① pytest
  ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import COLMAP_OPTIONS
from gs3d_pipeline.adapters.colmap import (
    FUSION_PROGRESS_RE,
    PATCH_MATCH_PROGRESS_RE,
    DenseCommands,
    SfmCommands,
    SfmSettings,
    check_plan,
    close_hint,
    extra_for,
    find_colmap,
    gpu_fell_back,
    mapper_gpu_lines,
    missing_options,
    parse_count,
    sfm_settings,
    version_from_help,
)
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.runtime.paths import ProjectPaths

BIN = Path("/opt/colmap/bin/colmap")
RUN = Path("/w/runs/08_sfm/box_001/run_1")
IMG = Path("/w/runs/07_preprocess/box_001/run_0/images")
P0 = [2091.7593416055424, 2093.190170707689, 1018.0302020515729, 744.14627412278799, 0.21993748941819632,
      -1.0086195953359247, -0.0020128080867880304, 0.0015720366769258415, 1.4791393711981466, 0.0, 0.0, 0.0]
P1 = [2000.0, 2001.0, 1020.0, 760.0, *([0.0] * 8)]


def _settings(project: ProjectPaths, *sets: str, scene_type: str = "object", calibrated: bool = True,
              use_rig: bool = False, vocab: Path | None = None) -> SfmSettings:
    cfg = load_config(project, "box_001", list(sets)).model
    return sfm_settings(cfg.pipeline.colmap, colmap=BIN, scene_type=scene_type, calibrated=calibrated,
                        use_rig=use_rig, vocab_tree=vocab)


def _cmds(s: SfmSettings) -> SfmCommands:
    return SfmCommands(s, RUN, IMG, [0, 1], {0: P0, 1: P1} if s.calibrated else None)


def test_extra_for() -> None:
    extra = {"matcher": ["--a", "1"], "exhaustive_matcher": ["--b"], "mapper": ["--c"]}
    assert extra_for(extra, "exhaustive_matcher") == ["--a", "1", "--b"]
    assert extra_for(extra, "matches_importer") == ["--a", "1"]
    assert extra_for(extra, "mapper") == ["--c"]
    assert extra_for(extra, "feature_extractor") == []


def test_missing_options_and_hint() -> None:
    txt = "COLMAP 4.2.1\n  --database_path arg\n  --Mapper.ba_use_gpu arg (=0)\n"
    missing, avail = missing_options(txt, ["--database_path", "x", "--Mapper.ba_use_gpux", 1, "--log_target", "stderr"])
    assert missing == ["Mapper.ba_use_gpux"] and avail == {"database_path", "Mapper.ba_use_gpu"}
    assert "--Mapper.ba_use_gpu" in close_hint(missing, avail)
    assert "可能沒有這個指令" in close_hint(["x"], set())


def test_mapper_log_parsing() -> None:
    log = ("$ colmap mapper --Mapper.ba_use_gpu 1\n"
           "I20261203 bundle_adjustment.cc] Running bundle adjustment\n"
           "\x1b[0;33mW20261203 bundle_adjustment_ceres.cc:181] Requested to use GPU for bundle adjustment, "
           "but Ceres was compiled without cuDSS support. Falling back to CPU-based sparse solvers.\x1b[0m\n")
    lines = mapper_gpu_lines(log)
    assert len(lines) == 1 and lines[0].startswith("W20261203") and "\x1b" not in lines[0]
    assert gpu_fell_back(lines)
    assert not gpu_fell_back(["I20261203 Using GPU 0 for bundle adjustment"])


def test_version_from_help() -> None:
    txt = "I20261212 07:59:57 option_manager.cc:1319] COLMAP 4.2.1 (Commit Unknown on Unknown with CUDA)\n"
    assert version_from_help(txt) == "4.2.1"
    assert version_from_help("nothing") is None


def test_find_colmap(fake_colmap: Path, tmp_path: Path) -> None:
    assert find_colmap(str(fake_colmap), fake_colmap) == fake_colmap
    assert find_colmap("no_such_colmap_xyz", tmp_path / "no_such_colmap_xyz") is None
    assert find_colmap("~/nope/colmap", tmp_path / "nope" / "colmap") is None


def test_box001_commands(project: ProjectPaths) -> None:
    s = _settings(project)
    assert (s.kind, s.matcher, s.camera_model, s.use_gpu, s.gpu_auto, s.feature_gpu) == \
        ("incremental", "exhaustive", "FULL_OPENCV", True, True, True)
    c = _cmds(s)
    planned = c.planned()
    assert [n for n, _ in planned] == ["feature_extractor_cam0", "feature_extractor_cam1", "matcher", "mapper",
                                       "model_converter", "image_undistorter", "model_converter"]
    db = f"{RUN}/database.db"
    assert planned[0][1] == [
        str(BIN), "feature_extractor", "--database_path", db, "--image_path", str(IMG),
        "--image_list_path", f"{RUN}/image_list_cam0.txt", "--ImageReader.single_camera", "1",
        "--ImageReader.camera_model", "FULL_OPENCV", "--FeatureExtraction.use_gpu", "1",
        "--ImageReader.camera_params", "2091.7593416055424,2093.190170707689,1018.0302020515729,744.14627412278799,"
        "0.21993748941819632,-1.0086195953359247,-0.0020128080867880304,0.0015720366769258415,1.4791393711981466,0,0,0",
        "--log_target", "stderr"]
    assert planned[2][1] == [str(BIN), "exhaustive_matcher", "--database_path", db, "--FeatureMatching.use_gpu", "1",
                             "--log_target", "stderr"]
    assert planned[3][1] == [
        str(BIN), "mapper", "--database_path", db, "--image_path", str(IMG), "--output_path", f"{RUN}/sparse",
        "--Mapper.ba_use_gpu", "1", "--Mapper.ba_refine_focal_length", "0", "--Mapper.ba_refine_principal_point", "0",
        "--Mapper.ba_refine_extra_params", "0", "--Mapper.max_extra_param", "1e9", "--log_target", "stderr"]
    assert planned[4][1][2:8] == ["--input_path", f"{RUN}/sparse/0", "--output_path", f"{RUN}/sparse_raw_txt",
                                  "--output_type", "TXT"]
    assert planned[6][1][2:6] == ["--input_path", f"{RUN}/undistorted/sparse", "--output_path", f"{RUN}/sparse_txt"]
    name, cpu = c.mapper(False)
    assert name == "mapper_cpu" and cpu[cpu.index("--Mapper.ba_use_gpu") + 1] == "0"
    plan = c.help_plan()
    assert list(plan) == ["feature_extractor", "exhaustive_matcher", "mapper", "model_converter", "image_undistorter"]
    assert plan["mapper"].count("--Mapper.ba_use_gpu") == 2           # GPU 與 CPU 版的參數都檢查


def test_presets(project: ProjectPaths) -> None:
    s = _settings(project, "pipeline.colmap.preset=affine_dsp")
    assert not s.feature_gpu and s.use_gpu
    assert s.preset_settings["feature_gpu"] is False
    fe = _cmds(s).planned()[0][1]
    assert fe[fe.index("--FeatureExtraction.use_gpu") + 1] == "0"
    assert fe[-6:] == ["--SiftExtraction.estimate_affine_shape", "1", "--SiftExtraction.domain_size_pooling", "1",
                       "--log_target", "stderr"]
    m = _cmds(_settings(project, "pipeline.colmap.preset=guided")).planned()[2][1]
    assert m[-4:] == ["--FeatureMatching.guided_matching", "1", "--log_target", "stderr"]
    s = _settings(project, "pipeline.colmap.preset=global")
    name, cmd = _cmds(s).mapper(True)
    assert s.kind == "global" and name == "global_mapper" and cmd[1] == "global_mapper"
    assert "--GlobalMapper.gp_use_gpu" in cmd and "--GlobalMapper.ba_refine_focal_length" in cmd
    assert "--Mapper.ba_use_gpu" not in cmd
    assert _settings(project).preset_settings == {}                    # default：空的設定組


def test_sequential_vocab_tree_and_rig(project: ProjectPaths) -> None:
    vt = Path("/data/vocab.bin")
    s = _settings(project, scene_type="room", use_rig=True, vocab=vt)
    assert s.matcher == "sequential" and s.vocab_tree == vt
    c = _cmds(s)
    names = [n for n, _ in c.planned()]
    assert names[:5] == ["feature_extractor_cam0", "feature_extractor_cam1", "rig_configurator", "matcher",
                         "vocab_tree_matcher"]
    mi = c.matchers(True)[0][1]
    assert mi[1] == "matches_importer" and mi[mi.index("--match_list_path") + 1] == f"{RUN}/match_pairs.txt"
    assert c.matchers(True)[1][1][c.matchers(True)[1][1].index("--VocabTreeMatching.vocab_tree_path") + 1] == str(vt)
    assert "--Mapper.ba_refine_sensor_from_rig" in c.mapper(True)[1]
    assert set(c.help_plan()) >= {"matches_importer", "vocab_tree_matcher", "rig_configurator"}
    # exhaustive 時不用詞彙樹
    assert _settings(project, vocab=vt).vocab_tree is None


def test_cpu_only_and_uncalibrated(project: ProjectPaths) -> None:
    s = _settings(project, "pipeline.colmap.use_gpu=false", calibrated=False)
    assert not s.use_gpu and not s.gpu_auto and not s.feature_gpu and s.camera_model == "OPENCV"
    c = _cmds(s)
    fe, mp = c.planned()[0][1], c.planned()[3][1]
    assert "--ImageReader.camera_params" not in fe and fe[fe.index("--FeatureExtraction.use_gpu") + 1] == "0"
    assert mp[mp.index("--Mapper.ba_use_gpu") + 1] == "0" and "--Mapper.ba_refine_focal_length" not in mp
    with pytest.raises(ValueError, match="cam_params"):
        SfmCommands(_settings(project), RUN, IMG, [0, 1], None)


def test_check_plan_with_fake_colmap(project: ProjectPaths, fake_colmap: Path, tmp_path: Path) -> None:
    c = _cmds(_settings(project))
    logs = tmp_path / "logs"
    assert check_plan(fake_colmap, c.help_plan(), logs) == {}
    assert "COLMAP 4.2.1" in (logs / "help_mapper.log").read_text(encoding="utf-8")
    opts = [o for o in COLMAP_OPTIONS if o != "Mapper.max_extra_param"]
    (fake_colmap.parent / "options.txt").write_text("\n".join(opts), encoding="utf-8")
    bad = check_plan(fake_colmap, c.help_plan(), logs)
    assert list(bad) == ["mapper"] and "--Mapper.max_extra_param" in bad["mapper"]


# ---------------------------------------------------------------- dense（M3）
DS, WS = Path("/w/runs/09_align/box_001/run_a/dataset"), Path("/w/runs/11_dense/box_001/run_d/dense")
CROP_PLY = Path("/w/runs/11_dense/box_001/run_d/fused_crop.ply")


def _dense(project: ProjectPaths, *sets: str, meshers: list[str] | None = None) -> DenseCommands:
    dp = load_config(project, "box_001", list(sets)).model.pipeline.dense
    return DenseCommands(BIN, dp, DS, WS, CROP_PLY, dp.meshers if meshers is None else meshers)


def test_dense_commands_default(project: ProjectPaths) -> None:
    c = _dense(project)
    planned = c.planned()
    assert [n for n, _ in planned] == ["image_undistorter", "patch_match_stereo", "stereo_fusion", "poisson_mesher",
                                       "delaunay_mesher"]
    assert all(cmd[0] == str(BIN) and cmd[-2:] == ["--log_target", "stderr"] for _, cmd in planned)
    und = planned[0][1]
    assert und[1:10] == ["image_undistorter", "--image_path", f"{DS}/images", "--input_path", f"{DS}/sparse/0",
                         "--output_path", str(WS), "--output_type", "COLMAP"]
    pm = planned[1][1]
    assert pm[2:6] == ["--workspace_path", str(WS), "--workspace_format", "COLMAP"]
    assert pm[pm.index("--PatchMatchStereo.max_image_size") + 1] == "2048"
    fu = planned[2][1]
    assert fu[fu.index("--input_type") + 1] == "geometric" and fu[fu.index("--output_path") + 1] == f"{WS}/fused.ply"
    po = planned[3][1]
    # poisson_input: crop
    assert po[2:6] == ["--input_path", str(CROP_PLY), "--output_path", f"{WS}/meshed-poisson.ply"]
    de = planned[4][1]
    assert de[2:8] == ["--input_path", str(WS), "--input_type", "dense", "--output_path", f"{WS}/meshed-delaunay.ply"]
    assert list(c.plan()) == ["image_undistorter", "patch_match_stereo", "stereo_fusion", "poisson_mesher",
                              "delaunay_mesher"]


def test_dense_commands_options(project: ProjectPaths) -> None:
    c = _dense(project, "pipeline.dense.poisson_input=full", "pipeline.dense.meshers=[delaunay, poisson]")
    names = [n for n, _ in c.planned()]
    assert names[3:] == ["delaunay_mesher", "poisson_mesher"]                 # 依 meshers 的順序執行
    assert c.command("poisson_mesher")[3] == f"{WS}/fused.ply"
    c.drop_mesher("delaunay")
    assert [n for n, _ in c.planned()][3:] == ["poisson_mesher"] and "delaunay_mesher" not in c.plan()
    assert [n for n, _ in _dense(project, meshers=[]).planned()] == ["image_undistorter", "patch_match_stereo",
                                                                     "stereo_fusion"]
    with pytest.raises(ValueError, match="meshers"):
        _dense(project, meshers=["marching_cubes"])


def test_dense_progress_lines() -> None:
    assert parse_count(PATCH_MATCH_PROGRESS_RE, "Processing view 12 / 120 for cam0__group_00001.jpg") == (12, 120)
    assert parse_count(FUSION_PROGRESS_RE, "Fusing image [7/120] with index 6") == (7, 120)
    assert parse_count(FUSION_PROGRESS_RE, "Processing view 1 / 2") is None


def test_dense_check_plan_with_fake_colmap(project: ProjectPaths, fake_colmap: Path, tmp_path: Path) -> None:
    dp = load_config(project, "box_001").model.pipeline.dense
    c = DenseCommands(fake_colmap, dp, DS, WS, CROP_PLY, dp.meshers)
    assert check_plan(fake_colmap, c.plan(), tmp_path / "logs") == {}
