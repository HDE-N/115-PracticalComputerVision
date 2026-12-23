"""新網站的展示內容（M10e，PLAN.md 第 5.27 節 J）：比較用的視角、轉正、製作過程、累計數字。

全部只寫入 tmp_path，不碰本專案的 workspace/。

程式來源：
  ① pytest；NumPy；OpenCV；Flask test_client；Python 標準函式庫 json、math、struct
  ③ 自行撰寫（M10e，2026-12-22）
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from conftest import SCENE
from gs3d_pipeline.core.images import imwrite
from gs3d_pipeline.runtime.layout import step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import preview as PV
from gs3d_pipeline.webui import showcase as SH
from gs3d_pipeline.webui.readers import NotFound

A = "run_20261216_100000"
UP = (0.0, 1.0, 0.0, 0.0)                         # 繞 x 軸 180°：世界的上方（+y）在畫面上朝上（−y）
DOWN = (1.0, 0.0, 0.0, 0.0)                       # 不旋轉：世界的上方在畫面上朝下
RIGHT = (0.0, math.sqrt(0.5), math.sqrt(0.5), 0.0)
AWAY = (math.sqrt(0.5), math.sqrt(0.5), 0.0, 0.0)  # 世界的上方就是視線方向：沒有明確的上方


def _json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_step(project: ProjectPaths, step: str, upstream: str | None = None, **stats: Any) -> Path:
    rd = step_dir(project.runs_dir, step, SCENE) / A
    _json(rd / "manifest.json", {"status": "passed", "created": "2026-12-16T10:00:00",
                                 "upstream": {upstream: {"run": A}} if upstream else {}})
    _json(rd / "stats.json", stats)
    _json(rd / "timing.json", {"total_s": 3600.0})
    (rd.parent / "latest.txt").write_text(A + "\n", encoding="utf-8")
    return rd


def write_images_bin(path: Path, images: dict[str, tuple[float, float, float, float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(struct.pack("<Q", len(images)))
        for i, (name, q) in enumerate(images.items(), 1):
            f.write(struct.pack("<I4d3dI", i, *q, 0.0, 0.0, 0.0, 1) + name.encode() + b"\x00")
            f.write(struct.pack("<Q", 2) + b"\0" * 48)          # 兩個二維點：讀取時要正確略過


def pair() -> np.ndarray:
    """左半（實拍）上紅下藍、右半（模型）上綠下黑；BGR。"""
    img = np.zeros((90, 240, 3), np.uint8)
    img[:45, :120, 2] = img[45:, :120, 0] = img[:45, 120:, 1] = 255
    return img


@pytest.fixture
def trained(project: ProjectPaths) -> ProjectPaths:
    make_step(project, "align", square_err_pct=0.0123)
    train = step_dir(project.runs_dir, "train", SCENE) / A
    make_step(project, "train", "align", psnr=28.34, num_gaussians=626763, max_steps_effective=30000, test_every=2,
              dataset_dir=(train / "dataset").relative_to(project.workspace).as_posix())
    # 同實際的錄影訓練：影像改名、順序和拍攝順序不同，每 2 張第 1 張是測試影像（編號 0、1、2 = 000000、000002、000004）
    write_images_bin(train / "dataset" / "sparse" / "0" / "images.bin", {
        "000003__cam0__000000050.jpg": RIGHT, "000000__cam1__000000300.jpg": DOWN, "000001__cam0__000000010.jpg": RIGHT,
        "000002__cam0__000000100.jpg": UP, "000004__cam1__000000200.jpg": AWAY})
    write_images_bin(step_dir(project.runs_dir, "align", SCENE) / A / "dataset" / "sparse" / "0" / "images.bin",
                     {"cam0__000000100.jpg": RIGHT})              # align 的順序不同：不能用它對照編號
    renders = train / "gsplat" / "renders"
    renders.mkdir(parents=True)
    for i in range(3):
        imwrite(renders / f"val_step29999_{i:04d}.png", pair())
    imwrite(renders / "val_step6999_0000.png", pair())            # 較早的評估：不用
    return project


def test_up_vectors(tmp_path: Path) -> None:
    f = tmp_path / "images.bin"
    write_images_bin(f, {"up": UP, "down": DOWN, "right": RIGHT, "away": AWAY})
    got = {k: (round(x, 6), round(y, 6)) for k, (x, y) in SH.read_up_vectors(f).items()}
    assert got == {"up": (0, -1), "down": (0, 1), "right": (1, 0), "away": (0, 0)}


def test_shots_are_upright_and_ordered(trained: ProjectPaths) -> None:
    got = SH.shots(trained, SCENE)
    # 依拍攝時間：000000100（正的）、000000300（上下顛倒）；沒有明確上方的不用
    assert [(Path(s.png).name[-8:-4], round(abs(s.angle))) for s in got] == [("0001", 0), ("0000", 180)]


def test_imported_train_uses_align_dataset(trained: ProjectPaths) -> None:
    """匯入的原版 run：dataset_dir 不在這個工作區，用 align 的 dataset。"""
    train, align = (step_dir(trained.runs_dir, s, SCENE) / A for s in ("train", "align"))
    assert SH.train_dataset(trained, train, align) == train / "dataset"
    _json(train / "stats.json", {"dataset_dir": "output/09_align/x/dataset"})
    assert SH.train_dataset(trained, train, align) == align / "dataset"


def test_level_views_come_first(trained: ProjectPaths, monkeypatch: pytest.MonkeyPatch) -> None:
    """平視的張數夠時，不用俯視的（俯視時畫面下方的東西看起來是顛倒的）。"""
    ups = {"000000__a__300.jpg": (0.0, -0.4), "000001__a__1.jpg": (0.0, -1.0), "000002__a__100.jpg": (0.0, -1.0),
           "000003__a__2.jpg": (0.0, -1.0), "000004__a__200.jpg": (0.0, -0.9)}
    monkeypatch.setattr(SH, "read_up_vectors", lambda p: ups)
    for most, want in ((2, ["0001", "0002"]), (3, ["0001", "0002", "0000"])):
        monkeypatch.setattr(SH, "SHOTS_MAX", most)
        SH._shots.cache_clear()
        assert [Path(s.png).name[-8:-4] for s in SH.shots(trained, SCENE)] == want
    SH._shots.cache_clear()


def _colors(jpeg: bytes) -> tuple[str, str]:
    """（上緣, 下緣）中間那一點的顏色。"""
    import cv2

    img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (SH.OUT_H, SH.OUT_W, 3)

    def name(p: np.ndarray) -> str:
        return "黑" if p.max() < 60 else "藍綠紅"[int(p.argmax())]
    return name(img[60, SH.OUT_W // 2]), name(img[-60, SH.OUT_W // 2])


def test_jpeg_halves_and_rotation(trained: ProjectPaths) -> None:
    assert _colors(SH.shot_jpeg(trained, SCENE, 0, "photo")) == ("紅", "藍")
    assert _colors(SH.shot_jpeg(trained, SCENE, 0, "model")) == ("綠", "黑")
    assert _colors(SH.shot_jpeg(trained, SCENE, 1, "photo")) == ("藍", "紅")     # 轉了 180°
    for index, kind in ((2, "photo"), (0, "other"), (-1, "photo")):
        with pytest.raises(NotFound):
            SH.shot_jpeg(trained, SCENE, index, kind)


@pytest.mark.parametrize("angle", [0, 37, 90, -81, 159])
def test_upright_never_shows_outside(angle: float) -> None:
    """裁切範圍都在原本的影像內：全白的影像轉正後沒有補上的邊。"""
    import cv2

    img = np.full((300, 400, 3), 255, np.uint8)
    img[:2] = img[-2:] = 0
    img[:, :2] = img[:, -2:] = 0                  # 邊框是黑的；補邊（BORDER_REPLICATE）也會是黑的
    out = SH.upright(img, angle)
    dark = float((cv2.cvtColor(out, cv2.COLOR_BGR2GRAY) < 128).mean())
    assert dark < 0.03                            # 最多只碰到邊框本身的寬度


def test_rotation_direction() -> None:
    """上方在畫面右側（角度 90°）時，逆時針轉 90° 之後在上面。"""
    img = np.zeros((300, 300, 3), np.uint8)
    img[:, 200:] = 255                            # 右側是上方
    out = SH.upright(img, math.degrees(math.atan2(1, 0)))
    assert out[60, SH.OUT_W // 2].min() > 200 > 50 > out[-60, SH.OUT_W // 2].max()


def test_story_and_totals(trained: ProjectPaths) -> None:
    (step_dir(trained.runs_dir, "align", SCENE) / A / "detect_sample.jpg").write_bytes(b"x")
    make_step(trained, "export", n_gaussians=489918, splat_mb=15.7)
    story = SH.story_view(trained, SCENE)
    steps = {s["step"]: s for s in story["steps"]}
    assert list(steps) == ["align", "train", "export"] and story["shots"] == 2
    assert steps["align"]["image"]["path"].endswith("detect_sample.jpg") and steps["train"]["image"] is None
    assert steps["align"]["facts"] == [{"label": "尺寸誤差", "value": "0.01%"}]
    assert [f["value"] for f in steps["train"]["facts"]] == ["3 萬次", "62.7 萬個", "28.3 dB"]
    show = SH.showcase_view(trained)
    assert show["scenes"][0]["points"] == 489918 and show["totals"]["compute_s"] == 3 * 3600


def test_pairs_match_by_photo_not_by_number(trained: ProjectPaths) -> None:
    """M11c：兩個版本的張數不同時，同一張照片的編號不同；依原始檔名配對。"""
    b = "run_20261217_100000"
    train = step_dir(trained.runs_dir, "train", SCENE) / b
    _json(train / "stats.json", {"test_every": 1,
                                 "dataset_dir": (train / "dataset").relative_to(trained.workspace).as_posix()})
    write_images_bin(train / "dataset" / "sparse" / "0" / "images.bin", {
        "000000__cam0__000000100.jpg": UP, "000001__cam1__000000300.jpg": DOWN, "000002__cam0__000000999.jpg": UP})
    (train / "gsplat" / "renders").mkdir(parents=True)
    for i in range(3):
        imwrite(train / "gsplat" / "renders" / f"val_step29999_{i:04d}.png", pair()[::-1].copy())
    got = SH.pair_shots(trained, SCENE, {"train": A, "align": A}, {"train": b, "align": A})
    assert [(Path(x.png).name[-8:-4], Path(y.png).name[-8:-4]) for x, y in got] == [("0001", "0000"), ("0000", "0001")]
    assert _colors(SH.pair_jpeg(got, 0, "photo")) == ("紅", "藍")
    assert _colors(SH.pair_jpeg(got, 0, "a")) == ("綠", "黑") and _colors(SH.pair_jpeg(got, 0, "b")) == ("黑", "綠")
    assert SH.pair_shots(trained, SCENE, {"train": A, "align": A}, {}) == ()
    for index, kind in ((2, "a"), (0, "model")):
        with pytest.raises(NotFound):
            SH.pair_jpeg(got, index, kind)


def test_empty_workspace(project: ProjectPaths) -> None:
    assert SH.shots(project, SCENE) == ()
    assert set(SH.showcase_view(project)["totals"].values()) == {0}
    make_step(project, "ingest", duration_s=600.0, n_images=1200)
    assert SH.showcase_view(project)["scenes"] == []             # 還沒有模型
    assert [f["value"] for f in SH.story_view(project, SCENE)["steps"][0]["facts"]] == ["10 分鐘", "1,200 張"]


def test_routes(trained: ProjectPaths) -> None:
    c = PV.create_preview_app(trained).test_client()
    assert c.get("/api/next/showcase").get_json()["scenes"][0]["shots"] == 2
    assert c.get(f"/api/next/story/{SCENE}").get_json()["shots"] == 2
    assert c.get(f"/api/next/results/{SCENE}").get_json()["shots"] == 2
    r = c.get(f"/shot/{SCENE}/0/model.jpg")
    assert r.status_code == 200 and r.content_type == "image/jpeg" and "max-age=300" in r.headers["Cache-Control"]
    for url in (f"/shot/{SCENE}/9/model.jpg", f"/shot/{SCENE}/0/x.jpg", "/shot/nope/0/model.jpg",
                "/api/next/story/nope"):
        assert c.get(url).status_code == 404, url
