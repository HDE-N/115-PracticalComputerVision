"""`gs3d doctor`：檢查執行環境（Python、套件、CUDA、gsplat、OpenCV ArUco、COLMAP、ffmpeg、設定、硬碟）。

- 只讀取與 import，不執行 COLMAP 或訓練；COLMAP 只確認執行檔存在且可執行。
- 等級：ok、warn（可以執行，但部分功能受影響）、fail（主要步驟無法執行）。有 fail 時結束碼 1。

程式來源：
  ① Python 標準函式庫 importlib、shutil、os、sys；PyTorch torch.cuda（裝置資訊）；OpenCV cv2.aruco；
     imageio-ffmpeg get_ffmpeg_exe
  ② GPU 資訊：core/gpu.py 的 gpu_info（移植自原資料夾 S10/train.py，M3 起共用）；
     numpy 版本固定 1.26.4 見 CLAUDE.md 第 2 節
  ③ 自行撰寫
"""

from __future__ import annotations

import importlib
import os
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.core.gpu import gpu_info
from gs3d_pipeline.runtime.errors import ConfigError
from gs3d_pipeline.runtime.paths import ProjectPaths

NUMPY_PINNED = "1.26.4"
MIN_FREE_GB = 20.0
MIN_PYTHON = (3, 10)


@dataclass(frozen=True)
class Finding:
    name: str
    level: str          # ok | warn | fail
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _version(module: str) -> tuple[Any | None, str]:
    try:
        mod = importlib.import_module(module)
    except Exception as e:                       # 套件壞掉時可能丟各種例外，全部當作「無法 import」
        return None, f"無法 import：{type(e).__name__}: {e}"
    return mod, str(getattr(mod, "__version__", "?"))


def _check_python() -> Finding:
    v = sys.version_info
    ok = (v.major, v.minor) >= MIN_PYTHON
    return Finding("Python", "ok" if ok else "fail", f"{sys.version.split()[0]}（{sys.executable}）")


def _check_packages() -> list[Finding]:
    out: list[Finding] = []
    mod, ver = _version("numpy")
    if mod is None:
        out.append(Finding("numpy", "fail", ver))
    else:
        out.append(Finding("numpy", "ok" if ver == NUMPY_PINNED else "warn",
                           ver if ver == NUMPY_PINNED else f"{ver}（gs3d 環境固定 {NUMPY_PINNED}）"))
    for name, level in (("yaml", "fail"), ("pydantic", "fail"), ("scipy", "fail"), ("sklearn", "fail"),
                        ("tensorly", "warn")):
        mod, ver = _version(name)
        detail = ver if mod is not None else ver + ("（bilagrid 設定組需要）" if name == "tensorly" else "")
        out.append(Finding(name, "ok" if mod is not None else level, detail))
    return out


def _check_torch() -> list[Finding]:
    torch, ver = _version("torch")
    if torch is None:
        return [Finding("PyTorch", "fail", ver)]
    out = [Finding("PyTorch", "ok", f"{ver}（CUDA {getattr(torch.version, 'cuda', None)}）")]
    info = gpu_info()                         # M3：與 train 的 stats.json 同一個函式（core/gpu.py）
    if not info.get("cuda"):
        out.append(Finding("CUDA GPU", "fail", f"{info.get('error')}（訓練、kNN、渲染都需要 GPU）"))
        return out
    out.append(Finding("CUDA GPU", "ok", f"{info['name']}，{info['memory_gb']:.0f} GB，compute {info['capability']}，"
                                         f"{info['n_gpus']} 張"))
    return out


def _check_gsplat(paths: ProjectPaths, gsplat_dir: str | None) -> list[Finding]:
    mod, ver = _version("gsplat")
    out = [Finding("gsplat", "ok" if mod is not None else "fail", ver)]
    if gsplat_dir is not None:
        trainer = paths.in_root(gsplat_dir) / "examples" / "simple_trainer.py"
        out.append(Finding("gsplat simple_trainer.py", "ok" if trainer.is_file() else "fail", trainer.as_posix()))
    return out


def _check_opencv() -> Finding:
    cv2, ver = _version("cv2")
    if cv2 is None:
        return Finding("OpenCV", "fail", ver)
    # [引用] OpenCV 4.7+ 的 cv2.aruco.CharucoDetector（S9 偵測 ChArUco 角點）
    has = hasattr(cv2, "aruco") and hasattr(cv2.aruco, "CharucoDetector")
    note = "（含 cv2.aruco）" if has else "（沒有 cv2.aruco.CharucoDetector）"
    return Finding("OpenCV", "ok" if has else "fail", ver + note)


def _check_colmap(paths: ProjectPaths, bin_: str | None) -> Finding:
    if bin_ is None:
        return Finding("COLMAP", "fail", "設定讀取失敗，無法確認 pipeline.colmap.bin")
    p = paths.in_root(bin_)
    found = p if p.is_file() else (Path(w) if (w := shutil.which(bin_)) else None)
    if found is None:
        return Finding("COLMAP", "fail", f"找不到執行檔 {bin_}（configs/pipeline.yaml 的 colmap.bin）")
    if not os.access(found, os.X_OK):
        return Finding("COLMAP", "fail", f"{found} 不可執行")
    return Finding("COLMAP", "ok", found.as_posix())


def _check_ffmpeg() -> Finding:
    w = shutil.which("ffmpeg")
    if w:
        return Finding("ffmpeg", "ok", w)
    mod, _ = _version("imageio_ffmpeg")
    if mod is not None:
        try:
            return Finding("ffmpeg", "ok", f"{mod.get_ffmpeg_exe()}（imageio-ffmpeg）")
        except Exception as e:
            return Finding("ffmpeg", "warn", f"imageio-ffmpeg 找不到執行檔：{e}")
    return Finding("ffmpeg", "warn", "找不到（影片匯入 M6 才需要）")


def _check_disk(paths: ProjectPaths) -> Finding:
    target = paths.workspace if paths.workspace.exists() else paths.root
    free = shutil.disk_usage(target).free / 1e9
    return Finding("硬碟剩餘空間", "ok" if free >= MIN_FREE_GB else "warn",
                   f"{free:.0f} GB（{target.as_posix()}；建議至少 {MIN_FREE_GB:.0f} GB）")


def run_diagnostics(paths: ProjectPaths) -> list[Finding]:
    out: list[Finding] = [_check_python(), *_check_packages(), *_check_torch(), _check_opencv()]
    colmap_bin: str | None = None
    gsplat_dir: str | None = None
    try:
        cfg = load_config(paths)
        colmap_bin = cfg.model.pipeline.colmap.bin
        gsplat_dir = cfg.model.pipeline.trainer.gsplat_dir
        out.append(Finding("設定檔", "ok", f"{paths.rel(paths.config_dir)}（雜湊 {cfg.hash[:12]}）"))
        if not cfg.model.rig.profiles:
            out.append(Finding("rig.yaml", "warn", "沒有標定結果：S8 會讓 COLMAP 自行估計內參"))
    except ConfigError as e:
        out.append(Finding("設定檔", "fail", str(e)))
    out += _check_gsplat(paths, gsplat_dir)
    out += [_check_colmap(paths, colmap_bin), _check_ffmpeg(), _check_disk(paths)]
    out.append(Finding("專案 / 工作區", "ok", f"{paths.root.as_posix()} / {paths.workspace.as_posix()}"))
    return out
