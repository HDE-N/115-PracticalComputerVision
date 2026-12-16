"""共用的 pytest fixture。

- project：在 tmp_path 建一個測試用專案（pipeline.yaml、params.yaml、場景範本複製自本專案；
  board.yaml、rig.yaml、場景 SCENE 用合成的值），工作區也在 tmp_path。測試只寫入 tmp_path，不碰本專案的 workspace/。
- fake_output：模擬原資料夾 output/ 的結構（給 runs import 測試）。
- fake_colmap：假的 COLMAP 執行檔（只回應 `-h`，列出 COLMAP_OPTIONS），給 adapters/colmap.py 與 sfm --dry-run
  的測試（M2）；M3 加上 dense 的參數名稱（dense --dry-run）。
- cuda：需要 CUDA GPU 的測試（tests/gpu/），沒有 GPU 時跳過。
- parity_output、PARITY_RUNS：與原資料夾 box_001 結果對照的測試（tests/parity/），只讀原資料夾的 output/。
- copy_parity_configs：parity 測試複製 configs/ 時，rig.yaml 換成 box_001 拍攝時的標定（2026-12-14 起）。
  子資料夾不另放 conftest.py：測試以 `from conftest import …` 取用共用常數，同名模組會互相覆蓋。

程式來源：
  ① pytest（fixture、monkeypatch）；Python 標準函式庫 shutil、re
  ③ 自行撰寫；M7c 驗收（2026-12-16）：複製的 pipeline.yaml 的 deploy.target_dir 改回 null
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from gs3d_pipeline.runtime.paths import ENV_ROOT, ENV_WORKSPACE, ProjectPaths

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_CONFIGS = REPO_ROOT / "configs"
# box_001 拍攝時（對焦 150）的標定。configs/rig.yaml 已換成 2026-12-14 的標定（table_001 起），
# parity 測試重跑 box_001 時改用這份，和原資料夾比對的內容與門檻不變。
BOX001_RIG = REAL_CONFIGS / "rig_history" / "rig_20261202.yaml"


def _unset_deploy_target(pipeline_yaml: Path) -> None:
    """複製來的 pipeline.yaml 的 deploy.target_dir 改回 null：測試不可寫入使用者真正的部署資料夾。

    本專案的 pipeline.yaml 設了 target_dir（M8d 驗收的 ~/gs3d-pages-test）時，部署測試會寫進那裡
    （2026-12-16 M7b / M7c 驗收時發生）。需要目標的測試自己把 `  target_dir: null` 換成 tmp_path。
    """
    text = pipeline_yaml.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^  target_dir: .*$", "  target_dir: null   # 單元測試：不用本專案的設定", text, count=1)
    assert new.count("  target_dir: null") == 1, "pipeline.yaml 沒有 deploy.target_dir"
    pipeline_yaml.write_text(new, encoding="utf-8")


def copy_parity_configs(dst: Path) -> None:
    """parity 測試用：複製本專案的 configs/ 到 dst，rig.yaml 換成 box_001 拍攝時的標定（BOX001_RIG）。"""
    shutil.copytree(REAL_CONFIGS, dst)
    _unset_deploy_target(dst / "pipeline.yaml")
    shutil.copy2(BOX001_RIG, dst / "rig.yaml")

BOARD = {
    "name": "test-board", "dictionary": "DICT_5X5_100", "squares_x": 12, "squares_y": 9,
    "square_length_mm": 30.0, "marker_length_mm": 22.5, "legacy_pattern": False, "thickness_mm": 2.4,
}
# 單元測試用的合成場景（M6a 第 0.3 項：單元測試不依賴實際場景 box_001.yaml 的內容；實際設定檔另由 test_config 檢查合法）
SCENE = "unit_scene"
UNIT_SCENE = {
    "name": SCENE, "type": "object", "profile": "object", "description": "單元測試用的合成場景",
    "align": {"mode": "charuco", "origin": "board_center"},
    "crop": {"min": [-0.40, -0.03, -0.40], "max": [0.40, 0.40, 0.40]},
    "measured": {"object_dims_mm": [210, 140, 105]},
    "params_override": {                        # 和 params.yaml 預設不同的值（測試會檢查覆寫有合併）
        "sfm": {"use_rig": False},
        "train": {"psnr_min": 28.0, "max_minutes": 20},
        "cleanup": {"max_scale_m": 0.05},
    },                                          # evaluate.table_y_m 不覆寫：由 BOARD 的 thickness_mm 推得 −0.0024
    "viewer": {"camera_up": [0, 1, 0], "position": [0.45, 0.35, 0.45], "look_at": [0.0, 0.02, 0.0]},
}
RIG = {
    "profiles": {
        "object": {
            "image_size": [2048, 1536],
            "calibrated": "2026-01-01T00:00:00",          # 額外欄位：rig.yaml 允許
            "cameras": {
                0: {"model": "FULL_OPENCV", "params": [2000.0, 2000.0, 1024.0, 768.0, *([0.0] * 8)],
                    "image_size": [2048, 1536],
                    "cam_from_rig": {"R": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "t": [0, 0, 0]}},
            },
        }
    }
}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_ROOT, raising=False)
    monkeypatch.delenv(ENV_WORKSPACE, raising=False)


@pytest.fixture
def project(tmp_path: Path) -> ProjectPaths:
    root = tmp_path / "proj"
    cdir = root / "configs"
    (cdir / "scenes").mkdir(parents=True)
    for name in ("pipeline.yaml", "params.yaml"):
        shutil.copy(REAL_CONFIGS / name, cdir / name)
    _unset_deploy_target(cdir / "pipeline.yaml")
    for p in (REAL_CONFIGS / "scenes").glob("_template*.yaml"):     # 範本照實際的複製；場景只有合成的 SCENE
        shutil.copy(p, cdir / "scenes" / p.name)
    write_yaml(cdir / "scenes" / f"{SCENE}.yaml", UNIT_SCENE)
    (cdir / "board.yaml").write_text(yaml.safe_dump(BOARD), encoding="utf-8")
    (cdir / "rig.yaml").write_text(yaml.safe_dump(RIG), encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\nname = 'test'\n", encoding="utf-8")
    return ProjectPaths.discover(root, root / "workspace")


def write_yaml(path: Path, data: object) -> None:
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def read_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def make_old_run(sdir: Path, name: str, passed: bool | None = True, error: str | None = None) -> Path:
    """原資料夾格式的 run（沒有 manifest.json；checks.json 決定狀態）。passed=None 表示沒有 checks.json。"""
    run = sdir / name
    run.mkdir(parents=True)
    if passed is not None:
        checks: dict = {"passed": passed, "checks": []}
        if error is not None:
            checks["error"] = error
        (run / "checks.json").write_text(json.dumps(checks), encoding="utf-8")
    (run / "stats.json").write_text(json.dumps({"input_run": "run_x"}), encoding="utf-8")
    return run


@pytest.fixture
def fake_output(tmp_path: Path) -> Path:
    """原資料夾 output/：10_train 有兩個 run（latest = 第二個）、12_cleanup 一個、14_export 沒有 latest。"""
    out = tmp_path / "orig_output"
    tr = out / "10_train" / SCENE
    make_old_run(tr, "run_20261212_080000", passed=False)
    make_old_run(tr, "run_20261212_092212", passed=True)
    (tr / "latest.txt").write_text("run_20261212_092212\n", encoding="utf-8")
    cl = out / "12_cleanup" / SCENE
    make_old_run(cl, "run_20261212_110637", passed=True)
    (cl / "latest.txt").write_text("run_20261212_110637\n", encoding="utf-8")
    make_old_run(out / "14_export" / SCENE, "run_20261212_111303", passed=None)
    make_old_run(out / "10_train" / "other_scene", "run_20261212_000000")
    return out


# ---------------------------------------------------------------- 假的 COLMAP（M2）
# 本專題 sfm、dense 用到的全部 COLMAP 參數名稱（configs/pipeline.yaml 的預設與各設定組）
COLMAP_OPTIONS = [
    "database_path", "image_path", "image_list_path", "output_path", "input_path", "output_type",
    "ImageReader.single_camera", "ImageReader.camera_model", "ImageReader.camera_params",
    "FeatureExtraction.use_gpu", "SiftExtraction.max_num_features", "SiftExtraction.estimate_affine_shape",
    "SiftExtraction.domain_size_pooling", "FeatureMatching.use_gpu", "FeatureMatching.guided_matching",
    "match_list_path", "match_type", "VocabTreeMatching.vocab_tree_path", "rig_config_path",
    "Mapper.ba_use_gpu", "Mapper.ba_refine_focal_length", "Mapper.ba_refine_principal_point",
    "Mapper.ba_refine_extra_params", "Mapper.max_extra_param", "Mapper.ba_refine_sensor_from_rig",
    "GlobalMapper.gp_use_gpu", "GlobalMapper.ba_ceres_use_gpu", "GlobalMapper.ba_refine_focal_length",
    "GlobalMapper.ba_refine_principal_point", "GlobalMapper.ba_refine_extra_params",
    "GlobalMapper.refine_sensor_from_rig",
    # M3：dense（image_undistorter 的參數同上；patch_match_stereo、stereo_fusion、poisson / delaunay_mesher）
    "workspace_path", "workspace_format", "input_type", "PatchMatchStereo.geom_consistency",
    "PatchMatchStereo.max_image_size", "PatchMatchStereo.gpu_index",
]
FAKE_COLMAP_SCRIPT = """#!{python}
# 測試用的假 COLMAP：`colmap <指令> -h` 印出版本與 options.txt 中的參數名稱；其他呼叫一律失敗（結束碼 1）
import sys
from pathlib import Path
if len(sys.argv) >= 3 and sys.argv[2] == "-h":
    print("I20261212 00:00:00.000000 1 option_manager.cc:1319] COLMAP 4.2.1 (fake for tests)")
    for name in (Path(__file__).parent / "options.txt").read_text().split():
        print(f"  --{{name}} arg")
    sys.exit(0)
print("fake colmap: 測試中不執行處理", file=sys.stderr)
sys.exit(1)
"""


@pytest.fixture
def fake_colmap(tmp_path: Path) -> Path:
    """假的 COLMAP 執行檔（Python 腳本）；同資料夾的 options.txt 是 -h 會列出的參數名稱，測試可以改寫。"""
    d = tmp_path / "fake_colmap"
    d.mkdir()
    exe = d / "colmap"
    exe.write_text(FAKE_COLMAP_SCRIPT.format(python=sys.executable), encoding="utf-8")
    exe.chmod(0o755)
    (d / "options.txt").write_text("\n".join(COLMAP_OPTIONS) + "\n", encoding="utf-8")
    return exe


# ---------------------------------------------------------------- GPU / parity（M1 起）
@pytest.fixture(scope="session")
def cuda() -> None:
    """需要 CUDA GPU 的測試：沒有 torch 或沒有 GPU 時跳過（跳過原因會列在 pytest -ra 的摘要）。"""
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("torch.cuda.is_available() = False：沒有可用的 CUDA GPU")


ENV_PARITY_OUTPUT = "GS3D_PARITY_OUTPUT"
DEFAULT_PARITY_OUTPUT = REPO_ROOT.parent / "1159999_期末專題" / "output"

# 對照用的原資料夾 box_001 run（PLAN.md 第 6 節的驗收基準；只讀）
PARITY_RUNS = {
    "ingest": "06_ingest/box_001/run_20261203_042337",          # M2
    "preprocess": "07_preprocess/box_001/run_20261203_042856",  # M2
    "sfm": "08_sfm/box_001/run_20261203_084228",                # M2（align 的上游）
    "align": "09_align/box_001/run_20261203_085708",
    "train": "10_train/box_001/run_20261212_092212",
    "cleanup": "12_cleanup/box_001/run_20261212_110637",
    "evaluate": "11_eval/box_001/run_20261212_111256",
    "export": "14_export/box_001/run_20261212_111303",
    "dense_ws": "11_dense/box_001/run_20261212_061123",         # M3：COLMAP 工作區（dense/），--reuse-dense 沿用
    "dense": "11_dense/box_001/run_20261212_111318",            # M3：沿用上面工作區的分析結果
}


@pytest.fixture(scope="session")
def parity_output() -> Path:
    """原資料夾的 output/（可用環境變數 GS3D_PARITY_OUTPUT 指定）。不存在或缺少對照 run 時跳過。

    測試只讀取這裡的檔案，輸出一律寫到 tmp_path。
    """
    out = Path(os.environ.get(ENV_PARITY_OUTPUT) or DEFAULT_PARITY_OUTPUT)
    missing = [r for r in PARITY_RUNS.values() if not (out / r).is_dir()]
    if missing:
        pytest.skip(f"找不到原資料夾的對照 run（{out}）：{missing}")
    return out
