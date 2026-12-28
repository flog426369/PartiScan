"""Full score rebuilt from parts: a part that does not play the last movement ends where this movement starts."""
from partiscan.model import BBox, Direction, Event, Measure, Note, PageImage, Part, Pitch, Score, StaffInfo
from partiscan.parts_align import align, is_align_pad


def _part(pid, page, n1, n2=0):
    """n1 played measures, then a last movement of n2 measures (indented system, new time and key, tempo)."""
    p = Part(id=pid, name=pid)
    for i in range(n1 + n2):
        m = Measure(events=[Event(duration_type="whole", notes=[Note(pitch=Pitch("C", 5))])])
        m.bbox = BBox(page=page, x=100 * i, y=0, w=100, h=40)
        m.staff_index = 0 if i < n1 else 1
        if i == n1:
            m.new_system, m.time, m.key = True, (4, 4), 2
            m.directions = [Direction(kind="tempo", value="Andante")]
        p.measures.append(m)
    p.measures[0].time, p.measures[0].key = (6, 8), -3
    return p


def _score(*lengths):
    sc = Score(kind="part")
    sc.parts = [_part(f"P{k}", k, *n) for k, n in enumerate(lengths)]
    sc.pages = [PageImage(index=k, source="", source_page=0, image_file="", staff_space=20.0,
                          staves=[StaffInfo(lines=[0, 20, 40, 60, 80], x0=x, x1=2000, system=s, part_index=0)
                                  for s, x in enumerate((50, 200, 50, 50))]) for k in range(len(lengths))]
    return sc


def _pads(p):
    return [i for i, m in enumerate(p.measures) if is_align_pad(m)]


def test_parts_without_the_last_movement_are_not_spread():
    sc = _score((40, 30), (40, 30), (40,), (40,))
    align(sc, sc.parts, [len(p.measures) for p in sc.parts])
    assert all(not _pads(p) for p in sc.parts)


def test_missing_measure_is_added_inside_the_movement_only():
    sc = _score((40, 30), (40, 30), (39,), (41,), (40,))
    align(sc, sc.parts, [len(p.measures) for p in sc.parts])
    assert len(_pads(sc.parts[2])) == 1 and len(sc.parts[2].measures) == 40
    assert not _pads(sc.parts[4])
    assert all(m.bbox is not None for m in sc.parts[3].measures[:41])      # one too many: the others are not moved


def test_parts_that_go_on_keep_the_former_alignment():
    sc = _score((40, 30), (40, 30), (68,), (69,))
    align(sc, sc.parts, [len(p.measures) for p in sc.parts])
    assert [len(p.measures) for p in sc.parts] == [70] * 4
