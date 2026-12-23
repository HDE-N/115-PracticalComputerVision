# CLAUDE.md — 1159999_期末專題_server

給 Claude Code 的規則。本專案是 `../1159999_期末專題/` 伺服器端程式的重寫版，依正規開發規範撰寫（見 [CONTRIBUTING.md](CONTRIBUTING.md)）。
計劃與各階段狀態見 [PLAN.md](PLAN.md)；架構見 [docs/architecture.md](docs/architecture.md)。

---

## 1. 必須遵守的規則（使用者要求）

1. **程式只由使用者執行**。
   - Claude 只能執行唯讀指令：`ls`、`cd`、`cat`、`grep`、`find`、`wc`、`sed -n` 等。
   - 不可執行 Python、pytest、ruff、COLMAP、pip，也不可執行會改動檔案的指令（`mv`、`rm`、`cp`、`mkdir`）。
   - 需要執行時，提供完整指令與預期結果，使用者執行後回覆「執行完畢」，Claude 再自己讀輸出檔確認。
   - **git 不由 Claude 處理**（2026-12-12 收回授權：「接下來不要再處理git，除非我授權」）。
     - 除非使用者當次授權，不執行 add / commit / push 等會改變 git 狀態的指令。
     - 有授權時：commit 訊息用「民國年月日 說明」（例：`1151212 M0 骨架`），結尾加 Co-Authored-By；不可 force push，不可改寫已 push 的歷史。
   - 使用者單次授權執行的指令（例：2026-12-12 M0 驗收指令）只限該次，不延伸到之後。
2. **大改動先寫計劃書**，使用者同意後才修改；**先更新 .md 再寫程式**。
3. **一次一個階段**（PLAN.md 的 M0、M1…），使用者驗證通過後才開始下一個。
4. **不可修改**：
   - `../1159999_期末專題/`：程式碼與框架凍結；`output/` 只讀
   - `../1151125_3D稀疏點雲/`
   - `../class_ppt/`
5. **門檻與檢查的定義不能自行改**。結果未達門檻時，回報數據與可能原因，由使用者決定。
6. 程式註解、log、使用者訊息用**繁體中文**；識別字用英文；回覆使用者用中文。
7. **程式來源標註**：
   - 每個模組的 docstring 都有「程式來源」段：① 外部套件 / 方法、② 本專題既有模組（含移植自原資料夾的原檔名）、③ 自行撰寫。
   - 引用外部程式或論文做法的段落，加行內註解 `# [引用] 來源：說明`。
8. **外部工具的參數名稱**（COLMAP、gsplat、ffmpeg）要先用 `-h` 或官方文件確認，不要猜。
9. **盡可能使用 GPU**。只有該步驟在 GPU 上失敗時才改用 CPU，並記錄在該 run 的 stats.json。
10. 不使用 sudo。給使用者的指令都不能含 sudo。
11. **資安**：IP、SSH 埠、帳號、主機名稱、金鑰、個人資料都不可以寫進受 git 追蹤的檔案或 commit 訊息。
    寫法、commit 與 push 前的檢查見倉庫根目錄的 [CLAUDE.md](../CLAUDE.md)（2026-12-23 使用者要求）。
    - `configs/pipeline.yaml` 受 git 追蹤：**`pi.host` 保持 `null`**，不要請使用者把 IP 填進去。

## 2. 環境事實（伺服器）

- Ubuntu 26.04，**沒有 sudo**。硬體：Ryzen 9 9950X、RAM 64 GB、RTX PRO 5000 Blackwell 48 GB（sm_120）。
- conda 環境 `gs3d`：
  - Python 3.12、PyTorch 2.11.0+cu128
  - gsplat v1.5.3（`~/gsplat`，commit 937e299）
  - **numpy 固定 1.26.4，不要升級**
  - opencv-python 4.11（含 `cv2.aruco`）
- conda 環境 `colmap`：COLMAP 4.2.1，路徑 `~/miniconda3/envs/colmap/bin/colmap`。
  - GPU SIFT、GPU 配對可用。
  - BA 只能用 CPU：conda-forge 的 Ceres 沒有編入 cuDSS。
- 固定內參時，mapper 要加 `--Mapper.max_extra_param 1e9`：標定的 k2 ≈ −1.0、k3 ≈ 1.5，超過預設上限時影像會完全不三角化。
- gsplat `simple_trainer.py` 要加 `--no-normalize-world-space`，否則高斯不在 S9 的公尺座標。
  - gsplat 讀 COLMAP 模型只能用二進位格式。
- 更完整的硬體、相機與拍攝事實見原資料夾 `../1159999_期末專題/CLAUDE.md` 第 2 節（只讀）。

## 3. 沿用的設計決定（要改先問使用者）

- **座標**：S9 以 ChArUco + Umeyama 對齊到公尺、Y 朝上、原點在板子中心，之後所有步驟都在同一座標系。
- **run 管理**：
  - 每次執行一個新的 run 資料夾，原始資料只增不刪。
  - 通過門檻才更新 `latest.txt`；`--force-latest` 強制更新，`--no-latest` 不更新。
  - 例外（M6e，2026-12-16 使用者同意）：`gs3d pipeline run` 中只有品質門檻未過的 run 自動採用為 latest 並繼續，
    必要條件（checks.json 的 `required`）未過才停止（docs/pipeline.md 第 2 節）。單獨的 `gs3d run` 照舊。
- **結束碼**：0 通過、2 未過門檻、1 執行錯誤。
- **S12 清理**：
  - SOR 要有尺寸保護，清理前後以「不透明區域」PSNR 比較。
  - GPU kNN 用 Morton 排序 + 外擴候選，結果精確。
- **渲染模式**依 S10 run（classic / antialiased）。S12、S14、網頁都要用同一模式。
- **測試視角**：依攤平後的檔名排序，每 test_every 張取 1 張（同 gsplat）。
- **網頁**：`.splat` + GaussianSplats3D 0.4.7、three.js 0.160.0。
- **桌面高度**：ChArUco 板厚約 2.4 mm（M6a 起寫在 `board.yaml` 的 `thickness_mm`；`table_y_m: null` 時由它推得），
  box_001 保留明確的 `evaluate.table_y_m = −0.0024`。

## 4. 目前狀態

見 [PLAN.md](PLAN.md) 開頭的狀態列與第 5 節。
