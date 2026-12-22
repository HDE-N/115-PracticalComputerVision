// 新網站的排程、結果、資料、參數說明頁（M10b）。每頁是 async (root, args, signal)，由 app.js 呼叫。
// 首頁、挑戰、原理在 showcase.js（M10e），建立頁在 build.js（M10c-1）。
// 資料格式見 webui/preview.py、webui/overview.py、webui/param_help.py。
// M10c-1（2026-12-22）：排程頁可以操作、結果頁列出版本（內容在 build.js）；共用的小元件移到 dom.js。
// 程式來源：③ 自行撰寫（2026-12-20）

import { schedulePanels, versionsPanel } from "./build.js";
import { bytes, duration, fileURL, getJSON, h, link, number, pageHead, postJSON, row, scenePills, section,
  when } from "./dom.js";
import { compareGallery, timeBars } from "./showcase.js";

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

function runningCard(r, titles) {
  const percent = r.progress === null ? null : `${(r.progress * 100).toFixed(r.progress < 0.1 ? 1 : 0)}%`;
  return h("article", "panel job",
    h("p", "meta", titles[r.scene] || r.scene, r.index ? ` · 第 ${r.index} 步，共 ${r.n_steps} 步` : ""),
    h("div", "job-title", h("h3", "", r.doing), percent ? h("span", "percent", percent) : null),
    r.progress === null ? null : bar(r.progress, r.doing),
    h("p", "", r.message || (r.stage ? `目前：${r.stage}` : "準備中")),
    h("p", "meta", `已執行 ${duration(r.elapsed_s)}`, r.note ? ` · ${r.note}` : ""));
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
  const recent = q.recent.map((r) =>
    row(`${r.title}：${t(r.scene)}`, `${when(r.created)} 開始，花了 ${duration(r.seconds)}`, r.status_text, STATUS_STATE[r.status]));
  return [
    section("正在執行", ...(q.running.length ? q.running.map((r) => runningCard(r, q.titles))
      : [h("p", "empty", "目前沒有執行中的步驟。")])),
    scripts.length ? section("從終端機啟動的工作", h("ul", "rows panel", ...scripts)) : null,
    ...schedulePanels(q.schedule, send),
    queued.length ? section("舊網站送出的工作", h("ul", "rows panel", ...queued)) : null,
    section("最近完成的步驟", recent.length ? h("ul", "rows panel", ...recent) : h("p", "empty", "還沒有完成的步驟。")),
    section("伺服器狀態", systemList(q.system)),
  ].filter(Boolean);
}

export async function queuePage(root, args, signal) {
  const body = h("div", "");
  const stale = h("p", "stale", "");
  stale.hidden = true;
  stale.setAttribute("role", "status");
  const problem = h("p", "problem", "");
  problem.hidden = true;
  problem.setAttribute("role", "alert");
  let turn = 0;                                    // 較早送出、較晚回來的內容不覆蓋新的
  const refresh = async () => {
    const mine = turn += 1;
    const content = queueContent(await getJSON("/api/next/queue", signal), send);
    if (mine !== turn) return;
    const key = body.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    body.replaceChildren(...content);              // 重畫後把鍵盤焦點放回同一個按鈕
    if (key) [...body.querySelectorAll("[data-key]")].find((b) => b.dataset.key === key)?.focus();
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
  root.replaceChildren(pageHead("排程", "現在做到哪裡、接下來要做什麼。每 5 秒自動更新。"), stale, problem, body);
  const tick = async () => {
    try {
      if (!document.hidden) await refresh();       // 分頁在背景時不更新
    } catch (e) {
      if (signal.aborted) return;
      stale.textContent = "暫時連不上伺服器，下面是上一次的內容。會自動重試。";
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

export async function resultsPage(root, args, signal) {
  const [{ scenes }, { scenes: models }] = await Promise.all([
    getJSON("/api/next/results", signal), getJSON("/api/next/scenes", signal)]);
  if (!scenes.length) {
    root.replaceChildren(pageHead("重建結果", "還沒有任何結果。"));
    return;
  }
  const scene = args[0] || models[0]?.scene || scenes[0].scene;       // 沒有指定時：最新匯出的場景
  const [r, v] = await Promise.all([getJSON(`/api/next/results/${enc(scene)}`, signal),
    getJSON(`/api/next/versions/${enc(scene)}`, signal)]);
  const bars = timeBars(r.steps);
  const hasModel = models.some((m) => m.scene === scene);
  const total = r.total_s === null ? "" : `整個重建花了 ${duration(r.total_s)}。`;
  root.replaceChildren(
    scenePills("#/results/", scenes, scene),
    pageHead(r.title, `${total}${r.missing.length ? `還沒有完成：${r.missing.join("、")}。` : ""}`),
    h("p", "actions", hasModel ? link(`/viewer/?scene=${enc(scene)}&home=1`, "btn primary", "進入 3D 場景") : null,
      link(`#/build/${enc(scene)}`, "btn", "調整參數重建"), link(`#/how/${enc(scene)}`, "btn", "看製作過程")),
    r.highlights.length ? h("section", "stats", ...r.highlights.map(highlight)) : "",
    compareGallery(scene, r.shots) || "",
    versionsPanel(scene, v, () => resultsPage(root, args, signal)) || "",
    bars ? section("時間花在哪裡", bars) : "",
    section("每一步的結果", h("p", "sub", "「未達標」代表低於本專題設定的標準，模型通常仍然可以觀看；點開可以看原因。"),
      ...r.steps.map(stepDetails)));
  if (r.trainings.length) {
    root.append(section("每次訓練的比較",
      h("p", "sub", "箭頭向上代表越高越好，向下代表越低越好。每次用來檢查的影像可能不同，差距很小時不代表真的有差別。"),
      trainingTable(r.trainings)));
  }
}

// ================================================================ 資料
function sessionRow(s) {
  const size = s.duration_s ? duration(s.duration_s) : s.groups ? `${s.groups} 組照片` : "";
  const detail = [s.mode === "video" ? "錄影" : "照片", size, s.cameras ? `${s.cameras} 台相機` : "", bytes(s.bytes),
    s.ended ? "" : "沒有正常結束的紀錄"].filter(Boolean).join(" · ");
  const li = row(when(s.created), detail, s.ingested ? "已匯入" : "尚未匯入", s.ingested ? "ok" : "");
  if (s.contact_sheet) {
    const b = h("button", "btn", "看縮圖");
    b.type = "button";
    b.dataset.photo = fileURL(s.contact_sheet);
    b.setAttribute("aria-label", `${when(s.created)} 的拍攝內容縮圖`);
    li.append(b);
  }
  return li;
}

export async function dataPage(root, args, signal) {
  const { scenes } = await getJSON("/api/next/data", signal);
  root.replaceChildren(
    pageHead("資料", "伺服器上的錄影與照片。可以選擇資料、調整參數並重建。"),
    ...(scenes.length ? scenes.map((g) => section(g.title,
      h("p", "sub", `${g.scene} · ${g.sessions.length} 份 · 共 ${bytes(g.bytes)}　`,
        link(`#/results/${enc(g.scene)}`, "", "查看重建結果"), "　",
        link(`#/build/${enc(g.scene)}`, "", "用這些資料重建")),
      h("ul", "rows panel", ...g.sessions.map(sessionRow))))
      : [h("p", "note", "伺服器上還沒有資料。從樹莓派下載後會出現在這裡。")]));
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
