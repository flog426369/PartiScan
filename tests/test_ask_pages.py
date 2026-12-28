"""New project: the pages to open are asked for from a number of pages set in the Preferences."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication


def _pdf(path, n):
    with pymupdf.open() as doc:
        for _ in range(n):
            doc.new_page(width=200, height=280)
        doc.save(str(path))
    return str(path)


@pytest.fixture
def win(tmp_path, monkeypatch):
    _app = QApplication.instance() or QApplication([])
    from partiscan.gui import dialogs
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    w.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    asked = []
    # the window is cancelled: nothing is imported
    monkeypatch.setattr(dialogs, "ask_page_range", lambda _w, n, *a, **k: asked.append(n))
    imported = []
    monkeypatch.setattr(w.project, "import_file", lambda path, *a, **k: imported.append(k["page_range"]) or [])
    w.asked, w.imported = asked, imported
    yield w
    w.project.modified = False
    w.close()


@pytest.mark.parametrize("setting, n, confirm, asks", [
    (None, 9, True, False), (None, 10, True, True),      # 10 pages by default
    (5, 4, True, False), (5, 5, True, True),
    ("20", 19, True, False), ("?", 10, True, True),      # text from a settings file, unreadable value
    (None, 40, False, False), (None, 41, False, True),   # Open, drag and drop: large collections only
    (60, 50, False, False),
])
def test_pages_asked_from(win, tmp_path, setting, n, confirm, asks):
    if setting is not None:
        win.settings.setValue("ask_pages_from", setting)
    win.import_paths([_pdf(tmp_path / "score.pdf", n)], read=False, confirm_pages=confirm)
    assert win.asked == ([n] if asks else [])
    assert win.imported == ([] if asks else [None])   # None: the whole document


def test_preferences_field(tmp_path):
    from PySide6.QtWidgets import QWidget
    from partiscan.gui.preferences import PreferencesDialog
    from partiscan.keymap import Keymap
    _app = QApplication.instance() or QApplication([])
    parent = QWidget()
    parent.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    dlg = PreferencesDialog(parent, Keymap(), "Academico", "Bravura")
    assert dlg.ask_pages_value() == 10
    dlg.deleteLater()
    parent.settings.setValue("ask_pages_from", 25)
    dlg = PreferencesDialog(parent, Keymap(), "Academico", "Bravura")
    assert dlg.ask_pages_value() == 25
    dlg.deleteLater()
