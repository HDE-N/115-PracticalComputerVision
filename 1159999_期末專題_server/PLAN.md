# 計劃書：伺服器端程式獨立為 `1159999_期末專題_server`

> 狀態：**使用者同意（2026-12-12）。M0 驗收項目全部通過（2026-12-12），等待使用者確認後開始 M1**。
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
| 版本 | 語意化版本 `0.x.y`，修改紀錄寫在 `CHANGELOG.md`（Keep a Changelog 格式）。git 由 Claude 處理（2026-12-12 授權）：commit 訊息「民國年月日 說明」，不 force push |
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
