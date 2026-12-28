"""Names of the instruments to check: tab of Recognition mode, answers before, during and after the reading."""
import ast
import os
import re
import threading
import types

import numpy as np
import pytest

pytest.importorskip("PySide6.QtWebEngineWidgets")

from partiscan import dictionaries as dic  # noqa: E402
from partiscan import score_names as SN  # noqa: E402
from partiscan.gui import arrivals as A  # noqa: E402
from partiscan.gui import names as N  # noqa: E402
from partiscan.model import (BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, StaffInfo,  # noqa: E402
                             renumber)

# instrument, name printed on each of the two pages
PARTS = (("Flûte", "Flute", "Flöte", "Fl."), ("Cor", "Horn", "Horn", "Horn"), ("Harpe", "Harp", "Harfe", "Harfe"),
         ("Violon", "Violin", "Violine", "Viol."), ("Violoncelle", "Cello", "Cello", "Cello"),
         ("Contrebasse", "Double Bass", "Bässe", "Bässe"))


def _score(read=True, last="Bässe"):
    sc = Score(kind="score")
    sc.pages = [PageImage(index=i, source="s.pdf", image_file=f"p{i}.png", read=read, width=1000, height=2000)
                for i in range(2)]
    for k, (name, ins, *printed) in enumerate(PARTS):
        p = Part(id=f"P{k}", name=name, instrument=ins)
        for mi in range(2 if read else 0):
            y = 100 + 200 * k
            m = Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                        clef=Clef("G", 2) if mi == 0 else None, new_system=mi > 0, new_page=mi > 0)
            m.events = [Event(duration_type="whole", notes=[Note(pitch=Pitch("E", 4))])]
            m.bbox = BBox(page=mi, x=100, y=y, w=500, h=80)
            p.measures.append(m)
            label = last if mi and ins == "Double Bass" else printed[mi]
            sc.pages[mi].staves.append(StaffInfo([y + 20 * j for j in range(5)], 100, 600, 0, k, label))
        if read:
            sc.parts.append(p)
    if read:
        renumber(sc)
    for p in sc.pages:
        p.quality = "scan"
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
    def show(sc):
        monkeypatch.setattr(main.project, "score", sc)
        monkeypatch.setattr(main.editor, "score", sc)
        return main
    for k, v in (("undo_stack", []), ("redo_stack", [])):
        monkeypatch.setattr(main.editor, k, v)
    monkeypatch.setattr(type(main.project), "load_page_gray",
                        lambda self, *a, **k: np.full((2000, 1000), 255, np.uint8))
    for k in ("refresh_pages", "refresh", "page_states_later"):
        monkeypatch.setattr(main, k, lambda *a, **k: None)
    monkeypatch.setattr(main, "_pre_info", {}, raising=False)
    for k in ("_names_memo", "_sys_keys_memo", "_sys_group", "_pre_group"):
        setattr(main, k, None)
    main.show_score = show
    yield main
    for k in ("names_suggested", "names_doubtful", "_names_used", "_names_gate"):
        main.project.__dict__.pop(k, None)
    main.__dict__.pop("_bg_merged", None)


def _doubt(win, shown):
    return next(d for d in N.survey(win).doubts if shown in d.shown)


def _plays(win, page):
    ed = win.editor
    return [win.project.score.parts[k].instrument for k in ed.system_staves(*ed.system_ranges()[page])]


# ---------------------------------------------------------------- score already read
def test_answer_after_the_reading_moves_the_staves_in_one_step(win):
    win.show_score(_score())
    d = _doubt(win, "Bässe")
    assert d.choices[0].ins == "Double Bass" and len(d.places) == 2
    page = win.project.pages[1]
    page.confirm = [SN.to_check("Bässe", 0), "Portée douteuse"]
    N.answer(win, [(d, SN.Choice(ins="Tuba"))])
    assert _plays(win, 0)[-1] == _plays(win, 1)[-1] == "Tuba"
    assert page.confirm == ["Portée douteuse"] and N.unanswered(win) == []
    assert len(win.editor.undo_stack) == 1
    win.undo()
    assert _plays(win, 0)[-1] == "Double Bass" and N.answer_of(win, _doubt(win, "Bässe")) is None


def test_answers_of_a_reading_and_forms_of_the_same_staff(win):
    """Answered "Bässe" while the pages were read; the second page was finally read "Zorglub"."""
    sc = win.show_score(_score(last="Zorglub")).project.score
    before = [N.page_rows(p) for p in _score().pages]
    win._pre_info = {(k,): i for k, i in enumerate(before)}
    SN.set_answer(sc, [SN.key_of("Bässe")], SN.Choice(ins="Double Bass"))
    win._bg_merged = {0, 1}
    assert any("Zorglub" in d.shown for d in N.unanswered(win))
    N.after_reading(win)
    assert N.unanswered(win) == [] and [p.confirm for p in sc.pages] == [[], []]
    assert _plays(win, 1)[-1] == "Double Bass" and win.editor.undo_stack == []


def test_names_left_without_an_answer_are_to_check_on_the_pages_just_read(win):
    sc = win.show_score(_score()).project.score
    win._bg_merged = {1}
    sc.pages[1].confirm = [SN.to_check("Viol.", 0)]   # (doubtful at the beginning of the reading only)
    N.after_reading(win)
    assert [p.confirm for p in sc.pages] == [[], [SN.to_check("Bässe", 0)]]


def test_tab_and_its_badge(win):
    from PySide6.QtWidgets import QApplication
    win.show_score(_score())
    sp = win.structure_pane
    win.show()
    win.set_mode("structure", force=True)
    for _ in range(20):
        QApplication.processEvents()
    if sp.dialog is None:
        pytest.skip("no panel of the page here")
    sp.show_view("names")
    assert sp.shown_view() == "names"
    n = len(N.unanswered(win))
    assert sp.view_tabs.tabText(sp._tab_of("names")).endswith(f"({n})")
    row = next(r for r in sp.names._rows.values() if "Bässe" in r.doubt.shown)
    row._pick(row.doubt.choices[0])
    sp.names.accept_all()
    for _ in range(5):
        QApplication.processEvents()
    assert N.unanswered(win) == [] and "(" not in sp.view_tabs.tabText(sp._tab_of("names"))
    sp.show_view("page")
    win.hide()


def test_staff_to_recognise_framed_and_enlarged(win):
    from partiscan.gui import names_zoom as Z
    win.show_score(_score())
    win.__dict__.pop("_names_margins", None)
    d = _doubt(win, "Bässe")
    img = N.margin(win, d)
    orange = [y for y in range(img.height()) if img.pixelColor(img.width() // 2, y).name() == Z.FRAME]
    assert orange and 0.15 * img.height() < orange[0] < orange[-1] < 0.85 * img.height()
    z = Z.StaffZoom(win, d, "Bässe")
    z.show()
    assert len(z.places) == 2 and "6" in z.where.text() and not z.prev_b.isEnabled()
    before = z.viewer.scale
    z.viewer.zoom(1.25)
    assert z.viewer.scale > before
    z.next_b.click()
    assert z.viewer.index == 1 and not z.next_b.isEnabled() and z.where.text().startswith("Page 2")
    z.close()


def test_name_printed_for_several_staves_frames_them_all():
    from partiscan.gui.names_zoom import neighbours
    info = {"systems": [[0, 1, 2, 3, 4]], "boxes": [(0, 100 * k, 500, 60) for k in range(5)]}
    assert neighbours(info, 0, 1, {1, 2}) == [1, 2] and neighbours(info, 0, 2, {1, 2}) == [1, 2]
    assert neighbours(info, 0, 1, {1, 3}) == [1] and len(neighbours(info, 0, 0, {0, 1, 2, 3, 4})) == 3


def test_kept_for_the_other_scores_only_when_asked(win, monkeypatch, tmp_path):
    kept = {}
    monkeypatch.setattr(dic, "keep_label", lambda labels, ins: kept.update({x: ins for x in labels}))
    monkeypatch.setattr(dic, "forget_label", lambda labels, ins: [kept.pop(x) for x in labels])
    win.show_score(_score())
    d = _doubt(win, "Bässe")
    N.answer(win, [(d, d.choices[0])])
    assert kept == {}
    N.remember(win, d, True)
    assert set(kept.values()) == {"Double Bass"}
    N.remember(win, d, False)
    assert kept == {}


# ---------------------------------------------------------------- instrument already in the score
def _specs(*names):
    from partiscan.layout import PartSpec, spec_from_label
    return [spec_from_label(n, n) if n != "Machine à vent" else PartSpec(name=n) for n in names]


@pytest.mark.parametrize("label", ["Zorglub", "Vh. in E.", "Zorgl. 3.4.", "Ob. II"])
def test_answer_goes_to_the_very_instrument_chosen(label):
    from partiscan.layout import staff_targets
    specs = _specs("Flûte 1.2", "Cor", "Cor 1", "Cor en Mi 3", "Machine à vent", "Violon 1", "Violon 2", "Alto")
    d = SN.Doubt([SN.key_of(label)], [label])
    for k, sp in enumerate(specs):
        c = SN.part_choice(d, sp, specs)
        assert staff_targets(SN.rewrite(label, c), specs)[0][0] == k, sp.full_name()
        assert SN.Choice.load(c.store()) == c


def test_key_read_is_kept_with_an_instrument_of_the_score():
    specs = _specs("Cor 1", "Cor 2")
    c = SN.part_choice(SN.Doubt(["x"], ["Zorgl. 4 in E"]), specs[1], specs)
    assert dic.match_instrument(SN.rewrite("Zorgl. 4 in E", c))[1:] == ("E", [2])


def test_menu_lists_the_instruments_of_the_score_first(win):
    from partiscan.gui.names_panel import _Other
    sc = win.show_score(_score(last="Zorglub")).project.score
    d = _doubt(win, "Zorglub")
    box = _Other(win, d)
    texts = [box.itemText(i) for i in range(box.count())]
    n = len(sc.parts)
    assert texts[2:n + 2] == [p.name for p in sc.parts]
    assert box.choice(1) is None and box.choice(n + 2) is None and not box.model().item(1).isEnabled()
    assert box.choice(n + 3).ins and len(texts) > n + 50   # (then the dictionary)
    count = n
    N.answer(win, [(d, box.choice(2 + 5))])   # Contrebasse
    assert _plays(win, 1)[-1] == "Double Bass" and len(sc.parts) == n
    sc.parts[0].name = "Traverso"   # (the list changes: seen when the menu opens)
    box.fill()
    assert box.itemText(2) == "Traverso"


def _open_list(win, shown):
    from partiscan.gui.instrument_picker import _Popup
    from partiscan.gui.names_panel import _Other
    box = _Other(win, _doubt(win, shown))
    return box, _Popup(box)


def _shown(pop):
    out = []
    for k in range(pop.tree.topLevelItemCount()):
        top = pop.tree.topLevelItem(k)
        if not top.isHidden():
            out.append((top.text(0), [top.child(j).text(0) for j in range(top.childCount())
                                      if not top.child(j).isHidden()] if top.isExpanded() else None))
    return out


def test_list_by_family_with_a_search(win):
    sc = win.show_score(_score(last="Zorglub")).project.score
    box, pop = _open_list(win, "Zorglub")
    first, *families = _shown(pop)
    assert first[1] == [p.name for p in sc.parts]                       # already in the score: open, first
    assert all(names is None for _f, names in families) and 5 < len(families) < 12    # (families folded)
    pop.search.setText("tpt")
    assert [n for _f, ns in _shown(pop) for n in ns or ()] and "Trompette" in str(_shown(pop))
    got = []
    box.picked.connect(got.append)
    pop.search.setText("harpe")
    pop._choose(pop.tree.currentItem())
    c = box.choice(got[0])
    assert c.ins == "Harp" or c.name == "Harpe"
    pop.search.setText("Zorglub")
    assert _shown(pop) == [] and "Zorglub" in pop.new_b.text()


def test_instrument_created_from_the_tab(win, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QDialog
    from partiscan.gui import instrument_dialog as D
    monkeypatch.setattr(dic, "user_file", lambda: str(tmp_path / "d.json"))
    old = dic.load()
    win.show_score(_score(last="Zorglub"))
    try:
        said = []

        def fill(self):
            assert not self.keep.isVisibleTo(self) and not self.ins_box.isVisibleTo(self)
            self.name_le.setText("Violon")
            self.accept()                                                # already in the list: refused
            said.append(self.result() == QDialog.Accepted)
            self.name_le.setText("Ondes Zorglub 2")
            self.fam_btns["keyboards"].setChecked(True)
            self.key_btns["F"].setChecked(True)
            self._custom_changed()
            self.accept()
            return self.result()
        monkeypatch.setattr(D.InstrumentDialog, "exec", fill)
        name = D.create_instrument(None, "Zorglub")
        assert said == [False] and name == "Ondes Zorglub 2"
        c = SN.new_choice(name)
        assert c.ins == "Ondes Zorglub" and c.num == (2,)
        N.answer(win, [(_doubt(win, "Zorglub"), c)])
        p = next(p for p in win.project.score.parts if p.instrument == "Ondes Zorglub")
        assert _plays(win, 1)[-1] == "Ondes Zorglub"
        assert p.instrument_key == "F" and p.number == "2" and p.transpose_chromatic == dic.transposition_of("F", 0)[0]
    finally:
        dic.set_current(old)


# ---------------------------------------------------------------- before and during the reading
def test_answer_before_the_reading_is_followed_by_the_pages_analysed(win, monkeypatch):
    monkeypatch.setattr(N, "infos", lambda w: sorted((k[0], i) for k, i in w._pre_info.items()))
    win._pre_info = {(k,): N.page_rows(p) for k, p in enumerate(_score().pages)}
    win.show_score(_score(read=False))
    d = _doubt(win, "Bässe")
    for c, ins in ((SN.Choice(ins="Tuba"), "Tuba"), (SN.Choice(ins="Harp"), "Harpe"), (None, "Bässe")):
        N.answer(win, [(d, c)])
        assert {i["labels"][5] for i in win._pre_info.values()} == {ins}
    win.__dict__.pop("_names_applied", None)


def test_first_pages_wait_for_the_names():
    seen = []
    gate = A.NamesGate(lambda: seen.append("list"))
    t = threading.Thread(target=lambda: (gate.wait(), seen.append("staves")))
    t.start()
    gate.ready()
    t.join(5)
    assert seen == ["list", "staves"] and not gate.late


def test_reading_goes_on_without_the_names_after_a_while(monkeypatch):
    monkeypatch.setattr(A, "PATIENCE", 0.0)
    seen = []
    gate = A.NamesGate(lambda: seen.append("list"))
    gate.wait()
    gate.ready()
    assert gate.late and seen == []   # (the list no longer changes under the reading)


def test_reading_stopped_no_longer_waits(win):
    gate = win.project._names_gate = A.NamesGate()
    win._open_names_gate()
    gate.wait()
    assert not gate.late and "_names_gate" not in win.project.__dict__


def _read(*labels):
    return types.SimpleNamespace(instrument_names=dict(enumerate(labels)), page=PageImage(0, "s.pdf"),
                                 staves=types.SimpleNamespace(systems=[list(range(len(labels)))]))


def test_reading_follows_the_answers_and_marks_the_others():
    from partiscan.project import Project
    pr = Project()
    pr.names_doubtful = {SN.key_of("Bässe"), SN.key_of("Horfo")}
    pr.names_suggested = {SN.key_of("Horfo"): SN.Choice(ins="Harp")}
    SN.set_answer(pr.score, [SN.key_of("Bässe")], SN.Choice(ins="Tuba"))
    r = _read("Fl.", "Horfo", "Bässe")
    pr._use_names([r])
    assert [dic.match_instrument(r.instrument_names[i])[0]["name"] for i in range(3)] == ["Flute", "Harp", "Tuba"]
    pr._confirm_names([r])
    assert r.page.confirm == [SN.to_check("Horfo", 0)]
    pr._use_names([r])   # (assembled again: from the names read)
    assert dic.match_instrument(r.instrument_names[2])[0]["name"] == "Tuba"


# ---------------------------------------------------------------- translations
@pytest.mark.parametrize("lang", ["en", "de", "es"])
def test_texts_translated(lang):
    from partiscan import i18n
    folder = os.path.join(os.path.dirname(A.__file__))
    old, missing = i18n.LANG[0], []
    i18n._load(lang)
    i18n.LANG[0] = lang
    try:
        for f in ("names_panel", "names_zoom", "arrivals"):
            for n in ast.walk(ast.parse(open(os.path.join(folder, f + ".py"), encoding="utf-8").read())):
                if not (isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tr"):
                    continue
                for a in ast.walk(n.args[0]):
                    if isinstance(a, ast.JoinedStr):
                        t = "".join(v.value if isinstance(v, ast.Constant) else "7" for v in a.values)
                    elif isinstance(a, ast.Constant) and isinstance(a.value, str) and n.args[0] is a \
                            or isinstance(n.args[0], ast.IfExp) and isinstance(a, ast.Constant):
                        t = a.value
                    else:
                        continue
                    if re.search("[a-zé]{3}", t) and i18n.tr(t) == t:
                        missing.append(t)
        why = SN.to_check("Horfo", 1)
        assert i18n.tr(why) != why
    finally:
        i18n._load(old)
        i18n.LANG[0] = old
    assert missing == []


def _names_shown(win):
    from PySide6.QtWidgets import QApplication
    win.show()
    win.current_page = win.project.pages[0]
    win.set_mode("structure", force=True)
    for _ in range(20):
        QApplication.processEvents()
    if win.structure_pane.dialog is None:
        pytest.skip("no panel of the page here")
    win.structure_pane.show_view("names")
    return win.structure_pane


def test_tab_stays_when_an_answer_moves_staves(win, monkeypatch):
    """Instrument chosen in the list "Other…": the staves move, the score is refreshed, the tab stays for the next name."""
    from PySide6.QtWidgets import QApplication
    win.show_score(_score())
    sp = _names_shown(win)
    monkeypatch.setattr(win, "refresh", lambda *a, **k: win.show_page(win.current_page, keep_view=True))
    row = next(r for r in sp.names._rows.values() if "Bässe" in r.doubt.shown)
    row._pick(SN.Choice(ins="Tuba"))
    for _ in range(20):
        QApplication.processEvents()
    assert _plays(win, 1)[-1] == "Tuba" and sp.shown_view() == "names"
    win.undo()                                    # (one step back: still there)
    for _ in range(20):
        QApplication.processEvents()
    assert _plays(win, 1)[-1] == "Double Bass" and sp.shown_view() == "names"


def test_tab_stays_when_the_panel_is_built_again_but_not_for_a_page_chosen(win):
    from PySide6.QtWidgets import QApplication
    win.show_score(_score())
    sp = _names_shown(win)
    first = sp.dialog
    win.show_page(win.current_page, keep_view=True)
    for _ in range(20):
        QApplication.processEvents()
    assert sp.dialog is not first and sp.shown_view() == "names" and not sp.dialog._right.isVisible()
    win.show_page(win.project.pages[1])
    for _ in range(20):
        QApplication.processEvents()
    assert sp.shown_view() == "page"


def test_hidden_overview_is_not_worked_out_at_each_answer(win, monkeypatch):
    done = []
    ov = types.SimpleNamespace(_acache={1: 2}, _later=lambda: done.append(1), isVisible=lambda: shown)
    monkeypatch.setattr(win, "_pre_read_dialog", lambda: object(), raising=False)
    monkeypatch.setattr(win, "structure_pane", types.SimpleNamespace(overview=ov), raising=False)
    shown = False
    N._preview(win)
    assert not ov._acache and not done   # (its next display starts from the answers)
    shown = True
    N._preview(win)
    assert done


def test_labels_of_the_score_stay_out_of_the_dictionary():
    from partiscan.layout import _spec_instruments
    sp, = _specs("Contrebasse")
    sp.labels = ["Kbss."]
    assert "Kbss." in _spec_instruments([sp])[0]["aliases"]
    assert not any("Kbss." in e.get("aliases", []) for e in dic.load()["instruments"])
