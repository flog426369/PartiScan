"""Page loading (PDF, images) and preprocessing: greyscale, binarisation, deskewing."""
from __future__ import annotations

import os

import cv2
import numpy as np

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")


def pdf_page_count(path: str) -> int:
    import pymupdf
    with pymupdf.open(path) as doc:
        return len(doc)


def _scanned_page_image(doc, pg, dpi: int):
    """Scanned PDF page (an image covering the page): the image is decoded directly (some JPEGs
    are badly rendered by the PDF engine) then brought to the requested resolution; a
    low-resolution image is enlarged."""
    imgs = pg.get_images(full=True)
    if len(imgs) != 1:
        return None
    area = pg.rect.width * pg.rect.height
    infos = pg.get_image_info()
    if not infos:
        return None
    x0, y0, x1, y1 = infos[0].get("bbox", (0, 0, 0, 0))
    if (x1 - x0) * (y1 - y0) < 0.85 * area or pg.get_text("text").strip():
        return None
    try:
        obj = doc.xref_object(imgs[0][0], compressed=True)
    except Exception:  # noqa: BLE001
        obj = ""
    import re
    if "/ImageMask true" in obj or re.search(r"/Decode\s*\[", obj):
        # 1-bit mask (e.g. IMSLP scans) or inverted decoding: the raw image reads as a negative; rendered by
        # the PDF engine
        return None
    try:
        data = doc.extract_image(imgs[0][0])
    except Exception:  # noqa: BLE001
        return None
    if not data or not data.get("image"):
        return None
    g = cv2.imdecode(np.frombuffer(data["image"], np.uint8), cv2.IMREAD_GRAYSCALE)
    if g is None:
        return None
    # safeguard: raw image much darker than the rendered page → negative
    try:
        import pymupdf
        pix = pg.get_pixmap(dpi=20, colorspace=pymupdf.csGRAY, alpha=False)
        thumb = np.frombuffer(pix.samples, dtype=np.uint8)
        if float(np.mean(g)) < 110 <= float(np.mean(thumb)):
            return None
    except Exception:  # noqa: BLE001
        pass
    # possible page rotation
    rot = pg.rotation % 360
    if rot:
        g = np.ascontiguousarray(np.rot90(g, -rot // 90))
    W = int(round(pg.rect.width / 72 * dpi))
    H = int(round(pg.rect.height / 72 * dpi))
    if g.shape[1] < W:
        # progressive enlargement of a low-resolution image (sharper edges)
        while g.shape[1] * 2 <= W:
            g = cv2.resize(g, (g.shape[1] * 2, g.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
    return cv2.resize(g, (W, H), interpolation=cv2.INTER_CUBIC if g.shape[1] < W else cv2.INTER_AREA)


def render_pdf_page(path: str, page: int, dpi: int = 300) -> np.ndarray:
    """Renders a PDF page in greyscale (uint8)."""
    import pymupdf
    with pymupdf.open(path) as doc:
        pg = doc[page]
        img = _scanned_page_image(doc, pg, dpi)
        if img is not None:
            return img
        pix = pg.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
        return img.copy()


def render_pdf_thumbnail(path: str, page: int, dpi: int = 24) -> np.ndarray:
    """Thumbnail of a PDF page (direct low-resolution rendering, fast)."""
    import pymupdf
    with pymupdf.open(path) as doc:
        pix = doc[page].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
        return img.copy()


def load_image(path: str) -> np.ndarray:
    """Loads an image (Unicode paths accepted on Windows)."""
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise ValueError(f"Impossible de lire l'image {os.path.basename(path)}")
    return img


def prepare_capture(gray: np.ndarray, target_space: float = 18.0) -> np.ndarray:
    """Pasted image or screenshot (about 96 dpi): white margin around the excerpt (staves cut at
    the edge) and progressive enlargement when the staves are small, to recover the engine's
    working scale."""
    from .staves import line_metrics
    g = gray
    if g.ndim == 3:
        g = cv2.cvtColor(g, cv2.COLOR_BGR2GRAY)
    # dark background (dark theme): inversion
    if float(np.median(g)) < 110:
        g = 255 - g
    try:
        lt, sp = line_metrics(binarize(g))
        d = float(lt + sp)
    except Exception:  # noqa: BLE001
        d = 0.0
    if 4.5 <= d < target_space - 2:
        f = target_space / d
        while f >= 2.0:
            g = cv2.resize(g, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            f /= 2.0
            d *= 2.0
        if f > 1.05:
            g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
            d *= f
    m = int(round(2.5 * (d if d > 0 else target_space)))
    return cv2.copyMakeBorder(g, m, m, m, m, cv2.BORDER_CONSTANT, value=255)


def save_png(path: str, img: np.ndarray) -> None:
    ok, buf = cv2.imencode(".png", img)
    if not ok:
        raise IOError("Échec de l'encodage PNG")
    buf.tofile(path)


def normalize_gray(gray: np.ndarray) -> np.ndarray:
    """Corrects uneven lighting (photos) by dividing by the estimated background."""
    k = max(31, (min(gray.shape) // 20) | 1)
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    norm = cv2.divide(gray, bg, scale=255)
    return norm


def binarize(gray: np.ndarray, adaptive: bool | None = None) -> np.ndarray:
    """Returns a uint8 binary image: 1 = ink, 0 = background."""
    if adaptive is None:
        # non-uniform background (photo) → adaptive method
        small = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
        adaptive = float(np.std(cv2.GaussianBlur(small, (15, 15), 0))) > 18
    if adaptive:
        gray = normalize_gray(gray)
    from ..params import P
    t, b = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    bias = P("bin_bias")
    if bias:
        _, b = cv2.threshold(gray, float(np.clip(t + bias, 1, 254)), 1, cv2.THRESH_BINARY_INV)
    return b.astype(np.uint8)


def keep_pale_staff_lines(gray: np.ndarray, binary: np.ndarray) -> np.ndarray:
    """Whole page without any staff after binarisation: at low resolution (PDF or screenshot at
    75-110 dpi), staff lines are just faint grey lines; on a sparse page, Otsu's threshold
    falls between the black of the signs and that grey and erases all the lines. The threshold
    is then raised step by step towards the paper; the step that reveals the most staves
    provides the lines, barlines and stems; the other signs keep the drawing of the original
    threshold. Normal page: nothing changes (PS_NOPALELINES=1: disabled)."""
    if os.environ.get("PS_NOPALELINES") or gray.ndim != 2 or min(gray.shape) < 200:
        return binary
    from .staves import detect_staves
    try:
        if detect_staves(binary).staves:
            return binary
        t, _ = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        bg = float(np.percentile(gray, 90))
        best, best_n, best_sp = binary, 0, 0.0
        for f in (0.3, 0.45, 0.6, 0.75):
            t2 = t + f * (bg - t)
            if t2 >= bg - 3:
                break
            b2 = (binary | (gray < t2)).astype(np.uint8)
            ps = detect_staves(b2)
            if len(ps.staves) > best_n:  # on a tie, the step closest to the original threshold
                best, best_n, best_sp = b2, len(ps.staves), float(ps.space)
        if not best_n:
            return binary
        # only the lines (long horizontal strokes) come from the raised threshold: the signs keep the drawing
        # of the original threshold (otherwise heads, stems and beams are too thick)
        k = max(15, int(round(3 * best_sp)))
        lines = cv2.morphologyEx(best, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
        # vertical strokes just as thin and faint: barlines and stems
        kv = max(7, int(round(2.5 * best_sp)))
        verts = cv2.morphologyEx(best, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kv)))
        b3 = (binary | lines | verts).astype(np.uint8)
        return b3 if len(detect_staves(b3).staves) >= best_n else best
    except Exception:  # noqa: BLE001 — safeguard, must never block reading
        pass
    return binary


def binarize_page(gray: np.ndarray, digital: bool, pale: bool = True) -> np.ndarray:
    """Binarisation of a deskewed page: simple for a digital PDF; for a scan, double threshold
    (faint lines kept) with recovery of very faint vertical strokes (stems, barlines).
    pale=False: without the search for faint staff lines (which detects the staves once more);
    the caller does it only if its own detection finds nothing."""
    from ..params import P, set_scan
    if digital:
        b0 = binarize(gray)
        return keep_pale_staff_lines(gray, b0) if pale else b0
    set_scan(True)
    k = P("bin_hyst")
    b = binarize_hysteresis(gray, k) if k > 0 else binarize(gray)
    if pale:
        b = keep_pale_staff_lines(gray, b)
    c = P("faint_vertical")
    if c > 0:
        b = recover_faint_verticals(gray, b, c)
    return b


def recover_faint_verticals(gray: np.ndarray, binary: np.ndarray, contrast: float) -> np.ndarray:
    """Thin, faint vertical strokes: darker than their horizontal neighbours by at least
    "contrast" grey levels, over a height of at least one staff space."""
    from .staves import line_metrics
    lt, sp = line_metrics(binary)
    d = lt + sp
    kw = max(5, int(round(0.45 * d)) | 1)
    closed = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (kw, 1)))
    hat = cv2.subtract(closed, gray)
    cand = ((hat >= contrast) | (binary > 0)).astype(np.uint8)  # the staff lines make the link
    L = max(5, int(round(1.2 * d)))
    vert = cv2.morphologyEx(cand, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))
    return (binary | vert).astype(np.uint8)


def binarize_hysteresis(gray: np.ndarray, strength: float = 0.5) -> np.ndarray:
    """Double-threshold binarisation for scans: grey pixels (thin, faint strokes: barlines,
    stems) are kept if they touch a solid stroke."""
    from ..params import P
    t, strong = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    t = float(np.clip(t + P("bin_bias"), 1, 254))
    _, strong = cv2.threshold(gray, t, 1, cv2.THRESH_BINARY_INV)
    bg = float(np.percentile(gray, 90))
    t_hi = t + strength * max(0.0, bg - t)
    weak = (gray < t_hi).astype(np.uint8)
    n, lab = cv2.connectedComponents(weak, connectivity=8)
    keep = np.zeros(n, bool)
    keep[np.unique(lab[strong > 0])] = True
    keep[0] = False
    return keep[lab].astype(np.uint8)


def despeckle(binary: np.ndarray, space: float) -> np.ndarray:
    """Erases small isolated specks (poor-quality scans)."""
    from ..params import P
    k = P("speckle")
    if k <= 0:
        return binary
    min_area = max(2, int(k * space * space))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    small = np.nonzero(stats[:, cv2.CC_STAT_AREA] < min_area)[0]
    small = small[small > 0]
    if len(small) == 0:
        return binary
    out = binary.copy()
    out[np.isin(lab, small)] = 0
    return out


def estimate_skew(binary: np.ndarray, max_angle: float = 5.0) -> float:
    """Angle (degrees) maximising the sharpness of the horizontal projection."""
    h, w = binary.shape
    scale = 1000 / max(h, w)
    small = cv2.resize(binary * 255, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    center = (small.shape[1] / 2, small.shape[0] / 2)

    def score(a):
        m = cv2.getRotationMatrix2D(center, a, 1.0)
        r = cv2.warpAffine(small, m, (small.shape[1], small.shape[0]), flags=cv2.INTER_NEAREST)
        proj = r.sum(axis=1).astype(np.float64)
        return float(np.sum(np.diff(proj) ** 2))

    best, best_s = 0.0, score(0.0)
    for a in np.arange(-max_angle, max_angle + 0.01, 0.5):
        s = score(a)
        if s > best_s:
            best, best_s = a, s
    for a in np.arange(best - 0.5, best + 0.51, 0.1):
        s = score(a)
        if s > best_s:
            best, best_s = a, s
    return float(best)


def rotate(gray: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.05:
        return gray
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)


def rotate90(gray: np.ndarray, k: int) -> np.ndarray:
    return np.ascontiguousarray(np.rot90(gray, k))


def prepare(gray: np.ndarray, deskew: bool = True, pale: bool = True):
    """Binarises and deskews. Returns (deskewed grey, binary, angle).
    pale=False: without the search for faint staff lines (see binarize_page)."""
    b = binarize(gray)
    angle = 0.0
    if deskew:
        angle = estimate_skew(b)
        if abs(angle) >= 0.1:
            gray = rotate(gray, angle)
            b = binarize(gray)
    return gray, (keep_pale_staff_lines(gray, b) if pale else b), angle


def single_detect() -> bool:
    """A single staff detection per page (PS_TRIPLEDETECT=1: as before 0.49.19, where the page
    was detected twice more just to search for faint lines)."""
    return not os.environ.get("PS_TRIPLEDETECT")


def prepare_with_staves(gray: np.ndarray, deskew: bool = True):
    """prepare() followed by staff detection, without doing it twice: prepare() already detects
    the staves to know whether the page has faint lines, then the caller used to detect them
    again (about 3 s more per scanned full-score page).
    Returns (deskewed grey, binary, angle, staves)."""
    from .staves import detect_staves
    b = binarize(gray)
    angle = 0.0
    if deskew:
        angle = estimate_skew(b)
        if abs(angle) >= 0.1:
            gray = rotate(gray, angle)
            b = binarize(gray)
    ps = detect_staves(b)
    if not ps.staves and not os.environ.get("PS_NOPALELINES"):
        b2 = keep_pale_staff_lines(gray, b)
        if b2 is not b:
            b, ps = b2, detect_staves(b2)
    return gray, b, angle, ps


def detect_multi_up(gray: np.ndarray):
    """Sheet holding several pages (2 side by side, or 4: 2 on top, 2 at the bottom): rectangles
    to cut, as fractions of the sheet [(x0, y0, x1, y1), …], or None. We look for a white
    vertical band in the middle (no staff crosses it), and for a portrait sheet, a white
    horizontal band in each half."""
    if gray is None or gray.ndim != 2 or min(gray.shape) < 40:
        return None
    H, W = gray.shape
    # light threshold: at low resolution, a thin staff line is just a grey stroke
    ink = gray < 215

    def gutter(prof, n, lo=0.38, hi=0.62, min_run=0.018):
        a, b = int(lo * n), int(hi * n)
        tol = max(1, int(0.002 * prof.max())) if prof.max() else 0
        best, cur, start, bs = 0, 0, 0, 0
        for i in range(a, b):
            if prof[i] <= tol:
                if cur == 0:
                    start = i
                cur += 1
                if cur > best:
                    best, bs = cur, start
            else:
                cur = 0
        if best < max(2, min_run * n):
            return None
        return (bs + best / 2.0) / n

    y0_, y1_ = int(0.04 * H), int(0.96 * H)
    colp = ink[y0_:y1_].sum(axis=0)
    gx = gutter(colp, W)
    if gx is None:
        return None
    left, right = ink[:, :int(gx * W)].sum(), ink[:, int(gx * W):].sum()
    tot = left + right
    if tot == 0 or min(left, right) < 0.25 * tot:
        return None
    if W > 1.1 * H:
        return [(0.0, 0.0, gx, 1.0), (gx, 0.0, 1.0, 1.0)]
    if H < 1.1 * W:
        return None
    # portrait sheet: four pages if each half also has its horizontal band at the same place (a single white
    # band between two systems is not enough: a wide margin is needed, in both halves)
    x0_, x1_ = int(0.04 * W), int(0.96 * W)
    gys = []
    for a, b in ((x0_, int(gx * W)), (int(gx * W), x1_)):
        gy = gutter(ink[:, a:b].sum(axis=1), H, min_run=0.012)
        if gy is None:
            return None
        gys.append(gy)
    if abs(gys[0] - gys[1]) > 0.03:
        return None
    gy = (gys[0] + gys[1]) / 2
    quads = [(0.0, 0.0, gx, gy), (gx, 0.0, 1.0, gy), (0.0, gy, gx, 1.0), (gx, gy, 1.0, 1.0)]
    q_ink = [ink[int(b * H):int(d * H), int(a * W):int(c * W)].sum() for a, b, c, d in quads]
    if min(q_ink) < 0.08 * sum(q_ink):
        return None
    return quads


def crop_fraction(gray: np.ndarray, rect) -> np.ndarray:
    H, W = gray.shape[:2]
    x0, y0, x1, y1 = rect
    return np.ascontiguousarray(gray[int(round(y0 * H)):int(round(y1 * H)), int(round(x0 * W)):int(round(x1 * W))])
