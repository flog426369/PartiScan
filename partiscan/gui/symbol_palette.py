"""Graphical palette for the menus of the right-hand bar (clefs, key signatures, time
signatures, dynamics, barlines…): choices that have a symbol are shown as an icon grid,
the others as text rows. Built from the usual menu: same actions, same shortcuts.

- a 2nd click on the button that opened it closes it;
- the pin turns it into a floating window, which stays open to repeat the operation
  (closed with its cross).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QSize, Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)


def _c():
    from ..theme import colors
    return colors()


def icon_color() -> str:
    """Symbol colour: that of the bars' text (light in the dark theme)."""
    return _c()["bar_fg"]


class SymbolPalette(QFrame):
    COLS = 4
    ICON = 46
    closed = Signal(str)  # panel name

    def __init__(self, menu: QMenu, parent=None, title: str = "", name: str = ""):
        super().__init__(parent, Qt.Popup)
        self.menu = menu  # keeps the actions alive
        self.name = name
        self.title = title
        self.pinned = False
        self.closed_at = 0.0
        self.on_right = None  # right-click on an entry: function(action) (keyboard shortcut)
        c = _c()
        self.setObjectName("palette")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setStyleSheet(
            f"QFrame#palette{{background:{c['bar']};border:1px solid {c['bar_hover_border']};border-radius:6px;}}"
            f"QLabel{{color:{c['bar_fg']};font-weight:600;padding:4px 2px 1px 2px;}}"
            f"QLabel#title{{font-size:13px;padding:2px;}}"
            f"QToolButton{{color:{c['bar_fg']};background:transparent;border:1px solid transparent;"
            f"border-radius:4px;padding:2px 6px;}}"
            f"QToolButton:hover{{background:{c['bar_hover']};border-color:{c['bar_hover_border']};}}"
            f"QToolButton:checked{{background:{c['bar_hover']};}}"
            f"QPushButton{{color:{c['bar_fg']};background:transparent;border:1px solid transparent;"
            f"border-radius:4px;padding:4px 8px;text-align:left;}}"
            f"QPushButton:hover{{background:{c['bar_hover']};border-color:{c['bar_hover_border']};}}"
            f"QToolButton#sym{{background:{c['bar_hover']};border:1px solid {c['bar_hover_border']};padding:1px;"
            f"font-size:11px;}}"
            f"QToolButton#sym:hover{{border-color:#3d8bfd;background:{c['bar']};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
        lay.setSpacing(2)
        # header: title and pin (floating window)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        tl = QLabel(title)
        tl.setObjectName("title")
        head.addWidget(tl, 1)
        self.pin = QToolButton()
        self.pin.setText("📌")
        self.pin.setCheckable(True)
        self.pin.setToolTip("Garder ouvert (fenêtre flottante, pour répéter l'opération)")
        self.pin.setFocusPolicy(Qt.NoFocus)
        self.pin.clicked.connect(self._pin)
        head.addWidget(self.pin)
        lay.addLayout(head)
        grid, col = None, 0
        for a in menu.actions():
            if a.isSeparator():
                grid = None
                if a.text():
                    lay.addWidget(QLabel(a.text()))
                else:
                    sp = QWidget()
                    sp.setFixedHeight(4)
                    lay.addWidget(sp)
                continue
            if not a.isVisible():
                continue
            if not a.icon().isNull() and a.menu() is None:
                cap = a.property("caption")
                if grid is None:
                    gw = QWidget()
                    grid = QGridLayout(gw)
                    grid.setContentsMargins(0, 2, 0, 2)
                    grid.setSpacing(4)
                    lay.addWidget(gw)
                    col = 0
                b = QToolButton()
                b.setObjectName("sym")
                b.setIcon(a.icon())
                b.setIconSize(QSize(self.ICON, self.ICON))
                if cap:
                    b.setText(str(cap))
                    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
                    b.setFixedSize(self.ICON + 46, self.ICON + 26)
                else:
                    b.setFixedSize(self.ICON + 8, self.ICON + 8)
                tip = a.text().split("\t")[0].replace("&", "")
                from .shortcuts_help import display_key
                sc = display_key(a.shortcut().toString(QKeySequence.PortableText))   # "Maj", as everywhere else
                b.setToolTip(tip + (f" ({sc})" if sc else ""))
                b.setEnabled(a.isEnabled())
                b.clicked.connect(lambda _=False, a=a: self._fire(a))
                self._right(b, a)
                grid.addWidget(b, col // self.COLS, col % self.COLS)
                col += 1
                continue
            grid = None
            b = QPushButton()
            b.setFlat(True)
            txt = a.text().replace("&", "").replace("\t", "    ")
            b.setText(txt + ("  ▸" if a.menu() is not None else ""))
            b.setEnabled(a.isEnabled())
            if a.menu() is not None:
                b.clicked.connect(lambda _=False, m=a.menu(), w=b: self._submenu(m, w))
            else:
                b.clicked.connect(lambda _=False, a=a: self._fire(a))
                self._right(b, a)
            lay.addWidget(b)

    # ------------------------------------------------------------------ actions
    def _right(self, b, a):
        b.setContextMenuPolicy(Qt.CustomContextMenu)
        b.customContextMenuRequested.connect(lambda _p, a=a: self._right_click(a))

    def _right_click(self, a):
        if self.on_right is None:
            return
        if not self.pinned:
            self.close()
        self.on_right(a)

    def _fire(self, action):
        if not self.pinned:
            self.close()
        action.trigger()

    def _submenu(self, m: QMenu, w):
        if not self.pinned:
            m.aboutToHide.connect(self.close)
        m.popup(w.mapToGlobal(QPoint(-m.sizeHint().width() - 2, 0)))

    def _pin(self, on: bool):
        """Floating window (stays open) or transient palette."""
        pos = self.pos()
        self.pinned = bool(on)
        self.hide()
        if on:
            self.setWindowFlags(Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
            self.setWindowTitle(self.title or "Palette")
        else:
            self.setWindowFlags(Qt.Popup)
        self.move(pos)
        self.show()

    def hideEvent(self, ev):  # noqa: N802
        self.closed_at = time.monotonic()
        super().hideEvent(ev)

    def closeEvent(self, ev):  # noqa: N802
        self.closed.emit(self.name)
        super().closeEvent(ev)

    def popup_at(self, p: QPoint):
        self.adjustSize()
        scr = self.screen().availableGeometry() if self.screen() else None
        if scr is not None:
            p.setY(max(scr.top(), min(p.y(), scr.bottom() - self.sizeHint().height())))
            p.setX(max(scr.left(), min(p.x(), scr.right() - self.sizeHint().width())))
        self.move(p)
        self.show()

    def popup_left_of(self, button):
        self.adjustSize()
        self.popup_at(button.mapToGlobal(QPoint(-self.sizeHint().width() - 4, 0)))
