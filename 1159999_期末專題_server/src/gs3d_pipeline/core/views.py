"""測試視角（cleanup、export、dense、train_sweep 共用）。

取法同 gsplat：
  - align 輸出的 sparse_aligned/（公尺、Y 朝上）中的影像，依「攤平後的檔名」排序（同 gsplat 讀 dataset/ 的順序）。
  - 索引 % test_every == 0 的是測試視角（同 gsplat simple_trainer.py 的切分）。
  - 實拍在 align 輸出的 dataset/images/。
M6b：train run 寫出測試清單 test_views.txt（錄影的整段留出不是「每 N 張取 1 張」），下游依清單取（views_by_names）；
  照片模式的清單 = every_nth_names（同上面的取法）。
實拍只在呼叫 gt() 時才讀取：大資料集的測試視角很多時，不會一次全部讀進記憶體。

程式來源：
  ① NumPy；測試視角的切分規則依 gsplat v1.5.3 examples/datasets/colmap.py
     （Parser 依檔名排序、Dataset 以 i % test_every == 0 當測試）
  ② 移植自原資料夾 common/core/views.py（2026-12-12）：flat_name、TestView、pick_evenly 不變；
     test_views(s9_run, n) 拆出純函式 select_test_views(model, image_dir, n)，讀 align run 的 stats.json 由步驟負責；
     core/colmap_model.py（Model）、core/images.py（imread）
  ③ 自行撰寫（原資料夾撰寫）：TestView、select_test_views、pick_evenly；
     M6b（2026-12-13）：every_nth_names、views_by_names
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from gs3d_pipeline.core.colmap_model import Model
from gs3d_pipeline.core.images import imread


def flat_name(name: str) -> str:
    """COLMAP 影像名稱（cam0/group_00001.jpg）→ align 輸出 dataset/images/ 的檔名（cam0__group_00001.jpg）。"""
    return name.replace("/", "__")


@dataclass
class TestView:
    __test__ = False        # 名稱以 Test 開頭，告訴 pytest 這不是測試類別

    name: str               # COLMAP 影像名稱，例：cam0/group_00001.jpg
    K: np.ndarray           # 3×3（sparse_aligned 的 PINHOLE 內參）
    R: np.ndarray           # cam_from_world 旋轉
    t: np.ndarray           # cam_from_world 平移（公尺）
    path: Path              # 實拍：dataset/images/<攤平檔名>

    def gt_bgr(self) -> np.ndarray:
        """實拍（BGR uint8，同 cv2.imread）。"""
        img = imread(self.path)
        if img is None:
            raise FileNotFoundError(f"讀不到測試視角的實拍：{self.path}")
        return img

    def gt(self) -> np.ndarray:
        """實拍（RGB uint8）。"""
        return self.gt_bgr()[..., ::-1].copy()

    def label(self) -> str:
        """檢查圖用的短名稱，例：「group_00001 cam0」。"""
        cam, _, rest = self.name.partition("/")
        return f"{rest.rsplit('.', 1)[0]} {cam}" if rest else self.name


def select_test_views(model: Model, image_dir: Path, test_every: int) -> list[TestView]:
    """模型中的測試視角（依攤平後的檔名排序，每 test_every 張取第 0、N、2N… 張）。

    model：align 輸出的 sparse_aligned；image_dir：align 輸出的 dataset/images。
    """
    image_dir = Path(image_dir)
    ims = sorted(model.images.values(), key=lambda im: flat_name(im.name))
    return [TestView(im.name, model.cameras[im.camera_id].K(), im.R(), im.tvec, image_dir / flat_name(im.name))
            for im in ims[::max(1, int(test_every))]]


def every_nth_names(model: Model, test_every: int) -> list[str]:
    """select_test_views 會選到的影像名稱（照片模式的 test_views.txt 內容）。"""
    ims = sorted(model.images.values(), key=lambda im: flat_name(im.name))
    return [im.name for im in ims[::max(1, int(test_every))]]


def views_by_names(model: Model, image_dir: Path, names: Sequence[str]) -> list[TestView]:
    """依名稱清單取測試視角（train run 的 test_views.txt，M6b），依攤平後的檔名排序（同 select_test_views）。

    清單中有模型沒有的名稱時 ValueError（train 與 align 不是同一組資料）。
    """
    image_dir = Path(image_dir)
    by_name = {im.name: im for im in model.images.values()}
    missing = [n for n in names if n not in by_name]
    if missing:
        raise ValueError(f"測試清單有 {len(missing)} 張不在模型中，例：{missing[:3]}")
    ims = sorted((by_name[n] for n in set(names)), key=lambda im: flat_name(im.name))
    return [TestView(im.name, model.cameras[im.camera_id].K(), im.R(), im.tvec, image_dir / flat_name(im.name))
            for im in ims]


def pick_evenly(n: int, k: int) -> list[int]:
    """從 0..n-1 平均挑 k 個索引（檢查圖要顯示的視角）。"""
    if n <= 0 or k <= 0:
        return []
    picked: list[int] = np.linspace(0, n - 1, min(k, n)).round().astype(int).tolist()
    return sorted(set(picked))
