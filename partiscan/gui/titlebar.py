"""PartiScan title bar, like MuseScore's: the window no longer has the Windows frame; the
top row holds the icon, the menus, the project title and the minimise / maximise / close
buttons. Moving (with snapping to the screen edges) and resizing are left to the system
(startSystemMove / startSystemResize).

Preferences ▸ Display: "Windows title bar" restores the usual frame (the menu row then
stays under the system title bar)."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenuBar, QSizePolicy, QToolButton, QWidget

BORDER = 6   # width (px) of the resize area at the edge of the window


def _colors():
    from ..theme import colors
    return colors()


class _WinButton(QToolButton):
    """Minimise / maximise / close button, drawn (thin lines, like Windows 11)."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(46, 32)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAutoRaise(True)
        self.setToolTip({"min": "Réduire", "max": "Agrandir", "close": "Fermer"}[kind])
        self._hover = False

    def enterEvent(self, ev):  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(ev)

    def paintEvent(self, _ev):  # noqa: N802
        c = _colors()
        p = QPainter(self)
        if self._hover:
            p.fillRect(self.rect(), QColor("#c42b1c") if self.kind == "close" else QColor(c["bar_hover"]))
        fg = QColor("#ffffff") if (self._hover and self.kind == "close") else QColor(c["bar_fg"])
        p.setRenderHint(QPainter.Antialiasing, self.kind == "close")
        p.setPen(QPen(fg, 1))
        cx, cy = self.width() / 2, self.height() / 2
        if self.kind == "min":
            p.drawLine(int(cx - 5), int(cy), int(cx + 5), int(cy))
        elif self.kind == "max":
            win = self.window()
            if win.isMaximized():
                p.drawRect(int(cx - 5), int(cy - 3), 8, 8)
                p.drawLine(int(cx - 3), int(cy - 5), int(cx + 5), int(cy - 5))
                p.drawLine(int(cx + 5), int(cy - 5), int(cx + 5), int(cy + 3))
            else:
                p.drawRect(int(cx - 5), int(cy - 5), 10, 10)
        else:
            p.drawLine(int(cx - 5), int(cy - 5), int(cx + 5), int(cy + 5))
            p.drawLine(int(cx - 5), int(cy + 5), int(cx + 5), int(cy - 5))


class TitleBar(QWidget):
    """Top row: icon, menus, centred title, window buttons (custom frame)."""

    def __init__(self, win, menubar: QMenuBar, custom: bool = True):
        super().__init__(win)
        self.buttons = []
        self.win = win
        self.custom = custom
        c = _colors()
        self.setObjectName("titlebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QWidget#titlebar{{background:{QColor(c['bar']).darker(118).name()};}}"
            f"QMenuBar{{background:transparent;color:{c['bar_fg']};border:0;font-size:13px;}}"
            "QMenuBar::item{background:transparent;padding:6px 9px;border-radius:4px;}"
            f"QMenuBar::item:selected{{background:{c['bar_hover']};}}"
            f"QMenuBar::item:disabled{{color:rgba(160,160,160,120);}}"
            f"QLabel#wintitle{{color:{c['bar_fg']};font-size:12px;}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8 if custom else 2, 0, 0, 0)
        lay.setSpacing(4)
        if custom:
            ic = QLabel()
            ic.setPixmap(win.windowIcon().pixmap(QSize(18, 18)))
            ic.setFixedWidth(24)
            lay.addWidget(ic)
        self.menubar = menubar
        menubar.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        lay.addWidget(menubar)
        # macOS: Qt hides every new menu bar (its entries normally go to the top of the screen) and leaves this
        # one hidden, since it had no parent yet when setNativeMenuBar(False) was called
        menubar.setVisible(True)
        lay.addStretch(1)
        self.title = QLabel("")
        self.title.setObjectName("wintitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title.setVisible(custom)
        lay.addWidget(self.title, 2)
        lay.addStretch(1)
        self.buttons = []
        if custom:
            for kind, fn in (("min", win.showMinimized), ("max", self._toggle_max), ("close", win.close)):
                b = _WinButton(kind, self)
                b.clicked.connect(fn)
                lay.addWidget(b)
                self.buttons.append(b)
        self.setFixedHeight(32)

    def set_title(self, text: str):
        self.title.setText(text)

    def _toggle_max(self):
        w = self.win
        if w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()
        for b in self.buttons:
            b.update()

    # dragging the bar: moved by the system (snapping to the screen edges)
    def mousePressEvent(self, ev):  # noqa: N802
        if self.custom and ev.button() == Qt.LeftButton and self.childAt(ev.position().toPoint()) in (None, self.title):
            h = self.win.windowHandle()
            if h is not None:
                h.startSystemMove()
                ev.accept()
                return
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if self.custom and ev.button() == Qt.LeftButton and self.childAt(ev.position().toPoint()) in (None, self.title):
            self._toggle_max()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    def changeEvent(self, ev):  # noqa: N802
        super().changeEvent(ev)
        for b in getattr(self, "buttons", []):
            b.update()


class EdgeGrip(QWidget):
    """Invisible edge (or corner) of a frameless window: resize cursor, and a click hands the
    resizing over to the system. Eight handles placed on the edges of the window (no event
    filter on the whole application)."""

    def __init__(self, win, edges):
        super().__init__(win)
        self.win = win
        self.edges = edges
        self.setCursor(self._shape(edges))
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setMouseTracking(True)

    @staticmethod
    def _shape(e):
        if e in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge):
            return Qt.SizeFDiagCursor
        if e in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge):
            return Qt.SizeBDiagCursor
        if e & (Qt.LeftEdge | Qt.RightEdge):
            return Qt.SizeHorCursor
        return Qt.SizeVerCursor

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            h = self.win.windowHandle()
            if h is not None and h.startSystemResize(self.edges):
                ev.accept()
                return
        super().mousePressEvent(ev)


def make_grips(win) -> list:
    E = Qt.Edges
    specs = [Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge,
             Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.TopEdge,
             Qt.LeftEdge | Qt.BottomEdge, Qt.RightEdge | Qt.BottomEdge]
    del E
    return [EdgeGrip(win, e) for e in specs]


def place_grips(win, grips) -> None:
    """Edges and corners along the window; hidden when it is maximised."""
    w, h, b = win.width(), win.height(), BORDER
    show = not (win.isMaximized() or win.isFullScreen())
    geo = [(0, b, b, h - 2 * b), (w - b, b, b, h - 2 * b), (b, 0, w - 2 * b, b), (b, h - b, w - 2 * b, b),
           (0, 0, b * 2, b * 2), (w - 2 * b, 0, b * 2, b * 2), (0, h - 2 * b, b * 2, b * 2),
           (w - 2 * b, h - 2 * b, b * 2, b * 2)]
    for g, (x, y, gw, gh) in zip(grips, geo):
        g.setGeometry(x, y, max(1, gw), max(1, gh))
        g.setVisible(show)
        if show:
            g.raise_()
