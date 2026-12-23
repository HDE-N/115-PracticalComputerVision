// 介面元件（M10a）：建立元素、訊息、對話框內容、使用者設定。
// 程式來源：③ 自行撰寫（2026-12-20）

export const $ = (id) => document.getElementById(id);

export function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

let toastTimer = 0;
export function toast(text, ms = 2200) {
  const t = $("toast");
  t.textContent = text;
  t.classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("on"), ms);
}

// ---------------------------------------------------------------- 設定（存在瀏覽器，所有場景共用）
const KEY = "gs3d.viewer.settings";
export const DEFAULTS = { sens: 1, speed: 1, lock: true, fog: true, keys: true, intro: true };

export function loadSettings() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "null"); } catch { /* 用預設值 */ }
  const out = { ...DEFAULTS };
  for (const k of Object.keys(DEFAULTS)) if (saved && typeof saved[k] === typeof DEFAULTS[k]) out[k] = saved[k];
  return out;
}

export function saveSettings(s) {
  try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* 無痕模式：只在這次有效 */ }
}

// ---------------------------------------------------------------- 特效（和網站 app_next/effects.js 用同一個紀錄）
const FX_KEY = "gs3d.effects";

export function effectsOn() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  try { return localStorage.getItem(FX_KEY) !== "off"; } catch { return true; }
}

export function setEffects(on) {
  try { localStorage.setItem(FX_KEY, on ? "on" : "off"); } catch { /* 無痕模式：不儲存 */ }
}

// ---------------------------------------------------------------- 一行一項
export function line(label, note, control) {
  const d = el("label", "line");
  const t = el("span", "", label);
  if (note) t.append(el("small", "", note));
  d.append(t, control);
  return d;
}

export function infoLine(label, value) {
  const d = el("div", "line");
  d.append(el("span", "", label), el("span", "val", value));
  return d;
}

/** 倍率滑桿，右邊顯示目前的數值（例：1.2 倍）。 */
export function slider(min, max, step, value, onInput) {
  const box = el("span", "slide"), i = el("input"), out = el("output");
  const show = () => { out.textContent = `${Number(i.value).toFixed(1)} 倍`; };
  i.type = "range"; i.min = min; i.max = max; i.step = step; i.value = value;
  i.addEventListener("input", () => { show(); onInput(Number(i.value)); });
  show();
  box.append(i, out);
  return box;
}

export function toggle(value, onChange) {
  const i = el("input");
  i.type = "checkbox"; i.checked = value;
  i.addEventListener("change", () => onChange(i.checked));
  return i;
}

export function button(text, onClick, cls = "btn") {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

export function keyset(...names) {
  const s = el("span", "keyset");
  for (const n of names) s.append(el("kbd", "", n));
  return s;
}

/** 對話框：關閉按鈕、點背景關閉。 */
export function bindDialog(d) {
  for (const b of d.querySelectorAll("[data-close]")) b.addEventListener("click", () => d.close());
  d.addEventListener("pointerdown", (e) => {
    if (e.target !== d) return;
    const r = d.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close();
  });
}
