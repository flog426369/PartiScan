"""Two voices on a staff, in a line read by HOMR: values that cannot be right.

HOMR says which notes start together, and gives each one a value. When a value is wrong, the next note of that voice is
awaited by the other voice, which gets rests that are not on the page, and the measure becomes too long. Known causes:
- a head shared by the two voices, with a dot that belongs to one of them only: HOMR gives it to both;
- a black head read as a white one: a quarter becomes a half, or a note under a beam is given a half;
- a note at the end of the stem of one voice given to the other one, which plays at the same time.
These values are put right only if both voices then fill the measure exactly, if the notes HOMR reads together do fall
together, and if there is a single way of doing it with the fewest changes. Otherwise the measure stays flagged."""
from __future__ import annotations

import copy
from fractions import Fraction
from itertools import combinations

MAX_NOTES = 24       # notes of a voice, beyond which nothing is tried
MAX_WAYS = 4096      # ways of a voice, same
MAX_MOVED = 2        # notes given to the other voice


def keep_symbols(measures: list, syms: list) -> None:
    """Notes on each measure the symbols of its line and its rank among them, for mend()."""
    rank = {r: k for k, r in enumerate(sorted({r for r, s in _ranks(syms) if s.rhythm.startswith(("note", "rest"))}))}
    if len(rank) != len(measures):
        return
    for r, k in rank.items():
        measures[k]._homr_line = (syms, r)


def _ranks(syms: list) -> list:
    """(rank of the measure, symbol) for each symbol of a line."""
    out, r = [], 0
    for s in syms:
        out.append((r, s))
        if "barline" in s.rhythm or s.rhythm.startswith("repeat"):
            r += 1
    return out


def _timed(s) -> bool:
    return s.rhythm.startswith(("note", "rest")) and s.get_duration().fraction > 0


def _with(s, **changes):
    out = copy.copy(s)
    out._duration = None
    for k, v in changes.items():
        setattr(out, k, v)
    return out


def _groups(syms: list) -> list:
    """Notes and rests that start together: [[index in syms, ...], ...]; graces left out."""
    out: list = []
    joined = False
    for i, s in enumerate(syms):
        if s.rhythm == "chord":
            joined = True
            continue
        if _timed(s):
            if joined and out:
                out[-1].append(i)
            else:
                out.append([i])
        elif joined:
            continue             # a mark between two notes of the same chord
        joined = False
    return out


def _voices(syms: list, groups: list) -> dict | None:
    """{position: [(group, indices of its notes)]}; None if a voice holds two values at the same time."""
    out: dict = {}
    for g, members in enumerate(groups):
        for i in members:
            row = out.setdefault(syms[i].position, [])
            if row and row[-1][0] == g:
                if syms[row[-1][1][0]].rhythm != syms[i].rhythm:
                    return None
                row[-1][1].append(i)
            else:
                row.append((g, [i]))
    return out


def _length(rhythm: str, syms: list, i: int) -> Fraction:
    return 4 * _with(syms[i], rhythm=rhythm).get_duration().fraction


def _choices(syms: list, voices: dict) -> dict:
    """Values each group of each voice may have: {position: [[rhythm as read, other one...], ...]}."""
    at = {v: {g: notes for g, notes in row} for v, row in voices.items()}
    out: dict = {}
    for v, row in voices.items():
        other = next(w for w in voices if w != v)
        out[v] = []
        for g, notes in row:
            r = syms[notes[0]].rhythm
            may = [r]
            if any(getattr(syms[i], "beam", "") for i in notes) and r in ("note_2", "note_4"):
                may.append("note_8")
            elif r == "note_2":
                may.append("note_4")
            facing = at[other].get(g)
            if r.startswith("note") and r.endswith(".") and not r.endswith("..") and facing and \
                    syms[facing[0]].rhythm == r and \
                    {syms[i].pitch for i in notes} & {syms[i].pitch for i in facing}:
                may.append(r[:-1])
            out[v].append(may)
    return out


def _ways(syms: list, row: list, choices: list, expected: Fraction) -> list | None:
    """Ways of filling the measure with a voice: (changes, {group: time}, rhythms); None if there are too many.
    A voice may start after the other one, but it lasts until the end."""
    ways = [(0, Fraction(0), ())]
    for (_g, notes), may in zip(row, choices):
        ways = [(n + (k > 0), t + _length(r, syms, notes[0]), rs + (r,))
                for n, t, rs in ways for k, r in enumerate(may)]
        ways = [w for w in ways if w[1] <= expected]
        if len(ways) > MAX_WAYS:
            return None
    out = []
    for n, total, rs in ways:
        late = expected - total
        if late and row[0][0] == 0:
            continue             # starts with the measure, and does not fill it
        t, times = late, {}
        for (g, notes), r in zip(row, rs):
            times[g] = t
            t += _length(r, syms, notes[0])
        out.append((n, times, rs))
    return out


def _agree(a: dict, b: dict) -> bool:
    """The notes read together fall together, and the groups follow one another."""
    if any(b[g] != t for g, t in a.items() if g in b):
        return False
    if any(min(x) and min(x) not in y for x, y in ((a, b), (b, a))):
        return False             # voice that starts late, at a place nothing confirms
    times = [t for _g, t in sorted({**a, **b}.items())]
    return bool(times) and times[0] == 0 and all(x < y for x, y in zip(times, times[1:]))


def _solve(syms: list, groups: list, expected: Fraction) -> list:
    """Solutions for these voices: (changes, {index of a symbol: rhythm})."""
    voices = _voices(syms, groups)
    if voices is None or len(voices) != 2 or any(len(row) > MAX_NOTES for row in voices.values()):
        return []
    choices = _choices(syms, voices)
    (v, row_v), (w, row_w) = voices.items()
    ways_v, ways_w = (_ways(syms, row, choices[x], expected) for x, row in ((v, row_v), (w, row_w)))
    if not ways_v or not ways_w:
        return []
    out = []
    for n, times, rs in ways_v:
        for n2, times2, rs2 in ways_w:
            if _agree(times, times2):
                new = {i: r for row, rhythms in ((row_v, rs), (row_w, rs2))
                       for (_g, notes), r in zip(row, rhythms) for i in notes}
                out.append((n + n2, new))
    return out


def corrected(syms: list, expected: Fraction) -> list | None:
    """Symbols of a measure in two voices with its wrong values put right; None: nothing to change, or not sure."""
    groups = _groups(syms)
    if len({syms[i].position for g in groups for i in g}) != 2:
        return None
    found = _solve(syms, groups, expected)
    if any(n == 0 for n, _new in found):
        return None              # right as it is
    found = [(n, (), new) for n, new in found]
    if not found:
        # a note read in one voice that plays with the other one
        lone = [i for g in groups for i in g if syms[i].rhythm.startswith("note") and any(
            syms[j].position != syms[i].position and syms[j].rhythm == syms[i].rhythm for j in g)]
        for k in range(1, MAX_MOVED + 1):
            for moved in combinations(lone, k):
                trial = list(syms)
                for i in moved:
                    g = next(g for g in groups if i in g)
                    trial[i] = _with(syms[i], position=next(
                        syms[j].position for j in g if syms[j].position != syms[i].position))
                found += [(k + n, moved, new) for n, new in _solve(trial, groups, expected)]
            if found:
                break
    if not found:
        return None
    least = min(n for n, _m, _new in found)
    best = [(moved, new) for n, moved, new in found if n == least]
    if len(best) != 1:
        return None
    moved, new = best[0]
    out = list(syms)
    for i, r in new.items():
        if r != syms[i].rhythm:
            out[i] = _with(out[i], rhythm=r)
    for i in moved:
        g = next(g for g in groups if i in g)
        out[i] = _with(out[i], position=next(syms[j].position for j in g if syms[j].position != syms[i].position))
    return out


def fits(measure, expected: Fraction) -> bool:
    """A voice fills the measure and no other one is longer."""
    if any(e.measure_rest for e in measure.events):
        return True
    total: dict = {}
    for e in measure.events:
        if not e.grace:
            total[e.voice] = total.get(e.voice, Fraction(0)) + e.quarters()
    return max(total.values(), default=expected) == expected


def mend(measure, expected: Fraction, to_measures) -> bool:
    """Puts right the values of a measure in two voices that is not filled exactly. to_measures: symbols of a line ->
    measures. Returns True if the measure was changed."""
    line = getattr(measure, "_homr_line", None)
    if line is None:
        return False
    syms, rank = line
    ranks = _ranks(syms)
    own = [s for r, s in ranks if r == rank]
    new = corrected(own, expected)
    if new is None:
        return False
    whole = [s for r, s in ranks if r < rank] + new + [s for r, s in ranks if r > rank]
    again = to_measures(whole) or []
    keep_symbols(again, whole)
    for m in again:
        if getattr(m, "_homr_line", (None, None))[1] == rank and fits(m, expected):
            measure.events = m.events
            return True
    return False
