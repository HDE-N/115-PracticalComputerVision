"""參數的白話說明（M10b，PLAN.md 第 5.27 節 H）：configs/param_help.yaml + config/schema.py 的型別與範圍。

- schema_fields()：由 schema.py 列出全部可調參數（鍵 = --set 用的名稱），型別、範圍、選項不用在說明檔重複寫。
- help_errors()：說明檔和 schema 不一致的地方（漏寫、多寫、欄位錯誤）；單元測試要求為空。
- help_payload()：網頁用的內容（分組、說明、目前的預設值）。
- 只讀檔案；不載入場景、不寫入。

程式來源：
  ① pydantic v2（BaseModel.model_fields、FieldInfo.annotation / metadata）；Python 標準函式庫 types、typing
  ② 本專題既有模組：config/schema.py、runtime/io（load_yaml）、runtime/layout（STEPS_BY_NAME）、
     pipeline/catalog（get_path）、webui/phrases（step_text）
  ③ 自行撰寫（M10b，2026-12-20）
"""

from __future__ import annotations

import types
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from gs3d_pipeline.config import schema as SC
from gs3d_pipeline.pipeline.catalog import get_path
from gs3d_pipeline.runtime.errors import InputError
from gs3d_pipeline.runtime.io import load_yaml
from gs3d_pipeline.runtime.layout import STEPS_BY_NAME
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui.phrases import step_text

HELP_FILE = "param_help.yaml"
# 不列在網頁上：系統設定、Pi 連線、部署、場景名稱與自由文字（PLAN.md 第 5.27 節 H）
EXCLUDED = frozenset({"pipeline.python", "pipeline.pi", "pipeline.deploy",
                      "scene.name", "scene.params_override", "scene.capture_plan"})
LEAF_MODELS: tuple[type[BaseModel], ...] = (SC.MapperArgs,)      # 整個當成一個參數的模型
LEVELS = ("common", "advanced", "standard", "experiment")
AFFECTS = frozenset({"時間", "品質", "檔案大小", "量測", "檢查", "畫面"})
TEXT_KEYS = ("name", "what", "up", "down", "enabled", "disabled", "range")
KEYS = frozenset({*TEXT_KEYS, "options", "affects", "rerun", "level"})


@dataclass(frozen=True)
class FieldSpec:
    kind: str                               # bool | int | float | choice | text | list | structure
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[str, ...] = ()
    optional: bool = False                  # 可以是 null（空白）


# ---------------------------------------------------------------- schema
def _strip(tp: Any) -> tuple[Any, bool]:
    """去掉 Annotated 與「| None」：（型別, 可以是 null）。"""
    optional = False
    while True:
        if get_origin(tp) is Annotated:
            tp = get_args(tp)[0]
            continue
        if get_origin(tp) in (Union, types.UnionType):
            rest = [a for a in get_args(tp) if a is not type(None)]
            if len(rest) < len(get_args(tp)):
                optional = True
            if len(rest) == 1:
                tp = rest[0]
                continue
        return tp, optional


def _choices(tp: Any) -> tuple[str, ...]:
    """Literal 的選項；Literal | bool 時加上 true、false（例：colmap.use_gpu）。不是選單時為空。"""
    if get_origin(tp) is Literal:
        return tuple(str(a) for a in get_args(tp))
    if get_origin(tp) in (Union, types.UnionType):
        out: list[str] = []
        for a in get_args(tp):
            if get_origin(a) is Literal:
                out += [str(x) for x in get_args(a)]
            elif a is bool:
                out += ["true", "false"]
            else:
                return ()
        return tuple(out)
    return ()


def _kind(tp: Any) -> str:
    if _choices(tp):
        return "choice"
    if get_origin(tp) in (list, tuple):
        return "list"
    simple = {bool: "bool", int: "int", float: "float", str: "text"}
    return simple.get(tp, "structure") if isinstance(tp, type) else "structure"


def _is_section(tp: Any) -> bool:
    return isinstance(tp, type) and issubclass(tp, BaseModel) and not issubclass(tp, LEAF_MODELS)


def _walk(model: type[BaseModel], prefix: str, out: dict[str, FieldSpec]) -> None:
    for name, info in model.model_fields.items():
        key = f"{prefix}.{info.alias or name}"
        if key in EXCLUDED:
            continue
        tp, optional = _strip(info.annotation)
        if _is_section(tp):
            _walk(tp, key, out)
            continue
        lo: float | None = None
        hi: float | None = None
        for m in info.metadata:                         # annotated_types 的 Ge / Gt / Le / Lt
            lo = getattr(m, "ge", getattr(m, "gt", lo))
            hi = getattr(m, "le", getattr(m, "lt", hi))
        out[key] = FieldSpec(_kind(tp), lo, hi, _choices(tp), optional)


def schema_fields() -> dict[str, FieldSpec]:
    """全部可調參數；順序同 schema.py。"""
    out: dict[str, FieldSpec] = {}
    _walk(SC.SceneConfig, "scene", out)
    _walk(SC.ParamsConfig, "params", out)
    _walk(SC.PipelineConfig, "pipeline", out)
    return out


# ---------------------------------------------------------------- 說明檔
def section_of(key: str) -> str:
    """參數所屬的分組：scene，或前兩段（例：params.preprocess）。"""
    parts = key.split(".")
    return "scene" if parts[0] == "scene" else ".".join(parts[:2])


def load_help(paths: ProjectPaths) -> dict[str, Any]:
    path = paths.config_dir / HELP_FILE
    if not path.is_file():
        raise InputError(f"找不到參數說明檔：{path}")
    data = load_yaml(path)
    if not isinstance(data, dict) or not all(isinstance(data.get(k), dict) for k in ("sections", "params")):
        raise InputError(f"參數說明檔的格式不對（要有 sections 與 params）：{path}")
    return data


def _entry_errors(key: str, e: Any, spec: FieldSpec) -> list[str]:
    if not isinstance(e, dict):
        return [f"{key}：內容要是對照表"]
    out = [f"{key}：不認得的欄位 {k}" for k in sorted(set(e) - KEYS)]
    out += [f"{key}：缺少 {k}" for k in ("name", "what", "affects", "level") if not e.get(k)]
    out += [f"{key}：{k} 要是文字" for k in TEXT_KEYS if k in e and not isinstance(e[k], str)]
    if e.get("level") not in LEVELS:
        out.append(f"{key}：level 不對：{e.get('level')}")
    if not isinstance(e.get("affects"), list) or not set(e["affects"]) <= AFFECTS:
        out.append(f"{key}：affects 不對：{e.get('affects')}")
    if "rerun" in e and e["rerun"] not in STEPS_BY_NAME:
        out.append(f"{key}：沒有這個步驟：{e['rerun']}")
    options = e.get("options")
    if spec.kind == "choice":
        got = set(options) if isinstance(options, dict) else set()
        if got != set(spec.choices):
            out.append(f"{key}：options 要剛好是 {list(spec.choices)}")
    elif options is not None:
        out.append(f"{key}：不是選單，不能有 options")
    if spec.kind == "bool" and not (e.get("enabled") and e.get("disabled")):
        out.append(f"{key}：開關要寫 enabled 與 disabled")
    return out


def help_errors(data: Mapping[str, Any], fields: Mapping[str, FieldSpec]) -> list[str]:
    """說明檔的問題；空清單 = 完整。"""
    sections, params = data["sections"], data["params"]
    out = [f"缺少說明：{k}" for k in fields if k not in params]
    out += [f"schema 沒有這個參數：{k}" for k in params if k not in fields]
    for k, s in sections.items():
        if not isinstance(s, dict) or not s.get("title") or s.get("rerun") not in STEPS_BY_NAME:
            out.append(f"分組 {k}：要有 title 與正確的 rerun")
    for k, e in params.items():
        if section_of(k) not in sections:
            out.append(f"{k}：沒有分組 {section_of(k)}")
        if k in fields:
            out += _entry_errors(k, e, fields[k])
    return out


def help_payload(paths: ProjectPaths) -> dict[str, Any]:
    """GET /api/next/params。default = params.yaml、pipeline.yaml 目前的值；場景的參數沒有共用的預設值。"""
    data, fields = load_help(paths), schema_fields()
    values = {"params": load_yaml(paths.config_dir / "params.yaml"),
              "pipeline": load_yaml(paths.config_dir / "pipeline.yaml")}
    sections: dict[str, dict[str, Any]] = {
        k: {"key": k, "title": s["title"], "note": s.get("note", ""), "rerun": s["rerun"], "params": []}
        for k, s in data["sections"].items()}
    for key, e in data["params"].items():
        spec, sec = fields.get(key), sections.get(section_of(key))
        if spec is None or sec is None:                  # 說明檔比程式新或舊：略過那一項
            continue
        rerun = str(e.get("rerun", sec["rerun"]))
        sec["params"].append({
            **{k: e.get(k) for k in (*TEXT_KEYS, "options", "affects", "level")},
            "key": key, "rerun": rerun, "rerun_title": step_text(rerun).title, "kind": spec.kind, "min": spec.minimum,
            "max": spec.maximum, "optional": spec.optional, "has_default": not key.startswith("scene."),
            "default": get_path(values, key) if spec.kind != "structure" else None,
        })
    return {"sections": [s for s in sections.values() if s["params"]]}
