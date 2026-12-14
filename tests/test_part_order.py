"""Order of the instruments changed in the instruments panel (drag): kept in the score, each
divisi staff following its section, undoable."""
from partiscan.editing import Editor
from partiscan.model import Event, Measure, Part, Score, StaffGroup


def _part(pid, name, number=""):
    p = Part(id=pid, name=name, number=number)
    p.measures = [Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])]
    return p


def test_reorder_parts_keeps_divisi_and_groups():
    sc = Score()
    fl, v1, v1b, vc = _part("P1", "Flûte"), _part("P2", "Violon", "1"), _part("P3", "Violon 1 div. 2"), \
        _part("P4", "Violoncelle")
    sc.parts = [fl, v1, v1b, vc]
    sc.staff_groups = [StaffGroup(first="P2", last="P4")]
    ed = Editor(sc)
    ed._snapshot("Instruments du système")
    assert ed.reorder_parts([vc, v1, fl])
    assert [p.id for p in sc.parts] == ["P4", "P2", "P3", "P1"]
    g = sc.staff_groups[0]
    assert [p.id for p in sc.parts].index(g.first) <= [p.id for p in sc.parts].index(g.last)
    assert not ed.reorder_parts([vc, v1, fl])        # same order: nothing changes
    ed.undo()
    assert [p.id for p in ed.score.parts] == ["P1", "P2", "P3", "P4"]


def test_reorder_keeps_the_systems():
    """A part without the system breaks moved to the top: the systems stay those of the original."""
    sc = Score()
    a, b = _part("P1", "Flûte"), _part("P2", "Triangle")
    for p in (a, b):
        p.measures = [Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                      for _ in range(4)]
    a.measures[2].new_system = True
    sc.parts = [a, b]
    ed = Editor(sc)
    before = ed.system_ranges()
    assert ed.reorder_parts([b, a])
    assert ed.system_ranges() == before == [(0, 1), (2, 3)]
