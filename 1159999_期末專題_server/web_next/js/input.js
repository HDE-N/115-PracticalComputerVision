// 鍵盤、滑鼠、觸控、搖桿（M10a）。只收集輸入，移動與相機由 main.js 計算。
// - 滑鼠：按住拖曳轉視角；點一下（沒有拖曳）鎖定滑鼠，直接移動滑鼠轉視角，Esc 放開。
// - 觸控：單指拖曳轉視角、搖桿移動、升降按鈕。
//
// 程式來源：
//   ① 瀏覽器 Pointer Events、Pointer Lock API
//   ② 本專題既有：舊檢視器 web/index.html（M7e）的按鍵、拖曳方向、搖桿
//   ③ 自行撰寫（2026-12-20）

const MOVE = new Set(["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "KeyE", "KeyQ"]);
const CLICK_PX = 5;              // 移動小於此距離算點擊

export class Input {
  /**
   * stage：3D 畫面的元素；active()：現在能不能操作；settings：使用者設定（sens、lock）；
   * on：{look(dyaw, dpitch), key(code, event), start(), lock(locked)}
   */
  constructor(stage, { active, settings, on }) {
    this.keys = new Set();
    this.joy = { x: 0, y: 0 };
    this.lift = 0;
    this.locked = false;
    this.stage = stage;
    const inField = (e) => e.target instanceof HTMLElement && e.target.closest("input, textarea, select");

    addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || inField(e)) return;
      if (active() && MOVE.has(e.code)) {
        this.keys.add(e.code);
        e.preventDefault();
        on.start();
        return;
      }
      if (e.code === "ShiftLeft" || e.code === "ShiftRight") this.keys.add("Shift");
      if (!e.repeat) on.key(e.code, e);
    });
    addEventListener("keyup", (e) => {
      this.keys.delete(e.code);
      if (e.code === "ShiftLeft" || e.code === "ShiftRight") this.keys.delete("Shift");
    });
    addEventListener("blur", () => this.release());

    // ---- 拖曳轉視角、點擊鎖定
    let drag = null;
    stage.addEventListener("pointerdown", (e) => {
      on.start();
      if (!active() || this.locked || drag || (e.pointerType === "mouse" && e.button !== 0)) return;
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, mouse: e.pointerType === "mouse",
               far: false };
      stage.setPointerCapture(e.pointerId);
    });
    stage.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      if (!active()) { drag = null; return; }
      if (Math.hypot(e.clientX - drag.sx, e.clientY - drag.sy) > CLICK_PX) drag.far = true;
      const k = (drag.mouse ? 0.0035 : 0.005) * settings.sens;       // 每像素轉幾弧度
      on.look((e.clientX - drag.x) * k, (e.clientY - drag.y) * k);   // 拖曳：像抓住畫面一樣
      drag.x = e.clientX; drag.y = e.clientY;
    });
    const end = (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const click = drag.mouse && !drag.far && e.type === "pointerup";
      drag = null;
      if (click && settings.lock && active()) this.lock();
    };
    stage.addEventListener("pointerup", end);
    stage.addEventListener("pointercancel", end);
    stage.addEventListener("contextmenu", (e) => e.preventDefault());

    // ---- 滑鼠鎖定
    document.addEventListener("pointerlockchange", () => {
      this.locked = document.pointerLockElement === stage;
      on.lock(this.locked);
    });
    document.addEventListener("mousemove", (e) => {
      if (!this.locked || !active()) return;
      if (Math.abs(e.movementX) > 400 || Math.abs(e.movementY) > 400) return;   // 剛鎖定時偶爾會有一次異常大的值
      const k = 0.0022 * settings.sens;
      on.look(-e.movementX * k, -e.movementY * k);                   // 鎖定：滑鼠往右 = 往右看
    });
  }

  lock() {
    if (!this.stage.requestPointerLock) return;
    try {
      const p = this.stage.requestPointerLock();                     // 新版瀏覽器回傳 Promise，舊版沒有
      if (p && p.catch) p.catch(() => { /* 不允許鎖定（例：嵌入的視窗、剛放開）：照樣可以拖曳 */ });
    } catch { /* 同上 */ }
  }

  unlock() { if (document.pointerLockElement) document.exitPointerLock(); }

  release() {
    this.keys.clear();
    this.lift = 0;
  }

  /** 觸控搖桿。 */
  bindJoystick(base, onStart) {
    const knob = base.querySelector("i"), R = 46;
    let id = null;
    const set = (e) => {
      const r = base.getBoundingClientRect();
      let x = e.clientX - (r.left + r.width / 2), y = e.clientY - (r.top + r.height / 2);
      const d = Math.hypot(x, y);
      if (d > R) { x *= R / d; y *= R / d; }
      this.joy.x = x / R; this.joy.y = y / R;
      knob.style.transform = `translate(${x}px, ${y}px)`;
    };
    base.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      id = e.pointerId;
      base.setPointerCapture(id);
      set(e);
      onStart();
    });
    base.addEventListener("pointermove", (e) => { if (e.pointerId === id) set(e); });
    const end = (e) => {
      if (e.pointerId !== id) return;
      id = null;
      this.joy.x = this.joy.y = 0;
      knob.style.transform = "";
    };
    base.addEventListener("pointerup", end);
    base.addEventListener("pointercancel", end);
  }

  /** 觸控的上升 / 下降按鈕（按住）。 */
  bindLift(up, down, onStart) {
    for (const [b, v] of [[up, 1], [down, -1]]) {
      b.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        b.setPointerCapture(e.pointerId);
        this.lift = v;
        onStart();
      });
      const end = () => { this.lift = 0; };
      b.addEventListener("pointerup", end);
      b.addEventListener("pointercancel", end);
    }
  }
}
