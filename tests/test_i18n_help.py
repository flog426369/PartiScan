"""Help, keyboard shortcuts and objects per instrument: no more French in the translated
interface (version 0.51.52)."""
import contextlib
import os
import re
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")

FRENCH = re.compile(r"\b(puis|Maj|Échap|Entrée|Suppr|pavé|Éditeur|modifiée?s?|partition|portée|mesures?)\b")


@contextlib.contextmanager
def language(lang):
    from partiscan import i18n
    old = i18n.LANG[0]
    i18n._load(lang)
    i18n.LANG[0] = lang
    try:
        yield i18n
    finally:
        i18n._load(old)
        i18n.LANG[0] = old


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("lang", ["en", "de", "es"])
def test_help_guide_translated(lang):
    from partiscan.gui.help_dialog import HELP_HTML, help_html
    t = help_html(lang)
    assert t != HELP_HTML
    # same anchors and same number of sections as the French guide
    assert re.findall(r'name="(\w+)"', t) == re.findall(r'name="(\w+)"', HELP_HTML)
    assert t.count("<li>") == HELP_HTML.count("<li>")
    assert not re.search(r"\b(la partition|les portées|des mesures|Préférences)\b", t)


def test_help_guide_french_by_default():
    from partiscan.gui.help_dialog import HELP_HTML, help_html
    assert help_html("fr") == HELP_HTML


@pytest.mark.parametrize("lang", ["en", "de", "es"])
def test_shortcuts_dialog_translated(app, lang):
    from PySide6.QtWidgets import QMainWindow
    from partiscan.keymap import Keymap
    with language(lang) as i18n:
        from partiscan.gui.shortcuts_help import ShortcutsDialog
        w = QMainWindow()
        w.keymap = Keymap()
        m = w.menuBar().addMenu(i18n.tr("Fichier"))
        m.addAction(i18n.tr("Enregistrer")).setShortcut("Ctrl+Shift+S")
        d = ShortcutsDialog(w)
        text = d.view.toPlainText()
        titles = [d.nav.item(i).text() for i in range(d.nav.count())]
        bad = [ln for ln in text.splitlines() + titles if FRENCH.search(ln)]
        assert not bad, bad[:10]
        assert "Raccourcis" not in d.model_lbl.text()
        d.search.setText("zzzz")
        assert "zzzz" in d.view.toPlainText() and "Aucune" not in d.view.toPlainText()
        d.deleteLater()


def test_shortcut_text_translated():
    with language("en"):
        from partiscan.gui.shortcut_dialog import readable
        assert readable("Shift+R, 3") == "Shift+R then 3"
        assert readable("") == "none"
    with language("de"):
        from partiscan.gui.shortcuts_help import display_key
        assert display_key("Ctrl+Shift+Delete") == "Strg+Umschalt+Entf"
    from partiscan.gui.shortcut_dialog import readable
    assert readable("Shift+R, 3") == "Maj+R puis 3"


def test_rules_dialog_translated(app):
    pytest.importorskip("verovio")
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    from partiscan.instrument_rules import Rules
    with language("en"):
        from partiscan.gui.rules_dialogs import InstrumentRulesDialog
        d = InstrumentRulesDialog(None, Rules({}))
        items = []
        it = QTreeWidgetItemIterator(d.tree)
        while it.value():
            items.append(it.value())
            it += 1
        d.tree.setCurrentItem(items[1])
        next(iter(d.tiles.values())).click()
        texts = [i.text(0) for i in items]
        assert "Unidentified instrument" in texts
        assert not any(t in texts for t in ("Voix", "Bois", "Ténor", "Chœur", "Instrument non identifié"))
        assert not [t for t in texts if "modifié" in t]
        assert any("(1 modified)" in t for t in texts)
        # data: English identifiers of the dictionary
        assert any(i.data(0, 0x0100)[1] == "Tenor" for i in items if i.data(0, 0x0100))
        d.deleteLater()


def test_jump_bar_in_view_menu():
    src = open(os.path.join(os.path.dirname(__file__), "..", "partiscan", "gui", "main_window.py"),
               encoding="utf-8").read()
    i = src.index('v = mb.addMenu("&Affichage")')
    j = src.index('"jump_bar", "Barre de saut')
    assert i < j < i + 1200
    assert src.count('"jump_bar", "Barre de saut') == 1
