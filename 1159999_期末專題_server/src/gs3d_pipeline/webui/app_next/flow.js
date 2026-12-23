// 整頁捲動（M11a，PLAN.md 第 5.31 節 K）：一頁分成幾段，每段占滿一個畫面；捲到哪一段，背景就換成對應的畫面。
// 對齊由 CSS 的 scroll-snap 完成（app.css），捲動本身是瀏覽器原生的，滑鼠滾輪、觸控、鍵盤都照常。
// 程式來源：③ 自行撰寫（2026-12-23）

import { h, link } from "./dom.js";
import { setWorld } from "./world.js";

export function screen(cls, ...children) {
  return h("section", `screen ${cls}`, ...children);
}

// items：[{ name 章節名稱, el 該段的元素, view 捲到時要做的事, world 背景 "on" | "dim" | "off" }]，null 略過。
// 把各段放進 root；傳回 goTo(name)：捲到那一段
export function flow(root, items, signal) {
  const panels = items.filter(Boolean);
  const goTo = (name) => {
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    panels.find((p) => p.name === name)?.el.scrollIntoView({ behavior: calm ? "auto" : "smooth" });
  };
  const marks = panels.map((p, i) => {
    const a = link(location.hash || "#/", "", p.name);
    a.addEventListener("click", (e) => {
      e.preventDefault();                         // # 已經用來切換頁面，所以自己捲動
      goTo(p.name);
    });
    if (i === 0) a.setAttribute("aria-current", "true");
    return a;
  });
  const chapters = h("nav", "chapters", ...marks);
  chapters.setAttribute("aria-label", "本頁章節");

  const seen = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      const i = panels.findIndex((p) => p.el === e.target);
      setWorld(panels[i].world || "on");
      panels[i].view?.();
      panels[i].el.classList.add("on");           // 開啟特效時，內容在第一次捲到時才滑入
      marks.forEach((m, k) => (k === i ? m.setAttribute("aria-current", "true") : m.removeAttribute("aria-current")));
    }
  }, { rootMargin: "-50% 0px -50% 0px" });        // 通過畫面正中間的那一段
  for (const p of panels) seen.observe(p.el);
  signal.addEventListener("abort", () => seen.disconnect());
  root.replaceChildren(...panels.map((p) => p.el), ...(panels.length > 1 ? [chapters] : []));
  return goTo;
}
