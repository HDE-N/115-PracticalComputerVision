// 「掃描」風格的游標，與沒有點雲的頁面的背景（M11a，PLAN.md 第 5.31 節 J、K）。
// - 指標本身用 CSS 的 cursor（app.css，由系統繪製，不會延遲）；這裡只畫跟在旁邊的準星和文字。
//   所以就算程式變慢或出錯，指標仍然準確、不會消失。
// - 使用者可以關閉（右上角「特效」，記在瀏覽器）；系統設定「減少動態效果」或觸控裝置時不啟用。
// 程式來源：③ 自行撰寫（2026-12-23）

import { h } from "./dom.js";

const KEY = "gs3d.effects";

export function effectsOn() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}

export function setEffects(on) {
  try { localStorage.setItem(KEY, on ? "on" : "off"); } catch { /* 不能儲存時只影響這一次 */ }
}

// ================================================================ 準星
// read()：滑鼠不在按鈕上時要顯示的文字（首頁：離標定板幾公尺）；沒有時傳回 null
export function reticle(signal, read) {
  if (!matchMedia("(hover: hover) and (pointer: fine)").matches) return;
  const text = h("span", "reticle-text");
  const frame = h("span", "reticle-frame", h("i"), h("i"), h("i"), h("i"));
  const box = h("div", "reticle", frame, text);
  box.setAttribute("aria-hidden", "true");
  document.body.append(box);
  const goal = { x: 0, y: 0, w: 34, h: 34 };
  const now = { ...goal };
  let mouse = null;
  let target = null;                               // 滑鼠下面的按鈕或連結：準星框住它
  let last = 0;
  let frameId = 0;

  const look = (e) => {
    mouse = { x: e.clientX, y: e.clientY };
    if (box.dataset.on !== "1") {                  // 第一次出現：直接放到滑鼠的位置
      Object.assign(now, { x: mouse.x, y: mouse.y, w: 34, h: 34 });
      box.dataset.on = "1";
    }
  };
  const on = (name, fn, where = window) => where.addEventListener(name, fn, { signal, passive: true });
  on("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    look(e);
    target = e.target.closest?.("a, button, summary, .compare") || null;
  });
  on("pointerdown", () => { box.dataset.press = "1"; });
  on("pointerup", () => { box.dataset.press = "0"; });
  on("pointercancel", () => { box.dataset.press = "0"; });
  on("pointerleave", () => { box.dataset.on = "0"; }, document.documentElement);

  const tick = (t) => {
    frameId = requestAnimationFrame(tick);
    const dt = Math.min((t - last) / 1000, 0.1);
    last = t;
    if (!mouse || box.dataset.on !== "1") return;
    if (target && !target.isConnected) target = null;             // 頁面換掉了
    const slider = target?.classList.contains("compare");
    const r = target && !slider ? target.getBoundingClientRect() : null;
    // 太大的連結（例：整條場景）不框，否則準星會跳到很遠的地方
    const hold = r && r.width < 420 && r.height < 130;
    if (hold) Object.assign(goal, { x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width + 14, h: r.height + 10 });
    else Object.assign(goal, { x: mouse.x, y: mouse.y, w: target ? 56 : 34, h: target ? 56 : 34 });
    const k = 1 - Math.exp(-dt * (hold ? 18 : 26));
    for (const key of ["x", "y", "w", "h"]) now[key] += (goal[key] - now[key]) * k;
    frame.style.transform = `translate(${now.x - now.w / 2}px, ${now.y - now.h / 2}px)`;
    frame.style.width = `${now.w}px`;
    frame.style.height = `${now.h}px`;
    box.dataset.kind = slider ? "slider" : target ? "link" : "free";
    const words = slider ? "左右拖曳比較" : target ? "" : read?.() || "";
    if (text.textContent !== words) text.textContent = words;
    const left = mouse.x > innerWidth - 190;                       // 靠近右邊時文字放左邊
    text.style.transform = `translate(${mouse.x + (left ? -26 : 26)}px, ${mouse.y + 20}px)${left ? " translateX(-100%)" : ""}`;
  };
  frameId = requestAnimationFrame(tick);
  signal.addEventListener("abort", () => {
    cancelAnimationFrame(frameId);
    box.remove();
  });
}

// ================================================================ 背景的弧線（工作頁）
// 同心的細線，像掃描波往外走；滑鼠附近的線會被推開。busy()：伺服器正在工作時，波走得比較快、比較亮。
// shown()：目前的頁面有沒有用到弧線；沒有時不畫（淡入淡出由 app.css 處理）
export function arcs(signal, busy, shown) {
  const canvas = h("canvas", "arcs");
  canvas.setAttribute("aria-hidden", "true");
  document.body.prepend(canvas);
  const g = canvas.getContext("2d");
  const mouse = { x: -1e4, y: -1e4, gx: -1e4, gy: -1e4 };
  addEventListener("pointermove", (e) => {
    if (mouse.gx < -9e3) Object.assign(mouse, { x: e.clientX, y: e.clientY });
    Object.assign(mouse, { gx: e.clientX, gy: e.clientY });
  }, { signal, passive: true });
  const STEP = 30;
  let frameId = 0;
  let last = 0;
  let wave = 0;
  const draw = (t) => {
    frameId = requestAnimationFrame(draw);
    if (document.hidden || !shown() || t - last < 30) return;                 // 約每秒 30 格就夠
    const dt = Math.min((t - last) / 1000, 0.1);
    last = t;
    const active = busy();
    wave += dt * (active ? 340 : 120);
    mouse.x += (mouse.gx - mouse.x) * 0.16;
    mouse.y += (mouse.gy - mouse.y) * 0.16;
    const ratio = Math.min(devicePixelRatio || 1, 1.5);
    const w = innerWidth;
    const hgt = innerHeight;
    if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(hgt * ratio)) {
      canvas.width = Math.round(w * ratio);
      canvas.height = Math.round(hgt * ratio);
    }
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, w, hgt);
    const cx = w * 0.86;
    const cy = hgt * 1.12;
    const reach = Math.hypot(cx, cy) + STEP;
    const span = reach + 500;
    for (let r = STEP * 3; r < reach; r += STEP) {
      const behind = (((wave - r) % span) + span) % span;          // 波過了這條線多遠
      const glow = Math.exp(-behind / 130);
      g.strokeStyle = `rgba(92, 219, 255, ${0.055 + glow * (active ? 0.36 : 0.2)})`;
      g.lineWidth = 1 + glow * 0.8;
      g.beginPath();
      const n = Math.min(Math.ceil(r / 9), 130);
      for (let i = 0; i <= n; i += 1) {
        const a = Math.PI + (i / n) * Math.PI * 0.62 - 0.12;       // 只畫會出現在畫面裡的左上方
        const x = cx + Math.cos(a) * r;
        const y = cy + Math.sin(a) * r;
        const d2 = (x - mouse.x) ** 2 + (y - mouse.y) ** 2;
        const push = d2 < 90000 ? 20 * Math.exp(-d2 / 16000) : 0;
        g.lineTo(x + Math.cos(a) * push, y + Math.sin(a) * push);
      }
      g.stroke();
    }
  };
  frameId = requestAnimationFrame(draw);
  signal.addEventListener("abort", () => {
    cancelAnimationFrame(frameId);
    canvas.remove();
  });
}

// ================================================================ 數字從 0 跑到定值
export function countUp(el, to, format, seconds, signal) {
  const start = performance.now();
  const step = (t) => {
    if (signal.aborted) return;
    const k = Math.min(Math.max((t - start) / 1000 / seconds, 0), 1);
    el.textContent = format(to * (1 - (1 - k) ** 3));
    if (k < 1) requestAnimationFrame(step);
    else el.textContent = format(to);
  };
  requestAnimationFrame(step);
}
