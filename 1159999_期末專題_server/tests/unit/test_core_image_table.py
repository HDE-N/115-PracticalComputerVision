"""core/image_table.py：影像清單 images.csv 的寫入、讀回、從舊 run 的 images/ 重建（M6a 第 0.1 項）；
跨相機的影像對 view_pairs（M6b）；session 欄（M6d）。

程式來源：
  ① pytest
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 0.1 項；session 欄：2026-12-15，第 5.10 節）
"""

from __future__ import annotations

from pathlib import Path

import pytest

from gs3d_pipeline.core.image_table import (
    IMAGE_TABLE,
    ImageRow,
    by_cam,
    cams_of,
    groups_of,
    is_video,
    pair_dt_s,
    read_table,
    save_table,
    sessions_of,
    table_from_images,
    table_text,
    view_pairs,
)

PHOTO = [
    ImageRow("cam1/group_00002.jpg", 1, 1.5, "group_00002"),
    ImageRow("cam0/group_00001.jpg", 0, 0.0, "group_00001"),
    ImageRow("cam1/group_00001.jpg", 1, 0.0, "group_00001"),
    ImageRow("cam0/group_00002.jpg", 0, None, "group_00002"),
]
VIDEO = [
    ImageRow("cam0/000123456.jpg", 0, 123.456, segment=3, frame=1234),
    ImageRow("cam1/000000500.jpg", 1, 0.5, segment=1, frame=15),
]


def test_text_format_sorted() -> None:
    lines = table_text(PHOTO + VIDEO).splitlines()
    assert lines[0] == "file,cam,t_s,group,segment,frame,session"
    assert lines[1:] == [
        "cam0/000123456.jpg,0,123.456000,,3,1234,",
        "cam0/group_00001.jpg,0,0.000000,group_00001,,,",
        "cam0/group_00002.jpg,0,,group_00002,,,",
        "cam1/000000500.jpg,1,0.500000,,1,15,",
        "cam1/group_00001.jpg,1,0.000000,group_00001,,,",
        "cam1/group_00002.jpg,1,1.500000,group_00002,,,",
    ]


def test_session_column_and_old_format(tmp_path: Path) -> None:
    """M6d：session 欄寫入、讀回；沒有 session 欄的舊清單讀成空白；sessions_of 依各段最早的 t_s 排序。"""
    rows = [ImageRow("cam0/000600000.jpg", 0, 600.0, segment=1, frame=0, session="s_b"),
            ImageRow("cam0/000001000.jpg", 0, 1.0, segment=1, frame=30, session="s_a")]
    p = tmp_path / IMAGE_TABLE
    save_table(p, rows)
    assert p.read_text(encoding="utf-8").splitlines()[1] == "cam0/000001000.jpg,0,1.000000,,1,30,s_a"
    assert read_table(p) == sorted(rows, key=lambda r: r.file)
    assert sessions_of(rows) == ["s_a", "s_b"]
    old = tmp_path / "old.csv"
    old.write_text("file,cam,t_s,group,segment,frame\ncam0/000000500.jpg,0,0.500000,,1,15\n", encoding="utf-8")
    assert read_table(old) == [ImageRow("cam0/000000500.jpg", 0, 0.5, None, 1, 15, None)]
    assert sessions_of(read_table(old)) == [""] and sessions_of([]) == []


def test_save_read_roundtrip(tmp_path: Path) -> None:
    p = tmp_path / IMAGE_TABLE
    save_table(p, PHOTO + VIDEO)
    assert not (tmp_path / f"{IMAGE_TABLE}.tmp").exists()
    rows = read_table(p)
    assert rows == sorted(PHOTO + VIDEO, key=lambda r: r.file)
    assert read_table(p)[0] == ImageRow("cam0/000123456.jpg", 0, 123.456, None, 3, 1234)


def test_groups_and_cams() -> None:
    assert cams_of(PHOTO) == [0, 1]
    assert [r.file for r in by_cam(PHOTO)[1]] == ["cam1/group_00001.jpg", "cam1/group_00002.jpg"]
    g = groups_of(PHOTO + VIDEO)                               # 錄影的列沒有 group，不列入
    assert list(g) == ["group_00001", "group_00002"]
    assert g["group_00001"] == {0: "cam0/group_00001.jpg", 1: "cam1/group_00001.jpg"}
    assert groups_of(VIDEO) == {} and cams_of([]) == [] and by_cam([]) == {}


def test_table_from_images(tmp_path: Path) -> None:
    images = tmp_path / "images"
    for f in ("cam0/group_00001.jpg", "cam0/group_00002.jpg", "cam1/group_00001.jpg", "camx/a.jpg", "cam1/notes.txt"):
        (images / f).parent.mkdir(parents=True, exist_ok=True)
        (images / f).write_bytes(b"")
    rows = table_from_images(images)
    assert rows == [ImageRow("cam0/group_00001.jpg", 0, None, "group_00001"),
                    ImageRow("cam0/group_00002.jpg", 0, None, "group_00002"),
                    ImageRow("cam1/group_00001.jpg", 1, None, "group_00001")]
    assert table_from_images(tmp_path / "nope") == []


def _video(cam: int, ms: int) -> ImageRow:
    return ImageRow(f"cam{cam}/{ms:09d}.jpg", cam, ms / 1000, segment=1, frame=ms)


def test_is_video_and_photo_pairs() -> None:
    assert is_video(VIDEO) and not is_video(PHOTO) and not is_video(PHOTO + VIDEO) and not is_video([])
    assert view_pairs(PHOTO, 0.005) == groups_of(PHOTO)            # 照片：同一組（和依檔名配對相同）


def test_view_pairs_video_one_to_one() -> None:
    """錄影（M6b）：時間差 ≤ 上限才配對；一張最多一對，時間差小的優先。"""
    rows = [_video(0, 1000), _video(0, 1010), _video(0, 2000), _video(0, 3000),
            _video(1, 1004), _video(1, 2007), _video(1, 3020)]
    pairs = view_pairs(rows, 0.005)
    # cam1 1004 與 cam0 1000（差 4 ms）、1010（差 6 ms，超過）→ 配 1000；2007 差 7 ms、3020 差 20 ms → 不配
    assert pairs == {"000001000": {0: "cam0/000001000.jpg", 1: "cam1/000001004.jpg"}}
    wide = view_pairs(rows, 0.010)
    # 10 ms：1000–1004（4 ms）、1010 不能再配 1004（已用）、2000–2007、3000 與 3020 差 20 ms 不配
    assert wide == {"000001000": {0: "cam0/000001000.jpg", 1: "cam1/000001004.jpg"},
                    "000002000": {0: "cam0/000002000.jpg", 1: "cam1/000002007.jpg"}}
    assert pair_dt_s(rows, wide) == pytest.approx([0.004, 0.007])
    # 時間差小的優先：cam1 1008 離 cam0 1010 較近（2 ms）→ 配 1010；cam0 1000 就沒有可配的
    rows2 = [_video(0, 1000), _video(0, 1010), _video(1, 1008)]
    assert view_pairs(rows2, 0.010) == {"000001010": {0: "cam0/000001010.jpg", 1: "cam1/000001008.jpg"}}
    assert view_pairs([_video(0, 1000)], 0.01) == {}                 # 只有 1 台
