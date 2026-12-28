"""Instruments managed in the overview: order, merge with a neighbour, keys in the cells, names."""
import numpy as np
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan.gui.merge_dialog import MergeDialog, merge_label, same_instrument  # noqa: E402
from partiscan.gui.overview import _Grid, overview_data  # noqa: E402
from partiscan.gui.system_instruments import SystemInstrumentsDialog  # noqa: E402
from partiscan.model import BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, renumber  # noqa: E402

# instrument, systems (one per page) where it has a staff, from top to bottom
PARTS = (("Flûte", "Flute", (0, 1)), ("Flûte", "Flute", (2, 3)), ("Cor", "Horn", (0, 1, 2, 3)), ("Alto", "Viola", (0, 1, 2, 3)),
         ("Triangle", "Triangle", ()))


def _score():
    sc = Score(kind="score")
    for k, (name, ins, on) in enumerate(PARTS):
        p = Part(id=f"P{k}", name=name, instrument=ins)
        for mi in range(4):
            m = Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                        clef=Clef("G", 2) if mi == 0 else None, new_system=mi > 0, new_page=mi > 0)
            m.events = [Event(duration_type="whole", notes=[Note(pitch=Pitch("E", 4))])]
            if mi in on:
                m.bbox = BBox(page=mi, x=100, y=100 + 200 * k, w=500, h=80)
            p.measures.append(m)
        sc.parts.append(p)
    renumber(sc)
    sc.pages = [PageImage(index=i, source="s.pdf", image_file=f"p{i}.png", read=True, width=1000, height=2000)
                for i in range(4)]
    return sc


@pytest.fixture(scope="module")
def main():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


@pytest.fixture
def win(main, monkeypatch):
    monkeypatch.setattr(main.project, "score", _score())
    monkeypatch.setattr(main.editor, "score", main.project.score)
    monkeypatch.setattr(main.editor, "undo_stack", [])
    monkeypatch.setattr(main.editor, "redo_stack", [])
    monkeypatch.setattr(type(main.project), "load_page_gray",
                        lambda self, *a, **k: np.full((2000, 1000), 255, np.uint8))
    monkeypatch.setattr(main, "refresh_pages", lambda *a, **k: None)
    monkeypatch.setattr(main, "_kept_counts", {}, raising=False)
    monkeypatch.setattr(SystemInstrumentsDialog, "AUTO_MS", 10 ** 6)
    main._sys_keys_memo = main._sys_group = main._pre_group = None
    yield main
    main._sys_keys_memo = main._sys_group = main._pre_group = None


def _names(win):
    return [p.id for p in win.project.score.parts]


def test_order_follows_the_pages(win):
    sc = win.project.score
    flute, flute2, horn, viola, tri = sc.parts
    assert win.order_conflict(viola, horn) == (0, horn) and not win.move_instrument(viola, horn)
    assert win.order_conflict(flute, None)[1] is horn
    assert win.move_instrument(tri, flute) and _names(win) == ["P4", "P0", "P1", "P2", "P3"]
    assert win.move_instrument(flute2, flute) and _names(win) == ["P4", "P1", "P0", "P2", "P3"]   # (never together)
    win.editor.undo()
    win.editor.undo()
    assert _names(win) == ["P0", "P1", "P2", "P3", "P4"]


def test_merge_with_a_neighbour(win):
    sc = win.project.score
    assert win.merge_instruments(sc.parts[0], sc.parts[1])
    sc = win.project.score
    assert _names(win) == ["P0", "P2", "P3", "P4"] and all(m.bbox is not None for m in sc.parts[0].measures)
    assert win.editor.undo_stack[-1][0] == "Fusion d'instruments"


def test_same_instrument_and_menu_text():
    assert same_instrument(("Flute", "Flûte 1"), ("Flute", "Flûte")) and not same_instrument(("Flute", "x"), ("Piccolo", "x"))
    assert same_instrument(("", "Buveur 1"), ("", "buveur 2")) and not same_instrument(("", ""), ("", ""))
    assert merge_label("next", "Flûte", []).endswith("suivant : Flûte…")
    assert merge_label("previous", "Flûte", [2, 4]).endswith("(ensemble page 3, 5)")


def test_keys_at_the_start_and_at_each_change(win):
    from partiscan import dictionaries as dic, tones as T
    horn = win.project.score.parts[2]
    horn.instrument_key, horn.transpose_chromatic, horn.transpose_diatonic = "D", *dic.transposition_of("D", 0)
    horn.measures[2].tone = T.ensure_tone(horn, {"key": "G", "octave": 0})
    d = overview_data(win)
    assert d["tones"] == {(2, 0): ("Ré", False), (2, 2): ("Sol", True)} and d["ton"][2] == "en Ré / Sol" and not d["ton"][3]
    g = _Grid()
    g.set_data(d)
    g.grab()
    g.deleteLater()


def test_names_column_of_the_grid(win):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    g = _Grid()
    g.set_data(overview_data(win))
    got = []
    g.row_edit.connect(lambda r: got.append(("edit", r)))
    g.row_menu.connect(lambda r, _p: got.append(("menu", r)))
    g.clicked.connect(lambda r, k: got.append((r, k)))
    y = g.HEAD_H + g.ROW_H + 10
    x = g.NAME_W - 8 - 2 * g.TOOL_W
    for px in (x + 5, x + g.TOOL_W + 5):
        QTest.mouseClick(g, Qt.LeftButton, Qt.NoModifier, QPoint(px, y))
    QTest.mouseClick(g, Qt.RightButton, Qt.NoModifier, QPoint(60, y))
    QTest.mouseClick(g, Qt.LeftButton, Qt.NoModifier, QPoint(60, y))   # neither moved nor ticked
    QTest.mouseClick(g, Qt.LeftButton, Qt.NoModifier, g.cell_rect(1, 2).center())
    assert got == [("edit", 1), ("menu", 1), ("menu", 1), (1, 2)]
    g.deleteLater()


def test_dialog_keeps_the_one_that_plays_most(win):
    d = MergeDialog(None, [("Flûte", "#2e9d55", [0]), ("Flûte", "#2e9d55", [1, 2])], 60)
    d.show()
    assert d.kept() == 1 and d.area.horizontalScrollBar().maximum() > 0
    d.hide()
    d.deleteLater()


def test_new_name_followed_by_the_divisi_and_the_pages(win):
    sc, ed = win.project.score, win.editor
    ed.divisi_part(3, 2)
    assert sc.parts[4].name == "Alto div. 2"
    sc.pages[0].forced_systems = [[0, ["Flûte", "Cor", "Alto"]]]
    assert ed.set_part(3, "Viole", 0, 0)
    assert [p.name for p in sc.parts[3:5]] == ["Viole", "Viole div. 2"]
    assert sc.pages[0].forced_systems == [[0, ["Flûte", "Cor", "Viole"]]]
    ed.undo()
    assert win.project.score.pages[0].forced_systems == [[0, ["Flûte", "Cor", "Alto"]]]


def test_role_label_shown_before_the_instrument(win):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    sc = win.project.score
    sc.parts[3].display_label = "Le Duc"
    d = overview_data(win)
    assert d["labels"][2:4] == ["Cor", "Le Duc (Alto)"] and d["rows"][3][0] == "Alto"
    g = _Grid()
    g.set_data(d)
    assert g._name_texts(3) == ("Le Duc", "(Alto)") and g._name_texts(2)[0] == "Cor" and g.NAME_W == _Grid.NAME_W
    g.grab()
    # long role: wider column, the buttons follow
    sc.parts[3].display_label = "Le Grand Chambellan de la Cour"
    g.set_data(overview_data(win))
    assert _Grid.NAME_W < g.NAME_W <= _Grid.NAME_W + 110
    got = []
    g.row_edit.connect(got.append)
    QTest.mouseClick(g, Qt.LeftButton, Qt.NoModifier,
                     QPoint(g.NAME_W - 8 - 2 * g.TOOL_W + 5, g.HEAD_H + 3 * g.ROW_H + 10))
    assert got == [3]
    g.deleteLater()
