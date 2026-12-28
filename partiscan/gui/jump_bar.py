"""Jump bar (J key, as in Dorico): a search field that opens above the score, in
Corrections mode.

- Type part of the name of a command (menus, editor commands): Enter runs it.
- Type a number ("25", "m 25"): go to measure 25; "p 3": to page 3.
- Type the name of a part: show it alone (or go back to the full score), or go to that
  part at the current measure.
The last commands used are suggested when the field is empty.
"""
from __future__ import annotations

import json
import re
import unicodedata

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QPainter
from PySide6.QtWidgets import (QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate,
                               QVBoxLayout)

ROLE = Qt.UserRole + 1    # (label, path, shortcut, category)
MAX_ROWS = 12


def _tr(s: str) -> str:
    from ..i18n import tr
    return tr(s)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower().replace("&", "")


def _readable(sc: str) -> str:
    try:
        from .shortcuts_help import display_key
        return display_key(sc)
    except Exception:  # noqa: BLE001
        return sc


class _Delegate(QStyledItemDelegate):
    """Row: category (badge), label, menu path in grey, shortcut on the right."""

    def __init__(self, colors, accent, parent=None):
        super().__init__(parent)
        self.c, self.acc = colors, accent

    def sizeHint(self, opt, idx):  # noqa: N802
        return QSize(opt.rect.width(), 40)

    def paint(self, p, opt, idx):
        data = idx.data(ROLE)
        if not data:
            return super().paint(p, opt, idx)
        label, path, sc, cat = data
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        r = opt.rect.adjusted(4, 2, -4, -2)
        sel = bool(opt.state & QStyle.State_Selected)
        if sel:
            col = QColor(self.acc)
            col.setAlpha(60)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(r, 6, 6)
        # category
        cats = {"cmd": ("⌘", "#4f8cff"), "nav": ("→", "#1a9f6a"), "part": ("♪", "#9b59d6"),
                "recent": ("↺", "#d9730d")}
        sym, cc = cats.get(cat, ("•", "#888888"))
        badge = QRect(r.left() + 6, r.center().y() - 11, 22, 22)
        bc = QColor(cc)
        bc.setAlpha(45)
        p.setBrush(bc)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(badge, 6, 6)
        p.setPen(QColor(cc))
        f = QFont(opt.font)
        f.setBold(True)
        p.setFont(f)
        p.drawText(badge, Qt.AlignCenter, sym)
        # raccourci
        x_right = r.right() - 8
        if sc:
            f2 = QFont(opt.font)
            f2.setPointSizeF(max(7.0, opt.font.pointSizeF() - 1))
            f2.setBold(True)
            p.setFont(f2)
            fm = p.fontMetrics()
            for part in reversed(sc.split(" puis ")):
                w = fm.horizontalAdvance(part) + 14
                chip = QRect(x_right - w, r.center().y() - 10, w, 20)
                p.setPen(QColor(self.c["border"]))
                p.setBrush(QColor(self.c["alt"]))
                p.drawRoundedRect(chip, 4, 4)
                p.setPen(QColor(self.c["text"]))
                p.drawText(chip, Qt.AlignCenter, part)
                x_right = chip.left() - 4
        # label and path
        p.setFont(opt.font)
        fm = p.fontMetrics()
        x0 = badge.right() + 10
        avail = x_right - x0 - 8
        lab = fm.elidedText(label, Qt.ElideRight, avail)
        p.setPen(QColor(self.c["text"]))
        p.drawText(QRect(x0, r.top(), avail, r.height()), Qt.AlignVCenter | Qt.AlignLeft, lab)
        lw = fm.horizontalAdvance(lab)
        if path and lw + 30 < avail:
            p.setPen(QColor(self.c["dim"]))
            pth = fm.elidedText("  " + path, Qt.ElideLeft, avail - lw)
            p.drawText(QRect(x0 + lw, r.top(), avail - lw, r.height()), Qt.AlignVCenter | Qt.AlignLeft, pth)
        p.restore()


class JumpBar(QFrame):
    def __init__(self, win):
        super().__init__(win, Qt.Popup | Qt.FramelessWindowHint)
        from .. import theme
        self.win = win
        c = theme.colors()
        acc = theme.accent()
        self.setObjectName("jumpbar")
        self.setStyleSheet(f"QFrame#jumpbar{{background:{c['base']};border:1px solid {c['border']};"
                           "border-radius:10px;}"
                           f"QLineEdit{{border:2px solid {acc};border-radius:7px;padding:7px 10px;font-size:15px;"
                           f"background:{c['base']};color:{c['text']};}}"
                           "QListWidget{border:0;background:transparent;outline:0;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 8)
        lay.setSpacing(6)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(_tr("Commande, ou aller à : 25 (mesure), p 3 (page), nom d'une partie…"))
        self.edit.textChanged.connect(self._refresh)
        self.edit.installEventFilter(self)
        lay.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setItemDelegate(_Delegate(c, acc, self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.itemClicked.connect(lambda it: self._run(it))
        lay.addWidget(self.list)
        self.hint = QLabel(_tr("↑ ↓ choisir · Entrée exécuter · Échap fermer"))
        self.hint.setStyleSheet(f"color:{c['dim']};font-size:11px;")
        lay.addWidget(self.hint)
        self._entries = []

    # ------------------------------------------------------------ ouverture
    def popup(self, anchor=None):
        """anchor: field of the Corrections bar; the list opens just below it."""
        w = self.win
        area = getattr(w, "score_view", None) or w.centralWidget() or w
        width = min(640, max(420, area.width() - 80))
        tl = area.mapToGlobal(QPoint((area.width() - width) // 2, 14))
        if anchor is not None and anchor.isVisible():
            width = max(anchor.width(), 520)
            # field at the right end of the bar: the list is aligned on its right edge
            tl = anchor.mapToGlobal(QPoint(anchor.width() - width, 0))
        self.setFixedWidth(width)
        self._entries = self._commands()
        self.edit.clear()
        self._refresh()
        self.move(tl)
        self.show()
        self.raise_()
        self.activateWindow()
        self.edit.setFocus()

    # ------------------------------------------------------------ sources
    def _commands(self):
        """[(label, path, shortcut, category, action)]: menus and editor commands."""
        out, seen = [], set()
        w = self.win

        def walk(menu, path):
            for a in menu.actions():
                if a.isSeparator() or not a.isVisible():
                    continue
                if a.menu() is not None:
                    walk(a.menu(), path + [a.text().replace("&", "")])
                    continue
                text = a.text().replace("&", "")
                if not text or not a.isEnabled():
                    continue
                shown = ""
                if "\t" in text:
                    text, shown = text.split("\t", 1)
                sc = a.shortcut().toString(QKeySequence.NativeText) if not a.shortcut().isEmpty() else shown
                key = _fold(text.rstrip("…"))
                if key in seen:
                    continue
                seen.add(key)
                out.append((text, " ▸ ".join(path), sc, "cmd", a.trigger))
        try:
            for top in w.menuBar().actions():
                if top.menu() is not None:
                    walk(top.menu(), [top.text().replace("&", "")])
        except Exception:  # noqa: BLE001
            pass
        try:   # commands without a menu entry (previous page, playback…), then the texts and tempos
            for a in w.actions():
                text = a.text().replace("&", "").split("\t")[0]
                key = _fold(_tr(text).rstrip("…"))
                if text and a.menu() is None and a.isEnabled() and not a.property("km") and key not in seen:
                    seen.add(key)
                    out.append((_tr(text), "", a.shortcut().toString(QKeySequence.NativeText), "cmd", a.trigger))
            for kind, term, fn in w.text_entries(list(w.TEXT_KINDS)):
                if _fold(term) not in seen:
                    seen.add(_fold(term))
                    out.append((term, _tr("Ajouter un texte") + " ▸ " + _tr(w.TEXT_KINDS[kind][1]), "", "cmd", fn))
        except Exception:  # noqa: BLE001
            pass
        try:
            from ..keymap import ACTIONS
            km = w.keymap
            for act, label in ACTIONS:
                if act == "jump_bar":
                    continue
                lab = _tr(label)
                if _fold(lab.rstrip("…")) in seen:
                    continue
                seen.add(_fold(lab))
                out.append((lab, _tr("Éditeur"), _readable(km.shortcut(act) or ""), "cmd",
                            lambda act=act: w._key_action(act)))
        except Exception:  # noqa: BLE001
            pass
        return out

    def _parts(self):
        """[(name, view data)]: full score and parts of the "Show" choice."""
        out = []
        pane = getattr(self.win, "edition_pane", None)
        combo = getattr(pane, "view_combo", None) if pane is not None else None
        if combo is not None:
            for i in range(combo.count()):
                out.append((combo.itemText(i), combo.itemData(i)))
        return out

    def _navigation(self, q: str):
        """Navigation suggestions based on the typed text."""
        out = []
        w = self.win
        sc = w.project.score
        qs = q.strip().lower()
        m = re.fullmatch(r"(?:m|mes|mesure|bar|b|takt|t|compás|c)?\.?\s*(\d+[a-z]?)", qs)
        if m and sc.parts:
            num = m.group(1)
            loc = w.editor.current() if hasattr(w, "editor") else None
            pi = loc[0] if loc else 0
            part = sc.parts[pi] if pi < len(sc.parts) else sc.parts[0]
            mi = next((k for k, ms in enumerate(part.measures) if ms.number == num), None)
            if mi is not None:
                out.append((_tr("Aller à la mesure") + f" {num}", part.full_name(), "", "nav",
                            lambda pi=pi, mi=mi: w._select_measure(pi, mi)))
        m = re.fullmatch(r"(?:p|page|pg|s|seite|pág|pag)\.?\s*(\d+)", qs)
        if m:
            n = int(m.group(1))
            pages = sorted(w.project.pages, key=lambda pg: pg.index)
            if 1 <= n <= len(pages):
                out.append((_tr("Aller à la page") + f" {n}", "", "", "nav",
                            lambda pg=pages[n - 1]: w.show_page(pg)))
        if len(qs) >= 2:
            fq = _fold(qs)
            loc = w.editor.current() if hasattr(w, "editor") else None
            mi_cur = loc[1] if loc else 0
            for name, data in self._parts():
                if fq in _fold(name):
                    out.append((_tr("Afficher") + f" : {name}", _tr("Vue"), "", "part",
                                lambda data=data: w.set_view(data)))
            for pi, part in enumerate(sc.parts):
                if fq in _fold(part.full_name()) and part.measures:
                    mi = min(mi_cur, len(part.measures) - 1)
                    out.append((_tr("Aller à") + f" {part.full_name()} — " + _tr("mesure") +
                                f" {part.measures[mi].number}", _tr("Partie"), "", "part",
                                lambda pi=pi, mi=mi: w._select_measure(pi, mi)))
        return out

    # ------------------------------------------------------------ recherche
    def _recent(self):
        try:
            return list(json.loads(str(self.win.settings.value("jump_recent", "[]") or "[]")))
        except Exception:  # noqa: BLE001
            return []

    def _remember(self, label):
        r = [x for x in self._recent() if x != label]
        r.insert(0, label)
        try:
            self.win.settings.setValue("jump_recent", json.dumps(r[:8], ensure_ascii=False))
        except Exception:  # noqa: BLE001
            pass

    def _refresh(self, _t=None):
        q = self.edit.text().strip()
        self.list.clear()
        rows = []
        if not q:
            by = {e[0]: e for e in self._entries}
            for lab in self._recent():
                if lab in by:
                    e = by[lab]
                    rows.append((e[0], e[1], e[2], "recent", e[4]))
        else:
            rows = self._navigation(q)
            words = [_fold(x) for x in q.split()]
            scored = []
            for e in self._entries:
                lab, path = _fold(e[0]), _fold(e[1])
                if not all(wd in lab or wd in path for wd in words):
                    continue
                s = 0
                if lab.startswith(words[0]):
                    s -= 30
                if all(wd in lab for wd in words):
                    s -= 15
                if any(re.search(r"\b" + re.escape(wd), lab) for wd in words):
                    s -= 8
                s += len(lab) / 40
                scored.append((s, e))
            rows += [e for _s, e in sorted(scored, key=lambda t: t[0])]
        for e in rows[:60]:
            it = QListWidgetItem()
            it.setData(ROLE, e[:4])
            it.setData(Qt.UserRole, e[4])
            it.setToolTip(e[0] + (f" — {e[1]}" if e[1] else ""))
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)
        n = min(MAX_ROWS, max(1, self.list.count()))
        self.list.setFixedHeight(n * 40 + 4 if self.list.count() else 0)
        self.list.setVisible(self.list.count() > 0)
        self.adjustSize()

    def _run(self, it=None):
        it = it or self.list.currentItem()
        if it is None:
            return
        fn = it.data(Qt.UserRole)
        label = it.data(ROLE)[0]
        cat = it.data(ROLE)[3]
        self.hide()
        if cat in ("cmd", "recent"):
            self._remember(label)
        try:
            if callable(fn):
                fn()
        except Exception as ex:  # noqa: BLE001
            self.win.statusBar().showMessage(f"{label} : {ex}", 5000)

    def eventFilter(self, obj, ev):  # noqa: N802
        if obj is self.edit and ev.type() == QEvent.KeyPress:
            k = ev.key()
            if k in (Qt.Key_Down, Qt.Key_Up, Qt.Key_PageDown, Qt.Key_PageUp):
                n = self.list.count()
                if n:
                    step = {Qt.Key_Down: 1, Qt.Key_Up: -1, Qt.Key_PageDown: MAX_ROWS, Qt.Key_PageUp: -MAX_ROWS}[k]
                    self.list.setCurrentRow(max(0, min(n - 1, self.list.currentRow() + step)))
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self._run()
                return True
            if k == Qt.Key_Escape:
                self.hide()
                return True
        return super().eventFilter(obj, ev)
