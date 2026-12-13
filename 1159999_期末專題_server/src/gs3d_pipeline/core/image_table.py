"""影像清單 images.csv（M6a）：不分照片 / 錄影模式，下游依這份清單辨認影像，不從檔名推斷。

    file,cam,t_s,group,segment,frame
    cam0/group_00001.jpg,0,0.000000,group_00001,,          ← 照片模式
    cam0/000123456.jpg,0,123.456000,,3,1234                 ← 錄影模式

- file：相對於影像資料夾（images/）的路徑，也就是 COLMAP 的影像名稱。
- t_s：秒（照片模式 = 拍攝時間 − 全部影像中最早的拍攝時間；錄影模式 = 相對於錄影開始）；不知道時空白。
- group：照片模式的組名；錄影模式空白。segment、frame：錄影模式的片段編號與片段內序號；照片模式空白。

沒有 images.csv 的 run（從原資料夾匯入的 run、M6a 之前的 run）以 table_from_images 依 images/cam<i>/<名稱>.jpg 重建：
group = 檔名主幹、t_s 空白，結果和原本 sfm 依檔名分組相同（讀 run 資料夾的是 steps/_runs.py 的 image_table_of）。

程式來源：
  ① Python 標準函式庫 csv、dataclasses
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 0.1 項）
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

IMAGE_TABLE = "images.csv"
TABLE_FIELDS = ("file", "cam", "t_s", "group", "segment", "frame")


@dataclass(frozen=True)
class ImageRow:
    file: str                       # 相對於 images/，例：cam0/group_00001.jpg
    cam: int
    t_s: float | None = None
    group: str | None = None
    segment: int | None = None
    frame: int | None = None


def _opt(v: str | None) -> str | None:
    return v if v not in (None, "") else None


def _fmt(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.6f}"
    return str(v)


def sort_rows(rows: Iterable[ImageRow]) -> list[ImageRow]:
    """依 file 排序（同 COLMAP 影像名稱的順序）。"""
    return sorted(rows, key=lambda r: r.file)


def table_text(rows: Iterable[ImageRow]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(TABLE_FIELDS)
    for r in sort_rows(rows):
        w.writerow([_fmt(getattr(r, k)) for k in TABLE_FIELDS])
    return buf.getvalue()


def save_table(path: Path, rows: Iterable[ImageRow]) -> None:
    """寫入 images.csv（先寫暫存檔再改名，中斷時不會留下寫一半的檔）。"""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(table_text(rows), encoding="utf-8")
    tmp.replace(path)


def read_table(path: Path) -> list[ImageRow]:
    with open(path, encoding="utf-8", newline="") as f:
        rows = []
        for d in csv.DictReader(f):
            t, seg, fr = _opt(d.get("t_s")), _opt(d.get("segment")), _opt(d.get("frame"))
            rows.append(ImageRow(file=d["file"], cam=int(d["cam"]), t_s=float(t) if t else None,
                                 group=_opt(d.get("group")), segment=int(seg) if seg else None,
                                 frame=int(fr) if fr else None))
    return sort_rows(rows)


def table_from_images(images_dir: Path) -> list[ImageRow]:
    """依 images/cam<i>/<名稱>.jpg 重建清單（舊的 run）：group = 檔名主幹、t_s 空白。"""
    images_dir = Path(images_dir)
    rows: list[ImageRow] = []
    if not images_dir.is_dir():
        return rows
    for d in images_dir.iterdir():
        if not (d.is_dir() and d.name.startswith("cam") and d.name[3:].isdigit()):
            continue
        cam = int(d.name[3:])
        rows += [ImageRow(file=f"{d.name}/{p.name}", cam=cam, group=p.stem) for p in d.glob("*.jpg")]
    return sort_rows(rows)


def cams_of(rows: Sequence[ImageRow]) -> list[int]:
    return sorted({r.cam for r in rows})


def by_cam(rows: Sequence[ImageRow]) -> dict[int, list[ImageRow]]:
    """各相機的影像，依 file 排序。"""
    out: dict[int, list[ImageRow]] = {c: [] for c in cams_of(rows)}
    for r in sort_rows(rows):
        out[r.cam].append(r)
    return out


def groups_of(rows: Sequence[ImageRow]) -> dict[str, dict[int, str]]:
    """照片模式的組：{組名: {相機: file}}，依組名排序；沒有 group 的列（錄影）不列入。"""
    out: dict[str, dict[int, str]] = {}
    for r in sort_rows(rows):
        if r.group is not None:
            out.setdefault(r.group, {})[r.cam] = r.file
    return dict(sorted(out.items()))
