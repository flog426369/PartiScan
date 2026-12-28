"""Corrections mode, right-click on the name of an instrument: the staff goes to a free neighbouring instrument."""
import copy

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan.gui import staff_reassign as SR  # noqa: E402
from partiscan.model import BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, renumber  # noqa: E402

NAMES = ("Flûte", "Hautbois", "Clarinette", "Basson", "Violon 1", "Violon 1 div. 2", "Violon 2", "Alto")
# staves printed on each system
SYSTEMS = (NAMES[:5] + NAMES[6:], ("Flûte", "Clarinette", "Violon 1", "Alto"), ("Flûte", "Clarinette", "Violon 1", "Alto"),
           ("Flûte", "Clarinette", "Violon 1", "Violon 2", "Alto"))
STEPS = "CDEFGABC"


def _score():
    sc = Score(kind="score")
    for k, name in enumerate(NAMES):
        p = Part(id=f"P{k}", name=name, labels=[name])
        for mi, shown in enumerate(SYSTEMS):
            m = Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                        clef=(Clef("F", 4) if name == "Basson" else Clef("G", 2)) if mi == 0 else None, new_system=mi > 0)
            if name in shown:
                m.events.append(Event(duration_type="whole", notes=[Note(pitch=Pitch(STEPS[k], 4))]))
                row = shown.index(name)
                m.bbox = BBox(page=mi // 2, x=100, y=100 + 1000 * (mi % 2) + 120 * row, w=500, h=80)
                m.staff_index = row
            else:
                m.events.append(Event(kind="rest", duration_type="whole", measure_rest=True))
            p.measures.append(m)
        sc.parts.append(p)
    renumber(sc)
    sc.pages = [PageImage(index=i, source="s.pdf", image_file=f"p{i}.png", read=True, width=1000, height=2000) for i in range(2)]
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
    monkeypatch.setattr(main, "refresh_pages", lambda *a, **k: None)
    monkeypatch.setattr(main, "refresh", lambda *a, **k: None)
    main._sys_keys_memo = main._sys_group = None
    yield main
    main._sys_keys_memo = main._sys_group = None


def _staves(win, m):
    return [win.project.score.parts[i].name for i in win.editor.system_staves(m, m)]


def _step(win, name, m):
    p = next(q for q in win.project.score.parts if q.name == name)
    e = p.measures[m].events[0]
    return e.notes[0].pitch.step if e.kind != "rest" else None


def _free(win, name, m):
    before, after = win.editor.free_neighbours(NAMES.index(name), m, m)
    return [NAMES[k] for k in before], [NAMES[k] for k in after]


def _menu(win, name, m, monkeypatch):
    got = []
    monkeypatch.setattr(win, "_popup", got.append)
    win._part_context(NAMES.index(name), m)
    return got[0]


def _texts(menu):
    return [a.text() for a in menu.actions() if a.text() and not a.isSeparator()]


def test_free_instruments_up_to_the_neighbours(win):
    assert _free(win, "Clarinette", 1) == (["Hautbois"], ["Basson"])
    assert _free(win, "Alto", 1) == (["Violon 1 div. 2", "Violon 2"], [])
    assert _free(win, "Clarinette", 0) == ([], [])
    assert win.editor.free_neighbours(NAMES.index("Basson"), 1, 1) == ([], [])   # no staff on this system


def test_extra_staff_of_a_section_needs_the_section(win):
    assert _free(win, "Violon 1", 1) == (["Basson"], ["Violon 2"])
    win.editor.reassign_staff(NAMES.index("Alto"), NAMES.index("Violon 2"), 1, 1)
    assert _free(win, "Violon 2", 1) == (["Violon 1 div. 2"], ["Alto"])


def test_menu_shows_the_order_of_the_score(win, monkeypatch):
    menu = _menu(win, "Clarinette", 1, monkeypatch)
    assert _texts(menu) == ["Hautbois", "Clarinette", "Basson", "Instruments du système…", "Modifier l'instrument…"]
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["Clarinette"]


def test_menu_without_free_instrument(win, monkeypatch):
    assert "Aucun instrument libre juste avant ou après" in _texts(_menu(win, "Clarinette", 0, monkeypatch))


def test_staff_moved_with_its_notes_and_following_systems(win, monkeypatch):
    menu = _menu(win, "Clarinette", 1, monkeypatch)
    next(a for a in menu.actions() if a.text() == "Basson").trigger()
    assert _staves(win, 1) == ["Flûte", "Basson", "Violon 1", "Alto"]
    assert (_step(win, "Basson", 1), _step(win, "Clarinette", 1), _step(win, "Flûte", 1)) == ("E", None, "C")
    assert _staves(win, 2) == ["Flûte", "Basson", "Violon 1", "Alto"]      # same staves: follows
    assert _staves(win, 3) == ["Flûte", "Clarinette", "Violon 1", "Violon 2", "Alto"]   # another number: left as it is
    assert _staves(win, 0) == [n for n in NAMES if n != "Violon 1 div. 2"]
    # the bassoon keeps its own clef after the passage, and has the one that was read during it
    sc = win.project.score
    bn = sc.parts[NAMES.index("Basson")]
    assert sc.attributes_at(bn, 1)[0].sign == "G" and sc.attributes_at(bn, 3)[0].sign == "F"
    assert win.editor.selected_part() == NAMES.index("Basson")


def test_one_undo_step(win):
    before = copy.deepcopy([[m.events[0].kind for m in p.measures] for p in win.project.score.parts])
    assert SR.apply(win, NAMES.index("Clarinette"), "P1", (1, 1))
    assert len(win.editor.undo_stack) == 1
    win.editor.undo()
    assert [[m.events[0].kind for m in p.measures] for p in win.project.score.parts] == before
    assert _staves(win, 1) == list(SYSTEMS[1]) == _staves(win, 2)


def test_instrument_taken_meanwhile_is_refused(win):
    assert not SR.apply(win, NAMES.index("Clarinette"), "P0", (1, 1))      # the flute has a staff here
    assert not win.editor.undo_stack


def test_window_still_offered_for_a_staff_not_printed(win, monkeypatch):
    assert _texts(_menu(win, "Basson", 1, monkeypatch)) == ["Instruments du système…", "Modifier l'instrument…"]


def test_long_list_goes_to_a_submenu(win, monkeypatch):
    monkeypatch.setattr(SR, "NEAR", 0)
    monkeypatch.setattr(win.editor, "free_neighbours", lambda *a: ([], [1, 3]))
    menu = _menu(win, "Clarinette", 1, monkeypatch)
    sub = next(a.menu() for a in menu.actions() if a.menu())
    assert [a.text() for a in sub.actions()] == ["Hautbois", "Basson"]
