"""Preferences: the mouse wheel scrolls the page and never changes an unfocused list."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox


def test_wheel_does_not_change_combo():
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.preferences import PreferencesDialog
    from partiscan.keymap import Keymap
    dlg = PreferencesDialog(None, Keymap(), "Academico", "Bravura")
    combos = [c for c in dlg.findChildren(QComboBox)
              if c.count() > 1 and c.focusPolicy() == Qt.StrongFocus]
    assert combos
    cb = combos[0]
    before = cb.currentIndex()
    ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
                     Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    QApplication.sendEvent(cb, ev)
    assert cb.currentIndex() == before
    dlg.deleteLater()
