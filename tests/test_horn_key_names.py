"""Name of a horn with its key, flat lost by the text of the PDF, players written "I-II"."""
import pytest

from partiscan import dictionaries as dic


@pytest.mark.parametrize("label, name, key, nums", [
    ("Cors Si I-II", "Horn", "Bb", [1, 2]),
    ("Cors Si♭ I-II", "Horn", "Bb", [1, 2]),
    ("Cors Si b I-II", "Horn", "Bb", [1, 2]),
    ("Cors Fa I-II", "Horn", "F", [1, 2]),
    ("Cors Ré I–II", "Horn", "D", [1, 2]),
    ("Cors La", "Horn", "A", []),
    ("Clarinettes Ré I-II", "Clarinet", "D", [1, 2]),
    ("Hautbois I-II", "Oboe", "", [1, 2]),
    ("Cor anglais", "English Horn", "", []),
    ("Cor angl.", "English Horn", "", []),
    ("Contrabassi", "Double Bass", "", []),
])
def test_name_with_key(label, name, key, nums):
    ins, ton, n = dic.match_instrument(label)
    assert (ins["name"], ton or "", n) == (name, key, nums)
