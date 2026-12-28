"""Two instruments of a full score that are one and the same (created twice: "Flute" read on a page,
"Fl." on another) merged into one. Condition: they never have a staff on the same page, so no
measure is lost. The one that stays keeps its name, its transposition and its settings, and
receives the staves of the other one, divisi staves included.

A horn or a trumpet in another key keeps the key of each passage: it becomes a change of key of
the instrument (Measure.tone). For the other instruments, the transposition of the one that stays
applies everywhere; the written notes never change."""
from __future__ import annotations

from dataclasses import dataclass

from . import dictionaries as dic
from . import tones as T
from .layout import extra_staff_name
from .model import renumber
from .shared_staves import rename_on_pages, spans, transfer
from .system_align import share_breaks


@dataclass
class MergeResult:
    systems: int        # systems received
    name: str           # instrument that stays
    old_name: str       # name of the one that disappeared
    tone_changes: int = 0


def section(ed, part) -> list:
    """The part and its divisi staves (those under it that carry its name), as [(staff number, part)]."""
    parts = ed.score.parts
    k = next((i for i, p in enumerate(parts) if p is part), -1)
    if k < 0:
        return []
    root, out = part.full_name(), [(1, part)]
    for q in parts[k + 1:]:
        r, n = ed.divisi_root(q.name)
        if n == 1 or r != root:
            break
        out.append((n, q))
    return out


def _index(sc, part) -> int:
    return next(i for i, p in enumerate(sc.parts) if p is part)


def _visible(part, a: int, b: int):
    return next((m.bbox for m in part.measures[a:b + 1] if m.bbox is not None), None)


def pages_of(ed, part) -> list[int]:
    """Pages (index) where the instrument has a staff, or shares that of another one."""
    out = {m.bbox.page for _n, p in section(ed, part) for m in p.measures if m.bbox is not None}
    k = next((i for i, p in enumerate(ed.score.parts) if p is part), -1)
    for s in spans(ed.score):
        if k in s.guests:
            out |= {m.bbox.page for m in ed.score.parts[s.host].measures[s.first:s.last + 1] if m.bbox is not None}
    return sorted(out)


def common_pages(ed, a, b) -> list[int]:
    pb = set(pages_of(ed, b))
    return [p for p in pages_of(ed, a) if p in pb]


def bases(ed) -> list:
    """Instruments of the score (without their divisi staves)."""
    return [p for p in ed.score.parts if ed.divisi_root(p.name)[1] == 1]


def duplicates(ed) -> list[tuple]:
    """Pairs of instruments with the same shown name, never on the same page: probably created twice.
    Unused instruments are left out (nothing to receive or to give)."""
    seen, out = {}, []
    for p in bases(ed):
        if pages_of(ed, p):
            seen.setdefault(p.shown_name().strip().casefold(), []).append(p)
    for group in seen.values():
        for i, a in enumerate(group):
            out += [(a, b) for b in group[i + 1:] if not common_pages(ed, a, b)]
    return out


def _keeps_tones(dst, src) -> bool:
    """The keys of src are real keys of the instrument (horn in E, then in F), not a misread one."""
    ins = src.instrument or src.name
    return ins == (dst.instrument or dst.name) and (ins in dic.TONE_SETS or T.has_changes(src) or T.has_changes(dst))


def _tones_by_measure(part, ranges) -> dict:
    """{measure: key} on the systems where the part has a staff."""
    out = {}
    for a, b in ranges:
        if _visible(part, a, b) is not None:
            for i in range(a, min(b + 1, len(part.measures))):
                out[i] = T.tone_at(part, i)
    return out


def _set_tones(part, wanted: dict) -> int:
    """Changes of key written again so that each measure of wanted has its key. Returns their number."""
    start = T.start_tone(part)
    cur = T.tone_id(start["key"], start["octave"])
    n = 0
    for i, m in enumerate(part.measures):
        m.tone = ""
        t = wanted.get(i)
        if t is None:
            continue
        tid = T.tone_id(t["key"], t["octave"])
        if tid != cur:
            m.tone = T.ensure_tone(part, {"key": t["key"], "octave": t["octave"]})
            cur = tid
            n += 1
    return n


def _carry_tone_through_rests(sc, part, wanted: dict) -> None:
    """Between two passages (no staff on the original), the instrument stays in the key of the last one:
    the written key signature of these rests follows; those of the staves read do not change."""
    n = len(part.measures)
    i = 0
    while i < n:
        if i in wanted:
            i += 1
            continue
        j = i
        while j + 1 < n and j + 1 not in wanted:
            j += 1
        own = sc.attributes_at(part, j + 1)[1] if j + 1 < n else None
        T.rewrite_keys(sc, part, i, j)
        if j + 1 < n:
            part.measures[j + 1].key = own
            _drop_restated(sc, part, j + 1)
        i = j + 1


def _place_before(ed, dst, src, others: list, ranges):
    """Part above which the instrument kept goes (None: at the end): it stays where it is, or takes the
    place of src if fewer staves of the pages are crossed there."""
    sc = ed.score
    at = []
    for ref in (dst, src):
        k = _index(sc, ref)
        at.append(sum(1 for p in sc.parts[:k] if any(p is q for q in others)))

    def crossed(rank):
        n = 0
        for a, b in ranges:
            box = _visible(dst, a, b)
            if box is None:
                continue
            for k, p in enumerate(others):
                other = _visible(p, a, b)
                if other is not None and other.page == box.page and (other.y < box.y) != (k < rank):
                    n += 1
        return n
    best = min(at, key=crossed)   # (equal: its own place, first)
    return others[best] if best < len(others) else None


def _drop_restated(sc, part, i: int) -> None:
    """Clef and key signature of measure i already in force before it: removed (they would be printed
    again, with a courtesy one at the end of the previous line)."""
    if not 0 < i < len(part.measures):
        return
    m = part.measures[i]
    clef, key = m.clef, m.key
    m.clef, m.key = None, None
    c0, k0, _ = sc.attributes_at(part, i)
    same = clef is not None and c0 is not None and \
        (clef.sign, clef.line, clef.octave_change) == (c0.sign, c0.line, c0.octave_change)
    m.clef = None if same else clef
    m.key = None if key == k0 and not m.tone else key


def _move_staff(ed, src, dst, ranges) -> list[int]:
    """Measures of src given to dst on the systems where src has a staff (dst has none there). Returns the
    first measure of each passage and the one that follows it."""
    sc = ed.score
    bounds = []
    for a, b in ranges:
        if _visible(src, a, b) is not None:
            ed._swap_range(_index(sc, src), _index(sc, dst), a, b)
            bounds += [a, b + 1]
    # markings carried by a hidden staff (change of movement…): kept
    for ms, md in zip(src.measures, dst.measures):
        if ms.directions:
            md.directions = list(md.directions) + list(ms.directions)
            ms.directions = []
    return bounds


def _remove(sc, part) -> None:
    """Part taken out of the score; the staff groups that began or ended with it follow its neighbour."""
    ids = [q.id for q in sc.parts]
    k = _index(sc, part)
    keep = []
    for g in sc.staff_groups:
        if g.first == part.id and g.last == part.id:
            continue
        if g.first == part.id and k + 1 < len(ids):
            g.first = ids[k + 1]
        if g.last == part.id and k > 0:
            g.last = ids[k - 1]
        keep.append(g)
    sc.staff_groups = keep
    sc.parts.pop(k)


def _rename_marks(sc, old: str, new: str) -> None:
    """Names kept on the pages (staves set by hand, cells checked)."""
    if old == new:
        return
    rename_on_pages(sc.pages, {old: new})
    for p in sc.pages:
        p.forced_systems = [[e[0], [("+" if x.startswith("+") else "") + new if x.lstrip("+") == old else x
                                    for x in e[1]]] for e in (p.forced_systems or []) if e]
        p.checked_cells = [[e[0], new] if len(e) == 2 and e[1] == old else list(e) for e in (p.checked_cells or [])]


def _forget_in_choices(sc, src) -> None:
    """Instruments validated before the reading, used again when everything is read again: without src."""
    specs = (getattr(sc, "layout_choices", None) or {}).get("specs") or []

    def name(d):
        return f"{d.get('name', '')} {d.get('number', '')}".strip()
    hits = [k for k, d in enumerate(specs) if name(d) == src.full_name()]
    left = sum(1 for p in sc.parts if p.full_name() == src.full_name())
    if hits and len(hits) > left:
        # (same name: the last one goes, the first one stays for the instrument kept)
        sc.layout_choices = dict(sc.layout_choices, specs=[d for k, d in enumerate(specs) if k != hits[-1]])


def check(ed, dst, src) -> None:
    """ValueError if the two instruments cannot be merged: they have a staff on the same page."""
    if dst is src or not section(ed, dst) or not section(ed, src):
        raise ValueError("Deux instruments différents de la partition sont nécessaires.")
    both = common_pages(ed, dst, src)
    if both:
        raise ValueError("Ces deux instruments ont chacun une portée sur la même page : "
                         + ", ".join(str(p + 1) for p in both))


def merge(ed, dst, src) -> MergeResult:
    """src merged into dst, in one undo step. ValueError if they have a staff on the same page."""
    sc = ed.score
    check(ed, dst, src)
    ed._snapshot("Fusion d'instruments", marks=True)
    batch, ed._batch = ed._batch, True
    try:
        keys = T.piece_keys(sc)   # key signatures of the piece, before anything moves
        ranges = ed.system_ranges()
        n_sys = sum(1 for a, b in ranges if any(_visible(p, a, b) is not None for _n, p in section(ed, src)))
        res = MergeResult(n_sys, dst.full_name(), src.full_name())
        s_dst, s_src = dict(section(ed, dst)), dict(section(ed, src))
        others = [p for p in sc.parts if not any(p is q for q in [*s_dst.values(), *s_src.values()])]
        tones: dict = {}
        if _keeps_tones(dst, src):
            for s in (s_dst, s_src):
                for n, p in s.items():
                    tones.setdefault(n, {}).update(_tones_by_measure(p, ranges))
        # divisi staves that the instrument kept does not have: they simply change section
        for n, p in s_src.items():
            if n not in s_dst:
                p.name, p.number = extra_staff_name(dst.full_name(), n, dst.instrument), ""
                for f in ("instrument", "instrument_key", "octave", "transpose_chromatic", "transpose_diatonic",
                          "staff_lines", "no_key"):
                    setattr(p, f, getattr(dst, f))
                p.tones = [dict(t) for t in dst.tones]
                s_dst[n] = p
        bounds = {n: _move_staff(ed, p, s_dst[n], ranges) for n, p in s_src.items() if s_dst[n] is not p}
        ref = _place_before(ed, dst, src, others, ranges)
        dst.labels = list(dst.labels) + [x for x in src.labels if x not in dst.labels]
        share_breaks(sc)   # system and page breaks carried by the part that goes: given to all
        for n, p in s_src.items():
            if s_dst[n] is not p:
                transfer(sc, p, s_dst[n])
                _remove(sc, p)
        k = len(others) if ref is None else next(i for i, p in enumerate(others) if p is ref)
        sc.parts[:] = others[:k] + [p for _n, p in sorted(s_dst.items(), key=lambda t: t[0])] + others[k:]
        for n, wanted in tones.items():
            made = _set_tones(s_dst[n], wanted)
            if made:
                _carry_tone_through_rests(sc, s_dst[n], wanted)
            res.tone_changes = max(res.tone_changes, made)
            T.follow_piece(sc, s_dst[n], keys)   # each passage in the key its staff was written in
        for n, p in s_dst.items():
            for i in bounds.get(n, []):
                _drop_restated(sc, p, i)
        _rename_marks(sc, res.old_name, res.name)
        _forget_in_choices(sc, src)
        for p in s_dst.values():
            ed._finish(_index(sc, p), range(len(p.measures)))
        renumber(sc)
    finally:
        ed._batch = batch
    ed.selection = None
    ed.extra = []
    return res

