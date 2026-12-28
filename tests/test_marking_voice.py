"""Marking attached to a note of the 2nd voice but numbered voice 1: written with the voice of its note,
otherwise Verovio puts the two voices in a single layer (2nd voice drawn after the 1st)."""
import re

import pytest

from partiscan.model import Direction, Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.musicxml_export import to_musicxml


def _ev(dtype, step=None, octave=5, voice=1):
    return Event(kind="note" if step else "rest", duration_type=dtype, voice=voice,
                 notes=[Note(pitch=Pitch(step, octave))] if step else [])


def _score(marking_voice, target, after=False, kind="dynamic", value="f"):
    low = [_ev("quarter", "C", voice=2), _ev("quarter", voice=2), _ev("half", voice=2)]
    high = [_ev("half", "A"), _ev("half", "E")]
    m = Measure(events=[low[0], high[0], low[1], low[2], high[1]], time=(4, 4))
    m.directions = [Direction(kind=kind, value=value, voice=marking_voice, after=after,
                              event_id=(low if target == 2 else high)[0].id)]
    p = Part(id="P1", name="Ob.")
    p.measures = [m]
    sc = Score()
    sc.parts = [p]
    renumber(sc)
    return sc


@pytest.mark.parametrize("marking_voice,target", [(1, 2), (2, 1), (2, 2), (1, 1)])
@pytest.mark.parametrize("after", [False, True])
def test_two_voices_stay_in_two_layers(marking_voice, target, after):
    verovio = pytest.importorskip("verovio")
    sc = _score(marking_voice, target, after)
    xml = to_musicxml(sc)
    d = re.search(r"<direction.*?</direction>", xml, re.S).group(0)
    assert f"<voice>{target}</voice>" in d
    tk = verovio.toolkit()
    assert tk.loadData(xml)
    layers = re.findall(r"<layer\b.*?</layer>", tk.getMEI(), re.S)
    assert [len(re.findall(r"<(?:note|rest)\b", x)) for x in layers] == [2, 3]
    assert sc.parts[0].measures[0].directions[0].voice == marking_voice   # the score is not modified
