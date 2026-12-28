"""Time signatures read on the staves of a system laid over one another (omr.column_time), and kept by the reading even
when they last one measure."""
import cv2
import numpy as np
import pytest

from partiscan.model import BBox, Event, Measure, Note, PageImage, Part, Pitch, Score
from partiscan.omr import column_time as C
from partiscan.omr.engine import _share_time_signatures, validate_time_changes
from partiscan.omr.recognize import StaffResult
from partiscan.omr.staves import Staff

D = 24   # staff space of the drawn page


class _Line:
    def __init__(self, y):
        self.y0 = y

    def y(self, x):
        return self.y0 + 0 * np.asarray(x, float)


def _page(signs, staves=6, noise=0.35, seed=3):
    """Page without its staff lines: barlines, digits [(barline, beats, unit)] and different notes on each staff.
    Part of the ink of each digit is lost, not the same from one staff to the next."""
    X, y, _w = C._digits()
    with np.load(C.__file__.replace("column_time.py", "time_digits.npz")) as f:
        X = f["X"]
    rnd, img, res = np.random.default_rng(seed), np.zeros((300 * staves + 200, 2000), np.uint8), []
    for k in range(staves):
        top = 150 + 300 * k
        r = StaffResult(Staff([_Line(top + D * i) for i in range(5)], 100, 1900, 3.0, 0, k))
        r.barlines = [(float(x), "regular") for x in (600, 1000, 1400, 1890)]
        for x, _t in r.barlines:
            img[top:top + 4 * D, int(x) - 2:int(x) + 3] = 1
        for _ in range(12):   # notes
            x, yy = int(rnd.integers(320, 1850)), int(rnd.integers(top - 10, top + 4 * D))
            if all(not b - 30 < x < b + 90 for b, *_s in signs):
                cv2.ellipse(img, (x, yy), (15, 11), -20, 0, 360, 1, -1)
                img[yy - 80:yy, x + 12:x + 15] = 1
        for bar, *ts in signs:
            for half, n in enumerate(ts):
                g = (cv2.resize(X[np.nonzero(y == n)[0][1]], (34, 2 * D - 2)) > 110).astype(np.uint8)
                g[:, :][cv2.resize(rnd.random((6, 5)).astype(np.float32), (34, 2 * D - 2)) < noise] = 0
                yy = top + 1 + half * 2 * D
                img[yy:yy + g.shape[0], bar + 18:bar + 52] |= g
        res.append(r)
    return img, res


def test_same_sign_on_all_the_staves_is_read():
    img, res = _page([(600, 3, 4), (1000, 2, 4), (1400, 6, 8)])
    res[0].time_changes = [(620.0, (9, 4))]                        # misread on its own
    res[1].events = [(1030.0, Event(notes=[Note(pitch=Pitch("E", 4))]))]   # note "read" on a digit
    found = C.superposed_time_signatures(res, img, D)
    assert [t for _s, _x, t in found] == [(3, 4), (2, 4), (6, 8)]
    assert all([t for _x, t in r.time_changes] == [(3, 4), (2, 4), (6, 8)] for r in res)
    assert res[1].events == []


def test_notes_and_barlines_are_not_a_sign():
    img, res = _page([])
    assert C.superposed_time_signatures(res, img, D) == []
    assert all(len(r.barlines) == 4 and not r.time_changes for r in res)


def test_second_stroke_of_a_double_barline_is_left_out():
    img, res = _page([(600, 2, 4)])
    for r in res:
        t = int(r.staff.top(0))
        img[t:t + 4 * D, 609:613] = 1
    assert [t for _s, _x, t in C.superposed_time_signatures(res, img, D)] == [(2, 4)]


def test_piece_of_a_digit_is_not_a_multi_measure_rest():
    img, res = _page([(600, 3, 4)])
    block = Event(kind="rest", duration_type="whole", measure_rest=True)
    block._block, block.multi_rest = 2, 1
    rest = Event(kind="rest", duration_type="whole", measure_rest=True)
    res[1].events = [(630.0, block), (800.0, rest)]
    C.superposed_time_signatures(res, img, D)
    assert [e for _x, e in res[1].events] == [rest]


@pytest.mark.parametrize("top, bottom, read, got", [
    ({2: 0.52, 9: 0.38, 11: 0.35}, {4: 0.76, 2: 0.40}, [], (2, 4)),      # "2" of an unknown engraving, sure "4"
    ({9: 0.41, 11: 0.34, 2: 0.32}, {4: 0.79, 1: 0.42}, [], None),
    ({2: 0.52, 9: 0.38, 11: 0.35}, {4: 0.60, 2: 0.40}, [], None),
    ({4: 0.60, 1: 0.34}, {8: 0.61, 9: 0.55}, [], None),                   # naturals of a key signature
])
def test_choice(top, bottom, read, got):
    assert C._choose(top, bottom, read, 7) == got


# ---------------------------------------------------------------- kept by the reading
def _parts(printed=4, absent=20):
    """3/4 for one measure in a piece in 4/4 whose rhythms are misread (all last 4 quarters)."""
    out = []
    for k in range(printed + absent):
        ms = []
        for mi in range(6):
            m = Measure(time={0: (4, 4), 2: (3, 4), 3: (4, 4)}.get(mi) if k < printed else None)
            if k < printed:
                m.bbox = BBox(page=0, x=100 + 300 * mi, y=100 + 100 * k, w=300, h=40)
                m.events = [Event(duration_type="whole", notes=[Note(pitch=Pitch("C", 5))])]
            ms.append(m)
        out.append(Part(name=f"P{k}", measures=ms))
    return out


@pytest.mark.parametrize("seen", [True, False])
def test_change_of_one_measure(seen):
    page = PageImage(0, "s.pdf", quality_metrics={"native_dpi": 300})
    res = [StaffResult(Staff([_Line(100 + 100 * k + 10 * i) for i in range(5)], 100, 1900, 1.0, 0, k)) for k in range(4)]
    C.keep(page, res, [(0, 715.0, (3, 4)), (0, 1012.0, (4, 4))] if seen else [])
    parts = _parts()
    _share_time_signatures(parts, raw=True, pages=[page])
    sc = Score(kind="score", parts=parts, pages=[page])
    validate_time_changes(sc)
    got = {p.measures[2].time for p in parts}
    assert got == ({(3, 4)} if seen else {None})
    if seen:
        assert {p.measures[3].time for p in parts} == {(4, 4)}
    C.keep(page, res, [])
    assert page.quality_metrics == {"native_dpi": 300}


@pytest.mark.parametrize("before, read, got", [((2, 4), 1, None), ((2, 4), 4, (2, 2)), (None, 1, (2, 2))])
def test_first_measure_of_pages_read_again(before, read, got):
    """A time signature seen on one staff at the top of a page: only the very start of the score takes it."""
    parts = [Part(name=str(k), measures=[Measure(time=(2, 2) if k < read else None,
                                                 bbox=BBox(page=3, x=100, y=100 * k, w=300, h=40))]) for k in range(6)]
    _share_time_signatures(parts, raw=True, before=before)
    assert {p.measures[0].time for p in parts} == {got}
