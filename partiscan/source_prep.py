"""Source mode: non-destructive image processing of a page.

The original image of the page (PDF rendering, imported image) is kept; the image read by
the recognition is recomputed from it and from the page settings (page.prep):

    original → resolution → deskewing → cropping → colours / contrast → cleaning
            → network restoration → touch-ups (eraser, lines)

page.prep = {
    "scale": 1.0,                  resolution factor (target staff space ~16 px)
    "deskew": 0.0,                 deskewing angle (degrees)
    "crop": [x0, y0, x1, y1],      kept frame (fractions of the deskewed image), []: all
    "levels": {"auto": bool, "contrast": c, "brightness": b},   {}: unchanged
    "clean": 0..3,                 cleaning (background, specks)
    "restore": "" | "light" | "full",
    "strokes": [{"t": "erase" | "line", "w": px, "pts": [[x, y], …]}],   frame before cropping
    "auto": [names of the settings chosen automatically],
}
"""
from __future__ import annotations

import math

import cv2
import os

import numpy as np

TARGET_SPACE = 16.0   # target staff space (pixels), like the PDF rendering
OPS = ("scale", "deskew", "crop", "levels", "clean", "restore", "strokes")
LABELS = {"scale": "résolution", "deskew": "redressement", "crop": "recadrage", "levels": "couleurs et contraste",
          "clean": "nettoyage", "restore": "restauration", "strokes": "retouches"}


def is_empty(prep) -> bool:
    p = prep or {}
    return not (abs(float(p.get("scale", 1.0) or 1.0) - 1.0) > 1e-3 or abs(float(p.get("deskew", 0) or 0)) >= 0.01
                or p.get("crop") or p.get("levels") or int(p.get("clean", 0) or 0) or p.get("restore")
                or p.get("strokes"))


def is_geometric(prep) -> bool:
    """Settings that move the image: the text layer of a PDF no longer matches."""
    p = prep or {}
    return abs(float(p.get("scale", 1.0) or 1.0) - 1.0) > 1e-3 or abs(float(p.get("deskew", 0) or 0)) >= 0.05 \
        or bool(p.get("crop"))


def describe(prep) -> list[str]:
    """Applied settings, in plain words (notifications, tooltips)."""
    p = prep or {}
    out = []
    s = float(p.get("scale", 1.0) or 1.0)
    if abs(s - 1.0) > 1e-3:
        out.append(f"résolution ×{s:.2f}")
    a = float(p.get("deskew", 0) or 0)
    if abs(a) >= 0.01:
        out.append(f"redressée de {a:+.2f}°".replace(".", ","))
    if p.get("crop"):
        out.append("recadrée")
    lv = p.get("levels") or {}
    if lv:
        out.append("couleurs et contraste automatiques" if lv.get("auto") else
                   f"contraste {float(lv.get('contrast', 1.0)):.2f}, luminosité {int(lv.get('brightness', 0)):+d}")
    c = int(p.get("clean", 0) or 0)
    if c:
        out.append("nettoyée (" + {1: "légèrement", 2: "moyennement", 3: "fortement"}.get(c, str(c)) + ")")
    r = p.get("restore") or ""
    if r:
        out.append("restaurée par réseau (" + ("réparation" if r == "light" else "reconstruction") + ")")
    n = len(p.get("strokes") or [])
    if n:
        out.append(f"{n} retouche(s)")
    return out


# ------------------------------------------------------------------ measures
def _binary(gray: np.ndarray) -> np.ndarray:
    from .omr.image import binarize
    return binarize(gray)


def staff_space(gray: np.ndarray) -> float:
    """Staff space (line thickness + space), 0 if not found."""
    from .omr.staves import line_metrics
    try:
        lt, sp = line_metrics(_binary(gray))
        return float(lt + sp)
    except Exception:  # noqa: BLE001
        return 0.0


def content_box(gray: np.ndarray, margin: float = 0.025):
    """Frame of the music (fractions), black scanning borders and specks excluded; None if the
    page is already well framed."""
    h, w = gray.shape
    b = _binary(gray)
    # black scan borders: columns / rows almost entirely black at the edges
    rows = b.mean(axis=1)
    cols = b.mean(axis=0)
    y0, y1, x0, x1 = 0, h, 0, w
    while y0 < h // 4 and rows[y0] > 0.5:
        y0 += 1
    while y1 > 3 * h // 4 and rows[y1 - 1] > 0.5:
        y1 -= 1
    while x0 < w // 4 and cols[x0] > 0.5:
        x0 += 1
    while x1 > 3 * w // 4 and cols[x1 - 1] > 0.5:
        x1 -= 1
    inner = b[y0:y1, x0:x1]
    if inner.size == 0:
        return None
    k = max(3, int(min(h, w) * 0.004))
    blob = cv2.dilate(inner, np.ones((k, k), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(blob, connectivity=8)
    if n <= 1:
        return None
    area_min = (min(h, w) * 0.01) ** 2
    ih, iw = inner.shape

    def border_strip(i):
        # dark scanning border (even tilted): long, thin band stuck to the edge
        x, y = stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP]
        bw, bh = stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT]
        m = lab[y:y + bh, x:x + bw] == i
        if inner[y:y + bh, x:x + bw][m].mean() < 0.7:   # a staff is not a solid black area
            return False
        near_lr = x < 0.06 * iw or x + bw > 0.94 * iw
        near_tb = y < 0.06 * ih or y + bh > 0.94 * ih
        return (near_lr and bw < 0.08 * iw and bh > 0.3 * ih) or (near_tb and bh < 0.08 * ih and bw > 0.3 * iw)
    keep = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= area_min and not border_strip(i)]
    if not keep:
        return None
    xa = min(stats[i, cv2.CC_STAT_LEFT] for i in keep) + x0
    ya = min(stats[i, cv2.CC_STAT_TOP] for i in keep) + y0
    xb = max(stats[i, cv2.CC_STAT_LEFT] + stats[i, cv2.CC_STAT_WIDTH] for i in keep) + x0
    yb = max(stats[i, cv2.CC_STAT_TOP] + stats[i, cv2.CC_STAT_HEIGHT] for i in keep) + y0
    mx, my = margin * w, margin * h
    fx0, fy0 = max(0.0, float(xa - mx) / w), max(0.0, float(ya - my) / h)
    fx1, fy1 = min(1.0, float(xb + mx) / w), min(1.0, float(yb + my) / h)
    if fx1 - fx0 < 0.3 or fy1 - fy0 < 0.3:
        return None
    if fx0 < 0.02 and fy0 < 0.02 and fx1 > 0.98 and fy1 > 0.98:
        return None   # already well framed
    return [round(fx0, 4), round(fy0, 4), round(fx1, 4), round(fy1, 4)]


def _paper_bg(gray: np.ndarray, k: int) -> np.ndarray:
    """Paper background: the (black) ink is first erased by a local maximum, then smoothed.
    A plain median took the places where the music is dense (clefs, tight beams) for a
    background stain: a clean page was judged "uneven" and cleaned, and the cleaning
    thickened clefs and beams (twice as many errors on the parts of a test quartet)."""
    if os.environ.get("PS_OLDPAPERBG"):
        return cv2.medianBlur(gray, k | 1)
    d = max(3, (k // 2) | 1)
    m = cv2.dilate(gray, np.ones((d, d), np.uint8))
    return cv2.medianBlur(m, k | 1)


def noise_level(gray: np.ndarray) -> int:
    """Dirtiness of the page (0 clean … 3 very dirty): grey or stained background, dust."""
    small = gray if max(gray.shape) <= 1600 else cv2.resize(
        gray, None, fx=1600 / max(gray.shape), fy=1600 / max(gray.shape), interpolation=cv2.INTER_AREA)
    bg = _paper_bg(small, 31)
    paper = np.percentile(bg, 60)
    unevenness = float(np.percentile(bg, 95) - np.percentile(bg, 5))
    b = _binary(small)
    n, _lab, stats, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    specks = int(np.sum(stats[1:, cv2.CC_STAT_AREA] <= 3)) if n > 1 else 0
    density = specks / (small.shape[0] * small.shape[1] / 1e6)
    score = 0
    if paper < 215 or unevenness > 35:
        score += 1
    if unevenness > 70:
        score += 1
    if density > 400:
        score += 1
    if density > 1500:
        score += 1
    return min(3, score)


# ------------------------------------------------------------------ operations
def apply_scale(gray, s):
    if abs(s - 1.0) <= 1e-3:
        return gray
    return cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)


def apply_deskew(gray, angle):
    if abs(angle) < 0.01:
        return gray
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=255)


def crop_px(shape, crop):
    h, w = shape[:2]
    if not crop:
        return 0, 0, w, h
    x0, y0, x1, y1 = crop
    return int(round(x0 * w)), int(round(y0 * h)), max(int(round(x0 * w)) + 8, int(round(x1 * w))), \
        max(int(round(y0 * h)) + 8, int(round(y1 * h)))


def apply_levels(gray, lv):
    if not lv:
        return gray
    if lv.get("auto"):
        # paper white and ink black stretched (1 % and 99.5 %)
        lo = float(np.percentile(gray, 1.0))
        hi = float(np.percentile(gray, 99.5))
        if hi - lo < 20:
            return gray
        out = (gray.astype(np.float32) - lo) * (255.0 / (hi - lo))
        return np.clip(out, 0, 255).astype(np.uint8)
    c, b = float(lv.get("contrast", 1.0)), int(lv.get("brightness", 0))
    out = (gray.astype(np.float32) - 128.0) * c + 128.0 + b
    return np.clip(out, 0, 255).astype(np.uint8)


def apply_clean(gray, level, space=0.0):
    """1: flattened background (paper stains, binding shadow); 2: + dust; 3: + small specks
    (up to ~1/10 of a staff space²)."""
    if not level:
        return gray
    k = 41 if max(gray.shape) > 1500 else 21
    bg = _paper_bg(gray, k)
    flat = cv2.divide(gray, bg, scale=255)
    out = flat
    if level >= 2:
        b = (out < 160).astype(np.uint8)
        n, lab, stats, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
        sp = space or 16.0
        lim = 3 if level == 2 else max(4, int(0.10 * sp * sp))
        small = np.nonzero(stats[:, cv2.CC_STAT_AREA] <= lim)[0]
        small = small[small > 0]
        if len(small):
            out = out.copy()
            out[np.isin(lab, small)] = 255
    if level >= 3:
        # grain: light smoothing that keeps the edges
        out = cv2.bilateralFilter(out, 5, 30, 5)
    return out


def apply_restore(gray, mode, space=0.0):
    if not mode:
        return gray
    from .omr import restore as R
    if not R.available():
        return gray
    if mode == "full":
        return R.restore(gray, space)
    from .omr.image import binarize_page, single_detect
    from .omr.staves import detect_staves
    one = single_detect()
    b = binarize_page(gray, False, pale=not one)
    ps = detect_staves(b)
    if one and not ps.staves and not os.environ.get("PS_NOPALELINES"):
        b = binarize_page(gray, False)
        ps = detect_staves(b)
    sp = space or ps.space
    if not ps.staves:
        return R.restore(gray, sp)
    b2 = R.guided_binary(gray, b, ps.space, ps.staves)
    if os.environ.get("PS_RESTOREBINARY"):
        return np.where(b2 > 0, 0, 255).astype(np.uint8)
    # only the network's touch-ups (gaps filled, specks removed) on the grey image: the whole binarised image
    # thickened the lines (clefs, beams that "bleed")
    out = gray.copy()
    add = (b2 > 0) & (b == 0)
    out[add] = np.minimum(out[add], 60)
    out[(b2 == 0) & (b > 0)] = 255
    return out


def apply_strokes(gray, strokes, offset=(0, 0)):
    if not strokes:
        return gray
    out = gray.copy()
    ox, oy = offset
    for s in strokes:
        pts = [(int(round(x - ox)), int(round(y - oy))) for x, y in s.get("pts", [])]
        w = max(1, int(round(s.get("w", 8))))
        col = 255 if s.get("t") == "erase" else 0
        if len(pts) == 1:
            cv2.circle(out, pts[0], max(1, w // 2), col, -1, lineType=cv2.LINE_AA)
        for a, b in zip(pts, pts[1:]):
            cv2.line(out, a, b, col, w, lineType=cv2.LINE_AA if col == 0 else cv2.LINE_8)
    return out


def pre_crop(base, prep):
    """Deskewed image, before cropping (frame of the touch-ups and of the crop)."""
    p = prep or {}
    g = apply_scale(base, float(p.get("scale", 1.0) or 1.0))
    return apply_deskew(g, float(p.get("deskew", 0) or 0))


def apply(base: np.ndarray, prep, space: float = 0.0, skip=()) -> np.ndarray:
    """Image processed from the original image. skip: ignored operations (preview)."""
    p = prep or {}
    g = base if "scale" in skip else apply_scale(base, float(p.get("scale", 1.0) or 1.0))
    s = float(p.get("scale", 1.0) or 1.0)
    space = space * s if space else 0.0
    if "deskew" not in skip:
        g = apply_deskew(g, float(p.get("deskew", 0) or 0))
    x0, y0 = 0, 0
    if p.get("crop") and "crop" not in skip:
        x0, y0, x1, y1 = crop_px(g.shape, p["crop"])
        g = g[y0:y1, x0:x1]
    if "levels" not in skip:
        g = apply_levels(g, p.get("levels") or {})
    if "clean" not in skip:
        g = apply_clean(g, int(p.get("clean", 0) or 0), space)
    if "restore" not in skip:
        g = apply_restore(g, p.get("restore") or "", space)
    if "strokes" not in skip:
        g = apply_strokes(g, p.get("strokes") or [], (x0, y0))
    return np.ascontiguousarray(g)


# ------------------------------------------------------------------ automatique
def auto(base: np.ndarray, digital: bool = False, quality: str = "") -> dict:
    """Suggested settings for a page. A digital PDF needs nothing (its text layer would stay
    aligned); a scan is scaled, deskewed, cropped, adjusted, cleaned and, if of poor quality,
    restored."""
    prep: dict = {"auto": []}
    if digital:
        return prep
    sp = staff_space(base)
    if sp > 4:
        s = TARGET_SPACE / sp
        # only enlarge a page that is too small: shrinking a sharp page loses detail for the reading (test: 24
        # errors instead of 17)
        if s > 1.12:
            s = min(2.5, s)
            if max(base.shape) * s <= 12000:
                prep["scale"] = round(s, 3)
                prep["auto"].append("scale")
    g = apply_scale(base, float(prep.get("scale", 1.0)))
    from .omr.image import estimate_skew
    try:
        a = estimate_skew(_binary(g))
    except Exception:  # noqa: BLE001
        a = 0.0
    if abs(a) >= 0.1:
        prep["deskew"] = round(float(a), 2)
        prep["auto"].append("deskew")
    g = apply_deskew(g, float(prep.get("deskew", 0)))
    box = content_box(g)
    if box:
        prep["crop"] = box
        prep["auto"].append("crop")
        x0, y0, x1, y1 = crop_px(g.shape, box)
        g = g[y0:y1, x0:x1]
    lo, hi = np.percentile(g, 1.0), np.percentile(g, 99.5)
    if lo > 40 or hi < 225:
        prep["levels"] = {"auto": True}
        prep["auto"].append("levels")
    nl = noise_level(g)
    if nl:
        prep["clean"] = nl
        prep["auto"].append("clean")
    if quality == "poor":
        from .omr import restore as R
        if R.available():
            prep["restore"] = "light"
            prep["auto"].append("restore")
    return prep


def page_quality(base: np.ndarray) -> str:
    """Quality of a scan (digital / good / average / poor), as in the reading."""
    try:
        from .omr.image import prepare_with_staves
        from .quality import classify, measure
        g, b, _, ps = prepare_with_staves(base, True)
        if not ps.staves:
            return "poor"
        return classify(measure(g, b, ps.staves, ps.space))
    except Exception:  # noqa: BLE001
        return ""


def angle_from_line(x0, y0, x1, y1) -> float:
    """Angle to add to the deskewing so that a line drawn along a staff line becomes horizontal
    (degrees, direction of cv2.getRotationMatrix2D)."""
    if x1 < x0:
        x0, y0, x1, y1 = x1, y1, x0, y0
    if abs(x1 - x0) < 1:
        return 0.0
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def auto_page_job(page, img_path: str, orig_path: str, digital: bool):
    """Automatic preparation of a page in a reading process (outside the interface, several
    pages at the same time): original image (PDF page rendered if needed), quality,
    automatic settings and processed image. Returns (prep, image or None, (dpi, width,
    height) of the rendered page or None)."""
    from .omr.image import load_image
    rendered = None
    if orig_path and os.path.exists(orig_path):
        base = load_image(orig_path)
    else:
        if not os.path.exists(img_path):
            from .project import ensure_page_file
            ensure_page_file(page, img_path)
            rendered = (page.dpi, page.width, page.height)
        base = load_image(img_path)
    q = "" if digital else page_quality(base)
    prep = auto(base, digital, q)
    img = None if is_empty(prep) else apply(base, prep)
    return prep, img, rendered
