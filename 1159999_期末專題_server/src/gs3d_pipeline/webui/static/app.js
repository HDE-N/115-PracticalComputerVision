/*
  gs3d 網頁介面（M8a–M8d）：讀 /api/… 的 JSON 組成頁面（docs/webui.md、docs/api.md 第 5–8 節）。
  - 網址用 #/… 切換；畫面上有東西在執行時每 2 秒自動更新（保留捲動位置與展開的區塊）。
  - 所有文字都先跳脫再放進 HTML；summary.md 自己轉換標題、表格、清單（M8a 決定 4，不用外部套件）。
  - M8b：工作頁、執行頁（流程、單一步驟：先試跑或預覽指令，再確認執行）、流程接續、採用 run；
    送出一律 POST JSON 並帶 X-Gs3d: 1（docs/webui.md 第 5 節）。執行頁不自動更新，以免清掉填到一半的表單。
  - M8c：資料頁（伺服器與 Pi 上的 session、從 Pi 下載）、新建場景、修改場景檔（先檢查看差異再存檔）、
    刪除還沒有 run 的場景檔（輸入名稱確認，PLAN.md 第 5.17 節）；
    執行頁可由資料頁帶入 session（#/exec/<場景>/<session>）。這些頁面也不自動更新。
  - M8d：部署頁（#/deploy：試跑檢查 → 確認部署 → 顯示網址與要由使用者執行的 git 指令；不自動更新）。
  程式來源：③ 自行撰寫（M8a–M8d，2026-12-16，PLAN.md 第 5.14–5.18 節）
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
function size(bytes) { return bytes == null ? "—" : (bytes >= 1e9 ? gb(bytes) : mb(bytes)); }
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
const KIND_TEXT = { pipeline: "流程", resume: "流程接續", step: "單一步驟", adopt: "採用", fetch: "從 Pi 下載", deploy: "部署" };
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
    + `${rows.join("")}</table>`
    + '<p><a href="#/scene-new">＋ 新建場景</a>　<a href="#/data">資料（伺服器與 Pi 上的 session）</a></p>';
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
    + (sc.has_config ? "<p>" + (sc.config_error ? "" : `<a href="#/exec/${enc(sc.name)}">▶ 執行流程或步驟</a>　`)
      + `<a href="#/scene-edit/${enc(sc.name)}">編輯設定檔</a>`
      + (sc.web_model ? '　<a href="#/deploy">部署到 GitHub Pages</a>' : "") + "</p>" : "")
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
    + '<p class="muted">網頁送出的工作（新的在前）。流程與單一步驟一次只跑一個；終端機啟動的 gs3d 工作也算。'
    + '從 Pi 下載另外排隊（一次一個），可以和 GPU 工作同時進行。</p>'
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
      + (j.kind === "fetch" ? ' <span class="muted">同 Ctrl+C：已下載的部分留在 .partial_ 資料夾，再下載時接續</span>'
        : ' <span class="muted">同 Ctrl+C：run 記為中斷，之後可以接續；30 秒後還沒結束才強制結束</span>');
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
    + `<table class="kv"><tr><td>場景</td><td><a href="${j.kind === "fetch" ? "#/data" : `#/scene/${enc(j.scene)}`}">`
    + `${esc(j.scene)}</a></td></tr>`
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
let execSession = "";    // M8c：由資料頁帶入的 session（#/exec/<場景>/<session>），預先勾選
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
    html += f.sessions.length ? `<div>session（incoming/${esc(f.scene)}/）<select name="source">`
      + `${options(f.sessions.map((s) => [s, s]), execSession)}</select></div>`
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

async function pageExec(scene, session = "") {
  execForm = await api(`/api/form/${enc(scene)}`);
  execSession = session;
  const f = execForm;
  const order = f.pipeline_order.map((s) => [s, s]);
  const sessions = f.sessions.length
    ? f.sessions.map((s) => `<label><input type="checkbox" name="sources" value="${esc(s)}"${s === session ? " checked" : ""}>`
      + ` ${esc(s)}</label>`).join("　")
    : '<span class="muted">（沒有；範圍不含 ingest 時不需要）</span>';
  const steps = f.steps.map((s) => [s.name, `${s.title}（${s.name}）${s.experimental ? "［實驗］" : ""}`]);
  const html = `<p><a href="#/">場景</a> / <a href="#/scene/${enc(scene)}">${esc(scene)}</a> / 執行</p>`
    + `<h1>執行 <span class="muted">${esc(scene)}</span></h1>`
    + (session && !f.sessions.includes(session) ? `<p class="error">incoming/${esc(scene)}/ 底下沒有 ${esc(session)}</p>`
      : (session ? `<p>已帶入 session ${esc(session)}（流程已勾選；單一步驟選 ingest 時預先選好）</p>` : ""))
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

// ---------------------------------------------------------------- 資料（M8c）
const MODE_TEXT = { video: "錄影", scene: "照片", photo: "照片", calib: "標定" };
const TEMPLATE_TEXT = { tabletop: "物品（_template_tabletop.yaml）", room: "教室（_template_room.yaml）" };
let piHtml = "";         // 讀取 Pi 的結果（重新整理時保留）
let fetchPending = null; // 預覽過、等待確認的下載

function partsText(s) {
  return s.groups ? `${s.groups} 組` : (s.segments ? `${s.segments} 段` : "—");
}

async function pageData() {
  const d = await api("/api/data");
  const rows = d.sessions.map((s) => {
    const ing = s.ingested.map((r) => `${esc(r.run)} ${runChip(r)}${r.is_latest ? " " + tag("latest") : ""}`).join("<br>");
    const warn = s.scene_in_json && s.scene_in_json !== s.scene
      ? `<br><span class="error">session.json 的 scene 是 ${esc(s.scene_in_json)}（ingest 會拒絕）</span>` : "";
    const tpl = s.profile === "room" ? "room" : "tabletop";
    const act = s.has_scene_config
      ? `<a href="#/exec/${enc(s.scene)}/${enc(s.session)}">執行流程</a>`
      : `<a href="#/scene-new/${enc(s.scene)}/${tpl}${s.profile ? `/${enc(s.profile)}` : ""}">建立場景</a>`;
    return `<tr><td>${esc(s.scene)}${s.has_scene_config ? "" : ' <span class="muted">（沒有設定檔）</span>'}${warn}</td>`
      + `<td>${esc(s.session)}</td><td>${esc(MODE_TEXT[s.mode] || s.mode || "?")}</td><td>${when(s.created)}</td>`
      + `<td>${esc(s.profile || "—")}</td><td class="num">${esc(fmt(s.cameras))}</td><td class="num">${dur(s.duration_s)}</td>`
      + `<td class="num">${partsText(s)}</td><td class="num">${size(s.bytes)}</td>`
      + `<td>${s.ended ? chip("ok", "已結束") : chip("warn", "沒有 session_summary.json")}</td>`
      + `<td>${ing || '<span class="muted">未匯入</span>'}</td><td>${act}</td></tr>`;
  }).join("");
  const html = "<h1>資料</h1>"
    + `<h2>伺服器上（workspace/incoming/）</h2>`
    + (rows ? `<table><tr><th>場景</th><th>session</th><th>種類</th><th>拍攝時間</th><th>設定檔</th><th>相機</th><th>長度</th>`
      + `<th>片段 / 組</th><th>大小</th><th>結束</th><th>已匯入（ingest run）</th><th></th></tr>${rows}</table>`
      : '<p class="muted">還沒有 session</p>')
    + '<p class="muted">建立場景時名稱要和 Pi 上的場景名稱相同（ingest 會比對 session.json 的 scene）。</p>'
    + "<h2>Pi 上</h2>"
    + '<p><button type="button" data-action="pi-load">讀取 Pi 上的 session</button>'
    + ' <span class="muted">（讀 Pi 網頁的 /api/files；Pi 網頁要開著）</span></p>'
    + `<div id="pi-out">${piHtml}</div><div id="fetch-out"></div>`;
  return { html, live: false };
}

async function loadPi(btn) {
  btn.disabled = true;
  const out = document.getElementById("pi-out");
  out.innerHTML = '<p class="muted">讀取中…</p>';
  try {
    const d = await api("/api/pi/sessions");
    const remote = [...d.remote].sort((a, b) => String(b.session).localeCompare(String(a.session)));
    const rows = remote.map((s) => {
      const here = s.local ? tag("伺服器上已有") : (s.partial ? chip("warn", "下載一半") : "");
      const btnText = s.local ? "補下載" : (s.partial ? "接續下載" : "下載");
      const act = s.downloadable
        ? `<button type="button" data-action="fetch-preview" data-scene="${esc(s.scene)}" data-session="${esc(s.session)}"`
          + ` data-kind="${esc(s.kind)}">${btnText}</button>`
        : `<span class="muted">${esc(s.reason || "")}</span>`;
      const state = s.open ? chip("run", "錄影中") : (s.ended ? chip("ok", "已結束") : chip("warn", "未結束"));
      return `<tr><td>${esc(MODE_TEXT[s.kind] || s.kind)}</td><td>${esc(s.scene)}</td><td>${esc(s.session)}</td>`
        + `<td>${when(s.created)}</td><td>${esc(s.profile || "—")}</td><td class="num">${dur(s.duration_s)}</td>`
        + `<td class="num">${partsText(s)}${s.incomplete ? `（${esc(s.incomplete)} 個不完整）` : ""}</td>`
        + `<td class="num">${size(s.bytes)}</td><td>${state}</td><td>${here}</td><td>${act}</td></tr>`;
    }).join("");
    const head = `<p class="muted">Pi ${esc(d.pi.host || "（未設定）")}:${esc(d.pi.data_root || "")}　讀取時間 ${esc(new Date().toLocaleString("zh-TW", { hour12: false }))}</p>`;
    piHtml = d.pi.ok
      ? head + (rows ? `<table><tr><th>種類</th><th>場景</th><th>session</th><th>拍攝時間</th><th>設定檔</th><th>長度</th>`
        + `<th>片段 / 組</th><th>大小</th><th>狀態</th><th>伺服器上</th><th></th></tr>${rows}</table>` : '<p class="muted">Pi 上沒有 session</p>')
      : head + `<p class="error">讀不到 Pi：${esc(d.pi.error)}</p>`
        + '<p class="muted">檢查 configs/pipeline.yaml 的 pi.host、Pi 網頁是否開著（README「從 Pi 下載」）。</p>';
  } catch (e) {
    piHtml = `<p class="error">${esc(e.message)}</p>`;
  }
  const out2 = document.getElementById("pi-out");
  if (out2) out2.innerHTML = piHtml;
  btn.disabled = false;
}

async function fetchPreview(btn) {
  const out = document.getElementById("fetch-out");
  const b = { kind: "fetch", scene: btn.dataset.scene, session: btn.dataset.session, kind_on_pi: btn.dataset.kind };
  fetchPending = null;
  try {
    const d = await post("/api/jobs", { ...b, preview: true });
    fetchPending = b;
    out.innerHTML = `<p>將執行：<code>${esc(d.command)}</code></p>`
      + `<p><button type="button" data-action="fetch-go">確認下載</button> <span class="muted">排隊後跳到工作頁</span></p>`;
    out.scrollIntoView({ block: "nearest" });
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
}

async function fetchGo(btn) {
  if (!fetchPending) return;
  btn.disabled = true;
  try {
    const d = await post("/api/jobs", fetchPending);
    fetchPending = null;
    location.hash = `#/job/${enc(d.job)}`;
  } catch (e) {
    document.getElementById("fetch-out").innerHTML += `<p class="error">${esc(e.message)}</p>`;
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------- 新建場景（M8c）
function vecInputs(name) {
  return ["x", "y", "z"].map((a) => `${a} <input type="number" step="any" name="${name}_${a}" size="7">`).join(" ");
}

async function pageSceneNew(name = "", template = "tabletop", profile = "") {
  const d = await api("/api/data");
  const tpls = d.templates.map((t) => [t, TEMPLATE_TEXT[t] || t]);
  const profs = [["", "（照範本）"], ...d.profiles.map((p) => [p, p])];
  if (profile && !d.profiles.includes(profile)) profs.push([profile, `${profile}（rig.yaml 沒有）`]);
  const html = `<p><a href="#/">場景</a> / 新建</p><h1>新建場景</h1>`
    + '<p class="muted">由範本建立 configs/scenes/&lt;名稱&gt;.yaml：只改下面幾項，其他內容與註解照範本；'
    + "建立後可以在「編輯設定檔」修改其他項目。</p>"
    + '<form data-form="scene-new">'
    + `<div>名稱 <input name="name" size="30" spellcheck="false" value="${esc(name)}"> `
    + '<span class="muted">英數字、_、-（同 Pi）；要和 Pi 上的場景名稱相同，ingest 會比對</span></div>'
    + `<div>範本 <select name="template">${options(tpls, d.templates.includes(template) ? template : d.templates[0])}</select></div>`
    + '<div>說明 <input name="description" size="60"> <span class="muted">留白 = 照範本</span></div>'
    + `<div>設定檔（rig.yaml 的 profiles）<select name="profile">${options(profs, profile)}</select></div>`
    + '<div>裁切框：<label><input type="radio" name="crop" value="auto" checked> 自動（相機範圍）</label>'
    + ' <label><input type="radio" name="crop" value="box"> 手填（對齊後座標，公尺）</label></div>'
    + `<fieldset class="crop-box" disabled><div>min ${vecInputs("min")}</div><div>max ${vecInputs("max")}</div></fieldset>`
    + `<div>物品尺寸（mm，順序不限；留空 = null）${vecInputs("dims")}</div>`
    + '<div><button type="button" data-action="scene-new">建立</button></div><div class="result"></div></form>';
  return { html, live: false };
}

function readVec(form, name) {
  const v = ["x", "y", "z"].map((a) => form.elements[`${name}_${a}`].value.trim());
  if (v.every((x) => x === "")) return null;
  return v.map((x) => (x === "" ? null : Number(x)));
}

async function sceneNew(btn) {
  const form = btn.closest("form");
  const el = form.elements;
  const out = form.querySelector(".result");
  const b = { template: el.template.value, name: el.name.value.trim(), description: el.description.value.trim(),
    profile: el.profile.value, object_dims_mm: readVec(form, "dims") };
  b.crop = form.querySelector('input[name="crop"]:checked').value === "auto" ? "auto"
    : { min: readVec(form, "min"), max: readVec(form, "max") };
  btn.disabled = true;
  try {
    const d = await post("/api/scene-new", b);
    location.hash = `#/scene-edit/${enc(d.scene)}`;
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------- 修改場景檔（M8c）
async function pageSceneEdit(scene) {
  const f = await api(`/api/scene-file/${enc(scene)}`);
  const html = `<p><a href="#/">場景</a> / <a href="#/scene/${enc(scene)}">${esc(scene)}</a> / 設定檔</p>`
    + `<h1>設定檔 <span class="muted">configs/scenes/${esc(scene)}.yaml</span></h1>`
    + (f.editable ? '<p class="muted">修改後按「檢查」看驗證結果與差異，沒有問題再「存檔」（舊檔備份到 '
      + `workspace/config_backups/scenes/${esc(scene)}/）。name 不能改。</p>`
      : `<p class="error">${esc(f.reason)}</p>`)
    + `<form data-form="scene-edit" data-scene="${esc(scene)}" data-sha="${esc(f.sha256)}" data-editable="${f.editable ? 1 : 0}">`
    + `<div><textarea name="text" rows="36" cols="120" spellcheck="false">${esc(f.text)}</textarea></div>`
    + '<div><button type="button" data-action="scene-check">檢查</button> '
    + '<button type="button" data-action="scene-save" disabled>存檔</button></div><div class="result"></div></form>'
    + "<h2>刪除這個場景檔</h2>"
    + (f.deletable
      ? '<p class="muted">檔案移到 workspace/config_backups/scenes/'
        + `${esc(scene)}/（…_deleted.yaml），刪錯了可以複製回 configs/scenes/ 復原。只刪場景檔，不刪 run 與 incoming 的資料。</p>`
        + `<form data-form="scene-delete" data-scene="${esc(scene)}"><div>輸入場景名稱 <code>${esc(scene)}</code> 確認：`
        + '<input name="confirm" size="30" spellcheck="false" autocomplete="off"> '
        + '<button type="button" data-action="scene-delete" disabled>刪除</button></div><div class="result"></div></form>'
      : `<p class="muted">不能刪：${esc(f.delete_reason)}</p>`);
  return { html, live: false };
}

async function sceneDelete(btn) {
  const form = btn.closest("form");
  const scene = form.dataset.scene;
  if (form.elements.confirm.value !== scene) return;
  btn.disabled = true;
  try {
    const r = await post(`/api/scene-delete/${enc(scene)}`, { confirm: form.elements.confirm.value });
    alert(`已刪除 ${scene}（備份：${r.backup}）`);
    location.hash = "#/";
  } catch (e) {
    form.querySelector(".result").innerHTML = `<p class="error">${esc(e.message)}</p>`;
    btn.disabled = false;
  }
}

function diffBlock(lines) {
  if (!lines.length) return '<p class="muted">和目前的檔案相同</p>';
  const cls = (l) => (l.startsWith("+") && !l.startsWith("+++") ? "add" : (l.startsWith("-") && !l.startsWith("---") ? "del" : ""));
  return `<pre class="diff">${lines.map((l) => `<span class="${cls(l)}">${esc(l)}</span>`).join("\n")}</pre>`;
}

async function sceneCheck(btn) {
  const form = btn.closest("form");
  const out = form.querySelector(".result");
  const save = form.querySelector('[data-action="scene-save"]');
  save.disabled = true;
  try {
    const r = await post("/api/scene-check", { scene: form.dataset.scene, text: form.elements.text.value });
    out.innerHTML = (r.ok ? `<p>${chip("ok", "設定合法")}</p>` : `<p class="error">${esc(r.error)}</p>`) + diffBlock(r.diff);
    save.disabled = !(r.ok && r.diff.length && form.dataset.editable === "1");
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
}

async function sceneSave(btn) {
  const form = btn.closest("form");
  const out = form.querySelector(".result");
  btn.disabled = true;
  try {
    const r = await post(`/api/scene-file/${enc(form.dataset.scene)}`, { text: form.elements.text.value, sha256: form.dataset.sha });
    form.dataset.sha = r.sha256;
    out.innerHTML = `<p>${chip("ok", "已存檔")} ${r.backup ? `舊檔備份：<code>${esc(r.backup)}</code>` : "（內容沒有變）"}</p>`;
  } catch (e) {
    out.innerHTML += `<p class="error">${esc(e.message)}</p>`;
  }
}

// ---------------------------------------------------------------- 部署（M8d）
let deployPending = null;   // 試跑通過、等待確認的部署（{kind, scene, run}）
let deployOut = null;       // 最近一次部署的結果（{scene, html}；重新整理後顯示在該場景下）

async function pageDeploy() {
  const d = await api("/api/deploy");
  const t = d.target;
  const head = '<table class="kv">'
    + `<tr><td>目標資料夾（deploy.target_dir）</td><td>${t.target_dir ? `<code>${esc(t.target_dir)}</code>` : '<span class="muted">未設定</span>'}</td></tr>`
    + `<tr><td>網址（deploy.base_url）</td><td>${t.base_url ? `<a href="${esc(t.base_url)}" target="_blank">${esc(t.base_url)}</a>` : '<span class="muted">未設定（不影響部署）</span>'}</td></tr>`
    + (t.ok ? `<tr><td>目前大小</td><td>網站 ${size(t.site_bytes)}（上限 1 GB）　.git ${size(t.git_bytes)}`
      + `${t.is_git ? "" : ' <span class="error">不是 git 儲存庫</span>'}</td></tr>` : "")
    + "</table>"
    + (t.ok ? "" : `<p class="error">不能部署：${esc(t.error)}</p>`
      + '<p class="muted">設定方法見 README「部署到 GitHub Pages」（configs/pipeline.yaml 的 deploy:）。</p>');
  const forms = d.scenes.map((s) => {
    const ok = s.runs.filter((r) => r.status === "passed" && !r.imported);
    const dep = s.deployed;
    const cur = dep
      ? `目前部署：${esc(dep.run)}（${when(dep.deployed)}，${size(dep.bytes)}）`
        + (dep.url ? `　<a href="${esc(dep.url)}" target="_blank">${esc(dep.url)}</a>` : "")
      : '<span class="muted">還沒有部署</span>';
    const pick = ok.length
      ? `<select name="run">${ok.map((r) => `<option value="${esc(r.run)}"${r.is_latest ? " selected" : ""}>`
        + `${esc(r.run)}${r.is_latest ? "（latest）" : ""}　${size(r.bytes)}</option>`).join("")}</select>`
        + ` <button type="button" data-action="deploy-dry"${t.ok ? "" : " disabled"}>試跑（檢查）</button>`
      : '<span class="muted">沒有可部署的 export run（要 passed、有 site/，且不是從原資料夾匯入的）</span>';
    const res = deployOut && deployOut.scene === s.scene ? deployOut.html : "";
    return `<form data-form="deploy" data-scene="${esc(s.scene)}"><div><b>${esc(s.scene)}</b>　${cur}</div>`
      + `<div>${pick}</div><div class="result">${res}</div></form>`;
  }).join("");
  const html = "<h1>部署到 GitHub Pages</h1>" + head
    + '<p class="muted">「試跑」只檢查並列出將複製的檔案；「確認部署」把 export 的網頁複製到目標資料夾的 &lt;場景&gt;/，'
    + "最後列出 git 指令，push 由你在終端機執行（docs/deploy.md）。</p>"
    + (forms || '<p class="muted">還沒有 export 產生的網頁</p>');
  return { html, live: false };
}

async function deployDry(btn) {
  const form = btn.closest("form");
  const out = form.querySelector(".result");
  const b = { kind: "deploy", scene: form.dataset.scene, run: form.elements.run.value };
  deployPending = null;
  btn.disabled = true;
  out.innerHTML = '<p class="muted">檢查中…</p>';
  try {
    const d = await post("/api/jobs", { ...b, dry_run: true });
    out.innerHTML = jobResult(d);
    if (d.exit_code === 0) {
      deployPending = b;
      out.innerHTML += '<p><button type="button" data-action="deploy-go">確認部署</button>'
        + ' <span class="muted">複製到目標資料夾（不會 push）</span></p>';
    }
  } catch (e) {
    out.innerHTML = `<p class="error">${esc(e.message)}</p>`;
  }
  btn.disabled = false;
}

async function deployGo(btn) {
  const form = btn.closest("form");
  if (!deployPending || deployPending.scene !== form.dataset.scene) return;
  const out = form.querySelector(".result");
  btn.disabled = true;
  try {
    const d = await post("/api/jobs", deployPending);
    deployPending = null;
    deployOut = { scene: form.dataset.scene, html: jobResult(d) + (d.exit_code === 0
      ? '<p>已複製。把上面「接下來由你執行」的指令貼到伺服器的終端機執行，push 後約 1 分鐘網站更新。</p>' : "") };
    render();
  } catch (e) {
    out.innerHTML += `<p class="error">${esc(e.message)}</p>`;
    btn.disabled = false;
  }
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
    else if (page === "exec" && (args.length === 1 || args.length === 2)) res = await pageExec(args[0], args[1] || "");
    else if (page === "data" && !args.length) res = await pageData();
    else if (page === "scene-new" && args.length <= 3) res = await pageSceneNew(...args);
    else if (page === "scene-edit" && args.length === 1) res = await pageSceneEdit(args[0]);
    else if (page === "deploy" && !args.length) res = await pageDeploy();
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
  else if (action === "pi-load") loadPi(t);
  else if (action === "fetch-preview") fetchPreview(t);
  else if (action === "fetch-go") fetchGo(t);
  else if (action === "scene-new") sceneNew(t);
  else if (action === "scene-check") sceneCheck(t);
  else if (action === "scene-save") sceneSave(t);
  else if (action === "scene-delete") sceneDelete(t);
  else if (action === "deploy-dry") deployDry(t);
  else if (action === "deploy-go") deployGo(t);
});
app.addEventListener("change", (e) => {
  const t = e.target;
  if (t.id === "model-select") { location.hash = `#/model/${enc(t.value)}`; return; }
  const form = t.closest("form");
  if (form && form.dataset.form === "scene-new" && t.name === "crop") {
    form.querySelector(".crop-box").disabled = t.value === "auto";
    return;
  }
  if (form && form.dataset.form === "deploy") {          // 換了 run：要重新試跑
    deployPending = null;
    form.querySelector(".result").innerHTML = "";
    return;
  }
  if (!form || !execForm || !form.dataset.kind) return;           // 以下只用於執行頁的表單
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
  if (form && form.dataset.form === "scene-edit") form.querySelector('[data-action="scene-save"]').disabled = true;   // 改過要重新檢查
  if (form && form.dataset.form === "scene-delete") {                   // 名稱輸入正確才能按「刪除」
    form.querySelector('[data-action="scene-delete"]').disabled = form.elements.confirm.value !== form.dataset.scene;
  }
});
window.addEventListener("hashchange", () => render());
document.getElementById("refresh").addEventListener("click", () => render());
render();
