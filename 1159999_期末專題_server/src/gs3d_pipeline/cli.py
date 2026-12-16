"""指令列介面 `gs3d`。

    gs3d --version
    gs3d doctor [--json]
    gs3d config check [--scene S | --all] [--set KEY=VALUE ...]
    gs3d config show --scene S [--section params.cleanup] [--set ...]
    gs3d runs list [--scene S] [--step STEP] [--json]
    gs3d runs import --from ../1159999_期末專題/output --scene S [--step STEP ...] [--run RUN ...] [--latest]
    gs3d runs adopt --scene S --step STEP RUN                      （M4）
    gs3d run STEP --scene S [--input-run RUN] [--force-latest] [--no-latest] [--dry-run] [--set KEY=VALUE ...]
    gs3d run ingest --scene S --source <Pi 下載的 session 資料夾>
    gs3d run preprocess --scene S --input-run RUN1 --input-run RUN2      （多段錄影合併，M6d）
    gs3d pipeline run --scene S [--source DIR ...] [--from STEP] [--to STEP] [--set ...] [--dry-run]
                                                    （M4；--source 可重複，M6d）
    gs3d pipeline run --scene S --resume [RUN] [--dry-run]
    gs3d pipeline status --scene S [--run RUN] [--json]
    gs3d catalog [--scene S] [--json] [--output FILE]
    gs3d serve [--port 8090] [--host 127.0.0.1]                       （網頁介面，M8a；執行工作，M8b）
    gs3d pi list [--json]                                              （Pi 與伺服器上的 session，M8c）
    gs3d pi fetch --scene S --session X [--kind video|photo]           （從 Pi 下載，M8c）
    gs3d deploy --scene S [--run RUN] [--dry-run]                      （部署到 GitHub Pages，M8d）

結束碼：0 通過、2 未達門檻（gs3d run、gs3d pipeline run）、1 錯誤（含指令參數錯誤）、130 使用者中斷。
argparse 預設以 2 表示參數錯誤，會和「未達門檻」混淆，本程式改成 1。

程式來源：
  ① Python 標準函式庫 argparse、json
  ② --input-run / --force-latest / --no-latest / --set 的意義沿用原資料夾 common/core/step.py
  ③ 自行撰寫；M6d（2026-12-15）：--input-run、--source 可重複（多段錄影）；
     M6e（2026-12-16）：pipeline status 列出未過的品質門檻（狀態 warned 的步驟）；
     M8a（2026-12-16）：gs3d serve（webui/app.py）；M8b（2026-12-16）：serve 的說明（可執行工作）；
     M8c（2026-12-16）：gs3d pi list / fetch（adapters/pi.py、pipeline/datasets.py）；
     M8d（2026-12-16）：gs3d deploy（pipeline/deploy.py）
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
from gs3d_pipeline.adapters.pi import FETCH_KINDS, PiLink, fetch
from gs3d_pipeline.config.loader import LoadedConfig, list_scenes, load_config
from gs3d_pipeline.diagnostics import run_diagnostics
from gs3d_pipeline.pipeline.catalog import build_catalog, catalog_lines
from gs3d_pipeline.pipeline.datasets import pi_overview
from gs3d_pipeline.pipeline.deploy import deploy
from gs3d_pipeline.pipeline.record import active_lock, pipeline_status
from gs3d_pipeline.pipeline.runner import PipelineOutcome, PipelineRequest, resume_pipeline, run_pipeline
from gs3d_pipeline.runtime.context import RunOptions
from gs3d_pipeline.runtime.errors import ConfigError, ExitCode, Gs3dError, InputError
from gs3d_pipeline.runtime.io import to_builtin, write_json_atomic
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, STEPS, STEPS_BY_NAME
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import adopt_run, import_runs, list_runs
from gs3d_pipeline.steps import REGISTRY, get_step
from gs3d_pipeline.steps.base import execute_step
from gs3d_pipeline.webui.app import DEFAULT_HOST, DEFAULT_PORT, serve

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
    print(f"{'步驟':<12}{'場景':<12}{'run':<26}{'狀態':<10}{'碼':>2}  標記")
    for r in records:
        tags = " ".join(t for t, on in (("latest", r.is_latest), ("匯入", r.imported), ("採用", r.adopted)) if on)
        code = "" if r.exit_code is None else str(r.exit_code)
        print(f"{r.step:<14}{r.scene:<14}{r.run:<26}{r.status:<12}{code:>3}  {tags}")
    return int(ExitCode.OK)


def cmd_runs_adopt(args: argparse.Namespace) -> int:
    res = adopt_run(_paths(args), args.scene, args.step, args.run)
    if not res.changed:
        print(f"{res.step}（{res.scene}）的 latest 本來就是 {res.run}，沒有變更")
        return int(ExitCode.OK)
    note = "未通過門檻，使用者採用" if res.status == "failed" else "通過門檻"
    where = "imports.json（匯入的 run 唯讀）" if res.imported else "該 run 的 manifest.json"
    print(f"{res.step}（{res.scene}）latest：{res.previous_latest or '（沒有）'} → {res.run}（{note}；紀錄在 {where}）")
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
    lock = active_lock(paths, args.scene)
    if lock is not None:
        print(f"警告：場景 {args.scene} 有流程正在執行（pid {lock.get('pid')}、開始 {lock.get('started')}）；"
              "手動執行可能改變流程讀到的 latest", file=sys.stderr)
    runs = [args.input_run] if isinstance(args.input_run, str) else list(args.input_run or [])
    if len(runs) > 1 and args.step != "preprocess":
        raise InputError(f"--input-run 只有 preprocess 可以指定多個（合併多段錄影，M6d）；{args.step} 只能一個")
    if any("," in r for r in runs):
        raise InputError("--input-run 的 run 名稱不能含逗號；多個 run 請重複 --input-run")
    options = RunOptions(input_run=",".join(runs) or None, force_latest=args.force_latest, no_latest=args.no_latest,
                         overrides=tuple(args.set), dry_run=args.dry_run)
    return int(execute_step(step, paths, args.scene, options, cfg, args, args.verbose))


# ---------------------------------------------------------------- pipeline（M4）
def _print_plan(outcome: PipelineOutcome) -> None:
    for line in outcome.plan.lines():
        print(line)
    if outcome.plan.problems:
        print("\n開始前檢查未通過（沒有建立任何 run）：")
        for p in outcome.plan.problems:
            print(f"  - {p}")


def cmd_pipeline_run(args: argparse.Namespace) -> int:
    paths = _paths(args)
    if args.resume is not None:
        given = [n for n, v in (("--from", args.from_step), ("--to", args.to_step), ("--source", args.source),
                                ("--set", args.set)) if v]
        if given:
            raise InputError(f"--resume 沿用原本流程的範圍與設定，不能再指定 {'、'.join(given)}")
        outcome = resume_pipeline(paths, args.scene, args.resume, verbose=args.verbose, dry_run=args.dry_run)
    else:
        srcs = [args.source] if isinstance(args.source, str) else list(args.source or [])
        request = PipelineRequest(scene=args.scene, from_step=args.from_step or PIPELINE_ORDER[0],
                                  to_step=args.to_step or PIPELINE_ORDER[-1], source=srcs[0] if srcs else None,
                                  extra_sources=tuple(srcs[1:]), overrides=tuple(args.set), verbose=args.verbose)
        outcome = run_pipeline(paths, request, dry_run=args.dry_run)
    # 實際執行時計劃與結果已由流程的 log 印出；只有 dry-run 與開始前檢查失敗時在這裡印
    if outcome.state == "dry_run" or not outcome.plan.ok:
        _print_plan(outcome)
    if outcome.state == "dry_run":
        print("\ndry-run：開始前檢查通過，沒有建立任何 run")
    return int(outcome.code)


def _status_lines(st: dict[str, Any]) -> list[str]:
    d = st["pipeline"]
    out = [f"流程 {d['run']}（{d['scene']}）：{d['state']}"
           + ("" if d.get("exit_code") is None else f"，結束碼 {d['exit_code']}")
           + (f"，停在 {d['stopped_at']}" if d.get("stopped_at") else ""),
           f"  紀錄：{st['path']}；範圍 {d['request'].get('from')} → {d['request'].get('to')}；"
           f"共執行 {len(d.get('attempts', []))} 次；開始 {d.get('created')}，結束 {d.get('finished') or '—'}",
           f"  {'步驟':<9}{'run':<26}{'狀態':<11}{'碼':>2}  秒"]
    for s in d["steps"]:
        r = d["results"].get(s)
        if r is None:
            out.append(f"  {s:<11}{'—':<26}{'未執行':<10}")
            continue
        code = "" if r.get("exit_code") is None else str(r["exit_code"])
        sec = "" if r.get("seconds") is None else f"{r['seconds']:.0f}"
        out.append(f"  {s:<11}{r.get('run') or '—':<26}{r.get('status', ''):<13}{code:>3}  {sec}")
    for s in d["steps"]:                         # M6e：未過品質門檻、已自動採用的步驟
        r = d["results"].get(s)
        if isinstance(r, dict) and r.get("status") == "warned":
            out.append(f"  未過的品質門檻 {s}：{'、'.join(r.get('failed_checks') or [])}（已自動採用）")
    cur, status = st.get("current"), st.get("status") or {}
    if d["state"] == "running" and status.get("current_step"):
        line = f"  目前：{status['current_step']} {status.get('current_run') or ''}"
        if isinstance(cur, dict):
            prog = cur.get("progress")
            line += f"（{cur.get('stage') or ''}" + (f" {prog * 100:.0f}%" if prog is not None else "")
            line += f"{'：' + cur['message'] if cur.get('message') else ''}）"
        out.append(line)
    if st.get("lock"):
        out.append(f"  執行中的流程鎖：pid {st['lock'].get('pid')}、開始 {st['lock'].get('started')}")
    return out


def cmd_pipeline_status(args: argparse.Namespace) -> int:
    st = pipeline_status(_paths(args), args.scene, args.run)
    if args.json:
        _print_json(st)
    else:
        print("\n".join(_status_lines(st)))
    return int(ExitCode.OK)


# ---------------------------------------------------------------- catalog（M4）
def cmd_catalog(args: argparse.Namespace) -> int:
    paths = _paths(args)
    cat = build_catalog(paths, args.scene)
    if args.output:
        out = Path(args.output)
        write_json_atomic(out, cat)
        print(f"已寫入 {out}（{len(cat['scenes'])} 個場景）")
    elif args.json:
        _print_json(cat)
    else:
        print("\n".join(catalog_lines(cat)).rstrip())
    return int(ExitCode.OK)


# ---------------------------------------------------------------- pi（M8c）
def _gb(n: Any) -> str:
    return f"{n / 1e9:.2f} GB" if isinstance(n, (int, float)) else "—"


def cmd_pi_list(args: argparse.Namespace) -> int:
    paths = _paths(args)
    ov = pi_overview(paths, load_config(paths).model.pipeline.pi)
    if args.json:
        _print_json(ov)
        return int(ExitCode.OK if ov["pi"]["ok"] else ExitCode.ERROR)
    print(f"Pi（{ov['pi']['host'] or '未設定'}）：")
    if not ov["pi"]["ok"]:
        print(f"  讀不到：{ov['pi']['error']}")
    for s in ov["remote"]:
        mark = "已下載" if s["local"] else ("下載一半" if s["partial"] else "")
        why = "" if s["downloadable"] else f"不能下載：{s['reason']}"
        dur = f"{s['duration_s']:.0f} 秒" if isinstance(s.get("duration_s"), (int, float)) else ""
        print(f"  {s.get('kind', ''):<6} {s.get('scene', ''):<14} {s.get('session', '')}  {dur:>7}  "
              f"{_gb(s.get('bytes')):>9}  {mark} {why}".rstrip())
    print("伺服器上（workspace/incoming/）：")
    for s in ov["local"]:
        ing = "、".join(f"{r['run']}（{r['status']}{'，latest' if r['is_latest'] else ''}）" for r in s["ingested"])
        cfg = "" if s["has_scene_config"] else "（沒有場景設定檔）"
        print(f"  {s['mode'] or '?':<6} {s['scene']:<14} {s['session']}  {_gb(s['bytes']):>9}  "
              f"{'已匯入：' + ing if ing else '未匯入'}{cfg}")
    return int(ExitCode.OK if ov["pi"]["ok"] else ExitCode.ERROR)


def cmd_pi_fetch(args: argparse.Namespace) -> int:
    paths = _paths(args)
    link = PiLink.from_config(load_config(paths).model.pipeline.pi)
    fetch(paths, link, args.scene, args.session, args.kind)
    return int(ExitCode.OK)


# ---------------------------------------------------------------- deploy（M8d）
def cmd_deploy(args: argparse.Namespace) -> int:
    paths = _paths(args)
    deploy(paths, load_config(paths).model.pipeline.deploy, args.scene, args.run, dry_run=args.dry_run)
    return int(ExitCode.OK)


# ---------------------------------------------------------------- serve（M8a）
def cmd_serve(args: argparse.Namespace) -> int:
    serve(_paths(args), host=args.host, port=args.port)
    return int(ExitCode.OK)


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
    p = pr.add_parser("adopt", help="把已結束的 run 設為 latest（看過數據後採用未達門檻的 run）")
    p.add_argument("--scene", required=True)
    p.add_argument("--step", required=True, choices=STEP_NAMES)
    p.add_argument("run", help="run 名稱，例：run_20261213_010351")
    p.set_defaults(func=cmd_runs_adopt)

    p = sub.add_parser("run", help="執行一個步驟")
    p.add_argument("step", choices=STEP_NAMES, metavar="STEP", help="步驟：" + "、".join(STEP_NAMES))
    p.add_argument("--scene", required=True)
    p.add_argument("--input-run", action="append",
                   help="主要上游的 run（名稱或路徑；預設讀 latest.txt）；preprocess 可重複，合併多段錄影（M6d）")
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

    pp = sub.add_parser("pipeline", help="依序執行流程（M4）").add_subparsers(dest="pipeline_command", required=True,
                                                                       metavar="子指令")
    p = pp.add_parser("run", help="依序執行 " + " → ".join(PIPELINE_ORDER)
                      + "；品質門檻未過只警告，必要條件未過才停止")
    p.add_argument("--scene", required=True)
    p.add_argument("--source", action="append",
                   help="ingest 的來源：Pi 下載的 session 資料夾（範圍包含 ingest 時必填）；"
                        "可重複，多段錄影各 ingest 一次後由 preprocess 合併（M6d）")
    p.add_argument("--from", dest="from_step", choices=PIPELINE_ORDER, help="從這一步開始（前面的步驟讀 latest）")
    p.add_argument("--to", dest="to_step", choices=PIPELINE_ORDER, help="執行到這一步為止")
    p.add_argument("--resume", nargs="?", const="latest", default=None, metavar="RUN",
                   help="接續該場景最新的流程（或指定的流程 run），略過 run 仍是 latest 的步驟")
    p.add_argument("--dry-run", action="store_true", help="只做開始前檢查並列出計劃，不建立任何 run")
    _add_set(p)
    p.set_defaults(func=cmd_pipeline_run)
    p = pp.add_parser("status", help="流程目前的狀態")
    p.add_argument("--scene", required=True)
    p.add_argument("--run", help="流程的 run 名稱（預設最新的）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pipeline_status)

    p = sub.add_parser("catalog", help="場景、run、主要指標與產出、網頁模型、流程的總表（給前端，M4）")
    p.add_argument("--scene", help="只列這個場景（預設全部）")
    p.add_argument("--json", action="store_true", help="輸出 JSON（docs/data_contracts.md 第 11 節）")
    p.add_argument("--output", type=Path, help="把 JSON 寫到這個檔案（原子寫入）")
    p.set_defaults(func=cmd_catalog)

    pq = sub.add_parser("pi", help="Pi 拍攝機：列出、下載 session（M8c）").add_subparsers(
        dest="pi_command", required=True, metavar="子指令")
    p = pq.add_parser("list", help="Pi 上與伺服器上（workspace/incoming/）的 session、是否已下載 / 匯入")
    p.add_argument("--json", action="store_true", help="輸出 JSON（docs/data_contracts.md 第 18 節）")
    p.set_defaults(func=cmd_pi_list)
    p = pq.add_parser("fetch", help="以 rsync 從 Pi 下載一個 session 到 workspace/incoming/<場景>/<session>/")
    p.add_argument("--scene", required=True, help="Pi 上的場景名稱")
    p.add_argument("--session", required=True, help="session 名稱，例：20261214_140136")
    p.add_argument("--kind", choices=FETCH_KINDS, default="video", help="錄影（video，預設）或照片（photo）")
    p.set_defaults(func=cmd_pi_fetch)

    p = sub.add_parser("deploy", help="把 export 的網頁複製到 GitHub Pages 儲存庫的本機資料夾（deploy.target_dir；"
                                      "push 由你執行，M8d）")
    p.add_argument("--scene", required=True)
    p.add_argument("--run", help="export 的 run 名稱（預設 latest）")
    p.add_argument("--dry-run", action="store_true", help="只檢查並列出將複製的檔案，不寫任何檔案")
    p.set_defaults(func=cmd_deploy)

    p = sub.add_parser("serve", help="網頁介面（看結果、執行工作；只聽本機，從自己的電腦用 ssh -L 連線）")
    p.add_argument("--host", default=DEFAULT_HOST, help=f"只接受 127.0.0.1、localhost、::1（預設 {DEFAULT_HOST}）")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"埠（預設 {DEFAULT_PORT}）")
    p.set_defaults(func=cmd_serve)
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
