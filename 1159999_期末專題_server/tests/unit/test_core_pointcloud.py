"""core/pointcloud.py：一般 PLY（ascii / binary）讀寫、網格裁切與取樣、明暗（CPU 部分）。

render_points（GPU）在 tests/gpu/test_gpu_render.py。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.core import pointcloud as pc

VERTEX_DTYPE = np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("red", "u1"), ("green", "u1"), ("blue", "u1")])


def _square() -> tuple[np.ndarray, np.ndarray]:
    """x–z 平面上 1 × 1 的正方形（兩個三角形），法向量 ±y。"""
    v = np.zeros(4, VERTEX_DTYPE)
    v["x"], v["z"] = [0, 1, 1, 0], [0, 0, 1, 1]
    v["red"], v["green"], v["blue"] = [255, 0, 0, 10], [0, 255, 0, 20], [0, 0, 255, 30]
    return v, np.array([[0, 1, 2], [0, 2, 3]])


def test_binary_roundtrip_with_faces(tmp_path: Path) -> None:
    v, f = _square()
    pc.write_ply_any(tmp_path / "m.ply", v, f)
    back = pc.read_ply_any(tmp_path / "m.ply")
    assert back["vertex"].dtype == VERTEX_DTYPE
    np.testing.assert_array_equal(back["vertex"], v)
    np.testing.assert_array_equal(back["faces"], f)
    assert back["faces"].dtype == np.int64


def test_binary_roundtrip_points_only(tmp_path: Path) -> None:
    v, _ = _square()
    pc.write_ply_any(tmp_path / "p.ply", v)
    back = pc.read_ply_any(tmp_path / "p.ply")
    assert back["faces"] is None
    np.testing.assert_array_equal(back["vertex"], v)


def test_write_big_endian_input_as_little_endian(tmp_path: Path) -> None:
    v = np.zeros(2, np.dtype([("x", ">f8"), ("y", ">f8"), ("z", ">f8")]))
    v["x"] = [1.5, -2.25]
    pc.write_ply_any(tmp_path / "be.ply", v)
    assert b"property double x" in (tmp_path / "be.ply").read_bytes()
    back = pc.read_ply_any(tmp_path / "be.ply")
    np.testing.assert_array_equal(back["vertex"]["x"], [1.5, -2.25])


def test_read_ascii(tmp_path: Path) -> None:
    p = tmp_path / "a.ply"
    p.write_text("ply\nformat ascii 1.0\ncomment test\nelement vertex 3\nproperty float x\nproperty float y\n"
                 "property float z\nproperty uchar red\nelement face 1\nproperty list uchar int vertex_indices\n"
                 "end_header\n0 0 0 255\n1 0 0 0\n0 1 0 128\n3 0 1 2\n", encoding="ascii")
    out = pc.read_ply_any(p)
    np.testing.assert_array_equal(pc.xyz(out["vertex"]), [[0, 0, 0], [1, 0, 0], [0, 1, 0]])
    np.testing.assert_array_equal(out["vertex"]["red"], [255, 0, 128])
    np.testing.assert_array_equal(out["faces"], [[0, 1, 2]])


def test_read_big_endian_binary(tmp_path: Path) -> None:
    dt = np.dtype([("x", ">f4"), ("y", ">f4"), ("z", ">f4")])
    v = np.array([(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)], dt)
    p = tmp_path / "be.ply"
    p.write_bytes(b"ply\nformat binary_big_endian 1.0\nelement vertex 2\nproperty float x\nproperty float y\n"
                  b"property float z\nend_header\n" + v.tobytes())
    np.testing.assert_array_equal(pc.xyz(pc.read_ply_any(p)["vertex"]), [[1, 2, 3], [4, 5, 6]])


def test_read_rejects_non_triangle_faces(tmp_path: Path) -> None:
    p = tmp_path / "q.ply"
    p.write_text("ply\nformat ascii 1.0\nelement vertex 4\nproperty float x\nproperty float y\nproperty float z\n"
                 "element face 1\nproperty list uchar int vertex_indices\nend_header\n"
                 "0 0 0\n1 0 0\n1 1 0\n0 1 0\n4 0 1 2 3\n", encoding="ascii")
    with pytest.raises(ValueError, match="三角形"):
        pc.read_ply_any(p)


def test_read_rejects_non_ply(tmp_path: Path) -> None:
    p = tmp_path / "x.ply"
    p.write_text("solid x\nend_header\n", encoding="ascii")
    with pytest.raises(ValueError, match="不是 PLY"):
        pc.read_ply_any(p)


def test_write_requires_structured_array(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="結構化"):
        pc.write_ply_any(tmp_path / "x.ply", np.zeros((3, 3), np.float32))


def test_colors01() -> None:
    v, _ = _square()
    np.testing.assert_allclose(pc.colors01(v)[0], [1, 0, 0])
    no_color = np.zeros(2, np.dtype([("x", "<f4"), ("y", "<f4"), ("z", "<f4")]))
    assert pc.colors01(no_color) is None
    float_color = np.zeros(1, np.dtype([("red", "<f4"), ("green", "<f4"), ("blue", "<f4")]))
    float_color["red"] = 0.25
    np.testing.assert_allclose(pc.colors01(float_color), [[0.25, 0, 0]])     # 浮點顏色不除以 255


def test_in_box() -> None:
    p = np.array([[0, 0, 0], [1, 1, 1], [2, 0, 0], [0.5, -0.1, 0.5]])
    np.testing.assert_array_equal(pc.in_box(p, {"min": [0, 0, 0], "max": [1, 1, 1]}), [True, True, False, False])


def test_crop_mesh_renumbers_vertices() -> None:
    v, f = _square()
    keep = np.array([True, False, True, True])        # 頂點 1 去掉 → 只剩面 (0, 2, 3)
    v2, f2 = pc.crop_mesh(v, f, keep)
    assert len(v2) == 3
    np.testing.assert_array_equal(f2, [[0, 1, 2]])
    np.testing.assert_array_equal(v2["x"], v["x"][[0, 2, 3]])


def test_face_normals_and_sample_mesh() -> None:
    v, f = _square()
    V = pc.xyz(v)
    fn = pc.face_normals(V, f)
    np.testing.assert_allclose(0.5 * np.linalg.norm(fn, axis=1), [0.5, 0.5])        # 每個三角形面積 0.5
    pts, n = pc.sample_mesh(V, f, spacing=0.01)
    assert len(pts) == pytest.approx(10000, rel=0.05)                               # 面積 1 / 0.01²
    assert pts[:, 1].max() == 0
    assert (pts[:, [0, 2]] >= -1e-12).all()
    assert (pts[:, [0, 2]] <= 1 + 1e-12).all()
    np.testing.assert_allclose(np.abs(n[:, 1]), 1.0)
    pts2, _ = pc.sample_mesh(V, f, spacing=0.01, max_points=100)                    # 超過上限時放大間距
    assert len(pts2) == pytest.approx(100, rel=0.3)


def test_sample_mesh_empty() -> None:
    pts, n = pc.sample_mesh(np.zeros((0, 3)), np.zeros((0, 3), np.int64), 0.01)
    assert pts.shape == (0, 3)
    assert n.shape == (0, 3)


def test_headlight_shade() -> None:
    """相機在 (0, 0, −2)（R = I、t = (0, 0, 2)）看向 +z：正對相機的面最亮 = base，側面 = 0.25 × base。"""
    pts = np.zeros((2, 3))
    normals = np.array([[0.0, 0, -1], [1.0, 0, 0]])
    s = pc.headlight_shade(pts, normals, np.eye(3), np.array([0.0, 0, 2]), base=0.8)
    assert s.shape == (2, 3)
    assert s.dtype == np.float32
    np.testing.assert_allclose(s[:, 0], [0.8, 0.2], atol=1e-6)
