"""Two staves of a keyboard or a harp read together.

A line of music written on two staves often shares its rhythm between them: the two hands alternate under one
beam, drawn between the staves. Read alone, each staff only has some of the notes, with nothing that tells when
they are played, and its measures are too short. HOMR can read the two staves in one image: it then gives the
notes of both hands in the order they are played.

This module takes that reading and makes two ordinary lines out of it, one per staff: where the other hand plays
under the common beam, the staff gets a hidden rest. A measure is only given when it is sure:

- something always sounds, or a rest is printed, on one of the two staves, up to the end of the measure;
- a staff that is silent while the other one plays has no printed rest: this is accepted only in a measure
  where a stem or a beam joins the two staves on the original, or where the line passes once from
  one staff to the other;
- notes that HOMR puts together although they follow one another (the heads of the two hands almost touch) are
  separated only when this gives the measure its exact length.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import combinations
from typing import Optional

import numpy as np

MAX_TRIES = 600     # groupings tried for one measure


# ---------------------------------------------------------------- which staves go together
def staff_pairs(score, lines: dict, system_of) -> list:
    """[(key of the upper staff, key of the lower staff)] of the keyboards and harps, among the staff lines
    read ({(page, staff index): [(part, measure, frame)]}). system_of(page, staff index) → system."""
    from ..layout import MULTI_STAFF, extra_staff_root, is_grand_staff_extra
    out = []
    used = set()
    by_part = {}
    for key, ms in lines.items():
        by_part.setdefault((key[0], system_of(*key), ms[0][0]), key)
    for (pg, sy, pi), up in sorted(by_part.items(), key=lambda t: (t[0][0], t[1][1])):
        low = by_part.get((pg, sy, pi + 1))
        if up in used or low is None or low[1] != up[1] + 1:
            continue
        a, b = score.parts[pi], score.parts[pi + 1]
        if a.instrument not in MULTI_STAFF or not is_grand_staff_extra(b.name):
            continue
        ra, na = extra_staff_root(a.name)
        rb, nb = extra_staff_root(b.name)
        if nb != na + 1 or rb not in (ra, a.full_name()):
            continue
        out.append((up, low))
        used |= {up, low}
    return out


def joined_staves(gray: np.ndarray, upper, lower) -> bool:
    """A stem or a beam goes from one staff to the other in this measure (upper, lower: frames of the measure
    on the two staves). The barlines, at the ends of the measure, do not count, nor the wavy line of an
    arpeggio."""
    import cv2
    sp = max(4.0, (upper.h + lower.h) / 16.0)      # a frame goes two spaces beyond the staff, above and below
    y0, y1 = int(upper.y + upper.h - 1.6 * sp), int(lower.y + 1.6 * sp)
    x0 = int(max(upper.x, lower.x) + 0.8 * sp)
    x1 = int(min(upper.x + upper.w, lower.x + lower.w) - 0.8 * sp)
    if y1 - y0 < sp or x1 - x0 < sp:
        return False
    ink = (gray[y0:y1, x0:x1] < 140).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    for k in range(1, n):
        if stats[k, cv2.CC_STAT_TOP] > 0 or stats[k, cv2.CC_STAT_TOP] + stats[k, cv2.CC_STAT_HEIGHT] < y1 - y0:
            continue
        comp = lab == k
        # stem: ink on the same column over a good part of the height (the wavy line changes column)
        best = 0
        for j in range(max(0, stats[k, cv2.CC_STAT_LEFT]), stats[k, cv2.CC_STAT_LEFT] + stats[k, cv2.CC_STAT_WIDTH]):
            col = np.flatnonzero(~comp[:, j])
            edges = np.concatenate(([-1], col, [comp.shape[0]]))
            best = max(best, int(np.diff(edges).max()) - 1)
        if best >= max(1.2 * sp, 0.4 * (y1 - y0)):
            return True
    return False


# ---------------------------------------------------------------- reading of the two staves → measures
@dataclass
class _Group:
    """Symbols that HOMR gives together."""
    symbols: list

    def timed(self, side: Optional[str] = None) -> list:
        return [s for s in self.symbols if s.rhythm.startswith(("note", "rest")) and _length(s) > 0
                and (side is None or _side(s) == side)]

    def sides(self) -> set:
        return {_side(s) for s in self.timed()}


@dataclass
class _Timed:
    """A measure with the time of its groups."""
    groups: list
    starts: list
    end: Fraction
    spans: dict = field(default_factory=dict)    # side -> [(start, end)]


@dataclass
class Seen:
    """What is known of a measure besides the reading of the two staves in one image."""
    expected: Fraction                  # length, in quarter notes
    joined: bool = False                # a stem or a beam joins the staves: one hand may be silent without a rest
    counts: Optional[tuple] = None      # number of chords on (upper, lower) seen by HOMR on each staff read alone
    places: Optional[tuple] = None      # x of the chords seen by PartiScan on (upper, lower)
    space: float = 1.0                  # staff space, for the places
    rests: bool = False                 # HOMR sees a rest on one of the staves read alone


def _side(s) -> str:
    return "lower" if (s.position or "").startswith("lower") else "upper"


def _length(s) -> Fraction:
    """In quarter notes; 0 for a grace note."""
    if "G" in s.rhythm or s.rhythm.endswith("m"):
        return Fraction(0)
    return Fraction(s.get_duration().fraction) * 4


def _groups(syms) -> list:
    out, joined = [], False
    for s in syms:
        if s.rhythm == "chord":
            joined = True
            continue
        if out and joined:
            out[-1].symbols.append(s)
        else:
            out.append(_Group([s]))
        joined = False
    return out


def _is_bar(g: _Group) -> bool:
    return any("barline" in s.rhythm or s.rhythm.startswith("repeat") for s in g.symbols)


def _measures(syms) -> list:
    out, cur = [], []
    for g in _groups(syms):
        cur.append(g)
        if _is_bar(g):
            out.append(cur)
            cur = []
    if any(g.timed() or any(s.rhythm == "measureRest" for s in g.symbols) for g in cur):
        out.append(cur)
    return out


def _whole_rests(groups: list) -> list:
    """A staff that only has rests is silent during the whole measure, whatever the value HOMR gives them."""
    for side in ("upper", "lower"):
        own = [s for g in groups for s in g.timed(side)]
        if not own or any(s.rhythm.startswith("note") for s in own):
            continue
        out, done = [], False
        for g in groups:
            left = [s for s in g.symbols if not any(s is x for x in own)]
            if len(left) < len(g.symbols) and not done:
                rest = copy.copy(own[0])
                rest.rhythm, rest._duration = "measureRest", None
                out.append(_Group([rest]))
                done = True
            if left:
                out.append(_Group(left))
        groups = out
    return groups


def _time(groups: list, expected: Fraction) -> _Timed:
    """Times of the groups: a group starts when the shortest note still sounding ends, and not before the notes
    of its own voices have ended (as HOMR counts)."""
    t = Fraction(0)
    sounding: list = []
    free: dict = {}
    starts, spans, end = [], {"upper": [], "lower": []}, Fraction(0)
    for g in groups:
        notes = g.timed()
        for s in g.symbols:
            if s.rhythm == "measureRest":
                spans[_side(s)].append((Fraction(0), expected))
                end = expected
        if not notes:
            starts.append(t)
            continue
        t = max([t] + [free.get(s.position, Fraction(0)) for s in notes])
        starts.append(t)
        shortest: dict = {}
        for s in notes:
            d = _length(s)
            shortest[s.position] = min(d, shortest.get(s.position, d))
            sounding.append(t + d)
            spans[_side(s)].append((t, t + d))
            end = max(end, t + d)
        for pos, d in shortest.items():
            free[pos] = t + d
        t = min(e for e in sounding if e > t)
        sounding = [e for e in sounding if e > t]
    return _Timed(groups, starts, end, spans)


def _holes(spans: list, end: Fraction) -> list:
    """[(start, end)] where nothing is written, up to the end of the measure."""
    out, t = [], Fraction(0)
    for a, b in sorted(spans):
        if a > t:
            out.append((t, a))
        t = max(t, b)
    if t < end:
        out.append((t, end))
    return out


def _fits(m: _Timed, seen: Seen) -> bool:
    """The measure has its exact length, and a staff is silent without a rest only if the staves are joined, or if
    the line passes once from one staff to the other and PartiScan sees as many chords (a missed chord or a wrong
    value must not become a rest)."""
    if m.end != seen.expected or _holes(m.spans["upper"] + m.spans["lower"], seen.expected):
        return False
    up, low = (_holes(m.spans[side], seen.expected) for side in ("upper", "lower"))
    if seen.joined or not (up or low):
        return True
    if len(up) != 1 or len(low) != 1:
        return False
    start, end = sorted(up + low)
    return start[0] == 0 and start[1] == end[0] and end[1] == seen.expected and seen.places is not None and sum(_chords(m)) == sum(len(p) for p in seen.places)


def _confirmed(m: _Timed, seen: Seen) -> bool:
    """Each staff has as many chords as in one of the other readings (nothing to compare: accepted)."""
    others = [c for c in (seen.counts, seen.places and tuple(len(p) for p in seen.places)) if c]
    return not others or sum(_chords(m)) == sum(others[-1]) or \
        all(any(n == c[k] for c in others) for k, n in enumerate(_chords(m)))


def _separated(groups: list, chosen: set, first: str) -> list:
    """The chosen groups cut in two, one per staff: the hand that did not play just before comes first
    (first: hand that comes first when nothing tells it)."""
    out = []
    last = None
    for k, g in enumerate(groups):
        if k in chosen:
            a = ({"upper": "lower", "lower": "upper"}[last] if last else first)
            parts = [[s for s in g.symbols if _side(s) == a], [s for s in g.symbols if _side(s) != a]]
            out += [_Group(p) for p in parts]
            last = _side(parts[1][0])
            continue
        out.append(g)
        sides = g.sides()
        if sides:
            last = sides.pop() if len(sides) == 1 else None
    return out


def _chords(m: _Timed) -> tuple:
    """Number of chords of the measure on (upper staff, lower staff)."""
    return tuple(sum(1 for g in m.groups if any(s.rhythm.startswith("note") for s in g.timed(side)))
                 for side in ("upper", "lower"))


def _out_of_place(m: _Timed, seen: Seen) -> Optional[int]:
    """Number of chords whose time does not agree with their place on the original: one above the other when they
    are played together, from left to right otherwise. None if PartiScan does not see the same chords."""
    if not seen.places or _chords(m) != tuple(len(p) for p in seen.places):
        return None
    left = {side: list(p) for side, p in zip(("upper", "lower"), seen.places)}
    n = 0
    last = None
    for g in m.groups:
        xs = [left[side].pop(0) for side in ("upper", "lower")
              if any(s.rhythm.startswith("note") for s in g.timed(side))]
        if not xs:
            continue
        n += len(xs) == 2 and abs(xs[0] - xs[1]) > 0.6 * seen.space
        n += last is not None and min(xs) < last + 0.4 * seen.space
        last = max(xs)
    return n


# length in quarter notes → value given by HOMR, for a run of equal notes (triplets and sextuplets included)
_EVEN = {Fraction(1): "4", Fraction(2, 3): "6", Fraction(1, 2): "8", Fraction(1, 3): "12", Fraction(1, 4): "16",
         Fraction(1, 6): "24", Fraction(1, 8): "32", Fraction(1, 12): "48"}
_WRITTEN = {"6": "4", "12": "8", "24": "16", "48": "32"}      # triplet → value written


def _run_order(groups: list, seen: Seen) -> Optional[list]:
    """Sides that play one after the other in a run of equal notes shared by the two hands, from the places of the
    chords on the original: ["lower", "upper", "lower"…]; "both" where they play together. None if unknown."""
    if not seen.counts or not seen.places or min(seen.counts) < 1:
        return None
    if tuple(len(p) for p in seen.places) == tuple(seen.counts):
        out: list = []
        last = None
        for x, side in sorted([(x, "upper") for x in seen.places[0]] + [(x, "lower") for x in seen.places[1]]):
            if out and x - last <= 0.4 * seen.space and out[-1] not in ("both", side):
                out[-1] = "both"
                continue
            out.append(side)
            last = x
        return out
    # a chord that PartiScan did not see, or one too many: the hands alternate, if the chords of each staff that
    # are seen agree with it, and HOMR tells which hand comes first
    up, low = seen.counts
    if abs(up - low) > 1 or min(up, low) < 3 or \
            any(abs(len(p) - c) > 1 for p, c in zip(seen.places, seen.counts)):
        return None
    first = next((g for g in groups if any(s.rhythm.startswith("note") for s in g.symbols)), None)
    sides = {_side(s) for s in first.symbols if s.rhythm.startswith("note")} if first else set()
    if up != low:
        lead = "upper" if up > low else "lower"
    elif len(sides) == 1:
        lead = sides.pop()
    else:
        return None
    other = "lower" if lead == "upper" else "upper"
    return [lead if k % 2 == 0 else other for k in range(up + low)]


def _alternate(m: _Timed) -> bool:
    """The two hands play equal notes one after the other during the whole measure."""
    notes = [g for g in m.groups if g.timed()]
    return all(s.rhythm.startswith("note") and s.rhythm == notes[0].timed()[0].rhythm for g in notes
               for s in g.timed()) and all(a.sides() != b.sides() and len(a.sides()) == 1
                                           for a, b in zip(notes, notes[1:]))


def _rest_with_its_hand(groups: list) -> Optional[list]:
    """A rest printed between the staves at the start of the measure, before a line that goes from one staff to the
    other, belongs to the hand that begins: HOMR often gives it to the other one, or to both. None if there is none."""
    at = [k for k, g in enumerate(groups) if g.timed()]
    if len(at) < 2:
        return None
    rest, note = groups[at[0]], groups[at[1]]
    if any(not s.rhythm.startswith("rest") for s in rest.timed()) or \
            any(not s.rhythm.startswith("note") for s in note.timed()) or \
            len(note.sides()) != 1 or rest.sides() == note.sides() or len({s.rhythm for s in rest.timed()}) != 1:
        return None
    moved = copy.copy(rest.timed()[0])
    moved.position = note.timed()[0].position
    others = [s for s in rest.symbols if not any(s is x for x in rest.timed())]
    return groups[:at[0]] + ([_Group(others)] if others else []) + [_Group([moved])] + groups[at[0] + 1:]


def _even_run(groups: list, seen: Seen) -> Optional[list]:
    """Measure filled with a run of equal notes shared by the two hands: the chords HOMR gives on each staff, in the
    order they have on the original, with the length that fills the measure (a triplet or a sextuplet is often
    printed without its number after the first measures). None if the measure is not such a run."""
    order = _run_order(groups, seen)
    if order is None or seen.rests:
        return None
    rhythm = _EVEN.get(seen.expected / len(order))
    read = [s for g in groups for s in g.timed() if s.rhythm.startswith("note")]
    values = [s.rhythm.split("_", 1)[1] for s in read]
    if rhythm is None or not values:
        return None
    if "both" in order or not all(a != b for a, b in zip(order, order[1:])):
        if any(v != rhythm for v in values):
            return None                      # the hands do not simply alternate: HOMR must see the same values
    elif not {rhythm, _WRITTEN.get(rhythm, rhythm)} & set(values):
        return None
    chords = {}
    for side, count in zip(("upper", "lower"), seen.counts):
        own = [[s for s in g.timed(side) if s.rhythm.startswith("note")] for g in groups]
        own = [c for c in own if c]
        k = len(own) - 1
        while len(own) > count and k > 0:       # chord given once too many in a row of identical ones
            if sorted(s.pitch for s in own[k]) == sorted(s.pitch for s in own[k - 1]):
                del own[k]
            k -= 1
        if len(own) != count:
            return None
        chords[side] = own
    first = next(k for k, g in enumerate(groups) if g.timed())
    after = [g for k, g in enumerate(groups) if not g.timed() and k > first]
    if any(s.rhythm.startswith("clef") for g in after for s in g.symbols):
        return None        # (the place of the change of clef among the chords would be lost)
    run = []
    for side in order:
        own = [s for sd in (("upper", "lower") if side == "both" else (side,)) for s in chords[sd].pop(0)]
        own = [copy.copy(s) for s in own]
        for s in own:
            s.rhythm, s._duration = "note_" + rhythm, None
        run.append(_Group(own))
    return groups[:first] + run + after


def solve_measure(groups: list, seen: Seen) -> tuple:
    """Times of a measure read on two staves: (times, mark), or (None, 0) when it cannot be made to last exactly
    what it must, or only with other chords than those seen on each staff, or not at their place. mark: 3 if the chords are at their place on the
    original, 2 if their number only is confirmed, 1 if nothing confirms them."""
    groups = _whole_rests(groups)
    best: tuple = (None, 0)

    def judge(m, separated=False):
        nonlocal best
        if not _fits(m, seen):
            return False
        wrong = _out_of_place(m, seen)
        if wrong is None and (not _confirmed(m, seen) or separated and not _alternate(m)):
            return False
        mark = 0 if wrong else 3 if wrong == 0 else 2 if seen.counts else 1
        if mark > best[1]:
            best = (m, mark)
        return best[1] == 3
    if judge(_time(groups, seen.expected)):
        return best
    moved = _rest_with_its_hand(groups)
    if moved is not None and judge(_time(moved, seen.expected)) or not seen.joined:
        return best
    even = _even_run(groups, seen)
    if even is not None and judge(_time(even, seen.expected)):
        return best
    mixed = [k for k, g in enumerate(groups) if g.sides() == {"upper", "lower"}
             and all(s.rhythm.startswith("note") for s in g.symbols)]
    tries = 0
    for n in range(len(mixed), 0, -1):      # all the groups first: the two hands alternate in the whole measure
        for chosen in combinations(mixed, n):
            for first in ("upper", "lower"):
                tries += 1
                if tries > MAX_TRIES:
                    return best
                cut = _separated(groups, set(chosen), first)
                m = _time(cut, seen.expected)
                if n == len(mixed) and m.end > seen.expected:
                    m = _without_repeats(cut, seen)
                if m is not None and judge(m, separated=True):
                    return best
    return best


def _without_repeats(groups: list, seen: Seen) -> Optional[_Timed]:
    """HOMR sometimes goes on too long in a row of identical chords: the last ones are dropped if they repeat the
    ones before, and if each staff read alone has the number of chords that is left."""
    if not seen.counts:
        return None

    def content(g):
        return sorted((s.rhythm, s.pitch, s.position) for s in g.symbols)
    at = [k for k, g in enumerate(groups) if g.timed()]
    while len(at) > 4 and content(groups[at[-1]]) == content(groups[at[-3]]) and \
            content(groups[at[-2]]) == content(groups[at[-4]]):
        drop = set(at[-2:])
        groups = [g for k, g in enumerate(groups) if k not in drop]
        at = [k for k, g in enumerate(groups) if g.timed()]
        m = _time(groups, seen.expected)
        if m.end <= seen.expected:
            return m if _chords(m) == tuple(seen.counts) else None
    return None


# ---------------------------------------------------------------- two lines
def _rests(length: Fraction, start: Fraction, other: _Timed) -> Optional[list]:
    """Rests that fill a hole: usual values, otherwise (triplets…) the values played by the other hand."""
    from ..musicxml_export import _exact_plain
    from .homr.transformer.vocabulary import EncodedSymbol
    number = {"whole": "1", "half": "2", "quarter": "4", "eighth": "8", "16th": "16", "32nd": "32", "64th": "64"}
    plain = _exact_plain(length)
    if plain and all(t in number for t, _ in plain):
        return [EncodedSymbol(f"rest_{number[t]}{'.' * d}", "_", "_", "_", "_", "upper") for t, d in plain]
    out, t = [], start
    for g, s0 in zip(other.groups, other.starts):
        if not g.timed() or s0 < t:
            continue
        s = min(g.timed(), key=_length)
        if s0 != t or t + _length(s) > start + length:
            return None
        out.append(EncodedSymbol("rest_" + s.rhythm.split("_", 1)[1], "_", "_", "_", "_", "upper"))
        t += _length(s)
        if t == start + length:
            return out
    return None


def _one_staff(m: _Timed, side: str, expected: Fraction, mark):
    """Symbols of one staff of a solved measure and times of its hidden rests; None if a hole cannot be filled."""
    items = []      # (time, order, group): clefs first, then hidden rests, then notes
    for k, (g, t) in enumerate(zip(m.groups, m.starts)):
        if g.timed():
            own = [s for s in g.symbols if _side(s) == side]
        else:
            own = [s for s in g.symbols if _side(s) == side or s.position not in ("upper", "lower")]
        if own:
            items.append((t, 2 if g.timed() else 0, k, own))
    hidden = set()
    for a, b in _holes(m.spans[side], expected):
        rests = _rests(b - a, a, m)
        if rests is None:
            return None
        t = a
        for r in rests:
            items.append((t, 1, -1, [r]))
            hidden.add(t)
            t += _length(r)
    bars = [it for it in items if _is_bar(_Group(it[3]))]
    items = sorted((it for it in items if it not in bars), key=lambda it: it[:3]) + bars
    out = []
    for *_x, own in items:
        for k, s in enumerate(own):
            if k:
                out.append(mark)
            s = copy.copy(s)
            s.position = (s.position or "").replace("lower", "upper")
            out.append(s)
    return out, hidden


def _as_line(measures: list, sides_hidden: list):
    """Measures of the model for one staff, hidden rests included; None if one of them was lost."""
    from .homr_reader import _syms_to_measures
    out = _syms_to_measures([s for syms in measures for s in syms])
    if out is None or len(out) != len(measures):
        return None
    for m, hidden in zip(out, sides_hidden):
        at: dict = {}
        for e in m.events:
            if e.grace:
                continue
            t = at.get(e.voice, Fraction(0))
            if e.is_rest and t in hidden:
                e.hidden = True
            at[e.voice] = t + e.quarters()
    return out


def two_lines(syms, seen: list):
    """Reading of the two staves in one image → (measures of the upper staff, measures of the lower staff, marks),
    or None if HOMR does not find as many measures as PartiScan (seen: what it knows of each one);
    marks: for each measure, how sure it is (see solve_measure), 0 if it must not be taken."""
    from .homr.transformer.vocabulary import EncodedSymbol
    read = _measures(syms)
    if len(read) != len(seen):
        return None
    mark = EncodedSymbol("chord", ".", ".", ".", ".", ".")
    lines = {"upper": ([], []), "lower": ([], [])}
    marks = []
    for groups, known in zip(read, seen):
        m, mark_ = solve_measure(groups, known)
        staves = None
        if m is not None:
            staves = {side: _one_staff(m, side, known.expected, mark) for side in lines}
            if any(v is None for v in staves.values()):
                staves = None
        marks.append(0 if staves is None else mark_)
        for side, (seqs, hid) in lines.items():
            if staves is not None:
                sy, h = staves[side]
            else:
                # measure left aside: its clefs count for the next ones, a rest keeps its place
                sy = []
                for g in groups:
                    own = [s for s in g.symbols if s.rhythm.startswith(("clef", "keySignature", "timeSignature"))
                           and (_side(s) == side or s.position not in ("upper", "lower"))]
                    for s in own:
                        s = copy.copy(s)
                        s.position = (s.position or "").replace("lower", "upper")
                        sy.append(s)
                sy += [EncodedSymbol("rest_4", "_", "_", "_", "_", "upper")]
                sy += [s for g in groups if _is_bar(g) for s in g.symbols if not s.rhythm.startswith(("note", "rest"))][:1]
                h = set()
            seqs.append(sy)
            hid.append(h)
    up, low = (_as_line(*lines[side]) for side in ("upper", "lower"))
    if up is None or low is None:
        return None
    return up, low, marks
