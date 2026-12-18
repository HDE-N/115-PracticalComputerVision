"""載入設定：讀 configs/ 的 yaml → 合併場景的 params_override → 套用 --set → schema 驗證。

- 合併與 --set 的規則與原資料夾相同：
  - params_override 逐層合併到 params。
  - --set KEY=VALUE 的 VALUE 以 yaml 解析，KEY 以 pipeline / params / scene / board / rig 開頭。
- 本專案另外檢查：場景檔的 name 必須等於檔名；驗證失敗時列出每個錯誤的鍵路徑、原因、值與來源檔案。
- 結果（LoadedConfig）帶有各來源檔案的 SHA-256 與整份設定的雜湊，寫入 manifest.json。

程式來源：
  ① PyYAML safe_load；pydantic ValidationError
  ② deep_merge、apply_overrides、load_configs 的規則移植自原資料夾 common/core/io_utils.py
  ③ 自行撰寫（場景名稱檢查、錯誤訊息格式、來源與雜湊）；
     M8c（2026-12-16）：load_config 的 scene_text、parse_yaml_text（驗證網頁上還沒存檔的場景檔）；
     M7c（2026-12-16）：場景檔的 train_preset → pipeline.trainer.preset（--set pipeline.trainer.preset 優先）
     M9b（2026-12-18）：場景檔的 rig_file → 改讀 configs/ 底下指定的 rig.yaml（例：舊場景用 rig_history/ 的標定）；
       路徑要在 configs/ 內、檔案要存在；--set scene.rig_file 報錯（rig 在 --set 之前就讀了）
"""

from __future__ import annotations

import copy
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from gs3d_pipeline.config.schema import SECTIONS, Gs3dConfig
from gs3d_pipeline.runtime.errors import ConfigError
from gs3d_pipeline.runtime.io import load_yaml, sha256_file, sha256_json
from gs3d_pipeline.runtime.paths import ProjectPaths

CONFIG_FILES: dict[str, str] = {
    "pipeline": "pipeline.yaml",
    "params": "params.yaml",
    "board": "board.yaml",
    "rig": "rig.yaml",
}
OPTIONAL_FILES = frozenset({"rig"})             # 沒有 rig.yaml = 尚未標定，S8 讓 COLMAP 自行估計內參
SCENE_TEMPLATE = "_template_tabletop.yaml"

_ERROR_TEXT = {
    "extra_forbidden": "未知的鍵（可能拼錯）",
    "missing": "缺少必要的鍵",
}


@dataclass(frozen=True)
class ConfigSource:
    path: str
    sha256: str


@dataclass
class LoadedConfig:
    model: Gs3dConfig
    data: dict[str, Any]                         # 驗證後的設定（含 schema 補上的選項預設值），寫入 config_used.yaml
    sources: dict[str, ConfigSource]
    overrides: list[str] = field(default_factory=list)   # 套用的 --set（「鍵 = 值」）
    hash: str = ""
    scene_name: str | None = None

    def meta(self) -> dict[str, Any]:
        """manifest.json 的 config 欄位。"""
        return {"hash": self.hash, "sources": {k: asdict(v) for k, v in self.sources.items()},
                "overrides": list(self.overrides)}


# ---------------------------------------------------------------- 合併與 --set
def deep_merge(base: Mapping[str, Any], over: Mapping[str, Any] | None) -> dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for k, v in (over or {}).items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def apply_overrides(cfg: dict[str, Any], overrides: Sequence[str]) -> list[str]:
    """--set KEY=VALUE（VALUE 以 yaml 解析），KEY 以設定檔名稱開頭，例：params.sfm.min_registered_ratio=0.9"""
    applied: list[str] = []
    for item in overrides:
        if "=" not in item:
            raise ConfigError(f"--set 格式應為 KEY=VALUE：{item}")
        key, text = item.split("=", 1)
        parts = [p for p in key.strip().split(".") if p]
        if len(parts) < 2 or parts[0] not in SECTIONS:
            raise ConfigError(f"--set 的 KEY 應以 {', '.join(SECTIONS)} 之一開頭，且至少兩層：{key}")
        if parts[0] not in cfg:
            raise ConfigError(f"--set {key}：沒有指定場景（--scene），不能覆寫 scene")
        try:
            value = yaml.safe_load(text) if text.strip() else None
        except yaml.YAMLError as e:
            raise ConfigError(f"--set {key} 的值不是合法的 yaml：{text}（{e}）") from None
        node: Any = cfg
        for i, p in enumerate(parts[:-1]):
            nxt = node.setdefault(p, {})
            if not isinstance(nxt, dict):
                raise ConfigError(f"--set {key}：{'.'.join(parts[:i + 1])} 不是一個區段，不能再往下設定")
            node = nxt
        node[parts[-1]] = value
        applied.append(f"{key.strip()} = {value!r}")
    return applied


# ---------------------------------------------------------------- 檔案
def scene_path(paths: ProjectPaths, scene: str) -> Path:
    return paths.config_dir / "scenes" / f"{scene}.yaml"


def list_scenes(paths: ProjectPaths, include_templates: bool = False) -> list[str]:
    """configs/scenes/ 的場景名稱；以 _ 開頭的是範本，預設不列出。"""
    d = paths.config_dir / "scenes"
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.yaml") if include_templates or not p.stem.startswith("_"))


def _read(path: Path, what: str) -> dict[str, Any]:
    try:
        data = load_yaml(path)
    except yaml.YAMLError as e:
        raise ConfigError(f"{what} 不是合法的 yaml：{path}\n{e}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{what} 的最上層必須是鍵值對（mapping）：{path}")
    return data


def parse_yaml_text(text: str, what: str) -> dict[str, Any]:
    """還沒寫入檔案的 yaml 文字（M8c：網頁編輯中的場景檔）；規則同 _read。"""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ConfigError(f"{what} 不是合法的 yaml：\n{e}") from None
    if not isinstance(data, dict):
        raise ConfigError(f"{what} 的最上層必須是鍵值對（mapping）")
    return data


def _origins(paths: ProjectPaths, scene: str | None, rig: ConfigSource | None = None) -> dict[str, str]:
    out = {k: paths.rel(paths.config_dir / f) for k, f in CONFIG_FILES.items()}
    if rig is not None:                          # M9b：場景檔的 rig_file 指定的檔案
        out["rig"] = rig.path
    if scene:
        sp = paths.rel(scene_path(paths, scene))
        out["params"] += f"（或 {sp} 的 params_override）"
        out["scene"] = sp
    return out


def format_validation_error(err: ValidationError, origins: Mapping[str, str], has_overrides: bool) -> str:
    lines = [f"設定檢查失敗（{err.error_count()} 個錯誤）："]
    for e in err.errors():
        loc = ".".join(str(x) for x in e["loc"]) or "（整體）"
        msg = _ERROR_TEXT.get(e["type"], e["msg"])
        inp = e.get("input")
        val = "" if e["type"] == "missing" or isinstance(inp, (dict, list)) else f"（值：{inp!r}）"
        where = origins.get(str(e["loc"][0]), "") if e["loc"] else ""
        lines.append(f"  - {loc}：{msg}{val}" + (f"  ← {where}" if where else ""))
    if has_overrides:
        lines.append("  （本次另有 --set 覆寫，錯誤也可能來自 --set）")
    return "\n".join(lines)


# ---------------------------------------------------------------- 主函式
def _sets_trainer_preset(overrides: Sequence[str]) -> bool:
    """--set 是否指定了 pipeline.trainer.preset（或整個 pipeline.trainer / pipeline 區段）。"""
    for item in overrides:
        parts = [p for p in item.split("=", 1)[0].strip().split(".") if p]
        if parts and parts == ["pipeline", "trainer", "preset"][:len(parts)]:
            return True
    return False


def _apply_scene_train_preset(raw: dict[str, Any], overrides: Sequence[str], scene_file: str) -> None:
    """場景檔的 train_preset（M7c）→ pipeline.trainer.preset。

    優先順序：--set pipeline.trainer.preset（手動、train_sweep 的每一組）> 場景檔的 train_preset
    （含 --set scene.train_preset）> pipeline.yaml。在 schema 驗證前處理，下游都看到同一個生效的設定組。
    """
    name = (raw.get("scene") or {}).get("train_preset")
    if name is None or not isinstance(name, str) or _sets_trainer_preset(overrides):
        return                                   # 非字串時由 schema 報型別錯誤
    trainer = (raw.get("pipeline") or {}).get("trainer")
    if not isinstance(trainer, dict):
        return                                   # pipeline.yaml 本身的錯誤由 schema 報
    presets = trainer.get("presets") or {}
    if name not in presets:
        raise ConfigError(f"{scene_file} 的 train_preset {name!r} 不在 pipeline.yaml 的 trainer.presets 中"
                          f"（可用：{', '.join(presets) or '無'}）")
    trainer["preset"] = name


def _scene_rig_file(paths: ProjectPaths, value: Any, scene_file: str) -> Path | None:
    """場景檔的 rig_file（M9b）：configs/ 底下的相對路徑 → 實際路徑；None = 用 configs/rig.yaml。"""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{scene_file} 的 rig_file 必須是 configs/ 底下的相對路徑"
                          "（例：rig_history/rig_20261214.yaml）")
    cdir = paths.config_dir.resolve()
    p = (cdir / value.strip()).resolve()
    if not p.is_relative_to(cdir) or p == cdir:
        raise ConfigError(f"{scene_file} 的 rig_file {value!r} 不在 configs/ 內")
    if not p.is_file():
        raise ConfigError(f"{scene_file} 的 rig_file 指定的檔案不存在：{paths.rel(p)}")
    return p


def _sets_scene_rig_file(overrides: Sequence[str]) -> bool:
    return any([p for p in item.split("=", 1)[0].strip().split(".") if p] == ["scene", "rig_file"]
               for item in overrides)


def load_config(paths: ProjectPaths, scene: str | None = None, overrides: Sequence[str] = (),
                scene_text: str | None = None) -> LoadedConfig:
    """scene_text（M8c）：以這段文字代替 configs/scenes/<scene>.yaml 的內容。

    用於驗證還沒存檔的場景檔（網頁的新建、修改）；這時檔案可以還不存在。
    """
    cdir = paths.config_dir
    raw: dict[str, Any] = {}
    sources: dict[str, ConfigSource] = {}
    for key, fname in CONFIG_FILES.items():
        p = cdir / fname
        if not p.exists():
            if key in OPTIONAL_FILES:
                raw[key] = {"profiles": {}}
                continue
            raise ConfigError(f"找不到設定檔 {p}")
        raw[key] = _read(p, fname)
        sources[key] = ConfigSource(paths.rel(p), sha256_file(p))
    scene_rig: ConfigSource | None = None
    if scene:
        sp = scene_path(paths, scene)
        if scene_text is not None:
            sc = parse_yaml_text(scene_text, sp.name)
            sha = hashlib.sha256(scene_text.encode("utf-8")).hexdigest()
        else:
            if not sp.exists():
                raise ConfigError(f"找不到場景設定 {sp}（複製 configs/scenes/{SCENE_TEMPLATE} 改名後修改；"
                                  f"現有場景：{', '.join(list_scenes(paths)) or '無'}）")
            sc = _read(sp, sp.name)
            sha = sha256_file(sp)
        if sc.get("name") != scene:
            raise ConfigError(f"{sp.name} 的 name（{sc.get('name')!r}）必須等於檔名 {scene!r}")
        raw["scene"] = sc
        sources["scene"] = ConfigSource(paths.rel(sp), sha)
        rig_path = _scene_rig_file(paths, sc.get("rig_file"), sp.name)
        if rig_path is not None:                 # M9b：這個場景改讀指定的 rig.yaml
            raw["rig"] = _read(rig_path, paths.rel(rig_path))
            scene_rig = sources["rig"] = ConfigSource(paths.rel(rig_path), sha256_file(rig_path))
        override = sc.get("params_override")
        if override is not None and not isinstance(override, dict):
            raise ConfigError(f"{sp.name} 的 params_override 必須是鍵值對")
        raw["params"] = deep_merge(raw["params"], override)
    if _sets_scene_rig_file(overrides):
        raise ConfigError("--set scene.rig_file 不能改變讀哪一份 rig.yaml（rig.yaml 在 --set 之前就讀了）；"
                          "請改場景檔的 rig_file")
    applied = apply_overrides(raw, list(overrides))
    if scene:
        _apply_scene_train_preset(raw, overrides, scene_path(paths, scene).name)
    try:
        model = Gs3dConfig.model_validate(raw)
    except ValidationError as e:
        raise ConfigError(format_validation_error(e, _origins(paths, scene, scene_rig), bool(applied))) from None
    data = model.model_dump(by_alias=True)
    if data.get("scene") is None:
        data.pop("scene", None)
    return LoadedConfig(model=model, data=data, sources=sources, overrides=applied, hash=sha256_json(data),
                        scene_name=scene)
