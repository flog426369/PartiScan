"""Debug mode: Ctrl key held down while PartiScan starts (or PS_DEBUG=1).

In debug mode only: choice of the recognition engine (Home, Re-read, Recognition menu), notification
bell, "debug" in the window title. Otherwise the engine is always HOMR/PS."""
from __future__ import annotations

import os
import sys

ON = [False]


def _ctrl_down() -> bool:
    if sys.platform == "win32":
        try:
            import ctypes
            return bool(ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)   # VK_CONTROL
        except Exception:  # noqa: BLE001
            pass
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication
        return bool(QGuiApplication.queryKeyboardModifiers() & Qt.ControlModifier)
    except Exception:  # noqa: BLE001
        return False


def detect() -> bool:
    """Called during start-up (several times: the key may be pressed a little late)."""
    if not ON[0] and (os.environ.get("PS_DEBUG") or _ctrl_down()):
        ON[0] = True
    return ON[0]


def on() -> bool:
    return ON[0]
