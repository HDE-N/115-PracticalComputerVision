"""Pi 拍攝 session 的檔案檢查（ingest）與影像品質量測（preprocess）。

- session 結構：<session>/session.json、session_summary.json、group_xxxxx/{cam0.jpg, cam1.jpg, group.json}、
  選用的 SHA256SUMS（Pi 上 sha256sum 的輸出）；_history/ 保存被改寫的 session 層級 json。
- JPEG 結構：這批 UVC 相機（MJPEG 原始影格）在 EOI（FFD9）之後補 0 到 4 KB 對齊（2026-12-03 實測），屬正常，
  不可裁掉（會改變 SHA-256）；EOI 之後有非 0 資料或找不到 EOI 才算損壞。

程式來源：
  ① Python 標準函式庫 hashlib（SHA-256）、pathlib；
     OpenCV（opencv-python 4.11）cv2.imdecode、cv2.resize（INTER_AREA）、cv2.Laplacian；NumPy
     SHA256SUMS 的格式為 GNU coreutils `sha256sum` 的輸出格式
     「Laplacian 變異數」清晰度指標：Pech-Pacheco et al., "Diatom autofocusing in brightfield microscopy:
     a comparative study," ICPR 2000（依其定義實作：Laplacian 響應的變異數）
  ② 移植自原資料夾（2026-12-12，判斷與數值不變，只補型別）：
     S6/ingest.py 的 sha256_file、check_jpeg_structure、analyze_image、read_sums、list_files、SUMS_NAME、HISTORY_DIR；
     S7/preprocess.py 的 measure（改名 measure_image）
  ③ 自行撰寫（原資料夾撰寫）：JPEG 結構與 0 填充的判斷、session 檔案清單規則；
     M9a（2026-12-18）：measure_image 的計算拆成 measure_gray（B0397 的每格共用；算法、數值不變）
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import numpy as np

SUMS_NAME = "SHA256SUMS"
HISTORY_DIR = "_history"          # session 層級 json 被 Pi 改寫（接續拍攝）時，舊版保存在這裡
JPEG_SUFFIXES = (".jpg", ".jpeg")


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()  # [引用] Python hashlib：SHA-256
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def check_jpeg_structure(data: bytes) -> tuple[bool, str, int]:
    """檢查 JPEG 開頭 SOI（FF D8）與結尾 EOI（FF D9）。回傳（是否正常, 原因, EOI 之後的位元組數）。"""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return False, "開頭不是 JPEG（缺少 SOI FFD8）", 0
    eoi = data.rfind(b"\xff\xd9")
    if eoi < 0:
        return False, "找不到 EOI（FFD9），檔案可能被截斷", 0
    tail = data[eoi + 2:]
    if tail.strip(b"\x00"):
        return False, f"EOI 之後有 {len(tail)} bytes 非 0 資料（可能被截斷或損壞）", len(tail)
    return True, "", len(tail)


def analyze_image(path: Path, decode: bool, thumb_w: int) -> dict[str, Any]:
    """讀一次檔案：SHA-256、JPEG 結構、（選用）完整解碼與縮圖（thumb_w > 0 時，BGR）。"""
    import cv2

    data = Path(path).read_bytes()
    out: dict[str, Any] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),  # [引用] Python hashlib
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
    """讀取 sha256sum 輸出（每行「<hash>  <路徑>」或「<hash> *<路徑>」）→ {相對路徑: hash（小寫）}。"""
    sums: dict[str, str] = {}
    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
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
    """session 內所有檔案（相對路徑，排序），略過隱藏檔與 _history/。"""
    root = Path(root)
    out: list[Path] = []
    for p in sorted(root.rglob("*")):
        r = p.relative_to(root)
        if p.is_file() and not any(part.startswith(".") for part in r.parts) and r.parts[0] != HISTORY_DIR:
            out.append(r)
    return out


def measure_image(path: Path, thumb_w: int) -> dict[str, Any]:
    """灰階解碼一次：過曝比例（≥ 250）、平均亮度（全解析度）；Laplacian 變異數與縮圖（縮到寬 thumb_w 後計算）。

    無法解碼時回傳 {"error": "無法解碼"}。
    """
    import cv2

    data = np.fromfile(str(path), dtype=np.uint8)
    gray = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)  # [引用] OpenCV：JPEG 解碼為灰階
    if gray is None:
        return {"error": "無法解碼"}
    return measure_gray(gray, thumb_w)


def measure_gray(gray: np.ndarray, thumb_w: int) -> dict[str, Any]:
    """measure_image 的計算部分（灰階影像；M9a 拆出，B0397 的每格共用，算法不變）。"""
    import cv2

    h, w = gray.shape
    th = max(1, round(h * thumb_w / w))
    small = cv2.resize(gray, (thumb_w, th), interpolation=cv2.INTER_AREA)  # [引用] OpenCV：面積平均縮圖
    lap = cv2.Laplacian(small, cv2.CV_64F)  # [引用] OpenCV：Laplacian；變異數作為清晰度（Pech-Pacheco 2000）
    return {"lap_var": float(lap.var()), "mean": float(gray.mean()),
            "sat_ratio": float(np.count_nonzero(gray >= 250)) / gray.size,
            "thumb": small}
