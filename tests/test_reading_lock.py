"""Changes made while pages are being read: only the pages being read or checked are locked (gui/reading_guard)."""
import copy

import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan.gui import reading_guard as G  # noqa: E402
from partiscan.gui import staff_reassign as SR  # noqa: E402
from partiscan.gui.background_read import BackgroundReader  # noqa: E402
from partiscan.model import BBox, Event, Measure  # noqa: E402
from tests.test_staff_reassign import NAMES, _staves, _step, main, win  # noqa: E402,F401


@pytest.fixture
def reading(win, monkeypatch):  # noqa: F811
    """Page 1 read and checked, page 2 being checked."""
    bg = BackgroundReader(win.project, [])
    bg.current = [1]
    win._bg_steps, win._after_reading = [], []
    win.project._by_hand = set()
    win.editor.busy_pages = lambda: win.bg.busy() if win.bg is not None else set()
    win.bg = bg
    yield win
    win.bg = None
    win._bg_steps, win._after_reading = [], []


def _rows(w, r, **change):
    """Rows of the instruments panel of system r; change: {name: staves}."""
    counts = w._system_counts(r)[0]
    return [(q, q.full_name(), change.get(q.name, counts.get(k, 0)), None)
            for k, q in enumerate(w.project.score.parts) if w.editor.divisi_root(q.name)[1] == 1]


def test_only_the_pages_being_read_are_busy(win):  # noqa: F811
    a, b = win.project.score.pages
    b.manual_staves = [[0, 10, 100, 50]]
    b.reread = {"kind": "staves"}
    bg = BackgroundReader(win.project, [a, b])
    assert bg.busy() == set() and bg.pending() == {0, 1}
    bg.first = False
    with bg.edit(1) as ok:
        assert ok
    batch = bg._next_batch()
    assert bg.busy() == {p.index for p in batch}
    with bg.edit(batch[0].index) as ok:
        assert not ok
    # what was set by hand while the page waited is what its reading uses
    if b in batch:
        assert b.read_struct["added"] == [[0, 10, 100, 50]] and b.reread == {}
    bg.release([p.index for p in batch])
    assert not bg.busy()


def test_nothing_from_corrections_while_reading(reading, monkeypatch):
    w = reading
    shown = []
    monkeypatch.setattr(w, "_popup", lambda *a: shown.append(a))
    monkeypatch.setattr(w, "_make_system_dialog", lambda *a: shown.append(a))
    said = []
    monkeypatch.setattr(type(w.statusBar()), "showMessage", lambda _s, text, *a: said.append(text))
    w._part_context(0, 1)
    w.system_instruments(1)
    assert not shown and said == [G.NAMES_LATER] * 2
    p = w.project.score.parts
    assert SR.apply(w, p[2], p[1], (1, 1)) is False
    assert _staves(w, 1) == ["Flûte", "Clarinette", "Violon 1", "Alto"]


def test_the_locked_page_is_out_of_the_panel(reading):
    w = reading
    assert G.free_systems(w) == [(0, 0), (1, 1)]
    dlg = w._make_system_dialog(3)
    assert dlg.systems == [(0, 0), (1, 1)] and dlg.k == 0
    dlg.deleteLater()
    assert w._apply_system((2, 2), _rows(w, (2, 2), Clarinette=0, Hautbois=1), False) == G.PAGE_BUSY
    assert _staves(w, 2) == ["Flûte", "Clarinette", "Violon 1", "Alto"] and not w.editor.undo_stack
    assert w._similar_systems((1, 1), "all") == []


def test_change_reaches_the_page_once_checked(reading):
    w = reading
    assert w._apply_system((1, 1), _rows(w, (1, 1), Clarinette=0, Hautbois=1), False) == ""
    new = ["Flûte", "Hautbois", "Violon 1", "Alto"]
    assert _staves(w, 1) == new and _step(w, "Hautbois", 1) == "E"
    assert _staves(w, 2) == ["Flûte", "Clarinette", "Violon 1", "Alto"]
    w.bg.release([1])
    assert G.apply_follow(w, {1}) == 1
    assert _staves(w, 2) == new and _step(w, "Hautbois", 2) == "E"
    assert _staves(w, 3) == ["Flûte", "Clarinette", "Violon 1", "Violon 2", "Alto"]   # (another number of staves)
    # undone: nothing left to follow
    w.undo()
    assert not w.project.score.ui_state.get(G.FOLLOW) and "Clarinette" in _staves(w, 1)


def test_new_instrument_does_not_shift_the_following_systems(win):  # noqa: F811
    rows = _rows(win, (1, 1), Clarinette=0)
    rows.insert(2, (None, "Tuba", 1, win.project.score.parts[1]))
    assert win._apply_system((1, 1), rows, False) == ""
    assert _staves(win, 1) == ["Flûte", "Tuba", "Violon 1", "Alto"] == _staves(win, 2)


def test_check_finds_the_instruments_by_themselves(win):  # noqa: F811
    # an instrument is created while a copy of the score is being checked, and the check adds a measure
    pr = win.project
    checked = copy.deepcopy(pr.score)
    for p in checked.parts:
        m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)],
                    bbox=BBox(page=1, x=700, y=100, w=50, h=80))
        m._homr_after = p.measures[2].id
        p.measures.insert(3, m)
    want = {p.id: [m.id for m in p.measures] for p in checked.parts}
    win.editor.insert_part(1, "Tuba", like=0)
    pr.apply_homr(checked, [1], merge_parts=False)
    assert {len(p.measures) for p in pr.score.parts} == {5}
    for p in pr.score.parts:
        if p.id in want:
            assert [m.id for m in p.measures] == want[p.id]
    tuba = next(p for p in pr.score.parts if p.name == "Tuba")
    assert [m.number for m in tuba.measures] == [m.number for m in pr.score.parts[0].measures]


def test_list_of_the_instruments_changed_at_the_end(reading, monkeypatch):
    from partiscan.gui import dialogs
    w = reading
    sc = w.project.score
    w.editor.insert_part(1, "Tuba", like=0)
    names = [p.name for p in sc.parts]
    refused = []
    monkeypatch.setattr("partiscan.gui.main_window.QMessageBox.warning", lambda *a, **k: refused.append(a))
    assert not w.merge_instruments(sc.parts[3], sc.parts[2])     # (both on page 1: said at once)
    assert len(refused) == 1 and not w._after_reading
    monkeypatch.setattr(dialogs, "ask_part", lambda _w, name, *a, **k: ("Piccolo", *a[:5]))
    w.edit_part(0)
    monkeypatch.setattr(dialogs, "ask_part", lambda _w, name, *a, **k: (name + " 2", *a[:5]))
    w.edit_part(0)      # (opened again: with what was chosen)
    assert not w.merge_instruments(sc.parts[3], sc.parts[1])
    assert [p.name for p in sc.parts] == names and len(w._after_reading) == 2
    w.bg = None
    monkeypatch.setattr(w, "_instruments_changed", lambda: None)
    G.run_deferred(w)
    now = [p.name for p in w.project.score.parts]
    assert now[0] == "Piccolo 2" and "Tuba" not in now and not w._after_reading


def test_order_of_the_panel_kept_for_the_end(reading, monkeypatch):
    w = reading
    rows = _rows(w, (1, 1))
    rows[1], rows[2] = rows[2], rows[1]      # Clarinette above Hautbois
    assert w._apply_system((1, 1), rows, False) == ""
    assert [p.name for p in w.project.score.parts] == list(NAMES) and len(w._after_reading) == 1
    w.bg = None
    monkeypatch.setattr(w, "_instruments_changed", lambda: None)
    G.run_deferred(w)
    assert [p.name for p in w.project.score.parts][:3] == ["Flûte", "Clarinette", "Hautbois"]


def test_waiting_page_corrected_and_undone(reading):
    w = reading
    page = w.project.score.pages[1]
    page.read = False
    w.bg.current, w.bg._queue = [], [page]
    w._read_state = {1: copy.deepcopy(page.__dict__)}
    assert G.view_of(w, page) == "wait"
    with G.structure_edit(w, page, "Portée ajoutée") as ok:
        assert ok
        page.manual_staves = [[0, 10, 100, 50]]
    assert w._read_state[1]["manual_staves"] == [[0, 10, 100, 50]]     # (reading stopped: not lost)
    w.undo()
    assert not page.manual_staves and not w._read_state[1]["manual_staves"]
    w.redo()
    assert page.manual_staves
    w.bg.current, w.bg._queue = [1], []
    assert G.view_of(w, page) == "watch" and G.undo_refused(w, False)
    w.undo()
    assert page.manual_staves
    with G.structure_edit(w, page, "Portée ajoutée") as ok:
        assert not ok


def test_reading_steps_are_undone_after_the_reading(reading):
    w = reading
    w.editor._snapshot("Lecture de la page 1")
    w._bg_steps.append(w.editor.undo_stack[-1])
    w.undo()
    assert len(w.editor.undo_stack) == 1
    w.bg = None
    w.undo()
    assert not w.editor.undo_stack


def test_pages_read_while_the_window_of_an_instrument_is_open(reading, monkeypatch):
    """The list of the panel is not built again under the window: the instrument being set was no longer in it (error
    "Internal C++ object already deleted")."""
    from PySide6.QtCore import QEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from partiscan.gui import dialogs
    w = reading
    dlg = w._make_system_dialog(0)
    monkeypatch.setattr(w, "mode", "structure", raising=False)
    monkeypatch.setattr(w.structure_pane, "dialog", dlg)
    monkeypatch.setattr(G, "view_of", lambda *_a: "systems")
    loads = []
    real = dlg._load
    monkeypatch.setattr(dlg, "_load", lambda: (loads.append(1), real())[1])

    def answer(_w, name, *a, **k):
        w.editor.insert_part(0, "Tuba", like=0)      # an instrument found by the pages just inserted
        w._structure_follow([1])
        QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        QTest.qWait(150)
        assert not loads
        return ("Piccolo", *a[:5])
    monkeypatch.setattr(dialogs, "ask_part", answer)
    card = next(c for o, c in dlg.rows if o is not None and o.name == "Flûte")
    dlg._edit(card)
    assert [o["label"] for o in w._after_reading] == ["« Flûte » devient « Piccolo »"]
    QTest.qWait(300)
    assert loads == [1] and "Tuba" in [o.name for o, _c in dlg.rows]
    dlg.deleteLater()


def test_the_instrument_set_is_the_one_of_the_window(win, monkeypatch):  # noqa: F811
    """The reading ends while the window is open and adds an instrument above: the name goes to the instrument
    chosen, not to the one that took its rank."""
    from partiscan.gui import dialogs
    w = win
    ident = w.project.score.parts[1].id

    def answer(_w, name, *a, **k):
        w.editor.insert_part(0, "Tuba", like=0)
        return ("Cor anglais", *a[:5])
    monkeypatch.setattr(dialogs, "ask_part", answer)
    monkeypatch.setattr(w, "_refresh_or_panel", lambda: None)
    w.edit_part(1)
    assert G.part_of(w, ident).name == "Cor anglais"
    assert [p.name for p in w.project.score.parts][:2] == ["Tuba", "Flûte"]


@pytest.mark.parametrize("kind", ["window", "menu"])
def test_panel_not_built_again_under_what_it_opened(win, monkeypatch, kind):  # noqa: F811
    """Enlarged staff of the "Undetected instruments" tab, menu of an instrument…: the panel waits until it is closed."""
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QMenu, QWidget
    w = win
    pane = w.structure_pane
    built = []
    monkeypatch.setattr(w, "_build_structure", lambda: built.append(1))
    child = QWidget(pane)
    top = QDialog(child) if kind == "window" else QMenu(child)
    if kind == "window":
        top.setModal(True)
        top.show()
    else:
        top.addAction("x")
        top.popup(child.mapToGlobal(child.rect().center()))
    w._enter_structure()
    w._enter_structure()
    QTest.qWait(150)
    assert not built
    top.close()
    QTest.qWait(250)
    assert built
    built.clear()
    w._enter_structure()      # nothing displayed over it: at once
    assert built == [1]
    top.deleteLater()
    child.deleteLater()
