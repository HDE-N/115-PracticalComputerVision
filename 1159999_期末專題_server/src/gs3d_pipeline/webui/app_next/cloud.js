// 「掃描」風格的背景，全站共用一個：把 .splat 的高斯畫成點，從標定板（座標原點）往外一圈一圈出現（M11a，PLAN.md 第 5.31 節 J）。
// 特效（可以關閉）：定時往外擴散的掃描波、地面的雷達掃描線、空氣中的微粒、滑鼠附近的點會亮起並讓開、
// 點一下從那個位置發出波紋、鏡頭隨滑鼠輕微移動。畫得太慢時自動降低解析度。
// 只用瀏覽器內建的 WebGL2，不載入其他函式庫。顏色為了在深色背景看得清楚有調亮；正式的 3D 檢視器不受影響。
// 程式來源：
//   ① WebGL2；[引用] .splat 每顆 32 bytes 的格式（位置 float32×3、尺寸 float32×3、RGBA uint8×4、旋轉 uint8×4）：
//      antimatter15/splat，本專題 core/splat 的輸出相同
//   ③ 自行撰寫（2026-12-23）：著色器、掃描動畫、相機移動、互動特效

const BYTES = 32;
const FIRST = 90000;                   // 先載入這麼多顆就開始畫（檔案依重要度排序），其餘隨後補上
const SCAN_S = 4.5;                    // 第一次掃描到最外圈的秒數
const REACH_M = 10;
const FOV = (50 * Math.PI) / 180;
const PULSE_EVERY_S = 8;               // 每隔幾秒一道掃描波
const PULSE_SPEED = 2.6;               // 波往外走的速度（公尺 / 秒）
const FLOOR_RINGS = 6;                 // 「清晰度」算到離標定板幾公尺
const FLOOR_MIN = 200;                 // 一組少於這麼多顆時不列
const DUST = 700;
const SLOW_MS = 30;                    // 平均每格超過這個時間就降低解析度
const RATIOS = [2, 1.4, 1, 0.75];

const POINT_VS = `#version 300 es
layout(location=0) in vec3 pos;
layout(location=1) in float size;
layout(location=2) in vec4 color;
uniform mat4 vp; uniform float scan, focal, cut, shift, aspect, hover, far;
uniform vec2 mouse;
uniform vec4 waves[2];                                            // 中心 x、z、半徑、亮度
out vec3 tint;
void main() {
  float seed = fract(sin(dot(pos.xz, vec2(12.9898, 78.233))) * 43758.5453);
  float gone = scan - length(pos.xz) - seed * 0.7;               // 掃描線過了這一點多遠（公尺）
  float k = clamp(gone / 1.4, 0.0, 1.0);
  float ease = 1.0 - pow(1.0 - k, 3.0);
  float glow = 0.0;
  for (int i = 0; i < 2; i++)
    glow += waves[i].w * (1.0 - smoothstep(0.0, 0.5, abs(length(pos.xz - waves[i].xy) - waves[i].z)));
  vec3 p = pos + vec3(0.0, (1.0 - ease) * (0.6 + seed) + glow * 0.16 * seed, 0.0);
  gl_Position = vp * vec4(p, 1.0);
  gl_Position.x += shift * gl_Position.w;
  float near = 0.0;
  if (gl_Position.w > 0.0) {                                      // 滑鼠附近的點：亮起並往旁邊讓開
    vec2 m = (gl_Position.xy / gl_Position.w - mouse) * vec2(aspect, 1.0);
    float d = length(m);
    near = hover * (1.0 - smoothstep(0.0, 0.26, d));
    gl_Position.xy += m / (d + 0.001) / vec2(aspect, 1.0) * near * near * 0.045 * gl_Position.w;
  }
  gl_PointSize = clamp(size * focal / gl_Position.w * (1.0 + 0.5 * glow), 1.0, 22.0);
  if (gone <= 0.0 || pos.y > cut) gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
  vec3 lit = pow(color.rgb, vec3(0.62)) * 1.18;
  vec3 beam = vec3(0.36, 0.86, 1.0);
  // 「清晰度」那一段：依離標定板的距離上色，靠近是藍、3.5 公尺以外是橘；保留原本的明暗
  vec3 band = mix(beam, vec3(1.0, 0.55, 0.26), smoothstep(0.5, 3.5, length(pos.xz)));
  lit = mix(lit, band * (0.3 + 0.9 * dot(lit, vec3(0.3, 0.6, 0.1))), far * 0.8);
  tint = mix(mix(beam, lit, smoothstep(0.0, 1.0, k)), beam, clamp(glow * 0.7 + near * 0.35, 0.0, 0.85));
}`;
const POINT_FS = `#version 300 es
precision mediump float;
in vec3 tint; out vec4 o;
void main() { vec2 d = gl_PointCoord - 0.5; if (dot(d, d) > 0.25) discard; o = vec4(tint, 1.0); }`;
const LINE_VS = `#version 300 es
layout(location=0) in vec3 pos;
uniform mat4 vp; uniform float shift;
out vec2 ground;
void main() { ground = pos.xz; gl_Position = vp * vec4(pos, 1.0); gl_Position.x += shift * gl_Position.w; }`;
// radar = 1：地面的線，越遠越淡，被旋轉的掃描線照到的地方較亮；0：房間外框，亮度固定
const LINE_FS = `#version 300 es
precision highp float;
uniform vec4 ink; uniform float radar, sweep;
in vec2 ground; out vec4 o;
void main() {
  float behind = fract((sweep - atan(ground.y, ground.x)) / 6.2831853);
  float r = length(ground);
  float a = mix(1.0, (0.22 + 0.95 * pow(1.0 - behind, 5.0)) * (1.0 - smoothstep(5.0, 17.0, r)), radar) * ink.a;
  o = vec4(ink.rgb * a, a);
}`;
const DUST_VS = `#version 300 es
layout(location=0) in vec4 seed;
uniform mat4 vp; uniform float shift, time, px;
out float a;
void main() {
  vec3 p = vec3(seed.x * 11.0, seed.y * 5.0 - 0.5, seed.z * 11.0);
  p += 0.35 * vec3(sin(time * 0.21 + seed.w * 40.0), sin(time * 0.17 + seed.w * 90.0), cos(time * 0.19 + seed.w * 60.0));
  gl_Position = vp * vec4(p, 1.0);
  gl_Position.x += shift * gl_Position.w;
  gl_PointSize = px * (1.0 + 2.4 * seed.w);
  a = 0.18 + 0.42 * (0.5 + 0.5 * sin(time * (0.5 + seed.w) + seed.w * 50.0));
}`;
const DUST_FS = `#version 300 es
precision mediump float;
in float a; out vec4 o;
void main() { float f = a * (1.0 - smoothstep(0.1, 0.5, length(gl_PointCoord - 0.5))); o = vec4(vec3(0.62, 0.9, 1.0) * f, f); }`;

function program(gl, vs, fs, names) {
  const p = gl.createProgram();
  for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || "著色器編譯失敗");
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p) || "著色器連結失敗");
  return { p, at: Object.fromEntries(names.map((n) => [n, gl.getUniformLocation(p, n)])) };
}

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unit = (a) => { const n = Math.hypot(...a) || 1; return a.map((v) => v / n); };

// 相機的三個方向（世界 y 朝上）：x 向右、y 向上、z 向後
function basis(eye, at) {
  const z = unit(sub(eye, at));
  const x = unit(cross([0, 1, 0], z));
  return { x, y: cross(z, x), z };
}

// 投影 × 視角（column-major）
function viewProjection(eye, { x, y, z }, aspect) {
  const near = 0.05;
  const far = 60;
  const f = 1 / Math.tan(FOV / 2);
  const a = (far + near) / (near - far);
  const b = (2 * far * near) / (near - far);
  const t = [-dot(x, eye), -dot(y, eye), -dot(z, eye)];
  const s = f / aspect;
  return new Float32Array([
    s * x[0], f * y[0], a * z[0], -z[0], s * x[1], f * y[1], a * z[1], -z[1],
    s * x[2], f * y[2], a * z[2], -z[2], s * t[0], f * t[1], a * t[2] + b, -t[2]]);
}

export class Cloud {
  // effects：是否開啟特效。場景由 open() 載入，可以隨時換成另一個
  constructor(canvas, effects) {
    this.canvas = canvas;
    this.gl = canvas.getContext("webgl2", { antialias: true, alpha: true });
    if (!this.gl) throw new Error("這個瀏覽器不支援 WebGL2");
    this.still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.effects = effects && !this.still;
    this.room = null;
    this.loading = null;               // 目前的下載；換場景時中止
    this.count = 0;
    this.started = null;
    this.last = 0;
    this.angle = 0.7;
    this.mode = { kind: "orbit", radius: 11.5, height: 8, shift: 0.24 };
    this.now = null;                   // 目前的相機；每一格往目標靠近
    this.ringInk = 0;
    this.boxInk = 0;
    this.farInk = 0;
    this.asleep = false;               // true：這一頁不顯示點雲，停止繪製；鏡頭留在原位
    this.mouse = { x: 0, y: 0, inside: false, hover: 0, px: 0, py: 0 };      // x、y：目前；px、py：平滑後，用來移動鏡頭
    this.ripple = null;                // 點一下發出的波紋：{ x, z, t }
    this.distance = null;              // 滑鼠指到的地板離標定板幾公尺；沒有指到時 null
    this.level = 0;
    this.slow = 0;
    this.setup();
    this.listen();
    requestAnimationFrame((t) => this.tick(t));
  }

  listen() {
    const on = (name, fn) => addEventListener(name, fn, { passive: true });
    on("pointermove", (e) => {
      if (e.pointerType === "touch") return;
      Object.assign(this.mouse, { x: (e.clientX / innerWidth) * 2 - 1, y: 1 - (e.clientY / innerHeight) * 2, inside: true });
    });
    document.documentElement.addEventListener("pointerleave", () => { this.mouse.inside = false; });
    on("pointerdown", (e) => {
      if (!this.effects || this.asleep || !this.now || e.target.closest("a, button, input")) return;
      const hit = this.floorAt((e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2);
      if (hit) this.ripple = { x: hit[0], z: hit[1], t: performance.now() };
    });
  }

  // 畫面上的一點（-1～1）對應的地板位置 [x, z]；沒有指到地板，或在房間外面太遠時 null
  floorAt(nx, ny) {
    const { eye, look, shift } = this.now;
    const { x, y, z } = basis(eye, look);
    const h = Math.tan(FOV / 2);
    const a = (nx - shift * 2) * h * (innerWidth / innerHeight);
    const b = ny * h;
    const dir = [0, 1, 2].map((i) => x[i] * a + y[i] * b - z[i]);
    if (dir[1] > -0.02) return null;
    const t = (this.room.floorY - eye[1]) / dir[1];
    const p = [eye[0] + dir[0] * t, eye[2] + dir[2] * t];
    return Math.hypot(...p) < 9 ? p : null;
  }

  setup() {
    const { gl } = this;
    this.points = program(gl, POINT_VS, POINT_FS,
      ["vp", "scan", "focal", "cut", "shift", "aspect", "hover", "far", "mouse", "waves[0]"]);
    this.lines = program(gl, LINE_VS, LINE_FS, ["vp", "shift", "ink", "radar", "sweep"]);
    this.dust = program(gl, DUST_VS, DUST_FS, ["vp", "shift", "time", "px"]);
    this.dustVAO = this.buffer(Float32Array.from({ length: DUST * 4 }, (_, i) =>
      (i % 4 === 0 || i % 4 === 2 ? Math.random() * 2 - 1 : Math.random())), 4).vao;
  }

  // 地面的圈與房間外框（沒有四角資料的場景只有圈）
  drawLines() {
    const { gl } = this;
    const { corners, floorY, height } = this.room;
    const v = [];
    const y = floorY + 0.02;
    for (let r = 1; r <= 16; r += 1) {             // 離標定板 1–16 公尺的圈；5 公尺以外畫成虛線
      const n = r <= 5 ? 128 : 240;
      for (let i = 0; i < n; i += 1) {
        if (r > 5 && (i + r * 7) % 6 > 3) continue;
        for (const k of [i, i + 1]) {
          const a = (k / n) * Math.PI * 2;
          v.push(Math.cos(a) * r, y, Math.sin(a) * r);
        }
      }
    }
    for (let i = 0; i < 72; i += 1) {              // 每 5 度一個刻度，每 30 度長一點
      const a = (i / 72) * Math.PI * 2;
      const [from, to] = i % 6 ? [7.85, 8.15] : [7.5, 9.5];
      v.push(Math.cos(a) * from, y, Math.sin(a) * from, Math.cos(a) * to, y, Math.sin(a) * to);
    }
    this.ringVerts = v.length / 3;
    corners.forEach((p, i) => {                    // 房間外框：地板、天花板、四個角
      const q = corners[(i + 1) % corners.length];
      const top = floorY + height;
      v.push(p[0], floorY, p[1], q[0], floorY, q[1], p[0], top, p[1], q[0], top, q[1], p[0], floorY, p[1], p[0], top, p[1]);
    });
    this.boxVerts = v.length / 3 - this.ringVerts;
    if (this.outline) {                            // 換場景：釋放上一個場景的
      gl.deleteVertexArray(this.outline.vao);
      gl.deleteBuffer(this.outline.vbo);
    }
    this.outline = this.buffer(new Float32Array(v), 3);
  }

  buffer(values, size) {
    const { gl } = this;
    const vao = gl.createVertexArray();
    const vbo = gl.createBuffer();
    gl.bindVertexArray(vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, values, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, size, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);
    return { vao, vbo };
  }

  // 換場景。room：url（.splat）、count（要畫幾顆）、scale（放大幾倍來畫）、corners（地板四角 [x, z] 或 null）、floorY、height、
  // eye（眼睛離地板的高度）；長度都是實際的公尺。分兩次載入：前段先畫，其餘補上。全部載入後傳回地板上高斯的大小（見 floorDetail）
  async open(room) {
    this.loading?.abort();
    this.loading = new AbortController();
    const { signal } = this.loading;
    const { gl } = this;
    const { scale, url, count: total } = room;
    this.room = { ...room, floorY: room.floorY * scale, height: room.height * scale,
      corners: (room.corners || []).map((p) => p.map((x) => x * scale)) };
    this.roof = room.corners ? this.room.floorY + this.room.height - 0.7 : 99;    // 俯視時不畫天花板；桌面場景沒有天花板
    Object.assign(this, { count: 0, started: null, ripple: null, distance: null, floor: [] });
    if (this.vao) {
      gl.deleteVertexArray(this.vao);
      gl.deleteBuffer(this.vbo);
    }
    this.drawLines();
    const get = async (from, to) => {
      const r = await fetch(url, { signal, headers: { Range: `bytes=${from * BYTES}-${to * BYTES - 1}` } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return { whole: r.status === 200, buffer: await r.arrayBuffer() };
    };
    this.vao = gl.createVertexArray();
    this.vbo = gl.createBuffer();
    gl.bindVertexArray(this.vao);
    gl.bindBuffer(gl.ARRAY_BUFFER, this.vbo);
    gl.bufferData(gl.ARRAY_BUFFER, total * 20, gl.STATIC_DRAW);      // 位置 12、尺寸 4、顏色 4
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 20, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 1, gl.FLOAT, false, 20, 12);
    gl.enableVertexAttribArray(2);
    gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, 20, 16);
    gl.bindVertexArray(null);
    const first = await get(0, Math.min(FIRST, total));
    signal.throwIfAborted();
    this.append(first.buffer, total);
    if (!first.whole && total > FIRST) {
      const rest = await get(FIRST, total);
      signal.throwIfAborted();
      this.append(rest.buffer, total);
    }
    return this.floorDetail();
  }

  // 地板上下 5 公分內、不透明度 > 0.5 的高斯：最長軸的中位數（公釐），依離標定板的水平距離每公尺一組；太少的不列
  floorDetail() {
    return this.floor.map((sizes, i) => ({ from: i, to: i + 1, n: sizes.length,
      mm: sizes.sort((a, b) => a - b)[Math.floor(sizes.length / 2)] * 1000 })).filter((r) => r.n >= FLOOR_MIN);
  }

  append(buffer, total) {
    const { scale } = this.room;
    const floorY = this.room.floorY / scale;
    const n = Math.min(Math.floor(buffer.byteLength / BYTES), total);
    const src = new DataView(buffer);
    const out = new ArrayBuffer(n * 20);
    const dst = new DataView(out);
    let used = 0;
    for (let i = 0; i < n; i += 1) {
      const a = i * BYTES;
      if (src.getUint8(a + 27) < 100) continue;                      // 幾乎透明的不畫
      const b = used * 20;
      const p = [0, 4, 8].map((k) => src.getFloat32(a + k, true));
      p.forEach((x, k) => dst.setFloat32(b + k * 4, x * scale, true));
      const s = [12, 16, 20].map((k) => src.getFloat32(a + k, true)).sort((x, y) => x - y);
      if (src.getUint8(a + 27) > 127 && Math.abs(p[1] - floorY) < 0.05) {
        const ring = Math.floor(Math.hypot(p[0], p[2]));
        if (ring < FLOOR_RINGS) (this.floor[ring] ??= []).push(s[2]);
      }
      dst.setFloat32(b + 12, Math.min(Math.max(s[1] * scale * 2.2, 0.008), 0.09), true);  // 用中間那一軸，避免細長的變成大圓點
      dst.setUint32(b + 16, src.getUint32(a + 24, true), true);
      used += 1;
    }
    const { gl } = this;
    gl.bindBuffer(gl.ARRAY_BUFFER, this.vbo);
    gl.bufferSubData(gl.ARRAY_BUFFER, this.count * 20, new Uint8Array(out, 0, used * 20));
    this.count += used;
  }

  overview(shift) {
    this.mode = { kind: "orbit", radius: 11.5, height: 8, shift };
  }

  measure(shift) {
    this.mode = { kind: "orbit", radius: 7, height: 13, shift, box: 1 };
  }

  // 從上方看，點雲依離標定板的距離上色，保留地面的圈
  detail(shift) {
    this.mode = { kind: "orbit", radius: 4, height: 13, shift, far: 1 };
  }

  setEffects(on) {
    this.effects = on && !this.still;
    this.ripple = null;
  }

  visit(place) {
    const { floorY, scale, eye } = this.room;
    const [x, z] = place.position;
    this.mode = { kind: "stand", eye: [x * scale, floorY + eye * scale, z * scale], look: place.look_at.map((v) => v * scale), shift: 0 };
  }

  // 鏡頭隨滑鼠移動：俯視時稍微繞著房間轉，站在現場時稍微轉頭
  target() {
    const m = this.mode;
    const { px, py } = this.mouse;
    if (m.kind === "stand") {
      const { x } = basis(m.eye, m.look);
      return { eye: m.eye, look: m.look.map((v, i) => v + x[i] * px * 0.5 + (i === 1 ? py * 0.25 : 0)) };
    }
    const a = this.angle - px * 0.16;
    return { eye: [Math.cos(a) * m.radius, m.height + py * 0.9, Math.sin(a) * m.radius], look: [0, 0.1, 0.2] };
  }

  // 連續 45 格的平均時間太長時，降一級解析度
  watchSpeed(ms) {
    this.slow = this.slow * 0.95 + ms * 0.05;
    this.frames = (this.frames || 0) + 1;
    if (this.frames > 45 && this.slow > SLOW_MS && this.level < RATIOS.length - 1) {
      this.level += 1;
      this.frames = 0;
      this.slow = 0;
    }
  }

  tick(t) {
    this.frame = requestAnimationFrame((x) => this.tick(x));
    const ms = t - this.last;
    this.last = t;
    if (!this.count || document.hidden || this.asleep || ms > 500) return;      // ms 太長：剛從背景分頁回來，這一格不算
    const { gl, canvas, mouse } = this;
    const dt = Math.min(ms / 1000, 0.1);
    this.watchSpeed(ms);
    this.started ??= t;
    const age = (t - this.started) / 1000;
    if (!this.still && this.mode.kind === "orbit") this.angle += dt * 0.06;
    const soft = 1 - Math.exp(-dt * 5);
    const live = this.effects && mouse.inside;
    mouse.px += ((live ? mouse.x : 0) - mouse.px) * soft;
    mouse.py += ((live ? mouse.y : 0) - mouse.py) * soft;
    mouse.hover += ((live ? 1 : 0) - mouse.hover) * soft;

    const goal = { ...this.target(), shift: innerWidth > 900 ? this.mode.shift : 0 };
    if (!this.now || this.still) this.now = { ...goal, eye: [...goal.eye], look: [...goal.look] };
    const k = 1 - Math.exp(-dt * 2.4);
    for (const key of ["eye", "look"]) this.now[key] = this.now[key].map((v, i) => v + (goal[key][i] - v) * k);
    this.now.shift += (goal.shift - this.now.shift) * k;
    // 天花板：站在現場、而且眼睛已經低於天花板才畫，否則會擋住俯視的畫面
    this.now.cut = this.mode.kind === "stand" && this.now.eye[1] < this.roof + 0.5 ? 99 : this.roof;
    this.ringInk += ((this.mode.kind === "orbit" ? (this.mode.box ? 0.35 : 1) : 0) - this.ringInk) * k;
    this.boxInk += ((this.mode.box ? 1 : 0) - this.boxInk) * k;
    this.farInk += ((this.mode.far ? 1 : 0) - this.farInk) * k;
    const hit = mouse.inside ? this.floorAt(mouse.x, mouse.y) : null;
    this.distance = hit ? Math.hypot(...hit) / this.room.scale : null;

    const ratio = Math.min(devicePixelRatio || 1, RATIOS[this.level]);
    const w = Math.round(canvas.clientWidth * ratio);
    const h = Math.round(canvas.clientHeight * ratio);
    if (!w || !h) return;
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const vp = viewProjection(this.now.eye, basis(this.now.eye, this.now.look), w / h);
    const shift = this.now.shift * 2;

    // ---- 點雲
    let at = this.points.at;
    gl.enable(gl.DEPTH_TEST);
    gl.disable(gl.BLEND);
    gl.useProgram(this.points.p);
    gl.uniformMatrix4fv(at.vp, false, vp);
    gl.uniform1f(at.scan, this.still ? 99 : (age / SCAN_S) * REACH_M);
    gl.uniform1f(at.focal, h / (2 * Math.tan(FOV / 2)));
    gl.uniform1f(at.cut, this.now.cut);
    gl.uniform1f(at.shift, shift);
    gl.uniform1f(at.aspect, w / h);
    gl.uniform1f(at.hover, mouse.hover);
    gl.uniform1f(at.far, this.farInk);
    gl.uniform2f(at.mouse, mouse.x, mouse.y);
    gl.uniform4fv(at["waves[0]"], this.waves(t, age));
    gl.bindVertexArray(this.vao);
    gl.drawArrays(gl.POINTS, 0, this.count);

    // ---- 地面的圈與房間外框、微粒（半透明，不寫深度；微粒會被點雲擋住）
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    gl.depthMask(false);
    if (this.effects) {
      at = this.dust.at;
      gl.useProgram(this.dust.p);
      gl.uniformMatrix4fv(at.vp, false, vp);
      gl.uniform1f(at.shift, shift);
      gl.uniform1f(at.time, age);
      gl.uniform1f(at.px, 1.7 * ratio);
      gl.bindVertexArray(this.dustVAO);
      gl.drawArrays(gl.POINTS, 0, DUST);
    }
    at = this.lines.at;
    gl.useProgram(this.lines.p);
    gl.uniformMatrix4fv(at.vp, false, vp);
    gl.uniform1f(at.shift, shift);
    gl.uniform1f(at.sweep, this.effects ? (age * 0.75) % (Math.PI * 2) : 0.9);
    gl.bindVertexArray(this.outline.vao);
    if (this.ringInk > 0.01) {
      gl.uniform1f(at.radar, 1);
      gl.uniform4f(at.ink, 0.36, 0.86, 1, this.ringInk);
      gl.drawArrays(gl.LINES, 0, this.ringVerts);
    }
    gl.disable(gl.DEPTH_TEST);                     // 外框要蓋在點雲上面，才看得到整個房間
    if (this.boxInk > 0.01) {
      gl.uniform1f(at.radar, 0);
      gl.uniform4f(at.ink, 1, 0.55, 0.26, this.boxInk);
      gl.drawArrays(gl.LINES, this.ringVerts, this.boxVerts);
    }
    gl.depthMask(true);
    gl.bindVertexArray(null);
  }

  // 兩道波：從標定板定時發出的，和點一下發出的；越遠越淡
  waves(t, age) {
    const out = new Float32Array(8);
    if (!this.effects) return out;
    const since = age - SCAN_S - 1.5;
    if (since > 0) {
      const r = (since % PULSE_EVERY_S) * PULSE_SPEED;
      out.set([0, 0, r, Math.max(0, 1 - r / 9)], 0);
    }
    if (this.ripple) {
      const r = ((t - this.ripple.t) / 1000) * 4.2;
      if (r > 7) this.ripple = null;
      else out.set([this.ripple.x, this.ripple.z, Math.max(r, 0), 1.2 * (1 - r / 7)], 4);
    }
    return out;
  }
}
