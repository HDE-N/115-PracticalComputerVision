// 版本比較頁 #/compare/<場景>/<A>/<B>（M11c，PLAN.md 第 5.31 節 O）。資料來自 /api/next/compare/…。
// 照片：兩個版本都沒有拿來訓練的同一張照片。3D：兩個檢視器（?pair=1）疊在一起，只露出分界的一側，相機由這裡互相轉送。
// 程式來源：③ 自行撰寫（2026-12-23）

import { button, getJSON, h, link, number, section, shortName, when } from "./dom.js";
import { flow, screen } from "./flow.js";
import { compareImages, gallery } from "./showcase.js";

const enc = encodeURIComponent;

function facts(v) {
  const out = h("dl", "facts");
  const add = (k, x) => { if (x) out.append(h("div", "", h("dt", "", k), h("dd", "", x))); };
  add("製作時間", when(v.created));
  add("影像", v.n_images ? `${v.n_images} 張` : "");
  add("訓練", v.steps ? `${v.steps / 1e4} 萬步` : "");
  add("還原度", v.psnr ? `${number(v.psnr, 1)} dB` : "");
  add("模型點數", v.n_gaussians ? `${(v.n_gaussians / 1e4).toFixed(0)} 萬` : "");
  return out;
}

function versionCard(label, v) {
  return h("article", "panel check-card", h("div", "job-title", h("h3", "", `${label}：${v.name || "重建"}`),
    v.current ? h("span", "tag ok", "目前使用") : null), facts(v));
}

// ================================================================ 3D
function frame(scene, run, title, cls) {
  const f = h("iframe", cls);
  f.title = title;
  f.src = `/version/${enc(scene)}/${enc(run)}/?scene=${enc(scene)}&pair=1`;
  return f;
}

function pair3D(d, signal) {
  const box = h("div", "pair");
  const range = h("input", "pair-range");
  range.type = "range";
  range.min = "0";
  range.max = "100";
  range.value = "50";
  range.setAttribute("aria-label", "版本 A 與版本 B 的分界，往右時 A 較多");
  const put = () => {
    box.style.setProperty("--cut", `${range.value}%`);
    range.setAttribute("aria-valuetext", `A ${range.value}%`);
  };
  range.addEventListener("input", put);
  put();
  const state = h("p", "meta", "");
  state.setAttribute("role", "status");
  const start = button(`載入兩個 3D 模型（共 ${Math.round((d.a.size_mb || 0) + (d.b.size_mb || 0))} MB）`, "btn primary big", () => {
    const frames = [frame(d.scene, d.b.run, "版本 B 的 3D 畫面", ""), frame(d.scene, d.a.run, "版本 A 的 3D 畫面", "over")];
    let last = null;
    const ready = new Set();
    addEventListener("message", (e) => {
      const i = frames.findIndex((f) => f.contentWindow === e.source);
      if (i < 0 || e.origin !== location.origin) return;
      const send = (k, pose) => frames[k].contentWindow.postMessage({ type: "gs3d-pose", pose }, location.origin);
      if (e.data?.type === "gs3d-pose") {
        last = e.data.pose;
        if (ready.has(1 - i)) send(1 - i, last);
      } else if (e.data?.type === "gs3d-ready") {
        ready.add(i);
        if (last) send(i, last);                   // 另一邊已經先走動了
        state.textContent = ready.size === 2 ? "兩邊會一起移動。WASD 移動，點畫面轉視角，按 1–9 換地點。" : "已載入一個，還有一個…";
      }
    }, { signal });
    state.textContent = "載入中…";
    box.replaceChildren(...frames, h("span", "divider"), h("span", "label left", "A"), h("span", "label right", "B"));
    start.remove();
    range.hidden = false;
  });
  range.hidden = true;
  box.append(start);
  return section("走進兩個版本", box, range, state);
}

// ================================================================ 照片
function photos(d) {
  if (!d.shots) {
    return section("同一張照片", h("p", "empty", "這兩個版本沒有共同的測試照片，不能用照片比較。"));
  }
  const url = (i, kind) => `/pair/${enc(d.scene)}/${enc(d.a.run)}/${enc(d.b.run)}/${i}/${kind}.jpg`;
  const names = { photo: "實拍", a: "版本 A", b: "版本 B" };
  const modes = [["a", "b"], ["photo", "a"], ["photo", "b"]];
  let mode = modes[0];
  const g = gallery(d.shots, (i, lazy) => compareImages(...mode.map((k) => [url(i, k), names[k]]), lazy), (i) => url(i, "a"));
  const pills = modes.map((m) => {
    const b = button(m.map((k) => names[k]).join(" / "), "pill", () => {
      mode = m;
      pills.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      g.redraw();
    });
    b.setAttribute("aria-pressed", String(m === mode));
    return b;
  });
  return section("同一張照片", h("p", "sub", "拖曳中間的線來比較。兩個版本訓練時都沒有看過這些照片。"),
    h("div", "pills pair-modes", ...pills), g.el);
}

export async function comparePage(root, [scene, a, b], signal) {
  const back = link(`#/results/${enc(scene || "")}`, "btn", "回到場景");
  if (!scene || !a || !b || a === b) {
    flow(root, [{ name: "比較", world: "off", el: screen("", h("h1", "", "選兩個版本來比較"),
      h("p", "", "到場景的「版本」，按「比較」。"), h("p", "actions", back)) }], signal);
    return;
  }
  const d = await getJSON(`/api/next/compare/${enc(scene)}/${enc(a)}/${enc(b)}`, signal);
  const wide = matchMedia("(min-width: 901px)").matches;           // 同時載入兩個模型很吃記憶體：手機只用照片
  flow(root, [
    { name: "版本", world: "off", el: screen("wide", h("h1", "", `${shortName(d.title)}的兩個版本`),
      h("div", "pair-cards", versionCard("A", d.a), versionCard("B", d.b)), h("p", "actions", back)) },
    { name: "照片", world: "off", el: screen("wide", photos(d)) },
    wide ? { name: "3D", world: "off", el: screen("wide", pair3D(d, signal)) } : null,
  ], signal);
}
