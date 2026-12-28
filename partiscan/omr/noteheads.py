"""Notehead shapes: normal (oval), cross, diamond.

Cross heads do not pass the black-head detection (thin lines): they are searched for at
the end of the stems left without a head. Black diamonds pass as black heads and white
diamonds as white heads: their shape is checked afterwards. Comparison by correlation with
templates drawn at the size of the staff space (font-independent)."""
from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np


@lru_cache(maxsize=64)
def _template(kind: str, w: int, h: int, t: int) -> np.ndarray:
    m = np.zeros((h, w), np.uint8)
    if kind == "oval_f":
        cv2.ellipse(m, (w // 2, h // 2), (max(1, int(w * 0.46)), max(1, int(h * 0.36))), -20, 0, 360, 1, -1)
    elif kind == "oval_h":
        cv2.ellipse(m, (w // 2, h // 2), (max(1, int(w * 0.46)), max(1, int(h * 0.36))), -20, 0, 360, 1, max(1, t))
    elif kind in ("diamond_f", "diamond_h"):
        pts = np.array([[0, h // 2], [w // 2, 0], [w - 1, h // 2], [w // 2, h - 1]], np.int32)
        if kind == "diamond_f":
            cv2.fillPoly(m, [pts], 1)
        else:
            cv2.polylines(m, [pts], True, 1, max(1, t))
    elif kind == "x":
        cv2.line(m, (0, 0), (w - 1, h - 1), 1, max(1, t))
        cv2.line(m, (0, h - 1), (w - 1, 0), 1, max(1, t))
    return m.astype(np.float32)


def _score(crop: np.ndarray, tpl: np.ndarray) -> float:
    if crop.shape[0] < tpl.shape[0] or crop.shape[1] < tpl.shape[1]:
        return -1.0
    if crop.std() < 1e-3:
        return -1.0
    r = cv2.matchTemplate(crop.astype(np.float32), tpl, cv2.TM_CCOEFF_NORMED)
    return float(r.max())


def _strip_lines(m: np.ndarray, d: float) -> np.ndarray:
    """Removes the thin, long horizontal lines (ledger lines)."""
    L = max(5, int(round(1.3 * d)))
    if m.shape[1] < L:
        return m
    u = (m > 0).astype(np.uint8)
    horiz = cv2.morphologyEx(u, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (L, 1)))
    t = max(2, int(round(0.28 * d)))
    thick = cv2.morphologyEx(horiz, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, t)))
    thin = (horiz > 0) & (thick == 0)
    # the line crossing a head is part of the head
    k = max(3, int(round(0.35 * d)))
    blobs = cv2.morphologyEx(u, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    thin &= cv2.dilate(blobs, np.ones((3, 3), np.uint8)) == 0
    out = m.copy()
    out[thin] = 0
    return out


def _crop(img: np.ndarray, x0, y0, x1, y1, pad: int, stem_x=None, stem_w=0, d: float = 0.0):
    H, W = img.shape
    a, b = max(0, int(y0) - pad), min(H, int(y1) + pad)
    c, e = max(0, int(x0) - pad), min(W, int(x1) + pad)
    crop = img[a:b, c:e].astype(np.float32).copy()
    if stem_x is not None:
        # stem erased outside the height of the head (a diamond carries its stem in the middle)
        sx = int(round(stem_x)) - c
        hw = max(1, int(round(stem_w / 2)) + 1)
        r0, r1 = max(0, int(y0) - a), max(0, int(y1) - a)
        crop[:r0, max(0, sx - hw):max(0, sx + hw + 1)] = 0
        crop[r1:, max(0, sx - hw):max(0, sx + hw + 1)] = 0
    if d:
        crop = _strip_lines(crop, d)
    return crop


def width_profile(img: np.ndarray, x0, y0, x1, y1, d: float, stem_x=None, stem_w=0):
    """Head widths (ink run through the centre) at the middle and at ±30 % of its height: an
    oval keeps ~80 % of its width, a diamond ~45 %."""
    pad = max(2, int(0.3 * d))
    crop = _crop(img, x0, y0, x1, y1, pad, None, 0, d)
    H, W = crop.shape
    cx = int(round((x0 + x1) / 2)) - max(0, int(x0) - pad)
    cy = int(round((y0 + y1) / 2)) - max(0, int(y0) - pad)
    if stem_x is not None:
        sx = int(round(stem_x)) - max(0, int(x0) - pad)
        hw = max(1, int(round(stem_w / 2)) + 1)
        crop[:, max(0, sx - hw):max(0, sx + hw + 1)] = 0
    m = crop > 0
    if not (0 <= cy < H and 0 <= cx < W):
        return None
    # actual height: vertical run through the centre
    col = m[:, cx]
    if not col[cy]:
        near = [y for y in range(max(0, cy - int(0.25 * d)), min(H, cy + int(0.25 * d) + 1)) if col[y]]
        if not near:
            return None
        cy = min(near, key=lambda y: abs(y - cy))
    a = cy
    while a > 0 and col[a - 1]:
        a -= 1
    b = cy
    while b < H - 1 and col[b + 1]:
        b += 1
    hh = b - a + 1

    def run(y):
        y = int(np.clip(y, 0, H - 1))
        row = m[y]
        if not row[cx]:
            return 0
        l = cx
        while l > 0 and row[l - 1]:
            l -= 1
        r = cx
        while r < W - 1 and row[r + 1]:
            r += 1
        return r - l + 1
    ws = np.array([run(y) for y in range(a, b + 1)], float)
    if len(ws) < 4 or ws.max() <= 0:
        return None
    # robust reference width (a line crossing the head only widens one or two rows); an oval keeps almost all
    # its width on most rows
    w_ref = float(np.sort(ws)[::-1][max(0, len(ws) // 4)])
    plateau = float((ws >= 0.8 * w_ref).mean())
    k = max(1, int(round(0.18 * len(ws))))
    tips = float((ws[k] + ws[-1 - k]) / 2.0) / max(1.0, w_ref)  # tips: narrow for a diamond
    return plateau, w_ref / d, hh / d, tips


def classify_head(img: np.ndarray, x0, y0, x1, y1, d: float, filled: bool, stem_x=None, stem_w=0) -> str:
    """'' (oval), 'diamond' or 'x' for an already detected head."""
    if filled:
        f = width_profile(img, x0, y0, x1, y1, d, stem_x, stem_w)
        # diamond: shape too fragile on a scan (distorted heads); digital PDFs only
        from ..params import is_scan
        if not is_scan() and f is not None and f[0] < 0.56 and f[3] < 0.75 and \
                0.6 <= f[1] <= 1.4 and 0.7 <= f[2] <= 1.35:
            return "diamond"
        # cross placed on a line: the ink of the line makes it look like a black head
        w = max(5, int(round(1.05 * d)))
        h = max(5, int(round(0.95 * d)))
        t = max(1, int(round(0.14 * d)))
        crop = _crop(img, x0, y0, x1, y1, max(2, int(0.3 * d)), stem_x, stem_w, d)
        xs = _score(crop, _template("x", w, h, t))
        if xs > 0.55:
            oval = _score(crop, _template("oval_f", w, h, t))
            if xs > oval + 0.12:
                return "x"
        return ""
    w = max(5, int(round(1.05 * d)))
    h = max(5, int(round(0.95 * d)))
    t = max(1, int(round(0.14 * d)))
    crop = _crop(img, x0, y0, x1, y1, max(2, int(0.25 * d)), stem_x, stem_w)
    oval = _score(crop, _template("oval_f" if filled else "oval_h", w, h, t))
    dia = _score(crop, _template("diamond_f" if filled else "diamond_h", w, h, t))
    if dia > 0.6 and dia > oval + 0.08:
        return "diamond"
    if not filled:
        xs = _score(crop, _template("x", w, h, t))
        if xs > 0.62 and xs > max(oval, dia) + 0.08:
            return "x"
    return ""


def find_x_heads(img: np.ndarray, sx: float, sy0: int, sy1: int, sw: int, d: float):
    """Cross heads along a stem without a head: [(x0, y0, x1, y1, stem_up)].
    An up-stem carries its heads on the left, a down-stem on the right."""
    H, W = img.shape
    w = max(5, int(round(1.05 * d)))
    h = max(5, int(round(0.95 * d)))
    t = max(1, int(round(0.14 * d)))
    tpl = _template("x", w, h, t)
    best = []
    for up in (True, False):
        if up:
            xa, xb = int(sx - sw / 2 - 1.25 * d), int(sx + 0.15 * d)
        else:
            xa, xb = int(sx - 0.15 * d), int(sx + sw / 2 + 1.25 * d)
        ya, yb = int(sy0 - 1.2 * d), int(sy1 + 1.2 * d)
        xa, xb, ya, yb = max(0, xa), min(W, xb), max(0, ya), min(H, yb)
        if xb - xa < w or yb - ya < h:
            continue
        crop = _strip_lines(img[ya:yb, xa:xb].astype(np.float32), d)
        k = int(round(sx)) - xa
        hw = max(1, int(round(sw / 2)) + 1)
        crop[:, max(0, k - hw):max(0, k + hw + 1)] = 0
        if crop.std() < 1e-3:
            continue
        r = cv2.matchTemplate(crop, tpl, cv2.TM_CCOEFF_NORMED)
        col = r.max(axis=1)
        found = []
        for yy in np.argsort(-col):
            if col[yy] < 0.6:
                break
            if any(abs(yy - f) < 0.85 * d for f in found):
                continue
            found.append(int(yy))
        for yy in found:
            xx = int(np.argmax(r[yy]))
            best.append((xa + xx, ya + yy, xa + xx + w, ya + yy + h, up, float(col[yy])))
    if not best:
        return _x_by_structure(img, sx, sy0, sy1, sw, d)
    if not best:
        return []
    # a single side: the one whose crosses are at the end of the stem
    ups = [b for b in best if b[4]]
    downs = [b for b in best if not b[4]]

    def at_end(lst, up):
        return [b for b in lst if (abs((b[1] + b[3]) / 2 - sy1) < 0.8 * d if up else abs((b[1] + b[3]) / 2 - sy0) < 0.8 * d)]
    cand_up, cand_dn = at_end(ups, True), at_end(downs, False)
    if cand_up and (not cand_dn or max(b[5] for b in cand_up) >= max(b[5] for b in cand_dn)):
        return [b[:5] for b in ups]
    if cand_dn:
        return [b[:5] for b in downs]
    return []


@lru_cache(maxsize=64)
def _thirds(n: int):
    """Limits of three equal parts of n pixels."""
    return np.linspace(0, n, 4).round().astype(int)


def _x_cells(img: np.ndarray, xc: np.ndarray, yc: np.ndarray, d: float):
    """Ink of the 3 x 3 cells of head-sized squares centred on (xc, yc): (squares inside the image, cells of
    these squares). Counted with an integral image, all the squares at once."""
    H, W = img.shape
    hw, hh = 0.5 * d, 0.47 * d
    x0, x1 = np.rint(xc - hw).astype(int), np.rint(xc + hw).astype(int)
    y0, y1 = np.rint(yc - hh).astype(int), np.rint(yc + hh).astype(int)
    keep = np.flatnonzero((x0 >= 0) & (y0 >= 0) & (x1 <= W) & (y1 <= H) & (x1 - x0 >= 6) & (y1 - y0 >= 6))
    if not len(keep):
        return keep, None
    x0, x1, y0, y1 = x0[keep], x1[keep], y0[keep], y1[keep]
    ox, oy = int(x0.min()), int(y0.min())
    ink = cv2.integral((img[oy:int(y1.max()), ox:int(x1.max())] > 0).astype(np.uint8))
    xs = np.stack([_thirds(int(n)) for n in x1 - x0]) + (x0 - ox)[:, None]
    ys = np.stack([_thirds(int(n)) for n in y1 - y0]) + (y0 - oy)[:, None]
    at = ink[ys[:, :, None], xs[:, None, :]]
    count = at[:, 1:, 1:] - at[:, :-1, 1:] - at[:, 1:, :-1] + at[:, :-1, :-1]
    area = np.diff(ys, axis=1)[:, :, None] * np.diff(xs, axis=1)[:, None, :]
    return keep, count.astype(np.float32) / area.astype(np.float32)


def _x_by_structure(img: np.ndarray, sx: float, sy0: int, sy1: int, sw: int, d: float):
    """Bold cross heads (thick arms, the stem on the tip of an arm) that the thin-cross template
    misses: inked centre and corners, white middle of the left and right sides. Looked for at the
    end of the stem, on the side of an up stem (left) or a down stem (right)."""
    out = []
    for up in (True, False):
        y_end = sy1 if up else sy0
        dy = np.arange(-1.0, 1.01, 0.1)
        dx = np.arange(0.2, 0.81, 0.1)
        yc = y_end + (-0.45 + 0.5 * dy) * d if up else y_end + (0.45 + 0.5 * dy) * d
        xc = sx - dx * d if up else sx + dx * d
        yc, xc = np.repeat(yc, len(dx)), np.tile(xc, len(dy))
        keep, c = _x_cells(img, xc, yc, d)
        if not len(keep):
            continue
        left, right, mid = c[:, 1, 0], c[:, 1, 2], c[:, 1, 1]
        corners = np.minimum(np.minimum(c[:, 0, 0], c[:, 0, 2]), np.minimum(c[:, 2, 0], c[:, 2, 2]))
        edges = (left + right + c[:, 0, 1] + c[:, 2, 1]) / 4.0
        # (the side carrying the stem can hold some of it: the other side is white)
        ok = np.flatnonzero((mid >= 0.5) & (corners >= 0.5) & (np.minimum(left, right) <= 0.3)
                            & (np.maximum(left, right) <= 0.5) & (edges <= 0.45))
        if len(ok):
            k = ok[int(np.argmax((mid + corners - edges)[ok]))]
            x, y = xc[keep[k]], yc[keep[k]]
            out.append((int(round(x - 0.5 * d)), int(round(y - 0.47 * d)), int(round(x + 0.5 * d)),
                        int(round(y + 0.47 * d)), up))
    if len(out) != 1:
        return []   # (both sides, or none: not a clear cross)
    return out
