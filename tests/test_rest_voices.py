"""Rule: a wrong voice made only of rests is deleted."""
from partiscan.conductor_rules import drop_wrong_rest_voices
from partiscan.model import Event, Measure, Note, Part, Pitch, Score, renumber


def _measure(v2):
    m = Measure(time=(4, 4), key=0)
    for _ in range(4):
        m.events.append(Event(duration_type="quarter", notes=[Note(pitch=Pitch("C", 5))]))
    for kind, dt in v2:
        e = Event(duration_type=dt, voice=2, kind=kind)
        if kind == "note":
            e.notes = [Note(pitch=Pitch("C", 4))]
        m.events.append(e)
    return m


def _score(*measures):
    sc = Score(kind="part")
    p = Part(id="P1", name="Pno")
    p.measures = list(measures)
    sc.parts = [p]
    renumber(sc)
    return sc


def test_wrong_rest_voice_deleted():
    sc = _score(_measure([("rest", "quarter"), ("rest", "eighth")]))
    assert drop_wrong_rest_voices(sc) == 1
    assert sc.parts[0].measures[0].voices() == [1]


def test_correct_or_note_voice_kept():
    sc = _score(_measure([("rest", "half"), ("rest", "half")]), _measure([("rest", "quarter"), ("note", "eighth")]))
    assert drop_wrong_rest_voices(sc) == 0
    assert all(m.voices() == [1, 2] for m in sc.parts[0].measures)
