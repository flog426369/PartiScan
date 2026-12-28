"""Systems corrected in the Page tab of Recognition mode (no window): a system chosen, then its
staves; each change stored on the page, re-read of the changed systems."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")


class _Line:
    def __init__(self, y):
        self.yv = y

    def y(self, _x):
        return self.yv


class _Staff:
    def __init__(self, top, space=10, x0=100, x1=700):
        self.lines = [_Line(top + k * space) for k in range(5)]
        self.x0, self.x1, self.space = x0, x1, space

    def top(self, _x):
        return self.lines[0].yv

    def bottom(self, _x):
        return self.lines[-1].yv


class _Page:
    def __init__(self, index=0):
        self.index = index
        self.image_file = f"p{index}.png"
        self.manual_systems, self.manual_staves, self.removed_staves = [], [], []
        self.read = False
        self.staves = []


class _Status:
    def __init__(self):
        self.text = ""

    def showMessage(self, t, *_a):  # noqa: N802
        self.text = t


class _Project:
    def __init__(self):
        from partiscan.model import Score
        self.pages = [_Page(0)]
        self.score = Score()
        self.modified = False


class _Win:
    def __init__(self):
        self.project = _Project()
        self.bg = None
        self.undo = []
        self.reread = []
        self._status = _Status()

    def statusBar(self):  # noqa: N802
        return self._status

    def _page_undo(self, label, pages=()):
        p = self.project.pages[0]
        self.undo.append((label, [list(b) for b in p.manual_systems], list(p.removed_staves)))

    def _reread_keeping_systems(self, page, plan=None):
        self.reread.append(page.index)
        self.plan = plan


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


TOPS = [100, 180, 260, 500, 580]   # 2 systems read: 3 staves, then 2


def _layer(app):
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QDialog
    from partiscan.gui import page_systems as PS
    from partiscan.gui.page_viewer import PageViewer
    img = QImage(800, 1000, QImage.Format_Grayscale8)
    img.fill(255)
    win = _Win()
    staves = [_Staff(t) for t in TOPS]
    PS._CACHE[PS._key(win.project.pages[0])] = PS.raw_data(staves, [[0, 1, 2], [3, 4]], 1000)
    viewer = PageViewer(lambda _i: img, 1, 0, header=False)
    dlg = QDialog()
    layer = PS.PageSystemsLayer(win, dlg, viewer)
    from PySide6.QtWidgets import QToolButton
    for k in ("draw_system", "assign", "ignore", "delete", "reread"):
        layer.buttons[k] = QToolButton()
    layer.buttons["draw_system"].setCheckable(True)
    layer.set_editing(True)
    return win, layer, dlg, viewer


def _groups(layer):
    from partiscan import system_edits as SE
    return [g for g in SE.staff_groups(layer.m["staves"], layer.m["bands"]) if g]


def test_edit_mode(app):
    win, layer, _dlg, _v = _layer(app)
    assert layer.items and win._systems_editing
    layer.set_editing(False)                             # not editing: nothing drawn, tools hidden
    assert not layer.items and layer.buttons["assign"].isHidden()
    layer.set_editing(True)
    assert layer.items and not layer.buttons["assign"].isHidden()


def test_left_of_names():
    from partiscan.gui.page_systems import left_of_names
    b = np.zeros((1000, 800), np.uint8)
    b[100:110, 300:340] = 1                              # an instrument name in the margin
    st = [_Staff(100), _Staff(300)]
    assert left_of_names(b, st, 400, 10) == 285
    assert left_of_names(np.zeros((1000, 800), np.uint8), st, 400, 10) is None


def test_systems_shown_and_chosen(app):
    win, layer, _dlg, _v = _layer(app)
    assert _groups(layer) == [[0, 1, 2], [3, 4]]
    assert layer.items                                   # frames, tabs and staves drawn
    assert not layer.buttons["assign"].isEnabled()
    from PySide6.QtCore import QPointF
    layer._click(QPointF(400, 560), False)               # between the staves of the 2nd system
    assert layer.active == 1 and layer._label(1) == "S2"
    layer._click(QPointF(400, 280), False)               # a staff
    assert layer.sel == {2} and layer.buttons["assign"].isEnabled()
    layer._click(QPointF(400, 200), True)                # Ctrl+click: one more
    assert layer.sel == {1, 2}


def test_assign_new_ignore_delete_and_undo_steps(app):
    win, layer, _dlg, _v = _layer(app)
    page = win.project.pages[0]
    layer.active, layer.sel = 1, {2}
    layer.action("assign")                               # the 3rd staff goes to the 2nd system
    assert page.manual_systems and _groups(layer) == [[0, 1], [2, 3, 4]]
    assert len(win.undo) == 1 and win.project.modified
    layer.sel = {3, 4}
    layer.action("new_system")
    assert _groups(layer) == [[0, 1], [2], [3, 4]]
    layer.sel = {2}
    layer.action("ignore")
    assert page.removed_staves and _groups(layer) == [[0, 1], [3, 4]]
    layer.active = 0
    layer.action("delete")
    assert len(page.removed_staves) == 3 and _groups(layer) == [[3, 4]]
    assert len(win.undo) == 4


def test_reread_only_when_read_and_changed(app):
    win, layer, _dlg, _v = _layer(app)
    page = win.project.pages[0]
    layer.reread()
    assert win.reread == []                              # page not read: used at its reading
    page.read = True

    class _S:
        def __init__(self, top, system):
            self.lines = [top + 10 * k for k in range(5)]
            self.system = system
    page.staves = [_S(t, 0 if t < 400 else 1) for t in TOPS]
    layer.redraw()
    assert not layer.buttons["reread"].isEnabled()       # nothing changed since the reading
    layer.active, layer.sel = 0, {3}
    layer.action("assign")
    assert layer.changed[0] and layer.buttons["reread"].isEnabled()
    layer.action("reread")
    assert win.reread == [0]


def test_refresh_before_reading(app):
    """Page not read: a system changed since the last analysis gets ↻ on its tab; ↻ asks the
    instruments panel to analyse the page again and show that system."""
    win, layer, dlg, _v = _layer(app)
    asked = []
    dlg.refresh_system = lambda w, i, y0, y1: asked.append((i, round(y0), round(y1))) or 1
    layer.redraw()
    # ↻ on every system, changed or not (an undetected staff: detection run again)
    assert layer.changed == ([], 0) and all(t.refresh for t in layer._tabs.values())
    layer.active, layer.sel = 0, {2}
    layer.action("new_system")                           # staff 3 alone: S2 (system 0 changed)
    assert len(_groups(layer)) == 3
    with_button = sorted(i for i, t in layer._tabs.items() if t.refresh and i in layer.changed[0])
    assert with_button and with_button == sorted(layer.changed[0])
    b = with_button[-1]
    layer.refresh_system(b)
    assert asked and asked[0][0] == 0 and asked[0][1] < 260 + 20 < asked[0][2]
    assert layer.changed == ([], 0)                      # page analysed again: nothing left to refresh
    assert win.reread == []                              # notes not read


def test_tab_click_chooses_the_system(app):
    win, layer, _dlg, viewer = _layer(app)
    viewer.resize(800, 1000)
    viewer.show()
    app.processEvents()
    tab = layer._tabs[1]
    r = tab.deviceTransform(viewer.view.viewportTransform()).mapRect(tab.boundingRect())
    assert layer._tab_hit(r.center()) == 1
    assert layer._refresh_hit(r.center()) == -1          # no ↻ on an unchanged system
    viewer.hide()


def test_tools_greyed_without_choice(app):
    from PySide6.QtGui import QIcon
    from partiscan.gui.page_systems import ICONS, tool_icon
    win, layer, _dlg, _v = _layer(app)
    layer.sel, layer.active = set(), -1
    layer.redraw()
    b = layer.buttons
    assert "new_system" not in b                         # replaced by "Créer un système" (draw)
    assert not b["assign"].isEnabled() and not b["ignore"].isEnabled()
    assert not b["delete"].isEnabled() and b["draw_system"].isEnabled()
    layer.sel = {1}
    layer.redraw()
    assert b["ignore"].isEnabled() and not b["assign"].isEnabled()
    ic = tool_icon(ICONS["assign"], "#ffffff")
    on, off = ic.pixmap(24, 24, QIcon.Normal).toImage(), ic.pixmap(24, 24, QIcon.Disabled).toImage()
    alpha = lambda im: max(im.pixelColor(x, y).alpha() for x in range(im.width()) for y in range(im.height()))
    assert alpha(off) < 0.4 * alpha(on)                  # disabled: clearly greyed


def test_keys_only_when_used(app):
    from PySide6.QtCore import Qt
    win, layer, _dlg, _v = _layer(app)
    layer.sel, layer.active = set(), -1
    assert not layer._key_used(Qt.Key_A) and not layer._key_used(Qt.Key_Delete)   # A: note A in other modes
    assert layer._key_used(Qt.Key_D)
    layer.sel = {0}
    assert layer._key_used(Qt.Key_A) and layer._key_used(Qt.Key_I)
    assert not layer._key_used(Qt.Key_N)                 # no more "new system with the chosen staves"


def test_short_tips_and_recognition_menu(app):
    from partiscan.gui import page_systems as PS
    from partiscan.gui.main_window import MainWindow
    assert PS.TIPS["draw_system"].startswith("Créer un système")
    assert all(len(PS.TIPS[k]) < 70 for k in ("draw_system", "assign", "ignore", "delete", "reread"))
    win, layer, dlg, _v = _layer(app)
    win.structure_pane = type("P", (), {"dialog": dlg})()
    dlg.systems_layer = layer
    from PySide6.QtGui import QAction
    win.page_sys_acts = {k: QAction(k) for k in ("draw_system", "assign", "ignore", "delete", "reread")}
    win.page_sys_acts["draw_system"].setCheckable(True)
    layer.sel, layer.active = set(), -1
    layer.redraw()
    win._systems_layer = lambda: layer
    MainWindow._sync_page_sys_acts(win)
    on = {k for k, a in win.page_sys_acts.items() if a.isEnabled()}
    assert on == {"draw_system"}                         # greyed as the buttons of the bar
    MainWindow._page_systems_tool(win, "draw_system")
    assert layer.drawing
    MainWindow._sync_page_sys_acts(win)
    assert win.page_sys_acts["draw_system"].isChecked()
    layer.set_drawing(False)


def test_hand_cursor_on_staves(app):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QGraphicsPathItem
    win, layer, _dlg, _v = _layer(app)
    staves = [it for it in layer.items if isinstance(it, QGraphicsPathItem) and it.hasCursor()]
    assert len(staves) == len(TOPS) and staves[0].cursor().shape() == Qt.PointingHandCursor
    assert all(t.cursor().shape() == Qt.PointingHandCursor for t in layer._tabs.values())
    layer.set_drawing(True)                              # drawing a system: no hand on the staves
    assert not any(isinstance(it, QGraphicsPathItem) and it.hasCursor() for it in layer.items)
    layer.set_drawing(False)


def test_draw_a_system(app, monkeypatch):
    win, layer, _dlg, _v = _layer(app)
    page = win.project.pages[0]
    layer.set_drawing(True)
    assert layer.drawing and layer.buttons["draw_system"].isChecked()
    layer.draw_system(240, 300)                          # band around the 3rd staff: a system of its own
    assert not layer.drawing and _groups(layer) == [[0, 1], [2], [3, 4]]
    assert page.manual_systems and win.undo
    # a band without staff: the staves are looked for, else their number is asked
    from partiscan.gui import page_systems as PS
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(PS.SE, "find_staves", lambda *a, **k: [])
    monkeypatch.setattr(QInputDialog, "getInt", staticmethod(lambda *a, **k: (2, True)))
    import partiscan.project as P
    monkeypatch.setattr(P, "page_staves_raw", lambda pr, pg: (None, None, [], []))
    layer.draw_system(700, 900)
    assert len(_groups(layer)) == 4 and len(page.manual_staves) == 2


def test_refresh_shown_on_every_changed_system(app):
    """A page not read in a score already partly read (panel without analysis): ↻ is still shown and
    detects the staves again, without reading the page (reading kept behind PS_REFRESHREADS)."""
    win, layer, dlg, _v = _layer(app)
    assert not hasattr(dlg, "refresh_system")
    read = []
    win.read_pages = lambda pages: read.append([p.index for p in pages])
    layer.active, layer.sel = 0, {2}
    layer.action("new_system")
    tabs = [i for i, t in layer._tabs.items() if t.refresh]
    assert tabs and set(layer.changed[0]) <= set(tabs) == set(layer._tabs)
    layer.refresh_system(layer.changed[0][0])
    assert read == [] and layer._after_detect is not None
    from partiscan.gui import page_systems as PS
    PS._CACHE[PS._key(win.project.pages[0])] = PS.raw_data([_Staff(t) for t in TOPS], [[0, 1, 2], [3, 4]], 1000)
    layer.redraw()
    import os
    os.environ["PS_REFRESHREADS"] = "1"
    try:
        layer.refresh_system(layer.changed[0][0])
    finally:
        del os.environ["PS_REFRESHREADS"]
    assert read == [[0]]


def test_bar_refresh_on_unread_page_and_zone_margins(app):
    win, layer, dlg, _v = _layer(app)
    asked = []
    dlg.refresh_system = lambda w, i, y0, y1: asked.append(i) or 0
    assert not layer.buttons["reread"].isEnabled()
    layer.active, layer.sel = 0, {2}
    layer.action("new_system")
    assert layer.buttons["reread"].isEnabled()           # page not read, systems changed: ↻ of the bar too
    layer.action("reread")
    assert asked == [0]
    # zones: about two staff spaces inside above and below, never overlapping the next system
    from partiscan import system_edits as SE
    st = layer.m["staves"]
    groups = SE.staff_groups(st, layer.m["bands"])
    ext = layer._zone_extents(st, groups, 10.0)
    for i, (t, b) in ext.items():
        top = min(st[k]["lines"][0][1] for k in groups[i])
        assert top - t >= 8
    tops = sorted(ext.values())
    assert all(a[1] < b[0] for a, b in zip(tops, tops[1:]))


def test_ignored_staff_dropped_from_the_instruments_panel(app):
    win, layer, dlg, viewer = _layer(app)
    boxes = [(100.0, t - 10.0, 600.0, 60.0) for t in TOPS[:3]]   # staves of the system shown by the panel
    dlg._base, dlg.removed, dlg._mpage = list(boxes), [], viewer.index
    calls = []

    def drop(b):
        dlg.removed.append(tuple(b))
        calls.append(("drop", tuple(b)))
        return True

    def restore(b):
        dlg.removed.remove(tuple(b))
        calls.append(("restore", tuple(b)))
        return True
    dlg.drop_staff, dlg.restore_staff = drop, restore
    layer.sel = {1}
    layer.action("ignore")
    assert calls == [("drop", boxes[1])]                 # its instrument loses it, nothing can be linked to it
    layer.redraw()
    assert len(calls) == 1                               # not twice
    layer.sel = {1}
    layer.action("ignore")                               # read again: back in the panel
    assert calls[-1] == ("restore", boxes[1]) and dlg.removed == []


def test_ignored_staff_on_a_previewed_page_analysed_again(app):
    """Before reading, page other than the model page shown by the panel (preview): ignoring a staff
    has the system analysed again, so that it loses its instrument (bug of 13.psproj, page 2)."""
    from PySide6.QtCore import QCoreApplication
    win, layer, dlg, viewer = _layer(app)
    page = win.project.pages[0]
    asked = []
    dlg._pv_page = page.index
    dlg.refresh_system = lambda w, i, y0, y1: asked.append((i, y0, y1)) or 0
    viewer.set_marks(page.index, [(100.0, t - 10.0, 600.0, 60.0, str(k + 1)) for k, t in enumerate(TOPS[:3])])
    layer.redraw()
    QCoreApplication.processEvents()
    assert asked == []                                   # first look: the panel analysed the page as it is
    layer.sel = {1}
    layer.action("ignore")
    QCoreApplication.processEvents()
    assert asked == [(0, 90.0, 310.0)]                   # the system shown, analysed again
    layer.redraw()
    QCoreApplication.processEvents()
    assert len(asked) == 1                               # nothing changed since: not again


def test_refresh_of_an_unchanged_system_detects_the_staves_only(app, monkeypatch):
    """↻ of a system that did not change: the staves are detected again (no reading of the notes), then
    the result is said; with PS_REFRESHREADS that system alone is read again, the others keep their
    measures."""
    from partiscan import system_edits as SE
    from partiscan.gui import page_systems as PS
    win, layer, _dlg, _v = _layer(app)
    page = win.project.pages[0]
    page.read = True

    class _S:
        def __init__(self, top, system):
            self.lines = [top + 10 * k for k in range(5)]
            self.system = system
    page.staves = [_S(t, 0 if t < 400 else 1) for t in TOPS]
    layer.redraw()
    assert layer.changed[0] == [] and all(t.refresh for t in layer._tabs.values())
    raw = PS._CACHE[PS._key(page)]
    plans = []
    win._reread_keeping_systems = lambda page, plan=None: plans.append(plan)
    monkeypatch.setattr(PS, "_compute", lambda pr, pg: raw)
    layer.refresh_system(1)
    assert plans == [] and win.reread == []
    assert layer._after_detect is not None               # detection asked again (in the background)
    PS._CACHE[PS._key(page)] = raw
    layer.redraw()
    layer._report_detection(page)
    assert layer._after_detect is None
    # reading of that system alone (kept behind PS_REFRESHREADS)
    monkeypatch.setenv("PS_REFRESHREADS", "1")
    groups = [g for g in SE.staff_groups(layer.m["staves"], layer.m["bands"]) if g]
    mids = [sorted(layer.m["staves"][k]["mid"] for k in g) for g in groups]
    monkeypatch.setattr(SE, "skip_plan", lambda score, page, gm, sp: [{"mids": m, "bars": []} for m in mids])
    layer.refresh_system(1)
    assert [e["mids"] for e in plans[0]] == [mids[0]]
    # re-read offered when the page is left: staves found that the reading did not have
    monkeypatch.delenv("PS_REFRESHREADS")
    assert layer.reread_needed(page, False) == ("", 0)
    page.staves = page.staves[:-1]
    layer.redraw()
    assert layer.reread_needed(page, False) == ("staves", 1)


def test_zone_of_a_system_resized(app):
    """Top edge of a system's zone dragged below its first staff: that staff leaves the system (not
    read); dragged back up, it joins it again."""
    win, layer, _dlg, _v = _layer(app)
    assert _groups(layer) == [[0, 1, 2], [3, 4]]
    assert set(layer._zones) == {0, 1}
    from PySide6.QtCore import QPointF
    vw = layer.viewer.view
    x0, top, x1, bot = layer._zones[0]
    vp = vw.mapFromScene(QPointF((x0 + x1) / 2, top))
    assert layer._edge_at(QPointF(vp)) == (0, "top")    # edge under the mouse: the zone can be resized
    layer.resize_zone(0, "top", 150)                     # between staff 1 (100) and staff 2 (180)
    assert _groups(layer) == [[1, 2], [3, 4]]
    page = win.project.pages[0]
    assert page.manual_systems and page.manual_systems[0][0] == 150
    layer.resize_zone(0, "top", 50)
    assert _groups(layer) == [[0, 1, 2], [3, 4]]
    layer.resize_zone(1, "bottom", 560)                  # last staff (580) left out
    assert _groups(layer) == [[0, 1, 2], [3]]
    layer.resize_zone(1, "top", 100)                     # cannot go over the system above
    assert _groups(layer) == [[0, 1, 2], [3]]


def test_page_kept_at_another_resolution_is_detected_again(app):
    """The calibration of a reading can replace the image of the page under the same file name: the staves located
    on the former image are not shown on the new one."""
    from partiscan.gui import page_systems as PS
    from partiscan.gui import pre_assign as PA
    page = _Page(0)
    page.dpi, page.width, page.height = 300, 2700, 3600
    page.crop, page.adjust, page.prep = [], {}, {}
    before = PS._key(page), PA._staff_key(page), PA._info_key(page)
    page.dpi, page.width, page.height = 400, 3600, 4800
    after = PS._key(page), PA._staff_key(page), PA._info_key(page)
    assert all(a != b for a, b in zip(before, after))


def test_staff_drawn_where_the_detection_finds_one_counts_once(app):
    from partiscan import system_edits as SE
    from partiscan.gui import page_systems as PS
    page = _Page(0)
    raw = PS.raw_data([_Staff(t) for t in TOPS], [[0, 1, 2], [3, 4]], 1000)
    page.manual_staves = [[80, t, 500, t + 30] for t in TOPS]
    page.manual_systems = [[60, 580]]   # (the last staff, at 600, was left out)
    m = PS.model(raw, page)
    assert len(m["staves"]) == 5
    assert [len(g) for g in SE.staff_groups(m["staves"], m["bands"])] == [5]
