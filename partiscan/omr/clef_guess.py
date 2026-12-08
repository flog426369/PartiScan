"""Clef of a staff guessed from the shape of the first sign (quick analysis, before the
reading): used to recognise the unnamed string quartet at the bottom of a full score
(G, G, C, F, F)."""
from __future__ import annotations

import numpy as np


def guess_clef(binary: np.ndarray, st) -> str:
    """"G", "F", "C" or "" (uncertain). binary: 1 = ink."""
    sp = float(st.space)
    x0 = float(st.x0)
    ys = [float(y) for y in st.line_ys(x0 + 3 * sp)] if hasattr(st, "line_ys") else []
    if len(ys) < 5 or sp <= 2:
        return ""
    top, bot = ys[0], ys[-1]
    h, w = binary.shape[:2]
    y0 = int(max(0, top - 3.5 * sp))
    y1 = int(min(h, bot + 3.5 * sp))
    xa = int(max(0, x0 + 0.15 * sp))
    xb = int(min(w, x0 + 5.0 * sp))
    reg = (binary[y0:y1, xa:xb] > 0).astype(np.uint8).copy()
    if reg.size == 0:
        return ""
    lw = max(1, int(round(sp * 0.18)))
    for y in ys:
        r = int(round(y)) - y0
        reg[max(0, r - lw):r + lw + 1, :] = 0
    ndimage = _nd()
    # staff line remnants (thick scans): long horizontal segments
    hk = max(3, int(2.2 * sp))
    horiz = ndimage.binary_opening(reg, structure=np.ones((1, hk), np.uint8))
    reg = (reg & ~horiz).astype(np.uint8)
    # vertical strokes (opening barline, bracket) covering the full height of the staff
    yt0, yb0 = int(top - y0), int(bot - y0)
    cov = reg[yt0:yb0 + 1, :].sum(axis=0) / max(1, yb0 - yt0 + 1)
    for c in range(reg.shape[1]):
        if c > 2.5 * sp:
            break
        if cov[c] > 0.8:
            reg[:, max(0, c - 1):c + 2] = 0
    # barlines and brackets crossing the whole area (start of system): removed
    vk = int(min(reg.shape[0] - 2, 9.5 * sp))
    if vk > 0:
        vert = ndimage.binary_opening(reg, structure=np.ones((vk, 1), np.uint8))
        vert = ndimage.binary_dilation(vert, structure=np.ones((1, 3), np.uint8))
        reg = (reg & ~vert).astype(np.uint8)
    # joins the pieces cut by the line removal
    k = np.ones((2 * lw + 3, 1), np.uint8)
    joined = ndimage.binary_closing(reg, structure=k).astype(np.uint8)
    lab, n = ndimage.label(joined)
    if n == 0:
        return ""
    yt, yb = int(top - y0), int(bot - y0)
    best = None
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None:
            continue
        ry, rx = sl
        hgt, wid = ry.stop - ry.start, rx.stop - rx.start
        # sign touching the staff, wide enough (not a barline), starting on the left
        if ry.stop < yt or ry.start > yb or wid < 0.9 * sp or hgt < 1.5 * sp:
            continue
        if rx.start < 0.4 * sp and (hgt > 7.5 * sp or wid > 4.0 * sp):
            continue   # brace, bracket or opening barline of the system
        if best is None or rx.start < best[1].start - 0.5 * sp:
            best = sl
    if best is None:
        return ""
    ry, rx = best
    glyph = (lab[ry, rx] > 0)
    gtop = ry.start + y0
    gbot = ry.stop - 1 + y0
    a, b = rx.start, rx.stop - 1
    above = (top - gtop) / sp
    below = (gbot - bot) / sp
    if above > 1.0 and below > 0.5:
        return "G"
    if below < -0.7 and above < 0.6:
        return "F"
    k = max(1, int(round((b - a + 1) * 0.25)))
    lrows = np.nonzero(glyph[:, :k].sum(axis=1) > 0)[0]
    span = (lrows[-1] - lrows[0]) / sp if lrows.size else 0.0
    if below > -0.3 and above < 1.0 and span >= 3.0:
        return "C"
    return ""


def guess_clefs(binary: np.ndarray, ps, idxs: list) -> dict:
    """Clefs of the staves idxs read by the symbol classifier, on the start of each staff only
    (fast): {index: "G" | "F" | "C" | ""}."""
    import copy as _copy
    from .recognize import StaffReader
    from .staves import remove_staff_lines
    out = {}
    try:
        removed = remove_staff_lines(binary, ps.staves)
    except Exception:  # noqa: BLE001
        return {i: guess_clef(binary, ps.staves[i]) for i in idxs}
    H = binary.shape[0]
    for i in idxs:
        st = ps.staves[i]
        d = float(st.space)
        try:
            st2 = _copy.copy(st)
            st2.x1 = min(float(st.x1), float(st.x0) + 7 * d)
            xm = (st2.x0 + st2.x1) / 2
            y_lo = int(max(0, float(st.top(xm)) - 3.5 * d))
            y_hi = int(min(H, float(st.bottom(xm)) + 3.5 * d))
            r = StaffReader(removed, binary, st2, y_lo, y_hi, 0)
            r.classify_components()
            clefs = sorted((c for c in r.comps if c.label.startswith("clef_")), key=lambda c: c.x)
            lab = clefs[0].label if clefs else ""
            out[i] = "G" if lab.startswith("clef_G") else "F" if lab == "clef_F" else "C" if lab == "clef_C" else ""
        except Exception:  # noqa: BLE001
            out[i] = ""
        if not out[i]:
            out[i] = guess_clef(binary, st)
    return out


def _nd():
    """scipy.ndimage if installed, otherwise OpenCV equivalents (scipy is not a dependency of
    PartiScan: score type detection used to crash without it)."""
    import os
    try:
        if not os.environ.get("PS_NOSCIPY"):
            from scipy import ndimage
            return ndimage
    except ImportError:
        pass
    import cv2

    class _ND:
        @staticmethod
        def binary_opening(a, structure):
            return cv2.morphologyEx(np.asarray(a, np.uint8), cv2.MORPH_OPEN, np.asarray(structure, np.uint8)) > 0

        @staticmethod
        def binary_closing(a, structure):
            k = np.asarray(structure, np.uint8)
            py, px = k.shape[0], k.shape[1]
            pad = cv2.copyMakeBorder(np.asarray(a, np.uint8), py, py, px, px, cv2.BORDER_CONSTANT, value=0)
            out = cv2.morphologyEx(pad, cv2.MORPH_CLOSE, k)
            return out[py:py + a.shape[0], px:px + a.shape[1]] > 0

        @staticmethod
        def binary_dilation(a, structure):
            return cv2.dilate(np.asarray(a, np.uint8), np.asarray(structure, np.uint8)) > 0

        @staticmethod
        def label(a):
            n, lab = cv2.connectedComponents(np.asarray(a, np.uint8), connectivity=4)
            return lab, n - 1

        @staticmethod
        def find_objects(lab):
            n = int(lab.max())
            out = [None] * n
            ys, xs = np.nonzero(lab)
            if len(ys):
                ls = lab[ys, xs]
                for i in range(1, n + 1):
                    m = ls == i
                    if m.any():
                        out[i - 1] = (slice(int(ys[m].min()), int(ys[m].max()) + 1),
                                      slice(int(xs[m].min()), int(xs[m].max()) + 1))
            return out
    return _ND
