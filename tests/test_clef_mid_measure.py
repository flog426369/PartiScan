"""Clef added on a selected note: placed just before it (change in the middle of the measure)."""
from partiscan.editing import Editor
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score, renumber


def _score():
    sc = Score(kind="part")
    p = Part(id="P1", name="Vc")
    for _ in range(2):
        m = Measure(time=(4, 4), key=0)
        for _ in range(4):
            m.events.append(Event(duration_type="quarter", notes=[Note(pitch=Pitch("E", 4))]))
        p.measures.append(m)
    sc.parts = [p]
    renumber(sc)
    return sc


def test_clef_before_selected_note():
    sc = _score()
    ed = Editor(sc)
    m0, m1 = sc.parts[0].measures
    ed.select(m0.events[2].element_ids()[0])
    assert ed.set_clef(Clef("F", 4))
    assert m0.clef is None and m0.events[2].clef == Clef("F", 4)
    # notes before the change unchanged; from the change on, same place on the staff (E4 → G2)
    assert (m0.events[1].notes[0].pitch.step, m0.events[1].notes[0].pitch.octave) == ("E", 4)
    assert (m0.events[2].notes[0].pitch.step, m0.events[2].notes[0].pitch.octave) == ("G", 2)
    assert (m1.events[0].notes[0].pitch.step, m1.events[0].notes[0].pitch.octave) == ("G", 2)
    assert sc.attributes_at(sc.parts[0], 1)[0] == Clef("F", 4)


def test_clef_on_first_note_goes_to_measure():
    sc = _score()
    ed = Editor(sc)
    m0 = sc.parts[0].measures[1]
    ed.select(m0.events[0].element_ids()[0])
    assert ed.set_clef(Clef("F", 4))
    assert m0.clef == Clef("F", 4) and m0.events[0].clef is None


def test_barline_type_on_selected_barline():
    sc = _score()
    ed = Editor(sc)
    m0, m1 = sc.parts[0].measures
    ed.select("bar:" + m0.id)
    assert ed.selected_barline() == (0, 0)
    assert ed.set_barline("light-light")
    assert m0.barline_right == "light-light"
    assert ed.set_barline("repeat-start")
    assert m1.repeat_start and not m0.repeat_start
