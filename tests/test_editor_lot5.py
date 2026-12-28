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


def _mixed(*types, time=(4, 4)):
    """Measure of notes; "r:" in front of a value: a rest."""
    sc = _score(0)
    m = sc.parts[0].measures[0]
    m.time = time
    for t in types:
        rest = t.startswith("r:")
        m.events.append(Event(kind="rest" if rest else "note", duration_type=t.removeprefix("r:"),
                              notes=[] if rest else [Note(pitch=Pitch("C", 5))]))
    ed = Editor(sc)
    ed.select(m.events[0].element_ids()[0])
    return sc, m, ed


def _show(m):
    return " ".join(("r:" if e.is_rest else "") + e.duration_type + ("*" if e.tuplet else "") for e in m.events)


def _total(m):
    return sum(e.quarters() for e in m.events)


def test_tuplet_counts_the_value_of_the_selected_note():
    from partiscan.musicxml_export import _tuplet_marks
    # eighth followed by 16ths: a triplet of eighths, not of 16ths
    sc, m, ed = _mixed("eighth", "16th", "16th", "eighth", "quarter")
    assert ed.toggle_tuplet(3, 2)
    assert _show(m) == "eighth* 16th* 16th* eighth* quarter"
    marks = _tuplet_marks(m.events)
    assert [marks.get(e.id) for e in m.events] == ["start", None, None, "stop", None]
    # same command again: the whole tuplet is removed
    assert ed.toggle_tuplet(3, 2)
    assert "*" not in _show(m)
    # a note that is too long stays out; rests complete the tuplet
    sc, m, ed = _mixed("eighth", "eighth", "half")
    ed.toggle_tuplet(3, 2)
    assert _show(m) == "eighth* eighth* r:eighth* half"


def test_tuplet_on_rests_keeps_the_length_of_the_measure():
    sc, m, ed = _mixed("eighth", "r:eighth", "r:quarter", "r:half")
    ed.toggle_tuplet(3, 2)
    assert _total(m) == 4
    assert _show(m).startswith("eighth* r:eighth* r:eighth* r:")
    # it never goes over the barline
    sc, m, ed = _mixed("eighth")
    m2 = Measure(events=[Event(duration_type="eighth", notes=[Note(pitch=Pitch("D", 5))])])
    sc.parts[0].measures.append(m2)
    ed.toggle_tuplet(3, 2)
    assert _show(m) == "eighth* r:eighth* r:eighth*" and _show(m2) == "eighth"


def test_notes_entered_in_a_tuplet_replace_its_rests():
    sc, m, ed = _mixed("eighth", "r:eighth", "r:quarter", "r:half")
    ed.toggle_tuplet(3, 2)
    assert ed.insert_note_after("D", dtype="16th") and ed.insert_note_after("E", dtype="16th")
    assert ed.insert_note_after("F", dtype="eighth")
    assert _show(m).startswith("eighth* 16th* 16th* eighth* r:")
    assert _total(m) == 4


def test_custom_tuplet_with_a_base_note():
    from partiscan.model import Score as S
    from partiscan.musicxml_export import _tuplet_marks, export_xml
    sc, m, ed = _mixed("quarter", "eighth", "half")
    assert ed.toggle_tuplet(3, 2, "eighth")
    assert _show(m) == "quarter* eighth* half"
    assert "<normal-type>eighth</normal-type>" in export_xml(sc)
    assert S.from_dict(sc.to_dict()).parts[0].measures[0].events[0].tuplet_base == "eighth"
    # eighths first, counted in quarters: a single group
    sc, m, ed = _mixed("eighth", "eighth", "quarter", "quarter", "quarter")
    ed.toggle_tuplet(3, 2, "quarter")
    marks = _tuplet_marks(m.events)
    assert [marks.get(e.id) for e in m.events] == ["start", None, None, "stop", None]
    # another value on the selected tuplet: filled again from its first note
    ed.select_tuplet([e.element_ids()[0] for e in m.events[:4]])
    assert ed.set_tuplet_ratio(3, 2, "eighth") and len(ed.selected_tuplet()) == 3
    assert _show(m) == "eighth* eighth* r:eighth* quarter quarter quarter"
    # value too small for the selected note: the note is shortened, the measure keeps its length
    sc, m, ed = _mixed("quarter", "half", "quarter")
    ed.toggle_tuplet(3, 2, "16th")
    assert _show(m) == "16th* r:16th* r:16th* r:eighth half quarter" and _total(m) == 4
    # notes chosen one by one: the value is deduced
    sc, m, ed = _mixed("quarter", "eighth", "half")
    ed.extend(1)
    assert ed.set_tuplet_ratio(3, 2) and m.events[0].tuplet_base == "eighth"


def test_tuplet_dialog_values():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.tuplet_dialog import TupletDialog
    dlg = TupletDialog(None, 5, 4, "16th")
    assert dlg.values() == (5, 4, "16th")
    dlg.base.setCurrentIndex(dlg.base.findData("quarter"))
    assert dlg.values() == (5, 4, "quarter")
    del app
