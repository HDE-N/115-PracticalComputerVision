// 場景的空間資訊（M10a）：可走範圍與擋牆、地點、已探索範圍。不碰畫面，只算座標。
// 座標同 align：公尺、Y 朝上；地圖的 x 向右、z 向下。yaw = 0 看向 −z。
//
// 程式來源：
//   ② 本專題既有：舊檢視器 web/index.html（M7e）的 walkable、nearestWalkable、tryMove；
//      格子的換算同 core/room.py 的 cells_of（rows[i][j]：z 第 i 列、x 第 j 行，"1" = 可走）
//   ③ 自行撰寫（2026-12-20）：物品場景的活動範圍、自動地點、已探索範圍與存檔

export const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const PITCH_MAX = 85 * Math.PI / 180;

/** 從 (x, y, z) 看向 at 的 [yaw, pitch]。 */
export function lookFrom(x, y, z, at) {
  const dx = at[0] - x, dy = at[1] - y, dz = at[2] - z;
  const yaw = Math.hypot(dx, dz) < 1e-6 ? 0 : Math.atan2(-dx, -dz);
  return [yaw, clamp(Math.atan2(dy, Math.hypot(dx, dz)), -PITCH_MAX, PITCH_MAX)];
}

/** 教室：可走範圍（walkable.json）；沒有時只限制在裁切框內。 */
export class WalkWorld {
  constructor(grid, crop) {
    this.grid = grid && { x0: grid.origin_xz[0], z0: grid.origin_xz[1], cell: grid.cell_m, nx: grid.nx, nz: grid.nz,
                          rows: grid.rows };
    this.crop = crop || null;                          // [[x_min, z_min], [x_max, z_max]]
  }

  /** 地圖範圍 [x0, z0, x1, z1]；都沒有時 null。 */
  get ext() {
    const g = this.grid, c = this.crop;
    if (g) return [g.x0, g.z0, g.x0 + g.nx * g.cell, g.z0 + g.nz * g.cell];
    return c ? [c[0][0], c[0][1], c[1][0], c[1][1]] : null;
  }

  walkable(x, z) {
    const g = this.grid, c = this.crop;
    if (g) {
      const i = Math.floor((z - g.z0) / g.cell), j = Math.floor((x - g.x0) / g.cell);
      return i >= 0 && i < g.nz && j >= 0 && j < g.nx && g.rows[i].charCodeAt(j) === 49;   // "1"
    }
    return !c || (x >= c[0][0] && x <= c[1][0] && z >= c[0][1] && z <= c[1][1]);
  }

  nearest(x, z) {
    if (this.walkable(x, z)) return [x, z];
    const g = this.grid, c = this.crop;
    if (!g) return [clamp(x, c[0][0], c[1][0]), clamp(z, c[0][1], c[1][1])];
    let best = [x, z], bd = Infinity;                  // export 保證至少 1 格可走
    for (let i = 0; i < g.nz; i++) {
      for (let j = 0; j < g.nx; j++) {
        if (g.rows[i].charCodeAt(j) !== 49) continue;
        const cx = g.x0 + (j + 0.5) * g.cell, cz = g.z0 + (i + 0.5) * g.cell;
        const d = (cx - x) ** 2 + (cz - z) ** 2;
        if (d < bd) { bd = d; best = [cx, cz]; }
      }
    }
    return best;
  }

  /** 移動：拆成不超過半格的小步；整步不能走時分別試只走 x、只走 z（沿牆滑動）。 */
  move(pos, dx, dz) {
    const step = this.grid ? this.grid.cell / 2 : 0.05;
    const n = Math.max(1, Math.ceil(Math.hypot(dx, dz) / step));
    const sx = dx / n, sz = dz / n;
    for (let k = 0; k < n; k++) {
      if (this.walkable(pos.x + sx, pos.z + sz)) { pos.x += sx; pos.z += sz; }
      else if (sx !== 0 && this.walkable(pos.x + sx, pos.z)) pos.x += sx;
      else if (sz !== 0 && this.walkable(pos.x, pos.z + sz)) pos.z += sz;
      else break;
    }
  }
}

/** 物品場景：飛行，限制在物品範圍附近的方框內。ext 是物品的範圍，top 是最高點。 */
export class FlyWorld {
  constructor(ext, top, start) {
    this.ext = ext;
    this.side = Math.max(ext[2] - ext[0], ext[3] - ext[1]);
    const m = this.side * 0.8;
    this.box = {
      x0: Math.min(ext[0] - m, start[0]), x1: Math.max(ext[2] + m, start[0]),
      z0: Math.min(ext[1] - m, start[2]), z1: Math.max(ext[3] + m, start[2]),
      y0: Math.min(0.02, start[1]), y1: Math.max(top + this.side * 1.2, start[1]),
    };
  }

  move(pos, dx, dy, dz) {
    const b = this.box;
    pos.x = clamp(pos.x + dx, b.x0, b.x1);
    pos.y = clamp(pos.y + dy, b.y0, b.y1);
    pos.z = clamp(pos.z + dz, b.z0, b.z1);
  }
}

/** 教室的地點：場景檔的 viewer.tour；沒有時只有「起點」。 */
export function roomPlaces(cfg, eyeY) {
  const tour = Array.isArray(cfg.tour) ? cfg.tour : [];
  if (!tour.length) return [{ name: "起點", at: [cfg.position[0], eyeY, cfg.position[2]], look: cfg.look_at }];
  return tour.map((p, i) => ({ name: p.name || `地點 ${i + 1}`, at: [p.position[0], eyeY, p.position[1]], look: p.look_at }));
}

/** 物品場景的地點：起點、四個方向、俯視（由物品範圍自動算）。 */
export function objectPlaces(cfg, world) {
  const e = world.ext, s = world.side;
  const c = [(e[0] + e[2]) / 2, 0, (e[1] + e[3]) / 2];
  const h = s * 0.45, d = s * 0.85;
  const out = [
    { name: "起點", at: cfg.position, look: cfg.look_at },
    { name: "正面", at: [c[0], h, c[2] + d], look: c },
    { name: "右側", at: [c[0] + d, h, c[2]], look: c },
    { name: "背面", at: [c[0], h, c[2] - d], look: c },
    { name: "左側", at: [c[0] - d, h, c[2]], look: c },
    { name: "俯視", at: [c[0], s * 1.15, c[2] + s * 0.05], look: c },
  ];
  for (const p of out) {                               // 限制在可飛的範圍內（俯視的高度可能超過）
    const q = { x: p.at[0], y: p.at[1], z: p.at[2] };
    world.move(q, 0, 0, 0);
    p.at = [q.x, q.y, q.z];
  }
  return out;
}

/** 已探索範圍：格子 + 到過的地點，存在瀏覽器（localStorage；不能用時只留在這次）。 */
export class Explored {
  /** inside(x, z)：這個位置算不算在目標範圍內（探索度的分母）。 */
  constructor(key, ext, cell, inside) {
    this.key = key;
    this.x0 = ext[0]; this.z0 = ext[1]; this.cell = cell;
    this.nx = Math.max(1, Math.round((ext[2] - ext[0]) / cell));
    this.nz = Math.max(1, Math.round((ext[3] - ext[1]) / cell));
    this.target = new Uint8Array(this.nx * this.nz);
    this.total = 0;
    for (let i = 0; i < this.nz; i++) {
      for (let j = 0; j < this.nx; j++) {
        if (inside(this.x0 + (j + 0.5) * cell, this.z0 + (i + 0.5) * cell)) {
          this.target[i * this.nx + j] = 1;
          this.total++;
        }
      }
    }
    this.seen = new Uint8Array(this.nx * this.nz);
    this.places = new Set();
    this.count = 0;
    this.version = 0;                                  // 每次有新的格子加 1（地圖據此決定要不要重畫）
    this.dirty = false;
    this.load();
  }

  mark(x, z, r) {
    const { nx, nz, cell } = this;
    const cj = (x - this.x0) / cell - 0.5, ci = (z - this.z0) / cell - 0.5, rc = r / cell;
    const i0 = Math.max(0, Math.ceil(ci - rc)), i1 = Math.min(nz - 1, Math.floor(ci + rc));
    const j0 = Math.max(0, Math.ceil(cj - rc)), j1 = Math.min(nx - 1, Math.floor(cj + rc));
    let added = false;
    for (let i = i0; i <= i1; i++) {
      for (let j = j0; j <= j1; j++) {
        const k = i * nx + j;
        if (this.seen[k] || (i - ci) ** 2 + (j - cj) ** 2 > rc * rc) continue;
        this.seen[k] = 1;
        this.count += this.target[k];
        added = true;
      }
    }
    if (added) { this.version++; this.dirty = true; }
    return added;
  }

  /** 第一次到達時回傳 true。 */
  visit(name) {
    if (this.places.has(name)) return false;
    this.places.add(name);
    this.dirty = true;
    return true;
  }

  get ratio() { return this.total ? this.count / this.total : 0; }

  reset() {
    this.seen.fill(0);
    this.places.clear();
    this.count = 0;
    this.version++;
    this.dirty = true;
    this.save();
  }

  save() {
    if (!this.dirty) return;
    this.dirty = false;
    const bytes = new Uint8Array(Math.ceil(this.seen.length / 8));
    for (let k = 0; k < this.seen.length; k++) if (this.seen[k]) bytes[k >> 3] |= 1 << (k & 7);
    let s = "";
    for (const b of bytes) s += String.fromCharCode(b);
    try {
      localStorage.setItem(this.key, JSON.stringify({ nx: this.nx, nz: this.nz, seen: btoa(s), places: [...this.places],
        ratio: this.ratio }));                         // ratio：首頁的場景卡片顯示探索度（M10e）
    } catch { /* 無痕模式或空間不足：不存 */ }
  }

  load() {
    try {
      const d = JSON.parse(localStorage.getItem(this.key) || "null");
      if (!d || d.nx !== this.nx || d.nz !== this.nz) return;
      const s = atob(d.seen);
      for (let k = 0; k < this.seen.length; k++) {
        if ((s.charCodeAt(k >> 3) >> (k & 7)) & 1) { this.seen[k] = 1; this.count += this.target[k]; }
      }
      for (const p of d.places || []) this.places.add(p);
      this.version++;
    } catch { /* 讀不到就從頭開始 */ }
  }
}
