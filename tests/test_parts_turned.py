"""Parts scanned upside down: parts looked for again once the pages are turned; names at the top of the parts."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan.model import Measure, PageImage, Part  # noqa: E402
from partiscan.project import Project  # noqa: E402


def _pages(pr, n):
    pr.score.project_type = "parts"
    pr.score.pages = [PageImage(index=i, source="x.pdf", image_file=f"p{i}.png") for i in range(n)]
    return pr.score.pages


@pytest.mark.parametrize("label, nums", [("HAUTBOIS 1 et 2", [1, 2]), ("TROMPETTE Sib 2 et 3", [2, 3]),
                                         ("Cors 3 et 4", [3, 4]), ("Horn 1 und 2", [1, 2]), ("CLARINETTE 2", [2])])
def test_two_players(label, nums):
    assert dic.match_instrument(label)[2] == nums


def test_first_letter_cut_by_the_scan():
    assert dic.with_first_letter("ROMPETTE Sib 2 et 3") == "TROMPETTE Sib 2 et 3"
    assert dic.with_first_letter("larinette 1") == "clarinette 1"
    for whole_or_other in ("TROMPETTE", "legro", "Solo", "Suite", ""):
        assert dic.with_first_letter(whole_or_other) == ""


@pytest.mark.parametrize("label, name", [("HAUTBOIS 1 et 2", "Hautbois 1.2"), ("FLUTE SOLO 1", "Flûte solo 1"),
                                         ("CLARINETTE 2", "Clarinette 2"), ("TROMPETTE Sib 2 et 3", "Trompette 2.3"),
                                         ("TROMPETTE Do 1", "TROMPETTE Do 1")])
def test_parts_keep_their_number(label, name):
    pr = Project()
    _pages(pr, 1)[0].part_name = label
    pr.score.parts = [Part(id="P1", name="x", group="p0.png", measures=[Measure()])]
    pr.arrange_parts()
    assert pr.score.parts[0].full_name() == name


def test_choice_of_a_part_that_no_longer_starts():
    pr = Project()
    p = _pages(pr, 3)
    p[1].part_start, p[1].part_instrument, p[1].part_staves = True, "Flute", 1
    pr.set_part_starts([(p[0], "FLUTE 1"), (p[2], "HAUTBOIS")])
    assert [q.part_start for q in p] == [True, False, True]
    assert p[1].part_instrument == "" and p[1].part_staves == 0


@pytest.fixture
def win(monkeypatch):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    pr = w.project
    pages = _pages(pr, 4)
    for name in ("refresh_pages", "show_page", "_update_title", "_page_undo", "refresh", "wait_preps",
                 "_parts_panel_refresh"):
        monkeypatch.setattr(w, name, lambda *a, **k: None)
    turned = w.turned = set()
    monkeypatch.setattr(pr, "rotate_page", lambda p, k: turned.add(p.index))
    w.searches = []

    def search(pages_, progress=None, cancelled=None):
        w.searches.append(set(turned))
        if len(turned) < 4:
            return [(pages[0], ""), (pages[3], "")]
        return [(pages[0], "FLUTE 1"), (pages[2], "HAUTBOIS")]
    monkeypatch.setattr(pr, "detect_part_starts", search)
    w.offers = []
    monkeypatch.setattr(w.toast, "show_message", lambda text, t=0, *a, action=None, **k: action and w.offers.append(action))

    def until(ok, seconds=8):
        import time
        end = time.time() + seconds
        while not ok() and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        assert ok()
    w.until = until
    w.found = lambda: [(p.index, p.part_name) for p in pages if p.part_start]
    yield w
    pr.modified = False
    w.close()
    app.processEvents()


RIGHT = [(0, "FLUTE 1"), (2, "HAUTBOIS")]


def test_parts_looked_for_again(win):
    win.detect_parts()
    win.until(lambda: win._parts_job is None)
    assert win.found() == [(0, ""), (3, "")]
    for p in win.project.pages:
        win._rotate_pages([p], 2)     # one page at a time: a single search, at the end
    win.until(lambda: win.found() == RIGHT)
    assert win.searches == [set(), {0, 1, 2, 3}] and not win.offers


def test_pages_turned_during_the_search(win):
    win.detect_parts()
    win._rotate_pages(list(win.project.pages), 2)
    win.until(lambda: win.found() == RIGHT)


def test_parts_corrected_by_hand_are_kept(win):
    win.detect_parts()
    win.until(lambda: win._parts_job is None)
    win.project.pages[3].part_instrument = "Oboe"
    win._rotate_pages(list(win.project.pages), 2)
    win.until(lambda: win.offers)
    assert win.found() == [(0, ""), (3, "")] and win.project.pages[3].part_instrument == "Oboe"
    win.offers[0][1]()     # button of the bubble
    win.until(lambda: win.found() == RIGHT)
