"""Errors tab of the Score panel (Corrections mode): short text of each error, and list of the measures to
correct drawn as rows (colour stripe, measure, instrument, description) under the number of their page."""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QFrame, QListWidget, QStyle, QStyledItemDelegate


def _c(w=None):
    """Colours of the text, dimmed text and rules, taken from the effective palette (light or
    dark theme)."""
    from PySide6.QtWidgets import QApplication
    pal = w.palette() if w is not None else QApplication.palette()
    t = pal.color(pal.ColorRole.WindowText)
    b = pal.color(pal.ColorRole.Window)
    mix = lambda a: QColor(int(t.red() * a + b.red() * (1 - a)), int(t.green() * a + b.green() * (1 - a)),  # noqa: E731
                           int(t.blue() * a + b.blue() * (1 - a)))
    return {"text": t.name(), "dim": mix(0.72).name(), "border": mix(0.18).name(), "head": mix(0.1).name()}


def short_text(issue) -> str:
    """The error in a few words, translated, for one line of the panel (the whole text is in the tooltip)."""
    from ..i18n import tr
    from ..plurals import plurals
    from .. import i18n
    from ..timing import fmt_q
    kind, text = getattr(issue, "kind", "") or "rhythm", getattr(issue, "text", "")
    if kind == "rhythm":
        word = "longue" if issue.found > issue.expected else "courte"
        return f"{tr('Trop ' + word)} : {fmt_q(issue.found)} {tr('au lieu de')} {fmt_q(issue.expected)}"
    if kind == "range":
        return f"{tr(text.split(' ')[0])} : {tr('hors de la tessiture')}"
    if kind == "monophonic":
        return tr("Accord, instrument monodique" if text.startswith("accord") else "Plusieurs voix, instr. monodique")
    if kind == "length":
        import re
        m = re.match(r"Partie plus (courte|longue) de (\d+)", text)
        if m:
            return plurals(tr(f"Partie trop {m.group(1)} de {m.group(2)} mesure(s)"), i18n.LANG[0])
        return tr("Parties décalées" if text.startswith("Parties") else "Pauses ajoutées pour recaler")
    return tr({"accidentals": "Diffère d'une autre partie",
               "repeated_accidental": "Altération répétée dans la mesure",
               "key_signature": "Armure de début de ligne", "time_signature": "Chiffrage oublié ?"}.get(kind, text))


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
    """Error row: colour stripe (type of error), "m. 14", instrument (medium bold) and description below.
    Data: Qt.UserRole + 1 = dict(m, part, desc, color), or dict(page, count) for the row of a page."""

    H, HEAD = 46, 26

    def sizeHint(self, option, index):
        d = index.data(Qt.UserRole + 1)
        return QSize(100, self.HEAD if isinstance(d, dict) and "page" in d else self.H)

    def head(self, painter, rect, d, widget):
        """Row of a page: its number, and how many measures it has to correct."""
        from ..i18n import tr
        c = _c(widget)
        painter.save()
        painter.fillRect(rect, QColor(c["head"]))
        f = QFont(widget.font())
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        painter.setFont(f)
        painter.setPen(QColor(c["dim"]))
        r = rect.adjusted(12, 0, -12, 0)
        painter.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, tr(f"Page {d['page']}"))
        painter.drawText(r, Qt.AlignRight | Qt.AlignVCenter, str(d["count"]))
        painter.restore()

    def paint(self, painter, option, index):
        d = index.data(Qt.UserRole + 1)
        if not isinstance(d, dict):
            super().paint(painter, option, index)
            return
        if "page" in d:
            self.head(painter, option.rect, d, option.widget)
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
        col = QColor(d.get("color") or "#888")
        painter.setPen(Qt.NoPen)
        painter.setBrush(col)
        painter.drawRoundedRect(QRectF(r.left() + 6, r.top() + 7, 4, r.height() - 14), 2, 2)
        fnt = QFont(option.font)
        fnt.setPixelSize(13)
        fnt.setBold(True)
        painter.setFont(fnt)
        painter.setPen(QColor(c["text"]))
        from ..i18n import tr
        mtxt = f"{tr('m.')} {d.get('m', '')}"
        mw = max(painter.fontMetrics().horizontalAdvance("m. 000"), painter.fontMetrics().horizontalAdvance(mtxt)) + 2
        painter.drawText(QRectF(r.left() + 16, r.top(), mw, r.height()), Qt.AlignLeft | Qt.AlignVCenter, mtxt)
        x = r.left() + 16 + mw + 4
        w = max(10, r.right() - 6 - x)
        fp = QFont(option.font)
        fp.setPixelSize(13)
        fp.setWeight(QFont.DemiBold)
        painter.setFont(fp)
        painter.setPen(QColor(c["text"]))
        painter.drawText(QRectF(x, r.top() + 5, w, 18), Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(d.get("part", ""), Qt.ElideRight, int(w)))
        fd = QFont(option.font)
        fd.setPixelSize(12)
        painter.setFont(fd)
        painter.setPen(QColor(c["dim"]))
        painter.drawText(QRectF(x, r.top() + 23, w, 17), Qt.AlignLeft | Qt.AlignVCenter,
                         painter.fontMetrics().elidedText(d.get("desc", ""), Qt.ElideRight, int(w)))
        painter.restore()


class IssueList(QListWidget):
    """Measures to correct, page by page: the number of the page being gone through stays at the top."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setItemDelegate(IssueDelegate(self))
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.verticalScrollBar().valueChanged.connect(lambda _v: self.viewport().update())

    def row_of(self, pi: int, mi: int) -> int:
        """Row of a measure (-1: not in the list)."""
        for r in range(self.count()):
            d = self.item(r).data(Qt.UserRole)
            if d is not None and tuple(d[:2]) == (pi, mi):
                return r
        return -1

    def page_at_top(self):
        """(row of a page, y where it stays) while its measures go by, or None."""
        top = self.indexAt(self.viewport().rect().topLeft())
        if not top.isValid():
            return None
        r = top.row()
        while r >= 0 and self.item(r).data(Qt.UserRole) is not None:
            r -= 1
        if r < 0:
            return None
        y = 0
        for k in range(top.row() + 1, min(top.row() + 3, self.count())):
            if self.item(k).data(Qt.UserRole) is None:      # (the next page pushes it)
                y = min(0, self.visualItemRect(self.item(k)).top() - IssueDelegate.HEAD)
                break
        return r, y

    def scrollTo(self, index, hint=QAbstractItemView.EnsureVisible):  # noqa: N802
        """(Never left under the page number.)"""
        super().scrollTo(index, hint)
        y = self.visualRect(index).top()
        if 0 <= y < IssueDelegate.HEAD:
            sb = self.verticalScrollBar()
            sb.setValue(sb.value() - (IssueDelegate.HEAD - y))

    def paintEvent(self, ev):  # noqa: N802
        super().paintEvent(ev)
        p = QPainter(self.viewport())
        if not self.count():
            from ..i18n import tr
            p.setPen(QColor(_c(self)["dim"]))
            p.drawText(self.viewport().rect().adjusted(12, 16, -12, 0), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap,
                       tr("Aucune erreur signalée."))
            return
        at = self.page_at_top()
        if at is not None:
            self.itemDelegate().head(p, QRect(0, at[1], self.viewport().width(), IssueDelegate.HEAD),
                                     self.item(at[0]).data(Qt.UserRole + 1), self)
