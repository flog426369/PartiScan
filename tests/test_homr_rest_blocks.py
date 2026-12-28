"""Line with a rest of several measures: the rest is one printed measure, expanded into N
measures by PartiScan, and HOMR often misreads its number. It must not make the two readings differ."""
from partiscan.model import BBox, Clef, Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.omr.homr_reader import _without_rest_blocks


def _rest(n):
    out = [Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)]) for _ in range(n)]
    if n > 1:
        out[0].multi_rest = n
    return out


def _notes(n):
    return [Measure(events=[Event(duration_type="whole", notes=[Note(pitch=Pitch("F", 4))])]) for _ in range(n)]


def _line(*groups):
    """Score of one line, and its measures as reread_bad_measures lists them (first of a rest left out)."""
    p = Part(id="P1", name="Cl.")
    p.measures = [m for g in groups for m in g]
    for i, m in enumerate(p.measures):
        m.bbox = BBox(page=0, x=100 * i, y=0, w=100, h=40)
    sc = Score(kind="part")
    sc.parts = [p]
    renumber(sc)
    return sc, [(0, i, m.bbox) for i, m in enumerate(p.measures) if not m.multi_rest]


def _indices(ms):
    return [mi for _, mi, _ in ms]


def test_rest_at_the_start_with_a_wrong_number():
    sc, ms = _line(_rest(2), _notes(8))
    hm = _rest(9) + _notes(8)
    hm[0].clef = Clef("G", 2)
    notes = hm[9:]
    ms2, hm2 = _without_rest_blocks(sc, ms, hm)
    assert _indices(ms2) == list(range(2, 10))
    assert hm2 == notes and hm2[0].clef == Clef("G", 2)


def test_rest_in_the_middle_and_two_in_a_row():
    sc, ms = _line(_notes(1), _rest(7), _notes(2))
    ms2, hm2 = _without_rest_blocks(sc, ms, _notes(1) + _rest(7) + _notes(2))
    assert _indices(ms2) == [0, 8, 9] and len(hm2) == 3
    sc, ms = _line(_rest(2), _rest(3), _notes(2))
    ms2, hm2 = _without_rest_blocks(sc, ms, _rest(2) + _rest(4) + _notes(2))
    assert _indices(ms2) == [5, 6] and len(hm2) == 2


def test_barline_missed_after_the_rest():
    sc, ms = _line(_rest(2), _notes(3))
    ms2, hm2 = _without_rest_blocks(sc, ms, _rest(3) + _notes(4))
    assert _indices(ms2) == [2, 3, 4] and len(hm2) == 4     # HOMR's cut can still be taken


def test_rest_not_found_by_homr():
    sc, ms = _line(_rest(2), _notes(3))
    assert _without_rest_blocks(sc, ms, _notes(5))[1] is None    # PartiScan's line is kept


def test_line_without_such_a_rest_unchanged():
    sc, ms = _line(_notes(2), _rest(1), _notes(1))
    hm = _notes(5)
    assert _without_rest_blocks(sc, ms, hm) == (ms, hm)


def test_time_signature_of_a_line_that_starts_with_a_rest():
    """6/8 read 3/8 in front of a rest of several measures: it is written on the first one of its measures."""
    from partiscan.omr.homr_reader import _take_homr_time

    def six_eight():
        return [Measure(events=[Event(duration_type="half", dots=1, notes=[Note(pitch=Pitch("F", 4))])]) for _ in range(5)]
    sc, ms = _line(_rest(4), six_eight())
    for m in sc.parts[0].measures[:4]:
        m.bbox = BBox(page=0, x=0, y=0, w=100, h=40)      # a single place on the page
    sc.parts[0].measures[0].time = (3, 8)
    hm = _rest(1) + six_eight()
    hm[0].time = (6, 8)
    assert _take_homr_time(sc, ms, hm) == 1
    assert sc.parts[0].measures[0].time == (6, 8) and sc.parts[0].measures[1].time is None
