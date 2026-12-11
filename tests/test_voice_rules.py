from fractions import Fraction
from types import SimpleNamespace

from partiscan.instrument_rules import strip_objects
from partiscan.model import Event, Measure, Note, Part, Pitch
from partiscan.omr.engine import _dict_clef


def _ev(t, pair):
    return Event(duration_type=t, notes=[Note(pitch=Pitch("C", 4))], tremolo=3, tremolo_pair=pair)


def test_voice_tremolo_pair_becomes_beamed_eighths():
    # beam of six eighths read as three two-note tremolos (half notes) in 6/8
    evs = [_ev("half", "start"), _ev("half", "stop"), _ev("half", "start"),
           _ev("eighth", "stop"), _ev("eighth", "start"), _ev("half", "stop")]
    part = Part(name="Contralto", measures=[Measure(events=evs)])
    strip_objects(part, {"lyrics", "slurs"}, voice=True, expected=lambda i: Fraction(3))
    assert all(e.tremolo == 0 and not e.tremolo_pair for e in evs)
    assert [e.duration_type for e in evs] == ["eighth"] * 6
    assert len({e.beam_group for e in evs}) == 1


def test_instrument_keeps_tremolo_pair():
    evs = [_ev("half", "start"), _ev("half", "stop")]
    part = Part(name="Violin", measures=[Measure(events=evs)])
    strip_objects(part, {"slurs"}, voice=False)
    assert evs[0].tremolo_pair == "start"


def test_keyboard_lower_staff_bass_clef():
    assert _dict_clef(SimpleNamespace(instrument="Organ", name="Organ portée 2")) == "F"
    assert _dict_clef(SimpleNamespace(instrument="Organ", name="Organ")) == "G"
