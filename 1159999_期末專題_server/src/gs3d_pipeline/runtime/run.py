"""run 資料夾：建立、latest.txt、解析 --input-run、列出、匯入原資料夾的 run。

規則（沿用原資料夾）：
  - 每次執行一個新資料夾 run_YYYYMMDD_HHMMSS，同一秒重複時加 _2、_3…，不覆寫舊結果。
  - latest.txt 只寫 run 名稱，通過門檻（或 --force-latest）才更新；下一步預設讀它。
匯入（本專案新增）：
  - 原資料夾 output/ 的 run 以符號連結放進工作區，視為唯讀。
  - 用途：新的步驟以原版的上游結果為輸入，逐步比對。

程式來源：
  ① Python 標準函式庫 pathlib、re、datetime
  ② create_run_dir、set_latest、resolve_run 的規則移植自原資料夾 common/core/io_utils.py
  ③ 自行撰寫（匯入、列出、唯讀檢查、原子寫入 latest）
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from gs3d_pipeline.runtime.errors import InputError, RunStateError
from gs3d_pipeline.runtime.io import read_json, read_json_or, write_json_atomic, write_text_atomic
from gs3d_pipeline.runtime.layout import STEPS, StepInfo, step_dir, step_info
from gs3d_pipeline.runtime.paths import ProjectPaths

RUN_NAME_RE = re.compile(r"^run_(\d{8})_(\d{6})(?:_(\d+))?$")
LATEST_FILE = "latest.txt"


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def create_run_dir(sdir: Path, now: datetime | None = None) -> Path:
    """在 sdir 底下建立新的 run 資料夾（名稱不重複）。"""
    sdir = Path(sdir)
    sdir.mkdir(parents=True, exist_ok=True)
    base = f"run_{(now or datetime.now()).strftime('%Y%m%d_%H%M%S')}"
    n = 1
    while True:
        run = sdir / (base if n == 1 else f"{base}_{n}")
        try:
            run.mkdir()
            return run
        except FileExistsError:
            n += 1


def is_imported(run_dir: Path) -> bool:
    """匯入的 run 是指向原資料夾的符號連結。"""
    return Path(run_dir).is_symlink()


def imported_source_root(run_dir: Path) -> Path:
    """匯入的 run 所屬的原資料夾根目錄：實際位置 <根目錄>/output/<NN_步驟>/<scene>/<run> 往上三層。"""
    real = Path(run_dir).resolve()
    if len(real.parents) < 4:
        raise RunStateError(f"匯入的 run 位置不是 <根目錄>/output/<步驟>/<scene>/<run>：{real}")
    return real.parents[3]


def recorded_path(paths: ProjectPaths, run_dir: Path, rel_path: str | Path) -> Path:
    """上游 stats.json 記錄的路徑 → 實際路徑（docs/data_contracts.md 第 8 節）。

    絕對路徑照原樣；相對路徑：匯入的 run 以原資料夾根目錄為基準（原版慣例），本專案的 run 以工作區為基準。
    """
    p = Path(str(rel_path)).expanduser()
    if p.is_absolute():
        return p
    base = imported_source_root(run_dir) if is_imported(run_dir) else paths.workspace
    return base / p


def ensure_writable(run_dir: Path) -> None:
    if is_imported(run_dir):
        raise RunStateError(f"{run_dir} 是匯入的 run（唯讀），不可寫入")


def read_latest(sdir: Path) -> str | None:
    p = Path(sdir) / LATEST_FILE
    if not p.exists():
        return None
    name = p.read_text(encoding="utf-8").strip()
    return name or None


def set_latest(sdir: Path, run_dir: Path) -> None:
    run_dir = Path(run_dir)
    if run_dir.parent.resolve() != Path(sdir).resolve():
        raise RunStateError(f"latest.txt 只能指向同一個步驟資料夾內的 run：{run_dir}")
    write_text_atomic(Path(sdir) / LATEST_FILE, run_dir.name + "\n")


def resolve_run(sdir: Path, ref: str | Path | None = None) -> Path:
    """--input-run 的解析：None / "latest" → latest.txt；run 名稱 → sdir/名稱；路徑（含 /）→ 該路徑。"""
    sdir = Path(sdir)
    if ref is None or str(ref) == "latest":
        name = read_latest(sdir)
        if name is None:
            raise InputError(f"找不到 {sdir / LATEST_FILE}：請先執行該步驟並通過門檻，或以 --input-run 指定 run")
        p = sdir / name
        if not p.is_dir():
            raise InputError(f"latest.txt 指向的 run 不存在：{p}")
        return p
    text = str(ref)
    p = Path(text).expanduser() if ("/" in text or Path(text).is_absolute()) else sdir / text
    if not p.is_dir():
        raise InputError(f"找不到指定的 run：{ref}（找的位置：{p}）")
    return p


# ---------------------------------------------------------------- 列出
@dataclass(frozen=True)
class RunRecord:
    step: str
    scene: str
    run: str
    path: str
    imported: bool
    is_latest: bool
    status: str              # passed | failed | error | running | dry_run | unknown
    exit_code: int | None
    created: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _created_from_name(name: str) -> str | None:
    m = RUN_NAME_RE.match(name)
    if not m:
        return None
    return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").isoformat(timespec="seconds")


def run_status(run_dir: Path) -> tuple[str, int | None, str | None]:
    """(狀態, 結束碼, 建立時間)：有 manifest.json 時以它為準；原資料夾的 run（版本 0）由 checks.json 推斷。"""
    man = read_json_or(run_dir / "manifest.json", None)
    if isinstance(man, dict):
        return str(man.get("status", "unknown")), man.get("exit_code"), man.get("created")
    checks = read_json_or(run_dir / "checks.json", None)
    created = _created_from_name(run_dir.name)
    if not isinstance(checks, dict):
        return "unknown", None, created
    if checks.get("error"):
        return "error", 1, created
    return ("passed", 0, created) if checks.get("passed") else ("failed", 2, created)


def list_runs(paths: ProjectPaths, scene: str | None = None, step: str | None = None) -> list[RunRecord]:
    out: list[RunRecord] = []
    infos: tuple[StepInfo, ...] = (step_info(step),) if step else STEPS
    for info in infos:
        base = paths.runs_dir / info.dir_name
        if not base.is_dir():
            continue
        scenes = [base / scene] if scene else sorted(p for p in base.iterdir() if p.is_dir())
        for sdir in scenes:
            if not sdir.is_dir():
                continue
            latest = read_latest(sdir)
            for rd in sorted(p for p in sdir.iterdir() if RUN_NAME_RE.match(p.name) and p.is_dir()):
                status, code, created = run_status(rd)
                out.append(RunRecord(info.name, sdir.name, rd.name, rd.as_posix(), is_imported(rd),
                                     rd.name == latest, status, code, created))
    return out


# ---------------------------------------------------------------- 匯入
@dataclass(frozen=True)
class ImportResult:
    step: str
    scene: str
    run: str
    action: str             # imported | exists | latest_set | latest_kept | latest_skipped
    detail: str = ""


def import_runs(paths: ProjectPaths, source_output: Path, scene: str, steps: list[str] | None = None,
                runs: list[str] | None = None, latest: bool = False) -> list[ImportResult]:
    """把原資料夾 output/<NN_步驟>/<scene>/run_* 以符號連結匯入工作區。

    latest=True：工作區該步驟還沒有 latest.txt 時，沿用原資料夾的 latest（該 run 必須已匯入）。
    已存在的 run 不覆蓋；工作區已有的 latest.txt 不改。
    """
    source_output = Path(source_output).expanduser().resolve()
    if not source_output.is_dir():
        raise InputError(f"找不到原資料夾的輸出：{source_output}")
    infos = [step_info(s) for s in steps] if steps else list(STEPS)
    wanted = set(runs or [])
    results: list[ImportResult] = []
    log_entries: list[dict[str, Any]] = []
    for info in infos:
        src_sdir = source_output / info.dir_name / scene
        if not src_sdir.is_dir():
            continue
        dst_sdir = step_dir(paths.runs_dir, info.name, scene)
        for src in sorted(p for p in src_sdir.iterdir() if p.is_dir() and RUN_NAME_RE.match(p.name)):
            if wanted and src.name not in wanted:
                continue
            dst = dst_sdir / src.name
            if dst.exists() or dst.is_symlink():
                results.append(ImportResult(info.name, scene, src.name, "exists"))
                continue
            dst_sdir.mkdir(parents=True, exist_ok=True)
            dst.symlink_to(src.resolve(), target_is_directory=True)
            results.append(ImportResult(info.name, scene, src.name, "imported", src.resolve().as_posix()))
            log_entries.append({"step": info.name, "scene": scene, "run": src.name,
                                "source": src.resolve().as_posix(), "imported": now_iso()})
        if latest:
            src_latest = read_latest(src_sdir)
            if src_latest is None:
                continue
            if read_latest(dst_sdir) is not None:
                results.append(ImportResult(info.name, scene, src_latest, "latest_kept",
                                            f"工作區已有 latest = {read_latest(dst_sdir)}"))
            elif (dst_sdir / src_latest).is_dir():
                set_latest(dst_sdir, dst_sdir / src_latest)
                results.append(ImportResult(info.name, scene, src_latest, "latest_set"))
            else:
                results.append(ImportResult(info.name, scene, src_latest, "latest_skipped",
                                            "原資料夾的 latest 這次沒有匯入（被 --run 排除）"))
    if log_entries:
        rec: dict[str, Any] = read_json(paths.imports_file) if paths.imports_file.exists() else {"imports": []}
        rec.setdefault("imports", []).extend(log_entries)
        write_json_atomic(paths.imports_file, rec)
    return results
