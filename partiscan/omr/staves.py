"""Staff detection: line thickness, staff space, lines, staves, systems, then erasing of the
staff lines."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import cv2
import os

import numpy as np


@dataclass
class StaffLine:
    x0: int
    x1: int
    a: float  # pente
    b: float  # intercept: y = a*x + b
    thickness: float
    # curved page: height correction along the line (x values, offsets), interpolated between the points and
    # constant beyond
    bend: Optional[tuple] = None

    def y(self, x):
        x = np.asarray(x, dtype=np.float64)
        bd = self.bend   # (class attribute None for older objects)
        if bd is not None:
            return self.a * x + self.b + np.interp(x, bd[0], bd[1])
        return self.a * x + self.b

    def ymid(self) -> float:
        return float(self.y((self.x0 + self.x1) / 2))


@dataclass
class Staff:
    lines: list[StaffLine]  # 5 lines, top to bottom
    x0: int
    x1: int
    line_thickness: float
    system: int = 0
    index: int = 0
    header_end: int = 0  # x of the end of the clef/key signature/time signature zone
    n_lines: int = 5  # 1 = one-line percussion staff (the 4 other lines are virtual)

    @property
    def space(self) -> float:
        xm = (self.x0 + self.x1) / 2
        return float(self.bottom(xm) - self.top(xm)) / 4

    def top(self, x):
        return self.lines[0].y(x)

    def bottom(self, x):
        return self.lines[-1].y(x)

    def y_to_pos(self, y, x):
        """Position in half staff spaces above the bottom line (0 = bottom line, 8 = top line)."""
        t, b = self.top(x), self.bottom(x)
        return (b - y) / ((b - t) / 8)

    def pos_to_y(self, pos, x):
        t, b = self.top(x), self.bottom(x)
        return b - pos * (b - t) / 8

    def line_ys(self, x) -> list[float]:
        return [float(l.y(x)) for l in self.lines]


@dataclass
class PageStaves:
    staves: list[Staff]
    systems: list[list[int]]  # staff indices per system
    space: float
    line_thickness: float
    warnings: list[str] = field(default_factory=list)
    # staff groups per system: [(first, last, sign, joined barlines)] (indices within the system)
    groups: dict = field(default_factory=dict)


def _runs(binary: np.ndarray):
    """Lengths of the vertical black and white runs (per column)."""
    b = binary.T.astype(np.int8)
    p = np.pad(b, ((0, 0), (1, 1)))
    d = np.diff(p, axis=1)
    rs, cs = np.nonzero(d == 1)
    _, ce = np.nonzero(d == -1)
    black = ce - cs
    same = rs[1:] == rs[:-1]
    white = (cs[1:] - ce[:-1])[same]
    return black, white


def line_metrics(binary: np.ndarray) -> tuple[float, float]:
    """(line thickness, staff space) estimated from the run histogram."""
    black, white = _runs(binary)
    if len(black) == 0 or len(white) == 0:
        return 2.0, 20.0
    hb = np.bincount(black[black < 60], minlength=60)
    lt = int(np.argmax(hb[1:]) + 1)
    hw = np.bincount(white[(white > lt) & (white < 200)], minlength=200)
    sp = int(np.argmax(hw))
    # refinement: weighted average around the mode
    def refine(h, m):
        lo, hi = max(1, m - 1), min(len(h) - 1, m + 1)
        w = h[lo: hi + 1].astype(float)
        return float(np.dot(np.arange(lo, hi + 1), w) / max(w.sum(), 1))
    return refine(hb, lt), refine(hw, sp)


def _line_segments(binary: np.ndarray, lt: float, space: float) -> list[StaffLine]:
    d = lt + space
    k = max(int(d * 3), 25)
    opened = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    segs = []
    min_len = max(6 * d, 0.04 * binary.shape[1])
    max_run = lt * 1.6 + 2
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if w < min_len:
            continue
        sub = (labels[y: y + h, x: x + w] == i).astype(np.int8)
        # vertical runs of each column: a column may cross several lines connected by beams
        p = np.pad(sub, ((1, 1), (0, 0)))
        dd = np.diff(p, axis=0)
        rs, cs = np.nonzero(dd.T == 1)
        _, ce = np.nonzero(dd.T == -1)
        lens = ce - cs
        ok = lens <= max_run
        if ok.sum() < w * 0.3:
            continue
        cx = rs[ok]
        cy = (cs[ok] + ce[ok] - 1) / 2.0
        hist = np.bincount(np.round(cy).astype(int), minlength=h + 1).astype(float)
        k = max(1, int(lt))
        smooth = np.convolve(hist, np.ones(2 * k + 1), mode="same")
        used = np.zeros(len(cy), bool)
        for _ in range(12):  # at most a few lines per component
            pk = int(np.argmax(smooth))
            if smooth[pk] < w * 0.3:
                break
            sel = (~used) & (np.abs(cy - pk) <= lt + 1.5)
            smooth[max(0, pk - int(d * 0.5)): pk + int(d * 0.5) + 1] = 0
            if sel.sum() < w * 0.3:
                continue
            xs = cx[sel] + x
            ys_ = cy[sel] + y
            a_, b_ = np.polyfit(xs, ys_, 1)
            res = np.abs(a_ * xs + b_ - ys_)
            keep = res < max(1.5, lt)
            if keep.sum() > 10:
                a_, b_ = np.polyfit(xs[keep], ys_[keep], 1)
            used |= sel
            segs.append(StaffLine(int(xs.min()), int(xs.max()), float(a_), float(b_),
                                  float(np.median(lens[ok][sel]))))
    # merging of collinear segments (interrupted line)
    segs.sort(key=lambda s: (round(s.ymid() / max(lt, 1)), s.x0))
    merged: list[StaffLine] = []
    for s in sorted(segs, key=lambda s: s.x0):
        for m in merged:
            gap = s.x0 - m.x1
            if -d < gap < 4 * d and abs(m.y((m.x1 + s.x0) / 2) - s.y((m.x1 + s.x0) / 2)) < lt + 1.5:
                # average weighted by length
                wl, ws = m.x1 - m.x0, s.x1 - s.x0
                xm = (min(m.x0, s.x0) + max(m.x1, s.x1)) / 2
                ym = (m.y(xm) * wl + s.y(xm) * ws) / (wl + ws)
                a = (m.a * wl + s.a * ws) / (wl + ws)
                m.a, m.b = a, float(ym - a * xm)
                m.x0, m.x1 = min(m.x0, s.x0), max(m.x1, s.x1)
                break
        else:
            merged.append(s)
    # very fragmented staff line (scan, tight notes sitting on the line): collinear pieces even far apart, if
    # they do not overlap
    tol = max(lt, 1.5) + 0.5
    changed = True
    while changed:
        changed = False
        merged.sort(key=lambda m: m.ymid())
        for i in range(len(merged)):
            m = merged[i]
            for j in range(i + 1, len(merged)):
                s = merged[j]
                if s.ymid() - m.ymid() > 3 * tol + abs(m.a) * binary.shape[1]:
                    break
                if s.x0 < m.x1 - d and m.x0 < s.x1 - d:
                    # they overlap: the same line twice (neighbouring pieces) or two different lines (slur,
                    # hairpin along the line)
                    ox0, ox1 = max(m.x0, s.x0), min(m.x1, s.x1)
                    if max(abs(m.y(ox0) - s.y(ox0)), abs(m.y(ox1) - s.y(ox1))) > max(1.5, 0.5 * lt) + 0.5:
                        continue
                    if abs(m.thickness - s.thickness) > max(1.5, 0.5 * lt):
                        continue
                    big, small = (m, s) if m.x1 - m.x0 >= s.x1 - s.x0 else (s, m)
                    m.a, m.b = big.a, big.b
                    m.x0, m.x1 = min(m.x0, s.x0), max(m.x1, s.x1)
                    del merged[j]
                    changed = True
                    break
                left, right = (m, s) if m.x0 < s.x0 else (s, m)
                xc = (left.x1 + right.x0) / 2
                # each one extended to the middle of the gap
                if abs(left.y(xc) - right.y(xc)) > tol:
                    continue
                if abs(left.y(left.x0) - right.y(left.x0)) > tol + 2 or abs(left.y(right.x1) - right.y(right.x1)) > tol + 2:
                    continue
                wl, ws = m.x1 - m.x0, s.x1 - s.x0
                xm = (min(m.x0, s.x0) + max(m.x1, s.x1)) / 2
                ym = (m.y(xm) * wl + s.y(xm) * ws) / (wl + ws)
                a = (m.a * wl + s.a * ws) / (wl + ws)
                m.a, m.b = a, float(ym - a * xm)
                m.x0, m.x1 = min(m.x0, s.x0), max(m.x1, s.x1)
                del merged[j]
                changed = True
                break
            if changed:
                break
    return merged


def _ink_along(binary, line: StaffLine, x0: int, x1: int, lt: float) -> float:
    """Share of columns with ink on the line (even under a beam)."""
    h = binary.shape[0]
    xs = np.arange(max(0, x0), min(binary.shape[1], x1 + 1), 2)
    if len(xs) == 0:
        return 0.0
    ys = np.round(line.y(xs)).astype(int)
    k = max(1, int(np.ceil(lt / 2)))
    hit = np.zeros(len(xs), bool)
    for o in range(-k, k + 1):
        yy = np.clip(ys + o, 0, h - 1)
        hit |= binary[yy, xs] > 0
    return float(hit.mean())


def _complete_staves(binary, lines: list[StaffLine], used: list[bool], space: float, lt: float) -> list[Staff]:
    """Staves with an outer line masked (beams lying on it): 4 regular lines are looked for and
    the 5th is deduced if the image confirms it."""
    d = space + lt
    out = []
    idx = [i for i in range(len(lines)) if not used[i]]
    idx.sort(key=lambda i: lines[i].ymid())
    for a in range(len(idx)):
        if used[idx[a]]:
            continue
        chain = [idx[a]]
        for b in idx[a + 1:]:
            if used[b] or len(chain) == 4:
                continue
            cur, o = lines[chain[-1]], lines[b]
            ox0, ox1 = max(cur.x0, o.x0), min(cur.x1, o.x1)
            if ox1 - ox0 < 0.7 * min(cur.x1 - cur.x0, o.x1 - o.x0):
                continue
            dy = float(o.y((ox0 + ox1) / 2) - cur.y((ox0 + ox1) / 2))
            if 0.75 * d <= dy <= 1.3 * d:
                chain.append(b)
            elif dy > 1.3 * d:
                break
        if len(chain) != 4:
            continue
        ls = [lines[k] for k in chain]
        xm = np.median([(x.x0 + x.x1) / 2 for x in ls])
        ys = [float(x.y(xm)) for x in ls]
        gaps = np.diff(ys)
        if gaps.std() > 0.15 * gaps.mean():
            continue
        lens = [x.x1 - x.x0 for x in ls]
        if min(lens) < 0.3 * max(lens):
            continue
        g = float(gaps.mean())
        x0 = int(np.median([x.x0 for x in ls]))
        x1 = int(np.median([x.x1 for x in ls]))
        slope = float(np.mean([x.a for x in ls]))
        best = None
        for sign, ref in ((-1, ls[0]), (1, ls[-1])):
            yc = float(ref.y(xm)) + sign * g
            cand = StaffLine(x0, x1, slope, yc - slope * xm, float(np.median([x.thickness for x in ls])))
            score = _ink_along(binary, cand, x0, x1, lt)
            if best is None or score > best[0]:
                best = (score, sign, cand)
        if best[0] < 0.6:
            continue
        new = [best[2]] + ls if best[1] < 0 else ls + [best[2]]
        for k in chain:
            used[k] = True
        out.append(Staff(new, x0, x1, float(np.median([x.thickness for x in ls]))))
    return out


def _group_staves(lines: list[StaffLine], space: float, lt: float, binary=None) -> list[Staff]:
    d = space + lt
    lines = sorted(lines, key=lambda l: l.ymid())
    used = [False] * len(lines)
    staves = []
    for i, l in enumerate(lines):
        if used[i]:
            continue
        chain = [i]
        cur = l
        skipped = False
        while len(chain) < 5:
            best, best_err = None, None
            far = None  # line at two staff spaces: a line is missing between the two
            for j in range(chain[-1] + 1, len(lines)):
                if used[j] or j in chain:
                    continue
                o = lines[j]
                ox0, ox1 = max(cur.x0, o.x0), min(cur.x1, o.x1)
                if ox1 - ox0 < 0.5 * min(cur.x1 - cur.x0, o.x1 - o.x0):
                    continue
                xm = (ox0 + ox1) / 2
                dy = float(o.y(xm) - cur.y(xm))
                if 1.8 * d <= dy <= 2.25 * d and far is None and \
                        (o.x1 - o.x0) >= 0.6 * (cur.x1 - cur.x0):
                    far = j
                if dy > 2.3 * d:
                    break
                if 0.6 * d <= dy <= 1.5 * d:
                    # at equal gap, the longest line (a short fragment may be a piece of slur or beam)
                    err = abs(dy - d) + 0.15 * d * (1 - min(1.0, (o.x1 - o.x0) / max(1, cur.x1 - cur.x0)))
                    if best is None or err < best_err:
                        best, best_err = j, err
            if best is None and far is not None and not skipped and binary is not None and \
                    len(chain) <= 3:
                # line covered with notes, absent from the segments: interpolated if the ink confirms it over
                # a good part of the width
                o = lines[far]
                x0_, x1_ = max(cur.x0, o.x0), min(cur.x1, o.x1)
                cand = StaffLine(x0_, x1_, (cur.a + o.a) / 2, (cur.b + o.b) / 2, cur.thickness)
                if _ink_along(binary, cand, x0_, x1_, lt) >= 0.5:
                    lines.append(cand)
                    used.append(False)
                    chain.append(len(lines) - 1)
                    best = far
                    skipped = True
            if best is None:
                break
            chain.append(best)
            cur = lines[best]
        if len(chain) == 5:
            # an almost horizontal slur just above the staff may pass for its 1st line: if there is a regular
            # line under the 5th, the five longest lines are kept (the real line runs along the whole staff)
            for _ in range(2):
                last = lines[chain[-1]]
                nxt = None
                for j in range(chain[-1] + 1, len(lines)):
                    if used[j] or j in chain:
                        continue
                    o = lines[j]
                    ox0, ox1 = max(last.x0, o.x0), min(last.x1, o.x1)
                    if ox1 - ox0 < 0.5 * min(last.x1 - last.x0, o.x1 - o.x0):
                        continue
                    dy = float(o.y((ox0 + ox1) / 2) - last.y((ox0 + ox1) / 2))
                    if dy > 1.6 * d:
                        break
                    if 0.8 * d <= dy <= 1.2 * d:
                        nxt = j
                        break
                if nxt is None:
                    break
                first = lines[chain[0]]
                if (lines[nxt].x1 - lines[nxt].x0) > 1.25 * (first.x1 - first.x0):
                    chain = chain[1:] + [nxt]
                else:
                    break
            ls = [lines[k] for k in chain]
            xm = np.median([(x.x0 + x.x1) / 2 for x in ls])
            gaps = np.diff([float(x.y(xm)) for x in ls])
            if gaps.std() > 0.2 * gaps.mean():
                continue
            lens = [x.x1 - x.x0 for x in ls]
            if min(lens) < 0.3 * max(lens) and binary is not None:
                # very fragmented inner line (tight notes on the line, scan): replaced by the line
                # interpolated between its neighbours if the ink confirms it
                x0_ = int(np.median([x.x0 for x in ls]))
                x1_ = int(np.median([x.x1 for x in ls]))
                fixed = list(ls)
                for q in range(1, 4):
                    if lens[q] >= 0.3 * max(lens):
                        continue
                    up, dn = ls[q - 1], ls[q + 1]
                    if min(up.x1 - up.x0, dn.x1 - dn.x0) < 0.3 * max(lens):
                        break
                    a_ = (up.a + dn.a) / 2
                    b_ = (up.b + dn.b) / 2
                    cand = StaffLine(x0_, x1_, a_, b_, ls[q].thickness)
                    if _ink_along(binary, cand, x0_, x1_, lt) >= 0.6:
                        fixed[q] = cand
                ls = fixed
                lens = [x.x1 - x.x0 for x in ls]
            if min(lens) < 0.3 * max(lens):
                continue  # volta bracket + beams: not a staff (lines of very unequal lengths)
            for k in chain:
                used[k] = True
            x0 = int(np.median([x.x0 for x in ls]))
            x1 = int(np.median([x.x1 for x in ls]))
            staves.append(Staff(ls, x0, x1, float(np.median([x.thickness for x in ls]))))
    staves.sort(key=lambda s: s.top((s.x0 + s.x1) / 2))
    for k, s in enumerate(staves):
        s.index = k
    _group_staves.used = used
    return staves


def _connected(binary: np.ndarray, a: Staff, b: Staff) -> bool:
    """True if a system line, a brace or a bracket connects a and b."""
    d = a.space
    x0 = min(a.x0, b.x0)
    # the system line may be far to the left when group brackets come in between
    xa, xb = int(max(0, x0 - 6.0 * d)), int(min(binary.shape[1] - 1, max(a.x0, b.x0) + 0.6 * d))
    y0 = int(np.ceil(a.bottom(x0))) + 1
    y1 = int(np.floor(b.top(x0))) - 1
    if y1 <= y0:
        return True
    band = binary[y0:y1, xa:xb + 1].copy()
    band[:, 1:] |= binary[y0:y1, xa:xb]       # slanted system line (scan): ±1 pixel
    band[:, :-1] |= binary[y0:y1, xa + 1:xb + 1]
    cols = band.sum(axis=0)
    if y1 - y0 > 14 * d:
        # large gap (percussion staves, groups of a full score): only a continuous system line connects the
        # two staves
        return bool(cols.max() >= 0.97 * (y1 - y0)) or _late_system_line(binary, a, b, y0, y1, xb)
    rows = band.any(axis=1)
    if rows.mean() < 0.97:
        return _late_system_line(binary, a, b, y0, y1, xb)
    # a continuous column (or a brace): vertical continuity is checked
    if cols.max() >= 0.6 * (y1 - y0):
        return True
    if rows.all():
        # ink on every row: a brace (one stroke from one staff to the other), not the hooks of two brackets with a
        # system separator ("//") and a measure number between them
        import cv2
        n_, lab = cv2.connectedComponents(band.astype(np.uint8), connectivity=8)
        top = set(np.unique(lab[:2])) - {0}
        bot = set(np.unique(lab[-2:])) - {0}
        if top & bot:
            return True
    return _late_system_line(binary, a, b, y0, y1, xb)



def _system_separator(binary: np.ndarray, a: Staff, b: Staff) -> bool:
    """System separator "//" (two thick parallel strokes rising to the right) in the left margin between the
    staves a and b: they belong to two systems, whatever connects them (brackets, barlines)."""
    import cv2
    d = float(a.space)
    x0 = min(a.x0, b.x0)
    xa, xb = int(max(0, x0 - 12 * d)), int(min(binary.shape[1] - 1, max(a.x0, b.x0) + 1 * d))
    y0, y1 = int(np.ceil(a.bottom(x0))) + 1, int(np.floor(b.top(x0))) - 1
    if y1 - y0 < 2 * d or xb - xa < 3 * d:
        return False
    band = binary[y0:y1, xa:xb].astype(np.uint8)
    n, lab, stats, _c = cv2.connectedComponentsWithStats(band, connectivity=8)
    cands = []
    for k in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[k])
        if not (1.5 * d <= w <= 6 * d and 0.3 * d <= h <= 3 * d and w > h) or area / max(1.0, w) < 0.25 * d:
            continue
        ys, xs = np.nonzero(lab == k)
        if len(xs) < 10:
            continue
        sl = float(np.polyfit(xs, ys, 1)[0])
        if -1.5 < sl < -0.15:
            cands.append((x, y, w, h))
    return any(abs(c1[0] - c2[0]) <= 1.5 * d and 0.3 * d <= abs(c1[1] - c2[1]) <= 2.5 * d
               and abs(c1[2] - c2[2]) <= 1.5 * d
               # small strokes (between two very full systems): twice the same one, right under the other
               and (min(c1[2], c2[2]) >= 2.0 * d or max(abs(c1[0] - c2[0]), abs(c1[2] - c2[2]),
                                                       abs(c1[3] - c2[3])) <= 0.25 * d)
               for i, c1 in enumerate(cands) for c2 in cands[i + 1:])


def _late_system_line(binary: np.ndarray, a: Staff, b: Staff, y0: int, y1: int, xb: int) -> bool:
    """System line to the right of where the staves seem to start: the lines of a staff were
    extended to the left past the system line (brace, bracket, ink in the margin), so the line
    falls after the searched band. Only an unbroken column over the whole gap, close to the start
    of the staves, counts (a clef or a note never crosses the gap between two staves)."""
    if y1 - y0 < 2:
        return False
    d = a.space
    xe = int(min(binary.shape[1] - 1, max(a.x0, b.x0) + 2.5 * d))
    if xe <= xb:
        return False
    band = binary[y0:y1, xb:xe + 1].copy()
    band[:, 1:] |= binary[y0:y1, xb:xe]
    band[:, :-1] |= binary[y0:y1, xb + 1:xe + 1]
    return bool(band.sum(axis=0).max() >= 0.97 * (y1 - y0))


def _barline_columns(binary: np.ndarray, a: Staff, b: Staff) -> bool:
    """True if barlines cross the space between a and b."""
    d = a.space
    y0 = int(np.ceil(max(a.bottom(a.x0), a.bottom(a.x1)))) + 2
    y1 = int(np.floor(min(b.top(b.x0), b.top(b.x1)))) - 2
    if y1 - y0 < 2:
        return True
    x0, x1 = max(a.x0, b.x0) + int(3 * d), min(a.x1, b.x1)
    band = binary[y0:y1, x0:x1 + 1]
    # slightly slanted or interrupted barline (scan): column widened by ±1 pixel
    band3 = band.copy()
    band3[:, 1:] |= band[:, :-1]
    band3[:, :-1] |= band[:, 1:]
    full = band3.sum(axis=0) >= (y1 - y0) * 0.95
    # a system barline also crosses both staves top to bottom (a "1. / 2." repeat bracket or a stem only goes
    # down into the space)
    n = 0
    for k in np.flatnonzero(full):
        x = x0 + int(k)
        sub = binary[:, max(0, x - 1):x + 2].max(axis=1)
        ya0, ya1 = int(round(a.top(x))), int(round(a.bottom(x)))
        yb0, yb1 = int(round(b.top(x))), int(round(b.bottom(x)))
        if sub[ya0:ya1 + 1].mean() >= 0.9 and sub[yb0:yb1 + 1].mean() >= 0.9:
            n += 1
    return n >= 2


def _parallel_lines(st: Staff) -> None:
    """The lines of a staff are parallel: a line whose slope deviates from that of the others
    (fit distorted by a text, a beam…) is recomputed from its neighbours."""
    if st.n_lines != 5:
        return
    slopes = np.array([ln.a for ln in st.lines])
    med = float(np.median(slopes))
    bad = [k for k, ln in enumerate(st.lines) if abs(ln.a - med) > 0.004]
    if not bad or len(bad) > 2:
        return
    xm = (st.x0 + st.x1) / 2
    good = [k for k in range(5) if k not in bad]
    ys = {k: float(st.lines[k].y(xm)) for k in good}
    gaps = np.diff([ys[k] for k in good]) / np.diff(good)
    gap = float(np.median(gaps)) if len(gaps) else st.space
    for k in bad:
        ref = min(good, key=lambda g: abs(g - k))
        y = ys[ref] + (k - ref) * gap
        ln = st.lines[k]
        ln.a = med
        ln.b = y - med * xm


def _irregular(st: Staff) -> bool:
    """Clearly unequal gaps between lines at one end of the staff (badly fitted lines: short
    pieces, slightly curved page)."""
    if st.n_lines != 5 or len(st.lines) != 5:
        return False
    for x in (st.x0, st.x1):
        g = np.diff([float(ln.y(x)) for ln in st.lines])
        m = float(np.median(g))
        if m <= 0 or np.abs(g - m).max() > max(1.5, 0.15 * m):
            return True
    return False


def _refit_irregular(binary, st: Staff, lt: float) -> None:
    """Staff with badly fitted lines (unequal gaps at one end): each line is found again on the
    image along the whole staff (ink row closest to the expected position, with the regular
    gaps of the staff), then refitted. Kept only if the gaps become regular."""
    if not _irregular(st):
        return
    H, W = binary.shape
    xm = (st.x0 + st.x1) / 2
    gap = float(np.median(np.diff([float(ln.y(xm)) for ln in st.lines])))
    if gap <= 2:
        return
    step = max(4, int(gap))
    half = max(3, int(gap))
    lim = 0.4 * gap
    xs = list(range(int(st.x0) + half, int(st.x1) - half, step))
    if len(xs) < 6:
        return
    # middle of the staff: reference position (middle line, usually the best fitted), the other lines at
    # regular intervals around it
    new = []
    for k, ln in enumerate(st.lines):
        pts = []
        for x in xs:
            y0 = float(st.lines[2].y(x)) + (k - 2) * gap
            ya, yb = int(max(0, y0 - lim)), int(min(H - 1, y0 + lim))
            if yb <= ya:
                continue
            band = binary[ya:yb + 1, max(0, x - half):min(W, x + half)]
            rows = band.mean(axis=1)
            ok = np.flatnonzero(rows >= 0.8)
            if not len(ok):
                continue
            # contiguous full rows: the one closest to the expected position
            runs, cur = [], [ok[0]]
            for r_ in ok[1:]:
                if r_ == cur[-1] + 1:
                    cur.append(r_)
                else:
                    runs.append(cur)
                    cur = [r_]
            runs.append(cur)
            runs = [r_ for r_ in runs if len(r_) <= lt * 1.8 + 2]
            if not runs:
                continue
            c = min((ya + (r_[0] + r_[-1]) / 2.0 for r_ in runs), key=lambda v: abs(v - y0))
            pts.append((x, c))
        if len(pts) < max(5, 0.3 * len(xs)):
            return
        px = np.array([p[0] for p in pts], float)
        py = np.array([p[1] for p in pts], float)
        a_, b_ = np.polyfit(px, py, 1)
        res = np.abs(a_ * px + b_ - py)
        keep = res < max(1.5, lt)
        if keep.sum() >= 5:
            a_, b_ = np.polyfit(px[keep], py[keep], 1)
        new.append((float(a_), float(b_)))
    old = [(ln.a, ln.b) for ln in st.lines]
    for ln, (a_, b_) in zip(st.lines, new):
        ln.a, ln.b = a_, b_
    if _irregular(st):
        for ln, (a_, b_) in zip(st.lines, old):
            ln.a, ln.b = a_, b_


def _extend_staff(binary, st: Staff, lt: float) -> None:
    """Extends a staff whose lines, interrupted by the scan, were found only over part of the
    width: it advances by slices as long as the five lines carry ink and the staff spaces
    stay clear."""
    d = st.space
    W = binary.shape[1]
    step = max(4, int(2 * d))

    def ok(xa, xb):
        if xa < 0 or xb > W - 1:
            return False
        if min(_ink_along(binary, ln, xa, xb, lt) for ln in st.lines) < (0.3 if RELAX[0] else 0.45):
            return False
        mids = [StaffLine(xa, xb, a.a, (a.b + b.b) / 2, lt, getattr(a, "bend", None)) for a, b in zip(st.lines, st.lines[1:])]
        return float(np.mean([_ink_along(binary, m_, xa, xb, 1.0) for m_ in mids])) < 0.5

    for direction in (-1, 1):
        miss = 0
        x = st.x0 if direction < 0 else st.x1
        last_ok = x
        while miss < 2:
            xa, xb = (x - step, x) if direction < 0 else (x, x + step)
            if ok(xa, xb):
                last_ok = xa if direction < 0 else xb
                miss = 0
            else:
                miss += 1
            x = xa if direction < 0 else xb
            if x <= 0 or x >= W - 1:
                break
        if direction < 0 and last_ok < st.x0:
            st.x0 = int(last_ok)
        elif direction > 0 and last_ok > st.x1:
            st.x1 = int(last_ok)
    for ln in st.lines:
        ln.x0, ln.x1 = min(ln.x0, st.x0), max(ln.x1, st.x1)


def _merge_collinear_staves(staves: list[Staff]) -> list[Staff]:
    """Staff cut into pieces (interrupted lines of a bad scan): two pieces at the same height,
    side by side, are joined into a single staff."""
    staves = sorted(staves, key=lambda s: (round(float(s.top((s.x0 + s.x1) / 2))), s.x0))
    changed = True
    while changed:
        changed = False
        for i in range(len(staves)):
            for j in range(len(staves)):
                if i == j:
                    continue
                a, b = staves[i], staves[j]
                if a.x0 > b.x0:
                    continue
                d = (a.space + b.space) / 2
                if abs(a.space - b.space) > 0.15 * d or b.x0 - a.x1 > (20 if RELAX[0] else 12) * d or b.x1 <= a.x1:
                    continue
                xj = (a.x1 + b.x0) / 2
                if abs(float(a.top(xj)) - float(b.top(xj))) > 0.4 * d:
                    continue
                lines = []
                for la, lb in zip(a.lines, b.lines):
                    wa, wb = la.x1 - la.x0, lb.x1 - lb.x0
                    x0, x1 = min(la.x0, lb.x0), max(la.x1, lb.x1)
                    xm = (x0 + x1) / 2
                    sl = (la.a * wa + lb.a * wb) / max(1, wa + wb)
                    ym = (float(la.y(xm)) * wa + float(lb.y(xm)) * wb) / max(1, wa + wb)
                    lines.append(StaffLine(x0, x1, sl, ym - sl * xm, (la.thickness + lb.thickness) / 2))
                m = Staff(lines, min(a.x0, b.x0), max(a.x1, b.x1), (a.line_thickness + b.line_thickness) / 2,
                          n_lines=a.n_lines)
                staves = [s_ for k, s_ in enumerate(staves) if k not in (i, j)] + [m]
                changed = True
                break
            if changed:
                break
    staves.sort(key=lambda s: s.top((s.x0 + s.x1) / 2))
    for k, s_ in enumerate(staves):
        s_.index = k
    return staves


FORCE_SINGLE = [False]  # separate part declared "one-line percussion staff"
RELAX = [False]         # broken staff lines: more tolerant joins and extensions


def _forced_single_line_staves(binary, lines: list[StaffLine], lt: float) -> list[Staff]:
    """One-line percussion part (chosen by the user): each long isolated line is a staff, even
    without a five-line staff on the page."""
    W = binary.shape[1]
    longs = [ln for ln in lines if ln.x1 - ln.x0 >= 0.45 * W and abs(ln.a) <= 0.01]
    if not longs:
        return []
    # assumed staff space: based on the thickness of the heads, unknown here; the typical vertical gap of the
    # signs is used (1/4 of the height of a barline)
    space = _single_line_space(binary, longs, lt)
    out = []
    for ln in sorted(longs, key=lambda l: l.ymid()):
        y = ln.ymid()
        if any(abs(o.ymid() - y) < 2.5 * space for o in longs if o is not ln and o.x1 - o.x0 > ln.x1 - ln.x0):
            continue
        if _ink_along(binary, ln, ln.x0, ln.x1, lt) < 0.85:
            continue
        ls = [StaffLine(ln.x0, ln.x1, ln.a, ln.b + k * space, ln.thickness) for k in (-2, -1, 0, 1, 2)]
        out.append(Staff(ls, ln.x0, ln.x1, ln.thickness, n_lines=1))
    return out


def _single_line_space(binary, lines, lt: float) -> float:
    """Staff space of a one-line staff: median height of the black heads sitting on the line (a
    head measures one staff space); failing that, 9 times the stroke thickness."""
    guess = max(6.0, 9.0 * lt)
    H, W = binary.shape
    hs = []
    for ln in lines[:6]:
        y = int(round(ln.ymid()))
        y0, y1 = max(0, int(y - 2 * guess)), min(H, int(y + 2 * guess))
        band = binary[y0:y1, ln.x0:ln.x1].astype(np.uint8).copy()
        # the opening erases the (thin) line and the stems, keeps the whole heads
        k = max(3, int(round(0.45 * guess)))
        blobs = cv2.morphologyEx(band, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        n, _, st, _ = cv2.connectedComponentsWithStats(blobs, connectivity=8)
        for i in range(1, n):
            x, yy, w, h, area = st[i]
            if 0.5 * guess <= h <= 1.8 * guess and 1.0 <= w / max(h, 1) <= 1.8 and area >= 0.55 * w * h:
                hs.append(h)
    if len(hs) >= 3:
        # the head looks slightly taller than the staff space (line erased, opening)
        return max(6.0, float(np.median(hs)) * 1.0)
    return guess


def _single_line_staves(binary, lines: list[StaffLine], staves: list[Staff], space: float, lt: float) -> list[Staff]:
    """One-line percussion staves (castanets, triangle…): long isolated line, aligned with the
    other staves. It becomes the middle line of a staff whose four other lines are virtual,
    so that the reading stays identical."""
    if not staves:
        return []
    x0s = np.array([s.x0 for s in staves])
    x1s = np.array([s.x1 for s in staves])
    width = float(np.median(x1s - x0s))
    used_y = []
    for st in staves:
        xm = (st.x0 + st.x1) / 2
        used_y.append((float(st.top(xm)) - 1.5 * space, float(st.bottom(xm)) + 1.5 * space))
    cand = []
    for ln in lines:
        if ln.x1 - ln.x0 < 0.6 * width or abs(ln.a) > 0.01:
            continue
        if np.min(np.abs(x0s - ln.x0)) > 3 * space and np.min(np.abs(x1s - ln.x1)) > 3 * space:
            # its ends may be broken: ink on both sides up to the ends of the staves (nothing beyond a trill line)
            xl, xr = int(np.median(x0s)), int(np.median(x1s))
            if ln.x1 - ln.x0 < 0.85 * width or not xl < ln.x0 < ln.x1 < xr \
                    or min(_ink_along(binary, ln, xl, ln.x0, lt), _ink_along(binary, ln, ln.x1, xr, lt)) < 0.5:
                continue
        y = ln.ymid()
        if any(a <= y <= b for a, b in used_y):
            continue
        # isolated: no other long line within 2 staff spaces (the two strokes of a long hairpin are not parallel to it)
        if any(o is not ln and o.x1 - o.x0 > 0.3 * width and abs(o.ymid() - y) < 2 * space
               and (o.x1 - o.x0 > 0.6 * width or abs(o.a - ln.a) * (o.x1 - o.x0) <= 0.15 * space) for o in lines):
            continue
        if _ink_along(binary, ln, ln.x0, ln.x1, lt) < 0.85:
            continue
        # volta bracket (1st / 2nd ending): the line is just above a staff and a small stroke goes down at its
        # left end (the line at the start of the system also goes up)
        near_above = any(0 < float(st.top((ln.x0 + ln.x1) / 2)) - y < 6 * space for st in staves)
        H = binary.shape[0]
        yy0, yy1 = int(round(y + lt)), int(min(H, round(y + 1.2 * space)))
        hook = yy1 > yy0 and binary[yy0:yy1, max(0, ln.x0 - 2):ln.x0 + 4].any(axis=1).mean() > 0.8
        uy0, uy1 = int(max(0, round(y - 1.2 * space))), int(round(y - lt))
        through = uy1 > uy0 and binary[uy0:uy1, max(0, ln.x0 - 4):ln.x0 + 6].any(axis=1).mean() > 0.8
        if near_above and hook and not through:
            continue
        cand.append(ln)
    out = []
    for ln in cand:
        ls = [StaffLine(ln.x0, ln.x1, ln.a, ln.b + k * space, ln.thickness) for k in (-2, -1, 0, 1, 2)]
        out.append(Staff(ls, ln.x0, ln.x1, ln.thickness, n_lines=1))
    return out


def _double_line_staves(binary, lines: list[StaffLine], staves: list[Staff], space: float, lt: float) -> list[Staff]:
    """Two-line percussion staves (announced in the full-score instruments): two long parallel
    lines, isolated, one or two staff spaces apart. They become the 3rd and 4th lines of a
    five-line staff (the others are virtual)."""
    if not staves:
        return []
    x0s = np.array([s.x0 for s in staves])
    x1s = np.array([s.x1 for s in staves])
    width = float(np.median(x1s - x0s))
    used_y = []
    for st in staves:
        xm = (st.x0 + st.x1) / 2
        used_y.append((float(st.top(xm)) - 1.0 * space, float(st.bottom(xm)) + 1.0 * space))
    longs = [ln for ln in lines if ln.x1 - ln.x0 >= 0.6 * width and abs(ln.a) <= 0.01
             and not any(a <= ln.ymid() <= b for a, b in used_y)
             and (np.min(np.abs(x0s - ln.x0)) <= 3 * space or np.min(np.abs(x1s - ln.x1)) <= 3 * space)]
    longs.sort(key=lambda l: l.ymid())
    out, taken = [], set()
    for i, a in enumerate(longs):
        if i in taken or i + 1 >= len(longs):
            continue
        b = longs[i + 1]
        gap = b.ymid() - a.ymid()
        if 0.8 * space <= gap <= 1.3 * space:
            vsp, k_up = gap, 2       # lines one staff space apart: 3rd and 4th lines
        elif 1.7 * space <= gap <= 2.4 * space:
            vsp, k_up = gap / 2, 1   # two staff spaces apart: 2nd and 4th lines
        else:
            continue
        # isolated: no other long line very close above or below
        if any(o is not a and o is not b and (abs(o.ymid() - a.ymid()) < 2 * space or abs(o.ymid() - b.ymid()) < 2 * space)
               and o.ymid() not in (a.ymid(), b.ymid()) for o in longs):
            continue
        if min(_ink_along(binary, a, a.x0, a.x1, lt), _ink_along(binary, b, b.x0, b.x1, lt)) < 0.8:
            continue
        x0, x1 = max(a.x0, b.x0), min(a.x1, b.x1)
        ls = [StaffLine(x0, x1, a.a, a.b + (k - k_up) * vsp, a.thickness) for k in range(5)]
        out.append(Staff(ls, x0, x1, a.thickness, n_lines=2))
        taken.update((i, i + 1))
    return out


_DIL_CACHE: list = []


def _vdil(img: np.ndarray, r: int) -> np.ndarray:
    """Image dilated vertically by ±r (ink less than r pixels above or below); kept for the
    following calls on the same image."""
    for im, rr, out in _DIL_CACHE:
        if im is img and rr == r:
            return out
    out = cv2.dilate((img > 0).astype(np.uint8), np.ones((2 * r + 1, 1), np.uint8))
    _DIL_CACHE.insert(0, (img, r, out))
    del _DIL_CACHE[3:]
    return out


def _track_left(binary: np.ndarray, st: Staff, x_min: int, lt: float) -> float:
    """Share of columns, from st.x0 to x_min, where at least four of the five lines are found by
    following the staff (common vertical offset that slides slowly)."""
    H, W = binary.shape
    d = float(st.space)
    lim = int(round(0.5 * d))
    r = max(1, int(round(lt / 2)))
    off = 0
    good = 0
    n = 0
    xs = [x for x in range(int(st.x0) - 1, int(x_min) - 1, -1)]
    stop = next((i for i, x in enumerate(xs) if not 0 <= x < W), len(xs))
    xs = xs[:stop]
    if not xs:
        return 0.0
    dil = _vdil(binary, r)
    xa = np.array(xs)
    Y = [np.round(ln.y(xa)).astype(int).tolist() for ln in st.lines]
    for i, x in enumerate(xs):
        n += 1
        col = dil[:, x]
        best = None
        for o in (off, off - 1, off + 1, off - 2, off + 2):
            if abs(o) > lim:
                continue
            k = 0
            for yl in Y:
                y = yl[i] + o
                if 0 <= y < H and col[y]:
                    k += 1
            if best is None or k > best[0]:
                best = (k, o)
        if best is None:
            continue
        if best[0] >= 4:
            good += 1
            off = best[1]
    return good / n if n else 0.0


def _track_lines(img: np.ndarray, st, x_from: int, x_to: int, lt: float, mids=None, need: int = 4) -> float:
    """Share of columns, from x_from towards x_to, where at least four of the five lines are found
    by following each line separately (offset specific to each line, sliding one pixel at a
    time: curved page, lines fitted on a short piece)."""
    H, W = img.shape
    d = float(st.space)
    lim = max(2, int(round(0.45 * d)))
    r = max(1, int(round(lt / 2)))
    step = 1 if x_to >= x_from else -1
    # starting offset of each line: where the ink best follows the line over the first columns (the fitted
    # line may already deviate from the stroke at the end of the staff)
    offs = []
    x_s = [x for x in range(int(x_from), int(x_to), step)][:max(6, int(3 * d))]
    x_s = [x for x in x_s if 0 <= x < W]
    for ln in st.lines:
        best = (0, 0)
        if x_s:
            ys = np.round(ln.y(np.array(x_s, float))).astype(int)
            for o in range(-lim, lim + 1):
                v = int((img[np.clip(ys + o, 0, H - 1), np.array(x_s)] > 0).sum())
                if v > best[0] or (v == best[0] and abs(o) < abs(best[1])):
                    best = (v, o)
        offs.append(best[1])
    xs = [x for x in range(int(x_from), int(x_to), step)]
    stop = next((i for i, x in enumerate(xs) if not 0 <= x < W), len(xs))
    xs = xs[:stop]
    if not xs:
        return 0.0
    dil = _vdil(img, r)
    xa = np.array(xs, float)
    Y = [np.round(ln.y(xa)).astype(int).tolist() for ln in st.lines]
    Yf = [ln.y(xa).tolist() for ln in st.lines] if mids is not None else None
    good = n = 0
    nl = len(st.lines)
    for i, x in enumerate(xs):
        n += 1
        found = 0
        col = dil[:, x]
        for k in range(nl):
            y = Y[k][i]
            ok_ = None
            ok0 = offs[k]
            for o in (ok0, ok0 - 1, ok0 + 1, ok0 - 2, ok0 + 2):
                if abs(o) > lim:
                    continue
                yy = y + o
                # (±r window cut at the image edge, as before)
                if 0 <= yy < H and col[yy]:
                    ok_ = o
                    break
            if ok_ is not None:
                offs[k] = ok_
                found += 1
        good += found >= need
        if mids is not None:
            for k in range(nl - 1):
                ym = int(round((Yf[k][i] + offs[k] + Yf[k + 1][i] + offs[k + 1]) / 2))
                mids[0] += 1
                mids[1] += bool(img[min(max(ym, 0), H - 1), x])
    return good / n if n else 0.0


def _bend_staff(binary: np.ndarray, hprobe: np.ndarray, st, lt: float, cs=None) -> bool:
    """Curved page (warped scan): the fitted straight lines deviate from the stroke over part of
    the staff (up to half a staff space: notes read one step too high or too low). The offset
    common to the five lines is measured column by column on the long horizontal strokes
    (hprobe), followed step by step, then added to the lines. Kept only if the lines fit the
    image better."""
    if len(st.lines) != 5 or getattr(st, "n_lines", 5) != 5 or any(getattr(l, "bend", None) for l in st.lines):
        return False
    H, W = hprobe.shape
    d = float(st.space)
    if d < 6:
        return False
    step = max(4, int(round(d)))
    half = step
    lim = int(round(0.6 * d))
    xs = np.arange(int(st.x0) + half, int(st.x1) - half, step)
    if len(xs) < 8:
        return False
    offs = np.arange(-lim, lim + 1)
    # support[i, j]: ink of the long strokes on the five lines shifted by offs[j], around xs[i]
    if cs is None:
        cs = np.cumsum(np.pad(hprobe.astype(np.int32), ((0, 0), (1, 0))), axis=1)
    sup = np.zeros((len(xs), len(offs)))
    r = max(0, int(round(lt / 2)))
    for ln in st.lines:
        ys = np.round(ln.y(xs)).astype(int)
        for j, o in enumerate(offs):
            row = np.zeros(len(xs))
            for dy in range(-r, r + 1):
                yy = np.clip(ys + o + dy, 0, H - 1)
                a_ = np.clip(xs - half, 0, W)
                b_ = np.clip(xs + half, 0, W)
                row = np.maximum(row, (cs[yy, b_] - cs[yy, a_]) / max(1, 2 * half))
            sup[:, j] += np.minimum(row, 1.0)
    # starting point: the best supported column near zero offset
    near0 = np.abs(offs) <= max(1, int(0.25 * d))
    i0 = int(np.argmax(sup[:, near0].max(axis=1)))
    if sup[i0, near0].max() < 3.5:
        return False
    path = np.full(len(xs), np.nan)
    path[i0] = offs[near0][int(np.argmax(sup[i0, near0]))]
    cont = max(1, int(round(0.25 * d)))
    for rng in (range(i0 + 1, len(xs)), range(i0 - 1, -1, -1)):
        prev = path[i0]
        for i in rng:
            ok = np.abs(offs - prev) <= cont
            j = int(np.argmax(np.where(ok, sup[i], -1)))
            if sup[i, j] >= 3.0:
                path[i] = offs[j]
                prev = offs[j]
    good = ~np.isnan(path)
    if good.sum() < 0.5 * len(xs):
        return False
    p = np.interp(xs, xs[good], path[good])
    # smoothing (running median): a note on the lines does not make a kink
    k = 2
    sm = np.array([np.median(p[max(0, i - k):i + k + 1]) for i in range(len(p))])
    if np.abs(sm).max() < max(1.5, 0.2 * d):
        return False

    def fit(lines_y):
        tot = hit = 0
        for f in lines_y:
            ys = np.round(f(xs)).astype(int)
            v = hprobe[np.clip(ys, 0, H - 1), xs] > 0
            if r:
                for dy in range(1, r + 1):
                    v |= hprobe[np.clip(ys + dy, 0, H - 1), xs] > 0
                    v |= hprobe[np.clip(ys - dy, 0, H - 1), xs] > 0
            tot += len(v)
            hit += int(v.sum())
        return hit / max(1, tot)
    before = fit([ln.y for ln in st.lines])
    bend = (xs.astype(np.float64), sm.astype(np.float64))
    after = fit([(lambda x, ln=ln: ln.a * np.asarray(x, float) + ln.b + np.interp(x, bend[0], bend[1]))
                 for ln in st.lines])
    if after < before + 0.05:
        return False
    for ln in st.lines:
        ln.bend = bend
    return True


def _occupied(staves, st, xa: float, xb: float) -> bool:
    """Another staff, at the same height, already occupies part of [xa, xb] (piece of the same
    staff seen separately: not extended over it)."""
    d = float(st.space)
    for o in staves:
        if o is st or o.x1 <= xa or o.x0 >= xb:
            continue
        xm = (max(xa, o.x0) + min(xb, o.x1)) / 2
        if abs(float(o.top(xm)) - float(st.top(xm))) < 2.5 * d:
            return True
    return False


def _system_bar_through(binary: np.ndarray, st, x: int) -> bool:
    """Vertical stroke (barline or brace at the start of a system) at x that covers the whole
    height of the staff."""
    H, W = binary.shape
    d = float(st.space)
    ys = [float(ln.y(np.array([x]))[0]) for ln in st.lines]
    y0, y1 = int(round(min(ys))), int(round(max(ys)))
    if y1 - y0 < 3 * d or y0 < 0 or y1 >= H:
        return False
    best = 0.0
    for xx in range(max(0, int(x - 0.5 * d)), min(W, int(x + 1.0 * d) + 1)):
        col = binary[y0:y1 + 1, max(0, xx - 1):xx + 2].max(axis=1) > 0
        best = max(best, float(col.mean()))
    return best >= 0.95


def _align_system_starts(binary: np.ndarray, staves, systems, lt: float, probe=None) -> None:
    """The staves of a system all start at the same place (brace, system barline). A staff whose
    start was not seen (tight notes on the lines at the start, scan) is extended to the left
    if its lines are clearly present there."""
    H, W = binary.shape
    for sys_ in systems:
        if len(sys_) < 2:
            continue
        x_min = min(int(staves[k].x0) for k in sys_)
        for k in sys_:
            st = staves[k]
            d = float(st.space)
            if st.x0 - x_min < 2 * d or len(st.lines) != 5:
                continue
            xs = np.arange(x_min, int(st.x0))
            r = max(1, int(round(lt)))
            cnt = np.zeros(len(xs), int)
            per = []
            for ln in st.lines:
                ys = np.round(ln.y(xs)).astype(int)
                hit = np.zeros(len(xs), bool)
                for dy in range(-r, r + 1):
                    hit |= binary[np.clip(ys + dy, 0, H - 1), np.clip(xs, 0, W - 1)] > 0
                cnt += hit
                if probe is not None:
                    hit = np.zeros(len(xs), bool)
                    for dy in range(-r, r + 1):
                        hit |= probe[np.clip(ys + dy, 0, H - 1), np.clip(xs, 0, W - 1)] > 0
                per.append(float(hit.mean()))
            ok_ = (cnt >= 4).mean() >= 0.7
            if not ok_ and len(per) == 5:
                # a pale or hatched line (scan): the four others clearly present are enough
                ok_ = sorted(per)[1] >= 0.75
            if not ok_ and probe is not None and len(st.lines) == 5 and not _occupied(staves, st, x_min, st.x0):
                # dotted, slightly curved lines: followed one by one
                ok_ = _track_lines(probe, st, int(st.x0) - 1, x_min - 1, lt) >= 0.75
            if not ok_:
                # system start barline crossing the whole staff where the others start: the staff starts there
                # too (warped page, badly followed lines) (missed start limited to a third of the staff: two
                # pages side by side do not form a system)
                ok_ = st.x0 - x_min <= 0.35 * (st.x1 - x_min) and not _occupied(staves, st, x_min, st.x0) \
                    and _system_bar_through(binary, st, x_min)
            if not ok_:
                # slightly curved lines (warped scan page): extended as straight lines they deviate from the
                # stroke. The staff is followed to the left, column by column, letting its height slide one
                # pixel at a time.
                ok_ = _track_left(binary, st, x_min, lt) >= 0.7
            if ok_:
                st.x0 = x_min
                for ln in st.lines:
                    ln.x0 = min(ln.x0, x_min)


def _align_page_margins(staves, systems, lt: float, probe) -> None:
    """Whole system seen too short (dotted lines at the start or end of all its staves): the
    systems of a page usually start and end at the same margins; each staff is extended to
    the common margin of the page when its lines are followed there (at least four out of
    five, clear staff spaces). An indented first system has no lines in the indent: it is not
    extended."""
    groups = [sy for sy in systems if sy]
    if len(groups) < 3 or probe is None:
        return
    d0 = float(np.median([st.space for st in staves])) if staves else 16.0
    starts = sorted(float(min(staves[k].x0 for k in sy)) for sy in groups)
    ends = sorted((float(max(staves[k].x1 for k in sy)) for sy in groups), reverse=True)
    need = max(2, int(np.ceil(0.3 * len(groups))))
    # common margin: the leftmost (rightmost) one shared by several systems
    x0p = next((v for v in starts if sum(1 for u in starts if abs(u - v) <= 2 * d0) >= need),
               float(np.median(starts)))
    x1p = next((v for v in ends if sum(1 for u in ends if abs(u - v) <= 2 * d0) >= need),
               float(np.median(ends)))
    for st in staves:
        if len(st.lines) != 5 or getattr(st, "n_lines", 5) != 5:
            continue
        d = float(st.space)
        if st.x0 - x0p > 2 * d and not _occupied(staves, st, x0p, st.x0):
            mm = [0, 0]
            if _track_lines(probe, st, int(st.x0) - 1, int(x0p) - 1, lt, mm) >= 0.75 and mm[0] and \
                    mm[1] / mm[0] < 0.6:
                st.x0 = int(x0p)
                for ln in st.lines:
                    ln.x0 = min(ln.x0, st.x0)
        if x1p - st.x1 > 2 * d and not _occupied(staves, st, st.x1, x1p):
            mm = [0, 0]
            if _track_lines(probe, st, int(st.x1) + 1, int(x1p) + 1, lt, mm) >= 0.75 and mm[0] and \
                    mm[1] / mm[0] < 0.6:
                st.x1 = int(x1p)
                for ln in st.lines:
                    ln.x1 = max(ln.x1, st.x1)


def _align_system_ends(binary: np.ndarray, staves, systems, lt: float, probe=None) -> None:
    """Counterpart of _align_system_starts for the end of the staves: a staff of a system that
    stops before the others (hatched lines at the end of the line) is extended to the end of
    the system if its lines are there (at least four out of five clearly present)."""
    H, W = binary.shape
    for sys_ in systems:
        if len(sys_) < 2:
            continue
        x_max = max(int(staves[k].x1) for k in sys_)
        for k in sys_:
            st = staves[k]
            d = float(st.space)
            if x_max - st.x1 < 2 * d or len(st.lines) != 5 or getattr(st, "n_lines", 5) != 5:
                continue
            xs = np.arange(int(st.x1) + 1, min(W, x_max + 1))
            if not len(xs):
                continue
            r = max(1, int(round(lt)))
            per = []
            for ln in st.lines:
                ys = np.round(ln.y(xs)).astype(int)
                hit = np.zeros(len(xs), bool)
                for dy in range(-r, r + 1):
                    hit |= (binary if probe is None else probe)[np.clip(ys + dy, 0, H - 1), xs] > 0
                per.append(float(hit.mean()))
            # clear staff spaces (not a block of ink: text, frame)
            mids = []
            for a, b in zip(st.lines, st.lines[1:]):
                ys = np.round((a.y(xs) + b.y(xs)) / 2).astype(int)
                mids.append(float((binary[np.clip(ys, 0, H - 1), xs] > 0).mean()))
            ok_ = sorted(per)[1] >= 0.75
            if _occupied(staves, st, st.x1, x_max):
                continue
            clear = float(np.mean(mids)) < 0.6
            if not (ok_ and clear) and probe is not None:
                # dotted, slightly curved lines: followed one by one (staff spaces measured between the
                # followed lines)
                mm = [0, 0]
                ok_ = _track_lines(probe, st, int(st.x1) + 1, x_max + 1, lt, mm) >= 0.75
                clear = mm[0] > 0 and mm[1] / mm[0] < 0.6
            if ok_ and clear:
                st.x1 = x_max
                for ln in st.lines:
                    ln.x1 = max(ln.x1, x_max)


def _bar_columns(binary: np.ndarray, st) -> list:
    """x values of the vertical strokes crossing the whole staff (barlines)."""
    H, W = binary.shape
    x0, x1 = int(st.x0), int(st.x1)
    if x1 - x0 < 10:
        return []
    xs = np.arange(x0, x1)
    top = np.clip(np.round(st.top(xs)).astype(int), 0, H - 1)
    bot = np.clip(np.round(st.bottom(xs)).astype(int), 0, H - 1)
    h = int(np.median(bot - top))
    if h < 4:
        return []
    y0 = int(np.median(top))
    band = binary[y0:y0 + h + 1, x0:x1] > 0
    full = band.mean(axis=0) >= 0.95
    out, k = [], 0
    while k < len(full):
        if full[k]:
            j = k
            while j < len(full) and full[j]:
                j += 1
            out.append(x0 + (k + j) / 2)
            k = j
        else:
            k += 1
    return out


def _inner_gaps(staves, ks) -> list:
    """Vertical gaps between the neighbouring staves ks, measured in the middle of what they share."""
    out = []
    for u, v in zip(ks, ks[1:]):
        su, sv = staves[u], staves[v]
        xm = (max(su.x0, sv.x0) + min(su.x1, sv.x1)) / 2
        out.append(float(sv.top(xm) - su.bottom(xm)))
    return out


def _merge_split_systems(binary: np.ndarray, staves, systems):
    """Full score cut into two "systems" (large gap between two instrument families,
    interrupted brace): two neighbouring systems of several staves, of the same width and
    whose barlines fall at the same x values, make only one."""
    if len(systems) < 2:
        return systems
    out = [list(systems[0])]
    for sys_ in systems[1:]:
        prev = out[-1]
        a, b = staves[prev[-1]], staves[sys_[0]]
        d = float(a.space)
        if _system_separator(binary, a, b):
            out.append(list(sys_))
            continue
        same_width = abs(a.x0 - b.x0) <= 1.0 * d and abs(a.x1 - b.x1) <= 1.0 * d
        n_min = 3
        if not same_width:
            # badly located line start on one staff (old engraving, bracket): the systems are compared by the
            # median of their staves
            xa0 = float(np.median([staves[k].x0 for k in prev]))
            xb0 = float(np.median([staves[k].x0 for k in sys_]))
            xa1 = float(np.median([staves[k].x1 for k in prev]))
            xb1 = float(np.median([staves[k].x1 for k in sys_]))
            # (common line end; the start may be missing on staves of hatched rests: the common barlines
            # decide)
            same_width = abs(xa1 - xb1) <= 4.0 * d and abs(xa0 - xb0) <= 12 * d
            n_min = 2 if same_width else 3
        merged = False
        if same_width and len(prev) == len(sys_) >= 3:
            # two systems with the same staves, one under the other, measures engraved at the same x values:
            # separated by a gap clearly larger than the gap between the staves of a system, they are two
            # systems
            gg_ = _inner_gaps(staves, prev) + _inner_gaps(staves, sys_)
            xm_ = (max(a.x0, b.x0) + min(a.x1, b.x1)) / 2
            if gg_ and float(b.top(xm_) - a.bottom(xm_)) >= 1.6 * float(np.median(gg_)) > 0:
                out.append(list(sys_))
                continue
        if same_width and len(prev) >= n_min and len(sys_) >= n_min:
            ba, bb = _bar_columns(binary, a), _bar_columns(binary, b)
            if len(ba) >= 3 and len(bb) >= 3:
                hit = sum(1 for x in ba if any(abs(x - y) <= 0.6 * d for y in bb))
                # one of the two staves may have extra "barlines" (stems of old engraving): the barlines of
                # the sparser one must almost all be found in the other
                short, long_ = (ba, bb) if len(ba) <= len(bb) else (bb, ba)
                hit_s = sum(1 for x in short if any(abs(x - y) <= 0.6 * d for y in long_))
                if hit >= 0.8 * max(len(ba), len(bb)) or (
                        hit_s >= max(4, 0.8 * len(short))
                        and len(long_) <= 3 * len(short)) or (
                        # rest staves (timpani…) under very busy brass: all their barlines are found above
                        hit_s >= max(5, 0.9 * len(short))
                        and len(long_) <= 4 * len(short)):
                    prev.extend(sys_)
                    merged = True
                else:
                    # inner barlines only (line start and end always coincide): groups of a full score with
                    # barlines interrupted between families (some classical editions), spurious columns
                    # (stems) in both lists
                    lo, hi = max(a.x0, b.x0) + 2 * d, min(a.x1, b.x1) - 2 * d
                    ia = [x for x in ba if lo < x < hi]
                    ib = [x for x in bb if lo < x < hi]
                    if len(ia) >= 4 and len(ib) >= 4:
                        hi_ = sum(1 for x in (ia if len(ia) <= len(ib) else ib)
                                  if any(abs(x - y) <= 0.6 * d for y in (ib if len(ia) <= len(ib) else ia)))
                        if hi_ >= 4 and hi_ >= 0.6 * min(len(ia), len(ib)):
                            prev.extend(sys_)
                            merged = True
        if not merged and same_width and RELAX[0] \
                and max(len(prev), len(sys_)) >= 3:
            # hatched lines and barlines (black-and-white scan): gap between the two "systems" equal to the
            # usual gap between staves of the same system and at least two common inner barlines
            gg = _inner_gaps(staves, prev) + _inner_gaps(staves, sys_)
            if gg:
                usual = float(np.median(gg))
                xm_ = (max(a.x0, b.x0) + min(a.x1, b.x1)) / 2
                gap = float(b.top(xm_) - a.bottom(xm_))
                lo, hi = max(a.x0, b.x0) + 2 * d, min(a.x1, b.x1) - 2 * d
                ia = [x for x in _bar_columns(binary, a) if lo < x < hi]
                ib = [x for x in _bar_columns(binary, b) if lo < x < hi]
                common = sum(1 for x in ia if any(abs(x - y) <= 0.6 * d for y in ib))
                # (gap clearly larger than inside a system: two systems unless most inner barlines coincide)
                need = 0.4 if gap <= 1.4 * usual else 0.7
                if os.environ.get("PS_DBGSYSMERGE"):
                    print("relax", round(gap), round(usual), common, len(ia), len(ib), flush=True)
                if usual > 0 and 0 < gap <= 2.0 * usual and common >= 2 \
                        and common >= need * min(len(ia), len(ib)):
                    prev.extend(sys_)
                    merged = True
        if not merged:
            out.append(list(sys_))
    return out


def _wavy_staff_lines(binary: np.ndarray, x0: int, x1: int, y0: int, y1: int, space: float, lt: float) -> list[StaffLine]:
    """Staff whose lines rise and fall across the page (sheet not flat in the scan), between the rows y0 and y1: five
    lines regularly spaced in nearly all the strips of the width, at heights that follow each other. [] otherwise."""
    n = int((x1 - x0) / (6 * space))
    if n < 8:
        return []
    edges = np.linspace(x0, x1, n + 1).astype(int)
    found = []   # (middle of the strip, height of the middle line, staff space) for each possible staff of the strip
    for a, b in zip(edges, edges[1:]):
        prof = binary[y0:y1, a:b].mean(axis=1)
        rows = np.nonzero(prof >= 0.6)[0]
        runs = np.split(rows, np.nonzero(np.diff(rows) > 1)[0] + 1) if len(rows) else []
        ys = [y0 + float(np.average(r_, weights=prof[r_])) for r_ in runs if len(r_) <= 2.5 * lt]
        found.append([((a + b) / 2, ys[k + 2], (ys[k + 4] - ys[k]) / 4) for k in range(len(ys) - 4)
                      if np.all(np.abs(np.diff(ys[k:k + 5]) - space) < 0.25 * space)])
    best: list = []
    for first in (c for strip in found[:max(1, n // 4)] for c in strip):
        chain = [first]
        for strip in found:
            for c in strip:
                # (from one strip to the next, less than half a staff space)
                if c[0] > chain[-1][0] and abs(c[1] - chain[-1][1]) < 0.5 * space:
                    chain.append(c)
                    break
        if len(chain) > len(best):
            best = chain
    if len(best) < 0.7 * n:
        return []
    xs, mid, sp = (np.array(v) for v in zip(*best))
    slope, b_ = np.polyfit(xs, mid, 1)
    d = float(np.median(sp))
    return [StaffLine(x0, x1, float(slope), float(b_ + (k - 2) * d), lt) for k in range(5)]


def _recover_gap_staves(binary: np.ndarray, staves: list[Staff], space: float, lt: float) -> list[Staff]:
    """Missed staff (hatched lines on a scan): between two neighbouring staves, a gap clearly
    larger than the usual gap is searched; five regularly spaced lines (staff space of the
    page) form a staff there. Avoids shifting all the following staves of a full score."""
    if len(staves) < 3:
        return []
    gaps = []
    for a, c in zip(staves, staves[1:]):
        xm = (max(a.x0, c.x0) + min(a.x1, c.x1)) / 2
        gaps.append(float(c.top(xm) - a.bottom(xm)))
    pos = [g for g in gaps if g > 0]
    if not pos:
        return []
    usual = float(np.median(pos))
    h = 4 * space
    out = []
    for (a, c), g in zip(zip(staves, staves[1:]), gaps):
        if g < usual + h + 0.6 * usual or g > 4 * (usual + h):
            continue
        x0, x1 = max(a.x0, c.x0), min(a.x1, c.x1)
        if x1 - x0 < 10 * space:
            continue
        xm = (x0 + x1) / 2
        y0 = int(a.bottom(xm) + 0.4 * usual)
        y1 = int(c.top(xm) - 0.4 * usual)
        if y1 - y0 < h:
            continue
        slope = (a.lines[-1].a + c.lines[0].a) / 2
        # horizontal profile along the slope of the neighbouring staves
        band = []
        xs = np.arange(int(x0), int(x1), 2)
        for y in range(y0, y1):
            ys = np.clip(np.round(y + slope * (xs - xm)).astype(int), 0, binary.shape[0] - 1)
            band.append(float(binary[ys, xs].mean()))
        prof = np.array(band)
        sm = np.maximum(prof, np.maximum(np.r_[prof[1:], 0], np.r_[0, prof[:-1]]))
        peaks = [i for i in range(1, len(sm) - 1) if sm[i] >= 0.35 and sm[i] >= sm[i - 1] and sm[i] >= sm[i + 1]]
        # merged peaks (plateaus)
        merged = []
        for i in peaks:
            if merged and i - merged[-1][-1] <= 2:
                merged[-1].append(i)
            else:
                merged.append([i])
        cands = [float(np.mean(m_)) for m_ in merged]
        best = None
        for k in range(len(cands) - 4):
            five = cands[k:k + 5]
            d = np.diff(five)
            if np.all(np.abs(d - space) < 0.25 * space):
                best = five
                break
        if best is None:
            lines = _wavy_staff_lines(binary, int(x0), int(x1), y0, y1, space, lt)
            if lines:
                out.append(Staff(lines, int(x0), int(x1), lt))
            continue
        lines = [StaffLine(int(x0), int(x1), slope, y0 + yy - slope * xm, lt) for yy in best]
        out.append(Staff(lines, int(x0), int(x1), lt))
    return out


def _join_line_fragments(lines: list[StaffLine], sp: float) -> list[StaffLine]:
    """Staff lines cut into pieces (old engraving, tight notes on the line): two pieces end to
    end, at the same height at their junction and aligned, make only one. Otherwise the
    grouping into staves, which requires an overlap, fails."""
    if len(lines) < 2:
        return lines
    out = sorted(lines, key=lambda l: l.x0)
    changed = True
    while changed:
        changed = False
        out.sort(key=lambda l: (round(l.ymid() / max(1.0, 0.5 * sp)), l.x0))
        for i, a in enumerate(out):
            if a.x1 - a.x0 < 4 * sp:
                continue
            for j, b in enumerate(out):
                if j == i or b.x0 < a.x1 - 0.5 * sp or b.x1 - b.x0 < 4 * sp:
                    continue
                if b.x0 - a.x1 > 0.25 * (a.x1 - a.x0 + b.x1 - b.x0) + 20 * sp:
                    continue
                xj = (a.x1 + b.x0) / 2
                if abs(float(a.y(xj)) - float(b.y(xj))) > max(1.5, 0.4 * sp):  # slightly curved page
                    continue
                # aligned: each piece extends the other up to its middle
                ma, mb = (a.x0 + a.x1) / 2, (b.x0 + b.x1) / 2
                if abs(float(b.y(ma)) - float(a.y(ma))) > 0.45 * sp or \
                        abs(float(a.y(mb)) - float(b.y(mb))) > 0.45 * sp:
                    continue
                xs = np.concatenate([np.linspace(a.x0, a.x1, 20), np.linspace(b.x0, b.x1, 20)])
                ys = np.concatenate([a.y(np.linspace(a.x0, a.x1, 20)), b.y(np.linspace(b.x0, b.x1, 20))])
                w = np.concatenate([np.full(20, a.x1 - a.x0), np.full(20, b.x1 - b.x0)]).astype(float)
                k_, c_ = np.polyfit(xs, ys, 1, w=np.sqrt(w))
                m = StaffLine(min(a.x0, b.x0), max(a.x1, b.x1), float(k_), float(c_),
                              max(a.thickness, b.thickness))
                out = [x for t, x in enumerate(out) if t not in (i, j)] + [m]
                changed = True
                break
            if changed:
                break
    return out


# staves added by hand on the read page ([x0, y0, x1, y1]): added to the detected ones (the reading re-reads
# them like the others)
FORCED: list = [[]]
# staves detected by mistake, deleted by hand on the read page ([x0, y0, x1, y1]): a staff whose middle falls
# in one of these frames is ignored
REMOVED: list = [[]]
# systems set by hand on the page ([y0, y1] bands): replace the detected grouping of the staves into systems
MANUAL_SYSTEMS: list = [[]]


def manual_grouping(staves, bands):
    """Systems set by hand: the staves whose middle falls in a band [y0, y1] form one system
    (bands in page order); a staff outside every band is dropped. Returns (kept staves,
    systems as lists of indices into the kept staves), or None when no band holds a staff."""
    clean = []
    for b in bands or []:
        try:
            y0, y1 = sorted((float(b[0]), float(b[1])))
        except (TypeError, ValueError, IndexError):
            continue
        if y1 > y0:
            clean.append((y0, y1))
    clean.sort()
    if not clean:
        return None
    groups, mids = [[] for _ in clean], []
    for st in staves:
        xm = (st.x0 + st.x1) / 2
        cy = (float(st.top(xm)) + float(st.bottom(xm))) / 2
        mids.append(cy)
    # a staff drawn by hand is always read: it joins the nearest system when no band holds it
    drawn = []
    for r in FORCED[0] or []:
        try:
            drawn.append((float(r[1]) + float(r[3])) / 2)
        except (TypeError, ValueError, IndexError):
            continue
    if drawn:
        from ..system_edits import cover
        clean = cover(clean, [cy for st, cy in zip(staves, mids)
                              if any(abs(cy - y) <= 3 * float(st.space) for y in drawn)], mids)
    for k, cy in enumerate(mids):
        for g, (y0, y1) in zip(groups, clean):
            if y0 <= cy <= y1:
                g.append(k)
                break
    if not any(groups):
        return None
    keep = sorted(k for g in groups for k in g)
    new_of = {k: j for j, k in enumerate(keep)}
    return [staves[k] for k in keep], [[new_of[k] for k in g] for g in groups if g]


def _drop_removed(staves) -> list:
    out = []
    for st in staves:
        xm = (st.x0 + st.x1) / 2
        ym = (float(st.top(xm)) + float(st.bottom(xm))) / 2
        hit = False
        for r in REMOVED[0] or []:
            try:
                x0, y0, x1, y1 = (float(v) for v in r[:4])
            except (TypeError, ValueError):
                continue
            if y0 <= ym <= y1 and x0 - 1 <= xm <= x1 + 1:
                hit = True
                break
        if not hit:
            out.append(st)
    return out


def _forced_staves(staves, sp: float, lt: float) -> list:
    out = []
    for r in FORCED[0] or []:
        try:
            x0, y0, x1, y1 = (float(v) for v in r[:4])
        except (TypeError, ValueError):
            continue
        cy = (y0 + y1) / 2
        xm = (x0 + x1) / 2
        if any(float(st.top(xm)) - sp <= cy <= float(st.bottom(xm)) + sp for st in staves):
            continue   # already detected
        top = cy - 2 * sp
        lines = [StaffLine(int(x0), int(x1), 0.0, top + k * sp, lt) for k in range(5)]
        st = Staff(lines, int(x0), int(x1), lt)
        st.forced = True
        out.append(st)
    return out


def _detect_staves_once(binary: np.ndarray) -> PageStaves:
    lt, sp = line_metrics(binary)
    lines = _line_segments(binary, lt, sp)
    lines = _join_line_fragments(lines, sp)
    if FORCE_SINGLE[0]:
        single = _forced_single_line_staves(binary, lines, lt)
        if single:
            for k, st in enumerate(single):
                st.index, st.system = k, k
            return PageStaves(single, [[k] for k in range(len(single))], float(single[0].space), lt, [])
    staves = _group_staves(lines, sp, lt, binary)
    lines_sorted = sorted(lines, key=lambda l: l.ymid())
    extra = _complete_staves(binary, lines_sorted, list(_group_staves.used), sp, lt)
    if extra:
        staves = sorted(staves + extra, key=lambda s: s.top((s.x0 + s.x1) / 2))
        for k, st in enumerate(staves):
            st.index = k
    warnings = []
    if not staves:
        return PageStaves([], [], sp + lt, lt, ["Aucune portée détectée sur cette page."])
    staves = _merge_collinear_staves(staves)
    for st in staves:
        _parallel_lines(st)
        _refit_irregular(binary, st, lt)
        _extend_staff(binary, st, lt)
    staves = _merge_collinear_staves(staves)
    space = float(np.median([s.space for s in staves]))
    rec = _recover_gap_staves(binary, staves, space, lt)
    if rec:
        for st in rec:
            _extend_staff(binary, st, lt)
        staves = sorted(staves + rec, key=lambda s: s.top((s.x0 + s.x1) / 2))
        for k, st in enumerate(staves):
            st.index = k
    if os.environ.get("PS_TWOLINE"):
        two = _double_line_staves(binary, lines_sorted, staves, space, lt)
        if two:
            staves = sorted(staves + two, key=lambda s: s.top((s.x0 + s.x1) / 2))
            for k, st in enumerate(staves):
                st.index = k
    single = _single_line_staves(binary, lines_sorted, staves, space, lt)
    if single:
        staves = sorted(staves + single, key=lambda s: s.top((s.x0 + s.x1) / 2))
        for k, st in enumerate(staves):
            st.index = k
    inside = [st for st in staves
              if sum(not 0 <= y < binary.shape[0] for y in st.line_ys((st.x0 + st.x1) / 2)) < 2]
    if inside and len(inside) < len(staves):
        # edge of the sheet in the scan, completed into a staff that lies half outside the image
        staves = inside
        for k, st in enumerate(staves):
            st.index = k
    if REMOVED[0]:
        kept = _drop_removed(staves)
        if kept and len(kept) < len(staves):
            ids = {id(st) for st in kept}
            gone = [(float(st.top((st.x0 + st.x1) / 2)), float(st.bottom((st.x0 + st.x1) / 2)))
                    for st in staves if id(st) not in ids]
            staves = kept
            for st in staves:
                st.dropped = gone   # their names in the margin belong to no other staff (text.instrument_names)
            for k, st in enumerate(staves):
                st.index = k
    forced = _forced_staves(staves, sp, lt) if FORCED[0] else []
    if forced:
        staves = sorted(staves + forced, key=lambda s: s.top((s.x0 + s.x1) / 2))
        for k, st in enumerate(staves):
            st.index = k
    # systems
    systems: list[list[int]] = [[0]]
    for i in range(1, len(staves)):
        a, b = staves[i - 1], staves[i]
        if not _system_separator(binary, a, b) and (_connected(binary, a, b) or _barline_columns(binary, a, b)):
            systems[-1].append(i)
        else:
            systems.append([i])
    systems = _merge_split_systems(binary, staves, systems)
    if forced:
        # staff added by hand: in the neighbouring system (the previous one, otherwise the next)
        out_ = []
        for sys_ in systems:
            if all(getattr(staves[k], "forced", False) for k in sys_) and out_:
                out_[-1].extend(sys_)
            else:
                out_.append(list(sys_))
        if len(out_) > 1 and all(getattr(staves[k], "forced", False) for k in out_[0]):
            out_[1] = out_[0] + out_[1]
            out_.pop(0)
        # staff added at the edge of a system: it connects this system to the neighbour when the gap is that
        # of the inside of a system (not the gap between two systems)

        def gap(i, j):
            a_, b_ = staves[i], staves[j]
            xm_ = (max(a_.x0, b_.x0) + min(a_.x1, b_.x1)) / 2
            return float(b_.top(xm_) - a_.bottom(xm_))
        inner = [gap(sy[k], sy[k + 1]) for sy in out_ for k in range(len(sy) - 1)]
        usual = float(np.median(inner)) if inner else 6 * sp
        k = 0
        while k < len(out_) - 1:
            a_, b_ = out_[k][-1], out_[k + 1][0]
            if (getattr(staves[a_], "forced", False) or getattr(staves[b_], "forced", False)) \
                    and gap(a_, b_) <= 1.8 * usual:
                out_[k] = out_[k] + out_.pop(k + 1)
                continue
            k += 1
        systems = out_
    if MANUAL_SYSTEMS[0]:
        got = manual_grouping(staves, MANUAL_SYSTEMS[0])
        if got is not None:
            staves, systems = got
            for k, st in enumerate(staves):
                st.index = k
    for si, sys_ in enumerate(systems):
        for k in sys_:
            staves[k].system = si
    # dotted lines (scan): presence of the lines judged on the image with the horizontal holes filled (one
    # staff space at most)
    probe = None
    k_ = max(3, int(round(space + lt)))
    probe = cv2.morphologyEx(binary.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((1, k_), np.uint8))
    _align_system_starts(binary, staves, systems, lt, probe)
    _align_system_ends(binary, staves, systems, lt, probe)
    if probe is not None:
        before = [(st.x0, st.x1) for st in staves]
        _align_page_margins(staves, systems, lt, probe)
        if before != [(st.x0, st.x1) for st in staves]:
            # widened systems: their other staves follow
            _align_system_starts(binary, staves, systems, lt, probe)
            _align_system_ends(binary, staves, systems, lt, probe)
    groups = {}
    for si, sys_ in enumerate(systems):
        if len(sys_) >= 2:
            try:
                groups[si] = staff_groups(binary, staves, sys_)
            except Exception:  # noqa: BLE001 - never blocking
                groups[si] = []
    sizes = [len(s) for s in systems]
    if len(set(sizes)) > 1:
        warnings.append("Les systèmes n'ont pas tous le même nombre de portées : "
                        "vérifiez l'attribution des portées aux instruments.")
    return PageStaves(staves, systems, space, lt, warnings, groups)


def _staves_score(res: PageStaves, width: int) -> float:
    """Quality of a detection: total length of the staves (in page widths), minus the staves of
    systems that do not have the usual number of staves."""
    if not res.staves:
        return -1e9
    sizes = [len(s) for s in res.systems]
    mode = max(set(sizes), key=lambda v: (sizes.count(v), v))
    off = sum(n for n in sizes if n != mode)
    cov = sum(min(st.x1 - st.x0, width) for st in res.staves) / max(1, width)
    short = 0
    for sys_ in res.systems:
        w = max(res.staves[k].x1 - res.staves[k].x0 for k in sys_)
        short += sum(1 for k in sys_ if res.staves[k].x1 - res.staves[k].x0 < 0.75 * w)
    return cov - 1.5 * off - 0.5 * short


def _gap_irregularity(res: PageStaves) -> float:
    """Largest gap between neighbouring staves of a system relative to the median gap (inf if two
    staves overlap)."""
    worst = 0.0
    sp = res.space or 16.0
    for sys_ in res.systems:
        if len(sys_) < 3:
            continue
        gg = []
        for u, v in zip(sys_, sys_[1:]):
            su, sv = res.staves[u], res.staves[v]
            xm_ = (max(su.x0, sv.x0) + min(su.x1, sv.x1)) / 2
            gg.append(float(sv.top(xm_) - su.bottom(xm_)))
        med = float(np.median(gg))
        if min(gg) < 0 or med <= 0:
            return float("inf")
        if max(gg) > 6 * sp:
            worst = max(worst, max(gg) / med)
    return worst


def _looks_broken(res: PageStaves) -> bool:
    if not res.staves or len(res.staves) < 2:
        return False
    if len({len(s) for s in res.systems}) > 1:
        return True
    for sys_ in res.systems:
        w = max(res.staves[k].x1 - res.staves[k].x0 for k in sys_)
        if any(res.staves[k].x1 - res.staves[k].x0 < 0.75 * w for k in sys_):
            return True
    return False


def _bend_page(binary: np.ndarray, res: PageStaves) -> None:
    """Curved page: straight lines corrected along each staff (once, on the retained detection;
    the cumulative image is computed only once for the page)."""
    if not res.staves:
        return
    try:
        lt = res.line_thickness
        k_ = max(5, int(round(2 * res.space)))
        hprobe = cv2.morphologyEx(binary.astype(np.uint8), cv2.MORPH_OPEN, np.ones((1, k_), np.uint8))
        cs = np.cumsum(np.pad(hprobe.astype(np.int32), ((0, 0), (1, 0))), axis=1)
        for st in res.staves:
            _bend_staff(binary, hprobe, st, lt, cs)
    except Exception:  # noqa: BLE001 — never blocking
        pass


def detect_staves(binary: np.ndarray) -> PageStaves:
    try:
        res = _detect_staves_any(binary)
        _bend_page(binary, res)
    finally:
        _DIL_CACHE.clear()
    return res


def _detect_staves_any(binary: np.ndarray) -> PageStaves:
    """Staves and systems of the page. Staff lines broken into dots (black-and-white scans of old
    editions): if the systems do not all have the same number of staves or if staves stop
    before the others, new detection on an image where the small holes of the lines are
    filled, with more tolerant joins; the better of the two is kept."""
    res = _detect_staves_once(binary)
    # very few staves on a large page: lines perhaps too hatched to be seen
    few = (0 < len(res.staves) <= 3
           and binary.shape[0] > 40 * (res.space or 16.0) * max(1, len(res.staves)))
    irr0 = _gap_irregularity(res)
    if not few and irr0 > 2.3:
        # system with very irregular gaps (overlapping staves, gap of one staff or more): hatched staves were
        # probably missed
        few = True
    if FORCE_SINGLE[0] or not (few or _looks_broken(res)):
        return res
    best, best_s = res, _staves_score(res, binary.shape[1])
    d = res.space or 16.0
    for f, relax in ((0.0, True), (0.9, True), (1.4, True), (1.9, True)):
        bb = binary if f == 0 else cv2.morphologyEx(binary, cv2.MORPH_CLOSE,
                                                    np.ones((1, max(2, int(round(f * d)))), np.uint8))
        RELAX[0] = relax
        try:
            r2 = _detect_staves_once(bb)
        except Exception:  # noqa: BLE001
            continue
        finally:
            RELAX[0] = False
        _tidy_broken(binary, r2)
        # kept only if all its systems have the same number of staves, and the same number of staves as before
        # when the first detection was already regular
        sizes2 = {len(sy) for sy in r2.systems}
        if len(sizes2) != 1 or (len({len(sy) for sy in res.systems}) == 1 and len(r2.staves) != len(res.staves)
                                and not (few and len(r2.staves) > len(res.staves) and _gap_irregularity(r2) < 2.3)):
            continue
        if any(_system_separator(binary, r2.staves[u], r2.staves[v])
               for sy in r2.systems for u, v in zip(sy, sy[1:])):
            continue   # two systems separated by "//" put together (closed image): not kept
        s2 = _staves_score(r2, binary.shape[1])
        if s2 > best_s + 0.05:
            best, best_s = r2, s2
    return best


def _tidy_broken(binary, res: PageStaves) -> None:
    """After a detection on broken lines: small piece of staff doubling a wider staff at the same
    height removed; staves of a system extended to the edges of the system when the ink
    follows their lines (even dotted)."""
    if not res.staves:
        return
    d = res.space or 16.0
    lt = res.line_thickness if hasattr(res, "line_thickness") else 2.0
    drop = set()
    for i, a in enumerate(res.staves):
        for j, b in enumerate(res.staves):
            if j == i or j in drop or b.x1 - b.x0 < 3 * (a.x1 - a.x0):
                continue
            xm = (a.x0 + a.x1) / 2
            if abs(float(a.top(xm)) - float(b.top(min(max(xm, b.x0), b.x1)))) < 2.5 * d:
                drop.add(i)
                break
    if drop:
        keep = [k for k in range(len(res.staves)) if k not in drop]
        remap = {k: n for n, k in enumerate(keep)}
        res.staves = [res.staves[k] for k in keep]
        res.systems = [[remap[k] for k in sys_ if k in remap] for sys_ in res.systems]
        res.systems = [sy for sy in res.systems if sy]
        for si, sy in enumerate(res.systems):
            for k in sy:
                res.staves[k].system = si
        for k, st in enumerate(res.staves):
            st.index = k
        groups = {}
        for si, sy in enumerate(res.systems):
            if len(sy) >= 2:
                try:
                    groups[si] = staff_groups(binary, res.staves, sy)
                except Exception:  # noqa: BLE001
                    groups[si] = []
        res.groups = groups
        sizes = [len(sy) for sy in res.systems]
        res.warnings = [w for w in res.warnings if "même nombre de portées" not in w]
        if len(set(sizes)) > 1:
            res.warnings.append("Les systèmes n'ont pas tous le même nombre de portées : "
                                "vérifiez l'attribution des portées aux instruments.")
    for sys_ in res.systems:
        X0 = min(res.staves[k].x0 for k in sys_)
        X1 = max(res.staves[k].x1 for k in sys_)
        def blocked(st, xa, xb, sys_=sys_):
            # another staff already occupies this band (two pages side by side…)
            for j in sys_:
                o = res.staves[j]
                if o is st or o.x1 <= xa or o.x0 >= xb:
                    continue
                xm = (max(xa, o.x0) + min(xb, o.x1)) / 2
                if abs(float(o.top(xm)) - float(st.top(min(max(xm, st.x0), st.x1)))) < 6 * d:
                    return True
            return False
        def lines_there(st, xa, xb):
            # five lines (even dotted) and clear staff spaces: not text
            if min(_ink_along(binary, ln, int(xa), int(xb), lt) for ln in st.lines) < 0.3:
                return False
            mids = [StaffLine(int(xa), int(xb), a.a, (a.b + b.b) / 2, lt, getattr(a, "bend", None)) for a, b in zip(st.lines, st.lines[1:])]
            return float(np.mean([_ink_along(binary, m_, int(xa), int(xb), 1.0) for m_ in mids])) < 0.35
        for k in sys_:
            st = res.staves[k]
            if st.x0 > X0 + 2 * d and not blocked(st, X0, st.x0) and lines_there(st, X0, st.x0):
                st.x0 = int(X0)
            if st.x1 < X1 - 2 * d and not blocked(st, st.x1, X1) and lines_there(st, st.x1, X1):
                st.x1 = int(X1)
            for ln in st.lines:
                ln.x0, ln.x1 = min(ln.x0, st.x0), max(ln.x1, st.x1)


def staff_groups(binary: np.ndarray, staves, sys_: list[int]) -> list[tuple[int, int, str, bool]]:
    """Staff groups of a system: signs at the start of the system (bracket, brace, square
    bracket, line) and barlines crossing the staves. Returns [(first, last, sign, joined
    barlines)] as indices within the system."""
    H, W = binary.shape
    sts = [staves[k] for k in sys_]
    d = float(np.median([s.space for s in sts]))
    xr = int(np.median([s.x0 for s in sts]))
    y_top = int(max(0, min(s.top(s.x0) for s in sts) - 2 * d))
    y_bot = int(min(H, max(s.bottom(s.x0) for s in sts) + 2 * d))
    xa, xb = max(0, int(xr - 5.0 * d)), min(W, int(xr + 1.0 * d))
    zone = (binary[y_top:y_bot, xa:xb] > 0).astype(np.uint8)
    pairs = [_barline_columns(binary, sts[k], sts[k + 1]) for k in range(len(sts) - 1)]
    found: list[tuple[int, int, str]] = []
    span_rows = [(int(s.top(xr)) - y_top, int(s.bottom(xr)) - y_top) for s in sts]
    if zone.size and zone.shape[1] > 2 and span_rows[-1][1] > span_rows[0][0]:
        r0, r1 = span_rows[0][0], span_rows[-1][1]
        # system line: the rightmost full-height column range; thin, it is erased with everything to its
        # right; thick (bracket attached to the line), the bracket covers the whole system
        full = zone[r0:r1].mean(axis=0) >= 0.97
        xs_ = np.flatnonzero(full)
        if len(xs_):
            e_ = int(xs_[-1])
            s_ = e_
            while s_ - 1 >= 0 and full[s_ - 1]:
                s_ -= 1
            if e_ - s_ + 1 > max(3, 0.3 * d):
                found.append((0, len(sts) - 1, "bracket"))
            cut = s_
        else:
            cut = int(xr - 0.15 * d) - xa
        z = zone[:, :max(0, cut)].copy()
        # staff lines and texts: only vertical strokes count
        kh = max(3, int(0.35 * d))
        zv = cv2.morphologyEx(z, cv2.MORPH_OPEN, np.ones((kh, 1), np.uint8)) if z.size else z
        n, lab, stats, _ = cv2.connectedComponentsWithStats(zv, connectivity=8) if zv.size else (0, None, None, None)
        # pieces of the same sign (brace tip, interrupted line): joined
        parent = list(range(n))

        def root(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        big = [c for c in range(1, n) if stats[c][3] >= 0.8 * d]
        for i in big:
            for j in big:
                if i < j:
                    xi, yi, wi, hi = stats[i][:4]
                    xj, yj, wj, hj = stats[j][:4]
                    gx = max(xi, xj) - min(xi + wi, xj + wj)
                    gy = max(yi, yj) - min(yi + hi, yj + hj)
                    if gx <= 0.5 * d and gy <= 0.2 * d:
                        parent[root(j)] = root(i)
        merged: dict[int, list[int]] = {}
        for c in big:
            merged.setdefault(root(c), []).append(c)
        for c0, members in merged.items():
            x = min(stats[c][0] for c in members)
            y = min(stats[c][1] for c in members)
            w = max(stats[c][0] + stats[c][2] for c in members) - x
            h = max(stats[c][1] + stats[c][3] for c in members) - y
            if os.environ.get("PS_DBGGROUP") and h >= 2 * d:
                print("comp", x + xa - xr, y, w, h, flush=True)
            if h < 3.5 * d or h < 2.5 * w:
                continue
            cov = [k for k, (t, bt) in enumerate(span_rows) if min(bt, y + h) - max(t, y) >= 0.6 * (bt - t)]
            if not cov:
                continue
            m = np.isin(lab[y:y + h, x:x + w], members)
            rows = [np.flatnonzero(r) for r in m[int(0.15 * h):int(0.85 * h)] if r.any()]
            if not rows:
                continue
            widths = np.array([r[-1] - r[0] + 1 for r in rows], float)
            centers = np.array([(r[-1] + r[0]) / 2 for r in rows], float)
            thick = float(np.median(widths))
            # hooks at the ends (original image): horizontal stroke to the right
            hook = 0
            for yy in (y, y + h - 1):
                band = z[max(0, yy - int(0.4 * d)):yy + int(0.4 * d) + 1, x:]
                if band.size:
                    cols = band.any(axis=0)
                    k = 0
                    while k < len(cols) and cols[k]:
                        k += 1
                    hook = max(hook, k)
            if centers.max() - centers.min() > 0.45 * d and thick >= 0.12 * d:
                sym = "brace"
            elif thick >= 0.3 * d or hook >= max(0.6 * d, 3 * thick):
                sym = "bracket"
            else:
                continue  # simple line (system line of a subgroup, frame): ignored
            if os.environ.get("PS_DBGGROUP"):
                print("GRP", x + xa - xr, y, w, h, round(thick / d, 2), round((centers.max() - centers.min()) / d, 2),
                      round(hook / d, 2), cov, sym, flush=True)
            found.append((cov[0], cov[-1], sym))
    # groups: first the joined barlines (reliable), the sign comes from the vertical stroke covering the same
    # staves; then the signs without joined barlines
    def jacc(a1, b1, a2, b2):
        inter = min(b1, b2) - max(a1, a2) + 1
        return max(0, inter) / (max(b1, b2) - min(a1, a2) + 1)
    out: list[tuple[int, int, str, bool]] = []
    k = 0
    while k < len(pairs):
        if pairs[k]:
            j = k
            while j < len(pairs) and pairs[j]:
                j += 1
            best = max(found, key=lambda f: jacc(k, j, f[0], f[1]), default=None)
            sym = best[2] if best is not None and jacc(k, j, best[0], best[1]) >= 0.6 else "bracket"
            out.append((k, j, sym, True))
            k = j
        else:
            k += 1
    for a, b, sym in sorted(found, key=lambda t: (t[0], -t[1])):
        if sym == "brace" and a == b:
            continue  # brace over a single staff: text, misread sign
        if any(jacc(a, b, x, y) >= 0.6 for x, y, _, _ in out):
            continue
        inside = [g for g in out if g[0] <= a and b <= g[1]]
        crossing = [g for g in out if not (b < g[0] or a > g[1]) and g not in inside]
        if crossing or (inside and sym != "brace"):
            continue
        out.append((a, b, sym, all(pairs[a:b]) if b > a else False))
    return sorted(out, key=lambda t: (t[0], -t[1]))


def _local_offsets(binary, line: StaffLine, xs, lt: float, space: float) -> np.ndarray:
    """Local offset (pixels) between the real line and the fitted straight line: the lines of a
    scan undulate slightly; the stroke is followed column by column (running median) to erase
    it without leaving pieces."""
    h = binary.shape[0]
    R = max(2, int(round(0.3 * space)))
    yc = np.round(line.y(xs)).astype(int)
    rows = np.clip(yc[:, None] + np.arange(-R, R + 1)[None, :], 0, h - 1)
    win = binary[rows, xs[:, None]].astype(np.int8)
    n = len(xs)
    off = np.full(n, np.nan)
    lens = np.full(n, np.nan)
    maxlen = lt * 2.2 + 2
    # vertical runs in the window: the line-sized one closest to the centre is kept
    p = np.pad(win, ((0, 0), (1, 1)))
    dd = np.diff(p, axis=1)
    r_s, c_s = np.nonzero(dd == 1)
    r_e, c_e = np.nonzero(dd == -1)
    fits = c_e - c_s <= maxlen
    r_s, c_s, c_e = r_s[fits], c_s[fits], c_e[fits]
    c = (c_s + c_e - 1) / 2 - R
    order = np.lexsort((np.abs(c), r_s))   # (stable: at the same distance, the first run of the column)
    rows_hit, first = np.unique(r_s[order], return_index=True)
    first = order[first]
    off[rows_hit] = c[first]
    lens[rows_hit] = (c_e - c_s)[first]
    _local_offsets.thickness = float(np.nanmedian(lens)) if not np.all(np.isnan(lens)) else lt
    if np.all(np.isnan(off)):
        return np.zeros(n, int)
    k = max(3, int(space * 0.75))
    stack = np.full((2 * k + 1, n), np.nan)
    for j, sft in enumerate(range(-k, k + 1)):
        if sft < 0:
            stack[j, :sft] = off[-sft:]
        elif sft > 0:
            stack[j, sft:] = off[:-sft]
        else:
            stack[j] = off
    # median of the known values of each column (NaN sorted last; no known value: 0)
    stack.sort(axis=0)
    known = (2 * k + 1) - np.count_nonzero(np.isnan(stack), axis=0)
    cols = np.arange(n)
    med = (stack[np.maximum(known - 1, 0) // 2, cols] + stack[known // 2 * (known > 0), cols]) / 2
    med = np.where(known > 0, med, 0.0)
    return np.round(med).astype(int)


def remove_staff_lines(binary: np.ndarray, staves: list[Staff]) -> np.ndarray:
    """Erases the staff lines except where a symbol crosses them."""
    out = binary.copy()
    h, w = out.shape
    for st in staves:
        lt = max(1.0, st.line_thickness)
        maxlen = int(round(lt + max(2.0, 0.6 * lt)))
        W = int(np.ceil(lt)) + 3
        xs = np.arange(max(0, st.x0 - 2), min(w, st.x1 + 3))
        for line in (st.lines if st.n_lines == 5 else st.lines[2:3]):
            yc = np.round(line.y(xs)).astype(int) + _local_offsets(out, line, xs, lt, st.space)
            # actual thickness of this line (scan: more or less bold strokes)
            maxlen = int(round(max(lt, _local_offsets.thickness) + max(2.0, 0.6 * max(lt, _local_offsets.thickness))))
            W = max(int(np.ceil(lt)) + 3, maxlen // 2 + 3)
            offs = np.arange(-W, W + 1)
            rows = yc[:, None] + offs[None, :]
            valid = (rows >= 0) & (rows < h)
            rows_c = np.clip(rows, 0, h - 1)
            win = out[rows_c, xs[:, None]] * valid
            c = W
            n = len(xs)
            center = np.full(n, -1)
            for s in (0, -1, 1, -2, 2):
                hit = (center < 0) & (win[:, c + s] == 1)
                center[hit] = c + s
            has = center >= 0
            idx = np.arange(n)
            # length of the run upwards and downwards
            up = np.zeros(n, int)
            down = np.zeros(n, int)
            for k in range(0, W + 3):
                pu = center - k
                pd = center + k
                okm = has & (pu >= 0) & (up == k)
                okm[okm] = win[idx[okm], pu[okm]] == 1
                up[okm] += 1
                okd = has & (pd < win.shape[1]) & (down == k)
                okd[okd] = win[idx[okd], pd[okd]] == 1
                down[okd] += 1
            length = up + down - 1
            touches_edge = (center - up < 0) | (center + down > win.shape[1] - 1)
            erase = has & (length <= maxlen) & ~touches_edge
            # keeps oblique strokes: ink just above/below in a neighbouring column
            ra = np.clip(np.take_along_axis(rows_c, np.clip(center - up, 0, win.shape[1] - 1)[:, None], 1)[:, 0], 0, h - 1)
            rb = np.clip(np.take_along_axis(rows_c, np.clip(center + down, 0, win.shape[1] - 1)[:, None], 1)[:, 0], 0, h - 1)
            xl = np.clip(xs - 1, 0, w - 1)
            xr = np.clip(xs + 1, 0, w - 1)
            above = out[ra, xl] | out[ra, xr]
            below = out[rb, xl] | out[rb, xr]
            erase &= ~(above.astype(bool) & below.astype(bool))
            for o in range(win.shape[1]):
                m = erase & (o >= center - up + 1) & (o <= center + down - 1)
                if m.any():
                    out[rows_c[m, o], xs[m]] = 0
    if staves and not os.environ.get("PS_NOBEAMKEEP"):
        # beam lying on a line: the ink there is much thicker than a line; what was erased at these places is
        # restored (otherwise the beam has holes and its pieces pass for rests)
        import cv2
        lt = float(np.median([max(1.0, st.line_thickness) for st in staves]))
        sp = float(np.median([st.space for st in staves]))
        K = int(round(1.5 * lt + 2.5))
        if K < 0.8 * sp:
            thick = cv2.morphologyEx(binary.astype(np.uint8), cv2.MORPH_OPEN, np.ones((K, 1), np.uint8))
            # only wide runs (beams), not a stem crossing the line
            thick = cv2.morphologyEx(thick, cv2.MORPH_OPEN, np.ones((1, max(3, int(round(1.2 * sp)))), np.uint8))
            out = np.maximum(out, (thick > 0).astype(out.dtype) * binary.astype(out.dtype))
    return out
