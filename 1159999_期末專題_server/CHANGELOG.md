# 修改紀錄

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依語意化版本。

## [未發布]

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
