"""Two voices: common rest at the start, the second voice stops where the first one has a rest
(the voices then merge): it starts after the rest, and ends with a hidden rest."""
from partiscan.measure_rules import share_voice_rests
from partiscan.model import Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.musicxml_export import to_musicxml
from partiscan.timing import voice_quarters


def _q(voice, rest=False):
    if rest:
        return Event(kind="rest", duration_type="quarter", voice=voice)
    return Event(duration_type="quarter", voice=voice, notes=[Note(pitch=Pitch("A", 4))])


def test_common_rest_then_merge():
    sc = Score(kind="score")
    p = Part(id="P1", name="Ob")
    m = Measure(time=(6, 4), key=0)
    m.events = [_q(1, True), _q(1), _q(1), _q(1, True), _q(1), _q(1), _q(2), _q(2)]
    p.measures = [m]
    sc.parts = [p, Part(id="P2", name="Fl", measures=[Measure(time=(6, 4), key=0)])]
    renumber(sc)
    assert share_voice_rests(sc) > 0
    assert voice_quarters(m, 2) == 6
    v2 = m.voice_events(2)
    assert v2[0].is_rest and not v2[0].hidden          # common rest copied, printed
    assert v2[-1].is_rest and v2[-1].hidden             # end of the voice: hidden rest
    assert 'print-object="no"' in to_musicxml(sc)
