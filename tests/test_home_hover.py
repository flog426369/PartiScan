"""Home screen: hovering a project type card changes only its colours (no rewrap, nothing moves)."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")


def test_hover_keeps_layout():
    from PySide6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.home import HOME_TYPES, _TypeCard
    for width in (560, 700, 820):
        for kind, title, text, button, pill in HOME_TYPES:
            card = _TypeCard(kind, title, text, button, lambda: None, pill)
            card.resize(width, 100)
            card.show()

            def geo():
                card.layout().activate()
                app.processEvents()
                return ([lb.geometry().getRect() for lb in card.findChildren(QLabel)]
                        + [card.button.geometry().getRect(), card.sizeHint().height()])
            before = geo()
            card._style(True)
            assert geo() == before, (width, kind)
            card._style(False)
            assert geo() == before, (width, kind)
            card.close()
