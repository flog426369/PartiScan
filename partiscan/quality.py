"""Page quality and engraving style, to choose the learning profile.

Quality:
- "digital": PDF produced by engraving software (no scanned image);
- "good" / "average" / "poor": scans, depending on noise, line sharpness, contrast and
  resolution.

Style: "modern" (engraving software) or "old" (traditional engraving, old editions).
The style is hard to infer from the image: it is suggested (digital → modern) and the user
confirms it."""
from __future__ import annotations

import cv2
import numpy as np

QUALITIES = ["digital", "good", "average", "poor"]
STYLES = ["modern", "old"]
KINDS = ["part", "score"]
KIND_LABELS = {"part": "Partie", "score": "Conducteur"}
QUALITY_LABELS = {"digital": "numérique", "good": "bon", "average": "moyen", "poor": "faible"}
STYLE_LABELS = {"modern": "moderne", "old": "ancienne"}


def pdf_page_is_digital(pdf_path: str, page: int) -> bool:
    """True if the PDF page is not a scanned image (no image covering the page)."""
    try:
        import pymupdf
        with pymupdf.open(pdf_path) as doc:
            pg = doc[page]
            area = pg.rect.width * pg.rect.height
            for info in pg.get_image_info():
                x0, y0, x1, y1 = info.get("bbox", (0, 0, 0, 0))
                if (x1 - x0) * (y1 - y0) > 0.5 * area:
                    return False
            return bool(pg.get_text("text").strip()) or bool(pg.get_drawings())
    except Exception:  # noqa: BLE001
        return False


def pdf_native_dpi(pdf_path: str, page: int) -> float:
    """Original resolution of a scanned page (full-page image), 0 if unknown."""
    try:
        import pymupdf
        with pymupdf.open(pdf_path) as doc:
            pg = doc[page]
            infos = pg.get_image_info()
            if not infos:
                return 0.0
            info = max(infos, key=lambda i: (i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1]))
            wpt = info["bbox"][2] - info["bbox"][0]
            return float(info.get("width", 0)) / max(1e-6, wpt / 72.0)
    except Exception:  # noqa: BLE001
        return 0.0


def measure(gray: np.ndarray, binary: np.ndarray, staves, space: float) -> dict:
    """Quality indicators of a scan."""
    m: dict = {"space": float(space)}
    ink = gray[binary > 0]
    bg = gray[binary == 0]
    m["contrast"] = float((np.median(bg) - np.median(ink)) / 255.0) if len(ink) and len(bg) else 0.0
    # specks: small isolated components per staff
    n, lab, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    tiny = int(np.sum(stats[1:, cv2.CC_STAT_AREA] < max(3, 0.03 * space * space)))
    m["speckles_per_staff"] = tiny / max(1, len(staves))
    # regularity of the staff lines: thickness variation along the lines
    rough = []
    for st in staves[:12]:
        if getattr(st, "n_lines", 5) != 5:
            continue
        xs = np.linspace(st.x0 + 5, st.x1 - 5, 60).astype(int)
        for ln in st.lines:
            th = []
            for x in xs:
                yc = int(round(float(ln.y(x))))
                if not (3 <= yc < binary.shape[0] - 3) or not (0 <= x < binary.shape[1]):
                    continue
                col = binary[yc - 3:yc + 4, x]
                th.append(int(col.sum()))
            th = np.array([t for t in th if t > 0])
            if len(th) > 10:
                rough.append(float(np.std(th) / max(np.mean(th), 1)))
    m["line_roughness"] = float(np.median(rough)) if rough else 0.0
    # sharpness: average edge slope (gradient) relative to the contrast
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    edges = np.abs(gy)[binary > 0]
    m["sharpness"] = float(np.percentile(edges, 90) / max(1.0, 255 * m["contrast"])) if len(edges) else 0.0
    return m


def classify(metrics: dict) -> str:
    """good / average / poor from the indicators (penalty points)."""
    pts = 0
    nd = metrics.get("native_dpi", 0)
    if nd and nd < 160:
        pts += 3
    elif nd and nd < 230:
        pts += 1
    if metrics.get("space", 20) < 12:
        pts += 2
    elif metrics.get("space", 20) < 15:
        pts += 1
    if metrics.get("contrast", 1) < 0.45:
        pts += 2
    elif metrics.get("contrast", 1) < 0.6:
        pts += 1
    sp = metrics.get("speckles_per_staff", 0)
    if sp > 60:
        pts += 2
    elif sp > 20:
        pts += 1
    r = metrics.get("line_roughness", 0)
    if r > 0.45:
        pts += 2
    elif r > 0.28:
        pts += 1
    return "good" if pts <= 1 else "average" if pts <= 3 else "poor"


def profile_key(kind: str, style: str, quality: str) -> str:
    return f"{kind or 'part'}|{style or 'modern'}|{quality or 'good'}"


def profile_label(key: str) -> str:
    kind, style, quality = (key.split("|") + ["", "", ""])[:3]
    return (f"{KIND_LABELS.get(kind, kind)} — gravure {STYLE_LABELS.get(style, style)} — "
            f"{QUALITY_LABELS.get(quality, quality)}")
