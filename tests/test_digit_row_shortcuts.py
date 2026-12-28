"""Shortcuts on the digit row of a keyboard where the digits need Shift (AZERTY)."""
import sys

import pytest

from partiscan.keymap import Keymap


def test_shortcut_saved_with_the_character_of_the_key():
    km = Keymap({"tup3": 'Alt+"', "tup4": "Alt+'", "int_up3": "", "int_up4": "", "accent": "&", "staccato": "É"},
                "Dorico")
    assert km.action_for('"', "Digit3", False, False, True) == "tup3"
    assert km.resolve((), '"', "Digit3", False, False, True) == ("action", "tup3")
    assert km.action_for("'", "Digit4", False, False, True) == "tup4"
    assert km.action_for("&", "Digit1", False, False, False) == "accent"
    assert km.action_for("é", "Digit2", False, False, False) == "staccato"


def test_digit_comes_first():
    km = Keymap({"int_up3": '"'}, "Dorico")
    assert km.action_for('"', "Digit3", False, False, False) == "dur_32nd"
    assert km.action_for('"', "Digit3", True, False, False) == "tup3"
    assert Keymap(None, "Dorico").action_for('"', "Digit3", False, False, True) == "int_up3"


@pytest.mark.skipif(sys.platform != "win32", reason="scan codes of Windows")
def test_input_window_saves_the_digit():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication

    from partiscan.gui.shortcut_dialog import ShortcutEdit, seq_text
    app = QApplication.instance() or QApplication([])
    for key, mods, text, want in ((Qt.Key_QuoteDbl, Qt.AltModifier, '"', "Alt+3"),
                                  (Qt.Key_3, Qt.ShiftModifier, "3", "Shift+3")):
        ed = ShortcutEdit()
        ed.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, mods, 4, 0x33, 0, text))
        assert seq_text(ed.keySequence()) == want
    assert app is not None
