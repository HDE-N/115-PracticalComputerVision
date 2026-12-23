// 品質地圖（M11c-2，PLAN.md 第 5.31 節 O）：俯視的每一格畫得多細、要不要補拍。資料格式見 webui/quality_map.py 的 map_view。
// 空間分四級；物品場景只用顏色顯示相對的大小。顏色從藍（細）到橘（粗），等級另外用文字列出。
// 程式來源：
//   ① 瀏覽器內建的 SVG
//   ③ 自行撰寫（2026-12-23）

import { button, getJSON, h, link, number, postJSON, section } from "./dom.js";
import { screen } from "./flow.js";

const enc = encodeURIComponent;
const SVG = "http://www.w3.org/2000/svg";
const POLL_MS = 3000;
const ARROWS = { ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0] };

function svg(tag, attrs, text) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  if (text) e.textContent = text;
  return e;
}

const mm = (v) => (v === null ? "—" : `${v.toFixed(v < 10 ? 1 : 0)} mm`);

function levelRange(l) {
  if (l.from_mm === null) return "這一格的模型點太少";
  if (l.to_mm === null) return `${l.from_mm} mm 以上`;
  return l.from_mm ? `${l.from_mm}–${l.to_mm} mm` : `${l.to_mm} mm 以下`;
}

// 物品場景：點的大小 → 0（最細）到 1（最粗），取對數，忽略頭尾各 5%
function relative(cells) {
  const v = cells.filter((c) => c.enough).map((c) => c.size_mm).sort((a, b) => a - b);
  if (!v.length) return null;
  const lo = v[Math.floor(v.length * 0.05)];
  const hi = v[Math.floor((v.length - 1) * 0.95)];
  const of = (c) => Math.min(Math.max(Math.log(c.size_mm / lo) / (Math.log(hi / lo) || 1), 0), 1);
  return { lo, hi, of };
}

// ================================================================ 俯視圖
function drawMap(d, scale, corners, pick) {
  const { cell_m: size, origin_xz: [x0, z0], nx, nz } = d.grid;
  const [w, hgt] = [nx * size, nz * size];
  const side = Math.max(w, hgt);
  const pad = side * 0.02;
  const art = svg("svg", { viewBox: `${x0 - pad} ${z0 - pad} ${w + 2 * pad} ${hgt + 2 * pad}`, "aria-hidden": "true" });
  const hatch = svg("pattern", { id: "q-hatch", width: size / 3, height: size / 3, patternUnits: "userSpaceOnUse",
    patternTransform: "rotate(45)" });
  hatch.append(svg("line", { x1: 0, y1: 0, x2: 0, y2: size / 3, "stroke-width": size / 10 }));
  const defs = svg("defs", {});
  defs.append(hatch);
  art.append(defs);
  const gap = size * 0.04;
  d.cells.forEach((c, k) => {
    const [x, z] = [x0 + c.j * size, z0 + c.i * size];
    const level = c.grade || (c.enough ? "relative" : "unknown");
    const r = svg("rect", { class: `q-${level}`, x: x + gap, y: z + gap, width: size - 2 * gap, height: size - 2 * gap, "data-k": k });
    if (level === "relative") r.style.setProperty("--t", `${Math.round(100 * scale.of(c))}%`);
    art.append(r);
    if (c.advice === "shoot") art.append(svg("circle", { class: "q-shoot", cx: x + size / 2, cy: z + size / 2, r: size * 0.13 }));
  });
  if (corners) art.append(svg("polygon", { class: "q-room", points: corners.map((p) => p.join(",")).join(" ") }));
  const ring = d.type === "room" ? 2 : 0.2;                                    // 每 2 公尺（物品每 20 公分）一圈
  const far = Math.max(Math.abs(x0), Math.abs(z0), x0 + w, z0 + hgt);
  for (let r = ring; r < far; r += ring) {
    art.append(svg("circle", { class: "q-ring", cx: 0, cy: 0, r }));
    if (r < z0 + hgt) {
      art.append(svg("text", { class: "q-text", x: 0, y: r, "font-size": side * 0.028 },
        d.type === "room" ? `${r} m` : `${Math.round(r * 100)} cm`));
    }
  }
  const b = side * 0.014;
  art.append(svg("rect", { class: "q-board", x: -b, y: -b, width: 2 * b, height: 2 * b }));
  const mark = svg("rect", { class: "q-mark", width: size, height: size });
  art.append(mark);

  const box = h("div", "q-map");
  box.append(art);
  box.tabIndex = 0;
  box.setAttribute("role", "img");
  box.setAttribute("aria-label", "從上往下看的品質地圖，用方向鍵選格子，說明在旁邊");
  const where = new Map(d.cells.map((c, k) => [`${c.i},${c.j}`, k]));
  let at = 0;
  const select = (k) => {
    at = k;
    const c = d.cells[k];
    mark.setAttribute("x", x0 + c.j * size);
    mark.setAttribute("y", z0 + c.i * size);
    pick(c, [x0 + (c.j + 0.5) * size, z0 + (c.i + 0.5) * size]);
  };
  art.addEventListener("click", (e) => {
    const k = e.target.dataset?.k;
    if (k !== undefined) select(Number(k));
  });
  box.addEventListener("keydown", (e) => {
    const step = ARROWS[e.key];
    if (!step) return;
    e.preventDefault();
    let { i, j } = d.cells[at];
    do {                                                                       // 中間沒有資料的格子跳過去
      i += step[0];
      j += step[1];
    } while (i >= 0 && j >= 0 && i < nz && j < nx && !where.has(`${i},${j}`));
    const k = where.get(`${i},${j}`);
    if (k !== undefined) select(k);
  });
  return { box, select };
}

// ================================================================ 圖例與說明
function legend(d, scale) {
  if (!d.levels) {
    return scale ? h("div", "", h("p", "sub", "顏色是這個場景裡相對的粗細，不分等級。"), h("div", "q-scale"),
      h("div", "axis", h("span", "", mm(scale.lo)), h("span", "", mm(scale.hi)))) : null;
  }
  const shoot = d.cells.filter((c) => c.advice === "shoot").length;
  const items = d.levels.map((l) => h("li", "", h("span", `q-key q-${l.key}`), h("strong", "", l.title),
    h("span", "meta", levelRange(l)), h("span", "q-count", `${l.cells} 格`)));
  items.push(h("li", "", h("span", "q-key q-dot"), h("strong", "", "建議補拍"),
    h("span", "meta", "偏粗或粗糙，照片又少"), h("span", "q-count", `${shoot} 格`)));
  return h("ul", "q-legend", ...items);
}

function adviceText(d, c) {
  if (c.advice === "shoot") {
    return `看得到這裡的照片不到 ${d.few_photos} 張。建議走近這裡補拍；如果是白牆這類沒有紋理的表面，補拍的幫助有限。`;
  }
  if (c.advice === "tune") return "照片夠多，但模型畫得粗。可以調整訓練設定，或看看這一段錄影是不是模糊、太暗。";
  if (c.grade === "unknown" || c.enough === false) return "模型在這裡的點太少，不能判斷。可能在牆外、是空地，或沒有拍到。";
  return "";
}

function cellInfo(d, scene, c, [x, z]) {
  const level = d.levels?.find((l) => l.key === c.grade);
  const facts = h("dl", "facts");
  const add = (k, v) => facts.append(h("div", "", h("dt", "", k), h("dd", "", v)));
  add("點的大小", mm(c.size_mm));
  add("看得到的照片", `${c.photos.toLocaleString("zh-TW")} 張`);
  add("離標定板", d.type === "room" ? `${c.board_m.toFixed(1)} m` : `${Math.round(c.board_m * 100)} cm`);
  add("拍攝距離", c.distance_m === null ? "—" : `${c.distance_m.toFixed(1)} m`);
  add("拍攝角度範圍", c.photos ? `${Math.round(c.span_deg)}°` : "—");
  if (c.detail !== null) add("細節保留（參考）", number(c.detail, 2));
  const text = adviceText(d, c);
  return [h("div", "job-title", h("h3", "", level ? level.title : "這一格"), level ? h("span", `q-key q-${c.grade}`) : null),
    facts, text ? h("p", "", text) : null,
    h("p", "actions", link(`/viewer/?scene=${enc(scene)}&home=1&look=${x.toFixed(2)},${z.toFixed(2)}`, "btn small", "到 3D 看這裡"),
      c.advice === "tune" ? link(`#/build/${enc(scene)}`, "btn small", "調整參數重建") : null)].filter(Boolean);
}

function ringTable(d) {
  if (!d.rings?.length) return null;
  const head = h("tr", "", h("th", "", "離標定板"), ...d.levels.map((l) => h("th", "", l.title)));
  const rows = d.rings.map((r) => h("tr", "", h("td", "", `${r.from_m}–${r.to_m} m`),
    ...d.levels.map((l) => h("td", "", String(r.cells[l.key])))));
  return h("details", "good gap", h("summary", "", "各距離有幾格"),
    h("div", "table-wrap panel", h("table", "", h("thead", "", head), h("tbody", "", ...rows))));
}

function content(d, scene, corners) {
  const scale = d.levels ? null : relative(d.cells);
  const info = h("div", "q-info");
  info.setAttribute("aria-live", "polite");
  const map = drawMap(d, scale, corners, (c, at) => info.replaceChildren(...cellInfo(d, scene, c, at)));
  // 一開始選最值得補拍的一格：建議補拍的格子裡，模型點最多的
  const rank = (c) => (c.advice === "shoot" ? 1e9 : 0) + c.points;
  map.select(d.cells.reduce((best, c, k) => (rank(c) > rank(d.cells[best]) ? k : best), 0));
  return [h("p", "sub", "從上往下看，每一格依模型的點有多大上色：點越小，走近看越清楚。這是模型畫得多細，不是和實物的誤差。點一格看原因。"),
    h("div", "q-layout", map.box, h("div", "panel q-side", legend(d, scale), info)), ringTable(d)].filter(Boolean);
}

// ================================================================ 「我的場景」的一段；run：目前採用的版本
export function qualityItem(scene, run, corners, signal) {
  if (!run) return null;
  const url = `/api/next/quality/${enc(scene)}/${enc(run)}`;
  const body = h("div", "", h("p", "empty", "正在讀取…"));
  const fail = (e) => { if (!signal.aborted) body.replaceChildren(h("p", "problem", `讀不到品質地圖：${e.message}`)); };
  async function load() {
    const d = await getJSON(url, signal);
    if (d.ready && d.cells.length) {
      body.replaceChildren(...content(d, scene, corners));
      return;
    }
    if (d.job?.state === "running") {
      body.replaceChildren(h("p", "empty", "正在計算…"), h("p", "meta", d.job.message));
      const timer = setTimeout(() => load().catch(fail), POLL_MS);
      signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
      return;
    }
    const start = button("開始計算", "btn primary", async () => {
      start.disabled = true;
      try {
        await postJSON(url, {}, signal);
        await load();
      } catch (e) {
        fail(e);
      }
    });
    body.replaceChildren(h("p", "sub", "這個版本還沒有品質地圖。計算只用處理器，不影響訓練；完成後會留著，不用重算。"),
      d.job ? h("p", "problem", `上次沒有完成：${d.job.message}`) : "",
      d.enabled ? h("p", "actions flush", start) : h("p", "empty", "這個網站是唯讀模式，不能開始計算。"));
  }
  load().catch(fail);
  return { name: "品質地圖", world: "off", el: screen("wide", section("哪裡清楚，哪裡要補拍", body)) };
}
