"""Systems: parts kept aligned on the systems (guard), systems set by hand."""
from partiscan import system_align as SA
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score, StaffInfo, renumber


def _read(page, staff, n_events=1):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    m.events = [Event(kind="note", duration_type="whole") for _ in range(n_events)] or m.events
    m.bbox = BBox(page=page, x=0, y=0, w=10, h=10)
    m.staff_index = staff
    return m


def _pad():
    return Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])


def _score():
    """Page 0: system 0 = staves 0 (S), 1 (B); system 1 = staves 2 (S), 3 (A), 4 (B).
    Alto absent from system 0 (2 empty measures there)."""
    page = PageImage(index=0, source="x.pdf")
    page.staves = [StaffInfo(lines=[0] * 5, x0=0, x1=10, system=s) for s in (0, 0, 1, 1, 1)]
    sc = Score(kind="score")
    sc.pages = [page]
    s = Part(name="Soprano", measures=[_read(0, 0), _read(0, 0), _read(0, 2), _read(0, 2)])
    a = Part(name="Alto", measures=[_pad(), _pad(), _read(0, 3), _read(0, 3)])
    b = Part(name="Bass", measures=[_read(0, 1), _read(0, 1), _read(0, 4), _read(0, 4)])
    sc.parts = [s, a, b]
    renumber(sc)
    return sc


def test_aligned_score_untouched():
    sc = _score()
    assert SA.misaligned_columns(sc) == []
    assert SA.realign(sc) == 0


def test_system_recut_in_present_parts_only():
    """System 0 re-cut from 2 to 1 measure in the soprano and the bass only (HOMR): the alto kept
    its 2 empty measures, its music was shifted by one measure."""
    sc = _score()
    for p in (sc.parts[0], sc.parts[2]):
        del p.measures[1]
    assert SA.misaligned_columns(sc)
    assert SA.realign(sc) > 0
    assert SA.misaligned_columns(sc) == []
    assert [len(p.measures) for p in sc.parts] == [3, 3, 3]
    alto = sc.parts[1].measures
    assert alto[0].bbox is None and alto[1].staff_index == 3 and alto[2].staff_index == 3


def test_extra_padding_in_one_part():
    """A part with one empty measure too many inside a system is put back in place."""
    sc = _score()
    sc.parts[2].measures.insert(2, _pad())   # bass: 3 measures before system 1
    sc.parts[0].measures.append(_pad())
    sc.parts[1].measures.append(_pad())
    assert SA.misaligned_columns(sc)
    SA.realign(sc)
    assert SA.misaligned_columns(sc) == []
    assert sc.parts[2].measures[2].staff_index == 4


def test_hand_entered_measure_kept():
    """A measure without a place on the page but with notes (entered by hand) is not dropped."""
    sc = _score()
    for p in (sc.parts[0], sc.parts[2]):
        del p.measures[1]
    sc.parts[1].measures[0].events = [Event(kind="note", duration_type="whole")]
    SA.realign(sc)
    assert any(e.kind == "note" for m in sc.parts[1].measures for e in m.events if m.bbox is None)


def test_parts_project_not_concerned():
    sc = _score()
    sc.project_type = "parts"
    for p in (sc.parts[0], sc.parts[2]):
        del p.measures[1]
    assert SA.misaligned_columns(sc) == []


class _Staff:
    def __init__(self, y):
        self.x0, self.x1, self.y = 0, 100, y

    def top(self, _x):
        return self.y

    def bottom(self, _x):
        return self.y + 40


def test_manual_grouping():
    from partiscan.omr.staves import manual_grouping
    staves = [_Staff(y) for y in (100, 200, 300, 500, 600, 800)]
    got = manual_grouping(staves, [[50, 350], [450, 650]])
    assert got is not None
    kept, systems = got
    assert len(kept) == 5 and systems == [[0, 1, 2], [3, 4]]   # the last staff, outside: not read
    assert manual_grouping(staves, [[1000, 1200]]) is None
    assert manual_grouping(staves, []) is None
