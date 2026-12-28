"""Shortcut of a button or a menu entry, set by right-click.

A shortcut can have one step ("Ctrl+B") or two steps ("Shift+R then 3", as in Dorico);
it is written the way Qt writes it: "Shift+R, 3"."""
from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QKeySequenceEdit, QLabel, QPushButton, QVBoxLayout)


class ShortcutEdit(QKeySequenceEdit):
    """Input of an editor shortcut. A key of the digit row is saved as its digit, whatever the
    keyboard (AZERTY: Alt+3, not Alt+"), like the shortcuts of the models: one already taken by
    another action is then seen."""

    def keyPressEvent(self, ev):  # noqa: N802
        sc = ev.nativeScanCode()
        if sys.platform == "win32" and 2 <= sc <= 11 and not ev.modifiers() & Qt.KeypadModifier:
            digit = (sc - 1) % 10
            ev = QKeyEvent(ev.type(), Qt.Key(Qt.Key_0.value + digit), ev.modifiers(), str(digit))
        super().keyPressEvent(ev)


def seq_text(seq: QKeySequence) -> str:
    """Full shortcut (all steps), in Qt's portable format."""
    return "" if seq.isEmpty() else seq.toString(QKeySequence.PortableText)


def readable(text: str) -> str:
    """"Shift+R, 3" → "Maj+R puis 3" (display, in the interface language)."""
    from ..i18n import tr
    if not text:
        return tr("aucun")
    from .shortcuts_help import display_key
    return display_key(text)


def ask_shortcut(parent, label: str, current: str, menu: bool = False) -> str | None:
    """Input window. Returns the new shortcut, "" to clear it, None if cancelled. menu: shortcut
    of a menu, which Qt compares with the character of the key and not with its digit."""
    dlg = QDialog(parent)
    from html import escape

    from ..i18n import tr
    dlg.setWindowTitle(tr("Raccourci clavier"))
    lay = QVBoxLayout(dlg)
    cur = escape(tr("Raccourci actuel : #")).replace("#", escape(readable(current)), 1)
    t = QLabel(f"<b>{escape(tr(label))}</b><br>{cur}")
    t.setWordWrap(True)
    lay.addWidget(t)
    help_ = QLabel("Appuyez sur le nouveau raccourci. Deux temps possibles : par exemple Maj+R, puis 3 "
                   "(attendez une seconde entre les deux si besoin).")
    help_.setWordWrap(True)
    help_.setStyleSheet("color:palette(placeholder-text);")
    lay.addWidget(help_)
    ed = (QKeySequenceEdit if menu else ShortcutEdit)(QKeySequence(current) if current else QKeySequence())
    if hasattr(ed, "setMaximumSequenceLength"):
        ed.setMaximumSequenceLength(2)
    lay.addWidget(ed)
    bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    clear = QPushButton("Effacer le raccourci")
    bb.addButton(clear, QDialogButtonBox.ResetRole)
    result = {"v": None}

    def do_clear():
        result["v"] = ""
        dlg.accept()
    clear.clicked.connect(do_clear)
    bb.accepted.connect(dlg.accept)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    ed.setFocus()
    if dlg.exec() != QDialog.Accepted:
        return None
    if result["v"] == "":
        return ""
    return seq_text(ed.keySequence())
