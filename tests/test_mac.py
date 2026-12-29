"""macOS: menu bar shown in the title bar, processor threads counted per core."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import cpu  # noqa: E402


def test_menu_bar_hidden_by_qt_is_shown():
    from PySide6.QtWidgets import QApplication, QMainWindow, QMenuBar
    from partiscan.gui.titlebar import TitleBar
    app = QApplication.instance() or QApplication([])
    win = QMainWindow()
    mb = QMenuBar()
    mb.hide()   # what Qt does by itself on macOS
    mb.addMenu("Menu")
    win.setMenuWidget(TitleBar(win, mb))
    win.show()
    app.processEvents()
    assert mb.isVisible()
    win.close()


def _mac(monkeypatch, logical, **keys):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(os, "cpu_count", lambda: logical)
    monkeypatch.setattr(cpu, "_mac", [])
    monkeypatch.setattr(cpu, "_sysctl", lambda n: keys.get(n.split(".")[1], 0))
    return cpu.threads()


def test_threads_mac(monkeypatch):
    assert _mac(monkeypatch, 8, physicalcpu=4) == 8                    # two threads per core: unchanged
    assert _mac(monkeypatch, 6, physicalcpu=6) == 12                   # one thread per core
    assert _mac(monkeypatch, 10, physicalcpu=10, perflevel0=8) == 16   # performance cores only
    assert _mac(monkeypatch, 4) == 4                                   # sysctl gives nothing


def test_threads_elsewhere(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "cpu_count", lambda: 6)
    assert cpu.threads() == 6


def test_language_of_the_user_first(monkeypatch):
    from partiscan import i18n, mac_language
    for langs, expected in ((["fr-FR", "en-US"], "fr"), (["it-IT", "de-DE"], "de"), (["en-GB"], "en_GB")):
        monkeypatch.setattr(mac_language, "preferred_languages", lambda v=langs: v)
        assert i18n.system_language() == expected
