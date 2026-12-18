"""B0397 即時預覽（手動對焦用，PLAN.md 第 9.2 節）：網頁看 4 合 1 或單顆相機的即時畫面與每格的清晰度。

執行（Pi；picamera2 只裝在系統 Python，不在 conda 環境 rig）：
    conda deactivate
    cd 1159999_期末專題_pi
    python3 -m tools.b0397_preview                 # 筆電開 http://<Pi IP>:8001，Ctrl+C 結束

- 畫面：4 合 1（2×2：0 左上、1 右上、2 左下、3 右下）或單顆 RX0–RX3（切換 HAT 模式，相機會重新啟動約 1 秒）。
- 放大：以某一格的中心裁切成 1:1 像素（ScalerCrop），看細節對焦。
- 每格的清晰度（中央一半區域的 Laplacian 變異數，越大越清楚）、最高值、亮度、過曝比例；曝光、增益、Lux、溫度、電壓。
- 只允許一個串流連線：新的連線接手，舊的在下一張就結束（同 pi_rig）。
- 結束時 HAT 改回 4 合 1。HAT 要 4 個座都接相機才會輸出影像（Arducam 疑難排解；2026-12-18 實測）。

程式來源：
  ① picamera2（Picamera2、JpegEncoder、FileOutput、post_callback、make_array；串流輸出的寫法參考 picamera2 範例
     mjpeg_server.py 的 StreamingOutput，BSD 2-Clause）、Python 標準函式庫 http.server；i2c-tools 的 i2cset；
     Arducam CamArray 文件（模式切換）
  ② pi_rig.system（run_cmd、get_throttled、decode_throttled、read_temp_c）；
     單一串流規則與 multipart 格式同 pi_rig.stream
  ③ 自行撰寫：Previewer（切換畫面、放大、統計執行緒）、網頁

P4（2026-12-18 Pi 實測後修改）：
  - 第一次執行時，4056×3040 10-bit 一啟動就逾時，picamera2 不會自己重新啟動，程式卡住。
  - 改成啟動後 3 秒沒有影格就重新啟動，最多 3 次（lib.start_with_retry）。
  - 畫面與 metadata 改在 post_callback 取得，不再呼叫會等待影格的 capture_metadata / capture_request。
  - 預設改成 12-bit、8 fps（rpicam-hello 實測：8 fps 時各模式都沒有逾時）。
  - 放大的基準改用 camera_controls["ScalerCrop"] 的最大值（bench 實測：影格 metadata 的 ScalerCrop 可能是置中的一塊）。
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from pi_rig.system import decode_throttled, get_throttled, read_temp_c, run_cmd
from tools import b0397_lib as lib

BOUNDARY = "frame"


class FrameBuffer(io.BufferedIOBase):
    """JpegEncoder 每編好一張就呼叫 write：保留最新一張，通知等待中的串流。"""

    def __init__(self) -> None:
        super().__init__()
        self.frame: bytes | None = None
        self.seq = 0
        self.condition = threading.Condition()

    def writable(self) -> bool:
        return True

    def write(self, buf: Any) -> int:  # type: ignore[override]
        with self.condition:
            self.frame = bytes(buf)
            self.seq += 1
            self.condition.notify_all()
        return len(buf)


class Previewer:
    def __init__(self, args: argparse.Namespace) -> None:
        try:  # picamera2 只在 Pi 的系統 Python 有；放在這裡，伺服器的單元測試才能匯入本模組
            from picamera2 import Picamera2
            from picamera2.encoders import JpegEncoder
            from picamera2.outputs import FileOutput
        except ImportError as e:
            raise SystemExit("找不到 picamera2：請先 conda deactivate，用系統的 python3 執行") from e
        self._JpegEncoder, self._FileOutput = JpegEncoder, FileOutput
        self.args = args
        self.size = lib.parse_size(args.size)
        self.lock = threading.RLock()
        self.stop_evt = threading.Event()
        self.buf = FrameBuffer()
        self.view: str = "all"
        self.zoom: int | None = None
        self.full_crop: lib.Rect | None = None
        self.running = False
        self.peaks: dict[int, float] = {}
        self.state: dict[str, Any] = {}
        self.error = ""
        self.stream_seq = 0
        self.retries = 0
        # post_callback 收到影格時更新（不在其他執行緒呼叫會等待影格的函式，HAT 逾時時才不會卡住）
        self.first_frame = threading.Event()
        self.latest_md: dict[str, Any] = {}
        self.latest_arr: Any = None
        self._last_grab = 0.0
        self.picam2 = Picamera2()
        controls = {"FrameDurationLimits": (lib.frame_duration_us(args.fps),) * 2} if args.fps else {}
        self.config = self.picam2.create_video_configuration(
            main={"size": self.size, "format": "YUV420"},
            sensor={"output_size": lib.parse_size(args.sensor), "bit_depth": args.bit_depth},
            buffer_count=4, controls=controls)
        self.picam2.configure(self.config)
        self.picam2.post_callback = self._on_request

    # ---------------------------------------------------------------- 相機
    def _on_request(self, req: Any) -> None:
        """每張影格（相機執行緒）：記下 metadata；每 stats_every 秒複製一次畫面給統計執行緒。"""
        self.latest_md = req.get_metadata()
        self.first_frame.set()
        now = time.monotonic()
        if now - self._last_grab >= self.args.stats_every:
            self._last_grab = now
            try:
                self.latest_arr = req.make_array("main")
            except Exception as e:  # 不影響串流，顯示在網頁
                self.error = f"取畫面失敗 {type(e).__name__}: {e}"

    def _set_hat(self, view: str) -> None:
        code, out = run_cmd(lib.i2cset_args(lib.hat_mode_value(view), self.args.i2c_bus))
        if code != 0:
            raise RuntimeError(f"i2cset 失敗：{out}")

    def _start(self) -> None:
        def start() -> None:
            self.picam2.start_recording(self._JpegEncoder(q=self.args.quality), self._FileOutput(self.buf))

        if self.full_crop is None:
            # 整張感光元件的 ScalerCrop；放大 / 取消放大都以它為準。
            # [引用] picamera2 手冊：camera_controls["ScalerCrop"] = (最小, 最大, 預設)。
            # 不用影格 metadata：輸出長寬比和感光元件不同時，預設是置中的一塊（bench 2026-12-18 實測）。
            crop = self.picam2.camera_controls.get("ScalerCrop")
            self.full_crop = tuple(int(v) for v in crop[1]) if crop else None  # type: ignore[assignment]
        self.latest_arr = None
        self.retries = lib.start_with_retry(start, self.picam2.stop_recording, self.first_frame)
        self.running = True

    def _stop(self) -> None:
        if self.running:
            self.running = False
            self.picam2.stop_recording()

    def start(self) -> None:
        with self.lock:
            self._set_hat(self.args.view)
            self.view = self.args.view
            self._start()
        threading.Thread(target=self._stats_loop, name="stats", daemon=True).start()

    def close(self) -> None:
        self.stop_evt.set()
        with self.lock:
            try:
                self._stop()
            finally:
                try:
                    self._set_hat("all")
                finally:
                    self.picam2.close()

    def set_view(self, view: str) -> None:
        lib.hat_mode_value(view)            # 先檢查
        with self.lock:
            self._stop()
            self._set_hat(view)
            self.view, self.zoom, self.peaks = view, None, {}
            self._start()
            if self.full_crop:
                self.picam2.set_controls({"ScalerCrop": self.full_crop})

    def set_zoom(self, tile: int | None) -> None:
        with self.lock:
            if self.full_crop is None:
                raise RuntimeError("讀不到 ScalerCrop，無法放大")
            if tile is None:
                crop = self.full_crop
            else:
                layout = "quad" if self.view == "all" else "single"
                if not 0 <= tile < len(lib.tile_rects(1, 1, layout)):
                    raise ValueError(f"沒有第 {tile} 格")
                crop = lib.zoom_crop(self.full_crop, self.size, layout, tile)
            self.picam2.set_controls({"ScalerCrop": crop})
            self.zoom, self.peaks = tile, {}

    def reset_peaks(self) -> None:
        with self.lock:
            self.peaks = {}

    # ---------------------------------------------------------------- 統計
    def _stats_loop(self) -> None:
        last_t, last_seq = time.monotonic(), self.buf.seq
        while not self.stop_evt.wait(self.args.stats_every):
            try:
                with self.lock:
                    arr, md = self.latest_arr, self.latest_md
                    if not self.running or arr is None:
                        continue
                    layout = "quad" if self.view == "all" and self.zoom is None else "single"
                    w, h = self.size
                    tiles = lib.tile_stats(lib.y_plane(arr, w, h), lib.tile_rects(w, h, layout))
                    for i, t in enumerate(tiles):
                        self.peaks[i] = max(self.peaks.get(i, 0.0), t["sharpness"])
                        t["peak"] = self.peaks[i]
                    now, seq = time.monotonic(), self.buf.seq
                    fps = (seq - last_seq) / (now - last_t) if now > last_t else None
                    last_t, last_seq = now, seq
                    thr = get_throttled()
                    self.state = {
                        "view": self.view, "zoom": self.zoom, "layout": layout, "tiles": tiles,
                        "stream_fps": round(fps, 1) if fps is not None else None, "retries": self.retries,
                        "exposure_us": md.get("ExposureTime"), "gain": round(md.get("AnalogueGain", 0.0), 2),
                        "lux": round(md.get("Lux", 0.0), 1), "colour_temp": md.get("ColourTemperature"),
                        "temp_c": read_temp_c(), "throttled": None if thr is None else hex(thr),
                        "throttled_text": decode_throttled(thr), "time": time.strftime("%H:%M:%S")}
                    self.error = ""
            except Exception as e:  # 統計失敗不影響串流，顯示在網頁
                self.error = f"{type(e).__name__}: {e}"

    def claim_stream(self) -> int:
        with self.lock:
            self.stream_seq += 1
            return self.stream_seq


# ---------------------------------------------------------------- 網頁
PAGE = """<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><title>B0397 預覽</title>
<style>
body{font-family:sans-serif;margin:8px;background:#222;color:#eee}
button{margin:2px;padding:6px 10px}button.on{background:#4a4;color:#fff}
#wrap{position:relative;display:inline-block;max-width:100%}
#img{max-width:100%;max-height:78vh;display:block}
.lab{position:absolute;background:rgba(0,0,0,.6);padding:2px 6px;font-size:14px}
table{border-collapse:collapse;margin-top:6px}td,th{border:1px solid #555;padding:3px 8px;text-align:right}
.bar{display:inline-block;height:10px;background:#4a4;vertical-align:middle}
#err{color:#f66}
</style></head><body>
<div>畫面：<span id="views"></span>　放大（1:1）：<span id="zooms"></span>
<button onclick="post('/api/reset_peak',{})">清除最高值</button></div>
<div id="wrap"><img id="img" src="/stream.mjpg"><div id="labs"></div></div>
<div id="info"></div><div id="err"></div>
<table id="tbl"></table>
<p>對焦：轉鏡頭時看「清晰度」，數值越大越清楚；轉過最高值後往回轉到最高值附近停住。建議先「放大」該格再轉。<br>
4 合 1 的格子位置：0 左上、1 右上、2 左下、3 右下（對應哪個 RX 座請用單顆畫面確認）。</p>
<script>
let st={};
async function post(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify(b)});const j=await r.json();if(!j.ok)alert(j.error);}
function btns(){
 const v=document.getElementById('views');v.innerHTML='';
 [['all','4 合 1'],['0','RX0'],['1','RX1'],['2','RX2'],['3','RX3']].forEach(([k,t])=>{
  const b=document.createElement('button');b.textContent=t;if(st.view===k)b.className='on';
  b.onclick=()=>post('/api/view',{view:k});v.appendChild(b);});
 const z=document.getElementById('zooms');z.innerHTML='';
 const opts=[[null,'不放大']].concat(st.view==='all'
  ?[[0,'第 0 格'],[1,'第 1 格'],[2,'第 2 格'],[3,'第 3 格']]:[[0,'中央']]);
 opts.forEach(([k,t])=>{const b=document.createElement('button');b.textContent=t;if(st.zoom===k)b.className='on';
  b.onclick=()=>post('/api/zoom',{tile:k});z.appendChild(b);});
 const L=document.getElementById('labs');L.innerHTML='';
 if(st.layout==='quad'){[[0,'2%','2%'],[1,'52%','2%'],[2,'2%','52%'],[3,'52%','52%']].forEach(([i,x,y])=>{
  const d=document.createElement('div');d.className='lab';d.style.left=x;d.style.top=y;d.textContent=i;
  L.appendChild(d);});}
}
async function tick(){
 try{const r=await fetch('/api/state');const j=await r.json();st=j.state||{};
  document.getElementById('err').textContent=j.error||'';
  document.getElementById('info').textContent=st.time?
   `${st.time}　串流 ${st.stream_fps} fps（啟動重試 ${st.retries}）　曝光 ${st.exposure_us} µs　`+
   `增益 ${st.gain}　Lux ${st.lux}　色溫 ${st.colour_temp} K　溫度 ${st.temp_c} °C　電壓旗標 ${st.throttled} `+
   `${(st.throttled_text||[]).join('、')}`:'等待中…';
  const t=document.getElementById('tbl');
  let h='<tr><th>格</th><th>清晰度</th><th>最高</th><th></th><th>亮度</th><th>過曝 %</th></tr>';
  (st.tiles||[]).forEach((x,i)=>{const p=x.peak>0?Math.min(100,100*x.sharpness/x.peak):0;
   h+=`<tr><td>${i}</td><td>${x.sharpness}</td><td>${x.peak}</td><td style="width:160px;text-align:left">`+
   `<span class="bar" style="width:${p*1.5}px"></span> ${p.toFixed(0)}%</td><td>${x.brightness}</td>`+
   `<td>${x.saturated_pct}</td></tr>`;});
  t.innerHTML=h;btns();
 }catch(e){document.getElementById('err').textContent='連線中斷：'+e;}
 setTimeout(tick,500);}
tick();
</script></body></html>
"""


def make_handler(app: Previewer) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "b0397-preview"

        def log_message(self, fmt: str, *a: Any) -> None:  # 不印每個請求
            pass

        def _json(self, obj: dict[str, Any], status: int = 200) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == "/":
                data = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif self.path == "/api/state":
                self._json({"ok": True, "state": app.state, "error": app.error})
            elif self.path.startswith("/stream.mjpg"):
                self._stream()
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

        def _stream(self) -> None:
            mine = app.claim_stream()
            self.send_response(200)
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
            self.end_headers()
            last = -1
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):   # 用戶端關閉
                while app.stream_seq == mine and not app.stop_evt.is_set():
                    with app.buf.condition:
                        app.buf.condition.wait_for(lambda seen=last: app.buf.seq != seen, timeout=1.0)
                        frame, last = app.buf.frame, app.buf.seq
                    if frame is None:
                        continue
                    # [引用] MJPEG over HTTP：multipart/x-mixed-replace，每個部分是一張 JPEG
                    #        （同 pi_rig.stream.mjpeg_part）
                    self.wfile.write(f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                                     f"Content-Length: {len(frame)}\r\n\r\n".encode() + frame + b"\r\n")

        def do_POST(self) -> None:
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/api/view":
                    app.set_view(str(body.get("view")))
                elif self.path == "/api/zoom":
                    tile = body.get("tile")
                    app.set_zoom(None if tile is None else int(tile))
                elif self.path == "/api/reset_peak":
                    app.reset_peaks()
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
                    return
                self._json({"ok": True})
            except Exception as e:
                self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 400)

    return Handler


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="B0397 即時預覽（手動對焦用）")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8001, help="網頁埠（pi_rig 用 8000）")
    p.add_argument("--size", default="1440x1080", help="串流大小（4:3）")
    p.add_argument("--sensor", default="4056x3040", help="感光元件模式（4 合 1 時 = 合成畫面大小）")
    p.add_argument("--bit-depth", type=int, default=12, choices=[8, 10, 12])
    p.add_argument("--fps", type=float, default=8.0,
                   help="影格速率（Pi 實測：fps 高時 HAT 啟動容易逾時；對焦用 8 就夠）；0 = 不限制")
    p.add_argument("--quality", type=int, default=80, help="串流 JPEG 品質")
    p.add_argument("--view", default="all", choices=list(lib.HAT_MODES), help="啟動時的畫面")
    p.add_argument("--stats-every", type=float, default=0.5, help="清晰度統計的間隔（秒）")
    p.add_argument("--i2c-bus", type=int, default=lib.I2C_BUS)
    return p


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    app = Previewer(args)
    app.start()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(app))
    server.daemon_threads = True
    print(f"B0397 預覽：http://<Pi IP>:{args.port}（Ctrl+C 結束）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.close()
        print("已結束，HAT 改回 4 合 1", flush=True)


if __name__ == "__main__":
    main()
