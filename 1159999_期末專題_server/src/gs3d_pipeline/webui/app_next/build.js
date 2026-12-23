// 建立重建、排程的操作、版本清單（M10c-1，PLAN.md 第 5.27 節 I）。資料格式見 webui/rebuild.py、schedule.py、versions.py。
// M11a（2026-12-23，第 5.31 節 K）：建立頁一個步驟一個畫面；排程的內容分成三份，由工作頁放進各段。
// M11b（2026-12-23，第 5.31 節 N）：建立新場景的入口（create.js）；第一次重建先勾好錄影、列出參考時間。
// M11c（2026-12-23，第 5.31 節 O）：排程紀錄連到失敗說明、版本清單連到版本比較。
// 程式來源：③ 自行撰寫（2026-12-22）

import { createLink } from "./create.js";
import { button, duration, getJSON, h, link, localTime, number, pageHead, postJSON, row, scenePills, section, shortName,
  shotTime, when } from "./dom.js";
import { flow, screen } from "./flow.js";
import { openScene, world } from "./world.js";

const enc = encodeURIComponent;
const CHECK_DELAY_MS = 350;

function valueText(v) {
  if (v === null || v === undefined || v === "") return "空白";
  if (typeof v === "boolean") return v ? "開" : "關";
  return String(v);
}

function changesText(changes) {
  return changes.map((c) => `${c.name} ${valueText(c.before)} → ${valueText(c.after)}`).join("、");
}

function estimateText(e) {
  if (!e) return "無法預估時間";
  if (e.seconds === null) {
    const r = e.reference;
    return r ? `第一次重建，無法預估。參考：「${shortName(r.title)}」${r.n_images ? `用 ${r.n_images} 張影像` : ""}花了 ${
      duration(r.seconds)}（影像越多越久，快速預覽的訓練會短很多）` : "沒有過去的紀錄，無法預估時間";
  }
  const parts = [`約 ${duration(e.seconds)}`];
  if (e.unknown.length) parts.push(`不含「${e.unknown.join("、")}」（沒有過去的紀錄）`);
  if (e.rough) parts.push("影像會重新挑選，張數不同時差距會很大");
  return parts.join("；");
}

// ================================================================ 建立
let nextId = 0;

// 一個可以調整的參數。onChange(值, 是否合格)；值和目前相同時由呼叫端移除
function paramField(p, onChange) {
  const id = `f${nextId += 1}`;
  const input = h(p.kind === "choice" ? "select" : "input", "field");
  const start = p.value;
  const hint = h("p", "meta", "");
  if (p.kind === "bool") {
    input.type = "checkbox";
  } else if (p.kind === "choice") {
    for (const k of Object.keys(p.options)) {
      const o = h("option", "", k);
      o.value = k;
      input.append(o);
    }
  } else {
    input.type = "number";
    input.step = p.kind === "int" ? "1" : "any";
    if (p.min !== null) input.min = String(p.min);
    if (p.max !== null) input.max = String(p.max);
    input.required = !p.optional;
    if (p.optional) input.placeholder = "空白";
  }
  input.id = id;
  const label = h("label", "", p.name);
  label.htmlFor = id;
  const reset = button("還原", "btn small", () => { put(); changed(); input.focus(); });
  reset.setAttribute("aria-label", `還原「${p.name}」`);
  const card = h("article", "panel param");

  function put() {
    if (p.kind === "bool") input.checked = start === true;
    else input.value = start === null ? "" : String(start);
  }
  function read() {
    if (p.kind === "bool") return input.checked;
    if (p.kind === "choice") return input.value;
    return input.value === "" ? null : Number(input.value);
  }
  function changed() {
    const v = read();
    const same = p.kind === "choice" ? v === String(start) : v === start;
    const ok = input.checkValidity();
    card.classList.toggle("changed", !same);
    reset.hidden = same;
    hint.textContent = !ok ? `不能用：${input.validationMessage}`
      : p.kind === "choice" ? p.options[v] || "" : p.kind === "bool" ? (v ? p.enabled : p.disabled) || "" : "";
    onChange(v, same, ok);
  }

  const facts = h("dl", "facts");
  const add = (k, v) => { if (v) facts.append(h("div", "", h("dt", "", k), h("dd", "", v))); };
  add("調高", p.up);
  add("調低", p.down);
  add("建議範圍", p.range);
  add("這個場景目前", valueText(start));
  add("影響", p.affects.join("、"));
  add("改了之後", `從「${p.rerun_title}」開始重跑`);
  card.append(h("div", "param-head", h("h3", "", label), reset), h("p", "", p.what), input, hint, facts);
  put();
  reset.hidden = true;
  if (p.kind === "choice") hint.textContent = p.options[String(start)] || "";
  if (p.kind === "bool") hint.textContent = (start ? p.enabled : p.disabled) || "";
  input.addEventListener(p.kind === "int" || p.kind === "float" ? "input" : "change", changed);
  return card;
}

function choiceCards(name, items, current, onPick) {
  return h("div", "choices", ...items.map(([value, title, text]) => {
    const input = h("input", "");
    input.type = "radio";
    input.name = name;
    input.value = value;
    input.checked = value === current;
    input.addEventListener("change", () => onPick(value));
    return h("label", "panel choice", input, h("span", "", h("strong", "", title), h("span", "meta", text)));
  }));
}

// 第一次重建時還沒有「目前的版本」：先勾剛才建立場景時選的錄影，沒有紀錄時勾全部可以用的
function firstPick(scene, sessions) {
  let chosen = null;
  try { chosen = JSON.parse(sessionStorage.getItem(`gs3d.sessions.${scene}`)); } catch { /* 沒有紀錄或格式不對 */ }
  const usable = sessions.filter((s) => s.calibration_ok !== false);
  if (Array.isArray(chosen)) return usable.filter((s) => chosen.includes(s.session));
  return usable.length === 1 ? usable : usable.filter((s) => s.mode === "video");       // 照片不能合併，由使用者選一份
}

export async function buildPage(root, args, signal) {
  const { scenes, enabled } = await getJSON("/api/next/rebuild", signal);
  if (!scenes.length) {
    flow(root, [{ name: "場景", world: "off", el: screen("", pageHead("新增重建", "還沒有場景。"),
      createLink()) }], signal);
    return;
  }
  const scene = args[0];
  if (!scene) {
    flow(root, [{ name: "場景", world: "off", el: screen("wide",
      pageHead("新增重建", "用新的錄影建立場景，或選一個現有的場景調整後重建。"), createLink(),
      h("div", "choices gap", ...scenes.map((s) => link(`#/build/${enc(s.scene)}`, "panel choice",
        h("span", "", h("strong", "", s.title), h("span", "meta", s.scene))))),
      h("p", "actions", link("#/data", "quiet", "查看伺服器上的錄影"))) }], signal);
    return;
  }
  const [form] = await Promise.all([getJSON(`/api/next/rebuild/${enc(scene)}`, signal), openScene(scene, signal)]);
  const used = form.sessions.filter((s) => s.used);
  const picked = new Set((used.length ? used : firstPick(scene, form.sessions)).map((s) => s.session));
  const changes = new Map();
  const invalid = new Set();
  let quality = "standard";

  // ---- 確認區：每次改變後請伺服器檢查
  const summary = h("div", "");
  summary.setAttribute("role", "status");
  const submit = button("加入排程", "btn primary", add);
  let timer = 0;
  let turn = 0;
  signal.addEventListener("abort", () => clearTimeout(timer));

  function request() {
    return { scene, quality, sessions: form.sessions.length ? [...picked] : null, changes: Object.fromEntries(changes),
             from_step: from.value || null, name: name.value.trim() };
  }
  function schedule() {
    submit.disabled = true;
    clearTimeout(timer);
    timer = setTimeout(check, CHECK_DELAY_MS);
  }
  async function check() {
    const mine = turn += 1;
    if (invalid.size) {
      summary.replaceChildren(h("p", "problem", `請先修正：${[...invalid].join("、")}`));
      return;
    }
    try {
      const plan = await postJSON("/api/next/plan", request(), signal);
      if (mine !== turn) return;
      summary.replaceChildren(planView(plan));
      submit.disabled = false;
    } catch (e) {
      if (signal.aborted || mine !== turn) return;
      summary.replaceChildren(h("p", "problem", e.message));
    }
  }
  async function add() {
    submit.disabled = true;
    try {
      const at = start.value ? new Date(start.value).getTime() / 1000 : null;
      await postJSON("/api/next/schedule", { ...request(), not_before: at }, signal);
      location.hash = "#/queue";
    } catch (e) {
      if (signal.aborted) return;
      summary.append(h("p", "problem", `沒有加入排程：${e.message}`));
      submit.disabled = false;
    }
  }

  // ---- 1. 錄影
  const sessions = form.sessions.map((s) => {
    const box = h("input", "");
    box.type = "checkbox";
    box.checked = picked.has(s.session);
    box.addEventListener("change", () => {
      if (box.checked) picked.add(s.session); else picked.delete(s.session);
      schedule();
    });
    const other = s.calibration_ok === false;                    // 內外參不同：不能和這個場景一起重建
    box.disabled = other && !box.checked;
    const detail = [s.mode === "video" ? "錄影" : "照片", s.duration_s ? duration(s.duration_s) : "",
      s.used ? "目前的版本有用到" : "", other ? `拍攝時用的是 ${shotTime(s.calibrated)} 的標定` : ""].filter(Boolean).join(" · ");
    return h("li", "row", h("label", "pick", box, h("span", "row-text", h("strong", "", shotTime(s.created)),
      h("span", "meta", detail))),
    other ? h("span", "tag fail", "標定不同") : s.calibration_ok === null ? h("span", "tag warn", "沒有標定紀錄") : null);
  });
  const c = form.calibration;
  const calibration = c.calibrated
    ? `鏡頭標定（內外參）：${shotTime(c.calibrated)}，${c.camera || "USB"} 相機 ${c.n_cameras} 顆。每個場景用自己的標定，只能選同一份標定拍的錄影。`
    : "這個場景沒有鏡頭標定，會由電腦自行估計。";

  // ---- 3. 參數
  const list = h("div", "params");
  const fields = new Map();
  for (const p of form.params) {
    fields.set(p.key, paramField(p, (v, same, ok) => {
      if (ok) invalid.delete(p.name); else invalid.add(p.name);
      if (same) changes.delete(p.key); else changes.set(p.key, v);
      schedule();
    }));
  }
  let all = false;
  const more = button("", "btn", () => { all = !all; drawParams(); });
  function drawParams() {
    more.textContent = all ? "只顯示常用的參數" : `顯示全部 ${form.params.length} 個參數`;
    more.setAttribute("aria-expanded", String(all));
    const shown = form.params.filter((p) => all || p.level === "common" || changes.has(p.key) || invalid.has(p.name));
    list.replaceChildren(...shown.map((p) => fields.get(p.key)));
  }
  drawParams();

  // ---- 4. 名稱、開始的步驟與時間
  const labelled = (text, input, note) => {
    input.id = `f${nextId += 1}`;
    const l = h("label", "", text);
    l.htmlFor = input.id;
    return h("div", "labelled", l, input, note ? h("p", "meta", note) : null);
  };
  const name = h("input", "field");
  name.type = "text";
  name.maxLength = 60;
  name.placeholder = "例如：訓練久一點";
  name.addEventListener("input", schedule);
  const from = h("select", "field");
  for (const [value, text] of [["", "自動（只重跑受影響的步驟）"], ...form.steps.map((s) => [s.step, `從「${s.title}」開始`])]) {
    const o = h("option", "", text);
    o.value = value;
    from.append(o);
  }
  from.addEventListener("change", schedule);
  const start = h("input", "field");
  start.type = "datetime-local";

  const step = (title, ...children) => ({ name: title, world: "dim", view: () => world.cloud?.overview(0.24),
    el: screen("wide", ...children) });
  const goTo = flow(root, [
    step("錄影", scenePills("#/build/", scenes, scene),
      pageHead(`重建${shortName(form.title)}`, "只改想改的地方，其他保持目前的設定。完成後會存成新的版本，不會直接取代現在的。"),
      section("使用哪些錄影", h("p", "sub", calibration), form.sessions.length ? h("ul", "rows panel", ...sessions)
        : h("p", "empty", "伺服器上沒有這個場景的原始錄影，會沿用已經挑選好的影像。")),
      h("p", "actions", button("下一步：品質", "btn primary", () => goTo("品質")),
        button("不調整，直接確認", "btn", () => goTo("確認")))),
    step("品質", section("品質", choiceCards("quality", [
      ["standard", "標準", "使用這個場景的完整設定。"],
      ["quick", "快速預覽", "訓練步數較少，畫面比較模糊。適合先確認調整有沒有效果。"],
    ], quality, (v) => { quality = v; schedule(); })),
    h("p", "actions", button("下一步：參數", "btn primary", () => goTo("參數")), button("略過參數", "btn", () => goTo("確認")))),
    step("參數", section("調整參數（可以略過）", h("p", "sub", "不確定時，保持目前的值就好。改過的會標示出來，可以隨時還原。　",
      link("#/params", "", "所有參數的說明")), list,
      h("p", "actions", button("下一步：確認", "btn primary", () => goTo("確認")), more))),
    step("確認", section("確認", h("div", "panel confirm",
      labelled("名稱", name), labelled("從哪一步開始", from),
      labelled("最早的開始時間（可以不填）", start, "不填時，前面的工作都結束後就會開始。"),
      summary, enabled ? submit : h("p", "problem", "這個網站是唯讀模式，不能加入排程。")))),
  ], signal);
  await check();
}

function planView(p) {
  const facts = h("dl", "facts");
  const add = (k, v) => { if (v) facts.append(h("div", "", h("dt", "", k), h("dd", "", v))); };
  add("會重跑", p.step_titles.join(" → "));
  add("沿用現有的結果", p.reused.join("、"));
  add("原因", p.reasons.map((r) => r.text).join("；"));
  add("調整的參數", changesText(p.changes));
  add("鏡頭標定", p.calibration.calibrated ? `${shotTime(p.calibration.calibrated)}（${p.calibration.file}）` : "沒有");
  add("請注意", p.warnings.join(" "));
  add("預估時間", estimateText(p.estimate));
  return facts;
}

// ================================================================ 排程頁：可以操作的部分
const STEP_STATE = { passed: "完成", warned: "完成，有未達標", failed: "沒有通過", error: "錯誤", interrupted: "停止",
                     running: "進行中", waiting: "等待" };
const HISTORY_STATE = { passed: "ok", passed_with_warnings: "warn", failed: "fail", error: "fail", interrupted: "warn",
                        lost: "fail", cancelled: "" };

// 按鈕帶 data-key：每 5 秒重畫後，把焦點放回同一個按鈕
function act(text, key, onClick, label) {
  const b = button(text, "btn small", onClick);
  b.dataset.key = key;
  if (label) b.setAttribute("aria-label", label);
  return b;
}

function jobTitle(j) {
  return `${j.name || "重建"}：${j.title || j.scene}`;
}

function stepsText(j) {
  return j.steps.map((s) => (s.status === "waiting" ? s.title : `${s.title}（${STEP_STATE[s.status] || s.status}）`)).join(" → ");
}

// s = /api/next/queue 的 schedule（唯讀時 null）；send(網址, 內容, 確認文字) 由工作頁提供。
// 傳回 { running, next, history }，沒有內容時 null
export function schedulePanels(s, send) {
  if (!s) {
    return { running: null, history: null,
      next: section("接下來", h("p", "empty", "這個網站是唯讀模式，不能建立或調整排程。")) };
  }
  const url = (j, action) => `/api/next/schedule/${enc(j.job)}/${action}`;
  const queued = s.queued.map((j, i) => {
    const detail = [stepsText(j), changesText(j.changes), estimateText(j.estimate),
      j.not_before ? `${localTime(j.not_before)} 之後開始` : ""].filter(Boolean).join(" · ");
    const li = row(`${i + 1}. ${jobTitle(j)}`, detail);
    const t = jobTitle(j);
    const tools = h("div", "tools-row");
    if (i > 0) tools.append(act("往前", `${j.job}-up`, () => send(url(j, "up"), {}), `把「${t}」往前移`));
    if (i < s.queued.length - 1) tools.append(act("往後", `${j.job}-down`, () => send(url(j, "down"), {}), `把「${t}」往後移`));
    tools.append(act("取消", `${j.job}-stop`, () => send(url(j, "stop"), {}, `要取消「${t}」嗎？`), `取消「${t}」`));
    li.append(tools);
    return li;
  });
  const running = s.running.map((j) => {
    const li = row(jobTitle(j), [stepsText(j), changesText(j.changes)].filter(Boolean).join(" · "),
      j.stopping ? "正在停止" : "執行中", j.stopping ? "warn" : "ok");
    if (!j.stopping) {
      li.append(act("停止", `${j.job}-stop`, () => send(url(j, "stop"), {},
        `要停止「${jobTitle(j)}」嗎？目前這一步的進度會遺失，已經完成的步驟會保留。`), `停止「${jobTitle(j)}」`));
    }
    return li;
  });
  const history = s.history.map((j) => {
    const detail = [j.finished ? `${when(j.finished)} 結束，花了 ${duration(j.seconds)}` : `${when(j.created)} 加入`,
      changesText(j.changes), ["failed", "error"].includes(j.state) ? j.message : ""].filter(Boolean).join(" · ");
    const li = row(jobTitle(j), detail, j.state_text, HISTORY_STATE[j.state]);
    if (j.export_run) li.append(link(`#/results/${enc(j.scene)}`, "btn small", "看結果"));
    if (j.can_retry) {
      if (j.state !== "cancelled") li.append(link(`#/problem/${enc(j.job)}`, "btn small", "發生什麼事"));
      li.append(act("重新排入", `${j.job}-retry`, () => send(url(j, "retry"), {}), `重新排入「${jobTitle(j)}」`));
    }
    return li;
  });
  const status = s.paused ? "排程已暫停。執行中的工作會繼續，但不會開始下一個。" : s.waiting ? `${s.waiting}。` : "";
  return {
    running: running.length ? section("正在執行的重建", h("ul", "rows panel", ...running)) : null,
    next: section("接下來",
      h("p", "actions flush", link("#/build", "btn primary", "新增重建"),
        act(s.paused ? "繼續排程" : "暫停排程", "pause", () => send("/api/next/schedule/pause", { paused: !s.paused }))),
      status ? h("p", "sub", status) : null,
      queued.length ? h("ul", "rows panel", ...queued) : h("p", "empty", "沒有排隊中的重建。")),
    history: history.length ? section("排程的紀錄", h("ul", "rows panel", ...history)) : null,
  };
}

// ================================================================ 結果頁：版本
export function versionsPanel(scene, { versions, enabled }, reload) {
  if (!versions.length) return null;
  const message = h("p", "problem", "");
  message.hidden = true;
  message.setAttribute("role", "status");
  const base = versions.find((v) => v.current) || versions[0];          // 和目前使用的比；還沒選定時和最新的比
  const rows = versions.map((v) => {
    const detail = [when(v.created), v.n_images ? `${v.n_images} 張影像` : "", v.steps ? `訓練 ${v.steps / 1e4} 萬步` : "",
      v.psnr ? `還原度 ${number(v.psnr, 1)} dB` : "", v.n_gaussians ? `${(v.n_gaussians / 1e4).toFixed(0)} 萬個點` : "",
      v.size_mb ? `${v.size_mb} MB` : "", changesText(v.changes)].filter(Boolean).join(" · ");
    const li = row(v.name || "重建", detail, v.current ? "目前使用" : "", "ok");
    li.append(link(`/version/${enc(scene)}/${enc(v.run)}/?scene=${enc(scene)}&home=1`, "btn small", "進去看"));
    if (v !== base) {
      li.append(link(`#/compare/${enc(scene)}/${enc(v.run)}/${enc(base.run)}`, "btn small",
        base.current ? "和目前的比較" : "和最新的比較"));
    }
    if (!v.current && enabled) {
      const b = button("使用這個版本", "btn small", async () => {
        if (!confirm(`要使用 ${when(v.created)} 的版本嗎？「探索」會顯示它；其他版本會留著，之後可以再換。`)) return;
        b.disabled = true;
        try {
          await postJSON(`/api/next/versions/${enc(scene)}/${enc(v.run)}/adopt`, {});
          reload();
        } catch (e) {
          message.textContent = `沒有更換：${e.message}`;
          message.hidden = false;
          b.disabled = false;
        }
      });
      li.append(b);
    }
    return li;
  });
  return section("版本", h("p", "sub", "每次重建都會存成一個版本。先進去看看，滿意再改用它。"), message,
    h("ul", "rows panel", ...rows));
}
