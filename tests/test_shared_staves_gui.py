"""Two instruments grouped on one staff: instruments panel, overview, Corrections mode."""
import numpy as np
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan import shared_staves as S  # noqa: E402
from partiscan.gui.system_instruments import SystemInstrumentsDialog  # noqa: E402
from partiscan.model import BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, StaffInfo, renumber  # noqa: E402

NAMES = ("Alto", "Violoncelle", "Contrebasse")
LABELS = ("Br.", "Vcl. K.B.", "K.B.")


def _score():
    """4 systems of one measure, 2 on each page; the double bass only has a staff on the last one."""
    sc = Score(kind="score")
    sc.pages = [PageImage(index=i, source="s.pdf", image_file=f"p{i}.png", read=True, width=1000, height=2000)
                for i in range(2)]
    for k, name in enumerate(NAMES):
        p = Part(id=f"P{k}", name=name)
        for mi in range(4):
            here = k < 2 or mi == 3
            m = Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                        clef=Clef("F", 4) if mi == 0 else None, new_system=mi > 0)
            m.events = [Event(duration_type="whole", notes=[Note(pitch=Pitch("CDE"[k], 3))]) if here else
                        Event(kind="rest", duration_type="whole", measure_rest=True)]
            if here:
                y = 100 + 1000 * (mi % 2) + 200 * k
                m.bbox = BBox(page=mi // 2, x=100, y=y, w=500, h=80)
                st = sc.pages[mi // 2].staves
                m.staff_index = len(st)
                st.append(StaffInfo(lines=[y + 20 * j for j in range(5)], x0=100, x1=600, system=mi % 2,
                                    label="Vcl." if mi == 3 and k == 1 else LABELS[k]))
            p.measures.append(m)
        sc.parts.append(p)
    # staves of a page in the order of the systems, as the reading gives them
    for pg in sc.pages:
        order = sorted(range(len(pg.staves)), key=lambda j: pg.staves[j].lines[0])
        pg.staves = [pg.staves[j] for j in order]
        for p in sc.parts:
            for m in p.measures:
                if m.bbox is not None and m.bbox.page == pg.index:
                    m.staff_index = order.index(m.staff_index)
    renumber(sc)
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


@pytest.fixture
def dlg(win):
    d = win._make_system_dialog(0)
    yield d
    d.discard()
    d.deleteLater()


def _spans(win):
    return [(s.first, s.last, s.host, s.guests, s.share.split) for s in S.spans(win.project.score)]


def _card(d, name):
    return next(c for _o, c in d.rows if c.name == name)


def test_group_in_the_panel_then_ungroup(win, dlg):
    vc, cb = _card(dlg, "Violoncelle"), _card(dlg, "Contrebasse")
    dlg.group_cards(cb, vc)
    assert dlg.counts_ok() and dlg.flush()
    assert _spans(win) == [(0, 0, 1, [2], False)]
    assert S.page_groups(win.project.pages[0], 0)[0][:2] == ["Violoncelle", ["Contrebasse"]]
    assert vc.name_l.text() == "Violoncelle" and cb.count_l.text() == "même portée"
    dlg.set_split(vc, True)
    dlg.flush()
    assert _spans(win)[0][4] and len(win.editor.undo_stack) == 1      # one undo step until the system is left
    dlg._go(1)
    assert not dlg.groups_now()
    dlg._go(0)
    assert [h.name for h, _g, _s in dlg.groups_now()] == ["Violoncelle"]
    dlg.ungroup(_card(dlg, "Contrebasse"))
    dlg.flush()
    assert not _spans(win) and not win.project.pages[0].grouped_systems
    win.editor.undo()
    assert len(_spans(win)) == 1 and win.project.pages[0].grouped_systems


def test_drag_on_an_instrument_groups_between_two_moves(win, dlg):
    from PySide6.QtCore import QPoint
    dlg.map.resize(500, 600)
    dlg.map.staff_y = None
    dlg.map.opened = {id(_card(dlg, "Contrebasse"))}
    dlg.map.relayout()
    vc, cb = _card(dlg, "Violoncelle"), _card(dlg, "Contrebasse")

    def at(card, dy):
        return dlg.map.mapToGlobal(QPoint(60, int(dlg.map._zone(card)[1]) + dy))
    dlg._card_drag(cb, at(cb, 17), "start")
    dlg._card_drag(cb, at(vc, 17), "move")
    assert dlg.map.drop_card is vc and dlg.map.drop_y is None
    dlg._card_drag(cb, at(vc, 17), "end")
    assert cb.host is vc and [c.name for _o, c in dlg.rows] == list(NAMES)
    dlg.map.relayout()
    dlg._card_drag(cb, at(cb, 50), "start")
    dlg._card_drag(cb, at(cb, -60), "end")        # out of the frame: ungrouped
    assert cb.host is None and not cb.count()
    dlg.map.relayout()
    dlg._card_drag(cb, at(cb, 17), "start")
    dlg._card_drag(cb, at(vc, -3), "end")         # between two instruments: moved, as before
    assert not cb.grouped() and [c.name for _o, c in dlg.rows] == ["Alto", "Contrebasse", "Violoncelle"]


def test_instrument_ticked_leaves_its_group(win, dlg):
    vc, cb = _card(dlg, "Violoncelle"), _card(dlg, "Contrebasse")
    dlg.group_cards(vc, cb)          # (dropped on the one that has no staff: the staff stays where it is)
    assert vc.count() == 1 and cb.host is vc
    cb.set_count(1)
    dlg._changed()
    assert not cb.grouped() and not vc.grouped() and not dlg.counts_ok()


def test_group_everywhere_the_staff_has_this_name(win, dlg):
    sc = win.project.score
    dlg.group_cards(_card(dlg, "Contrebasse"), _card(dlg, "Violoncelle"))
    dlg.flush()
    assert "group" in dlg.also.text() and "2" in dlg.also.text()
    assert dlg.copy_to("group")
    assert [s[0] for s in _spans(win)] == [0, 1, 2]      # not the 4th system, where each one has its staff
    assert win._alike_systems((0, 0), sc.parts[1], [sc.parts[2]], grouped=True) == [(1, 1), (2, 2)]
    win.editor.undo()
    assert [s[0] for s in _spans(win)] == [0]


def test_grouping_alone_leaves_the_staves(win, dlg):
    before = [[id(e) for e in m.events] for p in win.project.score.parts for m in p.measures]
    dlg.group_cards(_card(dlg, "Contrebasse"), _card(dlg, "Violoncelle"))
    dlg.flush()
    assert [[id(e) for e in m.events] for p in win.project.score.parts for m in p.measures] == before


def test_overview_shows_the_group_and_no_missing_staff(win):
    from partiscan.gui.overview import _Grid, overview_data
    sc = win.project.score
    win.group_systems([(1, 1)], sc.parts[1], [sc.parts[2]])
    d = overview_data(win)
    assert sc.pages[0].forced_systems == [[1, ["Alto", "Violoncelle"]]]      # taken as it is by the next reading
    assert d["groups"] == {1: [(1, [2], False)]} and d["n_staves"][1] == 2
    assert (2, 1) not in d["doubt"]
    g = _Grid()
    g.set_data(d)
    assert g.group_at(2, 1) == (1, [2], False) and g.group_at(2, 0) is None and g.column_ok(1)
    g.multi = (0, (1, 2))
    assert g.picked(2, 0) == [1, 2] and g.picked(0, 0) == []
    g.resize(g.sizeHint())
    g.grab()
    g.deleteLater()


def test_reassigning_the_shared_staff_ends_the_group(win):
    from partiscan.gui import staff_reassign
    sc, ed = win.project.score, win.editor
    win.group_systems([(0, 0), (1, 1)], sc.parts[1], [sc.parts[2]])
    assert ed.free_neighbours(0, 0, 0) == ([], []) and ed.free_neighbours(1, 0, 0) == ([], [2])
    assert staff_reassign.apply(win, 1, "P2", (0, 0))
    assert not S.spans_on(win.project.score, 0, 0) and ed.system_staves(0, 0) == [0, 2]


def test_names_in_front_of_the_shared_staff(win):
    from partiscan.gui.score_view import ScoreView
    sc = win.project.score
    win.group_systems([(1, 1)], sc.parts[1], [sc.parts[2]])
    got = ScoreView._shared_names(sc)
    assert list(got) == [sc.parts[0].measures[1].id]
    assert list(got[sc.parts[0].measures[1].id]["names"]) == [1]
