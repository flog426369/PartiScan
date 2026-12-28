"""Barlines of a system of two staves (piano, harp, two voices…): the same on both staves.

Each staff is read alone. A barline missed on one of them, or a stem taken for a barline, gave the two staves a
different number of measures, and one hand was shifted against the other up to the end of the system. From three staves
on, the majority decides (recognize._system_barlines); with two, the image does: a barline is a solid stroke on both
staves and, when the barlines of the system join the staves, in the space between them."""
from __future__ import annotations

import numpy as np

SOLID = 0.85      # share of the height inked in the column of a barline
BROKEN = 0.6      # below it, there is no barline there
NEAR = 0.8        # two barlines closer than this (staff spaces) are the same one
SAME_SYSTEM = 0.3   # share of common barlines below which the two staves are not a system (separate parts)


def _ink(binary: np.ndarray, y0: float, y1: float, x: float, reach: float) -> float:
    """Greatest share of inked rows between y0 and y1, in a column at most `reach` away from x."""
    a, b = max(0, int(round(y0))), min(binary.shape[0], int(round(y1)))
    c0, c1 = max(0, int(round(x - reach))), min(binary.shape[1], int(round(x + reach)) + 1)
    if b <= a or c1 <= c0:
        return 0.0
    return float((binary[a:b, c0:c1] > 0).mean(axis=0).max())


def _on_staff(binary, st, x: float) -> float:
    return _ink(binary, st.top(x), st.bottom(x), x, 0.4 * st.space)


def _between(binary, upper, lower, x: float) -> float:
    d = upper.space
    return _ink(binary, upper.bottom(x) + 0.2 * d, lower.top(x) - 0.2 * d, x, 0.4 * d)


def two_staff_barlines(results: list, binary: np.ndarray) -> int:
    """Gives both staves of each system of two staves the same barlines. binary: page with its staff lines, ink > 0.
    Returns the number of barlines added or removed. A barline that the image does not settle is left as it is
    (system_align.same_measures decides, with the rhythm)."""
    by_sys: dict = {}
    for r in results:
        by_sys.setdefault(r.staff.system, []).append(r)
    done = 0
    for rs in by_sys.values():
        if len(rs) != 2 or any(getattr(r, "_synthetic", False) or getattr(r.staff, "n_lines", 5) != 5 for r in rs):
            continue
        rs = sorted(rs, key=lambda r: r.staff.top(r.staff.x0))
        up, low = (r.staff for r in rs)
        d = up.space

        def twin(x, other):
            return any(abs(x - b) <= NEAR * d for b, _ in other.barlines)
        common = [x for x, _ in rs[0].barlines if twin(x, rs[1])]
        alone = [(x, t, k) for k in (0, 1) for x, t in rs[k].barlines if not twin(x, rs[1 - k])]
        if not alone or len(common) < SAME_SYSTEM * (len(common) + len(alone)):
            continue
        joined = bool(common) and float(np.median([_between(binary, up, low, x) for x in common])) >= SOLID
        for x, kind, k in alone:
            me, other = rs[k], rs[1 - k]
            st = other.staff
            seen = _on_staff(binary, st, x)
            gap = _between(binary, up, low, x)
            touching = [e for ex, e in other.events if abs(ex - x) < 0.6 * d and not e.is_rest]
            real = seen >= SOLID and (gap >= SOLID if joined else not touching)
            if real and x > other.header_end and st.x0 + 2 * d < x <= st.x1 + 0.5 * d:
                # a "note" read exactly on the stroke has the barline as its stem
                other.events = [(ex, e) for ex, e in other.events if e.is_rest or abs(ex - x) >= 0.35 * d]
                other.barlines = sorted(other.barlines + [(x, kind)], key=lambda b: b[0])
                done += 1
            elif kind == "regular" and seen < BROKEN and (not joined or gap < BROKEN):
                me.barlines = [b for b in me.barlines if b != (x, kind)]
                done += 1
    return done
