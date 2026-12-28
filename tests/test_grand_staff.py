"""Keyboard or harp: rhythm shared by the two staves (the hands alternate under one beam)."""
from fractions import Fraction

import numpy as np

from partiscan.model import BBox, Clef, Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.omr import homr_reader as H
from partiscan.omr.grand_staff import Seen, _measures, joined_staves, solve_measure, staff_pairs, two_lines
from partiscan.omr.homr.transformer.vocabulary import EncodedSymbol
from partiscan.timing import check_measure

R = {"upper": "G4", "lower": "C3"}


def _s(rhythm, position="upper", pitch=None):
    note = rhythm.startswith("note")
    return EncodedSymbol(rhythm, (pitch or R[position]) if note else "_", "_", "_", "_", position)


def _mark(rhythm):
    return EncodedSymbol(rhythm, ".", ".", ".", ".", ".")


def _syms(*measures, clefs=("clef_G2", "clef_F4")):
    """"U" "L" "UL": sixteenths on the upper staff, the lower one, both."""
    out = [_s(clefs[0]), _mark("chord"), _s(clefs[1], "lower")]
    for m in measures:
        for g in m.split():
            for k, c in enumerate(g):
                out += ([_mark("chord")] if k else []) + [_s("note_16", "upper" if c == "U" else "lower")]
        out.append(_mark("barline"))
    return out


def _starts(m, hidden=False):
    t, out = Fraction(0), []
    for e in m.events:
        if e.is_rest and e.hidden == hidden or not e.is_rest and not hidden:
            out.append(t)
        t += e.quarters()
    assert t == 2
    return out


Q = Fraction(1, 4)
ODD = [k * Q for k in (1, 3, 5, 7)]
EVEN = [k * Q for k in (0, 2, 4, 6)]


def test_hands_that_alternate():
    up, low, marks = two_lines(_syms("L U L U L U L U"), [Seen(Fraction(2), True, (4, 4))])
    assert marks == [2]
    assert _starts(up[0]) == ODD and _starts(up[0], hidden=True) == EVEN
    assert _starts(low[0]) == EVEN and _starts(low[0], hidden=True) == ODD
    assert up[0].clef == Clef("G", 2) and low[0].clef == Clef("F", 4)


def test_chords_that_almost_touch_are_separated():
    up, low, marks = two_lines(_syms("L UL UL UL U"), [Seen(Fraction(2), True, (4, 4))])
    assert marks == [2] and _starts(up[0]) == ODD and _starts(low[0]) == EVEN


def test_places_on_the_original_decide():
    places = ([110, 150, 190, 230], [90, 130, 170, 210])
    # one chord too many on the upper staff, and the wrong hand first
    up, low, marks = two_lines(_syms("UL UL UL UL U"), [Seen(Fraction(2), True, (4, 4), places, 16.0)])
    assert marks == [3] and _starts(up[0]) == ODD and _starts(low[0]) == EVEN


def test_nothing_is_hidden_without_a_common_beam():
    m, mark = solve_measure(_measures(_syms("L U L U L U L U"))[0], Seen(Fraction(2), False, (4, 4)))
    assert m is None and mark == 0


def test_line_that_passes_to_the_other_staff():
    """No common beam seen: the lower staff begins, the upper one goes on."""
    places = ([180, 210, 240, 270], [90, 120, 150, 165])
    up, low, marks = two_lines(_syms("L L L L U U U U"), [Seen(Fraction(2), False, (4, 4), places, 16.0)])
    assert marks == [3] and _starts(up[0]) == [k * Q for k in (4, 5, 6, 7)] and _starts(low[0]) == [0, Q, 2 * Q, 3 * Q]


def test_first_rest_goes_with_the_hand_that_begins():
    syms = [_s("clef_G2"), _mark("chord"), _s("clef_G2", "lower"), _s("rest_8"), _s("note_8", "lower"), _s("note_8"),
            _s("note_8"), _mark("barline")]
    up, low, marks = two_lines(syms, [Seen(Fraction(2), False, None, ([150, 180, 210], []), 16.0)])
    h = Fraction(1, 2)
    assert marks == [1] and _starts(up[0]) == [2 * h, 3 * h] and _starts(low[0]) == [0, h]
    assert [e.is_rest for e in low[0].events if not e.hidden] == [True, False]


def test_a_missing_chord_is_not_filled():
    m, mark = solve_measure(_measures(_syms("L U L U L U L"))[0], Seen(Fraction(2), True, (4, 4)))
    assert m is None and mark == 0


def test_other_chords_than_those_seen_on_each_staff():
    m, mark = solve_measure(_measures(_syms("UL UL UL UL U"))[0], Seen(Fraction(2), True, (4, 4)))
    assert m is None and mark == 0


def test_measure_left_aside_keeps_its_place():
    up, low, marks = two_lines(_syms("L U L", "L U L U L U L U"), [Seen(Fraction(2), True, (4, 4))] * 2)
    assert marks == [0, 2] and len(up) == len(low) == 2 and _starts(up[1]) == ODD


def _image(beam: bool, wave: bool = False):
    """Two staves (space of 16 pixels), barlines, and one stem from each staff to a common beam."""
    g = np.full((500, 700), 255, np.uint8)
    for top in (100, 300):
        for k in range(5):
            g[top + 16 * k:top + 16 * k + 2, 50:650] = 0
    g[100:366, 50:53] = g[100:366, 648:651] = 0
    if beam:
        g[232:240, 200:300] = 0
        g[130:236, 200:203] = 0
        g[236:340, 297:300] = 0
    if wave:
        for y in range(100, 366):
            x = 400 + int(round(5 * np.sin(y / 3.0)))
            g[y, x:x + 3] = 0
    return g


def test_beam_between_the_staves():
    up, low = BBox(0, 50, 68, 600, 128), BBox(0, 50, 268, 600, 128)
    assert joined_staves(_image(True), up, low)
    assert not joined_staves(_image(False), up, low)
    assert not joined_staves(_image(False, wave=True), up, low)     # arpeggio


def _score():
    def staff(y, idx):
        out = []
        for k in range(2):
            m = Measure(time=(2, 4) if k == 0 else None, staff_index=idx, bbox=BBox(0, 50 + 300 * k, y, 300, 128))
            m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch("G", 4))],
                              bbox=BBox(0, 100 - 25 * idx + 300 * k + 60 * j, y + 40, 16, 16)) for j in range(4)]
            out.append(m)
        out[0].clef = Clef("G", 2)
        return out
    sc = Score()
    sc.parts = [Part(id="P1", name="Piano", instrument="Piano", measures=staff(68, 0)),
                Part(id="P2", name="Piano portée 2", instrument="Piano", measures=staff(268, 1))]
    renumber(sc)
    return sc


def _lines(sc):
    return {(0, i): [(i, k, m.bbox) for k, m in enumerate(p.measures)] for i, p in enumerate(sc.parts)}


def test_staves_read_together():
    sc = _score()
    assert staff_pairs(sc, _lines(sc), lambda pg, si: 0) == [((0, 0), (0, 1))]
    assert staff_pairs(sc, _lines(sc), lambda pg, si: si) == []        # two systems
    for p, name in zip(sc.parts, ("Violon 1", "Violon 1 div. 2")):
        p.instrument, p.name = "Violin", name
    assert staff_pairs(sc, _lines(sc), lambda pg, si: 0) == []


class _Page:
    index = 0
    staves = []


class _Project:
    def __init__(self, score):
        self.score, self.pages = score, [_Page()]

    def load_page_gray(self, page):
        g = _image(True)
        return np.minimum(g, np.roll(g, 250, axis=1))


def test_whole_reading(monkeypatch):
    """Each staff alone gives four eighths, which fill the 2/4 measure but are wrong; the two staves together give the shared rhythm, and the clef of
    the upper staff that both readings see is taken."""
    sc = _score()
    alone = [_s("clef_F4")] + ([_s("note_8", pitch="B2")] * 4 + [_mark("barline")]) * 2
    monkeypatch.setattr(H, "available", lambda force=False: True)

    def predict(canvas):
        if canvas.two:
            return _syms("L U L U L U L U", "L UL UL UL U", clefs=("clef_F4", "clef_F4"))
        return list(alone)

    class _Canvas(np.ndarray):
        two = False

    def canvas(img):            # (the image of the two staves is the tall one)
        c = np.zeros((4, 4), np.uint8).view(_Canvas)
        c.two = img.shape[0] > 380
        return c
    monkeypatch.setattr(H, "_canvas", canvas)
    monkeypatch.setattr(H, "_predict", predict)
    pr = _Project(sc)
    _Page.staves = [type("S", (), {"system": 0, "lines": [100 + 200 * i, 164 + 200 * i], "x0": 50})() for i in (0, 1)]
    st = H.reread_bad_measures(pr, [0], everything=True)
    assert st["deux_portees"] == 4
    for i in (0, 1):
        for k in (0, 1):
            assert not check_measure(sc, i, k)
            assert _starts(sc.parts[i].measures[k]) == (EVEN if i else ODD)
    assert sc.parts[0].measures[0].clef == Clef("F", 4)


def test_chord_that_homr_puts_far_from_its_heads():
    def chord(*steps, x=0):
        return Event(duration_type="16th", bbox=BBox(0, x, 0, 10, 10),
                     notes=[Note(pitch=Pitch(p[0], int(p[1]))) for p in steps])
    old = [chord("B5", "D6", x=100), chord("G5", "B5", "B5", x=200), chord("G4", x=300)]
    new = [chord("D4", "F4"), chord("B3", "D4"), chord("A4")]
    assert H._heads_place(old, new) == 2
    assert [[f"{n.pitch.step}{n.pitch.octave}" for n in e.notes] for e in new] == [["B5", "D6"], ["G5", "B5"], ["A4"]]
    assert H._heads_place(old[:2], new) == 0        # not the same chords


def test_reading_that_leaves_the_clef_out_keeps_its_pitches():
    """HOMR gives the pitches of the bass clef without writing the clef itself: they are not moved again."""
    def line(step, octave, clef):
        m = Measure(clef=clef)
        m.events = [Event(duration_type="half", notes=[Note(pitch=Pitch(step, octave))])]
        return [m]
    sc = _score()
    ms = [(0, 0, sc.parts[0].measures[0].bbox)]
    alone = line("G", 3, Clef("F", 4))
    for two, wanted in ((line("G", 3, None), "G3"), (line("E", 5, Clef("G", 2)), "G3")):
        m = H._mixed_line(sc, ms, alone, {0: two})[0]
        assert [f"{n.pitch.step}{n.pitch.octave}" for n in m.events[0].notes] == [wanted]
