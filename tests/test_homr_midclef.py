"""HOMR line whose start clef is realigned on PartiScan's: the notes after a change of clef in the
middle of a measure keep the pitches HOMR computed with that clef (cello)."""
from partiscan.model import BBox, Clef, Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.omr.homr_reader import _match_line_clef


def _ev(step=None, octave=4, clef=None, rest=False):
    e = Event(kind="rest" if rest else "note", duration_type="eighth",
              notes=[] if rest else [Note(pitch=Pitch(step, octave))])
    e.clef = clef
    return e


def test_mid_measure_clef_after_realigned_line_clef():
    sc = Score(kind="score")
    p = Part(id="P1", name="Cello", instrument="Cello")
    p.measures = [Measure(clef=Clef("F", 4), time=(3, 4)) for _ in range(3)]
    for k, m in enumerate(p.measures):
        m.bbox = BBox(page=0, x=100 * k, y=0, w=100, h=40)
    sc.parts = [p]
    renumber(sc)
    for m in p.measures[1:]:
        m.clef = None
    # PartiScan: bass clef in force (it missed the tenor clef of the line); HOMR: tenor clef, then bass clef
    # in the middle of the 3rd measure
    h0 = Measure(clef=Clef("C", 4))
    h0.events = [_ev("G", 4)]
    h1 = Measure()
    h1.events = [_ev(rest=True)]
    h2 = Measure()
    h2.events = [_ev(rest=True), _ev("G", 3, clef=Clef("F", 4)), _ev("A", 3), _ev("G", 3)]
    ms = [(0, k, m.bbox) for k, m in enumerate(p.measures[1:], 1)]
    _match_line_clef(sc, ms, [h0, h1, h2])
    assert [(n.pitch.step, n.pitch.octave) for e in h2.events for n in e.notes] == [("G", 3), ("A", 3), ("G", 3)]
    assert h2.events[1].clef == Clef("F", 4)
    # before the bass clef: written place kept under PartiScan's clef (tenor G4 → bass C4)
    assert (h0.events[0].notes[0].pitch.step, h0.events[0].notes[0].pitch.octave) == ("C", 4)


def _line(instrument):
    sc = Score(kind="score")
    p = Part(id="P1", name=instrument, instrument=instrument)
    p.measures = [Measure(time=(2, 4)) for _ in range(4)]
    p.measures[0].clef = Clef("F", 4) if instrument == "Cello" else Clef("G", 2)
    for k, m in enumerate(p.measures):
        m.bbox = BBox(page=0, x=100 * k, y=0, w=100, h=40)
    sc.parts = [p]
    renumber(sc)
    return sc, [(0, k, m.bbox) for k, m in enumerate(p.measures)]


def _heights(m):
    return [f"{n.pitch.step}{n.pitch.octave}" for e in m.events for n in e.notes]


def test_keyboard_staff_that_changes_clef_in_the_line():
    """Each staff of a keyboard goes from one clef to the other: the changes HOMR sees, and PartiScan missed, stay."""
    sc, ms = _line("Piano")
    hm = [Measure(clef=Clef("G", 2)), Measure(clef=Clef("F", 4)), Measure(), Measure()]
    hm[0].events = [_ev("D", 5)]
    hm[1].events = [_ev("G", 2)]
    hm[2].events = [_ev("A", 2), _ev("D", 5, clef=Clef("G", 2))]
    hm[3].events = [_ev("F", 5)]
    _match_line_clef(sc, ms, hm)
    assert [_heights(m) for m in hm] == [["D5"], ["G2"], ["A2", "D5"], ["F5"]]
    assert hm[1].clef == Clef("F", 4) and hm[2].events[1].clef == Clef("G", 2)


def test_other_instruments_keep_the_clef_partiscan_reads():
    sc, ms = _line("Cello")
    hm = [Measure(clef=Clef("F", 4)), Measure(clef=Clef("G", 2)), Measure(), Measure()]
    hm[1].events = [_ev("E", 4)]
    _match_line_clef(sc, ms, hm)
    assert hm[1].clef is None and _heights(hm[1]) == ["G2"]
