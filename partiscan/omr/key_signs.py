"""Key signature at the start of each staff, looked for where it has to be.

The recognition of the symbols cuts the page into pieces, then names them. In an old engraving a sharp loses its bars with
the staff lines and falls into three or four crumbs, or is welded to its neighbour: no sharp is seen, and "nothing seen" was
taken for "no key signature". Here nothing is cut: a key signature is always the same signs, in the same order, at places
fixed by the clef, at regular intervals, and in the same column on all the staves of the system. The likeness with a
sharp or a flat is measured at these places (the rows of the staff lines left out), on each staff."""
from __future__ import annotations

import os

import cv2
import numpy as np

S = 20                    # pixels per staff space, once laid out
UP = 2.0                  # spaces kept above and below the staff
HALF = 34                 # half height of a sign, in these pixels
LEFT, WIDTH = 0.6, 11.5   # (spaces) part looked at, from the end of the clefs
SHARPS, FLATS = (8, 5, 9, 6, 3, 7, 4), (4, 7, 3, 6, 2, 5, 1)   # treble clef: half spaces above the lowest line
SHIFT = {"G2": 0, "F4": -2, "C3": -1, "C4": 1, "C1": 2, "C2": 4, "F3": 3, "G1": 2}
FIRST, NEXT, NONE, CERTAIN = 0.62, 0.54, 0.48, 0.72   # likeness of the first sign, of the following ones; below NONE: no sign
USUAL = ("G2", "F4", "C3", "C4")
GAP = (0.62, 1.45)        # spaces from one sign to the next
_model: list = [None]


def _signs(n: int) -> tuple:
    """Models of the two signs: (which sign, width, image, its transform along the rows for strips n wide)."""
    if _model[0] is None or _model[0][0] != n:
        with np.load(os.path.join(os.path.dirname(__file__), "key_signs.npz")) as f:
            X, w, y = f["X"].astype(np.float32) / 255.0, f["w"].astype(int), f["y"]
        X = np.where(np.arange(X.shape[2])[None, None] < w[:, None, None], X, 0.0)
        _model[0] = n, (y, w, X, np.conj(np.fft.rfft(X, n, axis=2)).astype(np.complex64))
    return _model[0][1]


def likeness(strip: np.ndarray) -> dict:
    """{"sharp" | "flat": (14 heights from -2 to 11, abscissa)} likeness of the sign centred there. strip: staff laid out
    (S pixels per space, UP spaces above it), without its lines, ink = 1."""
    W = strip.shape[1]
    m = 24
    P = cv2.copyMakeBorder(cv2.GaussianBlur(strip.astype(np.float32), (5, 5), 0), 2 * S, 2 * S, m, m,
                           cv2.BORDER_CONSTANT, value=0)
    N = cv2.getOptimalDFTSize(P.shape[1] + 40)
    N += N % 2
    y_, w_, X, F = _signs(N)
    G = np.fft.rfft(P, N, axis=1).astype(np.complex64)
    s1 = np.cumsum(np.pad(P, ((0, 0), (1, 0))), axis=1, dtype=np.float64)
    s2 = np.cumsum(np.pad(P * P, ((0, 0), (1, 0))), axis=1, dtype=np.float64)
    a = m - w_ // 2
    left = a[:, None] + np.arange(W)[None]                  # (model, abscissa) left edge of the window
    best = np.full((len(w_), 14, W), -1.0)
    for p in range(-1, 11):
        for dy in (-3, 0, 3):
            y = int((UP + 6) * S - p * S / 2) + dy
            rows = np.arange(y - HALF, y + HALF)
            rel = (rows - (UP + 2) * S) / S
            ok = ~((np.abs(rel - np.round(rel)) < 0.2) & (rel > -0.5) & (rel < 4.5))   # staff lines left out
            c = np.fft.irfft(np.einsum("rk,trk->tk", G[rows[ok]], F[:, ok]), N, axis=1)
            c = np.take_along_axis(c, left, axis=1)
            n = w_ * int(ok.sum())
            q1, q2 = X[:, ok].sum(axis=(1, 2)), (X[:, ok] ** 2).sum(axis=(1, 2))
            mean = q1 / n
            sd = np.sqrt(q2 / n - mean * mean)[:, None]
            b1, b2 = s1[rows[ok]].sum(axis=0), s2[rows[ok]].sum(axis=0)
            i1 = b1[left + w_[:, None]] - b1[left]
            i2 = b2[left + w_[:, None]] - b2[left]
            here = np.sqrt(np.maximum(i2 / n[:, None] - (i1 / n[:, None]) ** 2, 0))
            v = (c - mean[:, None] * i1) / n[:, None] / (sd * np.maximum(here, 0.6 * sd))
            np.maximum(best[:, p + 2], v, out=best[:, p + 2])
    return {s: best[y_ == k].max(axis=0) for k, s in enumerate(("sharp", "flat"))}


def sequence(like: dict, sign: str, clef: str, x0: float, x1: float) -> tuple:
    """(likeness of each of the 7 signs, their abscissas) for the key signature written with this clef, its
    first sign between x0 and x1: the best way to go from one sign to the next."""
    M = like[sign]
    W = M.shape[1]
    lo, hi = int(GAP[0] * S), int(GAP[1] * S)
    total, back = [], []
    for k in range(7):
        base = (SHARPS if sign == "sharp" else FLATS)[k] + SHIFT[clef]
        m = np.max([M[q + 2] for q in (base - 7, base, base + 7) if 0 <= q <= 9], axis=0)
        if k == 0:
            x = np.arange(W)
            cur = np.where((x >= x0) & (x <= x1), m, -9.0)
        else:
            best, frm = np.full(W, -9.0), np.zeros(W, int)
            for g in range(lo, hi + 1):
                v = np.full(W, -9.0)
                v[g:] = total[-1][:-g]
                on = v > best
                best[on], frm[on] = v[on], g
            cur = best + m
            back.append(frm)
        total.append(cur)
    # signs are added one after the other while they are there; their places are those of the longest suite
    n, like_ = 0, []
    for k in range(7):
        v = float(total[k].max()) - (float(total[k - 1].max()) if k else 0.0)
        like_.append(v)
        if v >= (NEXT if k else FIRST):
            n = k + 1
        else:
            break
    xs = []
    if n:
        x = int(total[n - 1].argmax())
        xs = [x]
        for k in range(n - 2, -1, -1):
            x -= int(back[k][x])
            xs.insert(0, x)
        like_ = [float(np.max([M[q + 2][xs[k]] for q in _places(sign, clef, k)])) for k in range(n)] + like_[n:]
    return like_, xs


def _places(sign: str, clef: str, k: int) -> list:
    base = (SHARPS if sign == "sharp" else FLATS)[k] + SHIFT[clef]
    return [q for q in (base - 7, base, base + 7) if 0 <= q <= 9]


def read_staff(like: dict, clef: str, x0: float, x1: float) -> tuple:
    """(key signature or None if doubtful, likeness of its signs, their abscissas)."""
    got = {s: sequence(like, s, clef, x0, x1) for s in ("sharp", "flat")}
    s = max(got, key=lambda s: (sum(got[s][0][:len(got[s][1])]) if got[s][1] else 0.0, got[s][0][0]))
    v, xs = got[s]
    n = len(xs)
    if n == 0:
        return (0 if max(g[0][0] for g in got.values()) < NONE else None), v, xs
    return (n if s == "sharp" else -n), v, xs


def _any_clef(like: dict, clef, x0: float, x1: float) -> tuple:
    """read_staff with the clef recognised, or with the one under which the signs fit much better: the places of the
    signs tell the clef more surely than its drawing (tenor clef taken for the alto one). (…, clef)."""
    def total(r):
        return sum(r[1][:len(r[2])]) if r[2] else 0.0
    own = read_staff(like, clef, x0, x1) + (clef,) if clef in SHIFT else (None, [0.0], [], None)
    if own[2] and min(own[1][:len(own[2])]) >= CERTAIN:
        return own
    best = max((read_staff(like, c, x0, x1) + (c,) for c in USUAL if c != clef), key=total)
    n = len(best[2])
    if n and total(best) >= total(own) + 0.3 and min(best[1][:n]) >= (0.6 if n > 1 else CERTAIN):
        return best
    if own[0] is None and own[3] is None and not n:
        return best
    return own


def read_system(strips: list, clefs: list, end: float) -> list:
    """[(key signature or None, likeness, abscissas, clef)] of the staves of a system. strips: staves laid out from LEFT
    spaces before the end of the clefs; clefs: "G2"…, None when unknown; end: abscissa of the end of the clefs."""
    like = [likeness(p) for p in strips]
    rs = [_any_clef(lk, c, end + 0.1 * S, end + 3.4 * S) for lk, c in zip(like, clefs)]
    sure = [r[2][0] for r in rs if r[2] and r[1][0] >= CERTAIN]
    best = max(sure, key=lambda x: sum(abs(x - v) <= 0.5 * S for v in sure), default=0)
    near = [v for v in sure if abs(best - v) <= 0.5 * S]
    if len(near) >= max(2, 0.12 * len(rs)):
        # the first signs of all the staves are in the same column
        m = float(np.median(near))
        out = []
        for lk, c, wide in zip(like, clefs, rs):
            r = _any_clef(lk, c, m - 0.6 * S, m + 0.6 * S)
            if len(wide[2]) > len(r[2]) and min(wide[1][:len(wide[2])]) >= 0.65 and abs(wide[2][0] - m) <= 1.8 * S:
                r = wide   # (page not quite straight, staff indented)
            out.append(r)
        return out
    # no such column: nothing but digits, notes or dust after the clefs
    return [r if r[2] and r[1][0] >= CERTAIN and len(rs) < 3 else (0, r[1], [], c) for r, c in zip(rs, clefs)]


# ------------------------------------------------------------------ in the reading of a page
def _clef_name(clef) -> str | None:
    return f"{clef.sign}{clef.line}" if clef is not None and clef.sign in ("G", "F", "C") else None


def _groups(results: list) -> list:
    """Staves read together: those of a system, or the lines of a separate part (one staff per system)."""
    by: dict = {}
    for r in results:
        if getattr(r.staff, "n_lines", 5) == 5 and (r.clef is None or r.clef.sign != "percussion"):
            by.setdefault(r.staff.system, []).append(r)
    alone = [rs[0] for rs in by.values() if len(rs) == 1]
    return [rs for rs in by.values() if len(rs) > 1] + ([alone] if alone else [])


def read_page_keys(results: list, removed: np.ndarray, space: float) -> int:
    """Key signature of each staff (StaffResult.key), its clef when the places of the signs show another one, and key
    signatures after a double barline. A doubtful one becomes None: it does not vote. results: recognize.StaffResult;
    removed: page without its staff lines. Returns the number of key signatures changed."""
    from .column_time import _columns
    n = 0
    for rs in _groups(results):
        d = float(np.median([r.staff.space for r in rs])) or space
        ends = [r.clef_end for r in rs if r.clef_end]
        if not ends:
            continue
        same = len({r.staff.system for r in rs}) == 1
        mid = float(np.median(ends))
        at = [mid if same or not r.clef_end else r.clef_end for r in rs]
        for r, x, got in zip(rs, at, _read_at(rs, at, removed, d)):
            n += _write(r, got, x, d)
        if not same or len(rs) < 3:
            continue
        for bx, own in _columns(rs, d):
            kinds = [t for r in rs for x, t in r.barlines if abs(x - own.get(rs.index(r), bx)) < 0.5 * d]
            double = sum(t in ("light-light", "light-heavy") for t in kinds)
            if bx < mid + 4 * d or bx > max(r.staff.x1 for r in rs) - 4 * d or not (
                    double >= max(2, 0.2 * len(rs))
                    or any(abs(x - bx) < 9 * d for r in rs for x, _k in r.key_changes)):
                continue
            at = [own.get(k, bx) for k in range(len(rs))]
            got = _read_at(rs, at, removed, d, clefs=[_clef_at(r, x) for r, x in zip(rs, at)])
            seen = [g for g in got if g[0]]
            # (a single sign on each staff can be the accidental of a note played by all)
            if len(seen) < max(3, 0.5 * len(rs)) or max(abs(g[0]) for g in seen) < 2 and double < 0.6 * len(rs):
                continue
            for r, x, g in zip(rs, at, got):
                if g[0]:
                    r.key_changes = sorted([c for c in r.key_changes if not x < c[0] < x + 9 * d]
                                           + [(x + g[2][0] * d / S - LEFT * d, g[0])], key=lambda c: c[0])
                    _clear(r, x, x + (g[2][-1] / S - LEFT + 0.55) * d)
    return n


def _clef_at(r, x: float):
    return next((c for cx, c in sorted(r.clef_changes, key=lambda t: -t[0]) if cx < x), r.clef)


def _read_at(rs: list, at: list, removed: np.ndarray, d: float, clefs: list | None = None) -> list:
    from .column_time import _strip
    W = int(WIDTH * S)
    strips = [_strip(removed, r.staff, x - LEFT * r.staff.space, x + (WIDTH - LEFT) * r.staff.space, W, UP)
              for r, x in zip(rs, at)]
    return read_system(strips, [_clef_name(c) for c in (clefs or [r.clef for r in rs])], LEFT * S)


def _clear(r, x0: float, x1: float) -> None:
    """Crumbs of the signs taken for notes or rests."""
    r.events = [(x, e) for x, e in r.events if e.measure_rest or not x0 < x < x1]


def _write(r, got: tuple, x: float, d: float) -> int:
    from ..model import Clef
    key, _like, xs, clef = got
    changed = int(r.key != key)
    r.key = key
    if xs:
        end = x + (xs[-1] / S - LEFT + 0.55) * d
        _clear(r, x, end)
        r.header_end = max(r.header_end, end)
        if clef != _clef_name(r.clef) and len(xs) >= 2:
            r.clef = Clef(clef[0], int(clef[1]))
    return changed
