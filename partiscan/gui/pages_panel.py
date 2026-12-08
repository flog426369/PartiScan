"""Pages panel: drop-down recognition button, notifications (recognition remarks) and
thumbnails as cards (progress in the background, information overlaid, result badge)."""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QStyle, QStyledItemDelegate,
                               QTextBrowser, QToolButton, QVBoxLayout)


def _c():
    from ..theme import colors
    return colors()


class PageDelegate(QStyledItemDelegate):
    """Page thumbnail as a card: the recognition progress fills the page from left to right,
    number and information overlaid in a band at the bottom, result badge at the top right
    (waiting, recognised, number of errors) and a purple "?" at the top left if the staff
    assignment needs to be confirmed."""

    CARD_MIN = 135   # target width of a thumbnail column

    def __init__(self, parent=None):
        super().__init__(parent)
        self.progress: dict[int, float] = {}   # page → progress (0..1)
        self.waiting: set[int] = set()          # pages waiting
        self.stage: dict[int, str] = {}         # page → current stage
        # display variant: "" (all indications), "source" (a tick if the page is recognised, marker on
        # modified pages), "structure" (staff or instrument detection anomalies only)
        self.simple = ""
        self.stats: dict[int, tuple] = {}       # page → (measures, wrong measures)
        self._view = parent
        self._pm_cache: dict = {}

    def set_state(self, progress: dict, waiting: set):
        self.progress = dict(progress)
        self.waiting = set(waiting)
        self._update()

    def set_stats(self, stats: dict):
        if stats != self.stats:
            self.stats = dict(stats)
            self._update()

    def _update(self):
        if self._view is not None:
            self._view.viewport().update()

    # ------------------------------------------------------------- dimensions
    def _card_width(self) -> int:
        # panel width minus a scroll bar that is always counted: otherwise the bar appearing / disappearing
        # changes the width of the cards, hence their height, hence the bar… and the display flickers
        v = self._view
        if v is None:
            vw = 160
        else:
            sb = v.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, v)
            vw = v.width() - 2 * v.frameWidth() - sb
        vw = max(100, vw - 6)
        cols = max(1, vw // self.CARD_MIN)
        return max(96, vw // cols - 1)

    def sizeHint(self, option, index):
        w = self._card_width()
        return QSize(w, int((w - 14) * 1.36) + 14)

    # ------------------------------------------------------------- dessin
    def _pixmap(self, icon, w, h):
        key = (icon.cacheKey(), w, h)
        pm = self._pm_cache.get(key)
        if pm is None:
            pm = icon.pixmap(QSize(w, h))
            if not pm.isNull() and (pm.width() < w and pm.height() < h):
                pm = pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if len(self._pm_cache) > 400:
                self._pm_cache.clear()
            self._pm_cache[key] = pm
        return pm

    @staticmethod
    def _badge(painter, rect, fill, text=None, draw=None):
        painter.setPen(QPen(QColor("white"), 2))
        painter.setBrush(QColor(fill))
        rad = rect.height() / 2
        painter.drawRoundedRect(rect, rad, rad)
        if draw is not None:
            draw(rect)
        elif text:
            f = QFont(painter.font())
            f.setPixelSize(12)
            f.setBold(True)
            painter.setFont(f)
            painter.setPen(QColor("white"))
            painter.drawText(rect, Qt.AlignCenter, text)

    def paint(self, painter, option, index):
        from PySide6.QtGui import QIcon, QLinearGradient, QPainterPath
        from ..theme import accent
        idx = index.data(Qt.UserRole)
        info = index.data(Qt.UserRole + 2) or {}
        doubt = index.data(Qt.UserRole + 1)
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        reading = idx in self.progress
        waiting = idx in self.waiting and not reading
        read = bool(info.get("read")) and not reading and not waiting
        ac = QColor(accent())
        r = QRectF(option.rect).adjusted(7, 7, -7, -7)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        # shadow and card
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0, 45))
        painter.drawRoundedRect(r.translated(0, 1.5), 7, 7)
        clip = QPainterPath()
        clip.addRoundedRect(r, 7, 7)
        painter.setClipPath(clip)
        painter.fillRect(r, QColor("white"))
        icon = index.data(Qt.DecorationRole)
        if isinstance(icon, QIcon) and not icon.isNull():
            pm = self._pixmap(icon, int(r.width()), int(r.height()))
            if not pm.isNull():
                pr = QRectF(0, 0, pm.width(), pm.height())
                sc_ = min(r.width() / max(1, pr.width()), r.height() / max(1, pr.height()))
                tw, th = pr.width() * sc_, pr.height() * sc_
                painter.drawPixmap(QRectF(r.center().x() - tw / 2, r.top() + (r.height() - th) / 2, tw, th),
                                   pm, pr)
        f = max(0.0, min(1.0, self.progress.get(idx, 0.0)))
        if reading:
            painter.fillRect(r, QColor(255, 255, 255, 150))
            fr = QRectF(r.left(), r.top(), r.width() * f, r.height())
            c = QColor(ac)
            c.setAlpha(55)
            painter.fillRect(fr, c)
            if f > 0:
                painter.fillRect(QRectF(fr.right() - 3, r.top(), 3, r.height()), ac)
        elif waiting and not self.simple:
            painter.fillRect(r, QColor(110, 118, 130, 100))
        elif not read and not self.simple:
            painter.fillRect(r, QColor(110, 118, 130, 45))
        if self.simple:
            painter.setClipping(False)
            if self.simple == "structure":
                if doubt and not reading:
                    self._badge(painter, QRectF(r.right() - 30, r.top() + 6, 24, 24), "#8250df", "?")
            else:
                self._marks_simple(painter, r, read, bool(info.get("dirty")))
                self._prep_badge(painter, r, bool(info.get("prep")), bool(info.get("prepping")))
            self._group_mark(painter, r, info.get("group"))
            self._outline(painter, r, sel, reading, hover, ac)
            painter.restore()
            return
        # bandeau d'informations
        band = QRectF(r.left(), r.bottom() - 36, r.width(), 36)
        g = QLinearGradient(band.topLeft(), band.bottomLeft())
        g.setColorAt(0, QColor(20, 24, 30, 0))
        g.setColorAt(0.45, QColor(20, 24, 30, 150))
        g.setColorAt(1, QColor(20, 24, 30, 215))
        painter.fillRect(band, g)
        fn = QFont(painter.font())
        fn.setPixelSize(17)
        fn.setBold(True)
        painter.setFont(fn)
        painter.setPen(QColor("white"))
        num = str(idx + 1) if isinstance(idx, int) else ""
        nr = QRectF(band.left() + 8, band.top(), band.width() - 16, band.height() - 6)
        painter.drawText(nr, Qt.AlignLeft | Qt.AlignBottom, num)
        nw = painter.fontMetrics().horizontalAdvance(num) + 8
        from ..i18n import tr as _t   # text drawn by the painter: not translated by the widget hooks
        if reading:
            st = _t(self.stage.get(idx) or "") if self.stage.get(idx) not in (None, "", "start", "end") else ""
            lbl = st[:1].upper() + st[1:] if st else _t("Lecture")
            txt = f"{lbl} · {int(f * 100)} %"
        elif waiting:
            txt = _t("En attente")
        elif read:
            m = (self.stats.get(idx) or (0, 0))[0]
            n_st = info.get("staves", 0)
            txt = _t(f"{m} mes.") if m else _t(f"{n_st} portée(s)")
        else:
            txt = _t("Non lue")
        fi = QFont(painter.font())
        fi.setPixelSize(12)
        fi.setBold(False)
        painter.setFont(fi)
        txt = painter.fontMetrics().elidedText(txt, Qt.ElideRight, int(nr.width() - nw))
        painter.drawText(nr, Qt.AlignRight | Qt.AlignBottom, txt)
        painter.setClipping(False)
        # pastilles
        d = 24
        br = QRectF(r.right() - d - 6, r.top() + 6, d, d)
        if waiting:
            def clock(rc):
                painter.setPen(QPen(QColor("white"), 2, Qt.SolidLine, Qt.RoundCap))
                painter.setBrush(Qt.NoBrush)
                c0 = rc.center()
                painter.drawEllipse(c0, 6.5, 6.5)
                painter.drawLine(c0, c0 + QPoint(0, -4))
                painter.drawLine(c0, c0 + QPoint(3, 2))
            self._badge(painter, br, "#6e7781", draw=clock)
        elif read:
            bad = (self.stats.get(idx) or (0, 0))[1]
            if bad:
                t = str(bad) if bad < 1000 else "999+"
                fb = QFont(painter.font())
                fb.setPixelSize(12)
                fb.setBold(True)
                painter.setFont(fb)
                w_ = max(d, painter.fontMetrics().horizontalAdvance(t) + 14)
                self._badge(painter, QRectF(r.right() - w_ - 6, r.top() + 6, w_, d), "#c25400", t)
            else:
                def check(rc):
                    from PySide6.QtCore import QPointF
                    painter.setPen(QPen(QColor("white"), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    painter.setBrush(Qt.NoBrush)
                    x, y = rc.left(), rc.top()
                    painter.drawPolyline([QPointF(x + 6.5, y + 12.5), QPointF(x + 10.5, y + 16.5),
                                          QPointF(x + 18, y + 8)])
                self._badge(painter, br, "#1a7f37", draw=check)
        if doubt and not reading:
            self._badge(painter, QRectF(r.left() + 6, r.top() + 6, d, d), "#8250df", "?")
        if info.get("dirty"):
            self._dirty_badge(painter, r, d, left=not (doubt and not reading))
        self._group_mark(painter, r, info.get("group"))
        self._outline(painter, r, sel, reading, hover, ac)
        painter.restore()

    GROUP_COLORS = ("#2f80ed", "#27ae60", "#d35400", "#8e44ad", "#c0392b", "#16a085", "#b7950b", "#2c3e50")

    def _group_mark(self, painter, r, grp):
        """Several parts in sequence: stripe in the part's colour on the left of the card; on the
        first page of a part, its number and name in a band."""
        if not grp:
            return
        k, name, start = grp
        col = QColor(self.GROUP_COLORS[k % len(self.GROUP_COLORS)])
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(col)
        painter.drawRect(QRectF(r.left(), r.top(), 5, r.height()))
        if start:
            f = QFont(painter.font())
            f.setPixelSize(11)
            f.setBold(True)
            painter.setFont(f)
            txt = f"Partie {k + 1}" + (f" · {name}" if name else "")
            fm = painter.fontMetrics()
            w = min(r.width() - 16, fm.horizontalAdvance(txt) + 14)
            txt = fm.elidedText(txt, Qt.ElideRight, int(w - 12))
            band = QRectF(r.left() + 8, r.top() + 34, w, 20)
            painter.setBrush(col)
            painter.drawRoundedRect(band, 10, 10)
            painter.setPen(QColor("white"))
            painter.drawText(band, Qt.AlignCenter, txt)
        painter.restore()

    def _check(self, painter, rect):
        from PySide6.QtCore import QPointF

        def check(rc):
            painter.setPen(QPen(QColor("white"), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            x, y = rc.left(), rc.top()
            painter.drawPolyline([QPointF(x + 6.5, y + 12.5), QPointF(x + 10.5, y + 16.5), QPointF(x + 18, y + 8)])
        self._badge(painter, rect, "#1a7f37", draw=check)

    def _dirty_badge(self, painter, r, d, left=True):
        """Page read then modified in Source mode (to be read again): orange circular arrow."""
        from PySide6.QtCore import QPointF

        def redo(rc):
            painter.setPen(QPen(QColor("white"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            c0 = rc.center()
            painter.drawArc(QRectF(c0.x() - 6, c0.y() - 6, 12, 12), 30 * 16, 290 * 16)
            painter.drawPolyline([QPointF(c0.x() + 6.5, c0.y() - 6.5), QPointF(c0.x() + 5.5, c0.y() - 1.5),
                                  QPointF(c0.x() + 1, c0.y() - 3)])
        x = r.left() + 6 if left else r.left() + 6 + d + 4
        self._badge(painter, QRectF(x, r.top() + 6, d, d), "#d9730d", draw=redo)

    def _marks_simple(self, painter, r, read, dirty):
        d = 24
        if read and not dirty:
            self._check(painter, QRectF(r.right() - d - 6, r.top() + 6, d, d))
        if dirty:
            self._dirty_badge(painter, r, d)

    def _prep_badge(self, painter, r, prep, busy):
        """Image prepared in Source mode (✦), or automatic preparation in progress (⋯)."""
        if not (prep or busy):
            return
        d = 22
        rect = QRectF(r.left() + 6, r.bottom() - d - 6, d, d)
        from ..theme import accent
        self._badge(painter, rect, "#7a8494" if busy else accent(), "⋯" if busy else "✦")

    def _outline(self, painter, r, sel, reading, hover, ac):
        # outline: selection, page being read, hover
        painter.setBrush(Qt.NoBrush)
        if sel:
            painter.setPen(QPen(ac, 2.5))
            painter.drawRoundedRect(r.adjusted(-3.5, -3.5, 3.5, 3.5), 9, 9)
        elif reading:
            painter.setPen(QPen(ac, 2))
            painter.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 9, 9)
        elif hover:
            painter.setPen(QPen(QColor(128, 128, 128, 140), 1.5))
            painter.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 9, 9)


HELP_ICON = ('<circle cx="12" cy="12" r="9.5"/><path d="M9.3 9.2a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.4-2.7 4.1"/>'
             '<circle cx="12" cy="17.6" r=".6" fill="currentColor"/>')

# thumbnail legend, per mode: [(badge, text)]
LEGEND_ITEMS = {
    "source": [("check", "Page reconnue"), ("dirty", "Page retouchée après sa lecture : à relire"),
               ("prep", "Image préparée (redressée, recadrée, nettoyée…)"),
               ("prepping", "Préparation automatique en cours")],
    "structure": [("check", "Page sans erreur signalée"), ("count", "Nombre de mesures à vérifier"),
                  ("doubt", "Portées ou instruments à confirmer"), ("dirty", "Page retouchée : à relire"),
                  ("waiting", "En attente de lecture"), ("reading", "Lecture en cours (le fond avance)")],
    "edition": [("check", "Page sans erreur signalée"), ("count", "Nombre de mesures à vérifier"),
                ("doubt", "Instruments à confirmer"), ("dirty", "Page retouchée : à relire"),
                ("waiting", "En attente de lecture"), ("reading", "Lecture en cours (le fond avance)")],
    "export": [("check", "Page sans erreur signalée"), ("count", "Nombre de mesures à vérifier")],
}


def legend_pixmap(delegate, kind: str, size: int = 30):
    """Badge of a thumbnail, drawn as on the card (legend)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPixmap
    from ..theme import accent
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    d = 24
    o = (size - d) / 2
    rect = QRectF(o, o, d, d)
    card = QRectF(o - 6, o - 6, size, size)   # fake card: badge at the top left
    if kind == "check":
        delegate._check(p, rect)
    elif kind == "dirty":
        delegate._dirty_badge(p, card, d)
    elif kind in ("prep", "prepping"):
        delegate._badge(p, QRectF(o + 1, o + 1, d - 2, d - 2), "#7a8494" if kind == "prepping" else accent(),
                        "⋯" if kind == "prepping" else "✦")
    elif kind == "doubt":
        delegate._badge(p, rect, "#8250df", "?")
    elif kind == "count":
        delegate._badge(p, QRectF(o - 3, o, d + 6, d), "#c25400", "12")
    elif kind == "waiting":
        def clock(rc):
            p.setPen(QPen(QColor("white"), 2, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            c0 = rc.center()
            p.drawEllipse(c0, 6.5, 6.5)
            p.drawLine(c0, c0 + QPointF(0, -4))
            p.drawLine(c0, c0 + QPointF(3, 2))
        delegate._badge(p, rect, "#6e7781", draw=clock)
    elif kind == "reading":
        ac = QColor(accent())
        fr = QRectF(o - 2, o + 1, d + 4, d - 2)
        p.setPen(QPen(QColor(128, 128, 128, 160), 1))
        p.setBrush(QColor("white"))
        p.drawRoundedRect(fr, 3, 3)
        c = QColor(ac)
        c.setAlpha(70)
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawRect(QRectF(fr.left() + 1, fr.top() + 1, fr.width() * 0.6, fr.height() - 2))
        p.setBrush(ac)
        p.drawRect(QRectF(fr.left() + fr.width() * 0.6 - 2, fr.top() + 1, 3, fr.height() - 2))
    p.end()
    return pm


def show_legend(delegate, mode: str, anchor):
    """Thumbnail legend: drawn badges and their meaning, under the "?" button."""
    from PySide6.QtWidgets import QGridLayout
    c = _c()
    items = LEGEND_ITEMS.get(mode) or LEGEND_ITEMS["edition"]
    fr = QFrame(anchor, Qt.Popup)
    fr.setObjectName("legend")
    fr.setStyleSheet(f"QFrame#legend{{background:{c['bar']};border:1px solid {c['bar_hover_border']};"
                     "border-radius:8px;}"
                     f"QFrame#legend QLabel{{color:{c['bar_fg']};border:0;font-size:13px;}}")
    lay = QVBoxLayout(fr)
    lay.setContentsMargins(14, 10, 16, 12)
    lay.setSpacing(8)
    t = QLabel("Légende des miniatures")
    t.setStyleSheet("font-weight:700;font-size:14px;")
    lay.addWidget(t)
    g = QGridLayout()
    g.setHorizontalSpacing(12)
    g.setVerticalSpacing(6)
    for k, (kind, text) in enumerate(items):
        ic = QLabel()
        ic.setPixmap(legend_pixmap(delegate, kind))
        ic.setFixedSize(32, 30)
        g.addWidget(ic, k, 0)
        g.addWidget(QLabel(text), k, 1)
    lay.addLayout(g)
    tip = QLabel("Survolez une miniature pour le résumé de la page.")
    tip.setStyleSheet("color:rgba(160,160,160,230);font-size:12px;")
    lay.addWidget(tip)
    fr.adjustSize()
    gp = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height() + 2))
    x, y = gp.x() - fr.width(), gp.y()
    scr = anchor.screen()
    if scr is not None:
        ar = scr.availableGeometry()
        x = max(ar.left() + 4, min(x, ar.right() - fr.width() - 4))
        y = max(ar.top() + 4, min(y, ar.bottom() - fr.height() - 4))
    fr.move(x, y)
    fr.show()
    return fr


class NotificationButton(QToolButton):
    """Notifications bell: recognition remarks, with a badge showing the number of unread
    messages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from .icons import flat_icon
        from PySide6.QtWidgets import QApplication
        fg = QApplication.palette().windowText().color().name()
        self.setIcon(flat_icon("bell", fg) or self.icon())
        self.setIconSize(QSize(20, 20))
        self.setAutoRaise(True)
        self.setFixedSize(34, 32)
        self.setToolTip("Notifications de la reconnaissance")
        self.items: list[tuple[str, str, str]] = []  # time, title, text
        self.unseen = 0
        self.clicked.connect(self.show_panel)

    @staticmethod
    def _tr_line(line: str) -> str:
        """Notification line, possibly "• Page 2 : <message>": the message is translated on its own
        (a long message is not carried over as the value of a "#" template)."""
        import re
        from ..i18n import LANG, tr
        if LANG[0] == "fr":
            return line
        m = re.match(r"^(\s*•\s*)?(Pages? [\d, –-]+?)\s*:\s+(.+)$", line, re.S)
        if m is None:
            return tr(line)
        head = tr(m.group(2))
        if head == m.group(2):
            head = m.group(2).replace("Page", {"de": "Seite", "es": "Página"}.get(LANG[0], "Page"))
        return f"{m.group(1) or ''}{head}: {tr(m.group(3))}"

    def add(self, title: str, text: str):
        from ..i18n import tr
        text = "\n".join(self._tr_line(x) for x in str(text).split("\n"))
        self.items.insert(0, (time.strftime("%H:%M"), tr(title), text))
        del self.items[60:]
        self.unseen += 1
        self.update()

    def add_quiet(self, text: str):
        """Status bar message (already seen in the bubble): history, without a badge."""
        from ..i18n import tr
        self.items.insert(0, (time.strftime("%H:%M"), tr("Message"), self._tr_line(text)))
        del self.items[60:]

    def paintEvent(self, ev):  # noqa: N802
        super().paintEvent(ev)
        if not self.unseen:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = str(min(self.unseen, 99))
        f = QFont(self.font())
        f.setPixelSize(10)
        f.setBold(True)
        p.setFont(f)
        w = max(16, p.fontMetrics().horizontalAdvance(t) + 8)
        r = QRect(self.width() - w, 0, w, 16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#e53935"))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, t)

    def show_panel(self):
        c = _c()
        fr = QFrame(self, Qt.Popup)
        fr.setStyleSheet(f"QFrame{{background:{c['bar']};border:1px solid {c['bar_hover_border']};}}"
                         f"QLabel{{color:{c['bar_fg']};font-weight:600;border:0;}}"
                         f"QTextBrowser{{background:{c['bar']};color:{c['bar_fg']};border:0;}}"
                         f"QPushButton{{color:{c['bar_fg']};}}")
        lay = QVBoxLayout(fr)
        lay.setContentsMargins(10, 8, 10, 8)
        head = QHBoxLayout()
        head.addWidget(QLabel("Notifications"), 1)   # (translated by QLabel.setText's hook)
        lay.addLayout(head)
        tb = QTextBrowser()
        tb.setOpenLinks(False)
        if self.items:
            html = []
            for t, title, text in self.items:
                body = "<br>".join(f"• {x}" if not x.startswith("•") else x
                                   for x in text.split("\n") if x.strip())
                html.append(f"<p><b>{title}</b> <span style='color:#888'>{t}</span><br>{body}</p>")
            tb.setHtml("".join(html))
        else:
            tb.setHtml("<p style='color:#888'>Aucune notification.</p>")
        tb.setMinimumSize(420, 260)
        lay.addWidget(tb)
        self.unseen = 0  # red badge: disappears once the messages are read
        self.update()
        fr.adjustSize()
        # (bell at the top right: the panel aligns with its right edge and stays on screen)
        g = self.mapToGlobal(QPoint(self.width(), self.height() + 2))
        x, y = g.x() - fr.width(), g.y()
        scr = self.screen() if hasattr(self, "screen") else None
        if scr is not None:
            ar = scr.availableGeometry()
            x = max(ar.left() + 4, min(x, ar.right() - fr.width() - 4))
            y = max(ar.top() + 4, min(y, ar.bottom() - fr.height() - 4))
        fr.move(x, y)
        fr.show()


def read_button(parent, actions, default_action) -> QToolButton:
    """Drop-down "Start recognition" button: click = default action; arrow = choice (all pages,
    from the selected page…)."""
    from ..theme import accent, accent_hover
    from .icons import flat_icon
    b = QToolButton(parent)
    b.setText("Lancer la reconnaissance")
    b.setIcon(flat_icon("play", "#ffffff") or b.icon())
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    b.setPopupMode(QToolButton.MenuButtonPopup)
    from PySide6.QtWidgets import QSizePolicy
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    b.setStyleSheet(f"QToolButton{{background:{accent()};color:#ffffff;font-weight:600;border:0;border-radius:4px;"
                    f"padding:5px 22px 5px 8px;}}"
                    f"QToolButton:hover{{background:{accent_hover()};}}"
                    "QToolButton::menu-button{border-left:1px solid rgba(255,255,255,90);width:18px;}")
    m = QMenu(b)
    for text, fn in actions:
        m.addAction(text, fn)
    b.setMenu(m)
    b.clicked.connect(default_action)
    return b
