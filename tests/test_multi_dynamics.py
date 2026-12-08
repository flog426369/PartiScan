"""Several dynamics selected (Ctrl+click, rectangle, filter): deleted or replaced together."""
from partiscan.editing import Editor
from partiscan.model import Direction, Event, Measure, Note, Part, Pitch, Score, renumber


def _score():
    sc = Score(kind="part")
    p = Part(id="P1", name="Fl")
    for v in ("p", "f"):
        m = Measure(time=(2, 4), key=0)
        for _ in range(2):
            m.events.append(Event(duration_type="quarter", notes=[Note(pitch=Pitch("A", 4))]))
        m.directions.append(Direction(kind="dynamic", value=v, placement="below", event_id=m.events[0].id))
        p.measures.append(m)
    p.measures[1].directions.append(Direction(kind="wedge", value="crescendo", event_id=p.measures[1].events[0].id))
    p.measures[1].directions.append(Direction(kind="wedge", value="stop", event_id=p.measures[1].events[1].id))
    sc.parts = [p]
    renumber(sc)
    return sc


def _dyn(sc):
    return [d for m in sc.parts[0].measures for d in m.directions if d.kind == "dynamic"]


def test_ctrl_click_then_replace_and_undo():
    sc = _score()
    ed = Editor(sc)
    a, b = _dyn(sc)
    ed.select(a.id)
    assert ed.toggle_direction(b.id) == 2
    assert {d.id for _, _, d in ed.selected_directions()} == {a.id, b.id}
    assert ed.set_dynamic("mf")
    assert [d.value for d in _dyn(sc)] == ["mf", "mf"]
    ed.undo()
    assert [d.value for d in _dyn(ed.score)] == ["p", "f"]


def test_toggle_off_and_delete():
    sc = _score()
    ed = Editor(sc)
    a, b = _dyn(sc)
    ed.select_directions([a.id, b.id])
    assert ed.toggle_direction(a.id) == 1          # Ctrl+click again: removed from the selection
    assert [d.id for _, _, d in ed.selected_directions()] == [b.id]
    ed.toggle_direction(a.id)
    assert ed.delete()
    assert not _dyn(sc)


def test_filter_selects_dynamics_and_hairpins():
    sc = _score()
    ed = Editor(sc)
    ed.select_measures([(0, 0), (0, 1)])
    assert len(ed.range_dynamic_ids()) == 3        # p, f, crescendo (its end is not counted)
    assert ed.filter_select("dynamics") == 3
    assert ed.delete()
    assert not [d for m in sc.parts[0].measures for d in m.directions]
