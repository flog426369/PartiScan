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


# ---------------------------------------------------- conflicts of accidentals accepted by the user
def _two_conflicts():
    """F♯ / F on the first beat, C♯ / C on the third, between the first and the last part."""
    fl = Part(id="P1", name="Flûte", measures=[Measure(events=[N("F", 5, "sharp"), R(), N("C", 5, "sharp"), R()])])
    ob = Part(id="P2", name="Hautbois", measures=[Measure(events=[N("A", 4), R(), N("E", 4), R()])])
    vn = Part(id="P3", name="Violon", measures=[Measure(events=[N("F", 4), R(), N("C", 4), R()])])
    return conductor(fl, ob, vn)


def _left(sc):
    return [i for i, _ in (SC.split_accepted(sc, x) for x in SC.accidental_conflicts(sc)) if i is not None]


def _first(p):
    return p.measures[0].events[0].notes[0]


def test_conflict_names_the_notes_of_all_its_parts():
    sc = _two_conflicts()
    a, b = SC.accidental_conflicts(sc)
    assert (a.part_index, b.part_index) == (0, 2) and len(a.conflicts) == 2
    assert [c.key for c in a.conflicts] == [c.key for c in b.conflicts]
    assert (0, _first(sc.parts[0]).id) in a.conflicts[0].notes and (2, _first(sc.parts[2]).id) in a.conflicts[0].notes


def test_accepted_conflict_leaves_all_its_parts_and_only_it():
    sc = _two_conflicts()
    first, second = SC.accidental_conflicts(sc)[0].conflicts
    SC.accept_conflicts(sc, [first])
    left = _left(sc)
    assert [i.part_index for i in left] == [0, 2] and all(i.conflicts == [second] and len(i.ids) == 1 for i in left)
    SC.accept_conflicts(sc, [second])
    assert not _left(sc)
    back = Score.from_dict(sc.to_dict())            # kept in the project file
    assert not _left(back)
    SC.check_conflicts_again(sc, [first, second])
    assert len(_left(sc)) == 2 and not sc.accidentals_ok


def test_accepted_conflict_checked_again_when_a_note_changes():
    sc = _two_conflicts()
    SC.accept_conflicts(sc, SC.accidental_conflicts(sc)[0].conflicts)
    _first(sc.parts[2]).accidental = "flat"
    respell_measure(sc, sc.parts[2], 0)
    assert len(_left(sc)) == 2 and all(len(i.conflicts) == 1 for i in _left(sc))


def test_measure_declared_correct_by_an_earlier_version():
    from partiscan.page_state import declare_ok
    sc = _two_conflicts()
    declare_ok(sc, sc.parts[0].measures[0], ["accidentals", "range"])
    assert not _left(sc)                            # the other part is not in error either
    SC.check_conflicts_again(sc, SC.accidental_conflicts(sc)[1].conflicts)
    assert len(_left(sc)) == 2 and sc.measures_ok[sc.parts[0].measures[0].id][1] == ["range"]


def test_rule_leaves_the_accepted_notes():
    """Two parts with the sign against two without: accepted, no longer harmonised by the rule."""
    def score():
        ms = [N("F", 5, "sharp"), N("F", 5, "sharp"), N("F", 4), N("F", 4)]
        return conductor(*[Part(id=f"P{k}", name="Violon", measures=[Measure(events=[e, R(), R("half")])])
                           for k, e in enumerate(ms)])
    assert SC.unify_accidentals(score())
    sc = score()
    SC.accept_conflicts(sc, SC.accidental_conflicts(sc)[0].conflicts)
    assert SC.unify_accidentals(sc) == 0


def test_undo_of_an_accepted_conflict():
    from partiscan.editing import Editor
    sc = _two_conflicts()
    ed = Editor(sc)
    ed._snapshot("x", cells=[(0, 0), (2, 0)])
    SC.accept_conflicts(sc, SC.accidental_conflicts(sc)[0].conflicts)
    ed.undo()
    assert not ed.score.accidentals_ok and len(_left(ed.score)) == 2
    ed.redo()
    assert not _left(ed.score)
