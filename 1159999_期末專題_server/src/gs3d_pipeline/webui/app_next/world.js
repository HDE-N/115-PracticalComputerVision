// 全站共用的背景：場景的點雲、準星、弧線（M11a，PLAN.md 第 5.31 節 K）。
// 放在 #main 外面，換頁時留著；只有換到另一個場景（或同一場景的另一個版本）時才重新載入點雲。
// 程式來源：
//   ② cloud.js、effects.js；網頁模型的設定檔（steps/export 的 assets/<場景>.json）、evaluate 的 metrics.json
//   ③ 自行撰寫（2026-12-23）

import { Cloud } from "./cloud.js";
import { getJSON, h } from "./dom.js";
import { arcs, effectsOn, reticle } from "./effects.js";

const enc = encodeURIComponent;
const html = document.documentElement;
const SMALL_ROOM_M = 3;                // 房間長度小於這個值（桌面大小）或物品場景：放大來畫
const SMALL_SCALE = 8;
const OBJECT_POINTS = 400000;          // 物品場景的檔案很大，背景只畫最重要的這麼多顆（檔案依重要度排序）

// cloud：點雲（瀏覽器不支援 WebGL2 時 null）；place：目前的場景；detail：地板清晰度（Promise）；busy：伺服器正在工作
export const world = { cloud: null, place: null, detail: Promise.resolve([]), busy: false };
let loaded = "";
let stopEffects = new AbortController();

// 背景："on" 清楚、"dim" 調暗、"off" 弧線。沒有場景時一律是弧線
export function setWorld(state) {
  html.dataset.world = world.place ? state : "off";
  if (world.cloud) world.cloud.asleep = html.dataset.world === "off";
}

export function applyEffects() {
  stopEffects.abort();
  stopEffects = new AbortController();
  const on = effectsOn();
  html.classList.toggle("fx", on);
  world.cloud?.setEffects(on);
  if (!on) return;
  reticle(stopEffects.signal, () => {
    const d = html.dataset.world === "on" ? world.cloud?.distance ?? null : null;
    if (d === null) return null;
    return `離標定板 ${d < 1 ? `${Math.round(d * 100)} cm` : `${d.toFixed(1)} m`}`;
  });
  arcs(stopEffects.signal, () => world.busy, () => html.dataset.world === "off");
}

function makeCloud() {
  const canvas = h("canvas", "world");
  canvas.setAttribute("aria-hidden", "true");
  try {
    world.cloud = new Cloud(canvas, effectsOn());
    document.body.prepend(canvas);
  } catch (e) {
    console.warn("改用靜態圖", e);
  }
}

function stillImage(scene) {
  document.querySelector("img.world")?.remove();
  const img = h("img", "world");
  img.alt = "";
  img.addEventListener("error", () => img.remove());
  img.src = `/shot/${enc(scene)}/0/model.jpg`;
  document.body.prepend(img);
}

// 把背景換成某個場景。傳回 { scene, isRoom, size（公尺）, tour, corners（地板四角 [x, z] 或 null）}；這個場景沒有網頁模型時 null
export async function openScene(scene, signal) {
  let cfg = null;
  let corners = null;
  try {
    cfg = await getJSON(`/viewer/assets/${enc(scene)}.json`, signal);
    if (cfg.type === "room" && cfg.walk?.evaluate_run) {
      const m = await getJSON(`/files/runs/11_eval/${enc(scene)}/${enc(cfg.walk.evaluate_run)}/metrics.json`, signal);
      corners = m.room?.corners_xz_m || null;
    }
  } catch (e) {
    signal.throwIfAborted();
    if (!cfg) {                        // 還沒有匯出過
      world.place = null;
      return null;
    }
    console.warn("讀不到房間的外框", e);
  }
  signal.throwIfAborted();
  const isRoom = cfg.type === "room" && Boolean(cfg.room);
  const size = isRoom ? { length: cfg.room.length_m, width: cfg.room.width_m, height: cfg.room.height_m } : null;
  world.place = { scene, isRoom, size, tour: isRoom ? cfg.tour || [] : [], corners };
  const key = `${scene}/${cfg.export_run}`;
  if (key === loaded) return world.place;
  const firstTime = loaded === "";
  loaded = key;
  if (firstTime) makeCloud();
  if (!world.cloud) {
    stillImage(scene);
    return world.place;
  }
  world.detail = world.cloud.open({
    url: `/viewer/assets/${enc(cfg.splat)}?run=${enc(cfg.export_run)}`,
    count: isRoom ? cfg.n_gaussians : Math.min(cfg.n_gaussians, OBJECT_POINTS),
    scale: size && size.length > SMALL_ROOM_M ? 1 : SMALL_SCALE,
    corners, floorY: isRoom ? cfg.room.floor_y_m : 0, height: size ? size.height : 1, eye: cfg.walk?.eye_height_m ?? 1.5,
  }).catch((e) => {
    if (e.name !== "AbortError") {     // AbortError：又換到別的場景了
      console.warn("點雲載入失敗", e);
      if (loaded === key) loaded = "?";                          // 下次進來時重新載入
    }
    return [];
  });
  return world.place;
}
