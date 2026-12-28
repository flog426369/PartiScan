"""Questions with buttons named after the action ("Re-read", "Delete the pages", "Cancel") instead
of Yes / No: the answer can be chosen without re-reading the question.

ask() takes the arguments of QMessageBox.question and returns the same values (QMessageBox.Yes,
No or Cancel), so that a call can be replaced as it is. The button that destroys or loses work is
never the default one (danger=True: the default button is No / Cancel)."""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox


def ask(parent, title, text, buttons=None, default=None, *, yes="Oui", no="Non", cancel="Annuler",
        danger=False):
    """Question box. yes / no / cancel: texts of the buttons (French, translated with the window)."""
    sb = QMessageBox.StandardButton
    if buttons is None:
        buttons = sb.Yes | sb.No
    box = QMessageBox(QMessageBox.Question, title, text, buttons, parent)
    for code, label in ((sb.Yes, yes), (sb.No, no), (sb.Cancel, cancel)):
        b = box.button(code)
        if b is not None and label:
            b.setText(label)
    if default is None:
        default = (sb.Cancel if buttons & sb.Cancel else sb.No) if danger else sb.Yes
    if box.button(default) is not None:
        box.setDefaultButton(default)
    if buttons & sb.Cancel:
        box.setEscapeButton(sb.Cancel)
    elif buttons & sb.No:
        box.setEscapeButton(sb.No)
    box.exec()
    clicked = box.clickedButton()
    if clicked is None:
        return sb.Cancel if buttons & sb.Cancel else sb.No
    return box.standardButton(clicked)
