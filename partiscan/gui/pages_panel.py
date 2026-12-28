"""Score panel ("Partition"): drop-down recognition button, notifications (recognition remarks) and how
a page is drawn, as a card (large thumbnail) or as a row of the reduced list. The top of the panel is in
score_panel, the list itself and its rows in page_list."""
from __future__ import annotations

import time

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QStyle, QStyledItemDelegate,
                               QTextBrowser, QToolButton, QVBoxLayout)

# state of a page (page_state) → (colour, sign): "check", "redo", "staff" are drawn, "fix" shows its number,
# no sign: plain square
STATE_LOOK = {
    "reading": ("#1f6fe0", ""), "queued": ("#5f6875", ""), "analysis": ("#5f6875", ""),
    "reread": ("#c9303a", "redo"), "image": ("#a86f00", "?"), "confirm": ("#8250df", "staff"),
    "ready": ("#5f6875", ""), "fix": ("#bd4f00", ""), "clean": ("#1f8240", "check"), "used": ("#1f8240", "check"),
    "nomusic": ("#7a8494", "–"),
}

# no badge on the pages in these states: the progress of the reading is already seen on them
NO_BADGE = ("reading", "queued", "analysis")


def _c():
    from ..theme import colors
    return colors()


def put_back_text() -> str:
    """"Rétablir" (an ignored page). In the other languages the entry of that name is Edit ▸ Redo."""
    from .. import i18n
    return "Rétablir" if i18n.LANG[0] == "fr" else i18n.tr("Rétablir cette page")


class PageDelegate(QStyledItemDelegate):
    """How a page is drawn, in one of the two views of the panel:

    - cards: the recognition progress fills the page from left to right, number and state of the page
      overlaid in a band at the bottom, badges at the top right;
    - rows: number, small thumbnail, state, badges; the progress is a thin line below the state.

    One badge per thing left to do on the page (page_state), by its colour and its sign or number; the
    state of the page is the one at the right edge. The other rows (parts, ignored pages) are described
    by their data (KIND, see page_list.panel_rows)."""

    CARD_MIN = 135   # target width of a thumbnail column
    ROW_H = 54       # height of a page in the reduced list
    MINI_W, MINI_H = 34, 47   # image of the page in the reduced list
    BADGE = 24       # size of a badge, the same everywhere: a square with rounded corners
    RADIUS = 6
    NARROW = 150     # below this width: number, thumbnail and one badge only
    KIND = Qt.UserRole + 3   # data of the rows that are not pages

    def __init__(self, parent=None):
        super().__init__(parent)
        self.progress: dict[int, float] = {}   # page → progress (0..1)
        self.waiting: set[int] = set()          # pages waiting
        self.stage: dict[int, str] = {}         # page → current stage
        self.preparing: dict[int, float] = {}  # page whose image is being prepared → share done (prep_progress)
        self.to_prepare: set[int] = set()       # pages whose image is waiting to be prepared
        self.states: dict = {}                  # page → page_state.PageState
        self.show_prep = False                  # Source mode: mark of the prepared images
        self.rows = False                       # reduced list instead of the cards
        self.hot = None                         # what the mouse is on: (page, state of the badge or "image")
        self._view = parent
        self._pm_cache: dict = {}

    def set_state(self, progress: dict, waiting: set):
        self.progress = dict(progress)
        self.waiting = set(waiting)
        self._update()

    def set_preparing(self, preparing: dict, waiting: set):
        if preparing or waiting or self.preparing or self.to_prepare:
            self.preparing, self.to_prepare = dict(preparing), set(waiting)
            self._update()

    def set_states(self, states: dict):
        if states != self.states:
            self.states = dict(states)
            self._update()

    def _update(self):
        if self._view is not None:
            self._view.viewport().update()

    # ------------------------------------------------------------- dimensions
    def _view_width(self) -> int:
        # panel width minus a scroll bar that is always counted: otherwise the bar appearing / disappearing
        # changes the width of the cards, hence their height, hence the bar… and the display flickers
        v = self._view
        if v is None:
            return 160
        return v.width() - 2 * v.frameWidth() - v.style().pixelMetric(QStyle.PM_ScrollBarExtent, None, v)

    def _card_width(self) -> int:
        vw = max(100 if self._view is not None else 160, self._view_width() - 6)
        cols = max(1, vw // self.CARD_MIN)
        return max(96, vw // cols - 1)

    def sizeHint(self, option, index):
        kind = (index.data(self.KIND) or {}).get("kind", "page")
        full = max(60, self._view_width() - 2)
        if kind == "group":
            return QSize(full, 32)
        if kind == "caption":
            return QSize(full, 26)
        if kind == "ignored":
            return QSize(full, 58 if full < 260 else 50)
        if self.rows:
            return QSize(full, self.ROW_H)
        w = self._card_width()
        h = int((w - 14) * 1.36) + 14
        return QSize(w, h + 20 if kind == "ignored_page" else h)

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
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(fill))
        rad = PageDelegate.RADIUS * rect.height() / PageDelegate.BADGE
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

    def state_of(self, idx) -> tuple:
        """(key, PageState or None) shown for this page: the progress of the reading first."""
        from .. import page_state as PS
        st = self.states.get(idx)
        if idx in self.progress:
            return PS.READING, st
        if idx in self.waiting:
            return PS.QUEUED, st
        if idx in self.preparing:
            return PS.ANALYSIS, st
        if idx in self.to_prepare:
            return PS.QUEUED, st
        return (st.key, st) if st is not None else (PS.READY, None)

    def badge_rects(self, font, right: float, top: float, items: list, limit: float = 1e9) -> list:
        """[(state, count, rectangle)] of the badges [(state, count)] side by side, the first one at the right
        edge; those that would go beyond "limit" (width) are left out."""
        x, out = right, []
        for k, (key, count) in enumerate(items):
            w = self.badge_width(font, key, count)
            if k and right - (x - w) > limit:
                break
            out.append((key, count, QRectF(x - w, top, w, self.BADGE)))
            x -= w + 4
        return out

    def badges(self, painter, rects: list, hot: str = "") -> float:
        """Draws the badges of badge_rects; hot: state of the one under the mouse. Returns the left edge
        (None: no badge)."""
        for key, count, r in rects:
            self.state_badge(painter, r.right(), r.top(), key, count, hot=key == hot)
        return rects[-1][2].left() - 4 if rects else None

    @classmethod
    def badge_width(cls, font, key: str, count: int) -> float:
        if key != "fix":
            return cls.BADGE
        f = QFont(font)
        f.setPixelSize(12)
        f.setBold(True)
        return max(cls.BADGE, QFontMetrics(f).horizontalAdvance(str(count) if count < 1000 else "999+") + 14)

    # where things are in the rectangle of a page: the same places for the painter and for the mouse
    def _row_x(self, font) -> tuple:
        """(width of the number, left edge of the image) in the reduced list."""
        f = QFont(font)
        f.setPixelSize(13)
        f.setBold(True)
        fm = QFontMetrics(f)
        nw = max(fm.horizontalAdvance("88"), fm.horizontalAdvance("8" * len(str(max(1, len(self.states))))))
        return nw, 2 + 4 + nw + 8

    def image_rect(self, rect, font) -> QRectF:
        """Image of the page in a row of the reduced list."""
        return QRectF(rect.left() + self._row_x(font)[1], QRectF(rect).center().y() - self.MINI_H / 2,
                      self.MINI_W, self.MINI_H)

    def page_badges(self, rect, idx, font) -> list:
        """badge_rects of the page idx, drawn in rect."""
        if idx in self.progress and not self.rows:
            return []
        items = self._badge_items(*self.state_of(idx))
        if self.rows:
            r = QRectF(rect).adjusted(2, 1, -2, -1)
            narrow = r.width() < self.NARROW - 20
            return self.badge_rects(font, r.right() - 6, r.center().y() - self.BADGE / 2, items,
                                    0 if narrow else r.width() * 0.45)
        r = QRectF(rect).adjusted(7, 7, -7, -7)
        return self.badge_rects(font, r.right() - 6, r.top() + 6, items, r.width() - 40)

    def set_hot(self, hot):
        if hot != self.hot:
            self.hot = hot
            self._update()

    def _hot_badge(self, idx) -> str:
        return self.hot[1] if self.hot is not None and self.hot[0] == idx else ""

    def state_badge(self, painter, right: float, top: float, key: str, count: int = 0, d: int = 24, hot: bool = False):
        """Badge of a state, its right edge at "right": colour, and a sign or a number (never the colour
        alone); hot: under the mouse, a click opens the page where this is dealt with."""
        color, sign = STATE_LOOK[key]
        if hot:
            color = QColor(color).lighter(128).name()
        rect = QRectF(right - d, top, d, d)
        if key == "fix":
            t = str(count) if count < 1000 else "999+"
            f = QFont(painter.font())
            f.setPixelSize(12)
            f.setBold(True)
            painter.setFont(f)
            w_ = max(d, painter.fontMetrics().horizontalAdvance(t) + 14)
            self._badge(painter, QRectF(right - w_, top, w_, d), color, t)
        elif sign == "staff":
            def staff(rc):
                painter.setPen(QPen(QColor("white"), 1.4, Qt.SolidLine, Qt.FlatCap))
                for k in range(-2, 3):          # (five lines, on the pixels)
                    y = rc.center().y() + 2.6 * k
                    painter.drawLine(QPointF(rc.left() + 6, y), QPointF(rc.right() - 6, y))
            self._badge(painter, rect, color, draw=staff)
        elif sign == "check":
            def check(rc):
                painter.setPen(QPen(QColor("white"), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                painter.setBrush(Qt.NoBrush)
                x, y = rc.left(), rc.top()
                painter.drawPolyline([QPointF(x + 6.5, y + 12.5), QPointF(x + 10.5, y + 16.5),
                                      QPointF(x + 18, y + 8)])
            self._badge(painter, rect, color, draw=check)
        elif sign == "redo":
            def redo(rc):
                painter.setPen(QPen(QColor("white"), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                painter.setBrush(Qt.NoBrush)
                c0 = rc.center()
                painter.drawArc(QRectF(c0.x() - 6, c0.y() - 6, 12, 12), 30 * 16, 290 * 16)
                painter.drawPolyline([QPointF(c0.x() + 6.5, c0.y() - 6.5), QPointF(c0.x() + 5.5, c0.y() - 1.5),
                                      QPointF(c0.x() + 1, c0.y() - 3)])
            self._badge(painter, rect, color, draw=redo)
        else:
            self._badge(painter, rect, color, sign)

    def paint(self, painter, option, index):
        from PySide6.QtGui import QIcon, QLinearGradient, QPainterPath
        from ..page_state import ANALYSIS, QUEUED, SHORT
        from ..theme import accent
        row = index.data(self.KIND)
        if row:
            {"group": self._paint_group, "caption": self._paint_caption, "ignored": self._paint_ignored,
             "ignored_page": self._paint_ignored_page}[row["kind"]](painter, option, index, row)
            return
        if self.rows:
            self._paint_row(painter, option, index)
            return
        idx = index.data(Qt.UserRole)
        info = index.data(Qt.UserRole + 2) or {}
        key, state = self.state_of(idx)
        sel = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        reading = idx in self.progress
        preparing = key == ANALYSIS and idx in self.preparing
        waiting = key == QUEUED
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
        f = self._share(idx, reading)
        if reading or preparing:
            painter.fillRect(r, QColor(255, 255, 255, 150))
            fr = QRectF(r.left(), r.top(), r.width() * f, r.height())
            c = QColor(ac)
            c.setAlpha(55)
            painter.fillRect(fr, c)
            if f > 0:
                painter.fillRect(QRectF(fr.right() - 3, r.top(), 3, r.height()), ac)
        elif waiting:
            painter.fillRect(r, QColor(110, 118, 130, 100))
        elif not read:
            painter.fillRect(r, QColor(110, 118, 130, 45))
        # band: number and state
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
        elif preparing:
            txt = _t("Préparation")
        else:
            txt = _t(SHORT[key])
        fi = QFont(painter.font())
        fi.setPixelSize(12)
        fi.setBold(False)
        painter.setFont(fi)
        txt = painter.fontMetrics().elidedText(txt, Qt.ElideRight, int(nr.width() - nw))
        painter.drawText(nr, Qt.AlignRight | Qt.AlignBottom, txt)
        painter.setClipping(False)
        if not reading:
            self.badges(painter, self.page_badges(option.rect, idx, painter.font()), self._hot_badge(idx))
        if state is not None and state.weak and key != "image":
            self.weak_badge(painter, r.left() + 6, r.top() + 6)
        if self.show_prep and info.get("prep"):
            self._prep_badge(painter, r)
        self._outline(painter, r, sel, reading or preparing, hover, ac)
        painter.restore()

    def _share(self, idx, reading: bool) -> float:
        """Part of the page filled by the reading, or by the preparation of its image."""
        return max(0.0, min(1.0, (self.progress if reading else self.preparing).get(idx, 0.0)))

    @staticmethod
    def _badge_items(key: str, state) -> list:
        """[(state, count)] of the badges of a page: its state, then what else is left to do."""
        if key in NO_BADGE:
            return []
        if state is None or state.key != key:
            return [(key, 0)]
        return [(key, state.count)] + [(k, n) for k, n, _why in state.more]

    # ------------------------------------------------------------- reduced list
    @staticmethod
    def _font(painter, px: int, bold: bool = False):
        f = QFont(painter.font())
        f.setPixelSize(px)
        f.setBold(bold)
        painter.setFont(f)
        return painter.fontMetrics()

    def _row_back(self, painter, r, sel: bool, hover: bool):
        if sel or hover:
            c = QColor(_c()["select"]) if sel else QColor(128, 128, 128, 38)
            painter.setPen(Qt.NoPen)
            painter.setBrush(c)
            painter.drawRoundedRect(r, 5, 5)

    def _mini(self, painter, index, box: QRectF, veil=None, outline: str = ""):
        """Small thumbnail of a page, on its sheet of paper; outline: colour, the mouse is on it."""
        icon = index.data(Qt.DecorationRole)
        pm = None
        if icon is not None and not icon.isNull():
            dpr = painter.device().devicePixelRatioF() if painter.device() is not None else 1.0
            pm = self._small(icon, box.size() * dpr)
        w, h = box.width(), box.height()
        if pm is not None and not pm.isNull():
            k = min(box.width() / pm.width(), box.height() / pm.height())
            w, h = pm.width() * k, pm.height() * k
        r = QRectF(box.center().x() - w / 2, box.center().y() - h / 2, w, h)
        painter.fillRect(r, QColor("white"))
        if pm is not None and not pm.isNull():
            painter.drawPixmap(r, pm, QRectF(pm.rect()))
        if veil is not None:
            painter.fillRect(r, veil)
        painter.setBrush(Qt.NoBrush)
        if outline:
            painter.setPen(QPen(QColor(outline), 2))
            painter.drawRect(r.adjusted(-1, -1, 1, 1))
        else:
            painter.setPen(QPen(QColor(128, 128, 128, 130), 1))
            painter.drawRect(r)

    def _small(self, icon, size):
        """Thumbnail scaled smoothly once (kept): the reduced list is redrawn at each move of the mouse."""
        w, h = max(1, round(size.width())), max(1, round(size.height()))
        key = (icon.cacheKey(), w, h)
        pm = self._pm_cache.get(key)
        if pm is None:
            sizes = icon.availableSizes()
            pm = icon.pixmap(sizes[0] if sizes else QSize(150, 200))
            if not pm.isNull():
                pm.setDevicePixelRatio(1)
                pm = pm.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            if len(self._pm_cache) > 400:
                self._pm_cache.clear()
            self._pm_cache[key] = pm
        return pm

    def _paint_row(self, painter, option, index):
        from ..i18n import tr as _t   # text drawn by the painter: not translated by the widget hooks
        from ..page_state import ANALYSIS, QUEUED, SHORT, TODO
        from ..theme import accent
        idx = index.data(Qt.UserRole)
        info = index.data(Qt.UserRole + 2) or {}
        key, state = self.state_of(idx)
        c = _c()
        reading = idx in self.progress
        preparing = key == ANALYSIS and idx in self.preparing
        f = self._share(idx, reading)
        r = QRectF(option.rect).adjusted(2, 1, -2, -1)
        narrow = r.width() < self.NARROW - 20
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        self._row_back(painter, r, bool(option.state & QStyle.State_Selected),
                       bool(option.state & QStyle.State_MouseOver))
        # number, aligned on the right whatever the number of digits
        self._font(painter, 13, True)
        painter.setPen(QColor(c["text"]))
        painter.drawText(QRectF(r.left() + 4, r.top(), self._row_x(painter.font())[0], r.height()),
                         Qt.AlignRight | Qt.AlignVCenter, str(idx + 1))
        box = self.image_rect(option.rect, painter.font())
        self._mini(painter, index, box, QColor(110, 118, 130, 100) if key == QUEUED else None,
                   accent() if self._hot_badge(idx) == "image" else "")
        x = box.right() + 9
        # badges, from the right edge
        left = self.badges(painter, self.page_badges(option.rect, idx, painter.font()), self._hot_badge(idx))
        if left is None:
            left = r.right() - 6
        if narrow:
            painter.restore()
            return
        if state is not None and state.weak and key != "image":
            left = self._small_sign(painter, left, r, "≈", c["dim"])
        if self.show_prep and info.get("prep"):
            left = self._small_sign(painter, left, r, "✦", accent())
        txt = _t("Lecture") + f" {int(f * 100)} %" if reading else _t("Préparation" if preparing else SHORT[key])
        fm = self._font(painter, 13)
        painter.setPen(QColor(c["text"] if key in TODO or reading or preparing or option.state & QStyle.State_Selected
                              else c["dim"]))
        tr_ = QRectF(x, r.top(), max(0.0, left - x - 2), r.height())
        self._draw_two_lines(painter, fm, tr_, txt)
        if reading or preparing:
            line = QRectF(x, r.bottom() - 9, max(10.0, r.right() - 5 - x), 2)
            painter.fillRect(line, QColor(128, 128, 128, 70))
            painter.fillRect(QRectF(line.left(), line.top(), line.width() * f, 2), QColor(accent()))
        painter.restore()

    @staticmethod
    def _draw_two_lines(painter, fm, rect, text: str):
        """Text on one line, or on two when it is too long and its words fit ("Portées / à vérifier")."""
        w, words = int(rect.width()), text.split(" ")
        cut = next((k for k in range(1, len(words)) if fm.horizontalAdvance(" ".join(words[:k])) <= w and
                    fm.horizontalAdvance(" ".join(words[k:])) <= w), 0)
        if fm.horizontalAdvance(text) <= w or not cut:
            painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(text, Qt.ElideRight, w))
        else:
            painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter,
                             " ".join(words[:cut]) + "\n" + " ".join(words[cut:]))

    def _small_sign(self, painter, right: float, r, sign: str, color: str) -> float:
        fm = self._font(painter, 13, True)
        w = fm.horizontalAdvance(sign) + 2
        painter.setPen(QColor(color))
        painter.drawText(QRectF(right - w, r.top(), w, r.height()), Qt.AlignCenter, sign)
        return right - w - 3

    # ------------------------------------------------------------- rows that are not pages
    def _paint_group(self, painter, option, index, row):
        """A part (or the full score): name, pages, the most urgent badge of its pages; a click folds it."""
        from ..i18n import tr as _t
        c = _c()
        r = QRectF(option.rect).adjusted(2, 1, -2, -1)
        narrow = r.width() < self.NARROW - 20
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        self._row_back(painter, r, False, bool(option.state & QStyle.State_MouseOver))
        # chevron
        painter.setPen(QPen(QColor(c["dim"]), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = r.left() + 9, r.center().y()
        pts = [(-3.5, -2), (0, 1.8), (3.5, -2)] if row["open"] else [(-2, -3.5), (1.8, 0), (-2, 3.5)]
        painter.drawPolyline([QPointF(x + a, y + b) for a, b in pts])
        x += 10
        key, n = self.group_badge(row["pages"])
        left = r.right() - 6
        if key:
            left = self.badges(painter, self.badge_rects(painter.font(), left, y - self.BADGE / 2, [(key, n)])) - 2
        fm = self._font(painter, 12)
        pg = "" if narrow else _t(row["span"])
        pw = fm.horizontalAdvance(pg) + 6 if pg else 0
        fb = QFont(painter.font())
        fb.setPixelSize(13)
        fb.setBold(True)
        full = QFontMetrics(fb).horizontalAdvance(_t(row["name"]))
        if left - x - pw < min(full, 60):
            pg, pw = "", 0   # (little room: the name first)
        painter.setPen(QColor(c["text"]))
        fm = self._font(painter, 13, True)
        name = fm.elidedText(_t(row["name"]), Qt.ElideRight, int(max(0, left - x - pw)))
        painter.drawText(QRectF(x, r.top(), left - x, r.height()), Qt.AlignLeft | Qt.AlignVCenter, name)
        if pg:
            nx = x + fm.horizontalAdvance(name) + 6
            self._font(painter, 12)
            painter.setPen(QColor(c["dim"]))
            painter.drawText(QRectF(nx, r.top(), left - nx, r.height()), Qt.AlignLeft | Qt.AlignVCenter, pg)
        painter.restore()

    def group_badge(self, pages) -> tuple:
        """(state, count) shown on the row of a part: the most urgent of its pages; for the measures to
        correct, their total. "": nothing but pages being read."""
        from .. import page_state as PS
        keys, fix = set(), 0
        for i in pages:
            k, st = self.state_of(i)
            keys.add(k)
            if st is not None and st.key == k:
                keys.update(m for m, _n, _why in st.more)
                fix += sum(n for m, n in st.todo() if m == PS.FIX)
        order = (PS.REREAD, PS.IMAGE, PS.CONFIRM, PS.FIX, PS.READY, PS.USED, PS.CLEAN, PS.NOMUSIC)
        key = next((k for k in order if k in keys), "")
        return key, fix if key == PS.FIX else 0

    def _paint_caption(self, painter, option, index, row):
        from ..i18n import tr as _t
        painter.save()
        r = QRectF(option.rect).adjusted(6, 4, -4, 0)
        fm = self._font(painter, 12)
        painter.setPen(QColor(_c()["dim"]))
        painter.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, fm.elidedText(_t(row["name"]), Qt.ElideRight, int(r.width())))
        painter.restore()

    def _link(self, painter, r, text: str, align) -> None:
        from ..theme import accent
        self._font(painter, 12)
        painter.setPen(QColor(accent()))
        painter.drawText(r, align | Qt.AlignVCenter, text)

    def _paint_ignored(self, painter, option, index, row):
        """Ignored pages: heading of the section, with "Put them all back"."""
        from ..i18n import tr as _t
        c = _c()
        painter.save()
        r = QRectF(option.rect).adjusted(6, 6, -6, -2)
        painter.setPen(QColor(c["border"]))
        painter.drawLine(QPointF(r.left(), r.top() - 2), QPointF(r.right(), r.top() - 2))
        painter.setPen(QColor(c["text"]))
        fm = self._font(painter, 13, True)
        from ..plurals import plurals
        from .. import i18n
        head = plurals(_t(f"{row['n']} page(s) ignorée(s)"), i18n.LANG[0])
        painter.drawText(QRectF(r.left(), r.top(), r.width(), 22), Qt.AlignLeft | Qt.AlignVCenter,
                         fm.elidedText(head, Qt.ElideRight, int(r.width())))
        painter.setPen(QColor(c["dim"]))
        fm = self._font(painter, 11)
        painter.drawText(QRectF(r.left(), r.top() + 20, r.width(), 14), Qt.AlignLeft | Qt.AlignVCenter,
                         fm.elidedText(_t("Sans musique : ni lues, ni comptées"), Qt.ElideRight, int(r.width())))
        rect = self.link_rect(option.rect, row)
        self._link(painter, QRectF(rect), _t("Tout rétablir"),
                   Qt.AlignRight if rect.top() == option.rect.top() + 6 else Qt.AlignLeft)
        painter.restore()

    def _paint_ignored_page(self, painter, option, index, row):
        """Ignored page: greyed thumbnail, its number in the original file, "Put back"."""
        from ..i18n import tr as _t
        c = _c()
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        grey = QColor(110, 118, 130, 130)
        if self.rows:
            r = QRectF(option.rect).adjusted(2, 1, -2, -1)
            box = self.image_rect(option.rect, painter.font())
            self._mini(painter, index, box, grey)
            text = QRectF(box.right() + 9, r.top(), r.right() - box.right() - 15, r.height())
        else:
            r = QRectF(option.rect).adjusted(7, 7, -7, -7)
            self._mini(painter, index, QRectF(r.left(), r.top(), r.width(), r.height() - 20), grey)
            text = QRectF(r.left(), r.bottom() - 18, r.width(), 18)
        self._font(painter, 12)
        painter.setPen(QColor(c["dim"]))
        painter.drawText(text, Qt.AlignLeft | Qt.AlignVCenter, _t(f"p. {row['number']}"))
        self._link(painter, text, put_back_text(), Qt.AlignRight)
        painter.restore()

    def link_rect(self, rect: QRect, row) -> QRect:
        """Where the link of a row can be clicked (nothing: empty rectangle)."""
        if row["kind"] == "ignored":
            if rect.width() < 260:
                return QRect(rect.left() + 6, rect.bottom() - 17, rect.width() - 12, 17)
            return QRect(rect.right() - 126, rect.top() + 6, 120, 22)
        if row["kind"] == "ignored_page":
            half = rect.width() // 2
            if self.rows:
                return QRect(rect.left() + half, rect.top(), rect.width() - half, rect.height())
            return QRect(rect.left() + half - 10, rect.bottom() - 28, rect.width() - half + 10, 28)
        return QRect()

    def weak_badge(self, painter, x: float, y: float):
        """Poor scan, whatever the state of the page: small grey sign."""
        self._badge(painter, QRectF(x, y, 20, 20), "#7a8494", "≈")

    def _prep_badge(self, painter, r):
        """Image prepared in Source mode (✦)."""
        d = 22
        rect = QRectF(r.left() + 6, r.bottom() - d - 34, d, d)
        from ..theme import accent
        self._badge(painter, rect, accent(), "✦")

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


# thumbnail legend, in this order (each mode shows only what is on its pages): [(badge, text)]
LEGEND_ITEMS = [
    ("clean", "Rien à signaler : page lue, rien à vérifier ni à corriger"),
    ("fix", "À corriger : nombre d'erreurs"),
    ("ready", "À lire"),
    ("confirm", "Portées à vérifier : portées ou instruments douteux"),
    ("image", "Image à vérifier : scan de faible qualité"),
    ("reread", "À relire : image, portées ou systèmes modifiés après la lecture"),
    ("nomusic", "Sans musique : ni à lire ni à corriger"),
    ("weak", "Scan de faible qualité"),
    ("prep", "Image préparée (redressée, recadrée, nettoyée…), en mode Source"),
]


def legend_pixmap(delegate, kind: str, size: int = 30, count: int = 12):
    """Badge of a thumbnail, drawn as on the card (legend, summary of the panel)."""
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
    if kind == "prep":
        delegate._badge(p, QRectF(o + 1, o + 1, d - 2, d - 2), accent(), "✦")
    elif kind == "weak":
        delegate.weak_badge(p, o + 2, o + 2)
    else:
        delegate.state_badge(p, o + d + (3 if kind == "fix" else 0), o, kind, count)
    p.end()
    return pm


def show_legend(delegate, anchor, shown=None):
    """Thumbnail legend: drawn badges and their meaning, under the "?" button; shown: kinds to explain (all)."""
    from PySide6.QtWidgets import QGridLayout
    c = _c()
    items = [it for it in LEGEND_ITEMS if shown is None or it[0] in shown]
    fr = QFrame(anchor, Qt.Popup)
    fr.setObjectName("legend")
    fr.setStyleSheet(f"QFrame#legend{{background:{c['bar']};border:1px solid {c['bar_hover_border']};"
                     "border-radius:8px;}"
                     f"QFrame#legend QLabel{{color:{c['bar_fg']};border:0;font-size:13px;}}")
    lay = QVBoxLayout(fr)
    lay.setContentsMargins(14, 10, 16, 12)
    lay.setSpacing(8)
    t = QLabel("Légende des pages")
    t.setStyleSheet("font-weight:700;font-size:15px;")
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
    tip = QLabel("Plusieurs pastilles : tout ce qui reste à faire sur la page, en commençant par celle de droite.\n"
                 "Un clic sur une pastille ouvre la page dans le mode où cela se traite.")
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
        f.setPixelSize(11)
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
    """Drop-down "Read" button: click = default action; arrow = choice (all pages,
    from the selected page…)."""
    from ..theme import accent, accent_hover
    from .icons import flat_icon
    b = QToolButton(parent)
    b.setText("Lire")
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
