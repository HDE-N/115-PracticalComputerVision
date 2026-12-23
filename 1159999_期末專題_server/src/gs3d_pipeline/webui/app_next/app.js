// 新網站（M10a 首頁、M10b 多頁；M11a 換成「掃描」風格）：依網址的 # 顯示各頁。
// 頁面內容在 showcase.js、pages.js、create.js、build.js、work.js、compare.js，資料來自 webui/preview.py 的 /api/next/…。
// 每一頁是 async (root, args, signal) 函式；離開頁面時 signal 取消未完成的讀取與定時更新。
// menu：這一頁屬於上方選單的哪一項；plain：不分段、照一般方式捲動的頁面。
// 程式來源：③ 自行撰寫（2026-12-20；M11a：2026-12-23）

import { buildPage } from "./build.js";
import { comparePage } from "./compare.js";
import { createPage } from "./create.js";
import { h } from "./dom.js";
import { effectsOn, setEffects } from "./effects.js";
import { dataPage, paramsPage, queuePage, resultsPage } from "./pages.js";
import { explorePage, howPage, playPage } from "./showcase.js";
import { problemPage, startWatching } from "./work.js";
import { applyEffects, setWorld } from "./world.js";

const PAGES = {
  explore: { title: "探索場景", render: explorePage },
  play: { title: "實拍還是模型？", render: playPage, menu: "explore", plain: true },
  how: { title: "3D 是怎麼做出來的", render: howPage, menu: "results" },
  build: { title: "新增重建", render: buildPage },
  new: { title: "用錄影建立新場景", render: createPage, menu: "build" },
  queue: { title: "工作", render: queuePage },
  results: { title: "我的場景", render: resultsPage },
  data: { title: "資料", render: dataPage, menu: "build" },
  params: { title: "參數說明", render: paramsPage, plain: true },
  // 要帶版本或工作才能開的頁面，不放在選單與頁尾（M11c）
  compare: { menu: "results", title: "版本比較", render: comparePage },
  problem: { menu: "queue", title: "發生什麼事", render: problemPage },
};
const LEAVE_MS = 180;                  // 換頁時舊內容淡出的時間（同 app.css 的 main）
const SLOW_MS = 700;                   // 超過這個時間還沒讀完，才顯示「載入中」

const main = document.getElementById("main");
let controller = null;
let first = true;

function route() {
  const [name, ...args] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  return { name: name in PAGES ? name : "explore", args };
}

function put(page) {
  main.replaceChildren(page);
  main.classList.remove("leaving");
}

function note(text) {
  return h("div", "page plain", h("p", "note", text));
}

async function show() {
  // 「跳到內容」的 #main 不是換頁
  if (location.hash === "#main" && controller) { main.focus(); return; }
  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  const { name, args } = route();
  const page = PAGES[name];
  for (const a of document.querySelectorAll("nav [data-page]")) {
    if (a.dataset.page === name) a.setAttribute("aria-current", "page");
    else if (a.dataset.page === page.menu) a.setAttribute("aria-current", "true");
    else a.removeAttribute("aria-current");
  }
  document.title = page.title;
  main.setAttribute("aria-busy", "true");
  main.classList.add("leaving");
  const root = h("div", `page ${page.plain ? "plain" : ""}`);
  const fade = new Promise((done) => { setTimeout(done, !first && effectsOn() ? LEAVE_MS : 0); });
  const slow = setTimeout(() => put(note("載入中…")), SLOW_MS);
  signal.addEventListener("abort", () => clearTimeout(slow));
  let content = root;
  try {
    await Promise.all([page.render(root, args, signal), fade]);
  } catch (e) {
    if (signal.aborted) return;
    console.error(e);
    setWorld("off");
    content = note(`讀不到這一頁的內容（${e.message}）。請確認預覽伺服器還在執行，再重新整理。`);
  }
  if (signal.aborted) return;
  clearTimeout(slow);
  if (page.plain) setWorld("off");
  put(content);
  main.setAttribute("aria-busy", "false");
  window.scrollTo(0, 0);
  if (!first) main.focus({ preventScroll: true });
  first = false;
}

// 檢查圖放大：圖片按鈕帶 data-photo（網址）與 aria-label（標題）
const photo = document.getElementById("photo");
const photoImg = document.getElementById("photo-img");
main.addEventListener("click", (e) => {
  const b = e.target.closest("[data-photo]");
  if (!b) return;
  photoImg.src = b.dataset.photo;
  photoImg.alt = b.getAttribute("aria-label") || "";
  photo.showModal();
});
document.getElementById("photo-close").addEventListener("click", () => photo.close());
photo.addEventListener("click", (e) => { if (e.target === photo) photo.close(); });
photo.addEventListener("close", () => photoImg.removeAttribute("src"));

// 特效開關；系統設定「減少動態效果」時固定關閉，不顯示開關
const fx = document.getElementById("fx");
fx.hidden = matchMedia("(prefers-reduced-motion: reduce)").matches;
fx.setAttribute("aria-pressed", String(effectsOn()));
fx.addEventListener("click", () => {
  setEffects(!effectsOn());
  fx.setAttribute("aria-pressed", String(effectsOn()));
  applyEffects();
});

applyEffects();
window.addEventListener("hashchange", show);
show();
startWatching();
