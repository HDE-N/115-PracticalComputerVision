// 各頁共用的小工具（M10b）：建立元素、讀 API、數字與時間的格式。
// 所有文字都以 textContent 放入，不用 innerHTML。
// 程式來源：③ 自行撰寫（2026-12-20）；M11a（2026-12-23，第 5.31 節 M）：伺服器的時間換算成瀏覽器的時區

// 伺服器時區和 UTC 差幾秒（每個 /api/ 回應的標頭）。伺服器記的時間沒有時區，要有這個值才能換算
let serverOffset = null;

function readClock(response) {
  const v = response.headers.get("X-Gs3d-Utc-Offset");
  if (v !== null && Number.isFinite(Number(v))) serverOffset = Number(v);
}

// h("p", "note", "文字", 子元素…)：第二個參數是 class 名稱，其餘是文字或元素（null 略過）
export function h(tag, cls, ...children) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...children.filter((c) => c !== null && c !== undefined && c !== ""));
  return e;
}

export function link(href, cls, ...children) {
  const a = h("a", cls, ...children);
  a.href = href;
  return a;
}

export async function getJSON(url, signal) {
  const r = await fetch(url, { cache: "no-store", signal });
  readClock(r);
  let body = null;
  try { body = await r.json(); } catch { /* 不是 JSON：下面用狀態碼說明 */ }
  if (!r.ok) throw new Error(body?.error || `HTTP ${r.status}`);
  return body;
}

// 會改動東西的請求（M10c-1）：伺服器要求 JSON 與 X-Gs3d 標頭；失敗時丟出伺服器寫的原因
export async function postJSON(url, data, signal) {
  const r = await fetch(url, {
    method: "POST", signal, headers: { "Content-Type": "application/json", "X-Gs3d": "1" }, body: JSON.stringify(data),
  });
  let body = null;
  try { body = await r.json(); } catch { /* 不是 JSON：下面用狀態碼說明 */ }
  if (!r.ok) throw new Error(body?.error || `HTTP ${r.status}`);
  return body;
}

export function button(text, cls, onClick) {
  const b = h("button", cls || "btn", text);
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

export function pageHead(title, lead) {
  return h("div", "head", h("h1", "", title), h("p", "lead", lead));
}

export function section(title, ...children) {
  return h("section", "block", h("h2", "", title), ...children);
}

export function row(title, detail, tag, state) {
  return h("li", "row", h("div", "row-text", h("strong", "", title), detail ? h("span", "meta", detail) : null),
    tag ? h("span", `tag ${state || ""}`, tag) : null);
}

// 場景的短名稱：說明文字中括號前面的部分；例："教室（B0397 錄影）" → "教室"
export function shortName(text) {
  return text.split(/[（(]/)[0].trim() || text;       // 例外：整段都在括號裡
}

// 場景切換的按鈕列；base 例："#/results/"
export function scenePills(base, scenes, current) {
  return h("nav", "pills", ...scenes.map((s) => {
    const a = link(`${base}${encodeURIComponent(s.scene)}`, "pill", shortName(s.title));
    a.title = `${s.title}（${s.scene}）`;
    if (s.scene === current) a.setAttribute("aria-current", "page");
    return a;
  }));
}

export function duration(seconds) {
  if (seconds === null || seconds === undefined) return "—";
  const s = Math.round(seconds);
  if (s < 60) return `${s} 秒`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} 分鐘`;
  const hours = Math.floor(m / 60);
  if (hours < 48) return m % 60 ? `${hours} 小時 ${m % 60} 分` : `${hours} 小時`;
  return `${Math.floor(hours / 24)} 天 ${hours % 24} 小時`;
}

export function bytes(n) {
  if (n === null || n === undefined) return "—";
  if (n >= 1e9) return `${(n / 1e9).toFixed(n >= 1e11 ? 0 : 1)} GB`;
  return `${Math.max(Math.round(n / 1e6), n > 0 ? 1 : 0)} MB`;
}

// 時間戳（秒）→ 瀏覽器時區的「12/22 23:00」
export function localTime(ts) {
  const d = new Date(ts * 1000);
  const two = (n) => String(n).padStart(2, "0");
  return `${d.getMonth() + 1}/${d.getDate()} ${two(d.getHours())}:${two(d.getMinutes())}`;
}

const TIME_RE = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/;

// 拍攝、標定的時間：由 Pi 以當地時間記錄，照原樣顯示。"2026-12-19T21:06:52" → "12/19 21:06"
export function shotTime(text) {
  const m = TIME_RE.exec(text || "");
  return m ? `${Number(m[2])}/${Number(m[3])} ${m[4]}:${m[5]}` : "—";
}

// 伺服器記的時間（沒有時區，"T" 或空白分隔）→ 瀏覽器的時區；不知道伺服器時區時照原樣
export function when(text) {
  const m = TIME_RE.exec(text || "");
  if (!m || serverOffset === null) return shotTime(text);
  return localTime(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), Number(m[4]), Number(m[5])) / 1000 - serverOffset);
}

export function number(v, digits) {
  return typeof v === "number" ? v.toFixed(digits) : "—";
}

export function fileURL(path) {
  return `/files/${path.split("/").map(encodeURIComponent).join("/")}`;
}
