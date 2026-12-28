"""Texts written twice at the same place in a digital PDF: read once."""
import copy

import pymupdf

from partiscan.model import BBox, Direction, Event, Measure, Part, Score
from partiscan.omr.lyrics import read_lyrics
from partiscan.omr.recognize import StaffResult
from partiscan.omr.staves import Staff
from partiscan.omr.text import TextSpan, page_text_spans
from partiscan.project import Project, drop_doubled_marks


def test_text_written_twice_at_the_same_place(tmp_path):
    doc = pymupdf.open()
    pg = doc.new_page()
    for x, y in ((100, 100), (100, 100), (100.3, 100), (160, 100), (100, 300)):
        pg.insert_text((x, y), "rit.", fontsize=11)
    path = str(tmp_path / "a.pdf")
    doc.save(path)
    doc.close()
    spans = page_text_spans(path, 0, 300)
    assert [s.text for s in spans] == ["rit."] * 3
    assert len({(round(s.x0), round(s.y0)) for s in spans}) == 3


def _score():
    a = Direction(kind="tempo", value="rit.", placement="above", bbox=BBox(0, 100, 50, 70, 56))
    twin = copy.deepcopy(a)
    twin.id = "d_twin"
    elsewhere = Direction(kind="tempo", value="rit.", placement="above", bbox=BBox(0, 400, 50, 70, 56))
    by_hand = [Direction(kind="tempo", value="rit.", placement="above") for _ in range(2)]
    return Score(parts=[Part(measures=[Measure(directions=[a, twin, elsewhere] + by_hand)])]), a


def test_doubled_marks_of_a_score():
    score, a = _score()
    assert drop_doubled_marks(score) == 1
    left = score.parts[0].measures[0].directions
    assert len(left) == 4 and left[0] is a
    assert drop_doubled_marks(score) == 0


def test_project_put_right_when_opened(tmp_path):
    pr = Project()
    pr.score, _a = _score()
    path = str(tmp_path / "a.psproj")
    pr.save(path)
    pr.close()
    pr = Project.open(path)
    try:
        assert len(pr.score.parts[0].measures[0].directions) == 4
    finally:
        pr.close()


def _under_two_notes(words):
    """Words written under the two notes of a staff, as a single text."""
    st = Staff.__new__(Staff)
    st.x0, st.x1, st.index = 0, 1000, 0
    st.top, st.bottom = (lambda _x: 100.0), (lambda _x: 180.0)
    notes = [Event(kind="note", bbox=BBox(0, x, 130, 25, 24)) for x in (200, 290)]
    r = StaffResult(staff=st)
    r.events = [(float(e.bbox.x), e) for e in notes]
    boxes = [(w, x, 220.0, x + 60.0, 260.0) for w, x in zip(words, (200.0, 290.0))]
    used = read_lyrics([TextSpan(" ".join(words), 200.0, 220.0, 350.0, 260.0, 40.0, True, False, boxes)], [r], 20.0)
    return used, [[ly.text for ly in e.lyrics] for e in notes]


def test_tempo_between_two_staves_is_not_lyrics():
    for words in (("a", "tempo"), ("poco", "rit.")):
        assert _under_two_notes(words) == (set(), [[], []])
    used, lyrics = _under_two_notes(("la", "nuit"))
    assert used and lyrics == [["la"], ["nuit"]]
