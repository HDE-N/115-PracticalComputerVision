// 小地圖與大地圖（M10a）：俯視圖、未探索區域變暗、地點圖釘、目前位置與方向、點擊傳送。
// 世界座標 (x, z) → 地圖：x 向右、z 向下；小地圖再轉 yaw，讓前方永遠朝上。
//
// 程式來源：
//   ① 瀏覽器 Canvas 2D、Pointer Events
//   ② 本專題既有：舊檢視器 web/index.html（M7e）小地圖的座標方向
//   ③ 自行撰寫（2026-12-20）

const PIN_R = 12;                // 圖釘半徑（CSS px）
const PLAYER = "#ff8c42";       // 目前位置、去過的地點（同 viewer.css 的 --player）
const NEW = "#5cdbff";          // 沒去過的地點（同 --accent）

function makeCanvas(w, h) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
}

/** 讓畫布的像素數跟上顯示大小；回傳 [寬, 高, 像素比]（寬高是 CSS px）。 */
function fit(cv) {
  const d = Math.min(2, window.devicePixelRatio || 1);
  const w = cv.clientWidth, h = cv.clientHeight;
  const pw = Math.max(1, Math.round(w * d)), ph = Math.max(1, Math.round(h * d));
  if (cv.width !== pw || cv.height !== ph) { cv.width = pw; cv.height = ph; }
  return [w, h, d];
}

export class WorldMap {
  /** ring：離標定板的距離圈，每圈幾公尺。 */
  constructor(ext, places, explored, ring) {
    this.ext = ext;
    this.ring = ring;
    this.places = places;
    this.explored = explored;
    this.base = null;
    this.fog = makeCanvas(explored.nx, explored.nz);
    this.fogVersion = -1;
    this.showFog = true;
    this.span = Math.max(ext[2] - ext[0], ext[3] - ext[1]);
  }

  /** 俯視圖算好之前（或算不出來）先用可走範圍的簡單底圖。 */
  setGridBase(grid) {
    const c = makeCanvas(grid ? grid.nx : 1, grid ? grid.nz : 1);
    const ctx = c.getContext("2d");
    if (!grid) { ctx.fillStyle = "#4a4a4f"; ctx.fillRect(0, 0, 1, 1); this.base = c; return; }
    const img = ctx.createImageData(grid.nx, grid.nz);
    for (let i = 0; i < grid.nz; i++) {
      for (let j = 0; j < grid.nx; j++) {
        const k = 4 * (i * grid.nx + j), v = grid.rows[i].charCodeAt(j) === 49 ? 150 : 62;
        img.data[k] = v; img.data[k + 1] = v; img.data[k + 2] = v + 5; img.data[k + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    this.base = c;
  }

  setImage(width, height, rgba) {
    const c = makeCanvas(width, height);
    c.getContext("2d").putImageData(new ImageData(rgba, width, height), 0, 0);
    this.base = c;
  }

  updateFog() {
    const e = this.explored;
    if (this.fogVersion === e.version) return;
    this.fogVersion = e.version;
    const ctx = this.fog.getContext("2d");
    const img = ctx.createImageData(e.nx, e.nz);
    for (let k = 0; k < e.seen.length; k++) img.data[4 * k + 3] = e.seen[k] ? 0 : 150;   // 黑色，未探索的地方半透明
    ctx.putImageData(img, 0, 0);
  }

  toScreen(v, w, h, x, z) {
    const dx = (x - v.cx) * v.scale, dz = (z - v.cz) * v.scale, c = Math.cos(v.rot), s = Math.sin(v.rot);
    return [w / 2 + dx * c - dz * s, h / 2 + dx * s + dz * c];
  }

  toWorld(v, w, h, sx, sy) {
    const dx = (sx - w / 2) / v.scale, dy = (sy - h / 2) / v.scale, c = Math.cos(v.rot), s = Math.sin(v.rot);
    return [v.cx + dx * c + dy * s, v.cz - dx * s + dy * c];
  }

  /** v = {cx, cz, scale（CSS px / 公尺）, rot}；me = {x, z, yaw}。 */
  draw(cv, v, me, labels) {
    const [w, h, d] = fit(cv);
    if (!w || !h) return;
    const ctx = cv.getContext("2d"), e = this.ext;
    ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.fillStyle = "#0b1017";
    ctx.fillRect(0, 0, w, h);
    ctx.save();
    ctx.translate(w / 2, h / 2);
    ctx.rotate(v.rot);
    ctx.scale(v.scale, v.scale);
    ctx.translate(-v.cx, -v.cz);
    ctx.imageSmoothingEnabled = true;
    if (this.base) ctx.drawImage(this.base, e[0], e[1], e[2] - e[0], e[3] - e[1]);
    if (this.showFog) {
      this.updateFog();
      ctx.drawImage(this.fog, e[0], e[1], e[2] - e[0], e[3] - e[1]);
    }
    ctx.restore();

    // 離標定板（座標原點）的距離圈；大地圖在每圈上方標出距離
    const [ox, oy] = this.toScreen(v, w, h, 0, 0);
    const n = Math.min(12, Math.ceil(Math.hypot(Math.max(-e[0], e[2]), Math.max(-e[1], e[3])) / this.ring));
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(92, 219, 255, 0.34)";
    for (let i = 1; i <= n; i++) {
      ctx.beginPath();
      ctx.arc(ox, oy, i * this.ring * v.scale, 0, 2 * Math.PI);
      ctx.stroke();
    }
    if (labels) {
      ctx.font = "600 13px system-ui, sans-serif";
      ctx.fillStyle = "rgba(92, 219, 255, 0.9)";
      for (let i = 1; i <= n; i++) {
        ctx.fillText(this.ring < 1 ? `${Math.round(100 * i * this.ring)} cm` : `${i * this.ring} m`, ox, oy - i * this.ring * v.scale - 9);
      }
    }

    // 目前位置：方向的光錐 + 圓點
    const [px, py] = this.toScreen(v, w, h, me.x, me.z);
    const a = v.rot - me.yaw;                            // 前方在畫面上的方向（0 = 朝上，順時針為正）
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(a);
    const L = 46, half = 0.5;
    const grad = ctx.createRadialGradient(0, 0, 4, 0, 0, L);
    grad.addColorStop(0, "rgba(255, 140, 66, 0.7)");
    grad.addColorStop(1, "rgba(255, 140, 66, 0)");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.arc(0, 0, L, -Math.PI / 2 - half, -Math.PI / 2 + half);
    ctx.closePath();
    ctx.fill();
    ctx.restore();

    // 地點圖釘
    this.places.forEach((p, i) => {
      const [x, y] = this.toScreen(v, w, h, p.at[0], p.at[2]);
      if (x < -20 || y < -20 || x > w + 20 || y > h + 20) return;
      const seen = this.explored.places.has(p.name), r = labels ? PIN_R : PIN_R - 2;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, 2 * Math.PI);
      ctx.fillStyle = seen ? PLAYER : NEW;
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = "rgba(0, 0, 0, 0.55)";
      ctx.stroke();
      ctx.fillStyle = "#1d1d1f";
      ctx.font = `600 ${labels ? 12 : 11}px system-ui, sans-serif`;
      ctx.fillText(String(i + 1), x, y + 0.5);
      if (labels) {
        ctx.font = "500 13px system-ui, 'Noto Sans TC', sans-serif";
        ctx.lineWidth = 4;
        ctx.strokeStyle = "rgba(0, 0, 0, 0.75)";
        ctx.strokeText(p.name, x, y + r + 12);
        ctx.fillStyle = "#ffffff";
        ctx.fillText(p.name, x, y + r + 12);
      }
    });

    ctx.beginPath();
    ctx.arc(px, py, 7, 0, 2 * Math.PI);
    ctx.fillStyle = PLAYER;
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "#ffffff";
    ctx.stroke();
  }

  /** 點到的地點編號；沒有時 −1。 */
  placeAt(v, w, h, sx, sy) {
    let best = -1, bd = (PIN_R + 5) ** 2;
    this.places.forEach((p, i) => {
      const [x, y] = this.toScreen(v, w, h, p.at[0], p.at[2]);
      const d = (x - sx) ** 2 + (y - sy) ** 2;
      if (d < bd) { bd = d; best = i; }
    });
    return best;
  }
}

/** 小地圖：viewOf() 給目前的視角；onPick(x, z)、onPlace(i)。 */
export class MiniMap {
  constructor(cv, map, viewOf, { onPick, onPlace }) {
    this.cv = cv; this.map = map; this.viewOf = viewOf;
    cv.addEventListener("click", (e) => {
      const r = cv.getBoundingClientRect();
      const x = e.clientX - r.left, y = e.clientY - r.top;
      const v = viewOf(r.width);
      const i = map.placeAt(v, r.width, r.height, x, y);
      if (i >= 0) onPlace(i);
      else onPick(...map.toWorld(v, r.width, r.height, x, y));
    });
  }

  draw(me) { this.map.draw(this.cv, this.viewOf(this.cv.clientWidth), me, false); }
}

/** 大地圖：滾輪 / 雙指縮放、拖曳平移、點擊傳送。 */
export class BigMap {
  constructor(cv, map, margin, { onPick, onPlace }) {
    this.cv = cv; this.map = map; this.margin = margin;
    this.v = null;
    this.ptr = new Map();
    let moved = false;
    const local = (e) => {
      const r = cv.getBoundingClientRect();
      return [e.clientX - r.left, e.clientY - r.top];
    };
    cv.addEventListener("pointerdown", (e) => {
      if (!this.v || (e.pointerType === "mouse" && e.button !== 0)) return;
      cv.setPointerCapture(e.pointerId);
      this.ptr.set(e.pointerId, local(e));
      if (this.ptr.size === 1) moved = false;
      this.down = local(e);
    });
    cv.addEventListener("pointermove", (e) => {
      const old = this.ptr.get(e.pointerId);
      if (!old || !this.v) return;
      const now = local(e);
      if (this.ptr.size === 1) {
        if (!moved && Math.hypot(now[0] - this.down[0], now[1] - this.down[1]) < 6) return;
        moved = true;
        this.v.cx -= (now[0] - old[0]) / this.v.scale;
        this.v.cz -= (now[1] - old[1]) / this.v.scale;
      } else {
        moved = true;
        const other = [...this.ptr.entries()].find(([id]) => id !== e.pointerId)[1];
        const d0 = Math.hypot(old[0] - other[0], old[1] - other[1]);
        const d1 = Math.hypot(now[0] - other[0], now[1] - other[1]);
        if (d0 > 1) this.zoom(d1 / d0, (now[0] + other[0]) / 2, (now[1] + other[1]) / 2);
      }
      this.ptr.set(e.pointerId, now);
    });
    const up = (e, cancel) => {
      if (!this.ptr.delete(e.pointerId) || cancel || moved || this.ptr.size || !this.v) return;
      const [x, y] = local(e), w = cv.clientWidth, h = cv.clientHeight;
      const i = map.placeAt(this.v, w, h, x, y);
      if (i >= 0) onPlace(i);
      else onPick(...map.toWorld(this.v, w, h, x, y));
    };
    cv.addEventListener("pointerup", (e) => up(e, false));
    cv.addEventListener("pointercancel", (e) => up(e, true));
    cv.addEventListener("wheel", (e) => {
      e.preventDefault();
      if (this.v) this.zoom(Math.exp(-e.deltaY * 0.0015), ...local(e));
    }, { passive: false });
  }

  /** 打開時：整個範圍放進畫面。 */
  open() {
    const e = this.map.ext, w = this.cv.clientWidth || 600, h = this.cv.clientHeight || 400, k = 1 + 2 * this.margin;
    this.ptr.clear();
    this.min = 0.92 * Math.min(w / ((e[2] - e[0]) * k), h / ((e[3] - e[1]) * k));
    this.v = { cx: (e[0] + e[2]) / 2, cz: (e[1] + e[3]) / 2, scale: this.min, rot: 0 };
  }

  zoom(f, sx, sy) {
    const w = this.cv.clientWidth, h = this.cv.clientHeight, v = this.v;
    const [x, z] = this.map.toWorld(v, w, h, sx, sy);
    v.scale = Math.min(this.min * 12, Math.max(this.min * 0.8, v.scale * f));
    const [x2, z2] = this.map.toWorld(v, w, h, sx, sy);
    v.cx += x - x2;                                      // 游標底下的位置不動
    v.cz += z - z2;
  }

  draw(me) { if (this.v) this.map.draw(this.cv, this.v, me, true); }
}
