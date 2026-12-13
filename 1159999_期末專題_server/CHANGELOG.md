# 修改紀錄

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依語意化版本。

## [未發布]

### 新增（M3：後段步驟，2026-12-13，驗收通過：308 單元、17 parity、12 gpu 測試；工作區 train → export 全部完成）
- 步驟：`gs3d run train | cleanup | evaluate | export | dense`，移植自原資料夾 S10、S12、S11、S14、S11/dense，
  檢查、門檻、CSV 欄位、stats 鍵不變。說明在 `docs/steps/<步驟>.md`。
- `adapters/gsplat.py`：組 gsplat 訓練指令（`TrainPlan`，不執行就能比對）、`simple_trainer.py --help` 參數名稱檢查（新增）、
  訓練記錄解析、輸出檔位置、checkpoint 轉 PLY、縮小影像。
- `adapters/colmap.py` 加 `DenseCommands`（稠密重建的指令）。
- `core/gpu.py`：GPU 資訊；`core/plots.py` 加 train / cleanup / export / dense 的檢查圖；`core/pointcloud.py` 加距離統計。
- `steps/_runs.py`：讀 run 資料夾的共用小工具（板子外框、測試視角、渲染模式）。
- `ctx.upstream(step, ref=…)`：指定某一步的某個 run；`--dry-run` 支援 train、dense。
- 訓練與稠密重建的進度寫到 status.json。
- `web/index.html`：自原資料夾原樣複製。
- 測試：
  - `tests/unit/test_adapters_gsplat.py`：各設定組的指令（bilagrid_aa 與原版排列相同）、`--help` 比對、記錄解析、
    輸出檔位置、checkpoint 轉 PLY、縮小影像。
  - `tests/unit/test_adapters_colmap.py` 加 `DenseCommands` 與稠密重建的進度行。
  - `tests/unit/test_steps_back.py`：
    - 假的 `simple_trainer.py`（環境變數 `GS3D_FAKE_GSPLAT`）端對端執行 train，包含 dry-run、參數不符、沒有 GPU、訓練失敗、
      只有 checkpoint 等情況。
    - 合成資料上的 cleanup、evaluate、export、dense（`--reuse-dense` 與 `--dry-run`）；GPU 部分以 monkeypatch 關掉。
  - `tests/parity/test_parity_back.py`：與原資料夾 box_001 對照。
    - train：指令與原版 stats.json 的 `command` 逐字相同，且通過 gsplat `--help`。
    - cleanup（gpu）：cleaned.ply 位元組相同，PSNR 差 < 0.001 dB。
    - evaluate：metrics / stats / summary.md 相同，components.csv 位元組相同。
    - export（gpu）：.splat 與 site/ 位元組相同。
    - dense：`--reuse-dense` 的裁切點雲與網格位元組相同。
  - conftest 的 `PARITY_RUNS` 加 dense 的兩個 run；假 COLMAP 加稠密重建的參數。
- `gs3d run <步驟> --dry-run` 不支援的步驟，錯誤訊息列出支援的步驟（sfm、train、dense）。

### 新增（M2：前段步驟，2026-12-12，驗收通過：269 單元、11 parity 測試；工作區 sfm 0.803 px、align 通過門檻）
- 步驟：`gs3d run ingest | preprocess | sfm | align`，移植自原資料夾 S6–S9，檢查、門檻、CSV 欄位、stats 鍵不變。
  說明在 `docs/steps/<步驟>.md`。
- `adapters/colmap.py`：組 COLMAP 指令（`SfmCommands.planned()`，不執行就能比對）、`-h` 參數名稱檢查、mapper 記錄的 GPU 判斷。
- `core/`：
  - `capture`：session 檔案檢查、清晰度量測；
  - `colmap_db`：讀 COLMAP 資料庫；
  - `rig`：外參一致性、sequential 配對清單；
  - `alignment`：角點三角化、模型轉換；
  - `plots` 加縮圖總覽、相機軌跡圖、對齊檢查圖。
- `runtime/`：
  - `io` 加 `save_csv` / `load_csv` / `link_or_copy`；
  - `run` 加 `recorded_path`：stats.json 中的路徑，匯入的 run 以原資料夾為基準。
- `gs3d run <步驟> --dry-run`：只組指令、檢查參數名稱，不執行、不更新 latest，狀態 `dry_run`。目前只有 sfm 支援。
- 測試：
  - `tests/unit/test_core_capture.py`、`test_core_colmap_db_rig.py`、`test_core_alignment.py`、`test_adapters_colmap.py`。
  - `tests/unit/test_steps_front.py`：合成 session（10 組 × 2 台相機）端對端執行
    ingest → preprocess → sfm --dry-run，以及合成 sfm run 上的 align（`align.mode: none`）。
  - 假的 COLMAP（conftest 的 `fake_colmap`，只回應 `-h`）。
  - `tests/parity/test_parity_front.py`：與原資料夾 box_001 的 S6–S9 結果對照
    （CSV 逐位元組、stats.json、COLMAP 指令與原版 run.log 逐字、align 的模型檔）。
  - 既有測試補上 `save_csv` / `load_csv` / `link_or_copy`、`recorded_path`、`ws_rel`、dry-run 狀態。

### 新增（M1：核心模組，2026-12-12，驗收通過：214 單元、12 gpu、7 parity 測試）
- `core/`：自原資料夾 `common/core/` 移植，數值運算不變（對照表見 PLAN.md 第 5.1 節、docs/migration.md）。
  - `geometry`、`charuco`、`gs_ply`、`knn`、`measure`、`pointcloud`、`plots`、`views`：同名模組。
  - `colmap_model`（原 `colmap_txt`）：新增 `read_model_bin`，讀 COLMAP 二進位模型。
  - `render`（原 `gs_render`）：`render_mode_of(s10_run)` 改成純函式 `render_mode_from(stats, cfg_yml_text)`。
  - `splat`：原本在 `S14/export.py` 的 .splat 轉換，另加 `read_splat` / `write_splat`。
  - `images`：原本在 `io_utils.py` 的 `imread` / `imwrite`。
  - 讀 run 資料夾的部分（`test_views(s9_run)`、`board_outline_of_run`、`render_mode_of`）拆出純函式，讀檔留到 M3 的步驟。
- 測試：
  - `tests/unit/test_core_*.py`（CPU、合成資料）。
  - `tests/gpu/`（`pytest -m gpu`）：GPU kNN / 最近點 = 暴力法、單顆高斯渲染位置、點投影。
  - `tests/parity/`（`pytest -m parity`）：讀原資料夾 box_001 的結果（只讀），PLY、.splat 位元組相同，物體量測、模型、測試視角、渲染 PSNR 相同。
    路徑可用環境變數 `GS3D_PARITY_OUTPUT` 指定，找不到時跳過。
- pyproject：mypy 把 `imageio_ffmpeg`、`tensorly` 也視為 Any（`follow_imports = "skip"`）。

### 新增（M0：專案骨架，2026-12-12）
- 專案結構：`pyproject.toml`（src layout，CLI `gs3d`）、README、CLAUDE.md、CONTRIBUTING、NOTICE、docs/。
- `config/`：
  - pydantic schema 驗證 pipeline / params / board / rig / 場景設定。
  - 合併場景覆寫與 `--set` 後再驗證。
  - 記錄每個設定檔的 SHA-256 與合併後的雜湊。
- `runtime/`：
  - 工作區與專案路徑；步驟與輸出資料夾編號（沿用原資料夾）。
  - run 資料夾、`latest.txt`、原子寫入。
  - `manifest.json`、`status.json`、`events.jsonl`。
  - 品質檢查、例外與結束碼、子行程執行。
  - `StepContext`：取代原資料夾的 `common/core/step.py`。
- CLI：`gs3d --version`、`doctor`、`config check [--all] / show`、`runs list / import`、`run`（M2 起有步驟）。
  - 參數錯誤的結束碼為 1（argparse 預設 2，會和「未達門檻」混淆）。
- `steps/base.py`：步驟介面 `StepDef`（`run(ctx, cfg, args) -> stats`）與 `execute_step`；註冊表目前是空的。
- 設定檔：`configs/` 的數值同原資料夾（2026-12-12），結構差異見 docs/migration.md。
  - pipeline.yaml、params.yaml 的鍵在 schema 中都是必填，數值只放在 yaml 一處。
- 測試（`tests/unit/`）：檔案讀寫、run 管理與匯入、設定驗證（含錯誤訊息）、StepContext、子行程、CLI、步驟清單與路徑、分層檢查。
- `scripts/check.sh`：ruff lint、mypy、pytest（不含 gpu / parity）。

- `configs/rig.yaml`、`configs/board.yaml`：自原資料夾複製（2026-12-12）。

### 修正（M0 驗收時發現）
- 原子寫入的檔案權限：`tempfile.mkstemp` 固定建立 0600，改名後其他帳號讀不到；改為與 `open()` 相同（0666 去掉 umask）。
- 測試中 `pytest.raises(match=…)` 的字串改為跳脫寫法（ruff RUF043）。

### 與計劃書不同之處（M0 實作時決定，2026-12-12 使用者同意；見 PLAN.md 開頭）
- 分層順序 `core → runtime → config → adapters → steps → pipeline → diagnostics → cli`。
- 不使用 `ruff format`（保留對齊的行內註解）。
- 沒有 `CheckFailed` 例外（未達門檻由 `ctx.check()` 記錄）。
