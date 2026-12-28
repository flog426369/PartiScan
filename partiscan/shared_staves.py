"""Several instruments on one staff for a while ("Vcl. K.B.": cello and double bass). It is entered by hand, system
by system. The content exists once, in the instrument that has the staff (the host); the others (the guests) have
no staff there, only the link (Score.shared_staves). Their measures are written when the score is exported or
played: see expanded()."""
from __future__ import annotations

import copy
from bisect import bisect_right
from dataclasses import dataclass

from .model import Direction, SharedStaff, attributes_memo, new_id
from .system_align import break_columns

# markings of the whole score: never repeated on the guests
SCORE_MARKS = ("tempo", "rehearsal", "movement", "segno", "coda")


@dataclass
class Span:
    """A group where it is now: measures first..last, host and guests as part indices."""
    share: SharedStaff
    first: int
    last: int
    host: int
    guests: list

    @property
    def members(self) -> list:
        return sorted([self.host, *self.guests])

    def has(self, mi: int) -> bool:
        return self.first <= mi <= self.last


def _has_staff(part, a: int, b: int) -> bool:
    return any(m.bbox is not None for m in part.measures[a:b + 1])


def _has_music(part, a: int, b: int) -> bool:
    return any(not e.is_rest for m in part.measures[a:b + 1] for e in m.events)


def _system_starts(score) -> list:
    n = len(score.parts[0].measures)
    return [0] + sorted(i for i in break_columns(score) if i < n)


def spans(score) -> list:
    """Groups in force, in the order of the measures. A guest that has received a staff or notes of its own on the
    system is left out: what is read there is never replaced."""
    shares = getattr(score, "shared_staves", None) or []
    if not shares or not score.parts or not score.parts[0].measures:
        return []
    starts, n = _system_starts(score), len(score.parts[0].measures)
    index = {p.id: k for k, p in enumerate(score.parts)}
    where: dict = {}
    out = []
    for s in shares:
        h = index.get(s.host)
        if h is None:
            continue
        if h not in where:
            where[h] = {m.id: i for i, m in enumerate(score.parts[h].measures)}
        cols = [where[h][x] for x in s.measures if x in where[h]]
        if not cols:
            continue
        a, b = min(cols), max(cols)
        if s.whole:
            # the group is that of the system: measures added to it or split since then included
            ka, kb = bisect_right(starts, a) - 1, bisect_right(starts, b) - 1
            a, b = starts[ka], (starts[kb + 1] if kb + 1 < len(starts) else n) - 1
        guests = [index[g] for g in s.guests if g in index and index[g] != h
                  and not _has_staff(score.parts[index[g]], a, b) and not _has_music(score.parts[index[g]], a, b)]
        if guests:
            out.append(Span(s, a, b, h, guests))
    return sorted(out, key=lambda x: (x.first, x.host))


def spans_on(score, m0: int, m1: int) -> list:
    return [s for s in spans(score) if s.first <= m1 and s.last >= m0]


def span_of(score, pi: int, m0: int, m1: int):
    """Group that part pi (host or guest) belongs to on the system, or None."""
    return next((s for s in spans_on(score, m0, m1) if pi == s.host or pi in s.guests), None)


def same_name(a: str, b: str) -> bool:
    """Names printed in front of two staves, one letter misread at most ("Vcl. K.B.", "Vc1. K.B.", "Vel. K.B.")."""
    a, b = ("".join(c for c in x.casefold() if c.isalnum()) for x in (a, b))
    if not a or a == b:
        return bool(a)
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    return len(a) == len(b) >= 4 and len(diff) == 1 and (
        not any(c.isdigit() for c in diff[0]) or set(diff[0]) in ({"1", "l"}, {"1", "i"}, {"0", "o"}))


# ------------------------------------------------------------------ grouping
def group(score, host: int, guests, m0: int, m1: int, split: bool = False) -> SharedStaff:
    """The guests play on the staff of the host on the system m0..m1. They must have no staff there."""
    parts = score.parts
    for g in guests:
        if g == host or _has_staff(parts[g], m0, m1) or _has_music(parts[g], m0, m1):
            raise ValueError("instrument déjà présent sur ce système")
    if not guests or not _has_staff(parts[host], m0, m1):
        raise ValueError("portée absente du système")
    ids = [parts[g].id for g in guests]
    drop(score, ids, m0, m1)
    old = next((s for s in spans_on(score, m0, m1) if s.host == host), None)
    if old is not None:
        old.share.guests += [x for x in ids if x not in old.share.guests]
        return old.share
    s = SharedStaff(host=parts[host].id, guests=ids, measures=[m.id for m in parts[host].measures[m0:m1 + 1]],
                    split=bool(split))
    score.shared_staves.append(s)
    return s


def drop(score, ids, m0: int, m1: int) -> int:
    """The instruments (part identifiers) leave their group on the system m0..m1. Without its host, a group ends."""
    ids, n = set(ids), 0
    for sp in spans_on(score, m0, m1):
        s = sp.share
        left = [] if s.host in ids else [g for g in s.guests if g not in ids]
        if left != s.guests:
            n += 1
            s.guests = left
    score.shared_staves = [s for s in score.shared_staves if s.guests]
    return n


def tidy(score) -> None:
    """After a change of the staves: groups whose host has lost its staff, or whose guests have received one,
    are forgotten."""
    if not getattr(score, "shared_staves", None):
        return
    keep = []
    for sp in spans(score):
        if _has_staff(score.parts[sp.host], sp.first, sp.last) or _has_music(score.parts[sp.host], sp.first, sp.last):
            sp.share.guests = [score.parts[g].id for g in sp.guests]
            keep.append(sp.share)
    score.shared_staves = keep


# ------------------------------------------------------------------ writing for each instrument
def expanded(score, fresh_ids: bool = True, only=None):
    """The score with the grouped measures written in each instrument (score itself if there is no group). The
    parts and measures concerned are copies, the others are shared: to be read, or copied before any change.
    fresh_ids: the copied elements receive their own identifiers; otherwise they keep those of the staff (playback:
    the note shown is that of the staff). only: the spans to write (all of them)."""
    found = spans(score) if only is None else only
    if not found:
        return score
    out = copy.copy(score)
    out.shared_staves = []
    out.parts = list(score.parts)
    for k in {k for s in found for k in s.members}:
        out.parts[k] = copy.copy(score.parts[k])
        out.parts[k].measures = list(score.parts[k].measures)
    edges: dict = {}
    with attributes_memo():
        for s in found:
            _write(score, out, s, fresh_ids)
            for g in s.guests:
                edges.setdefault(g, []).append((s.first, s.last))
    for g, runs in edges.items():
        for a, b in _joined(runs):
            _close(out.parts[g].measures, a, b)
        for i in sorted({i for a, b in runs for i in (a, b + 1)}):
            _drop_restated(out, out.parts[g], i)
    return out


def _drop_restated(score, part, i: int) -> None:
    """Clef and key signature already in force before measure i: not written again."""
    if not 0 < i < len(part.measures):
        return
    m = part.measures[i]
    clef, key = m.clef, m.key
    m.clef, m.key = None, None
    c0, k0, _t = score.attributes_at(part, i)
    m.clef = None if clef == c0 else clef
    m.key = None if key == k0 and not m.tone else key


def _joined(runs) -> list:
    out = []
    for a, b in sorted(runs):
        if out and a <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def _write(score, out, s: Span, fresh: bool) -> None:
    host, members = score.parts[s.host], s.members
    clef, key, _t = score.attributes_at(host, s.first)
    for g in s.guests:
        own, dst = score.parts[g], out.parts[g].measures
        last = min(s.last, len(dst) - 1, len(host.measures) - 1)
        for i in range(s.first, last + 1):
            src, m = host.measures[i], copy.copy(dst[i])
            for f in ("events", "directions", "bbox", "clef", "key", "multi_rest", "repeat_bars"):
                setattr(m, f, copy.deepcopy(getattr(src, f)))
            m.staff_index = src.staff_index
            m.directions = [d for d in m.directions if d.kind not in SCORE_MARKS]
            # marks of the whole score that this instrument carried on its hidden staff: kept
            m.directions += [copy.copy(d) for d in own.measures[i].directions if d.kind in SCORE_MARKS]
            if fresh:
                _new_ids(m)
            dst[i] = m
        dst[s.first].clef, dst[s.first].key = copy.deepcopy(clef), key
        if not fresh:
            _dynamic_in_force(host, dst[s.first], s.first)
        if last + 1 < len(dst):   # its own clef and key signature again after the group
            c, k, _t = score.attributes_at(own, last + 1)
            m = dst[last + 1] = copy.copy(dst[last + 1])
            m.clef = copy.deepcopy(c) if m.clef is None else m.clef
            m.key = k if m.key is None else m.key
    if s.share.split:
        for i in range(s.first, min(s.last, len(host.measures) - 1) + 1):
            h = out.parts[s.host].measures
            h[i] = copy.deepcopy(host.measures[i])
            for rank, k in enumerate(members):
                _keep_line(out.parts[k].measures[i], rank, len(members))


def _dynamic_in_force(host, m, first: int) -> None:
    """Playback: the guest starts at the level of the staff it joins."""
    start = {None, m.events[0].id if m.events else None}
    if any(d.kind == "dynamic" and d.event_id in start for d in m.directions):
        return
    last = next((d for x in reversed(host.measures[:first]) for d in reversed(x.directions) if d.kind == "dynamic"),
                None)
    if last is not None:
        m.directions.insert(0, Direction(kind="dynamic", value=last.value))


def _new_ids(m) -> None:
    new = {}
    for e in m.events:
        new[e.id] = new_id("r")
        e.id = new[e.id]
        for n in e.notes:
            new[n.id] = new_id("n")
            n.id = new[n.id]
    for d in m.directions:
        d.id = new_id("d")
        d.event_id = new.get(d.event_id, d.event_id)


def _keep_line(m, rank: int, count: int) -> None:
    """Notes of the instrument (rank 0: the highest one) when the instruments have different ones: its voice, or
    its note in the chords; a single note is played by all."""
    def pick(size):
        return 0 if size <= 1 else round(rank * (size - 1) / (count - 1))
    voices = sorted({e.voice for e in m.events})
    if len(voices) >= 2:
        v = voices[pick(len(voices))]
        gone = {x for e in m.events if e.voice != v for x in [e.id, *e.element_ids()]}
        m.events = [e for e in m.events if e.voice == v]
        m.directions = [d for d in m.directions if d.event_id not in gone]
        for e in m.events:
            e.voice, e.hidden = 1, False
        return
    for e in m.events:
        if len(e.notes) > 1:
            e.notes = [sorted(e.notes, key=lambda n: -n.pitch.midi())[pick(len(e.notes))]]


def _close(ms, a: int, b: int) -> None:
    """Edges of a passage copied into a guest: ties, slurs, hairpins and octave lines that came from before or
    went on after it with the other instrument stop at the edge."""
    b = min(b, len(ms) - 1)
    evs = [e for m in ms[a:b + 1] for e in m.events]
    before = ms[a - 1].events if a else []
    held = {n.pitch.midi() for e in before for n in e.notes if n.tie_start}
    for v in sorted({e.voice for e in evs}):
        line = [e for e in evs if e.voice == v and not e.is_rest]
        if not line:
            continue
        for n in line[0].notes:
            n.tie_stop = n.tie_stop and n.pitch.midi() in held
        for n in line[-1].notes:
            n.tie_start = False
        opened = []
        for e in line:
            for _ in range(e.slur_stop):
                if opened:
                    opened.pop()
                else:
                    e.slur_stop -= 1
            opened += [e] * e.slur_start
        for e in opened:   # the slur ends with the passage
            e.slur_start -= 1
            if e is not line[-1]:
                e.slur_start += 1
                line[-1].slur_stop += 1
    for kind in ("wedge", "octave"):
        start = None
        for m in ms[a:b + 1]:
            keep = []
            for d in m.directions:
                if d.kind == kind:
                    if not d.value.startswith("stop"):
                        start = d
                    elif start is None:
                        continue
                    else:
                        start = None
                keep.append(d)
            m.directions = keep
        if start is not None and ms[b].events:
            stop = "stop-15" if kind == "octave" and start.value.startswith("15") else "stop"
            ms[b].directions.append(Direction(kind=kind, value=stop, placement=start.placement, after=True,
                                              event_id=ms[b].events[-1].id))


def transfer(score, src, dst) -> None:
    """Part src replaced by part dst (both still in the score, measure for measure) in all the groups."""
    for s in getattr(score, "shared_staves", None) or []:
        if s.host == src.id:
            at = {m.id: i for i, m in enumerate(src.measures)}
            s.host = dst.id
            s.measures = [dst.measures[at[x]].id for x in s.measures if x in at]
        s.guests = [x for x in dict.fromkeys(dst.id if g == src.id else g for g in s.guests) if x != s.host]
    score.shared_staves = [s for s in getattr(score, "shared_staves", None) or [] if s.guests]


def transfer_host(score, span: Span, to: int) -> None:
    """The staff of the group has just been given to its member `to`."""
    s = span.share
    s.guests = [g for g in s.guests if g != score.parts[to].id]
    s.host = score.parts[to].id
    s.measures = [m.id for m in score.parts[to].measures[span.first:span.last + 1]]
    score.shared_staves = [x for x in score.shared_staves if x.guests]


# ------------------------------------------------------------------ kept on the pages, for their reading
# PageImage.grouped_systems: [[system, [[host, [guests], split, y of the staff or 0]]]], full names of the parts
def page_groups(page, system: int) -> list:
    return next((e[1] for e in (getattr(page, "grouped_systems", None) or []) if e and e[0] == system), [])


def set_page_groups(page, system: int, groups) -> None:
    rest = [e for e in (getattr(page, "grouped_systems", None) or []) if e and e[0] != system]
    page.grouped_systems = rest + ([[system, [list(g) for g in groups]]] if groups else [])


def rename_on_pages(pages, names: dict) -> None:
    for p in pages:
        if getattr(p, "grouped_systems", None):
            p.grouped_systems = [[e[0], [[names.get(g[0], g[0]), [names.get(x, x) for x in g[1]], *g[2:]]
                                         for g in e[1]]] for e in p.grouped_systems]


def _staff_box(part, a: int, b: int):
    return next((m.bbox for m in part.measures[a:b + 1] if m.bbox is not None), None)


def remember(score, page, system: int, m0: int, m1: int) -> None:
    """Groups of the measures m0..m1, kept for the next reading of the page."""
    out = []
    for s in spans_on(score, m0, m1):
        box = _staff_box(score.parts[s.host], m0, m1)
        out.append([score.parts[s.host].full_name(), [score.parts[g].full_name() for g in s.guests], s.share.split,
                    float(box.y + box.h / 2) if box is not None else 0.0])
    set_page_groups(page, system, out)


def restore(score, page_indices) -> int:
    """Pages just read: the groups kept on them are made again. The system is that of the same staff (its height on
    the page), otherwise the one of the same rank. Returns their number."""
    pages = {p.index: p for p in score.pages if p.index in set(page_indices) and getattr(p, "grouped_systems", None)}
    if not pages or not score.parts or not score.parts[0].measures:
        return 0
    starts, n = _system_starts(score), len(score.parts[0].measures)
    on_page: dict = {}
    for a, b in zip(starts, [x - 1 for x in starts[1:]] + [n - 1]):
        boxes = [m.bbox for p in score.parts for m in p.measures[a:b + 1] if m.bbox is not None]
        if boxes and boxes[0].page in pages:
            on_page.setdefault(boxes[0].page, []).append((a, b))
    names: dict = {}
    for k, p in enumerate(score.parts):
        names.setdefault(p.full_name(), k)
    done = 0
    for idx, page in pages.items():
        ranges = on_page.get(idx, [])
        for rank, groups in page.grouped_systems:
            for host, guests, split, *rest in groups:
                h, gs = names.get(host), [names[g] for g in guests if g in names]
                if h is None or not gs:
                    continue
                y = rest[0] if rest else 0
                fit = [r for r in ranges for bx in [_staff_box(score.parts[h], *r)]
                       if y and bx is not None and abs(bx.y + bx.h / 2 - y) <= bx.h]
                r = fit[0] if fit else (ranges[rank] if rank < len(ranges) else None)
                if r is None or any(s.host == h for s in spans_on(score, *r)):
                    continue
                try:
                    group(score, h, gs, *r, split=split)
                    done += 1
                except ValueError:   # read otherwise this time: the reading wins
                    continue
    return done
