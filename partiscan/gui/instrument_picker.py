"""Two-level instrument drop-down list (family → instrument) with search.

InstrumentCombo keeps the interface of a QComboBox (addItem, findText, findData,
currentIndex, currentData, currentIndexChanged…): it replaces an existing QComboBox
without changing anything else. Only the list that opens changes: a search field (name or
abbreviation: "Tpt", "cl sib"…) and a tree of families, in full-score order.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QFrame, QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

FAMILY_ORDER = ["woodwinds", "brass", "percussion", "keyboards", "voices", "strings"]


def _instruments():
    from .. import dictionaries as dic
    return {i["name"]: i for i in dic.load().get("instruments", [])}


def _fold(t: str) -> str:
    from .. import dictionaries as dic
    return dic.fold((t or "").replace("♭", "b").replace("♯", "#"))


class _Popup(QFrame):
    def __init__(self, combo: "InstrumentCombo"):
        super().__init__(combo, Qt.Popup)
        self.combo = combo
        self.setFrameShape(QFrame.StyledPanel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(4)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher (nom ou abréviation)…")
        self.search.setClearButtonEnabled(True)
        lay.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        lay.addWidget(self.tree, 1)
        self.new_b = None
        if combo.creates:
            # instrument that is not in the list: described in a small window, under the name searched
            self.new_b = QPushButton()
            self.new_b.setCursor(Qt.PointingHandCursor)
            self.new_b.clicked.connect(self._create)
            lay.addWidget(self.new_b)
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        self.tree.itemActivated.connect(self._choose)
        self.tree.itemClicked.connect(self._choose)
        self._build()

    def _build(self):
        ins = _instruments()
        fams: dict[str, QTreeWidgetItem] = {}
        self.items = []
        group = None
        for idx in range(self.combo.count()):
            name = self.combo.instrument_name(idx)
            entry = ins.get(name) if name else None
            text = self.combo.itemText(idx)
            if self.combo.is_title(idx):
                group = self._title(text) if self.combo.itemData(idx + 1) is not None and idx else None
                continue
            it = QTreeWidgetItem([text])
            it.setData(0, Qt.UserRole, idx)
            keys = [text, name or ""] + (list(entry.get("aliases", [])) if entry else [])
            if entry:
                keys.append(entry.get("key", ""))
                keys += list((entry.get("variants") or {}).keys())
            it.setData(0, Qt.UserRole + 1, " | ".join(_fold(k) for k in keys if k))
            it.setData(0, Qt.UserRole + 2, _fold(f"{text} {name or ''}"))
            if group is not None and isinstance(self.combo.itemData(idx), str):
                group.addChild(it)
            elif entry is None:
                self.tree.addTopLevelItem(it)  # "(autre)", "(inchangé)"…
            else:
                fam = entry.get("family") or "Autres"
                if fam not in fams:
                    from ..i18n_instruments import ui_family
                    fi = QTreeWidgetItem([ui_family(fam)])
                    fi.setFlags(Qt.ItemIsEnabled)
                    f = fi.font(0)
                    f.setBold(True)
                    fi.setFont(0, f)
                    fams[fam] = fi
                fams[fam].addChild(it)
            self.items.append(it)
        order = {f: k for k, f in enumerate(FAMILY_ORDER)}
        for fam in sorted(fams, key=lambda f: (order.get(f, 99), f)):
            self.tree.addTopLevelItem(fams[fam])
        for k in reversed(range(self.tree.topLevelItemCount())):
            top = self.tree.topLevelItem(k)
            if top.data(0, Qt.UserRole + 3):
                if top.childCount():
                    top.setExpanded(True)
                else:
                    self.tree.takeTopLevelItem(k)
        self._new_text()
        cur = self.combo.currentIndex()
        for it in self.items:
            if it.data(0, Qt.UserRole) == cur:
                p = it.parent()
                if p is not None:
                    p.setExpanded(True)
                self.tree.setCurrentItem(it)
                self.tree.scrollToItem(it)

    def _title(self, text: str):
        """Group shown first, open: what the list offers before the families."""
        it = QTreeWidgetItem([text])
        it.setFlags(Qt.ItemIsEnabled)
        it.setData(0, Qt.UserRole + 3, True)
        f = it.font(0)
        f.setBold(True)
        it.setFont(0, f)
        self.tree.addTopLevelItem(it)
        return it

    def _new_text(self):
        if self.new_b is not None:
            from ..i18n import tr
            q = self.search.text().strip()
            self.new_b.setText("+  " + (tr("Créer « # »…").replace("#", q, 1) if q else tr("Créer un instrument…")))

    def _create(self):
        q = self.search.text().strip()
        self.close()
        self.combo.create_asked.emit(q)

    @staticmethod
    def _score(it, words) -> int:
        """Relevance: start of a word of the name (3) > start of a word of an abbreviation or of a
        key (2) > elsewhere (1); 0 if a searched word is missing."""
        import re
        keys = it.data(0, Qt.UserRole + 1) or ""
        name = it.data(0, Qt.UserRole + 2) or ""
        tok_name = re.split(r"[\s.()|/-]+", name)
        tok_all = re.split(r"[\s.()|/-]+", keys)
        total = 0
        for w in words:
            if w in tok_name:
                total += 4
            elif any(t.startswith(w) for t in tok_name):
                total += 3
            elif any(t.startswith(w) for t in tok_all):
                total += 2
            elif w in keys:
                total += 1
            else:
                return 0
        if " ".join(words) in (name.split("  (")[0].strip(), (it.text(0) and _fold(it.text(0)).strip())):
            total += 5  # exact name ("cor": the horn before the English horn)
        return total

    def _filter(self, text):
        q = _fold(text).strip()
        words = [w for w in q.replace(".", " ").split() if w]
        first, best = None, 0
        for k in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(k)
            if top.childCount() == 0:
                sc = self._score(top, words) if words else 1
                top.setHidden(sc == 0)
                if words and sc > best:
                    first, best = top, sc
                continue
            any_ok = False
            for j in range(top.childCount()):
                ch = top.child(j)
                sc = self._score(ch, words) if words else 1
                ch.setHidden(sc == 0)
                if sc:
                    any_ok = True
                    if words and sc > best:
                        first, best = ch, sc
            top.setHidden(not any_ok)
            top.setExpanded(any_ok and (bool(words) or bool(top.data(0, Qt.UserRole + 3))))
        if words or first is not None:
            self.tree.setCurrentItem(first)   # (nothing found: Enter does not choose the former one)
        self._new_text()

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.search and ev.type() == QEvent.KeyPress:
            if ev.key() in (Qt.Key_Down, Qt.Key_Up, Qt.Key_PageDown, Qt.Key_PageUp):
                self.tree.setFocus()
                self.tree.keyPressEvent(ev)
                return True
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
                it = self.tree.currentItem()
                if it is not None:
                    self._choose(it)
                elif self.new_b is not None and self.search.text().strip():
                    self._create()
                return True
        return super().eventFilter(obj, ev)

    def _choose(self, it, _col=0):
        idx = it.data(0, Qt.UserRole)
        if idx is None:  # family: open / close
            it.setExpanded(not it.isExpanded())
            return
        self.combo.setCurrentIndex(int(idx))
        self.close()
        self.combo.picked.emit(int(idx))


class InstrumentCombo(QComboBox):
    """Instrument QComboBox; the open list is a family → instrument tree."""

    picked = Signal(int)          # entry chosen in the open list, even if it was already the current one
    create_asked = Signal(str)    # "Create an instrument…" (creates): text searched
    creates = False

    def is_title(self, idx: int) -> bool:
        """Entry idx is the title of the entries that follow."""
        return False

    def instrument_name(self, idx: int) -> str:
        """Dictionary name for entry idx (data: name, or instrument dict; otherwise the text,
        stripped of a family in parentheses)."""
        d = self.itemData(idx)
        if isinstance(d, dict):
            return d.get("name", "")
        if isinstance(d, str):
            return d
        t = self.itemText(idx)
        return t.split("  (")[0].strip()

    def showPopup(self):  # noqa: N802
        self._popup = _Popup(self)
        w = max(self.width(), 300)
        self._popup.resize(w, 380)
        at = self.mapToGlobal(self.rect().bottomLeft())
        screen = self.screen().availableGeometry()
        if at.y() + 380 > screen.bottom():       # no room below: above, or as low as it fits
            up = self.mapToGlobal(self.rect().topLeft()).y() - 380
            at.setY(up if up >= screen.top() else max(screen.top(), screen.bottom() - 380))
        at.setX(max(screen.left(), min(at.x(), screen.right() - w)))
        self._popup.move(at)
        self._popup.show()
        self._popup.search.setFocus()

    def hidePopup(self):  # noqa: N802
        p = getattr(self, "_popup", None)
        if p is not None:
            p.close()
        super().hidePopup()
