// 看懂訓練（M11c，PLAN.md 第 5.31 節 O）：訓練曲線、步驟進度與完成時刻、失敗說明頁、完成時的通知。
// 資料格式見 webui/progress.py、webui/failures.py。
// 程式來源：
//   ① 瀏覽器內建的 SVG、Notification API
//   ③ 自行撰寫（2026-12-23）

import { button, getJSON, h, link, localTime, number, postJSON, section, shortName, when } from "./dom.js";
import { flow, screen } from "./flow.js";

const enc = encodeURIComponent;
const SVG = "http://www.w3.org/2000/svg";
const W = 600;
const H = 200;
const CURVE_MS = 30000;
const WATCH_MS = 30000;
const TABLE_ROWS = 12;

// ================================================================ 曲線（單一數列；兩張圖分開，不用雙座標軸）
function svg(tag, attrs) {
  const e = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, String(v));
  return e;
}

const steps = (n) => (n >= 1e4 ? `${(n / 1e4).toFixed(n % 1e4 ? 1 : 0)} 萬步` : `${Math.round(n)} 步`);

// points：[[步數, 值], …]；low：縱軸的起點（null = 資料的最小值）
function lineChart(title, points, total, format, low) {
  const values = points.map((p) => p[1]);
  const min = low ?? Math.min(...values);
  const max = Math.max(...values);
  const x = (p) => (p[0] / total) * W;
  const y = (p) => H - ((p[1] - min) / (max - min || 1)) * (H - 12) - 4;
  const art = svg("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", "aria-hidden": "true" });
  for (const k of [0, 0.5, 1]) art.append(svg("line", { class: "grid", x1: 0, x2: W, y1: 1 + k * (H - 2), y2: 1 + k * (H - 2) }));
  art.append(svg("path", { class: "line", d: points.map((p, i) => `${i ? "L" : "M"}${x(p).toFixed(1)} ${y(p).toFixed(1)}`).join("") }));
  const hair = h("span", "hair");
  const dot = h("span", "dot");
  const tip = h("span", "tip");
  const plot = h("div", "plot", art, hair, dot, tip);
  plot.tabIndex = 0;
  plot.setAttribute("role", "img");
  plot.setAttribute("aria-label", `${title}，目前 ${format(values.at(-1))}。按左右鍵看每一點的數字`);
  let at = points.length - 1;
  const show = (i) => {
    at = Math.min(Math.max(i, 0), points.length - 1);
    const p = points[at];
    plot.style.setProperty("--x", `${(100 * x(p)) / W}%`);
    plot.style.setProperty("--y", `${(100 * y(p)) / H}%`);
    tip.replaceChildren(h("strong", "", format(p[1])), ` ${steps(p[0])}`);
    tip.classList.toggle("left", x(p) > W * 0.6);
    plot.classList.add("live");
  };
  plot.addEventListener("pointermove", (e) => {
    const box = plot.getBoundingClientRect();
    const want = ((e.clientX - box.left) / box.width) * total;
    let best = 0;
    points.forEach((p, i) => { if (Math.abs(p[0] - want) < Math.abs(points[best][0] - want)) best = i; });
    show(best);
  });
  plot.addEventListener("pointerleave", () => plot.classList.remove("live"));
  plot.addEventListener("focus", () => show(at));
  plot.addEventListener("blur", () => plot.classList.remove("live"));
  plot.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    show(at + (e.key === "ArrowRight" ? 1 : -1) * Math.max(1, Math.round(points.length / 40)));
  });
  return h("figure", "chart", h("figcaption", "", h("span", "", title), h("strong", "", format(values.at(-1)))), plot,
    h("div", "axis", h("span", "", "0"), h("span", "", steps(total / 2)), h("span", "", steps(total))),
    h("p", "meta", `縱軸 ${format(min)} 到 ${format(max)}`));
}

function table(d) {
  const every = Math.max(1, Math.ceil(d.loss.length / TABLE_ROWS));
  const count = (step) => d.count.filter((c) => c[0] <= step).at(-1)?.[1];
  const head = h("tr", "", ...["步數", "誤差", "模型的點數"].map((t) => h("th", "", t)));
  const rows = d.loss.filter((_, i) => i % every === 0 || i === d.loss.length - 1).map(([step, loss]) =>
    h("tr", "", h("td", "", steps(step)), h("td", "", number(loss, 3)), h("td", "", count(step)?.toLocaleString("zh-TW") ?? "—")));
  return h("details", "good", h("summary", "", "看數字"), h("div", "table-wrap",
    h("table", "", h("thead", "", head), h("tbody", "", ...rows))));
}

export function curveContent(d) {
  if (d.loss.length < 2) return [h("p", "empty", "訓練剛開始，還沒有曲線。")];
  const charts = [lineChart("和照片的誤差（越低越好）", d.loss, d.total, (v) => v.toFixed(3), null)];
  if (d.count.length > 1) {
    charts.push(lineChart("模型的點數", d.count, d.total, (v) => `${(v / 1e4).toFixed(1)} 萬`, 0));
  }
  const evals = d.evals.length ? h("dl", "facts evals", ...d.evals.map((e) => h("div", "",
    h("dt", "", `${Math.round((100 * e.step) / d.total)}% 時的還原度`), h("dd", "", `${number(e.psnr, 2)} dB`)))) : null;
  return [h("div", "charts", ...charts), evals, table(d)].filter(Boolean);
}

// 工作頁：正在訓練時顯示曲線，每 30 秒更新；show(run) 由每 5 秒的更新呼叫，run 為 null 時隱藏
export function curvePanel(signal) {
  const body = h("div", "panel curves");
  const el = section("訓練曲線", body);
  el.classList.add("gap");
  el.hidden = true;
  let key = "";
  let next = 0;
  async function show(run) {
    el.hidden = !run;
    if (!run) { key = ""; return; }
    const now = `${run.scene}/${run.run}`;
    if (now === key && (Date.now() < next || body.matches(":hover, :focus-within"))) return;      // 正在看數字時不重畫
    if (now !== key) body.replaceChildren(h("p", "empty", "正在讀取訓練紀錄…"));
    key = now;
    next = Date.now() + CURVE_MS;
    try {
      const d = await getJSON(`/api/next/training/${enc(run.scene)}/${enc(run.run)}`, signal);
      if (key === now) body.replaceChildren(...curveContent(d));
    } catch (e) {
      if (!signal.aborted && key === now) body.replaceChildren(h("p", "empty", `還沒有曲線（${e.message}）。`));
    }
  }
  return { el, show };
}

// 場景頁：按了才讀（log 可能有一百多 MB）
export function curveButton(scene, run) {
  const body = h("div", "");
  const b = button("看目前版本的訓練曲線", "btn", async () => {
    b.disabled = true;
    try {
      const d = await getJSON(`/api/next/training/${enc(scene)}/${enc(run)}`);
      body.replaceChildren(h("div", "panel curves", ...curveContent(d)));
      b.remove();
    } catch (e) {
      body.replaceChildren(h("p", "problem", `讀不到曲線：${e.message}`));
      b.disabled = false;
    }
  });
  return h("div", "gap", b, body);
}

// ================================================================ 執行中的步驟
export function stepStrip(titles, index) {
  if (!index) return null;                         // 比較實驗等不屬於 8 個步驟
  return h("ol", "strip", ...titles.map((t, i) => {
    const li = h("li", i + 1 < index ? "done" : i + 1 === index ? "now" : "", t);
    if (i + 1 === index) li.setAttribute("aria-current", "step");
    return li;
  }));
}

export function finishText(r) {
  if (!r.finish_ts) return "";
  const step = `這一步約 ${localTime(r.finish_ts)} 完成`;
  if (r.job_finish_ts) return `${step}，全部約 ${localTime(r.job_finish_ts)} 完成`;
  return r.unknown.length ? `${step}；「${r.unknown.join("、")}」沒有過去的紀錄，不能預估全部完成的時間` : step;
}

export function gpuNote(system) {
  if (!system.others_mib || system.others_mib < 500) return null;
  return h("p", "advice", `其他使用者也在用顯示卡（${(system.others_mib / 1024).toFixed(1)} GB），速度可能變慢。`);
}

// ================================================================ 失敗說明 #/problem/<工作>、#/problem/<場景>/<步驟>/<run>
export async function problemPage(root, args, signal) {
  const d = await getJSON(`/api/next/failure/${args.map(enc).join("/")}`, signal);
  const message = h("p", "problem", "");
  message.hidden = true;
  message.setAttribute("role", "alert");
  const changed = Object.keys(d.changes).length > 0;
  const send = async (b, changes) => {
    b.disabled = true;
    try {
      if (d.job) await postJSON(`/api/next/schedule/${enc(d.job)}/retry`, { changes }, signal);
      else await postJSON("/api/next/schedule", { scene: d.scene, from_step: d.step, changes, name: "重新執行" }, signal);
      location.hash = "#/queue";
    } catch (e) {
      if (signal.aborted) return;
      message.textContent = `沒有加入排程：${e.message}`;
      message.hidden = false;
      b.disabled = false;
    }
  };
  const again = (text, cls, changes) => button(text, cls, (e) => send(e.currentTarget, changes));
  const actions = d.enabled ? [changed ? again("用建議的設定重新排入", "btn primary big", d.changes) : null,
    again(changed ? "用原本的設定重新排入" : "重新排入", changed ? "btn" : "btn primary big", {})] : [];
  const facts = h("dl", "facts", h("div", "", h("dt", "", "場景"), h("dd", "", shortName(d.title))),
    h("div", "", h("dt", "", "停在"), h("dd", "", d.step_title)), h("div", "", h("dt", "", "開始時間"), h("dd", "", when(d.created))));
  flow(root, [
    { name: "說明", world: "off", el: screen("wide", h("h1", "", d.what), facts,
      h("p", "", d.why), h("p", "advice", d.advice), h("p", "", d.model),
      h("p", "actions", ...actions.filter(Boolean), link("#/queue", "btn", "回到工作")), message) },
    d.checks.length ? { name: "未達標", world: "off", el: screen("wide", section("沒有達到的標準", h("ul", "checks panel check-card",
      ...d.checks.map((c) => h("li", "check", h("strong", "", c.title), c.meaning ? h("p", "", c.meaning) : null,
        h("p", "meta", c.detail)))))) } : null,
    d.raw ? { name: "原始訊息", world: "off", el: screen("wide", section("原始訊息",
      h("p", "sub", "給管理者看的內容，是紀錄檔的最後幾行。"), h("pre", "panel raw", d.raw))) } : null,
  ], signal);
}

// ================================================================ 通知：網站開著時，工作結束就通知
const NOTIFY_KEY = "gs3d.notify";
const can = "Notification" in window;

function wanted() {
  try { return can && Notification.permission === "granted" && localStorage.getItem(NOTIFY_KEY) === "1"; } catch { return false; }
}

function remember(on) {
  try { localStorage.setItem(NOTIFY_KEY, on ? "1" : "0"); } catch { /* 無痕模式：只能這次有效的設定沒有意義，不記錄 */ }
}

export function notifyButton() {
  if (!can) return null;
  const note = h("span", "meta", "");
  const b = button("", "btn", async () => {
    if (!wanted() && await Notification.requestPermission() !== "granted") {
      note.textContent = "瀏覽器不允許通知，請在網址列左邊的設定開啟。";
      return;
    }
    remember(!wanted());
    draw();
  });
  function draw() {
    const on = wanted();
    b.textContent = on ? "關閉完成通知" : "完成時通知我";
    note.textContent = on ? "網站要開著才會通知。" : "";
  }
  draw();
  return h("p", "actions", b, note);
}

// 一次更新中新結束的事情 → [[標題, 內容], …]。排程的工作只通知一次，不逐步通知
export function newlyDone(before, q) {
  const jobs = (q.schedule?.history || []).filter((j) => j.state !== "cancelled" && !before.has(j.job));
  const mine = new Set([...jobs, ...(q.schedule?.running || [])].map((j) => j.scene));
  const runs = q.recent.filter((r) => !before.has(`${r.step}/${r.scene}/${r.run}`) && !mine.has(r.scene)
    && (r.step === "train" || r.status === "error" || r.status === "interrupted"));
  return [...jobs.map((j) => [`${shortName(j.title || j.scene)}：${j.state_text}`, j.name || "重建"]),
    ...runs.map((r) => [`${shortName(q.titles[r.scene] || r.scene)}：${r.title}`, r.status_text])];
}

function doneKeys(q) {
  return new Set([...(q.schedule?.history || []).map((j) => j.job), ...q.recent.map((r) => `${r.step}/${r.scene}/${r.run}`)]);
}

export function startWatching() {
  let before = null;                               // 第一次只記下已經結束的，不通知
  setInterval(async () => {
    if (!wanted()) { before = null; return; }
    try {
      const q = await getJSON("/api/next/queue");
      const news = before ? newlyDone(before, q) : [];
      before = new Set([...(before || []), ...doneKeys(q)]);
      for (const [title, body] of news) {
        const n = new Notification(title, { body });
        n.addEventListener("click", () => { window.focus(); location.hash = "#/queue"; });
      }
    } catch { /* 暫時連不上：下一次再看 */ }
  }, WATCH_MS);
}
