"""Project: imported pages (page images), recognised score, saving.

A project is saved in a .psproj file (zip archive containing score.json and the page
images)."""
from __future__ import annotations

import dataclasses
import json
from collections import Counter
import os
import re


_FIELDS: dict = {}


def _json_plain(o):
    """Elements of the score: their fields, one after the other (same file as from Score.to_dict, which first copied
    the whole score). numpy values (bool, integers, floats) slipped into the score: converted to Python types
    (otherwise saving fails)."""
    cls = type(o)
    names = _FIELDS.get(cls)
    if names is None and dataclasses.is_dataclass(cls):
        names = _FIELDS[cls] = [f.name for f in dataclasses.fields(cls)]
    if names is not None:
        return {k: getattr(o, k) for k in names}
    if hasattr(o, "item"):
        return o.item()
    raise TypeError(f"{type(o).__name__} non enregistrable")
import threading
import time
import shutil
import tempfile
import zipfile
from typing import Callable, Optional

import numpy as np

from .model import Event, Measure, PageImage, Part, Score, attributes_once, renumber, respell_measure, respell_measures
from .omr.image import IMAGE_EXTS, load_image, prepare_capture, render_pdf_page, save_png

PROJECT_EXT = ".psproj"
READ_DPI = 300
TARGET_SPACE = 16.0   # target staff space (pixels) for PDFs with small staves (full scores)
MAX_DPI = 600


MAX_PX = 7200      # longest side of a page rendered at the base resolution
MAX_PX_UP = 10000  # … after enlargement (small staves)
BIG_SPACE = 28     # oversized page: staff space beyond which the image is reduced…
BIG_TARGET = 24    # … for this staff space


def page_base_dpi(src: str, page_no: int) -> int:
    """Base resolution of a PDF page: 300 dpi, less for a page with oversized dimensions (IMSLP
    scan declared at 48 × 64 inches: 14,000 × 19,000 pixels at 300 dpi, a minute or more per
    analysis)."""
    try:
        import pymupdf
        with pymupdf.open(src) as doc:
            r = doc[page_no].rect
        side = max(r.width, r.height) / 72.0
    except Exception:  # noqa: BLE001
        return READ_DPI
    if side <= 0 or side * READ_DPI <= MAX_PX:
        return READ_DPI
    return max(72, int(MAX_PX / side))


def adaptive_dpi(gray: np.ndarray, base: int = READ_DPI) -> int:
    """Rendering resolution of a PDF page: the base resolution, more when the staves are small
    (orchestral full scores), to get a staff space of about 16 pixels."""
    from .omr.image import binarize
    from .omr.staves import line_metrics
    try:
        lt, sp = line_metrics(binarize(gray))
    except Exception:  # noqa: BLE001
        return base
    d = lt + sp
    if d <= 4:
        return base
    if base < READ_DPI and d > BIG_SPACE:
        # oversized page with large staves (IMSLP scan at 48 × 64 inches: staff space of 30 pixels or more
        # even at reduced resolution): reduced for a staff space of about 24 pixels (reading twice as fast,
        # same results)
        return max(36, int(base * BIG_TARGET / d))
    top = MAX_DPI * base / READ_DPI
    top = min(top, base * MAX_PX_UP / max(1, max(gray.shape)))
    dpi = base if d >= TARGET_SPACE - 2 else int(max(base, min(top, round(base * TARGET_SPACE / d / 25) * 25)))
    # engraving with very thin strokes (lines under 2 pixels): open noteheads and stems break at rendering;
    # the page is enlarged (up to 450 dpi)
    lt_at = lt * dpi / base
    if 0 < lt_at < 1.9 and dpi < 450 * base / READ_DPI:
        dpi = int(max(dpi, min(450 * base / READ_DPI, top, round(base * 2.0 / lt / 25) * 25)))
    return dpi


def upscale_small_staves(gray: np.ndarray) -> np.ndarray:
    """Image of a whole page with small staves (full score scanned or exported at 300 dpi: staff
    space of about ten pixels): enlarged for a staff space of about 16 pixels, like the
    adaptive rendering of PDFs."""
    import cv2
    from .omr.image import binarize
    from .omr.staves import line_metrics
    try:
        lt, sp = line_metrics(binarize(gray))
    except Exception:  # noqa: BLE001
        return gray
    d = lt + sp
    if d <= 4 or d >= TARGET_SPACE - 2:
        return gray
    f = min(MAX_DPI / READ_DPI, TARGET_SPACE / d)
    if f < 1.1 or max(gray.shape) * f > 12000:
        return gray
    return cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)


def ensure_page_file(page: PageImage, path: str) -> None:
    """PDF page not yet rendered (lazy import): rendered at the adapted resolution, then image
    saved; page dimensions and resolution updated."""
    if os.path.exists(path) or not page.source.lower().endswith(".pdf") or not os.path.exists(page.source):
        return
    from .omr.image import crop_fraction
    crop = page.crop or None
    base = page_base_dpi(page.source, page.source_page)
    gray = render_pdf_page(page.source, page.source_page, base)
    if crop:
        gray = crop_fraction(gray, crop)
    dpi = adaptive_dpi(gray, base)
    if dpi < base:
        import cv2
        f = dpi / base
        gray = cv2.resize(gray, (max(1, int(round(gray.shape[1] * f))), max(1, int(round(gray.shape[0] * f)))),
                          interpolation=cv2.INTER_AREA)
    elif dpi > base:
        gray = render_pdf_page(page.source, page.source_page, dpi)
        if crop:
            gray = crop_fraction(gray, crop)
    save_png(path, gray)
    page.dpi = dpi
    page.height, page.width = gray.shape[:2]


def adjust_gray(g: np.ndarray, contrast: float = 1.0, brightness: int = 0) -> np.ndarray:
    """Contrast (around the mean grey) and brightness of a greyscale image."""
    if contrast == 1.0 and brightness == 0:
        return g.copy()
    out = (g.astype(np.float32) - 128.0) * float(contrast) + 128.0 + float(brightness)
    return np.clip(out, 0, 255).astype(np.uint8)


# ------------------------------------------------------------ quick page analysis
# Title and composer, score type and instruments, scan quality: three analyses of the same first pages, each
# done separately (binarisation, staves, margin OCR), sometimes at the same time (background detection during
# title reading). The result is kept per page and per image: the 2nd analysis reuses that of the 1st, or waits
# for it to be ready instead of redoing it.
import threading as _threading  # noqa: E402

_QUICK: dict = {}
_QUICK_LOCK = _threading.Lock()


def _quick_key(page, gray):
    import hashlib
    h = hashlib.md5(np.ascontiguousarray(gray[::7, ::7]).tobytes()).hexdigest()
    return (page.index, gray.shape, h, tuple(map(tuple, getattr(page, "manual_staves", None) or [])),
            tuple(map(tuple, getattr(page, "removed_staves", None) or [])),
            tuple(map(tuple, getattr(page, "manual_systems", None) or [])))


def has_staff_lines(gray) -> bool:
    """Quick test (reduced image): does the page carry staff lines? Title pages, preface, table
    of contents: the full staff detection spent a long time looking for pale lines there."""
    import cv2
    try:
        h, w = gray.shape[:2]
        f = 1000.0 / max(1, w)
        small = cv2.resize(gray, (1000, max(1, int(h * f))), interpolation=cv2.INTER_AREA) if f < 1 else gray
        _t, b = cv2.threshold(small, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        k = max(20, small.shape[1] // 10)
        # hatched or dotted lines (scan): small holes filled first
        b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))
        lines = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((1, k), np.uint8))
        rows = lines.sum(axis=1) >= 0.12 * small.shape[1]
        # thin strokes (a staff line), then runs of five equally spaced strokes
        ys, k0 = [], None
        for i, r in enumerate(list(rows) + [False]):
            if r and k0 is None:
                k0 = i
            elif not r and k0 is not None:
                if i - k0 <= 4:
                    ys.append((k0 + i - 1) / 2.0)
                k0 = None
        staves, i = 0, 0
        while i + 4 < len(ys):
            g = np.diff(ys[i:i + 5])
            if g.min() >= 2.5 and g.max() <= 1.45 * g.min() + 1.5 and g.max() <= 40:
                staves += 1
                i += 5
            else:
                i += 1
        return staves >= 1
    except Exception:  # noqa: BLE001
        return True


def _music_pages(project, pages, limit: int = 4, scan: int = 16):
    """First pages that carry staves (at most "limit"), among the first "scan" pages: title and
    preface pages are skipped without a full analysis."""
    out = []
    for page in list(pages)[:scan]:
        try:
            src = page.source
            if src.lower().endswith(".pdf") and os.path.exists(src) and not getattr(page, "prep", None) \
                    and not os.path.exists(project.page_image_path(page, render=False)):
                # PDF page not yet rendered: thumbnail (much faster than a full rendering)
                from .omr.image import render_pdf_thumbnail, crop_fraction
                wpt = page.width * 72.0 / max(1, page.dpi or READ_DPI)
                g_ = render_pdf_thumbnail(src, page.source_page, max(12, min(200, int(1100 * 72 / max(1.0, wpt)))))
                if page.crop:
                    g_ = crop_fraction(g_, page.crop)
            else:
                g_ = project.load_page_gray(page)
            ok = has_staff_lines(g_)
        except Exception:  # noqa: BLE001
            ok = True
        if ok:
            out.append(page)
            if len(out) >= limit:
                break
    return out or list(pages)[:limit]


def quick_page(project, page) -> dict:
    """{g, binary, angle, ps} of the page (staves added / deleted by hand included), computed
    once; "spans": text read by OCR, added by quick_ocr."""
    from .omr import staves as _ST
    from .omr.image import prepare_with_staves
    gray = project.load_page_gray(page)
    key = _quick_key(page, gray)
    if key is not None:
        with _QUICK_LOCK:
            ent = _QUICK.get(key)
            if ent is None:
                ent = _QUICK[key] = {"lock": _threading.Lock()}
                while len(_QUICK) > 6:
                    _QUICK.pop(next(iter(_QUICK)))
    else:
        ent = {"lock": _threading.Lock()}
    with ent["lock"]:
        if "ps" not in ent:
            with _ST_LOCK:
                _ST.FORCED[0] = list(getattr(page, "manual_staves", None) or [])
                _ST.REMOVED[0] = list(getattr(page, "removed_staves", None) or [])
                _ST.MANUAL_SYSTEMS[0] = list(getattr(page, "manual_systems", None) or [])
                try:
                    g, b, angle, ps = prepare_with_staves(gray, True)
                finally:
                    _ST.FORCED[0] = []
                    _ST.REMOVED[0] = []
                    _ST.MANUAL_SYSTEMS[0] = []
            ent.update(g=g, binary=b, angle=angle, ps=ps)
    return ent


def page_staves_raw(project, page):
    """(image, black-and-white image, staves, systems) of the page as the detection alone finds them:
    without the systems, staves added and staves ignored by hand (the systems tools of the Page tab
    show those over it, so that an ignored staff can be brought back)."""
    from .omr import staves as _ST
    from .omr.image import prepare_with_staves
    gray = project.load_page_gray(page)
    with _ST_LOCK:
        _ST.FORCED[0] = []
        _ST.REMOVED[0] = []
        _ST.MANUAL_SYSTEMS[0] = []
        g, b, _angle, ps = prepare_with_staves(gray, True)
    return g, b, list(ps.staves), [list(s) for s in ps.systems]


def quick_ocr(ent) -> list:
    """Text of the page read by OCR (margin and top of the page), computed once."""
    with ent["lock"]:
        if "spans" not in ent:
            from .omr.text import ocr_spans
            ent["spans"] = ocr_spans(ent["g"], ent["ps"].staves)
        return ent["spans"]


# FORCED / REMOVED are global to the staves module: one analysis at a time sets them
_ST_LOCK = _threading.Lock()


def _geom(page) -> bool:
    """Page turned, straightened, cropped or rescaled in Source mode: text layer unusable."""
    if getattr(page, "turns", 0) % 4:
        return True
    prep = getattr(page, "prep", None) or {}
    if not prep:
        return False
    from .source_prep import is_geometric
    return is_geometric(prep)


_MOVEMENT_WORDS = ("menuetto", "menuet", "minuetto", "minuet", "trio", "finale", "scherzo", "rondo", "rondeau",
                   "movement", "mouvement", "satz", "tempo di", "variation", "coda", "introduction", "intermezzo",
                   "romance", "romanza", "aria", "allemande", "courante", "sarabande", "gigue", "gavotte", "bourrée",
                   "polonaise", "presto", "allegro", "andante", "adagio", "largo", "lento", "moderato", "vivace",
                   "allegretto", "andantino", "larghetto", "grave", "maestoso")


def _movement_marker(text: str) -> bool:
    """Text announcing a movement ("II.", "IV", "3.", "Menuetto", "Andante", "(Allegro)") and
    not a part."""
    import re as _re
    t = (text or "").strip().strip("()[]").strip()
    if not t:
        return False
    if _re.fullmatch(r"(?i)[IVX]{1,5}\.?|\d{1,2}\.|(?:mvt|mov|satz)\.?\s*\d+", t):
        return True
    low = t.lower()
    try:
        from . import dictionaries as dic
        if dic.match_instrument(t)[0] is not None and not any(low.startswith(w) for w in _MOVEMENT_WORDS):
            return False
        terms = {str(x.get("term", "")).lower() for x in dic.load().get("tempos", [])}
    except Exception:  # noqa: BLE001
        terms = set()
    first = _re.split(r"[\s,.;:]+", low)[0] if low else ""
    return any(low.startswith(w) for w in _MOVEMENT_WORDS) or low in terms or first in terms


class Project:
    def __init__(self):
        self.workdir = tempfile.mkdtemp(prefix="partiscan_")
        self.score = Score()
        self.path: Optional[str] = None
        self.modified = False
        self.specs = None  # validated parts of the full score (layout.PartSpec)

    # ------------------------------------------------------------------ pages
    @property
    def pages(self) -> list[PageImage]:
        return self.score.pages

    def page_image_path(self, page: PageImage, render: bool = True) -> str:
        """Path of the page image; a PDF page is rendered on first request (the import only counts
        them)."""
        path = os.path.join(self.workdir, page.image_file)
        if not os.path.exists(path):
            self._recover_file(page.image_file)
        if render:
            ensure_page_file(page, path)
        return path

    def _recover_file(self, name: str) -> bool:
        """File of the working folder gone (temporary folder emptied by a cleaner during the session):
        taken again from the saved project. True if found."""
        if not name:
            return False
        try:
            os.makedirs(self.workdir, exist_ok=True)
        except OSError:
            return False
        src = self.path
        if not src or not os.path.exists(src):
            return False
        target = os.path.join(self.workdir, os.path.basename(name))
        try:
            with zipfile.ZipFile(src) as z:
                entry = "pages/" + os.path.basename(name)
                if entry not in z.namelist():
                    return False
                with z.open(entry) as a, open(target + ".part", "wb") as b:
                    shutil.copyfileobj(a, b)
            os.replace(target + ".part", target)
        except (OSError, zipfile.BadZipFile, KeyError):
            return False
        try:
            from . import crashlog
            crashlog.log(f"dossier de travail : {os.path.basename(name)} repris dans le projet enregistré")
        except Exception:  # noqa: BLE001
            pass
        return True

    def restored_path(self, page: PageImage) -> str:
        """Image restored by the network during the last reading (may not exist)."""
        return os.path.join(self.workdir, "restored_" + page.image_file)

    def _save_restored(self, pr) -> None:
        path = self.restored_path(pr.page)
        if getattr(pr, "restored", None) is not None:
            save_png(path, pr.restored)
            pr.restored = None
        elif os.path.exists(path):
            os.remove(path)  # re-read without restoration

    def drop_thumbnail(self, page: PageImage) -> None:
        try:
            os.remove(os.path.join(self.workdir, "thumb_" + page.image_file))
        except OSError:
            pass

    def cached_thumbnail(self, page: PageImage):
        path = os.path.join(self.workdir, "thumb_" + page.image_file)
        if not os.path.exists(path):
            self._recover_file("thumb_" + page.image_file)
        return path if os.path.exists(path) else None

    def thumbnail_path(self, page: PageImage) -> str:
        """Page thumbnail (page list): small cached image; for a PDF page not yet rendered, direct
        low-resolution rendering (fast)."""
        path = os.path.join(self.workdir, "thumb_" + page.image_file)
        if os.path.exists(path):
            return path
        try:
            full = os.path.join(self.workdir, page.image_file)
            if os.path.exists(full):
                import cv2
                # reduced decoding (1/4): four times faster, enough for a thumbnail
                g = cv2.imdecode(__import__('partiscan.omr.image', fromlist=['read_bytes']).read_bytes(full), cv2.IMREAD_REDUCED_GRAYSCALE_4)
                if g is None:
                    g = load_image(full)
            elif page.source.lower().endswith(".pdf") and os.path.exists(page.source):
                from .omr.image import render_pdf_thumbnail, crop_fraction
                g = render_pdf_thumbnail(page.source, page.source_page, 60 if page.crop else 30)
                if page.crop:
                    g = crop_fraction(g, page.crop)
            else:
                return full
            import cv2
            h = 200
            w = max(1, int(round(g.shape[1] * h / g.shape[0])))
            save_png(path, cv2.resize(g, (w, h), interpolation=cv2.INTER_AREA))
        except Exception:  # noqa: BLE001
            return os.path.join(self.workdir, page.image_file)
        return path

    def load_page_gray(self, page: PageImage) -> np.ndarray:
        return load_image(self.page_image_path(page))

    def import_file(self, path: str, progress: Optional[Callable[[int, int], None]] = None,
                    split: bool = True, page_range=None) -> list[PageImage]:
        """Imports a PDF (all its pages) or an image. The pages are rendered at 300 dpi in greyscale
        and kept in the project. split: a sheet carrying 2 or 4 pages is split (one project page
        per music page)."""
        ext = os.path.splitext(path)[1].lower()
        added = []
        if ext == ".pdf":
            # lazy import: the pages are only counted; each one is rendered when it is displayed or recognised
            # (page_image_path)
            import pymupdf
            from .omr.image import detect_multi_up, render_pdf_thumbnail
            with pymupdf.open(path) as doc:
                n = len(doc)
                lo, hi = (0, n) if not page_range else (max(0, page_range[0] - 1), min(n, page_range[1]))
                for i in range(lo, hi):
                    if progress and (split or i % 10 == 0):
                        progress(i - lo, hi - lo)
                    r = doc[i].rect
                    crops = [None]
                    if split:
                        try:
                            # (oversized page: thumbnail at the same size as an ordinary page)
                            tdpi = max(6, min(50, int(50 * 11.7 * 72 / max(1.0, r.width, r.height))))
                            crops = detect_multi_up(render_pdf_thumbnail(path, i, tdpi)) or [None]
                        except Exception:  # noqa: BLE001
                            crops = [None]
                    for c in crops:
                        idx = len(self.score.pages)
                        fw, fh = (c[2] - c[0], c[3] - c[1]) if c else (1.0, 1.0)
                        bd_ = READ_DPI if max(r.width, r.height) / 72.0 * READ_DPI <= MAX_PX \
                            else max(72, int(MAX_PX * 72.0 / max(r.width, r.height)))
                        page = PageImage(index=idx, source=path, source_page=i,
                                         image_file=f"page_{idx:03d}_{os.urandom(3).hex()}.png", dpi=bd_,
                                         width=int(r.width * fw * bd_ / 72),
                                         height=int(r.height * fh * bd_ / 72),
                                         crop=list(c) if c else [])
                        self.score.pages.append(page)
                        added.append(page)
        elif ext in IMAGE_EXTS:
            gray = load_image(path)
            parts_ = [gray]
            if split:
                from .omr.image import detect_multi_up, crop_fraction
                import cv2
                sc_ = 600.0 / max(gray.shape)
                small = cv2.resize(gray, (max(1, int(gray.shape[1] * sc_)), max(1, int(gray.shape[0] * sc_))),
                                   interpolation=cv2.INTER_AREA) if sc_ < 1 else gray
                crops = detect_multi_up(small)
                if crops:
                    parts_ = [crop_fraction(gray, c) for c in crops]
            for g in parts_:
                if max(g.shape) < 2000:  # screenshot or small image
                    g = prepare_capture(g)
                else:
                    g = upscale_small_staves(g)
                added.append(self._add_page(g, path, 0))
        else:
            raise ValueError(f"Format non pris en charge : {ext}")
        self.modified = True
        return added

    def import_capture(self, gray: np.ndarray) -> PageImage:
        """Adds a screenshot (clipboard) as a new page."""
        n = sum(1 for p in self.score.pages if p.source.startswith("Capture")) + 1
        page = self._add_page(prepare_capture(gray), f"Capture {n}", 0)
        page.keep = True   # chosen by the user: never removed as a page without music
        self.modified = True
        return page

    def _add_page(self, gray: np.ndarray, source: str, source_page: int, dpi: int = READ_DPI) -> PageImage:
        idx = len(self.score.pages)
        name = f"page_{idx:03d}_{os.urandom(3).hex()}.png"
        save_png(os.path.join(self.workdir, name), gray)
        page = PageImage(index=idx, source=source, source_page=source_page, image_file=name,
                         dpi=dpi, width=gray.shape[1], height=gray.shape[0])
        self.score.pages.append(page)
        return page

    def crop_page(self, page: PageImage, rect) -> None:
        """Crops a badly framed page: rect = (x0, y0, x1, y1), fractions of the displayed image. The
        reading result of the page is removed (to re-read)."""
        from .omr.image import crop_fraction
        x0, y0, x1, y1 = (max(0.0, min(1.0, float(v))) for v in rect)
        if x1 - x0 < 0.05 or y1 - y0 < 0.05:
            return
        if page.read:
            self.remove_page_measures(page.index)
        page.read = False
        page.staves = []
        full = self.page_image_path(page, render=False)
        lazy = page.source.lower().endswith(".pdf") and os.path.exists(page.source)
        if lazy:
            # PDF page: the frame is kept (re-reads at another resolution, PDF text); the image is redone at
            # the next request
            base = page.crop or [0.0, 0.0, 1.0, 1.0]
            page.crop = [base[0] + x0 * (base[2] - base[0]), base[1] + y0 * (base[3] - base[1]),
                         base[0] + x1 * (base[2] - base[0]), base[1] + y1 * (base[3] - base[1])]
            for f in (full, self.restored_path(page)):
                try:
                    os.remove(f)
                except OSError:
                    pass
            self.page_image_path(page)  # new rendering, dimensions updated
        else:
            g = crop_fraction(self.load_page_gray(page), (x0, y0, x1, y1))
            save_png(full, g)
            page.height, page.width = g.shape[:2]
            try:
                os.remove(self.restored_path(page))
            except OSError:
                pass
        self.drop_thumbnail(page)
        self.modified = True

    def split_page(self, page: PageImage, crops) -> list[PageImage]:
        """Splits a page into several (crops: fractions x0, y0, x1, y1 of the page); the page and its
        reading result are replaced by the new pages."""
        from .omr.image import crop_fraction
        if not crops or len(crops) < 2:
            return [page]
        pos = self.score.pages.index(page)
        if page.read:
            self.remove_page_measures(page.index)
        base = page.crop or [0.0, 0.0, 1.0, 1.0]
        full = os.path.join(self.workdir, page.image_file)
        lazy = page.source.lower().endswith(".pdf") and os.path.exists(page.source)
        gray = None if lazy else self.load_page_gray(page)
        new = []
        for c in crops:
            sub = [base[0] + c[0] * (base[2] - base[0]), base[1] + c[1] * (base[3] - base[1]),
                   base[0] + c[2] * (base[2] - base[0]), base[1] + c[3] * (base[3] - base[1])]
            if lazy:
                p = PageImage(index=-1, source=page.source, source_page=page.source_page,
                              image_file=f"page_x_{os.urandom(4).hex()}.png", dpi=page.dpi,
                              width=int(page.width * (c[2] - c[0])), height=int(page.height * (c[3] - c[1])),
                              crop=sub)
            else:
                g = crop_fraction(gray, c)
                name = f"page_x_{os.urandom(4).hex()}.png"
                save_png(os.path.join(self.workdir, name), g)
                p = PageImage(index=-1, source=page.source, source_page=page.source_page, image_file=name,
                              dpi=page.dpi, width=g.shape[1], height=g.shape[0])
            new.append(p)
        self.drop_thumbnail(page)
        for f in (full, self.restored_path(page)):
            try:
                os.remove(f)
            except OSError:
                pass
        self.score.pages[pos:pos + 1] = new
        self._reindex_pages()
        self.modified = True
        return new

    def _reindex_pages(self) -> None:
        """Page numbers after insertion (new pages: index -1) or deletion: pages and frames of the
        measures, events and notes."""
        old_to_new = {}
        for i, p in enumerate(self.score.pages):
            if p.index >= 0:
                old_to_new[p.index] = i
            p.index = i
        for part in self.score.parts:
            for m in part.measures:
                for bb in [m.bbox] + [e.bbox for e in m.events] + [n.bbox for e in m.events for n in e.notes]:
                    if bb is not None and bb.page in old_to_new:
                        bb.page = old_to_new[bb.page]
        lc = getattr(self.score, "layout_choices", None) or {}
        if lc.get("page") in old_to_new:   # page whose instruments were chosen
            lc["page"] = old_to_new[lc["page"]]
        fi = self.score.__dict__.get("_first_instruments")
        if isinstance(fi, dict) and fi.get("page") in old_to_new:
            self.score.__dict__["_first_instruments"] = dict(fi, page=old_to_new[fi["page"]])

    def move_pages(self, pages: list, before: int) -> bool:
        """Moves the pages (in their order) in front of the page of rank "before" (len: at the end).
        Measures already read follow their pages: the measure columns of the score are put back
        in the new page order, then renumbered. Returns False if nothing moved."""
        allp = list(self.score.pages)
        moving = [p for p in allp if any(p is q for q in pages)]
        if not moving:
            return False
        anchor = allp[before] if 0 <= before < len(allp) else None
        while anchor is not None and any(anchor is q for q in moving):
            k = allp.index(anchor) + 1
            anchor = allp[k] if k < len(allp) else None
        rest = [p for p in allp if not any(p is q for q in moving)]
        at = rest.index(anchor) if anchor is not None else len(rest)
        new = rest[:at] + moving + rest[at:]
        return self.set_page_order(new)

    def set_page_order(self, new: list) -> bool:
        """New page order (same pages, another order); read measures put back in this order. Returns
        False if nothing changed."""
        allp = list(self.score.pages)
        if len(new) != len(allp) or {id(p) for p in new} != {id(p) for p in allp}:
            return False
        if all(a is b for a, b in zip(new, allp)):
            return False
        # measure columns: page of each column (before renumbering)
        parts = self.score.parts
        n = max((len(p.measures) for p in parts), default=0)
        col_page = []
        last = None
        for i in range(n):
            pg = next((p.measures[i].bbox.page for p in parts
                       if i < len(p.measures) and p.measures[i].bbox is not None), None)
            if pg is None:
                pg = last
            col_page.append(pg)
            last = pg
        self.score.pages[:] = new
        self._reindex_pages()   # pages and frames renumbered (old → new)
        old_to_new = {id(p): i for i, p in enumerate(new)}
        idx_of_old = {}
        for p in allp:
            idx_of_old[allp.index(p)] = old_to_new[id(p)]
        if n and all(len(p.measures) == n for p in parts):
            order = sorted(range(n), key=lambda i: (idx_of_old.get(col_page[i], 10 ** 6)
                                                    if col_page[i] is not None else -1, i))
            if order != list(range(n)):
                def effective(ms):
                    out, cur = [], [None, None, None]
                    for m in ms:
                        cur = [m.clef or cur[0], m.key if m.key is not None else cur[1], m.time or cur[2]]
                        out.append(tuple(cur))
                    return out
                for p in parts:
                    eff = effective(p.measures)
                    p.measures = [p.measures[i] for i in order]
                    # clef, key signature and time signature kept for each moved measure
                    now = effective(p.measures)
                    for j, i in enumerate(order):
                        m, want, got = p.measures[j], eff[i], now[j]
                        if want[0] is not None and (got[0] is None or got[0] != want[0]):
                            m.clef = want[0]
                        if want[1] is not None and got[1] != want[1]:
                            m.key = want[1]
                        if want[2] is not None and got[2] != want[2]:
                            m.time = want[2]
                        now = effective(p.measures) if (m.clef is not got[0] or m.key != got[1]
                                                        or m.time != got[2]) else now
                from .model import renumber
                for p in parts:
                    for i, m in enumerate(p.measures):
                        # page / system break: recomputed from the frames
                        if i and m.bbox is not None and p.measures[i - 1].bbox is not None:
                            m.new_page = m.bbox.page != p.measures[i - 1].bbox.page
                renumber(self.score)
        self.modified = True
        return True

    def orig_path(self, page: PageImage) -> str:
        """Original image of a retouched page (Source mode); "" if not retouched."""
        return os.path.join(self.workdir, page.orig_file) if getattr(page, "orig_file", "") else ""

    # ------------------------------------------------ Source mode: image processing
    def base_gray(self, page: PageImage) -> np.ndarray:
        """Original image of the page (before the Source mode processing)."""
        src = self.orig_path(page)
        if src and os.path.exists(src):
            return load_image(src)
        return self.load_page_gray(page)

    def page_digital(self, page: PageImage) -> bool:
        if page.turns % 4 or not (page.source.lower().endswith(".pdf") and os.path.exists(page.source)):
            return False
        from .quality import pdf_page_is_digital
        try:
            return pdf_page_is_digital(page.source, page.source_page)
        except Exception:  # noqa: BLE001
            return False

    def processed(self, page: PageImage, prep: dict, base=None) -> np.ndarray:
        from . import source_prep as SP
        if base is None:
            base = self.base_gray(page)
        return SP.apply(base, prep)

    def set_prep(self, page: PageImage, prep: dict, image=None) -> None:
        """Source mode processing: the page image is recomputed from the original (kept at the first
        retouch). image: result already computed (background)."""
        from . import source_prep as SP
        prep = dict(prep or {})
        src = self.orig_path(page)
        if not src or not os.path.exists(src):
            g0 = self.load_page_gray(page)
            page.orig_file = "orig_" + page.image_file
            save_png(self.orig_path(page), g0)
        else:
            g0 = None
        if SP.is_empty(prep):
            g = g0 if g0 is not None else load_image(self.orig_path(page))
            prep = {}
        else:
            g = image if image is not None else self.processed(page, prep, g0)
        save_png(self.page_image_path(page, render=False), g)
        page.height, page.width = g.shape[:2]
        page.prep = prep
        lv = prep.get("levels") or {}
        page.adjust = {} if (not lv or lv.get("auto")) else {"contrast": float(lv.get("contrast", 1.0)),
                                                            "brightness": int(lv.get("brightness", 0))}
        self.drop_thumbnail(page)
        try:
            os.remove(self.restored_path(page))
        except OSError:
            pass
        page.restored = bool(prep.get("restore"))
        self.modified = True

    def adjust_page(self, page: PageImage, contrast: float = 1.0, brightness: int = 0) -> None:
        """Contrast and brightness ("colours and contrast" processing of Source mode)."""
        prep = dict(getattr(page, "prep", None) or {})
        if float(contrast) == 1.0 and int(brightness) == 0:
            prep.pop("levels", None)
        else:
            prep["levels"] = {"auto": False, "contrast": round(float(contrast), 2), "brightness": int(brightness)}
        prep["auto"] = [k for k in prep.get("auto", []) if k != "levels"]
        self.set_prep(page, prep)


    def rotate_page(self, page: PageImage, k: int) -> None:
        """Rotates a page image by a quarter turn (k = 1: anticlockwise)."""
        from .omr.image import rotate90
        g = rotate90(self.load_page_gray(page), k)
        op = self.orig_path(page)
        if op and os.path.exists(op):
            save_png(op, rotate90(load_image(op), k))   # the retouched original follows
        save_png(self.page_image_path(page), g)
        self.drop_thumbnail(page)
        page.width, page.height = g.shape[1], g.shape[0]
        page.turns, page.side_ok = (page.turns + k) % 4, True
        page.read = False
        page.staves = []
        prep = dict(getattr(page, "prep", None) or {})
        if prep:
            # Source mode processing: frame and retouches no longer apply (rotated image)
            prep.pop("crop", None)
            prep.pop("strokes", None)
            prep["auto"] = [k for k in prep.get("auto", []) if k not in ("crop", "strokes")]
            self.set_prep(page, prep)
        self.modified = True

    def delete_page(self, page: PageImage) -> None:
        self.remove_page_measures(page.index)
        self.score.pages = [p for p in self.score.pages if p is not page]
        self._reindex_pages()
        self.modified = True

    # ------------------------------------------------ pages without music
    def pages_without_music(self, pages) -> list:
        """Among pages just prepared, those that carry no music for sure. Empty when no page of the project is
        known to carry staves: then the search itself is in doubt."""
        out = [p for p in pages if p.music == "none" and not p.read and not p.keep and not p.manual_staves]
        rest = [p for p in self.pages if not any(p is q for q in out)]
        return out if any(p.read or p.music == "yes" for p in rest) else []

    def set_aside(self, pages) -> int:
        """Pages without music taken out of the pages (they stay in the project): the others are renumbered. The
        start of a part goes to its next page."""
        gone = [p for p in self.score.pages if any(p is q for q in pages) and not p.read]
        if not gone:
            return 0
        allp = list(self.score.pages)
        for p in gone:
            nxt = []
            for q in allp[allp.index(p) + 1:]:
                nxt.append(q.image_file)
                if not any(q is g for g in gone):
                    if p.part_start and not q.part_start and q.role == p.role:
                        q.part_start = True
                        q.part_name, q.part_instrument, q.part_staves = p.part_name, p.part_instrument, p.part_staves
                    break
            p.aside_next = nxt
        self.score.pages = [p for p in allp if not any(p is q for q in gone)]
        self.score.set_aside = list(self.score.set_aside) + gone
        self._reindex_pages()
        self.modified = True
        return len(gone)

    def put_back(self, pages) -> int:
        """Pages set aside put back at their place, never removed again."""
        back = [p for p in self.score.set_aside if any(p is q for q in pages)]
        for p in reversed(back):
            now = {q.image_file: k for k, q in enumerate(self.score.pages)}
            at = next((now[f] for f in p.aside_next if f in now), None)
            if at is None:
                at = next((k for k, q in enumerate(self.score.pages)
                           if q.source == p.source and q.source_page > p.source_page), len(self.score.pages))
            p.index, p.keep, p.aside_next = -1, True, []
            self.score.pages.insert(at, p)
        self.score.set_aside = [p for p in self.score.set_aside if not any(p is q for q in back)]
        if back:
            self._reindex_pages()
            self.modified = True
        return len(back)

    # ---------------------------------------------------------------- reading
    def detect_layout(self, pages: Optional[list[PageImage]] = None):
        """Quick analysis (staves and names) of the first music page: separate part or full score,
        and proposed instruments. Returns a layout.Layout."""
        from .layout import Layout, guess_layout
        from .omr.text import instrument_names, page_text_spans
        pages = sorted(pages or [p for p in self.pages if not self.is_part_page(p)] or self.pages,
                       key=lambda p: p.index)
        for page in _music_pages(self, pages):
            # staves added / deleted by hand on this page: as during reading
            ent = quick_page(self, page)
            g, binary, angle, ps = ent["g"], ent["binary"], ent["angle"], ent["ps"]
            if not ps.staves:
                continue
            spans = []
            layer = False
            if page.source.lower().endswith(".pdf") and os.path.exists(page.source) and not _geom(page):
                spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None)
                layer = bool(spans)
            if not spans or abs(angle) >= 0.05:
                layer = False
                from .quality import pdf_page_is_digital
                if not spans or not (page.source.lower().endswith(".pdf") and os.path.exists(page.source)
                                     and pdf_page_is_digital(page.source, page.source_page)):
                    # scan, or digital PDF with text drawn as outlines: names read by OCR
                    spans, angle = quick_ocr(ent), 0.0
            names = instrument_names(spans, ps.staves) if spans and abs(angle) < 0.05 else {}
            if layer and abs(angle) < 0.05:
                # doubtful PDF text layer (OCR layer of a sharing site): our OCR
                from .omr.text import check_layer_names
                names, _ocr_ = check_layer_names(names, ps.staves, g)
            if names:
                # "I II" / "6 Horns in F" / "V VI": lone numbers completed with the neighbouring name
                from . import dictionaries as _dic
                for sys_ in ps.systems:
                    for i, lb in zip(sys_, _dic.complete_bare_numbers([names.get(i, "") for i in sys_])):
                        if lb:
                            names[i] = lb
            from .quality import pdf_page_is_digital
            if names and page.source.lower().endswith(".pdf") and \
                    not pdf_page_is_digital(page.source, page.source_page):
                # scan with an OCR layer: mangled names ignored ("Staff N", to correct)
                from . import dictionaries as dic
                names = {i: n for i, n in names.items() if dic.match_instrument(n)[0] is not None or dic.shares_name_above(n)}
            sys0 = max(ps.systems, key=len)
            labels = [names.get(i, "") for i in sys0]
            text = " ".join(sp.text for sp in spans[:60])
            nl = [getattr(ps.staves[i], "n_lines", 5) for i in sys0]
            labels = self._strings_without_names(binary, ps, sys0, labels)
            lay = guess_layout([len(x) for x in ps.systems], labels, text, lines=nl)
            # staves of the analysed system: markers of the instruments window
            try:
                lay.page = list(self.pages).index(page)
                for i in sys0:
                    st = ps.staves[i]
                    t = min(st.top(st.x0), st.top(st.x1))
                    b = max(st.bottom(st.x0), st.bottom(st.x1))
                    lay.boxes.append((int(st.x0), int(t), int(st.x1 - st.x0), int(b - t)))
            except Exception:  # noqa: BLE001
                lay.boxes = []
            self._apply_layout_choices(lay)
            return lay
        return Layout("part", [], "aucune portée")

    def remember_layout(self, page: int, n_staves: int, specs: list) -> None:
        """Instruments validated in the full-score window: kept with the score."""
        from dataclasses import asdict
        self.score.layout_choices = {"page": int(page), "n": int(n_staves),
                                     "specs": [asdict(sp) for sp in specs or []]}
        self.modified = True

    def _apply_layout_choices(self, lay) -> None:
        """Full-score window already validated for this page and this number of staves: the
        instruments chosen then replace the detection (no more doubt)."""
        mem = getattr(self.score, "layout_choices", None) or {}
        if not mem or lay.kind != "score":
            return
        if int(mem.get("page", -2)) != lay.page or int(mem.get("n", -1)) != len(lay.boxes):
            return
        from .layout import PartSpec
        specs = []
        for d in mem.get("specs", []):
            try:
                specs.append(PartSpec(**{k: v for k, v in d.items() if k in PartSpec.__dataclass_fields__}))
            except TypeError:
                return
        boxes = getattr(lay, "boxes", None) or []
        if specs and len(specs) > len(boxes) and len(lay.specs or []) == len(boxes):
            # validated list longer than the system (instruments of the whole score): the instruments playing
            # on this system are found by the names read in front of the staves; the others are shown absent
            # (otherwise the staves took the instruments one after the other: the horn on the bassoon, the
            # voice on the horn)
            lay.absent = self._absent_specs(specs, lay.specs)
        if specs and len(specs) == len(lay.specs or []):
            # choir voices recognised now (Alto, Basso) where an earlier reading had put the viola or the
            # double bass: the voice wins (lyrics)
            from . import dictionaries as _dic
            fam = {i["name"]: i.get("family") for i in _dic.load().get("instruments", [])}
            for k, (old, new) in enumerate(zip(specs, lay.specs)):
                fo = fam.get(old.instrument or _dic.name_id(old.name))
                fn = fam.get(new.instrument or _dic.name_id(new.name))
                if fn == "voices" and fo != "voices":
                    specs[k] = new
        if specs and len(specs) == len(lay.specs or []):
            # identical read name, now recognised exactly as another instrument (alias added to the
            # dictionary: "C. Basses" = double basses, not the bass clarinet; "Cors en Mrb." = horns in E♭,
            # not the contrabassoon): the instrument follows
            from . import dictionaries as _dic
            for k, (old, new) in enumerate(zip(specs, lay.specs)):
                lab = (old.labels or [""])[0] or (new.labels or [""])[0]
                # (name not recognised at the time, instrument set by default: "Pistons" → Trumpet)
                if not lab or (old.labels and lab != (new.labels or [""])[0]) or not new.instrument \
                        or new.instrument == old.instrument:
                    continue
                base = _dic.parse_label(_dic._ocr_fix(lab))[0].strip(". ").lower()
                ins = next((i for i in _dic.load().get("instruments", []) if i["name"] == new.instrument), None)
                if ins is None:
                    continue
                exact = any(_dic.parse_label(a)[0].strip(". ").lower() == base
                            for a in _dic.label_names(ins))
                if exact:
                    if old.number and not new.number:
                        new.number = old.number
                    specs[k] = new
        if specs:
            lay.specs = specs
            lay.doubts = []
            lay.reason = (lay.reason + " ; " if lay.reason else "") + "instruments validés précédemment"

    @staticmethod
    def _absent_specs(specs, read) -> set:
        """Instruments of the list (specs) not playing on the analysed system, whose staves were read
        as `read` (one PartSpec per staff, from the names): each staff takes, in score order, the
        instrument its name designates; the staves without a usable name take the next instruments.
        The key read in front of the staff ("2 Cors en mi b") replaces the one of the list."""
        from .layout import staff_targets
        from . import dictionaries as _dic
        n, m = len(specs), len(read)
        tg = []
        for sp in read:
            lab = (sp.labels or [""])[0] if sp.labels else ""
            tg.append(sorted({t[0] for t in staff_targets(lab, specs)}) if lab else [])
        # longest chain of named staves in increasing instrument order (dynamic programming)
        best = {}   # (staff, spec) -> (length, previous)
        for i in range(m):
            for k in tg[i]:
                cand = [(best[(i2, k2)][0], (i2, k2)) for (i2, k2) in best if i2 < i and k2 < k
                        and k - k2 >= i - i2]
                ln, pv = max(cand) if cand else (0, None)
                best[(i, k)] = (ln + 1, pv)
        chain = {}
        if best:
            cur = max(best, key=lambda x: (best[x][0], -x[0]))
            while cur is not None:
                chain[cur[0]] = cur[1]
                cur = best[cur][1]
        # staves without an anchor: the next instruments after the previous anchor (an instrument of the same
        # kind as read if there is room), leaving room for the staves before the next anchor
        assign = {}
        prev = -1
        for i in range(m):
            if i in chain:
                prev = assign[i] = chain[i]
                continue
            j = next((x for x in range(i + 1, m) if x in chain), m)
            nxt = chain[j] if j < m else n
            hi = nxt - 1 - (j - i - 1)
            if hi <= prev:
                continue
            want = read[i].instrument
            k = next((x for x in range(prev + 1, hi + 1) if want and specs[x].instrument == want), prev + 1)
            prev = assign[i] = k
        for i, k in assign.items():
            r, sp = read[i], specs[k]
            lab = (r.labels or [""])[0] if r.labels else ""
            ton = _dic.match_instrument(lab)[1] if lab else ""
            if ton and r.instrument and r.instrument == sp.instrument and r.instrument_key == ton \
                    and (sp.instrument_key, sp.octave) != (r.instrument_key, r.octave):
                sp.instrument_key, sp.octave = r.instrument_key, r.octave
        return set(range(n)) - set(assign.values())

    @staticmethod
    def _strings_without_names(binary, ps, sys0, labels: list) -> list:
        """Last staves of the full score without a name, in treble, treble, alto, bass, bass clefs:
        the string section (violins 1 and 2, viola, cello, double bass)."""
        if len(sys0) < 5:
            return labels
        n_free = 0
        for lb in reversed(labels):
            if lb:
                break
            n_free += 1
        after_vn = False
        if 2 <= n_free < 4 and n_free < len(labels):
            # named violins ("Vⁿˢ"), viola, cello and double bass without a name (some 19th-century editions)
            from . import dictionaries as _dic
            ins_ = _dic.match_instrument(labels[-n_free - 1])[0]
            after_vn = ins_ is not None and ins_.get("name") == "Violin"
        if n_free < 4 and not after_vn:
            return labels
        from .omr.clef_guess import guess_clef, guess_clefs
        got = guess_clefs(binary, ps, list(sys0[-n_free:]))

        def one(i):
            a, b = got.get(i) or "", guess_clef(binary, ps.staves[i])
            if a and b and a != b:
                return "?"   # the classifier and the shape disagree
            return a or b or "?"
        clefs = "".join(one(i) for i in sys0[-n_free:])
        pats = (("GGCFF", ["1er Violon", "2e Violon", "Alto", "Violoncelle", "Contrebasse"]),
                ("GGCF", ["1er Violon", "2e Violon", "Alto", "Violoncelle"]))
        if after_vn:
            pats = (("CFF", ["Alto", "Violoncelle", "Contrebasse"]), ("CF", ["Alto", "Violoncelle"]))
        for pat, names in pats:
            tail = clefs[-len(pat):]
            if len(tail) < len(pat) or any(c != "?" and c != q for c, q in zip(tail, pat)):
                continue
            if after_vn and len(clefs) != len(pat):
                continue
            # the viola's C clef and at least one bass clef read: signature of the string section
            ic = pat.index("C")
            if tail[ic] != "C" or "F" not in tail[ic + 1:]:
                continue
            out = list(labels)
            out[-len(pat):] = names
            return out
        return labels

    def read_metadata(self) -> tuple:
        """(title, subtitle, composer, part name) read at the top of the first music page: text
        layer of a digital PDF, otherwise character recognition."""
        from .omr.text import guess_metadata, page_text_spans
        fallback = ("", "", "", "")
        # first music page (a title page, a table of contents without staves come after)
        for page in _music_pages(self, sorted(self.pages, key=lambda p: p.index)):
            try:
                is_pdf = page.source.lower().endswith(".pdf") and os.path.exists(page.source)
                spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None) \
                    if (is_pdf and not _geom(page)) else []
                ent = quick_page(self, page)
                _g, binary, angle, ps = ent["g"], ent["binary"], ent["angle"], ent["ps"]
                if not ps.staves and any(fallback[:3]):
                    continue
                if not spans or abs(angle) >= 0.05:
                    spans = quick_ocr(ent)
                if not spans:
                    continue
                top = None
                if ps.staves:
                    st = ps.staves[0]
                    top = float(st.top((st.x0 + st.x1) / 2))
                meta = guess_metadata(spans, binary.shape[1], top)
                if any(meta[:3]):
                    if ps.staves:
                        return meta
                    fallback = meta
            except Exception:  # noqa: BLE001 — simple proposition
                continue
        return fallback

    def guess_part_name(self) -> str:
        """Instrument name of a separate part: part already read, otherwise name written at the top
        left or in front of the first staff (digital PDFs)."""
        if self.score.parts and self.score.parts[0].name and self.score.parts[0].name != "Instrument":
            return self.score.parts[0].full_name()
        from .omr.text import guess_metadata, instrument_names, page_text_spans
        for page in sorted(self.pages, key=lambda p: p.index)[:2]:
            is_pdf = page.source.lower().endswith(".pdf") and os.path.exists(page.source)
            spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None) \
                    if (is_pdf and not _geom(page)) else []
            ent = quick_page(self, page)
            _g, binary, angle, ps = ent["g"], ent["binary"], ent["angle"], ent["ps"]
            if not spans or abs(angle) >= 0.05:
                spans = quick_ocr(ent)  # scan or image: OCR (margin, top of the page)
            if not spans:
                continue
            top = None
            if ps.staves:
                st = ps.staves[0]
                top = float(st.top((st.x0 + st.x1) / 2))
                names = instrument_names(spans, ps.staves)
                if names.get(0):
                    return names[0]
            part = guess_metadata(spans, binary.shape[1], top)[3]
            if part:
                return part
        return ""

    def detect_profile(self, pages: Optional[list[PageImage]] = None) -> tuple[str, str]:
        """(style, quality) proposed from the first pages: a PDF from engraving software is
        "moderne / numérique"; a scan is rated good / average / poor from the noise, sharpness,
        contrast and resolution."""
        from .quality import classify, measure, pdf_page_is_digital
        pages = sorted(pages or self.pages, key=lambda p: p.index)
        votes = []
        for page in _music_pages(self, pages, limit=3):
            if len(votes) == 2 and votes[0] == votes[1]:
                break  # two pages agree: the third would not change the vote
            if page.source.lower().endswith(".pdf") and os.path.exists(page.source) and \
                    pdf_page_is_digital(page.source, page.source_page):
                votes.append("digital")
                continue
            ent = quick_page(self, page)
            g, b, ps = ent["g"], ent["binary"], ent["ps"]
            if ps.staves:
                mt = measure(g, b, ps.staves, ps.space)
                if page.source.lower().endswith(".pdf"):
                    from .quality import pdf_native_dpi
                    mt["native_dpi"] = pdf_native_dpi(page.source, page.source_page)
                votes.append(classify(mt))
        quality = max(set(votes), key=votes.count) if votes else "good"
        style = self.score.style or "modern"
        return style, quality

    def profile_key(self) -> str:
        from .quality import profile_key
        sc = self.score
        return profile_key(sc.kind or "part", sc.style or "modern", sc.quality or "good")

    def set_profile(self, style: str, quality: str) -> None:
        self.score.style, self.score.quality = style, quality
        self.modified = True

    def set_layout(self, kind: str, specs=None, staves: int = 0) -> None:
        self.score.kind = kind
        self.score.staves_per_system = int(staves) if kind == "part" else 0
        self.specs = list(specs) if specs else None
        if specs and self.score.parts and len(self.score.parts) == len(specs):
            from .layout import apply_specs, fix_concert_keys
            apply_specs(self.score, specs)
            if kind == "score":
                fix_concert_keys(self.score)
        self.modified = True

    def current_specs(self):
        if self.specs:
            return self.specs
        if self.score.kind == "score" and self.score.parts and any(p.instrument for p in self.score.parts):
            from .layout import specs_from_score
            return specs_from_score(self.score)
        return None

    def prepare_full_reread(self, pages) -> bool:
        """Full score re-read entirely (all its pages): the instrument list starts again from the
        one validated before the first reading (instruments window), instead of the parts of the
        previous reading. Parts created during reading (divided sections, instruments that
        appeared) — right or wrong — are recreated if the new reading finds them; when kept, a
        phantom part ("Contrebasse" in a string quartet) attracted staves and shifted all
        instruments. Returns True if the list was restored (score emptied: the re-read pages fill
        it)."""
        sc = self.score
        if sc.kind != "score" or not sc.parts:
            return False
        want = {id(p) for p in pages}
        cond = [p for p in self.pages if not self.is_part_page(p)]
        if not cond or any(id(p) not in want for p in cond):
            return False
        from .layout import PartSpec, is_extra_staff, specs_from_score
        specs = []
        for d in (getattr(sc, "layout_choices", None) or {}).get("specs", []) or []:
            try:
                specs.append(PartSpec(**{k: v for k, v in d.items() if k in PartSpec.__dataclass_fields__}))
            except TypeError:
                specs = []
                break
        if not specs:
            # no stored input: parts of the previous reading, without the divisi staves (recreated if needed)
            specs = [sp for sp in specs_from_score(sc) if not is_extra_staff(sp.name)]
        if not specs:
            return False
        old = [p.full_name() for p in sc.parts]
        if old == [sp.full_name() for sp in specs]:
            self.specs = specs
            return False
        self.specs = specs
        sc.parts = []
        sc.staff_groups = []
        self.modified = True
        return True

    def read_pages(self, pages: list[PageImage], progress: Optional[Callable[[int, int, str], None]] = None,
                   cancelled: Optional[Callable[[], bool]] = None) -> list[str]:
        """Reads the given pages and inserts the result into the score, at their place in the page
        order (re-read pages replace the old result)."""
        from .learning import use_profile
        from .omr.engine import assemble, read_gray_page
        from .omr.text import page_music_chars, page_text_spans
        if not self.score.quality:
            self.score.style, self.score.quality = self.detect_profile(pages)
        from .omr import staves as S
        S.FORCE_SINGLE[0] = bool(getattr(self, "single_line", False))
        try:
            with use_profile(self.profile_key()):
                return self._read_pages(pages, progress, cancelled, assemble, read_gray_page, page_music_chars,
                                        page_text_spans)
        finally:
            S.FORCE_SINGLE[0] = False
            from . import page_progress as PP
            PP.HOOK[0] = None
            PP.CANCEL[0] = None

    def _read_pages(self, pages, progress, cancelled, assemble, read_gray_page, page_music_chars,
                    page_text_spans) -> list[str]:
        reads, warnings, n_pages = self._read_only(pages, progress, cancelled, assemble, read_gray_page,
                                                   page_music_chars, page_text_spans)
        pages = [None] * n_pages
        return self._assemble_and_merge(reads, warnings, pages, progress, assemble)

    def _read_only(self, pages, progress, cancelled, assemble, read_gray_page, page_music_chars,
                   page_text_spans, early=None):
        """Reading of the pages, without touching the score. Returns (readings, remarks, number of
        pages read one by one)."""
        reads = []
        warnings: list[str] = []
        pages = sorted(pages, key=lambda p: p.index)
        # two-line percussion staves announced: their detection is enabled (the reading processes inherit the
        # environment)
        try:
            two = self.score.kind == "score" and any(getattr(sp, "lines", 0) == 2 for sp in self.current_specs())
        except Exception:  # noqa: BLE001
            two = False
        if two:
            os.environ["PS_TWOLINE"] = "1"
        else:
            os.environ.pop("PS_TWOLINE", None)
        try:
            from .crashlog import log as _log
            from . import accel
            _log(f"lecture de {len(pages)} page(s) ; réseaux sur : {accel.describe()}")
        except Exception:  # noqa: BLE001
            pass
        t_read = time.perf_counter()
        par = self._read_pages_parallel(pages, progress, cancelled, early=early)
        if par is not None:
            try:
                from .crashlog import log as _log
                _log(f"lecture parallèle de {len(pages)} page(s) : {time.perf_counter() - t_read:.1f} s au total")
            except Exception:  # noqa: BLE001
                pass
        if par is not None:
            reads, warnings = par
            pages = []  # already read
        for k, page in enumerate(pages):
            if cancelled and cancelled():
                break
            if progress:
                progress(k, len(pages), f"Lecture de la page {page.index + 1}…")
            gray = self.load_page_gray(page)
            spans = mchars = None
            if page.source.lower().endswith(".pdf") and os.path.exists(page.source) and not page.turns % 4:
                spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None)
                mchars = page_music_chars(page.source, page.source_page, page.dpi, page.crop or None)
            from . import perf
            from . import page_progress as PP
            t_page = time.perf_counter()
            perf.take()
            PP.HOOK[0] = getattr(self, "page_progress", None)
            PP.CANCEL[0] = cancelled
            PP.start(page.index)
            try:
                pr = read_gray_page(gray, page, text_spans=spans, music_chars=mchars)
            except PP.Cancelled:
                break
            except Exception as ex:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                warnings.append(f"Page {page.index + 1} : lecture impossible ({type(ex).__name__} : {ex}).")
                continue
            pr = self._calibrate_page(pr, gray, page, spans, mchars, read_gray_page, assemble, warnings,
                                      progress, k, len(pages))
            try:
                from .crashlog import log as _log
                dt_, ph_ = time.perf_counter() - t_page, perf.take()
                page.read_seconds = round(dt_, 1)
                page.read_phases = {k: round(float(v), 2) for k, v in ph_.items() if v >= 0.05}
                _log(f"lecture page {page.index + 1} : {perf.describe(dt_, ph_)}")
            except Exception:  # noqa: BLE001
                pass
            self._save_restored(pr)
            if pr.gray is not gray:
                save_png(self.page_image_path(page), pr.gray)  # straightened image
                self.drop_thumbnail(page)
            reads.append(pr)
            warnings += [f"Page {page.index + 1} : {w}" for w in pr.warnings]
        return reads, warnings, len(pages)

    # ------------------------------------------- several parts in sequence
    def is_parts(self) -> bool:
        """"Several parts in sequence" project: each group of pages is a part."""
        return (getattr(self.score, "project_type", "") or "") == "parts"

    def is_score_parts(self) -> bool:
        """"Full score + parts" project: the separate part pages correct the full score."""
        return (getattr(self.score, "project_type", "") or "") == "score_parts"

    def part_pages(self) -> list:
        """Pages of the separate parts of a "full score + parts" project."""
        if not self.is_score_parts():
            return []
        return [p for p in self.pages if getattr(p, "role", "") == "part"]

    def is_part_page(self, page) -> bool:
        return self.is_score_parts() and getattr(page, "role", "") == "part"

    def page_groups(self) -> list:
        """Page groups [(identifier, name, [pages])]: a group starts at each page marked "part
        start" (and at the first page). Full score + parts: the groups of the part pages only."""
        out = []
        pages = self.part_pages() if self.is_score_parts() else self.pages
        for p in sorted(pages, key=lambda q: q.index):
            if not out or getattr(p, "part_start", False):
                out.append((p.image_file, getattr(p, "part_name", "") or "", [p]))
            else:
                out[-1][2].append(p)
        return out

    def group_of_page(self) -> dict:
        """Page index → identifier of its group."""
        return {p.index: gid for gid, _n, pgs in self.page_groups() for p in pgs}

    def page_part_features(self, page) -> dict:
        """Clues of a part start on a page: position of the 1st staff (a title moves it down), indent
        of the 1st system, part name and title read at the top."""
        from statistics import median
        from .omr.image import prepare
        from .omr.staves import detect_staves
        from .omr.text import page_text_spans
        g = self.load_page_gray(page)
        g2, binary, angle = prepare(g, True)
        ps = detect_staves(binary)
        h, w = binary.shape[:2]
        f = {"staves": len(ps.staves), "top": 1.0, "indent": 0.0, "name": "", "title": "", "binary": None}
        if not ps.staves:
            return f
        st0 = ps.staves[0]
        sp = float(ps.space or 10.0)
        f["top"] = float(st0.top((st0.x0 + st0.x1) / 2)) / h
        others = [st.x0 for st in ps.staves[1:]]
        if others:
            f["indent"] = (st0.x0 - median(others)) / sp
        spans = []
        is_pdf = page.source.lower().endswith(".pdf") and os.path.exists(page.source)
        if is_pdf and not _geom(page):
            spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None)
        f["_spans"] = spans
        f["_gray"], f["_ps"], f["_w"] = g2, ps, w
        f["first_num"] = self._first_measure_number(spans, ps, w)
        top0 = float(st0.top((st0.x0 + st0.x1) / 2))
        f["_head"] = [s_.text for s_ in spans if s_.y1 <= top0 + 0.5 * sp]
        return f

    @staticmethod
    def _first_measure_number(spans, ps, w):
        """Measure number written at the start of the 1st system of the page (above the 1st staff,
        near its start): a page starting at measure 72 continues a part. None: no number read."""
        if not spans or ps is None or not ps.staves:
            return None
        st0 = ps.staves[0]
        sp = float(ps.space or 10.0)
        top = float(st0.top((st0.x0 + st0.x1) / 2))
        best = None
        for s_ in spans:
            t = (s_.text or "").strip()
            if not t.isdigit() or len(t) > 4:
                continue
            if not (top - 5 * sp <= s_.y1 <= top + 0.5 * sp):
                continue
            if s_.x0 > st0.x0 + 0.12 * (st0.x1 - st0.x0) or s_.x1 < st0.x0 - 6 * sp:
                continue
            if best is None or s_.x0 < best[0]:
                best = (s_.x0, int(t))
        return best[1] if best else None

    def _part_name_of(self, f) -> tuple:
        """(part name, title) read at the top of a page (text layer, otherwise OCR)."""
        from .omr.text import guess_metadata, instrument_names, ocr_spans
        ps = f.get("_ps")
        if ps is None or not ps.staves:
            return "", ""
        spans = f.get("_spans") or []
        if not spans:
            try:
                spans = ocr_spans(f["_gray"], ps.staves, top=True) or []
            except Exception:  # noqa: BLE001
                spans = []
        if not spans:
            return "", ""
        st0 = ps.staves[0]
        top = float(st0.top((st0.x0 + st0.x1) / 2))
        meta = guess_metadata(spans, f["_w"], top)
        name = meta[3] or ""
        if not name:
            # word at the top left ("FLUTE") or top right that names an instrument
            from . import dictionaries as dic
            for sp_ in sorted(spans, key=lambda t: t.y0):
                if sp_.y1 < top and (sp_.x1 < 0.4 * f["_w"] or sp_.x0 > 0.6 * f["_w"]) and sp_.text.strip() \
                        and dic.match_instrument(sp_.text.strip())[0] is not None:
                    name = sp_.text.strip()
                    break
        if not name:
            # name cut by the left edge of the scan ("ROMPETTE Sib 2 et 3")
            from . import dictionaries as dic
            name = next((n for n in (dic.with_first_letter(sp_.text.strip()) for sp_ in sorted(spans, key=lambda t: t.y0)
                                     if sp_.y1 < top and sp_.x0 <= 0.01 * f["_w"]) if n), "")
        if not name:
            try:
                name = instrument_names(spans, ps.staves).get(0, "") or ""
            except Exception:  # noqa: BLE001
                name = ""
        return name.strip(), (meta[0] or "").strip()

    def detect_part_starts(self, pages=None, progress=None, cancelled=None) -> list:
        """Several parts in sequence: pages where a part starts, with its name. A page starts a part
        if its 1st system is indented (first system of a piece), or if its 1st staff is clearly
        lower than on ordinary pages (title above); the name ("Clarinette en Si♭ 1") is read at
        the top left. Returns [(page, name)] (the first page is always included)."""
        from statistics import median
        pages = sorted(pages or self.pages, key=lambda p: p.index)
        feats = []
        for k, p in enumerate(pages):
            if cancelled and cancelled():
                return []
            if progress:
                progress(k, 2 * len(pages))
            try:
                feats.append(self.page_part_features(p))
            except Exception:  # noqa: BLE001
                feats.append({"staves": 0, "top": 1.0, "indent": 0.0})
        tops = [f["top"] for f in feats if f.get("staves")]
        base = median(tops) if tops else 0.1
        low = min(tops) if tops else 0.1
        out = []
        unsure = set()   # starts seen by a single clue
        prev_name = ""
        prev_src = None
        for k_, (p, f) in enumerate(zip(pages, feats)):
            if progress:
                progress(len(pages) + k_, 2 * len(pages))   # 2nd pass: names read at the top of the pages
            if cancelled and cancelled():
                return []
            if not f.get("staves"):
                continue   # title page, blank page: attached to the current part
            indent = f.get("indent", 0.0) >= 2.5
            lowered = f["top"] >= max(low + 0.07, 0.13) and f["top"] >= base + 0.03
            num = f.get("first_num")
            cont = num is not None and num >= 2
            name, _title = self._part_name_of(f) if not cont or not out else ("", "")
            from . import dictionaries as dic
            # (name of at least 3 letters: an "n" read by the OCR passed for "Castagnettes" and cut the violin
            # 1 part in two at the start of a movement)
            ins = dic.match_instrument(name)[0] if name and not _movement_marker(name) \
                and sum(ch.isalpha() for ch in name) >= 3 else None
            # instrument name at the top of the page, without a measure number on the 1st system: a part
            # starts (score not indented, like Sibelius parts)
            named = ins is not None and name != prev_name
            # new movement of the same part ("II.", "Menuetto", "Andante" in front of the indented 1st
            # system): not a new part
            movement = not named and (_movement_marker(name) or any(
                _movement_marker(t) for t in f.get("_head", [])) or (
                prev_src is not None and p.source == prev_src and not ins and self.is_score_parts()))
            start = not out or ((indent or lowered or named) and not cont and not movement)
            if start:
                if out and not named and not (indent and lowered):
                    unsure.add(id(p))
                out.append((p, name if not _movement_marker(name) else ""))
                prev_name = name
            prev_src = p.source
        for f in feats:
            for key in ("_gray", "_ps", "_spans", "_head"):
                f.pop(key, None)
        self._unsure_starts = unsure
        return out

    # what has to be confirmed on the pages of the parts
    WHY_START, WHY_INSTRUMENT = "Début de partie à vérifier", "Partie sans instrument"
    WHY_STAVES = "Nombre de portées par système différent de celui de la partie"

    def check_groups(self, unsure=None) -> None:
        """First page of each part: to confirm if its start is doubtful (unsure: ids of these pages, after a
        detection) or if its instrument is unknown."""
        from . import dictionaries as dic
        from .page_state import verified
        if not (self.is_parts() or self.is_score_parts()):
            return
        for _gid, name, pages in self.page_groups():
            p = pages[0]
            inst = getattr(p, "part_instrument", "") or (name and dic.match_instrument(name)[0])
            why = [w for w in p.confirm if w not in (self.WHY_START, self.WHY_INSTRUMENT)]
            if not verified(p):
                if id(p) in unsure if unsure is not None else self.WHY_START in p.confirm:
                    why.append(self.WHY_START)
                if not inst:
                    why.append(self.WHY_INSTRUMENT)
            if why != p.confirm:
                p.confirm = why
            for q in pages[1:]:
                if self.WHY_START in q.confirm or self.WHY_INSTRUMENT in q.confirm:
                    q.confirm = [w for w in q.confirm if w not in (self.WHY_START, self.WHY_INSTRUMENT)]

    def _check_group_staves(self, reads, expected: int) -> None:
        """Pages just read of a part: systems that do not have the staves of the part."""
        from collections import Counter
        sizes = {id(r): [len(s) for s in getattr(r.staves, "systems", None) or [] if s] for r in reads}
        n = expected or (Counter(k for v in sizes.values() for k in v).most_common(1) or [(0, 0)])[0][0]
        for r in reads:
            why = [w for w in r.page.confirm if w != self.WHY_STAVES]
            # (systems wrongly cut are grouped again: only what cannot be is reported)
            if n and any(k != n for k in sizes[id(r)]) and sum(sizes[id(r)]) % n:
                why.append(self.WHY_STAVES)
            r.page.confirm = why

    def set_part_starts(self, starts) -> None:
        """Part starts [(page, name)] (the other pages: continuation of the current part)."""
        names = {id(p): n for p, n in starts}
        pages = self.part_pages() if self.is_score_parts() else self.pages
        for p in pages:
            p.part_start = id(p) in names
            p.part_name = names.get(id(p), "") if p.part_start else ""
            if not p.part_start:
                p.part_instrument, p.part_staves = "", 0   # (chosen for a part that no longer starts here)
        if pages:
            first = min(pages, key=lambda q: q.index)
            first.part_start = True
        self.modified = True

    def groups_signature(self) -> list:
        """The parts as they are (starts, names, choices): kept after a detection, to know later whether they were
        corrected by hand."""
        return [[p.image_file, p.role, bool(p.part_start), p.part_name, p.part_instrument, int(p.part_staves or 0)]
                for p in sorted(self.pages, key=lambda q: q.index) if p.part_start or p.role]

    # ------------------------------------------------ editing page groups
    _GROUP_ATTRS = ("part_name", "part_instrument", "part_staves")

    def _move_group_start(self, old, new) -> None:
        """The start of a part moves from page old to page new (name, instrument…)."""
        if old is new:
            return
        vals = {a: getattr(old, a, None) for a in self._GROUP_ATTRS}
        old.part_start = False
        for a in self._GROUP_ATTRS:
            setattr(old, a, "" if a != "part_staves" else 0)
        new.part_start = True
        for a, v in vals.items():
            setattr(new, a, v)

    def set_group_size(self, k: int, n: int) -> list:
        """Part k has n pages (the boundary with the next part moves). Returns the pages that change
        part."""
        groups = self.page_groups()
        if not (0 <= k < len(groups) - 1):
            return []
        a, b = groups[k][2], groups[k + 1][2]
        both = a + b
        n = max(1, min(len(both) - 1, int(n)))
        if n == len(a):
            return []
        self._move_group_start(b[0], both[n])
        self.modified = True
        return both[min(n, len(a)):max(n, len(a))]

    def remove_group(self, k: int) -> list:
        """Deletes part k: its pages join the previous part (the next one for the first). Returns its
        pages."""
        groups = self.page_groups()
        if len(groups) < 2 or not (0 <= k < len(groups)):
            return []
        pages = groups[k][2]
        if k > 0:
            p = pages[0]
            p.part_start = False
            for a in self._GROUP_ATTRS:
                setattr(p, a, "" if a != "part_staves" else 0)
        else:
            self._move_group_start(groups[1][2][0], pages[0])
        self.modified = True
        return pages

    def insert_group(self, k: int, name: str = "") -> list:
        """New part between part k and the next (k = -1: at the start): it takes the last page of
        part k (or the first of the next one, moved)."""
        groups = self.page_groups()
        if not groups:
            return []
        if 0 <= k < len(groups) and len(groups[k][2]) >= 2:
            p = groups[k][2][-1]
            p.part_start, p.part_name = True, name
            p.part_instrument, p.part_staves = "", 0
            self.modified = True
            return [p]
        nxt = k + 1
        if 0 <= nxt < len(groups) and len(groups[nxt][2]) >= 2:
            g = groups[nxt][2]
            self._move_group_start(g[0], g[1])
            g[0].part_start, g[0].part_name = True, name
            self.modified = True
            return [g[0], g[1]]
        return []

    def set_conductor_size(self, n: int) -> list:
        """Full score + parts: the first n pages form the full score, the following ones the
        separate parts. Returns the pages that change role."""
        pages = sorted(self.pages, key=lambda p: p.index)
        n = max(1, min(len(pages) - 1, int(n)))
        changed = []
        for k, p in enumerate(pages):
            role = "" if k < n else "part"
            if (getattr(p, "role", "") or "") != role:
                p.role = role
                changed.append(p)
            if role == "":
                p.part_start = False
        if len(pages) > n and not pages[n].part_start:
            pages[n].part_start = True
        self.modified = True
        return changed

    def _assemble_parts(self, reads, warnings, assemble):
        """Several parts in sequence: each group of pages assembled like a separate part; the
        resulting parts carry the identifier of their group."""
        gof = self.group_of_page()
        by: dict = {}
        for r in reads:
            by.setdefault(gof.get(r.page.index, ""), []).append(r)
        out = Score(kind="part")
        out._groups = {}
        firsts = {gid: pgs[0] for gid, _n, pgs in self.page_groups()}
        for gid, rs in by.items():
            mine = [p for p in self.score.parts if getattr(p, "group", "") == gid]
            fp = firsts.get(gid)
            spp = int(getattr(fp, "part_staves", 0) or 0) or self.score.staves_per_system \
                or (len(mine) if mine and any(p.measures for p in mine) else 0)
            sub, w2 = assemble(sorted(rs, key=lambda r: r.page.index), defaults=False, kind="part", specs=None,
                               staves_per_system=spp)
            self._check_group_staves(rs, spp)
            apply_exclusions(sub, getattr(self, "exclude", set()))
            for p in sub.parts:
                p.group = gid
            if fp is not None:
                self._apply_group_instrument(sub.parts, fp)
            from .instrument_rules import apply_rules
            apply_rules(sub, getattr(self, "instrument_rules", None), getattr(self, "objects_override", None))
            warnings += w2
            out._groups[gid] = sub
            out.parts += sub.parts
            if not out.title and sub.title:
                out.title, out.subtitle, out.composer = sub.title, sub.subtitle, sub.composer
        out._specs_in = None
        return out

    @staticmethod
    def _is_pad(m) -> bool:
        return m.bbox is None and not m.directions and len(m.events) == 1 and m.events[0].measure_rest \
            and not m.time and m.key is None and m.clef is None

    def _merge_parts(self, new_score, page_indices) -> None:
        """Insertion of the read pages of a "parts in sequence" project: each group is inserted into
        its own parts (like a separate part), then all parts are padded with rests to the same
        length."""
        comp = self.score
        gof = self.group_of_page()
        for gid, sub_new in (getattr(new_score, "_groups", None) or {}).items():
            idx = [i for i in page_indices if gof.get(i) == gid]
            mine = [p for p in comp.parts if getattr(p, "group", "") == gid]
            from .parts_align import is_align_pad
            for p in mine:
                p.measures = [m for m in p.measures if not is_align_pad(m)]
                while p.measures and self._is_pad(p.measures[-1]):
                    p.measures.pop()
            sub = Score(title=comp.title, subtitle=comp.subtitle, composer=comp.composer, kind="part",
                        style=comp.style, quality=comp.quality)
            sub.parts = mine
            sub.pages = comp.pages
            sub.corrections = comp.corrections
            sub.staves_per_system = comp.staves_per_system
            sub.project_type = comp.project_type
            self.score = sub
            try:
                self._merge_read_one(sub_new, idx)
            finally:
                self.score = comp
            comp.corrections = sub.corrections
            if not comp.title and sub.title:
                comp.title, comp.subtitle, comp.composer = sub.title, sub.subtitle, sub.composer
            for p in sub.parts:
                p.group = gid
            ids = {id(p) for p in mine}
            others = [p for p in comp.parts if id(p) not in ids and getattr(p, "group", "") != gid]
            comp.parts = others + list(sub.parts)
        self.arrange_parts()

    def arrange_parts(self) -> None:
        """Parts in the order of the page groups, unique identifiers, group names, and the same
        number of measures everywhere (rests added at the end). Full score + parts: the read
        separate parts (the full score is not touched)."""
        if self.is_score_parts() and not getattr(self, "_in_aux", False):
            comp = self.score
            saved = comp.parts
            comp.parts = comp.aux_parts
            self._in_aux = True
            try:
                self.arrange_parts()
            finally:
                self._in_aux = False
                comp.aux_parts = comp.parts
                comp.parts = saved
                renumber(comp)
            return
        comp = self.score
        groups = self.page_groups()
        order = {gid: k for k, (gid, _n, _p) in enumerate(groups)}
        names = {gid: n for gid, n, _p in groups}
        pos = {id(p): k for k, p in enumerate(comp.parts)}
        comp.parts.sort(key=lambda p: (order.get(getattr(p, "group", ""), len(order)), pos[id(p)]))
        from .model import new_id
        seen = set()
        for p in comp.parts:
            if p.id in seen:
                p.id = new_id("P")
            seen.add(p.id)
        # group name: given to the part (a single staff) if it has no read name
        by_g: dict = {}
        for p in comp.parts:
            by_g.setdefault(getattr(p, "group", ""), []).append(p)
        from . import dictionaries as dic
        firsts = {gid: pgs[0] for gid, _n, pgs in groups}
        for gid, ps in by_g.items():
            fp = firsts.get(gid)
            if fp is not None and getattr(fp, "part_instrument", ""):
                self._apply_group_instrument(ps, fp)
                continue
            nm = names.get(gid, "")
            if not nm or len(ps) != 1:
                continue
            p = ps[0]
            ins = dic.match_instrument(nm)[0]
            if p.full_name() == nm and (ins is None or getattr(p, "instrument", "")):
                continue
            # (name in capitals: "TROMPETTE Sib 2 et 3"; an unusual key stays written: "TROMPETTE DO 1")
            caps = ins is not None and (nm.isupper() or re.match(r"[^\W\d_]{4,}", nm) and nm.split()[0].isupper()) \
                and (dic.match_instrument(nm)[1] or "") in ("", ins.get("key", "C"))
            p.name, p.number = self._group_label(nm, ins) if caps else (nm, "")
            if ins is not None:
                p.instrument = ins["name"]
                p.instrument_key = ins.get("key", "C") or "C"
                p.octave = int(ins.get("octave", 0) or 0)
                try:
                    p.transpose_chromatic, p.transpose_diatonic = dic.transposition_of(p.instrument_key, p.octave)
                except Exception:  # noqa: BLE001
                    pass
        self.pad_parts()

    # ------------------------------------------------ full score + parts
    def correct_with_parts(self, force: bool = False) -> list:
        """Full score + parts: the full-score measures not yet compared with the read parts are
        compared (parts_merge); force: all, even already compared (menu command). Returns the
        lines of the report (also kept in self.parts_report)."""
        sc = self.score
        if not self.is_score_parts() or not sc.parts or not sc.aux_parts:
            return []
        from . import parts_merge as PM
        # parts read since the last comparison (batch reading: a comparison made when a part only had its
        # first pages marked all full-score measures as compared, and the pages read afterwards were no longer
        # used)
        sig = [[p.name, PM._real_count(p)] for p in sc.aux_parts]
        if sig != list(sc.parts_checked_sig or []):
            force = True
        done = set() if force else set(sc.parts_checked or [])

        def eligible(m):
            return m.bbox is not None and (force or m.id not in done)
        if not any(eligible(m) for p in sc.parts for m in p.measures):
            return []
        qual = {}
        for p in self.part_pages():
            qual.setdefault(self.group_of_page().get(p.index), p.quality or "")

        def quality_of(part):
            q = qual.get(getattr(part, "group", ""), "")
            return q or ("digital" if any(self.page_digital(pg) for pg in self.part_pages()[:1]) else "")
        try:
            rep = PM.merge(sc, [p for p in sc.aux_parts if p.measures], quality_of=quality_of, eligible=eligible)
        except Exception as ex:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            return [f"Comparaison avec les parties impossible : {type(ex).__name__} : {ex}"]
        for ci, p in enumerate(sc.parts):
            if ci not in rep.matched:
                continue   # no part yet for this staff (read later)
            for m in p.measures:
                if eligible(m):
                    done.add(m.id)
        sc.parts_checked = sorted(done)
        sc.parts_checked_sig = sig
        if rep.touched:
            try:
                from .slurs import clean_slurs
                clean_slurs(sc)
            except Exception:  # noqa: BLE001
                pass
        self.modified = True
        self.parts_report = rep
        return ["Conducteur comparé aux parties : " + " ".join(rep.lines())] if rep.pairs else []

    def detect_score_parts(self, progress=None, cancelled=None) -> list:
        """Full score + parts in the same document: part pages (systems of one or two staves after
        the large full-score systems) marked "part"; then part starts on these pages. Returns
        [(page, name)] like detect_part_starts."""
        from .omr.image import prepare
        from .omr.staves import detect_staves
        pages = sorted(self.pages, key=lambda p: p.index)
        free = [p for p in pages if getattr(p, "role", "") != "part"]
        kinds = {}
        for k, p in enumerate(free):
            if cancelled and cancelled():
                return []
            if progress:
                progress(k, len(free))
            try:
                _g, binary, _a = prepare(self.load_page_gray(p), True)
                ps = detect_staves(binary)
                per = Counter(st.system for st in ps.staves)
                kinds[p.index] = max(per.values()) if per else 0
            except Exception:  # noqa: BLE001
                kinds[p.index] = 0
        # first "part" page (at most 2 staves per system) followed by as many part pages: everything after it
        # is a part (empty pages stay with their neighbour)
        big = [i for i, n in kinds.items() if n >= 3]
        if big:
            last_cond = max(big)
            for p in free:
                if p.index > last_cond and 0 < kinds.get(p.index, 0) <= 2:
                    p.role = "part"
                elif p.index > last_cond and kinds.get(p.index, 0) == 0 and any(
                        q.index < p.index and getattr(q, "role", "") == "part" for q in pages):
                    p.role = "part"
        self.modified = True
        return self.detect_part_starts(self.part_pages(), progress, cancelled) if self.part_pages() else []

    @staticmethod
    def _group_label(label: str, ins) -> tuple:
        """(name, number) of a part from the text at the top of its pages: "HAUTBOIS 1 et 2" → ("Hautbois", "1.2"),
        "FLUTE SOLO 1" → ("Flûte solo", "1")."""
        from . import dictionaries as dic
        base = dic.display_name(ins["name"])
        if re.search(r"\bsolo\b", label, re.I) and "solo" not in base.lower():
            base += " solo"
        return base, ".".join(str(n) for n in dic.match_instrument(label)[2])

    @staticmethod
    def _apply_group_instrument(parts, first_page) -> None:
        """Instrument chosen for a group of pages (Recognition mode): name, instrument and
        transposition of its parts (written pitches unchanged). Several staves (piano, harp):
        "portée 2", "portée 3" for the following ones."""
        ins_name = getattr(first_page, "part_instrument", "") or ""
        if not ins_name or not parts:
            return
        from . import dictionaries as dic
        ins = next((i for i in dic.load().get("instruments", []) if i.get("name") == ins_name), None)
        if ins is None:
            return
        label = (getattr(first_page, "part_name", "") or "").strip()
        if not label or dic.match_instrument(label)[0] is None:
            label = dic.display_name(ins["name"])
        found = dic.match_instrument(label)[0]
        if found is not None and found.get("name") == ins["name"]:
            base, num = Project._group_label(label, ins)
        else:
            m = re.search(r"\s(\d+(?:[.,]\d+)*)\s*$", label)
            num = m.group(1).replace(",", ".") if m else ""
            base = (label[:m.start()].strip() if m else label) or dic.display_name(ins["name"])
        for k, p in enumerate(parts):
            p.instrument = ins["name"]
            p.instrument_key = ins.get("key", "C") or "C"
            p.octave = int(ins.get("octave", 0) or 0)
            try:
                p.transpose_chromatic, p.transpose_diatonic = dic.transposition_of(p.instrument_key, p.octave)
            except Exception:  # noqa: BLE001
                pass
            p.name = base if k == 0 else f"{(base + ' ' + num).strip()} portée {k + 1}"
            p.number = num if k == 0 else ""

    def pad_parts(self) -> None:
        comp = self.score
        if len(comp.parts) < 2:
            return
        from .parts_align import align, is_align_pad
        for p in comp.parts:
            # alignment rests of a previous comparison: redone each time
            p.measures = [m for m in p.measures if not is_align_pad(m)]
            while p.measures and self._is_pad(p.measures[-1]):
                p.measures.pop()
        if self.is_parts() and not getattr(self, "_in_aux", False) and getattr(comp, "rebuild_conductor", False) \
                and not getattr(self, "_in_group", False):
            # rebuilt full score: parts realigned on their common markers (start of movement, of section:
            # indent, time signature, key signature, tempo, double barline)
            try:
                align(comp, comp.parts, [len(p.measures) for p in comp.parts])
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
        n = max(len(p.measures) for p in comp.parts)
        for p in comp.parts:
            while len(p.measures) < n:
                p.measures.append(Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)]))
        renumber(comp)

    def _assemble(self, reads, warnings, assemble):
        """Score of the read pages (not yet inserted)."""
        if self.is_parts():
            return self._assemble_parts(reads, warnings, assemble)
        if self.is_score_parts():
            # full score + parts: full-score pages assembled as usual, part pages separately ("auxiliary"
            # score, which corrects the full score)
            cond = [r for r in reads if not self.is_part_page(r.page)]
            prt = [r for r in reads if self.is_part_page(r.page)]
            out = self._assemble_one(cond, warnings, assemble) if cond else Score(kind=self.score.kind)
            out._aux = None
            if prt:
                saved = self.score.parts
                self.score.parts = self.score.aux_parts
                try:
                    out._aux = self._assemble_parts(prt, warnings, assemble)
                finally:
                    self.score.aux_parts = self.score.parts
                    self.score.parts = saved
            out._cond_pages = [r.page.index for r in cond]
            return out
        return self._assemble_one(reads, warnings, assemble)

    def _carry_from_score(self, first_page: int, specs):
        """Starting state of an assembly beginning at page first_page: the instruments of the last
        system of the preceding full-score page, as indexes into specs (None if unknown)."""
        sc = self.score
        if sc.kind != "score" or not sc.parts:
            return None
        cond = [p_.index for p_ in self.pages if not self.is_part_page(p_) and p_.index < first_page]
        if not cond:
            return None
        pg = max(cond)
        n = max(len(q.measures) for q in sc.parts)
        last = None
        for mi in range(n - 1, -1, -1):
            if any(mi < len(q.measures) and q.measures[mi].bbox is not None and q.measures[mi].bbox.page == pg
                   for q in sc.parts):
                last = mi
                break
        if last is None:
            return None
        vis = sorted((q.measures[last].staff_index, k) for k, q in enumerate(sc.parts)
                     if last < len(q.measures) and q.measures[last].bbox is not None
                     and q.measures[last].bbox.page == pg)
        # part k of the score ↔ spec: same name, same rank among the instruments of that name (two
        # "Trombone" parts: the 1st with the 1st)
        names = [sp.full_name() for sp in specs]
        pnames = [q.full_name() for q in sc.parts]
        out, seen_ = [], set()
        for si_, k in vis:
            if si_ in seen_:
                continue   # (staff shared by two instruments: the first one, as in a batch reading)
            seen_.add(si_)
            nm = pnames[k]
            rank = pnames[:k].count(nm)
            js = [j for j, n_ in enumerate(names) if n_ == nm]
            if pnames.count(nm) != len(js) or rank >= len(js):
                return None   # (instrument absent from the list, or ambiguous: no reference)
            j = js[rank]
            if j not in out:
                out.append(j)
        if not out:
            return None
        got = {"_align_prev": out}
        if vis:
            got["_time"] = tuple(sc.attributes_at(sc.parts[vis[0][1]], last)[2])   # time signature in force
        return got

    def _assemble_one(self, reads, warnings, assemble):
        gate = getattr(self, "_names_gate", None)
        if gate is not None and threading.current_thread() is not threading.main_thread():
            gate.wait()   # names of the other pages, still being analysed
        given = self.specs
        specs = self.current_specs() if self.score.kind == "score" else None
        spp = self.score.staves_per_system
        if not spp and self.score.kind != "score" and self.score.parts and any(p.measures for p in self.score.parts):
            # following pages of an already read part: as many staves per system
            spp = len(self.score.parts)
        t_asm = time.perf_counter()
        # batch reading: staff assignment resumed where the previous batch stopped (if this batch starts just
        # after the last assembled page)
        carry = None
        idxs = sorted(r.page.index for r in reads)
        prev = getattr(self, "_asm_carry", None)
        if prev is not None and idxs and specs is not None:
            cond = [p_.index for p_ in self.pages if not self.is_part_page(p_) and p_.index < idxs[0]]
            if cond and prev[0] == max(cond) and len(prev[2]) == len(specs):
                carry = prev[1]
        if carry is None and specs is not None and idxs:
            # page re-read alone (or a batch that does not follow the previous one): the staff assignment
            # of the last system of the preceding page, taken from the score. Without it, a page without
            # instrument names restarted without reference (trombones taken for divided double basses)
            carry = self._carry_from_score(idxs[0], specs)
        singers = self._use_names(reads) if specs is not None else ()
        new_score, w2 = assemble(reads, defaults=False, kind=self.score.kind, specs=specs, staves_per_system=spp,
                                 carry=carry, short_names=getattr(self, "short_names", ()), singers=singers)
        if specs is not None:
            self._confirm_names(reads)
        if specs is not None and idxs:
            st_ = getattr(new_score, "_carry", None)
            sp_ = getattr(new_score, "_specs", None) or specs
            if st_ is not None:
                self._asm_carry = (idxs[-1], st_, list(sp_))
        try:
            from .crashlog import log as _log
            _log(f"assemblage de {len(reads)} page(s) : {time.perf_counter() - t_asm:.1f} s")
        except Exception:  # noqa: BLE001
            pass
        if specs is not None and self.specs is given:   # (otherwise: list changed by the user meanwhile)
            self.specs = specs  # completed (labels, new parts)
        apply_exclusions(new_score, getattr(self, "exclude", set()))
        from .instrument_rules import apply_rules
        apply_rules(new_score, getattr(self, "instrument_rules", None), getattr(self, "objects_override", None))
        warnings += w2
        new_score._specs_in = specs
        return new_score

    def names_known(self) -> dict:
        """Names of instruments settled for this score (score_names): the answers of the user and, while the names of
        the pages are analysed, the suggestions left without an answer."""
        from . import score_names
        return {**(getattr(self, "names_suggested", None) or {}), **score_names.answers(self.score)}

    def _use_names(self, reads) -> set:
        """Names of the read pages after the answers. Returns the names of singers among them."""
        from . import score_names
        from .layout import role_key
        known, singers = self.names_known(), set()
        used = getattr(self, "_names_used", None) if self.score.parts else None
        # answers followed since the first page of this reading: those given later are applied at its end
        self._names_used = dict(known) if used is None else {k: c for k, c in used.items() if known.get(k) == c}
        for r in reads:
            read = r.__dict__.setdefault("_names_read", dict(r.instrument_names or {}))
            r.instrument_names, sung = score_names.apply_names(read, known)
            singers |= {role_key(r.instrument_names[i]) for i in sung}
        return singers

    def _confirm_names(self, reads) -> None:
        """Doubtful names without an answer: their staves are to be checked."""
        from . import score_names
        doubt, known = getattr(self, "names_doubtful", None) or (), score_names.answers(self.score)
        if not doubt:
            return
        for r in reads:
            for k, sy in enumerate(r.staves.systems):
                for i in sy:
                    lb = (r.__dict__.get("_names_read") or {}).get(i)
                    if lb and score_names.answer_for(lb, known) is None \
                            and (score_names.key_of(lb) in doubt or score_names.exact_key(lb) in doubt):
                        why = score_names.to_check(lb, k)
                        if why not in r.page.confirm:
                            r.page.confirm = list(r.page.confirm) + [why]

    def _merge_read(self, new_score, page_indices) -> None:
        """Insertion of the read pages into the score (interface thread)."""
        self._merge_read_core(new_score, page_indices)
        from .shared_staves import restore
        restore(self.score, page_indices)   # instruments grouped on one staff by the user: grouped again
        try:
            self._after_merge()
        except Exception:  # noqa: BLE001 — never blocking
            import traceback
            traceback.print_exc()

    def _french_part_names(self) -> None:
        """Projects of an earlier version: parts named by the English identifier of their instrument when they came
        from the list shown before the reading ("Oboe 1" next to "Cor"). Every place that finds a part by its name
        follows: remembered instruments, instruments set by hand on the systems of the pages."""
        from . import dictionaries as dic
        sc = self.score
        had = {p.full_name() for p in sc.parts}
        new = {}
        for p in sc.parts:
            full = p.full_name()
            fr = dic.french_part_name(full, p.instrument)
            if p.instrument and fr != full and fr not in had:   # (both names in the score: two parts, left as they are)
                new[full] = fr
        if not new:
            return

        def follow(o):
            if isinstance(o, str):
                plus = "+" if o.startswith("+") else ""
                return plus + new[o[len(plus):]] if o[len(plus):] in new else o
            if isinstance(o, dict):
                return {k: follow(v) for k, v in o.items()}
            return type(o)(follow(v) for v in o) if isinstance(o, (list, tuple)) else o

        for p in sc.parts:
            if p.full_name() in new:
                p.name = dic.french_part_name(p.name, p.instrument)
        for d in (sc.layout_choices or {}).get("specs") or []:
            if f"{d.get('name', '')} {d.get('number', '')}".strip() in new:
                d["name"] = dic.french_part_name(d["name"], d.get("instrument", ""))
        for page in sc.pages:
            for attr in ("forced_systems", "grouped_systems"):
                if getattr(page, attr, None):
                    setattr(page, attr, follow(getattr(page, attr)))

    def _after_merge(self) -> None:
        """Whole score, after each insertion of read pages: voice parts named by their character, keys of
        the instruments read in front of the staves ("2 Cors en mi b", "en sol")."""
        sc = self.score
        from .system_align import share_breaks
        share_breaks(sc)   # (an instrument without a staff on a system had no break there)
        from .layout import _is_role, _voice_entries, role_label
        from . import dictionaries as _dic
        # character names read in front of the staves of each voice part (first page where it is named): kept
        # in its labels, so that the following pages find the part by that name or its abbreviation
        voices = _voice_entries()
        seen_pages = {pg.index: pg for pg in sc.pages}
        for pi, p in enumerate(sc.parts):
            ins = voices.get(p.instrument or _dic.name_id(p.name))
            if ins is None:
                continue
            got = []
            for m in p.measures:
                b = m.bbox
                if b is None or not (m.new_system or m.new_page) and got:
                    continue
                pg = seen_pages.get(b.page)
                sts = getattr(pg, "staves", None) or []
                lab = sts[m.staff_index].label if 0 <= m.staff_index < len(sts) else ""
                lab = " ".join((lab or "").split())
                if lab and _is_role(lab, ins) and lab not in got:
                    got.append(lab)
            if got:
                new = [x for x in got if x not in (p.labels or [])]
                if new:
                    p.labels = list(p.labels or []) + new
                    sp = (self.specs or [None] * (pi + 1))[pi] if self.specs and len(self.specs) == len(sc.parts) \
                            else None
                    if sp is not None:
                        sp.labels = list(sp.labels or []) + [x for x in new if x not in sp.labels]
                if not (p.display_label or "").strip():
                    p.display_label = got[0]
                    self.modified = True
        for p in sc.parts:
            if not (p.display_label or "").strip():
                rl = role_label(p)
                if rl:
                    p.display_label = rl
                    self.modified = True
        if sc.kind == "score":
            self._share_time_changes()
        if sc.kind == "score":
            from types import SimpleNamespace as _NS
            from .omr.engine import _tones_from_labels
            pages = [_NS(page=_NS(index=pg.index),
                         instrument_names={k: st.label for k, st in enumerate(getattr(pg, "staves", None) or [])
                                           if getattr(st, "label", "")})
                     for pg in sc.pages]
            _tones_from_labels(sc, pages)

    def _share_time_changes(self) -> int:
        """Full score: a time signature change applies to all the parts, also those absent from the system
        where it is written (rests added): otherwise they keep the old time signature and all their following
        measures are marked wrong. Returns the number of measures completed."""
        sc = self.score
        parts = [p for p in sc.parts if p.measures]
        if len(parts) < 2:
            return 0
        n = max(len(p.measures) for p in parts)
        cur = {id(p): None for p in parts}
        done = 0
        for mi in range(n):
            ts = [p.measures[mi].time for p in parts if mi < len(p.measures) and p.measures[mi].time]
            if ts:
                best = max(set(ts), key=ts.count)
                for p in parts:
                    if mi < len(p.measures) and not p.measures[mi].time and cur[id(p)] != best:
                        p.measures[mi].time = best
                        done += 1
            for p in parts:
                if mi < len(p.measures) and p.measures[mi].time:
                    cur[id(p)] = p.measures[mi].time
        if done:
            self.modified = True
        return done

    def _merge_read_core(self, new_score, page_indices) -> None:
        if hasattr(new_score, "_aux"):
            cond = list(getattr(new_score, "_cond_pages", []) or [])
            if cond:
                self._merge_read_one(new_score, cond)
            aux = new_score._aux
            if aux is not None:
                idx = [i for i in page_indices if i not in set(cond)]
                comp = self.score
                saved = comp.parts
                comp.parts = comp.aux_parts
                self._in_aux = True
                try:
                    self._merge_parts(aux, idx)
                finally:
                    self._in_aux = False
                    comp.aux_parts = comp.parts
                    comp.parts = saved
                    renumber(comp)
            return
        if getattr(new_score, "_groups", None) is not None:
            self._merge_parts(new_score, page_indices)
            return
        self._merge_read_one(new_score, page_indices)

    def _merge_read_one(self, new_score, page_indices) -> None:
        specs = getattr(new_score, "_specs_in", None)
        self._merge(new_score, page_indices)
        try:
            from .measure_rules import drop_flag_heads, share_voice_rests
            drop_flag_heads(self.score, set(page_indices))
            share_voice_rests(self.score, set(page_indices))  # before the HOMR check
        except Exception:  # noqa: BLE001
            pass
        added = getattr(new_score, "_specs", None)
        if specs is not None and added is not None and len(added) > len(specs):
            self.specs = self._specs_matching_parts(added)
            had = {s.full_name() for s in specs}
            self.confirm_named([s.full_name() for s in added if s.full_name() not in had], page_indices)

    def confirm_named(self, names, but=()) -> None:
        """New instruments: the read pages (other than but) where the name of one of them is printed are to be
        confirmed. Nothing is read again."""
        from . import dictionaries as dic
        from .layout import role_key
        keys = {role_key(n): n for n in names if role_key(n)}

        def ins_of(txt):
            ins = dic.match_instrument(txt)[0] if txt else None
            return ins["name"] if ins is not None else None
        others = {ins_of(p.name) for p in self.score.parts if p.full_name() not in names}
        kinds = {k: n for k, n in ((ins_of(n), n) for n in names) if k and k not in others}
        for p in self.pages:
            if p.index in but or not p.read or self.is_part_page(p):
                continue
            hit = next((n for n in (keys.get(role_key(lb)) or kinds.get(ins_of(lb)) for lb in
                                    (getattr(st, "label", "") or "" for st in p.staves)) if n), None)
            why = f"Nouvel instrument : {hit}"
            if hit and why not in p.confirm:
                p.confirm = list(p.confirm) + [why]

    def _after_reread_rules(self, page_indices) -> None:
        self.score.__dict__.pop("_homr_removed", None)
        self.realign_systems(page_indices)
        try:
            self._after_reread_rules_inner(page_indices)
        finally:
            self._strip_objects_again(page_indices)

    def _strip_objects_again(self, page_indices) -> None:
        """Objects recognised per instrument (Recognition ▸ Objects recognised per instrument):
        applied again to the read pages once HOMR's check and the rules are done. They were only
        applied at the assembly: a measure re-read by HOMR, or a rule (tremolos read on held notes),
        brought back a tremolo on a voice."""
        try:
            from .instrument_rules import Rules, entry_for_part, is_voice, strip_objects
            from .model import Part
            rules = getattr(self, "instrument_rules", None) or Rules()
            override = getattr(self, "objects_override", None)
            pages_ = set(page_indices or [])
            sc = self.score
            for part in sc.parts:
                entry = entry_for_part(part)
                if override is not None and len(sc.parts) == 1:
                    allowed = set(override)
                else:
                    allowed = rules.allowed(entry)
                idx = [i for i, m in enumerate(part.measures) if m.bbox is not None and m.bbox.page in pages_]
                if idx:
                    def _exp(k, _p=part, _idx=idx):
                        try:
                            return sc.expected_quarters(_p, _idx[k])
                        except Exception:  # noqa: BLE001
                            return None
                    strip_objects(Part(name=part.name, measures=[part.measures[i] for i in idx]),
                                  allowed, voice=is_voice(entry), expected=_exp)
        except Exception:  # noqa: BLE001 — never blocking
            import traceback
            traceback.print_exc()

    def _after_reread_rules_inner(self, page_indices) -> None:
        try:
            from .omr import homr_reader as _HRP
            pure = _HRP.pure_for(self.score)
        except Exception:  # noqa: BLE001
            pure = False
        # eighths without any beam read (neither by PartiScan nor by HOMR): grouped by beat
        try:
            from .omr.homr_reader import beam_graces, give_beams
            pages_ = set(page_indices)
            for part in self.score.parts:
                for mi, m in enumerate(part.measures):
                    if m.bbox is None or m.bbox.page not in pages_ or not m.events:
                        continue
                    if not any(e.beam_group for e in m.events if not e.grace):
                        give_beams(self.score, part, mi, [], m.events)
                    beam_graces(m)
        except Exception:  # noqa: BLE001
            pass
        if pure:
            # "HOMR seul": HOMR's reading as it is, without PartiScan's rules (only the beams grouped), except
            # for the measures of rests: HOMR writes a whole rest (4 beats) even in 6/8 or 2/4, which becomes a
            # whole-measure rest
            try:
                for part in self.score.parts:
                    for m in part.measures:
                        evs = [e for e in m.events if not e.grace]
                        if len(evs) == 1 and evs[0].is_rest and evs[0].duration_type == "whole" and \
                                not evs[0].dots and not evs[0].tuplet and m.bbox is not None and \
                                m.bbox.page in set(page_indices):
                            evs[0].measure_rest = True   # a lone whole rest: the whole measure, whatever the time
                from .measure_rules import merge_rest_measures
                merge_rest_measures(self.score, set(page_indices))
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            from .measure_rules import drop_measure_rests, merge_rest_measures, split_sequential_voices
            split_sequential_voices(self.score, set(page_indices))
            drop_measure_rests(self.score, set(page_indices))
            merge_rest_measures(self.score, set(page_indices))
            from .measure_rules import sustained_tremolos
            sustained_tremolos(self.score, set(page_indices))
            from .measure_rules import fix_bass_clefs
            fix_bass_clefs(self.score, set(page_indices))
            from .measure_rules import drop_lone_graces
            drop_lone_graces(self.score, set(page_indices))
        except Exception:  # noqa: BLE001
            pass
        # slurs of the re-read measures (HOMR): same rules (8 measures at most, stop before a rest of a
        # quarter or more)
        try:
            from .slurs import clean_slurs
            clean_slurs(self.score)
        except Exception:  # noqa: BLE001
            pass
        try:
            from .conductor_rules import DISABLED, common_beams
            if "beams" not in DISABLED and not os.environ.get("PS_NOCOMMONBEAMS"):
                common_beams(self.score)
        except Exception:  # noqa: BLE001
            pass
        try:
            from .conductor_rules import after_reread
            pages_ = set(page_indices)
            sc = self.score
            only = {mi for p in sc.parts for mi, m in enumerate(p.measures)
                    if m.bbox is not None and m.bbox.page in pages_}
            for pi, mi0 in sorted(after_reread(sc, only)):
                part = sc.parts[pi]
                respell_measures(sc, part, range(mi0, len(part.measures)))
        except Exception:  # noqa: BLE001
            pass
        # time signatures: the measures re-read by HOMR tell better whether a change was misread
        try:
            self._recheck_time_changes()
        except Exception:  # noqa: BLE001
            pass

    def _recheck_time_changes(self) -> list:
        """Time signature changes contradicted by the measures (engine.validate_time_changes):
        removed, and the rhythm of the measures concerned taken again with the old time
        signature."""
        sc = self.score
        if not sc.parts or self.is_parts() or getattr(self, "_in_aux", False):
            return []
        from .omr.engine import validate_time_changes, _fix_rhythm
        removed = validate_time_changes(sc)
        if not removed:
            return []
        n_ = max(len(p.measures) for p in sc.parts)
        nxt = sorted({i for p in sc.parts for i, m in enumerate(p.measures) if i > 0 and m.time})
        for ci in removed:
            end = next((j for j in nxt if j > ci), n_)
            for part in sc.parts:
                for mi in range(ci, min(end, len(part.measures))):
                    try:
                        _fix_rhythm(sc, part, mi)
                        respell_measure(sc, part, mi)
                    except Exception:  # noqa: BLE001
                        pass
        self.modified = True
        return removed

    # ------------------------------------------------ background reading
    def read_batch(self, pages, progress=None, cancelled=None, early=None):
        """Reading of a batch of pages outside the interface thread: reading and assembly, without
        touching the project's score. Returns (batch score or None, pages, remarks). Then:
        merge_batch (interface), homr_batch (outside the interface), apply_homr (interface)."""
        from .learning import use_profile
        from .omr.engine import assemble, read_gray_page
        from .omr.text import page_music_chars, page_text_spans
        if not self.score.quality:
            self.score.style, self.score.quality = self.detect_profile(pages)
        from .omr import staves as S
        S.FORCE_SINGLE[0] = bool(getattr(self, "single_line", False))
        try:
            with use_profile(self.profile_key()):
                early_ = None
                if early is not None:
                    # early = (index, function(score, [index], remarks)): this page is assembled and delivered
                    # as soon as it is read, the others continue
                    i0, fn0 = early

                    def got(pr0, w0, i0=i0, fn0=fn0):
                        sc0 = self._assemble([pr0], w0, assemble)
                        fn0(sc0, [i0], w0)
                    early_ = (i0, got)
                reads, warnings, _n = self._read_only(sorted(pages, key=lambda p: p.index), progress, cancelled,
                                                      assemble, read_gray_page, page_music_chars, page_text_spans,
                                                      early=early_)
                if not reads or (cancelled and cancelled()):
                    return None, [], warnings
                new_score = self._assemble(reads, warnings, assemble)
        finally:
            S.FORCE_SINGLE[0] = False
            from . import page_progress as PP
            PP.HOOK[0] = None
            PP.CANCEL[0] = None
        idx = [r.page.index for r in reads]
        return new_score, idx, warnings

    def merge_batch(self, new_score, page_indices) -> None:
        """Inserts a batch read by read_batch (interface thread)."""
        self._merge_read(new_score, page_indices)
        self.modified = True

    def homr_batch(self, page_indices, progress=None, proxy=None):
        """Re-read of the wrong measures (HOMR) of the inserted pages, on a copy of the score
        (outside the interface thread: the user keeps correcting the other pages). Returns
        (re-read copy or None, remarks). proxy: copy already made (homr_prepare), to re-read
        during the reading of the next batch."""
        warnings = []
        from .page_progress import Cancelled
        try:
            from .omr import homr_reader
            only = homr_reader.ONLY[0] and homr_reader.available(force=True)
            if not only and not homr_reader.available():
                return None, warnings
            if proxy is None:
                proxy = self.homr_prepare()
            self._homr_aux(proxy, page_indices, only, warnings, progress)
            if only:
                # "HOMR only" experiment: all staves read by HOMR (like the blocking reading; the background
                # reading ignored it)
                st = homr_reader.reread_bad_measures(proxy, list(page_indices), progress, everything=True)
                warnings.append(homr_reader.only_summary(st))
                return proxy.score, warnings
            st = homr_reader.reread_bad_measures(proxy, list(page_indices), progress)
            if st["remplacees"] or st["alterations"]:
                warnings.append(f"Vérification : {st['remplacees']} mesure(s) fausse(s) corrigée(s) sur "
                                f"{st['mesures_fausses']} ; {st['alterations']} altération(s) corrigée(s).")
            return proxy.score, warnings
        except Cancelled:
            return None, warnings   # reading stopped
        except Exception as ex:  # noqa: BLE001
            warnings.append(f"Vérification des mesures fausses impossible : {type(ex).__name__}")
            return None, warnings

    def _homr_aux(self, proxy, page_indices, only, warnings, progress=None) -> None:
        """Full score + parts: the part pages are also checked by HOMR (on the copy). Before, only
        the full score was: in "HOMR only" mode, the full score was read by HOMR and the parts by
        the PartiScan engine alone, much less accurate (nearly one measure in three with a wrong
        rhythm on the parts of a test quartet); they could therefore correct almost nothing. The
        re-read parts are stored on the copy (_aux_checked)."""
        if not self.is_score_parts():
            return
        aux = list(getattr(proxy.score, "aux_parts", None) or [])
        part_pages = [i for i in page_indices if 0 <= i < len(self.pages) and self.is_part_page(self.pages[i])]
        if not aux or not part_pages:
            return
        import copy as _copy
        from .omr import homr_reader
        sub = _copy.copy(proxy)
        sub.score = _copy.copy(proxy.score)
        sub.score.parts = aux
        sub.score.kind = "part"
        sub.score._no_pure = True   # parts of a full score + parts project: not "HOMR seul"
        try:
            # (progress: only page by page, the full-score pages have their own)
            pp = getattr(progress, "per_page", None)
            prog = None
            if pp is not None:
                def prog(*_a):
                    return None
                prog.per_page = pp
            st = homr_reader.reread_bad_measures(sub, part_pages, prog, everything=bool(only))
            proxy.score._aux_checked = aux
            if st.get("remplacees") or st.get("alterations"):
                warnings.append(f"Parties : {st['remplacees']} mesure(s) relue(s) par HOMR.")
        except Exception as ex:  # noqa: BLE001
            warnings.append(f"Vérification des parties impossible : {type(ex).__name__}")

    def homr_prepare(self):
        """Copy of the project and its score for the HOMR re-read (taken just after the insertion of
        a batch, before the next batch modifies the score)."""
        import copy as _copy
        proxy = _copy.copy(self)
        for k in range(20):
            try:
                proxy.score = _copy.deepcopy(self.score)
                break
            except RuntimeError:
                # "dictionary changed size during iteration": the display noted something on a measure during the
                # copy (made by the reading thread); copied again
                if k == 19:
                    raise
                time.sleep(0.05)
        return proxy

    def apply_homr(self, checked, page_indices, merge_parts: bool = True) -> None:
        """Takes into the score the re-read measures of the given pages (same measure identifier),
        then the full-score rules (interface thread)."""
        if checked is not None:
            pages_ = set(page_indices)
            by_id = {m.id: m for p in checked.parts for m in p.measures
                     if m.bbox is not None and m.bbox.page in pages_}
            for p in self.score.parts:
                for mi, m in enumerate(p.measures):
                    n = by_id.get(m.id)
                    if n is not None and m.bbox is not None and m.bbox.page in pages_:
                        p.measures[mi] = n
            # measures added by HOMR (barline missed by PartiScan): inserted after the one they follow
            # (only those of the re-read pages, and never twice: the copy of a later batch also holds the
            # measures added on the earlier pages, which are already in the score; before 0.51.77 they were
            # inserted again at each batch, shifting the staves against each other)
            added = False
            pairs, late = self._checked_parts(checked)
            for cp, part in pairs:
                dst = part.measures
                have = {x.id for x in dst}
                for n in cp.measures:
                    after = getattr(n, "_homr_after", None)
                    if not after or n.id in have or n.bbox is None or n.bbox.page not in pages_:
                        continue
                    j = next((i for i, x in enumerate(dst) if x.id == after), None)
                    if j is not None:
                        dst.insert(j + 1, n)
                        have.add(n.id)
                        added = True
                for x in dst:
                    if "_homr_after" in x.__dict__:
                        del x.__dict__["_homr_after"]
            # empty alignment measures dropped by HOMR's cut (the staves of the system have the same count)
            dropped = checked.__dict__.pop("_homr_dropped", None)
            if dropped:
                for p in self.score.parts:
                    keep = [x for x in p.measures if not (x.id in dropped and x.bbox is None and not x.events)]
                    if len(keep) != len(p.measures):
                        p.measures[:] = keep
                        added = True
            # measures HOMR did not find ("HOMR seul": fewer measures than PartiScan on a line): removed
            removed = checked.__dict__.pop("_homr_removed", None)
            if removed:
                for p in self.score.parts:
                    keep = [x for x in p.measures if not (x.id in removed and x.bbox is not None
                                                          and x.bbox.page in pages_)]
                    if len(keep) != len(p.measures):
                        p.measures[:] = keep
                        added = True
            if added:
                self._follow_columns(late)
                from .model import renumber
                renumber(self.score)
            aux_ck = getattr(checked, "_aux_checked", None)
            if aux_ck:
                # parts re-read by HOMR (full score + parts): same principle
                by_id = {m.id: m for p in aux_ck for m in p.measures
                         if m.bbox is not None and m.bbox.page in pages_}
                for p in getattr(self.score, "aux_parts", None) or []:
                    for mi, m in enumerate(p.measures):
                        n = by_id.get(m.id)
                        if n is not None and m.bbox is not None and m.bbox.page in pages_:
                            p.measures[mi] = n
        self._after_reread_rules(page_indices)
        if merge_parts:
            self.correct_with_parts()
        self.modified = True

    def _checked_parts(self, checked) -> tuple:
        """([(checked part, part of the score)], late): the parts are matched by their identifier (instrument added
        while the pages were being checked). late: (reference part, its measures before, parts absent from the copy)."""
        parts = self.score.parts
        by_id = {p.id: p for p in parts}
        pairs = [(cp, by_id[cp.id]) for cp in checked.parts if cp.id in by_id]
        if not pairs:
            return list(zip(checked.parts, parts)), None
        known = {id(p) for _cp, p in pairs}
        others = [p for p in parts if id(p) not in known]
        ref = pairs[0][1]
        return pairs, (ref, [m.id for m in ref.measures], others) if others else None

    @staticmethod
    def _follow_columns(late) -> None:
        """Instruments added while the pages were being checked: the measures added or removed by the check are added
        to them (rests) or removed."""
        if late is None:
            return
        import copy as _copy
        from .editing_staves import SHARED_FIELDS
        ref, before, others = late
        rank = {i: k for k, i in enumerate(before)}
        for p in others:
            if len(p.measures) != len(before):
                continue
            new = []
            for m in ref.measures:
                if m.id in rank:
                    new.append(p.measures[rank[m.id]])
                    continue
                x = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                for f in SHARED_FIELDS:
                    setattr(x, f, _copy.deepcopy(getattr(m, f)))
                new.append(x)
            p.measures[:] = new

    def _assemble_and_merge(self, reads, warnings, pages, progress, assemble) -> list[str]:
        if not reads:
            return warnings
        if progress:
            progress(len(pages), len(pages), "Assemblage de la partition…")
        new_score = self._assemble(reads, warnings, assemble)
        # instrument appearing during the score: it joins the list of parts, at its place, so that the
        # following re-reads recognise it and store it there
        self._merge_read(new_score, [r.page.index for r in reads])
        # second reading of the wrong measures by the HOMR staff reader
        try:
            from .omr import homr_reader
            if homr_reader.ONLY[0] and homr_reader.available(force=True):
                # experiment: the whole score read by HOMR (to compare)
                st = homr_reader.reread_bad_measures(self, [r.page.index for r in reads], progress,
                                                     everything=True)
                warnings.append(homr_reader.only_summary(st))
            elif homr_reader.available():
                st = homr_reader.reread_bad_measures(self, [r.page.index for r in reads], progress)
                if st["remplacees"] or st["alterations"]:
                    warnings.append(f"Vérification : {st['remplacees']} mesure(s) fausse(s) corrigée(s) sur "
                                    f"{st['mesures_fausses']} ; {st['alterations']} altération(s) corrigée(s).")
        except Exception as ex:  # noqa: BLE001 — optional re-read
            warnings.append(f"Vérification des mesures fausses impossible : {type(ex).__name__}")
        # full-score rules re-applied to the read measures (the re-read replaced them)
        self._after_reread_rules([r.page.index for r in reads])
        w3 = self.correct_with_parts()
        if w3:
            warnings += w3
        self.modified = True
        return warnings

    def _read_pages_parallel(self, pages, progress, cancelled, early=None):
        """Reading of the pages in several processes (documents of 2 pages or more). Returns
        (readings, remarks) or None for the usual sequential reading."""
        from . import calibration as C  # noqa: F401 — loaded before the worker processes start
        from . import parallel_read as PR
        if os.environ.get("PS_NOPARALLEL") or len(pages) < PR.MIN_PAGES:
            return None
        workers = PR.n_workers(len(pages))
        if workers < 2:
            return None
        from .learning import active_profile
        cfg = PR.settings_snapshot(active_profile(), getattr(self, "single_line", False))
        # rendering of pages not yet rendered: in the reading processes
        from . import calibration as C_
        kind = self.score.kind
        ctx = {"specs": self.current_specs() if kind == "score" else None, "kind": kind,
               "spp": self.score.staves_per_system, "calib": bool(C_.ENABLED[0])}
        tasks = [(page, self.page_image_path(page, render=False), ctx) for page in pages]
        if progress:
            progress(0, len(pages), f"Lecture de {len(pages)} pages ({workers} en parallèle)…")
        on_result = None
        if early is not None:
            idx0, fn0 = early
            by_index = {p.index: p for p in pages}

            def on_result(i, entry):
                if i != idx0:
                    return
                w0 = []
                pr0 = self._finish_parallel_page(by_index[i], entry, w0, len(pages), workers, progress, cancelled)
                if pr0 is not None:
                    fn0(pr0, w0)
        try:
            out = PR.read_parallel(tasks, cfg, workers, progress, cancelled,
                                   getattr(self, "page_progress", None), on_result=on_result)
            if not getattr(self, "_keep_pool", False):
                PR.shutdown_pool()   # reading in one go: processes released
        except Exception as ex:  # noqa: BLE001 — on failure: sequential reading
            try:
                from .crashlog import log as _log
                _log(f"lecture parallèle impossible ({type(ex).__name__} : {ex}) : lecture page par page")
            except Exception:  # noqa: BLE001
                pass
            return None
        reads, warnings = [], []
        for page in pages:
            if page.index not in out or (early is not None and page.index == early[0]):
                continue  # cancelled, or already delivered separately
            pr = self._finish_parallel_page(page, out[page.index], warnings, len(pages), workers, progress,
                                            cancelled, k=len(reads))
            if pr is not None:
                reads.append(pr)
        return reads, warnings

    def _finish_parallel_page(self, page, entry, warnings, n_pages, workers, progress, cancelled, k=0):
        """Page read in a process: information taken back, possible calibration."""
        from . import calibration as C
        from .crashlog import log as _log
        pr, log, err = entry
        if err or pr is None:
            warnings.append(f"Page {page.index + 1} : lecture impossible ({err}).")
            return None
        # the page read in the other process carries the updated information
        for k_, v in vars(pr.page).items():
            setattr(page, k_, v)
        pr.page = page
        self.drop_thumbnail(page)  # straightened image
        if not page.restored and os.path.exists(self.restored_path(page)):
            os.remove(self.restored_path(page))
        if log:
            _log(log + f" [{n_pages} pages, {workers} processus]")
        if not getattr(pr, "_checked_here", False) and not (cancelled and cancelled()) \
                and (C.ENABLED[0] or self._range_problem(pr)):
            # automatic calibration (inconsistent pages) and out-of-range notes: the page is re-read here
            try:
                from .omr.engine import assemble, read_gray_page
                from .omr.text import page_music_chars, page_text_spans
                gray = self.load_page_gray(page)
                spans = mchars = None
                if page.source.lower().endswith(".pdf") and os.path.exists(page.source) and not page.turns % 4:
                    spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None)
                    mchars = page_music_chars(page.source, page.source_page, page.dpi, page.crop or None)
                pr = self._calibrate_page(pr, gray, page, spans, mchars, read_gray_page, assemble,
                                          warnings, progress, k, n_pages)
            except Exception:  # noqa: BLE001
                pass
        warnings += [f"Page {page.index + 1} : {w}" for w in pr.warnings]
        return pr

    def _range_problem(self, pr) -> bool:
        """Does the read page have notes outside the instrument's range?"""
        import copy
        from .omr.engine import assemble
        try:
            r2 = copy.copy(pr)
            r2.results = copy.deepcopy(pr.results)
            r2.page = copy.deepcopy(pr.page)
            specs = self.current_specs() if self.score.kind == "score" else None
            sc, _ = assemble([r2], defaults=True, kind=self.score.kind, specs=specs,
                             staves_per_system=self.score.staves_per_system)
        except Exception:  # noqa: BLE001
            return False
        return getattr(sc, "_range_seen", 0) > 0

    def _calibrate_page(self, pr, gray, page, spans, mchars, read_gray_page, assemble, warnings,
                        progress=None, k=0, n=1):
        """Automatic calibration: re-read of an inconsistent page with other settings."""
        from . import calibration as C
        specs = self.current_specs() if self.score.kind == "score" else None

        def judge(r):
            import copy
            try:
                # assembly modifies the read events: judged on a copy
                r2 = copy.copy(r)
                r2.results = copy.deepcopy(r.results)
                r2.page = copy.deepcopy(r.page)
                sc, _ = assemble([r2], defaults=True, kind=self.score.kind, specs=specs,
                                 staves_per_system=self.score.staves_per_system)
            except Exception:  # noqa: BLE001
                return 0, 0, 0
            return C.incoherence(sc) + (getattr(sc, "_range_seen", 0),)

        # (staves and systems corrected by hand, systems not read again: placed on this image, they would fall
        # elsewhere on a page rendered at another resolution, and the staves added would be lost)
        by_hand = any(getattr(page, k, None) for k in ("manual_staves", "removed_staves", "manual_systems",
                                                       "skip_systems"))
        is_pdf = page.source.lower().endswith(".pdf") and os.path.exists(page.source) and not by_hand \
            and not page.turns % 4

        def reread(v):
            import copy
            if progress:
                progress(k, n, f"Page {page.index + 1} : relecture avec d'autres réglages…")
            pg = copy.deepcopy(page)
            g, sp, mc = gray, spans, mchars
            if "dpi" in v and is_pdf:
                from .omr.text import page_music_chars, page_text_spans
                pg.dpi = v["dpi"]
                g = render_pdf_page(page.source, page.source_page, pg.dpi)
                if page.crop:  # split or cropped page
                    from .omr.image import crop_fraction
                    g = crop_fraction(g, page.crop)
                sp = page_text_spans(page.source, page.source_page, pg.dpi, page.crop or None)
                mc = page_music_chars(page.source, page.source_page, pg.dpi, page.crop or None)
            r = read_gray_page(g, pg, text_spans=sp, music_chars=mc)
            r._calib_gray = g
            return r
        try:
            best, msg, v = C.calibrate(pr, reread, judge, is_pdf, page.dpi or READ_DPI)
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            return pr
        if msg:
            warnings.append(f"Page {page.index + 1} : {msg}.")
            # the page keeps the retained reading (resolution, staff geometry)
            for attr, val in vars(best.page).items():
                setattr(page, attr, val)
            best.page = page
            if "dpi" in v:
                save_png(self.page_image_path(page), best.gray if best.gray is not None else best._calib_gray)
        return best

    def remove_page_measures(self, page_index: int) -> int:
        """Removes the measures coming from a page; returns the position where they were."""
        # measure columns of the page (based on all parts: a part absent from this page only has empty
        # measures there, without a frame, aligned with the others)
        parts = self.score.parts
        if self.is_parts() and any(getattr(p, "group", "") for p in parts):
            # parts in sequence: only the parts of the page's group have measures on it
            gid = self.group_of_page().get(page_index)
            parts = [p for p in parts if getattr(p, "group", "") == gid] or parts
        cols = {i for p in parts for i, m in enumerate(p.measures)
                if m.bbox is not None and m.bbox.page == page_index}
        for p in parts:
            p.measures = [m for i, m in enumerate(p.measures) if i not in cols]
        return min(cols) if cols else -1

    def _insert_position(self, page_index: int) -> int:
        """Measure index where to insert the result of a page (page order)."""
        if not self.score.parts:
            return 0
        parts = self.score.parts
        n = max(len(p.measures) for p in parts)
        for i in range(n):
            pg = next((p.measures[i].bbox.page for p in parts
                       if i < len(p.measures) and p.measures[i].bbox is not None), None)
            if pg is not None and pg > page_index:
                return i
        return n

    def _specs_matching_parts(self, specs):
        """List of parts (PartSpec) in the order of the score's parts."""
        from .layout import PartSpec
        pool: dict = {}
        for sp in specs:
            pool.setdefault(sp.full_name(), []).append(sp)
        out = []
        for p in self.score.parts:
            lst = pool.get(p.full_name())
            if lst:
                out.append(lst.pop(0))
            else:
                out.append(PartSpec(name=p.name, number=p.number, instrument=p.instrument,
                                    instrument_key=p.instrument_key or "C", octave=p.octave, labels=list(p.labels)))
        return out

    def _align_parts_by_name(self, new: Score) -> bool:
        """Full score: each part of the new reading is stored with the part of the same name in the
        score; a new part (instrument that appeared, divisi staff) is inserted under the part
        preceding it in the new reading; a part absent from the new reading receives rest
        measures there. Background readings, done in batches, do not always create their parts
        in the same order: alignment by index gave the content of one instrument to another."""
        import copy as _copy
        sc = self.score
        if sc.kind != "score" or not sc.parts or not new.parts:
            return False
        free: dict = {}
        for j, p in enumerate(sc.parts):
            free.setdefault(p.full_name(), []).append(j)
        match = []
        for p in new.parts:
            lst = free.get(p.full_name())
            match.append(lst.pop(0) if lst else None)
        if all(j is None for j in match) or len(sc.parts[0].measures) == 0:
            return False
        from .model import new_id
        last = -1
        for k in range(len(match)):
            j = match[k]   # (the list shifts at each insertion)
            if j is not None:
                last = j
                continue
            src = new.parts[k]
            at = last + 1
            part = Part(id=new_id("P"), name=src.name, number=src.number, measures=[])
            for rm in sc.parts[0].measures:
                m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                for f in ("number", "time", "barline_right", "repeat_start", "repeat_end", "new_system",
                          "new_page", "ending", "ending_end"):
                    setattr(m, f, _copy.deepcopy(getattr(rm, f)))
                part.measures.append(m)
            sc.parts.insert(at, part)
            match = [(x + 1 if (x is not None and x >= at) else x) for x in match]
            match[k] = at
            last = at
        aligned: list = [None] * len(sc.parts)
        for k, j in enumerate(match):
            aligned[j] = new.parts[k]
        for j, p in enumerate(aligned):
            if p is None:
                aligned[j] = Part(id=sc.parts[j].id, name=sc.parts[j].name, number=sc.parts[j].number,
                                  measures=[])
                aligned[j]._absent = True
        new.parts[:] = aligned
        return True

    def _insert_new_parts(self, new: Score) -> None:
        """Re-read that reveals an instrument absent from the score: the existing parts are found by
        their name in the new reading and the new part is inserted at the same place (otherwise
        alignment by index would shift all the parts below)."""
        sc = self.score
        if not sc.parts or len(new.parts) <= len(sc.parts):
            return
        free: dict = {}
        for j, p in enumerate(sc.parts):
            free.setdefault(p.full_name(), []).append(j)
        match = []
        for p in new.parts:
            lst = free.get(p.full_name())
            match.append(lst.pop(0) if lst else None)
        got = [j for j in match if j is not None]
        if len(got) != len(sc.parts) or got != sorted(got):
            return  # modified names or different order: alignment by index (unchanged)
        from .model import new_id
        n = len(sc.parts[0].measures)
        order = []
        for k, j in enumerate(match):
            if j is not None:
                order.append(sc.parts[j])
            else:
                src = new.parts[k]
                order.append(Part(id=new_id("P"), name=src.name, number=src.number,
                                  measures=[Measure() for _ in range(n)]))
        sc.parts[:] = order

    def _merge(self, new: Score, page_indices: list[int]) -> None:
        sc = self.score
        if new.kind and not sc.kind:
            sc.kind = new.kind
        sc.corrections = [c for c in sc.corrections if c.get("page") not in page_indices]
        if not sc.title and new.title:
            sc.title, sc.subtitle, sc.composer = new.title, new.subtitle, new.composer
        for pi in page_indices:
            self.remove_page_measures(pi)
        if not self._align_parts_by_name(new):
            self._insert_new_parts(new)
        # parts: aligned by index
        while len(sc.parts) < len(new.parts):
            k = len(sc.parts)
            n = len(sc.parts[0].measures) if sc.parts else 0
            src = new.parts[k]
            sc.parts.append(Part(id=f"P{k + 1}", name=src.name, measures=[Measure() for _ in range(n)]))
        for k, part in enumerate(sc.parts):
            if k < len(new.parts) and new.parts[k].instrument:
                src = new.parts[k]
                for attr in ("name", "number", "instrument", "instrument_key", "octave", "transpose_chromatic",
                             "transpose_diatonic", "labels", "staff_lines"):
                    if attr == "labels" and part.id in getattr(self, "_by_hand", ()):
                        continue   # (staves given to this instrument by the user during the reading)
                    setattr(part, attr, getattr(src, attr))
                part.no_key = part.no_key or src.no_key   # (found on these pages: true of the whole piece)
        for k, part in enumerate(sc.parts):
            if k < len(new.parts):
                part.staff_lines = getattr(new.parts[k], "staff_lines", 5)
        for k, part in enumerate(sc.parts):
            if part.name.startswith("Portée") and k < len(new.parts) and not new.parts[k].name.startswith("Portée"):
                part.name = new.parts[k].name
        # staff groups: those of the first reading (or modified by the user)
        if not getattr(sc, "staff_groups", None) and getattr(new, "staff_groups", None):
            nidx = {p.id: k for k, p in enumerate(new.parts)}
            from .model import StaffGroup
            for g in new.staff_groups:
                a, b = nidx.get(g.first), nidx.get(g.last)
                if a is not None and b is not None and b < len(sc.parts):
                    sc.staff_groups.append(StaffGroup(first=sc.parts[a].id, last=sc.parts[b].id,
                                                      symbol=g.symbol, barline=g.barline, name=g.name))
        # page-by-page insertion at the right place
        groups: dict[int, list[int]] = {}
        if new.parts:
            # page of each measure column: that of the first part having a read measure there (a part may only
            # have an empty padding measure)
            last_pg = page_indices[0]
            for mi in range(max(len(p.measures) for p in new.parts)):
                pg = next((p.measures[mi].bbox.page for p in new.parts
                           if mi < len(p.measures) and p.measures[mi].bbox is not None), last_pg)
                last_pg = pg
                groups.setdefault(pg, []).append(mi)
        for pi in sorted(groups):
            idxs = groups[pi]
            at = self._insert_position(pi)
            for k, part in enumerate(sc.parts):
                src_part = new.parts[k] if k < len(new.parts) else None
                if src_part is not None and not src_part.measures and getattr(src_part, "_absent", False):
                    # part absent from these pages (staff not printed): measure rests, as the reading gives
                    # to the instruments of the score absent from a system; empty measures were reported as
                    # rhythm errors on a staff that is not even shown on the page
                    ms = [Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                          for _ in idxs]
                else:
                    ms = [src_part.measures[i] if src_part and i < len(src_part.measures) else Measure()
                          for i in idxs]
                part.measures[at:at] = ms
        for part in sc.parts:
            if part.no_key:
                for mi, m in enumerate(part.measures):
                    m.key = 0 if mi == 0 else None
        if len(sc.parts) == 1:
            # measure split between the last staff of one page and the first of the next
            from .omr.engine import _join_split_measures
            _join_split_measures(sc, sc.parts[0])
        self.fix_time_changes()
        self._normalize_attributes()
        try:
            # clef missed in the score: the notes keep their written place (placing the clef corrects them)
            self.align_pitches_to_written(set(page_indices) if page_indices else None)
        except Exception:  # noqa: BLE001
            pass

    def fix_time_changes(self) -> list:
        """Removes the time signature changes contradicted by the music (see
        engine.validate_time_changes) and takes again the rhythm of the measures concerned.
        Returns the numbers of the measures where a time signature was removed."""
        sc = self.score
        if (self.is_parts() or getattr(self, "_in_aux", False)) and not getattr(self, "_in_group", False) \
                and len({getattr(p, "group", "") for p in sc.parts}) > 1:
            # several parts in sequence: each part has its own measures (barlines, time signatures, rhythm);
            # the rules are judged part by part, not by comparing measures of the same rank in different parts
            nums = []
            comp = sc
            order = list(dict.fromkeys(getattr(p, "group", "") for p in comp.parts))
            self._in_group = True
            try:
                for gid in order:
                    sub = Score(title=comp.title, kind="part", style=comp.style, quality=comp.quality)
                    sub.parts = [p for p in comp.parts if getattr(p, "group", "") == gid]
                    sub.pages = comp.pages
                    sub.project_type = comp.project_type
                    self.score = sub
                    nums += self.fix_time_changes()
            finally:
                self.score = comp
                self._in_group = False
            renumber(comp)
            return nums
        from .omr.engine import validate_time_changes, validate_key_changes, _fix_rhythm, unify_instrument_keys
        nums = []
        keys_ = unify_instrument_keys(sc) + validate_key_changes(sc)
        if keys_:
            self.modified = True
            nums += sorted({sc.parts[pi].measures[mi].number for pi, mi in keys_})
            first = {}
            for pi, mi in keys_:
                first[pi] = min(first.get(pi, mi), mi)
            for pi, mi0 in first.items():
                part = sc.parts[pi]
                respell_measures(sc, part, range(mi0, len(part.measures)))
        from .slurs import clean_slurs
        if clean_slurs(sc):
            self.modified = True
        from .conductor_rules import unify_barlines
        if unify_barlines(sc):
            self.modified = True
        from .measure_rules import (drop_measure_rests, merge_rest_measures, share_voice_rests,
                                    split_sequential_voices)
        if split_sequential_voices(sc):
            self.modified = True
        if share_voice_rests(sc):
            self.modified = True
        from .measure_rules import drop_flag_heads
        if drop_flag_heads(sc):
            self.modified = True
        if drop_measure_rests(sc):
            self.modified = True
        if merge_rest_measures(sc):
            self.modified = True
        from .measure_rules import sustained_tremolos
        if sustained_tremolos(sc):
            self.modified = True
        from .measure_rules import fix_bass_clefs
        if fix_bass_clefs(sc):
            self.modified = True
        from .measure_rules import drop_lone_voice_rests, pair_tremolos
        if pair_tremolos(sc):
            self.modified = True
        if drop_lone_voice_rests(sc):
            self.modified = True
        from .measure_rules import fix_tremolo_pairs
        if fix_tremolo_pairs(sc):
            self.modified = True
        from .measure_rules import dedupe_measure_rests
        if dedupe_measure_rests(sc):
            self.modified = True
        from .measure_rules import drop_lone_graces
        if drop_lone_graces(sc):
            self.modified = True
        try:
            from .omr.homr_reader import repair_beams
            if repair_beams(sc):
                self.modified = True
        except Exception:  # noqa: BLE001
            pass
        removed = validate_time_changes(sc)
        if removed:
            nums += [sc.parts[0].measures[ci].number for ci in removed if ci < len(sc.parts[0].measures)]
            self.modified = True
            # measures re-read with the wrong time signature: rhythm taken again with the right one
            n_ = max(len(p.measures) for p in sc.parts)
            nxt = sorted({i for p in sc.parts for i, m in enumerate(p.measures) if i > 0 and m.time})
            for ci in removed:
                end = next((j for j in nxt if j > ci), n_)
                for part in sc.parts:
                    for mi in range(ci, min(end, len(part.measures))):
                        try:
                            _fix_rhythm(sc, part, mi)
                        except Exception:  # noqa: BLE001
                            pass
        return nums

    def note_staff_position(self, m, e, n):
        """Written place of a note on the original: steps above the bottom line of its staff (None:
        unknown)."""
        b = n.bbox or e.bbox
        if b is None or m.bbox is None or not (0 <= b.page < len(self.pages)):
            return None
        sts = self.pages[b.page].staves or []
        if not (0 <= m.staff_index < len(sts)):
            return None
        lines = sts[m.staff_index].lines
        if len(lines) != 5:
            return None
        half = (lines[-1] - lines[0]) / 8
        if half <= 0:
            return None
        return round((lines[-1] - (b.y + b.h / 2)) / half)

    @attributes_once
    def align_pitches_to_written(self, pages=None) -> list:
        """Clef missed in the score but seen by the reader (pitches computed with it): the notes are
        brought back to their written place under the clef of the score, so that placing the missing
        clef afterwards gives the right pitches. Only when the notes of a passage (measure, up to a
        change of clef) are all shifted by the gap between two clefs. Returns the numbers of the
        measures realigned."""
        from fractions import Fraction
        from collections import Counter
        from .model import Clef, Pitch, infer_accidentals, respell_measure
        clefs = [Clef("G", 2), Clef("F", 4), Clef("C", 3), Clef("C", 4), Clef("C", 1), Clef("F", 3)]
        # (octaves excluded: notes under an 8va line)
        gaps = {g for g in (a.bottom_line_diatonic() - b.bottom_line_diatonic() for a in clefs for b in clefs)
                if g % 7}
        sc = self.score
        done = []
        for part in sc.parts:
            for mi, m in enumerate(part.measures):
                if m.bbox is None or (pages is not None and m.bbox.page not in pages) or not m.events:
                    continue
                cur = sc.attributes_at(part, mi)[0]
                if cur.sign not in "GFC":
                    continue
                at, starts = {}, []
                for e in m.events:
                    t = at.get(e.voice, Fraction(0))
                    starts.append((t, e))
                    at[e.voice] = t + (e.quarters() or 0)
                # passages of the measure, cut by the changes of clef in the middle
                cuts = sorted({t for t, e in starts if getattr(e, "clef", None) is not None})
                segs = []
                for k in range(len(cuts) + 1):
                    lo = cuts[k - 1] if k else None
                    hi = cuts[k] if k < len(cuts) else None
                    evs = [e for t, e in starts if (lo is None or t >= lo) and (hi is None or t < hi)]
                    c = cur if lo is None else next(e.clef for t, e in starts if t == lo and e.clef is not None)
                    segs.append((c, evs))
                changed = False
                for c, evs in segs:
                    if c.sign not in "GFC":
                        continue
                    d = Counter()
                    for e in evs:
                        for n in e.notes:
                            pos = self.note_staff_position(m, e, n)
                            if pos is not None:
                                d[n.pitch.diatonic() - (c.bottom_line_diatonic() + pos)] += 1
                    if not d:
                        continue
                    gap, cnt = d.most_common(1)[0]
                    tot = sum(d.values())
                    if gap not in gaps or cnt < 2 or cnt < 0.75 * tot or d.get(0, 0) > 0:
                        continue
                    if not changed:
                        infer_accidentals(sc, part, mi)   # the accidentals read stay on their notes
                    for e in evs:
                        for n in e.notes:
                            n.pitch = Pitch.from_diatonic(n.pitch.diatonic() - gap, n.pitch.alter)
                    changed = True
                if changed:
                    respell_measure(sc, part, mi)
                    done.append(m.number)
        return done

    def realign_systems(self, page_indices=None) -> int:
        """Guard (full score): the parts are realigned on the systems of the pages when some
        measure columns mix measures of different systems (a re-cut system whose measure count
        changed only in the parts present on it shifted the other parts), or when a staff is
        shifted inside a system of these pages (None: of all the pages). Returns the number of
        misaligned columns found."""
        try:
            from . import system_align
            n = system_align.realign(self.score, list(self.pages), page_indices)
            system_align.share_breaks(self.score)
        except Exception:  # noqa: BLE001 — never blocking
            import traceback
            traceback.print_exc()
            return 0
        if n:
            self.modified = True
            try:
                from .crashlog import log as _log
                _log(f"parties réalignées sur les systèmes ({n} colonne(s) de mesures décalée(s))")
            except Exception:  # noqa: BLE001
                pass
        return n

    def _normalize_attributes(self) -> None:
        """Removes repetitions of clef/key signature/time signature identical to the current state
        and guarantees their presence in the first measure."""
        from .model import Clef
        for pi, part in enumerate(self.score.parts):
            clef, key, time = None, None, None
            for mi, m in enumerate(part.measures):
                if mi == 0:
                    m.clef = m.clef or Clef()
                    m.key = 0 if m.key is None else m.key
                    m.time = m.time or (4, 4)
                    if m.new_page:
                        m.new_page = False
                else:
                    if m.clef is not None and m.clef == clef:
                        m.clef = None
                    if m.key is not None and m.key == key:
                        m.key = None
                    if m.time is not None and (m.time == time or getattr(m, "_time_deduced", False) and time
                                               and time[0] and m.time[0] * time[1] == time[0] * m.time[1]):
                        # (deduced from the durations on a page read without the one before: a 3/4 that lasts as long
                        # as the 6/8 in force is that 6/8)
                        m.time = None
                cur_clef = m.clef or clef
                if cur_clef is not None and cur_clef.sign == "percussion":
                    # unpitched percussion: no key signature (that of the piece, read on the staff or taken
                    # from another part, gave B flats to the toms), no accidental
                    if m.key not in (None, 0):
                        m.key = 0 if (mi == 0 or (key or 0) != 0) else None
                    for e in m.events:
                        for n_ in e.notes:
                            if n_.pitch.alter:
                                n_.pitch = type(n_.pitch)(n_.pitch.step, n_.pitch.octave, 0)
                            n_.accidental = None
                clef = m.clef or clef
                for e in m.events:
                    # clef change in the middle of the measure: in force for the following measures (a system
                    # that starts again in the previous clef keeps its clef)
                    if getattr(e, "clef", None) is not None:
                        clef = e.clef
                key = m.key if m.key is not None else key
                time = m.time or time
            respell_measures(self.score, part, range(len(part.measures)))
        renumber(self.score)

    # ------------------------------------------------------------ sauvegarde
    def save(self, path: str, progress=None) -> None:
        """progress(i, n): progress (pages written)."""
        tmp = path + ".tmp"
        pages = self.score.pages + self.score.set_aside
        n = len(pages) + 1
        # working folder emptied during the session (temporary folder cleaned): the images are taken again from
        # the saved project, otherwise the save would write a project without its pages
        for p in pages:
            for nm in (p.image_file, "restored_" + p.image_file, getattr(p, "orig_file", "") or "",
                       "thumb_" + p.image_file):
                if nm and not os.path.exists(os.path.join(self.workdir, nm)):
                    self._recover_file(nm)
        lost = [p.index + 1 for p in self.score.pages
                if getattr(p, "read", False) and not os.path.exists(self.page_image_path(p, render=False))]
        if lost:
            raise OSError(f"Images introuvables pour {len(lost)} page(s) (p. {', '.join(map(str, lost[:8]))}"
                          f"{'…' if len(lost) > 8 else ''}) : le dossier de travail a été vidé. Enregistrement "
                          "annulé pour ne pas écraser le projet ; fermez et rouvrez-le.")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            if progress:
                progress(0, n)
            for k, p in enumerate(pages):
                if progress:
                    progress(k + 1, n)
                fp = self.page_image_path(p)
                if os.path.exists(fp):
                    z.write(fp, "pages/" + p.image_file, compress_type=zipfile.ZIP_STORED)
                rp = self.restored_path(p)
                if os.path.exists(rp):
                    z.write(rp, "pages/" + os.path.basename(rp), compress_type=zipfile.ZIP_STORED)
                op = self.orig_path(p)
                if op and os.path.exists(op):
                    z.write(op, "pages/" + p.orig_file, compress_type=zipfile.ZIP_STORED)
                # thumbnail (page list): opening does not have to redo it
                tp = os.path.join(self.workdir, "thumb_" + p.image_file)
                if os.path.exists(tp):
                    z.write(tp, "pages/thumb_" + p.image_file, compress_type=zipfile.ZIP_STORED)
            # after the pages: those never displayed are rendered just above, at a resolution of their own
            z.writestr("score.json", json.dumps(self.score, ensure_ascii=False, default=_json_plain))
            z.writestr("format.txt", "PartiScan 1")
        os.replace(tmp, path)
        self.path = path
        self.modified = False

    @staticmethod
    def open(path: str, progress=None) -> "Project":
        """progress(i, n): progress (pages extracted)."""
        pr = Project()
        with zipfile.ZipFile(path) as z:
            data = json.loads(z.read("score.json").decode("utf-8"))
            names = [n for n in z.namelist() if n.startswith("pages/") and not n.endswith("/")]
            for k, name in enumerate(names):
                if progress:
                    progress(k, len(names))
                target = os.path.join(pr.workdir, os.path.basename(name))
                with z.open(name) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        pr.score = Score.from_dict(data)
        pr.path = path
        pr._true_resolutions()
        drop_doubled_marks(pr.score)
        try:
            pr._french_part_names()
            pr._after_merge()   # (projects read by an earlier version: character names, keys read)
        except Exception:  # noqa: BLE001
            pass
        pr.modified = False
        return pr

    def _true_resolutions(self) -> None:
        """Projects saved by an earlier version before some PDF pages were displayed: their images were rendered larger
        than what was written down, and the names of the PDF then fell in front of other staves."""
        for p in self.score.pages + self.score.set_aside:
            if not p.source.lower().endswith(".pdf") or not p.width or not p.dpi:
                continue
            try:
                with open(os.path.join(self.workdir, p.image_file), "rb") as f_:
                    head = f_.read(24)
            except OSError:
                continue
            if head[:8] != b"\x89PNG\r\n\x1a\n" or len(head) < 24:
                continue
            w, h = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
            f = w / p.width
            if abs(f - 1) > 0.02 and p.height and abs(h / p.height - f) < 0.02 * f:
                p.dpi, p.width, p.height = int(round(p.dpi * f)), w, h

    def close(self) -> None:
        shutil.rmtree(self.workdir, ignore_errors=True)


RECOGNITION_OBJECTS = [("slurs", "Liaisons de phrasé"), ("dynamics", "Nuances et soufflets"),
                       ("texts", "Textes (techniques, textes libres)"), ("tempos", "Tempos"),
                       ("trills", "Trilles"), ("tremolos", "Trémolos"), ("graces", "Petites notes"),
                       ("lyrics", "Paroles"), ("heads", "Têtes en croix et en losange"), ("gliss", "Glissandos"),
                       ("breaths", "Respirations (,) et césures (//)")]


def drop_doubled_marks(score) -> int:
    """Markings read twice on the same letters by an earlier version (text written twice at the same place in the
    PDF): one is kept. Those printed at two places, or without a place on the page (added by hand), stay."""
    n = 0
    for part in score.parts:
        for m in part.measures:
            seen, keep = set(), []
            for d in m.directions:
                b = d.bbox
                if b is not None and d.kind in ("tempo", "text", "technique", "dyntext", "dynamic"):
                    k = (d.kind, d.value, d.placement, d.event_id, d.voice, b.page, b.x, b.y, b.w, b.h)
                    if k in seen:
                        n += 1
                        continue
                    seen.add(k)
                keep.append(d)
            if len(keep) < len(m.directions):
                m.directions = keep
    return n


def apply_exclusions(score, exclude) -> None:
    """Removes from the recognised score the categories excluded in the preferences
    (Preferences ▸ Recognition)."""
    if not exclude:
        return
    kinds = set()
    if "dynamics" in exclude:
        kinds |= {"dynamic", "wedge", "dyntext"}
    if "texts" in exclude:
        kinds |= {"text", "technique"}
    if "tempos" in exclude:
        kinds |= {"tempo"}
    for part in score.parts:
        for m in part.measures:
            if kinds:
                m.directions = [d for d in m.directions if d.kind not in kinds]
            if "graces" in exclude:
                m.events = [e for e in m.events if not e.grace]
            for e in m.events:
                if "lyrics" in exclude:
                    e.lyrics = []
                if "heads" in exclude:
                    e.notehead = ""
                if "gliss" in exclude:
                    e.gliss_start = e.gliss_stop = 0
                if "slurs" in exclude:
                    e.slur_start = e.slur_stop = 0
                if "trills" in exclude:
                    e.trill = e.short_trill = False
                if "tremolos" in exclude:
                    e.tremolo = 0
                if "breaths" in exclude:
                    e.breath = e.caesura = False
