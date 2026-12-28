"""Triplets printed without their number (omr.silent_tuplets), symbols of HOMR 1.0.0 and pale scans."""
from fractions import Fraction

import numpy as np
import pytest

from partiscan.model import Event, Measure, Note, Part, Pitch, Score
from partiscan.omr import homr_reader as H
from partiscan.omr import silent_tuplets as T
from partiscan.omr.homr.transformer.staff2score import for_partiscan
from partiscan.omr.homr.transformer.vocabulary import EncodedSymbol


def _measure(text: str) -> Measure:
    """ "e e e q r" : eighths (e), quarters (q), 16ths (s), halves (h); "r" in front: rest."""
    kinds = {"e": "eighth", "q": "quarter", "s": "16th", "h": "half"}
    m = Measure()
    for w in text.split():
        rest = w.startswith("r")
        m.events.append(Event(kind="rest" if rest else "note", duration_type=kinds[w[-1]],
                              notes=[] if rest else [Note(pitch=Pitch("C", 0, 5))]))
    return m


def _marks(m) -> str:
    return "".join("3" if e.tuplet == (3, 2) else "." for e in m.events)


@pytest.mark.parametrize("text, time, marks", [
    ("e e e e e e e e e e e e", (4, 4), "3" * 12),
    ("h e e e q", (4, 4), ".333."),
    ("q q q h", (4, 4), "333."),
    ("rq e re re", (2, 4), ".333"),
    ("e e e e", (2, 4), "...."),              # right already
    ("e e e e e", (2, 4), "....."),           # no way of filling the measure
    ("e e e e re rh", (4, 4), "......"),      # hands on two ways or none: left as it is
    ("q q q q q", (4, 4), "....."),
])
def test_marks(text, time, marks):
    m = _measure(text)
    n = T.mark(m, Fraction(time[0] * 4, time[1]), time)
    assert _marks(m) == marks and n == marks.count("3") // 3


def test_compound_time_left_alone():
    m = _measure("e e e e e e e e e")
    assert T.mark(m, Fraction(3), (6, 8)) == 0 and "3" not in _marks(m)
    assert not T.compound((3, 4)) and not T.compound((4, 4)) and T.compound((9, 8))


def test_several_voices_left_alone():
    m = _measure("e e e e e e e e e e e e")
    m.events[-1].voice = 2
    assert T.mark(m, Fraction(4), (4, 4)) == 0


def _symbols(text: str) -> list:
    """ "note_8:beamStart note_8:beamStop rest_4 | ..." """
    out = []
    for w in text.split():
        r, _, beam = w.partition(":")
        out.append(EncodedSymbol("barline" if r == "|" else r, slur=beam or "_"))
    return for_partiscan(out)


def test_beams_decide_between_two_ways():
    # a quarter rest, a triplet, an eighth and its rest: the triplet could also be made of the last three signs
    m = _measure("rq e e e e re")
    assert len(T._ways(m.events, Fraction(3))) == 2
    assert T.mark(m, Fraction(3), (3, 4)) == 0
    T.give_beams([m], _symbols("rest_4 note_8:beamStart note_8:beamContinue note_8:beamStop note_8 rest_8 |"))
    assert T.mark(m, Fraction(3), (3, 4)) == 1 and _marks(m) == ".333.."


def test_five_equal_values_are_not_a_triplet():
    # an eighth and five 16ths under one beam, in 3/8: quintuplet, not two 16ths and a triplet
    m = _measure("e s s s s s")
    T.give_beams([m], _symbols("note_8:beamStart note_16:beamContinue note_16:beamContinue note_16:beamContinue "
                               "note_16:beamContinue note_16:beamStop |"))
    assert T.mark(m, Fraction(3, 2), (3, 8)) == 1
    assert [e.tuplet for e in m.events] == [None] + [(5, 4)] * 5


def test_triplet_beamed_with_an_eighth():
    m = _measure("s s s e s s s e")
    beams = "note_16:beamStart note_16:beamContinue note_16:beamContinue note_8:beamStop "
    T.give_beams([m], _symbols(beams * 2 + "|"))
    assert T.mark(m, Fraction(2), (2, 4)) == 2 and _marks(m) == "333.333."


def test_beams_not_given_when_the_symbols_differ():
    m = _measure("e e")
    T.give_beams([m], _symbols("note_8:beamStart note_8:beamContinue note_8:beamStop |"))
    assert not any(getattr(e, "_beam", "") for e in m.events)


def test_a_right_measure_of_partiscan_is_kept():
    score = Score(parts=[Part(measures=[_measure("q q q q"), _measure("q q q q q")])])
    score.parts[0].measures[0].time = (4, 4)
    hm = [_measure("e e e h q"), _measure("e e e h q")]
    assert H._mark_silent_triplets(score, [(0, 0, None), (0, 1, None)], hm) == 1
    assert [_marks(m) for m in hm] == [".....", "333.."]
    hm = [_measure("e e e h q")]
    assert H._mark_silent_triplets(score, [(0, 1, None)], hm, shared={0}) == 0


def test_symbols_of_homr_1():
    syms = for_partiscan([EncodedSymbol("clef_G2_8vb"), EncodedSymbol("octaveShift_8va"), EncodedSymbol("chord"),
                          EncodedSymbol("note_8", "C4", slur="beamStart_slurStart"), EncodedSymbol("chord"),
                          EncodedSymbol("octaveShiftStop"), EncodedSymbol("note_8", "D4", slur="beamStop"),
                          EncodedSymbol("rest_4", slur=".")])
    assert [s.rhythm for s in syms] == ["clef_G2", "note_8", "note_8", "rest_4"]
    assert [s.slur for s in syms[1:]] == ["slurStart", "_", "."]
    assert [s.beam for s in syms] == ["", "beamStart", "beamStop", ""]


def _staff(ink: int, paper: int) -> np.ndarray:
    img = np.full((120, 600), paper, np.uint8)
    for y in range(40, 81, 10):
        img[y:y + 2] = ink
    img[45:55, 100:115] = ink
    return img


def test_pale_scan():
    pale, black, grainy = _staff(100, 255), _staff(5, 255), _staff(100, 240)
    assert H._is_pale(pale) and not H._is_pale(black) and not H._is_pale(grainy)
    assert not H._is_pale(np.full((50, 50), 255, np.uint8))
    assert H._canvas(pale).min() == 0 and H._canvas(grainy).min() >= 90
