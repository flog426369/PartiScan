"""Score panel: all that is left to do on a page, what matters in each mode, rows of the list (parts,
ignored pages), order of the pages after a drag, place of the panel."""
import os
import sys
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import i18n  # noqa: E402
from partiscan import page_state as PS  # noqa: E402
from partiscan.model import PageImage  # noqa: E402


def _page(i, **kw):
    p = PageImage(source="s.pdf", index=i, image_file=f"p{i}.png", width=1000, height=1400, dpi=300)
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def _states(*keys):
    return {i: PS.PageState(k) if isinstance(k, str) else PS.PageState(k[0], count=k[1]) for i, k in enumerate(keys)}


# --------------------------------------------------------------- several badges
def test_everything_left_on_a_page():
    st = PS.page_state(_page(0, read=True, uncertain_systems=[1]), 3)
    assert [k for k, _c in st.todo()] == [PS.CONFIRM, PS.FIX]
    assert dict(st.todo())[PS.FIX] == 3
    assert st.has((PS.FIX,)) and st.has((PS.CONFIRM,)) and not st.has((PS.REREAD,))
    states = {0: st, 1: PS.PageState(PS.FIX, 2), 2: PS.PageState(PS.CLEAN)}
    assert PS.todo_numbers(states) == {PS.CONFIRM: 1, PS.FIX: 2}   # the page counts in both states…
    assert PS.todo_pages(states) == 2                              # … and once in the total


def test_next_page_backwards_and_second_badge():
    both = PS.page_state(_page(0, read=True, uncertain_systems=[1]), 3)
    states = {0: both, 1: PS.PageState(PS.CLEAN), 2: PS.PageState(PS.FIX, 1)}
    assert PS.next_page(states, 1, (PS.FIX,)) == 2
    assert PS.next_page(states, 1, (PS.FIX,), step=-1) == 2                # (page 1 is first "to confirm")
    assert PS.next_page(states, 1, (PS.FIX,), step=-1, more=True) == 0


# --------------------------------------------------------------- card
@pytest.mark.parametrize("mode, states, args, want", [
    ("source", _states(PS.IMAGE, PS.IMAGE, PS.READY), {}, ("2 image(s) à vérifier", "", (PS.IMAGE,))),
    ("source", _states(PS.CONFIRM, PS.CLEAN), {}, ("1 page(s) aux portées à vérifier", "en mode 2", (PS.CONFIRM,))),
    ("structure", _states(PS.CONFIRM, PS.READY, PS.READY), {}, ("3 page(s) à lire", "dont 1 aux portées à vérifier", (PS.CONFIRM,))),
    ("structure", _states(PS.READY, PS.READY), {}, ("2 page(s) à lire", "", ())),
    ("structure", _states(PS.CONFIRM, (PS.FIX, 2)), {}, ("1 page(s) aux portées à vérifier", "", (PS.CONFIRM,))),
    ("edition", _states((PS.FIX, 5)), {"measures": 5, "right": 93}, ("5 erreur(s)", "93 % sans rien à signaler", (PS.FIX,))),
    ("edition", _states((PS.FIX, 5)), {"measures": 0, "filter_name": "Armures"},
     ("0 erreur(s)", "Filtre : Armures", (PS.FIX,))),
    ("export", _states((PS.FIX, 5), PS.REREAD, PS.CLEAN), {}, ("2 page(s) à traiter", "avant l'export", ())),
])
def test_card_of_the_mode(mode, states, args, want):
    c = PS.mode_card(mode, states, **args)
    assert (c.title, c.sub, c.keys) == want
    assert c.measures == (mode == "edition")


def test_no_card_when_all_is_done():
    for mode in ("source", "structure", "edition", "export"):
        assert PS.mode_card(mode, _states(PS.CLEAN, PS.USED)) is None


# --------------------------------------------------------------- rows of the list
class _Project:
    def __init__(self, kinds, groups, aside=()):
        self.pages = [_page(i) for i in range(len(kinds))]
        self.kinds, self.groups = kinds, groups
        self.score = NS(set_aside=list(aside))

    def is_parts(self):
        return "s" not in self.kinds

    def is_score_parts(self):
        return "s" in self.kinds and "p" in self.kinds

    def is_part_page(self, p):
        return self.kinds[p.index] == "p"

    def page_groups(self):
        return [(g, n, [self.pages[i] for i in idx]) for g, n, idx in self.groups]


def _shape(rows):
    return [x.index if what == "page" else x["kind"] + ":" + str(x.get("name", x.get("n", x.get("number", ""))))
            for what, x in rows]


def test_rows_of_the_parts():
    from partiscan.gui.page_list import panel_rows, span
    pr = _Project("ppp", [("a", "Flûte", [0, 1]), ("b", "", [2])])
    assert _shape(panel_rows(pr)) == ["group:Flûte", 0, 1, "group:Partie 2", 2]
    assert span(pr.pages) == "p. 1–3" and span(pr.pages[::2]) == "p. 1…3" and span(pr.pages[:1]) == "p. 1"
    # a single part: no heading
    assert _shape(panel_rows(_Project("pp", [("a", "Flûte", [0, 1])]))) == [0, 1]


def test_full_score_first_then_parts_then_ignored_pages():
    from partiscan.gui.page_list import panel_rows
    aside = [_page(0, source_page=0), _page(1, source_page=8)]
    pr = _Project("pss", [("a", "Flûte", [0])], aside)
    assert _shape(panel_rows(pr)) == ["group:Conducteur", 1, 2, "caption:Parties séparées", "group:Flûte", 0,
                                      "ignored:2", "ignored_page:1", "ignored_page:9"]


def test_order_after_a_drag():
    from partiscan.gui.page_list import dropped_order
    pr = _Project("pppp", [("a", "Flûte", [0, 1]), ("b", "Cor", [2, 3])])
    # page 2 dropped just below the row of the second part: after its first page, which carries the start
    assert dropped_order(pr, [("a",), 0, ("b",), 1, 2, 3]) == [0, 2, 1, 3]
    assert dropped_order(pr, [("a",), 1, 0, ("b",), 2, 3]) == [0, 1, 2, 3]
    # full score with parts: each group keeps its places
    pr = _Project("spsp", [("a", "Flûte", [1, 3])])
    assert dropped_order(pr, [("score",), 2, 0, ("a",), 1, 3]) == [2, 1, 0, 3]


# --------------------------------------------------------------- languages
@pytest.fixture
def lang():
    saved = i18n.LANG[0]

    def use(code):
        i18n.LANG[0] = code
        i18n._load(code)
    yield use
    i18n.LANG[0] = saved
    i18n._load(saved)


@pytest.mark.parametrize("code, name, back", [("en", "Score", "Put back"), ("de", "Partitur", "Zurückholen"),
                                              ("es", "Partitura", "Restaurar")])
def test_texts_of_the_panel_translated(lang, code, name, back):
    pytest.importorskip("PySide6")
    from partiscan.gui.pages_panel import put_back_text
    lang("fr")
    assert put_back_text() == "Rétablir"
    lang(code)
    assert i18n.tr("Partition") == name
    assert put_back_text() == back   # not the name of Edit ▸ Redo
    for t in ("14 sur 25 terminée(s)", "3 sur 7, conducteur", "10 sur 13, parties lues", "4 en lecture, 20 en attente",
              "2 page(s) ignorée(s)", "Tout rétablir", "Volet Partition", "Volet Partition à droite", "en mode 2",
              "dont 1 aux portées à vérifier", "93 % sans rien à signaler", "avant l'export", "Erreur précédente (Maj+F8)", "Erreur suivante",
              "Page suivante aux portées à vérifier (F8)", "Page précédente dont l'image est à vérifier (Maj+F8)",
              "Masquer le volet", "Parties séparées", "À lire", "Erreurs", "Précédente", "Suivante",
              "Informations sur la partition (Ctrl+I)", "ouvrir la page 4 en mode Corrections"):
        assert i18n.tr(t) != t, t
    assert i18n.tr("14 sur 25 terminée(s)").startswith("14 ")


# --------------------------------------------------------------- place of the panel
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


def test_left_or_right_only(win):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDockWidget
    d = win.pages_dock
    assert d.allowedAreas() == Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea
    assert not d.features() & QDockWidget.DockWidgetFloatable
    win.dock_score_panel(True)
    assert win.dockWidgetArea(d) == Qt.RightDockWidgetArea and win.pages_side_act.isChecked()
    win.dock_score_panel(False)
    assert win.dockWidgetArea(d) == Qt.LeftDockWidgetArea and not win.pages_side_act.isChecked()


def test_panel_left_loose_goes_back(win):
    d = win.pages_dock
    win._panel_side = False
    d.setFloating(True)
    win._panel_dropped(5)
    assert not d.isFloating()


def test_no_counter_of_measures_in_the_bar(win):
    assert not hasattr(win.edition_pane, "checks")   # (Score panel, F8, View menu)
    win.show_score_panel(False)
    assert not win.pages_act.isChecked()
    win.show_score_panel(True)
    assert win.pages_act.isChecked()


def test_width_of_the_panel(win):
    assert win.PANEL_WIDTH[""] == 285
    assert "pages_width_other" not in win.PANEL_KEY.values()
    for key in ("score_panel_width", "score_panel_width_2"):
        win.settings.remove(key)
    try:
        assert win._panel_width("") == 285
        win.settings.setValue("score_panel_width", 300)     # kept before the panel had its tabs: widened as well
        assert win._panel_width("") == 325
        win.settings.setValue("score_panel_width_2", 310)
        assert win._panel_width("") == 310
    finally:
        for key in ("score_panel_width", "score_panel_width_2"):
            win.settings.remove(key)


# --------------------------------------------------------------- tabs of Corrections mode
def test_tabs_in_corrections_mode_only(win, monkeypatch):
    t = win.pages_title
    monkeypatch.setattr(win, "mode", "edition")
    try:
        win.show_panel_tab("errors")
        assert win.panel_stack.currentWidget() is win._issues_tw
        assert not t.tabs["errors"].isHidden() and t.name.isHidden() and t.view_b.isHidden()
        monkeypatch.setattr(win, "mode", "structure")
        win._apply_panel_tab()
        assert win.panel_stack.currentIndex() == 0 and t.tabs["errors"].isHidden() and not t.name.isHidden()
        monkeypatch.setattr(win, "mode", "edition")
        win._apply_panel_tab()                              # (the last tab is found again)
        assert win.panel_stack.currentIndex() == 1
        # in a window of its own, then back
        win.detach_issues()
        assert win.timing_dock.widget() is win._issues_tw and win.panel_stack.currentIndex() == 0
        assert t.tabs["errors"].isHidden()
        win.attach_issues()
        assert win.panel_stack.currentWidget() is win._issues_tw and not t.tabs["errors"].isHidden()
    finally:
        win.settings.remove("panel_tab")


def test_foot_of_the_panel(win):
    s = win.pages_summary
    lay = s.foot.parentWidget().layout()
    assert lay.itemAt(lay.count() - 1).widget() is s.foot    # under both tabs
    s.set_card(PS.mode_card("edition", _states((PS.FIX, 5)), measures=5, right=93))
    assert not s.card.isHidden() and not s.card_row.isHidden()
    s.set_reading(2, 3)
    assert s.foot.isAncestorOf(s.stop_b) and not s.reading.isHidden()      # "Stop" within reach in the Errors tab
    s.set_reading(None)
    s.set_card(None)


def test_reading_is_animated(win):
    """The spinner next to "Stop" turns during a reading only: nothing is redrawn at rest."""
    s = win.pages_summary
    turning = s.reading_spin._timer.isActive
    try:
        s.set_narrow(False)
        assert not turning()
        s.set_reading(1, 3)
        assert turning() and s.reading.isAncestorOf(s.reading_spin) and not s.reading_spin.isHidden()
        s.set_reading(1, 3, stopping=True)
        assert turning()                       # the page in progress takes a few seconds to give up
        s.set_narrow(True)
        assert not turning()                   # the reading is not shown in a narrow panel
        s.set_narrow(False)
        assert turning()
    finally:
        s.set_reading(None)
    assert not turning()


def test_errors_in_a_few_words(lang):
    from fractions import Fraction
    from partiscan.gui.issues_panel import short_text
    from partiscan.score_checks import SuspectIssue
    from partiscan.timing import TimingIssue
    assert short_text(TimingIssue(0, 0, 1, Fraction(21, 4), Fraction(4))) == "Trop longue : 21/4 au lieu de 4"
    text = "La6 hors de la tessiture de l'instrument (lecture à vérifier)"
    assert short_text(SuspectIssue(0, 0, 1, "range", text)) == "La6 : hors de la tessiture"
    many = SuspectIssue(0, 0, kind="length", text="Partie plus courte de 3 mesure(s) que la plupart des autres (…)")
    assert short_text(many) == "Partie trop courte de 3 mesures"
    lang("en")
    assert short_text(TimingIssue(0, 0, 1, Fraction(3), Fraction(4))) == "Too short : 3 instead of 4"
    assert short_text(many) == "Part 3 measures too short"


# --------------------------------------------------------------- badges and images of the list
@pytest.fixture
def rows(win):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidgetItem
    from partiscan.gui.page_list import PagesList
    from partiscan.gui.pages_panel import PageDelegate
    lst = PagesList()
    d = PageDelegate(lst)
    lst.setItemDelegate(d)
    lst.setMouseTracking(True)
    lst.set_rows(True)
    lst.resize(260, 400)
    both = PS.page_state(_page(1, read=True, uncertain_systems=[1]), 3)
    d.set_states({0: PS.PageState(PS.CLEAN), 1: both})
    for k in range(2):
        it = QListWidgetItem()
        it.setData(Qt.UserRole, k)
        lst.addItem(it)
    lst.show()
    lst.doItemsLayout()
    yield lst
    lst.close()


def _badge_pos(lst, k, key):
    r = lst.visualItemRect(lst.item(k))
    return next(b for q, _n, b in lst.itemDelegate().page_badges(r, k, lst.font()) if q == key).center().toPoint()


def test_click_on_a_badge(rows):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    got = []
    rows.badge_clicked.connect(lambda i, key: got.append((i, key)))
    for k, key in ((1, PS.CONFIRM), (1, PS.FIX), (0, PS.CLEAN)):
        QTest.mouseClick(rows.viewport(), Qt.LeftButton, Qt.NoModifier, _badge_pos(rows, k, key))
        QApplication.processEvents()
    assert got == [(1, PS.CONFIRM), (1, PS.FIX)]      # nothing to open for "nothing to report"…
    assert rows.currentRow() == 0                     # … where the click chooses the page, as elsewhere on the row


def test_preview_on_the_image_only(rows):
    r = rows.visualItemRect(rows.item(1))
    image = rows.itemDelegate().image_rect(r, rows.font())
    assert (image.width(), image.height()) == (34, 47)
    assert rows._hot_at(image.center().toPoint()) == (1, "image")
    assert rows._hot_at(r.center()) is None
    assert rows._hot_at(_badge_pos(rows, 1, PS.FIX)) == (1, PS.FIX)


def test_badge_opens_the_page_in_its_mode(win, monkeypatch):
    shown = []
    monkeypatch.setattr(win, "project", NS(pages=[_page(0), _page(1)]))
    monkeypatch.setattr(win, "mode", "edition")
    monkeypatch.setattr(win, "set_mode", lambda m, force=False: (shown.append(m), setattr(win, "mode", m)))
    monkeypatch.setattr(win, "show_page", lambda p, *a, **k: shown.append(p.index))
    win.open_state(PS.CONFIRM, 1)
    win.open_state(PS.CONFIRM, 0)     # already there
    win.open_state(PS.FIX, 1)
    win.open_state(PS.IMAGE, 0)
    assert shown == ["structure", 1, 0, "edition", 1, "source", 0]
    assert "page 2" in win._badge_tip(1, PS.FIX)


def test_view_kept_for_each_mode(win, monkeypatch):
    for m in ("source", "structure", "edition"):
        win.settings.remove("pages_view_" + m)
    monkeypatch.setattr(win, "mode", "source")
    win._apply_pages_view("source")
    assert not win.page_delegate.rows
    win._apply_pages_view("edition")
    assert win.page_delegate.rows
    monkeypatch.setattr(win, "mode", "edition")
    win._toggle_pages_view()
    assert not win.page_delegate.rows
    win._apply_pages_view("structure")
    assert win.page_delegate.rows
    win._apply_pages_view("edition")
    assert not win.page_delegate.rows
    win.settings.remove("pages_view_edition")


def test_no_badge_on_the_pages_being_read():
    pytest.importorskip("PySide6")
    from partiscan.gui.pages_panel import PageDelegate
    d = PageDelegate()
    d.set_states(_states(PS.CLEAN, PS.CLEAN, PS.READY))
    d.set_state({0: 0.4}, {1})
    assert [d._badge_items(*d.state_of(i)) for i in range(3)] == [[], [], [(PS.READY, 0)]]
    assert d.group_badge([0, 1]) == ("", 0) and d.group_badge([0, 2]) == (PS.READY, 0)


def test_preparation_of_the_images_seen_on_the_pages():
    pytest.importorskip("PySide6")
    from concurrent.futures import Future
    from types import SimpleNamespace
    from PySide6.QtCore import QCoreApplication, QObject
    from partiscan.gui.pages_panel import PageDelegate
    from partiscan.gui.prep_progress import PrepProgress
    app = QCoreApplication.instance() or QCoreApplication([])
    win = QObject()
    win.project, win.page_delegate = object(), PageDelegate()
    win._prep_pool = SimpleNamespace(_max_workers=2)
    pages = [SimpleNamespace(index=i) for i in range(4)]
    futs = [Future() for _ in pages]
    win._prep_jobs = [(win.project, p, f) for p, f in zip(pages, futs)]
    d, pr = win.page_delegate, PrepProgress(win)
    pr.start()
    assert set(d.preparing) == {0, 1} and d.to_prepare == {2, 3}
    assert [d.state_of(i)[0] for i in (0, 2)] == [PS.ANALYSIS, PS.QUEUED] and not d._badge_items(*d.state_of(2))
    share = pr.shares([(p, f) for p, f in zip(pages, futs)], pr._since[futs[0]] + 3)[0][0]
    assert 0.3 < share < 1
    futs[0].set_result(None)            # finished: full, and the next page starts
    pr.tick()
    assert d.preparing[0] == 1 and set(d.preparing) == {0, 1, 2} and d.to_prepare == {3}
    d.set_state({3: 0.5}, set())        # a reading comes first
    assert d.state_of(3)[0] == PS.READING
    win._prep_jobs.clear()
    pr.tick()
    assert not d.preparing and not d.to_prepare and not pr._timer.isActive()
    app.processEvents()
