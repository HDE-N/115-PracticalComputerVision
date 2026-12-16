"""部署到 GitHub Pages（M8d，PLAN.md 第 5.18 節；做法見 docs/deploy.md）。

`gs3d deploy` 與網頁的部署頁共用。把 export run 的 `site/` 複製到 `deploy.target_dir/<場景>/`
（GitHub Pages 儲存庫的本機資料夾），更新首頁 `index.html`（場景列表）與 `gs3d_deploy.json`，
並在 export run 的 `deploys.jsonl` 附加一行（格式見 docs/data_contracts.md 第 19 節）。git 由使用者執行。
- 先做完全部檢查（plan_deploy），任何一項沒過就停止，不寫任何檔案；`--dry-run` 只做檢查。
- 複製：先到 `.<場景>.tmp/`，檢查完整後才換掉舊的 `<場景>/`（舊的先改名成 `.<場景>.old/`，換好再刪）。
  複製的是實際檔案（不是硬連結）：Pages 儲存庫與 run 資料夾互不影響。
- 首頁只在「沒有 index.html」或「是 gs3d 產生的（含 INDEX_MARKER）」時才寫；使用者自己的首頁不動。
- 大小上限是模組常數（測試可以改）；同一時間只能一個部署（workspace/deploy.lock）。

程式來源：
  ① Python 標準函式庫 shutil（copytree、rmtree、disk_usage）、fcntl.flock、os.walk、html.escape、shlex
     [引用] GitHub 文件「About large files on GitHub」：單一檔案超過 100 MiB 會被擋、超過 50 MiB 警告；
     「GitHub Pages limits」：發布的網站最大 1 GB、來源儲存庫建議 1 GB 以下（2026-12-16 查）
  ② 本專題既有模組：steps/export（check_site：site/ 的完整性）、runtime/run（run 解析、狀態、匯入判斷）、
     runtime/io（原子寫入、jsonl）、adapters/pi（SCENE_RE：場景名稱規則）、config/schema（DeployConfig）
  ③ 自行撰寫（M8d，2026-12-16）
"""

from __future__ import annotations

import contextlib
import fcntl
import html
import os
import shlex
import shutil
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.adapters.pi import SCENE_RE
from gs3d_pipeline.config.schema import DeployConfig
from gs3d_pipeline.runtime.errors import ConfigError, Gs3dError, InputError, RunStateError
from gs3d_pipeline.runtime.io import append_jsonl, read_json_or, write_json_atomic, write_text_atomic
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import RUN_NAME_RE, is_imported, list_runs, resolve_run, run_status
from gs3d_pipeline.steps.export import check_site

SCHEMA_VERSION = 1
MIB = 1024 ** 2
MAX_FILE_BYTES = 100 * MIB              # GitHub：超過的檔案 push 會被擋
WARN_FILE_BYTES = 50 * MIB              # GitHub：超過時 push 會警告（照常成功）
MAX_SITE_BYTES = 1_000_000_000          # GitHub Pages：發布的網站最大 1 GB（.git 以外）
WARN_GIT_BYTES = 1_000_000_000          # GitHub：來源儲存庫建議 1 GB 以下
SPACE_FACTOR = 1.1                      # 剩餘空間至少要複製大小的幾倍
INDEX_MARKER = "gs3d-deploy-index"      # gs3d 產生的首頁裡的標記
RECORD_FILE = "gs3d_deploy.json"        # <target_dir>/：每個場景目前部署的 run
HISTORY_FILE = "deploys.jsonl"          # export run 資料夾：部署歷史
LOCK_FILE = "deploy.lock"               # 工作區：同一時間只能一個部署

Out = Callable[[str], None]


# ---------------------------------------------------------------- 小工具
def fmt_bytes(n: int | None) -> str:
    if n is None:
        return "—"
    if n >= 1e9:
        return f"{n / 1e9:.2f} GB"
    if n >= 1e5:
        return f"{n / 1e6:.1f} MB"
    return f"{n / 1e3:.1f} KB" if n >= 1e3 else f"{n} B"


def tree_bytes(root: Path, skip: Collection[str] = ()) -> int:
    """root 底下所有檔案的大小（不跟隨符號連結）；skip：第一層要略過的名稱。"""
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        if Path(dirpath) == root:
            dirnames[:] = [d for d in dirnames if d not in skip]
            filenames = [f for f in filenames if f not in skip]
        for f in filenames:
            with contextlib.suppress(OSError):
                total += (Path(dirpath) / f).lstat().st_size
    return total


def scene_url(base_url: str | None, scene: str) -> str | None:
    return None if not base_url else f"{base_url.rstrip('/')}/{scene}/"


def is_gs3d_index(p: Path) -> bool:
    try:
        return INDEX_MARKER in p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


# ---------------------------------------------------------------- 目標資料夾
def resolve_target(paths: ProjectPaths, cfg: DeployConfig) -> Path:
    """deploy.target_dir → 絕對路徑；未設定、不存在、在本專案或其他 git 儲存庫裡面時停止。"""
    if cfg.target_dir is None:
        raise ConfigError("尚未設定 deploy.target_dir（configs/pipeline.yaml；做法見 README「部署到 GitHub Pages」）")
    t = Path(cfg.target_dir).expanduser()
    if not t.is_absolute():
        raise ConfigError(f"deploy.target_dir 要是絕對路徑或 ~/…：{cfg.target_dir}")
    if not t.is_dir():
        raise InputError(f"deploy.target_dir 不存在或不是資料夾：{t}（先 git clone GitHub Pages 的儲存庫）")
    t = t.resolve()
    for name, base in (("專案", paths.root.resolve()), ("工作區", paths.workspace.resolve())):
        if t == base or base in t.parents:
            raise InputError(f"deploy.target_dir 不能在本{name}裡面：{t}")
        if t in base.parents:
            raise InputError(f"deploy.target_dir 不能包含本{name}：{t}")
    outer = next((q for q in t.parents if (q / ".git").exists()), None)
    if outer is not None:
        raise InputError(f"deploy.target_dir 在 git 儲存庫 {outer} 裡面：{t}（模型不要 commit 進其他儲存庫；"
                         "請 clone 到其他位置）")
    return t


def read_record(target: Path) -> dict[str, Any]:
    """<target_dir>/gs3d_deploy.json；沒有時是空的紀錄。"""
    p = target / RECORD_FILE
    try:
        data = read_json_or(p, None)
    except (OSError, ValueError) as e:
        raise InputError(f"{p} 讀不到或格式錯誤：{e}") from None
    if data is None:
        return {"schema_version": SCHEMA_VERSION, "scenes": {}}
    if not isinstance(data, dict) or not isinstance(data.get("scenes"), dict):
        raise InputError(f"{p} 格式不對（要有 scenes）")
    return data


# ---------------------------------------------------------------- export run
@dataclass(frozen=True)
class ExportSite:
    run_dir: Path
    site: Path
    splat: Path
    files: tuple[tuple[str, int], ...]           # (相對於 site/ 的路徑, 大小)
    description: str

    @property
    def bytes(self) -> int:
        return sum(n for _, n in self.files)


def export_site(paths: ProjectPaths, scene: str, run: str | None = None) -> ExportSite:
    """要部署的 export run（預設 latest）：passed、site/ 完整、不是匯入的 run。"""
    if not SCENE_RE.match(scene):
        raise InputError(f"場景名稱不合規定：{scene}")
    if run is not None and run != "latest" and not RUN_NAME_RE.match(run):
        raise InputError(f"--run 要是 export 的 run 名稱（run_YYYYMMDD_HHMMSS）：{run}")
    rd = resolve_run(step_dir(paths.runs_dir, "export", scene), run)
    if is_imported(rd):
        raise InputError(f"export {rd.name} 是從原資料夾匯入的 run（唯讀，不能寫部署紀錄）；請在本專案重新執行 export")
    status, _, _ = run_status(rd)
    if status != "passed":
        raise InputError(f"export {rd.name} 的狀態是 {status}：要 passed 才能部署（site/ 只在通過時產生）")
    stats = read_json_or(rd / "stats.json", None)
    if not isinstance(stats, dict) or not stats.get("site") or not stats.get("splat"):
        raise InputError(f"export {rd.name} 沒有 site/（params.export.site 關閉時不產生）")
    site, splat = rd / "site", rd / str(stats["splat"])
    if not site.is_dir() or not splat.is_file():
        raise InputError(f"export {rd.name} 的 site/ 或 {splat.name} 不見了")
    ok, detail = check_site(site, scene, splat)
    if not ok:
        raise InputError(f"export {rd.name} 的 site/ 不完整：{detail}")
    files = tuple((p.relative_to(site).as_posix(), p.stat().st_size) for p in sorted(site.rglob("*")) if p.is_file())
    web_cfg = read_json_or(site / "assets" / f"{scene}.json", None)
    desc = str(web_cfg.get("description") or "") if isinstance(web_cfg, dict) else ""
    return ExportSite(rd, site, splat, files, desc)


# ---------------------------------------------------------------- 檢查與計劃
@dataclass
class DeployPlan:
    scene: str
    export: ExportSite
    target: Path
    url: str | None
    previous: dict[str, Any] | None              # gs3d_deploy.json 中這個場景目前的紀錄
    write_index: bool                            # 首頁是否由 gs3d 寫
    is_git: bool
    git_bytes: int | None
    site_after: int                              # 部署後整個網站（.git 以外）的大小
    free_bytes: int
    warnings: list[str] = field(default_factory=list)

    @property
    def dest(self) -> Path:
        return self.target / self.scene

    def git_command(self) -> str:
        parts = [self.scene, *(["index.html"] if self.write_index else []), RECORD_FILE, ".nojekyll"]
        msg = f"部署 {self.scene}（{self.export.run_dir.name}）"
        return (f"cd {shlex.quote(str(self.target))} && git add -A {' '.join(shlex.quote(x) for x in parts)} && "
                f"git commit -m {shlex.quote(msg)} && git push")


def plan_deploy(paths: ProjectPaths, cfg: DeployConfig, scene: str, run: str | None = None) -> DeployPlan:
    """部署前的全部檢查（docs/deploy.md 第 4 節）；任何一項沒過 raise，不寫任何檔案。"""
    ex = export_site(paths, scene, run)
    target = resolve_target(paths, cfg)
    warnings: list[str] = []
    git = target / ".git"
    is_git = git.exists()
    git_bytes = tree_bytes(git) if git.is_dir() else None
    if not is_git:
        warnings.append(f"{target} 不是 git 儲存庫（沒有 .git）：檔案照樣複製，但要自己上傳")
    elif git_bytes is not None and git_bytes > WARN_GIT_BYTES:
        warnings.append(f".git 已有 {fmt_bytes(git_bytes)}，超過 GitHub 建議的 1 GB："
                        "每次重新部署都會多一份 .splat，可考慮另開新的儲存庫")
    record = read_record(target)
    prev = record["scenes"].get(scene)
    dest = target / scene
    if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
        raise InputError(f"{dest} 不是資料夾：不覆蓋")
    if dest.exists() and not isinstance(prev, dict):
        raise InputError(f"{dest} 已存在，但不是 gs3d 部署的（{RECORD_FILE} 沒有這個場景）：不覆蓋你的檔案")
    for rel, n in ex.files:
        if n > MAX_FILE_BYTES:
            raise InputError(f"{rel} 有 {fmt_bytes(n)}，超過 GitHub 單一檔案上限 100 MiB（push 會被擋）；"
                             "請調低 params.export.max_size_mb 後重新 export")
        if n > WARN_FILE_BYTES:
            warnings.append(f"{rel} 有 {fmt_bytes(n)}，超過 50 MiB：push 時 git 會警告，但照常成功")
    others = tree_bytes(target, skip={".git", scene, f".{scene}.tmp", f".{scene}.old"})
    site_after = others + ex.bytes
    if site_after > MAX_SITE_BYTES:
        raise InputError(f"部署後整個網站有 {fmt_bytes(site_after)}，超過 GitHub Pages 上限 1 GB"
                         f"（其他場景 {fmt_bytes(others)}）")
    free = shutil.disk_usage(target).free
    if free < ex.bytes * SPACE_FACTOR:
        raise InputError(f"{target} 的剩餘空間 {fmt_bytes(free)} 不夠（要 {fmt_bytes(int(ex.bytes * SPACE_FACTOR))}）")
    idx = target / "index.html"
    write_index = not idx.exists() or is_gs3d_index(idx)
    if not write_index:
        warnings.append("index.html 不是 gs3d 產生的：不更新首頁（場景的網址照常可用）")
    return DeployPlan(scene, ex, target, scene_url(cfg.base_url, scene), prev if isinstance(prev, dict) else None,
                      write_index, is_git, git_bytes, site_after, free, warnings)


def plan_lines(plan: DeployPlan) -> list[str]:
    ex = plan.export
    out = [f"部署 {plan.scene}：export {ex.run_dir.name} → {plan.dest}/",
           f"  [OK] export run：passed，site/ {len(ex.files)} 個檔案，{fmt_bytes(ex.bytes)}",
           f"  [OK] 目標：{plan.target}"
           + (f"（git 儲存庫，.git {fmt_bytes(plan.git_bytes)}）" if plan.is_git else "（不是 git 儲存庫）")]
    if plan.previous is None:
        out.append("  [OK] 第一次部署這個場景")
    else:
        out.append(f"  [OK] 換掉目前部署的 {plan.previous.get('run')}（{plan.previous.get('deployed')}）")
    out.append(f"  [OK] 部署後整個網站 {fmt_bytes(plan.site_after)}（上限 1 GB）；"
               f"剩餘空間 {fmt_bytes(plan.free_bytes)}")
    out.append("  [OK] 首頁 index.html：" + ("更新場景列表" if plan.write_index else "不更新（不是 gs3d 產生的）"))
    out.append("  將複製的檔案：")
    w = max(len(rel) for rel, _ in ex.files)
    out += [f"    {rel:<{w}}  {fmt_bytes(n):>10}" for rel, n in ex.files]
    out += [f"  [提醒] {m}" for m in plan.warnings]
    return out


# ---------------------------------------------------------------- 首頁
def render_index(record: dict[str, Any]) -> str:
    """首頁：已部署的場景列表（連到 <場景>/）。"""
    items = []
    for scene, e in sorted(record.get("scenes", {}).items()):
        if not isinstance(e, dict):
            continue
        name = html.escape(str(scene))
        desc = html.escape(str(e.get("description") or ""))
        when = html.escape(str(e.get("deployed") or "")[:10])
        items.append(f'    <li><a href="{name}/">{name}</a>{"：" + desc if desc else ""}'
                     f'{f" <small>（{when} 更新）</small>" if when else ""}</li>')
    body = "\n".join(items) or "    <li>（還沒有場景）</li>"
    return f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="generator" content="{INDEX_MARKER}">
  <!-- 此頁由 gs3d deploy 產生，每次部署都會重寫。要改成自己的首頁：刪掉上面 generator 那一行，gs3d 就不再更新它。 -->
  <title>3D 重建成果</title>
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 40rem; margin: 2rem auto; padding: 0 1rem;
           line-height: 1.6; }}
    li {{ margin: .4rem 0; }}
    small {{ color: #666; }}
  </style>
</head>
<body>
  <h1>3D 重建成果</h1>
  <p>點選場景開啟 3D 檢視器（可以旋轉、縮放；需要網路載入檢視器程式庫）。</p>
  <ul>
{body}
  </ul>
</body>
</html>
"""


# ---------------------------------------------------------------- 執行
@contextlib.contextmanager
def deploy_lock(paths: ProjectPaths) -> Iterator[None]:
    """同一時間只能一個部署（網頁與終端機共用）；鎖在行程結束時自動釋放。"""
    p = paths.workspace / LOCK_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RunStateError("另一個部署正在進行，請等它結束") from None
        yield


def apply_deploy(plan: DeployPlan, now: datetime | None = None) -> dict[str, Any]:
    """複製、換掉舊的、更新 gs3d_deploy.json 與首頁、附加 deploys.jsonl；回傳這次的紀錄。"""
    t = (now or datetime.now()).isoformat(timespec="seconds")
    target, scene, ex = plan.target, plan.scene, plan.export
    tmp, old = target / f".{scene}.tmp", target / f".{scene}.old"
    for p in (tmp, old):                                 # 上次中途失敗留下的
        if p.exists():
            shutil.rmtree(p)
    shutil.copytree(ex.site, tmp)                         # copy2：實際複製（硬連結也複製內容）
    ok, detail = check_site(tmp, scene, ex.splat)
    if not ok:
        shutil.rmtree(tmp, ignore_errors=True)
        raise InputError(f"複製後的檢查沒過：{detail}（沒有換掉 {scene}/）")
    if plan.dest.exists():
        plan.dest.rename(old)
    tmp.rename(plan.dest)
    if old.exists():
        shutil.rmtree(old)
    if not (target / ".nojekyll").exists():
        write_text_atomic(target / ".nojekyll", "")
    entry = {"run": ex.run_dir.name, "deployed": t, "bytes": ex.bytes, "files": len(ex.files),
             "description": ex.description, "url": plan.url}
    record = read_record(target)
    record["schema_version"] = SCHEMA_VERSION
    record["scenes"][scene] = entry
    write_json_atomic(target / RECORD_FILE, record)
    idx = target / "index.html"
    if plan.write_index and (not idx.exists() or is_gs3d_index(idx)):
        write_text_atomic(idx, render_index(record))
    append_jsonl(ex.run_dir / HISTORY_FILE, {"deployed": t, "target_dir": target.as_posix(), "scene": scene,
                                             "url": plan.url, "bytes": ex.bytes})
    return entry


def deploy(paths: ProjectPaths, cfg: DeployConfig, scene: str, run: str | None = None, *, dry_run: bool = False,
           out: Out = print, now: datetime | None = None) -> dict[str, Any] | None:
    """gs3d deploy：檢查、列出計劃；不是試跑時複製並印出網址與 git 指令。試跑回傳 None。"""
    if dry_run:
        for line in plan_lines(plan_deploy(paths, cfg, scene, run)):
            out(line)
        out("試跑：檢查都通過，沒有複製任何檔案。")
        return None
    with deploy_lock(paths):
        plan = plan_deploy(paths, cfg, scene, run)
        for line in plan_lines(plan):
            out(line)
        entry = apply_deploy(plan, now)
    out(f"已部署：{plan.dest}/（{entry['files']} 個檔案，{fmt_bytes(entry['bytes'])}）")
    if plan.url:
        out(f"網址：{plan.url}（push 後約 1 分鐘更新）")
    else:
        out("網址：未設定 deploy.base_url（configs/pipeline.yaml），不顯示")
    if plan.is_git:
        out("接下來由你執行（上傳到 GitHub）：")
        out(f"  {plan.git_command()}")
    else:
        out(f"{plan.target} 不是 git 儲存庫：請自己把裡面的檔案上傳到 GitHub Pages")
    return entry


# ---------------------------------------------------------------- 網頁的部署頁
def deploy_overview(paths: ProjectPaths, cfg: DeployConfig) -> dict[str, Any]:
    """GET /api/deploy（docs/api.md 第 8 節）：目標的狀態、各場景可部署的 export run 與目前部署的版本。只讀取。"""
    info: dict[str, Any] = {"target_dir": cfg.target_dir, "base_url": cfg.base_url, "ok": False, "error": None,
                            "is_git": False, "site_bytes": None, "git_bytes": None}
    deployed: dict[str, Any] = {}
    try:
        t = resolve_target(paths, cfg)
        deployed = read_record(t)["scenes"]
        git = t / ".git"
        info.update(ok=True, is_git=git.exists(), site_bytes=tree_bytes(t, skip={".git"}),
                    git_bytes=tree_bytes(git) if git.is_dir() else None)
    except Gs3dError as e:
        info["error"] = str(e)
    runs: dict[str, list[dict[str, Any]]] = {}
    for r in list_runs(paths, step="export"):
        site = Path(r.path) / "site"
        if not (site / "index.html").is_file():
            continue
        runs.setdefault(r.scene, []).append({"run": r.run, "status": r.status, "is_latest": r.is_latest,
                                             "created": r.created, "bytes": tree_bytes(site),
                                             "imported": r.imported})
    scenes = [{"scene": s, "runs": sorted(runs.get(s, []), key=lambda x: str(x["run"]), reverse=True),
               "deployed": deployed[s] if isinstance(deployed.get(s), dict) else None}
              for s in sorted(set(runs) | set(deployed))]
    return {"target": info, "scenes": scenes}
