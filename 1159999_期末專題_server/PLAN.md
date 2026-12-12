# 計劃書：伺服器端程式獨立為 `1159999_期末專題_server`

> 狀態：**使用者同意（2026-12-12）。M0、M1（核心模組）、M2（前段步驟）驗收通過**，細節見第 5.1、5.2 節。下一步 M3（後段步驟），開始前先提計劃。
> - M2 驗收（2026-12-12，使用者執行），輸出在 `workspace/m2_*.log`：
>   - `bash scripts/check.sh`：第一次 ruff 3 項（`itertools.pairwise`、`Path.samefile`）與 mypy 12 項
>     （preprocess 的變數 `g` 先後存 dict 與字串、align 的 `det_rows` 型別）未過，修正（只改寫法與型別註記，數值不變）後全過：
>     ruff、mypy（45 個檔案）通過，269 個單元測試通過。
>   - `pytest -m parity`：11 個通過（新增 4 個：ingest / preprocess 的 CSV 位元組相同、sfm 指令與原版 run.log 逐字相同、
>     align 的 stats / alignment.json / 模型檔與原版相同）。
>   - 工作區實際執行：ingest（複製 182 個檔案，全部檢查通過）→ preprocess（60/60 組）→ sfm --dry-run（7 個指令）→
>     sfm（120/120、1 個模型、0.803 px，原版 0.804；SIFT 與配對用 GPU，BA 因 Ceres 沒有 cuDSS 改用 CPU）→
>     align（88 角點、s = 0.154551、RMS 0.056 mm、相機間距誤差 0.89%，全部通過門檻）。
>   - `find ../1159999_期末專題 -newer workspace/m2_start.stamp`：沒有結果（原資料夾沒有被寫入）。
> - M1 驗收（2026-12-12，使用者授權 Claude 執行該次驗收指令），輸出在 `workspace/m1_*.log`：
>   - `bash scripts/check.sh`：ruff、mypy（36 個檔案）通過，214 個單元測試通過。
>     第一次執行時 ruff 4 項（變數名 `S` 被當成常數的 SIM300、多餘的 `int(len(...))`）與 mypy 3 項（`read_ply_any` 同一變數放不同型別的陣列）未過，
>     修正（只改名稱與型別註記，數值不變）後全過。
>   - `pytest -m gpu`：12 個通過（GPU kNN / 最近點 = 暴力法、單顆高斯渲染位置、點投影、渲染 PSNR）。
>   - `pytest -m parity`：7 個通過（cleaned.ply、.splat 位元組相同；物體量測、模型、測試視角、渲染模式、PSNR 與原版相同）。原資料夾的 output 沒有被寫入。
> - 驗收指令由 Claude 執行（使用者 2026-12-12 授權執行 M0 的驗收指令；一般情況仍由使用者執行），輸出在 `workspace/m0_*.log`：
>   - 安裝成功（numpy 維持 1.26.4）；`gs3d doctor` 全部 OK（RTX PRO 5000、CUDA 12.8、gsplat 1.5.3、COLMAP、ffmpeg）。
>   - `bash scripts/check.sh`：ruff、mypy 通過，107 個單元測試通過。
>   - `gs3d config check --all` 通過；`--set params.cleanup.max_scale_m=-1` 報出鍵路徑與來源檔案，結束碼 1。
>   - `gs3d runs import`：原資料夾 box_001 的 71 個 run 以符號連結匯入，各步驟 latest 與原資料夾相同；原資料夾沒有被寫入。
>
> M0 實作時與本計劃的差異（2026-12-12，**使用者同意**）：
> - 分層順序定為 `core → runtime → config → adapters → steps → pipeline → diagnostics → cli`：config 需要 runtime 的例外與檔案讀寫，
>   所以 runtime 在 config 之下；StepContext 收到的設定是 dict，不 import config。
> - 不使用 `ruff format`（只用 ruff lint）：自動格式化會把對齊的行內中文註解改成單一空格，影響可讀性。
> - 沒有 `CheckFailed` 例外：未達門檻不是例外，由 `ctx.check()` 記錄、`ctx.finish()` 回傳結束碼 2（同原資料夾）。
> - 設定錯誤訊息指出**鍵的路徑與來源檔案**（YAML 行號 pydantic 無法取得）。
> - CLI 的參數錯誤結束碼為 1（argparse 預設 2，會和「未達門檻」混淆）。
>
> 第 7 節的決定：
> 1. 套件名稱固定為 `gs3d_pipeline`（CLI `gs3d`）；
> 2–4. 使用者沒有提出異議，採用建議值：工作區 `workspace/`、rig.yaml / board.yaml 複製到 `configs/`、gs3d 環境安裝 pydantic / pytest / ruff / mypy；
> 5. Pi 端錄影模式另開 `1159999_期末專題_pi/`（M6 時做）；
> 6. 原資料夾的文件不改，直接在本資料夾寫新的 README.md、CLAUDE.md。
> 另：2026-12-12 使用者授權 Claude 處理 git。倉庫根目錄 `.gitignore` 改為白名單（只上傳程式碼、文件、設定檔），
> 所有程式產出（含 ply）不再上傳，原本已追蹤的 output 已從 git 移除（本機保留），已 push（d97657b）。
> M0 驗收後（同日）使用者收回 git 授權：「接下來不要再處理git，除非我授權」。最後一次 Claude 的 commit 是 5dd12d9。
> 來由（2026-12-12 使用者）：「將 server 端的程式碼分離出來，放到 ./1159999_期末專題_server；請按正規的開發規範撰寫與維護程式碼，
> 可以參考原資料夾的程式，原資料夾的程式碼與大框架就不改了」。

---

## 0. 背景與範圍

- 原資料夾 `../1159999_期末專題/` 的 REFACTOR_PLAN P1 已完成並驗證（2026-12-12）。在相同輸入下，S12、S11、S14、dense、train_sweep 的數值都和 P1 之前相同。
  - 這份結果是本專案的**驗收基準**，見第 6 節。
- **移過來的部分**（只限伺服器端）：
  - S6–S14 與 S11/dense.py
  - tools/ 的兩個實驗工具
  - common/core/
  - web/ 檢視器
  - config/ 中伺服器用到的設定
- **留在原資料夾的部分**：
  - Pi 端程式：S1–S5、common/pi_common.py、common/pi_calib.py
  - config/pi.yaml
  - 標定流程
- 原 REFACTOR_PLAN 的 **P3（前端準備）與 P2（錄影 / 大資料集）改在本專案實作**。原資料夾不再加新功能。

## 1. 原則

1. **原資料夾不改**。
   - 它的程式碼與框架凍結，只作為參考與對照基準。
   - 本專案不 import 原資料夾的程式（不共用 `sys.path`）。需要的邏輯一律移植到本專案，並標明出處。
   - 原資料夾的輸出（`output/`）只讀取，不寫入。
2. **先移植、驗收相同，再擴充**。
   - 每個步驟先做到「與原版在同一輸入下數值相同」（parity），通過後才加新功能。
   - COLMAP 與 gsplat 訓練每次執行結果會略有不同，驗收方式見第 6 節。
3. **門檻與檢查的定義不變**。要改時先問使用者（沿用原資料夾的規則）。
4. **所有程式由使用者執行**。
   - Claude 只能執行唯讀指令（ls、cd、cat、grep 等）。
   - 安裝套件、執行測試、執行步驟都由使用者進行。Claude 提供指令與預期結果，執行後自己讀輸出檔確認。
5. **文件先行**：每個階段先更新本計劃書與相關 .md，再寫程式。**一次一個階段**，使用者驗證後才做下一個。

## 2. 開發規範（M0 時寫成 `CONTRIBUTING.md`）

| 項目 | 規範 |
|------|------|
| 專案結構 | src layout（`src/<套件>/`）+ `pyproject.toml`（PEP 621），以 `pip install -e .` 安裝。CLI 為 `pyproject` 的 entry point，不再以 `sys.path.insert` 執行腳本 |
| 分層與依賴方向 | `core`（純計算，不碰 run 資料夾、不呼叫子行程）→ `runtime`（run 資料夾、事件、子行程）→ `config`（設定）→ `adapters`（COLMAP / gsplat / ffmpeg 等外部工具）→ `steps`（各步驟）→ `pipeline`（流程）→ `cli` / `api`。下層不能 import 上層，以測試檢查（`tests/unit/test_layering.py`） |
| 型別 | 所有函式都寫型別註記；`core`、`config`、`runtime` 以 mypy 檢查（`disallow_untyped_defs`） |
| 風格 | ruff lint（行長 120，中文字以 2 格計）；不使用 ruff format（保留對齊的行內註解）。識別字用英文；註解、log、使用者訊息用繁體中文（沿用原規則） |
| 錯誤處理 | 自訂例外階層：`ConfigError`、`InputError`、`ExternalToolError`、`RunStateError`。CLI 統一轉成結束碼：0 通過、2 未過門檻、1 執行錯誤（含參數錯誤）、130 使用者中斷。未達門檻不是例外。函式庫內不呼叫 `sys.exit` |
| 日誌 | 函式庫只用 `logging`，不用 `print`。每個 run 有以下三種輸出：<br>• `run.log`：給人看<br>• `events.jsonl`：給前端與程式讀；每行一個事件，記錄階段開始 / 結束、進度、檢查結果<br>• `status.json`：目前狀態，原子寫入 |
| 設定 | 仍用 YAML，但以 pydantic 2 的 schema 驗證。<br>• 未知的鍵、型別錯誤在執行前就報錯，並指出鍵的路徑與來源檔案<br>• `--set` 覆寫也要通過驗證<br>• 每個 run 存 `config_used.yaml` 與設定的雜湊值 |
| 資料契約 | 每個 run 資料夾都有 `manifest.json`，內容包括：<br>• schema 版本、步驟、場景、上游 run<br>• 程式版本與 git commit、外部工具版本<br>• 設定雜湊、開始 / 結束時間<br>另有 `stats.json`、`checks.json`、`timing.json`。欄位寫在 `docs/data_contracts.md`。<br>**第 1 版與原資料夾的欄位相容**，所以原資料夾的 run 可以直接當輸入（見第 4 節「匯入」） |
| 檔案寫入 | JSON / YAML 一律先寫暫存檔再改名（原子寫入），中斷時不會留下寫一半的檔案。外部指令以 list 傳入，不用 `shell=True`。路徑用 `pathlib`，不寫死家目錄 |
| 測試 | 用 pytest：<br>• `tests/unit/`：合成資料、只用 CPU、幾秒內跑完<br>• `@pytest.mark.gpu`：需要 GPU<br>• `@pytest.mark.parity`：需要原資料夾的 box_001 輸出，比對數值<br>• `scripts/check.sh`：一次執行 ruff、mypy、pytest（不含 parity） |
| 程式來源 | 沿用原規則：<br>• 每個模組的 docstring 都有「程式來源」①②③<br>• 引用的段落加 `# [引用]`<br>• 移植自原資料夾的模組另註明原檔名<br>• 第三方套件與方法的總表放在 `NOTICE.md`（名稱、版本、授權、用途） |
| 版本 | 語意化版本 `0.x.y`，修改紀錄寫在 `CHANGELOG.md`（Keep a Changelog 格式）。git 由使用者處理；Claude 只在使用者當次授權時操作（commit 訊息「民國年月日 說明」，不 force push） |
| 依賴 | 執行用：沿用 gs3d 環境既有的 numpy、scipy、opencv、torch、gsplat、PyYAML，另加 **pydantic 2**。<br>開發用：pytest、ruff、mypy。<br>新增任何依賴前先寫進本表並問使用者 |

## 3. 目錄結構（預定）

```
1159999_期末專題_server/
├── PLAN.md                本計劃書（各階段狀態）
├── README.md              安裝、執行、各步驟說明的入口
├── CLAUDE.md              給 Claude 的規則（自原資料夾的規則精簡而來）
├── CONTRIBUTING.md        開發規範（第 2 節）
├── CHANGELOG.md、NOTICE.md
├── pyproject.toml         套件、依賴、ruff / mypy / pytest 設定
├── .gitignore             workspace/、__pycache__、*.egg-info …
├── configs/
│   ├── pipeline.yaml      外部工具路徑與指令樣板、設定組（presets）
│   ├── params.yaml        各步驟參數與門檻（數值同原資料夾）
│   ├── board.yaml、rig.yaml（自原資料夾複製，記錄來源與 SHA-256）
│   └── scenes/            box_001.yaml、_template_tabletop.yaml
├── src/gs3d_pipeline/     （套件名稱 2026-12-12 使用者決定）
│   ├── cli.py             指令：gs3d run <步驟>、gs3d pipeline、gs3d config check、gs3d runs list / import、gs3d catalog
│   ├── diagnostics.py     gs3d doctor（環境檢查）
│   ├── config/            schema.py（pydantic）、loader.py（載入、合併場景覆寫、--set）
│   ├── runtime/           paths、layout（步驟清單）、io（原子寫入）、run（run 資料夾、latest、匯入）、manifest、events、
│   │                      checks、logs、commands（子行程）、errors、context（StepContext）
│   ├── core/              geometry、colmap_model（TXT / BIN 讀寫）、gs_ply、splat、knn、views、measure、pointcloud、charuco、images、plots
│   ├── adapters/          colmap.py（指令、-h 參數檢查、GPU 退回 CPU）、gsplat.py（simple_trainer 指令、輸出解析）、ffmpeg.py（M6）
│   ├── steps/             base.py（StepDef、execute_step）、ingest、preprocess、sfm、align、train、cleanup、evaluate、dense、export
│   │                      （每個步驟一個 StepDef，介面相同：run(ctx, cfg, args) -> stats）
│   ├── pipeline/          registry.py（步驟清單與相依）、runner.py（依序執行、從中間開始、未過門檻即停止）
│   └── api/               （M4，選用）唯讀查詢 + 送出工作的 HTTP 介面
├── tools/                 實驗工具：sfm_sweep.py、train_sweep.py（不屬於正式流程）
├── web/                   網頁檢視器（index.html，自原資料夾複製）與 assets/
├── tests/                 unit/、gpu/、parity/、conftest.py（合成資料的 fixture）
├── scripts/               check.sh（靜態檢查與測試）
├── docs/                  architecture.md、data_contracts.md、steps/<步驟>.md、migration.md（原檔 → 新模組對照）
└── workspace/             （不上傳）data/raw/<scene>/、runs/<NN_step>/<scene>/run_*/
```

## 4. 與原資料夾的對應

| 原資料夾 | 本專案 | 備註 |
|----------|--------|------|
| `common/core/step.py`、`io_utils.py` | `runtime/`、`config/`、`cli.py` | 拆成 run 管理、設定、日誌 / 事件、CLI 四部分 |
| `common/core/geometry.py`、`colmap_txt.py`、`charuco.py`、`gs_ply.py`、`knn.py`、`views.py`、`measure.py`、`pointcloud.py`、`plots.py` | `core/` | 純計算部分照原樣移植，並補單元測試 |
| `common/core/gs_render.py` | `core/render.py` | 需要 GPU；測試標 `gpu` |
| `common/core/colmap_cli.py` + S8 / dense 中組 COLMAP 指令的部分 | `adapters/colmap.py` | 統一處理 `-h` 檢查與 GPU 失敗時改用 CPU |
| S10 組 gsplat 指令與解析輸出的部分 | `adapters/gsplat.py` | |
| `S6/ingest.py` … `S14/export.py`、`S11/dense.py` | `steps/*.py` | 流程邏輯移植，輸出格式相容 |
| `tools/sfm_sweep.py`、`tools/train_sweep.py` | `tools/` | 改用套件的 API，不再以子行程呼叫腳本路徑 |
| `web/index.html` | `web/index.html` | 原樣複製 |
| （沒有） | `pipeline/`、`api/`、`gs3d catalog`、`status.json` / `events.jsonl` | 原 REFACTOR_PLAN P3 |

**匯入原資料夾的 run**：`gs3d runs import --from ../1159999_期末專題/output --scene box_001 --step train --run run_20261212_092212`
- 做法：在 `workspace/runs/` 建立指向原 run 的**符號連結**，並記錄為「匯入、唯讀」。程式寫入時若遇到匯入的 run 會直接報錯。
- 用途：驗收時讓新的步驟讀原版的上游結果（例：用原版的 S10 模型跑新的 cleanup），逐步比對。

## 5. 階段（一次一個，使用者驗證後才做下一個）

| 階段 | 內容 | 使用者驗收 |
|------|------|-----------|
| **M0 骨架** | • pyproject、CONTRIBUTING、CLAUDE.md、README、CHANGELOG、NOTICE、.gitignore<br>• `runtime/`：run 資料夾、latest、manifest、events / status、checks、例外與結束碼<br>• `config/`：schema 驗證，原資料夾現有的設定要全部通過<br>• `cli.py`：`--help`、`config check`、`runs list / import`<br>• `scripts/check.sh`<br>不含任何步驟邏輯 | • 安裝成功<br>• `scripts/check.sh` 全過<br>• `gs3d config check --scene box_001` 通過<br>• 故意寫錯的設定會報出清楚的錯誤<br>• 能匯入原版的 run |
| **M1 核心模組** | `core/` 全部移植並補單元測試：<br>• Umeyama 還原已知轉換<br>• 四元數往返<br>• COLMAP TXT ↔ BIN 往返<br>• PLY / .splat 往返<br>• GPU kNN = 暴力法<br>• 測試視角取法 = gsplat 規則<br>• 合成盒子的尺寸量測 | `pytest`（含 `-m gpu`）全過 |
| **M2 前段步驟** | ingest、preprocess、sfm、align | • ingest / preprocess：對 box_001 session 的輸出與原版**完全相同**（manifest、frames.csv）<br>• sfm：COLMAP 指令與原版相同（`--dry-run` 比對），執行結果 120/120 且重投影誤差與原版相差 ±0.01 px 內<br>• align：以匯入的原版 S8 run 為輸入，s、RMS、角點數**完全相同** |
| **M3 後段步驟** | train、cleanup、evaluate、export、dense | • train：gsplat 指令與原版相同（`--dry-run`），完整訓練一次，結果落在雜訊範圍內（整張 PSNR ±1 dB）<br>• cleanup / evaluate / export / dense：以匯入的原版上游 run 為輸入，數值**完全相同**（第 6 節的表） |
| **M4 流程與前端準備**（原 P3） | • `gs3d pipeline run --scene … [--from --to]`：依序執行，未過門檻即停止，可接續<br>• status.json / events.jsonl<br>• `gs3d catalog`：輸出場景、run、網頁模型清單的 JSON<br>• HTTP API 選用，是否要做由使用者決定 | 以 box_001 從 ingest 一路跑到 export；中途中斷後能接續 |
| **M5 實驗工具** | tools/sfm_sweep、train_sweep | train_sweep 以 `--resume` 重算原版 sweep 的比較，比較表相同 |
| **M6 錄影 / 大資料集**（原 P2） | • 影片匯入、時間窗挑清晰影格<br>• sequential + 迴路偵測配對<br>• 步數依影像數縮放、依時間段留出測試視角<br>• `crop: auto`、多物體量測<br>• 網頁格式 | 開始前先確認原 REFACTOR_PLAN §6 的待決事項；以第一份錄影資料驗收 |

M0–M3 期間原資料夾照常可用。M3 驗收完之後，box_001 改以本專案為主。

### 5.1 M1 細節（2026-12-12）

**原則**
- 計算的程式照原樣移植，數值運算的寫法不改，結果與原版完全相同。只補型別註記、改模組名稱。
- core 的界線（CONTRIBUTING 第 2 節）：
  - 可以讀寫呼叫端給定路徑的**檔案格式**：PLY、.splat、COLMAP 模型、影像。
  - 不知道 run 資料夾的結構（stats.json、latest、alignment.json），不讀設定檔，不呼叫子行程。
  - 原版中讀 run 資料夾的幾個函式，拆成「core 的純函式」與「步驟中讀檔」兩半。讀檔的一半在 M3 隨步驟移植。

**模組對照**

| 原資料夾 `common/core/` | 本專案 `core/` | 變更 |
|------|------|------|
| `geometry.py` | `geometry.py` | 無 |
| `charuco.py` | `charuco.py` | 無（板子設定仍以 dict 傳入；步驟傳 `cfg.board.model_dump()`） |
| `colmap_txt.py` | `colmap_model.py` | 新增 `read_model_bin`：讀 COLMAP 二進位模型。往返測試要用，之後也能直接讀 COLMAP 的原始輸出 |
| `gs_ply.py` | `gs_ply.py` | 無 |
| `S14/export.py` 的 .splat 部分 | `splat.py` | `SPLAT_DTYPE`、`unit_quats`、`to_splat`、`splat_to_gaussians` 原樣搬出，另加 `read_splat` / `write_splat` |
| `gs_render.py` | `render.py` | `GaussianRenderer`、`psnr` 無變更。`render_mode_of(s10_run)` 改成純函式 `render_mode_from(stats, cfg_yml_text)`，讀檔留給步驟 |
| `knn.py` | `knn.py` | 無（`log` 參數可省略，省略時用模組 logger） |
| `views.py` | `views.py` | `flat_name`、`TestView`、`pick_evenly` 無變更。`test_views(s9_run, n)` 拆出純函式 `select_test_views(model, image_dir, n)` |
| `measure.py` | `measure.py` | `draw_check` 改成回傳影像，由步驟寫檔 |
| `pointcloud.py` | `pointcloud.py` | 不再轉出 `nn_dist_gpu`，直接用 `core.knn` |
| `plots.py` | `plots.py` | `CAM_COLORS`、`board_outline_world` 無變更。`board_outline_of_run`（讀 alignment.json）在 M3 移到步驟 |
| `io_utils.py` 的 `imread` / `imwrite` | `images.py` | 無（支援中文路徑） |
| `colmap_cli.py` | — | M2 移到 `adapters/colmap.py` |

**測試**

| 類別 | 內容 |
|------|------|
| `tests/unit/`（CPU、合成資料） | <ul><li>四元數往返、四元數乘法 = 旋轉矩陣相乘</li><li>Umeyama 還原已知的 s、R、t（含反射修正）</li><li>DLT 三角化與 `transform_pose`：轉換後投影不變</li><li>COLMAP TXT 往返、TXT ↔ BIN 往返</li><li>PLY 往返（位元組相同）、.splat 往返與排序</li><li>測試視角取法 = gsplat 規則（攤平檔名排序、`i % n == 0`）</li><li>合成盒子的長寬高與方向、一般 PLY（ascii / binary）讀寫、網格裁切與取樣</li><li>ChArUco：合成板子影像偵測到全部 88 個角點</li></ul> |
| `tests/gpu/`（`-m gpu`） | <ul><li>GPU kNN、最近點 = 暴力法</li><li>單顆高斯渲染位置正確</li><li>點投影</li></ul> |
| `tests/parity/`（`-m parity`；讀 `../1159999_期末專題/output` 的 box_001 結果） | <ul><li>cleaned.ply 讀寫往返位元組相同</li><li>S12 cleaned.ply → .splat 與 S14 run_20261212_111303 的 box_001.splat **位元組相同**</li><li>S11 的物體量測（213.229 × 141.396 × 105.216 mm、81,338 顆）**數值相同**</li><li>S9 的 TXT 與 BIN 模型一致；測試視角 15 張</li><li>（另加 `gpu`）以 S10 模型渲染測試視角，平均 PSNR = S12 記錄的 22.5532 dB（差 < 0.001 dB）</li></ul> |

**驗收**：`bash scripts/check.sh` 全過，`pytest -m gpu`、`pytest -m parity` 全過。

**實作時的小差異**（不影響數值；2026-12-12 寫完時記錄）
- 型別註記要求下的寫法調整：`int(round(x))` 改成 `round(x)`（值相同）；lambda 改成內部函式；`Point3D.track` 註記為 `list[tuple[int, ...]]`。
- 錯誤處理：
  - `splat.py`：原本的 `assert SPLAT_DTYPE.itemsize == 32` 改成明確檢查（`python -O` 也會執行）。
  - `write_splat` 檢查陣列型別；`read_splat` 檢查檔案長度是 32 的倍數。
  - `pointcloud.write_ply_any` 收到非結構化陣列時丟出 `ValueError`（原本是 `TypeError`）。
- `knn.knn_mean_dist` 的 `log` 可省略，省略時用 logger `gs3d.core.knn`（core 不能 import runtime，直接寫名稱）。
- `views.TestView` 加 `__test__ = False`：名稱以 Test 開頭，避免 pytest 當成測試類別。
- parity 的物體量測容許 1e-9 的相對差：矩陣乘法的累加順序可能隨 BLAS 執行緒數改變最後一位。
  PLY、.splat 要求位元組相同；渲染 PSNR 容許 0.001 dB。

### 5.2 M2 細節（2026-12-12，**使用者同意**）

**原則**
- 同 M1：計算與判斷的程式照原樣移植，數值、檢查名稱、門檻、CSV 欄位與順序都不改。
- 分工：
  - 純計算與檔案格式放 `core/`。
  - COLMAP 指令的組成、`-h` 參數檢查、GPU→CPU 退回、記錄解析放 `adapters/colmap.py`。
  - 讀上游、寫輸出、登記檢查放 `steps/`。
- 輸出檔名、`stats.json` 的鍵沿用原版，M3 的步驟與原版匯入的 run 都能直接讀。

**模組對照**

| 原資料夾 | 本專案 | 內容 |
|------|------|------|
| `S6/ingest.py` 的 `sha256_file`、`check_jpeg_structure`、`analyze_image`、`read_sums`、`list_files` | `core/capture.py` | Pi session 檔案的檢查（SHA-256、JPEG 結構含 EOI 後的 0 填充、解碼、縮圖） |
| `S7/preprocess.py` 的 `measure` | `core/capture.py` | 清晰度（Laplacian 變異數）、平均亮度、過曝比例 |
| `S6` 的 `draw_contact_sheets`、`S7` 的 `draw_sheet`、`S8` 的 `draw_camera_path`、`S9` 的 `draw_check` | `core/plots.py` | 改成回傳影像，由步驟寫檔（同 M1 的 `measure.draw_check`） |
| `S8` 的 `db_names`、`db_keypoints`、`db_inlier_matches`、`db_feature_stats`、`PAIR_ID_FACTOR` | `core/colmap_db.py` | 讀 COLMAP database.db（sqlite3，只讀） |
| `S8` 的 `cam_from_ref`、`rot_angle_deg`、`dir_angle_deg`、`two_view_rig_check`、`model_rig_check`、`sequential_pairs` | `core/rig.py` | 外參一致性檢查與 sequential 配對清單 |
| `S9` 的 `intrinsics`、`triangulate_corner`、`transform_model` | `core/alignment.py` | 角點三角化（逐次剔除最差的觀測）、模型座標轉換 |
| `common/core/colmap_cli.py` + `S8` 的 `cmd()`、`fe_args`、`mapper_args`、`extra_for`、`MAPPER_COMMANDS`、`GPU_LOG_RE` 等 | `adapters/colmap.py` | 見下方 |
| `common/core/io_utils.py` 的 `save_csv`、`load_csv`、`link_or_copy` | `runtime/io.py` | 原樣移植（CSV 為 UTF-8 BOM，與原版位元組相同） |
| `S6/ingest.py`、`S7/preprocess.py`、`S8/sfm.py`、`S9/align.py` 的 `main` | `steps/ingest.py`、`preprocess.py`、`sfm.py`、`align.py` | 流程、檢查、stats；在 `steps/__init__.py` 註冊 |

**`adapters/colmap.py`**
- `Colmap(bin, extra_args)`：`cmd(sub, *args)` 組出 `[bin, sub, *args, *extra_args, "--log_target", "stderr"]`。
  `extra_args.matcher` 套用到所有配對指令，同原版 P1 修正後的行為。
- `check_plan(plan, logs_dir)`：對本次會用到的每個指令執行 `colmap <指令> -h`，比對 `--參數` 名稱，不符時附上相近的名稱。
  `-h` 的輸出寫到 `logs/help_<指令>.log`，同原版 `colmap_cli.py`。
- `SfmPlan`（純函式 `build_sfm_plan(...)`）：依設定組、配對方式、是否標定 / rig，組出 GPU 版與 CPU 版的每個指令。
  步驟只負責依序執行與 GPU 失敗時改跑 CPU 版。這樣指令可以不執行 COLMAP 就拿來測試與比對。
- `mapper_gpu_notes(log_text)`：從 mapper 記錄找 GPU / 退回 CPU 的訊息，決定 `gpu_used.mapper`，同原版。

**`--dry-run`**（sfm 先用；M3 的 train 也會用）
- `gs3d run sfm --scene box_001 --dry-run` 照常建立 run 資料夾。
  - 只做：讀上游、組指令、`colmap -h` 參數檢查。
  - 寫出 `commands.txt`：要執行的指令，一行一個。
  - 不執行特徵擷取等任何處理，**永遠不更新 latest.txt**，結束碼 0。manifest / status 的狀態記為 `dry_run`。
- 需要改 runtime（小改動）：
  - `RunOptions` 加 `dry_run`。
  - `gs3d run` 加共用參數 `--dry-run`；不支援的步驟會報錯，結束碼 1。
  - `StepDef` 加 `supports_dry_run`。
  - `ctx.finish()` 遇到 dry-run 時不更新 latest。

**上游路徑**
- 原版 stats.json 的路徑（例：ingest 的 `raw_dir: data/raw/box_001/...`）是相對於**原資料夾根目錄**。本專案的路徑則相對於**工作區**。
- 讀上游記錄的路徑時一律經由 `runtime` 的 `recorded_path(run_dir, rel)`：
  - 匯入的 run（符號連結）以原資料夾為基準；
  - 本專案的 run 以工作區為基準。
- 寫進 `docs/data_contracts.md`。
- 上游是匯入的 run 時，**不建立指向原資料夾檔案的硬連結**，一律複製，避免動到原資料夾檔案的連結數。
  受影響的是 align 的 `dataset/images/`，以及 preprocess 的 `images/`（上游為匯入的 ingest 時）。

**步驟的 CLI 參數**（沿用原版）
- `ingest --source <session 資料夾>`
- 其他三步沒有專用參數；sfm 加 `--dry-run`。

**測試**

| 類別 | 內容 |
|------|------|
| `tests/unit/`（合成資料） | <ul><li>`core/capture`：JPEG 結構（含 EOI 後 0 填充、截斷）、SHA256SUMS 讀取、清晰度量測。</li><li>`core/colmap_db`：以合成的 sqlite 資料庫讀出特徵點與匹配（含 pair_id 編碼、−0.5 位移）。</li><li>`core/rig`：已知外參的兩視幾何檢查、sequential 配對清單。</li><li>`core/alignment`：三角化剔除離群觀測；轉換後投影不變。</li><li>`adapters/colmap`：解析假的 `-h` 輸出；各種設定組合產生的指令；GPU 記錄解析。</li><li>步驟端到端（合成的 Pi session：小 JPEG + group.json + session.json）：ingest → preprocess 的輸出、檢查與 stats 鍵；sfm `--dry-run` 不執行 COLMAP（以假的 colmap 腳本回應 `-h`）。</li></ul> |
| `tests/parity/`（`-m parity`；只寫入 `tmp_path`） | <ul><li>**ingest**：以原資料夾 `data/box_001/20261202_175718` 為來源，工作區設在 `tmp_path`。manifest.csv、groups.csv 與原版 run_20261203_042337 **位元組相同**，stats 除了 `source` 與 `import` 之外相同。</li><li>**preprocess**：接上面的 ingest。frames.csv、groups.csv 與原版 run_20261203_042856 **位元組相同**，stats 除了 `input_run` 之外相同。</li><li>**sfm 指令**：以 box_001 設定與原版的路徑呼叫 `SfmCommands.planned()`（`adapters/colmap.py`）。每個指令逐字與原版 run_20261203_084228 的 run.log 中的 `$` 行相同（不執行 COLMAP）。</li><li>**align**：把原版 S8 run_20261203_084228 匯入 `tmp_path` 的工作區再執行 align。s、RMS、角點數**完全相同**，corners.csv、alignment.json 的轉換也相同。（實作時再加：stats.json 整份相同；detections.csv、sparse_aligned/、dataset/sparse/0/ 位元組相同。）</li></ul> |

**使用者驗收**（指令在寫完時提供）
1. `bash scripts/check.sh` 全過；`pytest -m parity` 全過，這一項就涵蓋了 ingest / preprocess / sfm 指令 / align 的比對。
2. 在工作區實際跑一次 `ingest → preprocess → sfm --dry-run → sfm → align`：
   - sfm 結果 120/120、1 個模型，重投影誤差與原版 0.8044 px 相差 ±0.01 px 內。
   - align 通過門檻。這裡的 align 以新的 sfm 為輸入，數值會因 COLMAP 的隨機性與原版略有不同，只看門檻。
3. 原資料夾沒有被寫入（`find ../1159999_期末專題 -newer <時間點檔案>` 沒有結果）。

**使用者的決定**（2026-12-12：「同意，請繼續撰寫」，三項都採用建議值）
1. 實際驗收的 ingest 用 `--set params.ingest.link_mode=copy`（32 MB）。
   這樣工作區的原始資料不和原資料夾的 `data/` 共用檔案，可以避免誤改。hardlink 也可以，原版 S6 本身就是硬連結。
2. `--dry-run` 仍建立 run 資料夾，保留指令與 `-h` 記錄；`gs3d runs list` 中顯示為 `dry_run`。
3. 要新增的文件：`docs/steps/{ingest,preprocess,sfm,align}.md`（CONTRIBUTING 第 7 節要求）。

## 6. 驗收基準（box_001，原資料夾 2026-12-12 的結果）

| 步驟 | 原版 run | 數值 |
|------|----------|------|
| S8 | run_20261203_084228 | 120/120、0.804 px、1 個模型 |
| S9 | run_20261203_085708 | 88/88 角點、s = 0.154189、角點殘差 RMS 0.058 mm、相機間距誤差 0.88% |
| S10 | run_20261212_092212（bilagrid_aa） | PSNR 22.55、SSIM 0.8964、LPIPS 0.1731、3,128,563 顆 |
| S12 | run_20261212_110637 | 1,429,768 顆；渲染一致性 22.55 = 22.55 dB；不透明區域 24.95 → 24.85 dB |
| S11 | run_20261212_111256 | 213.2 × 141.4 × 105.2 mm；誤差 1.54 / 1.00 / 0.21% |
| S14 | run_20261212_111303 | 45.8 MB；SH 損失 −0.48 dB；.splat vs .ply 不透明區域 31.91 dB |
| dense | run_20261212_111318（`table_y_m=0`） | 218.6 × 145.4 × 103.3 mm；板面 +0.54 mm；物體周圍 −2.37 mm、板子外圍 −2.35 mm |
| train_sweep | run_20261212_111742 | 物體區域（校正）26.34 / 26.30；×0.25 19.58 / 22.38；覆蓋率 48.1 / 44.4% |

## 7. 需要使用者決定（建議值寫在前面）

1. **套件名稱**：建議 `gs3d_pipeline`（CLI 指令為 `gs3d`）。
2. **工作區位置**（資料與 run）：建議 `1159999_期末專題_server/workspace/`，不上傳 git。原始資料以硬連結從 `../1159999_期末專題/data/` 匯入，原檔不動。
3. **rig.yaml / board.yaml**：建議複製到 `configs/`，記錄來源與 SHA-256。之後 Pi 重新標定時，由使用者把新的 rig.yaml 複製過來，`config check` 會顯示來源。
4. **新增套件**：在 gs3d 環境安裝 `pydantic>=2`、`pytest`、`ruff`、`mypy`。這四個都不影響 numpy 1.26.4 的固定版本。M0 開始時會提供安裝指令。
5. **Pi 端的錄影模式**（M6 需要）：要改 `S5/capture_rig.py`，和「原資料夾不改」衝突。選項如下，可以到 M6 再決定：
   - (a) 例外允許在原資料夾修改 Pi 端
   - (b) 另開 `1159999_期末專題_pi/`
   - (c) 放在本專案的 `pi/`
6. **原資料夾的文件**：建議只在原資料夾的 README.md、CLAUDE.md、REFACTOR_PLAN.md 各加一行，指向本專案，並註明 P2 / P3 改在本專案實作。只改文件，不改程式。
