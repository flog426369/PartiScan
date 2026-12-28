"""Tempo markings written above the systems of a scan ("Lento ♩ = 50 tempo rubato", "poco accelerando", "Più mosso").

They are larger than the other indications, often far above the first staff, sometimes under the last one (old
editions), and their words are wide apart: they are looked for there line by line, read by the OCR (recognition only),
and kept when the line is made of tempo words. The printed words are kept as they are ("poco accelerando")."""
from __future__ import annotations

import re

import cv2
import numpy as np

from .. import dictionaries as dic
from ..model import Direction

FAR = 16.0     # height searched above a system (staff spaces)
UNDER = 6.0    # below it
HIGH = 3.9     # height of a sign (capital, "d", "p", note of "♩ = 66")
GAP = 3.1      # between two words, or on both sides of a note
UNITS = {"half": ("𝅗𝅥", 2.0), "quarter": ("♩", 1.0), "eighth": ("♪", 0.5)}
# words of tempo markings missing from the dictionary (which the user can change), then those that go with them
MORE = set("""ruhiger langsamer schneller bewegter lebhafter massiger ruhig belebt belebter fliessend fliessender feierlich
    stretto affrettando animando animato agitato rubato tranquillo tranquillamente pressez ritenuto ritenente precipitando
    allargando largamente vivacissimo doppio schleppend gedehnt gemessen gemachlich eilend slower faster quicker broader retenez ralentissez animez modere""".split())
WITH = set("""a in im i ii al alla all' un una uno poco pochissimo piu meno molto assai ma non troppo tanto quasi sempre sub subito
    e ed et und con moto mosso brio fuoco spirito anima ancora il lo la l' istesso stesso primo tempo tempi zeitmass
    peu a plus moins tres assez sans avec trop en de du au un etwas ein wenig sehr nicht zu noch immer nach und mehr
    wieder allmahlich the and very more less little not too much poi di""".split())
EQ = re.compile(r"(?:(?<=\s)|^)\S{0,3}?\s*=\s*(?:c\.?a?\.?\s*)?([0-9sSoOlI]{2,3})(?![A-Za-z0-9])\.?")
_words: list = [None, None]


def _tempo_words() -> set:
    terms = dic.load().get("tempos", [])
    if _words[0] is not terms:
        out = set(MORE)
        for t in terms:
            out |= {w for w in _tokens(t if isinstance(t, str) else t.get("term", "")) if len(w) > 3 and w not in WITH}
        _words[:] = [terms, out]
    return _words[1]


def _tokens(text: str) -> list:
    return re.findall(r"[^\W\d_]+'?", dic.fold(text))


def words_of_tempo(text: str) -> str:
    """The text without what is not part of the marking at its start (rehearsal letter or number), "" if it is not one."""
    text = re.sub(r"\s+", " ", text).strip(" ,;:-–—")
    known = _tempo_words()
    for cut in (re.sub(r"^(?:\d{1,3}\W*|[A-Z]{1,2}[.\s]+|[A-Za-z]{1,2}(?=[A-Z][a-z]))", "", text), text):
        tk = _tokens(cut)
        if not tk or re.search(r"\d{2}", cut):
            continue
        # ("Langsam. Schleppend. Wie aus der Ferne."): the sentences about the tempo, at the start
        parts = re.split(r"(?<=[^\W\d_]{4}\.)\s*", cut)
        if len(parts) > 1 and parts[1]:
            keep = []
            for q in parts:
                if not words_of_tempo(q):
                    break
                keep.append(q)
            if keep:
                return " ".join(keep)
        if dic.match_term(cut, "tempos", whole=True) is not None:
            return cut
        if all(t in known or t in WITH for t in tk) and (any(t in known for t in tk) or dic.match_term(cut, "tempos")):
            return cut
    return ""


def parse(text: str):
    """(words before the equation, number, words after it), None if the line is not a tempo marking."""
    m = EQ.search(text)
    if m is None:
        w = words_of_tempo(text)
        return (w, 0, "") if w else None
    n = int(m.group(1).translate(str.maketrans("sSoOlI", "550011")))
    before, after = words_of_tempo(text[:m.start()]), words_of_tempo(text[m.end():])
    if not 20 <= n <= 300:
        n = 0
    return (before, n, after) if n or before or after else None


# ------------------------------------------------------------------ lines of text
def _lines(stats, zone, d: float) -> list:
    """Boxes of the lines of signs in the zone (x0, y0, x1, y1): [(x0, y0, x1, y1)]."""
    zx0, zy0, zx1, zy1 = zone
    x, y, w, h = (stats[:, i] for i in range(4))
    cy = y + h / 2
    ok = (h >= 0.12 * d) & (h <= HIGH * d) & (w >= 0.12 * d) & (w <= 3.5 * d) & (x >= zx0) & (x <= zx1) \
        & (cy >= zy0) & (cy <= zy1)
    out: list = []
    for i in sorted(np.nonzero(ok)[0], key=lambda k: x[k]):
        b = (int(x[i]), int(y[i]), int(x[i] + w[i]), int(y[i] + h[i]))
        small = b[3] - b[1] < 0.45 * d   # dot, accent, stroke of "="
        for g in out:
            a = g[0]
            fits = (a[1] - 0.2 * d <= b[1] and b[3] <= a[3] + 0.3 * d) if small else \
                min(a[3], b[3]) - max(a[1], b[1]) >= 0.4 * min(a[3] - a[1], b[3] - b[1])
            if fits and b[0] - a[2] <= GAP * d:
                g[0] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                g[1] += not small
                break
        else:
            if not small:
                out.append([b, 1])
    return [tuple(b) for b, k in out if k >= 3]


def _unit(removed, box, d: float) -> str:
    """Value of the note of "♩ = 66" in the line of text."""
    from .tempo_eq import _eq_glyphs
    x0, y0, x1, y1 = box
    part = np.ascontiguousarray((removed[y0:y1, x0:x1] > 0).astype(np.uint8))
    eqs = _eq_glyphs(part, [], d)
    if not eqs:
        return "quarter"
    _n, lab, st, _c = cv2.connectedComponentsWithStats(part, connectivity=8)
    notes = [i for i in range(1, len(st)) if st[i][3] >= 1.2 * d and 0 <= eqs[0][0] - (st[i][0] + st[i][2]) <= 2 * d]
    if not notes:
        return "quarter"
    i = max(notes, key=lambda k: st[k][0])
    x, y, w, h = (int(v) for v in st[i][:4])
    g = lab[y:y + h, x:x + w] == i
    head = g[int(0.66 * h):]
    cols = np.nonzero(head.any(axis=0))[0]
    rows = np.nonzero(head.any(axis=1))[0]
    head = head[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    hh, hw = head.shape
    if not head[int(0.35 * hh):max(1, int(0.65 * hh)) + 1, int(0.35 * hw):max(1, int(0.65 * hw)) + 1].mean() > 0.6:
        return "half"
    if x + w - (x + cols[-1]) > 0.35 * d:   # flag, on the right of the stem
        return "eighth"
    return "quarter"


def read(gray, removed, staves, systems, d: float, spans=None) -> list:
    """spans: text of the page already read (and wiped off "removed").
    [(number of the system, box, text, beats per minute of the quarter, kind, under the system)]"""
    from . import text as T
    if not T.DIRECTIONS_OCR[0] or not T.ocr_available() or not staves:
        return []
    eng = T._ocr_engine[0]
    H, W = removed.shape[:2]
    _n, _lab, stats, _c = cv2.connectedComponentsWithStats(np.ascontiguousarray((removed > 0).astype(np.uint8)),
                                                           connectivity=8)
    stats = stats[1:]
    edges = []
    for sy in systems:
        st = [staves[i] for i in sy]
        edges.append((min(float(s.top(s.x0 + d)) for s in st), max(float(s.bottom(s.x0 + d)) for s in st),
                      min(s.x0 for s in st), max(s.x1 for s in st)))
    out = []
    for k, (top, _bottom, x0, x1) in list(enumerate(edges)) + [(len(edges), (H + FAR * d, 0, 0, W))]:
        prev = edges[k - 1] if k else None
        lo = max(0.0, top - FAR * d)
        if prev:
            lo = prev[1] + 0.3 * d if prev[1] < top else lo
        hi = top - 0.3 * d if k < len(edges) else min(H, prev[1] + UNDER * d)
        if k == len(edges):
            x0, x1 = prev[2], prev[3]
        zone = (x0 - 2 * d, lo, x1 + d, hi)
        known = [((int(sp.x0), int(sp.y0), int(sp.x1), int(sp.y1)), sp.text) for sp in spans or []
                 if zone[0] <= sp.x0 <= zone[2] and lo <= (sp.y0 + sp.y1) / 2 <= hi]
        for box, txt in known + [(b, None) for b in _lines(stats, zone, d)]:
            mid = (box[1] + box[3]) / 2
            under = prev is not None and mid - prev[1] <= UNDER * d and mid - prev[1] < 0.6 * (top - mid)
            if not under and top - mid > FAR * d:
                continue
            if txt is None:
                if box[3] - box[1] < 1.0 * d:
                    continue
                p = int(0.4 * d)
                crop = gray[max(0, box[1] - p):min(H, box[3] + p), max(0, box[0] - p):min(W, box[2] + p)]
                r = eng(crop, use_det=False, use_cls=False, use_rec=True)
                if not getattr(r, "txts", None) or float(r.scores[0]) < 0.7:
                    continue
                txt = r.txts[0]
            got = parse(txt)
            if got is None:
                continue
            before, n, after = got
            bpm, eq = 0, ""
            if n:
                glyph, q = UNITS[_unit(removed, box, d)]
                eq, bpm = f"{glyph} = {n}", int(round(n * q))
            value = " ".join(v for v in (before, eq, after) if v)
            words = f"{before} {after}".strip()
            last = (after or ("" if n else before)).split(" ")[-1]
            end = txt.rfind(last) + len(last) if last and last in txt else len(txt)
            if end < len(txt) - 1:   # (dynamic of the staff above, read at the end of the line)
                box = (box[0], box[1], int(box[0] + (box[2] - box[0]) * end / len(txt)), box[3])
            it = (dic.match_term(words, "tempos", whole=True) or dic.match_term(words, "tempos")) if words else None
            kind = it.get("type", "") if isinstance(it, dict) else ""
            if bpm:
                kind = "relative"
            elif isinstance(it, dict) and kind != "gradual":
                bpm = int(it.get("bpm", 0) or 0)
            out.append((k - 1 if under else k, box, value, bpm, kind, under))
    return out


def place(found: list, results, systems, d: float) -> None:
    """Gives the markings to the first staff of their system, in place of what was read on their letters."""
    by = {r.staff.index: r for r in results}
    done: list = []
    for k, box, value, bpm, kind, under in sorted(found, key=lambda f: f[5]):
        words = dic.fold(value).rstrip(".")
        x = box[0] + 0.5 * d
        # printed above and under the system: once
        twice = any(s == k and abs(x - x2) < 6 * d and v2.startswith(words) for s, x2, v2 in done)
        for r in results:
            here = r.staff.system == k and not twice

            def gone(x_, dr):
                """Read on the letters of this marking, or the same one printed above another section."""
                if _over(getattr(dr, "_box", None), box, d):
                    return True
                return here and dr.kind == "tempo" and box[0] - d <= x_ <= box[2] + d and (
                    dic.fold(dr.value).rstrip(".") in words or "=" in dr.value and "=" in value)
            r.directions = [(x_, dr) for x_, dr in r.directions if not gone(x_, dr)]
        host = next((by[i] for i in systems[k] if i in by), None)
        if host is None or twice:
            continue
        done.append((k, x, words))
        # a marking starts a little before the barline of its measure
        x = next((bx + 0.1 * d for bx, _t in sorted(host.barlines, key=lambda b: b[0]) if x < bx <= x + 2.5 * d), x)
        dr = Direction(kind="tempo", value=value, placement="above", tempo_type=kind, bpm=bpm)
        dr._box = tuple(float(v) for v in box)
        host.directions.append((x, dr))


def _over(b, box, d: float) -> bool:
    return b is not None and box[0] - 0.3 * d <= (b[0] + b[2]) / 2 <= box[2] + 0.3 * d \
        and box[1] - 0.3 * d <= (b[1] + b[3]) / 2 <= box[3] + 0.3 * d
