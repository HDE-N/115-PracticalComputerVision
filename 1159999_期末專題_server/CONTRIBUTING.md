# 開發規範

本專案的程式撰寫與維護規則。所有修改（不論是 Claude 或人）都依此進行。

## 1. 環境與指令

```bash
conda activate gs3d
cd ~/115-PracticalComputerVision/1159999_期末專題_server
pip install -e ".[dev]"          # 第一次；之後改程式不用重裝（editable 安裝）
bash scripts/check.sh            # 提交前：ruff lint、mypy、pytest（不含 gpu / parity）；--fix 先自動修正 import 排序等
pytest -m gpu                    # 需要 CUDA GPU 的測試
pytest -m parity                 # 與原資料夾 box_001 結果比對（需要 ../1159999_期末專題/output）
```

numpy、PyTorch、gsplat、OpenCV 已在 gs3d 環境中，版本與 CUDA 相關，**不由 pip 依賴自動安裝或升級**（numpy 固定 1.26.4）。
- 環境的版本寫在 `envs/gs3d.yml`、`envs/colmap.yml`（M6a）。換套件版本時同時改環境檔；
  `tests/unit/test_environment.py` 會比對已安裝版本與 `envs/gs3d.yml`。

## 2. 結構與分層

```
src/gs3d_pipeline/
  core/        純計算：幾何、COLMAP 模型讀寫、PLY / .splat、kNN、量測……
               可以讀寫呼叫端給定路徑的檔案格式（PLY、.splat、COLMAP 模型、影像）；
               不知道 run 資料夾的結構（stats.json、latest…）、不呼叫子行程、不讀設定檔（參數由呼叫端傳入）
  runtime/     run 資料夾、latest、manifest、事件 / 狀態、檢查、日誌、子行程、例外、StepContext
               （不 import config/：StepContext 收到的設定是 dict）
  config/      設定檔的 schema 與載入（用 runtime 的例外與檔案讀寫）
  adapters/    外部工具：COLMAP、gsplat、ffmpeg（組指令、檢查參數名稱、解析輸出）
  steps/       各步驟：串接 core 與 adapters，經 StepContext 寫輸出；base.py 是介面，__init__.py 是註冊表
  pipeline/    依序執行多個步驟（M4）
  diagnostics.py   gs3d doctor
  cli.py       指令列介面（唯一呼叫 sys.exit 的地方是 __main__ / entry point）
```

**依賴方向只能往下**：`cli / api → diagnostics → pipeline → steps → adapters → config → runtime → core`。
- 每個模組只能 import 比自己低的層，或同一個子套件；套件最上層的 `gs3d_pipeline/__init__.py`（版本號）任何層都可以 import。
- 套件內一律用絕對 import（`from gs3d_pipeline.runtime.io import ...`）。
- `core` 不 import 本套件的其他子套件。
- `tests/unit/test_layering.py` 會自動檢查依賴方向；新增子套件時要把它加進該檔的 `RANK`。

## 3. 程式風格

- **lint**：ruff（規則見 `pyproject.toml`）。
  - 行長 120，中文字以 2 格計算（ruff 依顯示寬度計算）。import 排序由 ruff 檢查，`bash scripts/check.sh --fix` 可自動修正。
  - 全形標點的警告（RUF001–003）已關閉，因為註解是中文。
  - **不使用 `ruff format`**：自動格式化會把對齊的行內註解改成單一空格。縮排 4 格、字串用雙引號，手動保持一致。
- **型別**：
  - 所有公開函式都寫型別註記。
  - `core`、`config`、`runtime` 以 mypy 檢查（`disallow_untyped_defs`）。
- **命名與語言**：
  - 識別字用英文：模組 / 函式 `snake_case`，類別 `PascalCase`，常數 `UPPER_CASE`。
  - 註解、docstring、log、錯誤訊息用繁體中文。
- **docstring**：每個模組開頭寫用途與「程式來源」①②③。公開函式寫一行摘要；參數不明顯時再寫參數與回傳。
- **引用**：呼叫外部函式庫的特殊用法、改寫自論文或官方程式的段落，加 `# [引用] 來源：說明`。
  - 移植自原資料夾的模組，在 docstring 註明原檔名。
  - 第三方總表見 [NOTICE.md](NOTICE.md)。
- **輸出**：函式庫內不用 `print`，用 `logging.getLogger(__name__)` 或 StepContext 的 logger。
- **路徑**：
  - 一律用 `pathlib.Path`，不寫死家目錄。
  - 設定中的相對路徑：工作區內的相對於工作區，其他相對於專案根目錄。
- **外部指令**：以 list 傳給子行程，不用 `shell=True`。統一經 `ctx.run_command`（`runtime.commands.run_command`）：輸出寫入 `logs/<名稱>.log`、可逐行回呼、Ctrl+C 時先結束子程序。
- **檔案寫入**：JSON / YAML / 文字用 `runtime.io` 的原子寫入（先寫暫存檔再改名）。
- **例外**：
  - 用 `runtime.errors` 的例外類別，不用裸的 `Exception` 或 `sys.exit`。
  - 未達門檻不是例外：以 `ctx.check(...)` 記錄，`ctx.finish()` 回傳結束碼 2。

## 4. 設定檔

- 設定在 `configs/`：
  - `pipeline.yaml`：工具與指令
  - `params.yaml`：參數與門檻
  - `board.yaml`、`rig.yaml`
  - `scenes/<scene>.yaml`
- schema 在 `src/gs3d_pipeline/config/schema.py`：
  - 未知的鍵與型別錯誤都會在執行前報錯。
  - `rig.yaml` 由 Pi 標定程式寫入，允許額外欄位。
- **數值只放在 yaml 一處**：`pipeline.yaml`、`params.yaml` 的鍵在 schema 中都是必填，schema 不重複放預設值。
  - 可省略的只有原本就可省略的項目（場景的 `description`、`measured`、`viewer`，設定組內的選項）。
  - 範圍檢查只擋明顯不合理的值（比例在 0–1、數量 > 0、裁切框 min < max），不代替門檻本身。
- **新增設定鍵的步驟**：
  1. schema 加欄位（型別、範圍、必要時加註解）。
  2. yaml 加上值與註解。
  3. 用到的步驟讀取。
  4. 文件更新。
  5. 加測試。
- **門檻值**不得自行修改。改動需使用者同意，並記錄在 CHANGELOG。

## 5. 資料契約

- run 資料夾的檔案格式寫在 [docs/data_contracts.md](docs/data_contracts.md)。
- 改動既有欄位的意義或名稱時：
  1. 提高 `manifest.json` 的 `schema_version`。
  2. 在 CHANGELOG 註明。
  3. 讓讀取端能讀舊版本，或提供轉換。
- 新增欄位不需要提高版本。

## 6. 測試

- 測試分三類：
  - `tests/unit/`：合成資料，只用 CPU，每個測試 < 1 秒。新邏輯一律要有單元測試。
  - `tests/gpu/`（`@pytest.mark.gpu`）：需要 CUDA。
  - `tests/parity/`（`@pytest.mark.parity`）：與原資料夾 box_001 的結果比對；找不到原資料夾的輸出時自動跳過。
- 測試只寫入 `tmp_path`，不寫入工作區或專案資料夾。
- 單元測試用 `tests/conftest.py` 的合成場景 `SCENE`（`unit_scene`）與合成的 board.yaml、rig.yaml，不依賴實際場景
  （例：box_001.yaml）的數值；實際的 `configs/` 只檢查是否合法（`test_config.py` 的 `test_real_configs_valid`）。
  實際資料集只用在 parity 測試與使用者驗收，**不為了某個資料集的結果調整程式、參數或文件**。
- 需要 GPU 的程式在單元測試中改用 CPU（例：把 `pick_device` 換成回傳 `cpu`），GPU 與 CPU 一致另寫在 `tests/gpu/`。
- 修 bug 時，先寫一個會失敗的測試，再修。

## 7. 新增一個步驟的清單

1. `docs/steps/<步驟>.md`：目的、輸入、輸出、檢查與門檻、程式來源。
2. `runtime/layout.py`：加入步驟名稱、輸出資料夾名稱、上游，以及 catalog 列出的主要指標（`metrics`）與產出（`outputs`）。
   - 屬於正式流程時加進 `PIPELINE_ORDER`（排在上游之後；`gs3d pipeline run` 依這個順序執行）。
3. `config/schema.py`：參數區段；`configs/params.yaml` 加預設值。
4. `steps/<步驟>.py`：實作 `run(ctx, cfg, args) -> stats`（`cfg` 是驗證後的 `Gs3dConfig`），定義 `StepDef`，並在 `steps/__init__.py` 的 `REGISTRY` 註冊。
   - 執行錯誤丟 `runtime.errors` 的例外；未達門檻用 `ctx.check()`。
5. 純計算放進 `core/`，外部工具放進 `adapters/`，各自加單元測試。
6. README 的步驟表、CHANGELOG。

## 8. 版本、修改紀錄與 git

- 版本號：語意化版本（`0.MINOR.PATCH`），定義在 `src/gs3d_pipeline/__init__.py`。
- 修改紀錄：每次修改都寫進 [CHANGELOG.md](CHANGELOG.md) 的「未發布」區。每個階段（M0、M1…）驗收後發一個版本。
- **git 上傳範圍**：只上傳程式碼、文件與設定檔（倉庫根目錄 `.gitignore` 是白名單）。工作區、程式產出、模型、影像都不上傳。
- **commit 訊息格式**：「民國年月日 說明」，例：`1151212 M0：專案骨架`。
