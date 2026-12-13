"""storage.py：資料根目錄的檢查、路徑限制、fsync 寫檔。

程式來源：① pytest ③ 自行撰寫
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pi_rig import storage
from pi_rig.storage import check_storage, safe_path, write_json_fsync


def _cfg(root: Path, **kw: object) -> dict:
    return {"root": str(root), "allow_sd_card": False, "min_free_gb": 0, **kw}


@pytest.fixture
def other_device(monkeypatch: pytest.MonkeyPatch) -> None:
    """讓資料根目錄看起來在另一個裝置（SSD）上。"""
    monkeypatch.setattr(storage, "device_of", lambda p: 1 if str(p) == "/" else 2)


def test_missing_root(tmp_path: Path) -> None:
    st = check_storage(_cfg(tmp_path / "nope"))
    assert not st.ok and "不存在" in st.message


def test_on_sd_card_rejected_unless_allowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(storage, "device_of", lambda p: 1)          # 和根檔案系統同一個裝置
    st = check_storage(_cfg(tmp_path))
    assert not st.ok and st.on_sd_card and "SD 卡" in st.message
    st = check_storage(_cfg(tmp_path, allow_sd_card=True))
    assert st.ok and st.on_sd_card and "只供測試" in st.message


def test_ok_on_other_device(tmp_path: Path, other_device: None) -> None:
    st = check_storage(_cfg(tmp_path), write_test=True)
    assert st.ok and st.on_sd_card is False and st.free_gb is not None and st.message.startswith("SSD")
    assert not list(tmp_path.iterdir())                            # 寫入測試的暫存檔已刪除
    assert st.to_dict()["root"] == str(tmp_path)


def test_low_free_space(tmp_path: Path, other_device: None) -> None:
    st = check_storage(_cfg(tmp_path, min_free_gb=1e9))
    assert not st.ok and "storage.min_free_gb" in st.message


@pytest.mark.skipif(os.geteuid() == 0, reason="root 不受檔案權限限制")
def test_not_writable(tmp_path: Path, other_device: None) -> None:
    d = tmp_path / "ro"
    d.mkdir()
    d.chmod(0o500)
    try:
        st = check_storage(_cfg(d))
        assert not st.ok and "寫入權限" in st.message
    finally:
        d.chmod(0o700)


def test_safe_path(tmp_path: Path) -> None:
    assert safe_path(tmp_path, "video", "s1") == (tmp_path / "video" / "s1").resolve()
    assert safe_path(tmp_path) == tmp_path.resolve()
    for bad in (("..",), ("a", "..", ".."), ("/etc/passwd",)):
        with pytest.raises(ValueError, match="不在資料根目錄內"):
            safe_path(tmp_path, *bad)
    (tmp_path / "link").symlink_to("/tmp")
    with pytest.raises(ValueError):
        safe_path(tmp_path, "link", "x")


def test_write_json_fsync(tmp_path: Path) -> None:
    p = tmp_path / "a.json"
    write_json_fsync(p, {"中文": 1})
    assert json.loads(p.read_text(encoding="utf-8")) == {"中文": 1}
