"""Editor: swapping voices, filters (voices, grace notes, cues, measure repeats), two-step
shortcuts."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.editing import Editor  # noqa: E402
from partiscan.keymap import Keymap, split_steps  # noqa: E402
from partiscan.model import Event, Measure, Note, Part, Pitch, Score  # noqa: E402


def _n(step, dt="half", voice=1, **kw):
    return Event(kind="note", duration_type=dt, voice=voice, notes=[Note(pitch=Pitch(step, 4, 0))], **kw)


def _score():
    m1 = Measure(events=[_n("E"), _n("F"), _n("C", voice=2), _n("D", voice=2)])
    m2 = Measure(events=[_n("G", "quarter", grace=True, grace_slash=True), _n("A", "whole", cue=True)])
    m3 = Measure(events=[_n("A", "whole")])
    m3.repeat_bars = 1
    return Score(parts=[Part(name="Flûte", measures=[m1, m2, m3])])


def test_swap_two_voices():
    sc = _score()
    ed = Editor(sc)
    ed.select_measures([(0, 0)])
    before = [(e.notes[0].pitch.step, e.voice) for e in sc.parts[0].measures[0].events]
    assert ed.swap_voices()
    after = [(e.notes[0].pitch.step, e.voice) for e in sc.parts[0].measures[0].events]
    assert after == [(s, 3 - v) for s, v in before]
    ed.undo()
    assert [(e.notes[0].pitch.step, e.voice) for e in ed.score.parts[0].measures[0].events] == before


def test_swap_refused_without_two_voices():
    ed = Editor(_score())
    ed.select_measures([(0, 2)])
    assert not ed.swap_voices()


def test_filters_voice_grace_cue():
    sc = _score()
    ed = Editor(sc)
    ed.select_measures([(0, 0), (0, 1)])
    assert ed.filter_count("voice2") == 2
    assert ed.filter_count("grace") == 1
    assert ed.filter_count("cues") == 1
    assert ed.filter_select("voice2") == 2
    assert {ed.locate(i)[2].voice for i in ed.selected_ids()} == {2}
    ed.select_measures([(0, 0), (0, 1)])
    assert ed.filter_delete("voice2") == 2
    assert all(e.voice == 1 for e in sc.parts[0].measures[0].events)
    ed.select_measures([(0, 1)])
    ed.filter_delete("grace")
    assert not any(e.grace for e in sc.parts[0].measures[1].events)
    ed.select_measures([(0, 1)])
    ed.filter_delete("cues")
    assert sc.parts[0].measures[1].events[0].is_rest


def test_repeated_measures_select_and_convert():
    sc = _score()
    ed = Editor(sc)
    ed.select_measures([(0, 0), (0, 1), (0, 2)])
    assert ed.filter_count("mrepeat") == 1
    assert ed.filter_select("mrepeat") == 1
    assert ed.selected_measures() == [(0, 2)]
    assert ed.filter_delete("mrepeat") == 1
    m = sc.parts[0].measures[2]
    assert m.repeat_bars == 0 and m.events[0].measure_rest


def test_two_step_shortcuts():
    assert split_steps("Shift+R, 3") == ["Shift+R", "3"]
    assert split_steps(",") == [","] and split_steps("Ctrl+,, 3") == ["Ctrl+,", "3"]
    k = Keymap()
    k.mapping["tup3"] = "Shift+R, 3"
    k._index()
    r = k.resolve((), "R", "KeyR", False, True, False)
    assert r[0] == "prefix"
    assert k.resolve(r[1], "3", "Digit3", False, False, False) == ("action", "tup3")
    assert k.resolve(r[1], "4", "Digit4", False, False, False) is None
    assert k.shortcut("swap_voices") == "V"
    k.mapping["slur"] = "Shift+R"  # start of a two-step shortcut: conflict reported
    assert any("Shift+R" in c[0] for c in k.conflicts())
