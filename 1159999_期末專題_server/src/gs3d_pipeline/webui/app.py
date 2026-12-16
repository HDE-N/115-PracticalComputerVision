"""網頁介面（M8a）：`gs3d serve` 的 Flask 應用程式，只有 GET 路由、不寫入任何檔案。

路由與回傳內容見 docs/api.md 第 5 節，頁面見 docs/webui.md。
- 只聽本機（127.0.0.1、localhost、::1；M8 決定 2），從自己的電腦以 `ssh -L` 連線。
- /files/ 只送 FILE_SUFFIXES 的檔案（M8a 決定 3）；/files/、/viewer/ 的路徑由 Werkzeug safe_join 擋下 `..` 與絕對路徑
  （不解析符號連結：由原資料夾匯入的 run 是工作區內指向原資料夾的連結，照常可以讀）。
- Flask 只在 create_app / serve 內 import：沒有安裝 Flask 時 CLI 的其他指令不受影響。

程式來源：
  ① Flask（路由、jsonify、send_from_directory）、Werkzeug（safe_join、開發用伺服器）；
     Python 標準函式庫 importlib.util、logging
  ② 本專題既有模組：pipeline/catalog（build_catalog）、config/loader（網頁資料夾 params.export.web_dir）；
     Pi 端 1159999_期末專題_pi/pi_rig/app.py 的做法（單一 HTML 頁面、找不到 Flask 時印出安裝指令）
  ③ 自行撰寫（M8a，2026-12-16，PLAN.md 第 5.14 節）
"""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gs3d_pipeline.config.loader import load_config
from gs3d_pipeline.pipeline.catalog import DEFAULT_WEB_DIR, build_catalog, get_path
from gs3d_pipeline.runtime.errors import ConfigError, InputError
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import readers as RD

if TYPE_CHECKING:
    from flask import Flask
    from flask.typing import ResponseReturnValue

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8090             # M8a 決定 2（Pi 網頁 8000、http.server 常用 8080）
STATIC_DIR = Path(__file__).resolve().with_name("static")


def check_host(host: str) -> None:
    if host not in LOCAL_HOSTS:
        raise InputError(f"--host 只接受 {', '.join(sorted(LOCAL_HOSTS))}（收到 {host!r}）：這個網頁不開放給區網，"
                         "請在自己的電腦用 ssh -L <埠>:localhost:<埠> <帳號>@<伺服器> 連線（docs/webui.md）")


def web_dir_of(paths: ProjectPaths) -> Path:
    """網頁檢視器的資料夾：共用設定的 params.export.web_dir（讀不到時用 web/）。"""
    try:
        cfg = load_config(paths)
        web = str(get_path(cfg.data, "params.export.web_dir") or DEFAULT_WEB_DIR)
    except ConfigError:
        web = DEFAULT_WEB_DIR
    return paths.in_root(web)


def create_app(paths: ProjectPaths, web_root: Path | None = None) -> Flask:
    from flask import Flask, jsonify, request, send_from_directory

    app = Flask(__name__, static_folder=None)
    web = web_root if web_root is not None else web_dir_of(paths)

    def as_json(data: Any) -> ResponseReturnValue:
        return jsonify(RD.json_safe(data))

    @app.errorhandler(RD.NotFound)
    def not_found(e: RD.NotFound) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 404

    @app.get("/")
    def index() -> ResponseReturnValue:
        return send_from_directory(STATIC_DIR, "index.html")

    @app.get("/static/<path:name>")
    def static_file(name: str) -> ResponseReturnValue:
        return send_from_directory(STATIC_DIR, name)

    @app.get("/api/catalog")
    def api_catalog() -> ResponseReturnValue:
        scene = request.args.get("scene") or None
        if scene is not None:
            RD.check_scene(paths, scene)
        return as_json(build_catalog(paths, scene))

    @app.get("/api/run/<step>/<scene>/<run>")
    def api_run(step: str, scene: str, run: str) -> ResponseReturnValue:
        return as_json(RD.run_detail(paths, step, scene, run))

    @app.get("/api/run/<step>/<scene>/<run>/log")
    def api_run_log(step: str, scene: str, run: str) -> ResponseReturnValue:
        tail = RD.clamp_int(request.args.get("tail"), RD.LOG_TAIL_DEFAULT, 0, RD.LOG_TAIL_MAX)
        return as_json(RD.run_log(paths, step, scene, run, tail))

    @app.get("/api/run/<step>/<scene>/<run>/events")
    def api_run_events(step: str, scene: str, run: str) -> ResponseReturnValue:
        after = RD.clamp_int(request.args.get("after"), 0, 0, 10**9)
        return as_json(RD.run_events(paths, step, scene, run, after))

    @app.get("/api/pipeline/<scene>/<run>")
    def api_pipeline(scene: str, run: str) -> ResponseReturnValue:
        return as_json(RD.pipeline_detail(paths, scene, run))

    @app.get("/api/system")
    def api_system() -> ResponseReturnValue:
        return as_json(RD.system_info(paths))

    @app.get("/api/doctor")
    def api_doctor() -> ResponseReturnValue:
        return as_json(RD.doctor(paths))

    @app.get("/files/<path:rel>")
    def files(rel: str) -> ResponseReturnValue:
        if Path(rel).suffix.lower() not in RD.FILE_SUFFIXES:
            raise RD.NotFound(f"不提供這種檔案：{rel}（只送 {', '.join(sorted(RD.FILE_SUFFIXES))}）")
        # [引用] Flask send_from_directory：以 Werkzeug safe_join 擋下 .. 與絕對路徑，不存在 → 404
        return send_from_directory(paths.workspace, rel)

    @app.get("/viewer/")
    def viewer_index() -> ResponseReturnValue:
        return send_from_directory(web, "index.html")

    @app.get("/viewer/<path:rel>")
    def viewer(rel: str) -> ResponseReturnValue:
        return send_from_directory(web, rel)

    return app


def serve(paths: ProjectPaths, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """gs3d serve：檢查 --host、Flask，啟動 Werkzeug 的伺服器（Ctrl+C 結束）。"""
    check_host(host)
    if importlib.util.find_spec("flask") is None:
        raise InputError('找不到 Flask：請在 gs3d 環境執行 pip install -e ".[web]"（envs/gs3d.yml 固定 flask==3.1.3）')
    app = create_app(paths)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)     # 網頁每 2 秒輪詢，不逐筆印出請求
    print(f"網頁介面（唯讀）：http://{host}:{port}　Ctrl+C 結束")
    print(f"從自己的電腦連線：ssh -L {port}:localhost:{port} <帳號>@<伺服器>，再開 http://localhost:{port}")
    app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)
