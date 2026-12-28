"""Guard: the parts of a full score stay aligned on the systems of the pages.

In a full score, the k-th measure of every part is the same moment of the music: the
measures of one column must come from the same system of the same page. A part that has no
staff in a system (hidden staves: choir on two staves, organ alone…) receives empty rest
measures there, as many as the system has measures.

A step that changes the number of measures of a system only in the parts present on it (HOMR
re-cut of a line, a deletion in some parts only) leaves the absent parts with the old count:
everything that follows is shifted by one or more measures in those parts. This module
detects such columns and rebuilds the alignment system by system:

- every measure read on a page belongs to the system of its staff (page, system);
- empty measures added for alignment (no place on the page, rests only) are dropped and
  made again, as many as the system needs;
- a measure without a place on the page but with content (entered by hand) is kept, in the
  system of its column.

Inside a system, the measures of every staff also start at the same places. A barline seen on
some staves only (piano: one hand out of two) shifted the staff that lacks it up to the end of
the system: same_measures gives the staves the same measures as soon as a page is read,
shifted_columns finds the shifts in a score, and realign puts them right.
"""
from __future__ import annotations

from collections import Counter

from .model import BBox, Event, Measure, renumber


def _system_of(pages, m):
    """(page, system) of a measure read on a page, None for a measure without a place."""
    b = m.bbox
    if b is None or pages is None or not (0 <= b.page < len(pages)):
        return None
    sts = getattr(pages[b.page], "staves", None) or []
    si = getattr(m, "staff_index", 0)
    if not (0 <= si < len(sts)):
        return None
    sy = getattr(sts[si], "system", None)
    if sy is None:
        return None
    return (int(b.page), int(sy))


def _is_filler(m) -> bool:
    """Empty measure added to align a part (no place on the page, rests only, nothing else)."""
    if m.bbox is not None or m.directions or m.clef is not None or m.key is not None:
        return False
    if m.repeat_start or m.repeat_end or m.ending or m.ending_end or m.repeat_bars:
        return False
    if (m.barline_right or "regular") not in ("regular", ""):
        return False
    if any(getattr(e, "clef", None) is not None for e in m.events):
        return False
    return all(e.is_rest and not e.notes for e in m.events)


def applies(score) -> bool:
    """Full score of several parts (not parts in sequence, nor a separate part)."""
    if score is None or len(getattr(score, "parts", []) or []) < 2:
        return False
    if (getattr(score, "kind", "") or "") != "score":
        return False
    return (getattr(score, "project_type", "") or "") != "parts"


def break_columns(score) -> set:
    """Columns where a system starts (system or page break). In a full score, a break counts whatever the
    part that carries it: an instrument without a staff on a system may not have it, and the first
    instrument of the score is often one of them. Otherwise (parts in sequence): those of the first part."""
    parts = score.parts if applies(score) else score.parts[:1]
    return {mi for p in parts for mi, m in enumerate(p.measures) if mi and (m.new_system or m.new_page)}


def share_breaks(score) -> int:
    """Gives the system and page breaks to every part of a full score (see break_columns). Returns the
    number of columns completed."""
    if not applies(score):
        return 0
    done = 0
    page = None   # page of the last measure read
    cols = break_columns(score)
    for mi in range(max(len(p.measures) for p in score.parts)):
        ms = [p.measures[mi] for p in score.parts if mi < len(p.measures)]
        here = next((m.bbox.page for m in ms if m.bbox is not None), None)
        if mi in cols:
            turned = any(m.new_page for m in ms) or (page is not None and here is not None and here != page)
            if any(not m.new_system or m.new_page != turned for m in ms):
                done += 1
                for m in ms:
                    m.new_system, m.new_page = True, turned
        page = page if here is None else here
    return done


def misaligned_columns(score, pages=None) -> list:
    """Columns (measure indices) where parts hold measures read on different systems."""
    if not applies(score):
        return []
    pages = pages if pages is not None else getattr(score, "pages", None)
    if not pages:
        return []
    out = set()
    n = max(len(p.measures) for p in score.parts)
    first: dict = {}   # system → {part: first column}
    for mi in range(n):
        keys = set()
        for pi, p in enumerate(score.parts):
            if mi < len(p.measures):
                k = _system_of(pages, p.measures[mi])
                if k is not None:
                    keys.add(k)
                    first.setdefault(k, {}).setdefault(pi, mi)
        if len(keys) > 1:
            out.add(mi)
    # a system starts at the same column in every part that has a staff on it (a part may end it with empty
    # measures: staff where a barline was missed)
    for k, starts in first.items():
        cols = set(starts.values())
        if len(cols) > 1:
            out.update(range(min(cols), max(cols) + 1))
    return sorted(out)


# ---------------------------------------------------------------- measures of one system
def _end(m) -> int:
    return m.bbox.x + m.bbox.w


def _cut(ms: list, j: int, x: float) -> None:
    """Measure j cut in two at the abscissa x; each half takes the notes on its side."""
    m = ms[j]
    b, end = m.bbox, _end(m)
    new = Measure(barline_right=m.barline_right, repeat_end=m.repeat_end, ending_end=m.ending_end)
    new.staff_index = m.staff_index
    new.bbox = BBox(b.page, int(x), b.y, int(end - x), b.h)
    if len(m.events) == 1 and m.events[0].measure_rest:
        new.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]   # an empty measure on each side
    else:
        new.events = [e for e in m.events if e.bbox is not None and e.bbox.x + e.bbox.w / 2 >= x]
    right = {e.id for e in new.events}
    m.events = [e for e in m.events if e.id not in right]
    new.directions = [d for d in m.directions if d.event_id in right]
    m.directions = [d for d in m.directions if d.event_id not in right]
    left_out = getattr(m, "_tentative", None)
    if left_out:
        m._tentative = [t for t in left_out if t[0] < x]
        new._tentative = [t for t in left_out if t[0] >= x]
    for flag in ("_one_line", "_two_lines", "_open_end"):
        if hasattr(m, flag):
            setattr(new, flag, getattr(m, flag))
    if hasattr(m, "_open_end"):
        m._open_end = False
    m.barline_right, m.repeat_end, m.ending_end = "regular", False, ""
    m.bbox = BBox(b.page, b.x, b.y, int(x) - b.x, b.h)
    ms.insert(j + 1, new)


def _join(ms: list, j: int) -> None:
    """Measure j + 1 joined to measure j."""
    a, b = ms[j], ms[j + 1]
    if any(not e.is_rest for e in a.events + b.events):
        # the rest of an empty half would last a whole measure beside the notes of the other one
        a.events = [e for e in a.events + b.events if not e.measure_rest]
    else:
        a.events = a.events or b.events
    a.directions = a.directions + b.directions
    if getattr(b, "_tentative", None):
        a._tentative = list(getattr(a, "_tentative", None) or []) + b._tentative
    if hasattr(b, "_open_end"):
        a._open_end = b._open_end
    a.barline_right, a.repeat_end = b.barline_right, b.repeat_end
    a.ending_end = b.ending_end or a.ending_end
    a.time = a.time or b.time
    a.bbox = BBox(a.bbox.page, a.bbox.x, a.bbox.y, max(_end(a), _end(b)) - a.bbox.x, a.bbox.h)
    del ms[j + 1]


def _inside(ms: list, x: float, tol: float):
    """Index of the measure that x cuts, None if x is outside or too close to one of its ends."""
    return next((j for j, m in enumerate(ms) if m.bbox.x + tol < x < _end(m) - tol), None)


def _full(m, length) -> bool:
    from .timing import measure_quarters
    return any(e.measure_rest for e in m.events) or measure_quarters(m) == length


def _cut_is_right(having: list, lacking: list, x: float, tol: float, length) -> bool:
    """As many staves with the barline as without: the rhythm decides. In doubt the barline is kept (it is more often
    missed than invented)."""
    if length is None:
        return True
    from .timing import measure_quarters
    apart = together = 0
    for ms in having:
        j = next((j for j in range(1, len(ms)) if abs(ms[j].bbox.x - x) <= tol), None)
        if j is not None:
            apart += _full(ms[j - 1], length) + _full(ms[j], length)
            together += 2 * (measure_quarters(ms[j - 1]) + measure_quarters(ms[j]) == length)
    for ms in lacking:
        j = _inside(ms, x, tol)
        if j is not None:
            together += 2 * _full(ms[j], length)
            apart += 2 * (measure_quarters(ms[j]) == 2 * length)
    return apart >= together


def same_measures(lists: list, length=None) -> int:
    """lists: measures of each staff of one system, in the order of the line. Gives them the same barlines: one that is
    on some staves only is added to the others (measure cut there) or removed (measures joined), whichever most staves
    say, or the rhythm (length: quarter notes in a measure) when they are divided. Modifies the lists in place; returns
    the number of corrections."""
    lists = [ms for ms in lists if ms]
    if len(lists) < 2 or any(m.bbox is None for ms in lists for m in ms):
        return 0
    done = 0
    # rest of several measures (same frame repeated): as many measures on every staff
    frames: dict = {}
    for ms in lists:
        for x, n in Counter(m.bbox.x for m in ms).items():
            frames.setdefault(id(ms), {})[x] = n
    tol = max(3.0, sorted(ms[0].bbox.h for ms in lists)[len(lists) // 2] / 8.0)
    if any(n > 1 for f in frames.values() for n in f.values()):
        done += _same_long_rests(lists, frames, tol)
    # barlines, grouped by place
    places: list = []
    for x, k in sorted((m.bbox.x, k) for k, ms in enumerate(lists) for j, m in enumerate(ms)
                       if j and m.bbox.x != ms[j - 1].bbox.x):
        if places and x - places[-1][-1][0] <= tol:
            places[-1].append((x, k))
        else:
            places.append([(x, k)])
    shared = sum(1 for pl in places if len({k for _, k in pl}) > 1)
    if len(places) >= 4 and shared < 0.3 * len(places):
        return done     # staves of separate parts taken for a system: nothing in common
    for pl in places:
        here = {k for _, k in pl}
        if len(here) == len(lists):
            continue
        x = sorted(x for x, _ in pl)[len(pl) // 2]
        having = [ms for k, ms in enumerate(lists) if k in here]
        lacking = [ms for k, ms in enumerate(lists) if k not in here]
        # stroke read in the clef or the key signature: the other staves start there. (A barline just beyond the end of a
        # staff cut short by the scan has nothing to cut there.)
        opening = any(ms[0].bbox.x > x - tol for ms in lacking)
        votes = len(having) - len(lacking)
        if not opening and (votes > 0 or (votes == 0 and _cut_is_right(having, lacking, x, tol, length))):
            for ms in lacking:
                j = _inside(ms, x, tol)
                if j is not None and sum(m.bbox.x == ms[j].bbox.x for m in ms) == 1:
                    _cut(ms, j, x)
                    done += 1
        else:
            for ms in having:
                j = next((j for j in range(1, len(ms)) if abs(ms[j].bbox.x - x) <= tol), None)
                if j is not None and ms[j - 1].bbox.x != ms[j].bbox.x \
                        and sum(m.bbox.x == ms[j].bbox.x for m in ms) == 1 \
                        and sum(m.bbox.x == ms[j - 1].bbox.x for m in ms) == 1:
                    _join(ms, j - 1)
                    done += 1
    return done


def _same_long_rests(lists: list, frames: dict, tol: float) -> int:
    """A rest of several measures is expanded into as many measures of the same frame. The staves that share this frame
    get the same number of them: 1 if one of them has notes there, otherwise the most frequent number."""
    done = 0
    for x in sorted({x for f in frames.values() for x, n in f.items() if n > 1}):
        runs = []
        for ms in lists:
            run = [m for m in ms if abs(m.bbox.x - x) <= tol]
            if run:
                runs.append((ms, run))
        sizes = Counter(len(run) for _, run in runs)
        if len(runs) < 2 or len(sizes) == 1:
            continue
        notes = any(not e.is_rest for _, run in runs for m in run for e in m.events)
        size = 1 if notes else max(sizes, key=lambda n: (sizes[n], n))
        for ms, run in runs:
            at = next(i for i, m in enumerate(ms) if m is run[0])
            last = run[-1].barline_right, run[-1].repeat_end
            new = run[:size]
            while len(new) < size:
                m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                m.bbox, m.staff_index = run[0].bbox, run[0].staff_index
                new.append(m)
            if len(new) != len(run):
                run[-1].barline_right, run[-1].repeat_end = "regular", False
                new[-1].barline_right, new[-1].repeat_end = last
                new[0].multi_rest = size if size > 1 else 0
                for e in new[0].events:
                    if e.is_rest and e.multi_rest > 1:
                        e.multi_rest = size if size > 1 else 0
                ms[at:at + len(run)] = new
                done += 1
    return done


def on_systems(score) -> bool:
    """Parts read together, system by system: full score, or instrument written on several staves."""
    return applies(score) or (len(getattr(score, "parts", []) or []) > 1
                              and (getattr(score, "kind", "") or "") == "part"
                              and int(getattr(score, "staves_per_system", 0) or 0) == len(score.parts)
                              and (getattr(score, "project_type", "") or "") != "parts")


def shifted_columns(score, pages=None, inside=None) -> list:
    """Columns (measure indices) where a staff is shifted against another one of the same system: its measure is
    printed at the place of another column. The column before the shift, where the barline is missing, comes first. inside: pages
    (indices) to look at, None for all of them."""
    pages = pages if pages is not None else getattr(score, "pages", None)
    if not pages or not on_systems(score):
        return []
    lines: dict = {}   # system → {part: {column: measure}}
    for pi, p in enumerate(score.parts):
        for mi, m in enumerate(p.measures):
            k = _system_of(pages, m)
            if k is not None and (inside is None or k[0] in inside):
                lines.setdefault(k, {}).setdefault(pi, {})[mi] = m
    out = set()
    for parts in lines.values():
        if len(parts) < 2:
            continue
        # the staff whose barlines most of the others share is the reference
        starts = {pi: {mi: m.bbox.x for mi, m in ms.items()} for pi, ms in parts.items()}
        tol = {pi: 1.5 * next(iter(ms.values())).bbox.h / 8.0 for pi, ms in parts.items()}
        ref = max(starts, key=lambda a: sum(abs(x - starts[b].get(mi, -1e9)) <= tol[a]
                                            for b in starts if b != a for mi, x in starts[a].items()))
        first = min(starts[ref])
        for pi, cols in starts.items():
            if pi == ref:
                continue
            bad = [mi for mi, x in cols.items()
                   if mi > first and abs(x - starts[ref].get(mi, -1e9)) > tol[ref]
                   and any(c != mi and abs(x - y) <= tol[ref] for c, y in starts[ref].items())]
            bad += [mi for mi, x in starts[ref].items()
                    if mi > first and abs(x - cols.get(mi, -1e9)) > tol[ref]
                    and any(c != mi and abs(x - y) <= tol[ref] for c, y in cols.items())]
            if bad:
                out.update(range(max(first, min(bad) - 1), max(bad) + 1))
    return sorted(out)


def _pad(ref):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    if ref is not None:
        m.time = ref.time
        m.number = ref.number
    return m


def realign(score, pages=None, inside=None) -> int:
    """Rebuilds the alignment of the parts on the systems when some columns mix systems, or when
    a staff is shifted inside its system. inside: pages (indices) where the shifts inside a system
    are put right, None for all of them. Returns the number of misaligned columns found (0:
    nothing changed)."""
    shifted = shifted_columns(score, pages, inside)
    bad = sorted({*misaligned_columns(score, pages), *shifted})
    if not bad:
        return 0
    pages = pages if pages is not None else getattr(score, "pages", None)
    parts = score.parts
    n = max(len(p.measures) for p in parts)
    # system of each column: that of most parts having a read measure there
    col_key = []
    for mi in range(n):
        c = Counter(k for k in (_system_of(pages, p.measures[mi]) for p in parts if mi < len(p.measures))
                    if k is not None)
        col_key.append(c.most_common(1)[0][0] if c else None)
    # measures of each part, by system
    per_part = []
    for p in parts:
        groups: dict = {}
        last = (-1, -1)
        for mi, m in enumerate(p.measures):
            k = _system_of(pages, m)
            if k is None:
                if _is_filler(m):
                    continue   # made again below
                k = col_key[mi] if col_key[mi] is not None else last
            last = k
            groups.setdefault(k, []).append(m)
        per_part.append(groups)
    order = sorted({k for g in per_part for k in g})
    new_measures = [[] for _ in parts]
    uneven = {_system_of(pages, p.measures[mi]) for mi in shifted for p in parts if mi < len(p.measures)}
    for k in order:
        if k is not None and k in uneven:
            col = next(mi for mi in shifted if any(mi < len(p.measures) and _system_of(pages, p.measures[mi]) == k
                                                   for p in parts))
            for g in per_part:
                # (empty measure that only completed the line: made again below if the line still needs it)
                if any(m.bbox is not None for m in g.get(k, [])):
                    g[k] = [m for m in g[k] if m.bbox is not None or m.directions or m.clef is not None
                            or m.key is not None or any(e.notes for e in m.events)]
            same_measures([g[k] for g in per_part if g.get(k)], score.expected_quarters(parts[0], col))
        size = max(len(g.get(k, [])) for g in per_part)
        # reference part: the one with the most read measures in the system (barlines, time signature)
        ref = max(per_part, key=lambda g: sum(1 for m in g.get(k, []) if m.bbox is not None))
        ref_ms = ref.get(k, [])
        for pi, g in enumerate(per_part):
            ms = list(g.get(k, []))
            while len(ms) < size:
                j = len(ms)
                ms.append(_pad(ref_ms[j] if j < len(ref_ms) else None))
            if ms and ref_ms:
                first = ref_ms[0]
                if ms[0].bbox is None:
                    ms[0].new_system, ms[0].new_page = first.new_system, first.new_page
            new_measures[pi].extend(ms)
    for p, ms in zip(parts, new_measures):
        if ms:
            p.measures = ms
    # (same length everywhere: rests at the end)
    top = max(len(p.measures) for p in parts)
    for p in parts:
        while len(p.measures) < top:
            p.measures.append(_pad(None))
    renumber(score)
    return len(bad)


def describe(score, pages=None, limit: int = 3) -> str:
    """Short description of the misaligned measures, for a message."""
    bad = misaligned_columns(score, pages)
    if not bad:
        return ""
    nums = []
    for mi in bad[:limit]:
        m = next((p.measures[mi] for p in score.parts if mi < len(p.measures)), None)
        nums.append(m.number if m is not None else str(mi + 1))
    more = "…" if len(bad) > limit else ""
    return f"{len(bad)} mesure(s) mêlent des systèmes différents (mesures {', '.join(nums)}{more})"
