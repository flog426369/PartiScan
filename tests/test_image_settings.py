"""Settings of the image in Source mode: preview first, then applied to the chosen pages; question when leaving."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture
def source(monkeypatch):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    from partiscan.omr.image import save_png
    from partiscan.model import PageImage
    w = MainWindow()
    img = np.full((600, 420), 235, np.uint8)
    for y in range(100, 500, 100):
        for k in range(5):
            img[y + k * 8, 40:380] = 30
    for i in range(4):
        save_png(os.path.join(w.project.workdir, f"p{i}.png"), img)
        w.project.pages.append(PageImage(index=i, source=f"p{i}", image_file=f"p{i}.png"))
    w.refresh_pages()
    w.set_mode("source", force=True)
    w.show_page(w.project.pages[0])
    app.processEvents()
    asked = []
    w.answers = []
    from PySide6.QtWidgets import QMessageBox

    def fake(_parent, title, text, *_a, **k):
        asked.append((title, text, k.get("yes")))
        return w.answers.pop(0) if w.answers else QMessageBox.StandardButton.Cancel
    monkeypatch.setattr("partiscan.gui.modes.ask", fake)
    w.asked = asked
    yield w
    w.source_pane.panel.forget()
    w.project.modified = False
    w.close()
    app.processEvents()


def _prep(w):
    return [dict(p.prep or {}) for p in w.project.pages]


def test_setting_of_an_unread_page_is_a_preview_until_applied(source):
    w, pane, panel = source, source.source_pane, source.source_pane.panel
    before = pane.viewer.item.pixmap().width()
    panel.scale.setValue(1.5)
    panel._flush()
    assert pane.viewer.item.pixmap().width() > before and _prep(w) == [{}] * 4
    assert panel.changes() == [("Résolution", "× 1,00", "× 1,50")]
    assert panel.apply_b.isEnabled() and "1" in panel.foot_title.text()
    panel.scale.setValue(1.0)   # back to the setting of the page: nothing left to apply
    panel._flush()
    assert not panel.has_held() and not panel.apply_b.isEnabled()
    panel.scale.setValue(1.5)
    panel.apply_b.click()       # the change just typed is not forgotten
    assert w.project.pages[0].prep.get("scale") == 1.5 and not w.project.pages[1].prep
    assert not panel.has_held()


def test_pages_are_chosen_after_the_setting(source):
    w, panel = source, source.source_pane.panel
    w.project.pages[3].prep = {"deskew": 1.0}
    panel.clean.setValue(2)
    panel._flush()
    panel.set_scope("all")
    assert panel.apply_text() == "Appliquer aux 4 pages"
    panel.apply_b.click()
    assert [p.prep.get("clean") for p in w.project.pages] == [2] * 4
    assert w.project.pages[3].prep.get("deskew") == 1.0   # only the changed setting is copied
    assert panel.scope() == "page"
    w._undo_redo(False)
    assert [p.prep.get("clean") for p in w.project.pages] == [None] * 4   # one step


def test_automatic_buttons_are_previews_worked_out_for_each_page(source, monkeypatch):
    w, pane, panel = source, source.source_pane, source.source_pane.panel
    monkeypatch.setattr(pane, "_auto_value", lambda page, op, prep: 1.1 + page.index / 10)
    panel.hold("scale", "auto", True)
    assert _prep(w) == [{}] * 4 and panel.scale.value() == pytest.approx(1.1)
    panel.set_scope("all")
    assert "chaque page" in panel.note.text()
    assert pane.apply_held()
    assert [round(p.prep["scale"], 2) for p in w.project.pages] == [1.1, 1.2, 1.3, 1.4]
    panel.hold_base("orig")
    assert w.project.pages[0].prep and panel.scale.value() == 1.0
    panel.drop()
    assert panel.scale.value() == pytest.approx(1.1)
    panel.hold_base("orig")
    pane.apply_held()
    assert not w.project.pages[0].prep and w.project.pages[1].prep


def test_automatic_optimisation_is_a_preview(source):
    w, pane, panel = source, source.source_pane, source.source_pane.panel
    panel.hold_base("auto")
    assert _prep(w) == [{}] * 4 and "Optimisation" in panel.foot_title.text()
    shown = pane._held_prep(w.project.pages[0])
    pane.apply_held()
    assert dict(w.project.pages[0].prep) == shown


def test_question_when_leaving(source, tmp_path):
    from PySide6.QtWidgets import QMessageBox
    B = QMessageBox.StandardButton
    w, pane, panel = source, source.source_pane, source.source_pane.panel
    pages = w.project.pages
    pane.strip.panel_b.setChecked(True)
    panel.hold("deskew", 1.2)
    w.show_page(pages[1])                      # stay
    assert w.current_page is pages[0] and panel.has_held()
    assert "0,00° → 1,20°" in w.asked[-1][1]
    w.set_mode("structure")
    assert w.mode == "source"
    w.project.path = str(tmp_path / "x.psproj")
    assert w.save_project() is False
    pane.strip.panel_b.setChecked(False)
    assert pane.strip.panel_b.isChecked()
    assert not w._confirm_discard()
    assert len(w.asked) == 5
    w.answers = [B.No]                         # do not apply
    w.show_page(pages[1])
    assert w.current_page is pages[1] and not panel.has_held() and _prep(w) == [{}] * 4
    panel.hold("deskew", 0.8)
    w.answers = [B.Yes]                        # apply, then leave
    w.show_page(pages[2])
    assert w.current_page is pages[2] and pages[1].prep["deskew"] == 0.8
    n = len(w.asked)
    w.show_page(pages[0])                      # nothing waiting: no question
    assert len(w.asked) == n


def test_undo_forgets_the_preview_first(source):
    w, panel = source, source.source_pane.panel
    panel.hold("clean", 1)
    w.source_pane.apply_held()
    panel.hold("clean", 3, True)
    w._undo_redo(False)
    assert not panel.has_held() and w.project.pages[0].prep["clean"] == 1 and panel.clean.value() == 1
    w._undo_redo(False)
    assert not w.project.pages[0].prep.get("clean")


def test_choosing_pages_keeps_the_preview(source):
    from PySide6.QtCore import Qt
    w, panel = source, source.source_pane.panel
    panel.hold("clean", 1)
    lst = w.pages_list
    for i in range(lst.count()):
        it = lst.item(i)
        if it.data(Qt.UserRole) in (0, 1, 2):
            it.setSelected(True)
    w._update_sel_chips()
    assert panel.has_held() and w.current_page is w.project.pages[0] and not w.asked
    assert panel.scope_b["sel"].isEnabled() and "3" in panel.scope_b["sel"].text()
    panel.set_scope("sel")
    w.source_pane.apply_held()
    assert [p.prep.get("clean", 0) for p in w.project.pages] == [1, 1, 1, 0]


def test_nothing_to_change_asks_nothing(source):
    w, panel = source, source.source_pane.panel
    panel.hold_base("orig")
    w.show_page(w.project.pages[1])
    assert w.current_page is w.project.pages[1] and not panel.has_held() and not w.asked
