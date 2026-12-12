"""core/colmap_model.py：COLMAP 模型 TXT / BIN 讀寫與往返（合成模型）。

程式來源：
  ① pytest；NumPy；Python 標準函式庫 struct
  ③ 自行撰寫
"""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.core import colmap_model as cm
from gs3d_pipeline.core.geometry import qvec_to_R


def _model() -> cm.Model:
    """兩台相機（PINHOLE、SIMPLE_RADIAL）、三張影像（其中一張沒有 2D 點）、三個 3D 點。

    數值選在 TXT 的輸出精度內可以完整表示，TXT 往返也能比對。
    """
    cams = {
        1: cm.Camera(1, "PINHOLE", 2005, 1501, np.array([2091.75, 2093.25, 996.5, 727.125])),
        2: cm.Camera(2, "SIMPLE_RADIAL", 1997, 1495, np.array([2067.5, 995.75, 749.5, -0.0125])),
    }
    q1 = np.array([0.5, -0.5, 0.5, -0.5])
    q2 = np.array([0.875, 0.25, -0.25, 0.3125])
    q2 = q2 / np.linalg.norm(q2)
    images = {
        1: cm.Image(1, q1, np.array([-0.0487, -0.0235, 0.9982]), 1, "cam0/group_00001.jpg",
                    np.array([[1739.9572, 0.1969], [10.25, 20.5], [300.0, 400.125]]), np.array([-1, 1, 2])),
        2: cm.Image(2, q2, np.array([0.125, 0.25, 1.5]), 2, "cam1/group_00001.jpg",
                    np.array([[5.5, 6.25], [7.0, 8.0]]), np.array([1, 3])),
        3: cm.Image(3, np.array([1.0, 0.0, 0.0, 0.0]), np.zeros(3), 1, "cam0/group_00002.jpg"),
    }
    points = {
        1: cm.Point3D(1, np.array([-0.1681039836, 0.0002743492607, -0.08975726408]), np.array([0, 12, 15]),
                      0.709984, [(1, 1), (2, 0)]),
        2: cm.Point3D(2, np.array([0.25, 0.5, -0.125]), np.array([255, 128, 1]), 1.25, [(1, 2)]),
        3: cm.Point3D(3, np.array([1.0, 2.0, 3.0]), np.array([10, 20, 30]), 0.5, [(2, 1)]),
    }
    return cm.Model(cams, images, points)


def _assert_models_equal(a: cm.Model, b: cm.Model, atol: float = 0.0) -> None:
    assert a.cameras.keys() == b.cameras.keys()
    for k, ca in a.cameras.items():
        cb = b.cameras[k]
        assert (ca.id, ca.model, ca.width, ca.height) == (cb.id, cb.model, cb.width, cb.height)
        np.testing.assert_allclose(ca.params, cb.params, rtol=0, atol=atol)
    assert a.images.keys() == b.images.keys()
    for k, ia in a.images.items():
        ib = b.images[k]
        assert (ia.id, ia.camera_id, ia.name) == (ib.id, ib.camera_id, ib.name)
        np.testing.assert_allclose(ia.qvec, ib.qvec, rtol=0, atol=atol)
        np.testing.assert_allclose(ia.tvec, ib.tvec, rtol=0, atol=atol)
        assert ia.xys.shape == ib.xys.shape
        np.testing.assert_allclose(ia.xys, ib.xys, rtol=0, atol=atol)
        np.testing.assert_array_equal(ia.point3D_ids, ib.point3D_ids)
    assert a.points.keys() == b.points.keys()
    for k, pa in a.points.items():
        pb = b.points[k]
        np.testing.assert_allclose(pa.xyz, pb.xyz, rtol=0, atol=atol)
        np.testing.assert_array_equal(pa.rgb, pb.rgb)
        assert pa.error == pytest.approx(pb.error, rel=1e-6)
        assert [tuple(int(v) for v in t) for t in pa.track] == [tuple(int(v) for v in t) for t in pb.track]


def test_txt_roundtrip(tmp_path: Path) -> None:
    m = _model()
    cm.write_model(m, tmp_path / "txt")
    _assert_models_equal(cm.read_model(tmp_path / "txt"), m, atol=1e-11)


def test_txt_keeps_image_without_points(tmp_path: Path) -> None:
    """沒有 2D 點的影像在 images.txt 的第二行是空行，讀取時不能跳過（否則之後的影像會錯位）。"""
    cm.write_model(_model(), tmp_path)
    back = cm.read_model(tmp_path)
    assert back.images[3].xys.shape == (0, 2)
    assert back.images[3].point3D_ids.shape == (0,)
    assert back.images[2].name == "cam1/group_00001.jpg"


def test_bin_roundtrip_is_exact(tmp_path: Path) -> None:
    m = _model()
    cm.write_model_bin(m, tmp_path)
    _assert_models_equal(cm.read_model_bin(tmp_path), m, atol=0.0)


def test_txt_to_bin_to_txt(tmp_path: Path) -> None:
    cm.write_model(_model(), tmp_path / "a")
    txt = cm.read_model(tmp_path / "a")
    cm.write_model_bin(txt, tmp_path / "b")
    binm = cm.read_model_bin(tmp_path / "b")
    _assert_models_equal(binm, txt, atol=0.0)
    cm.write_model(binm, tmp_path / "c")
    for name in ("cameras.txt", "images.txt", "points3D.txt"):
        assert (tmp_path / "c" / name).read_bytes() == (tmp_path / "a" / name).read_bytes()


def test_bin_layout_matches_colmap(tmp_path: Path) -> None:
    """檔案長度與 COLMAP 二進位格式一致（cameras：8 + 每台 24 + 8 × 參數個數；images 的第一筆欄位順序）。"""
    m = _model()
    cm.write_model_bin(m, tmp_path)
    assert (tmp_path / "cameras.bin").stat().st_size == 8 + (24 + 8 * 4) * 2
    data = (tmp_path / "images.bin").read_bytes()
    (n,) = struct.unpack_from("<Q", data, 0)
    image_id, qw, qx, qy, qz, tx, ty, tz, cam_id = struct.unpack_from("<I4d3dI", data, 8)
    assert (n, image_id, cam_id) == (3, 1, 1)
    assert (qw, qx, qy, qz) == tuple(m.images[1].qvec)
    assert (tx, ty, tz) == tuple(m.images[1].tvec)
    name_end = data.index(b"\x00", 8 + 64)
    assert data[8 + 64:name_end] == b"cam0/group_00001.jpg"
    (n2,) = struct.unpack_from("<Q", data, name_end + 1)
    x, y, pid = struct.unpack_from("<ddq", data, name_end + 9)
    assert (n2, x, y, pid) == (3, 1739.9572, 0.1969, -1)


def test_read_model_bin_rejects_trailing_bytes(tmp_path: Path) -> None:
    cm.write_model_bin(_model(), tmp_path)
    with open(tmp_path / "cameras.bin", "ab") as f:
        f.write(b"\x00")
    with pytest.raises(ValueError, match=r"cameras\.bin"):
        cm.read_model_bin(tmp_path)


def test_read_model_bin_rejects_unknown_camera_model(tmp_path: Path) -> None:
    cm.write_model_bin(_model(), tmp_path)
    (tmp_path / "cameras.bin").write_bytes(struct.pack("<Q", 1) + struct.pack("<iiQQ", 1, 99, 10, 10))
    with pytest.raises(ValueError, match="99"):
        cm.read_model_bin(tmp_path)


def test_read_model_bin_without_points(tmp_path: Path) -> None:
    cm.write_model_bin(_model(), tmp_path)
    (tmp_path / "points3D.bin").unlink()
    assert cm.read_model_bin(tmp_path).points == {}


def test_camera_model_tables_are_consistent() -> None:
    assert set(cm.CAMERA_MODEL_IDS) == set(cm.CAMERA_MODEL_NUM_PARAMS)
    assert all(cm.CAMERA_MODEL_NAMES[i] == name for name, i in cm.CAMERA_MODEL_IDS.items())


def test_camera_K() -> None:
    m = _model()
    np.testing.assert_array_equal(m.cameras[1].K(), [[2091.75, 0, 996.5], [0, 2093.25, 727.125], [0, 0, 1]])
    np.testing.assert_array_equal(m.cameras[2].K(), [[2067.5, 0, 995.75], [0, 2067.5, 749.5], [0, 0, 1]])


def test_image_pose_helpers() -> None:
    im = _model().images[2]
    R = qvec_to_R(im.qvec)
    np.testing.assert_allclose(im.R(), R)
    C = im.center()
    np.testing.assert_allclose(R @ C + im.tvec, 0, atol=1e-12)        # 相機中心在相機座標的原點
    K = _model().cameras[2].K()
    x = im.P(K) @ np.array([0.1, 0.2, 3.0, 1.0])
    np.testing.assert_allclose(x, K @ (R @ [0.1, 0.2, 3.0] + im.tvec))


def test_model_stats() -> None:
    st = cm.model_stats(_model())
    assert (st["n_cameras"], st["n_images"], st["n_points"]) == (2, 3, 3)
    assert st["mean_reproj_px"] == pytest.approx((0.709984 + 1.25 + 0.5) / 3)
    assert st["mean_track_length"] == pytest.approx(4 / 3)
    empty = cm.model_stats(cm.Model({}, {}, {}))
    assert empty["mean_reproj_px"] is None
    assert empty["mean_track_length"] is None
