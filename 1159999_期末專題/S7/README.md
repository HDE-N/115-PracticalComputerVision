# S7：影像前處理（模糊、重複、曝光）

> 狀態：**通過（2026-12-03，使用者在伺服器執行）**：run_20261203_042856，保留 60/60 組（120 張），清晰度中位數 cam0 2771 / cam1 3112，
> 過曝標記 1 張（group_00020 cam0）、過暗 0，結束碼 0。合成資料測試見「測試紀錄」。

## 目標
剔除會拖累 SfM / 3DGS 的影像（模糊、連按兩次的重複組、Pi 標記待重拍的組），標記曝光異常的影像，
把保留的影像整理成 `images/cam{i}/<group>.jpg` 給 S8。**以「組」為單位**決定去留（rig 約束需要同一組兩台都在）。原始檔不動。

## 依賴的前期結果
- S6：`output/06_ingest/<scene>/<latest>/manifest.csv`、`stats.json`（`raw_dir`）
- `config/params.yaml` 的 `preprocess`

## 檔案
| 檔案 | 用途 |
|------|------|
| `preprocess.py` | 量測、判定、輸出保留影像與報表 |

## 執行（伺服器）
```bash
conda activate gs3d && cd ~/115-PracticalComputerVision/1159999_期末專題
python S7/preprocess.py --scene box_001
```
預設讀 S6 的 `latest.txt`；指定 S6 的 run：`--input-run run_20261203_042337`。調參數：`--set params.preprocess.blur_rel_ratio=0.4`。

## 判定規則（`config/params.yaml` → `preprocess`）
| 規則 | 參數（預設） | 結果 |
|------|-------------|------|
| S6 判定檔案有問題的組 | — | 剔除 |
| Pi 標記「待重拍」的組 | `reject_flagged: true` | 剔除 |
| 模糊：縮圖（寬 640）的 Laplacian 變異數 < 絕對下限，或 < 該相機中位數 × 比例 | `blur_abs_min: 15`、`blur_rel_ratio: 0.35`、`thumb_width: 640` | 一組中模糊 ≥ `group_reject_bad`（1）張 → 整組剔除 |
| 重複：與上一個保留組的平均灰階差 < 門檻 | `dedupe_min_diff: 1.5` | 剔除 |
| 過曝：≥ 250 的像素比例 > 上限 | `saturated_max_ratio: 0.05` | 只標記 |
| 過暗：平均亮度 < 下限 | `dark_mean_min: 25` | 只標記 |

box_001 的實測分布（用來確認門檻合理）：清晰度中位數 cam0 2771、cam1 3112，最模糊的影像也有中位數的 0.46 倍（門檻 0.35 倍）；
相鄰兩組的灰階差最小 31.8（門檻 1.5，連按兩次約為 0）。

## 輸出（`output/07_preprocess/<scene>/run_*/`）
| 路徑 | 格式 | 內容 |
|------|------|------|
| `images/cam{i}/<group>.jpg` | jpg（硬連結） | 保留的影像；**S8 每個資料夾視為一台相機**，同名檔案 = 同一組（rig） |
| `frames.csv` | csv | 每張：保留與否、原因、旗標（B 模糊 / S 過曝 / D 過暗）、清晰度、相對清晰度、平均亮度、過曝比例 |
| `groups.csv` | csv | 每組：保留與否、原因、S6 狀態、模糊張數、與上一個保留組的差異 |
| `rejected_pNN.jpg` | jpg | 被剔除（紅框）或被標記（橘框）的影像縮圖，有才產生 |
| `stats.json` | json | 保留組數與比例、剔除原因統計、`kept_groups`、清晰度統計、過曝數 |

## 通過條件
保留比例 ≥ 80%（`min_keep_ratio`）。低於此值代表拍攝品質有問題，應回到 S5 補拍，而不是放寬門檻。

## 程式來源
| 類別 | 內容 |
|------|------|
| 外部套件（只呼叫函式，未複製外部原始碼） | OpenCV 4.11 `cv2.imdecode`、`cv2.resize`（INTER_AREA）、`cv2.Laplacian`、`cv2.putText`、`cv2.rectangle`；NumPy；Python `concurrent.futures` |
| 參考方法 | Laplacian 變異數清晰度：Pech-Pacheco et al., ICPR 2000（依定義自行實作，未使用其程式） |
| 本專題既有模組 | `common/core/step.py`、`common/core/io_utils.py`（`link_or_copy` 硬連結、csv / json、`imwrite`） |
| 本檔自行撰寫 | 以組為單位的判定（絕對 + 相對門檻、整組剔除、與上一個保留組比較的去重複）、曝光旗標、輸出結構、報表與縮圖總覽 |
| 沒有使用 GitHub 倉庫的程式碼 | — |

## 測試紀錄（2026-12-03，伺服器，輸出寫到 scratchpad）
| 測試 | 結果 |
|------|------|
| box_001 真實資料（S6 通過的 60 組） | 保留 60/60（100%）；過曝標記 1 張（group_00020 cam0，8.9%，低角度拍到白色盒面與板子白格），不剔除；< 1 秒 |
| 合成：group_00010 cam0 高斯模糊（σ = 6）、group_00021 複製成 group_00020、group_00030 標記待重拍 | 保留 57/60；三組分別以「模糊 1 張」「與 group_00020 幾乎相同（差異 0.00）」「Pi 標記待重拍」剔除 |

## 執行後請回報
1. 終端機的檢查結果（`[OK]` / `[??]` 各行）與結束碼、保留組數。
2. 若有 `rejected_p01.jpg`，看一下被標記 / 剔除的影像是否合理。

## 備註
- Task.md 的 YOLO-seg 行人遮罩不在 P0 範圍（物品場景沒有行人），之後教室場景再加。
- 過曝只標記：這批相機的曝光控制項無作用（CLAUDE.md 第 2 節），無法靠重拍改善；S8 / S10 再觀察過曝區域是否造成問題。
