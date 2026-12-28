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
    """Applied settings, in plain words (notifications, tooltips), in the interface language: the
    callers join them with commas, which the translation of a whole text does not split."""
    from .i18n import LANG, tr
    out = [tr(t) for t in _describe(prep)]
    if LANG[0] in ("fr", "de", "es"):   # decimal comma of the angle ("redressée de -0,20°")
        out = [t.replace(".", ",") if "°" in t else t for t in out]
    return out


def _describe(prep) -> list[str]:
    p = prep or {}
    out = []
    s = float(p.get("scale", 1.0) or 1.0)
    if abs(s - 1.0) > 1e-3:
        out.append(f"résolution ×{s:.2f}")
    a = float(p.get("deskew", 0) or 0)
    if abs(a) >= 0.01:
        out.append(f"redressée de {a:+.2f}°")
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
    from .omr.image import binarize_page
    from .omr.staves import detect_staves
    b = binarize_page(gray, False, pale=False)
    ps = detect_staves(b)
    if not ps.staves:
        b = binarize_page(gray, False)
        ps = detect_staves(b)
    sp = space or ps.space
    if not ps.staves:
        return R.restore(gray, sp)
    b2 = R.guided_binary(gray, b, ps.space, ps.staves)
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
        # judged on the raw page: a black border or a slight skew can hide the staves ("no staff" → poor). Judged
        # again on the deskewed and cropped page, before restoring a page that does not need it (restoration
        # damages a clean scan)
        q2 = page_quality(g)
        if q2 and q2 != "poor":
            quality = q2
            prep["_quality"] = q2
    if quality == "poor":
        from .omr import restore as R
        if R.available():
            prep["restore"] = "light"
            prep["auto"].append("restore")
    return prep


def final_quality(prep: dict, quality: str) -> str:
    """Quality of the scan once "auto" has straightened and cropped it (taken out of the settings), or the
    one of the raw page."""
    return prep.pop("_quality", "") or quality


def page_quality(base: np.ndarray) -> str:
    """Quality of a scan (digital / good / average / poor), as in the reading."""
    return quality_and_side(base)[0]


def quality_and_side(base: np.ndarray) -> tuple:
    """(quality of a scan, side: see page_side): both need the staves, found once."""
    try:
        from .omr.image import prepare_with_staves
        from .quality import classify, measure
        g, b, _, ps = prepare_with_staves(base, True)
        if not ps.staves:
            return "poor", ""
        return classify(measure(g, b, ps.staves, ps.space)), page_side(b, ps.staves)
    except Exception:  # noqa: BLE001
        return "", ""


def page_side(binary: np.ndarray, staves) -> str:
    """"up", "down" (page upside down, for sure), "?" (in doubt) or "" (no staff). A staff starts with a clef and a key signature, and ends with a barline: its
    first four spaces carry more ink than its last four, lines aside. Measured on 230 pages, each in both
    directions: no page turned by mistake, 95 % of those upside down found. One staff alone proves nothing."""
    from .omr.staves import remove_staff_lines
    staves = [s for s in staves if s.n_lines == 5 and s.x1 - s.x0 > 12 * s.space]
    if not staves:
        return ""
    if len(staves) < 2:
        return "?"
    ink = remove_staff_lines(binary, staves)

    def side(st, xa, xb):
        sp, xm = st.space, (xa + xb) / 2
        z = ink[int(max(0, st.top(xm) - 1.5 * sp)):int(st.bottom(xm) + 1.5 * sp), int(max(0, xa)):int(xb)]
        return float((z > 0).mean()) if z.size else 0.0
    ends = [(side(s, s.x0 + 0.4 * s.space, s.x0 + 4.4 * s.space), side(s, s.x1 - 4.4 * s.space, s.x1 - 0.4 * s.space))
            for s in staves]
    if len(ends) == 2:
        return "down" if all(b > 2 * a + 0.01 for a, b in ends) else "up" if all(a > 2 * b + 0.01 for a, b in ends) else "?"
    right = sum(b > 1.25 * a + 0.01 for a, b in ends)
    left = sum(a > 1.25 * b + 0.01 for a, b in ends)
    return "down" if right - left >= 0.6 * len(ends) else "up" if left - right >= 0.6 * len(ends) else "?"


def staff_traces(gray: np.ndarray) -> bool:
    """Do long thin lines, equally spaced, run across the page? More tolerant than the search for staves (three
    lines are enough, pale or tilted): what is left of staves on a poor scan."""
    import cv2
    h, w = gray.shape[:2]
    f = 1400.0 / max(1, w)
    g = cv2.resize(gray, (1400, max(1, int(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else gray
    # thin and darker than what is just above and below, whatever the grey of the paper
    thin = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, np.ones((9, 1), np.uint8))
    b = (thin >= max(8, 0.12 * (float(np.percentile(g, 95)) - float(np.percentile(g, 1))))).astype(np.uint8)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((1, 5), np.uint8))
    lines = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, max(20, g.shape[1] // 14)), np.uint8))
    # in vertical strips: a tilted or curved line keeps its rows there
    n = 0
    for x in range(0, g.shape[1] - 200, 200):
        rows = lines[:, x:x + 200].sum(axis=1) >= 150
        ys, k0 = [], None
        for i, r in enumerate(list(rows) + [False]):
            if r and k0 is None:
                k0 = i
            elif not r and k0 is not None:
                ys.append((k0 + i - 1) / 2.0)
                k0 = None
        n += any(3 <= a <= 45 and abs(a - c) <= 0.25 * max(a, c) + 1
                 for a, c in zip(np.diff(ys), np.diff(ys)[1:]))
    return n >= 2


def clear_scan(gray: np.ndarray) -> bool:
    """Is the image sharp enough to trust that nothing was missed on it? Judged without staves (a page without
    any would always be "poor"): size, contrast, sharpness of the edges, specks."""
    import cv2
    h, w = gray.shape[:2]
    if min(h, w) < 900:
        return False
    g = gray[int(h * .03):int(h * .97), int(w * .03):int(w * .97)]
    paper = float(np.median(g))
    dark = float(np.percentile(g, 0.5))
    if paper - dark < 90:
        dark = min(dark, float(np.percentile(g, 0.05)))   # a few words on an empty page: hardly any ink
    if paper - dark < 40:
        return paper > 170 and float(g.std()) < 12   # blank page
    if paper - dark < 90:
        return False
    # width of the edges: height of the step over its steepest slope
    gx = np.abs(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)) / 8
    gy = np.abs(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)) / 8
    m = np.maximum(gx, gy)
    e = m[m > 0.08 * (paper - dark)]
    if e.size < 200:
        return False
    width = (paper - dark) / max(1e-3, float(np.percentile(e, 90)))
    return width * 1400.0 / w <= 4.0 and noise_level(gray) <= 1


def search_music(base: np.ndarray, prep: dict, digital: bool, quality: str, keep: bool = False) -> str:
    """Staves looked for on a page being prepared: "yes", "none" (no music, for sure) or "" (not known). Judged
    before the restoration by the network, which makes a blurred page look sharp; a page without music is not
    restored (prep changed)."""
    from .project import has_staff_lines
    if quality in ("good", "average"):
        return "yes"
    plain = {k: v for k, v in prep.items() if k != "restore"}
    g = base if is_empty(plain) else apply(base, plain)
    if has_staff_lines(g) and staff_traces(g):   # (either one alone can be fooled by a page of dense text)
        return "yes"
    if keep or not (digital or clear_scan(base)) or not without_music(g, True):
        return ""
    if prep.pop("restore", None):
        prep["auto"] = [a for a in prep.get("auto", []) if a != "restore"]
    return "none"


def without_music(gray: np.ndarray, digital: bool = False) -> bool:
    """Page that carries no staff, for sure: the full search finds none, nothing looks like a staff, and the
    image is sharp. A poor scan where no staff is found may be badly read music: False."""
    try:
        if staff_traces(gray) or not (digital or clear_scan(gray)):
            return False
        from .omr.image import binarize_page, prepare_with_staves
        from .omr.staves import detect_staves
        if prepare_with_staves(gray, True)[3].staves:
            return False
        return not detect_staves(binarize_page(gray, False)).staves   # pale lines
    except Exception:  # noqa: BLE001 — in doubt, the page is kept
        return False


def angle_from_line(x0, y0, x1, y1) -> float:
    """Angle to add to the deskewing so that a line drawn along a staff line becomes horizontal
    (degrees, direction of cv2.getRotationMatrix2D)."""
    if x1 < x0:
        x0, y0, x1, y1 = x1, y1, x0, y0
    if abs(x1 - x0) < 1:
        return 0.0
    return math.degrees(math.atan2(y1 - y0, x1 - x0))


def prepare_page(base: np.ndarray, digital: bool, keep: bool = False, turn: bool = False) -> tuple:
    """Automatic preparation of the original image of a page: (settings, processed image or None, quality of the
    scan, staves found: see search_music, side of the image: see page_side). turn: a page upside down ("down") is turned."""
    q, side = ("", "") if digital else quality_and_side(base)
    if not turn:
        side = ""
    if side == "down":
        base = np.ascontiguousarray(base[::-1, ::-1])
    prep = auto(base, digital, q)
    q = final_quality(prep, q)
    music = search_music(base, prep, digital, q, keep)
    return prep, None if is_empty(prep) else apply(base, prep), q, music, side


def auto_page_job(page, img_path: str, orig_path: str, digital: bool, turn: bool = False):
    """Automatic preparation of a page in a reading process (outside the interface, several
    pages at the same time): original image (PDF page rendered if needed), quality,
    automatic settings and processed image. Returns (prep, image or None, (dpi, width,
    height) of the rendered page or None, quality of the scan, staves found, side: see prepare_page)."""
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
    prep, img, q, music, side = prepare_page(base, digital, page.keep, turn)
    return prep, img, rendered, q, music, side
