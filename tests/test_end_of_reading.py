"""End of a reading: a bubble that fades away, no banner left in Recognition mode."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def win(monkeypatch):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: None)
    w = MainWindow()
    w.show()
    w.said = []
    monkeypatch.setattr(w.statusBar(), "showMessage", lambda text, timeout=0: w.said.append(text))
    monkeypatch.setattr(w, "_after_read", lambda *a: None)
    monkeypatch.setattr(w, "_log_read_run", lambda: None)
    w.finish = lambda error="": (w._bg_done([], error), app.processEvents())
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


def test_summary_in_the_bubble_only(win):
    notice = win.structure_pane.notice
    notice.show_notice("Ajoutés à la liste des instruments : Harpe.")   # (of before the reading)
    win.finish()
    assert notice.isHidden()
    assert [t for t in win.said if "0" in t and "," in t] == win.said[-1:]


def test_systems_corrected_by_hand(win):
    win._systems_msg = "Page 2 relue avec les systèmes corrigés."
    win.finish()
    assert win.said[-1].startswith("Page 2") and win.structure_pane.notice.isHidden()


def test_failure_is_not_a_finished_reading(win):
    win.finish("Traceback")
    assert len(win.said) == 1 and "chou" in win.said[0]
