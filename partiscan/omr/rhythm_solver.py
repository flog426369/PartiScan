"""Per-measure rhythm solver.

When a voice does not have the expected duration after the simple corrections, we try
neighbouring readings of the doubtful signs (rest removed or of another value, dot added
or removed, one more or one fewer flag or beam) and keep the combination that fills the
measure exactly while changing the fewest things.

In a full score, the attacks of the staves of the same system are vertically aligned: the
correct measures of the same column give an "abscissa → time" grid. A candidate reading
whose attacks fall on this grid is strongly preferred; it is what breaks ties between
solutions of the same cost.

Caution: without a grid, a solution is only applied if it is the only one of minimal cost
and changes no more than two signs."""
from __future__ import annotations

import os
from bisect import bisect_left
from fractions import Fraction
from itertools import combinations

from ..model import Event, Measure

ORDER = ["whole", "half", "quarter", "eighth", "16th", "32nd", "64th"]
FILLED = set(ORDER[2:])
MAX_EVENTS = 24


def _x(e: Event):
    bb = e.bbox or next((n.bbox for n in e.notes if n.bbox is not None), None)
    return None if bb is None else bb.x + bb.w / 2


def _q(dtype: str, dots: int, tuplet) -> Fraction:
    base = Fraction(4, 2 ** ORDER.index(dtype)) if dtype in ORDER else Fraction(0)
    q = base
    add = base
    for _ in range(dots):
        add /= 2
        q += add
    if tuplet:
        q = q * tuplet[1] / tuplet[0]
    return q


def _alternatives(e: Event):
    """[(cost, type, dots, removed)]: neighbouring readings of an event."""
    out = []
    t, dots = e.duration_type, e.dots
    if t not in ORDER or e.measure_rest or e.grace:
        return out
    i = ORDER.index(t)
    if not e.is_rest and t == "whole" and getattr(e, "_others", False):
        # whole note among other notes (sharp, "tr", letter read as a stemless white head): removable
        out.append((0.6, t, dots, True, "junk"))
    if e.is_rest:
        short = i >= 4
        out.append((0.8 if short else 1.4, t, dots, True))  # spurious rest (speck, misread sign)
        if t in ("whole", "half") and getattr(e, "_others", False):
            out.append((0.9, t, dots, True, "junk"))
        for j in (i - 1, i + 1):
            if 0 <= j < len(ORDER):
                out.append((1.3, ORDER[j], dots, False))
    else:
        weak = getattr(e, "_dur_weak", False)
        if getattr(e, "_beam_extra", False) and i >= 4:
            # one more beam than all its neighbours in the group, with no dotted rhythm to explain it: staff
            # or slur line stuck to the beam
            out.append((0.7, ORDER[i - 1], dots, False, "weak"))
        if weak and i >= 3:
            # doubtful flag or beam (line of a slur): longer value is cheap
            out.append((0.4, ORDER[i - 1], dots, False, "weak"))
        for j in (i - 1, i + 1):
            if 0 <= j < len(ORDER):
                if weak and j == i - 1 and i >= 3:
                    continue
                if e.beam_group and j < 3:
                    continue  # a beamed note is worth at most an eighth note
                same_head = (ORDER[j] in FILLED) == (t in FILLED)
                if same_head:
                    out.append((1.5, ORDER[j], dots, False, "flag"))
                else:
                    # quarter ↔ half note: cost according to the index derived from the page's head templates
                    # (positive: the head looks like a half note)
                    hs = getattr(e, "_hollow_score", None)
                    to_hollow = ORDER[j] not in FILLED
                    if hs is None:
                        c = 2.6
                    else:
                        c = 2.0 - 4.0 * hs if to_hollow else 2.0 + 4.0 * hs
                        c = min(3.5, max(0.4, c))
                    out.append((c, ORDER[j], dots, False, "head"))
    if dots < 2:
        # an isolated dot found just to the right of the note: cheap to add
        if getattr(e, "_dot_cand", False) and dots == 0:
            out.append((0.5, t, dots + 1, False, "dot"))
            if getattr(e, "_dot_cand2", False):
                out.append((0.6, t, 2, False, "dot"))
        else:
            out.append((1.5, t, dots + 1, False))
    if dots > 0:
        out.append((1.2, t, dots - 1, False))
    return out


class Grid:
    """Abscissa → time (in quarter notes from the start of the measure), from the correct staves
    of the same column of measures."""

    def __init__(self, samples):
        pts: dict = {}
        for t, x in samples:
            pts.setdefault(t, []).append(x)
        self.ts = sorted(pts)
        self.xs = [sorted(pts[t])[len(pts[t]) // 2] for t in self.ts]

    def ok(self) -> bool:
        return len(self.ts) >= 2

    def x_of(self, t: Fraction):
        ts, xs = self.ts, self.xs
        k = bisect_left(ts, t)
        if k < len(ts) and ts[k] == t:
            return xs[k]
        if k == 0 or k == len(ts):
            return None  # outside the known grid
        t0, t1 = ts[k - 1], ts[k]
        return xs[k - 1] + (xs[k] - xs[k - 1]) * float((t - t0) / (t1 - t0))


def voice_samples(m: Measure, voice: int):
    out = []
    t = Fraction(0)
    for e in m.voice_events(voice):
        if e.grace:
            continue
        x = _x(e)
        if x is not None and not e.measure_rest:
            out.append((t, x))
        t += e.quarters()
    return out


def _grid_cost(evs, choice, grid: Grid, unit: float) -> float:
    """Mean gap (in quarter notes) between the candidate attacks and the grid."""
    t = Fraction(0)
    dev, n = 0.0, 0
    for k, e in enumerate(evs):
        c = choice.get(k)
        if c is not None and c[3]:
            continue
        x = _x(e)
        gx = grid.x_of(t)
        if x is not None and gx is not None:
            dev += min(abs(x - gx) / unit, 2.0)
            n += 1
        t += _q(c[1], c[2], e.tuplet) if c is not None else e.quarters()
    return dev / max(n, 1)


def _mark_beam_extra(evs) -> None:
    """Beamed note with more beams than each of its group neighbours, without a dotted note next
    to it (sixteenth + dotted eighth, dotted eighth + sixteenth)."""
    groups: dict = {}
    for e in evs:
        e._beam_extra = False
        if e.beam_group and not e.is_rest and e.duration_type in ORDER and not e.tuplet:
            groups.setdefault(e.beam_group, []).append(e)
    for g in groups.values():
        if len(g) < 2:
            continue
        for k, e in enumerate(g):
            nb = [g[j] for j in (k - 1, k + 1) if 0 <= j < len(g)]
            i = ORDER.index(e.duration_type)
            if all(ORDER.index(o.duration_type) < i for o in nb) and not any(o.dots for o in nb) \
                    and not e.dots:
                e._beam_extra = True


def _sig_after(evs, choice):
    out = []
    for k, e in enumerate(evs):
        c = choice.get(k)
        if c is not None and c[3]:
            continue
        out.append((c[1], c[2], e.is_rest) if c is not None else (e.duration_type, e.dots, e.is_rest))
    return tuple(out)


MOTIF_BONUS = float(os.environ.get("PS_MOTIFBONUS", "0.8"))


def solve_voice(m: Measure, voice: int, expected: Fraction, grid: Grid | None = None,
                motifs: dict | None = None) -> int:
    """Corrects the voice if a neighbouring reading makes it right. Returns the number of signs
    changed (0: nothing done)."""
    if os.environ.get("PS_NOSOLVER"):
        return 0
    evs = [e for e in m.voice_events(voice) if not e.grace]
    if not evs or len(evs) > MAX_EVENTS or any(e.measure_rest for e in evs):
        return 0
    q = sum((e.quarters() for e in evs), Fraction(0))
    if q == expected:
        return 0
    n_notes = sum(1 for e in evs if not e.is_rest)
    for e in evs:
        e._others = n_notes >= 3
    for e in evs:
        e._beam_extra = False
    if not os.environ.get("PS_NOBEAMEXTRA") and not (grid is not None and grid.ok()):
        _mark_beam_extra(evs)  # separate part only (the full score has its grid)
    g = _group_hypotheses(evs, expected - q)
    if g:
        return g
    alts = [(k, a) for k, e in enumerate(evs) for a in _alternatives(e)]
    deltas = []
    for k, a in alts:
        e = evs[k]
        new = Fraction(0) if a[3] else _q(a[1], a[2], e.tuplet)
        deltas.append(new - e.quarters())
    need = expected - q
    use_grid = grid is not None and grid.ok()
    unit = None
    if use_grid and m.bbox is not None and expected:
        unit = m.bbox.w / float(expected)
    if not unit:
        use_grid = False
    if not use_grid:
        # without a grid (separate part, column with no correct measure), trials show more bad corrections
        # than good ones: only a clearly mistyped head (index from the page templates) is retyped, if that is
        # enough to make the measure right
        alts = [(k, a) for k, a in alts if len(a) > 4 and a[4] in ("head", "dot", "weak", "junk") and a[0] <= 1.0]
        deltas = [((Fraction(0) if a[3] else _q(a[1], a[2], evs[k].tuplet)) - evs[k].quarters())
                  for k, a in alts]
        if not alts:
            return 0
    max_edits = 3 if use_grid else 1
    sols = []
    idx = list(range(len(alts)))
    r = 0
    while r < max_edits:
        r += 1
        for combo in combinations(idx, r):
            ks = [alts[c][0] for c in combo]
            if len(set(ks)) != r:
                continue
            if sum((deltas[c] for c in combo), Fraction(0)) != need:
                continue
            cost = sum(alts[c][1][0] for c in combo)
            choice = {alts[c][0]: alts[c][1] for c in combo}
            g = _grid_cost(evs, choice, grid, unit) if use_grid else 0.0
            sols.append((cost + (4.0 * g if use_grid else 0.0), cost, g, choice))
        if sols and not use_grid:
            if motifs and r == 1 and max_edits == 1 and not any(_sig_after(evs, s_[3]) in motifs for s_ in sols):
                max_edits = 2  # musical language: a known pattern may require two touch-ups
                continue
            break  # without a grid: as few changes as possible
        if len(sols) > 2000:
            break
    if not sols:
        return 0
    if motifs and not os.environ.get("PS_NOMOTIF"):
        # musical language: a rhythm already read correctly elsewhere in the part (or the column) is
        # preferred; a two-touch-up solution must match such a pattern
        adj = []
        for s_ in sols:
            seen = motifs.get(_sig_after(evs, s_[3]), 0)
            if not use_grid and len(s_[3]) > 1 and seen < 2:
                continue
            adj.append((s_[0] - (MOTIF_BONUS if seen >= 2 else 0.0), s_[1], s_[2], s_[3]))
        sols = adj
        if not sols:
            return 0
    sols.sort(key=lambda s: s[0])
    best = sols[0]
    second = sols[1] if len(sols) > 1 else None
    if use_grid:
        base = _grid_cost(evs, {}, grid, unit)
        # the grid must confirm the solution, clearly better than the original reading
        if best[2] > 0.35 or (second is not None and second[0] - best[0] < 0.5) or best[2] > base:
            return 0
    else:
        if second is not None and second[0] - best[0] < 0.5:
            return 0  # several equally plausible solutions: do not choose at random
    choice = best[3]
    for k, a in choice.items():
        e = evs[k]
        if a[3]:
            m.events.remove(e)
        else:
            if len(a) > 4 and a[4] == "dot" and getattr(e, "_dot_stacc_owner", None) is not None:
                e._dot_stacc_owner.staccato = False  # the dot belonged to this note
            e.duration_type, e.dots = a[1], a[2]
            e._solved = True
            if e.beam_group and ORDER.index(a[1]) < 3:
                e.beam_group = None  # quarter note: taken out of the beam group
    return len(choice)


def _group_hypotheses(evs, need) -> int:
    """Hypotheses about a whole beam group (a single solution accepted):
    - notes of the same group read with a different number of beams (an eighth note among
      sixteenths): all take the majority value;
    - three beamed eighth notes without a readable "3": triplet."""
    if os.environ.get("PS_NOGROUPHYP"):
        return 0
    from collections import Counter
    groups: dict = {}
    for e in evs:
        if e.beam_group and not e.is_rest and not e.grace and e.duration_type in ORDER[3:]:
            groups.setdefault(e.beam_group, []).append(e)
    cands = []
    for g in groups.values():
        if len(g) < 3:
            continue
        cnt = Counter(e.duration_type for e in g if not e.dots)
        if len(cnt) >= 2:
            maj, n_maj = cnt.most_common(1)[0]
            if n_maj >= 0.6 * len(g):
                odd = [e for e in g if e.duration_type != maj and not e.dots]
                delta = sum((_q(maj, 0, e.tuplet) - e.quarters() for e in odd), Fraction(0))
                cands.append((delta, [(e, maj, None) for e in odd], len(odd)))
        if len(g) in (3, 6) and all(e.duration_type == "eighth" and not e.tuplet for e in g) and \
                sum(1 for e in g if e.dots) <= 1:
            for e in g:
                e._undot = bool(e.dots)  # dot read on a triplet note: speck
            delta = sum((_q("eighth", 0, (3, 2)) - e.quarters() for e in g), Fraction(0))
            cands.append((delta, [(e, "eighth", (3, 2)) for e in g], 1))
        elif len(g) in (3, 6):
            for e in g:
                e._undot = False
    if not cands:
        return 0
    # a single hypothesis, or several identical triplets that together fill the gap
    sols = [c for c in cands if c[0] == need]
    if len(sols) != 1:
        trip = [c for c in cands if c[1][0][2] == (3, 2)]
        if trip and sum((c[0] for c in trip), Fraction(0)) == need and \
                not any(c[0] == need for c in cands if c not in trip):
            sols = [(need, [x for c in trip for x in c[1]], len(trip))]
        else:
            return 0
    for e, t, tup in sols[0][1]:
        e.duration_type = t
        if tup:
            e.tuplet = tup
            if getattr(e, "_undot", False):
                e.dots = 0
        e._solved = True
    return len(sols[0][1])


def insert_tentative(score, part, mi) -> int:
    """Single-voice measure too short: a reading discarded by the recognition (uncertain rest,
    head poorly seen at the end of a stem) that exactly fills the gap, and only that one, is
    inserted in its place."""
    m = part.measures[mi]
    tent = getattr(m, "_tentative", None)
    if not tent or os.environ.get("PS_NOTENTATIVE"):
        return 0
    m._tentative = []
    if len(m.voices()) > 1 or not m.events or any(e.measure_rest for e in m.events):
        return 0
    from ..timing import voice_quarters
    exp = score.expected_quarters(part, mi)
    q = voice_quarters(m, m.voices()[0])
    need = exp - q
    if need <= 0:
        return 0
    fits = [(x, e) for x, e in tent if e.quarters() == need]
    if len(fits) != 1:
        return 0
    x, e = fits[0]
    e.voice = m.events[0].voice
    e._solved = True
    k = 0
    for i, ev in enumerate(m.events):
        ex = _x(ev)
        if ex is not None and ex < x:
            k = i + 1
    m.events.insert(k, e)
    return 1


def _drop_stray_wholes(score) -> int:
    """A 2nd voice made of a single whole note placed among the notes of the 1st voice (a real
    held whole note starts with the measure): sign read as a white head (sharp, "tr"…),
    removed if the 1st voice is correct."""
    from ..timing import voice_quarters
    n = 0
    if len(score.parts) != 1:
        return 0  # full score: shared sections, a held whole note in the 2nd voice is common
    for p in score.parts:
        for mi, m in enumerate(p.measures):
            vs = m.voices()
            if len(vs) < 2:
                continue
            exp = score.expected_quarters(p, mi)
            v1 = [e for e in m.voice_events(vs[0]) if not e.grace]
            if voice_quarters(m, vs[0]) != exp or len(v1) < 3:
                continue
            xs = [x for x in (_x(e) for e in v1) if x is not None]
            if not xs:
                continue
            for v in vs[1:]:
                ev = [e for e in m.voice_events(v) if not e.grace]
                if len(ev) == 1 and not ev[0].is_rest and ev[0].duration_type == "whole":
                    x = _x(ev[0])
                    if x is not None and x > min(xs) + 0.25 * (max(xs) - min(xs)):
                        m.events.remove(ev[0])
                        n += 1
    return n


def solve_score(score) -> int:
    """Second pass over the whole score: voices still wrong, with the grid of the correct
    measures of the same column (same page)."""
    from ..timing import voice_quarters
    n = 0
    parts = score.parts
    if not parts:
        return 0
    n_meas = max(len(p.measures) for p in parts)
    if not os.environ.get("PS_NOGROUPHYP"):
        n += _drop_stray_wholes(score)
    # rhythmic patterns read correctly, per part
    motifs = [dict() for _ in parts]
    for pi, p in enumerate(parts):
        for mi, m in enumerate(p.measures):
            if not m.events or any(e.measure_rest for e in m.events):
                continue
            exp = score.expected_quarters(p, mi)
            for v in m.voices():
                if voice_quarters(m, v) == exp:
                    sg = tuple((e.duration_type, e.dots, e.is_rest) for e in m.voice_events(v) if not e.grace)
                    if len(sg) >= 2:
                        motifs[pi][sg] = motifs[pi].get(sg, 0) + 1
    for mi in range(n_meas):
        good, bad = [], []
        for pi, p in enumerate(parts):
            if mi >= len(p.measures):
                continue
            m = p.measures[mi]
            if not m.events or any(e.measure_rest for e in m.events):
                continue
            exp = score.expected_quarters(p, mi)
            for v in m.voices():
                (good if voice_quarters(m, v) == exp else bad).append((pi, m, v, exp))
        if not bad:
            continue
        for pi, m, v, exp in bad:
            page = m.bbox.page if m.bbox is not None else None
            samples = []
            src = set()
            for pj, mg, vg, _ in good:
                if pj != pi and mg.bbox is not None and mg.bbox.page == page:
                    samples += voice_samples(mg, vg)
                    src.add(pj)
            # a single reference staff: grid too fragile. Correct rhythms of the same column (other parts):
            # patterns too
            mot = dict(motifs[pi])
            for pj, mg, vg, _ in good:
                if pj != pi:
                    sg = tuple((e.duration_type, e.dots, e.is_rest) for e in mg.voice_events(vg) if not e.grace)
                    mot[sg] = mot.get(sg, 0) + 2
            n += solve_voice(m, v, exp, Grid(samples) if len(src) >= 2 else None, mot)
    return n
