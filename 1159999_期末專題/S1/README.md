# S1：環境與相機檢查

## 目標
確認拍攝端（Pi）與運算端（Linux 伺服器）的環境都能正常運作，並**找出相機的對焦值與曝光值**，寫回 `config/pi.yaml`。
這一步通過後，後面的拍攝與重建才有穩定的基礎。

## 檔案
| 檔案 | 在哪裡執行 | 用途 |
|------|-----------|------|
| `set_controls.py` | Pi | 套用並讀回相機控制項（對焦、曝光、白平衡…）；掃描某個控制項找出合適的值 |
| `check_cameras.py` | Pi | 相機格式、2 台（或 4 台）同時串流的 fps、無效影格、重新連線、CPU、電壓 |
| `cam_web.py`（+ `cam_web.html`） | Pi | Flask 網頁工具：即時串流、拍照 / 連拍、以滑桿調整控制項並讀回（輔助步驟 3、4） |
| `check_env.py` | 伺服器 | CUDA、PyTorch、gsplat（GPU 實測）、COLMAP、OpenCV、1151125 標定程式、硬碟空間 |

共用程式：`../common/pi_common.py`（Pi）、`../common/core/`（伺服器）。設定：`../config/pi.yaml`、`../config/pipeline.yaml`。

## 前置作業
- Pi：[PATH.md](../PATH.md) A1–A7（特別是 **A2 解除 USB 限流**）。
- 伺服器：[PATH.md](../PATH.md) B0–B6（**沒有 sudo**，全部裝在家目錄的 conda 環境 `gs3d`、`colmap`）。

---

## 驗證步驟

以下指令都在 `1159999_期末專題/` 下執行（Pi：`conda activate rig`；伺服器：`conda activate gs3d`）。

### 1. Pi：讀取相機控制項
```bash
python S1/set_controls.py --list
```
應列出 cam0、cam1 的 `focus_absolute`、`exposure_time_absolute`、`white_balance_temperature` 等數值。

### 2. Pi：套用設定並讀回比對
```bash
python S1/set_controls.py --profile object
```
每一行應為 `OK`。出現 `!!` 代表該控制項沒有生效。曝光、白平衡這類控制項，要先關閉對應的自動模式才會生效。

### 3. Pi：找對焦值（書放在約 0.6 m 處）
建議改用 `cam_web.py` 的「自動對焦並鎖定」（見下方「網頁工具」），可為每台相機各找一個值並寫入 `pi.yaml`。以下為指令列的掃描方式（兩台共用同一組掃描值）：
把書（或任何有文字的物品）放在相機前約 0.6 m，**佔滿畫面中央**：
```bash
python S1/set_controls.py --profile object --sweep focus_absolute --values 0:1023:100
```
程式會列出每個對焦值的「清晰度」，最後印出最清晰的值。再以該值前後 ±100、間隔 20 細掃一次，例如最清晰的是 300 時：
```bash
python S1/set_controls.py --profile object --sweep focus_absolute --values 200:400:20
```
把最清晰的值填入 `config/pi.yaml` 的 `profiles.object.focus_absolute`。

### 4. Pi：調整亮度（曝光固定，改用 gain）
實測結果（2026-11-28）：這台相機回報的曝光範圍 min=65522 大於 max=256，Linux 驅動會把**任何寫入值都夾到 256**，
因此手動曝光實際上固定在 256（`config/pi.yaml` 已改為 256）。亮度改用 `gain` 調整：
```bash
python S1/set_controls.py --profile object --sweep gain --values 0,16,32,48,64,96,128
```
看每個值的「亮度」：
- **亮度會隨 gain 變化** → 手動曝光確實生效（若亮度幾乎不變，代表相機仍在自動曝光，請回報）。
- 選**亮度約 100–150、過曝 < 1%** 中最小的 gain（gain 越大雜訊越多），填入 `config/pi.yaml` 的 `controls.gain`。
- gain 0 就已過亮或 gain 很大仍太暗時，先調整室內照明（開燈 / 拉窗簾），再重新掃描。

掃描的照片存在 `/mnt/ssd/3dgs_capture/_tests/sweep_*/`，可以傳到筆電檢查清晰度。

### 5. Pi：重新套用並確認（先在 Pi 上把步驟 3、4 選定的值填入 `config/pi.yaml`）
```bash
python S1/set_controls.py --profile object          # 全部 OK
```

### 6. Pi：2 台同時串流 10 分鐘
```bash
python S1/check_cameras.py --seconds 600
```

### 7. （選用）Pi：測試 4 台相機
4 台都插上後執行（Pi 只有 4 個 USB 孔，SSD 也要一個孔，所以需要外接供電的 USB Hub）：
```bash
python S1/check_cameras.py --all-usb --seconds 600
```

### 8. 伺服器：環境檢查
```bash
python S1/check_env.py
```

---

## 通過條件
| 項目 | 條件 |
|------|------|
| 控制項 | `set_controls.py --profile object` 全部 `OK` |
| 對焦 | 書在 0.6 m 處清晰（掃描照片目視確認文字清楚） |
| 曝光 | 亮度約 100–150、過曝 < 1% |
| 2 台串流 10 分鐘 | 每台 fps ≥ 24、無效影格 0、重新連線 0、電壓不足 0、原始 MJPEG = True |
| 伺服器 | `check_env.py` 全部必要項目 `OK`（結束碼 0）。標 `??` 的是選用項目（COLMAP 的 CUDA / GPU SIFT、編譯器、open3d），不影響通過，但請一併回報：GPU SIFT 不能用時，S8 會改用 CPU 版 |

## 請貼回給 Claude 的資訊
1. 步驟 2 的輸出（各控制項的設定值與讀回值）。
2. 步驟 3、4 掃描結果的表格，以及你選定的對焦值、曝光值。
3. 步驟 6 最後的摘要（`checks`、每台的 fps / 無效影格 / 重連、`cpu_percent`、`max_temp_c`）。
4. （選用）步驟 7 的摘要。
5. 步驟 8 的完整輸出（或 `output/01_env/<主機名稱>/run_*/env_report.json`）。

## 網頁工具：`cam_web.py`（即時預覽、拍照、調整控制項）

先安裝 Flask（只需一次）：`conda activate rig && pip install flask`（已列在 `requirements_pi.txt`）。
```bash
python S1/cam_web.py                          # 依 config/pi.yaml 開啟全部相機，不改控制項
python S1/cam_web.py --profile object         # 開始串流後套用 controls + object 對焦設定（建議）
python S1/cam_web.py --cam 0 --size 1280x720  # 只開 cam0、改解析度（比較解析度時用）
python S1/cam_web.py --port 8001              # 換埠
```
筆電瀏覽器開 `http://<Pi 的 IP>:8000`（`hostname -I` 查 IP），Ctrl+C 結束。

| 功能 | 說明 |
|------|------|
| 即時串流 | 每台相機一個畫面（MJPEG 串流），可選預覽尺寸 1/8、1/4、1/2 與 fps；九宮格 + 中央 50% 框（清晰度的計算範圍） |
| 即時數據 | 實際 fps、亮度、過曝 %、中央清晰度（與 `set_controls.py` 掃描算法相同，可直接比較）、無效影格、重連、是否為原始 MJPEG；溫度、供電旗標、記憶體 |
| 拍照 | 「拍照（全部）」或空白鍵：所有相機同步拍一組（挑時間差最小的影格）；也可只拍單一台；「連拍」每隔 S 秒拍 N 組 |
| 下載 | 「下載目前原圖」直接下載全解析度原始 JPEG（不存檔）；照片區可看縮圖、開原圖、下載 |
| 控制項 | 展開「控制項」以滑桿 / 選單調整（`v4l2-ctl`），立即讀回；預設同時套用到全部相機。「套用 pi.yaml 設定」重新讀取並套用 `controls` + 對焦設定檔（含每台相機的個別對焦值） |
| 自動對焦並鎖定 | 軟體對比度掃描（粗掃 0–1000 間隔 50 → 各相機在最佳值 ±40 細掃間隔 5，約 35 秒），每台相機鎖定在自己最清晰的 `focus_absolute`；顯示峰值 / 鎖定後清晰度、曲線與警告。按「寫入 pi.yaml」並在 6 秒內再按一次確認，寫入 `profiles.<設定檔>.cameras.<id>` |
| pi.yaml 片段 | 依目前讀回值產生，確認後**手動**貼回 `config/pi.yaml`（程式不會改設定檔） |

照片存在 `<capture_root>/_tests/cam_web_<時間>/`：`snap_00001_cam0.jpg`（相機原始 MJPEG，不重新壓縮）與 `snap_00001.json`（時間差、時間戳、亮度 / 清晰度、控制項讀回值、溫度、供電旗標）。
SSD 未掛載或剩餘空間低於 `min_free_gb` 時拒絕拍照（預覽仍可用）。

**為什麼不用相機內建的自動對焦**（2026-11-29 實測）：內建 AF 有時觸發、有時不動（同一台相機同場景一次成功一次失敗），成功時也不一定最清晰，而且 `focus_absolute` 讀回的是最後寫入的值、不是鏡頭實際位置，無法記錄與重現（標定內參與對焦位置綁定）。因此改用軟體掃描，結果是明確的數值。

每台相機的對焦值寫在 `config/pi.yaml`：
```yaml
profiles:
  object:
    focus_absolute: 300        # 共用值（沒有個別設定的相機使用）
    cameras:                   # 個別覆寫，優先於共用值
      0: {focus_absolute: 150}
      1: {focus_absolute: 140}
```
`set_controls.py`、`cam_web.py`、`S5/capture_rig.py`（含每組的對焦讀回檢查）都會使用每台相機自己的值。

用法建議（步驟 3、4）：以 `--profile object` 啟動 → 書放在 0.6 m、位於畫面中央黃色框內 → 按「自動對焦並鎖定」→ 確認兩台都無警告後「寫入 pi.yaml」→ 拖動 `gain` 讓亮度約 100–150、過曝 < 1% → 拍一組確認 → 把 pi.yaml 片段的值填回設定檔。
正式數據仍以 `set_controls.py --sweep` 的掃描結果為準（每個值固定等待後取樣，較客觀）。

注意：相機同一時間只能被一支程式開啟，不要與 `check_cameras.py`、`set_controls.py`、`S5/capture_rig.py` 同時執行（預設埠也同為 8000）。

## 常見問題
- **`裝置不存在`**：相機插孔與 `config/pi.yaml` 的 by-path 不符。執行 `ls -l /dev/v4l/by-path/` 對照後修改設定，或把相機插回原本的孔。
- **`原始 MJPEG = False`**：OpenCV 沒有輸出相機的原始 JPEG，程式會改成重新壓縮（品質 95），可以使用，但 CPU 負擔較高。請回報 OpenCV 版本。
- **電壓不足**：確認 `vcgencmd get_config usb_max_current_enable` 為 1；換用 5A 規格的短 USB-C 線。
- **fps 偏低**：用 `top` 檢查是否有其他程式佔用 CPU（例如 Docker 容器）。
