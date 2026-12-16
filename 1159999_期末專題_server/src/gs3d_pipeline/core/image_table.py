"""影像清單 images.csv（M6a）：不分照片 / 錄影模式，下游依這份清單辨認影像，不從檔名推斷。

    file,cam,t_s,group,segment,frame,session
    cam0/group_00001.jpg,0,0.000000,group_00001,,,                  ← 照片模式
    cam0/000123456.jpg,0,123.456000,,3,1234,20261214_140136          ← 錄影模式

- file：相對於影像資料夾（images/）的路徑，也就是 COLMAP 的影像名稱。
- t_s：秒（照片模式 = 拍攝時間 − 全部影像中最早的拍攝時間；錄影模式 = 相對於第一段錄影開始）；不知道時空白。
- group：照片模式的組名；錄影模式空白。segment、frame：錄影模式的片段編號與片段內序號；照片模式空白。
- session：錄影模式的 session 名稱（M6d：多段錄影合併時區分各段）；照片模式空白。
  沒有這一欄的舊清單讀成空白（單段）。

沒有 images.csv 的 run（從原資料夾匯入的 run、M6a 之前的 run）以 table_from_images 依 images/cam<i>/<名稱>.jpg 重建：
group = 檔名主幹、t_s 空白，結果和原本 sfm 依檔名分組相同（讀 run 資料夾的是 steps/_runs.py 的 image_table_of）。

跨相機的影像對（view_pairs，M6b）：照片依組；錄影依時間差（PLAN.md 第 5.9 節第 1 項）。

程式來源：
  ① Python 標準函式庫 csv、dataclasses、bisect
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 0.1 項；view_pairs、pair_dt_s：第 5.9 節第 1 項；
     session 欄、sessions_of：2026-12-15，第 5.10 節 M6d）
"""

from __future__ import annotations

import bisect
import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

IMAGE_TABLE = "images.csv"
# sfm、align 存的同一份清單（sfm 的 images.csv 是原版的註冊結果，格式不同，所以用另一個名稱）
INPUT_TABLE = "input_images.csv"
TABLE_FIELDS = ("file", "cam", "t_s", "group", "segment", "frame", "session")


@dataclass(frozen=True)
class ImageRow:
    file: str                       # 相對於 images/，例：cam0/group_00001.jpg
    cam: int
    t_s: float | None = None
    group: str | None = None
    segment: int | None = None
    frame: int | None = None
    session: str | None = None      # 錄影 session 名稱（M6d）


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
                                 frame=int(fr) if fr else None, session=_opt(d.get("session"))))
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


def is_video(rows: Sequence[ImageRow]) -> bool:
    """錄影模式的清單：每一列都沒有 group（照片模式與依檔名重建的清單都有 group）。"""
    return bool(rows) and all(r.group is None for r in rows)


def sessions_of(rows: Sequence[ImageRow]) -> list[str]:
    """清單中出現的錄影 session，依各段最早的 t_s 排序（M6d）；沒有 session 欄的清單（單段）回傳 [""]。"""
    first: dict[str, float] = {}
    for r in rows:
        k = r.session or ""
        t = r.t_s if r.t_s is not None else float("inf")
        first[k] = min(first.get(k, float("inf")), t)
    return sorted(first, key=lambda k: (first[k], k))


def view_pairs(rows: Sequence[ImageRow], max_dt_s: float) -> dict[str, dict[int, str]]:
    """跨相機的影像對（M6b；sfm 的外參一致性檢查、align 的相機間距檢查共用）：{鍵: {相機: file}}，依鍵排序。

    - 照片模式：同一組（= groups_of，結果和依檔名配對相同）。
    - 錄影模式：第一台相機的每張影格，和其他每台時間差 ≤ max_dt_s 的影格配對；
      一張影格最多配一對，時間差小的優先（兩台沒有硬體同步、相機在移動，時間差大的不能代表固定的相機間距）。
      鍵 = 第一台相機影格的檔名主幹（錄影的檔名是補零的毫秒，依鍵排序 = 依時間排序）。
    """
    if not is_video(rows):
        return groups_of(rows)
    cams = cams_of(rows)
    timed = {c: sorted(((r.t_s, r.file) for r in rs if r.t_s is not None), key=lambda x: x[0])
             for c, rs in by_cam(rows).items()}
    out: dict[str, dict[int, str]] = {}
    if len(cams) < 2:
        return out
    ref = timed[cams[0]]
    for c in cams[1:]:
        other = timed[c]
        t_other = [t for t, _ in other]
        cand: list[tuple[float, int, int]] = []
        for i, (t, _) in enumerate(ref):
            j = bisect.bisect_left(t_other, t - max_dt_s)
            while j < len(other) and t_other[j] <= t + max_dt_s:
                cand.append((abs(t_other[j] - t), i, j))
                j += 1
        used_i: set[int] = set()
        used_j: set[int] = set()
        for _, i, j in sorted(cand):
            if i in used_i or j in used_j:
                continue
            used_i.add(i)
            used_j.add(j)
            f0 = ref[i][1]
            out.setdefault(Path(f0).stem, {cams[0]: f0})[c] = other[j][1]
    return dict(sorted(out.items()))


def pair_dt_s(rows: Sequence[ImageRow], pairs: dict[str, dict[int, str]]) -> list[float]:
    """每一對中第一台與其他相機的時間差絕對值（秒；沒有 t_s 的不列入）。"""
    t = {r.file: r.t_s for r in rows}
    out: list[float] = []
    for d in pairs.values():
        cams = sorted(d)
        t0 = t.get(d[cams[0]])
        for c in cams[1:]:
            tc = t.get(d[c])
            if t0 is not None and tc is not None:
                out.append(abs(tc - t0))
    return out
