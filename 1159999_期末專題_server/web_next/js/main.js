// 檢視器主程式（M10a，PLAN.md 第 5.27 節）：載入場景、相機、移動、傳送、環繞、開場、探索紀錄。
// 兩種場景：教室（type = "room"）在地板上走動、會擋牆；物品在桌面附近飛行。
//
// 程式來源：
//   ① GaussianSplats3D 0.4.7：Viewer（camera、useBuiltInControls: false、rootElement、antialiased）、addSplatScene；
//      three.js 0.160.0：PerspectiveCamera、examples/jsm/controls/OrbitControls.js
//   ② 本專題既有：舊檢視器 web/index.html（M7e）的相機、走動、環繞、「複製這個位置」；export 的網頁設定 json
//   ③ 自行撰寫（2026-12-20）：介面流程、傳送、飛行視角、開場、探索紀錄；M11a（2026-12-23）：新外觀、離標定板的距離；
//      M11c（同日）：?pair=1 = 放在版本比較頁裡，隱藏介面，和另一個版本同步相機；
//      ?look=x,z = 從品質地圖過來，直接看向那一格

import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import * as GaussianSplats3D from "@mkkellogg/gaussian-splats-3d";
import { fillIcons } from "./icons.js";
import { Input } from "./input.js";
import { BigMap, MiniMap, WorldMap } from "./map.js";
import { $, bindDialog, button, DEFAULTS, effectsOn, el, infoLine, keyset, line, loadSettings, saveSettings, setEffects, slider,
         toast, toggle } from "./ui.js";
import { clamp, Explored, FlyWorld, lookFrom, objectPlaces, PITCH_MAX, roomPlaces, WalkWorld } from "./world.js";

window.__moduleLoaded = true;

const SPLAT_ROW = 32;                                    // .splat 每顆高斯的位元組數
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const TOUCH = matchMedia("(pointer: coarse)").matches;
const SENS = [0.1, 3];                                   // 靈敏度的範圍（倍）
const ALL_SEEN = "*";                                   // 「已看過整個場景」的記號（和地點存在一起）
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

class Friendly extends Error {                           // 可以直接給使用者看的錯誤
  constructor(title, text, detail = "") { super(title); this.text = text; this.detail = detail; }
}

// ---------------------------------------------------------------- 載入畫面
function loading(text, ratio) {
  $("l-text").textContent = text;
  if (ratio === undefined) return;
  const pct = Math.round(100 * ratio);
  $("l-bar").firstElementChild.style.width = `${pct}%`;
  $("l-pct").firstElementChild.textContent = String(pct);
}

function fail(e) {
  console.error(e);
  const friendly = e instanceof Friendly;
  $("load").classList.remove("done");
  $("load").classList.add("failed");
  $("l-pct").hidden = true;
  $("l-title").textContent = friendly ? e.message : "場景載入失敗";
  $("l-text").textContent = friendly ? e.text : "重新整理頁面再試一次。還是不行的話，請把下面的詳細訊息交給管理者。";
  $("l-bar").hidden = true;
  const detail = friendly ? e.detail : String(e && e.stack || e);
  $("l-more").hidden = !detail;
  $("l-detail").textContent = detail;
}

async function getJson(url) {
  const r = await fetch(url, { cache: "no-store" });
  if (!r.ok) throw new Error(`${url}：HTTP ${r.status}`);
  return r.json();
}

/** 下載 .splat，回傳 Blob（同一份給 3D 繪製與俯視圖，不重複下載）。 */
async function download(url, bytes, onProgress) {
  const r = await fetch(url);
  if (!r.ok) throw new Friendly("找不到場景的模型檔", "檔案可能還沒匯出，或已經移走。", `${url}：HTTP ${r.status}`);
  const reader = r.body.getReader(), chunks = [];
  let got = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    chunks.push(value);
    got += value.length;
    onProgress(got);
  }
  if (got !== bytes) {
    throw new Friendly("模型檔不完整", "下載可能中斷了，請重新整理頁面再試一次。", `收到 ${got} 位元組，應為 ${bytes}`);
  }
  return new Blob(chunks, { type: "application/octet-stream" });
}

/** 俯視圖（背景執行緒）；算不出來時回傳 null，地圖改用簡單底圖。 */
async function topView(blob, opts) {
  const buf = await blob.arrayBuffer();
  return new Promise((resolve) => {
    let w;
    const done = (r) => { if (w) w.terminate(); resolve(r); };
    try {
      w = new Worker(new URL("./map-worker.js", import.meta.url), { type: "module" });
    } catch (e) {
      console.warn("俯視圖：不能啟動背景執行緒", e);
      done(null);
      return;
    }
    w.onmessage = (e) => {
      if (!e.data.ok) console.warn("俯視圖：", e.data.error);
      done(e.data.ok ? e.data : null);
    };
    w.onerror = (e) => { console.warn("俯視圖：", e.message); done(null); };
    w.postMessage({ buf, ...opts }, [buf]);
  });
}

// ---------------------------------------------------------------- 開始
async function start() {
  fillIcons();
  const applyEffects = () => document.documentElement.classList.toggle("fx", effectsOn());
  applyEffects();
  const query = new URLSearchParams(location.search);
  const fallback = document.querySelector('meta[name="default-scene"]')?.content || "";
  const scene = (query.get("scene") || fallback).replace(/[^A-Za-z0-9_-]/g, "");
  if (!scene) throw new Friendly("沒有指定場景", "請從場景列表選一個場景進入。");
  if (!document.createElement("canvas").getContext("webgl2")) {
    throw new Friendly("這個瀏覽器不能顯示 3D 畫面", "請更新瀏覽器，或在瀏覽器設定中開啟硬體加速後再試一次。", "沒有 WebGL 2");
  }

  let cfg;
  try {
    cfg = await getJson(`assets/${scene}.json`);
  } catch (e) {
    throw new Friendly(`找不到場景「${scene}」`, "這個場景可能還沒重建完成，或名稱有誤。", String(e.message || e));
  }
  const name = cfg.description || cfg.scene || scene;
  const short = name.split(/[（(]/)[0].trim() || name;     // 大標題只用括號前面的部分；完整名稱在「關於這個場景」
  document.title = name;
  $("l-title").textContent = short;
  $("title").textContent = short;
  const room = cfg.type === "room";
  const W = cfg.walk || {};
  const floorY = room ? (W.floor_y ?? 0) : 0;
  const eyeY = floorY + (W.eye_height_m ?? 1.5);
  const settings = loadSettings();

  // ---- 下載
  const bytes = cfg.n_gaussians * SPLAT_ROW, mb = (b) => (b / 1e6).toFixed(b < 1e7 ? 1 : 0);
  loading(`下載中，共 ${mb(bytes)} MB`, 0);
  const [blob, grid] = await Promise.all([
    download(`assets/${cfg.splat}`, bytes, (got) => loading(`下載中，${mb(got)} / ${mb(bytes)} MB`, 0.8 * got / bytes)),
    room && W.file ? getJson(`assets/${W.file}`) : null,
  ]);
  loading("正在整理 3D 資料", 0.85);

  // ---- 3D 畫面
  // [引用] GaussianSplats3D 0.4.7 Viewer：camera（自己的 three.js 相機）、useBuiltInControls: false（不註冊滑鼠與鍵盤事件）、
  //        rootElement（畫布放在 #stage）；沒有 COOP/COEP 標頭時不能用 SharedArrayBuffer → sharedMemoryForWorkers: false，
  //        README 建議同時 gpuAcceleratedSort: false；antialiased 只在以抗鋸齒訓練的模型開啟（同舊檢視器）
  const stage = $("stage");
  const aspect = () => stage.clientWidth / Math.max(1, stage.clientHeight);
  const camera = new THREE.PerspectiveCamera(room ? (W.fov_deg ?? 60) : 50, aspect(), room ? 0.05 : 0.01, 200);
  camera.rotation.order = "YXZ";
  addEventListener("resize", () => { camera.aspect = aspect(); camera.updateProjectionMatrix(); });
  const viewer = new GaussianSplats3D.Viewer({
    rootElement: stage,
    camera,
    useBuiltInControls: false,
    sharedMemoryForWorkers: false,
    gpuAcceleratedSort: false,
    antialiased: !!cfg.antialiased,
  });

  const walk = room ? new WalkWorld(grid, W.crop_xz) : null;
  const height = cfg.room?.height_m;
  const viewP = topView(blob, {
    ext: walk ? walk.ext : null,
    yMin: floorY - (room ? 0.1 : 0.05),
    yCut: room ? floorY + (height ? Math.min(2.0, 0.85 * height) : 2.0) : Infinity,   // 教室：去掉天花板
    floaterAlpha: 38,
  });
  const url = URL.createObjectURL(blob);
  try {
    // [引用] GaussianSplats3D addSplatScene：format、splatAlphaRemovalThreshold、showLoadingUI、progressiveLoad
    await viewer.addSplatScene(url, {
      format: GaussianSplats3D.SceneFormat.Splat,
      splatAlphaRemovalThreshold: cfg.alpha_threshold ?? 5,
      showLoadingUI: false,
      progressiveLoad: false,
    });
  } finally {
    URL.revokeObjectURL(url);
  }
  loading("正在繪製地圖", 0.95);
  const top = await viewP;

  // ---- 空間：範圍、地點、已探索
  const ext = walk?.ext || top?.ext || [cfg.look_at[0] - 0.5, cfg.look_at[2] - 0.5, cfg.look_at[0] + 0.5, cfg.look_at[2] + 0.5];
  const fly = room ? null : new FlyWorld(ext, top?.top ?? 0.3, cfg.position);
  const side = Math.max(ext[2] - ext[0], ext[3] - ext[1]);
  const center = [(ext[0] + ext[2]) / 2, (ext[1] + ext[3]) / 2];
  const places = room ? roomPlaces(cfg, eyeY) : objectPlaces(cfg, fly);
  const explored = new Explored(`gs3d.explore.${scene}.${cfg.export_run || ""}`, ext,
                                Math.max(room ? 0.1 : 0.001, side / (room ? 400 : 96)),
                                room ? (x, z) => walk.walkable(x, z) : () => true);

  // ---- 狀態
  const pos = { x: 0, y: 0, z: 0 }, vel = { x: 0, y: 0, z: 0 };
  let yaw = 0, pitch = 0;
  let mode = "move";                                     // "move" | "orbit"
  let orbit = null, intro = null, busy = false, moved = 0, lockHint = false;

  function setPose(at, look) {
    pos.x = at[0]; pos.y = at[1]; pos.z = at[2];
    if (room) { [pos.x, pos.z] = walk.nearest(pos.x, pos.z); pos.y = eyeY; }
    else fly.move(pos, 0, 0, 0);
    vel.x = vel.y = vel.z = 0;
    [yaw, pitch] = lookFrom(pos.x, pos.y, pos.z, look);
  }
  function applyCamera() {
    camera.position.set(pos.x, pos.y, pos.z);
    camera.rotation.set(pitch, yaw, 0, "YXZ");
  }
  setPose(places[0].at, places[0].look);
  // ?look=x,z（M11c 品質地圖）：站在目標靠標定板的那一側，看向它
  const target = (query.get("look") || "").split(",").map((s) => (s.trim() ? Number(s) : NaN));
  const aimed = target.length === 2 && target.every(Number.isFinite);
  if (aimed) {
    const [x, z] = target, d = Math.hypot(x, z), back = room ? 1.5 : 0.35;
    const [ux, uz] = d > 0.01 ? [x / d, z / d] : [0, -1];
    setPose([x - ux * back, room ? eyeY : 0.3, z - uz * back], [x, room ? floorY + 0.4 : 0, z]);
  }
  applyCamera();

  // ---- 版本比較（M11c）：自己移動時把位置告訴外面的頁面，由它轉給另一個檢視器
  const linked = query.get("pair") === "1" && window.parent !== window;
  const poseNow = () => [pos.x, pos.y, pos.z, yaw, pitch];
  let told = String(poseNow());                          // 最後一次送出或收到的位置；相同時不送，才不會來回傳
  const tell = (type) => window.parent.postMessage({ type, pose: poseNow() }, location.origin);
  function tellPose() {
    const p = String(poseNow());
    if (p === told) return;
    told = p;
    tell("gs3d-pose");
  }
  if (linked) {
    document.body.classList.add("bare");
    addEventListener("message", (e) => {
      const p = e.data?.pose;
      if (e.origin !== location.origin || e.source !== window.parent || e.data?.type !== "gs3d-pose") return;
      if (!Array.isArray(p) || p.length !== 5 || !p.every(Number.isFinite)) return;
      [pos.x, pos.y, pos.z, yaw, pitch] = p;
      vel.x = vel.y = vel.z = 0;
      told = String(poseNow());
    });
  }

  // ---- 地圖
  const worldMap = new WorldMap(ext, places, explored, room ? 1 : 0.1);
  worldMap.showFog = settings.fog;
  if (top) worldMap.setImage(top.width, top.height, top.rgba);
  else worldMap.setGridBase(walk?.grid || null);
  const me = () => {
    if (room || mode === "move") return { x: pos.x, z: pos.z, yaw };
    const d = camera.getWorldDirection(new THREE.Vector3());
    return { x: camera.position.x, z: camera.position.z, yaw: Math.atan2(-d.x, -d.z) };
  };
  const miniView = (px) => {
    const m = me();
    if (room) return { cx: m.x, cz: m.z, scale: px / Math.min(7, side * 1.3), rot: m.yaw };
    return { cx: (m.x + center[0]) / 2, cz: (m.z + center[1]) / 2, scale: px / (side * 2.1), rot: m.yaw };
  };
  const pick = { onPick: (x, z) => goPoint(x, z), onPlace: (i) => goPlace(i) };
  const mini = new MiniMap($("mini-c"), worldMap, miniView, pick);
  const big = new BigMap($("big-c"), worldMap, room ? 0.04 : 0.35, pick);

  // ---------------------------------------------------------------- 傳送
  async function teleport(set, message) {
    if (busy) return;
    busy = true;
    intro = null;
    $("bigmap").close();
    const fade = $("fade");
    if (!REDUCED) { fade.classList.add("on"); await sleep(170); }
    if (mode !== "move") setMode("move");
    set();
    applyCamera();
    mark(true);
    if (!REDUCED) { await sleep(90); fade.classList.remove("on"); }   // 等新視角的高斯排序完
    busy = false;
    if (message) toast(message);
  }

  function goPoint(x, z) {
    if (room) {
      const [nx, nz] = walk.nearest(x, z);
      const off = Math.hypot(nx - x, nz - z) > 0.3;
      teleport(() => { pos.x = nx; pos.z = nz; vel.x = vel.z = 0; }, off ? "那裡不能站，已移到最近的位置" : "");
    } else {                                             // 物品：飛到那一點的前方，看著它（保持目前的方向）
      const px = clamp(x, ext[0], ext[2]), pz = clamp(z, ext[1], ext[3]), y0 = me().yaw, d = 0.42 * side;
      teleport(() => setPose([px + Math.sin(y0) * d, 0.34 * side, pz + Math.cos(y0) * d], [px, 0, pz]), "");
    }
  }

  function goPlace(i) {
    const p = places[i];
    if (!p || busy) return;
    explored.visit(p.name);
    teleport(() => setPose(p.at, p.look), p.name);
  }

  // ---------------------------------------------------------------- 走動 / 環繞
  function setMode(m) {
    if (m === mode) return;
    mode = m;
    intro = null;
    $("m-move").setAttribute("aria-pressed", String(m === "move"));
    $("m-orbit").setAttribute("aria-pressed", String(m === "orbit"));
    $("joy").hidden = $("lift").hidden = true;
    if (m === "orbit") {
      input.unlock();
      input.release();
      if (!orbit) {
        // [引用] three.js 0.160.0 OrbitControls：target、enableDamping、minDistance / maxDistance、maxPolarAngle、update
        orbit = new OrbitControls(camera, viewer.renderer.domElement);
        orbit.enableDamping = true;
        orbit.minDistance = 0.08 * side;
        orbit.maxDistance = 4 * side;
        if (!room) orbit.maxPolarAngle = Math.PI / 2 - 0.03;          // 不到桌面下方
      }
      orbit.target.set(center[0], room ? floorY + 1 : Math.min(0.1 * side, (top?.top ?? 0.3) / 3), center[1]);
      if (room) camera.position.set(center[0], floorY + 1 + 0.8 * side, center[1] + 0.8 * side);
      orbit.enabled = true;
      orbit.update();
    } else {
      orbit.enabled = false;
      if (!room) {                                       // 物品：從環繞時的位置接著飛；教室：回到切換前站的位置
        const p = camera.position, t = orbit.target;
        setPose([p.x, p.y, p.z], [t.x, t.y, t.z]);
      }
      applyCamera();
      showTouch();
    }
    showKeys();
  }
  function showTouch() {
    $("joy").hidden = !TOUCH;
    $("lift").hidden = !TOUCH || room;
  }
  $("m-move").textContent = room ? "走動" : "飛行";
  $("m-move").addEventListener("click", () => setMode("move"));
  $("m-orbit").addEventListener("click", () => setMode("orbit"));

  // ---------------------------------------------------------------- 輸入
  const dialogs = [...document.querySelectorAll("dialog")];
  const dialogOpen = () => dialogs.some((d) => d.open);
  const input = new Input(stage, {
    active: () => mode === "move" && !busy && !dialogOpen(),
    settings,
    on: {
      look(dy, dp) {
        intro = null;
        yaw += dy;
        pitch = clamp(pitch + dp, -PITCH_MAX, PITCH_MAX);
      },
      start() { intro = null; },
      lock(on) {
        $("cross").hidden = !on;
        if (on && !lockHint) { lockHint = true; toast("移動滑鼠看四周，按 Esc 放開滑鼠"); }   // 每次進入只提示一次
      },
      key: onKey,
    },
  });
  input.bindJoystick($("joy"), () => { intro = null; });
  input.bindLift($("b-up"), $("b-down"), () => { intro = null; });
  stage.addEventListener("wheel", (e) => {               // 飛行：滾輪沿著視線前進、後退
    if (room || mode !== "move" || busy) return;
    intro = null;
    const k = -Math.sign(e.deltaY) * Math.min(0.12, Math.abs(e.deltaY) * 0.0008) * side;
    const c = Math.cos(pitch);
    fly.move(pos, -Math.sin(yaw) * c * k, Math.sin(pitch) * k, -Math.cos(yaw) * c * k);
  }, { passive: true });

  function onKey(code, e) {
    const num = /^(?:Digit|Numpad)([1-9])$/.exec(code);
    const map = $("bigmap").open;
    if (dialogOpen() && !map) return;
    if (num) { goPlace(Number(num[1]) - 1); return; }
    if (linked && code !== "KeyR") return;               // 比較時只留移動與傳送：環繞、地圖、介面不會同步
    if (code === "KeyM") { if (map) $("bigmap").close(); else openMap(); return; }
    if (map) return;
    if (e.key === "?") openDialog("d-help");
    else if (code === "KeyF") fullscreen();
    else if (code === "KeyO") setMode(mode === "move" ? "orbit" : "move");
    else if (code === "BracketLeft" || code === "BracketRight") {
      const v = settings.sens + (code === "BracketRight" ? 0.1 : -0.1);
      settings.sens = clamp(Math.round(v * 10) / 10, SENS[0], SENS[1]);
      saveSettings(settings);
      toast(`滑鼠靈敏度 ${settings.sens.toFixed(1)} 倍`, 1200);
    } else if (code === "KeyR") goPlace(0);
    else if (code === "KeyH") {
      document.body.classList.toggle("bare");
      if (document.body.classList.contains("bare")) toast("介面已隱藏，再按 H 顯示");
    }
  }

  function fullscreen() {
    if (document.fullscreenElement) document.exitFullscreen();
    else if (document.documentElement.requestFullscreen) {
      document.documentElement.requestFullscreen().catch(() => toast("這個瀏覽器不允許全螢幕"));
    } else toast("這個瀏覽器不支援全螢幕");
  }

  // ---------------------------------------------------------------- 對話框
  function openDialog(id) {
    input.unlock();
    input.release();
    $(id).showModal();
  }
  function openMap() {
    if (busy) return;
    const list = places.map((p, i) => {
      const b = button("", () => goPlace(i), explored.places.has(p.name) ? "seen" : "");
      b.append(el("b", "", String(i + 1)), el("span", "", p.name));
      if (explored.places.has(p.name)) b.append(el("small", "", "到過"));
      return b;
    });
    $("places").replaceChildren(el("h3", "", "地點"), ...list);
    openDialog("bigmap");
    big.open();
  }
  dialogs.forEach(bindDialog);
  for (const b of document.querySelectorAll("#hud button")) {   // 用滑鼠按過的按鈕不留焦點，鍵盤才不會誤觸
    b.addEventListener("click", (e) => { if (e.detail > 0) b.blur(); });
  }
  $("b-map").addEventListener("click", openMap);
  $("b-full").addEventListener("click", fullscreen);
  $("b-help").addEventListener("click", () => openDialog("d-help"));
  $("b-info").addEventListener("click", () => openDialog("d-info"));
  $("b-set").addEventListener("click", () => { fillSettings(); openDialog("d-set"); });   // 每次打開都顯示目前的值
  if (query.get("home") === "1") $("home").hidden = false;

  fillHelp(room);
  fillInfo(cfg, room, name);

  function fillSettings() {
    const set = (k, after) => (v) => { settings[k] = v; saveSettings(settings); if (after) after(); };
    const box = $("set-in");
    box.replaceChildren(
      line(TOUCH ? "轉視角靈敏度" : "滑鼠靈敏度",
           TOUCH ? "數字越大，手指滑動時畫面轉得越快" : "數字越大，畫面轉得越快。移動中也可以按 [ 調低、] 調高",
           slider(SENS[0], SENS[1], 0.1, settings.sens, set("sens"))),
      line("移動速度", "按住 Shift 可以暫時加速", slider(0.4, 2.5, 0.1, settings.speed, set("speed"))),
      line("點畫面鎖定滑鼠", "關閉後，改成按住左鍵拖曳轉視角", toggle(settings.lock, set("lock"))),
      line("未探索的地方變暗", "走過或看過之後，地圖才會變亮",
           toggle(settings.fog, set("fog", applyFog))),
      line("顯示操作提示", "畫面下方的按鍵說明", toggle(settings.keys, set("keys", () => { moved = 0; showKeys(); }))),
      line("開場動畫", "第一次進入場景時播放", toggle(settings.intro, set("intro"))),
    );
    if (!REDUCED) {                                      // 和網站右上角的「特效」是同一個設定
      box.append(line("特效", "特殊造型的滑鼠游標；網站的特效也會一起改變",
                      toggle(effectsOn(), (v) => { setEffects(v); applyEffects(); })));
    }
    const row = el("div", "line");
    row.append(el("span", "", "探索紀錄"), button("清除", (e) => {
      explored.reset();
      hud();
      e.currentTarget.textContent = "已清除";            // 對話框開著時看不到畫面上方的訊息，所以直接改按鈕文字
    }));
    box.append(row);
    if (room) {                                          // 給場景檔 viewer.tour 用；M10c 會改成直接在畫面上新增地點
      const r2 = el("div", "line");
      const t = el("span", "", "目前位置");
      t.append(el("small", "", "複製後貼到場景設定檔的 viewer.tour"));
      r2.append(t, button("複製", copyPlace));
      box.append(r2);
    }
    const r3 = el("div", "line");
    r3.append(el("span", "", "所有設定"), button("恢復預設值", () => {
      Object.assign(settings, DEFAULTS);
      saveSettings(settings);
      setEffects(true);
      applyEffects();
      moved = 0;
      applyFog();
      showKeys();
      fillSettings();
    }));
    box.append(r3);
  }
  function applyFog() {
    worldMap.showFog = settings.fog;
    $("progress").hidden = !settings.fog;
  }

  async function copyPlace(e) {
    const b = e.currentTarget;                           // await 之後 currentTarget 會變成 null，先記下來
    const f2 = (v) => (Math.abs(v) < 0.005 ? 0 : v).toFixed(2);
    const c = Math.cos(pitch), fx = -Math.sin(yaw) * c, fy = Math.sin(pitch), fz = -Math.cos(yaw) * c;
    const text = `- {name: "", position: [${f2(pos.x)}, ${f2(pos.z)}], `
      + `look_at: [${f2(pos.x + 2 * fx)}, ${f2(pos.y + 2 * fy)}, ${f2(pos.z + 2 * fz)}]}`;
    try {
      await navigator.clipboard.writeText(text);
      b.textContent = "已複製";
      setTimeout(() => { b.textContent = "複製"; }, 1500);
    } catch {
      window.prompt("瀏覽器不允許複製，請自己選取這一行：", text);
    }
  }

  // ---------------------------------------------------------------- 提示與探索度
  function showKeys() {
    const k = $("keys");
    const items = mode === "orbit"
      ? [["左鍵", "旋轉"], ["右鍵", "平移"], ["滾輪", "縮放"], ["O", room ? "回到走動" : "回到飛行"]]
      : [["W A S D", "移動"], ...(room ? [] : [["E Q", "升降"]]), ["點畫面", "轉視角"], ["M", "地圖"],
         [places.length > 1 ? `1–${Math.min(9, places.length)}` : "R", places.length > 1 ? "傳送" : "回到起點"]];
    k.replaceChildren(...items.map(([key, text]) => {
      const s = el("span");
      s.append(el("kbd", "", key), document.createTextNode(text));
      return s;
    }));
    k.classList.toggle("gone", !settings.keys || moved > 5);
  }

  function hud() {
    const pct = Math.min(100, Math.round(100 * explored.ratio / 0.95));       // 看過 95% 就算全部（邊角很難走到）
    $("p-pct").textContent = `${pct}%`;
    $("p-bar").style.width = `${pct}%`;
    $("p-places").textContent = `${places.filter((p) => explored.places.has(p.name)).length} / ${places.length}`;
    const m = me(), far = Math.hypot(m.x, m.z);                                // 座標原點就是標定板；水平距離
    $("p-dist").textContent = room ? `${far.toFixed(1)} m` : `${Math.round(100 * far)} cm`;
  }

  const dir = new THREE.Vector3();
  function mark(silent = false) {
    if (room) {
      if (mode === "move") explored.mark(pos.x, pos.z, 1.5);
    } else {                                             // 物品：視線和桌面（y = 0）的交點附近
      camera.getWorldDirection(dir);
      const t = dir.y < -0.05 ? camera.position.y / -dir.y : Infinity;
      if (t > 0 && t < 2.4 * side) {
        explored.mark(camera.position.x + dir.x * t, camera.position.z + dir.z * t, 0.16 * side);
      }
    }
    if (mode === "move") {
      for (const p of places) {
        const d = room ? Math.hypot(p.at[0] - pos.x, p.at[2] - pos.z)
                       : Math.hypot(p.at[0] - pos.x, p.at[1] - pos.y, p.at[2] - pos.z);
        if (d < (room ? 0.9 : 0.12 * side) && explored.visit(p.name) && !silent) toast(`到達：${p.name}`);
      }
    }
    if (explored.ratio >= 0.95 && explored.visit(ALL_SEEN) && settings.fog) toast("你已經看過整個場景", 3500);
    hud();
  }

  // ---------------------------------------------------------------- 每個畫面
  function step(dt) {
    const held = (c) => (input.keys.has(c) ? 1 : 0);
    yaw += (held("ArrowLeft") - held("ArrowRight")) * 1.6 * dt;               // 約 90°/秒
    let f = clamp(held("KeyW") + held("ArrowUp") - held("KeyS") - held("ArrowDown") - input.joy.y, -1, 1);
    let s = clamp(held("KeyD") - held("KeyA") + input.joy.x, -1, 1);
    const u = room ? 0 : clamp(held("KeyE") - held("KeyQ") + input.lift, -1, 1);
    const len = Math.hypot(f, s);
    if (len > 1) { f /= len; s /= len; }
    const v = (room ? (W.speed_mps ?? 1.2) : 0.45 * side) * settings.speed * (input.keys.has("Shift") ? 2 : 1);
    const sy = Math.sin(yaw), cy = Math.cos(yaw);
    const k = 1 - Math.exp(-10 * dt);                                          // 起步與停下稍微緩和
    vel.x += ((-sy * f + cy * s) * v - vel.x) * k;                             // 前 = (−sin, −cos)、右 = (cos, −sin)
    vel.z += ((-cy * f - sy * s) * v - vel.z) * k;
    vel.y += (u * v * 0.7 - vel.y) * k;
    if (Math.hypot(vel.x, vel.y, vel.z) < 1e-3 * v) { vel.x = vel.y = vel.z = 0; return; }
    if (room) walk.move(pos, vel.x * dt, vel.z * dt);
    else fly.move(pos, vel.x * dt, vel.y * dt, vel.z * dt);
    if (moved <= 5) { moved += dt; if (moved > 5) showKeys(); }                // 會操作之後，提示淡出
  }

  let last = performance.now(), tMark = 0, tSave = 0;
  function frame(now) {
    const dt = Math.min(0.1, (now - last) / 1000);                             // 切回分頁時不會暴衝
    last = now;
    if (mode === "orbit") {
      orbit.update();
    } else {
      if (intro) playIntro(dt);
      else if (!busy && !dialogOpen()) step(dt);
      applyCamera();
      if (linked) tellPose();
    }
    tMark += dt; tSave += dt;
    if (tMark > 0.15 && !intro && !busy) { tMark = 0; mark(linked); }          // 比較時不跳出「到達」的訊息
    if (tSave > 5) { tSave = 0; explored.save(); }
    if (!document.body.classList.contains("bare")) mini.draw(me());
    if ($("bigmap").open) big.draw(me());
    requestAnimationFrame(frame);
  }
  addEventListener("pagehide", () => explored.save());

  // ---- 開場：教室原地環顧；物品由遠處繞到起點。任何操作都會停止
  function makeIntro() {
    const end = { x: pos.x, y: pos.y, z: pos.z, yaw, pitch };
    const dx = end.x - center[0], dz = end.z - center[1];
    return { t: 0, dur: room ? 3.4 : 3.8, end, r: Math.hypot(dx, dz), a: Math.atan2(dx, dz), look: places[0].look };
  }
  function playIntro(dt) {
    const i = intro;
    i.t += dt;
    const q = Math.min(1, i.t / i.dur), left = (1 - q) ** 3;                   // 越接近結尾越慢
    if (room) {
      yaw = i.end.yaw + 2.2 * left;
      pitch = i.end.pitch;
    } else {
      const a = i.a + 1.9 * left, r = i.r * (1 + 0.25 * left);
      pos.x = center[0] + Math.sin(a) * r;
      pos.z = center[1] + Math.cos(a) * r;
      pos.y = i.end.y * (1 + 0.5 * left);
      fly.move(pos, 0, 0, 0);
      [yaw, pitch] = lookFrom(pos.x, pos.y, pos.z, i.look);
    }
    if (q >= 1) intro = null;
  }

  const fresh = explored.count === 0;
  mark(true);
  $("progress").hidden = !settings.fog;
  showTouch();
  showKeys();
  $("hud").hidden = false;
  if (fresh && settings.intro && !REDUCED && !linked && !aimed) { intro = makeIntro(); playIntro(0); }
  applyCamera();
  viewer.start();
  requestAnimationFrame((t) => { last = t; frame(t); });
  loading("完成", 1);
  await sleep(150);
  $("load").classList.add("done");
  if (linked) tell("gs3d-ready");
}

// ---------------------------------------------------------------- 說明、關於
function fillHelp(room) {
  const rows = TOUCH
    ? [["左下搖桿", "移動"], ["單指拖曳", "轉視角"], ...(room ? [] : [["右側箭頭", "上升、下降"]]), ["小地圖", "點一下傳送"],
       ["地圖按鈕", "打開大地圖與地點清單"], ["環繞", "單指旋轉，雙指縮放"]]
    : [[["W", "A", "S", "D"], "移動"], ...(room ? [] : [[["E", "Q"], "上升、下降"], ["滾輪", "沿著視線前進、後退"]]),
       [["Shift"], "加速"], ["點一下畫面", "鎖定滑鼠，直接移動滑鼠看四周"], [["Esc"], "放開滑鼠"], ["按住拖曳", "轉視角（不鎖定滑鼠）"],
       [["←", "→"], "左右轉身"], [["[", "]"], "滑鼠靈敏度調低、調高"], [["M"], "打開大地圖，點一下就傳送"], [["1–9"], "傳送到第 1–9 個地點"], [["R"], "回到起點"],
       [["O"], "切換環繞"], [["F"], "全螢幕"], [["H"], "隱藏介面，方便截圖"], [["?"], "打開這個說明"]];
  $("help-in").replaceChildren(...rows.map(([k, text]) => {
    const d = el("div", "line");
    d.append(el("span", "", text), Array.isArray(k) ? keyset(...k) : el("span", "val", k));
    return d;
  }));
}

function fillInfo(cfg, room, name) {
  const out = [infoLine("名稱", name), infoLine("類型", room ? "教室" : "桌上物品")];
  const mm = (a) => a.map((v) => Math.round(v)).join(" × ") + " mm";
  if (cfg.room) {
    const r = cfg.room;
    out.push(infoLine("房間大小（由 3D 模型量測）",
                      `${r.length_m.toFixed(2)} × ${r.width_m.toFixed(2)} × 高 ${r.height_m.toFixed(2)} m`));
    if (r.measured_m) out.push(infoLine("房間大小（實際測量）", `${r.measured_m.join(" × ")} m`));
  }
  if (cfg.object_dims_mm) out.push(infoLine("最大的物品（由 3D 模型量測）", mm(cfg.object_dims_mm)));
  if (cfg.object_measured_mm) out.push(infoLine("最大的物品（實際測量）", mm(cfg.object_measured_mm)));
  out.push(infoLine("組成", `${cfg.n_gaussians.toLocaleString()} 個彩色光點`), infoLine("檔案大小", `${cfg.size_mb} MB`));
  if (cfg.created) out.push(infoLine("製作日期", String(cfg.created).slice(0, 10)));
  if (cfg.export_run) out.push(infoLine("版本", cfg.export_run));
  $("info-in").replaceChildren(...out);
}

start().catch(fail);
