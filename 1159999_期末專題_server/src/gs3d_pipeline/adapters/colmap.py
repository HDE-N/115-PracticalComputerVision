"""COLMAP（命令列）：組指令、以 `colmap <指令> -h` 確認參數名稱、解析 mapper 記錄中的 GPU 訊息。

- 指令的組成全部在這裡（SfmCommands），sfm 步驟只負責依序執行與 GPU 失敗時改跑 CPU 版。
  因此不執行 COLMAP 也能得到完整的指令（--dry-run、與原版比對的測試）。
- 參數順序與原資料夾 S8/sfm.py 相同：<bin> <指令> <參數…> <設定組參數…> <extra_args…> --log_target stderr。
- COLMAP 改版時參數名稱常會變（例：COLMAP 4 的 FeatureExtraction.* / FeatureMatching.*）。名稱不符時 COLMAP 會報錯，
  但有些情況要跑到一半才發現；執行前先以 -h 檢查，可以在開始前就停下並列出相近的名稱。

程式來源：
  ① COLMAP 4.2.1（github.com/colmap/colmap，BSD）：feature_extractor、rig_configurator、exhaustive_matcher、
     matches_importer、vocab_tree_matcher、mapper、global_mapper、image_undistorter、model_converter、
     patch_match_stereo、stereo_fusion、poisson_mesher、delaunay_mesher 的命令列參數
     （名稱以 COLMAP 4.2.1 的 -h 確認，見 configs/pipeline.yaml 的註解）；
     Python 標準函式庫 subprocess（執行 -h）、re、difflib（get_close_matches 找相近名稱）、shutil.which
  ② 移植自原資料夾（2026-12-12，指令與參數順序不變）：
     common/core/colmap_cli.py 的 OPT_RE、SKIP_OPTS、verify_options、check_plan；
     S8/sfm.py 的 MAPPER_COMMANDS、MATCHER_COMMANDS、extra_for、GPU_LOG_RE、ANSI_RE、GPU_FALLBACK_RE、
     main() 中的 cmd()、fe_args、mapper_args、by_kind、參數檢查清單（plan）、配對與轉檔指令、mapper 記錄解析
     config/schema.py（ColmapConfig）
     M3（2026-12-12）：S11/dense.py 的 MESHERS、plan、cmd、progress_printer 的進度格式
     （image_undistorter、patch_match_stereo、stereo_fusion、poisson_mesher、delaunay_mesher 的參數）
  ③ 自行撰寫：SfmSettings / SfmCommands（把原本 main() 中的閉包整理成可測試的類別）、find_colmap、
     DenseCommands（同上，dense 的指令）；
     M6b（2026-12-13）：matcher: auto 依影像數（exhaustive_max_images）、詞彙樹可寫 COLMAP URI（is_uri）
"""

from __future__ import annotations

import difflib
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gs3d_pipeline.config.schema import ColmapConfig, DenseToolConfig

OPT_RE = re.compile(r"--([A-Za-z_][\w.]*)")
SKIP_OPTS = {"log_target"}            # 全域參數，原版 S8 已實測可用（各指令的 -h 不一定列出）
HELP_TIMEOUT_S = 120

MAPPER_COMMANDS = {"incremental": "mapper", "global": "global_mapper"}
# colmap.extra_args.matcher 套用到哪些 COLMAP 配對指令
# （原版 P1 修正：原本以指令名稱查表，extra_args.matcher 永遠查不到）
MATCHER_COMMANDS = ("exhaustive_matcher", "sequential_matcher", "matches_importer", "vocab_tree_matcher",
                    "spatial_matcher", "transitive_matcher")

GPU_LOG_RE = re.compile(r"gpu|cuda", re.IGNORECASE)
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
GPU_FALLBACK_RE = re.compile(r"fall(ing)?\s*back|without\s+cuda|not\s+compiled|no\s+cuda|cpu", re.IGNORECASE)


# ---------------------------------------------------------------- 執行檔與參數檢查
def find_colmap(bin_: str, resolved: Path) -> Path | None:
    """COLMAP 執行檔：resolved（設定的路徑，已展開 ~ 與相對路徑）存在就用它；
    bin_ 是不含路徑的名稱（例：colmap）時改找 PATH。都找不到時回傳 None。"""
    if resolved.exists():
        return resolved
    if "/" not in bin_:
        w = shutil.which(bin_)
        if w:
            return Path(w)
    return None


def extra_for(extra: Mapping[str, Sequence[str]], name: str) -> list[str]:
    """colmap.extra_args 中要加在指令 name 後面的參數：配對指令先加共用的 extra_args.matcher，再加以指令名稱指定的。"""
    common = (extra.get("matcher") or []) if name in MATCHER_COMMANDS else []
    return [str(x) for x in [*common, *(extra.get(name) or [])]]


def help_text(colmap: Path, sub: str) -> str:
    """`colmap <sub> -h` 的輸出（stdout + stderr）；無法執行時回傳錯誤訊息。"""
    try:
        r = subprocess.run([str(colmap), sub, "-h"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=HELP_TIMEOUT_S, check=False)
        return (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"{type(e).__name__}: {e}"


def missing_options(txt: str, args: Sequence[object]) -> tuple[list[str], set[str]]:
    """回傳（args 中 -h 沒有列出的參數名稱, -h 列出的全部名稱）。"""
    avail = set(OPT_RE.findall(txt))
    used = [s[2:] for s in map(str, args) if s.startswith("--")]
    return [u for u in dict.fromkeys(used) if u not in avail and u not in SKIP_OPTS], avail


def verify_options(colmap: Path, sub: str, args: Sequence[object], logs: Path) -> tuple[list[str], set[str]]:
    """執行 `colmap <sub> -h` 並比對參數名稱；-h 輸出存在 logs/help_<sub>.log。"""
    logs.mkdir(parents=True, exist_ok=True)
    txt = help_text(colmap, sub)
    (logs / f"help_{sub}.log").write_text(txt, encoding="utf-8")
    return missing_options(txt, args)


VERSION_RE = re.compile(r"COLMAP (\d+(?:\.\d+)+)")


def version_from_help(txt: str) -> str | None:
    """-h 輸出開頭的版本，例：「COLMAP 4.2.1 (Commit Unknown on Unknown with CUDA, std hash maps)」→ 4.2.1。"""
    m = VERSION_RE.search(txt)
    return m.group(1) if m else None


def close_hint(missing: Sequence[str], avail: set[str]) -> str:
    hint = "；".join(f"--{u}（相近：{', '.join('--' + c for c in difflib.get_close_matches(u, avail, 3)) or '無'}）"
                    for u in missing)
    if not avail:
        hint += "；-h 沒有列出任何參數，COLMAP 可能沒有這個指令"
    return hint


def check_plan(colmap: Path, plan: Mapping[str, Sequence[object]], logs: Path) -> dict[str, str]:
    """plan = {指令: 要傳入的參數}。回傳 {指令: 說明}，只列出有參數不存在的指令（說明含 -h 中相近的名稱）。"""
    bad: dict[str, str] = {}
    for sub, args in plan.items():
        missing, avail = verify_options(colmap, sub, args, logs)
        if missing:
            bad[sub] = close_hint(missing, avail)
    return bad


# ---------------------------------------------------------------- mapper 記錄
def mapper_gpu_lines(log_text: str) -> list[str]:
    """mapper 記錄中與 GPU / CUDA 有關的行（去掉終端機顏色碼；不含指令本身那一行）。"""
    return [ANSI_RE.sub("", ln).strip() for ln in log_text.splitlines()
            if GPU_LOG_RE.search(ln) and not ln.startswith("$ ")]


def gpu_fell_back(lines: Sequence[str]) -> bool:
    """記錄中有「改用 CPU」的訊息：COLMAP 在 Ceres 沒有編入 CUDA / cuDSS 時不會失敗，而是印出警告後改用 CPU。"""
    return any(GPU_FALLBACK_RE.search(ln) for ln in lines)


# ---------------------------------------------------------------- sfm 的設定與指令
@dataclass(frozen=True)
class SfmSettings:
    """sfm 本次的選擇（設定組合併後）。"""

    colmap: Path
    extra_args: dict[str, list[str]]
    preset: str
    preset_settings: dict[str, Any]          # 設定組的原始內容（stats 用；只含設定檔中寫出的鍵）
    feature_args: list[str]                  # 設定組：加在 feature_extractor 後面
    matcher_args: list[str]                  # 設定組：加在配對指令後面
    mapper_extra: list[str]                  # 設定組：加在 mapper 後面
    use_gpu: bool                            # colmap.use_gpu 為 auto 或 true
    gpu_auto: bool                           # auto：GPU 失敗時改用 CPU 重跑
    feature_gpu: bool                        # 特徵擷取先用 GPU（設定組 feature_gpu: false 時為 False）
    kind: str                                # incremental | global
    matcher: str                             # exhaustive | sequential
    sequential_overlap: int
    # sequential 時的詞彙樹（已解析的路徑，或 COLMAP URI 原樣）；None = 不做迴路偵測
    vocab_tree: Path | str | None
    calibrated: bool
    use_rig: bool
    camera_model: str
    mapper_gpu_args: list[str] = field(default_factory=list)
    mapper_cpu_args: list[str] = field(default_factory=list)
    mapper_calibrated_args: list[str] = field(default_factory=list)
    mapper_rig_args: list[str] = field(default_factory=list)

    @property
    def mapper_cmd(self) -> str:
        return MAPPER_COMMANDS[self.kind]


def is_uri(path: str) -> bool:
    """COLMAP 的 URI（網址;檔名;sha256，COLMAP 下載並快取）：不轉成專案內的路徑，原樣交給 COLMAP。"""
    return "://" in path


def sfm_settings(cc: ColmapConfig, *, colmap: Path, scene_type: str, calibrated: bool, use_rig: bool,
                 vocab_tree: Path | str | None, preset_raw: Mapping[str, Any] | None = None,
                 n_images: int = 0) -> SfmSettings:
    """由 pipeline.colmap 與場景決定本次的設定（同原版 S8 main() 的「設定組、配對與重建方式」）。

    preset_raw：設定組在 config 中的原始 dict（stats 的 preset_settings）；省略時由 schema 的值產生（不含未寫出的鍵）。
    n_images：影像數；matcher: auto 時 object 場景超過 exhaustive_max_images 改 sequential（M6b）。
    """
    pset = cc.presets.get(cc.preset)
    use_gpu = cc.use_gpu is True or cc.use_gpu == "auto"
    fe_gpu = use_gpu and (pset is None or pset.feature_gpu is not False)
    kind = (pset.mapper_kind if pset is not None and pset.mapper_kind else None) or cc.mapper
    matcher = cc.matcher
    if matcher == "auto":
        matcher = "exhaustive" if scene_type == "object" and n_images <= cc.exhaustive_max_images else "sequential"
    if preset_raw is None:
        preset_raw = pset.model_dump(exclude_unset=True) if pset is not None else {}
    return SfmSettings(
        colmap=colmap, extra_args={k: list(v) for k, v in cc.extra_args.items()},
        preset=cc.preset, preset_settings=dict(preset_raw),
        feature_args=list(pset.feature_extractor) if pset else [], matcher_args=list(pset.matcher) if pset else [],
        mapper_extra=list(pset.mapper_args) if pset else [],
        use_gpu=use_gpu, gpu_auto=cc.use_gpu == "auto", feature_gpu=fe_gpu, kind=kind, matcher=matcher,
        sequential_overlap=cc.sequential_overlap, vocab_tree=vocab_tree if matcher == "sequential" else None,
        calibrated=calibrated, use_rig=use_rig,
        camera_model=cc.camera_model_calibrated if calibrated else cc.camera_model_uncalibrated,
        mapper_gpu_args=cc.mapper_gpu_args.for_kind(kind), mapper_cpu_args=cc.mapper_cpu_args.for_kind(kind),
        mapper_calibrated_args=cc.mapper_args_calibrated.for_kind(kind),
        mapper_rig_args=cc.mapper_args_rig.for_kind(kind),
    )


class SfmCommands:
    """sfm 的 COLMAP 指令（參數順序同原版 S8/sfm.py）。所有路徑都在 run_dir 之下，影像在 images_dir。"""

    def __init__(self, s: SfmSettings, run_dir: Path, images_dir: Path, cams: Sequence[int],
                 cam_params: Mapping[int, Sequence[float]] | None) -> None:
        if s.calibrated and not cam_params:
            raise ValueError("calibrated 時需要每台相機的內參（cam_params）")
        self.s = s
        self.run_dir = Path(run_dir)
        self.images_dir = Path(images_dir)
        self.cams = list(cams)
        self.cam_params = {int(k): [float(v) for v in vals] for k, vals in (cam_params or {}).items()}
        self.db = self.run_dir / "database.db"
        self.sparse = self.run_dir / "sparse"
        self.raw_txt = self.run_dir / "sparse_raw_txt"
        self.undistorted = self.run_dir / "undistorted"
        self.sparse_txt = self.run_dir / "sparse_txt"
        self.match_pairs = self.run_dir / "match_pairs.txt"
        self.rig_config = self.run_dir / "rig_config.json"

    # ---- 共用
    def cmd(self, sub: str, *args: object) -> list[str]:
        return [str(self.s.colmap), sub, *(str(a) for a in args), *extra_for(self.s.extra_args, sub),
                "--log_target", "stderr"]

    def image_list(self, cam: int) -> Path:
        return self.run_dir / f"image_list_cam{cam}.txt"

    # ---- 各指令的參數（不含 bin、指令名稱、extra_args）
    def _fe_args(self, cam: int, gpu: bool, image_list: Path) -> list[object]:
        args: list[object] = ["--database_path", self.db, "--image_path", self.images_dir,
                              "--image_list_path", image_list, "--ImageReader.single_camera", "1",
                              "--ImageReader.camera_model", self.s.camera_model,
                              "--FeatureExtraction.use_gpu", int(gpu)]
        if self.s.calibrated:
            args += ["--ImageReader.camera_params", ",".join(f"{v:.17g}" for v in self.cam_params[cam])]
        return args + list(self.s.feature_args)

    def _match_gpu(self, gpu: bool) -> list[object]:
        return ["--FeatureMatching.use_gpu", int(gpu), *self.s.matcher_args]

    def _mapper_args(self, gpu: bool) -> list[object]:
        margs: list[object] = ["--database_path", self.db, "--image_path", self.images_dir,
                               "--output_path", self.sparse]
        margs += self.s.mapper_gpu_args if gpu else self.s.mapper_cpu_args
        if self.s.calibrated:
            margs += self.s.mapper_calibrated_args
        if self.s.use_rig:
            margs += self.s.mapper_rig_args
        return margs + list(self.s.mapper_extra)

    # ---- 完整指令
    def feature_extractor(self, cam: int, gpu: bool) -> list[str]:
        # [引用] COLMAP feature_extractor：SIFT 特徵（GPU / CPU）；每台相機一次，同一台相機共用一組內參
        return self.cmd("feature_extractor", *self._fe_args(cam, gpu, self.image_list(cam)))

    def rig_configurator(self) -> list[str]:
        # [引用] COLMAP rig_configurator：依檔名前綴把同名影像組成 frame，寫入 rig 外參
        return self.cmd("rig_configurator", "--database_path", self.db, "--rig_config_path", self.rig_config)

    def matchers(self, gpu: bool) -> list[tuple[str, list[str]]]:
        """配對指令（log 名稱, 指令），依序執行。sequential 時要先寫好 match_pairs.txt。"""
        g = self._match_gpu(gpu)
        if self.s.matcher == "exhaustive":
            # [引用] COLMAP exhaustive_matcher：所有影像兩兩配對 + 幾何驗證
            return [("matcher", self.cmd("exhaustive_matcher", "--database_path", self.db, *g))]
        # [引用] COLMAP matches_importer --match_type pairs：只配對清單中的影像對
        out = [("matcher", self.cmd("matches_importer", "--database_path", self.db, "--match_list_path",
                                    self.match_pairs, "--match_type", "pairs", *g))]
        if self.s.vocab_tree is not None:
            # [引用] COLMAP vocab_tree_matcher：以詞彙樹找外觀相似的影像（迴路偵測）
            out.append(("vocab_tree_matcher", self.cmd("vocab_tree_matcher", "--database_path", self.db,
                                                       "--VocabTreeMatching.vocab_tree_path", self.s.vocab_tree, *g)))
        return out

    def mapper(self, gpu: bool) -> tuple[str, list[str]]:
        """（log 名稱, 指令）；CPU 版的 log 名稱加 _cpu。"""
        name = self.s.mapper_cmd if gpu else f"{self.s.mapper_cmd}_cpu"
        # [引用] COLMAP mapper：增量式 SfM（Schönberger & Frahm 2016）；
        #        global_mapper：全域式 SfM（GLOMAP，Pan et al. 2024）
        return name, self.cmd(self.s.mapper_cmd, *self._mapper_args(gpu))

    def to_text(self, model_dir: Path) -> list[str]:
        # [引用] COLMAP model_converter：二進位模型 → 文字格式（sparse_raw_txt/）
        return self.cmd("model_converter", "--input_path", model_dir, "--output_path", self.raw_txt,
                        "--output_type", "TXT")

    def undistort(self, model_dir: Path) -> list[str]:
        # [引用] COLMAP image_undistorter：依相機模型去畸變，輸出 PINHOLE 影像與模型
        return self.cmd("image_undistorter", "--image_path", self.images_dir, "--input_path", model_dir,
                        "--output_path", self.undistorted, "--output_type", "COLMAP")

    def undistorted_to_text(self) -> list[str]:
        return self.cmd("model_converter", "--input_path", self.undistorted / "sparse",
                        "--output_path", self.sparse_txt, "--output_type", "TXT")

    # ---- 參數名稱檢查與 dry-run
    def help_plan(self) -> dict[str, list[object]]:
        """本次會用到的每個指令與其參數（路徑值只是佔位，只比對 --參數名稱），同原版的 plan。"""
        x = "x"
        match_g: list[object] = ["--FeatureMatching.use_gpu", 1, *self.s.matcher_args]
        plan: dict[str, list[object]] = {
            "feature_extractor": self._fe_args(self.cams[0], self.s.feature_gpu, self.run_dir / "image_list.txt")}
        if self.s.matcher == "exhaustive":
            plan["exhaustive_matcher"] = ["--database_path", self.db, *match_g]
        else:
            plan["matches_importer"] = ["--database_path", self.db, "--match_list_path", x, "--match_type", "pairs",
                                        *match_g]
            if self.s.vocab_tree is not None:
                plan["vocab_tree_matcher"] = ["--database_path", self.db, "--VocabTreeMatching.vocab_tree_path", x,
                                              *match_g]
        if self.s.use_rig:
            plan["rig_configurator"] = ["--database_path", self.db, "--rig_config_path", x]
        plan[self.s.mapper_cmd] = self._mapper_args(True) + list(self.s.mapper_cpu_args)
        plan["model_converter"] = ["--input_path", x, "--output_path", x, "--output_type", "TXT"]
        plan["image_undistorter"] = ["--image_path", self.images_dir, "--input_path", x, "--output_path", x,
                                     "--output_type", "COLMAP"]
        return {sub: [*args, *extra_for(self.s.extra_args, sub)] for sub, args in plan.items()}

    def planned(self, model_name: str = "0") -> list[tuple[str, list[str]]]:
        """執行順序的全部指令（log 名稱, 指令），各步都是先試的版本（GPU 或 CPU 依設定）。

        重建後的模型假設為 sparse/<model_name>（實際執行時取最大的模型）。
        """
        out: list[tuple[str, list[str]]] = [(f"feature_extractor_cam{c}", self.feature_extractor(c, self.s.feature_gpu))
                                            for c in self.cams]
        if self.s.use_rig:
            out.append(("rig_configurator", self.rig_configurator()))
        out += self.matchers(self.s.use_gpu)
        out.append(self.mapper(self.s.use_gpu))
        best = self.sparse / model_name
        out += [("model_converter", self.to_text(best)), ("image_undistorter", self.undistort(best)),
                ("model_converter", self.undistorted_to_text())]
        return out


# ---------------------------------------------------------------- dense（稠密重建）
MESHERS = ("poisson", "delaunay")
# COLMAP 進度行：patch_match_stereo「Processing view 12 / 120」、stereo_fusion「Fusing image [12/120]」
PATCH_MATCH_PROGRESS_RE = re.compile(r"Processing view (\d+)\s*/\s*(\d+)")
FUSION_PROGRESS_RE = re.compile(r"Fusing image \[(\d+)\s*/\s*(\d+)\]")


def parse_count(rx: re.Pattern[str], line: str) -> tuple[int, int] | None:
    """進度行 →（i, n）；不是進度行時 None。"""
    m = rx.search(line)
    return (int(m.group(1)), int(m.group(2))) if m else None


class DenseCommands:
    """dense 的 COLMAP 指令（參數順序同原版 S11/dense.py 的 plan 與 cmd）。

    - 不加 colmap.extra_args（同原版：extra_args 只用在 sfm 的指令）。
    - dataset：align 的 dataset/（images/、sparse/0/）；workspace：dense/ 工作區。
    - fused_crop：poisson_input: crop 時的輸入。
    """

    def __init__(self, colmap: Path, dp: DenseToolConfig, dataset: Path, workspace: Path, fused_crop: Path,
                 meshers: Sequence[str]) -> None:
        unknown = [m for m in meshers if m not in MESHERS]
        if unknown:
            raise ValueError(f"pipeline.dense.meshers 只支援 {list(MESHERS)}：{unknown}")
        self.colmap = Path(colmap)
        self.dp = dp
        self.dataset = Path(dataset)
        self.ws = Path(workspace)
        self.fused = self.ws / "fused.ply"
        self.fused_crop = Path(fused_crop)
        self.meshers = list(meshers)

    def cmd(self, sub: str, *args: object) -> list[str]:
        return [str(self.colmap), sub, *(str(a) for a in args), "--log_target", "stderr"]

    def plan(self) -> dict[str, list[object]]:
        """{指令: 參數}（不含 bin、指令名稱與 --log_target）；同時是 -h 檢查的清單（路徑都是實際值）。"""
        dp = self.dp
        poisson_in = self.fused_crop if dp.poisson_input == "crop" else self.fused
        plan: dict[str, list[object]] = {
            # [引用] COLMAP image_undistorter：建立 dense 工作區（影像已去畸變，這裡只整理成 MVS 的資料夾結構）
            "image_undistorter": ["--image_path", self.dataset / "images",
                                  "--input_path", self.dataset / "sparse" / "0",
                                  "--output_path", self.ws, "--output_type", "COLMAP", *dp.undistorter_args],
            # [引用] COLMAP patch_match_stereo：PatchMatch MVS 深度圖與法向量圖（Schönberger et al., ECCV 2016；CUDA）
            "patch_match_stereo": ["--workspace_path", self.ws, "--workspace_format", "COLMAP", *dp.patch_match_args],
            # [引用] COLMAP stereo_fusion：深度圖融合成稠密點雲 fused.ply
            "stereo_fusion": ["--workspace_path", self.ws, "--workspace_format", "COLMAP",
                              "--input_type", dp.fusion_input_type, "--output_path", self.fused, *dp.fusion_args],
        }
        if "poisson" in self.meshers:
            # [引用] COLMAP poisson_mesher：Screened Poisson 表面重建（Kazhdan & Hoppe, ACM TOG 2013）
            plan["poisson_mesher"] = ["--input_path", poisson_in, "--output_path", self.ws / "meshed-poisson.ply",
                                      *dp.poisson_args]
        if "delaunay" in self.meshers:
            # [引用] COLMAP delaunay_mesher：以稠密點的可見性做 Delaunay 網格（需要 CGAL）
            plan["delaunay_mesher"] = ["--input_path", self.ws, "--input_type", "dense", "--output_path",
                                       self.ws / "meshed-delaunay.ply", *dp.delaunay_args]
        return plan

    def drop_mesher(self, name: str) -> None:
        """-h 檢查不符的選用網格：之後不再產生指令。"""
        if name in self.meshers:
            self.meshers.remove(name)

    def command(self, sub: str) -> list[str]:
        return self.cmd(sub, *self.plan()[sub])

    def planned(self) -> list[tuple[str, list[str]]]:
        """執行順序的全部指令（log 名稱, 指令）：工作區 → 深度圖 → 融合 → 網格（依 meshers 的順序）。"""
        subs = ["image_undistorter", "patch_match_stereo", "stereo_fusion", *(f"{m}_mesher" for m in self.meshers)]
        return [(s, self.command(s)) for s in subs]
