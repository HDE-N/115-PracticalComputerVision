// 俯視圖（M10a）：由 .splat 的高斯位置、大小、顏色算出從上往下看的彩色地圖。在背景執行緒（module worker）執行。
// 收到 {buf, ext, yMin, yCut, floaterAlpha}；回傳 {ok, width, height, rgba, ext, top} 或 {ok: false, error}。
//
// 程式來源：
//   ① 方法：3DGS 的投影與由後往前疊色（Kerbl et al. 2023, 3D Gaussian Splatting）——
//      這裡是正上方的平行投影，所以投影後的協方差 = Σ 的 x、z 部分；不透明度以 exp(−q/2) 衰減
//   ② 本專題既有：core/splat.py 的 .splat 格式（每顆 32 位元組：位置 3 × f32、尺度 3 × f32、RGBA、四元數 wxyz 各 1 位元組）
//   ③ 自行撰寫（2026-12-20）

const ROW = 32;
const LONG_SIDE = 1024;          // 地圖長邊的像素數
const R_MAX = 96;               // 單顆高斯在地圖上的最大半徑（px）
const Q_MAX = 6.25;              // 畫到 2.5 σ
const LUT_N = 256;
const LUT = Float32Array.from({ length: LUT_N + 1 }, (_, i) => Math.exp(-0.5 * Q_MAX * i / LUT_N));

/** 物品場景沒有範圍：取不透明高斯 x、z 的 1–99 百分位（遠處的殘影不算），各邊外擴 15%。 */
function autoExt(f, u, n, yMin) {
  const xs = [], zs = [];
  const step = Math.max(1, Math.floor(n / 200000));
  for (let i = 0; i < n; i += step) {
    if (u[i * ROW + 27] < 128 || f[i * 8 + 1] < yMin) continue;
    xs.push(f[i * 8]);
    zs.push(f[i * 8 + 2]);
  }
  if (xs.length < 100) throw new Error("不透明的高斯太少，算不出範圍");
  const range = (a) => {
    const s = Float32Array.from(a).sort();
    const lo = s[Math.floor(0.01 * (s.length - 1))], hi = s[Math.ceil(0.99 * (s.length - 1))];
    const pad = 0.15 * (hi - lo);
    return [lo - pad, hi + pad];
  };
  const [x0, x1] = range(xs), [z0, z1] = range(zs);
  return [x0, z0, x1, z1];
}

function render({ buf, ext: given, yMin, yCut, floaterAlpha }) {
  const n = Math.floor(buf.byteLength / ROW);
  const f = new Float32Array(buf), u = new Uint8Array(buf);
  const ext = given || autoExt(f, u, n, yMin);
  const ppm = LONG_SIDE / Math.max(ext[2] - ext[0], ext[3] - ext[1]);
  const W = Math.max(1, Math.round((ext[2] - ext[0]) * ppm)), H = Math.max(1, Math.round((ext[3] - ext[1]) * ppm));

  // ---- 選出要畫的高斯，依高度由低到高（計數排序，2048 級）
  const pick = new Uint32Array(n);
  let m = 0, yHi = -Infinity;
  for (let i = 0; i < n; i++) {
    const x = f[i * 8], y = f[i * 8 + 1], z = f[i * 8 + 2];
    if (y < yMin || y > yCut || u[i * ROW + 27] < floaterAlpha) continue;
    if (x < ext[0] || x > ext[2] || z < ext[1] || z > ext[3]) continue;
    pick[m++] = i;
    if (y > yHi) yHi = y;
  }
  if (!m) throw new Error("範圍內沒有高斯");
  const B = 2048, bs = (B - 1) / Math.max(1e-6, yHi - yMin);
  const start = new Uint32Array(B + 1);
  const bin = (i) => Math.floor((f[i * 8 + 1] - yMin) * bs);
  for (let k = 0; k < m; k++) start[bin(pick[k]) + 1]++;
  for (let b = 0; b < B; b++) start[b + 1] += start[b];
  // 最高點：不透明高斯高度的 99.5 百分位（零星的點不算）
  let top = yHi;
  for (let b = 0; b < B; b++) if (start[b + 1] >= 0.995 * m) { top = yMin + (b + 1) / bs; break; }
  const order = new Uint32Array(m);
  const at = start.slice();
  for (let k = 0; k < m; k++) order[at[bin(pick[k])]++] = pick[k];

  // ---- 由低到高疊色
  const C = new Float32Array(W * H * 3), A = new Float32Array(W * H);
  for (let k = 0; k < m; k++) {
    const i = order[k], o = i * 8, p = i * ROW;
    let qw = (u[p + 28] - 128) / 128, qx = (u[p + 29] - 128) / 128, qy = (u[p + 30] - 128) / 128, qz = (u[p + 31] - 128) / 128;
    const ql = Math.hypot(qw, qx, qy, qz) || 1;
    qw /= ql; qx /= ql; qy /= ql; qz /= ql;
    const s0 = f[o + 3] * ppm, s1 = f[o + 4] * ppm, s2 = f[o + 5] * ppm;
    // 旋轉矩陣的 x 列與 z 列，各乘上三軸尺度
    const a0 = (1 - 2 * (qy * qy + qz * qz)) * s0, a1 = 2 * (qx * qy - qw * qz) * s1, a2 = 2 * (qx * qz + qw * qy) * s2;
    const b0 = 2 * (qx * qz - qw * qy) * s0, b1 = 2 * (qy * qz + qw * qx) * s1, b2 = (1 - 2 * (qx * qx + qy * qy)) * s2;
    let sxx = a0 * a0 + a1 * a1 + a2 * a2, szz = b0 * b0 + b1 * b1 + b2 * b2, sxz = a0 * b0 + a1 * b1 + a2 * b2;
    // 小於 1 像素的：放大 0.2 px² 才不會漏掉，不透明度依面積比例降低（否則小顆高斯會變成雜點）
    const area0 = Math.max(0, sxx * szz - sxz * sxz);
    sxx += 0.2; szz += 0.2;
    const shrink = Math.sqrt(area0 / (sxx * szz - sxz * sxz));
    const big = 2.5 * Math.sqrt(Math.max(sxx, szz));
    if (big > R_MAX) {                                   // 特別大的：等比例縮到上限，避免畫出方形的邊
      const s = (R_MAX / big) ** 2;
      sxx *= s; szz *= s; sxz *= s;
    }
    const det = sxx * szz - sxz * sxz;
    if (!(det > 1e-9)) continue;
    const ia = szz / det, ib = -sxz / det, ic = sxx / det;
    const rx = 2.5 * Math.sqrt(sxx), rz = 2.5 * Math.sqrt(szz);
    const cx = (f[o] - ext[0]) * ppm - 0.5, cz = (f[o + 2] - ext[1]) * ppm - 0.5;
    const alpha = u[p + 27] / 255 * shrink, r = u[p + 24], g = u[p + 25], b = u[p + 26];
    const j0 = Math.max(0, Math.ceil(cx - rx)), j1 = Math.min(W - 1, Math.floor(cx + rx));
    const i0 = Math.max(0, Math.ceil(cz - rz)), i1 = Math.min(H - 1, Math.floor(cz + rz));
    for (let y = i0; y <= i1; y++) {
      const dz = y - cz;
      for (let x = j0; x <= j1; x++) {
        const dx = x - cx;
        const q = ia * dx * dx + 2 * ib * dx * dz + ic * dz * dz;
        if (q >= Q_MAX) continue;
        const w = alpha * LUT[(q * LUT_N / Q_MAX) | 0];
        const t = y * W + x, v = 1 - w;
        C[t * 3] = C[t * 3] * v + r * w;
        C[t * 3 + 1] = C[t * 3 + 1] * v + g * w;
        C[t * 3 + 2] = C[t * 3 + 2] * v + b * w;
        A[t] = A[t] * v + w;
      }
    }
  }

  // ---- 偏暗時調亮（亮度的 95 百分位調到 210，最多 1.8 倍），輸出 RGBA
  const hist = new Uint32Array(256);
  let cnt = 0;
  for (let t = 0; t < W * H; t++) {
    if (A[t] < 0.5) continue;
    hist[Math.min(255, (0.299 * C[t * 3] + 0.587 * C[t * 3 + 1] + 0.114 * C[t * 3 + 2]) / A[t]) | 0]++;
    cnt++;
  }
  let p95 = 255;
  for (let v = 0, acc = 0; v < 256; v++) { acc += hist[v]; if (acc >= 0.95 * cnt) { p95 = v; break; } }
  const gain = Math.min(1.8, Math.max(1, 210 / Math.max(1, p95)));
  const rgba = new Uint8ClampedArray(W * H * 4);
  for (let t = 0; t < W * H; t++) {
    const a = A[t];
    if (a < 0.02) continue;
    for (let c = 0; c < 3; c++) rgba[t * 4 + c] = C[t * 3 + c] / a * gain;
    rgba[t * 4 + 3] = Math.min(1, a * 1.2) * 255;
  }
  return { width: W, height: H, rgba, ext, top };
}

self.onmessage = (e) => {
  try {
    const r = render(e.data);
    self.postMessage({ ok: true, ...r }, [r.rgba.buffer]);
  } catch (err) {
    self.postMessage({ ok: false, error: String(err && err.message || err) });
  }
};
