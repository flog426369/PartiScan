"""Barlines of a separate part that the scan has left as a line of dots.

A thin barline printed too lightly comes out as short dashes: the reading, which looks for a solid stroke, misses it and
two measures become one. It is still easy to tell: ink in the four spaces of the staff, at the same abscissa, that starts at
the upper line and stops at the lower one, with white on both sides. A stem goes past the staff or carries a head."""
from __future__ import annotations

import numpy as np

SPACE = 0.34      # share of each space inked in the column of the barline
MEAN = 0.5        # share of the whole height
WHITE = 0.06      # ink allowed on either side of it
HEAD = 0.15       # ink allowed beside its two ends


def _column(ink: np.ndarray, st, x: int, d: float, half: int):
    """Inked rows (True / False) of the staff at the abscissa x: (above, [four spaces], below), and the ink beside it."""
    top, bot = float(st.top(x)), float(st.bottom(x))
    g = max(1, int(round(st.line_thickness / 2)) + 1)
    a, b = x - half, x + half + 1

    def rows(y0, y1, x0=a, x1=b):
        return ink[max(0, int(round(y0))):max(0, int(round(y1))), max(0, x0):max(0, x1)]
    step = (bot - top) / 4
    spaces = [rows(top + k * step + g, top + (k + 1) * step - g).any(axis=1) for k in range(4)]
    out = (rows(top - 0.9 * d, top - 0.25 * d).any(axis=1), rows(bot + 0.25 * d, bot + 0.9 * d).any(axis=1))
    w = max(2, int(round(0.45 * d)))
    sides = [np.concatenate([rows(top + k * step + g, top + (k + 1) * step - g, *xs) for k in range(4)])
             for xs in ((a - 1 - w, a - 1), (b + 1, b + 1 + w))]
    # head of a note on the upper or the lower line: its stem is as long as the staff
    w = int(round(1.4 * d))
    ends = [rows(y - 0.5 * d, y + 0.5 * d, *xs) for y in (top, bot) for xs in ((a - w, a - 1), (b + 1, b + w))]
    return spaces, out, sides, ends


def faint_barlines(results: list, ink: np.ndarray) -> list:
    """Adds them to the staves of the systems of one or two staves. ink: page without its staff lines. Returns
    [(rank of the staff, abscissa)]."""
    n: dict = {}
    for r in results:
        n[r.staff.system] = n.get(r.staff.system, 0) + 1
    found = []
    for r in results:
        st, d = r.staff, r.staff.space
        if n[st.system] > 2 or getattr(st, "n_lines", 5) != 5 or not d:
            continue
        half = max(1, int(round(0.06 * d)))
        x0, x1 = int(max(r.header_end, st.x0) + d), int(st.x1 - 1.5 * d)
        if x1 <= x0:
            continue
        # columns worth a closer look: enough ink over the height of the staff
        y0, y1 = int(min(st.top(x0), st.top(x1))), int(max(st.bottom(x0), st.bottom(x1))) + 1
        col = (ink[y0:y1, x0:x1] > 0).mean(axis=0)
        best: list = []
        for x in np.nonzero(col >= 0.2)[0] + x0:
            x = int(x)
            if any(abs(x - b) < d for b, _t in r.barlines) or \
                    any(abs(x - e) < 0.5 * d and not ev.is_rest for e, ev in r.events):
                continue
            spaces, out, sides, ends = _column(ink, st, x, d, half)
            share = [float(s.mean()) if s.size else 0.0 for s in spaces]
            if min(share) < SPACE or np.mean(share) < MEAN or any(s.size and s.mean() > 0.25 for s in out):
                continue
            if any(s.size and (s > 0).mean() > WHITE for s in sides):
                continue
            if any(s.size and (s > 0).mean() > HEAD for s in ends):
                continue
            best.append((float(np.mean(share)), x))
        for q, x in sorted(best, reverse=True):
            if any(abs(x - b) < d for b, _t in r.barlines):
                continue
            r.barlines = sorted(r.barlines + [(float(x), "regular")], key=lambda t: t[0])
            found.append((st.index, x))
    return found
