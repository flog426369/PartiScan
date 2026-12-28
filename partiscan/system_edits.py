"""Systems of a page corrected by hand: the operations of the systems tools (Page tab of
Recognition mode), and the re-read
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


def cover(bands, drawn, mids) -> list:
    """Bands that also hold the staves drawn by hand (drawn: their middles; mids: those of all the staves read).
    A staff drawn outside every band would be left out by the reading: the band of the nearest staff goes as
    far as it, the staves in between included."""
    bands = [sorted(b) for b in bands]
    for y in drawn:
        if not bands or band_at(bands, y) >= 0:
            continue
        held = [(abs(m - y), i) for m in mids if (i := band_at(bands, m)) >= 0]
        if not held:
            continue
        i = min(held)[1]
        below = y > bands[i][1]
        # halfway to the next staff beyond it, not on the neighbouring system
        beyond = [m for m in mids if (m > y if below else m < y)]
        edge = (y + (min(beyond) if below else max(beyond))) / 2 if beyond else y + (20 if below else -20)
        for a, b in (b_ for j, b_ in enumerate(bands) if j != i):
            if below and a > y:
                edge = min(edge, a - 1)
            elif not below and b < y:
                edge = max(edge, b + 1)
        bands[i][1 if below else 0] = int(round(edge))
    return bands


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
    snap["kept"] = {}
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
        snap.setdefault("kept", {})[s_old] = match   # (old system → new one: checks kept, _restore_checks)
        # staves given back to the instruments they had: no longer an uncertain assignment
        unc = getattr(page, "uncertain_systems", None)
        if unc and match in unc:
            unc.remove(match)
    if kept:
        renumber(score)
    return kept


# ------------------------------------------------------------------ systems made of chosen staves
# Page tab of Recognition mode: a system is chosen, then staves are given to it. The staves are
# dicts with "mid" (middle of the staff) and "removed" (ignored); the bands are rebuilt from the
# staves of each system, so that a staff that belongs to no system stays outside every band.
def active_order(staves) -> list:
    """Indices of the staves that are read (not ignored), top to bottom."""
    return sorted((k for k, st in enumerate(staves) if not st.get("removed")), key=lambda k: staves[k]["mid"])


def staff_groups(staves, bands) -> list:
    """Staves (indices, top to bottom) of each band; [] for a band without a staff."""
    out = [[] for _ in bands]
    for k in active_order(staves):
        cy = staves[k]["mid"]
        for g, (y0, y1) in zip(out, bands):
            if min(y0, y1) <= cy <= max(y0, y1):
                g.append(k)
                break
    return out


def _runs(group, order) -> list:
    """A group cut into runs of staves that follow one another on the page (a system cannot leave a
    staff of another system between two of its own)."""
    pos = {k: i for i, k in enumerate(order)}
    ks = sorted((k for k in group if k in pos), key=lambda k: pos[k])
    out = []
    for k in ks:
        if out and pos[k] == pos[out[-1][-1]] + 1:
            out[-1].append(k)
        else:
            out.append([k])
    return out


def bands_for(groups, staves, height: float, space: float) -> list:
    """Bands of the systems given by their staves: each band goes halfway to the nearest staff that
    is not its own (above and below), or 4 staff spaces beyond its outer staves at the page edge."""
    order = active_order(staves)
    mids = [staves[k]["mid"] for k in order]
    pos = {k: i for i, k in enumerate(order)}
    runs = []
    for g in groups:
        runs += _runs(g, order)
    runs.sort(key=lambda r: pos[r[0]])
    out = []
    for r in runs:
        i0, i1 = pos[r[0]], pos[r[-1]]
        y0 = (mids[i0 - 1] + mids[i0]) / 2 + 1 if i0 > 0 else max(0.0, mids[i0] - 4 * space)
        y1 = (mids[i1] + mids[i1 + 1]) / 2 if i1 + 1 < len(mids) else min(float(height), mids[i1] + 4 * space)
        out.append([int(round(y0)), int(round(y1))])
    return clean(out)


def _span(group, order) -> list:
    """Staves from the highest to the lowest of the group, those in between included."""
    pos = {k: i for i, k in enumerate(order)}
    ps = [pos[k] for k in group if k in pos]
    return order[min(ps):max(ps) + 1] if ps else []


def assign(staves, bands, sel, target: int, height: float, space: float):
    """Chosen staves given to system "target". The staves between them and the system come too (a
    system is a run of staves). An ignored staff that is chosen is read again. Returns (staves,
    bands, index of the system, staves that came in between)."""
    staves = [dict(st) for st in staves]
    sel = [k for k in sel if 0 <= k < len(staves)]
    if not sel or not (0 <= target < len(bands)):
        return staves, [list(b) for b in bands], target, []
    for k in sel:
        staves[k]["removed"] = False
    groups = staff_groups(staves, bands)
    order = active_order(staves)
    want = set(groups[target]) | set(sel)
    tgt = _span(want, order)
    extra = [k for k in tgt if k not in want]
    groups = [[k for k in g if k not in tgt] for g in groups]
    groups[target] = tgt
    new = bands_for(groups, staves, height, space)
    i = band_at(new, staves[tgt[0]]["mid"]) if tgt else -1
    return staves, new, i, extra


def new_system(staves, bands, sel, height: float, space: float):
    """Chosen staves made into a system of their own (taken from their systems; those in between
    come too). Returns (staves, bands, index of the new system, staves that came in between)."""
    staves = [dict(st) for st in staves]
    sel = [k for k in sel if 0 <= k < len(staves)]
    if not sel:
        return staves, [list(b) for b in bands], -1, []
    for k in sel:
        staves[k]["removed"] = False
    groups = staff_groups(staves, bands)
    order = active_order(staves)
    tgt = _span(sel, order)
    extra = [k for k in tgt if k not in sel]
    groups = [[k for k in g if k not in tgt] for g in groups] + [tgt]
    new = bands_for(groups, staves, height, space)
    return staves, new, band_at(new, staves[tgt[0]]["mid"]), extra


def ignore(staves, bands, sel, height: float, space: float):
    """Chosen staves ignored (a staff added by hand is removed), or all read again when they were
    all ignored. A staff read again joins the system around it. Returns (staves, bands)."""
    sel = [k for k in sel if 0 <= k < len(staves)]
    if not sel:
        return [dict(st) for st in staves], [list(b) for b in bands]
    groups = staff_groups(staves, bands)
    back = all(staves[k].get("removed") for k in sel)
    out = []
    for k, st in enumerate(staves):
        st = dict(st)
        if k in sel:
            if back:
                st["removed"] = False
            elif st.get("manual"):
                st = None
            else:
                st["removed"] = True
        out.append(st)
    keep = [k for k, st in enumerate(out) if st is not None]
    new_k = {k: i for i, k in enumerate(keep)}
    staves2 = [out[k] for k in keep]
    groups = [[new_k[k] for k in g if k in new_k and not staves2[new_k[k]].get("removed")] for g in groups]
    if back:
        # staff read again: in the system whose band holds it, otherwise that of the nearest staff
        for k in sel:
            if k not in new_k:
                continue
            i = band_at(bands, staves[k]["mid"])
            if i < 0:
                near = [(abs(staves2[j]["mid"] - staves[k]["mid"]), gi) for gi, g in enumerate(groups) for j in g]
                i = min(near)[1] if near else -1
            if i >= 0:
                groups[i].append(new_k[k])
    return staves2, bands_for(groups, staves2, height, space)


def delete_system(staves, bands, i: int, height: float, space: float):
    """System i recognised by mistake: its staves are ignored, those added by hand removed. Returns
    (staves, bands)."""
    if not (0 <= i < len(bands)):
        return [dict(st) for st in staves], [list(b) for b in bands]
    groups = staff_groups(staves, bands)
    gone = set(groups[i])
    # (a staff added by hand goes away, as in ignore: kept on the page, it would be read all the same)
    keep = [k for k, st in enumerate(staves) if not (k in gone and st.get("manual"))]
    new_k = {k: j for j, k in enumerate(keep)}
    staves = [dict(staves[k], removed=True) if k in gone else dict(staves[k]) for k in keep]
    groups = [[new_k[k] for k in g] for j, g in enumerate(groups) if j != i]
    return staves, bands_for(groups, staves, height, space)


def changed_systems(staves, bands, read_systems, space: float):
    """Systems changed since the reading of the page. read_systems: middles of the staves of each
    system read ({system: [middles]}). Returns (indices of the bands changed, number of systems read
    that no longer exist as they were)."""
    groups = staff_groups(staves, bands)
    olds = [sorted(v) for _s, v in sorted((read_systems or {}).items())]
    used = set()
    changed = []
    for i, g in enumerate(groups):
        if not g:
            continue
        mids = sorted(staves[k]["mid"] for k in g)
        hit = next((j for j, o in enumerate(olds) if j not in used and len(o) == len(mids)
                    and all(abs(a - b) <= 1.5 * space for a, b in zip(o, mids))), None)
        if hit is None:
            changed.append(i)
        else:
            used.add(hit)
    return changed, len(olds) - len(used)


# ------------------------------------------------------------------ re-read of the changed systems only
def skip_plan(score, page, groups_mids, space: float) -> list:
    """Systems of a read page that stay as they are after a change of the systems (same staves):
    they are not re-read. groups_mids: middles of the staves of each system after the change.
    Returns [{"mids": middles of its staves, "bars": [[x, width, number of measures]]}] (the
    measures read, at their place on the page); the reading puts back their measures as they were."""
    snap = page_snapshot(score, page)
    sp = float(space or snap.get("space") or 20.0)
    plan = []
    for s, mids in sorted(snap["systems"].items()):
        mids = sorted(mids)
        if not any(len(g) == len(mids) and all(abs(a - b) <= 1.5 * sp for a, b in zip(sorted(g), mids))
                   for g in groups_mids):
            continue
        cols = snap["columns"].get(s) or []
        if not _contiguous(cols):
            continue
        bars = None
        for part in score.parts:
            ms = [part.measures[c] for c in cols if c < len(part.measures)]
            if len(ms) != len(cols) or any(m.bbox is None or m.bbox.page != page.index for m in ms):
                continue
            bars = []
            for m in ms:
                if bars and bars[-1][0] == m.bbox.x and bars[-1][1] == m.bbox.w:
                    bars[-1][2] += 1          # multi-measure rest: measures at the same place
                else:
                    bars.append([int(m.bbox.x), int(m.bbox.w), 1])
            break
        if bars:
            plan.append({"mids": mids, "bars": bars})
    return plan
