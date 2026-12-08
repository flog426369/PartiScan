"""Consistency rules of a full score (clefs, range, unison)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.conductor_rules import apply_unison, drop_out_of_range, fix_clefs  # noqa: E402
from partiscan.model import Clef, Direction, Event, Measure, Note, Part, Pitch, Score  # noqa: E402


def _score(name, clef, notes):
    m = Measure(number="1", clef=clef, key=0, time=(4, 4))
    for p in notes:
        m.events.append(Event(kind="note", duration_type="quarter", notes=[Note(pitch=p)]))
    part = Part(name=name, instrument=name, measures=[m])
    return Score(parts=[part], kind="score")


def test_clef_fixed_for_flute():
    sc = _score("Flûte", Clef("C", 3), [Pitch("C", 4)] * 4)  # middle C on the 3rd line (alto clef)
    assert fix_clefs(sc) == 1
    m = sc.parts[0].measures[0]
    assert (m.clef.sign, m.clef.line) == ("G", 2)
    assert m.events[0].notes[0].pitch.step == "B" and m.events[0].notes[0].pitch.octave == 4


def test_alto_keeps_c_clef():
    sc = _score("Alto", Clef("C", 3), [Pitch("C", 4)] * 4)
    assert fix_clefs(sc) == 0


def test_out_of_range_chord_note_dropped():
    sc = _score("Flûte", Clef("G", 2), [Pitch("C", 5)] * 4)
    sc.parts[0].measures[0].events[0].notes.append(Note(pitch=Pitch("C", 2)))
    assert drop_out_of_range(sc) == 1
    assert len(sc.parts[0].measures[0].events[0].notes) == 1


def test_unison_merges_doubled_voice():
    sc = _score("Flûte", Clef("G", 2), [Pitch("C", 5)] * 4)
    m = sc.parts[0].measures[0]
    m.directions.append(Direction(kind="text", value="a 2"))
    for i in range(4):
        e = Event(kind="note", duration_type="quarter", notes=[Note(pitch=Pitch("C", 5))], voice=2)
        m.events.append(e)
    assert apply_unison(sc) == 4
    assert all(e.voice == 1 for e in m.events) and len(m.events) == 4


def _mm(spec, voice2=()):
    """spec: [(x, type, rest?)]; voice2 likewise for the 2nd voice."""
    from partiscan.model import BBox
    m = Measure(number="1", clef=Clef("G", 2), key=0, time=(4, 4))
    m.bbox = BBox(0, 0, 0, 400, 40)
    for v, sp in ((1, spec), (2, voice2)):
        for x, t, r in sp:
            e = Event(kind="rest" if r else "note", duration_type=t, voice=v,
                      notes=[] if r else [Note(pitch=Pitch("C", 5))])
            e.bbox = BBox(0, x - 4, 0, 8, 8)
            m.events.append(e)
    return m


def _two(mbad, mref, name_bad="Clarinette", name_ref="Hautbois"):
    pa = Part(name=name_ref, instrument=name_ref, measures=[mref])
    pb = Part(name=name_bad, instrument=name_bad, measures=[mbad])
    return Score(parts=[pa, pb], kind="score")


def test_borrow_drops_stray_whole():
    from partiscan.conductor_rules import borrow_rhythms
    ref = _mm([(100, "whole", False)])
    bad = _mm([(100, "whole", False), (360, "whole", False)])
    sc = _two(bad, ref)
    assert borrow_rhythms(sc) == 1 and len(bad.events) == 1


def test_borrow_drops_stray_voice2_rest():
    from partiscan.conductor_rules import borrow_rhythms
    eighths = [(60, "eighth", True)] + [(100 + 30 * i, "eighth", False) for i in range(7)]
    ref = _mm(eighths)
    bad = _mm(eighths, voice2=[(340, "eighth", True)])
    sc = _two(bad, ref)
    assert borrow_rhythms(sc) == 1
    assert len(bad.events) == 8 and all(e.voice == 1 for e in bad.events)


def test_slur_and_wedge_over_empty_measure_dropped():
    from partiscan.conductor_rules import drop_empty_spanners
    ms = []
    for k in range(3):
        m = Measure(number=str(k + 1), clef=Clef("G", 2), key=0, time=(4, 4))
        if k == 1:
            m.events.append(Event(kind="rest", duration_type="whole", measure_rest=True))
        else:
            m.events.append(Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch("C", 5))]))
        ms.append(m)
    a, b = ms[0].events[0], ms[2].events[0]
    a.slur_start, b.slur_stop = 1, 1
    ms[0].directions.append(Direction(kind="wedge", value="crescendo", event_id=a.id))
    ms[2].directions.append(Direction(kind="wedge", value="stop", event_id=b.id))
    sc = Score(parts=[Part(name="Flûte", instrument="Flûte", measures=ms)], kind="part")
    assert drop_empty_spanners(sc) == 2
    assert a.slur_start == 0 and b.slur_stop == 0 and not ms[0].directions and not ms[2].directions


def test_common_beams_majority():
    from partiscan.conductor_rules import common_beams
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score

    def meas(groups, first=False):
        m = Measure(number="1", clef=Clef(), key=0, time=(2, 4)) if first else Measure(number="1")
        for g in groups:  # 4 eighth notes, beamed by letter
            m.events.append(Event(kind="note", duration_type="eighth", beam_group=g,
                                  notes=[Note(pitch=Pitch("C", 5))]))
        return m
    s = Score(title="t")
    a = Part(id="P1", name="Flûte")
    a.measures = [meas("aabb", True), meas("ccdd"), meas("eeee")]
    b = Part(id="P2", name="Hautbois")
    b.measures = [meas("aabb", True), meas("cccc"), meas("ddee")]
    s.parts = [a, b]
    assert common_beams(s) == 2
    for p in s.parts:
        for m in p.measures:
            g = [e.beam_group for e in m.events]
            assert g[0] == g[1] != g[2] == g[3]
