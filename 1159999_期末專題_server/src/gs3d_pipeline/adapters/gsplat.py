"""gsplat（examples/simple_trainer.py）：組訓練指令、以 `--help` 確認參數名稱、解析訓練記錄與輸出檔。

- 指令的組成全部在這裡（TrainPlan），train 步驟只負責執行與整理結果。
  因此不訓練也能得到完整的指令（--dry-run、與原版比對的測試）。
- 參數順序與原資料夾 S10/train.py 相同：
  <command 樣板（替換 {python} 等）> [--disable-video] <extra_args…> <設定組 args…> [--steps-scaler <倍率>]。
- 參數名稱檢查（2026-12-12 使用者決定，原版沒有）：執行 `simple_trainer.py <策略> --help`，
  指令中的 `--參數` 都要出現在說明中。gsplat 以 tyro 產生命令列，策略是子指令，`--help` 要放在策略後面
  才會列出該策略的參數（例：mcmc 的 --strategy.cap-max）。
- gsplat 的輸出檔名用「實際步數 − 1」（steps_scaler ≠ 1 時實際步數 = int(max_steps × 倍率)）。

程式來源：
  ① gsplat v1.5.3（github.com/nerfstudio-project/gsplat，commit 937e299，Apache-2.0）：
     examples/simple_trainer.py 的命令列（tyro.extras.overridable_config_cli，策略 default / mcmc 為子指令）、
     Config.adjust_steps（int(步數 × 倍率)）、Runner.train / Runner.eval 的輸出檔名與 JSON 欄位、
     checkpoint 結構 {"step", "splats"}、記錄中的「Scene scale:」「Model initialized. Number of GS:」；
     examples/datasets/colmap.py 的 Parser（data_factor > 1 時要求 images_<f>/ 已存在、「[Parser]」訊息、
     「is not PINHOLE」警告）。
     tqdm 的進度格式（「 13500/30000 [05:00<06:00, 45.0it/s]」）。
     PyTorch torch.load（weights_only=True，只讀張量）；OpenCV cv2.resize（INTER_AREA）；
     Python 標準函式庫 subprocess、re、difflib（get_close_matches）、concurrent.futures
  ② 移植自原資料夾 S10/train.py（2026-12-12，指令與檔名規則不變）：
     PROGRESS_RE、git_commit、prepare_downscaled、step_of、指令樣板替換（fill）、設定組選用與實際步數換算、
     on_line 的記錄解析、stat_json、checkpoint 轉 PLY、cfg.yml 的 normalize_world_space 判斷
     本專題 core/gs_ply.py（from_splats、write_ply）、core/images.py（imread、imwrite）、runtime/io.py（link_or_copy）
  ③ 自行撰寫：TrainPlan / plan_training（把原本 main() 中的指令組成整理成可測試的函式）、
     --help 參數名稱檢查（help_options、used_options、check_help）、TrainLogInfo、GsplatOutputs；
     M6b（2026-12-13）：auto_steps_scaler（依影像數放大步數）、plan_training 的 steps_scaler / test_every 覆寫；
     2026-12-22（PLAN.md 第 5.30 節）：中途存檔（mid_steps、with_mid_steps）、異常判斷（TrainHealth）
"""

from __future__ import annotations

import difflib
import math
import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.schema import TrainerConfig
from gs3d_pipeline.core.gs_ply import from_splats, write_ply
from gs3d_pipeline.core.images import imread, imwrite
from gs3d_pipeline.runtime.io import link_or_copy, read_json

TRAINER_SCRIPT = Path("examples") / "simple_trainer.py"
PROGRESS_RE = re.compile(r"(\d+)/(\d+) \[([\d:]+)<([\d:?]+)")      # tqdm：「 13500/30000 [05:00<06:00, 45.0it/s]」
OPT_RE = re.compile(r"(?<![\w-])--([A-Za-z][\w.\-]*)")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
NOT_NORMALIZED_RE = re.compile(r"^normalize_world_space:\s*false\s*$", re.M)
MID_STEP_FLAGS = ("--eval-steps", "--save-steps", "--ply-steps")
# [引用] gsplat v1.5.3 strategy/mcmc.py、strategy/default.py 印出的增密紀錄
RELOCATED_RE = re.compile(r"Step (\d+): Relocated (\d+) GSs")
COUNT_RE = re.compile(r"Now having (\d+) GSs")
NAN_LOSS_RE = re.compile(r"\bloss=nan\b")
DEAD_RATIO = 0.9                       # 一次重新配置有這麼多比例的高斯失效 = 異常（正常約 25–35%）
DEAD_STREAK = 5                        # 連續幾次才判斷模型已經壞掉
DEAD_AFTER = 0.05                      # 總步數的這個比例之前不判斷（剛開始時失效較多是正常的）
LOW_COUNT_RATIO = 0.2                  # 高斯數低於初始的這個比例時提醒
HELP_TIMEOUT_S = 300                  # 載入 torch 與 gsplat 約 5–10 秒；第一次編譯 CUDA 擴充時較久
HELP_COLUMNS = "400"                   # tyro 依終端機寬度換行；給寬一點，參數名稱不會被切開


# ---------------------------------------------------------------- 小工具
def git_commit(repo: Path) -> str | None:
    """repo 的 git commit（無法取得時 None）。"""
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                           timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def step_of(p: Path) -> int:
    """gsplat 輸出檔名中的步數（第一個數字），例：ckpt_29999_rank0.pt → 29999；沒有數字時 −1。"""
    m = re.findall(r"\d+", Path(p).stem)
    return int(m[0]) if m else -1


def prepare_downscaled(src: Path, dst: Path, factor: int, workers: int = 8, allow_link: bool = True) -> Path:
    """data_factor > 1：建 dst/images（硬連結）、dst/sparse/0、dst/images_<f>/*.png（INTER_AREA 縮小）。

    gsplat Parser 要求 images_<f>/ 已存在；其中若是 .jpg 會自行另存 images_<f>_png（寫進資料夾），
    因此這裡直接給 PNG，gsplat 就只讀不寫。
    allow_link=False（上游是匯入的原資料夾 run）：改為複製，不在原資料夾的檔案上建立硬連結。
    """
    import cv2

    (dst / "sparse" / "0").mkdir(parents=True, exist_ok=True)
    for b in sorted((src / "sparse" / "0").glob("*.bin")):
        link_or_copy(b, dst / "sparse" / "0" / b.name, allow_link)
    small_dir = dst / f"images_{factor}"
    small_dir.mkdir(parents=True, exist_ok=True)

    def one(p: Path) -> None:
        link_or_copy(p, dst / "images" / p.name, allow_link)
        img = imread(p)
        if img is None:
            raise OSError(f"無法讀取影像：{p}")
        h, w = img.shape[:2]
        size = (round(w / factor), round(h / factor))
        # [引用] OpenCV cv2.resize：INTER_AREA 縮小
        imwrite(small_dir / (p.stem + ".png"), cv2.resize(img, size, interpolation=cv2.INTER_AREA))

    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, sorted(p for p in (src / "images").iterdir() if p.is_file())))
    return dst


# ---------------------------------------------------------------- 指令
@dataclass(frozen=True)
class TrainPlan:
    """一次訓練的設定與完整指令（設定組合併後）。"""

    python: str
    gsplat_dir: Path
    preset: str
    strategy: str
    preset_args: list[str]
    steps_scaler: float
    max_steps: int
    data_factor: int
    test_every: int
    data_dir: Path
    result_dir: Path
    cmd: list[str] = field(default_factory=list)

    @property
    def script(self) -> Path:
        return self.gsplat_dir / TRAINER_SCRIPT

    @property
    def eff_steps(self) -> int:
        # [引用] gsplat Config.adjust_steps：int(步數 × 倍率)
        return int(self.max_steps * self.steps_scaler)

    @property
    def last_step(self) -> int:
        """gsplat 輸出檔名的步數（實際步數 − 1）。"""
        return self.eff_steps - 1

    @property
    def normalizes_world(self) -> bool:
        """指令中沒有 --no-normalize-world-space：gsplat 會正規化座標，PLY 不在 align 的公尺座標。"""
        return "--no-normalize-world-space" not in self.cmd

    def help_command(self) -> list[str]:
        """`<python> simple_trainer.py <策略> --help`：列出該策略可用的全部參數。"""
        return [self.python, str(self.script), self.strategy, "--help"]


def fill_template(arg: str, subs: Mapping[str, object]) -> str:
    """把 {python}、{data_dir} 等替換成實際值（同原版 fill：依序 str.replace）。"""
    for k, v in subs.items():
        arg = arg.replace("{" + k + "}", str(v))
    return arg


def preset_scaler(tc: TrainerConfig) -> float:
    """設定組的 steps_scaler（沒有設定時 1）。"""
    pset = tc.presets.get(tc.preset or "baseline")
    return float(pset.steps_scaler) if pset is not None and pset.steps_scaler else 1.0


def auto_steps_scaler(max_steps: int, base_scaler: float, steps_per_image: int, n_train: int,
                      max_scaler: float) -> float:
    """依訓練影像數放大步數（M6b）：總步數 = max(max_steps × 設定組倍率, steps_per_image × 訓練影像數)。

    回傳 --steps-scaler（取到小數 4 位）；上限 max(設定組倍率, max_scaler)。steps_per_image 0 = 設定組倍率不變。
    """
    if steps_per_image <= 0 or n_train <= 0:
        return base_scaler
    need = steps_per_image * n_train / max_steps
    s = min(max(base_scaler, need), max(base_scaler, max_scaler))
    return base_scaler if s == base_scaler else math.ceil(s * 1e4) / 1e4


def _scaler_text(s: float) -> str:
    return f"{s:.4f}".rstrip("0").rstrip(".")


def mid_steps(max_steps: int, n: int) -> list[int]:
    """中途存檔與評估的步數（還沒乘上 --steps-scaler），平均分成 n + 1 段：30000、3 → [7500, 15000, 22500]。"""
    return sorted({s for k in range(1, n + 1) if 0 < (s := max_steps * k // (n + 1)) < max_steps})


def with_mid_steps(cmd: Sequence[str], steps: Sequence[int]) -> list[str]:
    """在 --eval-steps、--save-steps、--ply-steps 原本的步數前面加上中途的步數。

    # [引用] gsplat simple_trainer.py Config：eval_steps、save_steps、ply_steps 都是整數清單，
    #        adjust_steps 會把每一個乘上 steps_scaler
    """
    out: list[str] = []
    for a in cmd:
        out.append(a)
        if a in MID_STEP_FLAGS:
            out += [str(s) for s in steps]
    return out


def plan_training(tc: TrainerConfig, *, python: str, gsplat_dir: Path, data_dir: Path,
                  result_dir: Path, steps_scaler: float | None = None, test_every: int | None = None,
                  mid: Sequence[int] = ()) -> TrainPlan:
    """依 pipeline.trainer 與設定組組出指令（同原版 S10 main() 的「資料與指令」）。

    python、gsplat_dir 由呼叫端解析（設定的 ~ 與相對路徑）；data_dir 是實際給 gsplat 的資料夾
    （data_factor > 1 時是縮小影像的資料夾）。
    steps_scaler：取代設定組的倍率（M6b，依影像數放大步數時）；test_every：取代 trainer.test_every
    （M6b，錄影的整段留出依排列決定）；mid：中途存檔與評估的步數（mid_steps）。都省略時指令同原版。
    """
    pname = tc.preset or "baseline"
    pset = tc.presets.get(pname)                       # 沒有 presets 時沿用第 1 版的行為（schema 已檢查名稱）
    strategy = (pset.strategy if pset is not None and pset.strategy else None) or tc.strategy
    p_args = list(pset.args) if pset is not None else []
    base = preset_scaler(tc)
    scaler = base if steps_scaler is None else float(steps_scaler)
    te = tc.test_every if test_every is None else int(test_every)
    subs: dict[str, object] = {"python": python, "gsplat_dir": gsplat_dir, "strategy": strategy,
                               "data_dir": data_dir, "data_factor": tc.data_factor, "result_dir": result_dir,
                               "max_steps": tc.max_steps, "test_every": te}
    cmd = [fill_template(a, subs) for a in tc.command]
    if mid:
        cmd = with_mid_steps(cmd, mid)
    if tc.disable_video:
        cmd.append("--disable-video")
    cmd += list(tc.extra_args)
    cmd += p_args
    if scaler != 1.0:
        cmd += ["--steps-scaler", f"{scaler:g}" if scaler == base else _scaler_text(scaler)]
    return TrainPlan(python=python, gsplat_dir=gsplat_dir, preset=pname, strategy=strategy, preset_args=p_args,
                     steps_scaler=scaler, max_steps=tc.max_steps, data_factor=tc.data_factor,
                     test_every=te, data_dir=data_dir, result_dir=result_dir, cmd=cmd)


# ---------------------------------------------------------------- 參數名稱檢查（--help）
def help_options(txt: str) -> set[str]:
    """`--help` 輸出中列出的參數名稱（不含 --）；tyro 的布林參數會同時列出 --x 與 --no-x。"""
    return set(OPT_RE.findall(ANSI_RE.sub("", txt)))


def used_options(cmd: Sequence[str]) -> list[str]:
    """指令中的 --參數名稱（不含 --，依出現順序、不重複）。"""
    out: list[str] = []
    for a in cmd:
        m = OPT_RE.fullmatch(str(a))
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out


def missing_options(help_txt: str, cmd: Sequence[str]) -> tuple[list[str], set[str]]:
    """回傳（指令中 --help 沒有列出的參數名稱, --help 列出的全部名稱）。"""
    avail = help_options(help_txt)
    return [u for u in used_options(cmd) if u not in avail], avail


def close_hint(missing: Sequence[str], avail: set[str]) -> str:
    hint = "；".join(f"--{u}（相近：{', '.join('--' + c for c in difflib.get_close_matches(u, avail, 3)) or '無'}）"
                    for u in missing)
    if not avail:
        hint += "；--help 沒有列出任何參數：gsplat 可能無法載入（見 logs/help_simple_trainer.log）"
    return hint


def help_text(cmd: Sequence[str], env: Mapping[str, str] | None = None) -> tuple[int | None, str]:
    """執行 `simple_trainer.py <策略> --help`，回傳（結束碼, stdout + stderr）；無法執行時結束碼 None。"""
    full_env = {**os.environ, **(env or {}), "COLUMNS": HELP_COLUMNS, "NO_COLOR": "1"}
    try:
        r = subprocess.run(list(cmd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=HELP_TIMEOUT_S, check=False, env=full_env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"{type(e).__name__}: {e}"
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def check_help(plan: TrainPlan, logs: Path) -> tuple[list[str], str]:
    """以 `--help` 比對 plan.cmd 的參數名稱；輸出存在 logs/help_simple_trainer.log。

    回傳（不存在的參數名稱, 說明）；全部存在時為（[], ""）。
    """
    logs.mkdir(parents=True, exist_ok=True)
    hcmd = plan.help_command()
    code, txt = help_text(hcmd)
    (logs / "help_simple_trainer.log").write_text("$ " + " ".join(hcmd) + f"\n(結束碼 {code})\n" + txt,
                                                  encoding="utf-8")
    missing, avail = missing_options(txt, plan.cmd)
    return missing, (close_hint(missing, avail) if missing else "")


# ---------------------------------------------------------------- 訓練記錄
@dataclass
class TrainLogInfo:
    """訓練記錄中讀到的資訊（同原版 on_line 的 info）。"""

    scene_scale: float | None = None
    n_init: int | None = None
    not_pinhole: bool = False
    progress: tuple[int, int, str, str] | None = None     # （目前步數, 總步數, 已用時間, 預估剩餘）


def parse_progress(line: str) -> tuple[int, int, str, str] | None:
    """tqdm 的進度行 →（i, n, 已用, 剩餘）；不是進度行時 None。"""
    m = PROGRESS_RE.search(line)
    return (int(m[1]), int(m[2]), m[3], m[4]) if m else None


def parse_line(line: str, info: TrainLogInfo) -> str | None:
    """解析一行記錄並更新 info，回傳種類：progress | scene_scale | n_init | parser | not_pinhole | None。"""
    p = parse_progress(line)
    if p is not None:
        info.progress = p
        return "progress"
    s = line.strip()
    if s.startswith("Scene scale:"):
        info.scene_scale = float(s.split(":", 1)[1])
        return "scene_scale"
    if s.startswith("Model initialized. Number of GS:"):
        info.n_init = int(s.rsplit(":", 1)[1])
        return "n_init"
    if s.startswith("[Parser]"):
        return "parser"
    if "is not PINHOLE" in s:
        info.not_pinhole = True
        return "not_pinhole"
    return None


def gpu_memory_ratio() -> float | None:
    """顯示卡記憶體已用的比例（nvidia-smi，所有程序合計；多張時取最高的）；查不到時 None。"""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=5, check=False)
        rows = [[float(v) for v in line.split(",")] for line in r.stdout.splitlines() if line.strip()]
        return max((used / total for used, total in rows), default=None)
    except (OSError, subprocess.TimeoutExpired, ValueError, ZeroDivisionError):
        return None


class TrainHealth:
    """由 gsplat 的記錄判斷模型是不是壞掉了（PLAN.md 第 5.30 節）；feed() 每一行呼叫一次。

    回傳 ("stop", 原因)：繼續訓練沒有意義；("warn", 說明)：只提醒；正常時 None。
    兩種都只回傳一次（使用者選擇不自動停止時，才不會每一行都警告）。
    """

    def __init__(self, total_steps: int) -> None:
        self.total = total_steps
        self.n_init: int | None = None
        self.streak = 0
        self._relocated: tuple[int, int] | None = None        # （步數, 失效的顆數），等同一次的總數
        self._warned_low = False
        self._broken = False

    def feed(self, line: str) -> tuple[str, str] | None:
        if self._broken:
            return None
        if NAN_LOSS_RE.search(line):
            self._broken = True
            return "stop", "訓練誤差變成無效數值（nan）"
        if (r := RELOCATED_RE.search(line)) is not None:
            self._relocated = int(r[1]), int(r[2])
        c = COUNT_RE.search(line)
        if c is None:
            return None
        n = int(c[1])
        if self._relocated is not None and n > 0:              # MCMC：先印失效的顆數，再印總數
            step, dead = self._relocated
            self._relocated = None
            self.streak = self.streak + 1 if dead / n > DEAD_RATIO else 0
            if self.streak >= DEAD_STREAK and step >= DEAD_AFTER * self.total:
                self._broken = True
                return "stop", (f"第 {step} 步時，{dead / n:.0%} 的高斯已經失效（幾乎透明），連續 {self.streak} 次"
                                f"都超過 {DEAD_RATIO:.0%}：模型已經壞掉，繼續訓練不會恢復，記憶體也會用完")
        if self.n_init and n < LOW_COUNT_RATIO * self.n_init and not self._warned_low:
            self._warned_low = True
            return "warn", f"高斯數降到 {n}，不到初始 {self.n_init} 的 {LOW_COUNT_RATIO:.0%}，畫面細節可能不夠"
        return None


# ---------------------------------------------------------------- 輸出檔
class GsplatOutputs:
    """gsplat 的 result_dir 內容（檔名用「實際步數 − 1」）。"""

    def __init__(self, result_dir: Path, last_step: int) -> None:
        self.dir = Path(result_dir)
        self.last = int(last_step)

    def plys(self) -> list[Path]:
        return sorted(self.dir.glob("ply/point_cloud_*.ply"), key=step_of)

    def ckpts(self) -> list[Path]:
        return sorted(self.dir.glob("ckpts/ckpt_*_rank0.pt"), key=step_of)

    def cfg_text(self) -> str:
        p = self.dir / "cfg.yml"
        return p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""

    def _stat_json(self, pattern: str, exact: Path) -> dict[str, Any]:
        """指定步數的 JSON；不存在時取步數最大的一個；都沒有時 {}。"""
        if exact.exists():
            return dict(read_json(exact))
        c = sorted(self.dir.glob(pattern), key=step_of)
        return dict(read_json(c[-1])) if c else {}

    def val_stats(self) -> dict[str, Any]:
        # [引用] gsplat Runner.eval：stats/val_step{step:04d}.json（psnr、ssim、lpips、ellipse_time、num_GS、cc_*）
        return self._stat_json("stats/val_step*.json", self.dir / "stats" / f"val_step{self.last:04d}.json")

    def train_stats(self) -> dict[str, Any]:
        # [引用] gsplat Runner.train：stats/train_step{step:04d}_rank0.json（mem、ellipse_time、num_GS）
        return self._stat_json("stats/train_step*_rank0.json",
                               self.dir / "stats" / f"train_step{self.last:04d}_rank0.json")

    def val_renders(self) -> list[Path]:
        # [引用] gsplat Runner.eval：renders/val_step{step}_{i:04d}.png（左實拍、右渲染）
        return sorted(self.dir.glob(f"renders/val_step{self.last}_*.png"))

    def progress_evals(self) -> list[dict[str, Any]]:
        """每一次評估的品質（中途存檔時有多次），步數由小到大。"""
        out = []
        for p in sorted(self.dir.glob("stats/val_step*.json"), key=step_of):
            d = read_json(p)
            out.append({"step": step_of(p) + 1, **{k: d.get(k) for k in ("psnr", "ssim", "lpips", "num_GS")}})
        return out

    def drop_intermediate(self) -> int:
        """刪除最後一次以外的模型與對照圖（評估的數字保留）；回傳刪除的檔案數。"""
        old = [p for p in self.plys() if step_of(p) != self.last]
        old += [p for p in self.dir.glob("renders/val_step*_*.png") if step_of(p) != self.last]
        for p in old:
            p.unlink()
        return len(old)


def world_not_normalized(cfg_txt: str) -> bool:
    """gsplat cfg.yml 為 normalize_world_space: false（高斯在 align 的公尺座標）。"""
    return bool(NOT_NORMALIZED_RE.search(cfg_txt))


def checkpoint_to_ply(ckpt: Path, out: Path) -> None:
    """gsplat 沒有輸出 PLY 時的備案：由 checkpoint 的 splats 轉成 3DGS PLY。"""
    import torch

    # [引用] gsplat simple_trainer.py 的 checkpoint 結構 {"step", "splats"}；torch.load 只讀張量
    ck = torch.load(ckpt, map_location="cpu", weights_only=True)
    write_ply(out, from_splats(ck["splats"]))
