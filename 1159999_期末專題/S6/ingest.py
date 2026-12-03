"""S6：資料匯入與完整性檢查（伺服器端）

用途：
  把從 Pi 下載的拍攝 session（S5/capture_rig.py 的輸出）匯入 data/raw/<scene>/<session>/，
  逐張檢查影像是否完整、計算 SHA-256，並確認拍攝條件與 S3 標定一致，產生後續步驟使用的 manifest.csv。
  原始資料只增不刪：已匯入的影像不會被覆寫；同名但內容不同的檔案視為衝突，整批停止、不做任何變更。

輸入：
  --source <session 資料夾>：內含 session.json、session_summary.json、group_xxxxx/{cam0.jpg, cam1.jpg, group.json}
                             （選用）SHA256SUMS：在 Pi 上以 sha256sum 產生，可做傳輸前後的端到端比對（見 S6/README.md）
  config/params.yaml 的 ingest、config/rig.yaml（解析度與對焦值比對）、config/scenes/<scene>.yaml

輸出：
  data/raw/<scene>/<session>/                     原始資料（預設硬連結：同一檔案系統不佔額外空間；不行時複製）
  output/06_ingest/<scene>/run_*/manifest.csv     每張影像：大小、SHA-256、JPEG 結構、解碼尺寸、時間差、狀態
  output/06_ingest/<scene>/run_*/groups.csv       每組：時間差、待重拍、電壓旗標、溫度、對焦比對、狀態
  output/06_ingest/<scene>/run_*/contact_sheet_pNN.jpg   縮圖總覽（每組 cam0 | cam1，紅框 = 有問題、橘框 = 待重拍）
  stats.json（含 raw_dir，供 S7 讀取）、checks.json、timing.json、config_used.yaml、run.log

範例：
  python S6/ingest.py --scene box_001 --source data/box_001/20261202_175718
  python S6/ingest.py --scene box_001 --source ~/capture_in/box_001/20261202_175718 --set params.ingest.link_mode=copy

結束碼：0 = 通過（更新 latest.txt）；2 = 未通過門檻；1 = 執行錯誤（例如場景不符、檔案衝突）。

程式來源：
  ① 外部套件 / GitHub 倉庫（只呼叫函式，未複製任何外部原始碼）
     - Python 標準函式庫：hashlib.sha256（SHA-256）、os.link（硬連結）、shutil.copy2（複製）、shutil.disk_usage（剩餘空間）、
       concurrent.futures.ThreadPoolExecutor（平行檢查）、json / pathlib
     - OpenCV（opencv-python 4.11）：cv2.imdecode（完整解碼 JPEG）、cv2.resize、cv2.rectangle、cv2.putText（縮圖總覽）
     - NumPy：影像陣列、統計
     - SHA256SUMS 的格式為 GNU coreutils `sha256sum` 的輸出格式（在 Pi 上產生）
  ② 本專題既有模組（先前階段撰寫）
     - common/core/step.py：Step（共用參數、run 資料夾、計時、門檻登記、latest.txt、結束碼）、main_guard
     - common/core/io_utils.py：load_json、save_csv、save_json、imwrite（中文路徑）、rel、resolve_path
  ③ 本檔自行撰寫（以下沒有 [引用] 標記的程式碼）
     - session / group 結構解析與檢查、JPEG 結構檢查（SOI / EOI 與 UVC 0 填充判斷）、檔案大小與 group.json 比對
     - 只增不刪的匯入規劃（衝突偵測、session 層級 json 的歷史保存）、硬連結 / 複製與匯入後驗證
     - 與 config/rig.yaml 的解析度 / 設定檔 / 對焦值比對、時間差與電壓旗標統計、重複影像偵測
     - manifest.csv / groups.csv 格式、縮圖總覽排版
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from common.core.io_utils import imwrite, load_json, rel, resolve_path, save_csv, save_json  # noqa: E402
from common.core.step import Step, main_guard  # noqa: E402

SUMS_NAME = "SHA256SUMS"
HISTORY_DIR = "_history"          # session 層級 json 被 Pi 改寫（接續拍攝）時，舊版保存在這裡


def add_args(ap):
    ap.add_argument("--source", required=True,
                    help="從 Pi 下載的 session 資料夾，例：data/box_001/20261202_175718")


# ---------------------------------------------------------------- 單一檔案的檢查
def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()  # [引用] Python hashlib：SHA-256
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def check_jpeg_structure(data: bytes) -> tuple[bool, str, int]:
    """檢查 JPEG 開頭 SOI（FF D8）與結尾 EOI（FF D9）。

    這批 USB 相機（UVC MJPEG）的原始影格在 EOI 之後會補 0 到 4 KB 對齊（2026-12-03 實測），屬正常；
    EOI 之後若是非 0 資料、或找不到 EOI，代表檔案被截斷或損壞。回傳（是否正常, 原因, 0 填充的位元組數）。
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return False, "開頭不是 JPEG（缺少 SOI FFD8）", 0
    eoi = data.rfind(b"\xff\xd9")
    if eoi < 0:
        return False, "找不到 EOI（FFD9），檔案可能被截斷", 0
    tail = data[eoi + 2:]
    if tail.strip(b"\x00"):
        return False, f"EOI 之後有 {len(tail)} bytes 非 0 資料（可能被截斷或損壞）", len(tail)
    return True, "", len(tail)


def analyze_image(path: Path, decode: bool, thumb_w: int) -> dict:
    """讀一次檔案：SHA-256、JPEG 結構、（選用）完整解碼與縮圖。"""
    data = path.read_bytes()
    out = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),  # [引用] Python hashlib
           "pad_bytes": 0, "width": None, "height": None, "thumb": None}
    ok, reason, pad = check_jpeg_structure(data)
    out.update(jpeg_ok=ok, jpeg_reason=reason, pad_bytes=pad)
    if decode:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)  # [引用] OpenCV：JPEG 解碼
        if img is None:
            out.update(jpeg_ok=False, jpeg_reason=(reason + "；" if reason else "") + "OpenCV 無法解碼")
        else:
            h, w = img.shape[:2]
            out.update(width=w, height=h)
            if thumb_w > 0:
                th = max(1, round(h * thumb_w / w))
                out["thumb"] = cv2.resize(img, (thumb_w, th), interpolation=cv2.INTER_AREA)  # [引用] OpenCV
    return out


def read_sums(path: Path) -> dict[str, str]:
    """讀取 sha256sum 輸出（每行「<hash>  <路徑>」或「<hash> *<路徑>」）→ {相對路徑: hash}。"""
    sums = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        h, name = parts
        name = name.lstrip("*")
        if name.startswith("./"):
            name = name[2:]
        sums[name] = h.lower()
    return sums


def list_files(root: Path) -> list[Path]:
    """session 內所有檔案（相對路徑），略過隱藏檔與 _history/。"""
    out = []
    for p in sorted(root.rglob("*")):
        r = p.relative_to(root)
        if p.is_file() and not any(part.startswith(".") for part in r.parts) and r.parts[0] != HISTORY_DIR:
            out.append(r)
    return out


def calib_profile(cfg: dict, profile: str) -> dict | None:
    prof = (cfg.get("rig") or {}).get("profiles", {}).get(profile)
    return prof if prof and prof.get("cameras") else None


def cam_calib(prof: dict, cam_id: int) -> dict:
    cams = prof.get("cameras", {})
    return cams.get(cam_id) or cams.get(str(cam_id)) or {}


# ---------------------------------------------------------------- 縮圖總覽
def draw_contact_sheets(groups: list[dict], thumbs: dict, cam_ids: list[int], out_dir: Path,
                        thumb_w: int, per_page: int, per_row: int = 4) -> list[Path]:
    """每組一格（cam0 | cam1 橫排），每列 per_row 組；邊框：綠 = 正常、橘 = 待重拍、紅 = 檔案有問題。"""
    if not groups or not thumbs:
        return []
    th = next(iter(thumbs.values())).shape[0]
    cell_w, cell_h = thumb_w * len(cam_ids), th
    colors = {"ok": (60, 170, 60), "retake": (0, 140, 255), "bad": (0, 0, 230)}
    paths = []
    for page, start in enumerate(range(0, len(groups), per_page), 1):
        chunk = groups[start:start + per_page]
        rows = (len(chunk) + per_row - 1) // per_row
        sheet = np.full((rows * cell_h, per_row * cell_w, 3), 40, np.uint8)
        for k, g in enumerate(chunk):
            y0, x0 = (k // per_row) * cell_h, (k % per_row) * cell_w
            for j, cid in enumerate(cam_ids):
                t = thumbs.get((g["group"], cid))
                if t is not None:
                    hh = min(t.shape[0], cell_h)
                    sheet[y0:y0 + hh, x0 + j * thumb_w:x0 + (j + 1) * thumb_w] = t[:hh]
            kind = "bad" if g["status"] == "bad" else ("retake" if g["status"] == "retake" else "ok")
            cv2.rectangle(sheet, (x0 + 1, y0 + 1), (x0 + cell_w - 2, y0 + cell_h - 2), colors[kind], 3)  # [引用] OpenCV
            label = f"{g['group'].replace('group_', 'g')}  {g['skew_ms']} ms" if g["skew_ms"] is not None else g["group"]
            for color, width in (((0, 0, 0), 4), ((255, 255, 255), 1)):          # 黑底白字，任何背景都看得到
                cv2.putText(sheet, label, (x0 + 8, y0 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, width,
                            cv2.LINE_AA)  # [引用] OpenCV
        p = out_dir / f"contact_sheet_p{page:02d}.jpg"
        imwrite(p, sheet)
        paths.append(p)
    return paths


# ---------------------------------------------------------------- 主程式
def main() -> int:
    step = Step("ingest", __doc__, extra_args=add_args)
    log, P, cfg, root = step.log, step.params, step.cfg, step.root
    scene = step.args.scene

    # ---- 1. 來源 session ----
    src = Path(step.args.source).expanduser()
    if not src.is_absolute():
        src = (Path.cwd() / src) if (Path.cwd() / src).exists() else (root / src)
    src = src.resolve()
    if not (src / "session.json").exists():
        return step.fail(f"{src} 不是拍攝 session（找不到 session.json）。--source 要指到 <scene>/<session> 這一層。")
    session = load_json(src / "session.json")
    session_name = src.name
    if session.get("mode") != "scene":
        return step.fail(f"這個 session 的模式是 {session.get('mode')!r}，不是場景拍攝（標定照片不需要匯入）。")
    if session.get("scene") != scene:
        return step.fail(f"session.json 的場景是 {session.get('scene')!r}，與 --scene {scene!r} 不同；請確認來源資料夾。")
    if session.get("session") and session["session"] != session_name:
        log.warning(f"資料夾名稱 {session_name} 與 session.json 的 session {session['session']} 不同，以資料夾名稱為準")
    cam_ids = [int(c["id"]) for c in session.get("cameras", [])]
    stream = session.get("stream", {})
    want_wh = (stream.get("width"), stream.get("height"))
    profile = session.get("profile")
    log.info(f"來源：{src}（場景 {scene}、session {session_name}、設定檔 {profile}、相機 {cam_ids}、"
             f"{want_wh[0]}x{want_wh[1]}）")

    raw_dir = resolve_path(P.get("raw_root", "data/raw"), root) / scene / session_name
    same_place = raw_dir.resolve() == src
    files = list_files(src)
    group_dirs = sorted({r.parts[0] for r in files if len(r.parts) == 2 and r.parts[0].startswith("group_")})
    log.info(f"來源共 {len(files)} 個檔案、{len(group_dirs)} 組")

    # ---- 2. 逐檔檢查（SHA-256、JPEG 結構、解碼、縮圖）----
    decode = bool(P.get("decode_check", True))
    thumb_w = int(P.get("contact_thumb_width", 320)) if P.get("contact_sheet", True) else 0
    info: dict[str, dict] = {}
    with step.stage("檢查影像（SHA-256、JPEG 結構、解碼）"):
        jpgs = [r for r in files if r.suffix.lower() in (".jpg", ".jpeg")]
        jpg_set = set(jpgs)
        others = [r for r in files if r not in jpg_set]
        with ThreadPoolExecutor(max_workers=max(1, int(P.get("workers", 8)))) as ex:  # [引用] Python concurrent.futures
            for r, res in zip(jpgs, ex.map(lambda r: analyze_image(src / r, decode, thumb_w), jpgs)):
                info[r.as_posix()] = res
            for r, h in zip(others, ex.map(lambda r: sha256_file(src / r), others)):
                info[r.as_posix()] = {"bytes": (src / r).stat().st_size, "sha256": h}

    # 選用：Pi 端產生的 SHA256SUMS（傳輸前後端到端比對）
    sums_result = None
    if (src / SUMS_NAME).exists():
        sums = read_sums(src / SUMS_NAME)
        mism = [n for n, h in sums.items() if n in info and info[n]["sha256"] != h]
        missing = [n for n in sums if n not in info]
        sums_result = {"listed": len(sums), "mismatch": mism, "missing": missing,
                       "not_listed": [k for k in info if k not in sums and k != SUMS_NAME]}
        log.info(f"{SUMS_NAME}：列出 {len(sums)} 個檔案，不符 {len(mism)}、缺少 {len(missing)}")

    # ---- 3. 匯入規劃（只增不刪；有衝突就整批停止）----
    plan, conflicts = [], []
    if not same_place:
        for r in files:
            s, d = src / r, raw_dir / r
            key = r.as_posix()
            if not d.exists():
                plan.append((r, "new"))
            elif os.path.samefile(s, d) or sha256_file(d) == info[key]["sha256"]:
                plan.append((r, "exists"))
            elif len(r.parts) == 1 and (r.suffix == ".json" or r.name == SUMS_NAME):
                plan.append((r, "update"))      # session.json / session_summary.json / SHA256SUMS：接續拍攝時會改寫
            else:
                conflicts.append(key)
    if conflicts:
        return step.fail(f"{len(conflicts)} 個檔案在 {rel(raw_dir, root)} 已存在但內容不同（原始資料不覆寫），"
                         f"例：{conflicts[:5]}。請確認來源是否正確；確定要重新匯入時，請先自行把舊資料夾改名。")

    # ---- 4. 執行匯入 ----
    counts = {"linked": 0, "copied": 0, "exists": 0, "updated": 0}
    verify_fail = []
    with step.stage("匯入"):
        if same_place:
            log.info("來源就是 data/raw 內的資料夾，只做檢查、不複製")
        else:
            need = sum(info[r.as_posix()]["bytes"] for r, a in plan if a != "exists")
            raw_dir.mkdir(parents=True, exist_ok=True)
            use_link = P.get("link_mode", "hardlink") == "hardlink" and src.stat().st_dev == raw_dir.stat().st_dev
            if not use_link:
                free = shutil.disk_usage(raw_dir).free  # [引用] Python shutil：剩餘空間
                if free < need * 1.05 + 1e9:
                    return step.fail(f"{rel(raw_dir, root)} 剩餘空間 {free / 1e9:.1f} GB，不足以複製 {need / 1e9:.2f} GB")
            stamp = step.run_dir.name.replace("run_", "")
            for r, action in plan:
                s, d = src / r, raw_dir / r
                if action == "exists":
                    counts["exists"] += 1
                    continue
                if action == "update":
                    hist = raw_dir / HISTORY_DIR / f"{r.stem}_{stamp}{r.suffix}"
                    hist.parent.mkdir(exist_ok=True)
                    d.rename(hist)          # 舊版保留在 _history/，不刪
                    counts["updated"] += 1
                d.parent.mkdir(parents=True, exist_ok=True)
                linked = False
                if use_link:
                    try:
                        os.link(s, d)  # [引用] Python os.link：硬連結
                        linked = True
                    except OSError as e:
                        log.warning(f"硬連結失敗（{e}），改為複製：{r}")
                if not linked:
                    shutil.copy2(s, d)  # [引用] Python shutil.copy2：複製並保留時間戳
                counts["linked" if linked else "copied"] += action == "new"
                # 匯入後驗證：硬連結 = 同一個檔案；複製 = 重新計算 SHA-256
                ok = os.path.samefile(s, d) if linked else sha256_file(d) == info[r.as_posix()]["sha256"]
                if not ok:
                    verify_fail.append(r.as_posix())
        log.info(f"匯入到 {rel(raw_dir, root)}：硬連結 {counts['linked']}、複製 {counts['copied']}、"
                 f"已存在 {counts['exists']}、session 層級 json 更新 {counts['updated']}")

    # raw 中有、來源沒有的檔案（例如之前匯入過、後來來源被清掉的組）：保留不刪，一併檢查
    extra = [r for r in list_files(raw_dir) if r.as_posix() not in info] if not same_place else []
    if extra:
        log.warning(f"{rel(raw_dir, root)} 有 {len(extra)} 個來源沒有的檔案（保留，一併檢查）")
        for r in extra:
            if r.suffix.lower() in (".jpg", ".jpeg"):
                info[r.as_posix()] = analyze_image(raw_dir / r, decode, thumb_w)
            else:
                info[r.as_posix()] = {"bytes": (raw_dir / r).stat().st_size, "sha256": sha256_file(raw_dir / r)}
        group_dirs = sorted(set(group_dirs) | {r.parts[0] for r in extra
                                               if len(r.parts) == 2 and r.parts[0].startswith("group_")})

    # ---- 5. 逐組整理 ----
    prof = calib_profile(cfg, profile)
    scene_profile = cfg["scene"].get("profile")
    max_skew = float(P.get("max_skew_ms", 20))
    manifest, groups, thumbs = [], [], {}
    focus_mismatch, size_mismatch = [], []
    sha_seen: dict[str, str] = {}
    duplicates = []
    for gname in group_dirs:
        gj_path = raw_dir / gname / "group.json"
        gj = load_json(gj_path) if gj_path.exists() else None
        reasons = []
        if gj is None:
            reasons.append("缺少 group.json")
        frames = {int(f["cam"]): f for f in (gj or {}).get("frames", [])}
        focus_rb = (gj or {}).get("focus_readback", {}) or {}
        n_ok = 0
        files_present = gj is not None
        for cid in cam_ids:
            fname = frames.get(cid, {}).get("file", f"cam{cid}.jpg")
            key = f"{gname}/{fname}"
            row = {"group": gname, "cam": cid, "file": key, "status": "ok", "reason": ""}
            fi = info.get(key)
            if fi is None:
                row.update(status="missing", reason="檔案不存在")
                reasons.append(f"cam{cid} 缺少影像")
                files_present = False
            else:
                exp = frames.get(cid, {}).get("bytes")
                row.update(bytes=fi["bytes"], bytes_expected=exp, sha256=fi["sha256"], jpeg_ok=fi.get("jpeg_ok"),
                           pad_bytes=fi.get("pad_bytes"), width=fi.get("width"), height=fi.get("height"),
                           raw_mjpeg=frames.get(cid, {}).get("raw_mjpeg"), t_wall=frames.get(cid, {}).get("t_wall"))
                bad = []
                if exp is not None and exp != fi["bytes"]:
                    bad.append(f"大小 {fi['bytes']} ≠ group.json 記錄 {exp}（傳輸不完整？）")
                if not fi.get("jpeg_ok", True):
                    bad.append(fi.get("jpeg_reason", "JPEG 損壞"))
                if decode and fi.get("width") and (fi["width"], fi["height"]) != tuple(want_wh):
                    bad.append(f"解析度 {fi['width']}x{fi['height']} ≠ session {want_wh[0]}x{want_wh[1]}")
                    size_mismatch.append(key)
                if bad:
                    row.update(status="bad", reason="；".join(bad))
                    reasons.append(f"cam{cid}：" + "；".join(bad))
                else:
                    n_ok += 1
                if fi["sha256"] in sha_seen:
                    duplicates.append((key, sha_seen[fi["sha256"]]))
                    row["reason"] = (row["reason"] + "；" if row["reason"] else "") + f"與 {sha_seen[fi['sha256']]} 完全相同"
                sha_seen.setdefault(fi["sha256"], key)
                if fi.get("thumb") is not None:
                    thumbs[(gname, cid)] = fi["thumb"]
            # 對焦讀回 vs 標定值
            rb = focus_rb.get(f"cam{cid}")
            calib_f = cam_calib(prof, cid).get("focus_absolute") if prof else None
            row.update(focus_readback=rb, focus_calib=calib_f)
            if prof and calib_f is not None and rb != calib_f:
                focus_mismatch.append(key)
                reasons.append(f"cam{cid} 對焦讀回 {rb} ≠ 標定 {calib_f}")
            manifest.append(row)

        retake = bool((gj or {}).get("retake"))
        throttled = int((gj or {}).get("throttled") or 0)
        skew = (gj or {}).get("skew_ms")
        complete = n_ok == len(cam_ids) and gj is not None
        status = "bad" if not complete else ("retake" if retake else "ok")
        for row in manifest[-len(cam_ids):]:
            row.update(skew_ms=skew, retake=retake, throttled=throttled, group_status=status)
        groups.append({"group": gname, "time": (gj or {}).get("time"), "n_images_ok": n_ok, "skew_ms": skew,
                       "skew_ok": skew is not None and skew <= max_skew, "retake": retake,
                       "retake_reasons": "；".join((gj or {}).get("retake_reasons", [])),
                       "throttled": hex(throttled), "temp_c": (gj or {}).get("temp_c"),
                       "files_present": files_present, "status": status, "reasons": "；".join(reasons)})

    # ---- 6. 縮圖總覽 ----
    sheets = []
    if thumb_w and thumbs:
        with step.stage("縮圖總覽"):
            sheets = draw_contact_sheets(groups, thumbs, cam_ids, step.run_dir, thumb_w,
                                         int(P.get("contact_groups_per_page", 60)))

    save_csv(step.run_dir / "manifest.csv", manifest,
             ["group", "cam", "file", "status", "reason", "bytes", "bytes_expected", "pad_bytes", "sha256", "jpeg_ok",
              "width", "height", "raw_mjpeg", "t_wall", "skew_ms", "retake", "throttled", "group_status",
              "focus_readback", "focus_calib"])
    save_csv(step.run_dir / "groups.csv", groups)

    # ---- 7. 門檻 ----
    n_groups = len(groups)
    bad_imgs = [m for m in manifest if m["status"] == "bad"]
    missing_imgs = [m for m in manifest if m["status"] == "missing"]
    incomplete = [g["group"] for g in groups if g["status"] == "bad"]           # 缺檔或有壞檔的組
    missing_groups = [g["group"] for g in groups if not g["files_present"]]     # 缺影像或缺 group.json 的組
    retakes = [g["group"] for g in groups if g["retake"]]
    throttled_g = [g["group"] for g in groups if g["throttled"] != "0x0"]
    skews = [g["skew_ms"] for g in groups if g["skew_ms"] is not None]
    skew_ok_ratio = (sum(g["skew_ok"] for g in groups) / n_groups) if n_groups else 0.0

    step.check("有影像組", n_groups > 0, f"{n_groups} 組")
    step.check("影像檔案完整（大小 = group.json、JPEG 結構、可解碼、解析度）", not bad_imgs,
               f"有問題 {len(bad_imgs)} 張" + (f"，例：{bad_imgs[0]['file']}：{bad_imgs[0]['reason']}" if bad_imgs else ""))
    step.check("每組都有所有相機的影像與 group.json", not missing_groups or not P.get("require_all_cams", True),
               f"缺少影像 {len(missing_imgs)} 張、不完整的組 {len(missing_groups)}" + (f"：{missing_groups[:5]}" if missing_groups else ""),
               warn_only=not P.get("require_all_cams", True))
    if not same_place:
        step.check("匯入後 SHA-256 / 硬連結驗證", not verify_fail, f"不符 {len(verify_fail)}")
    if sums_result is not None:
        step.check(f"與 Pi 端 {SUMS_NAME} 比對", not sums_result["mismatch"] and not sums_result["missing"],
                   f"列出 {sums_result['listed']}、不符 {len(sums_result['mismatch'])}、缺少 {len(sums_result['missing'])}")
    step.check(f"時間差 ≤ {max_skew:g} ms 的組比例", skew_ok_ratio >= float(P.get("min_skew_ok_ratio", 0.95)),
               f"{skew_ok_ratio:.1%}（最大 {max(skews) if skews else '-'} ms）")

    strict = bool(P.get("require_calib_match", True))
    if prof:
        calib_wh = tuple(prof.get("image_size") or [])
        step.check("解析度與標定相同", tuple(want_wh) == calib_wh,
                   f"session {want_wh[0]}x{want_wh[1]}、rig.yaml {calib_wh}", warn_only=not strict)
        step.check("對焦讀回與標定相同", not focus_mismatch,
                   f"不同 {len(focus_mismatch)} 張" + (f"，例：{focus_mismatch[:3]}" if focus_mismatch else ""),
                   warn_only=not strict)
    else:
        step.check("設定檔已標定", False, f"config/rig.yaml 沒有 {profile!r} 的標定結果，S8 會讓 COLMAP 自行估內參",
                   warn_only=True)
    step.check("session 設定檔 = 場景設定檔", profile == scene_profile,
               f"session {profile!r}、config/scenes/{scene}.yaml {scene_profile!r}", warn_only=not strict)
    step.check("Pi 標記待重拍的組（S7 會剔除）", not retakes, f"{len(retakes)} 組" + (f"：{retakes[:5]}" if retakes else ""),
               warn_only=True)
    step.check("電壓 / 降頻旗標", not throttled_g, f"{len(throttled_g)} 組", warn_only=True)
    step.check("完全相同的影像（相機卡住？）", not duplicates, f"{len(duplicates)} 張", warn_only=True)
    step.check("session_summary.json（拍攝程式正常結束）", (raw_dir / "session_summary.json").exists(),
               "有" if (raw_dir / "session_summary.json").exists() else "沒有：拍攝程式可能沒有正常結束", warn_only=True)
    if extra:
        step.check("data/raw 中有來源沒有的檔案（保留）", False, f"{len(extra)} 個", warn_only=True)

    times = [g["time"] for g in groups if g["time"]]
    total_bytes = sum(m.get("bytes") or 0 for m in manifest)
    summary_path = raw_dir / "session_summary.json"
    stats = {
        "scene": scene, "session": session_name, "profile": profile,
        "source": str(src), "raw_dir": rel(raw_dir, root), "same_place": same_place,
        "cameras": cam_ids, "image_size": list(want_wh),
        "n_groups": n_groups, "n_images": len(manifest),
        "n_groups_ok": sum(g["status"] == "ok" for g in groups), "n_groups_retake": len(retakes),
        "n_groups_bad": len(incomplete), "n_images_bad": len(bad_imgs), "n_images_missing": len(missing_imgs),
        "skew_ms": {"mean": float(np.mean(skews)) if skews else None, "max": max(skews) if skews else None,
                    "ok_ratio": skew_ok_ratio},
        "throttled_groups": throttled_g, "duplicates": duplicates,
        "focus_mismatch": focus_mismatch, "calibrated": bool(prof),
        "total_mb": round(total_bytes / 1e6, 2),
        "mean_kb_per_image": round(total_bytes / max(1, len(manifest)) / 1024, 1),
        "pad_bytes_max": max((m.get("pad_bytes") or 0 for m in manifest), default=0),
        "capture_first": min(times) if times else None, "capture_last": max(times) if times else None,
        "session_summary": load_json(summary_path) if summary_path.exists() else None,
        "import": counts, "extra_files_in_raw": [r.as_posix() for r in extra],
        "sha256sums": sums_result, "contact_sheets": [p.name for p in sheets],
    }
    log.info(f"{n_groups} 組 / {len(manifest)} 張：正常 {stats['n_groups_ok']} 組、待重拍 {len(retakes)}、"
             f"有問題 {len(incomplete)}；時間差平均 {stats['skew_ms']['mean'] or 0:.1f} ms、最大 {stats['skew_ms']['max']} ms；"
             f"共 {stats['total_mb']} MB")
    if sheets:
        log.info(f"縮圖總覽：{', '.join(rel(p, root) for p in sheets)}")
    return step.finish(stats)


if __name__ == "__main__":
    main_guard(main)
