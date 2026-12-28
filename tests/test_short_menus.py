"""Shorter menus, "Add a text" window, Preferences in five pages, restart."""
import json
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWebEngineWidgets")


@pytest.fixture(scope="module")
def win():
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    st = QSettings("PartiScan", "PartiScan")
    keys = ("menu_shortcuts", "user_shortcuts", "recent_texts", "prefs_page", "issue_kinds_off", "error_marks")
    saved = {k: st.value(k) for k in keys}
    for k in keys:
        st.remove(k)
    st.setValue("menu_shortcuts", json.dumps({"menu:Notation/Clé…": "Ctrl+Alt+Shift+F2",
                                              "menu:Édition/Parties/Décaler les mesures…": "Ctrl+Alt+Shift+F5",
                                              "menu:Affichage/Agrandir la partition": "Ctrl+Alt+Shift+F3"}))
    st.setValue("user_shortcuts", json.dumps({"menu:Notation/Textes/Tempo/Italien/Largo": "Ctrl+Alt+Shift+F4"}))
    w = MainWindow()
    yield w
    for k, v in saved.items():
        st.remove(k) if v is None else st.setValue(k, v)
    w.project.modified = False
    w.close()
    app.processEvents()


def _menu(win, title):
    from partiscan.gui.main_window import _atext
    return next(a.menu() for a in win.menuBar().actions() if _atext(a).replace("&", "") == title)


def test_menus_are_short(win):
    for t in ("Édition", "Notes", "Notation", "Affichage"):
        n = len([a for a in _menu(win, t).actions() if not a.isSeparator() and a.property("modes") != "source,structure"])
        assert n <= 14, (t, n)


def test_chosen_shortcuts_follow_moved_entries(win):
    acts = dict(win._menubar_actions())
    assert acts["menu:Notation/Clé, armure, chiffrage/Clé…"].shortcut().toString() == "Ctrl+Alt+Shift+F2"
    assert acts["menu:Édition/Portées/Décaler les mesures…"].shortcut().toString() == "Ctrl+Alt+Shift+F5"
    assert win.zoom_in_act.shortcut().toString() == "Ctrl+Alt+Shift+F3"
    assert "panel:tb_text/Tempo/Italien/Largo" in win._user_sc
    done = []
    win.run = lambda op, *a: done.append(a)
    try:
        win._run_user_binding("panel:tb_text/Tempo/Italien/Largo")
    finally:
        del win.run
    assert done and done[0][:2] == ("tempo", "Largo")
    # the table itself is stable: applied at each start
    from partiscan.gui.main_window import MOVED_ENTRIES
    for old, new in MOVED_ENTRIES:
        assert old not in new
        if not new.endswith(("/", "(", "écran")):   # ("(Win+Maj+S)" follows the last one)
            assert new in acts, new


def test_playback_shortcuts_only_where_a_score_is_shown(win):
    for mode, on in (("home", False), ("edition", True), ("source", False), ("export", True), ("structure", False)):
        win._apply_mode_menus(mode)
        assert all(a.isEnabled() is on for a, _ in win._shortcut_modes), mode
    assert win.prev_page_act in win.actions()


def test_paste_a_screenshot_in_one_menu(win):
    f = _menu(win, "Fichier")
    f.aboutToShow.emit()
    assert win.capture_act in f.actions()   # no page yet
    win.project.pages.append(object())
    try:
        f.aboutToShow.emit()
        assert win.capture_act not in f.actions() and win.capture_act in _menu(win, "Source").actions()
    finally:
        win.project.pages.clear()


def test_search_of_a_text():
    from partiscan.gui.text_picker import search
    e = [("T", t, None) for t in ("poco rit.", "Très lent", "ritardando", "écrit", "Lent")]
    assert [x[1] for x in search(e, "RIT")] == ["ritardando", "poco rit.", "écrit"]
    assert [x[1] for x in search(e, "tres")] == ["Très lent"]


def test_text_window_recent_and_free(win):
    done = []
    win.run = lambda op, *a: done.append(a)
    try:
        win.text_picker("tb_text")
        pk = win._last_menu
        pk.search.setText("mot absent")
        pk._enter()
        assert done[-1] == ("text", "mot absent")
        win._last_menu = None
        win.text_picker("tb_text")
        pk = win._last_menu
        assert next(pk._leaves()).text() == "mot absent"   # last used first
        pk._enter()
        assert done[-1] == ("text", "mot absent") and len(win._recent_texts()) == 1
    finally:
        del win.run


def test_preferences_pages_and_kept_choices(win):
    from partiscan.gui.preferences import PreferencesDialog
    from partiscan.keymap import Keymap
    win.settings.setValue("prefs_page", "rules")   # page of a former version
    d = PreferencesDialog(win, Keymap(), "Academico", "Bravura")
    assert d._pref_keys == ["general", "reading", "keys", "display", "apps"]
    assert d.pref_nav.currentRow() == 1
    assert d.rules_box.body.isHidden() and d.advanced_box.body.isHidden()
    cb = next(iter(d.rule_boxes.values()))
    text = d.rules_state.text()
    cb.toggle()
    assert d.rules_state.text() != text
    d.pref_search.setText("symboles")   # setting under a closed title
    assert not d.advanced_box.body.isHidden()
    d.deleteLater()


def test_saving_preferences_keeps_the_error_types(win, monkeypatch):
    from partiscan.gui import preferences
    win.set_kinds_off(["range"])
    win.set_error_marks(False)
    monkeypatch.setattr(preferences.PreferencesDialog, "exec", lambda self: 1)
    try:
        win.edit_preferences()
        assert win._kinds_off() == {"range"} and win.error_marks_on() is False
    finally:
        win.set_kinds_off(())
        win.set_error_marks(True)


def test_restart_offered_after_a_theme_change(win, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from partiscan.gui import main_window, preferences
    asked, back = [], []
    monkeypatch.setattr(main_window, "ask", lambda *a, **k: (asked.append(a[1]), QMessageBox.Yes)[1])
    monkeypatch.setattr(win, "restart_app", lambda: back.append(1))
    monkeypatch.setattr(preferences.PreferencesDialog, "exec", lambda self: 1)
    old = win.settings.value("theme", "system")
    try:
        win.edit_preferences()
        assert not asked   # nothing changed
        monkeypatch.setattr(preferences.PreferencesDialog, "theme_choice",
                            lambda self: "light" if old != "light" else "dark")
        win.edit_preferences()
        assert asked and back
    finally:
        win.settings.setValue("theme", old)


def test_restart_given_up_with_the_closing(win, monkeypatch):
    monkeypatch.setattr(win, "close", lambda: False)
    win.restart_app()
    assert win.restart_wanted is False


def test_restart_command_and_environment(monkeypatch):
    import subprocess
    from partiscan import __main__ as M
    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", "--x")
    monkeypatch.setattr(M, "_OWN_ENV", {"QTWEBENGINE_CHROMIUM_FLAGS"})
    got = {}
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **k: got.update(cmd=cmd, **k))
    M.relaunch("/a b/x.psproj")
    assert got["cmd"][-1] == "/a b/x.psproj" and "QTWEBENGINE_CHROMIUM_FLAGS" not in got["env"]


def test_reading_settings_in_the_preferences_only(win, monkeypatch):
    from partiscan.gui import preferences
    from partiscan.omr import restore

    def texts(menu):
        for a in menu.actions():
            yield a.text()
            if a.menu():
                yield from texts(a.menu())
    menu = next(a.menu() for a in win.menuBar().actions() if a.text().replace("&", "") == "Reconnaissance")
    assert not [t for t in texts(menu) if "par instrument" in t or "Restauration" in t]
    before = restore.mode()

    def choose(dlg):
        assert dlg.restore_mode() == before
        dlg.restore_combo.setCurrentIndex(dlg.restore_combo.findData("never"))
        from PySide6.QtWidgets import QPushButton
        next(b for b in dlg.findChildren(QPushButton) if b.text().startswith("Dictionnaires de rec")).click()
        return 1
    monkeypatch.setattr(preferences.PreferencesDialog, "exec", choose)
    opened = []
    monkeypatch.setattr(win, "edit_dictionaries", lambda: opened.append(1))
    try:
        win.edit_preferences()
        assert restore.mode() == "never" and str(win.settings.value("restore_mode")) == "never"
        assert opened
    finally:
        win._set_restore_mode(before)


def test_add_staff_entry_starts_the_tool_of_the_page(win, monkeypatch):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QPushButton
    tool = QPushButton()
    tool.setCheckable(True)
    pane = SimpleNamespace(dialog=SimpleNamespace(add_staff=tool), isVisible=lambda: True)
    monkeypatch.setattr(win, "structure_pane", pane)
    win._toggle_add_staff()
    assert tool.isChecked()   # its button of the old mode bar is hidden: not needed
    win._sync_add_staff_act()
    assert win.add_staff_act.isChecked()
    win._toggle_add_staff()
    assert not tool.isChecked()
    tool.setEnabled(False)
    win._toggle_add_staff()
    assert not tool.isChecked()


def _page(win, i, **kw):
    from partiscan.project import PageImage
    p = PageImage.__new__(PageImage)
    p.__dict__.update({"index": i, "read": True, "source_dirty": False, "uncertain_systems": [], "confirm": [],
                       "checked_cells": [], **kw})
    return p


@pytest.fixture()
def pages(win, monkeypatch):
    """Four pages: 1 checked, 2 to check, 3 and 4 not read; page 2 displayed."""
    pp = [_page(win, 0), _page(win, 1, uncertain_systems=[0]), _page(win, 2, read=False), _page(win, 3, read=False)]
    from types import SimpleNamespace
    pr = SimpleNamespace(pages=pp, score=SimpleNamespace(parts=[1], kind="score"), is_score_parts=lambda: False)
    monkeypatch.setattr(win, "project", pr)
    monkeypatch.setattr(win, "_selected_pages", lambda: [])
    monkeypatch.setattr(win, "_pages_to_read", lambda: [p for p in pp if not p.read])
    monkeypatch.setattr(win, "_target_pages", lambda: pp[1:2])
    monkeypatch.setattr(win, "mode", "structure")
    return pp


def test_reading_commands_follow_the_page(win, pages, monkeypatch):
    st = win.reading.states()
    assert st["page"] == ("Relire la page 2", True)
    assert st["from"] == ("Lire à partir de la page 2", True)
    assert st["unread"] == ("Lire les 2 pages non lues", True)
    assert st["verified"] == ("Page 2 vérifiée", True) and st["all_verified"] == ("Toutes les pages vérifiées (1)", True)
    monkeypatch.setattr(win, "_target_pages", lambda: pages[:2])
    st = win.reading.states()
    assert st["page"][0] == "Relire les 2 pages" and st["verified"][0] == "2 pages vérifiées"
    monkeypatch.setattr(win, "_target_pages", lambda: pages[3:])
    st = win.reading.states()
    assert st["page"] == ("Lire la page 4", True) and not st["from"][1] and not st["verified"][1]
    for p in pages:
        p.read, p.uncertain_systems = True, []
    st = win.reading.states()
    assert st["unread"] == ("Lire les pages non lues", False) and st["all_verified"][1] is False


def test_same_commands_in_the_bar_and_the_menu(win, pages):
    top = [a for a in _menu(win, "Reconnaissance").actions()]
    arrow = win.structure_pane.read_b.menu()
    acts = [a for a in arrow.actions() if not a.isSeparator() and a.data() != "header"]
    assert acts == list(win.reading.acts.values()) and all(a in top for a in acts)
    pages[1].uncertain_systems = []
    arrow.aboutToShow.emit()
    assert not win.reading.acts["verified"].isEnabled()
    arrow.aboutToHide.emit()
    assert win.reading.acts["verified"].isEnabled()   # its shortcut answers when the menu is closed


def test_bar_button_does_not_repeat_the_blue_one(win, pages, monkeypatch):
    monkeypatch.setattr(win.blue, "action", ("confirm", None))
    assert win.reading.bar_text() == "Relire la page 2"
    monkeypatch.setattr(win.blue, "action", ("read", None))
    assert win.reading.bar_text() == "Lire à partir de la page 2"


def test_systems_tools_hidden_for_separate_parts(win, pages, monkeypatch):
    monkeypatch.setattr(win, "_systems_layer", lambda: None)
    win._sync_recognition_menu()
    assert all(a.isVisible() for a in win.page_sys_acts.values())
    win.project.score.kind = "part"
    win._sync_recognition_menu()
    assert not any(a.isVisible() for a in win.page_sys_acts.values()) and win.detect_act.isVisible()
    win._release_recognition_menu()


def test_whole_score_asks_what_to_keep(win, pages, monkeypatch):
    from partiscan.gui import reading_commands as RC
    done = []
    monkeypatch.setattr(win, "_corrected_count", lambda pp: 3)
    monkeypatch.setattr(win, "read_command", lambda pp, **k: done.append((len(pp), k)))
    monkeypatch.setattr(win, "restart_recognition", lambda **k: done.append(k))
    monkeypatch.setattr(RC.WholeScoreDialog, "exec", lambda d: 0)
    win.reading.read_whole()
    assert not done
    said = []

    def accept(d):
        said.extend(t.text() for t in d.lost)
        return 1
    monkeypatch.setattr(RC.WholeScoreDialog, "exec", accept)
    win.reading.read_whole()
    assert done == [(4, {"confirmed": True})] and said[0].startswith("3 mesure")   # (plural set by the display)
    monkeypatch.setattr(RC.WholeScoreDialog, "exec", lambda d: d.from_scratch.setChecked(True) or 1)
    win.reading.read_whole()
    assert done[1] == {"confirmed": True}


def test_shortcut_names_do_not_follow_the_selection(win, pages):
    before = [k for k, _ in win._menubar_actions()]
    win.reading.sync()
    assert [k for k, _ in win._menubar_actions()] == before
    assert "menu:Reconnaissance/Lire ou relire les pages sélectionnées" in before
    assert "menu:Reconnaissance/Ajouter une portée non détectée" in before


def test_reading_page_not_confused_with_the_playback():
    from partiscan.gui.preferences import PreferencesDialog
    from partiscan.i18n_runtime import __dict__ as d
    assert dict((k, t) for k, t, *_ in PreferencesDialog.CATEGORIES)["reading"] == "Lecture partitions"
    assert any(isinstance(v, dict) and "Lecture partitions" in v for v in d.values())
