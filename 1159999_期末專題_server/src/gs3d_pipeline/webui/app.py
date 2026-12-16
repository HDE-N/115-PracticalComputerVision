"""網頁介面（M8a、M8b）：`gs3d serve` 的 Flask 應用程式。

路由與回傳內容見 docs/api.md 第 5、6 節，頁面見 docs/webui.md。
- 只聽本機（127.0.0.1、localhost、::1；M8 決定 2），從自己的電腦以 `ssh -L` 連線。
- /files/ 只送 FILE_SUFFIXES 的檔案（M8a 決定 3）；/files/、/viewer/ 的路徑由 Werkzeug safe_join 擋下 `..` 與絕對路徑
  （不解析符號連結：由原資料夾匯入的 run 是工作區內指向原資料夾的連結，照常可以讀）。
- Flask 只在 create_app / serve 內 import：沒有安裝 Flask 時 CLI 的其他指令不受影響。
- M8b（2026-12-16）：工作的路由（webui/jobs.py）。會改動東西的請求一律是 POST，
  且必須是 JSON、帶 `X-Gs3d: 1`、Host 是本機名稱，否則 403（防止其他網站透過瀏覽器代送請求）；
  serve() 啟動排隊的背景執行緒。
- M8c（2026-12-16）：資料與場景檔的路由（docs/api.md 第 7 節）：伺服器與 Pi 上的 session（pipeline/datasets）、
  場景檔的新建、讀取、檢查、存檔（webui/scenes）。從 Pi 下載走 POST /api/jobs（kind = fetch）。
  刪除場景檔（第 5.17 節）：POST /api/scene-delete/<場景>。
- M8d（2026-12-16）：GET /api/deploy（部署頁，pipeline/deploy）；部署走 POST /api/jobs（kind = deploy，不排隊）。

程式來源：
  ① Flask（路由、jsonify、send_from_directory、before_request）、Werkzeug（safe_join、開發用伺服器）；
     Python 標準函式庫 importlib.util、logging；
     自訂標頭防 CSRF 的做法：OWASP CSRF Prevention Cheat Sheet「Custom Request Headers」
  ② 本專題既有模組：pipeline/catalog（build_catalog）、config/loader（網頁資料夾 params.export.web_dir）、
     webui/jobs（M8b）、pipeline/datasets 與 webui/scenes（M8c）；
     Pi 端 1159999_期末專題_pi/pi_rig/app.py 的做法（單一 HTML 頁面、找不到 Flask 時印出安裝指令）
  ③ 自行撰寫（M8a、M8b、M8c，2026-12-16，PLAN.md 第 5.14–5.16 節）
"""

from __future__ import annotations

import importlib.util
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gs3d_pipeline.config.loader import list_scenes, load_config
from gs3d_pipeline.config.schema import DeployConfig
from gs3d_pipeline.pipeline import datasets as DS
from gs3d_pipeline.pipeline import deploy as DP
from gs3d_pipeline.pipeline.catalog import DEFAULT_WEB_DIR, build_catalog, get_path
from gs3d_pipeline.runtime.errors import ConfigError, InputError
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.webui import jobs as JB
from gs3d_pipeline.webui import readers as RD
from gs3d_pipeline.webui import scenes as SC

if TYPE_CHECKING:
    from flask import Flask
    from flask.typing import ResponseReturnValue

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8090             # M8a 決定 2（Pi 網頁 8000、http.server 常用 8080）
STATIC_DIR = Path(__file__).resolve().with_name("static")
CSRF_HEADER = "X-Gs3d"


def host_name(host: str) -> str:
    """HTTP Host 標頭去掉埠：localhost:8090 → localhost；[::1]:8090 → ::1。"""
    if host.startswith("["):
        return host[1:host.find("]")] if "]" in host else host
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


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


def create_app(paths: ProjectPaths, web_root: Path | None = None, queue: JB.JobQueue | None = None) -> Flask:
    """queue 省略時建立一個（不啟動背景執行緒；serve() 才啟動）。"""
    from flask import Flask, jsonify, request, send_from_directory

    app = Flask(__name__, static_folder=None)
    web = web_root if web_root is not None else web_dir_of(paths)
    jq = queue if queue is not None else JB.JobQueue(paths)
    app.extensions["gs3d_jobs"] = jq

    def as_json(data: Any) -> ResponseReturnValue:
        return jsonify(RD.json_safe(data))

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise JB.JobError("內容要是 JSON 物件")
        return data

    @app.errorhandler(RD.NotFound)
    def not_found(e: RD.NotFound) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 404

    @app.errorhandler(JB.JobError)
    def bad_job(e: JB.JobError) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 400

    @app.before_request
    def guard_post() -> ResponseReturnValue | None:
        """POST：JSON、X-Gs3d: 1、Host 是本機名稱；否則 403（docs/webui.md 第 4 節）。"""
        if request.method != "POST":
            return None
        if (request.headers.get(CSRF_HEADER) != "1" or not request.is_json
                or host_name(request.host) not in LOCAL_HOSTS):
            return jsonify({"error": f"拒絕：送出要是 JSON、帶 {CSRF_HEADER}: 1，且從 localhost 連線"}), 403
        return None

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

    # ---------------------------------------------------------------- 工作（M8b）
    @app.get("/api/jobs")
    def api_jobs() -> ResponseReturnValue:
        return as_json({"jobs": list(reversed(JB.list_jobs(paths, jq.alive))), "busy": jq.busy})

    @app.get("/api/jobs/<name>")
    def api_job(name: str) -> ResponseReturnValue:
        try:
            return as_json(JB.job_detail(paths, name, jq.alive))
        except JB.JobError as e:
            raise RD.NotFound(str(e)) from None

    @app.get("/api/incoming/<scene>")
    def api_incoming(scene: str) -> ResponseReturnValue:
        RD.check_scene(paths, scene)
        return as_json({"scene": scene, "sessions": JB.incoming_sessions(paths, scene)})

    @app.get("/api/form/<scene>")
    def api_form(scene: str) -> ResponseReturnValue:
        RD.check_scene(paths, scene)
        return as_json(JB.form_options(paths, scene))

    @app.post("/api/jobs")
    def api_submit() -> ResponseReturnValue:
        """preview: true 時只回傳指令（不建立工作）；試跑直接執行並回傳結果；其他排隊。"""
        data = body()
        spec = JB.build_spec(paths, data)
        if data.get("preview") is True:
            return as_json({"command": spec.command, "queued": spec.queued, "dry_run": spec.dry_run})
        return as_json(jq.submit(spec))

    @app.post("/api/jobs/<name>/stop")
    def api_stop(name: str) -> ResponseReturnValue:
        return as_json(jq.stop_job(name))

    @app.post("/api/adopt")
    def api_adopt() -> ResponseReturnValue:
        return as_json(jq.submit(JB.build_adopt(paths, body())))

    @app.post("/api/config-check")
    def api_config_check() -> ResponseReturnValue:
        data = body()
        scene = JB.check_scene(paths, data.get("scene") if isinstance(data.get("scene"), str) else None)
        sets = data.get("sets") or []
        if not isinstance(sets, list) or not all(isinstance(s, str) for s in sets):
            raise JB.JobError("sets 要是字串的清單")
        try:
            JB.check_sets(paths, scene, [s for s in sets if s.strip()])
        except JB.JobError as e:
            return as_json({"ok": False, "error": str(e)})
        return as_json({"ok": True, "error": None})

    # ---------------------------------------------------------------- 資料與場景檔（M8c）
    @app.errorhandler(SC.SceneFileError)
    def bad_scene_file(e: SC.SceneFileError) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 400

    def text_of(data: dict[str, Any], key: str) -> str:
        v = data.get(key)
        if not isinstance(v, str):
            raise SC.SceneFileError(f"{key} 要是字串")
        return v

    @app.get("/api/data")
    def api_data() -> ResponseReturnValue:
        return as_json({"sessions": DS.local_sessions(paths), "scenes": list_scenes(paths),
                        "templates": list(SC.TEMPLATES), "profiles": SC.rig_profiles(paths)})

    @app.get("/api/pi/sessions")
    def api_pi_sessions() -> ResponseReturnValue:
        """連不上 Pi 或設定不全時照樣回 200，pi.ok = false、pi.error 說明（網頁照樣列出伺服器上的 session）。"""
        try:
            pi = load_config(paths).model.pipeline.pi
        except ConfigError as e:
            return as_json({"pi": {"host": None, "data_root": None, "ok": False, "error": f"設定檔有錯：{e}"},
                            "remote": [], "local": DS.local_sessions(paths)})
        return as_json(DS.pi_overview(paths, pi))

    @app.get("/api/deploy")
    def api_deploy() -> ResponseReturnValue:
        """M8d：部署頁（docs/api.md 第 8 節）。設定檔有錯時照樣回 200，target.ok = false。"""
        try:
            cfg = load_config(paths).model.pipeline.deploy
        except ConfigError as e:
            cfg = DeployConfig(target_dir=None, base_url=None)
            out = DP.deploy_overview(paths, cfg)
            out["target"]["error"] = f"設定檔有錯：{e}"
            return as_json(out)
        return as_json(DP.deploy_overview(paths, cfg))

    @app.get("/api/scene-file/<scene>")
    def api_scene_file(scene: str) -> ResponseReturnValue:
        RD.check_scene(paths, scene)
        return as_json(SC.read_scene_file(paths, scene, jq.alive))

    @app.post("/api/scene-check")
    def api_scene_check() -> ResponseReturnValue:
        data = body()
        return as_json(SC.check_text(paths, text_of(data, "scene"), text_of(data, "text")))

    @app.post("/api/scene-file/<scene>")
    def api_scene_save(scene: str) -> ResponseReturnValue:
        data = body()
        return as_json(SC.save_text(paths, scene, text_of(data, "text"), text_of(data, "sha256"), alive=jq.alive))

    @app.post("/api/scene-new")
    def api_scene_new() -> ResponseReturnValue:
        return as_json(SC.new_scene(paths, body()))

    @app.post("/api/scene-delete/<scene>")
    def api_scene_delete(scene: str) -> ResponseReturnValue:
        """PLAN.md 第 5.17 節：只限還沒有 run 的場景檔，移到備份資料夾。"""
        return as_json(SC.delete_scene(paths, scene, text_of(body(), "confirm"), alive=jq.alive))

    return app


def serve(paths: ProjectPaths, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    """gs3d serve：檢查 --host、Flask，啟動排隊的背景執行緒與 Werkzeug 的伺服器（Ctrl+C 結束）。"""
    check_host(host)
    if importlib.util.find_spec("flask") is None:
        raise InputError('找不到 Flask：請在 gs3d 環境執行 pip install -e ".[web]"（envs/gs3d.yml 固定 flask==3.1.3）')
    jq = JB.JobQueue(paths)
    app = create_app(paths, queue=jq)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)     # 網頁每 2 秒輪詢，不逐筆印出請求
    print(f"網頁介面：http://{host}:{port}　Ctrl+C 結束（網頁送出的工作不受影響，排隊中的工作下次開啟後繼續）")
    print(f"從自己的電腦連線：ssh -L {port}:localhost:{port} <帳號>@<伺服器>，再開 http://localhost:{port}")
    jq.start()
    try:
        app.run(host=host, port=port, debug=False, use_reloader=False, threaded=True)
    finally:
        jq.close()
