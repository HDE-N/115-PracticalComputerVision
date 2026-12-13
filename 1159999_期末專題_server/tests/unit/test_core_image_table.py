"""core/image_table.py：影像清單 images.csv 的寫入、讀回、從舊 run 的 images/ 重建（M6a 第 0.1 項）。

程式來源：
  ① pytest
  ③ 自行撰寫（2026-12-13，PLAN.md 第 5.8 節第 0.1 項）
"""

from __future__ import annotations

from pathlib import Path

from gs3d_pipeline.core.image_table import (
    IMAGE_TABLE,
    ImageRow,
    by_cam,
    cams_of,
    groups_of,
    read_table,
    save_table,
    table_from_images,
    table_text,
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
    assert lines[0] == "file,cam,t_s,group,segment,frame"
    assert lines[1:] == [
        "cam0/000123456.jpg,0,123.456000,,3,1234",
        "cam0/group_00001.jpg,0,0.000000,group_00001,,",
        "cam0/group_00002.jpg,0,,group_00002,,",
        "cam1/000000500.jpg,1,0.500000,,1,15",
        "cam1/group_00001.jpg,1,0.000000,group_00001,,",
        "cam1/group_00002.jpg,1,1.500000,group_00002,,",
    ]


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
