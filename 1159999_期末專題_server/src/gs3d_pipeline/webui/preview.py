"""新網站的預覽伺服器（M10a；M10c-1 起可以排程，PLAN.md 第 5.27 節）。

    python -m gs3d_pipeline.webui.preview [--port 8091] [--host 127.0.0.1] [--read-only]

- 用途：正式切換（M10d）之前，在不影響執行中工作的情況下試用新網站；`gs3d serve`（8090）照舊。
- create_preview_app() 不給 scheduler 時只有 GET，不寫入任何檔案；main() 預設給
  （--read-only，或另一個網站正在負責排程時不給）。
- 會改動東西的請求一律是 POST：要是 JSON、帶 `X-Gs3d: 1`（同 gs3d serve，防止其他網站透過瀏覽器代送請求）。
- 只聽本機（同 gs3d serve，M8 決定 2）；Host 也必須是本機名稱。
- 沒有其他模組 import 這個檔案：修改它不影響 gs3d 的其他指令。

路由：
  /                      首頁（webui/app_next/index.html）
  /app/<檔案>            首頁的 js、css
  /api/next/scenes       可以進入的場景（web/assets/ 裡有 .json 與 .splat 的）
  /api/next/queue        排程頁：執行中、等待中、最近完成、GPU 與硬碟（M10b，webui/overview.py）；
                         schedule：排程的工作（M10c-1，webui/schedule.py；沒有排程時 null）
  /api/next/rebuild      可以重建的場景；/api/next/rebuild/<場景>：錄影、可以調整的參數與目前的值（M10c-1）
  /api/next/versions/<場景>    每一個匯出的版本（M10c-1，webui/versions.py）
  /version/<場景>/<run>/ 用新檢視器看某一個版本（M10c-1）
  POST /api/next/plan    檢查一次重建：從哪一步開始、預估時間；不建立任何檔案
  POST /api/next/schedule                 加入排程
  POST /api/next/schedule/pause           暫停、繼續整個排程
  POST /api/next/schedule/<工作>/<動作>   up、down、stop、retry
  POST /api/next/versions/<場景>/<run>/adopt   使用這個版本
  /api/next/recordings   伺服器上的錄影、檢查結果、下載進度（M11b，webui/intake.py、fetching.py）
  /api/next/pi           Pi 上的錄影（M11b；連不上時最多等 pi.timeout_s 秒）
  POST /api/next/check   在背景檢查一份錄影（M11b）
  POST /api/next/fetch   從 Pi 下載一份錄影（M11b）
  POST /api/next/scenes  由錄影建立場景檔（M11b）
  /api/next/training/<場景>/<run>              訓練曲線（M11c，webui/progress.py）
  /api/next/failure/<場景>/<步驟>/<run>、/api/next/failure/<工作>   失敗的說明（M11c，webui/failures.py）
  /api/next/compare/<場景>/<A>/<B>             兩個版本與共同的測試照片（M11c）
  /pair/<場景>/<A>/<B>/<第幾張>/photo.jpg、a.jpg、b.jpg   同一張測試照片的實拍與兩個版本（M11c）
  /api/next/quality/<場景>/<run>               品質地圖；POST：開始計算（M11c-2，webui/quality_map.py）
  /api/next/results     有結果的場景；/api/next/results/<場景>：重點、每一步、每次訓練的比較（M10b）
  /api/next/showcase     首頁：各場景的數字與累計（M10e，webui/showcase.py）
  /api/next/story/<場景> 原理頁：每一步的圖、數字、耗時（M10e）
  /shot/<場景>/<第幾張>/photo.jpg、model.jpg   同一個角度的實拍與模型（M10e）
  /api/next/data         伺服器上的錄影與照片（M10b）
  /api/next/params       每個參數的說明與預設值（M10b，webui/param_help.py）
  /files/<工作區路徑>    檢查圖（M10b；檔案類型同 gs3d serve）
  /cover/<場景>          封面：該場景 preprocess latest 的一張實拍影像
  /viewer/、/viewer/<檔案>     新檢視器（web_next/）
  /viewer/assets/<檔案>  網頁模型（params.export.web_dir 的 assets/，同舊檢視器）

程式來源：
  ① Flask（路由、jsonify、send_from_directory）、Werkzeug 的開發用伺服器；
     Python 標準函式庫 argparse、datetime、importlib.util、re
  ② 本專題既有模組：webui/app（web_dir_of、host_name、check_host、LOCAL_HOSTS、CSRF_HEADER）、
     runtime/run（read_latest）、runtime/layout（step_dir）、webui/overview、webui/param_help（M10b）、
     webui/rebuild、schedule、versions（M10c-1）、webui/intake、fetching（M11b）、
     webui/progress、failures、quality_map（M11c）
  ③ 自行撰寫（M10a，2026-12-20）；M10b（同日）：排程、結果、資料、參數說明的路由；
     M10c-1（2026-12-22）：建立重建、排程、版本的路由；M11a（2026-12-23）：伺服器時區的標頭；
     M11b（同日）：從錄影建立場景的路由；M11c（同日）：訓練曲線、失敗說明、版本比較、品質地圖的路由
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import math
import re
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gs3d_pipeline.config.loader import list_scenes
from gs3d_pipeline.runtime.errors import Gs3dError, InputError
from gs3d_pipeline.runtime.layout import PIPELINE_ORDER, step_dir
from gs3d_pipeline.runtime.paths import ProjectPaths
from gs3d_pipeline.runtime.run import read_latest
from gs3d_pipeline.webui import failures as FL
from gs3d_pipeline.webui import fetching as FT
from gs3d_pipeline.webui import intake as IN
from gs3d_pipeline.webui import overview as OV
from gs3d_pipeline.webui import param_help as PH
from gs3d_pipeline.webui import progress as PG
from gs3d_pipeline.webui import quality_map as QM
from gs3d_pipeline.webui import rebuild as RB
from gs3d_pipeline.webui import showcase as SH
from gs3d_pipeline.webui import versions as VS
from gs3d_pipeline.webui.app import CSRF_HEADER, LOCAL_HOSTS, check_host, host_name, web_dir_of
from gs3d_pipeline.webui.jobs import JobError, check_scene
from gs3d_pipeline.webui.phrases import step_text
from gs3d_pipeline.webui.readers import FILE_SUFFIXES, NotFound, json_safe, read_json_safe
from gs3d_pipeline.webui.schedule import Scheduler

if TYPE_CHECKING:
    from flask import Flask
    from flask.typing import ResponseReturnValue

DEFAULT_PORT = 8091
OFFSET_HEADER = "X-Gs3d-Utc-Offset"
APP_DIR = Path(__file__).resolve().with_name("app_next")
VIEWER_DIR = "web_next"                          # 相對於專案根目錄
SCENE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
COVER_SUFFIXES = (".jpg", ".jpeg", ".png")


def cover_path(paths: ProjectPaths, scene: str) -> Path | None:
    """封面用的實拍影像：preprocess latest 的第一台相機、檔名排序後正中間那一張；沒有時 None。"""
    if not SCENE_RE.match(scene):
        return None
    sdir = step_dir(paths.runs_dir, "preprocess", scene)
    latest = read_latest(sdir) if sdir.is_dir() else None
    if not latest:
        return None
    images = sdir / latest / "images"
    if not images.is_dir():
        return None
    folders = [*sorted(p for p in images.iterdir() if p.is_dir()), images]
    for d in folders:
        files = sorted(p for p in d.iterdir() if p.suffix.lower() in COVER_SUFFIXES)
        if files:
            return files[len(files) // 2]
    return None


def scene_cards(paths: ProjectPaths, assets: Path) -> list[dict[str, Any]]:
    """首頁的場景卡片：assets/ 裡 .json 與對應的 .splat 都在的場景，新的在前。"""
    out: list[dict[str, Any]] = []
    for f in sorted(assets.glob("*.json")) if assets.is_dir() else []:
        cfg = read_json_safe(f)
        if not isinstance(cfg, dict) or not SCENE_RE.match(f.stem) or "splat" not in cfg:
            continue                                         # 例：<scene>_walkable.json
        if not (assets / str(cfg["splat"])).is_file():
            continue
        out.append({
            "scene": f.stem,
            "type": "room" if cfg.get("type") == "room" else "object",
            "description": cfg.get("description") or "",
            "n_gaussians": cfg.get("n_gaussians"),
            "size_mb": cfg.get("size_mb"),
            "created": cfg.get("created"),
            "export_run": cfg.get("export_run"),                 # 檢視器的探索紀錄依版本分開
            "has_cover": cover_path(paths, f.stem) is not None,
        })
    return sorted(out, key=lambda s: str(s["created"] or ""), reverse=True)


def create_preview_app(paths: ProjectPaths, web_root: Path | None = None, viewer_dir: Path | None = None,
                       scheduler: Scheduler | None = None) -> Flask:
    """scheduler 省略時唯讀（只有 GET）；給的時候加上會改動東西的 POST 路由（不在這裡啟動背景執行緒）。"""
    from flask import Flask, Response, abort, jsonify, request, send_from_directory

    app = Flask(__name__, static_folder=None)
    assets = (web_root if web_root is not None else web_dir_of(paths)) / "assets"
    viewer = viewer_dir if viewer_dir is not None else paths.in_root(VIEWER_DIR)

    @app.errorhandler(NotFound)
    def not_found(e: NotFound) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 404

    @app.errorhandler(Gs3dError)
    def failed(e: Gs3dError) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 500

    @app.errorhandler(JobError)
    def rejected(e: JobError) -> ResponseReturnValue:
        return jsonify({"error": str(e)}), 400

    @app.before_request
    def only_local() -> ResponseReturnValue | None:
        """Host 要是本機名稱（防止其他網站以 DNS 指向本機讀取內容）；POST 另外要是 JSON、帶自訂標頭。"""
        if host_name(request.host) not in LOCAL_HOSTS:
            return jsonify({"error": "只能從 localhost 連線"}), 403
        if request.method == "POST" and (request.headers.get(CSRF_HEADER) != "1" or not request.is_json):
            return jsonify({"error": f"拒絕：送出要是 JSON、帶 {CSRF_HEADER}: 1"}), 403
        return None

    @app.after_request
    def server_clock(response: Response) -> Response:
        """紀錄裡的時間沒有時區：告訴網頁伺服器和 UTC 差幾秒，由瀏覽器換算（app_next/dom.js 的 when）。"""
        offset = datetime.now().astimezone().utcoffset()
        if request.path.startswith("/api/") and offset is not None:
            response.headers[OFFSET_HEADER] = str(int(offset.total_seconds()))
        return response

    @app.get("/")
    def home() -> ResponseReturnValue:
        return send_from_directory(APP_DIR, "index.html")

    @app.get("/app/<path:name>")
    def app_file(name: str) -> ResponseReturnValue:
        return send_from_directory(APP_DIR, name)

    @app.get("/api/next/scenes")
    def scenes() -> ResponseReturnValue:
        return jsonify(json_safe({"scenes": scene_cards(paths, assets)}))

    @app.get("/api/next/queue")
    def queue() -> ResponseReturnValue:
        now = datetime.now()
        q = OV.queue_view(paths, now)
        PG.add_finish(paths, q, scheduler.jobs() if scheduler is not None and q["running"] else [], now)
        q["system"] = PG.hide_other_users(q["system"])
        q["pipeline"] = [step_text(s).title for s in PIPELINE_ORDER]
        return jsonify(json_safe({**q, "schedule": scheduler.view() if scheduler is not None else None}))

    @app.get("/api/next/results")
    def result_scenes() -> ResponseReturnValue:
        titles = OV.scene_titles(paths)
        return jsonify({"scenes": [{"scene": s, "title": titles.get(s, s)} for s in OV.result_scenes(paths)]})

    @app.get("/api/next/results/<scene>")
    def results(scene: str) -> ResponseReturnValue:
        return jsonify(json_safe({**OV.results_view(paths, scene), "shots": len(SH.shots(paths, scene))}))

    @app.get("/api/next/showcase")
    def showcase() -> ResponseReturnValue:
        return jsonify(json_safe(SH.showcase_view(paths)))

    @app.get("/api/next/story/<scene>")
    def story(scene: str) -> ResponseReturnValue:
        return jsonify(json_safe(SH.story_view(paths, scene)))

    @app.get("/shot/<scene>/<int:index>/<kind>.jpg")
    def shot(scene: str, index: int, kind: str) -> ResponseReturnValue:
        """比較用的影像。重新訓練後同一個網址會換內容，所以只讓瀏覽器暫存 5 分鐘。"""
        if not SCENE_RE.match(scene):
            raise NotFound(f"沒有這個場景：{scene}")
        out = Response(SH.shot_jpeg(paths, scene, index, kind), mimetype="image/jpeg")
        out.cache_control.max_age = 300
        return out

    @app.get("/api/next/data")
    def data() -> ResponseReturnValue:
        return jsonify(json_safe(OV.data_view(paths)))

    @app.get("/api/next/params")
    def params() -> ResponseReturnValue:
        return jsonify(json_safe(PH.help_payload(paths)))

    @app.get("/files/<path:rel>")
    def files(rel: str) -> ResponseReturnValue:
        """檢查圖與縮圖總覽；可以讀的檔案類型同 gs3d serve（readers.FILE_SUFFIXES）。"""
        if Path(rel).suffix.lower() not in FILE_SUFFIXES:
            raise NotFound(f"不提供這種檔案：{rel}")
        return send_from_directory(paths.workspace, rel)

    @app.get("/cover/<scene>")
    def cover(scene: str) -> ResponseReturnValue:
        p = cover_path(paths, scene)
        if p is None:
            abort(404)
        return send_from_directory(p.parent, p.name, max_age=3600)

    @app.get("/viewer/")
    def viewer_index() -> ResponseReturnValue:
        return send_from_directory(viewer, "index.html")

    @app.get("/viewer/assets/<path:name>")
    def viewer_assets(name: str) -> ResponseReturnValue:
        return send_from_directory(assets, name)

    @app.get("/viewer/<path:name>")
    def viewer_file(name: str) -> ResponseReturnValue:
        return send_from_directory(viewer, name)

    # ---------------------------------------------------------------- 建立重建、版本（M10c-1）
    def known_scene(scene: str) -> str:
        """有結果或有設定檔的場景；其他 404（路徑只由這裡通過的名稱組成）。"""
        if not SCENE_RE.match(scene) or scene not in {*OV.result_scenes(paths), *list_scenes(paths)}:
            raise NotFound(f"沒有這個場景：{scene}")
        return scene

    @app.get("/api/next/rebuild")
    def rebuild_scenes() -> ResponseReturnValue:
        return jsonify({"scenes": RB.rebuildable_scenes(paths), "enabled": scheduler is not None})

    @app.get("/api/next/rebuild/<scene>")
    def rebuild_form(scene: str) -> ResponseReturnValue:
        return jsonify(json_safe(RB.form_view(paths, known_scene(scene))))

    @app.get("/api/next/versions/<scene>")
    def versions(scene: str) -> ResponseReturnValue:
        jobs = scheduler.jobs() if scheduler is not None else []
        return jsonify(json_safe({"versions": VS.list_versions(paths, assets, known_scene(scene), jobs),
                                  "enabled": scheduler is not None}))

    @app.get("/version/<scene>/<run>/")
    def version_index(scene: str, run: str) -> ResponseReturnValue:
        VS.export_dir(paths, known_scene(scene), run)
        return send_from_directory(viewer, "index.html")

    @app.get("/version/<scene>/<run>/assets/<path:name>")
    def version_assets(scene: str, run: str, name: str) -> ResponseReturnValue:
        return send_from_directory(VS.export_dir(paths, known_scene(scene), run) / "site" / "assets", name)

    @app.get("/version/<scene>/<run>/<path:name>")
    def version_file(scene: str, run: str, name: str) -> ResponseReturnValue:
        return send_from_directory(viewer, name)

    # ---------------------------------------------------------------- 看懂訓練與結果（M11c）
    @app.get("/api/next/training/<scene>/<run>")
    def training(scene: str, run: str) -> ResponseReturnValue:
        return jsonify(json_safe(PG.training_view(paths, known_scene(scene), run)))

    @app.get("/api/next/failure/<scene>/<step>/<run>")
    def failure(scene: str, step: str, run: str) -> ResponseReturnValue:
        return jsonify(json_safe({**FL.explain_run(paths, known_scene(scene), step, run),
                                  "enabled": scheduler is not None}))

    @app.get("/api/next/failure/<job>")
    def job_failure(job: str) -> ResponseReturnValue:
        found = [j for j in scheduler.jobs() if j["job"] == job] if scheduler is not None else []
        if not found:
            raise NotFound(f"沒有這個工作：{job}")
        return jsonify(json_safe({**FL.explain_job(paths, found[0]), "enabled": True}))

    def version_pair(scene: str, a: str, b: str) -> tuple[tuple[SH.Shot, SH.Shot], ...]:
        jobs = scheduler.jobs() if scheduler is not None else []
        chains = []
        for run in (a, b):
            VS.export_dir(paths, known_scene(scene), run)
            chains.append(VS.version_chain(paths, scene, run, VS.recorded_runs(jobs, scene, run)))
        return SH.pair_shots(paths, scene, chains[0], chains[1])

    @app.get("/api/next/compare/<scene>/<a>/<b>")
    def compare(scene: str, a: str, b: str) -> ResponseReturnValue:
        jobs = scheduler.jobs() if scheduler is not None else []
        rows = {v["run"]: v for v in VS.list_versions(paths, assets, known_scene(scene), jobs)}
        if a not in rows or b not in rows:
            raise NotFound("沒有這個版本，或它沒有完成匯出")
        return jsonify(json_safe({"scene": scene, "title": OV.scene_titles(paths).get(scene, scene),
                                  "a": rows[a], "b": rows[b], "shots": len(version_pair(scene, a, b))}))

    @app.get("/pair/<scene>/<a>/<b>/<int:index>/<kind>.jpg")
    def pair(scene: str, a: str, b: str, index: int, kind: str) -> ResponseReturnValue:
        out = Response(SH.pair_jpeg(version_pair(scene, a, b), index, kind), mimetype="image/jpeg")
        out.cache_control.max_age = 3600                 # 版本不會再改變
        return out

    maps = QM.MapRunner(paths)

    @app.get("/api/next/quality/<scene>/<run>")
    def quality(scene: str, run: str) -> ResponseReturnValue:
        VS.export_dir(paths, known_scene(scene), run)
        return jsonify(json_safe({**QM.map_view(paths, scene, run), "job": maps.state(scene, run),
                                  "enabled": scheduler is not None}))

    # ---------------------------------------------------------------- 從錄影建立場景（M11b）
    checker, fetcher = IN.Checker(paths), FT.Fetcher(paths)

    @app.get("/api/next/recordings")
    def recordings() -> ResponseReturnValue:
        return jsonify(json_safe({**IN.recordings_view(paths, checker), "fetch": fetcher.view(),
                                  "enabled": scheduler is not None}))

    @app.get("/api/next/pi")
    def on_pi() -> ResponseReturnValue:
        return jsonify(json_safe(FT.pi_view(paths)))

    if scheduler is None:
        return app
    sched = scheduler

    def body() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise JobError("內容要是 JSON 物件")
        return data

    @app.post("/api/next/plan")
    def check_plan() -> ResponseReturnValue:
        return jsonify(json_safe(RB.plan_view(paths, RB.make_plan(paths, body()))))

    @app.post("/api/next/schedule")
    def add_job() -> ResponseReturnValue:
        data = body()
        when = data.get("not_before")
        number = isinstance(when, (int, float)) and not isinstance(when, bool) and math.isfinite(when)
        if when is not None and not number:
            raise JobError("開始時間的格式不對")
        job = sched.add(RB.make_plan(paths, data), None if when is None else float(when))
        return jsonify({"job": job["job"]})

    @app.post("/api/next/schedule/pause")
    def pause() -> ResponseReturnValue:
        paused = body().get("paused")
        if not isinstance(paused, bool):
            raise JobError("paused 要是 true / false")
        sched.set_paused(paused)
        return jsonify({"paused": paused})

    @app.post("/api/next/schedule/<job>/<action>")
    def job_action(job: str, action: str) -> ResponseReturnValue:
        if action in ("up", "down"):
            sched.move(job, action == "up")
        elif action == "stop":
            sched.stop_job(job)
        elif action == "retry":
            return jsonify({"job": sched.retry(job, body().get("changes"))["job"]})
        else:
            raise NotFound(f"沒有這個動作：{action}")
        return jsonify({"job": job})

    @app.post("/api/next/versions/<scene>/<run>/adopt")
    def adopt(scene: str, run: str) -> ResponseReturnValue:
        check_scene(paths, scene)
        return jsonify(json_safe(VS.adopt_version(paths, assets, scene, run, sched.jobs())))

    @app.post("/api/next/quality/<scene>/<run>")
    def make_quality(scene: str, run: str) -> ResponseReturnValue:
        maps.start(known_scene(scene), run)
        return jsonify({"ok": True})

    @app.post("/api/next/check")
    def check_recording() -> ResponseReturnValue:
        data = body()
        checker.submit(*IN.check_recording_name(paths, data.get("scene"), data.get("session")))
        return jsonify({"ok": True})

    @app.post("/api/next/fetch")
    def fetch() -> ResponseReturnValue:
        fetcher.start(body())
        return jsonify({"ok": True})

    @app.post("/api/next/scenes")
    def create_scene() -> ResponseReturnValue:
        return jsonify(IN.create_scene(paths, body()))

    return app


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m gs3d_pipeline.webui.preview", description="新網站的預覽（M10）")
    ap.add_argument("--host", default="127.0.0.1", help="只接受本機（預設 127.0.0.1）")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"預設 {DEFAULT_PORT}")
    ap.add_argument("--read-only", action="store_true", help="只能看：不能建立、調整排程，也不會開始排隊中的工作")
    args = ap.parse_args(argv)
    scheduler: Scheduler | None = None
    try:
        check_host(args.host)
        if importlib.util.find_spec("flask") is None:
            raise InputError('找不到 Flask：請在 gs3d 環境執行 pip install -e ".[web]"')
        paths = ProjectPaths.discover()
        if not args.read_only:
            scheduler = Scheduler(paths)
            if not scheduler.lead():
                print("另一個網站正在負責排程：這一個只能看。")
                scheduler = None
        app = create_preview_app(paths, scheduler=scheduler)
    except Gs3dError as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 1
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    print(f"新網站預覽{'' if scheduler else '（唯讀）'}：http://localhost:{args.port}　Ctrl+C 結束")
    print(f"從自己的電腦連線：在 VS Code 的「連接埠」轉送 {args.port}，"
          f"或 ssh -L {args.port}:localhost:{args.port} <帳號>@<伺服器>")
    if scheduler is not None:
        print("排程：排隊中的工作只在網站開著時開始；已經開始的工作不受網站關閉影響。")
        scheduler.start()
    try:
        app.run(host=args.host, port=args.port, debug=False, use_reloader=False, threaded=True)
    finally:
        if scheduler is not None:
            scheduler.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
