"""Tempo markings written with a note: "♩ = 120", "♩ = ♩.".

The note of the marking is read as a note of the neighbouring staff. We locate the "="
sign (in the page text, or drawn: two short parallel dashes outside the staff lines); the
notes read right next to it, at its height, are removed from the staff and replaced by a
tempo marking.
"""
from __future__ import annotations

import os
import re

import cv2
import numpy as np

from ..model import Direction

GLYPH = {"whole": "𝅝", "half": "𝅗𝅥", "quarter": "♩", "eighth": "♪", "16th": "𝅘𝅥𝅯"}


def _eq_glyphs(removed: np.ndarray, staves, d: float) -> list:
    """"=" signs drawn outside the staves: [(left x, right x, y)]."""
    n, lab, st, _ = cv2.connectedComponentsWithStats(removed.astype(np.uint8), connectivity=8)
    if n <= 2:
        return []
    x, y, w, h, a = (st[:, i] for i in range(5))
    dash = (w >= 0.45 * d) & (w <= 1.6 * d) & (h <= 0.32 * d) & (h >= 1) & (a >= 0.6 * w * h)
    idx = [i for i in np.nonzero(dash)[0] if i > 0]
    # outside the lines: above the 1st line or below the last one
    bands = []
    for s in staves:
        xm = (s.x0 + s.x1) / 2
        bands.append((float(s.top(xm)) - 0.3 * d, float(s.bottom(xm)) + 0.3 * d))
    idx = [i for i in idx if not any(t <= y[i] + h[i] / 2 <= b for t, b in bands)]
    idx.sort(key=lambda i: (x[i], y[i]))
    out, used = [], set()
    for k, i in enumerate(idx):
        if i in used:
            continue
        for j in idx[k + 1:]:
            if x[j] > x[i] + 0.4 * d:
                break
            gap = (y[j] - (y[i] + h[i])) if y[j] > y[i] else (y[i] - (y[j] + h[j]))
            if j in used or not (0.12 * d <= gap <= 0.65 * d) or abs(w[i] - w[j]) > 0.35 * d:
                continue
            x0, x1 = min(x[i], x[j]), max(x[i] + w[i], x[j] + w[j])
            y0, y1 = min(y[i], y[j]), max(y[i] + h[i], y[j] + h[j])
            # nothing right above or below (the note or the number may touch the sides): a real "=" is
            # vertically isolated
            m = int(round(0.3 * d))
            cx0, cx1 = x0 + int(0.15 * (x1 - x0)), x1 - int(0.15 * (x1 - x0))
            above = lab[max(0, y0 - m):y0, cx0:cx1]
            below = lab[y1:y1 + m, cx0:cx1]
            between = lab[min(y[i] + h[i], y[j] + h[j]):max(y[i], y[j]), cx0:cx1]
            others = (set(np.unique(above)) | set(np.unique(below)) | set(np.unique(between))) - {0, i, j}
            if others:
                continue
            out.append((float(x0), float(x1), (y0 + y1) / 2.0))
            used |= {i, j}
            break
    return out


def _eq_from_text(text_spans) -> list:
    out = []
    for sp in text_spans or []:
        t = sp.text or ""
        k = t.find("=")
        if k < 0:
            continue
        xe = sp.x0 + (sp.x1 - sp.x0) * (k + 0.5) / max(1, len(t))
        m = re.search(r"=\s*(\d{2,3})", t)
        out.append((xe - 1, xe + 1, (sp.y0 + sp.y1) / 2.0, int(m.group(1)) if m else 0))
    return out


def _ev_center(e):
    bb = e.bbox or next((n.bbox for n in e.notes if n.bbox is not None), None)
    if bb is None:
        return None
    return bb.x + bb.w / 2, bb.y + bb.h / 2


def _ocr_bpm(gray, x1, y, d) -> int:
    """Number written right after the "=" (OCR of the small area), 0 otherwise."""
    if gray is None:
        return 0
    try:
        from .text import _ocr_region, ocr_available
        if not ocr_available():
            return 0
        X0, X1 = int(x1), int(min(gray.shape[1], x1 + 4.5 * d))
        Y0, Y1 = int(max(0, y - 1.6 * d)), int(min(gray.shape[0], y + 1.6 * d))
        for sp in _ocr_region(np.ascontiguousarray(gray[Y0:Y1, X0:X1]), X0, Y0):
            m = re.search(r"(\d{2,3})", sp.text)
            if m and 30 <= int(m.group(1)) <= 300:
                return int(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    return 0


def fix_tempo_equations(results, removed, staves, d: float, text_spans=None, gray=None) -> int:
    """Removes the notes of a tempo marking; returns the number of "=" signs handled."""
    if os.environ.get("PS_NOTEMPOEQ") or not results:
        return 0
    eqs = [(x0, x1, y, 0) for x0, x1, y in _eq_glyphs(removed, staves, d)]
    for t in _eq_from_text(text_spans):
        if not any(abs(t[0] - e[0]) < 2 * d and abs(t[2] - e[2]) < 2 * d for e in eqs):
            eqs.append(t)
    n = 0
    for x0, x1, y, bpm in eqs:
        left, right = [], []
        for r in results:
            for item in r.events:
                xe, ev = item
                if ev.is_rest or ev.grace:
                    continue
                c = _ev_center(ev)
                if c is None or abs(c[1] - y) > 1.6 * d:
                    continue
                if x0 - 3.2 * d <= c[0] < x0:
                    left.append((r, item, c[0]))
                elif not bpm and x1 < c[0] <= x1 + 3.2 * d:
                    right.append((r, item, c[0]))
        if not left:
            continue
        # the closest note on each side (and its dots, beams: a single event)
        left = [max(left, key=lambda t: t[2])]
        right = [min(right, key=lambda t: t[2])] if right else []
        if not bpm and not right:
            bpm = _ocr_bpm(gray, x1, y, d)
        a = left[0][1][1]
        val = GLYPH.get(a.duration_type, "♩") + ("." if a.dots else "") + " = "
        if bpm:
            val += str(bpm)
        elif not right:
            val = val.rstrip(" =")
        else:
            b = right[0][1][1]
            val += GLYPH.get(b.duration_type, "♩") + ("." if b.dots else "")
        r0 = left[0][0]
        for r, item, _ in left + right:
            if item in r.events:
                r.events.remove(item)
        r0.directions.append((left[0][1][0], Direction(kind="tempo", value=val, placement="above", bpm=bpm)))
        if os.environ.get("PS_DEBUG_TEMPOEQ"):
            print("tempo =", val, "x", int(x0), "y", int(y))
        n += 1
    return n
