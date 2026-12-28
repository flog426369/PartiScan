"""Deleted staff put back, names of a deleted staff, "Measure correct"."""
import os
import sys
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWebEngineWidgets")


def test_restored_staves():
    from partiscan.model import PageImage
    from partiscan.page_state import restored_staves, structure
    p = PageImage(0, "x.pdf", 0, "p.png", 2000, 3000)
    p.removed_staves = [[10, 100, 900, 160], [10, 400, 900, 460]]
    assert restored_staves(p) == []          # not read
    p.read, p.read_struct = True, structure(p)
    assert restored_staves(p) == []
    p.removed_staves.pop(0)
    assert restored_staves(p) == [[10, 100, 900, 160]]


def test_name_of_a_deleted_staff_goes_to_no_other():
    from partiscan.omr.text import TextSpan, instrument_names

    class Staff:
        def __init__(self, i, y):
            self.index, self.system, self.x0, self.x1, self.space, self.y = i, 0, 300, 2000, 10, y

        def top(self, _x):
            return self.y

        def bottom(self, _x):
            return self.y + 40

    def spans():
        return [TextSpan("Vln I", 200, 105, 280, 130, 12, False, False), TextSpan("Vln II", 200, 185, 280, 210, 12, False, False),
                TextSpan("Alt.", 200, 265, 280, 290, 12, False, False)]
    st = [Staff(0, 100), Staff(1, 260)]
    for s in st:
        s.dropped = [(180.0, 220.0)]
    assert instrument_names(spans(), st) == {0: "Vln I", 1: "Alt."}


@pytest.fixture(scope="module")
def win():
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


def test_measure_declared_correct(win, monkeypatch):
    import partiscan.score_checks as SC
    from partiscan.model import Measure, Part
    from partiscan.page_state import TIMED_KINDS
    sc = win.project.score
    keep = list(sc.parts)
    try:
        ms = [Measure(number=k + 1) for k in range(2)]
        sc.parts[:] = [Part(id="P1", name="Flûte", measures=ms)]
        monkeypatch.setattr(SC, "suspects", lambda s, *a, **k: [SC.SuspectIssue(0, 1, 1, "range", "note hors tessiture")])
        monkeypatch.setattr(win, "refresh", lambda *a, **k: win._compute_checks(win.project.score))
        monkeypatch.setattr(win.score_view, "set_bad", lambda *_a: None)
        win._compute_checks(win.project.score)
        assert win.measure_errors(0, 1) and not win.measure_errors(0, 0)
        n = len(win.editor.undo_stack)
        win.declare_measure(0, 1)
        assert len(win.editor.undo_stack) == n + 1
        assert not win.measure_errors(0, 1) and win.measure_errors(0, 1, ok=True)
        win.declare_measure(0, 1, False)
        assert win.measure_errors(0, 1)
        win.declare_measure(0, 1)
        win.editor.undo()
        win._compute_checks(win.project.score)
        assert win.measure_errors(0, 1)
        # errors about the length of the measure: never accepted
        issue = types.SimpleNamespace(kind="")
        monkeypatch.setattr(win, "_issue_kind", lambda _i: next(iter(TIMED_KINDS)))
        assert not win._can_be_ok(issue)
    finally:
        win.project.score.parts[:] = keep


def test_corrected_measures_leave_the_list(win, monkeypatch):
    """Error list: only what is left to correct, each measure with its description and its colour."""
    import partiscan.score_checks as SC
    from PySide6.QtCore import Qt
    from partiscan.model import Measure, Part
    sc = win.project.score
    keep = list(sc.parts)
    found = [SC.SuspectIssue(0, k, 1, "range", "note hors tessiture") for k in range(3)]

    def listed():
        win._compute_checks(sc)
        win._fill_issue_list(sc)
        assert win.timing_list.item(0).data(Qt.UserRole) is None         # (row of the page)
        return [win.timing_list.item(r).data(Qt.UserRole)[1] for r in range(1, win.timing_list.count())]
    try:
        sc.parts[:] = [Part(id="P1", name="Flûte", measures=[Measure(number=k + 1) for k in range(3)])]
        monkeypatch.setattr(SC, "suspects", lambda s, *a, **k: list(found))
        monkeypatch.setattr(win, "refresh", lambda *a, **k: None)
        monkeypatch.setattr(win.score_view, "set_bad", lambda *_a: None)
        monkeypatch.setattr(win, "_issue_page", lambda *_a: 0)
        win.timing_filter.setCurrentIndex(0)
        assert listed() == [0, 1, 2]
        assert win.timing_list.row_of(0, 2) == 3 and win.timing_list.row_of(0, 5) == -1
        del found[1]                    # corrected
        assert listed() == [0, 2]
        win.declare_measure(0, 0)       # declared correct
        assert listed() == [2]
        win.declare_measure(0, 0, False)
        assert listed() == [0, 2]
        assert win.timing_list.item(1).data(Qt.UserRole + 1)["color"]
    finally:
        sc.parts[:] = keep
