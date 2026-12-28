"""Two voices read by HOMR with a value that cannot be right (omr.two_voices)."""
from fractions import Fraction

import pytest

from partiscan.omr import homr_reader as H
from partiscan.omr import two_voices as T
from partiscan.omr.homr.transformer.vocabulary import EncodedSymbol


def _symbols(text: str) -> list:
    """ "B4:4.+b4:4. a4:8* | ..." : notes that start together joined by "+", small letter: second voice, "*": under a
    beam, "r:2" and "R:2": rest of the second and of the first voice."""
    out = [EncodedSymbol("clef_G2", ".", ".", ".", ".", "upper")]
    for w in text.split():
        if w == "|":
            out.append(EncodedSymbol("barline"))
            continue
        for k, one in enumerate(w.split("+")):
            if k:
                out.append(EncodedSymbol("chord"))
            name, value = one.split(":")
            rest = name in "rR"
            s = EncodedSymbol(("rest_" if rest else "note_") + value.rstrip("*"), "." if rest else name.upper(), "_",
                              "_", "_", "upper2" if name[0].islower() else "upper")
            s.beam = "beamContinue" if value.endswith("*") else ""
            out.append(s)
    return out


def _read(text: str) -> list:
    syms = _symbols(text)
    measures = H._syms_to_measures(syms)
    T.keep_symbols(measures, syms)
    return measures


def _voice(m, v: int) -> str:
    kinds = {"half": "2", "quarter": "4", "eighth": "8"}
    return " ".join(("r" if e.is_rest else "".join(sorted(n.pitch.step for n in e.notes))) + kinds[e.duration_type] +
                    "." * e.dots for e in m.voice_events(v))


@pytest.mark.parametrize("text, beats, first, second", [
    # head shared by the two voices, the dot belongs to the first one
    ("B4:4.+b4:4. a4:8* C5:8+g4:8* A4:4.+a4:4. g4:8* B4:8+f4:8*", 4, "B4. C8 A4. B8", "B4 A8 G8 A4 G8 F8"),
    # quarters of the second voice read as halves, a half under a beam
    ("B4:2*+g4:2 A4:8* B4:8*+e4:2 C5:8* B4:8*+f4:4 A4:8*", 3, "B8 A8 B8 C8 B8 A8", "G4 E4 F4"),
    # low note of the first voice given to the second one
    ("f5:4+F4:4 B5:4.+f5:4 e5:4 A5:8+a4:8", 3, "F4 B4. AA8", "F4 F4 E4"),
])
def test_put_right(text, beats, first, second):
    m = _read(text)[0]
    assert not T.fits(m, Fraction(beats))
    assert T.mend(m, Fraction(beats), H._syms_to_measures)
    assert (_voice(m, 1), _voice(m, 2)) == (first, second)


@pytest.mark.parametrize("text, beats", [
    ("B4:4.+b4:4. C5:8+g4:8 A4:2+a4:2", 4),               # right as it is: both voices dotted
    ("C5:4+e4:4 D5:4+f4:4 C5:4+g4:4 D5:4+f4:4 C5:4+e4:4", 4),      # too long, nothing explains it
    ("C5:2+e4:2 D5:2+f4:2 E5:4+g4:4", 4),                 # several ways: which half is a quarter is not known
    ("C5:2 a3:4. F4:4+d3:4", 3),                          # late voice, at a place nothing confirms
])
def test_left_alone(text, beats):
    m = _read(text)[0]
    before = [e.id for e in m.events]
    assert not T.mend(m, Fraction(beats), H._syms_to_measures)
    assert [e.id for e in m.events] == before


def test_only_that_measure_of_the_line():
    ms = _read("C5:2 D5:2 | B4:4.+b4:4. a4:8 C5:8+g4:8 A4:2+a4:2 | E5:2 F5:2")
    assert [T.mend(m, Fraction(4), H._syms_to_measures) for m in ms] == [False, True, False]
    assert _voice(ms[1], 2) == "B4 A8 G8 A2" and _voice(ms[0], 1) == "C2 D2"
