"""Error marks in Correction mode: value in excess / missing, notes concerned."""
from fractions import Fraction

from partiscan.timing import value_symbols


def test_value_symbols():
    assert value_symbols(Fraction(1)) == "♩"
    assert value_symbols(Fraction(-1)) == "♩"
    assert value_symbols(Fraction(3, 2)) == "♩."
    assert value_symbols(Fraction(4)) == "\U0001D15D"
    assert value_symbols(Fraction(5, 2)) == "\U0001D15E \u266A"
    assert value_symbols(Fraction(1, 3)) == "1/3 ♩"
