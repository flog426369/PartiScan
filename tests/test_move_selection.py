"""Moving a selection of several notes: in time (Alt+← →) and in pitch (Alt+↑ ↓)."""
from fractions import Fraction

import pytest

from partiscan.editing import Editor
from partiscan.model import Direction, Event, Measure, Note, Part, Pitch, Score, renumber

HALF = Fraction(1, 2)
LENGTHS = {"w": "whole", "h": "half", "q": "quarter", "e": "eighth"}


def _event(text, voice=1):
    """"qC4" quarter note, "eC4+E4" chord, "qr" rest."""
    if text[1:] == "r":
        return Event(kind="rest", duration_type=LENGTHS[text[0]], voice=voice)
    return Event(duration_type=LENGTHS[text[0]], voice=voice,
                 notes=[Note(pitch=Pitch(p[0], int(p[1]))) for p in text[1:].split("+")])


def _score(*parts):
    sc = Score(kind="score" if len(parts) > 1 else "part")
    for k, measures in enumerate(parts):
        p = Part(id=f"P{k + 1}", name=f"Part {k + 1}")
        p.measures = [Measure(events=[_event(t) for t in m.split()]) for m in measures]
        p.measures[0].time, p.measures[0].key = (4, 4), 0
        sc.parts.append(p)
    renumber(sc)
    return sc


def _text(sc, pi=0, voice=1):
    names = {v: k for k, v in LENGTHS.items()}
    return [" ".join(names[e.duration_type] + "." * e.dots + ("r" if e.is_rest else "+".join(
        f"{n.pitch.step}{n.pitch.octave}" for n in e.notes)) for e in m.voice_events(voice))
        for m in sc.parts[pi].measures]


def _pick(ed, *events):
    ids = [i for e in events for i in e.element_ids()]
    ed.select(ids[0])
    ed.selection, ed.extra = ids[-1], ids[:-1]


def test_all_selected_notes_move_and_come_back():
    sc = _score(["qC4 qD4 qE4 qr"])
    ed = Editor(sc)
    ev = list(sc.parts[0].measures[0].events)
    ed.select(ev[0].element_ids()[0])
    assert ed.extend_to(ev[2].element_ids()[0])
    assert ed.move_note(Fraction(1))
    assert _text(sc) == ["qr qC4 qD4 qE4"]
    assert ed.selected_ids() == [e.element_ids()[0] for e in ev[:3]]
    assert ed.move_note(Fraction(-1))
    assert _text(sc) == ["qC4 qD4 qE4 qr"]
    ed.undo()
    ed.undo()
    assert _text(sc) == ["qC4 qD4 qE4 qr"] and not ed.undo_stack


def test_nothing_moves_without_room():
    sc = _score(["qC4 qD4 qE4 qF4"])
    ed = Editor(sc)
    _pick(ed, *sc.parts[0].measures[0].events[1:])
    assert not ed.move_note(HALF)
    assert _text(sc) == ["qC4 qD4 qE4 qF4"] and not ed.undo_stack


def test_covered_note_is_shortened():
    sc = _score(["qC4 qD4 hE4"])
    ed = Editor(sc)
    _pick(ed, *sc.parts[0].measures[0].events[:2])
    assert ed.move_note(Fraction(1))
    assert _text(sc) == ["qr qC4 qD4 qE4"]


def test_several_staves_move_together_or_not_at_all():
    sc = _score(["qC4 qD4 hr"], ["qG4 qA4 hr"])
    ed = Editor(sc)
    _pick(ed, *sc.parts[0].measures[0].events[:2], *sc.parts[1].measures[0].events[:2])
    assert ed.move_note(Fraction(2))
    assert _text(sc) == ["hr qC4 qD4"] and _text(sc, 1) == ["hr qG4 qA4"]
    sc = _score(["qC4 hr qr"], ["hr hA4"])
    ed = Editor(sc)
    _pick(ed, sc.parts[0].measures[0].events[0], sc.parts[1].measures[0].events[1])
    assert not ed.move_note(Fraction(1))
    assert _text(sc) == ["qC4 hr qr"] and not ed.undo_stack


def test_from_one_measure_to_the_next():
    sc = _score(["hr qC4 qD4", "qE4 hr qr"])
    a, b = sc.parts[0].measures
    a.directions = [Direction(value="mf", event_id=a.events[2].id)]
    d4 = a.events[2]
    ed = Editor(sc)
    _pick(ed, a.events[1], a.events[2], b.events[0])
    assert ed.move_note(Fraction(1))
    assert _text(sc) == ["h.r qC4", "qD4 qE4 hr"]
    assert not a.directions and b.directions[0].event_id == d4.id   # the dynamic follows its note


def test_note_split_by_the_barline_stays_selected():
    sc = _score(["hr hC4", "qD4 hr qr"])
    a, b = sc.parts[0].measures
    ed = Editor(sc)
    _pick(ed, a.events[1], b.events[0])
    assert ed.move_note(Fraction(1))
    assert _text(sc) == ["h.r qC4", "qC4 qD4 hr"]
    first, second = a.events[-1].notes[0], b.events[0].notes[0]
    assert first.tie_start and second.tie_stop and not second.tie_start
    assert ed.move_note(Fraction(1))   # the two halves go on together
    assert _text(sc) == ["wr", "qC4 qC4 qD4 qr"] and a.events[0].measure_rest


def test_tie_with_a_note_left_behind_is_removed():
    sc = _score(["qC4 qD4 qD4 qr"])
    ev = list(sc.parts[0].measures[0].events)
    ev[1].notes[0].tie_start = ev[2].notes[0].tie_stop = True
    ed = Editor(sc)
    _pick(ed, ev[0], ev[2])
    assert ed.move_note(HALF)
    assert not ev[1].notes[0].tie_start and not ev[2].notes[0].tie_stop


def test_moved_eighths_are_beamed_and_other_voice_untouched():
    sc = _score(["eC4 eD4 eE4 eF4 hr"])
    m = sc.parts[0].measures[0]
    m.events += [_event("eC3", 2), _event("eD3", 2), _event("qr", 2), _event("hr", 2)]
    m.events[5].beam_group = m.events[6].beam_group = "b1"
    ed = Editor(sc)
    _pick(ed, *m.events[:4])
    assert ed.move_note(Fraction(1))
    assert _text(sc) == ["qr eC4 eD4 eE4 eF4 qr"] and _text(sc, 0, 2) == ["eC3 eD3 qr hr"]
    ev = m.voice_events(1)
    assert ev[1].beam_group and ev[1].beam_group == ev[2].beam_group
    assert [e.beam_group for e in m.voice_events(2)][:2] == ["b1", "b1"]


def test_tuplet_in_the_measure_refuses_the_move():
    sc = _score(["qC4 qD4 hr"])
    sc.parts[0].measures[0].events[1].tuplet = (3, 2)
    ed = Editor(sc)
    _pick(ed, *sc.parts[0].measures[0].events[:2])
    assert not ed.move_note(Fraction(1)) and not ed.undo_stack


def test_selected_measures_move_in_time_and_in_pitch():
    sc = _score(["qC4 qD4 hr", "wr"])
    ed = Editor(sc)
    ed.select_measures([(0, 0), (0, 1)])
    assert ed.move_note(Fraction(3))
    assert _text(sc) == ["h.r qC4", "qD4 h.r"]
    assert ed.selected_measures() == [(0, 0), (0, 1)]
    assert ed.apply(ed.move_pitch, 1)
    assert _text(sc) == ["h.r qD4", "qE4 h.r"]
    assert ed.selected_measures() == [(0, 0), (0, 1)] and len(ed.undo_stack) == 2


@pytest.mark.parametrize("op, arg, want", [("move_pitch", 1, "qD4+F4 qE4+G4 hr"), ("move_pitch", 7, "qC5+E5 qD5+F5 hr")])
def test_range_of_chords_moves_all_their_notes(op, arg, want):
    sc = _score(["qC4+E4 qD4+F4 hr"])
    ed = Editor(sc)
    a, b = sc.parts[0].measures[0].events[:2]
    ed.select(a.element_ids()[0])
    ed.extend_to(b.element_ids()[0])
    assert ed.apply(getattr(ed, op), arg)
    assert _text(sc) == [want] and len(ed.undo_stack) == 1


def test_one_note_of_a_chord_still_moves_alone():
    sc = _score(["qC4+E4 qD4 hr"])
    ed = Editor(sc)
    a, b = sc.parts[0].measures[0].events[:2]
    ed.select(a.notes[1].id)
    ed.toggle_in_selection(b.notes[0].id)
    ed.apply(ed.move_pitch, 1)
    assert _text(sc) == ["qC4+F4 qE4 hr"]


def test_chords_selected_get_one_dot_and_one_tie():
    sc = _score(["qC4+E4 qC4+E4 hr"])
    ed = Editor(sc)
    a, b = sc.parts[0].measures[0].events[:2]
    ed.select(a.element_ids()[0])
    ed.extend_to(b.element_ids()[0])
    ed.apply(ed.toggle_articulation, "staccato")
    assert a.staccato and b.staccato
    ed.apply(ed.toggle_tie)
    assert all(n.tie_start for n in a.notes) and not any(n.tie_start for n in b.notes)
    ed.apply(ed.toggle_dot, 1)
    assert a.dots == b.dots == 1


def test_chords_selected_change_voice_and_are_deleted_whole():
    sc = _score(["qC4+E4 qD4+F4 hr"])
    ed = Editor(sc)
    a, b = sc.parts[0].measures[0].events[:2]
    ed.select(a.element_ids()[0])
    ed.extend_to(b.element_ids()[0])
    ed.apply(ed.set_voice, 2)
    two = [e for e in _text(sc, 0, 2)[0].split() if not e.endswith("r")]
    assert two == ["qC4+E4", "qD4+F4"]
    ed.undo()
    a, b = ed.score.parts[0].measures[0].events[:2]
    ed.select(a.element_ids()[0])
    ed.extend_to(b.element_ids()[0])
    ed.apply(ed.delete)
    assert "C4" not in _text(ed.score)[0] and "F4" not in _text(ed.score)[0]


@pytest.fixture
def win(monkeypatch):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    w.project.score = w.editor.score = _score(["qC4+E4 qD4 hr"])
    monkeypatch.setattr(w, "mode", "edition", raising=False)
    monkeypatch.setattr(w, "grid_quarters", lambda: Fraction(1))
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


def test_keys_move_the_whole_selection(win):
    ed, sc = win.editor, win.project.score
    a, b = sc.parts[0].measures[0].events[:2]
    ed.select(a.element_ids()[0])
    ed.extend_to(b.element_ids()[0])
    assert win.handle_key("ArrowRight", "ArrowRight", False, False, True)
    assert _text(sc) == ["qr qC4+E4 qD4 qr"]
    assert win.handle_key("ArrowUp", "ArrowUp", False, False, True)
    assert _text(sc) == ["qr qD4+F4 qE4 qr"]
    ed.select_measures([(0, 0)])
    assert win.handle_key("ArrowDown", "ArrowDown", False, False, True)
    assert _text(sc) == ["qr qC4+E4 qD4 qr"] and ed.selected_measures() == [(0, 0)]
