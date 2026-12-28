"""Limits of the systems when the first instrument has no staff on some of them (flute
absent from the first pages)."""
from partiscan.editing import Editor
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score
from partiscan.musicxml_export import staff_visibility
from partiscan.system_align import share_breaks


def _score():
    """Two pages: two systems of 2 measures on the first, one on the second. The flute is only on the
    second system, and carries a break nowhere else; the violin is everywhere."""
    def ms(on):
        out = []
        for i in range(6):
            sysno = i // 2
            m = Measure(number=str(i + 1), events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
            if sysno in on:
                m.bbox = BBox(page=sysno // 2, x=100 * (i % 2), y=100 + 200 * (sysno % 2), w=100, h=50)
                m.new_system = i % 2 == 0
            out.append(m)
        return out
    sc = Score(kind="score", parts=[Part(id="P1", name="Flute", measures=ms({1})),
                                    Part(id="P2", name="Violin", measures=ms({0, 1, 2}))])
    sc.pages = [PageImage(index=0, source="", source_page=0, image_file="", dpi=300, width=300, height=500),
                PageImage(index=1, source="", source_page=1, image_file="", dpi=300, width=300, height=500)]
    return sc


def test_systems_do_not_depend_on_the_first_part():
    sc = _score()
    ed = Editor(sc)
    assert ed.system_ranges() == [(0, 1), (2, 3), (4, 5)]
    assert ed.system_staves(4, 5) == [1]   # the staves of the next page are not mixed with those before
    assert staff_visibility(sc)[id(sc.parts[0])] == {0: False, 2: True, 4: False}


def test_breaks_given_to_every_part():
    sc = _score()
    assert share_breaks(sc) == 1   # (both have it on the second system)
    for p in sc.parts:
        assert [i for i, m in enumerate(p.measures) if i and m.new_system] == [2, 4]
        assert [i for i, m in enumerate(p.measures) if m.new_page] == [4]
    assert share_breaks(sc) == 0


def test_a_break_removed_by_hand_stays_removed():
    sc = _score()
    share_breaks(sc)
    ed = Editor(sc)
    assert ed.remove_system_break(4)
    assert share_breaks(sc) == 0
    assert ed.system_ranges() == [(0, 1), (2, 5)]


def test_parts_in_sequence_keep_their_own_breaks():
    sc = _score()
    sc.project_type = "parts"
    assert share_breaks(sc) == 0
    assert Editor(sc).system_ranges() == [(0, 1), (2, 5)]
