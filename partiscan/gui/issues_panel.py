"""Errors area (left panel, under the thumbnails): correction gauge (ring and bar per error
type), filter chips per type and list of wrong measures drawn as rows (colour stripe,
measure, instrument, description, type; corrected measures greyed out and ticked)."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QLayout, QSizePolicy, QStyle, QStyledItemDelegate, QWidget)

GREEN = QColor("#1a7f37")


def _c(w=None):
    """Colours of the text, dimmed text and rules, taken from the effective palette (light or
    dark theme)."""
    from PySide6.QtWidgets import QApplication
    pal = w.palette() if w is not None else QApplication.palette()
    t = pal.color(pal.ColorRole.WindowText)
    b = pal.color(pal.ColorRole.Window)
    mix = lambda a, k: QColor(int(t.red() * a + b.red() * (1 - a)), int(t.green() * a + b.green() * (1 - a)),  # noqa: E731
                              int(t.blue() * a + b.blue() * (1 - a)))
    return {"text": t.name(), "dim": mix(0.62, 0).name(), "border": mix(0.18, 0).name()}


class CorrectionGauge(QWidget):
    """"% correct measures" ring (correct in green, errors by category), title and count."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.total = 0
        self.segments: list[tuple[QColor, int]] = []   # (colour, wrong measures)
        self.fixed = 0
        self.filter_text = ""
        self.setFixedHeight(68)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_values(self, total: int, segments, fixed: int = 0, filter_text: str = ""):
        self.total, self.segments, self.fixed = int(total), list(segments), int(fixed)
        self.filter_text = filter_text
        n_bad = sum(n for _, n in self.segments)
        ok = max(0, self.total - n_bad)
        pct = int(100 * ok // self.total) if self.total else 0
        self.setToolTip(f"{ok} mesure(s) juste(s) sur {self.total} ({pct} %)" if self.total else "")
        self.update()

    def sizeHint(self):
        return QSize(240, 68)

    def paintEvent(self, _):
        c = _c(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n_bad = sum(n for _, n in self.segments)
        ok = max(0, self.total - n_bad)
        pct = int(100 * ok // self.total) if self.total else 0
        # anneau
        d = 56
        ring = QRectF(6, 6, d, d)
        p.setPen(QPen(QColor(c["border"]), 8))
        p.drawEllipse(ring.adjusted(4, 4, -4, -4))
        if self.total:
            start = 90 * 16
            for col, n in [(GREEN, ok)] + self.segments:
                if n <= 0:
                    continue
                span = -int(round(360 * 16 * n / self.total))
                p.setPen(QPen(col, 8, Qt.SolidLine, Qt.FlatCap))
                p.drawArc(ring.adjusted(4, 4, -4, -4), start, span)
                start += span
        f = QFont(self.font())
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        p.drawText(ring, Qt.AlignCenter, f"{pct}%" if self.total else "–")
        # texts
        x = d + 18
        w = self.width() - x - 6
        f.setPixelSize(15)
        p.setFont(f)
        title = f"Erreurs · {n_bad}" if self.total else "Erreurs"
        p.drawText(QRectF(x, 6, w, 20), Qt.AlignLeft | Qt.AlignVCenter, title)
        f.setBold(False)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor(c["dim"]))
        line = (f"{ok} / {self.total} mesures justes" if self.total else "Aucune mesure lue")
        p.drawText(QRectF(x, 27, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(line, Qt.ElideRight, int(w)))
        if self.fixed or self.filter_text:
            txt = f"+{self.fixed} corrigée(s)" if self.fixed else ""
            if self.filter_text:
                txt = (txt + " · " if txt else "") + "filtre : " + self.filter_text
            f.setBold(bool(self.fixed))
            p.setFont(f)
            p.setPen(GREEN if self.fixed else QColor(c["dim"]))
            p.drawText(QRectF(x, 45, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(txt, Qt.ElideRight, int(w)))
        p.end()


class FlowLayout(QLayout):
    """Layout that wraps to the next line (filter chips)."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self._items = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _do(self, rect, test):
        x, y, lh = rect.x(), rect.y(), 0
        for it in self._items:
            sh = it.sizeHint()
            if x + sh.width() > rect.right() + 1 and lh > 0:
                x, y, lh = rect.x(), y + lh + self._sp, 0
            if not test:
                it.setGeometry(QRect(x, y, sh.width(), sh.height()))
            x += sh.width() + self._sp
            lh = max(lh, sh.height())
        return y + lh - rect.y()


class KindChips(QWidget):
    """Chips "Rythme 18", "Altérations 12"…: a click filters the list on that error type, a
    second click removes the filter."""
    picked = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = FlowLayout(self, 6)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)



def _dot_icon(col: QColor):
    from PySide6.QtGui import QIcon, QPixmap
    pm = QPixmap(20, 20)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(col)
    p.drawEllipse(QRectF(1, 1, 18, 18))
    p.end()
    return QIcon(pm)


class IssueDelegate(QStyledItemDelegate):
    """Error row: colour stripe, "m. 14", instrument (medium bold) and description below,
    error type as a chip on the right; corrected: greyed out, struck through, green tick.
    Data: Qt.UserRole + 1 = dict(m, part, desc, kind, color, fixed)."""

    H = 48

    def sizeHint(self, option, index):
        return QSize(200, self.H)

    def paint(self, painter, option, index):
        d = index.data(Qt.UserRole + 1)
        if not isinstance(d, dict):
            super().paint(painter, option, index)
            return
        from ..theme import accent
        c = _c(option.widget)
        r = QRectF(option.rect)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        if sel:
            a = QColor(accent())
            a.setAlpha(60)
            painter.fillRect(r, a)
        elif hover:
            painter.fillRect(r, QColor(128, 128, 128, 28))
        painter.setPen(QPen(QColor(c["border"]), 1))
        painter.drawLine(r.bottomLeft(), r.bottomRight())
        fixed = bool(d.get("fixed"))
        if fixed:
            painter.setOpacity(0.55)
        col = QColor(d.get("color") or "#888")
        painter.setPen(Qt.NoPen)
        painter.setBrush(GREEN if fixed else col)
        painter.drawRoundedRect(QRectF(r.left() + 6, r.top() + 7, 4, r.height() - 14), 2, 2)
        fnt = QFont(option.font)
        fnt.setPixelSize(14)
        fnt.setBold(True)
        painter.setFont(fnt)
        painter.setPen(QColor(c["text"]))
        from ..i18n import tr
        mtxt = f"{tr('m.')} {d.get('m', '')}"
        mw = max(52, painter.fontMetrics().horizontalAdvance("m. 000") + 6)
        painter.drawText(QRectF(r.left() + 16, r.top(), mw, r.height()), Qt.AlignLeft | Qt.AlignVCenter, mtxt)
        # type chip (or tick)
        right = r.right() - 8
        if fixed:
            painter.setPen(QPen(GREEN, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            cy = r.center().y()
            painter.drawPolyline([QPointF(right - 15, cy), QPointF(right - 10, cy + 5), QPointF(right - 1, cy - 5)])
            right -= 22
        kind = d.get("kind") or ""
        if kind:
            fk = QFont(option.font)
            fk.setPixelSize(12)
            fk.setBold(True)
            painter.setFont(fk)
            kw = painter.fontMetrics().horizontalAdvance(kind) + 16
            avail = r.width() - mw - 16 - 60
            if kw <= avail * 0.55:
                kr = QRectF(right - kw, r.center().y() - 11, kw, 22)
                bg = QColor(col)
                bg.setAlpha(40)
                painter.setPen(Qt.NoPen)
                painter.setBrush(bg)
                painter.drawRoundedRect(kr, 11, 11)
                fg = QColor(col).lighter(150) if QColor(c["text"]).lightness() > 128 and col.lightness() < 140 else col
                painter.setPen(fg)
                painter.drawText(kr, Qt.AlignCenter, kind)
                right = kr.left() - 8
        x = r.left() + 16 + mw + 4
        w = max(10, right - x)
        fp = QFont(option.font)
        fp.setPixelSize(14)
        fp.setWeight(QFont.Medium)
        fp.setStrikeOut(fixed)
        painter.setFont(fp)
        painter.setPen(QColor(c["text"]))
        painter.drawText(QRectF(x, r.top() + 5, w, 20), Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(d.get("part", ""), Qt.ElideRight, int(w)))
        fd = QFont(option.font)
        fd.setPixelSize(12)
        painter.setFont(fd)
        painter.setPen(QColor(c["dim"]))
        painter.drawText(QRectF(x, r.top() + 25, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(d.get("desc", ""), Qt.ElideRight, int(w)))
        painter.restore()
