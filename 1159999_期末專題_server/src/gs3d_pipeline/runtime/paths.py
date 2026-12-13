"""專案根目錄與工作區的位置。

- 專案根目錄（內含 configs/、web/）：
  依序取 --root、環境變數 GS3D_ROOT、套件所在的原始碼目錄（editable 安裝），
  再從目前目錄往上找含 configs/ 與 pyproject.toml 的資料夾。
- 工作區（原始資料與 run 的輸出，不上傳 git）：依序取 --workspace、環境變數 GS3D_WORKSPACE、<專案>/workspace。

程式來源：
  ① Python 標準函式庫 pathlib、os.environ、dataclasses
  ③ 自行撰寫（原資料夾以 PROJECT_DIR 常數表示，本專案改為可設定的工作區）
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from gs3d_pipeline.runtime.errors import ConfigError

ENV_ROOT = "GS3D_ROOT"
ENV_WORKSPACE = "GS3D_WORKSPACE"


def _is_project_root(p: Path) -> bool:
    return (p / "configs").is_dir() and (p / "pyproject.toml").is_file()


def find_project_root(start: Path | None = None) -> Path:
    env = os.environ.get(ENV_ROOT)
    if env:
        p = Path(env).expanduser().resolve()
        if not (p / "configs").is_dir():
            raise ConfigError(f"環境變數 {ENV_ROOT}={env} 底下沒有 configs/")
        return p
    pkg_root = Path(__file__).resolve().parents[3]          # src/gs3d_pipeline/runtime/paths.py → 專案根目錄
    if _is_project_root(pkg_root):
        return pkg_root
    cur = (start or Path.cwd()).resolve()
    for p in (cur, *cur.parents):
        if _is_project_root(p):
            return p
    raise ConfigError(f"找不到專案根目錄（含 configs/ 與 pyproject.toml）；請用 --root 或環境變數 {ENV_ROOT} 指定")


@dataclass(frozen=True)
class ProjectPaths:
    root: Path
    workspace: Path

    @classmethod
    def discover(cls, root: Path | None = None, workspace: Path | None = None) -> ProjectPaths:
        r = Path(root).expanduser().resolve() if root else find_project_root()
        if not (r / "configs").is_dir():
            raise ConfigError(f"{r} 底下沒有 configs/（--root 應指向專案根目錄）")
        env_ws = os.environ.get(ENV_WORKSPACE)
        if workspace:
            ws = Path(workspace).expanduser()
        elif env_ws:
            ws = Path(env_ws).expanduser()
        else:
            ws = r / "workspace"
        ws = ws if ws.is_absolute() else (r / ws)
        return cls(root=r, workspace=ws.resolve())

    @property
    def config_dir(self) -> Path:
        return self.root / "configs"

    @property
    def runs_dir(self) -> Path:
        return self.workspace / "runs"

    @property
    def data_dir(self) -> Path:
        return self.workspace / "data"

    @property
    def imports_file(self) -> Path:
        return self.workspace / "imports.json"

    @property
    def pipelines_dir(self) -> Path:
        """流程紀錄：pipelines/<scene>/run_*（M4）。"""
        return self.workspace / "pipelines"

    def in_root(self, p: str | Path) -> Path:
        """設定中的相對路徑（工具、網頁）→ 相對於專案根目錄；~ 與絕對路徑照原樣。"""
        q = Path(str(p)).expanduser()
        return q if q.is_absolute() else (self.root / q)

    def in_workspace(self, p: str | Path) -> Path:
        """設定中的相對路徑（資料、輸出）→ 相對於工作區。"""
        q = Path(str(p)).expanduser()
        return q if q.is_absolute() else (self.workspace / q)

    def ws_rel(self, p: Path) -> str:
        """stats.json 記錄用的路徑：相對於工作區；不在工作區內時為絕對路徑（docs/data_contracts.md 第 8 節）。"""
        p = Path(p)
        try:
            return p.relative_to(self.workspace).as_posix()
        except ValueError:
            return p.as_posix()

    def rel(self, p: Path) -> str:
        """log 用的短路徑：在專案內就相對於專案根目錄，否則相對於工作區，都不是時回傳絕對路徑。"""
        p = Path(p)
        for base in (self.root, self.workspace):
            try:
                return p.relative_to(base).as_posix()
            except ValueError:
                continue
        return p.as_posix()
