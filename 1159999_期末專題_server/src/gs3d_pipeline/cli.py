"""指令列介面 `gs3d`。

    gs3d --version
    gs3d doctor [--json]
    gs3d config check [--scene S | --all] [--set KEY=VALUE ...]
    gs3d config show --scene S [--section params.cleanup] [--set ...]
    gs3d runs list [--scene S] [--step STEP] [--json]
    gs3d runs import --from ../1159999_期末專題/output --scene S [--step STEP ...] [--run RUN ...] [--latest]
    gs3d run STEP --scene S [--input-run RUN] [--force-latest] [--no-latest] [--dry-run] [--set KEY=VALUE ...]
    gs3d run ingest --scene S --source <Pi 下載的 session 資料夾>

結束碼：0 通過、2 未達門檻（只有 gs3d run）、1 錯誤（含指令參數錯誤）、130 使用者中斷。
argparse 預設以 2 表示參數錯誤，會和「未達門檻」混淆，本程式改成 1。

程式來源：
  ① Python 標準函式庫 argparse、json
  ② --input-run / --force-latest / --no-latest / --set 的意義沿用原資料夾 common/core/step.py
  ③ 自行撰寫
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NoReturn

import yaml

from gs3d_pipeline import __version__
from gs3d_pipeline.config.loader import LoadedConfig, list_scenes, load_config
from gs3d_pipeline.diagnostics import run_diagnostics
from gs3d_pipeline.runtime.context import RunOptions
from gs3d_pipeline.runtime.errors import ConfigError, ExitCode, Gs3dError, InputError
from gs3d_pipeline.runtime.io import to_builtin
from gs3d_pipeline.runtime.layout import STEPS, STEPS_BY_NAME
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import import_runs, list_runs
from gs3d_pipeline.steps import REGISTRY, get_step
from gs3d_pipeline.steps.base import execute_step

STEP_NAMES = [s.name for s in STEPS]


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        self.exit(int(ExitCode.ERROR), f"{self.prog}: 參數錯誤：{message}\n")


def _paths(args: argparse.Namespace) -> ProjectPaths:
    return ProjectPaths.discover(args.root, args.workspace)


def _print_json(data: Any) -> None:
    print(json.dumps(to_builtin(data), ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- doctor
def cmd_doctor(args: argparse.Namespace) -> int:
    findings = run_diagnostics(_paths(args))
    if args.json:
        _print_json([f.to_dict() for f in findings])
    else:
        mark = {"ok": "OK", "warn": "??", "fail": "!!"}
        for f in findings:
            print(f"[{mark[f.level]}] {f.name}：{f.detail}")
    fails = [f.name for f in findings if f.level == "fail"]
    if fails and not args.json:
        print(f"\n無法執行的項目：{', '.join(fails)}")
    return int(ExitCode.ERROR if fails else ExitCode.OK)


# ---------------------------------------------------------------- config
def _summary(cfg: LoadedConfig) -> list[str]:
    lines = [f"  {k:<8} {v.path}  sha256 {v.sha256[:12]}…" for k, v in cfg.sources.items()]
    lines.append(f"  設定雜湊 {cfg.hash[:12]}…")
    lines += [f"  --set {o}" for o in cfg.overrides]
    return lines


def cmd_config_check(args: argparse.Namespace) -> int:
    paths = _paths(args)
    targets: list[str | None] = [None, *list_scenes(paths)] if args.all else [args.scene]
    failed: list[str] = []
    for scene in targets:
        label = f"場景 {scene}" if scene else "共用設定（不含場景）"
        try:
            cfg = load_config(paths, scene, args.set)
        except ConfigError as e:
            print(f"[!!] {label}\n{e}\n")
            failed.append(scene or "（共用）")
            continue
        print(f"[OK] {label}")
        print("\n".join(_summary(cfg)))
    if failed:
        print(f"\n設定檢查失敗：{', '.join(failed)}")
        return int(ExitCode.ERROR)
    return int(ExitCode.OK)


def cmd_config_show(args: argparse.Namespace) -> int:
    cfg = load_config(_paths(args), args.scene, args.set)
    node: Any = cfg.data
    if args.section:
        for part in args.section.split("."):
            if not isinstance(node, dict) or part not in node:
                raise ConfigError(f"設定中沒有 {args.section}（在 {part!r} 找不到）")
            node = node[part]
    print(yaml.safe_dump(to_builtin(node), allow_unicode=True, sort_keys=False).rstrip())
    return int(ExitCode.OK)


# ---------------------------------------------------------------- runs
def cmd_runs_list(args: argparse.Namespace) -> int:
    records = list_runs(_paths(args), args.scene, args.step)
    if args.json:
        _print_json([r.to_dict() for r in records])
        return int(ExitCode.OK)
    if not records:
        print("沒有 run")
        return int(ExitCode.OK)
    # 中文字在終端機佔 2 格：標題的寬度少算中文字數，才會和下面的欄位對齊
    print(f"{'步驟':<12}{'場景':<12}{'run':<26}{'狀態':<7}{'碼':>2}  標記")
    for r in records:
        tags = " ".join(t for t, on in (("latest", r.is_latest), ("匯入", r.imported)) if on)
        code = "" if r.exit_code is None else str(r.exit_code)
        print(f"{r.step:<14}{r.scene:<14}{r.run:<26}{r.status:<9}{code:>3}  {tags}")
    return int(ExitCode.OK)


def cmd_runs_import(args: argparse.Namespace) -> int:
    paths = _paths(args)
    results = import_runs(paths, Path(args.source), args.scene, args.step or None, args.run or None, args.latest)
    if not results:
        print(f"{args.source} 中沒有 {args.scene} 的 run")
        return int(ExitCode.OK)
    text = {"imported": "匯入", "exists": "已存在（略過）", "latest_set": "latest →",
            "latest_kept": "latest 不變", "latest_skipped": "latest 未設定"}
    for r in results:
        extra = f"（{r.detail}）" if r.detail and r.action != "imported" else ""
        print(f"{r.step:<12} {text[r.action]:<10} {r.run}{extra}")
    n = sum(r.action == "imported" for r in results)
    print(f"\n共匯入 {n} 個 run（符號連結，唯讀；紀錄在 {paths.rel(paths.imports_file)}）")
    return int(ExitCode.OK)


# ---------------------------------------------------------------- run
def cmd_run(args: argparse.Namespace) -> int:
    step = get_step(args.step)
    if step is None:
        raise Gs3dError(f"步驟 {args.step} 尚未移植到本專案（見 PLAN.md 第 5 節的階段）")
    if args.dry_run and not step.supports_dry_run:
        raise InputError(f"步驟 {args.step} 不支援 --dry-run（支援的步驟："
                         + "、".join(n for n, s in REGISTRY.items() if s.supports_dry_run) + "）")
    paths = _paths(args)
    cfg = load_config(paths, args.scene, args.set)
    options = RunOptions(input_run=args.input_run, force_latest=args.force_latest, no_latest=args.no_latest,
                         overrides=tuple(args.set), dry_run=args.dry_run)
    return int(execute_step(step, paths, args.scene, options, cfg, args, args.verbose))


# ---------------------------------------------------------------- parser
def _add_set(p: argparse.ArgumentParser) -> None:
    p.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                   help="只在本次覆寫設定（不寫入 configs/），例：--set params.sfm.min_registered_ratio=0.9")


def build_parser() -> argparse.ArgumentParser:
    ap = _Parser(prog="gs3d", description="桌上物體的 3DGS 重建流程（伺服器端）",
                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    ap.add_argument("--root", type=Path, default=None, help="專案根目錄（內含 configs/；預設自動尋找）")
    ap.add_argument("--workspace", type=Path, default=None, help="工作區（原始資料與 run；預設 <專案>/workspace）")
    ap.add_argument("-v", "--verbose", action="count", default=0, help="顯示除錯訊息")
    sub = ap.add_subparsers(dest="command", required=True, metavar="指令")

    p = sub.add_parser("doctor", help="檢查執行環境")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    pc = sub.add_parser("config", help="設定檔").add_subparsers(dest="config_command", required=True, metavar="子指令")
    p = pc.add_parser("check", help="驗證設定（不執行任何步驟）")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--scene", help="場景名稱（configs/scenes/<scene>.yaml）")
    g.add_argument("--all", action="store_true", help="共用設定 + 所有場景（不含 _ 開頭的範本）")
    _add_set(p)
    p.set_defaults(func=cmd_config_check)
    p = pc.add_parser("show", help="顯示合併、覆寫與驗證後的設定")
    p.add_argument("--scene")
    p.add_argument("--section", help="只顯示一部分，例：params.cleanup")
    _add_set(p)
    p.set_defaults(func=cmd_config_show)

    pr = sub.add_parser("runs", help="run 資料夾").add_subparsers(dest="runs_command", required=True, metavar="子指令")
    p = pr.add_parser("list", help="列出 run")
    p.add_argument("--scene")
    p.add_argument("--step", choices=STEP_NAMES)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_runs_list)
    p = pr.add_parser("import", help="以符號連結匯入原資料夾的 run（唯讀）")
    p.add_argument("--from", dest="source", required=True, help="原資料夾的 output/")
    p.add_argument("--scene", required=True)
    p.add_argument("--step", action="append", choices=STEP_NAMES, help="只匯入這些步驟（可重複；預設全部）")
    p.add_argument("--run", action="append", help="只匯入這些 run 名稱（可重複；預設全部）")
    p.add_argument("--latest", action="store_true", help="工作區還沒有 latest.txt 的步驟，沿用原資料夾的 latest")
    p.set_defaults(func=cmd_runs_import)

    p = sub.add_parser("run", help="執行一個步驟")
    p.add_argument("step", choices=STEP_NAMES, metavar="STEP", help="步驟：" + "、".join(STEP_NAMES))
    p.add_argument("--scene", required=True)
    p.add_argument("--input-run", help="主要上游的 run（名稱或路徑；預設讀 latest.txt）")
    p.add_argument("--force-latest", action="store_true", help="未通過門檻也更新 latest.txt（結束碼 0）")
    p.add_argument("--no-latest", action="store_true", help="通過門檻也不更新 latest.txt（結束碼照常 0 / 2）")
    p.add_argument("--dry-run", action="store_true",
                   help="只組外部工具的指令並檢查參數名稱，不執行、不更新 latest.txt（支援：sfm、train、dense）")
    _add_set(p)
    for s in STEPS_BY_NAME:
        st = get_step(s)
        if st is not None and st.add_arguments is not None:
            st.add_arguments(p)                  # M2 起：步驟專用參數（名稱不可和共用參數重複）
    p.set_defaults(func=cmd_run)
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except Gs3dError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return int(e.exit_code)
    except KeyboardInterrupt:
        print("\n使用者中斷", file=sys.stderr)
        return int(ExitCode.INTERRUPTED)
