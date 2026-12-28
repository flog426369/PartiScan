"""Italian name of the bass clarinet."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from partiscan import dictionaries as dic  # noqa: E402


@pytest.mark.parametrize("label", ["Clarone", "CLARONE", "Claroni", "Clarone in Sib", "Clarone 1", "1 Clarone (Sib)",
                                   "Claron."])
def test_clarone_is_the_bass_clarinet(label):
    assert dic.match_instrument(label)[0]["name"] == "Bass Clarinet"


@pytest.mark.parametrize("label", ["Clarinetto", "Clarinetti", "Clar.", "Clarino"])
def test_the_other_clarinets_stay_clarinets(label):
    assert dic.match_instrument(label)[0]["name"] == "Clarinet"
