"""Instrument window: keys as buttons, starting key, global key signature, custom instrument."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_horn_keys_offered(app):
    from partiscan import dictionaries as dic
    horn = next(i for i in dic.INSTRUMENTS if i["name"] == "Horn")
    t = dic.instrument_tones(horn)
    assert ("G", 0) in t and ("Bb", 0) in t and ("Bb", -1) in t and t[0] == ("Bb", 0)


def test_toggle_and_start(app):
    from partiscan.gui.instrument_dialog import InstrumentDialog
    # horn in G (sounds a fourth lower), with F
    d = InstrumentDialog(None, "Cor 1", -5, -3, "", [{"key": "G", "octave": 0}, {"key": "F", "octave": 0}], False)
    assert d.start == ("G", 0) and d.selected == [("G", 0), ("F", 0)]
    d._toggle(("E", -1), True)
    d._set_start(("F", 0))
    name, c, dd, label, tones, no_key = d.result_tuple()
    assert (c, dd) == (-7, -4)   # horn in F
    assert tones[0] == {"key": "F", "octave": 0} and {"key": "E", "octave": -1} in tones and not no_key
    # the starting key removed: the next one becomes the start; the last key cannot be removed
    d._toggle(("F", 0), False)
    assert d.start != ("F", 0)
    for t in list(d.selected)[1:]:
        d._toggle(t, False)
    d._toggle(d.selected[0], False)
    assert len(d.selected) == 1


def test_old_per_key_setting_becomes_global(app):
    from partiscan.gui.instrument_dialog import InstrumentDialog
    d = InstrumentDialog(None, "Cor 1", -8, -5, "", [{"key": "E", "octave": -1, "no_key": False},
                                                     {"key": "F", "octave": 0, "no_key": True}], False)
    assert d.result_tuple()[5] is True
    assert all("no_key" not in t for t in d.result_tuple()[4])


def test_custom_instrument(app):
    from partiscan.gui.instrument_dialog import InstrumentDialog
    d = InstrumentDialog(None, "Serpentinophone", 0, 0, "", None, False)
    assert d.is_custom() and d.unknown
    d.keep.setChecked(False)   # (no write to the user's dictionary)
    d.key_btns["Bb"].click()
    d.oct_btns[1].click()   # one octave lower
    r = d.result_tuple()
    assert (r[1], r[2]) == (-14, -8) and r[4] == []


def test_rank_of_an_unnamed_staff_is_not_a_section_number(app, monkeypatch):
    from partiscan import dictionaries as dic
    from partiscan.gui.instrument_dialog import InstrumentDialog
    cello = next(i for i in dic.INSTRUMENTS if i["name"] == "Cello")
    for name, want in (("Portée 8", "Violoncelle"), ("Alto 2", "Violoncelle 2")):
        d = InstrumentDialog(None, name, 0, 0, "", [], False)
        monkeypatch.setattr(d, "_ins", lambda: cello)
        d._instrument_changed()
        assert d.name_le.text() == want
