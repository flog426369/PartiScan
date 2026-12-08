"""0.51.81: a barline with text welded to it is not a giant time signature; the thick line at the
start of a system is not a barline."""
import numpy as np

from partiscan.omr import recognize as R


def test_through_vertical_barline_vs_digit():
    d = 16.0
    img = np.zeros((600, 200), np.uint8)
    img[50:550, 100:103] = 1            # barline crossing several staves
    img[300, 100:103] = 0               # one-row break (scan)
    m = img[200:400, 90:130].copy()     # component: the barline piece (+ welded text)
    m[20:60, 10:30] = 1
    assert R._through_vertical(img, m, 90, 200, d)
    # stand-alone digit pair: nothing continues above or below
    img2 = np.zeros((600, 200), np.uint8)
    img2[200:400, 95:125] = 1
    m2 = img2[200:400, 95:125].copy()
    assert not R._through_vertical(img2, m2, 95, 200, d)


class _St:
    def __init__(self, system, x0):
        self.system, self.x0 = system, x0


class _Res:
    def __init__(self, st, he, bars):
        self.staff, self.header_end, self.barlines = st, he, bars


class _PS:
    space = 16.0


def test_start_heavy_line_removed():
    rs = [_Res(_St(0, 259), 400.0, [(930.0, "regular")]),
          _Res(_St(0, 259), 257.0, [(301.0, "heavy"), (930.0, "regular")]),
          _Res(_St(0, 259), 380.0, [(500.0, "heavy-light"), (930.0, "regular")])]
    R._system_start_barlines(rs, _PS())
    assert [x for x, _ in rs[1].barlines] == [930.0]
    assert (500.0, "heavy-light") in rs[2].barlines
