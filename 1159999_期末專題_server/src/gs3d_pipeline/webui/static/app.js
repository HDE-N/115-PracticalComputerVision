/*
  gs3d 網頁介面（M8a、M8b）：讀 /api/… 的 JSON 組成頁面（docs/webui.md、docs/api.md 第 5、6 節）。
  - 網址用 #/… 切換；畫面上有東西在執行時每 2 秒自動更新（保留捲動位置與展開的區塊）。
  - 所有文字都先跳脫再放進 HTML；summary.md 自己轉換標題、表格、清單（M8a 決定 4，不用外部套件）。
  - M8b：工作頁、執行頁（流程、單一步驟：先試跑或預覽指令，再確認執行）、流程接續、採用 run；
    送出一律 POST JSON 並帶 X-Gs3d: 1（docs/webui.md 第 4 節）。執行頁不自動更新，以免清掉填到一半的表單。
  程式來源：③ 自行撰寫（M8a、M8b，2026-12-16，PLAN.md 第 5.14、5.15 節）
*/
"use strict";

const app = document.getElementById("app");
const refreshState = document.getElementById("refresh-state");
const POLL_MS = 2000;
let timer = null;        // 自動更新的計時器
let token = 0;           // 換頁或重新整理後，丟棄舊請求的結果
let doctorHtml = "";     // 系統頁 doctor 的結果（自動更新時保留）

// ---------------------------------------------------------------- 小工具
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
function esc(v) { return String(v ?? "").replace(/[&<>"']/g, (c) => ESC[c]); }
function enc(s) { return encodeURIComponent(s); }

async function api(path) {
  const res = await fetch(path, { cache: "no-store" });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}（${path}）`);
  return body;
}

async function post(path, data) {
  const res = await fetch(path, {
    method: "POST", cache: "no-store", body: JSON.stringify(data),
    headers: { "Content-Type": "application/json", "X-Gs3d": "1" },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `HTTP ${res.status}（${path}）`);
  return body;
}

function fmt(v) {
  if (v === null || v === undefined) return "—";
  if (typeof v === "number") {
    if (Number.isInteger(v)) return v.toLocaleString("en-US");
    return Math.abs(v) >= 1000 ? v.toFixed(1) : String(Number(v.toPrecision(4)));
  }
  if (Array.isArray(v)) return v.map(fmt).join(" / ");
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}
function when(iso) { return iso ? esc(String(iso).replace("T", " ")) : "—"; }
function mb(bytes) { return bytes == null ? "—" : `${(bytes / 1e6).toFixed(1)} MB`; }
function gb(bytes) { return `${(bytes / 1e9).toFixed(1)} GB`; }
function dur(s) {
  if (s == null) return "—";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = Math.round(s % 60);
  return h ? `${h} 小時 ${m} 分` : (m ? `${m} 分 ${r} 秒` : `${r} 秒`);
}
function chip(cls, text) { return `<span class="chip ${cls}">${esc(text)}</span>`; }
function tag(text) { return chip("tag", text); }
const TYPE_TEXT = { object: "物品", room: "教室", outdoor: "建築外觀" };

const RUN_STATUS = {
  passed: ["ok", "通過"], running: ["run", "執行中"], interrupted: ["off", "中斷"], error: ["bad", "錯誤"],
  dry_run: ["off", "試跑"], unknown: ["off", "未知"],
};
function runChip(r) {
  if (r.status === "failed") return r.adopted ? chip("warn", "未過品質門檻（已採用）") : chip("bad", "未通過");
  const [cls, text] = RUN_STATUS[r.status] || ["off", r.status];
  return chip(cls, text);
}
const PIPE_STATE = {
  passed: ["ok", "全部通過"], passed_with_warnings: ["warn", "通過（有未過的品質門檻）"], running: ["run", "執行中"],
  failed: ["bad", "停止（必要條件未過）"], error: ["bad", "錯誤"], interrupted: ["off", "中斷"],
};
function pipeChip(state) { const [cls, text] = PIPE_STATE[state] || ["off", state || "未知"]; return chip(cls, text); }
const STEP_RESULT = {
  passed: ["ok", "通過"], warned: ["warn", "未過品質門檻（流程自動採用）"], failed: ["bad", "未通過"],
  error: ["bad", "錯誤"], running: ["run", "執行中"], interrupted: ["off", "中斷"],
};
function resultChip(status) { const [cls, text] = STEP_RESULT[status] || ["off", status || "—"]; return chip(cls, text); }
const JOB_STATE = { queued: ["off", "排隊中"], running: ["run", "執行中"], cancelled: ["off", "已取消"], lost: ["bad", "工作程序消失"] };
function jobChip(j) {
  if (j.state === "finished") {
    const cls = j.exit_code === 0 ? "ok" : (j.exit_code === 2 ? "warn" : "bad");
    return chip(cls, j.exit_text || `結束碼 ${j.exit_code}`);
  }
  const [cls, text] = JOB_STATE[j.state] || ["off", j.state || "未知"];
  return chip(cls, j.state === "running" && j.stop_requested ? "停止中" : text);
}
const KIND_TEXT = { pipeline: "流程", resume: "流程接續", step: "單一步驟", adopt: "採用" };
function jobKind(j) { return esc(KIND_TEXT[j.kind] || j.kind) + (j.dry_run ? "（試跑）" : ""); }
function jobResult(d) {
  return `<p>${jobChip(d)} <a href="#/job/${enc(d.job)}">${esc(d.job)}</a>　<code>${esc(d.command)}</code></p>`
    + `<pre>${esc((d.log || []).join("\n")) || "（沒有輸出）"}</pre>`;
}

function progressBar(frac) {
  const pct = Math.max(0, Math.min(1, Number(frac) || 0)) * 100;
  return `<span class="bar"><div style="width:${pct.toFixed(1)}%"></div></span> ${pct.toFixed(0)}%`;
}
function metricsText(m) {
  return Object.entries(m || {}).map(([k, v]) => `${esc(k)} = ${esc(fmt(v))}`).join("<br>");
}
const FILE_OK = /\.(jpe?g|png|csv|md|json|txt|log)$/i;     // 與後端 FILE_SUFFIXES 相同
function fileLink(path) { return FILE_OK.test(path) ? `<a href="/files/${path.split("/").map(enc).join("/")}" target="_blank">${esc(path)}</a>` : esc(path); }
function jsonBlock(key, title, data) {
  return `<details data-key="${esc(key)}"><summary>${esc(title)}</summary><pre>${esc(JSON.stringify(data, null, 2))}</pre></details>`;
}

// ---------------------------------------------------------------- summary.md（標題、表格、清單、段落）
function inline(s) {
  return esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>");
}
function mdTable(rows) {
  const cells = (r) => r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  const body = rows.map(cells).filter((cs) => !cs.every((c) => /^:?-{2,}:?$/.test(c)));
  if (!body.length) return "";
  const [head, ...rest] = body;
  return "<table><tr>" + head.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr>"
    + rest.map((cs) => "<tr>" + cs.map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>").join("") + "</table>";
}
function md(text) {
  const lines = String(text).split("\n");
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const ln = lines[i];
    let m;
    if (/^\s*\|/.test(ln)) {
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(lines[i++]);
      out.push(mdTable(rows));
    } else if ((m = /^(#{1,6})\s+(.*)$/.exec(ln))) {
      out.push(`<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`);
      i++;
    } else if (/^\s*[-*]\s+/.test(ln)) {
      const items = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const mm = /^(\s*)[-*]\s+(.*)$/.exec(lines[i++]);
        items.push(`<li style="margin-left:${mm[1].length * 8}px">${inline(mm[2])}</li>`);
      }
      out.push(`<ul>${items.join("")}</ul>`);
    } else if (!ln.trim()) {
      i++;
    } else {
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^\s*(\||#|[-*]\s)/.test(lines[i])) para.push(inline(lines[i++]));
      out.push(`<p>${para.join("<br>")}</p>`);
    }
  }
  return out.join("\n");
}

// ---------------------------------------------------------------- 場景列表
async function pageScenes() {
  const cat = await api("/api/catalog");
  let live = false;
  const rows = cat.scenes.map((sc) => {
    const chips = sc.steps.filter((st) => !st.experimental).map((st) => {
      if (st.runs.some((r) => r.status === "running")) live = true;
      const lr = st.runs.find((r) => r.run === st.latest);
      return `<span title="${esc(st.title)}">${esc(st.step)} ${lr ? runChip(lr) : chip("off", "無 latest")}</span>`;
    }).join(" ");
    if (sc.pipelines.some((p) => p.state === "running")) live = true;
    const wm = sc.web_model ? `<a href="#/model/${enc(sc.name)}">${mb(sc.web_model.splat_bytes)}</a>` : "—";
    const err = sc.config_error ? ' <span class="error">設定錯誤</span>' : (sc.has_config ? "" : ' <span class="muted">（沒有設定檔）</span>');
    return `<tr><td><a href="#/scene/${enc(sc.name)}">${esc(sc.name)}</a></td><td>${esc(TYPE_TEXT[sc.type] || sc.type || "—")}</td>`
      + `<td>${esc(sc.description)}${err}</td><td><div class="steps-chips">${chips}</div></td><td>${wm}</td></tr>`;
  });
  const html = `<h1>場景</h1><table><tr><th>場景</th><th>類型</th><th>說明</th><th>各步驟的 latest</th><th>網頁模型</th></tr>`
    + `${rows.join("")}</table>`;
  return { html, live };
}

// ---------------------------------------------------------------- 場景
async function pageScene(name) {
  const cat = await api(`/api/catalog?scene=${enc(name)}`);
  const sc = cat.scenes[0];
  let live = sc.pipelines.some((p) => p.state === "running");
  const warns = [];
  const stepRows = sc.steps.map((st) => {
    if (st.runs.some((r) => r.status === "running")) live = true;
    const lr = st.runs.find((r) => r.run === st.latest);
    if (lr && lr.failed_checks.length) warns.push(`<li>${esc(st.title)}（${esc(lr.run)}）：${esc(lr.failed_checks.join("、"))}</li>`);
    const runLink = (r) => `<a href="#/run/${enc(st.step)}/${enc(sc.name)}/${enc(r.run)}">${esc(r.run)}</a>`;
    const all = [...st.runs].reverse().map((r) => `<tr><td>${runLink(r)}${r.is_latest ? " " + tag("latest") : ""}`
      + `${r.imported ? " " + tag("匯入") : ""}</td><td>${runChip(r)}</td><td>${when(r.created)}</td>`
      + `<td>${metricsText(r.metrics)}</td><td>${esc(r.failed_checks.join("、"))}${r.error ? `<span class="error">${esc(r.error)}</span>` : ""}</td></tr>`).join("");
    return `<tr><td>${esc(st.title)}<br><span class="muted">${esc(st.step)}</span></td>`
      + `<td>${lr ? runLink(lr) : '<span class="muted">無 latest</span>'}</td><td>${lr ? runChip(lr) : ""}</td>`
      + `<td>${lr ? when(lr.created) : ""}</td><td>${lr ? metricsText(lr.metrics) : ""}</td>`
      + `<td><details data-key="runs-${esc(st.step)}"><summary>全部 ${st.runs.length} 個</summary>`
      + `<table><tr><th>run</th><th>狀態</th><th>建立</th><th>主要指標</th><th>未過的檢查</th></tr>${all}</table></details></td></tr>`;
  }).join("");
  const pipes = [...sc.pipelines].reverse().map((p) => `<tr><td><a href="#/pipeline/${enc(sc.name)}/${enc(p.run)}">${esc(p.run)}</a></td>`
    + `<td>${pipeChip(p.state)}</td><td>${esc((p.steps || []).join(" → "))}</td><td>${esc(p.stopped_at || "")}</td>`
    + `<td>${when(p.created)}</td><td>${when(p.finished)}</td></tr>`).join("");
  const model = sc.web_model ? ` <a href="#/model/${enc(sc.name)}">看網頁模型（${mb(sc.web_model.splat_bytes)}）</a>` : "";
  const html = `<p><a href="#/">場景</a> / ${esc(sc.name)}</p>`
    + `<h1>${esc(sc.name)} <span class="muted">${esc(TYPE_TEXT[sc.type] || sc.type || "")}</span></h1>`
    + `<p>${esc(sc.description)}${model}</p>`
    + (sc.has_config && !sc.config_error ? `<p><a href="#/exec/${enc(sc.name)}">▶ 執行流程或步驟</a></p>` : "")
    + (sc.config_error ? `<p class="error">設定錯誤：${esc(sc.config_error)}</p>` : "")
    + (warns.length ? `<h2>latest 中未過的品質門檻</h2><ul>${warns.join("")}</ul>` : "")
    + `<h2>步驟</h2><table><tr><th>步驟</th><th>latest</th><th>狀態</th><th>建立</th><th>主要指標</th><th>歷史 run</th></tr>${stepRows}</table>`
    + `<h2>流程</h2>` + (pipes ? `<table><tr><th>流程 run</th><th>狀態</th><th>步驟</th><th>停在</th><th>開始</th><th>結束</th></tr>${pipes}</table>`
      : '<p class="muted">沒有流程紀錄</p>');
  return { html, live };
}

// ---------------------------------------------------------------- run
const evCache = { key: null, next: 0, events: [], chain: Promise.resolve() };
function loadEvents(base) {
  // 只往下讀新增的事件（docs/api.md 第 2 節）；串起來執行，避免同時兩次讀取重複加入
  evCache.chain = evCache.chain.catch(() => {}).then(async () => {
    if (evCache.key !== base) Object.assign(evCache, { key: base, next: 0, events: [] });
    for (let k = 0; k < 50; k++) {
      const r = await api(`${base}/events?after=${evCache.next}`);
      evCache.events.push(...r.events);
      const more = r.events.length > 0 && r.next > evCache.next;
      evCache.next = r.next;
      if (!more || r.events.length < 2000) break;
    }
    if (evCache.events.length > 5000) evCache.events = evCache.events.slice(-5000);
    return evCache.events;
  });
  return evCache.chain;
}

function checksTable(checks) {
  if (!checks) return '<p class="muted">沒有 checks.json</p>';
  const rows = (checks.checks || []).map((c) => {
    const cls = c.ok ? "ok" : (c.warn_only ? "warn" : "bad");
    const res = c.ok ? "通過" : (c.warn_only ? "提醒" : "未過");
    const kind = c.required ? "必要條件" : (c.warn_only ? "只提醒" : "品質門檻");
    return `<tr class="${cls}"><td>${esc(c.name)}</td><td class="res">${res}</td><td>${kind}</td><td>${esc(c.detail)}</td></tr>`;
  }).join("");
  return (checks.error ? `<p class="error">錯誤：${esc(checks.error)}</p>` : "")
    + `<table><tr><th>檢查</th><th>結果</th><th>類別</th><th>說明</th></tr>${rows}</table>`;
}

function statsTable(stats) {
  if (!stats) return '<p class="muted">沒有 stats.json</p>';
  const rows = [], nested = [];
  for (const [k, v] of Object.entries(stats)) {
    const simple = v === null || typeof v !== "object" || (Array.isArray(v) && v.length <= 12 && v.every((x) => x === null || typeof x !== "object"));
    if (simple) rows.push(`<tr><td>${esc(k)}</td><td>${esc(fmt(v))}</td></tr>`);
    else nested.push(jsonBlock(`stats-${k}`, k, v));
  }
  return `<table class="kv">${rows.join("")}</table>${nested.join("")}`;
}

function eventLine(e) {
  const rest = Object.entries(e).filter(([k]) => !["ts", "seq", "type"].includes(k))
    .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join("  ");
  return `<tr><td>${esc(String(e.ts || "").slice(11))}</td><td>${esc(e.type)}</td><td>${esc(rest.slice(0, 400))}</td></tr>`;
}

async function pageRun(step, scene, run) {
  const base = `/api/run/${enc(step)}/${enc(scene)}/${enc(run)}`;
  const [d, log, events] = await Promise.all([api(base), api(`${base}/log?tail=300`), loadEvents(base)]);
  const live = d.status === "running";
  const st = d.run_status || {};
  const tags = [d.is_latest && tag("latest"), d.imported && tag("由原資料夾匯入"),
    d.adopted && tag(d.adopted_by === "pipeline" ? "流程自動採用" : "已採用")].filter(Boolean).join(" ");
  const progress = live ? `<p>${progressBar(st.progress)} ${esc(st.stage || "")} ${esc(st.message || "")}</p>` : "";
  const adopt = (d.status === "failed" || d.status === "passed") && !d.is_latest
    ? `<p><button type="button" data-action="adopt" data-step="${esc(step)}" data-scene="${esc(scene)}" data-run="${esc(run)}">`
      + `採用此 run</button> <span class="muted">設為 latest，同 <code>${esc(d.adopt_command)}</code></span></p>`
      + '<div id="adopt-out"></div>' : "";
  const imgs = d.images.map((p) => {
    const url = `/files/${p.split("/").map(enc).join("/")}`;
    return `<figure><a href="${url}" target="_blank"><img loading="lazy" src="${url}" alt=""></a><figcaption>${esc(p.split("/").pop())}</figcaption></figure>`;
  }).join("");
  const timing = d.timing ? `<p>總耗時 ${dur(d.timing.total_s)}</p><table>${Object.entries(d.timing.stages_s || {})
    .map(([k, v]) => `<tr><td>${esc(k)}</td><td class="num">${dur(v)}</td></tr>`).join("")}</table>` : '<p class="muted">沒有 timing.json</p>';
  const outputs = d.outputs.map((o) => `<tr><td>${fileLink(o.path)}</td><td>${esc(o.kind)}</td><td class="num">${o.bytes == null ? "資料夾" : mb(o.bytes)}</td></tr>`).join("");
  const shown = events.filter((e) => e.type !== "progress").slice(-200);
  const html = `<p><a href="#/">場景</a> / <a href="#/scene/${enc(scene)}">${esc(scene)}</a> / ${esc(step)}</p>`
    + `<h1>${esc(d.title)} <span class="muted">${esc(run)}</span></h1>`
    + `<p>${runChip(d)} ${tags} 建立 ${when(d.created)}　結束碼 ${esc(fmt(d.exit_code))}　<span class="muted">${esc(d.path)}</span></p>`
    + progress + adopt
    + `<h2>檢查</h2>${checksTable(d.checks)}`
    + (d.summary_md ? `<h2>摘要</h2><div class="md">${md(d.summary_md)}</div>` : "")
    + (imgs ? `<h2>檢查圖</h2><div class="thumbs">${imgs}</div>` : "")
    + `<h2>數字（stats.json）</h2>${statsTable(d.stats)}`
    + `<h2>耗時</h2>${timing}`
    + (outputs ? `<h2>主要產出</h2><table>${outputs}</table>` : "")
    + `<h2>run.log</h2><p class="muted">共 ${log.total} 行，顯示最後 ${log.lines.length} 行</p><pre>${esc(log.lines.join("\n"))}</pre>`
    + `<h2>事件</h2><details data-key="events"><summary>最近 ${shown.length} 筆（不含進度）</summary>`
    + `<table>${shown.map(eventLine).join("")}</table></details>`
    + (d.manifest ? jsonBlock("manifest", "manifest.json（來源與版本）", d.manifest) : "");
  return { html, live };
}

// ---------------------------------------------------------------- 流程
async function pagePipeline(scene, run) {
  const d = await api(`/api/pipeline/${enc(scene)}/${enc(run)}`);
  const p = d.pipeline || {};
  const st = d.status || {};
  const live = p.state === "running";
  const results = p.results || {};
  const rows = (p.steps || []).map((s) => {
    const r = results[s];
    if (!r) return `<tr><td>${esc(s)}</td><td colspan="4" class="muted">尚未執行</td></tr>`;
    const link = r.run ? `<a href="#/run/${enc(s)}/${enc(scene)}/${enc(r.run)}">${esc(r.run)}</a>` : "—";
    return `<tr><td>${esc(s)}</td><td>${link}</td><td>${resultChip(r.status)}</td><td class="num">${dur(r.seconds)}</td>`
      + `<td>${esc((r.failed_checks || []).join("、"))}</td></tr>`;
  }).join("");
  let progress = "";
  if (live) {
    const cur = d.current || {};
    const curLink = st.current_step && st.current_run
      ? `<a href="#/run/${enc(st.current_step)}/${enc(scene)}/${enc(st.current_run)}">${esc(st.current_step)} ${esc(st.current_run)}</a>` : esc(st.current_step || "");
    progress = `<p>第 ${esc(fmt(st.steps_done))} / ${esc(fmt(st.steps_total))} 步完成；目前 ${curLink}</p>`
      + `<p>${progressBar(cur.progress)} ${esc(cur.stage || "")} ${esc(cur.message || "")}</p>`;
  }
  const req = p.request || {};
  const resume = ["interrupted", "failed", "error"].includes(p.state)
    ? `<p><button type="button" data-action="resume-dry" data-scene="${esc(scene)}" data-run="${esc(run)}">接續（先試跑）</button>`
      + ` <button type="button" data-action="resume-go" disabled>確認接續</button>`
      + ` <span class="muted">同 <code>gs3d pipeline run --scene ${esc(scene)} --resume ${esc(run)}</code></span></p>`
      + '<div id="resume-out"></div>' : "";
  const html = `<p><a href="#/">場景</a> / <a href="#/scene/${enc(scene)}">${esc(scene)}</a> / 流程</p>`
    + `<h1>流程 <span class="muted">${esc(run)}</span></h1>`
    + `<p>${pipeChip(p.state)} 開始 ${when(p.created)}　結束 ${when(p.finished)}　結束碼 ${esc(fmt(p.exit_code))}`
    + `${p.stopped_at ? `　停在 ${esc(p.stopped_at)}` : ""}</p>`
    + (p.error ? `<p class="error">${esc(p.error)}</p>` : "")
    + `<p class="muted">範圍 ${esc(req.from || "")} → ${esc(req.to || "")}${req.source ? `　來源 ${esc(fmt(req.source))}` : ""}</p>`
    + resume + progress
    + `<h2>步驟</h2><table><tr><th>步驟</th><th>run</th><th>狀態</th><th>耗時</th><th>未過的檢查</th></tr>${rows}</table>`
    + `<h2>pipeline.log（最後 ${d.log.length} 行）</h2><pre>${esc(d.log.join("\n"))}</pre>`;
  return { html, live };
}

// ---------------------------------------------------------------- 工作（M8b）
async function pageJobs() {
  const d = await api("/api/jobs");
  const live = d.jobs.some((j) => j.state === "queued" || j.state === "running");
  const rows = d.jobs.map((j) => `<tr><td><a href="#/job/${enc(j.job)}">${esc(j.job)}</a></td><td>${jobChip(j)}</td>`
    + `<td>${jobKind(j)}</td><td>${esc(j.scene)}</td><td><code>${esc(j.command)}</code></td>`
    + `<td>${when(j.created)}</td><td>${when(j.started)}</td><td class="num">${dur(j.seconds)}</td></tr>`).join("");
  const html = "<h1>工作</h1>"
    + (d.busy ? `<p>${chip("off", "等待中")} ${esc(d.busy)}</p>` : "")
    + '<p class="muted">網頁送出的工作（新的在前）。流程與單一步驟一次只跑一個；終端機啟動的 gs3d 工作也算。</p>'
    + (rows ? `<table><tr><th>工作</th><th>狀態</th><th>種類</th><th>場景</th><th>指令</th><th>送出</th><th>開始</th>`
      + `<th>耗時</th></tr>${rows}</table>` : '<p class="muted">還沒有工作</p>');
  return { html, live };
}

async function pageJob(name) {
  const j = await api(`/api/jobs/${enc(name)}`);
  const live = j.state === "queued" || j.state === "running";
  let stop = "";
  if (j.queued && j.state === "queued") stop = `<button type="button" data-action="stop" data-job="${esc(j.job)}" data-what="取消">取消</button>`;
  if (j.queued && j.state === "running" && !j.stop_requested) {
    stop = `<button type="button" data-action="stop" data-job="${esc(j.job)}" data-what="停止">停止</button>`
      + ' <span class="muted">同 Ctrl+C：run 記為中斷，之後可以接續；30 秒後還沒結束才強制結束</span>';
  }
  const busy = j.state === "queued" ? (await api("/api/jobs")).busy : null;
  const related = (j.related || []).map((r) => {
    const link = r.kind === "pipeline" ? `<a href="#/pipeline/${enc(j.scene)}/${enc(r.run)}">流程 ${esc(r.run)}</a>`
      : `<a href="#/run/${enc(r.step)}/${enc(j.scene)}/${enc(r.run)}">${esc(r.step)} ${esc(r.run)}</a>`;
    return `<li>${link} ${r.status ? runChip(r) : ""}</li>`;
  }).join("");
  const html = `<p><a href="#/jobs">工作</a> / ${esc(j.job)}</p>`
    + `<h1>${jobKind(j)} <span class="muted">${esc(j.job)}</span></h1>`
    + `<p>${jobChip(j)} ${stop}</p>`
    + (busy ? `<p class="muted">${esc(busy)}</p>` : "")
    + `<table class="kv"><tr><td>場景</td><td><a href="#/scene/${enc(j.scene)}">${esc(j.scene)}</a></td></tr>`
    + `<tr><td>指令</td><td><code>${esc(j.command)}</code></td></tr>`
    + `<tr><td>送出</td><td>${when(j.created)}</td></tr><tr><td>開始</td><td>${when(j.started)}</td></tr>`
    + `<tr><td>結束</td><td>${when(j.finished)}（${dur(j.seconds)}）</td></tr>`
    + `<tr><td>結束碼</td><td>${esc(fmt(j.exit_code))}</td></tr>`
    + (j.stop_requested ? `<tr><td>要求停止</td><td>${when(j.stop_requested)}</td></tr>` : "") + "</table>"
    + (related ? `<h2>這個工作建立的 run 與流程</h2><ul>${related}</ul>` : "")
    + `<h2>輸出</h2><p class="muted">共 ${j.log_total} 行，顯示最後 ${j.log.length} 行</p><pre>${esc(j.log.join("\n"))}</pre>`;
  return { html, live };
}

// ---------------------------------------------------------------- 執行頁（M8b）
let execForm = null;     // /api/form/<場景> 的內容
function options(items, selected) {
  return items.map(([v, t]) => `<option value="${esc(v)}"${v === selected ? " selected" : ""}>${esc(t)}</option>`).join("");
}
function setsField() {
  return '<div>--set（每行一個 <code>KEY=VALUE</code>，只在這次覆寫設定）<br>'
    + '<textarea name="sets" rows="3" cols="90" spellcheck="false"></textarea> <span class="set-check"></span></div>';
}
function buttonsField(dryText) {
  return `<div><button type="button" data-action="dry">${esc(dryText)}</button> `
    + '<button type="button" data-action="confirm" disabled>確認執行</button></div><div class="result"></div>';
}
function stepFields(name) {
  const f = execForm;
  const st = f.steps.find((s) => s.name === name);
  if (!st) return "";
  let html = "";
  if (name === "ingest") {
    html += f.sessions.length ? `<div>session（incoming/${esc(f.scene)}/）<select name="source">${options(f.sessions.map((s) => [s, s]), "")}</select></div>`
      : `<div class="error">workspace/incoming/${esc(f.scene)}/ 底下沒有 session</div>`;
  } else if (st.upstream) {
    const runs = f.runs[st.upstream] || [];
    const latest = f.latest[st.upstream];
    const items = runs.map((r) => [r, r + (r === latest ? "（latest）" : "")]);
    if (name === "preprocess") {
      html += `<div>輸入 run（${esc(st.upstream)}；不選 = latest；多選 = 合併多段錄影）<br>`
        + `<select name="input_runs" multiple size="${Math.min(Math.max(items.length, 2), 8)}">${options(items, null)}</select></div>`;
    } else {
      html += `<div>輸入 run（${esc(st.upstream)}）<select name="input_runs">`
        + `${options([["", `latest${latest ? `（${latest}）` : "（沒有）"}`], ...items], "")}</select></div>`;
    }
  }
  if (name === "sfm_sweep" || name === "train_sweep") {
    html += '<div>設定組（逗號分隔，留白 = 預設）<input name="presets" size="40" spellcheck="false"></div>';
  }
  return html;
}

async function pageExec(scene) {
  execForm = await api(`/api/form/${enc(scene)}`);
  const f = execForm;
  const order = f.pipeline_order.map((s) => [s, s]);
  const sessions = f.sessions.length
    ? f.sessions.map((s) => `<label><input type="checkbox" name="sources" value="${esc(s)}"> ${esc(s)}</label>`).join("　")
    : '<span class="muted">（沒有；範圍不含 ingest 時不需要）</span>';
  const steps = f.steps.map((s) => [s.name, `${s.title}（${s.name}）${s.experimental ? "［實驗］" : ""}`]);
  const html = `<p><a href="#/">場景</a> / <a href="#/scene/${enc(scene)}">${esc(scene)}</a> / 執行</p>`
    + `<h1>執行 <span class="muted">${esc(scene)}</span></h1>`
    + '<p class="muted">網頁只組 gs3d 指令並在伺服器上執行，結果與在終端機執行相同。'
    + '能試跑的先試跑看計劃，其他先預覽指令，再按「確認執行」；確認後排隊，跳到工作頁。</p>'
    + '<h2>流程</h2><form data-kind="pipeline">'
    + `<div>session（incoming/${esc(scene)}/；可多選，多段錄影合併）：${sessions}</div>`
    + `<div>從 <select name="from">${options([["", "（第一步）"], ...order], "")}</select>`
    + ` 到 <select name="to">${options([["", "（最後一步）"], ...order], "")}</select></div>`
    + setsField() + buttonsField("試跑（列出計劃）") + "</form>"
    + '<h2>單一步驟</h2><form data-kind="step">'
    + `<div>步驟 <select name="step">${options(steps, "")}</select></div>`
    + `<div class="step-fields">${stepFields(f.steps[0] ? f.steps[0].name : "")}</div>`
    + '<div>latest：<label><input type="radio" name="latest" value="default" checked> 通過門檻才更新</label>'
    + ' <label><input type="radio" name="latest" value="no"> 不更新（--no-latest）</label>'
    + ' <label><input type="radio" name="latest" value="force"> 一律更新（--force-latest）</label></div>'
    + setsField() + buttonsField(dryLabel(f.steps[0] ? f.steps[0].name : "")) + "</form>";
  return { html, live: false };
}

function dryLabel(step) {
  const st = execForm && execForm.steps.find((s) => s.name === step);
  return st && st.dry_run ? "試跑（只組指令）" : "預覽指令";
}

function formBody(form) {
  const b = { kind: form.dataset.kind, scene: execForm.scene };
  const el = form.elements;
  b.sets = el.sets.value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (b.kind === "pipeline") {
    b.sources = [...form.querySelectorAll('input[name="sources"]:checked')].map((x) => x.value);
    if (el.from.value) b.from = el.from.value;
    if (el.to.value) b.to = el.to.value;
  } else {
    b.step = el.step.value;
    if (el.input_runs) b.input_runs = [...el.input_runs.selectedOptions].map((o) => o.value).filter(Boolean);
    if (el.source) b.source = el.source.value;
    if (el.presets && el.presets.value.trim()) b.presets = el.presets.value.trim();
    b.latest = form.querySelector('input[name="latest"]:checked').value;
  }
  return b;
}

function resetConfirm(form) {
  delete form.dataset.pending;
  form.querySelector('[data-action="confirm"]').disabled = true;
}

async function execDry(form) {
  const out = form.querySelector(".result");
  const buttons = form.querySelectorAll("button");
  const b = formBody(form);
  const canDry = b.kind === "pipeline" || dryLabel(b.step).startsWith("試跑");
  resetConfirm(form);
  buttons.forEach((x) => { x.disabled = true; });
  out.innerHTML = `<p class="muted">${canDry ? "試跑中…" : "組指令中…"}</p>`;
  try {
    if (canDry) {
      const d = await post("/api/jobs", { ...b, dry_run: true });
      out.innerHTML = jobResult(d) + (d.exit_code === 0 ? "" : '<p class="error">試跑未成功，請看上面的輸出修改後再試</p>');
      if (d.exit_code === 0) form.dataset.pending = JSON.stringify(b);
    } else {
      const d = await post("/api/jobs", { ...b, preview: true });
      out.innerHTML = `<p>將執行：<code>${esc(d.command)}</code></p>`;
      form.dataset.pending = JSON.stringify(b);
    }
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
  buttons.forEach((x) => { x.disabled = false; });
  form.querySelector('[data-action="confirm"]').disabled = !form.dataset.pending;
}

async function execConfirm(form) {
  const out = form.querySelector(".result");
  if (!form.dataset.pending) return;
  try {
    const d = await post("/api/jobs", JSON.parse(form.dataset.pending));
    location.hash = `#/job/${enc(d.job)}`;
  } catch (e) {
    out.innerHTML += `<p class="error">${esc(e.message)}</p>`;
  }
}

async function checkSets(form) {
  const span = form.querySelector(".set-check");
  const sets = form.elements.sets.value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (!sets.length) { span.innerHTML = ""; return; }
  try {
    const r = await post("/api/config-check", { scene: execForm.scene, sets });
    span.innerHTML = r.ok ? chip("ok", "設定合法") : `<span class="error">${esc(r.error)}</span>`;
  } catch (e) {
    span.innerHTML = `<span class="error">${esc(e.message)}</span>`;
  }
}

// ---------------------------------------------------------------- 接續、採用、停止（M8b）
let resumePending = null;
async function resumeDry(btn) {
  const out = document.getElementById("resume-out");
  const go = app.querySelector('[data-action="resume-go"]');
  resumePending = null;
  go.disabled = true;
  btn.disabled = true;
  out.innerHTML = '<p class="muted">試跑中…</p>';
  const b = { kind: "resume", scene: btn.dataset.scene, run: btn.dataset.run };
  try {
    const d = await post("/api/jobs", { ...b, dry_run: true });
    out.innerHTML = jobResult(d);
    if (d.exit_code === 0) { resumePending = b; go.disabled = false; }
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
  btn.disabled = false;
}

async function resumeGo() {
  if (!resumePending) return;
  try {
    const d = await post("/api/jobs", resumePending);
    location.hash = `#/job/${enc(d.job)}`;
  } catch (e) {
    document.getElementById("resume-out").innerHTML += `<p class="error">${esc(e.message)}</p>`;
  }
}

async function adoptRun(btn) {
  const { step, scene, run } = btn.dataset;
  if (!confirm(`把 ${run} 設為 ${scene} ${step} 的 latest？\n（下游步驟之後會讀這個 run）`)) return;
  btn.disabled = true;
  const out = document.getElementById("adopt-out");
  try {
    const d = await post("/api/adopt", { scene, step, run });
    if (d.exit_code === 0) { render(); return; }
    out.innerHTML = jobResult(d);
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
  btn.disabled = false;
}

async function stopJob(btn) {
  const what = btn.dataset.what;
  if (!confirm(`${what}這個工作？`)) return;
  btn.disabled = true;
  try {
    await post(`/api/jobs/${enc(btn.dataset.job)}/stop`, {});
  } catch (e) {
    alert(e.message);
  }
  render();
}

// ---------------------------------------------------------------- 模型
async function pageModel(scene) {
  const cat = await api("/api/catalog");
  const models = cat.scenes.filter((s) => s.web_model);
  const opts = models.map((s) => `<option value="${esc(s.name)}"${s.name === scene ? " selected" : ""}>${esc(s.name)}</option>`).join("");
  const cur = models.find((s) => s.name === scene);
  const body = cur
    ? `<p class="muted">${mb(cur.web_model.splat_bytes)}　export ${esc(cur.web_model.export_run || "—")}　`
      + `<a href="/viewer/?scene=${enc(scene)}" target="_blank">另開視窗</a></p>`
      + `<iframe class="viewer" src="/viewer/?scene=${enc(scene)}"></iframe>`
    : `<p class="muted">${scene ? `場景 ${esc(scene)} 沒有網頁模型（先執行 export）` : "請選擇場景"}</p>`;
  const html = `<p><a href="#/">場景</a> / 模型</p><h1>網頁模型</h1>`
    + `<p><select id="model-select"><option value="">（選擇場景）</option>${opts}</select></p>${body}`;
  return { html, live: false };
}

// ---------------------------------------------------------------- 系統
async function pageSystem() {
  const s = await api("/api/system");
  const gpus = s.gpus === null ? '<p class="muted">找不到 nvidia-smi</p>'
    : `<table><tr><th>#</th><th>名稱</th><th>使用率</th><th>記憶體</th><th>溫度</th></tr>${s.gpus.map((g) =>
      `<tr><td>${esc(g.index)}</td><td>${esc(g.name)}</td><td class="num">${esc(fmt(g.utilization_pct))} %</td>`
      + `<td class="num">${esc(fmt(g.memory_used_mib))} / ${esc(fmt(g.memory_total_mib))} MiB</td>`
      + `<td class="num">${esc(fmt(g.temperature_c))} °C</td></tr>`).join("")}</table>`;
  const apps = s.gpu_apps && s.gpu_apps.length
    ? `<table><tr><th>pid</th><th>程式</th><th>記憶體</th></tr>${s.gpu_apps.map((a) =>
      `<tr><td>${esc(a.pid)}</td><td>${esc(a.process_name)}</td><td class="num">${esc(fmt(a.memory_used_mib))} MiB</td></tr>`).join("")}</table>`
    : '<p class="muted">沒有程式在使用 GPU</p>';
  const dk = s.disk;
  const html = `<h1>系統</h1><p class="muted">更新時間 ${when(s.time)}（每 2 秒）</p>`
    + `<h2>GPU</h2>${gpus}<h3>使用 GPU 的程式</h3>${apps}`
    + `<h2>磁碟（${esc(dk.path)}）</h2><p>已用 ${gb(dk.used_bytes)} / ${gb(dk.total_bytes)}，剩餘 <b>${gb(dk.free_bytes)}</b></p>`
    + `<h2>環境檢查</h2><p><button id="doctor-btn" type="button">執行 gs3d doctor</button>`
    + ` <span class="muted">（約數秒到 1 分鐘）</span></p><div id="doctor-out">${doctorHtml}</div>`;
  return { html, live: true };
}

async function runDoctor() {
  const out = document.getElementById("doctor-out");
  doctorHtml = '<p class="muted">執行中…</p>';
  if (out) out.innerHTML = doctorHtml;
  try {
    const d = await api("/api/doctor");
    const mark = { ok: ["ok", "OK"], warn: ["warn", "注意"], fail: ["bad", "無法執行"] };
    const rows = (d.findings || []).map((f) => {
      const [cls, text] = mark[f.level] || ["off", f.level];
      return `<tr><td>${chip(cls, text)}</td><td>${esc(f.name)}</td><td>${esc(f.detail)}</td></tr>`;
    }).join("");
    doctorHtml = (d.error ? `<p class="error">${esc(d.error)}</p>` : "")
      + (rows ? `<p class="muted">結束碼 ${esc(fmt(d.exit_code))}</p><table>${rows}</table>` : "");
  } catch (e) {
    doctorHtml = `<p class="error">${esc(e.message)}</p>`;
  }
  const out2 = document.getElementById("doctor-out");
  if (out2) out2.innerHTML = doctorHtml;
}

// ---------------------------------------------------------------- 路由與自動更新
function parseHash() {
  return location.hash.replace(/^#\/?/, "").split("/").filter((x) => x !== "").map(decodeURIComponent);
}

async function render(auto = false) {
  clearTimeout(timer);
  timer = null;
  const my = ++token;
  const [page, ...args] = parseHash();
  try {
    let res;
    if (!page) res = await pageScenes();
    else if (page === "scene" && args.length === 1) res = await pageScene(args[0]);
    else if (page === "run" && args.length === 3) res = await pageRun(args[0], args[1], args[2]);
    else if (page === "pipeline" && args.length === 2) res = await pagePipeline(args[0], args[1]);
    else if (page === "model") res = await pageModel(args[0] || "");
    else if (page === "system") res = await pageSystem();
    else if (page === "jobs" && !args.length) res = await pageJobs();
    else if (page === "job" && args.length === 1) res = await pageJob(args[0]);
    else if (page === "exec" && args.length === 1) res = await pageExec(args[0]);
    else res = { html: '<p class="error">沒有這個頁面</p>', live: false };
    if (my !== token) return;
    const open = new Set([...app.querySelectorAll("details[open]")].map((d) => d.dataset.key));
    const y = window.scrollY;
    app.innerHTML = res.html;
    if (auto) {
      app.querySelectorAll("details[data-key]").forEach((d) => { if (open.has(d.dataset.key)) d.open = true; });
      window.scrollTo(0, y);
    }
    refreshState.textContent = res.live ? "每 2 秒自動更新" : "";
    if (res.live) timer = setTimeout(() => render(true), POLL_MS);
  } catch (e) {
    if (my !== token) return;
    app.innerHTML = `<p class="error">${esc(e.message)}</p>`;
    refreshState.textContent = "";
  }
}

app.addEventListener("click", (e) => {
  const t = e.target;
  if (t.id === "doctor-btn") return runDoctor();
  const action = t.dataset && t.dataset.action;
  if (!action || t.disabled) return;
  const form = t.closest("form");
  if (action === "dry" && form) execDry(form);
  else if (action === "confirm" && form) execConfirm(form);
  else if (action === "resume-dry") resumeDry(t);
  else if (action === "resume-go") resumeGo();
  else if (action === "adopt") adoptRun(t);
  else if (action === "stop") stopJob(t);
});
app.addEventListener("change", (e) => {
  const t = e.target;
  if (t.id === "model-select") { location.hash = `#/model/${enc(t.value)}`; return; }
  const form = t.closest("form");
  if (!form || !execForm) return;
  resetConfirm(form);                                   // 表單改過：要重新試跑或預覽
  if (t.name === "step") {
    form.querySelector(".step-fields").innerHTML = stepFields(t.value);
    form.querySelector('[data-action="dry"]').textContent = dryLabel(t.value);
    form.querySelector(".result").innerHTML = "";
  }
  if (t.name === "sets") checkSets(form);
});
app.addEventListener("submit", (e) => e.preventDefault());      // 輸入框按 Enter 不送出表單
app.addEventListener("input", (e) => {
  const form = e.target.closest("form");
  if (form && form.dataset.pending) resetConfirm(form);
});
window.addEventListener("hashchange", () => render());
document.getElementById("refresh").addEventListener("click", () => render());
render();
