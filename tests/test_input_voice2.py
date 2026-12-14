"""Insert mode: notes entered in voice 2, under the selected note of voice 1 (Shift+V)."""
from fractions import Fraction

from partiscan.editing import Editor
from partiscan.model import Event, Measure, Note, Part, Pitch, Score, renumber


def _score():
    sc = Score(kind="part")
    p = Part(id="P1", name="Fl")
    m = Measure(time=(4, 4), key=0)
    for st in "CDEF":
        m.events.append(Event(duration_type="quarter", notes=[Note(pitch=Pitch(st, 5))]))
    p.measures.append(m)
    sc.parts = [p]
    renumber(sc)
    return sc


def _voice(m, v):
    return [(x.kind, x.duration_type, x.notes[0].pitch.step if x.notes else None) for x in m.voice_events(v)]


def test_voice2_under_selected_note_then_following():
    sc = _score()
    ed = Editor(sc)
    m = sc.parts[0].measures[0]
    ed.select(m.events[2].notes[0].id)           # E, third beat
    assert ed.insert_note_after("A", dtype="quarter", voice=2)
    assert _voice(m, 2) == [("rest", "half", None), ("note", "quarter", "A")]
    # the next note follows in voice 2
    assert ed.insert_note_after("B", dtype="quarter", voice=2)
    assert _voice(m, 2)[-1] == ("note", "quarter", "B")
    assert sum((x.quarters() for x in m.voice_events(2)), Fraction(0)) == 4
    assert _voice(m, 1) == [("note", "quarter", s) for s in "CDEF"]


def test_voice2_takes_the_place_of_a_rest():
    sc = _score()
    ed = Editor(sc)
    m = sc.parts[0].measures[0]
    m.events.append(Event(kind="rest", duration_type="whole", voice=2))
    ed.select(m.events[1].notes[0].id)           # D, second beat
    assert ed.insert_note_after("G", dtype="quarter", voice=2)
    v2 = m.voice_events(2)
    assert sum((x.quarters() for x in v2), Fraction(0)) == 4
    t = Fraction(0)
    for x in v2:
        if x.notes:
            assert t == 1 and x.notes[0].pitch.step == "G"
        t += x.quarters()


def test_voice1_unchanged_without_voice():
    sc = _score()
    ed = Editor(sc)
    m = sc.parts[0].measures[0]
    ed.select(m.events[0].notes[0].id)
    assert ed.insert_note_after("G", dtype="quarter")
    assert [x.voice for x in m.events] == [1] * 5
