"""Menus: shortcuts kept, no duplicates, same submenus in the menu bar and on right-click."""
import collections
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWebEngineWidgets")

# actual menu shortcuts before the reorganisation (November 2026): all must remain
SHORTCUTS = {"Ctrl+,", "Ctrl+Alt+D", "Ctrl+B", "Ctrl+E", "Ctrl+I", "Ctrl+M", "Ctrl+N", "Ctrl+O", "Ctrl+PgDown",
             "Ctrl+PgUp", "Ctrl+Q", "Ctrl+R", "Ctrl+S", "Ctrl+Shift+B", "Ctrl+Shift+C", "Ctrl+Shift+L",
             "Ctrl+Shift+M", "Ctrl+Shift+O", "Ctrl+Shift+R", "Ctrl+Shift+S", "Ctrl+Shift+V", "Ctrl+Y", "Ctrl+Z",
             "Ctrl++", "Ctrl+-", "F1"}
TOP = ["Fichier", "Édition", "Source", "Export", "Reconnaissance", "Apprentissage", "Notes", "Notation", "Affichage",
       "Aide"]


@pytest.fixture(scope="module")
def window():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from PySide6.QtCore import QSettings
    from partiscan.gui.main_window import MainWindow
    st = QSettings("PartiScan", "PartiScan")
    saved = {k: st.value(k) for k in ("menu_shortcuts", "user_shortcuts", "keymap")}
    for k in saved:  # default shortcuts during the test
        st.remove(k)
    w = MainWindow()
    yield w
    for k, v in saved.items():
        if v is not None:
            st.setValue(k, v)
    w.close()
    app.processEvents()


def _leaves(menu, path=()):
    for a in menu.actions():
        if a.isSeparator() or a.data() == "header":
            continue
        if a.menu():
            yield from _leaves(a.menu(), path + (a.text(),))
        else:
            yield path, a


def test_order_of_menus(window):
    assert [a.text().replace("&", "") for a in window.menuBar().actions()] == TOP


def test_shortcuts_kept_and_unique(window):
    seqs = [a.shortcut().toString() for top in window.menuBar().actions()
            for _, a in _leaves(top.menu()) if not a.shortcut().isEmpty()]
    # (commands moved out of the menus — exports, opening PDFs: window shortcuts)
    seqs += [a.shortcut().toString() for a in window.actions() if a.text() and not a.shortcut().isEmpty()]
    assert SHORTCUTS <= set(seqs), SHORTCUTS - set(seqs)
    dup = [s for s, n in collections.Counter(seqs).items() if n > 1]
    assert not dup, dup


def test_no_duplicate_entry_in_a_menu(window):
    for top in window.menuBar().actions():
        seen = collections.Counter((p, a.text().split("\t")[0]) for p, a in _leaves(top.menu()))
        dup = [k for k, n in seen.items() if n > 1 and k[1] not in ("Autre…",)]
        assert not dup, dup


def test_context_menu_uses_same_submenus(window):
    """The note submenus (menu bar and right-click) have the same entries."""
    from PySide6.QtWidgets import QMenu
    from partiscan.gui import menus as M
    from partiscan.model import Event, Note, Pitch
    e = Event(kind="note", notes=[Note(pitch=Pitch("C", 4, 0))])
    for fill in (M.fill_accidentals, M.fill_durations, M.fill_voices, M.fill_articulations, M.fill_slurs,
                 M.fill_tremolo, M.fill_grace):
        a, b = QMenu(), QMenu()
        fill(window, a)
        fill(window, b, e)
        ta = [x.text().split("\t")[0] for x in a.actions() if not x.isSeparator()]
        tb = [x.text().split("\t")[0] for x in b.actions() if not x.isSeparator()]
        if fill is M.fill_grace:  # menu bar: "(saisie ou conversion)"
            ta = [t.split(" (")[0] for t in ta]
        assert ta == tb, (fill.__name__, ta, tb)
