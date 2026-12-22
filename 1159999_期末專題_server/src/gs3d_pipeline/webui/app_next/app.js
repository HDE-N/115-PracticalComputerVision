// 新網站（M10a 首頁、M10b 多頁）：依網址的 # 顯示各頁。頁面內容在 pages.js，資料來自 webui/preview.py 的 /api/next/…。
// 每一頁是 async (root, args, signal) 函式；離開頁面時 signal 取消未完成的讀取與定時更新。
// 程式來源：③ 自行撰寫（2026-12-20）

import { buildPage } from "./build.js";
import { h } from "./dom.js";
import { dataPage, paramsPage, queuePage, resultsPage } from "./pages.js";
import { explorePage, howPage, playPage } from "./showcase.js";

const PAGES = {
  explore: { title: "探索場景", render: explorePage },
  play: { title: "實拍還是模型？", render: playPage },
  how: { title: "3D 是怎麼做出來的", render: howPage },
  build: { title: "建立重建", render: buildPage },
  queue: { title: "排程", render: queuePage },
  results: { title: "重建結果", render: resultsPage },
  data: { title: "資料", render: dataPage },
  params: { title: "參數說明", render: paramsPage },
};

const main = document.getElementById("main");
let controller = null;
let first = true;

function route() {
  const [name, ...args] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  return { name: name in PAGES ? name : "explore", args };
}

async function show() {
  // 「跳到內容」的 #main 不是換頁
  if (location.hash === "#main" && controller) { main.focus(); return; }
  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  const { name, args } = route();
  for (const a of document.querySelectorAll("nav [data-page]")) {
    if (a.dataset.page === name) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = PAGES[name].title;
  main.setAttribute("aria-busy", "true");
  main.replaceChildren(h("p", "note", "載入中…"));
  window.scrollTo(0, 0);
  if (!first) main.focus({ preventScroll: true });
  first = false;
  try {
    await PAGES[name].render(main, args, signal);
  } catch (e) {
    if (signal.aborted) return;
    console.error(e);
    main.replaceChildren(h("p", "note", `讀不到這一頁的內容（${e.message}）。請確認預覽伺服器還在執行，再重新整理。`));
  } finally {
    if (!signal.aborted) main.setAttribute("aria-busy", "false");
  }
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

window.addEventListener("hashchange", show);
show();
