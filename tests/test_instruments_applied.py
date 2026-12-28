"""Instruments of a system applied at once (no "Apply" button): undo steps, ticks kept, copy, before the reading."""
import copy

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan import page_state as PS  # noqa: E402
from partiscan.gui.system_instruments import SystemInstrumentsDialog  # noqa: E402
from partiscan.model import BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, renumber  # noqa: E402

NAMES = ("Violon", "Alto", "Violoncelle", "Flûte")


def _score():
    """4 systems of 3 staves, 2 on each page; the flute is only on a fifth system."""
    sc = Score(kind="score")
    for k, name in enumerate(NAMES):
        p = Part(id=f"P{k}", name=name)
        for mi in range(5):
            m = Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                        clef=Clef("G", 2) if mi == 0 else None, new_system=mi > 0)
            m.events.append(Event(duration_type="whole", notes=[Note(pitch=Pitch("E", 4))]))
            if (k < 3) == (mi < 4):
                m.bbox = BBox(page=mi // 2, x=100, y=100 + 1000 * (mi % 2) + 200 * k, w=500, h=80)
            p.measures.append(m)
        sc.parts.append(p)
    renumber(sc)
    sc.pages = [PageImage(index=i, source="s.pdf", image_file=f"p{i}.png", read=True, width=1000, height=2000) for i in range(3)]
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
    monkeypatch.setattr(SystemInstrumentsDialog, "AUTO_MS", 10 ** 6)   # applied by flush() in these tests
    main._sys_keys_memo = main._sys_group = main._pre_group = None
    yield main
    main._sys_keys_memo = main._sys_group = main._pre_group = None


@pytest.fixture
def dlg(win):
    d = win._make_system_dialog(0)
    yield d
    d.discard()
    d.deleteLater()


def _names(win, m):
    return [win.project.score.parts[i].name for i in win.editor.system_staves(m, m)]


def _tick(d, **counts):
    for o, c in d.rows:
        if o is not None and o.name in counts:
            c.set_count(counts[o.name])
    d._changed()


def test_applied_as_soon_as_the_number_matches(win, dlg):
    _tick(dlg, Violon=0)
    assert not dlg.flush()                     # 2 staves for 3: nothing applied
    assert _names(win, 0) == ["Violon", "Alto", "Violoncelle"] and not win.editor.undo_stack
    _tick(dlg, Flûte=1)
    assert dlg.flush()
    assert _names(win, 0) == ["Alto", "Violoncelle", "Flûte"]


def test_one_undo_step_for_a_system(win, dlg):
    _tick(dlg, Violon=0, Flûte=1)
    dlg.flush()
    _tick(dlg, Alto=0, Violon=1)
    dlg.flush()
    assert _names(win, 0) == ["Violon", "Violoncelle", "Flûte"]
    assert len(win.editor.undo_stack) == 1
    _tick(dlg, Alto=1, Flûte=0)                # as at the start: nothing to undo any more
    dlg.flush()
    assert _names(win, 0) == ["Violon", "Alto", "Violoncelle"] and not win.editor.undo_stack


def test_another_step_once_the_system_was_left(win, dlg):
    _tick(dlg, Violon=0, Flûte=1)
    dlg.flush()
    dlg.leave()
    _tick(dlg, Violon=1, Alto=0)
    dlg.flush()
    assert len(win.editor.undo_stack) == 2
    win.editor.undo()
    assert _names(win, 0) == ["Alto", "Violoncelle", "Flûte"]


def test_ticks_kept_when_the_number_does_not_match(win, dlg):
    page = win.project.pages[0]
    _tick(dlg, Violon=0)
    dlg._go(1)
    assert _names(win, 0) == ["Violon", "Alto", "Violoncelle"]
    assert PS.page_state(page).key == PS.CONFIRM
    assert page.confirm == ["Portées mal attribuées (système 1)"]
    dlg._go(0)                                 # found again
    assert dlg.dirty and [c.count() for _o, c in dlg.rows] == [0, 1, 1, 0]
    _tick(dlg, Flûte=1)
    dlg.flush()
    assert page.confirm == [] and _names(win, 0) == ["Alto", "Violoncelle", "Flûte"]


def test_reason_of_an_earlier_session_removed(win, dlg):
    page = win.project.pages[0]
    page.confirm = ["Portées mal attribuées (système 1)", "autre"]
    _tick(dlg, Violon=0, Flûte=1)
    dlg.flush()
    assert page.confirm == ["autre"]


def test_copy_has_its_own_undo(win, dlg):
    _tick(dlg, Violon=0, Flûte=1)
    dlg.flush()
    after = _names(win, 0)
    before = [_names(win, m) for m in range(1, 4)]
    assert dlg.same == {"page": 1, "after": 3, "all": 3}
    n = len(win.editor.undo_stack)
    dlg.copy_to("all")
    assert [_names(win, m) for m in range(4)] == [after] * 4
    assert PS.page_state(win.project.pages[1]).key == PS.CONFIRM   # no name read there
    win.editor.undo()
    assert len(win.editor.undo_stack) == n
    assert [_names(win, m) for m in range(4)] == [after] + before


def test_settings_before_the_reading(win):
    pages = win.project.pages
    pages[1].read = False
    kept = copy.deepcopy(pages[1].forced_systems)
    win.store_forced(1, {0: ["Violon", "Alto"]})
    win.store_forced(1, {0: ["Violon", "Flûte"]})
    assert pages[1].forced_systems == [[0, ["Violon", "Flûte"]]]
    assert len(win.editor.undo_stack) == 1     # same system: a single step
    win.store_forced(1, {1: ["Alto"]})
    assert len(win.editor.undo_stack) == 2
    win.editor.undo()
    win.editor.undo()
    assert (win.project.pages[1].forced_systems or []) == (kept or [])


def test_a_view_drawn_again_keeps_the_panels(win, monkeypatch):
    monkeypatch.setattr(win, "mode", "structure")
    monkeypatch.setattr(win, "_in_refresh", False, raising=False)
    opened = []
    monkeypatch.setattr(win, "_enter_structure", lambda: opened.append(1))
    monkeypatch.setattr(win, "refresh", lambda **k: win.show_page(None, keep_view=True))
    from PySide6.QtWidgets import QApplication
    win._refresh_view()                        # window resized, zoom
    QApplication.processEvents()
    assert not opened
    win.refresh()
    QApplication.processEvents()
    assert opened


def test_read_button_with_the_instruments_of_the_full_score(win, monkeypatch):
    """First reading: "Read N pages" takes the instruments panel as it is and reads."""
    from partiscan.gui.system_instruments import ScoreInstrumentsDialog
    win.project.score.parts = []
    for p in win.project.pages:
        p.read = False
    d = ScoreInstrumentsDialog.__new__(ScoreInstrumentsDialog)
    done = []
    monkeypatch.setattr(ScoreInstrumentsDialog, "__init__", lambda self: None)
    monkeypatch.setattr(ScoreInstrumentsDialog, "_layout_apply", lambda self, k, rows, allp: done.append("applied") or "")
    monkeypatch.setattr(ScoreInstrumentsDialog, "accept", lambda self: done.append("read"))
    monkeypatch.setattr(ScoreInstrumentsDialog, "leave", lambda self: None)
    d._page, d.rows = 0, []
    monkeypatch.setattr(win.structure_pane, "dialog", d)
    monkeypatch.setattr(win, "_ask_not_ready", lambda todo: list(todo))
    win.structure_launch()
    assert done == ["applied", "read"]


def test_model_page_kept_for_the_reading(win):
    """Ticks of the first music page: taken as they are by its reading, undone with one Ctrl+Z."""
    win.store_first_instruments(0, 2, ["a", "b"], [0], {1: ["Violon", "Alto"]})
    assert win.project.pages[0].forced_systems == [[1, ["Violon", "Alto"]]]
    assert len(win.editor.undo_stack) == 1
    win.editor.undo()
    assert not win.project.pages[0].forced_systems


def test_score_copied_while_it_is_displayed(monkeypatch):
    from partiscan.project import Project
    real, tries = copy.deepcopy, []

    def busy(x, *a):
        tries.append(1)
        if len(tries) < 3:
            raise RuntimeError("dictionary changed size during iteration")
        return real(x, *a)
    pr = Project.__new__(Project)
    pr.score = _score()
    monkeypatch.setattr(copy, "deepcopy", busy)
    q = pr.homr_prepare()
    assert len(tries) == 3 and q.score is not pr.score and len(q.score.parts) == len(NAMES)


def test_choice_found_again_once_the_reading_named_the_staff():
    """"Portée 1" named "Flûte 1" by the reading: the instruments set by hand still apply."""
    from types import SimpleNamespace
    from partiscan.layout import PartSpec
    from partiscan.omr.engine import _forced_plan
    page = SimpleNamespace(forced_systems=[[0, ["Portée 1", "Oboe"]]])
    specs = [PartSpec("Flûte", "1", "Flute", was="Portée 1"), PartSpec("Piccolo"), PartSpec("Oboe")]
    plan = _forced_plan(page, 0, [4, 5], specs, 3)
    assert [plan[k][0][0][0] for k in (4, 5)] == [0, 2]


def test_copy_by_names_to_systems_with_other_staves(win, dlg):
    """The third and fourth systems lose a staff: they are not "similar" any more, their names decide."""
    from partiscan.model import StaffInfo
    sc = win.project.score
    for pg in sc.pages[:2]:
        for s in range(2):
            for lb in ("Fl.", "Br.", "Vcl."):
                pg.staves.append(StaffInfo(lines=[1.0, 2.0, 3.0, 4.0, 5.0], x0=0, x1=500, system=s, part_index=0, label=lb))
    for k in range(3):
        for mi in range(4):
            sc.parts[k].measures[mi].staff_index = 3 * (mi % 2) + k
    for mi in (2, 3):
        sc.parts[1].measures[mi].bbox = None
    _tick(dlg, Violon=0, Flûte=1)               # the flute goes under the others: put back on the first staff
    dlg.flush()
    win._apply_and_verify((0, 0), [(sc.parts[3], "Flûte", 1, None)] + [(sc.parts[k], NAMES[k], int(k > 0), None)
                                                                      for k in range(3)], "")
    win._sys_keys_memo = None
    assert win._staff_labels((0, 0)) == ["Fl.", "Br.", "Vcl."] and _names(win, 0) == ["Flûte", "Alto", "Violoncelle"]
    assert win._copy_counts((0, 0)) == {"page": 1, "after": 3, "all": 3}
    before = [_names(win, m) for m in range(4)]
    n = len(win.editor.undo_stack)
    dlg._load()
    assert dlg.copy_to("after")
    assert _names(win, 1) == ["Flûte", "Alto", "Violoncelle"]
    assert _names(win, 2) == _names(win, 3) == ["Flûte", "Violoncelle"]
    win.editor.undo()
    assert len(win.editor.undo_stack) == n and [_names(win, m) for m in range(4)] == before


def test_section_divided_up_to_six(win, dlg):
    """Slider of an instrument: 1 to 6 staves; a page read with more keeps them."""
    c = dlg.rows[0][1]
    assert c.slider.maximum() == 6
    c.set_count(6)
    assert c.count() == 6
    c.set_count(9)
    assert c.count() == 9
