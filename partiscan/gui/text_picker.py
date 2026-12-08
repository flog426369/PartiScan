"""Choice of a text or a tempo (right-hand bar): search and tree (category ▸ language ▸
type ▸ term), like the instrument choice. Can be pinned as a floating window to place
several markings in a row."""
from __future__ import annotations

import unicodedata

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QToolButton, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout)


def _fold(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


class TextPicker(QFrame):
    """entries: [(path, term, function)]; path = (category, language, type…)."""

    def __init__(self, parent, title: str, entries, extra_buttons=()):
        super().__init__(parent, Qt.Popup)
        from ..theme import colors
        c = colors()
        self.title = title
        self.pinned = False
        self.name = ""
        self.closed_at = 0.0
        self.setObjectName("textpicker")
        self.setStyleSheet(
            f"QFrame#textpicker{{background:{c['bar']};border:1px solid {c['bar_hover_border']};border-radius:6px;}}"
            f"QLabel{{color:{c['bar_fg']};font-weight:600;}}"
            f"QTreeWidget{{background:{c['bar']};color:{c['bar_fg']};border:1px solid {c['bar_hover_border']};}}"
            f"QTreeWidget::item:selected{{background:#1e88e5;color:white;}}"
            f"QToolButton,QPushButton{{color:{c['bar_fg']};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 8)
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
        self.search.setPlaceholderText("Rechercher (allegro, pizz., cresc.…)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._enter)
        lay.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.itemActivated.connect(self._choose)
        self.tree.itemDoubleClicked.connect(self._choose)
        self.on_right = None  # right-click on a term: function(term) (keyboard shortcut)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._right_click)
        lay.addWidget(self.tree, 1)
        nodes = {}
        for path, term, fn in entries:
            parent_item = None
            for k in range(len(path)):
                key = tuple(path[:k + 1])
                if key not in nodes:
                    it = QTreeWidgetItem([path[k]])
                    f = it.font(0)
                    f.setBold(k == 0)
                    it.setFont(0, f)
                    it.setFlags(Qt.ItemIsEnabled)
                    (parent_item.addChild(it) if parent_item is not None else self.tree.addTopLevelItem(it))
                    nodes[key] = it
                parent_item = nodes[key]
            leaf = QTreeWidgetItem([term])
            leaf.setData(0, Qt.UserRole, fn)
            (parent_item.addChild(leaf) if parent_item is not None else self.tree.addTopLevelItem(leaf))
        for k in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(k).setExpanded(True)
        for text, fn in extra_buttons:
            b = QPushButton(text)
            b.setFlat(True)
            b.clicked.connect(lambda _=False, fn=fn: (None if self.pinned else self.close(), fn()))
            lay.addWidget(b)
        self.resize(340, 460)

    def _leaves(self, item=None):
        items = [self.tree.topLevelItem(k) for k in range(self.tree.topLevelItemCount())] if item is None else \
            [item.child(k) for k in range(item.childCount())]
        for it in items:
            if it.data(0, Qt.UserRole) is not None:
                yield it
            yield from self._leaves(it)

    def _filter(self, text):
        words = _fold(text).split()

        def walk(it) -> bool:
            if it.data(0, Qt.UserRole) is not None:
                ok = all(w in _fold(it.text(0)) for w in words)
                it.setHidden(not ok)
                return ok
            any_ = False
            for k in range(it.childCount()):
                any_ = walk(it.child(k)) or any_
            it.setHidden(not any_)
            if words and any_:
                it.setExpanded(True)
            return any_
        for k in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(k))
        if words:
            first = next((it for it in self._leaves() if not it.isHidden()), None)
            if first is not None:
                self.tree.setCurrentItem(first)

    def _enter(self):
        it = self.tree.currentItem()
        if it is None or it.isHidden():
            it = next((x for x in self._leaves() if not x.isHidden()), None)
        if it is not None:
            self._choose(it)

    def _choose(self, it, _col=0):
        fn = it.data(0, Qt.UserRole)
        if fn is None:
            it.setExpanded(not it.isExpanded())
            return
        if not self.pinned:
            self.close()
        fn()

    def _right_click(self, pos):
        it = self.tree.itemAt(pos)
        if it is None or it.data(0, Qt.UserRole) is None or self.on_right is None:
            return
        if not self.pinned:
            self.close()
        self.on_right(it.text(0))

    def _pin(self, on):
        pos = self.pos()
        self.pinned = bool(on)
        self.hide()
        self.setWindowFlags((Qt.Tool | Qt.WindowTitleHint | Qt.WindowCloseButtonHint) if on else Qt.Popup)
        self.setWindowTitle(self.title)
        self.move(pos)
        self.show()

    def hideEvent(self, ev):  # noqa: N802
        import time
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
