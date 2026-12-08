from partiscan.model import Direction, Event, Measure, Note, Part, Pitch, Score, respell_measure
from partiscan import score_checks as SC


def N(step, octave, acc=None, t="quarter", v=1):
    return Event(kind="note", duration_type=t, voice=v, notes=[Note(pitch=Pitch(step, octave), accidental=acc)])


def R(t="quarter"):
    return Event(kind="rest", duration_type=t)


def conductor(*parts):
    sc = Score(kind="score")
    sc.parts = list(parts)
    for p in sc.parts:
        for mi in range(len(p.measures)):
            respell_measure(sc, p, mi)
    return sc


def test_accidentals_majority_transposing():
    fl = Part(id="P1", name="Flûte", measures=[Measure(events=[N("F", 5, "sharp"), R(), R(), R()])])
    cl = Part(id="P2", name="Clarinette", transpose_chromatic=-2, transpose_diatonic=-1,
              measures=[Measure(key=2, events=[N("G", 5, "sharp"), R(), R(), R()])])  # sonne fa♯
    vn = Part(id="P3", name="Violon", measures=[Measure(events=[N("F", 4), R(), R(), R()])])  # fa naturel
    sc = conductor(fl, cl, vn)
    assert SC.unify_accidentals(sc) == 1
    assert vn.measures[0].events[0].notes[0].pitch.alter == 1


def test_enharmonic_is_not_conflict():
    fl = Part(id="P1", name="Flûte", measures=[Measure(events=[N("F", 5, "sharp"), R(), R(), R()])])
    vn = Part(id="P2", name="Violon", measures=[Measure(events=[N("G", 4, "flat"), R(), R(), R()])])
    sc = conductor(fl, vn)
    assert SC.unify_accidentals(sc) == 0
    assert not SC.accidental_conflicts(sc)


def test_tie_reported_not_fixed():
    fl = Part(id="P1", name="Flûte", measures=[Measure(events=[N("F", 5, "sharp"), R(), R(), R()])])
    vn = Part(id="P2", name="Violon", measures=[Measure(events=[N("F", 4), R(), R(), R()])])
    sc = conductor(fl, vn)
    assert SC.unify_accidentals(sc) == 0
    assert len(SC.accidental_conflicts(sc)) == 2


def test_repeated_accidental():
    p = Part(id="P1", name="Flûte", measures=[Measure(events=[N("F", 5, "sharp"), N("F", 5, "sharp"), R("half")])])
    sc = Score(); sc.parts = [p]
    assert [i.kind for i in SC.repeated_accidentals(sc)] == ["repeated_accidental"]


def test_whole_chord():
    p = Part(id="P1", name="Cor", measures=[Measure(events=[N("C", 5, t="whole"), N("E", 5, t="whole")])])
    sc = Score(); sc.parts = [p]
    assert SC.merge_whole_chords(sc) == 1
    assert len(p.measures[0].events) == 1 and len(p.measures[0].events[0].notes) == 2


def test_dynamics_shared_except_entry():
    def part(pid, prev_plays):
        m0 = Measure(events=[N("C", 5, t="whole")] if prev_plays else [Event(kind="rest", duration_type="whole",
                                                                              measure_rest=True)])
        m1 = Measure(events=[N("C", 5), N("D", 5), N("E", 5), N("F", 5)])
        return Part(id=pid, name="Flûte", measures=[m0, m1])
    a, b = part("P1", True), part("P2", True)
    a.measures[1].directions.append(Direction(kind="dynamic", value="f", event_id=a.measures[1].events[0].id))
    sc = conductor(a, b)
    assert SC.share_dynamics(sc) == 1
    c, d = part("P1", True), part("P2", False)
    c.measures[1].directions.append(Direction(kind="dynamic", value="f", event_id=c.measures[1].events[0].id))
    sc = conductor(c, d)
    assert SC.share_dynamics(sc) == 0
