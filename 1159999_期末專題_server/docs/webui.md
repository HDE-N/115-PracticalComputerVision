# 網頁介面：`gs3d serve`（M8a，唯讀）

PLAN.md 第 5.13 節（M8）、第 5.14 節（M8a 細節）。M8a 只能看：場景、run、檢查、檢查圖、log、流程進度、網頁模型、系統狀態。
執行流程、採用 run、新建場景、從 Pi 下載、部署在 M8b–M8d 加入。

## 1. 啟動與連線

```bash
conda activate gs3d
cd ~/115-PracticalComputerVision/1159999_期末專題_server
gs3d serve                    # 預設 http://127.0.0.1:8090；Ctrl+C 結束
gs3d serve --port 8091        # 換埠
```

網頁只聽伺服器本機（127.0.0.1）。在**自己的電腦**開 SSH 通道後，用瀏覽器開 `http://localhost:8090`：

```bash
ssh -L 8090:localhost:8090 <帳號>@<伺服器>
```

- `--host` 只接受 127.0.0.1、localhost、::1。這個網頁之後（M8b）能啟動長時間的 GPU 工作，不開放給區網（M8 決定 2）。
- 需要 Flask：`pip install -e ".[web]"`（gs3d 環境已有 Flask 3.1.3，版本寫在 `envs/gs3d.yml`）。沒有 Flask 時 `gs3d serve` 會印出安裝指令，其他指令不受影響。
- 網頁伺服器只讀檔案，可以和流程、訓練同時開著；重新啟動網頁不影響正在執行的工作。

## 2. 頁面

網址用 `#/…` 切換，可以加入書籤。畫面上有步驟或流程正在執行時，每 2 秒自動更新；否則按「重新整理」。

| 頁面 | 網址 | 內容 |
|---|---|---|
| 場景列表 | `#/` | 每個場景的類型、說明、各步驟 latest 的狀態、網頁模型大小 |
| 場景 | `#/scene/<場景>` | 步驟表（每步的 latest 與歷史 run、主要指標）、流程列表（狀態、目前步驟）、未過的品質門檻 |
| run | `#/run/<步驟>/<場景>/<run>` | 檢查表、主要數字、檢查圖、摘要（summary.md）、run.log 末段、事件、執行中的進度 |
| 流程 | `#/pipeline/<場景>/<run>` | 各步驟的 run 與狀態、未過的品質門檻、pipeline.log 末段 |
| 模型 | `#/model/<場景>` | 嵌入現有的檢視器（`web/index.html`） |
| 系統 | `#/system` | GPU 使用率、記憶體、溫度；工作區磁碟空間；「執行 gs3d doctor」 |

**狀態的顏色**：
- 通過：綠；
- 未過品質門檻（已採用或流程自動採用）：黃；
- 未通過、錯誤：紅；
- 執行中：藍；
- 中斷：灰。

**檢查表**：
- 必要條件（checks.json 的 `required`）標「必要」；
- 只提醒（`warn_only`）未過時標黃，不算未通過。

**採用**：run 頁顯示 `gs3d runs adopt …` 指令給使用者複製；按鈕在 M8b。

## 3. 安全與限制

- 只有 GET；不寫入任何檔案（不寫 catalog、不改 latest）。
- 檔案只送 jpg、jpeg、png、csv、md、json、txt、log；PLY、.splat 不提供下載（M8a 決定 3）。
- 路徑：
  - 不能含 `..`、不能是絕對路徑；
  - 步驟、場景、run 必須存在；
  - 不列資料夾內容。
- `gs3d doctor` 以子程序執行（它會初始化 CUDA，不在網頁伺服器內佔用顯示卡記憶體），逾時 60 秒。
- HTTP 介面見 [api.md](api.md) 第 5 節。
