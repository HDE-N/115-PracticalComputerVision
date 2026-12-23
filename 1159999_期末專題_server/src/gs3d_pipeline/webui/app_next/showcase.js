// 首頁、挑戰、原理，以及「實拍 / 模型」比較（M10e，PLAN.md 第 5.27 節 J）。資料格式見 webui/showcase.py。
// M11a（2026-12-23，第 5.31 節 K）：首頁與原理改成一段一個畫面，背景是場景的點雲。
// M11c（2026-12-23，第 5.31 節 O）：compareImages、gallery 由版本比較頁（compare.js）共用。
// 程式來源：③ 自行撰寫（2026-12-22）

import { button, duration, fileURL, getJSON, h, link, pageHead, scenePills, section, shortName } from "./dom.js";
import { countUp, effectsOn } from "./effects.js";
import { flow, screen } from "./flow.js";
import { openScene, world } from "./world.js";

const enc = encodeURIComponent;
const shotURL = (scene, i, kind) => `/shot/${enc(scene)}/${i}/${kind}.jpg`;

function image(src, alt, cls, lazy = true) {
  const img = h("img", cls || "");
  img.src = src;
  img.alt = alt;
  if (lazy) img.loading = "lazy";
  img.decoding = "async";
  return img;
}

function wan(n) {
  if (n < 1e4) return Math.round(n).toLocaleString("zh-TW");
  return `${(n / 1e4).toFixed(n >= 1e6 ? 0 : 1)} 萬`;
}

// ================================================================ 比較
// 兩張同樣大小的圖，拖曳分界。用透明的 range 蓋滿整張圖：滑鼠、觸控、鍵盤（左右鍵）都能操作。
// left、right：[網址, 名稱]
export function compareImages(left, right, lazy = true) {
  const under = image(right[0], right[1], "", lazy);
  const over = image(left[0], left[1], "over", lazy);
  const range = h("input", "");
  range.type = "range";
  range.min = "0";
  range.max = "100";
  range.step = "1";
  range.value = "50";
  range.setAttribute("aria-label", `「${left[1]}」與「${right[1]}」的分界，往右時左邊的較多`);
  const box = h("div", "compare", under, over, h("span", "divider"), h("span", "label left", left[1]),
    h("span", "label right", right[1]), range);
  const put = () => {
    box.style.setProperty("--cut", `${range.value}%`);
    range.setAttribute("aria-valuetext", `${left[1]} ${range.value}%`);
  };
  range.addEventListener("input", put);
  put();
  return box;
}

// 左邊實拍、右邊模型
export function compare(scene, i, lazy = true) {
  return compareImages([shotURL(scene, i, "photo"), "實拍"], [shotURL(scene, i, "model"), "3D 模型"], lazy);
}

// 大圖 + 其他角度的縮圖。big(第幾張, 是否延後載入) 傳回大圖；thumb(第幾張) 傳回縮圖的網址
export function gallery(n, big, thumb) {
  let at = 0;
  const stage = h("div", "", big(0, true));
  const show = (i) => {
    at = i;
    stage.replaceChildren(big(i, false));
    thumbs.forEach((x, k) => x.setAttribute("aria-pressed", String(k === i)));
  };
  const thumbs = Array.from({ length: n }, (_, i) => {
    const b = button("", "view", () => show(i));
    b.setAttribute("aria-label", `第 ${i + 1} 個角度`);
    b.setAttribute("aria-pressed", String(i === 0));
    b.append(image(thumb(i), ""));
    return b;
  });
  return { el: h("div", "gallery", stage, n > 1 ? h("div", "views", ...thumbs) : null), redraw: () => show(at) };
}

// 結果頁
export function compareGallery(scene, n) {
  if (!n) return null;
  return section("實拍和模型比一比",
    h("p", "sub", "拖曳中間的線來比較。這些角度沒有拿來訓練，所以能看出模型真正學到多少。"),
    gallery(n, (i, lazy) => compare(scene, i, lazy), (i) => shotURL(scene, i, "model")).el);
}

// ================================================================ 每一步花多少時間（單一數列的長條圖，數值直接標在旁邊）
export function timeBars(steps) {
  const rows = steps.filter((s) => s.seconds !== null);
  if (rows.length < 2) return null;
  const max = Math.max(...rows.map((s) => s.seconds));
  const total = rows.reduce((a, s) => a + s.seconds, 0);
  return h("ul", "panel times", ...rows.map((s) => {
    const share = total ? s.seconds / total : 0;
    const mark = h("span", "mark");
    mark.style.width = `${max ? (100 * s.seconds) / max : 0}%`;
    const percent = share < 0.01 ? "不到 1%" : `${Math.round(share * 100)}%`;
    const li = h("li", "", h("span", "time-name", s.title), h("span", "track", mark),
      h("span", "time-value", duration(s.seconds)));
    li.title = `${s.title}：${duration(s.seconds)}，占全部的 ${percent}`;
    return li;
  }));
}

// ================================================================ 首頁
// 檢視器存在瀏覽器的探索紀錄（web_next/js/world.js 的 Explored）；沒去過時 null
function explored(s) {
  try {
    const d = JSON.parse(localStorage.getItem(`gs3d.explore.${s.scene}.${s.export_run || ""}`) || "null");
    if (!d) return null;
    return { ratio: typeof d.ratio === "number" ? d.ratio : null, places: (d.places || []).length };
  } catch {
    return null;
  }
}

// 首頁「選擇場景」的一條：點下去直接進入 3D
function lane(s, info) {
  const a = link(`/viewer/?scene=${enc(s.scene)}&home=1`, "");
  if (info?.shots || s.has_cover) {
    const img = image(info?.shots ? shotURL(s.scene, Math.floor(info.shots / 2), "model") : `/cover/${enc(s.scene)}`, "");
    img.addEventListener("error", () => img.remove());
    a.append(img);
  }
  const seen = explored(s);
  const progress = !seen ? "還沒去過" : seen.ratio !== null ? `探索了 ${Math.round(seen.ratio * 100)}%` : "去過了";
  a.append(h("div", "", h("strong", "", shortName(s.description || s.scene)),
    h("span", "", [s.n_gaussians ? `${wan(s.n_gaussians)} 個點` : "", progress].filter(Boolean).join(" · "))));
  return a;
}

// ================================================================ 地點（首頁、場景頁共用）
let place = 0;                         // 目前選的地點；換頁時保留
let placeScene = "";

export function placesItem(info) {
  if (!info?.tour.length || !world.cloud) return null;       // 沒有點雲時按了不會動，不顯示
  if (placeScene !== info.scene) [place, placeScene] = [0, info.scene];
  const stops = info.tour.map((p, i) => {
    const b = button("", "", () => {
      place = i;
      world.cloud.visit(p);
      stops.forEach((x, k) => x.setAttribute("aria-pressed", String(k === i)));
    });
    b.append(h("span", "", String(i + 1)), p.name);
    b.setAttribute("aria-pressed", String(i === place));
    return b;
  });
  return { name: "地點", stops, view: () => world.cloud.visit(info.tour[place]), el: screen("", h("h2", "", "站到現場去看"),
    h("p", "", "選一個地點，或按數字鍵 1–9，畫面會移動到那裡。"), h("div", "stops", ...stops)) };
}

// 數字鍵 1–9：捲到「地點」並移動過去
export function placeKeys(item, goTo, signal) {
  if (!item) return;
  addEventListener("keydown", (e) => {
    const b = item.stops[Number(e.key) - 1];
    if (!b || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
    b.click();
    goTo(item.name);
  }, { signal });
}

function figure(value, unit, label) {
  return h("div", "figure", h("dt", "", label), h("dd", "", value, h("small", "", unit)));
}

function totalsStrip(t) {
  const list = h("dl", "figures",
    figure(String(t.scenes), "個", "重建完成的場景"),
    t.recorded_s ? figure((t.recorded_s / 60).toFixed(0), "分鐘", "拍攝的錄影") : null,
    figure(wan(t.images), "張", "算出位置的影像"),
    figure(wan(t.points), "個", "模型的點"),
    figure((t.compute_s / 3600).toFixed(0), "小時", "電腦計算的時間"));
  return section("到目前為止", list);
}

export async function explorePage(root, args, signal) {
  const [{ scenes }, show] = await Promise.all([
    getJSON("/api/next/scenes", signal), getJSON("/api/next/showcase", signal)]);
  const lead = scenes.find((s) => s.type === "room") || scenes[0];          // 最新的空間；沒有時用最新的物品
  if (!lead) {
    flow(root, [{ name: "開始", el: screen("", h("h1", "", "走進重建的世界"),
      h("p", "", "還沒有可以進入的場景。重建完成並匯出後，會出現在這裡。"),
      h("p", "actions", link("#/build", "btn primary", "新增重建"))) }], signal);
    return;
  }
  const info = new Map(show.scenes.map((s) => [s.scene, s]));
  const quiz = show.scenes.find((s) => s.shots);
  const at = await openScene(lead.scene, signal);
  const total = h("b", "", (lead.n_gaussians || 0).toLocaleString("en-US"));
  if (effectsOn()) countUp(total, lead.n_gaussians || 0, (n) => Math.round(n).toLocaleString("en-US"), 3.2, signal);
  const size = (label, v) => h("div", "", h("dt", "", label), h("dd", "", v.toFixed(2), h("small", "", "m")));
  const places = placesItem(at);
  const goTo = flow(root, [
    { name: "開始", view: () => world.cloud?.overview(0.24), el: screen("",
      h("h1", "", total, `個點，重建出${shortName(lead.description || lead.scene)}`),
      h("p", "", "用樹莓派錄影，再由電腦算出每一個點的位置和顏色。你可以直接走進去。"),
      h("p", "actions", link(`/viewer/?scene=${enc(lead.scene)}&home=1`, "btn primary big", "進入 3D"),
        link(`#/results/${enc(lead.scene)}`, "quiet", "看重建結果"))) },
    at?.size ? { name: "尺寸", view: () => world.cloud?.measure(0.22), el: screen("", h("h2", "", "量出空間的大小"),
      h("dl", "spec", size("長", at.size.length), size("寬", at.size.width), size("高", at.size.height)),
      h("p", "", "尺寸由現場的標定板換算，還沒有用捲尺核對。")) } : null,
    places,
    { name: "場景", el: screen("select", h("h2", "", "選擇場景"),
      h("div", "lanes", ...scenes.map((s) => lane(s, info.get(s.scene))))) },
    quiz ? { name: "挑戰", world: "dim", view: () => world.cloud?.overview(0.24), el: screen("wide", challengeBanner(quiz)) } : null,
    show.scenes.length ? { name: "累計", world: "dim", view: () => world.cloud?.overview(0.24),
      el: screen("wide", totalsStrip(show.totals)) } : null,
  ], signal);
  placeKeys(places, goTo, signal);
}

function challengeBanner(s) {
  const best = bestScore();
  return h("div", "banner",
    h("div", "banner-text", h("h2", "", "實拍還是模型？"),
      h("p", "", "看一張圖，猜它是真的照片，還是電腦重建的 3D 畫面。一共 8 題，有幾題不容易分辨。"),
      h("p", "actions", link("#/play", "btn primary big", best === null ? "開始挑戰" : "再挑戰一次"),
        best === null ? null : h("span", "meta", `你的最高分：${best} / ${ROUNDS}`))),
    h("div", "banner-pair", image(shotURL(s.scene, 0, "photo"), ""), image(shotURL(s.scene, s.shots - 1, "model"), "")));
}

// ================================================================ 挑戰：實拍還是模型？
const ROUNDS = 8;
const BEST_KEY = "gs3d.play.best";
const CLUES = [
  "看地板和木頭：模型常把細小的紋理抹平。",
  "看暗的地方：照片會有細碎的雜訊，模型通常比較乾淨。",
  "看畫面邊緣和近處的東西：很少被拍到的地方，模型會糊掉。",
  "看反光：反光會跟著相機移動，模型比較難學會。",
  "看小字和細線：筆畫黏在一起，多半是模型。",
];

function bestScore() {
  try {
    const n = Number.parseInt(localStorage.getItem(BEST_KEY), 10);
    return Number.isInteger(n) ? n : null;
  } catch {
    return null;
  }
}

function saveBest(n) {
  try { localStorage.setItem(BEST_KEY, String(n)); } catch { /* 無痕模式：不記錄 */ }
}

function shuffled(list) {
  const a = [...list];
  for (let i = a.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

function verdict(score) {
  if (score === ROUNDS) return "全部答對！你的眼睛非常敏銳。";
  if (score >= 6) return "很厲害，大部分的模型都騙不過你。";
  if (score >= 4) return "和亂猜差不多，代表模型已經很像真的了。";
  return "被模型騙倒了。這其實是在稱讚它！";
}

export async function playPage(root, args, signal) {
  const { scenes } = await getJSON("/api/next/showcase", signal);
  const pool = scenes.flatMap((s) => Array.from({ length: s.shots }, (_, i) => ({ scene: s.scene, title: s.title, i })));
  if (pool.length < ROUNDS) {
    root.replaceChildren(pageHead("實拍還是模型？", "至少要有一個訓練完成的場景才能玩。"));
    return;
  }

  function start() {
    // 照片與模型各半再打亂：不會剛好全部都是同一種
    const kinds = shuffled(Array.from({ length: ROUNDS }, (_, k) => (k % 2 ? "photo" : "model")));
    const rounds = shuffled(pool).slice(0, ROUNDS).map((q, k) => ({ ...q, kind: kinds[k] }));
    const clues = shuffled(CLUES);
    let score = 0;
    ask(0);

    function ask(k) {
      const q = rounds[k];
      const next = rounds[k + 1];
      if (next) new Image().src = shotURL(next.scene, next.i, next.kind);       // 先下載下一題，按下去不用等
      const picture = h("div", "question", image(shotURL(q.scene, q.i, q.kind), "這是照片，還是 3D 模型？", "", false));
      const answers = h("div", "answers",
        button("實拍照片", "btn big", () => reveal("photo")), button("3D 模型", "btn big", () => reveal("model")));
      const result = h("div", "answer");
      result.setAttribute("role", "status");
      root.replaceChildren(pageHead("實拍還是模型？", "看清楚細節，再決定。"),
        h("div", "game", h("p", "game-state", h("span", "", `第 ${k + 1} 題，共 ${ROUNDS} 題`), h("span", "", `答對 ${score} 題`)),
          picture, answers, result));

      function reveal(guess) {
        const right = guess === q.kind;
        if (right) score += 1;
        picture.replaceChildren(compare(q.scene, q.i, false));
        const go = button(next ? "下一題" : "看結果", "btn primary big", () => (next ? ask(k + 1) : finish()));
        answers.replaceChildren(go);
        result.replaceChildren(
          h("p", `result ${right ? "ok" : "fail"}`, `${right ? "答對了" : "答錯了"}，這張是${q.kind === "photo" ? "實拍照片" : "3D 模型"}。`),
          h("p", "", clues[k % clues.length]), h("p", "meta", `拖曳上面的線，比較兩邊的差別。場景：${q.title}`));
        go.focus({ preventScroll: true });
      }
    }

    function finish() {
      const old = bestScore();
      if (old === null || score > old) saveBest(score);
      const again = button("再玩一次", "btn primary big", start);
      root.replaceChildren(pageHead("實拍還是模型？", ""),
        h("div", "game panel finish", h("p", "score", String(score), h("small", "", ` / ${ROUNDS}`)), h("p", "", verdict(score)),
          h("p", "meta", old === null ? "這是你的第一次挑戰。" : score > old ? `新紀錄！之前最高是 ${old} 題。` : `你的最高分是 ${old} 題。`),
          h("div", "actions", again, link("#/how", "btn", "看看模型是怎麼做出來的"))));
      again.focus({ preventScroll: true });
    }
  }
  start();
}

// ================================================================ 原理
// 每一步的比喻與重點；說明（what）與數字由伺服器提供
const TELL = {
  ingest: "就像把一卷底片放進暗房。先檢查每一格有沒有損壞、時間對不對，後面才不會白做工。",
  preprocess: "錄影裡有很多幾乎一樣或晃到的畫面。電腦替每一段時間挑出最清楚的一張，圖表顯示挑選的結果。",
  sfm: "人有兩隻眼睛，所以能感覺遠近。電腦比對不同照片裡的同一個角落，反推每張照片是站在哪裡拍的。圖上的彩色點就是拍攝位置。",
  align: "電腦只知道比例，不知道實際多大。畫面裡的棋盤格每格剛好 3 公分，用它就能把模型換算成真實的公尺。",
  train: "用幾十萬到幾百萬個半透明的彩色小橢圓拼出場景。電腦反覆畫出畫面、和照片比對、修正，做上幾萬到幾十萬次。",
  cleanup: "訓練後會留下漂浮的殘影和太透明的點。把它們拿掉，畫面更乾淨，檔案也更小。",
  evaluate: "因為模型是真實大小，可以直接在裡面量尺寸。教室還會算出哪裡可以走，所以你在裡面不會穿牆。",
  export: "最後轉成瀏覽器可以讀的檔案。3D 畫面由你自己的電腦或手機即時繪製。",
};

const TERMS = [
  ["3D 高斯（Gaussian Splatting）", "用大量半透明的彩色小橢圓表示場景的方法。每個橢圓有自己的位置、大小、方向、顏色和透明度，疊在一起就成為畫面。"],
  ["相機位置（SfM）", "從很多張照片反推每張是在哪裡、朝哪個方向拍的。這是整個流程最花時間的步驟之一。"],
  ["標定板（ChArUco）", "印著棋盤格與方塊圖案的板子。電腦認得每一格，所以能算出真實尺寸，也能校正鏡頭變形。"],
  ["畫面還原度（PSNR）", "模型畫面和照片的接近程度，單位是 dB，越高越像。本專題的標準是 25 dB。"],
  ["測試影像", "特地不給模型看的照片。用它們檢查，才知道模型是真的學會，還是只把看過的照片背下來。"],
  ["四鏡頭相機", "四顆鏡頭朝不同方向、同時拍攝。走一趟就能拍到四個角度，也能用鏡頭之間的距離檢查尺寸。"],
];

function storyStep(s, k, scene, nShots) {
  const facts = h("dl", "facts", ...s.facts.map((f) => h("div", "", h("dt", "", f.label), h("dd", "", f.value))));
  let visual = null;
  if (s.step === "train" && nShots) {
    visual = compare(scene, Math.floor(nShots / 2));
  } else if (s.step === "export") {
    visual = nShots ? link(`/viewer/?scene=${enc(scene)}&home=1`, "story-enter",
      image(shotURL(scene, nShots - 1, "model"), ""), h("span", "btn primary", "進去看看")) : null;
  } else if (s.image) {
    const b = button("", "story-photo", () => {});
    b.dataset.photo = fileURL(s.image.path);                                  // app.js：點圖放大
    b.setAttribute("aria-label", `放大：${s.image.title}`);
    b.append(image(b.dataset.photo, ""), h("span", "meta", `${s.image.title}（點一下放大）`));
    visual = b;
  }
  return h("div", `story ${visual ? "" : "single"}`,
    h("div", "story-text", h("p", "story-number", `步驟 ${k + 1}`),h("h2", "", s.title), h("p", "", TELL[s.step] || s.what),
      s.facts.length ? facts : null, s.seconds !== null ? h("p", "meta", `花了 ${duration(s.seconds)}`) : null),
    visual ? h("div", "story-visual", visual) : null);
}

export async function howPage(root, args, signal) {
  const [{ scenes }, { scenes: ready }] = await Promise.all([
    getJSON("/api/next/showcase", signal), getJSON("/api/next/scenes", signal)]);
  if (!scenes.length) {
    flow(root, [
      { name: "開始", world: "off", el: screen("", pageHead("3D 是怎麼做出來的", "完成第一個場景後，這裡會用實際的圖說明每一步。")) },
      { name: "小辭典", world: "off", el: screen("wide", glossary()) }], signal);
    return;
  }
  const scene = args[0] || ready.find((r) => scenes.some((s) => s.scene === r.scene))?.scene || scenes[0].scene;
  const [story] = await Promise.all([getJSON(`/api/next/story/${enc(scene)}`, signal), openScene(scene, signal)]);
  const bars = timeBars(story.steps);
  const orbit = () => world.cloud?.overview(0.24);
  flow(root, [
    { name: "開始", view: orbit, el: screen("", scenePills("#/how/", scenes, scene), pageHead("3D 是怎麼做出來的",
      `從一段錄影到可以走進去的空間，一共 ${story.steps.length} 步。圖和數字都來自「${shortName(story.title)}」。`)) },
    ...story.steps.map((s, k) => ({ name: s.title, world: "dim", view: orbit,
      el: screen("wide", storyStep(s, k, scene, story.shots)) })),
    bars ? { name: "花費時間", world: "dim", view: orbit, el: screen("wide",
      section("時間花在哪裡", h("p", "sub", `全部加起來 ${duration(story.total_s)}。`), bars)) } : null,
    { name: "小辭典", world: "dim", view: orbit, el: screen("wide", glossary()) },
  ], signal);
}

function glossary() {
  return section("名詞小辭典", h("div", "terms", ...TERMS.map(([name, text]) =>
    h("details", "panel term", h("summary", "", name), h("p", "", text)))),
  h("p", "actions", link("#/params", "btn", "每個參數的說明")));
}
