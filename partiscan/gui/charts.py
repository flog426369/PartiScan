"""Small charts drawn with QPainter (recognition statistics): rate ring, horizontal bars,
vertical bars, curve over time. No dependency on QtCharts; colours readable in both light
and dark themes."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

GOOD, MID, BAD = QColor("#2e9d5b"), QColor("#e0a020"), QColor("#d64545")


def rate_color(pct: float) -> QColor:
    """Green above 95 %, orange around 85 %, red below."""
    if pct >= 95:
        return GOOD
    if pct >= 85:
        t = (pct - 85) / 10
        return _mix(MID, GOOD, t)
    t = max(0.0, (pct - 70) / 15)
    return _mix(BAD, MID, t)


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


class _Chart(QWidget):
    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.title = title
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self._tips: list[tuple[QRectF, str]] = []

    def _fg(self) -> QColor:
        return self.palette().color(self.foregroundRole())

    def _muted(self) -> QColor:
        c = QColor(self._fg())
        c.setAlpha(120)
        return c

    def _grid(self) -> QColor:
        c = QColor(self._fg())
        c.setAlpha(40)
        return c

    def _title(self, p: QPainter) -> float:
        if not self.title:
            return 4
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.setPen(self._fg())
        p.drawText(QRectF(8, 4, self.width() - 16, 20), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        p.setFont(self.font())
        return 28

    def mouseMoveEvent(self, ev):  # noqa: N802
        pos = ev.position()
        for r, tip in self._tips:
            if r.contains(pos):
                QToolTip.showText(ev.globalPosition().toPoint(), tip, self)
                return
        QToolTip.hideText()


class RateRing(_Chart):
    """Ring: rate of correct measures, large in the centre."""

    def __init__(self, pct: float = 0.0, caption: str = "", parent=None):
        super().__init__("", parent)
        self.pct, self.caption = pct, caption
        self.setMinimumSize(150, 150)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):  # noqa: N802
        return QSize(160, 160)

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) - 16
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        w = max(10.0, side * 0.11)
        p.setPen(QPen(self._grid(), w, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(r.adjusted(w / 2, w / 2, -w / 2, -w / 2), 0, 360 * 16)
        p.setPen(QPen(rate_color(self.pct), w, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(r.adjusted(w / 2, w / 2, -w / 2, -w / 2), 90 * 16, int(-360 * 16 * max(0, min(100, self.pct)) / 100))
        f = QFont(self.font())
        f.setPointSizeF(max(10.0, side * 0.15))
        f.setBold(True)
        p.setFont(f)
        p.setPen(self._fg())
        p.drawText(r.adjusted(0, -side * 0.12, 0, -side * 0.12), Qt.AlignCenter, f"{self.pct:.1f} %".replace(".", ","))
        f2 = QFont(self.font())
        f2.setPointSizeF(max(7.0, side * 0.05))
        p.setFont(f2)
        p.setPen(self._muted())
        p.drawText(r.adjusted(0, side * 0.16, 0, side * 0.16), Qt.AlignCenter, self.caption)
        p.end()


class HBars(_Chart):
    """Horizontal bars: [(label, value 0–100, tooltip)]; the colour follows the rate."""

    def __init__(self, title: str, rows=None, parent=None):
        super().__init__(title, parent)
        self.rows = rows or []
        self.setMinimumHeight(120)

    def set_rows(self, rows):
        self.rows = rows
        self.setMinimumHeight(int(40 + 22 * min(len(rows), 40)))
        self.update()

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top = self._title(p)
        self._tips = []
        if not self.rows:
            p.setPen(self._muted())
            p.drawText(self.rect(), Qt.AlignCenter, "Aucune donnée")
            return
        fm = p.fontMetrics()
        lw = min(self.width() * 0.4, max(fm.horizontalAdvance(r[0]) for r in self.rows) + 12)
        vw = fm.horizontalAdvance("100,0 %") + 10
        bh = max(10.0, min(20.0, (self.height() - top - 6) / len(self.rows) - 4))
        x0, x1 = lw + 8, self.width() - vw - 6
        for frac in (0.5, 0.75, 0.9, 1.0):
            x = x0 + (x1 - x0) * frac
            p.setPen(QPen(self._grid(), 1, Qt.DashLine))
            p.drawLine(QPointF(x, top), QPointF(x, top + len(self.rows) * (bh + 4)))
        for k, (label, val, tip) in enumerate(self.rows):
            y = top + k * (bh + 4)
            p.setPen(self._fg())
            p.drawText(QRectF(4, y, lw, bh), Qt.AlignRight | Qt.AlignVCenter, fm.elidedText(label, Qt.ElideRight, int(lw)))
            # 50–100 % scale: quality differences are visible
            frac = max(0.0, min(1.0, (val - 50) / 50)) if val >= 50 else 0.02
            rect = QRectF(x0, y + 1, max(2.0, (x1 - x0) * frac), bh - 2)
            p.setPen(Qt.NoPen)
            p.setBrush(rate_color(val))
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(self._fg())
            p.drawText(QRectF(x1 + 4, y, vw, bh), Qt.AlignLeft | Qt.AlignVCenter, f"{val:.1f} %".replace(".", ","))
            self._tips.append((QRectF(0, y, self.width(), bh + 4), tip or f"{label} : {val:.1f} %"))
        p.setPen(self._muted())
        y = top + len(self.rows) * (bh + 4)
        for frac, txt in ((0.0, "50 %"), (0.5, "75 %"), (1.0, "100 %")):
            x = x0 + (x1 - x0) * frac
            p.drawText(QRectF(x - 30, y, 60, 16), Qt.AlignCenter, txt)
        p.end()


class VBars(_Chart):
    """Vertical bars: [(label, value 0–100, tooltip)] (pages)."""

    def __init__(self, title: str, rows=None, parent=None):
        super().__init__(title, parent)
        self.rows = rows or []
        self.setMinimumHeight(160)

    def set_rows(self, rows):
        self.rows = rows
        self.update()

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top = self._title(p)
        self._tips = []
        if not self.rows:
            p.setPen(self._muted())
            p.drawText(self.rect(), Qt.AlignCenter, "Aucune donnée")
            return
        fm = p.fontMetrics()
        left, bottom = fm.horizontalAdvance("100 %") + 10, self.height() - 22
        h = bottom - top - 14
        for v in (50, 75, 90, 100):
            y = bottom - h * (v - 50) / 50
            p.setPen(QPen(self._grid(), 1, Qt.DashLine))
            p.drawLine(QPointF(left, y), QPointF(self.width() - 6, y))
            p.setPen(self._muted())
            p.drawText(QRectF(0, y - 8, left - 4, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v} %")
        n = len(self.rows)
        slot = (self.width() - left - 10) / n
        bw = max(3.0, min(40.0, slot * 0.7))
        step = max(1, int(30 / max(slot, 1)))
        for k, (label, val, tip) in enumerate(self.rows):
            x = left + 4 + k * slot + (slot - bw) / 2
            hh = h * max(0.0, min(1.0, (val - 50) / 50)) if val >= 50 else 2
            rect = QRectF(x, bottom - hh, bw, hh)
            p.setPen(Qt.NoPen)
            p.setBrush(rate_color(val))
            p.drawRoundedRect(rect, 2, 2)
            if k % step == 0:
                p.setPen(self._muted())
                p.drawText(QRectF(x - 20, bottom + 2, bw + 40, 16), Qt.AlignCenter, label)
            self._tips.append((QRectF(left + k * slot, top, slot, bottom - top), tip or f"{label} : {val:.1f} %"))
        p.end()


class TrendLine(_Chart):
    """Curve: rate of correct measures of each recognition, in date order."""

    def __init__(self, title: str, points=None, parent=None):
        super().__init__(title, parent)
        self.points = points or []  # [(label, value, tooltip)]
        self.setMinimumHeight(170)

    def set_points(self, points):
        self.points = points
        self.update()

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        top = self._title(p)
        self._tips = []
        if not self.points:
            p.setPen(self._muted())
            p.drawText(self.rect(), Qt.AlignCenter, "Aucune reconnaissance enregistrée")
            return
        fm = p.fontMetrics()
        left, bottom = fm.horizontalAdvance("100 %") + 10, self.height() - 22
        right = self.width() - 10
        vals = [v for _, v, _ in self.points]
        lo = max(0, min(50, int(min(vals) // 10 * 10)))
        h = bottom - top - 10

        def ypos(v):
            return bottom - h * (v - lo) / max(1, 100 - lo)
        for v in sorted({lo, (lo + 100) // 2, 90, 100}):
            if v < lo:
                continue
            y = ypos(v)
            p.setPen(QPen(self._grid(), 1, Qt.DashLine))
            p.drawLine(QPointF(left, y), QPointF(right, y))
            p.setPen(self._muted())
            p.drawText(QRectF(0, y - 8, left - 4, 16), Qt.AlignRight | Qt.AlignVCenter, f"{v} %")
        n = len(self.points)
        xs = [left + 8 + (right - left - 16) * (k / max(1, n - 1)) for k in range(n)]
        path = QPainterPath()
        for k, (x, (_, v, _)) in enumerate(zip(xs, self.points)):
            if k == 0:
                path.moveTo(x, ypos(v))
            else:
                path.lineTo(x, ypos(v))
        acc = QColor(self.palette().color(self.palette().ColorRole.Highlight))
        p.setPen(QPen(acc, 2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        # moving average (last 5): the trend
        if n >= 5:
            avg = QPainterPath()
            for k in range(n):
                w = vals[max(0, k - 4):k + 1]
                y = ypos(sum(w) / len(w))
                if k == 0:
                    avg.moveTo(xs[k], y)
                else:
                    avg.lineTo(xs[k], y)
            c = QColor(self._fg())
            c.setAlpha(110)
            p.setPen(QPen(c, 1.5, Qt.DashLine))
            p.drawPath(avg)
        for x, (label, v, tip) in zip(xs, self.points):
            p.setPen(QPen(self.palette().color(self.backgroundRole()), 1.5))
            p.setBrush(rate_color(v))
            p.drawEllipse(QPointF(x, ypos(v)), 4.5, 4.5)
            self._tips.append((QRectF(x - 7, top, 14, bottom - top), tip or f"{label} : {v:.1f} %"))
        p.setPen(self._muted())
        p.drawText(QRectF(left, bottom + 2, 200, 16), Qt.AlignLeft | Qt.AlignVCenter, self.points[0][0])
        p.drawText(QRectF(right - 200, bottom + 2, 200, 16), Qt.AlignRight | Qt.AlignVCenter, self.points[-1][0])
        p.end()
