"""Home screen ("Home" tab): a new project of each type (card with a diagram of what the type
does), opening, recent projects as large thumbnails (first page and type of each project)."""
from __future__ import annotations

import json
import os
import re
import time
import zipfile

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem, QMenu,
                               QPushButton, QScrollArea, QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout,
                               QWidget)

THUMB_W, THUMB_H = 184, 236   # recent projects: preview of the first page


def _c():
    from ..theme import colors
    return colors()


def _acc():
    from ..theme import accent
    return accent()


def _svg_icon(body: str, color: str, size: int = 48) -> QIcon:
    from .icons import svg_icon
    return svg_icon(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
                    f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>', size)


ICON_OPEN = '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
ICON_XML = ('<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>'
            '<path d="M9.5 13l-2 2 2 2M14.5 13l2 2-2 2"/>')


def project_type_of(path: str) -> str:
    """Project type stored in a .psproj ("part", "score", "parts", "score_parts" or "")."""
    try:
        with zipfile.ZipFile(path) as z:
            with z.open("score.json") as f:
                tail = b""
                while True:
                    chunk = f.read(1 << 20)
                    if not chunk:
                        return ""
                    m = re.search(rb'"project_type":\s*"(\w*)"', tail + chunk)
                    if m:
                        return m.group(1).decode("ascii", "ignore")
                    tail = chunk[-64:]
    except (OSError, zipfile.BadZipFile, KeyError):
        return ""


def project_thumbnail(path: str) -> QPixmap | None:
    """Thumbnail of the first page of a .psproj project (kept in the project)."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            thumbs = sorted(n for n in names if n.startswith("pages/thumb_"))
            name = thumbs[0] if thumbs else None
            if name is None:
                pages = sorted(n for n in names if n.startswith("pages/page_") and n.endswith(".png"))
                name = pages[0] if pages else None
            if name is None:
                return None
            data = z.read(name)
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    pm = QPixmap()
    if not pm.loadFromData(data):
        return None
    return pm.scaled(THUMB_W * 2, THUMB_H * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation)


class _RecentDelegate(QStyledItemDelegate):
    """Card of a recent project: large preview of the first page, name, type and date."""

    PREVIEW_H = THUMB_H + 14
    INFO_H = 58

    def sizeHint(self, option, index):
        return QSize(THUMB_W + 64, self.PREVIEW_H + self.INFO_H + 12)

    def paint(self, p, option, index):
        c = _c()
        dark = QColor(c["window"]).lightness() < 128
        r = QRectF(option.rect).adjusted(6, 6, -6, -6)
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        card = QPainterPath()
        card.addRoundedRect(r, 12, 12)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 22 if not dark else 60))
        p.drawRoundedRect(r.translated(0, 2), 12, 12)
        p.setBrush(QColor(c["base"]))
        p.drawPath(card)
        # preview area: the page standing on a tinted background, cut at the bottom
        prev = QRectF(r.left(), r.top(), r.width(), self.PREVIEW_H)
        p.setClipPath(card)
        p.fillRect(prev, QColor(_tint_bg(c)))
        img = QRectF(prev.center().x() - THUMB_W / 2, prev.top() + 14, THUMB_W, THUMB_H)
        pm = index.data(Qt.DecorationRole)
        p.setBrush(QColor(0, 0, 0, 30))
        p.drawRoundedRect(img.translated(0, 2), 3, 3)
        p.fillRect(img, QColor("white"))
        if isinstance(pm, QPixmap) and not pm.isNull():
            k = img.width() / pm.width()
            h = pm.height() * k
            p.save()
            p.setClipRect(img)
            p.drawPixmap(QRectF(img.left(), img.top(), img.width(), h), pm, QRectF(pm.rect()))
            p.restore()
        else:
            p.setPen(QColor(150, 150, 150))
            p.drawText(img, Qt.AlignCenter, _tr("Aperçu\nindisponible"))
        p.setClipping(False)
        p.setPen(QPen(QColor(c["border"]), 1))
        p.drawLine(QPointF(r.left(), prev.bottom()), QPointF(r.right(), prev.bottom()))
        info = index.data(Qt.UserRole + 1) or {}
        f = QFont(p.font())
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(c["text"]))
        tr = QRectF(r.left() + 12, prev.bottom() + 8, r.width() - 24, 20)
        p.drawText(tr, Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(info.get("name", ""), Qt.ElideRight, int(tr.width())))
        f.setBold(False)
        f.setPixelSize(11)
        p.setFont(f)
        fm = p.fontMetrics()
        row = QRectF(r.left() + 12, tr.bottom() + 5, r.width() - 24, 18)
        date = info.get("date", "")
        dw = fm.horizontalAdvance(date)
        p.setPen(QColor(c["dim"]))
        p.drawText(row, Qt.AlignRight | Qt.AlignVCenter, date)
        if not info.get("exists", True):
            p.setPen(QColor("#d64545"))
            p.drawText(row, Qt.AlignLeft | Qt.AlignVCenter, _tr("Introuvable"))
        elif info.get("type"):
            txt = fm.elidedText(info["type"], Qt.ElideRight, int(row.width() - dw - 26))
            pill = QRectF(row.left(), row.top(), fm.horizontalAdvance(txt) + 16, row.height())
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["panel"]))
            p.drawRoundedRect(pill, 9, 9)
            p.setPen(QColor(c["text"]))
            p.drawText(pill, Qt.AlignCenter, txt)
        p.setBrush(Qt.NoBrush)
        if sel or hover:
            p.setPen(QPen(QColor(_acc()) if (sel or hover) else QColor(c["border"]), 2))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 11, 11)
        else:
            p.setPen(QPen(QColor(c["border"]), 1))
            p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), 12, 12)
        p.restore()


class _Banner(QWidget):
    """Top banner: visual of the splash screen (logo, name, version, full-score sheet)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(170)

    def paintEvent(self, _ev):  # noqa: N802
        # same visual as the splash screen (dark background, logo, name, reading beam on a full score)
        from .. import __version__
        from .splash import paint_banner
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        paint_banner(p, self.width(), self.height(), __version__)
        # engines (HOMR network under AGPL): kept on the banner
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255, 170))
        p.drawText(QRectF(36, self.height() - 26, self.width() * 0.6, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   __import__("partiscan.i18n", fromlist=["tr"]).tr(
                       "Reconnaissance : moteur PartiScan et réseau HOMR (lecteur de portées, licence AGPL)"))
        p.end()


def _tr(text: str) -> str:
    from ..i18n import tr
    return tr(text)


def _tint_bg(c: dict) -> str:
    """Background of the diagrams and previews: a little apart from the card."""
    base = QColor(c["base"])
    return (base.darker(104) if base.lightness() > 128 else base.lighter(125)).name()


# colours of the instruments in the diagrams (flute, clarinet, trumpet, violin) and of the corrections
_INSTR = ("#ef6b6b", "#33b38a", "#f2a531", "#8b6cf0")
_FIX = "#f08a24"


class TypeDiagram(QWidget):
    """Simple diagram of what a project type contains (pages drawn with coloured staves)."""

    W, H = 120, 84

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.active = False
        self.setFixedSize(self.W, self.H)

    def set_active(self, on: bool):
        self.active = bool(on)
        self.update()

    # drawing helpers (coordinates of a 112×80 drawing, centred in the widget)
    @staticmethod
    def _lines(p, x, y, w, col, n=3, gap=2.4, h=1.3):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        for i in range(n):
            p.drawRoundedRect(QRectF(x, y + i * gap, w, h), h / 2, h / 2)

    @staticmethod
    def _page(p, x, y, w, h, stroke=None):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 20))
        p.drawRoundedRect(QRectF(x + 1.5, y + 2, w, h), 4, 4)
        p.setBrush(QColor("white"))
        p.setPen(QPen(QColor(stroke), 1.6) if stroke else QPen(QColor("#dbe1ea"), 1))
        p.drawRoundedRect(QRectF(x, y, w, h), 4, 4)

    def _score(self, p, x, y, w, h, cols, stroke=None):
        self._page(p, x, y, w, h, stroke)
        for k in range(2):
            y0 = y + 6 + k * (h - 8) / 2
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#9aa4b4"))
            p.drawRect(QRectF(x + 4, y0, 1.6, len(cols) * 6 - 3))
            for i, col in enumerate(cols):
                self._lines(p, x + 8, y0 + i * 6, w - 12, col, 2, 2.4)

    def _part(self, p, x, y, w, h, col, rows):
        self._page(p, x, y, w, h)
        for r in range(rows):
            self._lines(p, x + 5, y + 6 + r * ((h - 8) / rows), w - 10, col, 3, 2.2, 1.2)

    @staticmethod
    def _arrow(p, x1, x2, y, col, dashed=False, back=False):
        pen = QPen(QColor(col), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        if dashed:
            pen.setDashPattern([2.0, 1.6])
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(x1, y), QPointF(x2, y))
        p.setPen(QPen(QColor(col), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        tip, d = (x1, 1) if back else (x2, -1)
        path = QPainterPath(QPointF(tip + d * 6, y - 4))
        path.lineTo(QPointF(tip, y))
        path.lineTo(QPointF(tip + d * 6, y + 4))
        p.drawPath(path)

    def paintEvent(self, _ev):  # noqa: N802
        c = _c()
        acc = _acc()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bg = QColor(acc)
        bg.setAlpha(28)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(_tint_bg(c)))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        if self.active:
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        p.translate((self.W - 112) / 2, (self.H - 80) / 2 + 1)
        fl, cl, tp, vn = _INSTR
        k = self.kind
        if k == "part":
            self._part(p, 36, 9, 40, 62, fl, 6)
        elif k == "score":
            self._score(p, 33, 8, 46, 64, [fl, cl, tp, vn])
        elif k == "capture":
            p.setPen(QPen(QColor("#dbe1ea"), 1))
            p.setBrush(QColor("white"))
            p.drawRoundedRect(QRectF(14, 8, 84, 62), 6, 6)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#e9edf3"))
            p.drawRoundedRect(QRectF(14.5, 8.5, 83, 10), 5, 5)
            for i, col in enumerate(("#ef6b6b", "#f2a531", "#33b38a")):
                p.setBrush(QColor(col))
                p.drawEllipse(QPointF(21 + i * 6, 13.5), 1.8, 1.8)
            self._lines(p, 20, 26, 72, "#cfd6e1", 5, 2.4, 1.2)
            self._lines(p, 20, 48, 72, "#cfd6e1", 5, 2.4, 1.2)
            sel = QColor(acc)
            sel.setAlpha(26)
            p.setBrush(sel)
            pen = QPen(QColor(acc), 1.5)
            pen.setDashPattern([2.6, 2])
            p.setPen(pen)
            p.drawRoundedRect(QRectF(18, 22, 66, 18), 3, 3)
            self._lines(p, 22, 26, 58, acc, 5, 2.4, 1.2)
        elif k == "parts":
            for i, col in enumerate((fl, cl, tp)):
                self._part(p, 4 + i * 12, 14 + i * 6, 26, 40, col, 4)
            self._arrow(p, 60, 75, 40, acc)
            self._score(p, 80, 14, 28, 48, [fl, cl, tp], acc)
        elif k == "score_parts":
            self._score(p, 6, 8, 46, 64, [fl, cl, tp], acc)
            for i, col in enumerate((fl, cl, tp)):
                self._part(p, 74 + i * 9, 18 + i * 5, 22, 32, col, 3)
            self._arrow(p, 56, 71, 32, _FIX, dashed=True, back=True)
        p.end()


class _Pill(QWidget):
    """Small rounded label: "Rapide", "(beta)"."""

    STYLES = {"fast": ("#e1f5ec", "#177a56"), "beta": ("#fff1e0", "#b45f05")}

    def __init__(self, text, kind, parent=None):
        super().__init__(parent)
        self.text = _tr(text)
        self.bg, self.fg = self.STYLES[kind]
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setBold(True)
        self.setFont(f)
        self.setFixedSize(self.fontMetrics().horizontalAdvance(self.text) + 18, 18)

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.bg))
        p.drawRoundedRect(QRectF(self.rect()), 9, 9)
        p.setPen(QColor(self.fg))
        p.drawText(QRectF(self.rect()), Qt.AlignCenter, self.text)
        p.end()


class _Keys(QWidget):
    """Keys of a shortcut drawn as keycaps ([Win] + [Maj] + [S])."""

    def __init__(self, keys, parent=None):
        super().__init__(parent)
        self.keys = [_tr(k) for k in keys]
        f = QFont(self.font())
        f.setPixelSize(12)
        f.setBold(True)
        self.setFont(f)
        fm = self.fontMetrics()
        self._w = [max(22, fm.horizontalAdvance(k) + 14) for k in self.keys]
        self._plus = fm.horizontalAdvance("+") + 8
        self.setFixedSize(int(sum(self._w) + self._plus * (len(self.keys) - 1)) + 2, 24)

    def paintEvent(self, _ev):  # noqa: N802
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x = 1.0
        for i, (k, w) in enumerate(zip(self.keys, self._w)):
            r = QRectF(x, 1, w, 20)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["border"]))
            p.drawRoundedRect(r.translated(0, 2), 5, 5)
            p.setBrush(QColor(c["alt"]))
            p.setPen(QPen(QColor(c["border"]), 1))
            p.drawRoundedRect(r, 5, 5)
            p.setPen(QColor(c["text"]))
            p.drawText(r, Qt.AlignCenter, k)
            x += w
            if i < len(self.keys) - 1:
                p.setPen(QColor(c["dim"]))
                p.drawText(QRectF(x, 0, self._plus, 22), Qt.AlignCenter, "+")
                x += self._plus
        p.end()


class _TypeCard(QFrame):
    """"New project" card of a type: diagram, title (+ pill), description, button. The whole card is
    clickable; when hovered it takes the accent colour."""

    def __init__(self, kind, title, text, button, fn, pill=None, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._fn = fn
        c = _c()
        self.setObjectName("typecard")
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 16, 10)
        lay.setSpacing(16)
        self.diagram = TypeDiagram(kind)
        lay.addWidget(self.diagram, 0, Qt.AlignVCenter)
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addStretch(1)
        head = QHBoxLayout()
        head.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("typetitle")
        head.addWidget(t, 0)
        if pill:
            head.addWidget(_Pill(*pill), 0, Qt.AlignVCenter)
        head.addStretch(1)
        col.addLayout(head)
        d = QLabel(text)
        d.setObjectName("typetext")
        d.setWordWrap(True)
        col.addWidget(d)
        if kind == "capture":
            from ..platform_keys import screenshot_keys
            kr = QHBoxLayout()
            kr.setSpacing(6)
            kl = QLabel("Copie d'écran :")
            kl.setObjectName("typetext")
            kr.addWidget(kl)
            kr.addWidget(_Keys(screenshot_keys()))
            kr.addStretch(1)
            col.addSpacing(2)
            col.addLayout(kr)
        col.addStretch(1)
        lay.addLayout(col, 1)
        self.button = QPushButton(button)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(lambda _checked=False: fn())   # clicked(bool) must not reach fn
        lay.addWidget(self.button, 0, Qt.AlignVCenter)
        self._c = c
        self._style(False)

    def _style(self, hot: bool):
        c, acc = self._c, _acc()
        border = acc if hot else c["border"]
        self.setStyleSheet(
            f"QFrame#typecard{{background:{c['base']};border:{2 if hot else 1}px solid {border};"
            f"border-radius:12px;}}"
            f"QFrame#typecard QLabel{{background:transparent;border:0;}}"
            f"QLabel#typetitle{{color:{c['text']};font-size:17px;font-weight:650;}}"
            f"QLabel#typetext{{color:{c['dim']};font-size:13px;}}")
        if hot:
            self.button.setStyleSheet(
                f"QPushButton{{background:{acc};color:white;border:1px solid {acc};border-radius:8px;"
                "padding:8px 16px;font-weight:600;font-size:13px;}"
                f"QPushButton:hover{{background:{QColor(acc).lighter(112).name()};}}")
        else:
            self.button.setStyleSheet(
                f"QPushButton{{background:{c['base']};color:{c['text']};border:1px solid {c['border']};"
                "border-radius:8px;padding:8px 16px;font-weight:600;font-size:13px;}")
        m = 9 if hot else 10
        self.layout().setContentsMargins(m, m, m + 6, m)
        self.diagram.set_active(hot)

    def enterEvent(self, ev):  # noqa: N802
        self._style(True)
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self._style(False)
        super().leaveEvent(ev)

    def mouseReleaseEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self._fn()
        super().mouseReleaseEvent(ev)


# the types offered on the home screen, in this order (key, title, description, button, pill)
HOME_TYPES = (
    ("part", "Une partie", "Un seul instrument, sur une ou plusieurs portées (flûte, piano…).",
     "Choisir le PDF…", None),
    ("score", "Un conducteur ou une partition multi-instruments", "Tous les instruments sur chaque système.",
     "Choisir le PDF…", None),
    ("capture", "Une partition depuis une copie d'écran",
     "Faites une copie d'écran de la partition, puis collez-la : PartiScan lit tout et ouvre directement les "
     "corrections.", "Coller la capture", None),
    ("parts", "Un conducteur reconstitué depuis des parties",
     "Les parties séparées sont réunies, mesure par mesure, en un conducteur.", "Choisir les parties…",
     ("(beta)", "beta")),
    ("score_parts", "Un conducteur amélioré avec des parties",
     "Les parties séparées corrigent la lecture du conducteur. Choisissez le conducteur, puis ses parties.",
     "Choisir le conducteur…", ("(beta)", "beta")),
)


# type of a recent project, shown on its thumbnail
SHORT_TYPES = {"part": "Une partie", "score": "Conducteur", "parts": "Conducteur reconstitué",
               "score_parts": "Conducteur amélioré"}


class HomePane(QWidget):
    """Home: create a project of a given type, open, recent projects."""

    open_recent = Signal(str)

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        c = _c()
        self.setObjectName("homepane")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#homepane{{background:{c['window']};}}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(_Banner())
        body = QHBoxLayout()
        body.setContentsMargins(36, 24, 36, 24)
        body.setSpacing(64)
        outer.addLayout(body, 1)
        # left column: new project, one card per type
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 8, 0)
        left.setSpacing(10)
        h = QLabel("Nouveau projet")
        h.setStyleSheet(f"font-size:20px;font-weight:700;color:{c['text']};")
        left.addWidget(h)
        left.addSpacing(6)
        # recognition engine of the new project (default: the one in the Preferences)
        from PySide6.QtWidgets import QComboBox
        from .main_window import ENGINE_CHOICES
        er = QHBoxLayout()
        el = QLabel("Moteur de reconnaissance :")
        el.setStyleSheet(f"color:{c['text']};font-size:13px;")
        er.addWidget(el)
        self.engine = QComboBox()
        self.engine.setToolTip("Moteur qui lira les notes de ce projet (modifiable ensuite dans le menu "
                               "Reconnaissance).")
        try:
            from ..omr import homr_reader as _HR
            homr_ok = _HR.models_present()
        except Exception:  # noqa: BLE001
            homr_ok = False
        for key, label in ENGINE_CHOICES:
            self.engine.addItem(label, key)
            if key != "partiscan" and not homr_ok:
                self.engine.model().item(self.engine.count() - 1).setEnabled(False)
        er.addWidget(self.engine, 1)
        from .. import debug_mode
        left.addLayout(er)
        if not debug_mode.on():   # engine chosen in debug mode only (otherwise HOMR/PS)
            el.hide()
            self.engine.hide()
        self._sync_engine()
        self.cards = []
        for kind, title, text, button, pill in HOME_TYPES:
            card = _TypeCard(kind, title, text, button, lambda k=kind: win.new_project_flow(k), pill)
            self.cards.append(card)
            left.addWidget(card)
        links = QHBoxLayout()
        links.setSpacing(10)
        for svg, label, fn in ((ICON_OPEN, "Ouvrir un projet…", win.open_project),
                               (ICON_XML, "Ouvrir un fichier MusicXML…", win.open_musicxml)):
            b = QPushButton(label)
            b.setIcon(_svg_icon(svg, c["text"]))
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(f"QPushButton{{background:transparent;color:{c['text']};border:1px solid {c['border']};"
                            "border-radius:8px;padding:8px 14px;text-align:left;font-weight:600;}"
                            "QPushButton:hover{background:rgba(128,128,128,40);}")
            b.clicked.connect(fn)
            links.addWidget(b)
        links.addStretch(1)
        left.addSpacing(8)
        left.addLayout(links)
        left.addStretch(1)
        lw = QWidget()
        lw.setObjectName("homeleft")
        lw.setStyleSheet("QWidget#homeleft{background:transparent;}")
        lw.setLayout(left)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:0;}"
                             "QScrollArea > QWidget > QWidget{background:transparent;}")
        scroll.setWidget(lw)
        # never narrower than its cards (titles on one line): no card cut on the right
        scroll.setMinimumWidth(max(520, lw.minimumSizeHint().width() + scroll.verticalScrollBar().sizeHint().width()
                                   + 4))
        scroll.setMaximumWidth(max(860, scroll.minimumWidth()))
        body.addWidget(scroll, 6)
        # right column: recent projects
        right = QVBoxLayout()
        right.setSpacing(12)
        h2 = QLabel("Projets récents")
        h2.setStyleSheet(f"font-size:20px;font-weight:700;color:{c['text']};")
        right.addWidget(h2)
        self.empty = QLabel("Aucun projet récent : les projets enregistrés apparaîtront ici.")
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(f"color:{c['dim']};font-size:13px;")
        right.addWidget(self.empty)
        self.recent = QListWidget()
        self.recent.setViewMode(QListView.IconMode)
        self.recent.setResizeMode(QListView.Adjust)
        self.recent.setMovement(QListView.Static)
        self.recent.setWrapping(True)
        self.recent.setSpacing(4)
        self.recent.setUniformItemSizes(True)
        self.recent.setMouseTracking(True)
        self.recent.setFrameShape(QFrame.NoFrame)
        self.recent.setStyleSheet("QListWidget{background:transparent;border:0;}")
        self.recent.setItemDelegate(_RecentDelegate(self.recent))
        self.recent.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._menu)
        self.recent.itemClicked.connect(self._open)
        right.addWidget(self.recent, 1)
        body.addLayout(right, 5)
        self._thumbs: dict = {}

    def _sync_engine(self):
        """Suggested engine: HOMR/PS."""
        try:
            key = self.win._engine_setting()
        except Exception:  # noqa: BLE001
            key = "partiscan"
        self.engine.setCurrentIndex(max(0, self.engine.findData(key)))

    def engine_choice(self) -> str:
        from .. import debug_mode
        if not debug_mode.on():
            return ""
        return str(self.engine.currentData() or "")

    def refresh(self):
        self._sync_engine()
        try:
            paths = json.loads(self.win.settings.value("recent", "[]"))
        except (TypeError, ValueError):
            paths = []
        self.recent.clear()
        for path in paths:
            exists = os.path.exists(path)
            key = (path, os.path.getmtime(path) if exists else 0)
            if key not in self._thumbs:
                self._thumbs[key] = ((project_thumbnail(path), project_type_of(path)) if exists else (None, ""))
            pm, ptype = self._thumbs[key]
            it = QListWidgetItem()
            it.setData(Qt.DecorationRole, pm if pm is not None else QPixmap())
            date = time.strftime("%d/%m/%y", time.localtime(key[1])) if exists else ""

            it.setData(Qt.UserRole, path)
            it.setData(Qt.UserRole + 1, {"name": os.path.splitext(os.path.basename(path))[0],
                                         "date": date, "exists": exists,
                                         "type": _tr(SHORT_TYPES.get(ptype, "")) if ptype else ""})
            it.setToolTip(path)
            self.recent.addItem(it)
        self.empty.setVisible(not paths)
        self.recent.setVisible(bool(paths))

    def _open(self, it):
        path = it.data(Qt.UserRole)
        if path and os.path.exists(path):
            self.win.open_recent_project(path)

    def _menu(self, pos):
        it = self.recent.itemAt(pos)
        if it is None:
            return
        path = it.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Ouvrir", lambda: self._open(it)).setEnabled(os.path.exists(path))
        m.addAction("Ouvrir le dossier", lambda: self._show_folder(path)).setEnabled(os.path.exists(path))
        m.addSeparator()
        m.addAction("Retirer de la liste", lambda: self._forget(path))
        m.exec(self.recent.viewport().mapToGlobal(pos))

    @staticmethod
    def _show_folder(path):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _forget(self, path):
        try:
            paths = json.loads(self.win.settings.value("recent", "[]"))
        except (TypeError, ValueError):
            paths = []
        self.win.settings.setValue("recent", json.dumps([p for p in paths if p != path]))
        self.win._update_recent()
        self.refresh()
