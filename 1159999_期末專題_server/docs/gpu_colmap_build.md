# GPU 版 COLMAP / Ceres 自行編譯說明

> 目的：讓 `colmap mapper` 的 bundle adjustment（BA）也用 GPU。
> 目前的 conda 版 BA 只能用 CPU：table_001（1,695 張）的 mapper 跑了 4 小時 32 分。
> 本文件只是說明，**所有指令由使用者自行執行**；Claude 不執行。
> 撰寫日期：2026-12-14。對應 COLMAP 4.2.1、Ceres 2.2.0 / master。

---

## 1. 為什麼現在的 mapper 只能用 CPU

conda 環境 `colmap` 的 COLMAP 4.2.1（`cuda_129` build）有兩條 GPU BA 的路，兩條都沒開：

| GPU BA 方式 | 需要 | 目前狀態 |
|---|---|---|
| Ceres CUDA（`--Mapper.ba_use_gpu 1`） | Ceres 編譯時有 cuDSS | 沒有：conda-forge 的 Ceres 2.2.0 沒有 cuDSS |
| Caspar（`--Mapper.ba_global_backend CASPAR`） | COLMAP 編譯時 `-DCASPAR_ENABLED=ON` | 沒有：conda 版沒開 |

兩者在記錄或執行檔中的訊息：
- Ceres：`Ceres was compiled without cuDSS support. Falling back to CPU-based sparse solvers`
  （管線的 sfm 一直有傳 `--Mapper.ba_use_gpu 1`，是 COLMAP 看到這個限制後自己改用 CPU）。
- Caspar：`Caspar BA backend selected but COLMAP was built without CASPAR_ENABLED`。

Caspar 是 COLMAP 4.1.0 加入的 GPU BA 後端。第三方報導說它在中大型問題上「常比 Ceres CUDA 快 1～2 個數量級」。
這個數字未在本機驗證。COLMAP 原始碼把它標為 **Experimental**。

## 2. 目前環境是否支援（2026-12-14 唯讀檢查）

| 項目 | 現況 | 結論 |
|---|---|---|
| GPU | RTX PRO 5000 Blackwell，sm_120 | 需要 CUDA ≥ 12.8 才能編 sm_120 |
| 驅動 | NVIDIA 595.112.07（open kernel） | 支援 CUDA 12.x 與 13.x，OK |
| 系統 CUDA toolkit | 沒有 `nvcc`，也沒有 `/usr/local/cuda*` | 用 conda 的 `cuda-nvcc`，不需要 sudo |
| 系統編譯器 | 只有 gcc 15.2 | **太新**：CUDA 12.9 的 nvcc 最多支援 gcc 14 |
| cmake / ninja | 系統沒有 | 用 conda 安裝 |
| `colmap` 環境的函式庫 | 見下方 | 依賴齊全，可直接 clone 當編譯環境 |
| 缺的標頭檔 | Boost、CGAL | 用 conda 補裝 `libboost-devel=1.90`、`cgal-cpp` |
| cuDSS | `colmap` 環境裡沒有 | 只有路線 B 需要，另裝 `libcudss-dev` |
| CPU / RAM | 32 執行緒、64 GB | 夠用；nvcc 平行編譯吃記憶體，建議 `-j16` |
| 硬碟 | `/home` 剩約 771 GB | 足夠（編譯目錄加安裝約 5～10 GB） |
| sudo | 沒有 | 全部裝在 conda 環境與家目錄 |

`colmap` 環境已有的函式庫（含標頭檔或 CMake config）：
- CUDA 12.9 runtime、cuBLAS、cuSPARSE、cuSOLVER；
- Eigen 5.0.1、SuiteSparse、METIS、glog、gflags；
- OpenImageIO 3.2、faiss（CUDA 版）、PoseLib 2.0.5、FLANN、VLFeat、ONNX Runtime 1.32（CPU 版）；
- SQLite、GLEW、Qt6、curl、OpenSSL、GMP、LZ4。

conda-forge 的 COLMAP 4.2.1 本身是用 gcc 14 與 CUDA 12.9 編的，所以下面也用同樣的版本。

**結論：可以編，不需要 sudo。** 要注意的三件事：
1. 用 conda 的 gcc 14，不能用系統的 gcc 15；
2. CUDA 用 12.9；
3. 路線 B 的 cuDSS 從 conda 裝。

## 3. 兩條路線

| | 路線 A：COLMAP + Caspar（建議先試） | 路線 B：Ceres + cuDSS，再編 COLMAP |
|---|---|---|
| 要重編 | 只有 COLMAP | Ceres（master）與 COLMAP |
| Ceres | 用 conda 的 2.2.0（BA 不走 Ceres） | 自己編 master：2.2.0 沒有 cuDSS 支援 |
| 預期加速 | 最大（報導 10～100 倍） | 中等 |
| 管線要不要改程式 | 不必：可用 sfm 設定組的 `mapper_args` 傳參數（8.3 節） | 不必：sfm 已經傳 `--Mapper.ba_use_gpu 1` |
| 風險 | Experimental；是否支援固定內參等設定要實測 | Ceres master 不是正式版；可能與 COLMAP 4.2.1 不相容 |
| 難度 | 低 | 中 |

建議先做路線 A，驗證通過就夠用；路線 A 不理想時再試路線 B。

> **2026-12-15 實測**：路線 A 已編譯完成，但 COLMAP 4.2.1 的 Caspar 只支援 `SIMPLE_RADIAL`、`PINHOLE`，
> 本專題的 `FULL_OPENCV` 會被整個跳過（沒有做 BA），所以不能直接用。詳見第 8.2 節的實測結果。

---

## 4. 事前注意

1. **不要中斷正在跑的工作**：
   - mapper（CPU BA）在跑時不要編譯，編譯會吃滿 CPU，拖慢 BA；
   - 訓練（GPU）在跑時可以編譯，但改用 `ninja -j8`，留 CPU 給訓練讀資料；
   - 8 節的比較測試會用到 GPU，**要等訓練結束後再跑**。
2. **不要動現有的 `colmap` 環境**。新環境叫 `colmap-gpu`，管線照舊用 `colmap`。
3. 編好的程式**裝在家目錄**：路線 A 裝到 `~/opt/colmap-gpu`，路線 B 裝到 `~/opt/colmap-cudss`。
   不要 `ninja install` 進 conda 環境，這樣 conda 的檔案紀錄不會被弄亂。
4. 下載原始碼要聯網（git clone）。第三方套件都用環境裡現成的，CMake 設定階段不必下載。
5. 建議在 tmux 裡編譯（例如 `tmux new -s build`），中途斷線也不影響。
6. 每一步都把輸出寫進記錄檔，跑完回覆「執行完畢」，Claude 再讀記錄檔確認。

## 5. 建立編譯環境（兩條路線共用）

### 5.1 建立環境

```bash
# 1) 複製現有 colmap 環境：執行期函式庫與 conda 版完全相同（約幾分鐘）
conda create -n colmap-gpu --clone colmap
conda activate colmap-gpu

# 2) 加裝編譯工具與標頭檔（CUDA 固定 12.9，對齊既有函式庫）
#    不要加 -y：先看 conda 列出的安裝計畫（見下方說明）
conda install -c conda-forge --freeze-installed \
    "cuda-version=12.9" "cuda-nvcc=12.9" cuda-cudart-dev cuda-nvrtc-dev \
    libcublas-dev libcusparse-dev libcusolver-dev libcurand-dev \
    "gcc_linux-64=14" "gxx_linux-64=14" \
    cmake ninja pkg-config "libboost-devel=1.90" cgal-cpp fmt

# 3) 只有路線 B 需要：cuDSS
conda install -c conda-forge --freeze-installed "cuda-version=12.9" libcudss-dev

# 4) 重新啟用，讓編譯器的啟用腳本設定 CC、CXX、CMAKE_ARGS
conda deactivate && conda activate colmap-gpu
```

看安裝計畫時：
- 只應該出現「新增」（NEW）的套件；
- 若要把 `eigen`、`ceres-solver`、`colmap`、`libboost` 或任何 `cuda-*` 套件換版本（UPDATED / DOWNGRADED），
  回答 `n`，把畫面上的計畫貼給 Claude。

### 5.2 確認編譯器

```bash
{ which nvcc cmake ninja
  nvcc --version | tail -2
  echo "CC=$CC"; echo "CXX=$CXX"; $CXX --version | head -1
  echo "CMAKE_ARGS=$CMAKE_ARGS"
  conda list | grep -E "^(cudss|libcudss|cuda-nvcc|gxx_linux-64|libboost-devel|cgal-cpp) "
} > ~/colmap_gpu_env.txt 2>&1
cat ~/colmap_gpu_env.txt
```

預期結果：
- `nvcc`、`cmake`、`ninja` 都在 `~/miniconda3/envs/colmap-gpu/bin/`；
- nvcc 顯示 `release 12.9`；
- `CXX` 是 `.../x86_64-conda-linux-gnu-c++`，版本 14.x；
- `CMAKE_ARGS` 不是空的。它讓 CMake 優先在 conda 環境找函式庫，避免連到系統 `/usr/lib` 的版本。

`CXX` 是空的或版本是 15.x 時，先停下來。`gcc_linux-64` / `gxx_linux-64` 的啟用腳本才會設定 `CC`、`CXX`；
只裝 `gcc` / `gxx` 不會設定。

## 6. 路線 A：只編 COLMAP，開 Caspar

### 6.1 下載原始碼

```bash
conda activate colmap-gpu
mkdir -p ~/src && cd ~/src
git clone --branch 4.2.1 --depth 1 https://github.com/colmap/colmap.git colmap-4.2.1
cd colmap-4.2.1
git log -1 --format="%H %cd" > ~/colmap_gpu_src.txt
grep -n "option(" CMakeLists.txt >> ~/colmap_gpu_src.txt     # 此版本實際的選項名稱
```

`--branch 4.2.1` 與現在用的版本相同。下面用到的選項名稱是依 COLMAP main 分支寫的，
4.2.1 若沒有其中某個，CMake 只會警告 `Manually-specified variables were not used`，不會失敗；
但 `CASPAR_ENABLED` 必須存在，可在 `~/colmap_gpu_src.txt` 確認。

### 6.2 設定（CMake）

```bash
cd ~/src/colmap-4.2.1
mkdir -p build-gpu && cd build-gpu
export CUDAHOSTCXX=$CXX     # nvcc 的 host 編譯器用 conda 的 g++ 14
cmake .. -GNinja $CMAKE_ARGS \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=$HOME/opt/colmap-gpu \
    -DCMAKE_PREFIX_PATH=$CONDA_PREFIX \
    -DCMAKE_INSTALL_RPATH=$CONDA_PREFIX/lib \
    -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=ON \
    -DCMAKE_CUDA_COMPILER=$CONDA_PREFIX/bin/nvcc \
    -DCMAKE_CUDA_ARCHITECTURES=120 \
    -DCMAKE_CUDA_HOST_COMPILER=$CXX \
    -DCUDA_ENABLED=ON \
    -DCASPAR_ENABLED=ON \
    -DTESTS_ENABLED=OFF \
    -DFETCH_POSELIB=OFF -DFETCH_FAISS=OFF -DFETCH_BOOST=OFF -DFETCH_ONNX=OFF \
    > cmake.log 2>&1; echo "cmake 結束碼 $?"
grep -n -i -E "caspar|cuda|not found|error|could not" cmake.log | head -40
```

結束碼必須是 0，`cmake.log` 中要看到 CUDA 有找到，而且沒有 `Caspar requires CUDA` 錯誤。
不是 0 時停下來，Claude 讀 `~/src/colmap-4.2.1/build-gpu/cmake.log`。

說明：
- `CMAKE_CUDA_ARCHITECTURES=120`：只編 Blackwell。
  COLMAP 的預設值是 `native`，Caspar 的架構檢查不會驗 `native`，所以明寫 120。Caspar 要求架構 ≥ 75。
- `FETCH_*=OFF`：改用環境裡的 PoseLib、faiss、Boost、ONNX Runtime（皆有 CMake config），與 conda 版相同，也不用下載。
  若 cmake 找不到其中某個，把那一項改回 `ON`（改由網路下載）。
- GUI 保持預設（開）：環境裡有 Qt6，與 conda 版一致，避免 GPU SIFT 等功能因關掉 OpenGL 而行為不同。
- `CASPAR_USE_DOUBLE`：預設 OFF，即單精度（float32）。
  先用預設；若 BA 結果的精度比 CPU 版差，再加 `-DCASPAR_USE_DOUBLE=ON`，用另一個 build 目錄重編比較。
- Caspar 用原始碼內預先產生的程式，不需要 Python 或 SymForce。

### 6.3 編譯與安裝

```bash
cd ~/src/colmap-4.2.1/build-gpu
ninja -j16 > build.log 2>&1; echo "ninja 結束碼 $?"        # 訓練同時在跑時改 -j8
tail -n 5 build.log
ninja install > install.log 2>&1; echo "install 結束碼 $?"
```

- 編譯時間約 20～40 分鐘（估計；`-j8` 時更久）。
- 結束碼不是 0 時，Claude 用 `grep -n -m 20 "error" build.log` 找第一個錯誤。
- 想看進度：另開終端機執行 `tail -n 1 ~/src/colmap-4.2.1/build-gpu/build.log`，會顯示 `[目前/總數]`。

## 7. 路線 B：Ceres + cuDSS，再編 COLMAP

先完成 5.1 的第 3 步（`libcudss-dev`）。

### 7.1 編 Ceres（master）

```bash
conda activate colmap-gpu
cd ~/src
git clone https://github.com/ceres-solver/ceres-solver.git
cd ceres-solver
git log -1 --format="%H %cd" > ~/ceres_gpu_src.txt
grep -n "option(" CMakeLists.txt >> ~/ceres_gpu_src.txt     # 確認 CUDA 的選項名稱

mkdir -p build-gpu && cd build-gpu
export CUDAHOSTCXX=$CXX
cmake .. -GNinja $CMAKE_ARGS \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=$HOME/opt/ceres-cudss \
    -DCMAKE_PREFIX_PATH=$CONDA_PREFIX \
    -DCMAKE_INSTALL_RPATH=$CONDA_PREFIX/lib \
    -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=ON \
    -DCMAKE_CUDA_COMPILER=$CONDA_PREFIX/bin/nvcc \
    -DCMAKE_CUDA_ARCHITECTURES=120 \
    -DCMAKE_CUDA_HOST_COMPILER=$CXX \
    -DUSE_CUDA=ON \
    -DBUILD_SHARED_LIBS=ON \
    -DBUILD_TESTING=OFF -DBUILD_EXAMPLES=OFF -DBUILD_BENCHMARKS=OFF \
    > cmake.log 2>&1; echo "cmake 結束碼 $?"
grep -n -i -E "cuda|cudss|abseil|absl|glog|eigen" cmake.log | head -40
```

`cmake.log` 必須顯示有找到 cuDSS；若出現 `CERES_NO_CUDSS` 或找不到 cuDSS，先停下來。
這時編出來的 Ceres 仍然只能用 CPU 跑 sparse BA。

```bash
ninja -j16 > build.log 2>&1; echo "ninja 結束碼 $?"
ninja install > install.log 2>&1; echo "install 結束碼 $?"
```

注意：
- CUDA 開關的名稱以 `~/ceres_gpu_src.txt` 為準。目前是 `USE_CUDA`，舊文件也有其他寫法。
- cuDSS 以 CMake CONFIG 套件尋找，conda 的 `libcudss-dev` 會提供 config 檔。
- Ceres master 支援 cuDSS 0.7 / 0.8；conda-forge 上若只解到 0.6.x，可能太舊。
- Eigen：環境裡是 5.0.1，conda-forge 的 Ceres 2.2 也用它編，應可用。
- **相容性風險**：Ceres master 的記錄功能可能已從 glog 改為 abseil（未確認）。
  若 cmake 要求 abseil，或之後 COLMAP 4.2.1 連結這份 Ceres 時出現 `LOG`、`CHECK` 巨集衝突，
  代表 COLMAP 4.2.1 與這份 Ceres 不相容，停在路線 A 即可，不要硬改原始碼。

### 7.2 讓 COLMAP 用這份 Ceres

用另一個 build 目錄與安裝位置，不覆蓋路線 A：

```bash
cd ~/src/colmap-4.2.1
mkdir -p build-cudss && cd build-cudss
export CUDAHOSTCXX=$CXX
cmake .. -GNinja $CMAKE_ARGS \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=$HOME/opt/colmap-cudss \
    -DCMAKE_PREFIX_PATH="$HOME/opt/ceres-cudss;$CONDA_PREFIX" \
    -DCeres_DIR=$HOME/opt/ceres-cudss/lib/cmake/Ceres \
    -DCMAKE_INSTALL_RPATH="$HOME/opt/ceres-cudss/lib;$CONDA_PREFIX/lib" \
    -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=ON \
    -DCMAKE_CUDA_COMPILER=$CONDA_PREFIX/bin/nvcc \
    -DCMAKE_CUDA_ARCHITECTURES=120 \
    -DCMAKE_CUDA_HOST_COMPILER=$CXX \
    -DCUDA_ENABLED=ON -DCASPAR_ENABLED=ON -DTESTS_ENABLED=OFF \
    -DFETCH_POSELIB=OFF -DFETCH_FAISS=OFF -DFETCH_BOOST=OFF -DFETCH_ONNX=OFF \
    > cmake.log 2>&1; echo "cmake 結束碼 $?"
grep -n -i "ceres" cmake.log | head            # 路徑要是 ~/opt/ceres-cudss，不是環境裡的 2.2.0
ninja -j16 > build.log 2>&1; echo "ninja 結束碼 $?"
ninja install > install.log 2>&1; echo "install 結束碼 $?"
```

- `-DCeres_DIR` 的路徑以實際安裝結果為準（`find ~/opt/ceres-cudss -name CeresConfig.cmake`）。
- 2.3.0 與環境裡的 2.2.0 都叫 `libceres.so.4`，所以有兩個陷阱（2026-12-15 實際遇到）：
  1. 標頭檔：conda 的 `CXXFLAGS` 有 `-isystem $CONDA_PREFIX/include`（內有 2.2.0 的標頭）。
     cmake 要加 `-DCMAKE_CXX_FLAGS="-I$HOME/opt/ceres-cudss/include $CXXFLAGS"`、`-DCMAKE_CUDA_FLAGS="-I$HOME/opt/ceres-cudss/include"`
     （`-I` 先於 `-isystem` 搜尋）。
  2. 執行時：conda 的 `LDFLAGS` 有 `-Wl,-rpath,$CONDA_PREFIX/lib` 與 `--disable-new-dtags`，這段排在 `CMAKE_INSTALL_RPATH` 前面，
     所以執行時先找到環境裡的 2.2.0。安裝後要用 patchelf 改 RPATH 的順序：
     ```bash
     conda install -c conda-forge --freeze-installed patchelf
     patchelf --force-rpath --set-rpath "$HOME/opt/ceres-cudss/lib:$CONDA_PREFIX/lib" ~/opt/colmap-cudss/bin/colmap
     readelf -d ~/opt/colmap-cudss/bin/colmap | grep RPATH      # 第一個要是 ~/opt/ceres-cudss/lib
     ```
     重新 `ninja install` 後 RPATH 會被改回來，要再執行一次 patchelf。
- `-DCASPAR_ENABLED=ON` 保留，這份執行檔兩種 GPU BA 都能用。

---

## 8. 驗證（要等訓練結束、GPU 空出來再跑）

以下都是使用者執行；跑完回覆「執行完畢」，Claude 再讀輸出。路線 B 把 `B` 換成 `~/opt/colmap-cudss/bin/colmap`。

### 8.1 執行檔本身

```bash
conda activate colmap-gpu
B=$HOME/opt/colmap-gpu/bin/colmap
{ ldd $B | grep -E "not found|ceres|cudss|cudart|onnx|faiss"
  $B -h | head -3
  $B mapper -h | grep -E "ba_use_gpu|ba_gpu_index|backend"
} > ~/colmap_gpu_verify.txt 2>&1
cat ~/colmap_gpu_verify.txt
```

預期結果：
- 沒有 `not found`；
- 版本是 4.2.1，且標示有 CUDA；
- mapper 有 `ba_local_backend`、`ba_global_backend`（以及 `ba_use_gpu`）。

依 CLAUDE.md 規則 8，參數名稱以 `-h` 的輸出為準。

**不需要 activate 也能跑**（管線會用 `gs3d` 環境呼叫它）：

```bash
conda activate gs3d
ldd $HOME/opt/colmap-gpu/bin/colmap | grep "not found"     # 應該沒有輸出
```

有 `not found` 時，代表 RPATH 沒生效，先停下來。

### 8.2 只跑 mapper：與 CPU 版同一份資料庫比較

用 table_001 sfm run 的資料庫**副本**（3.2 GB），只重跑 mapper，輸出到 `~/gpu_ba_test/`，不碰原 run。
CPU 版的對照：sfm run_20261214_071839，mapper 4 小時 32 分，註冊 1694/1695，平均重投影誤差 0.992 px。

```bash
S=~/115-PracticalComputerVision/1159999_期末專題_server/workspace/runs
DB=$S/08_sfm/table_001/run_20261214_071839/database.db
IMG=$S/07_preprocess/table_001/run_20261214_071811/images
mkdir -p ~/gpu_ba_test/caspar
cp $DB ~/gpu_ba_test/database.db

conda activate colmap-gpu
B=$HOME/opt/colmap-gpu/bin/colmap
# 參數與管線相同（固定內參、max_extra_param），只多了 Caspar 兩個參數
/usr/bin/time -v $B mapper \
    --database_path ~/gpu_ba_test/database.db --image_path $IMG \
    --output_path ~/gpu_ba_test/caspar \
    --Mapper.ba_use_gpu 1 \
    --Mapper.ba_refine_focal_length 0 --Mapper.ba_refine_principal_point 0 \
    --Mapper.ba_refine_extra_params 0 --Mapper.max_extra_param 1e9 \
    --Mapper.ba_local_backend CASPAR --Mapper.ba_global_backend CASPAR \
    --log_target stderr > ~/gpu_ba_test/caspar.log 2>&1; echo "結束碼 $?"

$B model_analyzer --path ~/gpu_ba_test/caspar/0 > ~/gpu_ba_test/caspar_analyzer.txt 2>&1
$B model_analyzer --path $S/08_sfm/table_001/run_20261214_071839/sparse/0 > ~/gpu_ba_test/cpu_analyzer.txt 2>&1
```

- 跑的時候可以另開終端機看 `nvidia-smi`，應該有 colmap 程序在用 GPU。
- 路線 B：去掉兩個 `CASPAR` 參數，輸出改到 `~/gpu_ba_test/cudss`。
- 若 4.2.1 的 `ba_*_backend` 名稱與上面不同，以 8.1 的 `-h` 為準。

要比較的項目：

| 項目 | 看哪裡 | 期望 |
|---|---|---|
| GPU 有沒有真的用到 | `caspar.log` 沒有 `without cuDSS` / `without CASPAR_ENABLED`；`nvidia-smi` | 有用到 |
| 時間 | `/usr/bin/time` 的 Elapsed | 明顯短於 4 小時 32 分 |
| 註冊張數 | `*_analyzer.txt` | 與 CPU 版相近（1694/1695） |
| 平均重投影誤差 | `*_analyzer.txt` | 不明顯變差（CPU 版 0.992 px，門檻 < 1.0 px） |
| 模型數 | `~/gpu_ba_test/caspar/` 底下的資料夾數 | 1 個 |

Caspar 是否支援管線用到的設定，要在這一步確認：
- 固定內參（三個 `--Mapper.ba_refine_*` 0）；
- `--Mapper.max_extra_param 1e9`（標定的 k2 ≈ −1.1、k3 ≈ 1.8）；
- rig 約束（table_001 關閉 rig，這一步驗不到；之後用 rig 的場景要另外驗）。

不支援時可能報錯，或默默改回 Ceres，所以要看 log，不能只看時間。

#### 8.2 實測結果（2026-12-15，路線 A，table_001 run_20261214_071839 的資料庫副本）

編譯：`~/opt/colmap-gpu/bin/colmap`（COLMAP 4.2.1 commit bd1fcf6，CUDA 12.9.86，sm_120，Caspar f32），
colmap-gpu 與 gs3d 環境都沒有 `not found`。實際多裝了 `fmt`（12.2.1，見第 10 節）。

| 項目 | CPU 版（Ceres） | Caspar |
|---|---|---|
| mapper 時間 | 4 小時 32 分 | 11 分 46 秒 |
| 註冊 | 1694 / 1695 | 1694 / 1695 |
| 3D 點 | 409,113 | 505,695 |
| 平均軌跡長度 | 15.49 | 12.36 |
| 平均重投影誤差 | 0.992 px | **1.279 px（超過 1.0 px 門檻）** |
| GPU 使用率（nvidia-smi 每 30 秒） | — | **全程 0%** |

**結論：Caspar 在本專題不能用。**
- COLMAP 4.2.1 的 Caspar 只支援 `SIMPLE_RADIAL` 與 `PINHOLE` 兩種相機模型
  （`src/colmap/estimators/bundle_adjustment_caspar.cc`）。
- 本專題用標定的 `FULL_OPENCV`。log 有 854 萬行 `Skipping external observation with unsupported camera model: FULL_OPENCV`、
  1,764 次 `No residuals to optimize`：**每次 BA 都把全部觀測跳過，等於完全沒有做 BA**。
- 所以時間短是因為沒做 BA，不是 GPU 加速；重投影誤差變差、軌跡變短也是同一個原因。
- 不會報錯、結束碼 0，只看結束碼或時間會誤判。

可行的後續（需要使用者決定）：
1. 路線 B（Ceres + cuDSS）：Ceres 支援所有相機模型，管線不用改。
2. 先把影像依標定去畸變成 `PINHOLE`，sfm 用固定內參的 `PINHOLE` 跑 Caspar：要改 preprocess / sfm，需要計劃書。
3. 維持 CPU 版。

#### 8.2 實測結果之二（2026-12-15，路線 B：Ceres 2.3.0 master 80ab694 + cuDSS 1.0.0.35）

執行檔 `~/opt/colmap-cudss/bin/colmap`（RPATH 已用 patchelf 修正，見 7.2 節），參數與管線相同（`--Mapper.ba_use_gpu 1`）。
log 沒有 `without cuDSS` 警告，BA 確實走 cuDSS。

| 項目 | CPU 版（conda Ceres 2.2.0） | 路線 B（Ceres 2.3.0 + cuDSS） |
|---|---|---|
| mapper 時間 | 4 小時 32 分 | **5 小時 22 分（較慢）** |
| 註冊 900 / 1,200 / 1,500 張 | 47 分 / 1 時 29 分 / 2 時 47 分 | 58 分 / 1 時 44 分 / 3 時 29 分 |
| 註冊 | 1694 / 1695 | 1694 / 1695 |
| 3D 點 | 409,113 | 409,071 |
| 平均軌跡長度 | 15.49 | 15.49 |
| 平均重投影誤差 | 0.992 px | 0.992 px |
| CPU 使用率（執行中抽查） | 約 1,650% | 約 320% |
| GPU 使用率（每 30 秒取樣 646 次） | — | 平均 1.2%，只有 11 次 > 0% |

**結論：在本專題的資料量（約 1,700 張）下，GPU BA 沒有幫助，反而慢約 18%。**
- 結果與 CPU 版幾乎相同，所以 GPU 版本身是正確的。
- GPU 只在全域 BA 的線性求解時短暫使用；mapper 大部分時間在 CPU 上做註冊、三角化、局部 BA，
  而且 GPU 版執行時 CPU 平行度較低（原因未確認）。
- **管線維持用 conda 版 COLMAP（CPU BA）**，不切換 `colmap.bin`。
- 待測（2026-12-21，未排程）：資料量更大時整體 BA 佔 mapper 時間的比例變高（table_002 的 3,396 張約 84%），
  結論可能不同。重測的做法見 PLAN.md 第 8.1 節。

### 8.3 用 gs3d 跑完整的 sfm + align（不改程式、不更新 latest）

> 2026-12-15：路線 A 的 Caspar 不支援 FULL_OPENCV（見 8.2 實測結果），本節只適用於路線 B，或改成 PINHOLE 之後。

8.2 通過後再做。用 `--set` 臨時換執行檔，並加一個只在本次有效的設定組把 Caspar 參數傳給 mapper；
`--no-latest` 讓結果不取代現有的 latest。

```bash
conda activate gs3d
cd ~/115-PracticalComputerVision/1159999_期末專題_server
gs3d run sfm --scene table_001 --no-latest \
    --set pipeline.colmap.bin=$HOME/opt/colmap-gpu/bin/colmap \
    --set 'pipeline.colmap.presets.caspar={mapper_args: [--Mapper.ba_local_backend, CASPAR, --Mapper.ba_global_backend, CASPAR]}' \
    --set pipeline.colmap.preset=caspar \
    > workspace/t1_sfm_caspar.log 2>&1; echo "結束碼 $?"
```

- 會重跑特徵擷取與配對（約 13 分鐘），再跑 mapper。輸出是新的 sfm run，原本的 run 不受影響。
- 路線 B：`bin` 改 `~/opt/colmap-cudss/bin/colmap`，去掉兩個 `presets` / `preset` 的 `--set`
  （sfm 本來就傳 `--Mapper.ba_use_gpu 1`）。
- 若 `--set` 不接受新的設定組名稱（設定檢查錯誤，結束碼 1），回報錯誤訊息，改由 Claude 寫計劃書處理。
- 完成後 Claude 讀 `workspace/t1_sfm_caspar.log`，再提供 align 的指令（`--input-run` 指定新的 sfm run、`--no-latest`），
  比較相機間距與 CPU 版（368.8 mm，實測 370.0 mm）。
- stats.json 的 `gpu_used.mapper` 依 log 中有沒有「改用 CPU」的警告判斷；用 Caspar 時沒有這類警告，會記為 GPU。

## 9. 接到管線之前（需要使用者同意）

驗證通過後，要讓 `gs3d` 預設用新 COLMAP：

1. **換執行檔路徑**：`configs/pipeline.yaml` 的 `colmap.bin` 改指向新的執行檔。這是設定變更，要使用者同意。
2. **Caspar 參數**（路線 A）：
   - 可以在 `pipeline.yaml` 的 `colmap.presets` 加一個設定組，或改成預設傳入；
   - 怎麼做由使用者決定。若要改程式（例如新增 `colmap.ba_backend` 設定），依規則先寫計劃書。
3. **路線 B** 不需要改參數：sfm 已經傳 `--Mapper.ba_use_gpu 1`，換執行檔即可。

另外：
- **parity 測試**：box_001 的 parity 是和原資料夾的 CPU 結果比較。GPU BA（尤其 float32 的 Caspar）結果不會逐位相同。
  切換前要先確認 parity 的容差是否仍然通過。若不通過，回報數據，由使用者決定，不能自行放寬門檻。
- **保留舊環境**：`colmap` 環境保留不動，隨時可以切回。
- 文件要同步更新：CLAUDE.md 第 2 節（目前寫「BA 只能用 CPU」）、README、CHANGELOG。

## 10. 常見問題

| 症狀 | 原因 | 處理 |
|---|---|---|
| `unsupported GNU version! gcc versions later than 14 are not supported` | nvcc 抓到系統 gcc 15 | 確認 `CXX` 是 conda 的 g++ 14；`CUDAHOSTCXX=$CXX` |
| `nvcc fatal: Unsupported gpu architecture 'compute_120'` | nvcc 低於 12.8 | 確認 `nvcc --version` 是 12.9 |
| cmake 找不到 Boost / CGAL | 沒裝標頭檔套件 | 確認 `libboost-devel`、`cgal-cpp` 已裝 |
| `Could not find a package configuration file provided by "fmt"`（由 OpenImageIOConfig.cmake 引起） | OpenImageIO 的標頭檔要用外部的 fmt（`fmt::fmt-header-only`），clone 來的環境沒有 | `conda install -c conda-forge --freeze-installed fmt`，刪掉 build 目錄重設（2026-12-15 實際遇到） |
| `Could NOT find boost_system` | Boost 1.90 的 system 已是純標頭，沒有獨立的 config | 只是訊息，可忽略 |
| cmake 找不到 PoseLib / faiss / onnxruntime | 4.2.1 找套件的方式與 main 不同 | 該項的 `FETCH_*` 改回 `ON`（需要聯網） |
| 連結時找到 `/usr/lib` 的函式庫，出現 glibc 符號錯誤 | 沒有帶 `$CMAKE_ARGS` | 重新 `conda activate colmap-gpu`，確認 `CMAKE_ARGS` 不是空的，刪掉 build 目錄重設 |
| 執行時 `error while loading shared libraries` | RPATH 沒設好 | 檢查 `ldd`；回報給 Claude |
| 編譯中途被 kill，或系統卡住 | nvcc 平行編譯記憶體不足 | 改 `ninja -j8` |
| Ceres 的 `cmake.log` 有 `CERES_NO_CUDSS` | 找不到 cuDSS 的 CMake config | 確認裝了 `libcudss-dev`，`CMAKE_PREFIX_PATH` 有 `$CONDA_PREFIX` |
| mapper log 仍有 `without CASPAR_ENABLED` | 跑到 conda 版的 colmap | 用完整路徑 `~/opt/colmap-gpu/bin/colmap` |

## 11. 參考資料

- Ceres 安裝文件（CUDA / cuDSS）：https://ceres-solver.readthedocs.io/latest/installation.html
- COLMAP 安裝文件：https://colmap.github.io/install.html
- COLMAP 變更紀錄（4.1.0 加入 Caspar）：https://colmap.github.io/changelog.html
- COLMAP 4.1.0 Caspar 報導：https://radiancefields.com/colmap-4.1.0-ships-caspar-gpu-bundle-adjustment-and-native-360-reconstruction
- COLMAP CMake 原始碼（`CASPAR_ENABLED`、`CASPAR_USE_DOUBLE`、Caspar 架構 ≥ 75、`FETCH_*`）：
  https://github.com/colmap/colmap/blob/main/CMakeLists.txt、`cmake/FindDependencies.cmake`、`src/thirdparty/CMakeLists.txt`
- CUDA 12.8 起支援 sm_120：https://docs.nvidia.com/cuda/archive/12.8.0/cuda-toolkit-release-notes/index.html
- cuDSS：https://developer.nvidia.com/cudss；conda 套件：https://anaconda.org/conda-forge/libcudss-dev
