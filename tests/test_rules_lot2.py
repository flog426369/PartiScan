"""Batch 2 rules: range, slashed grace notes, dynamics under a rest, re-reading."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import calibration as C  # noqa: E402
from partiscan import conductor_rules as CR  # noqa: E402
from partiscan import score_checks as SC  # noqa: E402
from partiscan.model import Direction, Event, Measure, Note, Part, Pitch, Score  # noqa: E402


def _n(step, octave, dt="quarter", **kw):
    return Event(kind="note", duration_type=dt, notes=[Note(pitch=Pitch(step, octave, 0))], **kw)


def _pad():
    return [Measure(events=[_n("C", 5), _n("D", 5), _n("E", 5), _n("F", 5)]) for _ in range(3)]


def _flute(*measures, pad=True):
    ms = list(measures) + (_pad() if pad else [])
    sc = Score(parts=[Part(name="Flûte", instrument="Flûte", measures=ms)])
    for m in sc.parts[0].measures:
        m.time = None
    sc.parts[0].measures[0].time = (4, 4)
    return sc


def test_isolated_note_removed():
    # isolated note out of range (G3 on a flute): removed, a rest keeps the count
    sc = _flute(Measure(events=[_n("E", 5), _n("F", 5), _n("G", 3), _n("A", 5)]))
    assert CR.fix_out_of_range(sc) == 1
    e = sc.parts[0].measures[0].events[2]
    assert e.is_rest and e.duration_type == "quarter" and not e.notes
    assert sc._range_seen == 1


def test_isolated_note_octave_when_asked(monkeypatch):
    monkeypatch.setenv("PS_RANGEOCTAVE", "1")
    sc = _flute(Measure(events=[_n("E", 5), _n("F", 5), _n("G", 3), _n("A", 5)]))
    assert CR.fix_out_of_range(sc) == 1
    p = sc.parts[0].measures[0].events[2].notes[0].pitch
    assert (p.step, p.octave) == ("G", 5)


def test_lone_out_of_range_note_becomes_measure_rest():
    sc = _flute(Measure(events=[_n("C", 0, "eighth")]))
    CR.fix_out_of_range(sc)
    m = sc.parts[0].measures[0]
    assert len(m.events) == 1 and m.events[0].measure_rest


def test_whole_measure_shifted():
    sc = _flute(Measure(events=[_n("C", 3), _n("D", 3), _n("E", 3), _n("F", 3)]))
    CR.fix_out_of_range(sc)
    assert [e.notes[0].pitch.octave for e in sc.parts[0].measures[0].events] == [4, 4, 4, 4]


def test_chord_note_dropped():
    ev = Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch("C", 5, 0)), Note(pitch=Pitch("C", 2, 0))])
    sc = _flute(Measure(events=[ev]))
    CR.fix_out_of_range(sc)
    assert len(sc.parts[0].measures[0].events[0].notes) == 1
    assert not [s for s in SC.suspects(sc) if s.kind == "range"]


def test_unknown_instrument_untouched():
    sc = Score(parts=[Part(name="Portée 1", measures=[Measure(events=[_n("C", 1, "whole")])])])
    assert CR.fix_out_of_range(sc) == 0


def test_grace_durations():
    m = Measure(events=[_n("D", 5, "half", grace=True, grace_slash=True),
                        _n("E", 5, "64th", grace=True, grace_slash=True),
                        _n("F", 5, "16th", grace=True, grace_slash=True),
                        _n("G", 5, "half", grace=True, grace_slash=False),  # appoggiatura: unchanged
                        _n("C", 5, "whole")])
    sc = _flute(m)
    assert CR.fix_grace_durations(sc) == 2
    assert [e.duration_type for e in m.events] == ["eighth", "32nd", "16th", "half", "whole"]


def test_dynamic_under_rest_moves_to_next_note():
    r = Event(kind="rest", duration_type="half")
    a, b = _n("C", 5, "half"), _n("D", 5, "whole")
    m1, m2 = Measure(events=[r, a]), Measure(events=[b])
    m1.directions = [Direction(kind="dynamic", value="p", event_id=r.id)]
    r2 = Event(kind="rest", duration_type="whole", measure_rest=True)
    m3 = Measure(events=[r2])
    m3.directions = [Direction(kind="dynamic", value="f", event_id=r2.id)]
    sc = _flute(m1, m2, m3)
    assert CR.move_dynamics_off_rests(sc) == 2
    assert [(d.value, d.event_id) for d in m1.directions] == [("p", a.id)]
    assert m3.directions == []  # no note afterwards: dynamic removed


def test_page_reread_when_notes_out_of_range():
    calls = []

    def judge(pr):
        return (0, 10, 0 if pr == "relue" else 3)

    def reread(v):
        calls.append(v)
        return "relue"

    class _A:  # fake analysis: a "thin lines" variant
        pass
    old = C.analyse
    C.analyse = lambda pr: C.PageAnalysis(space=20, line_ratio=0.05, gap=8, density=1)
    try:
        best, msg, _ = C.calibrate("lue", reread, judge, is_pdf=False, dpi=300)
    finally:
        C.analyse = old
    assert best == "relue" and calls and "tessiture 3 → 0" in msg


def test_doubtful_instrument_left_alone():
    # "Flûte" written like a bass: the instrument is misidentified, nothing is touched
    ms = [Measure(events=[_n("C", 3), _n("D", 3), _n("E", 3), _n("F", 3)]) for _ in range(3)]
    ms.append(Measure(events=[_n("C", 5, "whole")]))
    sc = _flute(*ms, pad=False)
    assert CR.fix_out_of_range(sc) == 0
    assert sc.parts[0].measures[0].events[0].notes[0].pitch.octave == 3
    assert not [s for s in SC.suspects(sc) if s.kind == "range"]


def test_timpani_range_checked():
    sc = Score(parts=[Part(name="Timbales", instrument="Timbales",
                           measures=[Measure(events=[_n("A", 2), _n("E", 3), _n("A", 2), _n("G", 4)])])])
    assert CR.fix_out_of_range(sc) == 1
    assert sc.parts[0].measures[0].events[3].is_rest


def test_tremolo_pairs_and_lone_voice_rests():
    from partiscan.measure_rules import drop_lone_voice_rests, pair_tremolos
    evs = [_n(s_, 3, "half") for s_ in "CDCD"]
    for e in evs:
        e.tremolo = 3
    m = Measure(events=evs, time=(4, 4))
    r = Event(kind="rest", duration_type="half", voice=2)
    m2 = Measure(events=[_n("G", 4, "half"), r, _n("G", 4, "half")])
    sc = Score(parts=[Part(name="Violoncelle", instrument="Violoncelle", measures=[m, m2])])
    assert pair_tremolos(sc) == 2
    assert [e.tremolo_pair for e in m.events] == ["start", "stop", "start", "stop"]
    from partiscan.timing import check_measure
    assert check_measure(sc, 0, 0) == []
    assert drop_lone_voice_rests(sc) == 1 and check_measure(sc, 0, 1) == []
