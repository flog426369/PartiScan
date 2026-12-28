"""Two instruments that are one and the same, merged: which one stays, and the pages where each one plays."""
from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QRadioButton, QScrollArea,
                               QVBoxLayout, QWidget)

ROW_H, CELL = 42, 28


def same_instrument(a: tuple, b: tuple) -> bool:
    """(instrument of the dictionary, name) of two instruments of the list: the same one, whatever their numbers."""
    import re

    def root(name):
        return re.sub(r"[\s\d.,]+$", "", name or "").casefold()
    return a[0] == b[0] if a[0] and b[0] else bool(root(a[1])) and root(a[1]) == root(b[1])


def merge_label(which: str, name: str, both: list) -> str:
    """Entry of the menu: neighbour of the instrument in the list, and why it is greyed."""
    from ..i18n import tr
    text = tr("Fusionner avec l'instrument précédent" if which == "previous" else "Fusionner avec l'instrument suivant")
    if not both:
        return f"{text} : {name}…"
    pages = ", ".join(str(p + 1) for p in both[:6]) + ("…" if len(both) > 6 else "")
    return f"{text} : {name} ({tr('ensemble page')} {pages})"


def row_menu(parent, gpos, row: int, kinds: list, pages_of, edit, merge, remove) -> None:
    """Menu of an instrument in the overview. kinds: (instrument, name, name shown) of each row; pages_of(row):
    pages where it plays. Merging is offered with the previous and the next instrument, if they are the same."""
    from PySide6.QtWidgets import QMenu
    m = QMenu(parent)
    m.addSection(kinds[row][2])
    m.addAction("Modifier l'instrument…", lambda: edit(row))
    near = [(w, r) for w, r in (("previous", row - 1), ("next", row + 1))
            if 0 <= r < len(kinds) and same_instrument(kinds[row], kinds[r])]
    if near:
        m.addSeparator()
        mine = pages_of(row)
        for which, r in near:
            both = [p for p in pages_of(r) if p in mine]
            a = m.addAction(merge_label(which, kinds[r][2], both), lambda r_=r: merge(row, r_))
            a.setEnabled(not both)
    m.addSeparator()
    m.addAction("Supprimer l'instrument…", lambda: remove(row))
    m.exec(gpos)


class _Pages(QWidget):
    """One square per page, one row per instrument: filled where it plays."""

    def __init__(self, items, n_pages: int):
        super().__init__()
        self.items, self.n = items, n_pages
        self.setFixedSize(QSize(n_pages * CELL, len(items) * ROW_H))

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(self.font())
        f.setPixelSize(12)
        for row, (_name, color, pages) in enumerate(self.items):
            on = set(pages)
            for k in range(self.n):
                r = QRect(k * CELL, row * ROW_H + (ROW_H - 24) // 2, CELL - 3, 24)
                f.setBold(k in on)
                p.setFont(f)
                if k in on:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(color))
                    p.drawRoundedRect(r, 4, 4)
                    p.setPen(QColor("#ffffff"))
                else:
                    p.setBrush(Qt.NoBrush)
                    p.setPen(QPen(QColor(128, 128, 128, 130), 1, Qt.DashLine))
                    p.drawRoundedRect(r.adjusted(0, 0, -1, -1), 4, 4)
                    p.setPen(QColor(128, 128, 128))
                p.drawText(r, Qt.AlignCenter, str(k + 1))


class MergeDialog(QDialog):
    """items: the two instruments (name, colour, pages where they play). kept(): the one that stays (0 or 1)."""

    def __init__(self, parent, items, n_pages: int):
        super().__init__(parent)
        self.setWindowTitle("Fusionner deux instruments")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 16)
        lay.setSpacing(12)
        title = QLabel("Fusionner en un seul instrument")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        lay.addWidget(title)
        note = QLabel("Choisissez celui qui reste : il garde son nom, son ton et ses réglages, et reçoit les "
                      "portées de l'autre.")
        note.setWordWrap(True)
        lay.addWidget(note)
        body = QHBoxLayout()
        body.setSpacing(16)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.group = QButtonGroup(self)
        for k, (name, _color, _pages) in enumerate(items):
            b = QRadioButton(name)
            b.setStyleSheet("font-weight:600;")
            b.setFixedHeight(ROW_H)
            self.group.addButton(b, k)
            names.addWidget(b)
        names.addStretch(1)
        self.group.button(0 if len(items[0][2]) >= len(items[1][2]) else 1).setChecked(True)
        body.addLayout(names)
        self.area = QScrollArea()
        self.area.setWidget(_Pages(items, n_pages))
        self.area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setFrameShape(QScrollArea.NoFrame)
        self.area.setFixedHeight(len(items) * ROW_H + self.area.horizontalScrollBar().sizeHint().height() + 2)
        body.addWidget(self.area, 1)
        lay.addLayout(body)
        ok = QLabel("Aucune page en commun : aucune mesure n'est perdue.")
        ok.setStyleSheet("color:#2e9d55;font-weight:600;")
        lay.addWidget(ok)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Fusionner")
        bb.button(QDialogButtonBox.Cancel).setText("Annuler")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(min(860, max(520, 260 + n_pages * CELL)), self.sizeHint().height())

    def kept(self) -> int:
        return self.group.checkedId()
