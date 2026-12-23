// 新網站的排程、結果、資料、參數說明頁（M10b）。每頁是 async (root, args, signal)，由 app.js 呼叫。
// 首頁、挑戰、原理在 showcase.js（M10e），建立頁在 build.js（M10c-1）。
// 資料格式見 webui/preview.py、webui/overview.py、webui/param_help.py。
// M10c-1（2026-12-22）：排程頁可以操作、結果頁列出版本（內容在 build.js）；共用的小元件移到 dom.js。
// M11a（2026-12-23，第 5.31 節 K）：工作、場景、資料改成一段一個畫面；場景頁加上地板清晰度與地點。
// M11c（同日，第 5.31 節 O）：工作頁加上步驟進度、完成時刻、訓練曲線、通知（內容在 work.js）；場景頁加上品質地圖（quality.js）。
// 程式來源：③ 自行撰寫（2026-12-20）

import { schedulePanels, versionsPanel } from "./build.js";
import { button, bytes, duration, fileURL, getJSON, h, link, number, pageHead, postJSON, row, scenePills, section, shortName,
  shotTime, when } from "./dom.js";
import { flow, screen } from "./flow.js";
import { qualityItem } from "./quality.js";
import { compareGallery, placeKeys, placesItem, timeBars } from "./showcase.js";
import { curveButton, curvePanel, finishText, gpuNote, notifyButton, stepStrip } from "./work.js";
import { openScene, world } from "./world.js";

const POLL_MS = 5000;
const enc = encodeURIComponent;

// ================================================================ 排程
function bar(fraction, label) {
  const p = h("progress", "bar");
  p.max = 1;
  p.value = fraction;
  p.setAttribute("aria-label", label);
  return p;
}

function runningCard(r, titles, pipeline) {
  const finish = finishText(r);
  const percent = r.progress === null ? null : `${(r.progress * 100).toFixed(r.progress < 0.1 ? 1 : 0)}%`;
  return h("article", "panel job",
    h("p", "meta", titles[r.scene] || r.scene, r.index ? ` · 第 ${r.index} 步，共 ${r.n_steps} 步` : ""),
    h("div", "job-title", h("h3", "", r.doing), percent ? h("span", "percent", percent) : null),
    r.progress === null ? null : bar(r.progress, r.doing),
    h("p", "", r.message || (r.stage ? `目前：${r.stage}` : "準備中")),
    finish ? h("p", "", h("strong", "", finish)) : null,
    h("p", "meta", `已執行 ${duration(r.elapsed_s)}`, r.note ? ` · ${r.note}` : ""),
    stepStrip(pipeline, r.index));
}

const STATUS_STATE = { passed: "ok", failed: "warn", error: "fail", interrupted: "warn" };

function systemList(sys) {
  const out = h("dl", "facts");
  const add = (k, v) => out.append(h("div", "", h("dt", "", k), h("dd", "", v)));
  for (const g of sys.gpus || []) {
    add("顯示卡使用率", `${g.utilization_pct ?? "—"}%`);
    add("顯示卡記憶體", `${((g.memory_used_mib || 0) / 1024).toFixed(1)} / ${((g.memory_total_mib || 0) / 1024).toFixed(0)} GB`);
    add("顯示卡溫度", `${g.temperature_c ?? "—"} °C`);
  }
  add("硬碟剩餘空間", bytes(sys.disk.free_bytes));
  return out;
}

function queueContent(q, send) {
  const t = (s) => q.titles[s] || s;
  const scripts = q.scripts.map((s) =>
    row(s.title, [s.last, s.when ? `（${when(s.when)}）` : ""].join(""), s.waiting ? "等待中" : "執行中", s.waiting ? "" : "ok"));
  const queued = q.queued.map((j) =>
    row(`${j.title}：${t(j.scene)}`, `${when(j.created)} 加入`, j.state === "running" ? "執行中" : "排隊中", j.state === "running" ? "ok" : ""));
  const recent = q.recent.map((r) => {
    const li = row(`${r.title}：${t(r.scene)}`, `${when(r.created)} 開始，花了 ${duration(r.seconds)}`, r.status_text, STATUS_STATE[r.status]);
    if (r.status === "error" || r.status === "interrupted") {
      li.append(link(`#/problem/${enc(r.scene)}/${enc(r.step)}/${enc(r.run)}`, "btn small", "發生什麼事"));
    }
    return li;
  });
  const plan = schedulePanels(q.schedule, send);
  const busy = q.running.length > 0;
  return {
    now: [h("h1", "", busy ? "正在訓練與計算" : "目前沒有工作"),
      ...(busy ? q.running.map((r) => runningCard(r, q.titles, q.pipeline)) : [h("p", "empty", "伺服器空閒，可以開始新的重建。")]),
      plan.running, scripts.length ? section("從終端機啟動的工作", h("ul", "rows panel", ...scripts)) : null],
    next: [plan.next, queued.length ? section("舊網站送出的工作", h("ul", "rows panel", ...queued)) : null],
    past: [section("最近完成的步驟", recent.length ? h("ul", "rows panel", ...recent) : h("p", "empty", "還沒有完成的步驟。")),
      plan.history],
    machine: [section("伺服器", systemList(q.system), gpuNote(q.system))],
  };
}

export async function queuePage(root, args, signal) {
  const bodies = { now: h("div", ""), next: h("div", ""), past: h("div", ""), machine: h("div", "machine") };
  const stale = h("p", "stale", "");
  stale.hidden = true;
  stale.setAttribute("role", "status");
  const problem = h("p", "problem", "");
  problem.hidden = true;
  problem.setAttribute("role", "alert");
  const curves = curvePanel(signal);               // 不在 bodies 裡：每 5 秒的更新不會重畫曲線
  let turn = 0;                                    // 較早送出、較晚回來的內容不覆蓋新的
  const refresh = async () => {
    const mine = turn += 1;
    const q = await getJSON("/api/next/queue", signal);
    if (mine !== turn) return;
    world.busy = q.running.length > 0;
    curves.show(q.running.find((r) => r.step === "train") || null);
    const content = queueContent(q, send);
    const key = root.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    // 只換各段裡的內容，不影響捲動位置；重畫後把鍵盤焦點放回同一個按鈕
    for (const [name, body] of Object.entries(bodies)) body.replaceChildren(...content[name].filter(Boolean));
    if (key) [...root.querySelectorAll("[data-key]")].find((b) => b.dataset.key === key)?.focus({ preventScroll: true });
    stale.hidden = true;
  };
  const send = async (url, data, question) => {
    if (question && !confirm(question)) return;
    problem.hidden = true;
    try {
      await postJSON(url, data, signal);
    } catch (e) {
      if (signal.aborted) return;
      problem.textContent = `沒有完成：${e.message}`;
      problem.hidden = false;
    }
    await refresh().catch(() => {});               // 連不上時由下一次自動更新說明
  };
  await refresh();
  flow(root, [["進行中", bodies.now, curves.el, notifyButton()], ["接下來", bodies.next],
    ["紀錄", bodies.past], ["伺服器", bodies.machine]]
    .map(([name, ...body]) => ({ name, world: "off", el: screen("wide", ...body) })), signal);
  root.append(h("div", "toasts", stale, problem));   // 固定在畫面下方：捲到哪一段都看得到
  const tick = async () => {
    try {
      if (!document.hidden) await refresh();       // 分頁在背景時不更新
    } catch (e) {
      if (signal.aborted) return;
      stale.textContent = "暫時連不上伺服器，畫面是上一次的內容。會自動重試。";
      stale.hidden = false;
    }
    if (!signal.aborted) timer = setTimeout(tick, POLL_MS);
  };
  let timer = setTimeout(tick, POLL_MS);
  signal.addEventListener("abort", () => clearTimeout(timer));
}

// ================================================================ 結果
const STATE_TEXT = { ok: "達標", warn: "提醒", fail: "未達標" };
const STATE_ORDER = { fail: 0, warn: 1, ok: 2 };

function highlight(x) {
  return h("article", "panel stat",
    h("h3", "", x.title),
    h("p", "value", x.value),
    h("p", "meta", x.meaning),
    STATE_TEXT[x.state] ? h("span", `tag ${x.state}`, STATE_TEXT[x.state]) : null);
}

function checkItem(c) {
  return h("li", "check",
    h("div", "check-head", h("strong", "", c.title), h("span", `tag ${c.state}`, STATE_TEXT[c.state])),
    c.meaning ? h("p", "", c.meaning) : null,
    c.detail ? h("p", "meta", c.detail) : null);
}

function photoButton(image) {
  const b = h("button", "thumb");
  b.type = "button";
  b.dataset.photo = fileURL(image.path);
  b.setAttribute("aria-label", `放大：${image.title}`);
  const img = h("img");
  img.src = b.dataset.photo;
  img.alt = "";
  img.loading = "lazy";
  b.append(img, h("span", "", image.title));
  return b;
}

function stepDetails(s) {
  const checks = [...s.checks].sort((a, b) => STATE_ORDER[a.state] - STATE_ORDER[b.state]);
  const issues = checks.filter((c) => c.state !== "ok");
  const good = checks.filter((c) => c.state === "ok");
  const nFail = issues.filter((c) => c.state === "fail").length;
  const summary = nFail ? `${nFail} 項未達標` : issues.length ? `${issues.length} 項提醒` : "全部達標";
  const d = h("details", "panel step",
    h("summary", "", h("span", "step-title", s.title), h("span", "meta", duration(s.seconds)),
      checks.length ? h("span", `tag ${nFail ? "fail" : issues.length ? "warn" : "ok"}`, summary) : null),
    h("p", "", s.what));
  if (issues.length) d.append(h("ul", "checks", ...issues.map(checkItem)));
  if (good.length) {
    d.append(h("details", "good", h("summary", "", `達標的 ${good.length} 項`), h("ul", "checks", ...good.map(checkItem))));
  }
  if (s.images.length) d.append(h("div", "thumbs", ...s.images.map(photoButton)));
  return d;
}

function trainingTable(trainings) {
  const head = ["日期", "影像張數", "還原度 PSNR ↑", "相似度 SSIM ↑", "差異 LPIPS ↓", "模型點數", "訓練花費"];
  const table = h("table", "", h("thead", "", h("tr", "", ...head.map((x) => {
    const th = h("th", "", x);
    th.scope = "col";
    return th;
  }))));
  table.append(h("tbody", "", ...trainings.map((t) => h("tr", t.current ? "current" : "",
    h("td", "", when(t.created), t.current ? h("span", "tag ok", "目前使用") : null),
    h("td", "", String(t.n_images ?? "—")),
    h("td", "", number(t.psnr, 2)), h("td", "", number(t.ssim, 3)), h("td", "", number(t.lpips, 3)),
    h("td", "", t.num_gaussians ? `${(t.num_gaussians / 1e4).toFixed(0)} 萬` : "—"),
    h("td", "", duration(t.train_minutes == null ? null : t.train_minutes * 60))))));
  const wrap = h("div", "table-wrap panel", table);
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", "每次訓練的比較，可以左右捲動");
  return wrap;
}

// 地板上每個點的大小；由瀏覽器從目前的模型算出（cloud.js 的 floorDetail），點雲載入完才有
function detailBands(rows) {
  const most = Math.max(...rows.map((r) => r.mm));
  return h("dl", "bands", ...rows.map((r) => {
    const line = h("div", "", h("dt", "", `${r.from}–${r.to} m`), h("dd", "", h("span", "fill"), `${r.mm.toFixed(0)} mm`));
    const t = Math.min(r.from / 3, 1);             // 這一圈中間的顏色，同 cloud.js 著色器的 smoothstep(0.5, 3.5, 距離)
    line.style.setProperty("--size", String(r.mm / most));
    line.style.setProperty("--far", `${Math.round(t * t * (3 - 2 * t) * 100)}%`);
    return line;
  }));
}

function detailItem(place) {
  if (!place?.isRoom || !world.cloud) return null;
  const body = h("div", "", h("p", "empty", "正在讀取模型…"));
  const mine = world.detail;
  mine.then((rows) => {
    if (rows.length < 2) {
      body.replaceChildren(h("p", "empty", "沒有足夠的地板資料可以比較。"));
      return;
    }
    const last = rows.at(-1);
    const times = last.mm / rows[0].mm;
    body.replaceChildren(detailBands(rows), times < 1.5 ? "" : h("p", "advice",
      `離標定板 ${last.from} 公尺外的點，是標定板旁邊的 ${times.toFixed(1)} 倍大。可以走近外圍的牆面和家具，再補拍一次。`));
  });
  return { name: "清晰度", view: () => world.cloud.detail(0.2), el: screen("", h("h2", "", "哪裡清楚，哪裡模糊"),
    h("p", "", "數字是地板上每個點的大小，越小越清楚。左邊是離標定板的距離，顏色和背景的點雲相同。"), body) };
}

export async function resultsPage(root, args, signal) {
  const [{ scenes }, { scenes: models }] = await Promise.all([
    getJSON("/api/next/results", signal), getJSON("/api/next/scenes", signal)]);
  if (!scenes.length) {
    flow(root, [{ name: "概況", world: "off", el: screen("", pageHead("我的場景", "還沒有任何結果。"),
      h("p", "actions", link("#/build", "btn primary", "新增重建"))) }], signal);
    return;
  }
  const scene = args[0] || models[0]?.scene || scenes[0].scene;       // 沒有指定時：最新匯出的場景
  const [r, v, place] = await Promise.all([getJSON(`/api/next/results/${enc(scene)}`, signal),
    getJSON(`/api/next/versions/${enc(scene)}`, signal), openScene(scene, signal)]);
  const bars = timeBars(r.steps);
  const hasModel = models.some((m) => m.scene === scene);
  // 第一次重建完成、還沒選定版本時，每一步都沒有「目前採用的結果」（M11b）
  const undecided = !hasModel && v.versions.length > 0;
  const lead = undecided ? "重建好了，還沒有選定要使用的版本。先進去看看，滿意再到「版本」按「使用這個版本」。"
    : `${r.total_s === null ? "" : `整個重建花了 ${duration(r.total_s)}。`}${
      r.missing.length ? `還沒有完成：${r.missing.join("、")}。` : ""}`;
  const gallery = compareGallery(scene, r.shots);
  // 換版本後整頁重新讀取，背景的點雲也跟著換
  const versions = versionsPanel(scene, v, () => window.dispatchEvent(new Event("hashchange")));
  const places = placesItem(place);
  const training = r.trainings.find((t) => t.current);
  const name = shortName(r.title);
  const orbit = () => world.cloud?.overview(0.24);
  const dim = (title, el) => (el ? { name: title, world: "dim", view: orbit, el: screen("wide", el) } : null);
  const goTo = flow(root, [
    { name: "概況", view: orbit, el: screen("title", scenePills("#/results/", scenes, scene),
      h("h1", name.length > 6 ? "long" : "", name),
      h("p", "", lead),
      h("p", "actions", hasModel ? link(`/viewer/?scene=${enc(scene)}&home=1`, "btn primary big", "進入 3D") : null,
        undecided ? button("看版本", "btn primary big", () => goTo("版本")) : null,
        link(`#/build/${enc(scene)}`, "btn", "調整參數重建"), link(`#/how/${enc(scene)}`, "btn", "看製作過程")),
      r.highlights.length ? h("div", "stats", ...r.highlights.map(highlight)) : null) },
    dim("比較", gallery),
    detailItem(place),
    qualityItem(scene, v.versions.find((x) => x.current)?.run, place?.corners, signal),
    places,
    dim("版本", versions),
    dim("花費時間", bars ? section("時間花在哪裡", bars) : null),
    dim("每一步", r.steps.length ? section("每一步的結果",
      h("p", "sub", "「未達標」代表低於本專題設定的標準，模型通常仍然可以觀看；點開可以看原因。"),
      ...r.steps.map(stepDetails)) : null),
    dim("訓練紀錄", r.trainings.length ? section("每次訓練的比較",
      h("p", "sub", "箭頭向上代表越高越好，向下代表越低越好。每次用來檢查的影像可能不同，差距很小時不代表真的有差別。"),
      trainingTable(r.trainings), training ? curveButton(scene, training.run) : null) : null),
  ], signal);
  placeKeys(places, goTo, signal);
}

// ================================================================ 資料
function sessionRow(s) {
  const size = s.duration_s ? duration(s.duration_s) : s.groups ? `${s.groups} 組照片` : "";
  const detail = [s.mode === "video" ? "錄影" : "照片", size, s.cameras ? `${s.cameras} 台相機` : "", bytes(s.bytes),
    s.ended ? "" : "沒有正常結束的紀錄"].filter(Boolean).join(" · ");
  const li = row(shotTime(s.created), detail, s.ingested ? "已匯入" : "尚未匯入", s.ingested ? "ok" : "");
  if (s.contact_sheet) {
    const b = h("button", "btn", "看縮圖");
    b.type = "button";
    b.dataset.photo = fileURL(s.contact_sheet);
    b.setAttribute("aria-label", `${shotTime(s.created)} 的拍攝內容縮圖`);
    li.append(b);
  }
  return li;
}

export async function dataPage(root, args, signal) {
  const { scenes } = await getJSON("/api/next/data", signal);
  const total = scenes.reduce((a, g) => a + g.bytes, 0);
  flow(root, [
    { name: "開始", world: "off", el: screen("", pageHead("錄影資料", scenes.length
      ? `伺服器上有 ${scenes.length} 個場景的錄影與照片，共 ${bytes(total)}。`
      : "伺服器上還沒有資料。從樹莓派下載後會出現在這裡。")) },
    ...scenes.map((g) => ({ name: shortName(g.title), world: "off", el: screen("wide", section(g.title,
      h("p", "sub", `${g.scene} · ${g.sessions.length} 份 · 共 ${bytes(g.bytes)}　`,
        g.has_config ? link(`#/results/${enc(g.scene)}`, "", "查看重建結果") : null, "　",
        g.has_config ? link(`#/build/${enc(g.scene)}`, "", "用這些資料重建") : null, "　",
        link(`#/new/${enc(g.scene)}`, "", "建立新場景")),
      h("ul", "rows panel", ...g.sessions.map(sessionRow)))) })),
  ], signal);
}

// ================================================================ 參數說明
const LEVELS = [["common", "常用"], ["advanced", "進階"], ["standard", "品質標準"], ["experiment", "實驗工具"], ["", "全部"]];
const LEVEL_NOTE = {
  common: "大部分情況只需要調整這些。", advanced: "預設值適合大多數場景，有特別需要時再調整。",
  standard: "這些數字只用來判斷結果有沒有達標，不會改變模型，所以網站上不能修改。",
  experiment: "用來比較不同做法，不影響正式結果。", "": "",
};

function valueText(p) {
  if (!p.has_default) return "每個場景各自設定";
  if (p.default === null) return p.kind === "structure" ? "見設定檔" : "空白";
  if (p.kind === "bool") return p.default ? "開" : "關";
  if (Array.isArray(p.default)) return p.default.length ? p.default.join("、") : "空白";
  return String(p.default);
}

function paramItem(p) {
  const facts = h("dl", "facts");
  const add = (k, v) => { if (v) facts.append(h("div", "", h("dt", "", k), h("dd", "", v))); };
  add("調高", p.up);
  add("調低", p.down);
  add("開啟", p.enabled);
  add("關閉", p.disabled);
  for (const [k, v] of Object.entries(p.options || {})) add(k, v);
  add("建議範圍", p.range);
  add("目前預設", valueText(p));
  add("影響", p.affects.join("、"));
  if (p.level !== "standard") add("改了之後", `從「${p.rerun_title}」開始重跑`);
  return h("article", "panel param", h("h3", "", p.name), h("p", "", p.what), facts, h("p", "meta key", p.key));
}

export async function paramsPage(root, args, signal) {
  const { sections } = await getJSON("/api/next/params", signal);
  let level = "common";
  const list = h("div", "");
  const count = h("p", "sub", "");
  count.setAttribute("role", "status");
  const search = h("input", "search");
  search.type = "search";
  search.placeholder = "搜尋，例如：時間、模糊、張數";
  search.setAttribute("aria-label", "搜尋參數");
  const buttons = LEVELS.map(([id, text]) => {
    const b = h("button", "pill", text);
    b.type = "button";
    b.addEventListener("click", () => { level = id; draw(); });
    return [id, b];
  });

  // 搜尋時不限分類：使用者不會知道要找的參數在哪一類
  function draw() {
    const q = search.value.trim().toLowerCase();
    for (const [id, b] of buttons) b.setAttribute("aria-pressed", String(!q && id === level));
    const match = (p) => (q ? [p.name, p.what, p.up, p.down, p.enabled, p.disabled, p.key, p.affects.join(" ")]
      .join(" ").toLowerCase().includes(q) : !level || p.level === level);
    const shown = sections.map((s) => [s, s.params.filter(match)]).filter(([, ps]) => ps.length);
    const n = shown.reduce((a, [, ps]) => a + ps.length, 0);
    count.textContent = q ? `找到 ${n} 個參數` : `${n} 個參數。${LEVEL_NOTE[level]}`;
    list.replaceChildren(...shown.map(([s, ps]) => section(s.title, s.note ? h("p", "sub", s.note) : null,
      h("div", "params", ...ps.map(paramItem)))));
  }

  search.addEventListener("input", draw);
  root.replaceChildren(
    pageHead("參數說明", "每個參數是做什麼用的、調高或調低會怎樣。不確定時，保持預設值就好。"),
    h("div", "tools", search, h("div", "pills", ...buttons.map(([, b]) => b))), count, list);
  draw();
}
