"""Recognition of performance markings:
- dynamics (ppp … fff, fp, sfz…), dynamic words (cresc., dim.…);
- hairpins (crescendo / diminuendo);
- tempos, playing techniques, free texts ("Solo", "Tutti");
- fermatas.

Sources:
- digital PDFs: text layer (text fonts and SMuFL music fonts or old Opus/Maestro-type
  fonts), highly reliable;
- image (scans): hairpins by geometry, dynamics and fermatas by a dedicated classifier
  ("expressions_model.npz" model).

Recognition is limited to the terms of the dictionaries (see dictionaries.py)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from .. import dictionaries as dic
from ..model import Direction
from ..params import P

# SMuFL: dynamic letters and compound dynamics
SMUFL_DYN_LETTERS = {0xE520: "p", 0xE521: "m", 0xE522: "f", 0xE523: "r", 0xE524: "s", 0xE525: "z", 0xE526: "n"}
SMUFL_DYN_COMBOS = {
    0xE527: "pppppp", 0xE528: "ppppp", 0xE529: "pppp", 0xE52A: "ppp", 0xE52B: "pp", 0xE52C: "mp", 0xE52D: "mf",
    0xE52E: "pf", 0xE52F: "ff", 0xE530: "fff", 0xE531: "ffff", 0xE532: "fffff", 0xE533: "ffffff", 0xE534: "fp",
    0xE535: "fz", 0xE536: "sf", 0xE537: "sfp", 0xE538: "sfpp", 0xE539: "sfz", 0xE53A: "sfzp", 0xE53B: "sffz",
    0xE53C: "rf", 0xE53D: "rfz",
}
FERMATA_CODES = range(0xE4C0, 0xE4CC)  # even: above, odd: below
TRILL_CODES = {0xE566}                  # ornamentTrill ("tr")
SHORT_TRILL_CODES = {0xE56C}            # ornamentShortTrill (pralltriller)

EXPR_MODEL_PATH = os.path.join(os.path.dirname(__file__), "expressions_model.npz")


@dataclass
class Mark:
    kind: str           # dynamic, wedge, dyntext, tempo, technique, text, fermata
    value: str
    x0: float
    y0: float
    x1: float
    y1: float
    placement: str = ""  # above / below (points d'orgue)
    tempo_type: str = ""
    bpm: int = 0
    x_end: float = 0.0   # hairpins: end abscissa
    source: str = ""

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


# ------------------------------------------------------------------ text layer
def _phrases(spans):
    """Groups the text fragments of the same line (words split by a badly encoded ligature,
    "tu" + "<" = "tutti")."""
    spans = sorted(spans, key=lambda s: (round(s.y0), s.x0))
    out = []
    for s in spans:
        for ph in out:
            last = ph[-1]
            h = max(1.0, min(last.y1 - last.y0, s.y1 - s.y0))
            ov = min(last.y1, s.y1) - max(last.y0, s.y0)
            if ov > 0.5 * h and -0.2 * h <= s.x0 - last.x1 <= 0.35 * h and last.italic == s.italic:
                ph.append(s)
                break
        else:
            out.append([s])
    return out


def _join(ph) -> str:
    txt = ph[0].text
    for a, b in zip(ph, ph[1:]):
        gap = b.x0 - a.x1
        txt += ("" if gap < 0.12 * max(1.0, b.y1 - b.y0) else " ") + b.text
    return txt


def classify_words(text: str):
    """(kind, dictionary entry) for a text, or None. The text must be a dictionary term (or
    mostly contain one)."""
    for cat, kind in (("dynamic_words", "dyntext"), ("tempos", "tempo"), ("techniques", "technique"),
                      ("texts", "text")):
        it = dic.match_term(text, cat, whole=True)
        if it is not None:
            return kind, it
    letters = sum(ch.isalpha() for ch in text)
    for cat, kind in (("dynamic_words", "dyntext"), ("tempos", "tempo"), ("techniques", "technique")):
        it = dic.match_term(text, cat, whole=False)
        if it is not None:
            term = it if isinstance(it, str) else it.get("term", "")
            if sum(ch.isalpha() for ch in term) >= 0.5 * letters:
                return kind, it
    return None


def text_marks(spans, mchars, staves, d: float) -> list[Mark]:
    if not staves:
        return []
    xs0 = min(st.x0 for st in staves)
    tops = [float(st.top((st.x0 + st.x1) / 2)) for st in staves]
    bots = [float(st.bottom((st.x0 + st.x1) / 2)) for st in staves]
    y_lo, y_hi = min(tops) - 8 * d, max(bots) + 8 * d
    marks: list[Mark] = []
    subs = []  # words "sub." / "subito": attached to the neighbouring dynamic
    for ph in _phrases(spans or []):
        x0 = min(s.x0 for s in ph)
        x1 = max(s.x1 for s in ph)
        y0 = min(s.y0 for s in ph)
        y1 = max(s.y1 for s in ph)
        if x1 < xs0 + 1 or y1 < y_lo or y0 > y_hi:
            continue  # instrument names, title, footer
        txt = _join(ph)
        if txt.strip().lower().rstrip(".") in ("sub", "subito"):
            subs.append((x0, y0, x1, y1))
            continue
        if txt.strip().rstrip("~∼").strip() in ("tr", "tr.", "Tr"):
            marks.append(Mark("trill", "trill", x0, y0, x1, y1, source="texte"))
            continue
        r = classify_words(txt)
        if r is None:
            continue
        kind, it = r
        term = it if isinstance(it, str) else it.get("term", txt)
        mk = Mark(kind, term, x0, y0, x1, y1, source="texte")
        if kind == "tempo" and isinstance(it, dict):
            mk.tempo_type, mk.bpm = it.get("type", ""), int(it.get("bpm", 0) or 0)
        marks.append(mk)
    marks += _music_char_marks(mchars or [], d)
    _merge_subito(marks, subs, d)
    return marks


def _merge_subito(marks: list, subs: list, d: float) -> None:
    """Dynamic followed (or preceded) by "sub." on the same line: subito dynamic."""
    for x0, y0, x1, y1 in subs:
        cy = (y0 + y1) / 2
        best = None
        for mk in marks:
            if mk.kind != "dynamic" or "sub" in mk.value or abs(mk.cy - cy) > 1.2 * d:
                continue
            after = x0 - mk.x1      # "p sub."
            before = mk.x0 - x1     # "sub. p"
            if -0.4 * d <= after <= 2.0 * d:
                cand = (after, mk, "after")
            elif -0.4 * d <= before <= 2.0 * d:
                cand = (before, mk, "before")
            else:
                continue
            if best is None or cand[0] < best[0]:
                best = cand
        if best is None:
            continue
        _, mk, pos = best
        mk.value = f"{mk.value} sub." if pos == "after" else f"sub. {mk.value}"
        mk.x0, mk.x1 = min(mk.x0, x0), max(mk.x1, x1)


def _music_char_marks(mchars, d: float) -> list[Mark]:
    marks = []
    dyn = []  # (x0, x1, oy, y0, y1, lettres)
    for c in mchars:
        code = ord(c.char)
        if code in FERMATA_CODES:
            place = "above" if (code - 0xE4C0) % 2 == 0 else "below"
            w = c.x1 - c.x0
            # actual glyph box: about one staff space above (or below) the origin
            yy0, yy1 = (c.oy - 1.2 * d, c.oy) if place == "above" else (c.oy, c.oy + 1.2 * d)
            marks.append(Mark("fermata", "fermata", c.x0, yy0, c.x0 + w, yy1, placement=place, source="texte"))
        elif code in TRILL_CODES or code in SHORT_TRILL_CODES:
            v = "trill" if code in TRILL_CODES else "short_trill"
            marks.append(Mark("trill", v, c.x0, c.oy - 1.0 * d, c.x1, c.oy, source="texte"))
        elif code in SMUFL_DYN_LETTERS or code in SMUFL_DYN_COMBOS:
            dyn.append((c.x0, c.x1, c.oy, SMUFL_DYN_LETTERS.get(code) or SMUFL_DYN_COMBOS[code]))
        elif c.char in "pmfszrƒP" and code < 0x300:
            dyn.append((c.x0, c.x1, c.oy, "f" if c.char == "ƒ" else c.char))
        elif c.char in "Uu" and code < 0x80 and "opus" in c.font.lower():
            place = "above" if c.char == "U" else "below"
            marks.append(Mark("fermata", "fermata", c.x0, c.oy - 1.2 * d, c.x1, c.oy, placement=place,
                              source="texte"))
    dyn.sort(key=lambda t: (round(t[2] / max(d, 1)), t[0]))
    groups: list[list] = []
    for t in dyn:
        if groups:
            g = groups[-1][-1]
            if abs(g[2] - t[2]) < 0.4 * d and -0.3 * d <= t[0] - g[1] <= 0.35 * d:
                groups[-1].append(t)
                continue
        groups.append([t])
    for g in groups:
        letters = "".join(t[3] for t in g)
        v = dic.dynamic_text(letters)
        if v is None:
            continue
        x0, x1, oy = g[0][0], g[-1][1], g[0][2]
        marks.append(Mark("dynamic", v, x0, oy - 1.0 * d, x1, oy + 0.3 * d, source="texte"))
    return marks


# -------------------------------------------------------------------- hairpins
def _thin_strokes(removed: np.ndarray, d: float) -> np.ndarray:
    """Thin strokes close to horizontal (short vertical runs)."""
    b = removed.astype(np.uint8)
    maxrun = max(2, int(round(0.32 * d)))
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, maxrun + 1))
    thick = cv2.morphologyEx(b, cv2.MORPH_OPEN, k)
    return (b & (1 - thick)).astype(np.uint8)


def hairpin_marks(removed: np.ndarray, staves, d: float) -> list[Mark]:
    """Hairpins: thin component made of two almost horizontal lines that meet at one end (tip)
    and diverge by 0.4 to 2.4 staff spaces at the other, outside the staves."""
    if not staves:
        return []
    thin = _thin_strokes(removed, d)
    H = thin.shape[0]
    for st in staves:
        xm = (st.x0 + st.x1) / 2
        if st.n_lines == 1:
            continue
        t = int(max(0, float(st.top(xm)) - 0.3 * d))
        b = int(min(H, float(st.bottom(xm)) + 0.3 * d))
        thin[t:b, max(0, st.x0 - 5): st.x1 + 5] = 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(thin, connectivity=8)
    out = []
    lines = []  # straight strokes: (x0, x1, slope, ordinate)
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if w < 2.0 * d:
            continue
        m = lab[y:y + h, x:x + w] == i
        if h <= 2.8 * d and w >= 2.5 * h:
            mk = _fit_hairpin(m, d)  # single-piece hairpin
            if mk is not None:
                x0, x1, kind = mk
                if _in_gap(staves, y + h / 2, x + (x0 + x1) / 2, d):
                    out.append(Mark("wedge", kind, x + x0, y, x + x1, y + h, x_end=x + x1, source="image"))
                continue
        if h > 1.6 * d:
            continue
        cols = np.nonzero(m.any(axis=0))[0]
        if len(cols) < 0.9 * w:
            continue
        ys = np.array([np.nonzero(m[:, c])[0].mean() for c in cols])
        sl, ic = np.polyfit(cols.astype(float), ys, 1)
        if abs(sl) > 0.3 or np.mean(np.abs(sl * cols + ic - ys) <= max(1.5, 0.1 * d)) < 0.9:
            continue
        lines.append((float(x + cols[0]), float(x + cols[-1]), float(sl), float(y + ic - sl * x)))
    lines.sort()
    used = set()
    for i, a_ in enumerate(lines):
        for j in range(i + 1, len(lines)):
            b_ = lines[j]
            if b_[0] > a_[1] or i in used or j in used:
                continue
            for wide_right in (True, False):
                # wide end: both strokes end at the same place
                if wide_right and abs(a_[1] - b_[1]) > 0.8 * d:
                    continue
                if not wide_right and abs(a_[0] - b_[0]) > 0.8 * d:
                    continue
                xw = (a_[1] + b_[1]) / 2 if wide_right else (a_[0] + b_[0]) / 2
                xp = min(a_[0], b_[0]) if wide_right else max(a_[1], b_[1])
                ya = lambda ln, x: ln[2] * x + ln[3]  # noqa: E731
                gw = abs(ya(a_, xw) - ya(b_, xw))
                gp = abs(ya(a_, xp) - ya(b_, xp))
                L = abs(xw - xp)
                if L < 2.0 * d or gp > 0.45 * d or not (0.4 * d <= gw <= 2.5 * d):
                    continue
                ov = min(a_[1], b_[1]) - max(a_[0], b_[0])
                if ov < 0.6 * L:
                    continue
                x0, x1 = min(xp, xw), max(xp, xw)
                y0 = min(ya(a_, xw), ya(b_, xw), ya(a_, xp))
                y1 = max(ya(a_, xw), ya(b_, xw), ya(a_, xp))
                if not _in_gap(staves, (y0 + y1) / 2, (x0 + x1) / 2, d):
                    continue
                out.append(Mark("wedge", "crescendo" if wide_right else "diminuendo", x0, y0, x1, y1,
                                x_end=x1, source="image"))
                used.update((i, j))
                break
    return out


def _fit_hairpin(m: np.ndarray, d: float):
    """Fits two lines (top and bottom edge of the ink, column by column).
    Returns (x0, x1, "crescendo" | "diminuendo") or None."""
    h, w = m.shape
    cols = np.nonzero(m.any(axis=0))[0]
    if len(cols) < 0.85 * w:
        return None
    top = np.array([np.argmax(m[:, c]) for c in cols], float)
    bot = np.array([h - 1 - np.argmax(m[::-1, c]) for c in cols], float)
    xs = cols.astype(float)
    # robust fit on the central part, then check over the whole length
    core = slice(int(0.15 * len(xs)), max(int(0.85 * len(xs)), int(0.15 * len(xs)) + 3))
    try:
        at, bt = np.polyfit(xs[core], top[core], 1)
        ab, bb = np.polyfit(xs[core], bot[core], 1)
    except (np.linalg.LinAlgError, ValueError):
        return None
    tol = max(1.5, 0.12 * d)
    good = (np.abs(at * xs + bt - top) <= tol) & (np.abs(ab * xs + bb - bot) <= tol)
    if good.mean() < 0.8:
        return None
    if abs(at) > 0.3 or abs(ab) > 0.3:
        return None
    open_l = (ab * xs[0] + bb) - (at * xs[0] + bt)
    open_r = (ab * xs[-1] + bb) - (at * xs[-1] + bt)
    lo, hi = min(open_l, open_r), max(open_l, open_r)
    if lo > 0.4 * d or not (0.4 * d <= hi <= 2.5 * d):
        return None
    # the two lines diverge on either side of the axis
    if at * ab > 0 and min(abs(at), abs(ab)) > 0.015:
        return None
    # two distinct strokes in the middle (not a solid beam)
    mid = [c for c in cols[int(0.55 * len(cols)): int(0.8 * len(cols))]] if open_r > open_l else \
        [c for c in cols[int(0.2 * len(cols)): int(0.45 * len(cols))]]
    two = 0
    for c in mid:
        col = m[:, c].astype(np.int8)
        runs = int(np.count_nonzero(np.diff(np.concatenate(([0], col, [0]))) == 1))
        two += runs >= 2
    if mid and two < 0.6 * len(mid):
        return None
    return float(cols[0]), float(cols[-1]), ("crescendo" if open_r > open_l else "diminuendo")


def _in_gap(staves, y, x, d) -> bool:
    for st in staves:
        if st.x0 - d <= x <= st.x1 + d:
            t, b = float(st.top(x)), float(st.bottom(x))
            if t - 0.3 * d < y < b + 0.3 * d:
                return False
    return True


# ----------------------------------------------------- dynamics and fermatas (image)
@lru_cache(maxsize=1)
def base_expression_classifier():
    if not os.path.exists(EXPR_MODEL_PATH):
        return None
    from .classifier import SymbolClassifier
    return SymbolClassifier.load(EXPR_MODEL_PATH)


def expression_classifier():
    """Classifier of dynamics and fermatas: base model + examples learned for the active
    profile."""
    from ..learning import composed_classifier
    return composed_classifier("expressions", base_expression_classifier())


def expression_features(mask: np.ndarray, d: float) -> np.ndarray:
    from .features import component_features
    return component_features(mask, d, 0.0, 0.0)


EXPR_ACCEPT = 7.5


def _octave_line_end(removed: np.ndarray, x_start: int, y0: int, y1: int, d: float):
    """Octave line: thin strokes (dashes or dots) starting to the right of the "8" at
    mid-height, over at least three staff spaces. Returns the end abscissa or None."""
    H, W = removed.shape
    yb0 = int(max(0, y0 - 0.3 * d))
    yb1 = int(min(H, y1 + 0.3 * d))
    x0 = int(x_start + 0.1 * d)
    if yb1 <= yb0 or x0 >= W - 2:
        return None
    band = removed[yb0:yb1, x0:W] > 0
    ink = band.any(axis=0)
    thick = band.sum(axis=0)
    gap_max = int(1.6 * d)
    last = None
    gap = 0
    n_ink = n_thin = 0
    for i, v in enumerate(ink):
        if v:
            if last is None and i > 2.0 * d:
                return None  # nothing right after the digit
            last = i
            gap = 0
            n_ink += 1
            n_thin += thick[i] <= 0.45 * d
        else:
            gap += 1
            if last is not None and gap > gap_max:
                break
    if last is None or last < 3.0 * d or n_ink == 0 or n_thin < 0.8 * n_ink:
        return None
    return float(x0 + last)


def _arc_like(mask: np.ndarray, d: float) -> bool:
    """Arc-shaped component (slur, sometimes fused with the noteheads): little ink, never three
    strokes in a column, no long vertical stroke (the "p"s of a dynamic have a stem and
    loops)."""
    m = mask > 0
    if m.shape[1] < 4:
        return False
    runs = (np.diff(m.astype(np.int8), axis=0) == 1).sum(axis=0) + m[0]
    k = m.shape[1] // 8
    inner = slice(k, m.shape[1] - k)
    return float(m.mean()) < 0.21 and int(runs[inner].max(initial=0)) <= 2 and \
        float(m[:, inner].sum(axis=0).max(initial=0)) < 1.1 * d


def image_marks(removed: np.ndarray, staves, d: float, results=None, hairpins=()) -> list[Mark]:
    """Dynamics and fermatas read on the image (scans), outside the staves.
    The letters of a dynamic are grouped then compared with the list of dynamics."""
    clf = expression_classifier()
    if clf is None or not staves:
        return []
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(removed), connectivity=8)
    cand = []
    masks = []
    feats = []
    small = []  # small dots (dot of the fermata)
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if w <= 0.8 * d and h <= 0.8 * d and 0.04 * d * d <= a <= 0.6 * d * d:
            small.append((x + w / 2, y + h / 2))
        if not (0.35 * d <= h <= 3.4 * d and 0.3 * d <= w <= 4.5 * d) or a < 0.08 * d * d:
            continue
        cy = y + h / 2
        if not _in_gap(staves, cy, x + w / 2, d):
            continue
        mask = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        cand.append((x, y, w, h))
        masks.append(mask)
        feats.append(expression_features(mask, d))
    if not cand:
        return []
    preds = clf.predict(np.array(feats))
    letters = []
    marks = []
    others = []  # components that are not dynamic letters (for isolation)
    for (x, y, w, h), mask, (lab_, conf, dist) in zip(cand, masks, preds):
        if os.environ.get("PS_DBGEXPR"):
            print("EXPR", x, y, w, h, lab_, round(float(conf), 2), round(float(dist), 2), flush=True)
        # slightly damaged "tr" sign (sharp or flat above, scan): a bit more tolerance
        tol = 0.6 if lab_ == "trill" and conf >= 0.95 and not os.environ.get("PS_NOTRTOL") else 0.0
        if lab_ == "other" or dist > P("expr_accept") + tol or conf < 0.6:
            # piece of a hairpin (tight "mf > pp"): not a neighbouring letter
            if not any(hp.x0 - 0.3 * d <= x and x + w <= max(hp.x1, hp.x_end) + 0.3 * d
                       and hp.y0 - 0.5 * d <= y and y + h <= hp.y1 + 0.5 * d for hp in hairpins) \
                    or os.environ.get("PS_NOHPOTHER"):
                others.append((x, y, x + w, y + h))
            continue
        if lab_.startswith("fermata"):
            place = "above" if lab_ == "fermata_above" else "below"
            # the dot under the arc is required (above for an inverted fermata): otherwise it is a piece of a
            # slur
            cx = x + w / 2
            ylo, yhi = (y, y + h + 0.3 * d) if place == "above" else (y - 0.3 * d, y + h)
            if not any(abs(px - cx) <= 0.2 * w and ylo <= py <= yhi for px, py in small):
                others.append((x, y, x + w, y + h))
                continue
            marks.append(Mark("fermata", "fermata", x, y, x + w, y + h, placement=place, source="image"))
        elif lab_ in ("trill", "short_trill"):
            marks.append(Mark("trill", lab_, x, y, x + w, y + h, placement="above", source="image"))
        elif lab_ in ("segno", "coda"):
            if 1.0 * d <= w <= 3.2 * d and 1.4 * d <= h <= 3.4 * d:
                marks.append(Mark(lab_, lab_, x, y, x + w, y + h, placement="above", source="image"))
            else:
                others.append((x, y, x + w, y + h))
        elif lab_ in ("breath", "caesura"):
            ok = (0.25 * d <= w <= 1.0 * d and 0.45 * d <= h <= 1.4 * d) if lab_ == "breath" else \
                (0.5 * d <= w <= 1.8 * d and 0.9 * d <= h <= 2.4 * d)
            if ok:
                marks.append(Mark(lab_, lab_, x, y, x + w, y + h, placement="above", source="image"))
            else:
                others.append((x, y, x + w, y + h))
        elif lab_ in ("ottava", "quindicesima"):
            end = _octave_line_end(removed, x + w, y, y + h, d) if 0.8 * d <= h <= 2.4 * d else None
            if end is not None:
                marks.append(Mark("octave", "15" if lab_ == "quindicesima" else "8", x, y, x + w, y + h,
                                  x_end=end, source="image"))
            else:
                others.append((x, y, x + w, y + h))
        elif lab_.startswith("dyn_"):
            if "p" in lab_[4:] and h < 1.25 * d and not os.environ.get("PS_NODYNFLAT"):
                # the "p" goes below the line: a flat stroke (slur) is not "ppp"
                others.append((x, y, x + w, y + h))
                continue
            if len(lab_) > 5 and _arc_like(mask, d) and not os.environ.get("PS_NODYNARC"):
                # slur (thin arc, fused with the neighbouring noteheads) taken for "ppp"
                others.append((x, y, x + w, y + h))
                continue
            # baseline: the italic "f" goes down about a quarter of its height below the other letters ("mf",
            # "sf"…)
            base = y + h if lab_[4:] != "f" or os.environ.get("PS_NOFBASE") else y + 0.75 * h
            letters.append((x, x + w, base, y, lab_[4:], y + h))
    letters.sort(key=lambda t: t[0])
    groups: list[list] = []
    for t in letters:
        for g in groups:
            last = g[-1]
            if abs(last[2] - t[2]) < 0.45 * d and -0.8 * d <= t[0] - last[1] <= 0.45 * d:
                g.append(t)
                break
        else:
            groups.append([t])
    for g in groups:
        v = dic.dynamic_text("".join(t[4] for t in g))
        if v is None:
            continue
        gx0, gx1 = g[0][0], g[-1][1]
        gy0, gy1 = min(t[3] for t in g), max(t[5] for t in g)
        # a dynamic is an isolated word: neighbouring letters on the same line indicate a text word ("Tempo"
        # contains "mp")
        if any(oy1 > gy0 + 0.2 * (gy1 - gy0) and oy0 < gy1 - 0.2 * (gy1 - gy0)
               and (gx0 - 0.6 * d <= ox1 <= gx0 + 0.1 * d or gx1 - 0.1 * d <= ox0 <= gx1 + 0.6 * d)
               and (oy1 - oy0) < 2.5 * d
               for ox0, oy0, ox1, oy1 in others):
            continue
        marks.append(Mark("dynamic", v, gx0, gy0, gx1, gy1, source="image"))
    return marks


# ------------------------------------------------------------- rattachement
BELOW_KINDS = {"dynamic", "wedge", "dyntext"}   # written under the staff concerned


def attach_marks(marks: list[Mark], results, d: float) -> None:
    """Distributes the markings among the staves: StaffResult.directions receives (x, Direction)
    pairs; fermatas are placed on the closest event."""
    rs = [r for r in results if r.staff is not None]
    for mk in marks:
        x = mk.cx
        cands = []
        for r in rs:
            st = r.staff
            if not (st.x0 - 2 * d <= x <= st.x1 + 2 * d):
                continue
            t, b = float(st.top(x)), float(st.bottom(x))
            if t - 0.2 * d <= mk.cy <= b + 0.2 * d:
                cands.append((0.0, r, "in"))
            elif mk.cy > b:
                cands.append((mk.y0 - b, r, "below"))   # marking under this staff
            else:
                cands.append((t - mk.y1, r, "above"))   # marking above this staff
        if not cands:
            continue
        inside = [c for c in cands if c[2] == "in"]
        below = sorted([c for c in cands if c[2] == "below"], key=lambda c: c[0])
        above = sorted([c for c in cands if c[2] == "above"], key=lambda c: c[0])
        pref_below = mk.kind in BELOW_KINDS or (mk.kind == "fermata" and mk.placement == "below")
        first, second = (below, above) if pref_below else (above, below)
        if inside:
            choice = inside[0]
        elif first and (not second or first[0][0] <= 3.0 * max(second[0][0], 0.5 * d) or first[0][0] < 4 * d):
            choice = first[0]
        elif second:
            choice = second[0]
        else:
            continue
        r = choice[1]
        placement = "below" if choice[2] == "below" else "above"
        if mk.kind == "fermata":
            _set_fermata(r, mk, d)
            continue
        if mk.kind == "trill":
            _set_trill(r, mk, d)
            continue
        if mk.kind in ("breath", "caesura"):
            _set_breath(r, mk, d)
            continue
        if mk.kind == "octave":
            _set_octave(r, mk, placement, d)
            continue
        dr = Direction(kind=mk.kind, value=mk.value, placement=placement, tempo_type=mk.tempo_type, bpm=mk.bpm)
        dr._box = (mk.x0, mk.y0, mk.x1, mk.y1)
        if mk.kind == "wedge":
            start = Direction(kind="wedge", value=mk.value, placement=placement)
            stop = Direction(kind="wedge", value="stop", placement=placement)
            start._box = (mk.x0, mk.y0, mk.x1, mk.y1)
            r.directions.append((mk.x0, start))
            r.directions.append((mk.x_end or mk.x1, stop))
            continue
        anchor = mk.cx if mk.kind == "dynamic" else mk.x0 + 0.5 * d
        r.directions.append((anchor, dr))


def _set_fermata(r, mk: Mark, d: float) -> None:
    best, bd = None, None
    for x, e in r.events:
        dist = abs(x - mk.cx)
        if dist < 2.0 * d and (bd is None or dist < bd):
            best, bd = e, dist
    if best is not None:
        best.fermata = True


def _set_breath(r, mk: Mark, d: float) -> None:
    """Breath mark (comma) or caesura: after the note that precedes it."""
    best, bd = None, None
    for x, e in r.events:
        if e.grace:
            continue
        dist = mk.cx - x
        if 0 < dist < 5.0 * d and (bd is None or dist < bd):
            best, bd = e, dist
    if best is not None:
        if mk.kind == "breath":
            best.breath = True
        else:
            best.caesura = True


def _set_octave(r, mk: Mark, placement: str, d: float) -> None:
    """Octave line: the covered notes sound one (two) octave(s) higher (above the staff) or
    lower (below)."""
    n = 2 if mk.value == "15" else 1
    sign = 1 if placement == "above" else -1
    covered = [e for x, e in r.events if mk.x0 - 0.5 * d <= x <= mk.x_end + 0.5 * d and not e.is_rest]
    if not covered:
        return
    for e in covered:
        for nt in e.notes:
            nt.pitch.octave += sign * n
    value = ("15ma" if n == 2 else "8va") if sign > 0 else ("15mb" if n == 2 else "8vb")
    start = Direction(kind="octave", value=value, placement=placement)
    start._box = (mk.x0, mk.y0, mk.x1, mk.y1)
    stop = Direction(kind="octave", value="stop-15" if n == 2 else "stop", placement=placement)
    stop.after = True
    first_x = min(x for x, e in r.events if e in covered)
    last_x = max(x for x, e in r.events if e in covered)
    r.directions.append((first_x - 0.1 * d, start))
    r.directions.append((last_x + 0.1 * d, stop))


def _set_trill(r, mk: Mark, d: float) -> None:
    """The "tr" sign is written above the note (slightly to the left or centred)."""
    best, bd = None, None
    for x, e in r.events:
        if e.is_rest:
            continue
        dist = abs(x - (mk.x0 + 0.3 * (mk.x1 - mk.x0)))
        if dist < 2.0 * d and (bd is None or dist < bd):
            best, bd = e, dist
    if best is not None:
        if mk.value == "short_trill":
            best.short_trill = True
        else:
            best.trill = True


def read_marks(binary_removed: np.ndarray, staves, d: float, results, spans=None, mchars=None) -> list[Mark]:
    """All the markings of a page, attached to the staves."""
    marks = text_marks(spans, mchars, staves, d) if (spans or mchars) else []
    has_music_text = any(m.kind in ("dynamic", "fermata", "trill") for m in marks)
    if not has_music_text and mchars:
        smufl = [c for c in mchars if ord(c.char) >= 0xE000]
        # SMuFL font: the music is written as text if the noteheads are; a PDF in which only the time
        # signatures (or clefs) are text draws the rest as paths, dynamics included → read from the image
        has_music_text = any(0xE0A0 <= ord(c.char) <= 0xE0FF for c in smufl) if smufl else True
    hps = hairpin_marks(binary_removed, staves, d)
    marks += hps
    if not has_music_text:
        im = image_marks(binary_removed, staves, d, results, hps)
        # letters of a written word (italic "l" taken for a caesura, "r" for a mordent…): signs read inside a
        # known text are discarded
        boxes = [(sp.x0 - 0.3 * d, sp.y0 - 0.3 * d, sp.x1 + 0.3 * d, sp.y1 + 0.3 * d) for sp in (spans or [])]
        im = [m for m in im if m.kind in ("dynamic", "segno", "coda", "octave") or not any(
            m.x0 < bx1 and m.x1 > bx0 and m.y0 < by1 and m.y1 > by0 for bx0, by0, bx1, by1 in boxes)]
        marks += im
    if os.environ.get("PS_DBGMARKS"):
        for mk in marks:
            print("MARK", mk.kind, mk.value, int(mk.x0), int(mk.y0), int(mk.x1), int(mk.y1), flush=True)
    attach_marks(marks, results, d)
    return marks
