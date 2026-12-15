"""Systems of a page corrected by hand: the operations of the systems window, and the re-read
that keeps the corrections of the systems that did not change.

A system set by hand is a band [y0, y1] of the page (PageImage.manual_systems): the staves whose
middle falls in the band form the system. A staff that the detection missed is stored as a
frame [x0, y0, x1, y1] (top and bottom line, PageImage.manual_staves); a staff detected by
mistake as a frame too (PageImage.removed_staves).

- merge / split / delete / add a band (the bands stay in page order, without overlap);
- missing system: staves looked for in the band with tolerant thresholds (find_staves), and
  otherwise n staves evenly spaced (even_staves);
- re-read of a page: page_snapshot before, restore_unchanged after. The systems whose staves are
  at the same place keep their measures as they were (corrections included); only the systems
  changed by hand are replaced by the new reading.
"""
from __future__ import annotations

from statistics import median

import numpy as np


# ------------------------------------------------------------------ bands
def clean(bands) -> list:
    """Bands [y0, y1] (integers) in page order, empty ones removed, an overlap cut in the middle."""
    out = []
    for b in bands or []:
        try:
            y0, y1 = sorted((int(round(float(b[0]))), int(round(float(b[1])))))
        except (TypeError, ValueError, IndexError):
            continue
        if y1 > y0:
            out.append([y0, y1])
    out.sort()
    for a, b in zip(out, out[1:]):
        if a[1] >= b[0]:
            m = (a[1] + b[0]) // 2
            a[1], b[0] = m, m + 1
    return [b for b in out if b[1] > b[0]]


def band_at(bands, y: float) -> int:
    for i, (y0, y1) in enumerate(bands):
        if min(y0, y1) <= y <= max(y0, y1):
            return i
    return -1


def merge(bands, i: int) -> list:
    """Band i merged with the next one (one system instead of two)."""
    bands = [list(b) for b in bands]
    if not (0 <= i < len(bands) - 1):
        return bands
    a, b = bands[i], bands.pop(i + 1)
    bands[i] = [min(a[0], b[0]), max(a[1], b[1])]
    return bands


def split_y(centres, y0: int, y1: int, y: float):
    """Where to cut a band [y0, y1] clicked at y: in the middle of the gap between the staff above
    the click and the staff below it (centres: middles of the staves of the band). None when the
    click leaves no staff on one side."""
    inside = sorted(c for c in centres if y0 <= c <= y1)
    above = [c for c in inside if c < y]
    below = [c for c in inside if c > y]
    if not above or not below:
        return None
    return int(round((above[-1] + below[0]) / 2))


def split(bands, i: int, y: int) -> list:
    """Band i cut in two at y."""
    bands = [list(b) for b in bands]
    if not (0 <= i < len(bands)):
        return bands
    y0, y1 = bands[i]
    if not (y0 < y < y1):
        return bands
    bands[i:i + 1] = [[y0, int(y)], [int(y) + 1, y1]]
    return bands


def delete(bands, i: int) -> list:
    return [list(b) for k, b in enumerate(bands) if k != i]


def add(bands, y0: int, y1: int) -> tuple[list, int]:
    """New band [y0, y1]; the neighbouring bands that overlap it are shortened (the new one wins).
    Returns (bands, index of the new band)."""
    y0, y1 = sorted((int(y0), int(y1)))
    out = []
    for a, b in bands:
        if b < y0 or a > y1:
            out.append([a, b])
        elif a < y0 <= b:
            out.append([a, y0 - 1])
            if b > y1:
                out.append([y1 + 1, b])
        elif a <= y1 < b:
            out.append([y1 + 1, b])
        # (band inside the new one: dropped)
    out.append([y0, y1])
    out = sorted((b for b in out if b[1] > b[0]), key=lambda b: b[0])
    return out, next(k for k, b in enumerate(out) if b == [y0, y1])


def bands_from_centres(groups_centres, height: float) -> list:
    """Bands of systems given by the middles of their staves (top and bottom of each staff group
    taken from the middles): each band goes halfway to the neighbouring systems."""
    spans = sorted([min(c), max(c)] for c in groups_centres if c)
    out = []
    for i, (a, b) in enumerate(spans):
        y0 = (spans[i - 1][1] + a) / 2 if i > 0 else max(0.0, a - 60)
        y1 = (b + spans[i + 1][0]) / 2 if i + 1 < len(spans) else min(float(height), b + 60)
        out.append([int(round(y0)), int(round(y1))])
    return clean(out)


# ------------------------------------------------------------------ staves of a missing system
def even_staves(y0: float, y1: float, x0: int, x1: int, n: int, space: float) -> list:
    """n staves of 5 lines evenly spread in the band [y0, y1]: frames [x0, top, x1, bottom]."""
    n = max(1, int(n))
    h = 4.0 * float(space)
    out = []
    for k in range(n):
        cy = y0 + (y1 - y0) * (k + 0.5) / n
        out.append([int(x0), int(round(cy - h / 2)), int(x1), int(round(cy + h / 2))])
    return out


def find_staves(binary: np.ndarray, y0: int, y1: int, x0: int, x1: int, space: float) -> list:
    """Staves of the band [y0, y1] (between x0 and x1) that the detection missed (pale, broken,
    dotted lines): rows dark over at least 40 % of the width once the small holes are filled,
    grouped five by five at the usual staff space. Returns frames [x0, top, x1, bottom]."""
    import cv2
    if binary is None or space <= 0:
        return []
    h, w = binary.shape[:2]
    y0, y1 = max(0, int(y0)), min(h, int(y1))
    x0, x1 = max(0, int(x0)), min(w, int(x1))
    if y1 - y0 < 4 * space or x1 - x0 < 20 * space:
        return []
    crop = (binary[y0:y1, x0:x1] > 0).astype(np.uint8)
    k = max(3, int(round(space)))
    crop = cv2.morphologyEx(crop, cv2.MORPH_CLOSE, np.ones((1, k), np.uint8))
    frac = crop.mean(axis=1)
    rows = np.where(frac >= 0.40)[0]
    if rows.size == 0:
        return []
    # line centres: runs of dark rows
    lines = []
    start = prev = int(rows[0])
    for r in rows[1:]:
        r = int(r)
        if r > prev + 1:
            lines.append((start + prev) / 2 + y0)
            start = r
        prev = r
    lines.append((start + prev) / 2 + y0)
    out = []
    i = 0
    while i + 4 < len(lines):
        grp = lines[i:i + 5]
        gaps = np.diff(grp)
        if all(0.6 * space <= g <= 1.5 * space for g in gaps) and max(gaps) - min(gaps) <= 0.35 * space:
            out.append([x0, int(round(grp[0])), x1, int(round(grp[-1]))])
            i += 5
        else:
            i += 1
    return out


# ------------------------------------------------------------------ re-read keeping the corrections
def _mid(lines) -> float:
    ys = [float(v) for v in lines or []]
    return sum(ys) / len(ys) if ys else 0.0


def page_snapshot(score, page) -> dict:
    """Systems of a read page before a re-read: middles of their staves and the columns of the score
    read on each system (measure indices), with the measures of every part in those columns (the
    objects themselves, corrections and empty measures of the absent parts included)."""
    staves = list(getattr(page, "staves", None) or [])
    systems: dict = {}
    for st in staves:
        systems.setdefault(int(st.system), []).append(_mid(st.lines))
    cols: dict = {}
    for part in score.parts:
        for c, m in enumerate(part.measures):
            b = m.bbox
            if b is None or b.page != page.index or not (0 <= m.staff_index < len(staves)):
                continue
            cols.setdefault(int(staves[m.staff_index].system), set()).add(c)
    columns = {s: sorted(c) for s, c in cols.items()}
    measures = {s: {part.id: [part.measures[c] if c < len(part.measures) else None for c in cs]
                    for part in score.parts} for s, cs in columns.items()}
    sp = float(getattr(page, "staff_space", 0.0) or 0.0)
    if sp <= 0:
        gaps = [float(st.lines[k + 1]) - float(st.lines[k]) for st in staves for k in range(len(st.lines) - 1)]
        sp = median(gaps) if gaps else 20.0
    return {"page": page.index, "space": sp, "systems": {s: sorted(c) for s, c in systems.items()},
            "columns": columns, "measures": measures, "mids": [_mid(st.lines) for st in staves]}


def _contiguous(cs) -> bool:
    return bool(cs) and cs[-1] - cs[0] + 1 == len(cs)


def restore_unchanged(score, page, snap) -> int:
    """After the re-read of the page: each system whose staves are where they were (same number,
    middles within 1.5 staff spaces) and which has the same number of measures gets back its old
    columns in every part (corrections, instruments of the staves as they had been set). A part
    created by the re-read gets empty measures there. Returns the number of systems kept."""
    if not snap or snap.get("page") != page.index:
        return 0
    from .model import Event, Measure, renumber
    new = page_snapshot(score, page)
    sp = float(snap.get("space") or new["space"] or 20.0)
    new_mids = new["mids"]

    def new_staff(si: int) -> int:
        """Staff of the page now at the place of the old staff si (-1: none)."""
        olds = snap.get("mids") or []
        if not (0 <= si < len(olds)) or not new_mids:
            return -1
        k = min(range(len(new_mids)), key=lambda j: abs(new_mids[j] - olds[si]))
        return k if abs(new_mids[k] - olds[si]) <= 1.5 * sp else -1
    used = set()
    kept = 0
    for s_old, c_old in sorted(snap["systems"].items()):
        cols_old = snap["columns"].get(s_old) or []
        if not _contiguous(cols_old):
            continue
        match = None
        for s_new, c_new in sorted(new["systems"].items()):
            if s_new in used or len(c_new) != len(c_old):
                continue
            if all(abs(a - b) <= 1.5 * sp for a, b in zip(c_old, c_new)):
                match = s_new
                break
        if match is None:
            continue
        cols_new = new["columns"].get(match) or []
        if len(cols_new) != len(cols_old) or not _contiguous(cols_new):
            continue
        olds = snap["measures"][s_old]
        if any(len(part.measures) <= cols_new[-1] for part in score.parts):
            continue
        used.add(match)
        for part in score.parts:
            row = olds.get(part.id)
            for k, c in enumerate(cols_new):
                n = part.measures[c]
                o = row[k] if row is not None else None
                if o is None:
                    # part created by the re-read: empty here, as on the systems where it has no staff
                    o = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                    o.bbox = None
                elif o.bbox is not None and o.bbox.page == page.index:
                    j = new_staff(o.staff_index)
                    if j >= 0:
                        o.staff_index = j
                o.new_system = n.new_system
                o.new_page = n.new_page
                part.measures[c] = o
        kept += 1
        # staves given back to the instruments they had: no longer an uncertain assignment
        unc = getattr(page, "uncertain_systems", None)
        if unc and match in unc:
            unc.remove(match)
    if kept:
        renumber(score)
    return kept
