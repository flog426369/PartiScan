"""Triplets (and groups of five or seven) printed without their number, in a staff line read by HOMR.

Engravers often leave the "3" out once a triplet figure is established. HOMR then reads the right notes with plain
values: the measure is too long. In such a measure, groups of three equal values that start on a beat become triplets,
but only if there is a single way of filling the measure exactly. With several ways, the beams read by HOMR decide: a
triplet does not run over two beams. If they do not settle it, the measure stays flagged. Five or seven equal values
under one beam are taken in the same way, played in the time of four. Measures in compound time (6/8, 9/8...) are left
alone: three eighths are a plain beat there, and an excess comes from a misread value."""
from __future__ import annotations

from fractions import Fraction

TRIPLET = (3, 2)


def compound(time) -> bool:
    """Compound time signature: the beat is divided by three without any triplet."""
    return bool(time) and time[0] > 3 and time[0] % 3 == 0


def _ways(events, expected: Fraction, limit: int = 200) -> list:
    """Ways (index of the first event of each triplet) of filling "expected" with triplets; at most "limit"."""
    q = [e.quarters() for e in events]
    left = [Fraction(0)] * (len(q) + 1)      # shortest possible length of the end of the voice
    for i in range(len(q) - 1, -1, -1):
        left[i] = left[i + 1] + q[i] * Fraction(2, 3)
    found: list = []

    def triple(i: int, t: Fraction) -> bool:
        three = events[i:i + 3]
        return len(three) == 3 and q[i] == q[i + 1] == q[i + 2] and q[i] <= 1 and t % (2 * q[i]) == 0 and \
            not any(e.dots or e.tuplet or e.measure_rest for e in three) and not all(e.is_rest for e in three)

    def walk(i: int, t: Fraction, starts: tuple) -> None:
        if len(found) >= limit or t + left[i] > expected:
            return
        if i == len(q):
            if t == expected:
                found.append(starts)
            return
        if triple(i, t):
            walk(i + 3, t + 2 * q[i], starts + (i,))
        walk(i + 1, t + q[i], starts)

    walk(0, Fraction(0), ())
    return found


def give_beams(measures: list, syms: list) -> None:
    """Notes on each event (_beam) the state of its beam in the symbols of HOMR: "beamStart", "beamContinue",
    "beamStop" or "". Only for the measures in one voice whose events are the symbols one for one."""
    rows: list = [[]]
    joined = False
    for s in syms:
        r = s.rhythm
        if r == "chord":
            joined = True
            continue
        if "barline" in r:
            rows.append([])
        elif r.startswith(("note", "rest")) and "G" not in r and not joined:
            rows[-1].append((r.startswith("rest"), getattr(s, "beam", "")))
        joined = False
    rows = [r for r in rows if r]
    if len(rows) != len(measures):
        return
    for m, row in zip(measures, rows):
        events = [e for e in m.events if not e.grace]
        if len(m.voices()) == 1 and [e.is_rest for e in events] == [rest for rest, _b in row]:
            for e, (_rest, beam) in zip(events, row):
                e._beam = beam


def _runs(events) -> list:
    """Equal values that follow one another under the same beam: (index of the first one, count)."""
    out: list = []
    for i, e in enumerate(events):
        beam = getattr(e, "_beam", "")
        if not beam:
            continue
        if out and beam != "beamStart" and sum(out[-1]) == i and not e.dots and \
                e.duration_type == events[i - 1].duration_type:
            out[-1][1] += 1
        else:
            out.append([i, 1])
    return [(i, n) for i, n in out]


def _keeps_beams(events, starts) -> bool:
    """No triplet of this way runs over the end of a beam and the start of another one."""
    for i in starts:
        a, b, c = (getattr(e, "_beam", "") for e in events[i:i + 3])
        if "beamStop" in (a, b) or "beamStart" in (b, c):
            return False
        if a == "beamContinue":            # inside a beam: a whole number of triplets before it
            k = i
            while k > 0 and getattr(events[k], "_beam", "") == "beamContinue":
                k -= 1
            if (i - k) % 3:
                return False
    return True


def _five_or_seven(events, excess: Fraction) -> tuple:
    """The only group of 5 or 7 equal values under a beam that, played in the time of 4, removes this excess."""
    found = [(i, n) for i, n in _runs(events) if n in (5, 7) and not any(e.dots or e.tuplet for e in events[i:i + n])
             and events[i].quarters() * (n - 4) == excess]
    return found[0] if len(found) == 1 else (0, 0)


def mark(measure, expected: Fraction, time) -> int:
    """Marks the tuplets without a number of a measure that is too long. Returns their count (0: nothing changed)."""
    if compound(time):
        return 0
    if len(measure.voices()) != 1:
        return 0                 # several voices: HOMR's rests are not sure enough to count on
    events = [e for e in measure.events if not e.grace]
    excess = sum((e.quarters() for e in events), Fraction(0)) - expected
    if len(events) > 64 or any(e.measure_rest for e in events) or excess <= 0:
        return 0
    i, n = _five_or_seven(events, excess)
    group = set(range(i, i + n))             # five beamed notes are a quintuplet, not two notes and a triplet
    ways = [w for w in _ways(events, expected) if not any(group & {k, k + 1, k + 2} for k in w)]
    if len(ways) > 1:
        ways = [w for w in ways if _keeps_beams(events, w)] if any(getattr(e, "_beam", "") for e in events) else []
        if not ways:
            return 0
    if len(ways) + (n > 0) != 1:
        return 0
    for e in events[i:i + n]:
        e.tuplet = (n, 4)
    for k in (ways[0] if ways else ()):
        for e in events[k:k + 3]:
            e.tuplet = TRIPLET
    return len(ways[0]) if ways else 1
