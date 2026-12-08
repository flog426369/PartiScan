"""Tie from an altered note to the same note without accidental; transposition of the selection."""
from partiscan.editing import Editor
from partiscan.model import Event, Measure, Note, Part, Pitch, Score, renumber


def _score():
    sc = Score(kind="part")
    p = Part(id="P1", name="Fl")
    for _ in range(2):
        m = Measure(time=(4, 4), key=0)
        for _ in range(4):
            m.events.append(Event(duration_type="quarter", notes=[Note(pitch=Pitch("F", 4))]))
        p.measures.append(m)
    sc.parts = [p]
    renumber(sc)
    return sc


def test_tie_altered_to_natural_reading():
    sc = _score()
    ed = Editor(sc)
    m0, m1 = sc.parts[0].measures
    m0.events[3].notes[0].pitch.alter = 1          # F#4 then F4 (accidental not repeated)
    m0.events[3].notes[0].accidental = "sharp"
    ed.select(m0.events[3].element_ids()[0])
    assert ed.toggle_tie()
    assert m0.events[3].notes[0].tie_start and m1.events[0].notes[0].tie_stop
    assert m1.events[0].notes[0].pitch.alter == 1


def test_tie_refused_for_different_notes():
    sc = _score()
    ed = Editor(sc)
    m0 = sc.parts[0].measures[0]
    m0.events[1].notes[0].pitch.alter = -1         # Fb4 then F#4: two different notes
    m0.events[0].notes[0].pitch.alter = 1
    m0.events[0].notes[0].accidental = "sharp"
    m0.events[1].notes[0].accidental = "flat"
    ed.select(m0.events[0].element_ids()[0])
    ed.toggle_tie()
    assert not m0.events[0].notes[0].tie_start


def test_transpose_selected_note_only():
    sc = _score()
    ed = Editor(sc)
    m0 = sc.parts[0].measures[0]
    ed.select(m0.events[1].element_ids()[0])
    assert ed.transpose_selection(1, 2)             # major second up
    p = m0.events[1].notes[0].pitch
    assert (p.step, p.octave, p.alter) == ("G", 4, 0)
    assert m0.events[0].notes[0].pitch.step == "F" and m0.events[2].notes[0].pitch.step == "F"
