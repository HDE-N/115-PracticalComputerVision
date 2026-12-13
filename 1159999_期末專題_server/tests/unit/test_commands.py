"""runtime/commands.py、runtime/checks.py、runtime/events.py。

外部指令用 sys.executable -c 模擬（不需要 COLMAP / gsplat）。

程式來源：
  ① pytest
  ③ 自行撰寫
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

from gs3d_pipeline.runtime.checks import CheckList
from gs3d_pipeline.runtime.commands import run_command
from gs3d_pipeline.runtime.errors import ExternalToolError
from gs3d_pipeline.runtime.events import EventLog
from gs3d_pipeline.runtime.io import read_json

LOG = logging.getLogger("gs3d.test")
PY = sys.executable


def test_run_command_ok_and_on_line(tmp_path: Path) -> None:
    lines: list[str] = []
    code = "import sys; print('a'); print('b', file=sys.stderr); print('c', end='\\r'); print('d')"
    res = run_command([PY, "-u", "-c", code], tmp_path / "logs" / "x.log", logger=LOG, on_line=lines.append)
    assert res.code == 0 and res.seconds >= 0
    assert [x.rstrip("\n") for x in lines] == ["a", "b", "c", "d"]   # stderr 合併；\r 也算換行
    text = (tmp_path / "logs" / "x.log").read_text(encoding="utf-8")
    assert text.splitlines()[0].startswith("$ ") and "a" in text and "b" in text
    assert res.tail[-1] == "d"


def test_run_command_failure(tmp_path: Path) -> None:
    cmd = [PY, "-c", "import sys; print('boom'); sys.exit(3)"]
    res = run_command(cmd, tmp_path / "f.log", logger=LOG, check=False)
    assert res.code == 3 and res.tail == ["boom"]
    with pytest.raises(ExternalToolError, match="結束碼 3"):
        run_command(cmd, tmp_path / "f.log", logger=LOG)
    assert run_command(cmd, tmp_path / "f.log", logger=LOG, ok_codes=(0, 3)).code == 3


def test_run_command_missing_binary(tmp_path: Path) -> None:
    with pytest.raises(ExternalToolError, match="找不到指令"):
        run_command(["/nonexistent/tool_xyz"], tmp_path / "m.log", logger=LOG)
    res = run_command(["/nonexistent/tool_xyz"], tmp_path / "m.log", logger=LOG, check=False)
    assert res.code == 127 and res.pid is None


def test_run_command_pid(tmp_path: Path) -> None:
    """M5：CommandResult.pid 是子程序的 pid（實驗步驟以它比對子行程 run 的 manifest）。"""
    lines: list[str] = []
    res = run_command([PY, "-c", "import os; print(os.getpid())"], tmp_path / "p.log", logger=LOG,
                      on_line=lines.append)
    assert res.pid is not None and res.pid == int(lines[0])


def test_run_command_env_and_cwd(tmp_path: Path) -> None:
    lines: list[str] = []
    cmd = [PY, "-c", "import os; print(os.environ['GS3D_TEST_VAR']); print(os.getcwd())"]
    run_command(cmd, tmp_path / "e.log", logger=LOG, env={"GS3D_TEST_VAR": 42}, cwd=tmp_path, on_line=lines.append)
    assert lines[0].strip() == "42"
    assert Path(lines[1].strip()).resolve() == tmp_path.resolve()


def test_run_command_args_not_shell(tmp_path: Path) -> None:
    lines: list[str] = []
    run_command([PY, "-c", "import sys; print(sys.argv[1])", "a b; echo x"], tmp_path / "s.log", logger=LOG,
                on_line=lines.append)
    assert lines == ["a b; echo x\n"]


def test_checklist() -> None:
    cl = CheckList()
    assert cl.passed
    cl.add("a", True, "ok")
    cl.add("w", False, "warn", warn_only=True)
    assert cl.passed and cl.warned_names() == ["w"]
    cl.add("b", False, "bad")
    assert not cl.passed and cl.failed_names() == ["b"]
    j = cl.to_json()
    assert j["passed"] is False
    assert j["checks"][0] == {"name": "a", "ok": True, "detail": "ok", "warn_only": False}
    assert cl.to_json(error="x") == {"passed": False, "error": "x", "checks": j["checks"]}
    assert cl.items[1].line() == "   [??] w：warn" and cl.items[2].mark == "!!"


def test_event_log(tmp_path: Path) -> None:
    ev = EventLog(tmp_path, "train", "box_001")
    ev.update_status(stage="訓練", progress=0.25)
    r1 = ev.emit("stage_start", name="訓練")
    r2 = ev.emit("progress", fraction=0.25, message="", stage="訓練")
    assert (r1["seq"], r2["seq"]) == (1, 2) and len(r1["ts"]) == 23
    st = read_json(tmp_path / "status.json")
    assert st["stage"] == "訓練" and st["progress"] == 0.25 and st["state"] == "running" and st["run"] == tmp_path.name
    lines = (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["type"] for x in lines] == ["stage_start", "progress"]
    with pytest.raises(ValueError):
        ev.emit("nope")
    with pytest.raises(ValueError):
        ev.update_status(nope=1)
