"""core/gs_ply.py 與 core/splat.py：3DGS PLY 讀寫、checkpoint 轉換、.splat 轉換與讀寫（合成高斯）。

程式來源：
  ① pytest；NumPy
  ③ 自行撰寫
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from gs3d_pipeline.core import gs_ply, splat
from gs3d_pipeline.core.geometry import qvec_to_R


def _gaussians(n: int = 200, k: int = 15, seed: int = 0) -> gs_ply.Gaussians:
    rng = np.random.default_rng(seed)
    f = np.float32
    return gs_ply.Gaussians(
        means=rng.normal(scale=0.2, size=(n, 3)).astype(f),
        sh0=rng.normal(scale=1.0, size=(n, 3)).astype(f),
        shN=rng.normal(scale=0.1, size=(n, 3 * k)).astype(f),
        opacities=rng.normal(scale=3.0, size=n).astype(f),
        scales=rng.uniform(-7, -3, size=(n, 3)).astype(f),
        quats=rng.normal(size=(n, 4)).astype(f),
    )


def _assert_gaussians_equal(a: gs_ply.Gaussians, b: gs_ply.Gaussians) -> None:
    for name in ("means", "sh0", "shN", "opacities", "scales", "quats"):
        np.testing.assert_array_equal(getattr(a, name), getattr(b, name), err_msg=name)


# ---------------------------------------------------------------- PLY
def test_ply_roundtrip_is_byte_identical(tmp_path: Path) -> None:
    g = _gaussians()
    gs_ply.write_ply(tmp_path / "a.ply", g)
    back = gs_ply.read_ply(tmp_path / "a.ply")
    _assert_gaussians_equal(back, g)
    gs_ply.write_ply(tmp_path / "b.ply", back)
    assert (tmp_path / "a.ply").read_bytes() == (tmp_path / "b.ply").read_bytes()


def test_ply_header_field_order(tmp_path: Path) -> None:
    gs_ply.write_ply(tmp_path / "a.ply", _gaussians(n=3, k=2))
    raw = (tmp_path / "a.ply").read_bytes()
    header = raw[:raw.index(b"end_header\n")].decode().splitlines()
    props = [line.split()[-1] for line in header if line.startswith("property")]
    assert header[:3] == ["ply", "format binary_little_endian 1.0", "element vertex 3"]
    assert props == ["x", "y", "z", "f_dc_0", "f_dc_1", "f_dc_2", *(f"f_rest_{i}" for i in range(6)),
                     "opacity", "scale_0", "scale_1", "scale_2", "rot_0", "rot_1", "rot_2", "rot_3"]
    assert len(raw) - raw.index(b"end_header\n") - len(b"end_header\n") == 3 * len(props) * 4


def test_ply_without_rest_sh(tmp_path: Path) -> None:
    g = _gaussians(n=5, k=0)
    gs_ply.write_ply(tmp_path / "a.ply", g)
    back = gs_ply.read_ply(tmp_path / "a.ply")
    assert back.shN.shape == (5, 0)
    _assert_gaussians_equal(back, g)


def test_read_ply_rejects_ascii_and_missing_fields(tmp_path: Path) -> None:
    p = tmp_path / "ascii.ply"
    p.write_bytes(b"ply\nformat ascii 1.0\nelement vertex 1\nproperty float x\nend_header\n0\n")
    with pytest.raises(ValueError, match="binary_little_endian"):
        gs_ply.read_ply(p)
    p = tmp_path / "points.ply"
    p.write_bytes(b"ply\nformat binary_little_endian 1.0\nelement vertex 1\nproperty float x\nproperty float y\n"
                  b"property float z\nend_header\n" + np.zeros(3, "<f4").tobytes())
    with pytest.raises(ValueError, match="f_dc_0"):
        gs_ply.read_ply(p)
    p = tmp_path / "truncated.ply"
    p.write_bytes(b"ply\nformat binary_little_endian 1.0\n")
    with pytest.raises(ValueError, match="標頭不完整"):
        gs_ply.read_ply(p)


def test_conversions() -> None:
    g = _gaussians(n=10)
    np.testing.assert_allclose(g.alpha(), 1 / (1 + np.exp(-g.opacities)))
    np.testing.assert_allclose(g.axis_lengths(), np.exp(g.scales))
    np.testing.assert_allclose(g.rgb(), g.sh0 * gs_ply.SH_C0 + 0.5)
    sub = g.subset(np.arange(10) % 2 == 0)
    assert len(sub) == 5
    np.testing.assert_array_equal(sub.means, g.means[::2])


def test_from_splats_layout_and_nan_filter() -> None:
    """checkpoint：sh0 (N, 1, 3)、shN (N, K, 3) → shN 依通道排列 (N, 3K)：欄 c·K + j = shN[:, j, c]；NaN 的高斯去掉。"""
    rng = np.random.default_rng(1)
    n, k = 6, 15
    splats = {"means": rng.normal(size=(n, 3)), "sh0": rng.normal(size=(n, 1, 3)), "shN": rng.normal(size=(n, k, 3)),
              "opacities": rng.normal(size=n), "scales": rng.normal(size=(n, 3)), "quats": rng.normal(size=(n, 4))}
    splats["scales"][2, 1] = np.nan
    g = gs_ply.from_splats(splats)
    assert len(g) == n - 1
    keep = [0, 1, 3, 4, 5]
    assert g.shN.dtype == np.float32
    for c in range(3):
        for j in range(k):
            np.testing.assert_array_equal(g.shN[:, c * k + j], splats["shN"][keep, j, c].astype(np.float32))
    np.testing.assert_array_equal(g.sh0, splats["sh0"][keep, 0, :].astype(np.float32))


# ---------------------------------------------------------------- .splat
def test_splat_dtype_is_32_bytes() -> None:
    assert splat.SPLAT_DTYPE.itemsize == 32


def test_unit_quats_handles_zero() -> None:
    q = splat.unit_quats(np.array([[0.0, 0, 0, 0], [2.0, 0, 0, 0], [0, 3.0, 4.0, 0]]))
    np.testing.assert_allclose(q, [[1, 0, 0, 0], [1, 0, 0, 0], [0, 0.6, 0.8, 0]])


def test_to_splat_sorts_by_importance() -> None:
    g = _gaussians(n=300)
    arr, order, rgba, q = splat.to_splat(g, sort=True)
    imp = np.exp(g.scales.astype(np.float64).sum(1)) * g.alpha().astype(np.float64)
    assert np.all(np.diff(imp[order]) <= 0)                 # 由大到小
    assert sorted(order.tolist()) == list(range(300))
    np.testing.assert_array_equal(arr["pos"], g.means[order])
    np.testing.assert_array_equal(arr["scale"], np.exp(g.scales[order]))
    np.testing.assert_array_equal(arr["rgba"], np.clip(np.round(rgba), 0, 255).astype(np.uint8))
    assert rgba.shape == (300, 4)
    assert q.shape == (300, 4)
    _, order2, _, _ = splat.to_splat(g, sort=False)
    np.testing.assert_array_equal(order2, np.arange(300))


def test_splat_write_read_roundtrip(tmp_path: Path) -> None:
    arr, _, _, _ = splat.to_splat(_gaussians(n=50), sort=True)
    splat.write_splat(tmp_path / "x" / "a.splat", arr)
    assert (tmp_path / "x" / "a.splat").stat().st_size == 50 * 32
    back = splat.read_splat(tmp_path / "x" / "a.splat")
    assert back.tobytes() == arr.tobytes()


def test_read_splat_rejects_bad_length(tmp_path: Path) -> None:
    (tmp_path / "bad.splat").write_bytes(b"\x00" * 33)
    with pytest.raises(ValueError, match="32"):
        splat.read_splat(tmp_path / "bad.splat")


def test_write_splat_requires_splat_dtype(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="SPLAT_DTYPE"):
        splat.write_splat(tmp_path / "a.splat", np.zeros(3, np.float32))


def test_splat_to_gaussians_inverts_quantization() -> None:
    """.splat → Gaussians：位置不變；顏色、不透明度誤差在 8 bit 量化內；旋轉誤差在量化範圍內。"""
    g = _gaussians(n=400)
    arr, order, rgba, q = splat.to_splat(g, sort=True)
    back = splat.splat_to_gaussians(arr)
    np.testing.assert_array_equal(back.means, g.means[order])
    np.testing.assert_allclose(back.axis_lengths(), np.exp(g.scales[order]), rtol=1e-5)
    np.testing.assert_allclose(np.clip(back.rgb(), 0, 1) * 255, rgba[:, :3], atol=0.5 + 1e-3)
    np.testing.assert_allclose(back.alpha() * 255, rgba[:, 3], atol=0.5 + 1e-3)
    assert back.shN.shape == (400, 0)
    for i in range(0, 400, 37):                                          # 旋轉角度差（8 bit 量化，約 1–2°）
        R1, R2 = qvec_to_R(q[i]), qvec_to_R(back.quats[i])
        ang = np.degrees(np.arccos(np.clip((np.trace(R1.T @ R2) - 1) / 2, -1, 1)))
        assert ang < 3.0


def test_trim_count() -> None:
    """M6c：大小上限內最多幾顆（每顆 32 bytes，MB = 10⁶ bytes）。"""
    assert splat.trim_count(1000, 100) == 1000                     # 沒超過：不裁減
    assert splat.trim_count(10_000_000, 100) == 3_125_000
    assert splat.trim_count(25_000, 0.32) == 10_000
    assert splat.trim_count(25_000, 0.00001) == 0                  # 一顆都放不下
