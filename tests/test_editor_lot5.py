"""Editor: tuplets grouped into beams, octave line deleted, cut."""
from partiscan.editing import Editor
from partiscan.model import Direction, Event, Measure, Note, Part, Pitch, Score, renumber


def _score(n=8, dur="eighth"):
    sc = Score(kind="part")
    p = Part(id="P1", name="Fl")
    m = Measure(time=(4, 4), key=0)
    for k in range(n):
        m.events.append(Event(duration_type=dur, notes=[Note(pitch=Pitch("C", 5))], beam_group="g1" if k < 4 else "g2"))
    p.measures.append(m)
    sc.parts = [p]
    renumber(sc)
    return sc


def test_triplet_from_selected_note_rebeams():
    sc = _score()
    ed = Editor(sc)
    evs = sc.parts[0].measures[0].events
    ed.select(evs[2].element_ids()[0])
    assert ed.toggle_tuplet(3, 2)
    assert [e.tuplet for e in evs[2:5]] == [(3, 2)] * 3
    assert evs[1].tuplet is None and evs[5].tuplet is None
    g = {e.beam_group for e in evs[2:5]}
    assert len(g) == 1 and None not in g and g.isdisjoint({"g1", "g2"})
    # old groups: the notes that stayed together keep their beam
    assert evs[0].beam_group == evs[1].beam_group == "g1"
    assert evs[5].beam_group == evs[6].beam_group == "g2"


def test_octave_line_removed_with_its_end_and_pitches_back():
    sc = _score(4, "quarter")
    m = sc.parts[0].measures[0]
    evs = m.events
    for e in evs[1:3]:
        e.notes[0].pitch.octave = 6   # transposed by the reading (8va)
    m.directions = [Direction(kind="octave", value="8va", placement="above", event_id=evs[1].id),
                    Direction(kind="octave", value="stop", placement="above", event_id=evs[2].id, after=True)]
    ed = Editor(sc)
    ed.select(m.directions[0].id)
    assert ed.delete()
    assert m.directions == []
    assert [e.notes[0].pitch.octave for e in evs] == [5, 5, 5, 5]
