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
"""
from __future__ import annotations

import os
from collections import Counter

from .model import Event, Measure, renumber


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


def misaligned_columns(score, pages=None) -> list:
    """Columns (measure indices) where parts hold measures read on different systems."""
    if os.environ.get("PS_NOSYSALIGN") or not applies(score):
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


def _pad(ref):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    if ref is not None:
        m.time = ref.time
        m.number = ref.number
    return m


def realign(score, pages=None) -> int:
    """Rebuilds the alignment of the parts on the systems when some columns mix systems.
    Returns the number of misaligned columns found (0: nothing changed)."""
    bad = misaligned_columns(score, pages)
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
    for k in order:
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
