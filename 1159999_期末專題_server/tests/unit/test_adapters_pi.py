"""adapters/pi.py、pipeline/datasets.py 與 `gs3d pi list / fetch`（M8c，PLAN.md 第 5.16 節的驗收項目）。

- 不連線：Pi 網頁的回應用假的 get；rsync 用假的執行函式（在目的資料夾寫檔、回傳結束碼）；
  run_rsync 本身用 `python -c` 子程序測試 \\r、\\n 分行與結束碼。
- 下載：先到 .partial_<session>/、成功才改名；已下載過時補到原資料夾；ssh 失敗（255）提示 ssh-copy-id；
  其他結束碼保留 .partial_；不能下載的 session、空間不足、找不到時停止。
- 清單：伺服器上的 session（session.json、session_summary.json、片段數、大小、已匯入的 ingest run）、
  Pi 上的 session（能不能下載、伺服器上是否已有、下載一半）；讀不到 Pi 時 pi.ok = false 且不丟出錯誤。

程式來源：
  ① pytest（monkeypatch、fixture、capsys）；Python 標準函式庫 json、sys
  ③ 自行撰寫（M8c，2026-12-16）
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from conftest import SCENE
from gs3d_pipeline.adapters import pi as PI
from gs3d_pipeline.cli import main
from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.config.schema import PiLinkConfig
from gs3d_pipeline.pipeline import datasets as DS
from gs3d_pipeline.runtime.errors import ExternalToolError
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths

ROOT = "/mnt/ssd/3dgs_capture"
SESSION = "20261216_090000"
LINK = PI.PiLink("10.0.0.2", "piuser", 22, 8000, ROOT, 5.0)         # 範例值，同 configs/pipeline.yaml
GB = 1_000_000_000


def remote(**kw: Any) -> dict[str, Any]:
    return {"kind": "video", "scene": SCENE, "session": SESSION, "created": "2026-12-16T09:00:00",
            "profile": "object", "groups": 0, "segments": 2, "incomplete": 0, "duration_s": 120.0,
            "bytes": 1000, "ended": True, "open": False, **kw}


def files_reply(sessions: Sequence[dict[str, Any]], root: str = ROOT, ok: bool = True) -> bytes:
    return json.dumps({"root": root, "sessions": list(sessions), "ok": ok}).encode()


def fake_get(reply: bytes | Exception) -> Callable[[str, float], bytes]:
    def get(url: str, timeout: float) -> bytes:
        assert url == "http://10.0.0.2:8000/api/files" and timeout == 5.0
        if isinstance(reply, Exception):
            raise reply
        return reply
    return get


class FakeRsync:
    """假的 rsync：記下指令，在目的資料夾（最後一個參數）寫一個檔，輸出兩行進度，回傳 code。"""

    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.cmds: list[list[str]] = []

    def __call__(self, cmd: Sequence[str], on_line: Callable[[str], None]) -> int:
        self.cmds.append(list(cmd))
        dest = Path(cmd[-1])
        dest.mkdir(parents=True, exist_ok=True)
        (dest / f"seg_{len(self.cmds):04d}.bin").write_bytes(b"x" * 10)
        on_line("        500 50%  1.00MB/s    0:00:01  (xfr#1, to-chk=1/2)")
        on_line("      1,000 100%  1.00MB/s    0:00:00  (xfr#2, to-chk=0/2)")
        return self.code


def do_fetch(project: ProjectPaths, run: FakeRsync, sessions: Sequence[dict[str, Any]] | None = None,
             free: int = 100 * GB, out: list[str] | None = None, **kw: Any) -> PI.FetchResult:
    lines = out if out is not None else []
    return PI.fetch(project, LINK, kw.pop("scene", SCENE), kw.pop("session", SESSION), kw.pop("kind", "video"),
                    list_fn=lambda link: list(sessions if sessions is not None else [remote()]), run=run,
                    out=lines.append, disk_free=lambda p: free, clock=lambda: 0.0)


# ---------------------------------------------------------------- 設定、名稱、指令
def test_link_from_config(project: ProjectPaths) -> None:
    cfg = load_config(project).model.pipeline.pi
    assert cfg.host is None and cfg.user == "piuser" and cfg.ssh_port == 22 and cfg.data_root == ROOT
    with pytest.raises(PI.PiError, match=r"pi\.host"):
        PI.PiLink.from_config(cfg)
    link = PI.PiLink.from_config(cfg.model_copy(update={"host": "10.0.0.2", "data_root": ROOT + "/"}))
    assert link == LINK and link.files_url == "http://10.0.0.2:8000/api/files"
    with pytest.raises(ValueError):
        PiLinkConfig.model_validate({**cfg.model_dump(), "host": "a b;rm"})      # host 只能是主機名稱或 IP


def test_check_names() -> None:
    PI.check_names(SCENE, SESSION, "photo")
    for scene, session, kind, msg in (("../x", SESSION, "video", "場景"), ("_t", SESSION, "video", "場景"),
                                      (SCENE, "2026-12-16", "video", "session"), (SCENE, SESSION, "calib", "--kind")):
        with pytest.raises(PI.PiError, match=msg):
            PI.check_names(scene, session, kind)


def test_rsync_command(tmp_path: Path) -> None:
    cmd = PI.rsync_command(LINK, "video", SCENE, SESSION, tmp_path / "d")
    assert cmd == ["rsync", "-a", "--partial", "--info=progress2", "--no-inc-recursive",
                   "-e", "ssh -p 22 -o BatchMode=yes -o ConnectTimeout=10",
                   f"piuser@10.0.0.2:{ROOT}/video/{SCENE}/{SESSION}/", f"{(tmp_path / 'd').as_posix()}/"]
    assert "--delete" not in cmd


def test_progress_printer() -> None:
    out: list[str] = []
    t = [0.0]
    p = PI.ProgressPrinter(out.append, every_s=10.0, clock=lambda: t[0])
    p("  1,238,099B 10%  150KB/s    0:00:08  (xfr#5, to-chk=169/396)")
    t[0] = 5.0
    p("  2,000,000B 20%  150KB/s    0:00:07")                                     # 不到 10 秒：不印
    p("rsync: [sender] link_stat failed")                                           # 不是進度：照印
    t[0] = 10.0
    p("  3,000,000B 30%  150KB/s    0:00:06")
    p.finish()
    assert out == ["  已傳 1,238,099B（10%）、150KB/s、預估剩餘 0:00:08", "rsync: [sender] link_stat failed",
                   "  已傳 3,000,000B（30%）、150KB/s、預估剩餘 0:00:06",
                   "  已傳 3,000,000B（30%）、150KB/s、預估剩餘 0:00:06"]
    assert PI.ProgressPrinter.parse("sending incremental file list") is None


def test_run_rsync_splits_lines() -> None:
    lines: list[str] = []
    code = PI.run_rsync([sys.executable, "-c", "import sys; sys.stdout.write('a\\rb\\n\\nc'); sys.exit(3)"],
                        lines.append)
    assert code == 3 and lines == ["a", "b", "c"]


# ---------------------------------------------------------------- 清單
def test_list_remote() -> None:
    assert PI.list_remote(LINK, fake_get(files_reply([remote(), "x"]))) == [remote()]
    assert PI.list_remote(LINK, fake_get(files_reply([], root=ROOT + "/"))) == []
    for reply, msg in ((OSError("timed out"), "讀不到 Pi 網頁"), (b"<html>", "不是 JSON"),
                       (files_reply([], ok=False), "回報錯誤"), (files_reply([], root="/data"), "資料根目錄"),
                       (json.dumps({"root": ROOT, "ok": True}).encode(), "sessions")):
        with pytest.raises(PI.PiError, match=msg):
            PI.list_remote(LINK, fake_get(reply))


@pytest.mark.parametrize(("s", "reason"), [
    (remote(), None), (remote(kind="photo"), None), (remote(kind="calib"), "標定"),
    (remote(open=True), "正在錄影"), (remote(ended=False), "還沒結束"), (remote(scene="a/b"), "名稱"),
])
def test_downloadable(s: dict[str, Any], reason: str | None) -> None:
    ok, why = PI.downloadable(s)
    assert ok == (reason is None) and (why is None if reason is None else reason in str(why))


# ---------------------------------------------------------------- 下載
def test_fetch_new_then_resync(project: ProjectPaths) -> None:
    rs, out = FakeRsync(), []
    r = do_fetch(project, rs, out=out)
    final = PI.final_dir(project, SCENE, SESSION)
    assert r.dest == final and not r.resync and r.bytes_remote == 1000
    assert rs.cmds[0][-1] == PI.partial_dir(project, SCENE, SESSION).as_posix() + "/"
    assert (final / "seg_0001.bin").is_file() and not PI.partial_dir(project, SCENE, SESSION).exists()
    assert out[1].startswith("指令：rsync -a") and "'ssh -p 22 " in out[1]
    assert "已傳 1,000（100%）" in out[-2] and out[-1].startswith("完成：")
    r = do_fetch(project, rs, out=out)                                              # 已下載過：補到原資料夾
    assert r.resync and rs.cmds[1][-1] == final.as_posix() + "/" and (final / "seg_0002.bin").is_file()
    assert not PI.partial_dir(project, SCENE, SESSION).exists()


def test_fetch_failures_keep_partial(project: ProjectPaths) -> None:
    part = PI.partial_dir(project, SCENE, SESSION)
    with pytest.raises(PI.PiError, match=re.escape("ssh-copy-id -p 22 piuser@10.0.0.2")):
        do_fetch(project, FakeRsync(PI.SSH_FAILED))
    with pytest.raises(ExternalToolError, match="結束碼 23"):
        do_fetch(project, FakeRsync(23))
    assert part.is_dir() and not PI.final_dir(project, SCENE, SESSION).exists()
    rs = FakeRsync()
    do_fetch(project, rs)                                                           # 再下載：接續 .partial_
    assert rs.cmds[0][-1] == part.as_posix() + "/" and PI.final_dir(project, SCENE, SESSION).is_dir()
    assert sorted(p.name for p in PI.final_dir(project, SCENE, SESSION).iterdir()) == ["seg_0001.bin"]


def test_fetch_refuses(project: ProjectPaths) -> None:
    rs = FakeRsync()
    with pytest.raises(PI.PiError, match="Pi 上沒有"):
        do_fetch(project, rs, sessions=[remote(session="20261216_100000")])
    with pytest.raises(PI.PiError, match="不能下載：正在錄影"):
        do_fetch(project, rs, sessions=[remote(open=True)])
    with pytest.raises(PI.PiError, match="空間不足"):
        do_fetch(project, rs, sessions=[remote(bytes=10 * GB)], free=10 * GB)      # 要 ×1.1
    with pytest.raises(PI.PiError, match="session 名稱"):
        do_fetch(project, rs, session="../x")
    assert rs.cmds == []


# ---------------------------------------------------------------- 伺服器上與 Pi 上的 session
def make_local(project: ProjectPaths, scene: str = SCENE, session: str = SESSION, ended: bool = True,
               json_scene: str | None = None) -> Path:
    """incoming/<scene>/<session>/：兩個片段、session.json（scene 欄位可以和資料夾不同：json_scene）。"""
    d = PI.final_dir(project, scene, session)
    for seg in ("seg_0000", "seg_0001"):
        (d / seg).mkdir(parents=True)
        (d / seg / "cam0.mp4").write_bytes(b"x" * 100)
    (d / "session.json").write_text(json.dumps({"scene": json_scene or scene, "mode": "video", "profile": "object",
                                                "created": "2026-12-16T09:00:00", "cameras": [0, 1]}))
    if ended:
        (d / DS.SUMMARY_NAME).write_text(json.dumps({"duration_s": 120.5}))
    return d


def make_ingest(project: ProjectPaths, run: str, session: str, latest: bool = False) -> None:
    sdir = step_dir(project.runs_dir, "ingest", SCENE)
    (sdir / run).mkdir(parents=True)
    (sdir / run / "manifest.json").write_text(json.dumps({"status": "passed", "exit_code": 0}))
    (sdir / run / "stats.json").write_text(json.dumps({"scene": SCENE, "session": session}))
    if latest:
        (sdir / "latest.txt").write_text(run + "\n")


def test_local_sessions(project: ProjectPaths) -> None:
    assert DS.local_sessions(project) == []
    make_local(project)
    make_local(project, "other_scene", "20261216_100000", ended=False, json_scene="wrong")
    (PI.incoming_dir(project, SCENE) / ".partial_20261216_110000").mkdir()
    (PI.incoming_dir(project, SCENE) / "notes").mkdir()                            # 沒有 session.json：不列
    make_ingest(project, "run_20261216_100000", SESSION)
    make_ingest(project, "run_20261216_110000", SESSION, latest=True)
    got = DS.local_sessions(project)
    assert [(s["scene"], s["session"]) for s in got] == [("other_scene", "20261216_100000"), (SCENE, SESSION)]
    other, mine = got
    assert mine["mode"] == "video" and mine["cameras"] == 2 and mine["duration_s"] == 120.5 and mine["segments"] == 2
    assert mine["groups"] == 0 and mine["bytes"] > 200 and mine["ended"] and mine["has_scene_config"]
    assert mine["ingested"] == [{"run": "run_20261216_100000", "status": "passed", "is_latest": False},
                                {"run": "run_20261216_110000", "status": "passed", "is_latest": True}]
    assert not other["ended"] and not other["has_scene_config"] and other["scene_in_json"] == "wrong"
    assert other["duration_s"] is None and other["ingested"] == []


def test_pi_overview(project: ProjectPaths) -> None:
    cfg = load_config(project).model.pipeline.pi
    ov = DS.pi_overview(project, cfg, fake_get(files_reply([])))
    assert ov["pi"]["ok"] is False and "pi.host" in ov["pi"]["error"] and ov["remote"] == [] and ov["local"] == []
    cfg = cfg.model_copy(update={"host": "10.0.0.2"})
    ov = DS.pi_overview(project, cfg, fake_get(OSError("refused")))
    assert ov["pi"]["ok"] is False and "refused" in ov["pi"]["error"]
    make_local(project)
    PI.partial_dir(project, SCENE, "20261216_100000").mkdir(parents=True)
    sessions = [remote(), remote(session="20261216_100000"), remote(kind="calib", session="20261216_080000")]
    ov = DS.pi_overview(project, cfg, fake_get(files_reply(sessions)))
    assert ov["pi"] == {"host": "10.0.0.2", "data_root": ROOT, "ok": True, "error": None}
    flags = [(s["downloadable"], s["local"], s["partial"]) for s in ov["remote"]]
    assert flags == [(True, True, False), (True, False, True), (False, False, False)]
    assert "標定" in ov["remote"][2]["reason"] and len(ov["local"]) == 1


# ---------------------------------------------------------------- CLI
def _g(project: ProjectPaths) -> list[str]:
    return ["--root", str(project.root), "--workspace", str(project.workspace)]


def test_cli_pi(project: ProjectPaths, capsys: pytest.CaptureFixture[str]) -> None:
    make_local(project)
    assert main([*_g(project), "pi", "list", "--json"]) == 1                        # pi.host 沒設定
    ov = json.loads(capsys.readouterr().out)
    assert ov["pi"]["ok"] is False and [s["session"] for s in ov["local"]] == [SESSION]
    assert main([*_g(project), "pi", "list"]) == 1
    text = capsys.readouterr().out
    assert "讀不到" in text and SESSION in text and "未匯入" in text
    assert main([*_g(project), "pi", "fetch", "--scene", SCENE, "--session", SESSION]) == 1
    assert "pi.host" in capsys.readouterr().err
    with pytest.raises(SystemExit) as ei:                                           # 標定不下載：參數錯誤
        main([*_g(project), "pi", "fetch", "--scene", SCENE, "--session", SESSION, "--kind", "calib"])
    assert ei.value.code == 1
