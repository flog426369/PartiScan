"""Page positions of the notes re-read by HOMR (boxes on the original)."""
from partiscan.model import BBox, Event, Measure, Note, Pitch
from partiscan.omr.homr_reader import _give_positions

D = 16  # interligne


def _ev(dur, diats, x=None, y_top=None, rest=False):
    e = Event(kind="rest" if rest else "note", duration_type=dur)
    if not rest:
        for k, dg in enumerate(diats):
            n = Note(pitch=Pitch.from_diatonic(dg))
            if x is not None:
                y = y_top + (max(diats) - dg) * D // 2
                n.bbox = BBox(0, x - D // 2, y - D // 2, D, D)
            e.notes.append(n)
    if x is not None:
        if rest:
            e.bbox = BBox(0, x - D // 2, y_top, D, 2 * D)
        else:
            ys = [n.bbox.y for n in e.notes]
            e.bbox = BBox(0, x - D // 2, min(ys), D, max(ys) - min(ys) + D)
    return e


def test_clef_shift_and_missed_note():
    m = Measure()
    m.bbox = BBox(0, 100, 1000, 400, 8 * D)
    # PartiScan: clef misread (everything a sixth too high), 1st eighth note missed
    old = [_ev("quarter", [30, 37], 200, 1040), _ev("quarter", [30, 37], 280, 1040),
           _ev("quarter", [30, 37], 360, 1040)]
    # HOMR: eighth note + three quarter notes (same staff position, other clef)
    new = [_ev("eighth", [25, 32]), _ev("quarter", [25, 32]), _ev("quarter", [25, 32]),
           _ev("quarter", [25, 32]), _ev("eighth", [25, 32])]
    _give_positions(m, old, new)
    xs = [e.bbox.x + e.bbox.w // 2 for e in new]
    assert xs[1:4] == [200, 280, 360]          # taken from PartiScan despite the clef
    for e in new:
        assert e.bbox.h < 6 * D                # no more box spanning the full height of the measure
    assert xs[4] > 360                          # final eighth note after the last quarter note


def test_rest_box_small():
    m = Measure()
    m.bbox = BBox(0, 100, 1000, 400, 8 * D)
    old = [_ev("half", [30], 200, 1040)]
    new = [_ev("quarter", [30]), _ev("quarter", [], rest=True), _ev("half", [30])]
    _give_positions(m, old, new)
    assert new[0].bbox.x + new[0].bbox.w // 2 == 200
    assert new[1].bbox.h <= 3 * D
