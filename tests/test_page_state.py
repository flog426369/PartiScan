"""State of a page (page_state): one single state per page, kept by the project file and by undo."""
import copy
import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

from partiscan import page_state as PS  # noqa: E402
from partiscan.model import Event, Measure, Note, PageImage, Part, Pitch, Score, StaffInfo  # noqa: E402


def _page(**kw):
    p = PageImage(source="s.pdf", index=kw.pop("index", 0), image_file=kw.pop("image_file", "p0.png"),
                  width=1000, height=1400, dpi=300)
    p.staff_space = 10.0
    for k, v in kw.items():
        assert hasattr(p, k), k
        setattr(p, k, v)
    return p


def _staff(system, mid):
    st = StaffInfo.__new__(StaffInfo)
    st.system, st.lines = system, [mid + 10 * d for d in (-2, -1, 0, 1, 2)]
    return st


# --------------------------------------------------------------- one line per state
@pytest.mark.parametrize("page, args, key", [
    ({}, {}, PS.READY),
    ({}, {"analysis": True}, PS.ANALYSIS),
    ({"prep_quality": "good"}, {}, PS.READY),
    ({"prep_quality": "poor"}, {}, PS.IMAGE),
    ({"prep_quality": "poor", "image_ok": True}, {}, PS.READY),
    ({"prep_quality": "poor", "uncertain_systems": [0]}, {}, PS.IMAGE),
    ({"confirm": ["x"]}, {}, PS.CONFIRM),
    ({"confirm": ["x"]}, {"single_part": True}, PS.READY),
    ({"read": True}, {}, PS.CLEAN),
    ({"read": True}, {"issues": 3}, PS.FIX),
    ({"read": True, "quality": "poor"}, {}, PS.CLEAN),
    ({"read": True, "uncertain_systems": [1]}, {"issues": 3}, PS.CONFIRM),
    ({"read": True, "source_dirty": True, "uncertain_systems": [1]}, {"issues": 3}, PS.REREAD),
    ({"source_dirty": True}, {}, PS.REREAD),                # page turned after its reading
    ({"read": True}, {"issues": 3, "part_page": True}, PS.USED),
    ({"read": True, "source_dirty": True}, {"queued": True}, PS.QUEUED),
    ({"read": True, "source_dirty": True}, {"reading": True, "queued": True}, PS.READING),
])
def test_state(page, args, key):
    assert PS.page_state(_page(**page), **args).key == key


def test_count_reasons_and_weak_scan():
    st = PS.page_state(_page(read=True, quality="poor"), 7)
    assert (st.key, st.count, st.weak) == (PS.FIX, 7, True)
    st = PS.page_state(_page(read=True, uncertain_systems=[2, 0]))
    assert st.reasons == ["Instruments à vérifier (systèmes 1, 3)"]
    assert all(k in PS.LABELS for k in PS.ORDER) and set(PS.ORDER) == set(PS.LABELS)


def test_next_page():
    st = {i: PS.PageState(k) for i, k in enumerate([PS.FIX, PS.CLEAN, PS.CONFIRM, PS.FIX])}
    assert PS.next_page(st, 0, (PS.FIX,)) == 3
    assert PS.next_page(st, 3, (PS.FIX,)) == 0          # from the start again
    assert PS.next_page(st, 0) == 2
    assert PS.next_page(st, 0, (PS.REREAD,)) is None


# --------------------------------------------------------------- structure changed after the reading
def _read_page():
    p = _page(read=True)
    p.staves = [_staff(0, 100), _staff(0, 200), _staff(1, 500), _staff(1, 600)]
    p.read_struct = PS.structure(p)
    return p


def test_structure_changed_then_put_back():
    p = _read_page()
    assert PS.structure_changes(p) == []
    p.manual_staves = [[50, 780, 900, 820]]
    assert PS.page_state(p).key == PS.REREAD
    assert PS.structure_changes(p) == ["1 portée(s) ajoutée(s)"]
    p.manual_staves = []
    assert PS.page_state(p).key == PS.CLEAN
    p.removed_staves = [[50, 580, 900, 620]]
    assert PS.structure_changes(p) == ["1 portée(s) supprimée(s)"]
    p.removed_staves = []
    p.manual_systems = [[80, 220], [480, 620]]          # same systems as those read
    assert PS.structure_changes(p) == []
    p.manual_systems = [[80, 620]]                      # merged
    assert PS.structure_changes(p) == ["Systèmes modifiés"]


def test_structure_compared_in_the_page_tab():
    p = _read_page()
    p.manual_systems = [[80, 620]]
    p.reread = {"kind": "", "n": 0, "struct": PS.structure(p)}
    assert PS.structure_changes(p) == []
    p.reread = {"kind": "systems", "n": 1, "struct": PS.structure(p)}
    assert PS.structure_changes(p) == ["Systèmes modifiés"]


# --------------------------------------------------------------- measures declared correct
def _score():
    sc = Score()
    ev = Event(kind="note", duration_type="quarter", notes=[Note(pitch=Pitch("C", 5, 0))])
    q = Part(name="Flûte")
    q.measures = [Measure(events=[ev])]
    sc.parts = [q]
    sc.pages = [_page(read=True), _page(index=1, image_file="p1.png")]
    return sc


def test_declared_correct_until_the_measure_changes():
    sc = _score()
    m = sc.parts[0].measures[0]
    assert PS.declare_ok(sc, m, ["range", "rhythm"]) == ["range"]   # the length is never declared correct
    assert PS.is_ok(sc, m, "range") and not PS.is_ok(sc, m, "rhythm")
    m.number = 45                                                   # moved, not changed
    assert PS.is_ok(sc, m, "range")
    m.events[0].notes[0].pitch.octave = 4
    assert not PS.is_ok(sc, m, "range")


# --------------------------------------------------------------- project file, undo
def test_saved_and_opened_again():
    sc = _score()
    m = sc.parts[0].measures[0]
    PS.declare_ok(sc, m, ["range"])
    p = sc.pages[1]
    p.prep_quality, p.confirm, p.keep = "poor", ["x"], True
    back = Score.from_dict(copy.deepcopy(sc.to_dict()))
    assert back.pages[1].prep_quality == "poor" and back.pages[1].confirm == ["x"] and back.pages[1].keep
    assert PS.is_ok(back, back.parts[0].measures[0], "range")
    assert PS.page_state(back.pages[1]).key == PS.IMAGE


def test_project_of_an_older_version():
    sc = _score()
    sc.pages[0].manual_systems = [[80, 620]]
    d = copy.deepcopy(sc.to_dict())
    d.pop("measures_ok", None)
    for pg in d["pages"]:
        for k in ("prep_quality", "image_ok", "confirm", "read_struct", "reread", "keep"):
            pg.pop(k, None)
    back = Score.from_dict(d)
    assert back.measures_ok == {}
    assert PS.page_state(back.pages[0]).key == PS.CLEAN             # nothing asked again
    assert PS.page_state(back.pages[1]).key == PS.READY


def test_undo_gives_the_marks_back():
    from partiscan.editing import Editor
    sc = _score()
    p = sc.pages[0]
    p.uncertain_systems = [0]
    ed = Editor(sc)
    ed._snapshot("Instruments du système", marks=True)
    p.uncertain_systems, p.checked_cells = [], [[-1, "*"]]
    ed.undo()
    assert p.uncertain_systems == [0] and p.checked_cells == []
    ed.redo()
    assert p.uncertain_systems == [] and p.checked_cells == [[-1, "*"]]


# --------------------------------------------------------------- reading stopped
def test_stopped_reading_keeps_the_previous_one():
    pytest.importorskip("PySide6")
    from partiscan.gui.main_window import MainWindow as MW
    a, b = _page(read=True, source_dirty=True, uncertain_systems=[0]), _page(index=1, image_file="b.png")
    c = _page(index=2, image_file="c.png", read=True, source_dirty=True)
    win = SimpleNamespace(bg=None, project=SimpleNamespace(pages=[a, b, c]))
    MW._keep_read_state(win, [a, b, c])
    for p in (a, b, c):
        p.read, p.source_dirty, p.uncertain_systems = True, False, []
    MW._give_back_read_state(win, {2})
    assert a.read and PS.page_state(a).key == PS.REREAD and a.uncertain_systems == [0]
    assert not b.read
    assert c.read and PS.page_state(c).key == PS.CLEAN              # this one was inserted


# --------------------------------------------------------------- Pages panel
def test_summary_and_badges():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QListWidget
    app = QApplication.instance() or QApplication([])
    from partiscan.gui import pages_panel as PP
    assert set(PP.STATE_LOOK) == set(PS.LABELS)
    w = QListWidget()
    d = PP.PageDelegate(w)
    for key, _text in PP.LEGEND_ITEMS:
        assert not PP.legend_pixmap(d, key).toImage().isNull()
    from partiscan.gui.score_panel import PagesSummary
    s = PagesSummary(d)
    s.set_states({0: PS.PageState(PS.CLEAN), 1: PS.PageState(PS.FIX, 4), 2: PS.PageState(PS.FIX, 1)})
    assert s.bar.counts == {PS.CLEAN: 1, PS.FIX: 2} and "1" in s.title.text()
    s.foot.deleteLater()
    s.deleteLater()
    w.deleteLater()
    app.processEvents()


# --------------------------------------------------------------- blue button
def _st(*keys):
    return {i: PS.PageState(k) for i, k in enumerate(keys)}


@pytest.mark.parametrize("mode, key, want", [
    ("source", PS.IMAGE, ("image", None)), ("structure", PS.IMAGE, ("image", None)),
    ("edition", PS.IMAGE, ("mode", "source")),
    ("source", PS.CONFIRM, ("mode", "structure")), ("structure", PS.CONFIRM, ("confirm", None)),
    ("source", PS.READY, ("mode", "structure")), ("structure", PS.READY, ("read", None)),
    ("source", PS.REREAD, ("reread", None)), ("structure", PS.REREAD, ("reread", None)),
    ("edition", PS.REREAD, ("mode", "structure")),
    ("edition", PS.FIX, ("issue", None)), ("structure", PS.FIX, ("mode", "edition")),
    ("structure", PS.CLEAN, ("mode", "export")), ("export", PS.FIX, ("none", None)), ("home", PS.FIX, ("none", None)),
])
def test_blue_button_deals_with_the_page(mode, key, want):
    assert PS.next_action(mode, _st(key), 0) == want


def test_blue_button_goes_on():
    assert PS.next_action("edition", _st(PS.CLEAN, PS.CLEAN, PS.FIX), 0) == ("page", 2)
    assert PS.next_action("structure", _st(PS.READY, PS.READY), 0, selection=2) == ("selection", 2)
    assert PS.next_action("structure", {}, -1) == ("none", None)


def test_blue_button_while_reading():
    # blocked by the reading: next page that can be dealt with, never the blocked action; a page already read and
    # checked can be confirmed meanwhile
    st = _st(PS.IMAGE, PS.READING, PS.REREAD, PS.FIX)
    assert PS.next_action("source", st, 0, busy=True) == ("page", 3)
    assert PS.next_action("structure", _st(PS.CONFIRM, PS.READING), 0, busy=True) == ("confirm", None)
    assert PS.next_action("edition", st, 3, busy=True) == ("issue", None)
    assert PS.next_action("structure", _st(PS.REREAD, PS.READING), 0, busy=True) == ("wait", None)
    assert PS.next_action("structure", _st(PS.READING, PS.READY), 1, busy=True) == ("read", None)


def test_pages_not_ready():
    st = _st(PS.READY, PS.CONFIRM, PS.IMAGE, PS.FIX)
    assert PS.not_ready(st, [3, 2, 1, 0]) == ([1], [2])
    assert PS.not_ready(st, [0, 3]) == ([], [])


@pytest.fixture(scope="module")
def win():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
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


def test_changing_page_confirms_nothing(win, monkeypatch):
    pages = [_page(index=i, image_file=f"p{i}.png", read=True, uncertain_systems=[0]) for i in range(3)]
    monkeypatch.setattr(win.project.score, "pages", pages)
    monkeypatch.setattr(win, "mode", "export")   # (no image to show here)
    win.current_page = pages[0]
    win._sync_page_to(1)
    assert win.current_page is pages[1]
    assert [PS.page_state(p).key for p in pages] == [PS.CONFIRM] * 3
    # the blue button confirms, and goes on to the next one to confirm
    shown = []
    monkeypatch.setattr(win, "show_page", lambda p, **k: shown.append(p.index))
    monkeypatch.setattr(win, "refresh_pages", lambda *a, **k: None)
    monkeypatch.setattr(win, "_page_undo", lambda *a, **k: None)
    win.confirm_page()
    assert [PS.page_state(p).key for p in pages] == [PS.CONFIRM, PS.CLEAN, PS.CONFIRM]
    assert shown == [2]
    win.current_page = None


def test_confirm_goes_from_system_to_system(win, monkeypatch):
    """Page with three systems, two of them to check: each one is confirmed when it has been seen."""
    pages = [_page(index=i, image_file=f"p{i}.png", read=True, uncertain_systems=u) for i, u in enumerate(([0, 2], [1], []))]
    monkeypatch.setattr(win.project.score, "pages", pages)
    d = SimpleNamespace(systems=[(0, k) for k in range(5)], k=0)      # (three on page 1, two on page 2)
    d._go = lambda k: setattr(d, "k", k)
    d._load = lambda: None
    shown = []
    for name, f in (("_sys_dialog", lambda: d), ("_pre_read_dialog", lambda: None), ("_leave_panel", lambda: None),
                    ("_system_page", lambda r: 0 if r[1] < 3 else 1), ("refresh_pages", lambda *a, **k: None),
                    ("_page_undo", lambda *a, **k: None), ("_refresh_checks", lambda: None),
                    ("_goto_system", lambda p, s: shown.append((p.index, s)))):
        monkeypatch.setattr(win, name, f)
    win.current_page = pages[0]
    win.confirm_page()
    assert d.k == 2 and pages[0].uncertain_systems == [2]
    win.confirm_page()
    assert not pages[0].uncertain_systems and shown == [(1, 1)]
    # nothing to confirm on the displayed page: simply the next system
    d.k = 0
    win.confirm_page()
    assert d.k == 1 and pages[1].uncertain_systems == [1]
    win.current_page = None


def test_legend_of_the_badges_on_the_pages(win, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidget, QListWidgetItem
    L = QListWidget()
    for i in range(3):
        it = QListWidgetItem(L)
        it.setData(Qt.UserRole, i)
        it.setData(Qt.UserRole + 2, {"prep": i == 0})
    monkeypatch.setattr(win.project.score, "pages", [_page(index=i, image_file="p.png") for i in range(3)])
    monkeypatch.setattr(win, "pages_list", L)
    d = win.page_delegate
    monkeypatch.setattr(d, "states", {0: PS.PageState(PS.CONFIRM, more=((PS.FIX, 3, ()),)), 1: PS.PageState(PS.CLEAN, weak=True),
                                      2: PS.PageState(PS.READY)})
    L.setRowHidden(2, True)
    monkeypatch.setattr(d, "show_prep", False)
    assert win.legend_kinds() == {"confirm", "fix", "clean", "weak"}
    monkeypatch.setattr(d, "show_prep", True)
    assert "prep" in win.legend_kinds()


def test_new_instrument_asks_nothing(win, monkeypatch):
    pages = [_page(index=i, image_file=f"p{i}.png", read=True) for i in range(3)]
    for p, lab in zip(pages, ("Harpe", "Harpe", "Violon")):
        st = _staff(0, 100)
        st.label = lab
        p.staves = [st]
    monkeypatch.setattr(win.project.score, "pages", pages)
    win.project.confirm_named(["Harpe"], (0,))
    assert [p.confirm for p in pages] == [[], ["Nouvel instrument : Harpe"], []]


def test_next_measure_stays_on_the_page_first(win, monkeypatch):
    box = lambda page: SimpleNamespace(page=page)   # noqa: E731
    part = SimpleNamespace(measures=[SimpleNamespace(bbox=box(m // 3)) for m in range(9)])   # 3 measures a page
    monkeypatch.setattr(win.project.score, "parts", [part])
    issues = [SimpleNamespace(part_index=0, measure_index=m, voice=1) for m in (7, 4, 1, 3)]
    monkeypatch.setattr(win, "_counted_issues", lambda: issues)
    monkeypatch.setattr(win, "current_page", SimpleNamespace(index=1))
    at = [None]
    monkeypatch.setattr(win.editor, "current", lambda: at[0])
    monkeypatch.setattr(win, "_select_measure", lambda p, m, v=1: at.__setitem__(0, (p, m, v)))
    seen = []
    for _ in range(3):
        win.next_issue_of_page()
        seen.append(at[0][1])
    assert seen == [3, 4, 7]   # page 2 first, then the next page
    monkeypatch.setattr(win, "current_page", SimpleNamespace(index=2))
    win.next_issue_of_page()
    assert at[0][1] == 1       # last one: from the first page
