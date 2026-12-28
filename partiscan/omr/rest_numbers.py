"""Number of measures of a multi-measure rest printed in the pixel font of an old music program.

Such digits (6 x 12 large pixels, narrow, heavy, slashed zero) look like none of the engraving fonts the classifier
knows: it takes "4" for "6" and sees rests or tuplet numbers in "2" and "3". They are always the same, pixel for pixel:
they are compared with the font itself. A number in another font is not like it, and is left to the usual reading."""
from __future__ import annotations

import cv2
import numpy as np

# digits, in rows of two pixels of the font (printed one above the other: each row counts twice, except in the first
# and last ones, rounded)
FONT = {
    0: ".####. ###### ##..## ##..## ##.### ##.### ###.## ###.## ##..## ##..## ###### .####.",
    1: "..##.. ..##.. .###.. .###.. ..##.. ..##.. ..##.. ..##.. ..##.. ..##.. ###### ######",
    2: ".####. ###### ##..## ##..## ...##. ...##. ..##.. ..##.. .##... .##... ###### ######",
    3: "###### ###### ...##. ...##. ..##.. ..##.. ...##. ...##. ##..## ##..## ###### .####.",
    4: "...##. ...##. ..###. ..###. .####. .####. ##.##. ##.##. ###### ###### ...##. ...##.",
    5: "###### ###### ##.... ##.... #####. ###### ....## ....## ....## ##..## ###### .####.",
    6: "..###. .###.. ###... ##.... ##.... #####. ###### ##..## ##..## ##..## ###### .####.",
    7: "###### ###### ....## ....## ...##. ...##. ..##.. ..##.. .##... .##... .##... .##...",
    8: ".####. ###### ##..## ##..## .####. .####. ##..## ##..## ##..## ##..## ###### .####.",
    9: ".####. ###### ##..## ##..## ##..## ###### .##### ....## ....## ...### ..###. .###..",
}
W_, H_ = 24, 48            # digit once laid out (4 x 4 per pixel of the font)
LIKE, LEAD = 0.74, 0.12    # likeness asked of a digit, and its lead over the next one
_model: list = [None]


def _norm(v: np.ndarray) -> np.ndarray:
    v = v - v.mean(axis=(-2, -1), keepdims=True)
    return v / np.sqrt((v * v).mean(axis=(-2, -1), keepdims=True) + 1e-9)


def glyph(n: int) -> np.ndarray:
    """Digit of the font, 12 x 6 (ink = 1), cut to its ink."""
    g = np.array([[c == "#" for c in row] for row in FONT[n].split()], np.uint8)
    return g[:, g.any(axis=0)]


def _digits() -> np.ndarray:
    if _model[0] is None:
        _model[0] = _norm(np.stack([cv2.GaussianBlur(cv2.resize(glyph(n).astype(np.float32), (W_, H_),
                                                                interpolation=cv2.INTER_NEAREST), (5, 5), 0)
                                    for n in range(10)]))
    return _model[0]


def likeness(img: np.ndarray) -> np.ndarray:
    """Likeness of a digit (ink = 1, cut to its box) to each of the ten digits of the font."""
    q = cv2.resize(img.astype(np.float32), (W_, H_), interpolation=cv2.INTER_AREA)
    return (_digits() * _norm(cv2.GaussianBlur(q, (5, 5), 0))).mean(axis=(1, 2))


def _pieces(ink: np.ndarray, d: float) -> list:
    """Boxes (x, y, w, h) the size of these digits. A digit broken by the scan is joined again."""
    k = max(3, int(round(0.12 * d)) | 1)
    joined = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    n, _lab, st, _c = cv2.connectedComponentsWithStats(np.ascontiguousarray(joined), connectivity=8)
    return sorted(tuple(int(v) for v in st[i][:4]) for i in range(1, n)
                  if 1.6 * d <= st[i][3] <= 2.5 * d and 0.5 * d <= st[i][2] <= 1.4 * d)


def pixel_number(ink: np.ndarray, cx: float, d: float):
    """Number in the pixel font centred on the abscissa cx. ink: strip above the staff (ink = 1); d: staff space.
    Returns (number, [boxes of its digits]), or None if there is none, or if a digit is in doubt."""
    ink = (np.asarray(ink) > 0).astype(np.uint8)
    if ink.size == 0:
        return None
    groups: list = []
    for b in _pieces(ink, d):
        last = groups[-1][-1] if groups else None
        if last and b[0] - (last[0] + last[2]) <= 0.7 * d and abs(b[1] - last[1]) <= 0.4 * d:
            groups[-1].append(b)
        else:
            groups.append([b])
    groups = [g for g in groups if len(g) <= 3 and abs((g[0][0] + g[-1][0] + g[-1][2]) / 2 - cx) <= 0.8 * d]
    # (the closest to the staff: a tempo or a rehearsal mark is higher)
    for g in sorted(groups, key=lambda g: -g[0][1]):
        n = 0
        for x, y, w, h in g:
            sc = likeness(ink[y:y + h, x:x + w])
            best = int(np.argmax(sc))
            if sc[best] < LIKE or sc[best] - np.partition(sc, -2)[-2] < LEAD:
                break
            n = 10 * n + best
        else:
            if n > 0:
                return n, g
    return None
