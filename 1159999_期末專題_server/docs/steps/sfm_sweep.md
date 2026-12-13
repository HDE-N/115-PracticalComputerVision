# sfm_sweep：SfM 設定實驗（原 tools/sfm_sweep.py，實驗步驟）

```bash
gs3d run sfm_sweep --scene box_001                                   # params.sfm_sweep.presets（6 組）
gs3d run sfm_sweep --scene box_001 --presets default,guided
gs3d run sfm_sweep --scene box_001 --resume run_20261212_075957      # 接續：已完成的組直接沿用（M5 新增）
gs3d run sfm_sweep --scene box_001 --input-run <preprocess 的 run>
```

## 目的

依序以不同的 COLMAP 設定組執行 sfm → align，比較位姿精度。

- 主要指標：align 的 ChArUco 角點重投影誤差（`corner_reproj_mean_px`）。
  - ChArUco 角點是 align 另外偵測的，和 SIFT 無關。
  - 以 SfM 位姿三角化後投影回各影像，位姿越準，誤差越小。
- 比較表另列既有的 sfm / align latest。和本次的 default 比，就是同設定重跑的差異（雜訊底線）。

**不是門檻**：
- 各組 sfm / align 的檢查照常記錄。
- 各組都以 `--no-latest` 執行，sfm、align 的 latest.txt 不變。
- 選哪一組由使用者決定，選定後在 `configs/pipeline.yaml` 設定 `colmap.preset`。

## 執行方式

每一組各用一個子行程執行，同原版：

1. 執行 sfm：
   ```
   python -m gs3d_pipeline --root … --workspace … run sfm --scene … --no-latest \
       --input-run <preprocess run> [使用者的 --set …] --set pipeline.colmap.preset=<名稱>
   ```
   - 結束碼 0 或 2 都繼續；2 代表 sfm 未通過門檻，仍然比較。
2. 有 `sparse_txt/images.txt` 時，以該 sfm run 執行 align：
   ```
   … run align --no-latest --input-run <該 sfm run> [使用者的 --set …]
   ```

說明：
- **主要上游**：preprocess run 在第一組要執行時解析一次（`--input-run`，或當時的 latest），各組都用同一個。
- **找出該組的 run**：新建的 run 中，manifest.json 的 `pid` 等於子行程 pid 的那一個。
  同時有其他執行也不會抓錯；原版是比對執行前後的資料夾差異。
- **一組失敗**：記錄後繼續下一組。
- **硬碟空間**：每組開始前確認剩餘空間 ≥ `min_free_gb`；不足時停止，該組與之後各組記為 skipped。
- **Ctrl+C**：子行程一起結束，sweep run 記為中斷（結束碼 130）；之後以 `--resume <sweep run>` 接續。
- 子行程的完整輸出在 `logs/sfm_<名稱>.log`、`logs/align_<名稱>.log`；終端機只顯示進度與檢查結果。

## 設定

- `pipeline.colmap.presets`：設定組。
  - `feature_extractor` / `matcher` / `mapper_args`：各指令的額外參數。
  - `feature_gpu: false`：特徵擷取改用 CPU。
  - `mapper_kind`：incremental 或 global。
- `params.sfm_sweep`：
  - `presets`：要比較的設定組。
  - `ref_preset`：比較基準。
  - `compare_latest`：是否另列既有的 latest。
  - `min_free_gb`：每組開始前要求的硬碟剩餘空間。

## 輸出

| 檔案 | 內容 |
|------|------|
| `sfm_sweep_summary.md` / `.csv` | 各組的 sfm / align 指標與和基準組的差（欄位同原版） |
| `sweep_state.json` | 各組狀態與對應的 sfm / align run（docs/data_contracts.md 第 12 節） |
| `logs/sfm_<名稱>.log`、`logs/align_<名稱>.log` | 各組子行程的完整輸出 |

各組的 sfm / align run 在 `runs/08_sfm/<scene>/`、`runs/09_align/<scene>/`（latest.txt 不變）。

CSV 欄位（同原版）：
- 各組資訊：`preset, status, settings, s8_run, s9_run, s8_exit, s9_exit, minutes`
- sfm 指標：`s8_passed, registered, n_input, n_models, sfm_reproj_px, points3d, track_len, keypoints_mean, verified_pairs, s8_seconds, feature_gpu, mapper`
- align 指標：`s9_passed, corner_reproj_px, resid_rms_mm, board_flatness_mm, baseline_err_pct, square_err_pct, corners`
- 和基準組的差：`d_corner_reproj_px, d_resid_rms_mm, d_baseline_err_pct`

stats.json 的鍵（同原版）：`presets, ref_preset, state, summary, noise_corner_reproj_px, compared`。

## 檢查

| 檢查 | 條件 | 只警告 |
|------|------|--------|
| 各設定組完成 | 全部完成 | 是 |
| 有完成的設定組 | 至少一組完成 sfm → align；沒有時結束碼 2 | |

## 和原版的差異

- 執行方式從 `python tools/sfm_sweep.py` 改成 `gs3d run sfm_sweep`。
- 子行程從「執行腳本路徑」改成 `python -m gs3d_pipeline run …`。
- 用 pid 找出各組的 run。
- 各組使用同一個 preprocess run。
- 新增 `--resume`。
- md 標題用本專案的步驟名稱。
- 計算與比較表的資料列都不變。

## 程式來源

- 移植自原資料夾 `tools/sfm_sweep.py`。
- 共用部分在 `steps/_sweep.py`：設定組、子行程、以 pid 找 run、接續。
- 外部：COLMAP 由各組的 sfm 步驟呼叫；Python 標準函式庫 `shutil.disk_usage`。
