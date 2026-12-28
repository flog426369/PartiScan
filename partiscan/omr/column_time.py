"""Time signatures of a full score read on all the staves of a system laid over one another.

On an old, heavily inked engraving the digits of one staff are filled in, broken or welded, and most staves give a
wrong digit or none. The same sign is printed on every staff at the same place: the staves laid over one another
(their mean, once aligned) show it clean, and wipe out the notes, which differ from one staff to the next. The digits are
compared with those of the usual engraving fonts (time_digits.npz), the rows of the staff lines left out."""
from __future__ import annotations

import os

import cv2
import numpy as np

S = 20                    # pixels per staff space, once laid out
UP = 1.5                  # spaces kept above and below the staff
H_, W_ = 40, 28           # digit once laid out (two spaces high)
BOTTOM, TOP = 0.58, 0.58  # likeness asked of the two digits
CLEAR, LEAD = 0.70, 0.10  # lower digit beyond doubt: the upper one of an unknown engraving may be less like the models
UNSURE = 0.48             # (this much at least), if no other number comes near
UNITS = (2, 4, 8, 16)
SURE = 0.75               # single staff, where nothing wipes out the notes: likeness of both digits (a little less for
                          # one of them if the other is beyond doubt)
_model: list = [None]


def _digits():
    if _model[0] is None:
        with np.load(os.path.join(os.path.dirname(__file__), "time_digits.npz")) as f:
            X, y = f["X"].astype(np.float32) / 255.0, f["y"].astype(int)
        w = np.ones((H_, W_), np.float32)
        for c in (0, H_ // 2, H_):   # staff lines
            w[max(0, c - 3):c + 3] = 0
        w /= w.sum()
        _model[0] = _norm(X, w), y, w
    return _model[0]


def _norm(v, w):
    v = v - (v * w).sum(axis=(-2, -1), keepdims=True)
    return v / np.sqrt((v * v * w).sum(axis=(-2, -1), keepdims=True) + 1e-9)


def likeness(img: np.ndarray) -> dict:
    """{number: likeness} of a digit (ink = 1, cut to its width)."""
    X, y, w = _digits()
    q = _norm(cv2.resize(img.astype(np.float32), (W_, H_), interpolation=cv2.INTER_LINEAR), w)
    sc = (X * q * w).sum(axis=(1, 2))
    return {int(n): float(sc[y == n].max()) for n in np.unique(y)}


def _strip(ink, st, x0: float, x1: float, W: int, up: float = UP) -> np.ndarray:
    """Staff between x0 and x1, W pixels wide, S pixels per space, up spaces above and below it."""
    H = int((4 + 2 * up) * S)
    xs = np.linspace(x0, x1, W, dtype=np.float32)
    kn = np.linspace(x0, x1, 8)
    top = np.interp(xs, kn, [float(st.top(v)) for v in kn])
    bot = np.interp(xs, kn, [float(st.bottom(v)) for v in kn])
    my = top[None] + (np.arange(H)[:, None] / S - up) * ((bot - top) / 4)[None]
    a, b = int(max(0, x0 - 2)), int(max(0, x1 + 3))
    c, e = int(max(0, my.min() - 2)), int(max(0, my.max() + 3))
    part = (ink[c:e, a:b] > 0).astype(np.float32)
    if part.size == 0:
        return np.zeros((H, W), np.float32)
    return cv2.remap(part, np.repeat(xs[None] - a, H, 0).astype(np.float32), (my - c).astype(np.float32),
                     cv2.INTER_LINEAR)


def _signs(M: np.ndarray) -> list:
    """Boxes of what most staves have at the same place, over the whole height of the staff: [(x0, x1)]."""
    bw = cv2.morphologyEx((M >= 0.55).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((9, 5), np.uint8))
    n, _lab, st, _c = cv2.connectedComponentsWithStats(bw)
    out: list = []
    for x, y, w, h, a in sorted(tuple(int(v) for v in st[i]) for i in range(1, n)):
        if a < 60:
            continue
        if out and x < out[-1][1] + 3:   # (the two digits of a time signature, "1" and "2" of 12)
            g = out[-1]
            out[-1] = [g[0], max(g[1], x + w), min(g[2], y), max(g[3], y + h)]
        else:
            out.append([x, x + w, y, y + h])
    return [(a, b) for a, b, c, e in out if 0.7 * S <= b - a <= 3.4 * S and abs(c - UP * S) <= 0.6 * S
            and abs(e - (UP + 4) * S) <= 0.6 * S]


def _without_barline(P: np.ndarray) -> np.ndarray:
    """Second stroke of a double barline at the left edge taken out: ink from the top to the bottom of the staff."""
    M = P.mean(axis=0)[int((UP + 0.2) * S):int((UP + 3.8) * S)]
    full = (M > 0.5).mean(axis=0) >= 0.97
    x = next((k for k in range(min(S, len(full))) if full[k]), None)
    if x is None:
        return P
    end = next((k for k in range(x, len(full)) if not full[k]), len(full))
    if end - x <= 0.5 * S and M[:, end + 2:end + 4].mean() < 0.3:   # (a thin stroke, white after it: not a digit)
        P = P.copy()
        P[:, :, :end + 2] = 0
    return P


def _aligned(P: np.ndarray, a: int, b: int) -> np.ndarray:
    """Mean of the staves around the sign [a, b], each moved by a few pixels to fit the others."""
    a, b = max(0, a - 6), min(P.shape[2], b + 6)
    for _ in range(2):
        ref = P[:, :, a:b].mean(axis=0)
        ref = cv2.copyMakeBorder(cv2.GaussianBlur(ref, (3, 3), 0), 4, 4, 8, 8, cv2.BORDER_CONSTANT, value=0)
        out = []
        for p in P:
            r = cv2.matchTemplate(ref, p[:, a:b].astype(np.float32), cv2.TM_CCORR)
            _v, _w, _p, (dx, dy) = cv2.minMaxLoc(r)
            out.append(cv2.warpAffine(p, np.float32([[1, 0, dx - 8], [0, 1, dy - 4]]), (p.shape[1], p.shape[0])))
        P = np.stack(out)
    return P.mean(axis=0)


def _numbers(M: np.ndarray, a: int, b: int):
    """({number: likeness} of the upper digit, of the lower one), None if a half is empty."""
    out = []
    for half in (0, 1):
        y = int((UP + 2 * half) * S)
        q = M[y:y + H_]
        on = np.nonzero((q[4:-4] > 0.45).any(axis=0))[0]
        on = on[(on >= a - 4) & (on <= b + 4)]
        if len(on) < 6:
            return None
        out.append(likeness(q[:, on[0]:on[-1] + 1]))
    return out


def _columns(rs: list, d: float) -> list:
    """Barlines common to the staves: [(abscissa, {rank of the staff: abscissa})]."""
    out: list = []
    for x, k in sorted((float(x), k) for k, r in enumerate(rs) for x, _t in r.barlines):
        if out and x - out[-1][-1][0] < d:
            out[-1].append((x, k))
        else:
            out.append([(x, k)])
    return [(float(np.median([x for x, _k in g])), {k: x for x, k in g}) for g in out
            if len({k for _x, k in g}) >= 0.5 * len(rs)]


def _choose(top: dict, bottom: dict, read: list, n: int):
    """Time signature of the sign. read: those given by each staff on its own."""
    votes: dict = {}
    for t in read:
        votes[t] = votes.get(t, 0) + 1
    units = {u: v + 0.12 * sum(c for t, c in votes.items() if t[1] == u) / max(3, len(read))
             for u, v in bottom.items()}
    unit = max(units, key=units.get)
    if unit not in UNITS or bottom[unit] < BOTTOM:
        return None
    if bottom[unit] < CLEAR and not votes and bottom[unit] - max(v for u, v in bottom.items() if u != unit) < LEAD:
        return None   # (naturals of a key signature, "8" as much as "9")
    score = {k: v + 0.12 * votes.get((k, unit), 0) / max(3, len(read)) for k, v in top.items()}
    beats = max(score, key=score.get)
    if votes:
        most = max(votes, key=votes.get)
        if votes[most] >= max(3, 0.6 * n) and not (
                top[beats] >= 0.8 and top[beats] - top.get(most[0], 0) >= 0.15 and most[1] == unit):
            return most
        if (top[beats] < TOP or beats == 1) and votes[most] >= max(4, 0.6 * len(read)) and most[1] == unit:
            return most
    if beats == 1:
        return None
    lead = score[beats] - max((v for k, v in score.items() if k != beats), default=0.0)
    if top[beats] >= TOP or (top[beats] >= UNSURE and lead >= LEAD and bottom[unit] >= CLEAR):
        return beats, unit
    return None


def superposed_time_signatures(results: list, removed: np.ndarray, space: float) -> list:
    """Reads the time signatures at the start of the systems and after their barlines, writes them on all the staves and
    returns [(system, abscissa, (beats, unit))]. results: recognize.StaffResult; removed: page without its staff lines."""
    by: dict = {}
    for r in results:
        if getattr(r.staff, "n_lines", 5) == 5:
            by.setdefault(r.staff.system, []).append(r)
    found = []
    for s, rs in by.items():
        if len(rs) < 3:
            continue
        d = float(np.median([r.staff.space for r in rs])) or space
        cols = _columns(rs, d)
        left = float(np.median([r.staff.x0 for r in rs]))
        right = float(np.median([r.staff.x1 for r in rs]))
        zones = [(None, left + 1.5 * d, min(left + 17.5 * d, cols[0][0] - d if cols else right), cols[0] if cols else None)]
        zones += [(c, c[0] + 0.25 * d, min(c[0] + 5 * d, right), c) for c in cols if c[0] > left + 3 * d]
        for bar, x0, x1, ref in zones:
            if x1 - x0 < 1.2 * d:
                continue
            off = [ref[1].get(k, ref[0]) - ref[0] if ref else 0.0 for k in range(len(rs))]
            W = int((x1 - x0) * S / d)
            P = _without_barline(np.stack([_strip(removed, r.staff, x0 + o, x1 + o, W) for r, o in zip(rs, off)]))
            for a, b in _signs(cv2.GaussianBlur(P.mean(axis=0), (5, 5), 0)):
                got = _numbers(_aligned(P, a, b), a, b)
                if got is None:
                    continue
                gx0, gx1 = x0 + a * d / S, x0 + b * d / S
                read = [t for r, o in zip(rs, off) for t in (
                    [r.time] if bar is None else [t for x, t in r.time_changes if abs(x - o - gx0) < 2 * d][:1]) if t]
                ts = _choose(got[0], got[1], read, len(rs))
                if ts is None:
                    continue
                for r, o in zip(rs, off):
                    _write(r, ts, gx0 + o, gx1 + o, d, bar is None)
                found.append((s, gx0, ts))
                break
    return found


def single_time_signatures(results: list, removed: np.ndarray) -> list:
    """Time signature at the start of the staves of a separate part (systems of one or two staves), compared with the same
    digits: the classifier takes a wide open "6" for "3", "2" or "5". Only written when both digits are beyond doubt,
    otherwise what the staff gave is kept. Returns [(rank of the staff, abscissa, (beats, unit))]."""
    n: dict = {}
    for r in results:
        n[r.staff.system] = n.get(r.staff.system, 0) + 1
    found = []
    for r in results:
        st, d = r.staff, r.staff.space
        if n[st.system] > 2 or getattr(st, "n_lines", 5) != 5 or not d:
            continue
        x0 = (r.clef_end or st.x0 + 2 * d) - 0.3 * d
        x1 = min([st.x0 + 17 * d, st.x1] + [x - 0.3 * d for x, _t in r.barlines if x > x0 + 2 * d])
        if x1 - x0 < 1.5 * d:
            continue
        M = _strip(removed, st, x0, x1, int((x1 - x0) * S / d))
        for a, b in _signs(M):
            got = _numbers(M, a, b)
            if got is None:
                continue
            best = [sorted(((v, k) for k, v in g.items()), reverse=True)[:2] for g in got]
            ts = (best[0][0][1], best[1][0][1])
            low, high = sorted(g[0][0] for g in best)
            if ts[1] in UNITS and ts[0] > 1 and all(g[0][0] - g[1][0] >= LEAD for g in best) and (
                    low >= SURE or low >= BOTTOM + 0.1 and high >= SURE + 0.1):
                if r.time != ts:
                    _write(r, ts, x0 + a * d / S, x0 + b * d / S, d, True)
                found.append((st.index, x0 + a * d / S, ts))
                break
    return found


def _write(r, ts, x0: float, x1: float, d: float, first: bool) -> None:
    """Time signature on a staff; what was read on its digits (notes, rests, barline of a "4") is removed."""
    r.barlines = [(x, t) for x, t in r.barlines if not x0 - 0.1 * d <= x <= x1 + 0.3 * d]
    # (a piece of a digit passes for the block of a multi-measure rest: the staff then got two measures more)
    r.events = [(x, e) for x, e in r.events
                if (e.measure_rest and e.multi_rest <= 1 and not getattr(e, "_block", 0))
                or not x0 - 0.2 * d <= x <= x1 + 0.2 * d]
    r.time_changes = [(x, t) for x, t in r.time_changes if not x0 - 2 * d <= x <= x1 + d]
    if first:
        r.time = ts
        r.header_end = max(r.header_end, x1)
    else:
        r.time_changes = sorted(r.time_changes + [(x0, ts)], key=lambda t: t[0])


# ------------------------------------------------------------------ what the reading keeps of it
STORE = "times"   # in PageImage.quality_metrics: [[abscissa, top of the system, its bottom], …]


def keep(page, results: list, found: list) -> None:
    """Places of the time signatures seen on the whole system: neither a vote of the staves nor the durations read
    (often wrong in such scans) can take them back."""
    out = []
    for s, x, _ts in found:
        rs = [r.staff for r in results if r.staff.system == s]
        out.append([round(x), round(min(float(st.top(x)) for st in rs)), round(max(float(st.bottom(x)) for st in rs))])
    page.quality_metrics = {k: v for k, v in (page.quality_metrics or {}).items() if k != STORE}
    if out:
        page.quality_metrics[STORE] = out


def printed(parts: list, pages: list, mi: int) -> bool:
    """The time signature of measure mi was seen on the whole system."""
    m = next((p.measures[mi] for p in parts if mi < len(p.measures) and p.measures[mi].bbox is not None), None)
    if m is None:
        return False
    page = next((p for p in pages or [] if p.index == m.bbox.page), None)
    b = m.bbox
    d = b.h / 4.0
    return any(b.x - 5 * d <= x <= b.x + min(6 * d, 0.6 * b.w) and y0 - 2 * d <= b.y + b.h / 2 <= y1 + 2 * d
               for x, y0, y1 in (getattr(page, "quality_metrics", None) or {}).get(STORE, ()))
