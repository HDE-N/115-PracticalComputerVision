// 用錄影建立新場景（M11b，PLAN.md 第 5.31 節 N）：選錄影 → 檢查 → 描述 → 建立，之後接到 #/build/<場景>（build.js）。
// 資料格式見 webui/intake.py、webui/fetching.py。還沒建立的內容存在瀏覽器（localStorage），離開再回來可以接著填。
// 程式來源：③ 自行撰寫（2026-12-23）

import { button, bytes, duration, fileURL, getJSON, h, link, pageHead, postJSON, row, section, shortName,
  shotTime } from "./dom.js";
import { flow, screen } from "./flow.js";

const enc = encodeURIComponent;
const DRAFT_KEY = "gs3d.draft";
const POLL_MS = 2000;
const NAME_RE = "[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}";                 // 同 adapters/pi.py 的 SCENE_RE
const ITEM = { ok: ["良好", "ok"], warn: ["注意", "warn"], bad: ["不能用", "fail"], info: ["參考", ""] };
const EMPTY = { source: "", sessions: [], name: "", kind: "", description: "", height: "", dims: ["", "", ""] };

function loadDraft() {
  try {
    const d = JSON.parse(localStorage.getItem(DRAFT_KEY) || "{}");
    const text = (k) => (typeof d[k] === "string" ? d[k] : "");
    return { ...EMPTY, source: text("source"), name: text("name"), kind: text("kind"), description: text("description"),
      height: text("height"), sessions: Array.isArray(d.sessions) ? d.sessions : [],
      dims: Array.isArray(d.dims) && d.dims.length === 3 ? d.dims.map(String) : ["", "", ""] };
  } catch {
    return { ...EMPTY };
  }
}

function saveDraft(draft) {
  try { localStorage.setItem(DRAFT_KEY, JSON.stringify(draft)); } catch { /* 瀏覽器不允許儲存：這一次仍然可以填完 */ }
}

function bar(fraction, label) {
  const p = h("progress", "bar");
  p.max = 1;
  p.value = fraction;
  p.setAttribute("aria-label", label);
  return p;
}

// 名稱是拍攝時間："20261219_172048" → "12/19 17:20"
function nameTime(session) {
  const m = /^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})/.exec(session || "");
  return m ? shotTime(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}`) : session;
}

function busyCheck(s) {
  return s.checking && s.checking.state !== "error";
}

let nextId = 0;
function labelled(text, input, note) {
  input.id = `n${nextId += 1}`;
  const l = h("label", "", text);
  l.htmlFor = input.id;
  return h("div", "labelled", l, input, note ? h("p", "meta", note) : null);
}

function textField(type, value, onInput) {
  const input = h("input", "field");
  input.type = type;
  input.value = value;
  input.addEventListener("input", () => onInput(input.value, input));
  return input;
}

export async function createPage(root, args, signal) {
  let data = await getJSON("/api/next/recordings", signal);
  const draft = loadDraft();
  let creating = false;

  const group = () => data.groups.find((g) => g.scene === draft.source) || null;
  const picked = () => (group()?.sessions || []).filter((s) => draft.sessions.includes(s.session));

  // 換一個場景資料夾：還沒有場景的資料夾，名稱直接用資料夾的名稱
  function choose(scene) {
    const g = data.groups.find((x) => x.scene === scene);
    if (!g) return;
    if (draft.source !== scene) {
      draft.sessions = [];
      const auto = !draft.name || draft.name === draft.source;
      if (auto) draft.name = g.has_config ? "" : scene;
    }
    draft.source = scene;
    name.value = draft.name;
    changed();
  }
  function changed() {
    saveDraft(draft);
    drawList();
    drawChecks();
    drawSummary();
  }

  // ---- 1. 錄影
  const list = h("div", "");
  const pi = h("div", "", h("p", "empty", "正在連線到樹莓派…"));
  const download = h("div", "");
  download.setAttribute("role", "status");
  const toCheck = button("下一步：檢查", "btn primary", () => { startChecks(); goTo("檢查"); });

  function sessionRow(s) {
    const box = h("input", "");
    box.type = "checkbox";
    box.checked = draft.sessions.includes(s.session);
    box.addEventListener("change", () => {
      draft.sessions = box.checked ? [...draft.sessions, s.session] : draft.sessions.filter((x) => x !== s.session);
      saveDraft(draft);
      drawNote();
      drawChecks();
      drawSummary();
    });
    const detail = [s.mode === "video" ? "錄影" : "照片", s.duration_s ? duration(s.duration_s) : s.groups ? `${s.groups} 組` : "",
      s.cameras ? `${s.cameras} 顆鏡頭` : "", bytes(s.bytes), s.calibrated ? `${shotTime(s.calibrated)} 的標定` : "沒有標定紀錄",
      s.copied_from ? `和 ${s.copied_from} 是同一份` : ""].filter(Boolean).join(" · ");
    const worst = s.check ? ["bad", "warn"].find((k) => s.check.items.some((i) => i.state === k)) || "ok" : null;
    return h("li", "row", h("label", "pick", box, h("span", "row-text", h("strong", "", shotTime(s.created)),
      h("span", "meta", detail))), worst ? h("span", `tag ${ITEM[worst][1]}`, `檢查：${ITEM[worst][0]}`) : null);
  }

  const note = h("p", "problem", "");
  note.setAttribute("role", "status");
  // 送出前就能看出不能合在一起的選擇；伺服器建立時會再檢查一次
  function conflict() {
    const p = picked();
    if (new Set(p.map((s) => s.calibrated)).size > 1) return "選到的錄影用了不同的鏡頭標定，不能一起重建。請分成不同的場景。";
    if (p.length > 1 && p.some((s) => s.mode !== "video")) return "照片一次只能選一份。";
    return "";
  }
  function drawNote() {
    note.textContent = conflict();
    note.hidden = !note.textContent;
    toCheck.disabled = !picked().length || Boolean(note.textContent);
  }
  function drawList() {
    const g = group();
    const pills = h("div", "pills", ...data.groups.map((x) => {
      const b = button(shortName(x.title), "pill", () => {
        choose(x.scene);
        list.querySelector('[aria-pressed="true"]')?.focus({ preventScroll: true });     // 清單重畫後保留鍵盤焦點
      });
      b.setAttribute("aria-pressed", String(x.scene === draft.source));
      b.title = x.scene;
      return b;
    }));
    list.replaceChildren(...(data.groups.length ? [pills] : [h("p", "empty", "伺服器上還沒有錄影。")]),
      ...(g ? [h("p", "sub gap", g.has_config
        ? `這些錄影已經用在「${g.title}」。可以用同一批錄影另外建立一個場景，原本的場景不受影響。`
        : "這些錄影還沒有建立過場景。同一個地方分幾次錄的，可以一起選。"),
      h("ul", "rows panel", ...g.sessions.map(sessionRow))]
        : data.groups.length ? [h("p", "sub gap", "選一個資料夾，再勾選要使用的錄影。")] : []));
    drawNote();
  }

  async function loadPi() {
    try {
      const p = await getJSON("/api/next/pi", signal);
      if (!p.ok) {
        pi.replaceChildren(h("p", "sub", p.configured ? `連不上樹莓派：${p.error}`
          : "還沒有設定樹莓派的位址。請在 configs/pipeline.yaml 的 pi.host 填入它的 IP，再重新開啟網站。"),
        p.configured ? button("再試一次", "btn small", loadPi) : "");
        return;
      }
      const fresh = p.sessions.filter((s) => !s.local);
      pi.replaceChildren(fresh.length ? h("ul", "rows panel", ...fresh.map(piRow)) : h("p", "sub", "樹莓派上的錄影都已經下載了。"));
    } catch (e) {
      if (!signal.aborted) pi.replaceChildren(h("p", "problem", `讀不到樹莓派的清單：${e.message}`));
    }
  }
  function piRow(s) {
    const li = row(`${s.scene}：${nameTime(s.session)}`, [s.kind === "video" ? "錄影" : "照片",
      s.duration_s ? duration(s.duration_s) : "", bytes(s.bytes), s.reason || "", s.partial ? "下載到一半，會接著下載" : ""]
      .filter(Boolean).join(" · "));
    if (s.downloadable && data.enabled) {
      const b = button("下載", "btn small", async () => {
        b.disabled = true;
        try {
          await postJSON("/api/next/fetch", { scene: s.scene, session: s.session, kind_on_pi: s.kind }, signal);
          await refresh();
        } catch (e) {
          if (!signal.aborted) download.replaceChildren(h("p", "problem", `沒有開始下載：${e.message}`));
        }
        b.disabled = false;
      });
      b.setAttribute("aria-label", `下載 ${s.scene} ${nameTime(s.session)}`);
      li.append(b);
    }
    return li;
  }
  function drawDownload() {
    const f = data.fetch;
    if (!f || f.state === "done") { download.replaceChildren(); return; }
    const what = `${f.scene}：${nameTime(f.session)}`;
    download.replaceChildren(f.state === "running"
      ? h("div", "", h("p", "sub", `正在下載 ${what}。${f.message}`), f.progress === null ? "" : bar(f.progress, `下載 ${what}`))
      : h("p", "problem", `上一次下載沒有完成（${what}）：${f.message}。再按一次會接著下載。`));
  }

  // ---- 2. 檢查
  const checks = h("div", "");
  const checkProblem = h("p", "problem", "");
  checkProblem.hidden = true;
  checkProblem.setAttribute("role", "alert");
  async function startChecks() {
    if (!data.enabled) return;
    checkProblem.hidden = true;
    try {
      for (const s of picked()) {
        if (!s.check && !busyCheck(s)) await postJSON("/api/next/check", { scene: draft.source, session: s.session }, signal);
      }
      await refresh();
    } catch (e) {
      if (signal.aborted) return;
      checkProblem.textContent = `沒有開始檢查：${e.message}`;
      checkProblem.hidden = false;
    }
  }
  function checkCard(s) {
    const head = h("div", "job-title", h("h3", "", shotTime(s.created)));
    const card = h("article", "panel check-card", head);
    if (busyCheck(s)) {
      card.append(h("p", "sub", s.checking.state === "waiting" ? "等待檢查" : "正在檢查抽樣的畫面"),
        bar(s.checking.progress, `檢查 ${shotTime(s.created)}`));
    } else if (s.check) {
      if (s.check.sheet) {
        const b = h("button", "btn small", "看縮圖");
        b.type = "button";
        b.dataset.photo = fileURL(s.check.sheet);
        b.setAttribute("aria-label", `${shotTime(s.created)} 的縮圖`);
        head.append(b);
      }
      card.append(h("ul", "rows flat", ...s.check.items.map((i) =>
        row(i.title, `${i.value}${i.advice ? `。${i.advice}` : ""}`, ...ITEM[i.state]))));
    } else if (s.checking) {
      card.append(h("p", "problem", `檢查沒有完成：${s.checking.error}`), button("再檢查一次", "btn small", startChecks));
    } else {
      card.append(h("p", "sub", "還沒有檢查。"));
    }
    return card;
  }
  let drawn = "";
  function drawChecks() {
    const p = picked();
    const key = JSON.stringify(p.map((s) => [s.session, s.check, s.checking]));
    if (key === drawn) return;                                       // 沒有變化時不重畫，保留鍵盤焦點
    drawn = key;
    const waiting = data.enabled && p.some((s) => !s.check && !s.checking);
    checks.replaceChildren(...(p.length ? p.map(checkCard) : [h("p", "empty", "還沒有選錄影。")]),
      ...(waiting ? [h("p", "actions", button("開始檢查", "btn", startChecks))] : []));
  }

  // ---- 3. 描述
  const set = (key) => (v) => { draft[key] = v; saveDraft(draft); drawSummary(); };
  const name = textField("text", draft.name, set("name"));
  name.pattern = NAME_RE;
  name.maxLength = 64;
  name.required = true;
  name.autocomplete = "off";
  name.placeholder = "例如：room_002";
  const description = textField("text", draft.description, set("description"));
  description.maxLength = 200;
  description.placeholder = "例如：圖書館一樓";
  const height = textField("number", draft.height, set("height"));
  height.min = "0";
  height.max = "200";
  height.step = "any";
  height.placeholder = "0";
  const dims = ["長", "寬", "高"].map((text, i) => {
    const input = textField("number", draft.dims[i], (v) => { draft.dims[i] = v; saveDraft(draft); drawSummary(); });
    input.min = "0.1";
    input.step = "any";
    input.placeholder = text;
    input.setAttribute("aria-label", `物品的${text}（公分）`);
    return input;
  });
  const onlyRoom = labelled("標定板離地板多高（公分）", height,
    "放在地上時填 0，放在桌上時量桌面到地板的高度。沒有填對的話，地板可能會被切掉。");
  const onlyObject = h("fieldset", "labelled plain-set", h("legend", "", "物品的實際大小（公分，可以不填）"), h("div", "three", ...dims),
    h("p", "meta", "有填的話，完成後會和模型量出來的大小比較。三個數字要一起填。"));
  const kinds = h("div", "choices", ...[["object", "桌上的物品", "繞著桌子拍一個或幾個物品。"],
    ["room", "房間", "在室內邊走邊拍，完成後可以走進去看。"]].map(([value, title, text]) => {
    const input = h("input", "");
    input.type = "radio";
    input.name = "kind";
    input.value = value;
    input.checked = draft.kind === value;
    input.addEventListener("change", () => { draft.kind = value; saveDraft(draft); drawKind(); drawSummary(); });
    return h("label", "panel choice", input, h("span", "", h("strong", "", title), h("span", "meta", text)));
  }));
  function drawKind() {
    onlyRoom.hidden = draft.kind !== "room";
    onlyObject.hidden = draft.kind !== "object";
  }

  // ---- 4. 建立
  const summary = h("div", "");
  summary.setAttribute("role", "status");
  const failure = h("p", "problem", "");
  failure.hidden = true;
  failure.setAttribute("role", "alert");
  const submit = button("建立場景", "btn primary", create);

  // 還不能建立的原因；可以建立時是空的清單
  function problems() {
    const out = [];
    const filled = draft.dims.filter((v) => v !== "").length;
    if (!picked().length) out.push("還沒有選錄影");
    if (conflict()) out.push(conflict().replace(/。$/, ""));
    if (picked().some((s) => s.check?.items.some((i) => i.state === "bad"))) out.push("有錄影不能用，請看「檢查」");
    if (!name.validity.valid) out.push(draft.name ? "名稱只能用英文、數字、底線和減號" : "還沒有填名稱");
    if (!draft.kind) out.push("還沒有選物品或房間");
    if (draft.kind === "room" && !height.validity.valid) out.push("標定板的高度要在 0 到 200 公分之間");
    if (draft.kind === "object" && ((filled && filled < 3) || dims.some((d) => !d.validity.valid))) {
      out.push("物品的大小要填三個大於 0 的數字，或全部留空");
    }
    return out;
  }
  function drawSummary() {
    const p = picked();
    const facts = h("dl", "facts");
    const add = (k, v) => { if (v) facts.append(h("div", "", h("dt", "", k), h("dd", "", v))); };
    add("名稱", draft.name);
    add("類型", { object: "桌上的物品", room: "房間" }[draft.kind]);
    add("錄影", p.map((s) => shotTime(s.created)).join("、"));
    add("鏡頭標定", p[0]?.calibrated ? `${shotTime(p[0].calibrated)}（拍攝當時的那一份）` : p.length ? "沒有紀錄" : "");
    add("說明", draft.description);
    const bad = problems();
    const unchecked = p.filter((s) => !s.check).length;
    summary.replaceChildren(facts, bad.length ? h("p", "problem", `${bad.join("；")}。`)
      : unchecked ? h("p", "sub gap", `有 ${unchecked} 份錄影還沒檢查完。可以先建立，但建議看過檢查結果再開始重建。`) : "");
    submit.disabled = creating || bad.length > 0;
  }
  async function create() {
    creating = true;
    failure.hidden = true;
    drawSummary();
    const size = draft.dims.every((v) => v !== "") ? draft.dims.map((v) => Number(v) * 10) : null;     // 公分 → mm
    try {
      const made = await postJSON("/api/next/scenes", { source: draft.source, sessions: picked().map((s) => s.session),
        name: draft.name, kind: draft.kind, description: draft.description.trim(),
        board_height_cm: draft.kind === "room" ? Number(draft.height || 0) : 0,
        object_dims_mm: draft.kind === "object" ? size : null }, signal);
      try {
        localStorage.removeItem(DRAFT_KEY);
        sessionStorage.setItem(`gs3d.sessions.${made.scene}`, JSON.stringify(made.sessions));           // build.js 先幫忙勾好
      } catch { /* 瀏覽器不允許儲存：到下一頁自己勾選 */ }
      location.hash = `#/build/${enc(made.scene)}`;
    } catch (e) {
      if (signal.aborted) return;
      creating = false;
      drawSummary();
      failure.textContent = `沒有建立：${e.message}`;
      failure.hidden = false;
    }
  }

  // ---- 檢查或下載進行中時，定時更新
  let timer = 0;
  signal.addEventListener("abort", () => clearTimeout(timer));
  async function refresh() {
    clearTimeout(timer);
    const before = data.fetch?.state;
    data = await getJSON("/api/next/recordings", signal);
    drawDownload();
    drawChecks();
    drawSummary();
    if (before === "running" && data.fetch?.state !== "running") {   // 下載結束：清單多了一份
      drawList();
      loadPi();
    }
    poll();
  }
  function poll() {
    clearTimeout(timer);
    const active = data.fetch?.state === "running" || data.groups.some((g) => g.sessions.some(busyCheck));
    if (active) timer = setTimeout(() => refresh().catch(() => { if (!signal.aborted) poll(); }), POLL_MS);
  }

  const step = (title, ...children) => ({ name: title, world: "off", el: screen("wide", ...children) });
  const goTo = flow(root, [
    step("錄影", pageHead("用錄影建立新場景", "選錄影、看檢查結果、寫下這是什麼地方，再到下一頁開始重建。"),
      data.enabled ? null : h("p", "problem", "這個網站是唯讀模式，只能看，不能檢查或建立。"),
      section("伺服器上的錄影", list, note, h("p", "actions", toCheck,
        h("span", "meta", `硬碟還有 ${bytes(data.free_bytes)}`))),
      section("樹莓派上的錄影", download, pi)),
    step("檢查", section("檢查", h("p", "sub", "從每份錄影抽一些畫面，先找出會浪費重建時間的問題。「參考」只列出數字，沒有好壞的標準。"),
      checkProblem, checks, h("p", "actions", button("下一步：描述", "btn primary", () => goTo("描述"))))),
    step("描述", section("這是什麼地方", kinds, h("div", "panel confirm gap",
      labelled("名稱", name, "只能用英文、數字、底線和減號，之後不能改。"),
      labelled("說明（可以不填）", description, "會顯示在網站上。"), onlyRoom, onlyObject),
    h("p", "actions", button("下一步：建立", "btn primary", () => goTo("建立"))))),
    step("建立", section("建立場景", h("div", "panel confirm", summary, failure, data.enabled ? submit : null,
      h("p", "meta", "這一步只建立設定，不會開始計算。下一頁可以選品質並加入排程。")))),
  ], signal);

  drawKind();
  const first = args[0] || (group() ? draft.source : data.groups.find((g) => !g.has_config)?.scene);
  if (first && first !== draft.source) choose(first);
  changed();
  drawDownload();
  poll();
  loadPi();
}

// 新增頁最上面的入口
export function createLink() {
  return h("p", "actions", link("#/new", "btn primary", "用錄影建立新場景"));
}
