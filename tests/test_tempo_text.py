"""Tempo markings above the systems of a scan (omr/tempo_text.py)."""
import numpy as np
import pytest

from partiscan.model import Direction
from partiscan.omr import tempo_text as TT
from partiscan.omr.recognize import StaffResult
from partiscan.omr.staves import Staff


@pytest.mark.parametrize("text, got", [
    ("Lento J=50 tempo rubato", ("Lento", 50, "tempo rubato")),
    ("Lento = so tempo rubato. mp", ("Lento", 50, "tempo rubato.")),
    ("Più mosso d= 66", ("Più mosso", 66, "")),
    ("poco accelerando", ("poco accelerando", 0, "")),
    ("a tempo", ("a tempo", 0, "")),
    ("3 in tempo", ("in tempo", 0, "")),
    ("wPoco ritenuto.", ("Poco ritenuto.", 0, "")),
    ("W Ruhiger", ("Ruhiger", 0, "")),
    ("Langsam. Schleppend. Wie aus der Ferne.", ("Langsam. Schleppend.", 0, "")),
    ("A tempo", ("A tempo", 0, "")),
])
def test_tempo_markings(text, got):
    assert TT.parse(text) == got


@pytest.mark.parametrize("text", ["INTRODUCTION", "colla parte", "JEAN MODÈLE", "2 Solo", "sim.", "un póco cresc.", "zu 2",
                                  "Muster — Das Beispiel und der Sängerfreund", "New edition 1967", "120", "", "poco", "mp"])
def test_other_texts(text):
    assert TT.parse(text) is None


class _Line:
    def __init__(self, y):
        self.y = y

    def y_at(self, _x):
        return self.y


def _results():
    out = []
    for k in range(4):
        st = Staff([_Line(300 + 150 * k + 10 * i) for i in range(5)], 100, 1900, 1.0, k // 2, k)
        r = StaffResult(st)
        r.barlines = [(500.0, "regular"), (900.0, "regular")]
        out.append(r)
    return out


def test_marking_goes_to_the_first_staff_once():
    res = _results()
    letter = Direction(kind="dynamic", value="p")
    letter._box = (480, 250, 490, 265)              # "p" of "poco"
    real = Direction(kind="dynamic", value="mf")
    real._box = (480, 500, 500, 515)
    res[0].directions = [(485.0, letter)]
    res[1].directions = [(485.0, real), (560.0, Direction(kind="tempo", value="ritenuto"))]   # above another section
    TT.place([(0, (480, 245, 700, 270), "poco ritenuto", 0, "gradual", False),
              (0, (482, 560, 702, 585), "poco ritenuto", 0, "gradual", True)], res, [[0, 1], [2, 3]], 10.0)
    assert [(dr.kind, dr.value) for _x, dr in res[0].directions] == [("tempo", "poco ritenuto")]
    assert res[0].directions[0][0] > 500            # in the measure whose barline follows its first letter
    assert [dr.value for _x, dr in res[1].directions] == ["mf"]


@pytest.mark.parametrize("fill, flag, unit", [(1, 0, "quarter"), (0, 0, "half"), (1, 1, "eighth")])
def test_note_of_the_equation(fill, flag, unit):
    d = 16
    im = np.zeros((60, 120), np.uint8)
    im[34:46, 20:36] = 1
    if not fill:
        im[37:43, 24:32] = 0
    im[6:40, 34:36] = 1
    if flag:
        im[6:20, 36:46] = 1
    for y in (36, 43):
        im[y:y + 3, 60:74] = 1
    assert TT._unit(im, (0, 0, 120, 60), d) == unit
