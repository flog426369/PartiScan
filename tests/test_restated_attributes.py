"""Export: a clef or key signature identical to the one in force is never written again."""
from partiscan.model import Clef, Event, Measure, Part, Score, renumber
from partiscan.musicxml_export import export_xml


def _rest():
    return [Event(kind="rest", duration_type="whole", measure_rest=True)]


def test_same_clef_and_key_not_rewritten():
    p = Part(id="P1", name="Fl")
    p.measures = [Measure(clef=Clef(), key=1, time=(4, 4), events=_rest()),
                  Measure(clef=Clef(), key=1, events=_rest()),            # restated: dropped
                  Measure(clef=Clef(sign="F", line=4), key=2, events=_rest()),  # real changes: kept
                  Measure(clef=Clef(sign="F", line=4), key=2, events=_rest())]  # restated: dropped
    sc = Score(parts=[p])
    renumber(sc)
    x = export_xml(sc)
    assert x.count("<clef>") == 2 and x.count("<key>") == 2
    assert p.measures[1].clef is not None   # the project itself is not changed
