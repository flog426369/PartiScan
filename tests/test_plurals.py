"""Plurals of the counted texts ("3 page(s)" → "3 pages")."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.plurals import plurals  # noqa: E402


def test_french():
    assert plurals("3 mesure(s) fausse(s) corrigée(s) sur 10 ; 1 altération(s) corrigée(s).") == \
        "3 mesures fausses corrigées sur 10 ; 1 altération corrigée."
    assert plurals("0 page(s)") == "0 page"
    assert plurals("42 partie(s) → 1 fichier MusicXML") == "42 parties → 1 fichier MusicXML"
    assert plurals("Supprimer la ou les page(s) ?") == "Supprimer la ou les page(s) ?"   # no number
    assert plurals("Ctrl+1 : page(s)") == "Ctrl+1 : page(s)"


def test_other_languages():
    assert plurals("0 measure(s)", "en") == "0 measures"
    assert plurals("1 measure(s)", "en") == "1 measure"
    assert plurals("Diese Seite hat 1 korrigierte(n) Takt(e).", "de") == "Diese Seite hat 1 korrigierten Takt."
    assert plurals("Diese Seite hat 4 korrigierte(n) Takt(e).", "de") == "Diese Seite hat 4 korrigierte Takte."
    assert plurals("2 compás(es), 1 alteración(es)", "es") == "2 compases, 1 alteración"


def test_widgets_french():
    import pytest
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    from partiscan import i18n
    if i18n.LANG[0] != "fr":
        pytest.skip("interface in another language")
    i18n._patch_setters()
    i18n._hook_plurals_fr()
    i18n._hook_message_boxes()
    assert QLabel("3 page(s)").text() == "3 pages"
    lab = QLabel()
    lab.setText("1 mesure(s) à vérifier")
    assert lab.text() == "1 mesure à vérifier"
    assert app is not None
