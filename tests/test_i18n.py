"""Interface translation: no event filter on the whole application (it made PartiScan
crash), composed texts translated, opening a project in English."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import i18n  # noqa: E402


@pytest.fixture
def lang():
    saved = i18n.LANG[0]

    def use(code):
        i18n.LANG[0] = code
        i18n._load(code)
    yield use
    i18n.LANG[0] = saved
    i18n._load(saved)


def test_composes(lang):
    lang("en")
    assert i18n.tr("Titre :") == "Title:"
    assert i18n.tr("Toutes les erreurs (12)") == "All errors (12)"
    assert i18n.tr("+2  seconde au-dessus") == "+2  second above"
    assert i18n.tr("Instrument « Flûte » ajouté.") == "Instrument “Flûte” added."
    assert i18n.tr("Sol M / Mi m") == "G major / E minor"
    assert i18n.tr("Texte inconnu du catalogue") == "Texte inconnu du catalogue"
    lang("de")
    assert i18n.tr("Si♭ M / Sol m") == "B-Dur / g-Moll"
    assert i18n.tr("Couper") == "Ausschneiden"


def test_consistent_presets():
    """Each translation keeps as many "#" as the French text (values carried over)."""
    from partiscan.i18n_complements import COMPLEMENTS
    for fr, tr_ in COMPLEMENTS.items():
        assert len(tr_) == 3 and all(tr_), fr
        if "#" in fr:
            assert all(t.count("#") == fr.count("#") for t in tr_), fr


def test_no_global_filter_and_opening_in_english(tmp_path):
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import QObject, Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    installed = []
    orig = QApplication.installEventFilter

    def spy(self, f):
        installed.append(f)
        return orig(self, f)
    QApplication.installEventFilter = spy
    try:
        i18n.install(app, "en")
        from partiscan import crashdump
        crashdump.install_event_ring(app, str(tmp_path))
    finally:
        QApplication.installEventFilter = orig
    assert not [f for f in installed if isinstance(f, QObject)], "filtre d'événements sur toute l'application"
    i18n._load("fr")
    i18n.LANG[0] = "fr"
