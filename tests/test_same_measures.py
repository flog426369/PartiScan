"""The staves of a system always have the same measures: barline missed, or invented, on one staff only."""
from fractions import Fraction
from types import SimpleNamespace

import numpy as np

from partiscan import score_checks, system_align as SA
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score, StaffInfo, renumber
from partiscan.omr.shared_bars import two_staff_barlines

D = 20      # staff space
FULL = Fraction(4)


def _note(x, kind="quarter"):
    return Event(kind="note", duration_type=kind, bbox=BBox(0, x, 0, 10, 10))


def _rest():
    return Event(kind="rest", duration_type="whole", measure_rest=True)


def _line(bounds, quarters=4, staff=0):
    """Measures between the given abscissas, each with `quarters` quarter notes for 200 pixels."""
    out = []
    for a, b in zip(bounds, bounds[1:]):
        m = Measure(events=[_note(x) for x in range(a + 10, b, 200 // quarters)])
        m.bbox = BBox(0, a, 0, b - a, 8 * D)
        m.staff_index = staff
        out.append(m)
    return out


def _places(ms):
    return [(m.bbox.x, m.bbox.w, len(m.events)) for m in ms]


# ---------------------------------------------------------------- measures of a system
def test_barline_missing_on_one_hand():
    up, low = _line([0, 200, 400, 600, 800]), _line([0, 200, 600, 800])
    low[1].barline_right = "light-light"
    assert SA.same_measures([up, low], FULL) == 1
    assert _places(up) == _places(low) == [(0, 200, 4), (200, 200, 4), (400, 200, 4), (600, 200, 4)]
    assert [m.barline_right for m in low] == ["regular", "regular", "light-light", "regular"]


def test_barline_invented_on_one_hand():
    """A stem cut a correct measure in two halves: the rhythm of both staves says that the barline is not one."""
    up, low = _line([0, 200, 300, 400, 600]), _line([0, 200, 400, 600])
    assert SA.same_measures([up, low], FULL) == 1
    assert _places(up) == _places(low) == [(0, 200, 4), (200, 200, 4), (400, 200, 4)]


def test_one_missed_and_one_invented_barline():
    """Same number of measures on both staves, but not the same ones."""
    up, low = _line([0, 200, 300, 400, 800]), _line([0, 200, 400, 600, 800])
    assert SA.same_measures([up, low], FULL) == 2
    assert _places(up) == _places(low)
    assert len(up) == 4


def test_unknown_time_signature_keeps_the_barline():
    up, low = _line([0, 200, 400]), _line([0, 400])
    SA.same_measures([up, low])
    assert len(up) == len(low) == 2


def test_empty_measure_cut_gives_two_empty_measures():
    up, low = _line([0, 200, 400]), _line([0, 400])
    low[0].events = [_rest()]
    SA.same_measures([up, low], FULL)
    assert [[e.measure_rest for e in m.events] for m in low] == [[True], [True]]


def test_most_staves_decide():
    lists = [_line([0, 200, 400, 600]), _line([0, 200, 400, 600]), _line([0, 200, 600])]
    SA.same_measures(lists, FULL)
    assert [len(ms) for ms in lists] == [3, 3, 3]
    lists = [_line([0, 200, 400, 600]), _line([0, 200, 400, 600]), _line([0, 100, 200, 400, 600])]
    SA.same_measures(lists, FULL)
    assert [len(ms) for ms in lists] == [3, 3, 3]


def test_same_barlines_untouched():
    up, low = _line([0, 200, 400]), _line([4, 203, 398])
    before = _places(up), _places(low)
    assert SA.same_measures([up, low], FULL) == 0
    assert (_places(up), _places(low)) == before


def test_stroke_read_in_the_key_signature():
    """One staff starts with a sliver, before the place where the others have their first measure."""
    up, low = _line([60, 200, 400]), _line([20, 60, 200, 400])
    low[0].events = [_rest()]
    SA.same_measures([up, low], FULL)
    assert [len(m.events) for m in low] == [3, 4]     # (140 pixels, then 200)
    assert [m.bbox.x for m in low] == [20, 200]


def test_staves_of_separate_parts_untouched():
    up, low = _line([0, 200, 400, 600, 800]), _line([0, 130, 310, 520, 800])
    assert SA.same_measures([up, low], FULL) == 0


def test_long_rest_on_one_staff_only():
    """A number above a rest makes one staff count several measures; the other one has notes there."""
    up, low = _line([0, 200, 400]), _line([0, 200, 400])
    frame = up[0].bbox
    up[0:1] = [Measure(events=[_rest()], bbox=frame) for _ in range(3)]
    up[0].multi_rest = up[0].events[0].multi_rest = 3
    SA.same_measures([up, low], FULL)
    assert len(up) == len(low) == 2
    assert up[0].multi_rest == 0


# ---------------------------------------------------------------- score already read
def _score(up, low, kind="part"):
    page = PageImage(index=0, source="x.pdf")
    page.staves = [StaffInfo(lines=[0] * 5, x0=0, x1=10, system=0) for _ in range(2)]
    sc = Score(kind=kind)
    sc.staves_per_system = 2 if kind == "part" else 0
    sc.pages = [page]
    for m in low:
        m.staff_index = 1
    sc.parts = [Part(name="Right hand", measures=up), Part(name="Left hand", measures=low)]
    for p in sc.parts:
        p.measures[0].time = (4, 4)
    renumber(sc)
    return sc


def test_shift_reported_then_repaired():
    for kind in ("part", "score"):
        pad = Measure()
        pad.barline_right = "light-heavy"      # final barline given to the measure that completed the line
        sc = _score(_line([0, 200, 400, 600, 800]), _line([0, 200, 600, 800]) + [pad], kind)
        assert SA.shifted_columns(sc) == [1, 2, 3]
        found = score_checks.system_shift(sc)
        assert [i.measure_index for i in found] == [1]
        assert SA.realign(sc) == 3
        assert SA.shifted_columns(sc) == [] and score_checks.system_shift(sc) == []
        assert _places(sc.parts[0].measures) == _places(sc.parts[1].measures)


def test_aligned_score_not_reported():
    sc = _score(_line([0, 200, 400, 600]), _line([40, 203, 398, 600]))   # (first measure: clef and key of each staff)
    assert SA.shifted_columns(sc) == []
    assert SA.realign(sc) == 0


# ---------------------------------------------------------------- image
def _page(bars_up, bars_low, joined=True, strokes=()):
    """Two staves (tops 100 and 300, four spaces of 20): barlines drawn at the given places, joined or not."""
    ink = np.zeros((500, 1000), np.uint8)
    for x in bars_up:
        ink[100:181, x - 1:x + 2] = 1
    for x in bars_low:
        ink[300:381, x - 1:x + 2] = 1
    if joined:
        for x in set(bars_up) & set(bars_low):
            ink[180:301, x - 1:x + 2] = 1
    for x, y0, y1 in strokes:
        ink[y0:y1, x - 1:x + 2] = 1
    return ink


def _staff(top, bars, events=()):
    st = SimpleNamespace(space=float(D), system=0, x0=10, x1=990, n_lines=5, top=lambda x: top,
                         bottom=lambda x: top + 4 * D)
    return SimpleNamespace(staff=st, barlines=[(float(x), "regular") for x in bars], header_end=60.0,
                           events=list(events))


def _bars(r):
    return [x for x, _ in r.barlines]


def test_barline_seen_on_the_image_is_added():
    phantom = (402.0, _note(395))      # its "stem" is the barline
    up, low = _staff(100, [200, 400, 600]), _staff(300, [200, 600], [phantom])
    assert two_staff_barlines([up, low], _page([200, 400, 600], [200, 400, 600])) == 1
    assert _bars(low) == [200, 400, 600] and low.events == []


def test_stem_taken_for_a_barline_is_removed():
    up, low = _staff(100, [200, 400, 600]), _staff(300, [200, 600])
    assert two_staff_barlines([up, low], _page([200, 600], [200, 600], strokes=[(400, 100, 181)])) == 1
    assert _bars(up) == [200, 600]


def test_two_stems_at_the_same_place_are_not_a_barline():
    """Joined staves: nothing between the staves, no barline, even with a stem as high as the staff on each of them."""
    up, low = _staff(100, [200, 400, 600]), _staff(300, [200, 600])
    ink = _page([200, 600], [200, 600], strokes=[(400, 100, 181), (400, 300, 381)])
    two_staff_barlines([up, low], ink)
    assert _bars(low) == [200, 600]


def test_staves_not_joined():
    up, low = _staff(100, [200, 400, 600]), _staff(300, [200, 600])
    two_staff_barlines([up, low], _page([200, 400, 600], [200, 400, 600], joined=False))
    assert _bars(low) == [200, 400, 600]
