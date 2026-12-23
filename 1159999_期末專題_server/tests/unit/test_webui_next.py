"""新網站（M10a）：唯讀預覽伺服器、首頁與新檢視器的檔案引用（PLAN.md 第 5.27 節）。

JavaScript 沒有執行環境可以測，這裡只檢查會讓頁面整個壞掉的項目：引用的檔案、id、圖示都存在。
3D 畫面與操作由使用者在瀏覽器驗收。

程式來源：
  ① pytest；Flask test_client；Python 標準函式庫 json、re
  ③ 自行撰寫（M10a，2026-12-20）；M11a（2026-12-23）：3D 函式庫在專案內、伺服器時區的標頭
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from conftest import SCENE
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.steps import export as EX
from gs3d_pipeline.webui import preview as PV

REPO_ROOT = Path(__file__).resolve().parents[2]
VIEWER = REPO_ROOT / "web_next"
RUN = "run_20261216_100000"
JPG = b"\xff\xd8jpg"


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")


def make_scene(project: ProjectPaths, scene: str = SCENE, created: str = "2026-12-16T10:00:00", **extra: Any) -> None:
    assets = project.root / "web" / "assets"
    _write(assets / f"{scene}.json", {"scene": scene, "description": "測試", "splat": f"{scene}.splat",
                                      "n_gaussians": 2, "size_mb": 0.1, "created": created, **extra})
    (assets / f"{scene}.splat").write_bytes(b"\0" * 64)


def make_images(project: ProjectPaths, scene: str = SCENE) -> None:
    sdir = project.runs_dir / "07_preprocess" / scene
    cam = sdir / RUN / "images" / "cam0"
    cam.mkdir(parents=True)
    for i in range(3):
        (cam / f"{i}.jpg").write_bytes(JPG + bytes([i]))
    (sdir / "latest.txt").write_text(RUN + "\n", encoding="utf-8")


@pytest.fixture
def client(project: ProjectPaths) -> Any:
    return PV.create_preview_app(project, viewer_dir=VIEWER).test_client()


# ---------------------------------------------------------------- 預覽伺服器
def test_scenes(project: ProjectPaths, client: Any) -> None:
    assert client.get("/api/next/scenes").get_json() == {"scenes": []}
    make_scene(project)
    make_scene(project, "room_x", "2026-12-18T10:00:00", type="room")
    make_images(project)
    assets = project.root / "web" / "assets"
    _write(assets / "room_x_walkable.json", {"rows": ["1"]})                # 不是場景
    _write(assets / "lost.json", {"scene": "lost", "splat": "lost.splat"})  # 模型檔不在
    scenes = client.get("/api/next/scenes").get_json()["scenes"]
    got = [(s["scene"], s["type"], s["has_cover"]) for s in scenes]          # 新的在前
    assert got == [("room_x", "room", False), (SCENE, "object", True)]


def test_cover(project: ProjectPaths, client: Any) -> None:
    assert client.get(f"/cover/{SCENE}").status_code == 404
    make_images(project)
    assert client.get(f"/cover/{SCENE}").data == JPG + b"\x01"              # 正中間那一張
    assert client.get("/cover/..").status_code == 404
    assert PV.cover_path(project, "../" + SCENE) is None


def test_files(project: ProjectPaths, client: Any) -> None:
    make_scene(project)
    for path in ("/", "/app/app.js", "/app/app.css", "/viewer/", "/viewer/js/main.js", "/viewer/css/base.css",
                 f"/viewer/assets/{SCENE}.json", f"/viewer/assets/{SCENE}.splat"):
        assert client.get(path).status_code == 200, path
    assert "javascript" in client.get("/viewer/js/main.js").content_type     # 不對時瀏覽器不執行 module
    _write(project.root / "secret.txt", "x")
    assert client.get("/viewer/../secret.txt").status_code == 404
    assert client.get("/viewer/assets/../../secret.txt").status_code == 404


def test_read_only(client: Any) -> None:
    """只有 GET；Host 必須是本機名稱。"""
    for rule in client.application.url_map.iter_rules():
        assert rule.methods <= {"GET", "HEAD", "OPTIONS"}, rule
    assert "gs3d_jobs" not in client.application.extensions                  # 不建立排隊
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 403


def test_host_limited(capsys: pytest.CaptureFixture[str]) -> None:
    assert PV.main(["--host", "0.0.0.0"]) == 1
    assert "--host" in capsys.readouterr().err


# ---------------------------------------------------------------- 網頁檔案
def _js(name: str) -> str:
    return (VIEWER / "js" / name).read_text(encoding="utf-8")


def test_default_scene_meta() -> None:
    """export 的 build_site 依賴唯一的 default-scene（切換到新檢視器後照樣能用）。"""
    html = (VIEWER / "index.html").read_text(encoding="utf-8")
    assert len(EX.META_RE.findall(html)) == 1


@pytest.mark.parametrize("folder", [VIEWER, PV.APP_DIR], ids=["viewer", "app_next"])
def test_html_references_exist(folder: Path) -> None:
    html = (folder / "index.html").read_text(encoding="utf-8")
    refs = [r for r in re.findall(r'<(?:link|script)\b[^>]*?(?:href|src)="([^"]+)"', html) if "://" not in r]
    assert refs
    for r in refs:
        p = (VIEWER / r[len("/viewer/"):] if r.startswith("/viewer/")
             else PV.APP_DIR / r[len("/app/"):] if r.startswith("/app/") else folder / r)
        assert p.is_file(), r


def test_viewer_libraries_local() -> None:
    """3D 函式庫在專案內（M11a）：沒有外部網路也能開；程式 import 的名稱都在 import map。"""
    html = (VIEWER / "index.html").read_text(encoding="utf-8")
    found = re.search(r'<script type="importmap">(.*?)</script>', html, re.DOTALL)
    assert found
    imports = json.loads(found.group(1))["imports"]
    for target in imports.values():
        assert target.startswith("./vendor/") and (VIEWER / target).stat().st_size > 10_000, target
    sources = [*(VIEWER / "js").glob("*.js"), *(VIEWER / "vendor").glob("*.js")]
    pattern = re.compile(r"""^(?:import|\}) .*?from ['"]([^./'"][^'"]*)['"]""", re.MULTILINE)
    for f in sources:
        used = pattern.findall(f.read_text(encoding="utf-8"))
        assert set(used) <= set(imports), f.name
    for name in ("three", "gaussian-splats-3d"):
        assert "MIT" in (VIEWER / "vendor" / f"LICENSE.{name}.md").read_text(encoding="utf-8")


def test_server_clock_header(client: Any) -> None:
    """網頁用這個標頭把伺服器的時間換算成瀏覽器的時區；只加在 /api/。"""
    assert abs(int(client.get("/api/next/scenes").headers[PV.OFFSET_HEADER])) <= 14 * 3600
    assert PV.OFFSET_HEADER not in client.get("/").headers
    dom = (PV.APP_DIR / "dom.js").read_text(encoding="utf-8")
    assert f'"{PV.OFFSET_HEADER}"' in dom


def test_js_imports_exist() -> None:
    """相對 import 的檔案存在，且 import 的名稱有 export。"""
    for f in (VIEWER / "js").glob("*.js"):
        for names, rel in re.findall(r'import \{([^}]+)\} from "(\./[^"]+)"', f.read_text(encoding="utf-8")):
            target = f.parent / rel
            assert target.is_file(), f"{f.name}：{rel}"
            src = target.read_text(encoding="utf-8")
            for n in (x.strip() for x in names.split(",")):
                pattern = rf"export (?:async )?(?:function|const|class) {re.escape(n)}(?![\w$])"
                assert re.search(pattern, src), f"{f.name}：{n}"
    assert 'new URL("./map-worker.js", import.meta.url)' in _js("main.js")
    assert (VIEWER / "js" / "map-worker.js").is_file()


def test_ids_and_icons_exist() -> None:
    html = (VIEWER / "index.html").read_text(encoding="utf-8")
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    used = set(re.findall(r'(?:\$|openDialog)\("([^"]+)"\)', _js("main.js") + _js("ui.js")))
    assert used <= set(ids), sorted(used - set(ids))
    icons = set(re.findall(r"^  (\w+): \"M", _js("icons.js"), re.MULTILINE))
    assert set(re.findall(r'data-icon="([^"]+)"', html)) <= icons
