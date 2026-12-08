"""Full score + parts: reading a separate part corrects the full score."""
from partiscan.model import BBox, Event, Measure, Note, Part, Pitch, Score
from partiscan import parts_merge as PM


def ev(step, octv, dur="quarter", alter=0, rest=False):
    if rest:
        return Event(kind="rest", duration_type=dur)
    return Event(duration_type=dur, notes=[Note(pitch=Pitch(step, octv, alter))])


def meas(evs, page=0):
    for k, e in enumerate(evs):
        e.bbox = BBox(page, 10 * k, 0, 5, 5)
    m = Measure(events=evs)
    m.bbox = BBox(page, 0, 0, 10, 10)
    return m


def melody(k):
    steps = "CDEFGAB"
    return [ev(steps[(k + i) % 7], 5) for i in range(4)]


def _score(n=8):
    sc = Score(kind="score")
    sc.parts = [Part(name="Violon", number="1", instrument="Violon", measures=[meas(melody(k)) for k in range(n)]),
                Part(name="Alto", instrument="Alto", measures=[meas(melody(k + 3)) for k in range(n)])]
    sc.parts[0].measures[0].time = (4, 4)
    sc.parts[1].measures[0].time = (4, 4)
    return sc


def test_bad_measure_replaced_and_accidental():
    sc = _score()
    ref = Part(name="Violon I", instrument="Violon", measures=[meas(melody(k), page=5) for k in range(8)])
    # part: an F sharp in measure 5; full score: measure 3 wrong (a quarter note is missing)
    ref.measures[4].events[0].notes[0].pitch = Pitch("G", 5, 1)
    sc.parts[0].measures[4].events[0].notes[0].pitch = Pitch("G", 5, 0)
    del sc.parts[0].measures[2].events[1]
    rep = PM.merge(sc, [ref])
    assert rep.pairs and rep.pairs[0][1].startswith("Violon")
    assert len(sc.parts[0].measures[2].events) == 4 and rep.replaced == 1
    assert sc.parts[0].measures[4].events[0].notes[0].pitch.alter == 1
    assert rep.accidentals == 1
    # the boxes of the full score are kept (the original page shows the note)
    assert sc.parts[0].measures[2].events[0].bbox is not None


def test_chord_note_added_and_eligible():
    sc = _score()
    part = Part(name="Violon", instrument="Violon", measures=[meas(melody(k)) for k in range(8)])
    part.measures[1].events[0].notes.append(Note(pitch=Pitch("C", 4)))
    keep = sc.parts[0].measures[1]
    rep = PM.merge(sc, [part], quality_of=lambda p: "numérique", eligible=lambda m: m is not keep)
    assert len(sc.parts[0].measures[1].events[0].notes) == 1   # excluded measure: unchanged
    rep = PM.merge(sc, [part], quality_of=lambda p: "numérique")
    assert len(sc.parts[0].measures[1].events[0].notes) == 2 and rep.pitches == 1


def test_transposed_part():
    sc = _score()
    # part written a major second higher (B-flat instrument): recognised
    part = Part(name="Violon", instrument="Violon", measures=[])
    for k in range(8):
        evs = melody(k)
        for e in evs:
            p = e.notes[0].pitch
            q = PM._shift_pitch(p, (1, 2))
            e.notes[0].pitch = q
        part.measures.append(meas(evs))
    del sc.parts[0].measures[3].events[2]
    rep = PM.merge(sc, [part])
    assert rep.pairs[0][3] == (-1, -2)
    m = sc.parts[0].measures[3]
    assert [n.pitch.step for e in m.events for n in e.notes] == [s for s in "FGAB"]


def _pad(n):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    return m   # padding: no box (not read)


def test_part_in_two_pieces_does_not_empty_staff():
    """Violin part read as two page groups (name misread at the start of a movement): each
    chunk is padded with rests; these rests no longer empty the staff."""
    n = 16
    sc = _score(n)
    for k in (3, 10, 13):   # wrong measures in the full score (a quarter note is missing)
        del sc.parts[0].measures[k].events[1]
    a = Part(name="Violon I", instrument="Violon", measures=[meas(melody(k), page=5) for k in range(7)] + [_pad(0) for _ in range(9)])
    b = Part(name="n", instrument="Violon", measures=[meas(melody(k), page=6) for k in range(7, 16)] + [_pad(0) for _ in range(7)])
    PM.merge(sc, [a, b])
    for k in range(n):
        assert any(not e.is_rest for e in sc.parts[0].measures[k].events), k
    assert len(sc.parts[0].measures[10].events) == 4   # corrected by the 2nd chunk


def test_rest_measure_never_empties_notes():
    sc = _score()
    del sc.parts[0].measures[5].events[1]   # wrong measure in the full score
    ref = Part(name="Violon I", instrument="Violon", measures=[meas(melody(k), page=5) for k in range(8)])
    ref.measures[5] = meas([Event(kind="rest", duration_type="whole", measure_rest=True)], page=5)
    PM.merge(sc, [ref])
    assert any(not e.is_rest for e in sc.parts[0].measures[5].events)
