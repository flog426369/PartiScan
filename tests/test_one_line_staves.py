"""One-line percussion staves: found with a long hairpin right under the line, with broken ends, and as the first line
under the barline of the system."""
import os
import sys

import cv2
import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan.omr.staves import Staff, StaffLine, _single_line_staves  # noqa: E402

D, X0, X1 = 16, 300, 2300


def _found(y, x0=X0, x1=X1, draw=lambda img: None, more=(), top=240):
    """Middles of the one-line staves found between two staves of five lines."""
    img = np.zeros((900, 2600), np.uint8)
    staves = []
    for t in (top, 600):
        lines = [StaffLine(X0, X1, 0.0, t + k * D, 3) for k in range(5)]
        for ln in lines:
            img[t:t + 1, X0:X1] = 1
        staves.append(Staff(lines, X0, X1, 3))
    img[y - 1:y + 2, x0:x1] = 1
    draw(img)
    lines = [StaffLine(x0, x1, 0.0, y, 3), *more]
    return [round(s.lines[2].ymid()) for s in _single_line_staves(img, lines, staves, D, 3)]


def test_hairpin_under_the_line():
    """The strokes of a long hairpin are not the other lines of a staff."""
    low, high = StaffLine(400, 1200, -0.02, 465, 3), StaffLine(400, 1200, -0.008, 460, 3)

    def draw(img):
        for ln in (low, high):
            cv2.line(img, (ln.x0, int(ln.y(ln.x0))), (ln.x1, int(ln.y(ln.x1))), 1, 3)
    assert _found(430, draw=draw, more=[low, high]) == [430]


def test_piece_of_a_staff_line_next_to_it():
    """A parallel line close to it: remains of a five-line staff, not a percussion line."""
    near = StaffLine(400, 1200, 0.0, 446, 3)
    assert _found(430, draw=lambda img: cv2.line(img, (400, 446), (1200, 446), 1, 3), more=[near]) == []


@pytest.mark.parametrize("x0, x1, found", [(400, 2200, [430]), (700, 2000, [])])
def test_broken_ends(x0, x1, found):
    def draw(img):
        for x in range(X0, X1, 20):   # (line in dashes up to the ends of the staves)
            img[429:432, x:x + 13] = 1
    assert _found(430, x0, x1, draw) == found
    assert _found(430, x0, x1) == []   # a long trill: nothing beyond its ends


def test_barline_of_the_system_is_not_a_volta():
    def bar(y0):
        return lambda img: cv2.line(img, (X0 + 1, y0), (X0 + 1, 560), 1, 5)
    assert _found(530, draw=bar(300)) == [530]   # the barline goes on above the line
    assert _found(530, draw=bar(530)) == []      # it starts from it: first or second ending


@pytest.mark.parametrize("name", ["K1.Tr. C.-Ci.", "K1Tr C.-Cl.", "KI.Tr.", "K1. Tr. C.:Cl.", "Klcine Trommel Caisse-Claire"])
def test_small_drum_misread(name):
    assert dic.match_instrument(name)[0]["name"] == "Snare Drum"
