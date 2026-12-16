"""Pi 拍攝機（M8c）：讀 Pi 網頁的 session 清單、以 rsync 下載 session 到 workspace/incoming/（PLAN.md 第 5.16 節）。

- 清單：Pi 網頁（pi_rig）的 `GET /api/files`：`{"root", "sessions": [...], "ok": true}`（M8c 決定 2）。
  `root` 要等於 configs/pipeline.yaml 的 `pi.data_root`，不同時停止（避免下載到別的資料夾的內容）。
- 下載：`rsync -a --partial --info=progress2 --no-inc-recursive -e "ssh -p <埠> -o BatchMode=yes …"`。
  - BatchMode：不問密碼，沒設金鑰時 ssh 直接失敗（結束碼 255），提示 ssh-copy-id；
  - 先下載到 `incoming/<場景>/.partial_<session>/`，成功才改名（M8c 決定 4）；已下載過的 session 直接補到原資料夾；
  - 不加 `--delete`：只增不刪；
  - 進度：rsync 的 progress2 行（以 \\r 分隔）每 PROGRESS_EVERY_S 秒印一行。
- 名稱規則同 Pi（pi_rig/photo.py 的 SCENE_RE、SESSION_RE）：路徑只由合規則的名稱組成。

程式來源：
  ① rsync 3.5.2（--archive、--partial、--info=progress2、--no-inc-recursive、--rsh；名稱與 progress2 的輸出格式
     依 man rsync 確認，2026-12-16）、OpenSSH（-p、-o BatchMode=yes、-o ConnectTimeout）；
     Python 標準函式庫 urllib.request、json、subprocess、os、shutil.disk_usage、re、shlex
  ② Pi 端 1159999_期末專題_pi：pi_rig/app.py 的 `/api/files`、pi_rig/files.py 的 session 欄位與 rsync_command、
     pi_rig/photo.py 的 SCENE_RE、SESSION_RE；config/schema.py（PiLinkConfig）
  ③ 自行撰寫（M8c，2026-12-16）
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.schema import PiLinkConfig
from gs3d_pipeline.runtime.errors import ExternalToolError, InputError
from gs3d_pipeline.runtime.paths import ProjectPaths

SCENE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")      # 同 pi_rig/photo.py
SESSION_RE = re.compile(r"^\d{8}_\d{6}$")
FETCH_KINDS = ("video", "photo")                                  # 標定（calib）不下載：標定在 Pi 上計算
PARTIAL_PREFIX = ".partial_"
SPACE_MARGIN = 1.1                                                # 剩餘空間 ≥ session 大小 × 1.1
PROGRESS_EVERY_S = 10.0
SSH_FAILED = 255                                                  # rsync：遠端 shell（ssh）失敗
# [引用] man rsync（3.5.2）--info=progress2：「1,238,099B 100%    150KB/s    0:00:08  (xfr#5, to-chk=169/396)」
PROGRESS_RE = re.compile(r"^\s*([\d,.]+[A-Za-z]*)\s+(\d{1,3})%\s+(\S+/s)\s+(\d+:\d{2}:\d{2})")


class PiError(InputError):
    """Pi 沒設定、連不上、清單不對或 session 不能下載（結束碼 1）。"""


@dataclass(frozen=True)
class PiLink:
    host: str
    user: str
    ssh_port: int
    web_port: int
    data_root: str
    timeout_s: float

    @classmethod
    def from_config(cls, cfg: PiLinkConfig) -> PiLink:
        if not cfg.host:
            raise PiError("configs/pipeline.yaml 的 pi.host 還沒設定：填入 Pi 的 IP（README「從 Pi 下載」）")
        return cls(cfg.host, cfg.user, cfg.ssh_port, cfg.web_port, cfg.data_root.rstrip("/") or "/", cfg.timeout_s)

    @property
    def files_url(self) -> str:
        return f"http://{self.host}:{self.web_port}/api/files"

    def remote_dir(self, kind: str, scene: str, session: str) -> str:
        return f"{self.data_root}/{kind}/{scene}/{session}/"


# ---------------------------------------------------------------- 名稱與路徑
def check_names(scene: str, session: str, kind: str) -> None:
    if not SCENE_RE.match(scene):
        raise PiError(f"場景名稱不合規則（{SCENE_RE.pattern}）：{scene!r}")
    if not SESSION_RE.match(session):
        raise PiError(f"session 名稱不合規則（YYYYMMDD_HHMMSS）：{session!r}")
    if kind not in FETCH_KINDS:
        raise PiError(f"--kind 只能是 {'、'.join(FETCH_KINDS)}：{kind!r}")


def incoming_dir(paths: ProjectPaths, scene: str) -> Path:
    return paths.workspace / "incoming" / scene


def final_dir(paths: ProjectPaths, scene: str, session: str) -> Path:
    return incoming_dir(paths, scene) / session


def partial_dir(paths: ProjectPaths, scene: str, session: str) -> Path:
    return incoming_dir(paths, scene) / f"{PARTIAL_PREFIX}{session}"


def dir_size(path: Path) -> int:
    total = 0
    for dirpath, _, names in os.walk(path):
        for n in names:
            try:
                total += (Path(dirpath) / n).lstat().st_size
            except OSError:
                continue
    return total


# ---------------------------------------------------------------- 清單
HttpGet = Callable[[str, float], bytes]


def http_get(url: str, timeout: float) -> bytes:
    # [引用] Python 標準函式庫 urllib.request.urlopen（逾時、連不上時 raise OSError 的子類別 URLError / TimeoutError）
    with urllib.request.urlopen(url, timeout=timeout) as r:     # 網址由設定組成（http://<pi.host>:<web_port>/…）
        data: bytes = r.read()
    return data


def list_remote(link: PiLink, get: HttpGet = http_get) -> list[dict[str, Any]]:
    """Pi 上所有 session（Pi 網頁 /api/files 的 sessions，新的在前）。"""
    url = link.files_url
    try:
        raw = get(url, link.timeout_s)
    except (OSError, ValueError) as e:
        raise PiError(f"讀不到 Pi 網頁 {url}：{e}（Pi 要開機，並執行 python -m pi_rig）") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise PiError(f"{url} 的回應不是 JSON") from None
    if not isinstance(data, dict) or data.get("ok") is not True:
        err = data.get("error") if isinstance(data, dict) else None
        raise PiError(f"{url} 回報錯誤：{err or '格式不符'}")
    root = str(data.get("root") or "").rstrip("/")
    if root != link.data_root:
        raise PiError(f"Pi 的資料根目錄是 {root!r}，與 configs/pipeline.yaml 的 pi.data_root {link.data_root!r} 不同")
    sessions = data.get("sessions")
    if not isinstance(sessions, list):
        raise PiError(f"{url} 的回應沒有 sessions 清單")
    return [dict(s) for s in sessions if isinstance(s, dict)]


def downloadable(s: Mapping[str, Any]) -> tuple[bool, str | None]:
    """（能不能下載, 不能的原因）。"""
    if s.get("kind") not in FETCH_KINDS:
        return False, "標定 session 不下載（標定在 Pi 上計算）"
    if not SCENE_RE.match(str(s.get("scene", ""))) or not SESSION_RE.match(str(s.get("session", ""))):
        return False, "名稱不合規則"
    if s.get("open"):
        return False, "正在錄影 / 拍攝中"
    if not s.get("ended"):
        return False, "還沒結束（沒有 session_summary.json；可在 Pi 網頁結束這個 session）"
    return True, None


def find_remote(sessions: Sequence[Mapping[str, Any]], kind: str, scene: str, session: str) -> Mapping[str, Any]:
    for s in sessions:
        if s.get("kind") == kind and s.get("scene") == scene and s.get("session") == session:
            return s
    raise PiError(f"Pi 上沒有 {kind}/{scene}/{session}")


# ---------------------------------------------------------------- rsync
def rsync_command(link: PiLink, kind: str, scene: str, session: str, dest: Path) -> list[str]:
    """rsync 指令（不加 --delete：只增不刪）。"""
    ssh = f"ssh -p {link.ssh_port} -o BatchMode=yes -o ConnectTimeout=10"
    return ["rsync", "-a", "--partial", "--info=progress2", "--no-inc-recursive", "-e", ssh,
            f"{link.user}@{link.host}:{link.remote_dir(kind, scene, session)}", f"{dest.as_posix()}/"]


class ProgressPrinter:
    """rsync 的輸出行：progress2 的行每 every_s 秒印一次，其他行（錯誤訊息）照印。"""

    def __init__(self, out: Callable[[str], None], every_s: float = PROGRESS_EVERY_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.out = out
        self.every_s = every_s
        self.clock = clock
        self.last: tuple[str, str, str, str] | None = None
        self._printed = -1e18

    @staticmethod
    def parse(line: str) -> tuple[str, str, str, str] | None:
        m = PROGRESS_RE.match(line)
        return (m.group(1), m.group(2), m.group(3), m.group(4)) if m else None

    @staticmethod
    def text(p: tuple[str, str, str, str]) -> str:
        return f"  已傳 {p[0]}（{p[1]}%）、{p[2]}、預估剩餘 {p[3]}"

    def __call__(self, line: str) -> None:
        p = self.parse(line)
        if p is None:
            self.out(line.rstrip())
            return
        self.last = p
        now = self.clock()
        if now - self._printed >= self.every_s:
            self._printed = now
            self.out(self.text(p))

    def finish(self) -> None:
        if self.last is not None:
            self.out(self.text(self.last))


RsyncRunner = Callable[[Sequence[str], Callable[[str], None]], int]


def run_rsync(cmd: Sequence[str], on_line: Callable[[str], None]) -> int:
    """執行 rsync，輸出以 \\r、\\n 分行交給 on_line；回傳結束碼。中斷時等 rsync 結束（它也收到同一個 SIGINT）。"""
    proc = subprocess.Popen(list(cmd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    assert proc.stdout is not None
    buf = b""
    try:
        while True:
            chunk = os.read(proc.stdout.fileno(), 65536)
            if not chunk:
                break
            buf += chunk
            *lines, buf = re.split(rb"[\r\n]", buf)
            for ln in lines:
                if ln.strip():
                    on_line(ln.decode("utf-8", errors="replace"))
        if buf.strip():
            on_line(buf.decode("utf-8", errors="replace"))
        return proc.wait()
    except BaseException:
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        raise
    finally:
        proc.stdout.close()


@dataclass(frozen=True)
class FetchResult:
    dest: Path
    resync: bool                 # True：已下載過，這次只補檔
    bytes_remote: int
    seconds: float


def fetch(paths: ProjectPaths, link: PiLink, scene: str, session: str, kind: str = "video", *,
          list_fn: Callable[[PiLink], list[dict[str, Any]]] | None = None, run: RsyncRunner = run_rsync,
          out: Callable[[str], None] = print, disk_free: Callable[[Path], int] | None = None,
          clock: Callable[[], float] = time.monotonic) -> FetchResult:
    """gs3d pi fetch：檢查 → rsync 到 .partial_<session>/ → 改名（已下載過時直接補到原資料夾）。"""
    check_names(scene, session, kind)
    remote = find_remote((list_fn or list_remote)(link), kind, scene, session)
    ok, reason = downloadable(remote)
    if not ok:
        raise PiError(f"{kind}/{scene}/{session} 不能下載：{reason}")
    final, part = final_dir(paths, scene, session), partial_dir(paths, scene, session)
    resync = final.is_dir()
    dest = final if resync else part
    dest.parent.mkdir(parents=True, exist_ok=True)
    size = int(remote.get("bytes") or 0)
    need = int(size * SPACE_MARGIN) - (dir_size(dest) if dest.is_dir() else 0)
    free = (disk_free or (lambda p: shutil.disk_usage(p).free))(dest.parent)
    if need > free:
        raise PiError(f"工作區空間不足：需要約 {need / 1e9:.1f} GB，剩 {free / 1e9:.1f} GB（{dest.parent}）")
    cmd = rsync_command(link, kind, scene, session, dest)
    out(f"下載 {kind}/{scene}/{session}（{size / 1e9:.2f} GB）→ {paths.ws_rel(dest)}"
        + ("（已下載過：只補新的或不同的檔案）" if resync else ""))
    out("指令：" + shlex.join(cmd))
    t0 = clock()
    printer = ProgressPrinter(out, clock=clock)
    code = run(cmd, printer)
    printer.finish()
    if code == SSH_FAILED:
        raise PiError(f"ssh 連不上 Pi 或需要密碼（rsync 結束碼 {code}）：請在伺服器執行一次 "
                      f"ssh-copy-id -p {link.ssh_port} {link.user}@{link.host}")
    if code != 0:
        raise ExternalToolError(f"rsync 失敗（結束碼 {code}）；已下載的部分留在 {paths.ws_rel(dest)}，再執行一次會接續")
    if not resync:
        if final.exists():
            raise PiError(f"{paths.ws_rel(final)} 在下載期間出現了，下載的內容留在 {paths.ws_rel(part)}")
        part.rename(final)
    out(f"完成：{paths.ws_rel(final)}（{clock() - t0:.0f} 秒）")
    return FetchResult(final, resync, size, clock() - t0)
