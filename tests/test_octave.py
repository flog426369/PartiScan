"""Octave transposition: the alteration is kept; shortcut of each model (Dorico: Ctrl+Alt+↑ ↓)."""
import json

from partiscan.editing import Editor
from partiscan.keymap import PRESETS, Keymap
from partiscan.model import Event, Measure, Note, Part, Pitch, Score, renumber


def test_octave_keeps_sharp():
    sc = Score(kind="part")
    p = Part(id="P1", name="Fl")
    m = Measure(time=(2, 4), key=0)
    m.events = [Event(duration_type="half", notes=[Note(pitch=Pitch("F", 4, 1))])]
    p.measures = [m]
    sc.parts = [p]
    renumber(sc)
    ed = Editor(sc)
    ed.select(m.events[0].notes[0].id)
    assert ed.move_pitch(7)
    assert (m.events[0].notes[0].pitch.octave, m.events[0].notes[0].pitch.alter) == (5, 1)
    assert ed.move_pitch(1)   # a step: the natural degree
    assert m.events[0].notes[0].pitch.step == "G" and m.events[0].notes[0].pitch.alter == 0


def test_octave_shortcuts():
    assert Keymap(None, "Dorico").action_for("ArrowUp", "ArrowUp", True, False, True) == "octave_up"
    assert Keymap(None, "MuseScore").action_for("ArrowDown", "ArrowDown", True, False, False) == "octave_down"
    for k in PRESETS:
        assert not Keymap(None, k).conflicts()
    # old settings: Ctrl+Alt+↑ was "staff above"
    old = json.dumps({"preset": "Dorico", "version": 7,
                      "mapping": dict(PRESETS["Dorico"], staff_up="Ctrl+Alt+Up", staff_down="Ctrl+Alt+Down")})
    assert Keymap.from_json(old).action_for("ArrowUp", "ArrowUp", True, False, True) == "octave_up"


def test_dorico_v8_settings_take_new_durations():
    """Version 9: saved Dorico shortcuts still equal to the old defaults (durations on the keypad shifted by one)
    take the Dorico ones; a shortcut changed by the user is kept."""
    from partiscan.keymap import _DORICO_V8
    mapping = dict(PRESETS["Dorico"], **_DORICO_V8, tenuto="Ctrl+Alt+E", lyrics="Ctrl+L")
    old = json.dumps({"preset": "Dorico", "version": 8, "mapping": mapping})
    k = Keymap.from_json(old)
    assert k.shortcut("dur_quarter") == "6" and k.shortcut("int_up3") == "Alt+3" and k.shortcut("sharp") == "="
    assert k.shortcut("lyrics") == "Ctrl+L"
    assert not k.conflicts()
    # other models are not touched
    ms = json.dumps({"preset": "MuseScore", "version": 8, "mapping": dict(PRESETS["MuseScore"])})
    assert Keymap.from_json(ms).shortcut("dur_quarter") == "Num+5"
