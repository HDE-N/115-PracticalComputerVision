"""錄影模式的整段留出測試（M6b，train 使用；PLAN.md 第 5.9 節第 4 項）。

錄影的相鄰影格幾乎相同，「每 N 張取 1 張」當測試時，測試影格的前後一張就在訓練集中，分數會偏高。
改成整段留出：從 offset_s 起每 every_s 秒取 length_s 秒當測試，測試段前後 guard_s 秒的影格不訓練也不測試。

gsplat 沒有參數可以指定測試清單：它把影像依名稱排序，索引 % test_every == 0 的是測試
（examples/datasets/colmap.py 的 Dataset）。所以 train 另建一份訓練資料夾，依 interleave 的順序重新命名：
每張測試影格後面接 m 張訓練影格，test_every = m + 1，gsplat 的切分就剛好是整段留出的切分。
  m = ⌈訓練張數 ÷ 測試張數⌉、實際用的測試張數 k = ⌈訓練張數 ÷ m⌉ ≤ 測試張數；
  多出來的測試影格平均挑掉（不訓練也不測試）。

程式來源：
  ① NumPy；切分規則依 gsplat v1.5.3 examples/datasets/colmap.py
     （Parser 依名稱排序、Dataset 以 i % test_every == 0 當測試）
  ② core/colmap_model.py（Model、Image、Point3D）、core/views.py（flat_name）
  ③ 自行撰寫（2026-12-13）
"""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from gs3d_pipeline.core.colmap_model import Model
from gs3d_pipeline.core.views import flat_name


@dataclass(frozen=True)
class Split:
    """依時間切分的結果（影像名稱，各自依時間排序）。"""

    windows: list[tuple[float, float]]       # 測試時段 [開始, 結束)（秒）
    test: list[str]
    train: list[str]
    guard: list[str]                         # 測試段前後 guard_s 內：不訓練也不測試


@dataclass(frozen=True)
class Layout:
    """給 gsplat 的排列：order 中索引 % test_every == 0 的就是 test。"""

    order: list[str]
    test_every: int
    test: list[str]                          # 實際用的測試影像（= order[::test_every]）
    dropped: list[str]                       # 排列時挑掉的測試影像（不訓練也不測試）


def holdout_windows(t_end: float, every_s: float, length_s: float, offset_s: float) -> list[tuple[float, float]]:
    """[offset, offset + length)、[offset + every, …)…，開始時間 < t_end 的都列出。"""
    out: list[tuple[float, float]] = []
    k = 0
    while (a := offset_s + k * every_s) < t_end:
        out.append((a, a + length_s))
        k += 1
    return out


def split_by_time(images: Sequence[tuple[str, float]], windows: Sequence[tuple[float, float]],
                  guard_s: float) -> Split:
    """images = (名稱, 秒)。在測試時段內 → test；離任一時段 < guard_s → guard；其他 → train。"""
    test: list[str] = []
    train: list[str] = []
    guard: list[str] = []
    for name, t in sorted(images, key=lambda x: (x[1], x[0])):
        if any(a <= t < b for a, b in windows):
            test.append(name)
        elif any(a - guard_s <= t < b + guard_s for a, b in windows):
            guard.append(name)
        else:
            train.append(name)
    return Split(list(windows), test, train, guard)


def interleave(test: Sequence[str], train: Sequence[str]) -> Layout:
    """排列成「測試 1 張 + 訓練 m 張」的區塊，讓 gsplat 的 % test_every == 0 剛好落在測試影格上。"""
    if not test or not train:
        raise ValueError(f"測試或訓練影像是 0 張（測試 {len(test)}、訓練 {len(train)}），無法排列")
    m = math.ceil(len(train) / len(test))
    k = math.ceil(len(train) / m)
    # 平均挑 k 張（k ≤ 測試張數，間隔 ≥ 1，不重複）
    keep = sorted(set(np.linspace(0, len(test) - 1, k).round().astype(int).tolist()))
    keep_set = set(keep)
    used = [test[i] for i in keep]
    dropped = [n for i, n in enumerate(test) if i not in keep_set]
    order: list[str] = []
    for j, t in enumerate(used):
        order.append(t)
        order.extend(train[j * m:(j + 1) * m])
    te = m + 1
    assert order[::te] == used and len(order) == len(used) + len(train), "排列錯誤"
    return Layout(order, te, used, dropped)


def holdout_name(pos: int, name: str) -> str:
    """訓練資料夾中的檔名：<序號 6 位>__<攤平的原名>，依名稱排序 = 依 order 排序。"""
    return f"{pos:06d}__{flat_name(name)}"


def subset_model(model: Model, rename: Mapping[str, str]) -> Model:
    """只留 rename 中的影像並改名（rename：原名 → 新名）；3D 點的軌跡移除不在模型中的影像。

    gsplat 讀模型時，軌跡指向的影像都要在模型中。3D 點本身不刪（gsplat 的初始高斯不變）。
    """
    images = {i: dataclasses.replace(im, name=rename[im.name]) for i, im in model.images.items() if im.name in rename}
    points = {pid: dataclasses.replace(p, track=[tr for tr in p.track if int(tr[0]) in images])
              for pid, p in model.points.items()}
    return Model(cameras=dict(model.cameras), images=images, points=points)
