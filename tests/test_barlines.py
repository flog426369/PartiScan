"""Impossible barlines at the start of a line (system opening line, key signature)."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.omr.recognize import _system_start_barlines  # noqa: E402


def _res(x0, header, bars, system=0):
    return SimpleNamespace(staff=SimpleNamespace(x0=x0, system=system), header_end=header, barlines=list(bars))


def test_system_start_line_and_key_signature_stroke_removed():
    ps = SimpleNamespace(space=20.0)
    up = _res(181, 179, [(183, "regular"), (878, "regular")])          # system opening line
    lo = _res(181, 355, [(282, "regular"), (330, "repeat-start"), (879, "regular")])  # line inside the key signature
    _system_start_barlines([up, lo], ps)
    assert up.barlines == [(878, "regular")]
    assert lo.barlines == [(330, "repeat-start"), (879, "regular")]  # the repeat sign is kept
