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


def test_oldest_macos_of_a_library(tmp_path):
    import importlib.util
    import struct
    root = os.path.join(os.path.dirname(__file__), "..", "packaging", "macos")
    spec = importlib.util.spec_from_file_location("min_macos", os.path.join(root, "min_macos.py"))
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)

    def lib(cpu, major):
        cmd = struct.pack("<IIIIII", 0x32, 24, 1, major << 16, 26 << 16, 0)
        return struct.pack("<IIIIIIII", 0xFEEDFACF, cpu, 0, 6, 1, len(cmd), 0, 0) + cmd
    intel, arm = lib(0x01000007, 13), lib(0x0100000C, 15)
    fat = struct.pack(">II", 0xCAFEBABE, 2) + struct.pack(">IIIII", 0, 0, 48, len(intel), 0) \
        + struct.pack(">IIIII", 0, 0, 48 + len(intel), len(arm), 0) + intel + arm
    (tmp_path / "both.dylib").write_bytes(fat)
    (tmp_path / "text.txt").write_text("nothing")
    assert mm.minimum(str(tmp_path / "both.dylib")) == [("x86_64", (13, 0)), ("arm64", (15, 0))]
    assert mm.too_recent(str(tmp_path), (13, 0), "x86_64") == (1, [])
    assert mm.too_recent(str(tmp_path), (13, 0), "arm64") == (1, [((15, 0), "both.dylib")])
    assert mm.is_binding("Contents/Frameworks/PySide6/QtCore.abi3.so")
    assert not mm.is_binding("Contents/Frameworks/PySide6/Qt/lib/QtCore.framework/Versions/A/QtCore")
    assert not mm.is_binding("Contents/Frameworks/cv2/cv2.abi3.so")
    # the version announced is the one checked
    with open(os.path.join(root, "min_version.sh"), encoding="utf-8") as f:
        version = f.read().split('"')[1]
    with open(os.path.join(root, "PartiScan.spec"), encoding="utf-8") as f:
        assert f'"LSMinimumSystemVersion": "{version}"' in f.read()
