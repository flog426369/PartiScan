"""Corrections bar: "Affichage" button (types of errors shown), playback block."""
import os
import sys
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import i18n  # noqa: E402
from partiscan import page_state as PS  # noqa: E402


@pytest.fixture
def win():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    saved = w.settings.value("issue_kinds_off", "[]")
    w.set_kinds_off(())
    # (one measure with a wrong rhythm, another one with a wrong accidental)
    w.all_issues = [NS(kind="", part_index=0, measure_index=0), NS(kind="accidentals", part_index=0, measure_index=1)]
    w.refresh = lambda *a, **k: None
    yield w
    w.settings.setValue("issue_kinds_off", saved)
    w.project.modified = False
    w.close()
    app.processEvents()


def test_hidden_type_is_hidden_everywhere(win):
    p = win.edition_pane.display_panel
    p.fill()
    assert p.rows["rhythm"].num.text() == "1" and p.rows["accidentals"].num.text() == "1"
    assert p.rows["key_signature"].isHidden() and not p.rows["length"].isHidden()
    p.rows["accidentals"].click()
    assert win._kinds_off() == {"accidentals"}
    assert [win._issue_kind(i) for i in win._counted_issues()] == ["rhythm"]
    assert [win._issue_kind(i) for i in win._issue_path()] == ["rhythm"]
    # chosen in the list just before: the list goes back to all the types shown
    win.set_kinds_off(())
    f = win.timing_filter
    f.blockSignals(True)
    f.setCurrentIndex(f.findData("accidentals"))
    f.blockSignals(False)
    win.set_kinds_off({"accidentals"})
    assert not f.currentData() and win.all_issues[1] not in win._shown_issues()


def test_all_none_and_kept(win):
    p = win.edition_pane.display_panel
    p.fill()
    p.none_b.click()
    assert win._kinds_off() == set(p.rows) and not win._counted_issues()
    win._kinds_off_cache = None                     # (read again from the settings: next session)
    assert win._kinds_off() == set(p.rows)
    p.all_b.click()
    assert not win._kinds_off() and len(win._counted_issues()) == 2


def test_button_says_how_many_types_are_hidden(win):
    b = win.edition_pane.display_b
    b.set_hidden(0)
    w0 = b.sizeHint().width()
    b.set_hidden(2)
    assert b.sizeHint().width() > w0
    c = PS.mode_card("edition", {0: PS.PageState(PS.CLEAN)}, measures=0, hidden=2)
    assert (c.title, c.sub, c.keys) == ("0 erreur(s)", "2 type(s) masqué(s)", ())
    assert PS.mode_card("edition", {0: PS.PageState(PS.CLEAN)}, measures=0) is None


def test_marks_and_overlay(win):
    p = win.edition_pane.display_panel
    p.fill()
    before = win.error_marks_on()
    p.marks.click()
    assert win.error_marks_on() is not before
    p.marks.click()
    assert win.error_marks_on() is before
    on = win.overlay_act.isChecked()
    p.overlay.click()
    assert win.overlay_act.isChecked() is not on and win.page_view.show_overlay is not on
    p.overlay.click()
    assert p.restored.isHidden()                    # (no page: nothing restored)


def test_playback_block(win):
    t = win.transport
    t.set_playing(True)
    t.set_time(75)
    assert t.time_label.text() == "1:15"
    t.set_playing(False)
    assert t.time_label.text() == "0:00"            # (its place is kept: nothing moves)
    t.set_short(True)
    assert t.time_label.isHidden()
    t.set_short(False)
    assert not t.time_label.isHidden()


@pytest.mark.parametrize("code", ["en", "de", "es"])
def test_texts_translated(code):
    from partiscan.gui.display_menu import KINDS
    saved = i18n.LANG[0]
    try:
        i18n.LANG[0] = code
        i18n._load(code)
        for s in [k for _k, k in KINDS] + ["Affichage", "Erreurs affichées", "Sur la partition", "Toutes", "Aucune",
                                           "Affichage : types d'erreurs, repères et image restaurée",
                                           "Repères de durée et d'altération", "Reconnaissance sur l'original",
                                           "Image restaurée", "2 type(s) masqué(s)", "Erreurs"]:
            assert i18n.tr(s) != s, s
    finally:
        i18n.LANG[0] = saved
        i18n._load(saved)


def test_same_names_of_the_errors_everywhere():
    from partiscan import i18n
    from partiscan.gui import display_menu, stats_dashboard
    from partiscan.score_checks import KIND_LABELS
    assert dict(display_menu.KINDS) == KIND_LABELS == stats_dashboard.KIND_LABELS
    assert KIND_LABELS["length"] == "Problème d'alignement des mesures"
    longest = max(KIND_LABELS.values(), key=len)
    assert longest in stats_dashboard._hbars([(longest, 3, "#fff")])
    saved = i18n.LANG[0]
    try:
        for code in ("en", "de", "es"):
            i18n.LANG[0] = code
            i18n._load(code)
            assert all(i18n.tr(v) != v for v in KIND_LABELS.values())
    finally:
        i18n.LANG[0] = saved
        i18n._load(saved)
