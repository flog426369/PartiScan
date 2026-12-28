"""Pages scanned upside down: found for sure only, turned on opening, put back on request."""
import os
import sys
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
cv2 = pytest.importorskip("cv2")

from partiscan import source_prep as SP  # noqa: E402
from partiscan.model import PageImage, Score  # noqa: E402
from partiscan.project import Project, _geom  # noqa: E402


def _page(n=8, clefs=True):
    """Staves with a clef and a key signature on the left, a few notes, a barline on the right."""
    g = np.full((2600, 1900), 255, np.uint8)
    for s in range(n):
        y = 250 + s * 270
        for k in range(5):
            g[y + k * 20:y + k * 20 + 3, 150:1750] = 0
        g[y:y + 82, 1747:1751] = 0
        if clefs:
            cv2.ellipse(g, (195, y + 45), (18, 50), 0, 0, 360, 0, 9)
            cv2.putText(g, "##", (225, y + 50), cv2.FONT_HERSHEY_DUPLEX, 1.2, 0, 4)
        for x in range(420, 1600, 160):
            cv2.ellipse(g, (x, y + 50), (13, 9), -20, 0, 360, 0, -1)
            g[y - 15:y + 50, x + 11:x + 14] = 0
    return g


def _turn(g):
    return np.ascontiguousarray(g[::-1, ::-1])


@pytest.mark.parametrize("n", [2, 8])
def test_both_directions(n):
    assert SP.quality_and_side(_page(n))[1] == "up"
    assert SP.quality_and_side(_turn(_page(n)))[1] == "down"


def test_in_doubt_nothing_is_turned():
    assert SP.quality_and_side(_turn(_page(1)))[1] == "?"
    assert SP.quality_and_side(_turn(_page(8, clefs=False)))[1] == "?"
    assert not SP.quality_and_side(np.full((2600, 1900), 255, np.uint8))[1]


def test_prepared_the_right_way_up_unless_decided_by_hand():
    up, down = _page(), _turn(_page())
    prep, _img, _q, _m, side = SP.prepare_page(down, False, turn=True)
    assert side == "down" and prep == SP.prepare_page(up, False, turn=True)[0]
    assert not SP.prepare_page(down, False, turn=False)[4]
    assert not SP.prepare_page(down, True, turn=True)[4]    # digital PDF


def test_turned_page_no_longer_uses_the_text_of_the_pdf(tmp_path):
    from partiscan.omr.image import save_png
    pr = Project()
    p = PageImage(index=0, source="x.pdf", image_file="p.png")
    pr.score.pages = [p]
    save_png(pr.page_image_path(p, render=False), _page())
    assert not _geom(p)
    pr.rotate_page(p, 2)
    assert _geom(p) and p.side_ok
    assert Score.from_dict(pr.score.to_dict()).pages[0].turns == 2
    pr.rotate_page(p, -2)
    assert not _geom(p)


@pytest.fixture
def win():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    w.settings.setValue("auto_recognize", "false")
    w._prep_procs = lambda n: None     # (prepared in a thread)
    w.offers = []
    w.toast.show_message = lambda text, t=0, *a, action=None, **k: action and w.offers.append((text, action[1]))

    def until(ok, seconds=40):
        end = time.time() + seconds
        while not ok() and time.time() < end:
            app.processEvents()
            time.sleep(0.02)
        assert ok()
    w.until = until
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


def _same(pr, page, g):
    a = pr.base_gray(page)
    return a.shape == g.shape and float(np.abs(a.astype(int) - g).mean()) < 1


def test_import_and_undo(win, tmp_path):
    from partiscan.omr.image import save_png
    up, down = _page(), _turn(_page(7))
    for name, g in (("a.png", up), ("b.png", down)):
        save_png(str(tmp_path / name), g)
    win.import_paths([str(tmp_path / "a.png"), str(tmp_path / "b.png")])
    win.until(lambda: win.offers)
    pr = win.project
    a, b = pr.pages
    assert [a.turns, b.turns] == [0, 2] and "2" in win.offers[0][0]
    assert _same(pr, a, up) and _same(pr, b, _turn(down))
    win.offers[0][1]()                     # Undo
    win.wait_preps()
    b = pr.pages[1]
    assert b.turns == 0 and b.side_ok and _same(pr, b, down)


def test_turned_by_hand_during_the_preparation(win, tmp_path):
    from partiscan.omr.image import save_png
    save_png(str(tmp_path / "b.png"), _turn(_page()))
    win.import_paths([str(tmp_path / "b.png")])
    win._rotate_pages(list(win.project.pages), 2)
    win.wait_preps()
    p = win.project.pages[0]
    assert p.turns == 2 and _same(win.project, p, _page())


@pytest.mark.parametrize("others, turns", [([_turn] * 3, 2), ([_turn] * 3 + [np.array], 0), ([_turn] * 2, 0)])
def test_page_in_doubt_follows_the_others(win, tmp_path, others, turns):
    from partiscan.omr.image import save_png
    single = _turn(_page(1))
    for k, g in enumerate([f(_page()) for f in others] + [single]):
        save_png(str(tmp_path / f"{k}.png"), g)
    win.import_paths([str(tmp_path / f"{k}.png") for k in range(len(others) + 1)])
    win.wait_preps()
    p = win.project.pages[-1]
    assert p.turns == turns and _same(win.project, p, _page(1) if turns else single)
