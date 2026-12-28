"""Names of the lower strings in old Italian full scores: "Vc." stuck to its brace, "V-le"
misread by the OCR."""
import pytest

from partiscan import dictionaries as dic
from partiscan.omr.text import TextSpan, _margin_name


def _span(text, x0, x1, height):
    return TextSpan(text, x0, 100.0, x1, 100.0 + height, height, False, False,
                    words=[(text, x0, 100.0, x1, 100.0 + height)])


def test_name_read_with_its_brace():
    sp = _margin_name(_span("ve.1|", 78.0, 200.0, 130.0), 189, 16.0)
    assert sp.text == "ve."
    assert sp.x1 == 189 and sp.words[0][0] == "ve." and sp.words[0][3] == 189
    assert dic.match_instrument(sp.text)[0]["name"] == "Cello"


def test_numbers_of_a_name_are_kept():
    # a line of text of normal height: nothing is removed
    assert _margin_name(_span("Fl.1", 78.0, 188.0, 50.0), 189, 16.0).text == "Fl.1"
    assert _margin_name(_span("Ob.1|", 78.0, 188.0, 50.0), 189, 16.0).text == "Ob.1|"
    # tall frame, but a number without any trace of the brace
    assert _margin_name(_span("Cor.1", 78.0, 188.0, 130.0), 189, 16.0).text == "Cor.1"
    # far from the staff: nothing changes
    sp = _margin_name(_span("Vc.", 20.0, 90.0, 50.0), 189, 16.0)
    assert (sp.text, sp.x1) == ("Vc.", 90.0)


@pytest.mark.parametrize("label", ["V-le", "V-1e", "V-1e.", "V-Ic", "V-lu", "V1e", "Vle."])
def test_viola(label):
    assert dic.match_instrument(label)[0]["name"] == "Viola"


@pytest.mark.parametrize("label", ["Vc.", "V-lc", "V-c.", "Vlc.", "V.c.", "V-cello"])
def test_cello(label):
    assert dic.match_instrument(label)[0]["name"] == "Cello"


@pytest.mark.parametrize("label, name, numbers", [
    ("Fl.I.II.", "Flute", [1, 2]), ("F1.I.II.", "Flute", [1, 2]), ("FI.I.II.", "Flute", [1, 2]),
    ("Ob.I.II.", "Oboe", [1, 2]), ("Fag.I.II.", "Bassoon", [1, 2]), ("CorniI.II.", "Horn", [1, 2]),
    ("Fl. I.II.", "Flute", [1, 2]), ("Fl. III.", "Flute", [3])])
def test_numbers_stuck_to_the_name(label, name, numbers):
    ins, _tone, nums = dic.match_instrument(label)
    assert (ins["name"], nums) == (name, numbers)


def test_short_name_certain_by_its_place():
    sure = dic.short_name_in_place
    assert sure("Cb.", "Vc.", None) and sure("Vc.", "V-1e", "Cb.")
    assert not sure("Cb.", "Viol.", None) and not sure("Cb.", "", None) and not sure("ON", "Vc.", None)
    assert not sure("Hp.", "Vc.", None)
    assert sure("Fl.", None, "Hob.") and sure("F1.", "kl.Fl.", "Hob.") and sure("Fl.", None, "Klar. in A.")
    assert not sure("Fl.", "Hob.", "Klar. in A.")   # not at the top
    assert not sure("Fl.", "", "Hob.") and not sure("Fl.", None, "")   # neighbour not read
    assert sure("Pk.", "Btb.", "Viol.") and sure("Pk.", "Fag.", "Viol. 1.") and sure("Pk.", "Btb.", "Trgl.")
    assert not sure("Pk.", "Viol.", "Br.")
