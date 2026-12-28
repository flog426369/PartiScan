"""Choice of a text or a tempo (right-hand bar, Notation menu, right-click): one search field and one list.

With an empty field, the last texts used, then all the terms of the dictionaries, by category. The typed text
is searched without its accents or capitals, terms that begin with it first; it can also be written as it is.
Can be pinned as a floating window to place several markings in a row."""
from __future__ import annotations

import time
import unicodedata

from PySide6.QtCore import QEvent, QPoint, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolButton, QVBoxLayout)

FN = Qt.UserRole          # function that adds the term
CAT = Qt.UserRole + 1     # category shown on the right
HEAD = Qt.UserRole + 2    # section title


def _fold(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def search(entries, text: str) -> list:
    """Entries (category, term, function) that contain every typed word: the terms that begin with the text
    first, then those with a word that begins with it, then the others; order of the dictionary otherwise."""
    q = _fold(text).strip()
    words = q.split()
    if not words:
        return list(entries)

    def rank(term):
        t = _fold(term)
        return 0 if t.startswith(q) else 1 if any(w.startswith(q) for w in t.split()) else 2
    return sorted((e for e in entries if all(w in _fold(e[1]) for w in words)), key=lambda e: rank(e[1]))


class _Row(QStyledItemDelegate):
    """Term on the left, its category in grey on the right."""

    def sizeHint(self, opt, idx):  # noqa: N802
        return QSize(120, 28 if idx.data(HEAD) else 32)

    def paint(self, p: QPainter, opt, idx):
        o = QStyleOptionViewItem(opt)
        self.initStyleOption(o, idx)
        r = opt.rect.adjusted(8, 0, -8, 0)
        fg = o.palette.color(QPalette.Text)
        dim = QColor(fg)
        dim.setAlpha(175)
        p.save()
        f = o.font
        cat = idx.data(CAT) or ""
        if idx.data(HEAD):
            f.setBold(True)
            f.setPointSizeF(max(7.5, f.pointSizeF() * 0.9))
            p.setFont(f)
            p.setPen(dim)
            p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, o.text)
            p.restore()
            return
        if opt.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            on = bool(opt.state & QStyle.State_Selected)
            c = QColor("#1e88e5")
            c.setAlpha(255 if on else 60)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(opt.rect.adjusted(2, 1, -2, -1), 5, 5)
            if on:
                fg = dim = QColor("white")
        w = p.fontMetrics().horizontalAdvance(cat) if cat else 0
        p.setFont(o.font)
        p.setPen(dim)
        p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, cat)
        p.setPen(fg)
        r.setRight(r.right() - (w + 12 if w else 0))
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(o.text, Qt.ElideRight, r.width()))
        p.restore()


class TextPicker(QFrame):
    """entries: [(category, term, function)]; recent: the same, last used first; free: function(text) for a
    text that is not in the list; extra_buttons: [(text, function)]."""

    def __init__(self, parent, title: str, entries, recent=(), free=None, extra_buttons=()):
        super().__init__(parent, Qt.Popup)
        from ..theme import colors
        c = colors()
        self.title = title
        self.entries = list(entries)
        self.recent = list(recent)
        self.free = free
        self.pinned = False
        self.name = ""
        self.closed_at = 0.0
        self.on_right = None  # right-click on a term: function(term) (keyboard shortcut)
        self.setObjectName("textpicker")
        self.setStyleSheet(
            f"QFrame#textpicker{{background:{c['bar']};border:1px solid {c['bar_hover_border']};border-radius:6px;}}"
            f"QLabel{{color:{c['bar_fg']};font-weight:600;}}"
            f"QListWidget{{background:{c['bar']};color:{c['bar_fg']};border:0;outline:0;}}"
            f"QToolButton,QPushButton{{color:{c['bar_fg']};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        head = QHBoxLayout()
        head.addWidget(QLabel(title), 1)
        self.pin = QToolButton()
        self.pin.setText("📌")
        self.pin.setCheckable(True)
        self.pin.setAutoRaise(True)
        self.pin.setToolTip("Garder ouvert (fenêtre flottante)")
        self.pin.clicked.connect(self._pin)
        head.addWidget(self.pin)
        lay.addLayout(head)
        self.search = QLineEdit()
        self.search.setMinimumHeight(32)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._enter)
        self.search.installEventFilter(self)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setItemDelegate(_Row(self.list))
        self.list.itemActivated.connect(self._choose)
        self.list.itemClicked.connect(self._choose)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._right_click)
        lay.addWidget(self.list, 1)
        for text, fn in extra_buttons:
            b = QPushButton(text)
            b.setFlat(True)
            b.clicked.connect(lambda _=False, fn=fn: (None if self.pinned else self.close(), fn()))
            lay.addWidget(b)
        self.resize(370, 440)
        self._filter("")

    # ------------------------------------------------------------ list
    def _head(self, text):
        it = QListWidgetItem(text)
        it.setData(HEAD, True)
        it.setFlags(Qt.NoItemFlags)
        self.list.addItem(it)

    def _add(self, cat, term, fn):
        it = QListWidgetItem(term)
        it.setData(CAT, cat)
        it.setData(FN, fn)
        self.list.addItem(it)

    def _filter(self, text):
        from ..i18n import tr
        self.list.clear()
        typed = (text or "").strip()
        if not typed:
            if self.recent:
                self._head(tr("Derniers utilisés"))
                for e in self.recent:
                    self._add(*e)
            last = None
            for cat, term, fn in self.entries:
                if cat != last:
                    self._head(cat)
                    last = cat
                self._add("", term, fn)
        else:
            found = search(self.entries, typed)
            for e in found:
                self._add(*e)
            if self.free is not None and not any(e[1] == typed for e in found):
                self._add("", tr("Écrire « # » tel quel").replace("#", typed), lambda t=typed: self.free(t))
        first = next(self._leaves(), None)
        if first is not None:
            self.list.setCurrentItem(first)
        self.list.scrollToTop()

    def _leaves(self):
        """Rows that can be chosen."""
        for k in range(self.list.count()):
            if self.list.item(k).data(FN) is not None:
                yield self.list.item(k)

    def _step(self, d: int):
        rows = [self.list.row(it) for it in self._leaves()]
        if not rows:
            return
        cur = self.list.currentRow()
        k = rows.index(cur) + d if cur in rows else 0
        self.list.setCurrentRow(rows[max(0, min(k, len(rows) - 1))])

    def eventFilter(self, obj, ev):  # noqa: N802
        if ev.type() == QEvent.KeyPress and ev.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_PageUp, Qt.Key_PageDown):
            self._step({Qt.Key_Up: -1, Qt.Key_Down: 1, Qt.Key_PageUp: -8, Qt.Key_PageDown: 8}[ev.key()])
            return True
        return super().eventFilter(obj, ev)

    def _enter(self):
        it = self.list.currentItem() or next(self._leaves(), None)
        if it is not None:
            self._choose(it)

    def _choose(self, it):
        now = time.monotonic()
        key = (it.text(), it.data(CAT))
        last = getattr(self, "_last_choice", None)
        if last is not None and last[0] == key and now - last[1] < 0.6:
            return   # double click: several signals come (the tempo was added twice)
        fn = it.data(FN)
        if fn is None:
            return
        self._last_choice = (key, now)
        if not self.pinned:
            self.close()
        fn()

    def _right_click(self, pos):
        it = self.list.itemAt(pos)
        if it is None or it.data(FN) is None or self.on_right is None or \
                not any(e[1] == it.text() for e in self.entries):
            return
        if not self.pinned:
            self.close()
        self.on_right(it.text())

    # ------------------------------------------------------------ window
    def _pin(self, on):
        pos = self.pos()
        self.pinned = bool(on)
        self.hide()
        self.setWindowFlags((Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint) if on else Qt.Popup)
        self.setWindowTitle(self.title)
        self.move(pos)
        self.show()

    def hideEvent(self, ev):  # noqa: N802
        self.closed_at = time.monotonic()
        super().hideEvent(ev)

    def popup_at(self, p: QPoint):
        scr = self.screen().availableGeometry() if self.screen() else None
        if scr is not None:
            p.setY(max(scr.top(), min(p.y(), scr.bottom() - self.height())))
            p.setX(max(scr.left(), min(p.x(), scr.right() - self.width())))
        self.move(p)
        self.show()
        self.search.setFocus()
