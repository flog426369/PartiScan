"""Corrections mode, right-click on the thumbnails: the page or the selected pages are read again, in this mode."""
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan.gui import main_window as MW  # noqa: E402
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score, renumber  # noqa: E402


def _score(kind="score", name="Flûte"):
    sc = Score(kind=kind)
    p = Part(id="P0", name=name, labels=[name])
    for i in range(3):
        p.measures.append(Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)],
                                  bbox=BBox(page=i, x=100, y=100, w=500, h=80), staff_index=0))
    sc.parts.append(p)
    renumber(sc)
    sc.pages = [PageImage(index=i, source="s.pdf", image_file=f"p{i}.png", read=True, width=1000, height=2000)
                for i in range(3)]
    return sc


@pytest.fixture(scope="module")
def main():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    w = MW.MainWindow()
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


@pytest.fixture
def win(main, monkeypatch):
    monkeypatch.setattr(main.project, "score", _score())
    monkeypatch.setattr(main.editor, "score", main.project.score)
    monkeypatch.setattr(main, "mode", "edition")
    monkeypatch.setattr(main, "bg", None)
    monkeypatch.setattr(main, "_corrected_count", lambda pages: 0)
    monkeypatch.setattr(main, "_ask_not_ready", lambda pages: pages)
    main.reads, main.gone = [], []
    monkeypatch.setattr(main, "read_pages",
                        lambda pages: main.reads.append(([p.index for p in pages], main.__dict__.get("_part_objects"))))
    monkeypatch.setattr(main, "_goto_structure_for", lambda pages: main.gone.append(True))
    return main


def _menu(win, monkeypatch, n):
    """[(text, enabled, action)] of the right-click with the first n pages selected."""
    seen = []

    class Menu(MW.QMenu):
        def exec(self, *_a):
            seen.extend((a.text(), a.isEnabled(), a) for a in self.actions())
            self.keep = seen
    monkeypatch.setattr(MW, "QMenu", Menu)
    monkeypatch.setattr(win, "_selected_pages", lambda: win.project.pages[:n])
    monkeypatch.setattr(win.pages_list, "row_data", lambda _it: {})
    win._pages_menu(win.pages_list.rect().center())
    return seen


@pytest.mark.parametrize("n, label", [(1, "Relire la page 1"), (3, "Relire les 3 pages")])
def test_page_or_selection(win, monkeypatch, n, label):
    m = _menu(win, monkeypatch, n)
    assert m[0][:2] == (label, True)
    m[0][2].trigger()
    assert win.reads == [(list(range(n)), None)]
    assert win.mode == "edition" and not win.gone      # (Corrections mode stays)


def test_not_during_a_reading(win, monkeypatch):
    monkeypatch.setattr(win, "bg", object())
    assert [on for _t, on, _a in _menu(win, monkeypatch, 1)] == [False, False]
    monkeypatch.setattr(win, "bg", None)


def test_corrections_lost_are_announced(win, monkeypatch):
    said = []
    monkeypatch.setattr(win, "_corrected_count", lambda pages: 4)
    answer = [MW.QMessageBox.No]
    monkeypatch.setattr(MW.QMessageBox, "warning", lambda *a: (said.append(a[2]), answer[0])[1])
    win.read_command(win.project.pages[:1], stay=True)
    assert "4 mesure(s)" in said[0] and not win.reads and not win.gone
    answer[0] = MW.QMessageBox.Yes
    win.read_command(win.project.pages[:1], stay=True)
    assert win.reads == [([0], None)]


def test_separate_part_keeps_its_objects(win, monkeypatch):
    """Without the panel of Recognition mode: objects and single line remembered for the instrument."""
    monkeypatch.setattr(win.project, "score", _score("part", "Violon"))
    monkeypatch.setattr(win.instrument_rules, "allowed", lambda e: {"one_line", e["name"]})
    win.read_command(win.project.pages[:1], stay=True)
    allowed, entry, remember, _noask, one_line, staves = win.reads[0][1]
    assert entry["name"] in allowed and one_line and not remember and staves is None
    assert "_part_objects" not in win.__dict__


def test_other_commands_go_to_recognition(win):
    win.read_command(win.project.pages[:1])
    assert win.gone and win.reads
