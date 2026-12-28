"""Staves of a name to check, seen large: the page, the staff concerned framed in orange, zoom, and one staff to the
next when the name is printed in front of several."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QDialog, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from ..i18n import tr
from .page_viewer import PageViewer, gray_to_qimage

FRAME = "#e8590c"   # staff to recognise


def _staves(info, s: int) -> list:
    """Staves of system s of the page, from top to bottom."""
    sy = (info.get("systems") or [])
    return sorted(sy[s], key=lambda i: info["boxes"][i][1]) if 0 <= s < len(sy) else []


def neighbours(info, s: int, i: int, asked, most: int = 3) -> list:
    """Staff i and those next to it that carry the same name to check (name centred on several staves)."""
    sts = _staves(info, s)
    if i not in sts:
        return [i]
    a = b = sts.index(i)
    while b + 1 < len(sts) and sts[b + 1] in asked and b + 1 - a < most:
        b += 1
    while a > 0 and sts[a - 1] in asked and b - a + 1 < most:
        a -= 1
    return sts[a:b + 1]


def framed(cut, frames):
    """Image of the margin (grey array) with the staves to recognise framed, the rest lighter: QImage.
    frames: [(top, bottom)] in the image."""
    from PySide6.QtGui import QImage
    img = gray_to_qimage(cut).convertToFormat(QImage.Format_RGB32)
    w, h = img.width(), img.height()
    pen = max(3.0, 0.045 * max(b - a for a, b in frames))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    y = 0.0
    for a, b in sorted(frames) + [(float(h), float(h))]:
        if a > y:
            p.fillRect(QRectF(0, y, w, a - y), QColor(255, 255, 255, 140))
        y = max(y, b)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(FRAME), pen))
    for a, b in frames:
        p.drawRoundedRect(QRectF(pen / 2, a, w - pen, b - a), 2 * pen, 2 * pen)
    p.end()
    return img


class Thumb(QAbstractButton):
    """Margin of the page in a row of the table: a click enlarges it."""

    def __init__(self, size, parent=None):
        super().__init__(parent)
        self.setFixedSize(*size)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Agrandir"))
        self.setAccessibleName(tr("Marge de la partition"))
        self._pm = None

    def setPixmap(self, pm: QPixmap):  # noqa: N802
        self._pm = pm
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        from .modes import _accent
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        on = self.underMouse() or self.hasFocus()
        p.setPen(QPen(QColor(_accent()), 2) if on else Qt.NoPen)
        p.setBrush(QBrush(QColor("#ffffff")))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)
        if self._pm is None:
            p.setPen(QColor("#777777"))
            p.drawText(self.rect(), Qt.AlignCenter, self.text())
            return
        r = self._pm.devicePixelRatio()
        p.drawPixmap(int((self.width() - self._pm.width() / r) / 2), int((self.height() - self._pm.height() / r) / 2),
                     self._pm)
        # magnifying glass, bottom right
        c = QRectF(self.width() - 27, self.height() - 27, 22, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(_accent()) if on else QColor(60, 64, 70, 205))
        p.drawEllipse(c)
        pen = QPen(QColor("#ffffff"), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        x, y = c.x(), c.y()
        p.drawEllipse(QRectF(x + 5.5, y + 5.5, 8, 8))
        p.drawLine(int(x + 13), int(y + 13), int(x + 16), int(y + 16))


class StaffZoom(QDialog):
    """The page of each staff of the doubt, the staff framed."""
    shown = Signal(int)

    def __init__(self, win, doubt, title: str, parent=None):
        super().__init__(parent or win)
        from .arrivals import _pages
        from .modes import _colors
        from .names import infos
        self.setWindowTitle(title)
        by, pages = dict(infos(win)), dict(_pages(win, win.project))
        self.places = [(rk, s, i) for rk, s, i in doubt.places
                       if rk in by and rk in pages and i < len(by[rk].get("boxes") or [])]
        self._info = by
        self.ranks = sorted({rk for rk, _s, _i in self.places})
        self.at = -1
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)
        top = QHBoxLayout()
        self.where = QLabel("")
        self.where.setStyleSheet(f"font-size:15px;font-weight:700;color:{_colors()['text']};")
        self.where.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        top.addWidget(self.where, 1)
        self.prev_b = QPushButton(tr("Portée précédente"))
        self.next_b = QPushButton(tr("Portée suivante"))
        self.prev_b.clicked.connect(lambda: self.go(self.at - 1))
        self.next_b.clicked.connect(lambda: self.go(self.at + 1))
        for b in (self.prev_b, self.next_b):
            b.setAutoDefault(False)
            b.setVisible(len(self.places) > 1)
            top.addWidget(b)
        lay.addLayout(top)

        def load(k):
            return gray_to_qimage(win.project.load_page_gray(pages[self.ranks[k]]))
        self.viewer = PageViewer(load, len(self.ranks), 0, self, header=False)
        self.viewer.mark_labels = False
        self.viewer.wheel_zooms = True
        self.viewer.fit = False
        lay.addWidget(self.viewer, 1)
        g = win.screen().availableGeometry()
        self.resize(min(1100, int(g.width() * 0.8)), min(760, int(g.height() * 0.8)))

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        if self.at < 0:
            self.go(0)

    def _box(self, i, info):
        """Staff and its name: from the edge of the page."""
        x, y, w, h = info["boxes"][i][:4]
        left = max(4.0, x - 8 * h)
        return [left, y, x + w - left, h]

    def go(self, k: int):
        if not 0 <= k < len(self.places):
            return
        self.at = k
        rk, s, i = self.places[k]
        info, v = self._info[rk], self.viewer
        x, y, _w, h = info["boxes"][i][:4]
        v.show_page(self.ranks.index(rk))
        # current staff in orange, the others with the same name on this page in blue
        marks = [(*self._box(j, info), str(j)) for r2, _s, j in self.places if r2 == rk]
        v._hl = {str(i)}
        v._colors = {str(i): FRAME}
        v._marks = (v.index, marks, None)
        v._draw_marks()
        for it in v._mark_items:   # (frame only: the name stays black on white)
            it.setBrush(Qt.NoBrush)
        # name and first measures readable: the staff takes a ninth of the height
        v.fit = False
        v.scale = max(0.1, min(4.0, v.view.viewport().height() / (9.0 * h)))
        v._apply()
        v.view.centerOn(max(0.0, x - 4 * h) + v.view.viewport().width() / 2 / v.scale, y + h / 2)
        sts = _staves(info, s)
        n = sts.index(i) + 1 if i in sts else i + 1
        text = tr("Page # · système # · portée # sur #")
        for val in (rk + 1, s + 1, n, len(sts)):
            text = text.replace("#", str(val), 1)
        self.where.setText(text + (f"   ({k + 1} / {len(self.places)})" if len(self.places) > 1 else ""))
        self.prev_b.setEnabled(k > 0)
        self.next_b.setEnabled(k < len(self.places) - 1)
        v.info.setText(tr("Molette : zoom. Glisser : déplacer la page."))
        self.shown.emit(k)
