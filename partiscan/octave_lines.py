"""Octave lines (8va, 8vb, 15ma, 15mb): the notes they cover, and their change of octave.

In the score, the notes under an octave line are at the pitch they sound: the reading raises (or lowers)
them when it finds the line. A second reading of the same notes gives them at the place they are printed:
the two only compare, and replace one another, at the written place."""
from __future__ import annotations

from contextlib import contextmanager
from fractions import Fraction

# octaves between the written place and the sounding pitch
SHIFTS = {"8va": 1, "8vb": -1, "15ma": 2, "15mb": -2}
_END = Fraction(10 ** 6)


def _place(m, eid, default):
    """Place of an event in its measure: (start, rank in the voice, voice); default if it is not there."""
    for v in m.voices():
        t = Fraction(0)
        for k, e in enumerate(m.voice_events(v)):
            if e.id == eid:
                return t, k, v
            if not e.grace:
                t += e.quarters()
    return default, None, None


def find_stop(part, mi0: int, start):
    """End of the octave line starting at measure mi0: (measure number, direction), or None."""
    t0 = _place(part.measures[mi0], start.event_id, Fraction(0))[0]
    for mi in range(mi0, len(part.measures)):
        m = part.measures[mi]
        for dr in m.directions:
            if dr is start or dr.kind != "octave" or not dr.value.startswith("stop"):
                continue
            if (mi, _place(m, dr.event_id, _END if dr.after else Fraction(0))[0]) >= (mi0, t0):
                return mi, dr
    return None


def covered(part, mi0: int, start, stop) -> list:
    """Notes under an octave line: [(measure number, event)]. stop: what find_stop gives (None: the line
    has no end, it goes on to the end of the part)."""
    t0, k0, v0 = _place(part.measures[mi0], start.event_id, Fraction(0))
    if stop is None:
        mi1, t1 = len(part.measures) - 1, _END
    else:
        mi1, dr = stop
        t1 = _place(part.measures[mi1], dr.event_id, _END if dr.after else Fraction(0))[0]
    out = []
    for mi in range(mi0, mi1 + 1):
        m = part.measures[mi]
        for v in m.voices():
            t = Fraction(0)
            for k, e in enumerate(m.voice_events(v)):
                # (grace notes before the first note of the line: same time, but not under the line)
                before = mi == mi0 and v == v0 and k < k0
                if (mi0, t0) <= (mi, t) <= (mi1, t1) and not before and not e.is_rest:
                    out.append((mi, e))
                if not e.grace:
                    t += e.quarters()
    return out


def _shift(score, sign: int, pages) -> None:
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if m.bbox is None or (pages is not None and m.bbox.page not in pages):
                continue
            for dr in m.directions:
                n = SHIFTS.get(dr.value, 0) if dr.kind == "octave" else 0
                stop = find_stop(part, mi, dr) if n else None
                if stop is None:
                    continue
                for _mi, e in covered(part, mi, dr, stop):
                    for nt in e.notes:
                        nt.pitch.octave += sign * n


@contextmanager
def at_written_place(score, pages=None):
    """The notes under the octave lines (of the given pages) are put back at the place they are printed,
    then at the pitch they sound on leaving — the notes that replaced them in the meantime too."""
    _shift(score, -1, pages)
    try:
        yield
    finally:
        _shift(score, 1, pages)
