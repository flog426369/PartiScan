"""Corrections mode: a part chosen in the list = all its measures, on lines as wide as the view, and the original
turns to the page of what is clicked."""
import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.model import BBox, Direction, Event, Measure, Note, PageImage, Part, Score  # noqa: E402


def _score():
    """Two parts, 6 measures, two per page; the second part is not printed on the last page."""
    sc = Score(kind="score")
    for k in range(2):
        p = Part(name=f"P{k}")
        for mi in range(6):
            printed = k == 0 or mi < 4
            box = BBox(mi // 2, 100 + 300 * (mi % 2), 100 + 200 * k, 280, 80) if printed else None
            p.measures.append(Measure(number=str(mi + 1), bbox=box, events=[
                Event(notes=[Note()]) for _ in range(4)]))
        sc.parts.append(p)
    return sc


@pytest.fixture
def win():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    from partiscan.project import Project
    w = MainWindow()
    saved = w.settings.value("overview_zoom")
    w.settings.remove("overview_zoom")
    pr = Project()
    pr.score = _score()
    pr.score.pages = [PageImage(index=i, source="s", image_file=f"{i}.png", width=800, height=600) for i in range(3)]
    w._set_project(pr)
    w.show_page(pr.pages[1])
    w.scrolled = []
    w.score_view.scroll_to_measure = lambda mi, *a: w.scrolled.append(mi)
    w.set_view([pr.score.parts[1].id])
    w._page_prog_scroll = 0
    yield w
    if saved is None:
        w.settings.remove("overview_zoom")
    else:
        w.settings.setValue("overview_zoom", saved)
    w.project.modified = False
    w.close()
    app.processEvents()


def test_whole_part_on_the_width_of_the_view(win):
    opts = {}
    real = win.score_view._engrave
    win.score_view._engrave = lambda tk, xml, o, c: opts.update(o, n=xml.count("<measure ")) or real(tk, xml, o, c)
    win.score_view._rendered.clear()
    win._render_score()
    assert opts["n"] == 6 and opts["breaks"] == "auto" and not opts["adjustPageWidth"]
    assert opts["pageWidth"] * win.score_view.zoom / 100 <= max(400, win.score_view.width())
    assert win.current_page.index == 1      # (the displayed page does not change)


def test_click_turns_the_original_to_its_page(win):
    part = win.project.score.parts[1]
    part.measures[1].directions.append(Direction(kind="dynamic", value="p"))
    win._on_score_command("measure", "3,1")
    assert win.current_page.index == 1
    win._on_score_command("select", part.measures[0].events[2].id)
    assert win.current_page.index == 0
    win._on_score_command("measure", "2,1")
    assert win.current_page.index == 1
    win.select(part.measures[1].directions[0].id, scroll_score=False)
    assert win.current_page.index == 0
    # staff not printed on the last page: the page of the measure all the same
    for cmd, arg in (("measure", "5,1"), ("barline", "4"), ("select", part.measures[5].events[0].id)):
        win.show_page(win.project.pages[0])
        win._on_score_command(cmd, arg)
        assert win.current_page.index == 2, cmd


def test_page_chosen_takes_the_overview_there(win):
    win.scrolled.clear()
    win.show_page(win.project.pages[2])
    assert win.scrolled == [4]
    # but the overview stays where it is when the page turns because of a click in it
    win._on_score_command("measure", "0,1")
    time.sleep(0.45)
    win._do_sync_score_scroll()
    assert win.current_page.index == 0 and win.scrolled == [4]


def test_scrolling_the_overview_leaves_the_original_alone(win):
    win._on_score_command("scrolled", "5,0,0")
    assert win.current_page.index == 1


def test_zoom_of_its_own(win):
    win.zoom_score(1.5)
    z = win.score_view.zoom
    assert z == round(win.OVERVIEW_ZOOM * 1.5)
    win.set_view(None)
    assert not win.overview() and win.score_view.zoom != z
    win.set_view([win.project.score.parts[0].id])
    assert win.score_view.zoom == z


@pytest.mark.parametrize("one_part", [True, False])
def test_measure_added_to_a_part_stays_on_the_pages_of_the_part(win, one_part):
    """Full score rebuilt from parts: a rest added to line up the parts is printed nowhere; the original shows the
    nearest measure of the same part, not the page where another part has this measure."""
    pr = win.project
    pr.score.project_type, pr.score.rebuild_conductor = "parts", True
    first, second = pr.score.parts
    for mi in range(6):
        first.measures[mi].bbox = BBox(0, 100 + 100 * mi, 100, 90, 80)
        second.measures[mi].bbox = None if mi in (2, 3) else BBox(1 + mi // 4, 100 + 100 * mi, 100, 90, 80)
    if not one_part:
        win.set_view(None)
    assert win.overview() == one_part and win.rebuilt_conductor()
    boxes = []
    win.page_view.select_box = lambda bb, center=True: boxes.append(bb)
    start = win.score_view.window_start
    for cmd, arg, near in (("measure", f"{2 - start},1", 1), ("select", second.measures[3].events[0].id, 4)):
        win.show_page(pr.pages[0])
        boxes.clear()
        win._on_score_command(cmd, arg)
        box = second.measures[near].bbox
        assert win.current_page.index == box.page and boxes[-1] is box, cmd
    # a part without any printed measure: nothing is shown, the page does not turn
    for m in second.measures:
        m.bbox = None
    assert win._box_of_measure(1, 2) is None
