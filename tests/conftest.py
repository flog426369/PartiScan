"""Tests isolated from personal data: the user's dictionaries, learned labels and learning
profiles (AppData\\Roaming\\PartiScan on Windows) are not read. Without this, a test could
fail on the user's PC and nowhere else (label "Fl./Picc." learned as Piccolo)."""
import gc
import os
import sys
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="partiscan_tests_")
os.environ["APPDATA"] = _TMP
os.environ["XDG_CONFIG_HOME"] = _TMP
os.environ.pop("PARTISCAN_LEARNING_DIR", None)

# settings (registry on Windows: not moved by APPDATA): never read nor written by a test
try:
    from PySide6 import QtCore
except ImportError:
    QtCore = None

if QtCore is not None:
    _Real = QtCore.QSettings
    _Real.setPath(_Real.Format.IniFormat, _Real.Scope.UserScope, _TMP)

    class _TestSettings(_Real):
        def __init__(self, *args):
            if len(args) == 2 and all(isinstance(a, str) for a in args):
                args = (_Real.Format.IniFormat, _Real.Scope.UserScope, *args)
            super().__init__(*args)

    QtCore.QSettings = _TestSettings


_seen = [0]


@pytest.fixture(autouse=True)
def _windows_collected():
    """Closed main windows are collected between two tests: collected by chance during the construction of
    the next one, their Qt objects stop Python (access violation, seen on Windows)."""
    yield
    mw = sys.modules.get("partiscan.gui.main_window")
    app = QtCore.QCoreApplication.instance() if mw is not None else None
    n = sum(isinstance(w, mw.MainWindow) for w in app.topLevelWidgets()) if app is not None else 0
    if n > _seen[0]:   # (a window was built by this test)
        gc.unfreeze()   # (objects of the open score set apart: partiscan.collection)
        gc.collect()
        n = sum(isinstance(w, mw.MainWindow) for w in app.topLevelWidgets())
    _seen[0] = n
