"""Descriptors of a connected component (isolated symbol) for classification.

Used identically for training (synthetic SMuFL glyphs) and for recognition, so that the
classifier sees the same data."""
from __future__ import annotations

import cv2
import numpy as np

GRID = 20
FEATURE_VERSION = 2


def n_holes(mask: np.ndarray) -> int:
    if mask.shape[0] < 2 or mask.shape[1] < 2:
        return 0
    contours, hier = cv2.findContours(mask.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        return 0
    return int(sum(1 for h in hier[0] if h[3] >= 0))


def component_features(mask: np.ndarray, space: float, pos_top: float, pos_bottom: float) -> np.ndarray:
    """mask: cropped binary image of the component (1 = ink).
    space: staff space in pixels; pos_top/pos_bottom: positions (half staff spaces above the
    bottom line) of the top and bottom of the component."""
    h, w = mask.shape
    m = mask.astype(np.float32)
    # bitmap normalised into a square, keeping the aspect ratio
    side = max(h, w)
    canvas = np.zeros((side, side), np.float32)
    oy, ox = (side - h) // 2, (side - w) // 2
    canvas[oy: oy + h, ox: ox + w] = m
    bmp = cv2.resize(canvas, (GRID, GRID), interpolation=cv2.INTER_AREA)
    # stretched bitmap (shape independent of the aspect)
    st = cv2.resize(m, (12, 12), interpolation=cv2.INTER_AREA)
    fill = float(m.mean())
    holes = min(n_holes(mask), 3)
    # length of the longest vertical / horizontal run (in staff spaces)
    vr = _max_run(mask, axis=0) / space
    hr = _max_run(mask, axis=1) / space
    feats = [
        bmp.ravel() * 1.0,
        st.ravel() * 0.7,
        np.array([w / space, h / space]) * 2.5,
        np.array([np.log(max(w, 1) / max(h, 1))]) * 1.5,
        np.array([fill * 3.0, holes * 0.8, min(vr, 8) * 0.8, min(hr, 8) * 0.8]),
        np.array([pos_top / 8.0, pos_bottom / 8.0]) * 0.6,
    ]
    return np.concatenate(feats).astype(np.float32)


def _max_run(mask: np.ndarray, axis: int) -> int:
    a = mask.astype(np.int16)
    if axis == 0:
        a = a.T
    best = 0
    # max length of the runs of 1 per row (vectorised)
    p = np.pad(a, ((0, 0), (1, 1)))
    d = np.diff(p, axis=1)
    r, s = np.nonzero(d == 1)
    _, e = np.nonzero(d == -1)
    if len(s):
        best = int((e - s).max())
    return best
