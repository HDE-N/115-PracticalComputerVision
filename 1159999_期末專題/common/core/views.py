"""測試視角（S12 清理、S14 匯出、S11 dense、tools/train_sweep 共用）。

2026-12-12（REFACTOR_PLAN.md P1）：原本四支程式各寫一次，取法相同，統一到這裡：
  S9 run 的 sparse_aligned/（公尺、Y 朝上）中的影像依「攤平後的檔名」排序（同 gsplat 讀 dataset/ 的順序），
  索引 % test_every == 0 的是測試視角（同 gsplat simple_trainer.py 的切分），實拍在 S9 的 dataset/images/。
實拍只在呼叫 gt() 時才讀取：大資料集的測試視角很多時，不會一次全部讀進記憶體。

程式來源：
  ① 外部套件：NumPy；測試視角的切分規則依 gsplat v1.5.3 examples/datasets/colmap.py（Parser 依檔名排序、
     Dataset 以 i % test_every == 0 當測試）
  ② 本專題既有模組：common/core/colmap_txt.py（read_model）、common/core/io_utils.py（imread、load_json）
  ③ 自行撰寫：TestView、test_views、pick_evenly（原 S12 / S14 / S11 dense / S10 sweep 的寫法，P1 統一）
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .colmap_txt import read_model
from .io_utils import imread, load_json


def flat_name(name: str) -> str:
    """COLMAP 影像名稱（cam0/group_00001.jpg）→ S9 dataset/images/ 的檔名（cam0__group_00001.jpg）。"""
    return name.replace("/", "__")


@dataclass
class TestView:
    name: str               # COLMAP 影像名稱，例：cam0/group_00001.jpg
    K: np.ndarray           # 3×3（S9 sparse_aligned 的 PINHOLE 內參）
    R: np.ndarray           # cam_from_world 旋轉
    t: np.ndarray           # cam_from_world 平移（公尺）
    path: Path              # 實拍：S9 dataset/images/<攤平檔名>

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


def test_views(s9_run: Path, test_every: int) -> list[TestView]:
    """S9 run 的測試視角（依攤平後的檔名排序，每 test_every 張取第 0、N、2N… 張）。"""
    s9_run = Path(s9_run)
    st = load_json(s9_run / "stats.json") if (s9_run / "stats.json").exists() else {}
    model = read_model(s9_run / st.get("sparse_aligned", "sparse_aligned"))
    img_dir = s9_run / st.get("dataset_dir", "dataset") / "images"
    ims = sorted(model.images.values(), key=lambda im: flat_name(im.name))
    return [TestView(im.name, model.cameras[im.camera_id].K(), im.R(), im.tvec, img_dir / flat_name(im.name))
            for im in ims[::max(1, int(test_every))]]


def pick_evenly(n: int, k: int) -> list[int]:
    """從 0..n-1 平均挑 k 個索引（檢查圖要顯示的視角）。"""
    if n <= 0 or k <= 0:
        return []
    return sorted(set(np.linspace(0, n - 1, min(k, n)).round().astype(int).tolist()))
