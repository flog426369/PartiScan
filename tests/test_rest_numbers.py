"""Rests of several measures of an old music program: number in a pixel font, thin "H" bar (omr.rest_numbers)."""
import cv2
import numpy as np
import pytest

from partiscan.omr import rest_numbers as N
from partiscan.omr.recognize import Comp, StaffReader
from partiscan.omr.staves import Staff

D = 20


def _number(n, cx=60, y=50, broken=False, seed=1):
    """Strip above a staff with the number n centred on cx, edges roughened as by a scan."""
    ink = np.zeros((110, 130), np.uint8)
    gs = [cv2.resize(N.glyph(int(c)), None, fx=3.4, fy=3.3, interpolation=cv2.INTER_NEAREST) for c in str(n)]
    x = cx - (sum(g.shape[1] for g in gs) + 7 * (len(gs) - 1)) // 2
    for g in gs:
        ink[y:y + g.shape[0], x:x + g.shape[1]] = g
        if broken:
            ink[y + 21, x:x + g.shape[1]] = 0
        x += g.shape[1] + 7
    noise = np.random.default_rng(seed).normal(0, 0.25, ink.shape)
    return (cv2.GaussianBlur(ink.astype(np.float32), (5, 5), 0) + noise * (cv2.dilate(ink, np.ones((3, 3))) > 0)
            > 0.5).astype(np.uint8)


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 24, 103])
def test_numbers_of_the_pixel_font(n):
    assert N.pixel_number(_number(n), 60, D)[0] == n


def test_digit_broken_by_the_scan():
    assert N.pixel_number(_number(4, broken=True), 60, D)[0] == 4


def test_rehearsal_mark_beside_the_number_is_left_out():
    ink = _number(4) | _number(6, cx=20, y=20)
    cv2.rectangle(ink, (5, 12), (35, 68), 1, 1)
    assert N.pixel_number(ink, 60, D)[0] == 4
    assert N.pixel_number(_number(6, cx=20), 60, D) is None      # not above the bar


def test_engraved_digits_are_left_to_the_usual_reading_or_read_right():
    with np.load(N.__file__.replace("rest_numbers.py", "time_digits.npz")) as f:
        X, y = f["X"], f["y"]
    for img, n in zip(X[y <= 9], y[y <= 9]):
        ink = np.zeros((110, 130), np.uint8)
        ink[50:90, 48:76] = img > 110
        got = N.pixel_number(ink, 62, D)
        assert got is None or got[0] == n


def test_nothing_above_the_bar():
    assert N.pixel_number(np.zeros((110, 130), np.uint8), 60, D) is None
    assert N.pixel_number(np.zeros((0, 130), np.uint8), 60, D) is None


class _Line:
    def __init__(self, y):
        self.y0 = y

    def y(self, x):
        return self.y0 + 0 * np.asarray(x, float)


def _reader(number=None):
    page = np.zeros((400, 600), np.uint8)
    if number:
        page[90:200, 240:370] = _number(number)
    return StaffReader(np.zeros_like(page), page, Staff([_Line(200 + D * i) for i in range(5)], 0, 599, 2.0, 0, 0),
                       0, 400, 0)


def _bar(w, stroke, ends=True):
    m = np.zeros((2 * D + 2, w), np.uint8)
    c = len(m) // 2
    m[c - stroke // 2:c + (stroke + 1) // 2] = 1
    if ends:
        m[:, :6] = m[:, -6:] = 1
    return Comp(300 - w // 2, 200 + 2 * D - c, w, len(m), m)


def test_thin_or_short_h_bar_is_a_rest_of_several_measures():
    r = _reader()
    top, bot = 200.0, 200.0 + 4 * D
    assert r._is_multirest_bar(_bar(80, 4), top, bot)
    assert r._is_multirest_bar(_bar(40, 6), top, bot)
    assert not r._is_multirest_bar(_bar(80, 4, ends=False), top, bot)   # beam, tie, piece of staff line
    two = _bar(40, 4)
    two.mask[8:12] = 1                                                   # sharp, natural, letter
    assert not r._is_multirest_bar(two, top, bot)


def test_number_read_above_the_bar():
    r = _reader(4)
    r.comps = []
    assert r._multirest_count(_bar(80, 4), [], set()) == 4


def test_two_pieces_of_the_same_size_are_not_the_same_one():
    a, b = _bar(40, 4), _bar(40, 6)
    assert a in [b, a] and a not in [b]
