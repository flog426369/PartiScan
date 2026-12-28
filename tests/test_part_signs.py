"""Separate part printed or scanned poorly: time signature of an unusual font, barlines reduced to dots."""
from types import SimpleNamespace as NS

import cv2
import numpy as np

from partiscan.omr import column_time
from partiscan.omr.faint_bars import faint_barlines
from partiscan.omr.recognize import Comp, StaffReader

D, X0, X1, TOP = 20, 50, 1050, 100


def _staff(rank=0, system=0):
    return NS(index=rank, system=system, space=float(D), x0=X0, x1=X1, n_lines=5, line_thickness=2,
              top=lambda x: float(TOP), bottom=lambda x: float(TOP + 4 * D))


def _result(staff, time=None, bars=()):
    return NS(staff=staff, time=time, time_changes=[], events=[], header_end=float(X0 + 3 * D), clef_end=float(X0 + 3 * D),
              barlines=[(float(x), "regular") for x in bars])


def _digit(n, rank=0):
    X, y, _w = column_time._digits()
    with np.load(column_time.__file__.replace("column_time.py", "time_digits.npz")) as f:
        return (f["X"][np.nonzero(f["y"] == n)[0][rank]] > 127).astype(np.uint8)


def _page(top=None, bottom=None, rank=0):
    ink = np.zeros((300, 1100), np.uint8)
    for k, n in enumerate((top, bottom)):
        if n is not None:
            g = cv2.resize(_digit(n, rank), (30, 2 * D), interpolation=cv2.INTER_NEAREST)
            ink[TOP + 2 * k * D:TOP + 2 * (k + 1) * D, 160:190] = g
    return ink


def test_the_digits_correct_the_time_signature():
    r = _result(_staff(), time=(3, 8))
    # (the last models are those of the wide open "6")
    assert column_time.single_time_signatures([r], _page(6, 8, -1))
    assert r.time == (6, 8) and r.header_end >= 185


def test_unknown_digits_leave_what_was_read():
    r = _result(_staff(), time=(3, 8))
    ink = np.zeros((300, 1100), np.uint8)
    ink[TOP:TOP + 4 * D, 160:190] = np.random.default_rng(1).integers(0, 2, (4 * D, 30))
    assert not column_time.single_time_signatures([r], ink)
    assert r.time == (3, 8)


def test_full_scores_keep_their_own_reading():
    rs = [_result(_staff(k), time=(3, 8)) for k in range(3)]
    assert not column_time.single_time_signatures(rs, _page(6, 8, -1))


def _dots(ink, x, y0, y1):
    for y in range(y0, y1, 8):
        ink[y:y + 5, x:x + 2] = 1


def test_dotted_barline():
    ink = np.zeros((300, 1100), np.uint8)
    _dots(ink, 600, TOP, TOP + 4 * D)
    r = _result(_staff(), bars=(400, 800))
    assert [x for _k, x in faint_barlines([r], ink)] and len(r.barlines) == 3
    assert abs(r.barlines[1][0] - 600) <= 2


def test_dotted_stem_is_not_a_barline():
    ink = np.zeros((300, 1100), np.uint8)
    _dots(ink, 500, TOP - D, TOP + 4 * D)               # goes past the staff
    _dots(ink, 700, TOP, TOP + 4 * D)                   # carries a head
    cv2.ellipse(ink, (690, TOP + 3 * D), (12, 9), 0, 0, 360, 1, -1)
    _dots(ink, 300, TOP, TOP + 4 * D)                   # stem of a note on the lower line
    cv2.ellipse(ink, (289, TOP + 4 * D), (12, 9), 0, 0, 360, 1, 2)
    _dots(ink, 900, TOP, TOP + 2 * D)                   # half of the staff only
    r = _result(_staff())
    assert faint_barlines([r], ink) == [] and r.barlines == []


def _reader(label_of_the_whole="rest_quarter"):
    """What the two functions need of a staff reader: positions from the bottom line, in half spaces."""
    def classify(comps):
        for c in comps:
            c.label, c.dist = label_of_the_whole, 5.0
    return NS(d=20.0, page=0, staff=_staff(), pos=lambda y, x=0: (TOP + 4 * D - y) / (D / 2), gx=lambda x: float(x),
              _classify=classify)


def _comp(x, y, w, h, label, dist):
    return Comp(x, y, w, h, np.ones((h, w), np.uint8), label=label, conf=1.0, dist=dist)


def test_quarter_rest_broken_in_two():
    top, low = _comp(300, TOP + 10, 20, 30, "ts_9", 7.0), _comp(301, TOP + 44, 18, 22, "ts_common", 8.5)
    out = StaffReader._joined_quarter_rests(_reader(), [top, low])
    assert [c.label for c in out] == ["rest_quarter"] and (out[0].h, out[0].w) == (56, 20)
    # digits the classifier is sure of, or a whole that is not a rest: left as they are
    sure = _comp(300, TOP + 10, 20, 30, "ts_9", 2.0)
    assert StaffReader._joined_quarter_rests(_reader(), [sure, low]) == [sure, low]
    assert StaffReader._joined_quarter_rests(_reader("other"), [top, low]) == [top, low]


def test_half_a_rest_is_not_a_time_signature():
    res = NS(barlines=[(200.0, "regular")], header_end=100.0)
    ev = [(260.0, NS(is_rest=False), [NS(x0=250, x1=272)])]
    half = [_comp(300, TOP + 10, 20, 30, "ts_9", 7.0)]
    digits = [_comp(220, TOP, 30, 38, "ts_6", 7.0), _comp(220, TOP + 41, 30, 38, "ts_8", 7.0)]
    late = [_comp(320, TOP, 30, 38, "ts_6", 7.0), _comp(320, TOP + 41, 30, 38, "ts_8", 7.0)]
    sure = [_comp(320, TOP, 30, 38, "ts_6", 1.0), _comp(320, TOP + 41, 30, 38, "ts_8", 1.0)]
    no = [StaffReader._not_a_time_change(_reader(), g, res, []) for g in (half, digits)]
    assert no == [True, False]
    assert StaffReader._not_a_time_change(_reader(), late, res, ev)        # a note since the barline
    assert not StaffReader._not_a_time_change(_reader(), sure, res, ev)    # (barline missed: the digits are clear)


def test_deduced_three_four_gives_way_to_six_eight():
    from partiscan.model import Event, Measure, Part, Score
    from partiscan.project import Project
    pr = Project()
    ms = [Measure(number=k + 1, events=[Event(kind="rest", duration_type="half", dots=1)]) for k in range(4)]
    ms[0].time, ms[2].time = (6, 8), (3, 4)
    pr.score = Score(parts=[Part(name="A", measures=ms)])
    pr._normalize_attributes()
    assert ms[2].time == (3, 4)       # printed
    ms[2]._time_deduced = True
    pr._normalize_attributes()
    assert ms[2].time is None
