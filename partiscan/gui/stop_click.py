"""Click on a Stop button (Corrections bar, mixer) seen from the audio thread.

While a page is being added to the score, the window may answer nothing for a second or two, and a click
waits until then. The audio thread keeps running: during playback it looks at the mouse itself, and stops
the sound as soon as the button is pressed over Stop. The click then reaches the window as usual, where
there is nothing left to stop.

Windows only; elsewhere the click is handled by the window."""
from __future__ import annotations

import sys


class _Windows:
    """Mouse and active window, readable from any thread."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self._ctypes, self._types = ctypes, wintypes
        u = self._u = ctypes.WinDLL("user32")      # (own copy: the argument types are not shared)
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]

    def pressed(self) -> bool:
        """Main button of the mouse down, or pressed since the last call."""
        key = 2 if self._u.GetSystemMetrics(23) else 1     # (SM_SWAPBUTTON: left-handed mouse)
        return bool(self._u.GetAsyncKeyState(key) & 0x8001)

    def cursor(self) -> tuple:
        p = self._types.POINT()
        self._u.GetCursorPos(self._ctypes.byref(p))
        return p.x, p.y

    def active(self) -> int:
        return int(self._u.GetForegroundWindow() or 0)

    def area_of(self, button) -> tuple | None:
        """(window, left, top, right, bottom) of a button in pixels of the screen (interface thread)."""
        from PySide6.QtCore import QPoint
        win = button.window()
        hwnd, k = int(win.winId()), win.devicePixelRatioF()
        at = button.mapTo(win, QPoint(0, 0))
        p = self._types.POINT(round(at.x() * k), round(at.y() * k))
        if not self._u.ClientToScreen(hwnd, self._ctypes.byref(p)):
            return None
        return hwnd, p.x, p.y, p.x + round(button.width() * k), p.y + round(button.height() * k)


class StopClick:
    def __init__(self, system=None):
        if system is None and sys.platform == "win32":
            system = _Windows()
        self.system = system
        self.buttons: list = []
        self._areas: tuple = ()    # (replaced as a whole: read by the audio thread without a lock)
        self._down = True

    def refresh(self) -> None:
        """Places of the buttons now (interface thread, during playback)."""
        from PySide6.QtWidgets import QApplication
        areas = ()
        if self.system is not None and QApplication.activePopupWidget() is None and \
                QApplication.activeModalWidget() is None:
            areas = tuple(a for a in (self.system.area_of(b) for b in self.buttons if b.isVisible()) if a)
        self._areas = areas

    def arm(self) -> None:
        """Start of playback: a press already made does not count."""
        if self.system is not None:
            self.system.pressed()
        self._down = True

    def clicked(self) -> bool:
        """Stop has just been pressed (audio thread)."""
        if self.system is None:
            return False
        down, was = self.system.pressed(), self._down
        self._down = down
        areas = self._areas
        if not down or was or not areas:
            return False
        win, (x, y) = self.system.active(), self.system.cursor()
        return any(a[0] == win and a[1] <= x < a[3] and a[2] <= y < a[4] for a in areas)
