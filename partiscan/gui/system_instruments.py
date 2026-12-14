"""Instruments present on the systems of a full score. For each system, the instruments it
shows are ticked in score order (number of staves of a divided section or of a harp:
slider 1 to 4); the k-th read staff goes to the k-th ticked instrument. A line connects
each numbered staff on the page to its instrument; the instruments sit opposite their
staves and follow the scrolling of the page (the wheel over the list scrolls the page).
Colours by instrument family; absent instruments folded (click to unfold). Hovering the
space between two instruments shows "+": new instrument inserted at that place; the
pencil edits the instrument. "Apply" changes the score at once. Opened by right-clicking
an instrument name."""
from __future__ import annotations

import re

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
                               QPushButton, QSizePolicy, QSlider, QSplitter, QToolButton, QVBoxLayout, QWidget)

from .. import theme
from ..dictionaries import FAMILY_LABELS

CARD_X = 26        # left margin of the instruments: end of the lines coming from the page
CARD_H = 34        # height of an instrument
FOLD_H = 24        # absent instruments folded
MIN_GAP = 6
RED = "#e5484d"
FAMILY_COLORS = {"woodwinds": "#2e9d55", "brass": "#e07a1f", "percussion": "#8e5cd6", "keyboards": "#d6489a",
                 "strings": "#2093fe", "voices": "#14a3a3"}
OTHER = "#7a8594"


def family_color(name: str) -> str:
    """Colour of the instrument's family (harp with the keyboards)."""
    try:
        from .. import dictionaries as dic
        e = dic.entry_of(name) or dic.match_instrument(name)[0]
    except Exception:  # noqa: BLE001
        e = None
    if e is None:
        return OTHER
    if e.get("name") in ("Harp", "Guitar", "Bass Guitar", "Mandolin", "Mandola", "Mallets"):
        return FAMILY_COLORS["keyboards"]
    return FAMILY_COLORS.get(e.get("family", ""), OTHER)


def _drag_press(self, ev):
    """Grabbed instrument: drag to move it in the list (the checkbox alone ticks or unticks)."""
    if ev.button() == Qt.LeftButton:
        self._press = ev.globalPosition().toPoint()
        self._dragging = False
        ev.accept()
        return
    QFrame.mousePressEvent(self, ev)


def _drag_move(self, ev):
    p0 = getattr(self, "_press", None)
    if p0 is None or not (ev.buttons() & Qt.LeftButton):
        return QFrame.mouseMoveEvent(self, ev)
    gp = ev.globalPosition().toPoint()
    if not self._dragging and abs(gp.y() - p0.y()) + abs(gp.x() - p0.x()) >= 6:
        self._dragging = True
        self.setCursor(Qt.ClosedHandCursor)
        self.drag.emit(self, p0, "start")
    if self._dragging:
        self.drag.emit(self, gp, "move")


def _drag_release(self, ev):
    p0, self._press = getattr(self, "_press", None), None
    if p0 is not None and getattr(self, "_dragging", False):
        self._dragging = False
        self.setCursor(Qt.OpenHandCursor)
        self.drag.emit(self, ev.globalPosition().toPoint(), "end")
        return
    QFrame.mouseReleaseEvent(self, ev)


def _drag_setup(card):
    card.setCursor(Qt.OpenHandCursor)
    card.setToolTip("Glisser pour changer l'instrument de place dans la liste ; case à cocher : présent / absent")
    for w in card.findChildren(QWidget):
        if not isinstance(w, QLabel):
            w.setCursor(Qt.ArrowCursor)


def _ic(name: str, color: str | None = None):
    from .icons import flat_icon
    return flat_icon(name, color or theme.colors()["text"])



def _ask_apply(parent, title: str, text: str) -> str:
    """Modified system left: apply? "yes", "no" or "cancel". With « Don't ask again » ticked, the
    changes are then applied without asking (setting "system_apply", restored in the Preferences)."""
    from PySide6.QtCore import QSettings
    st = QSettings("PartiScan", "PartiScan")
    if str(st.value("system_apply", "") or "") == "always":
        return "yes"
    box = QMessageBox(QMessageBox.Question, title, text, QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                      parent)
    box.setDefaultButton(QMessageBox.Yes)
    cb = QCheckBox("Ne plus demander : toujours appliquer")
    box.setCheckBox(cb)
    r = box.exec()
    if r == QMessageBox.Yes:
        if cb.isChecked():
            st.setValue("system_apply", "always")
        return "yes"
    return "no" if r == QMessageBox.No else "cancel"

class _Slider(QSlider):
    """Slider ignores the wheel while it does not have focus (the list scrolls)."""

    def wheelEvent(self, ev):  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(ev)
        else:
            ev.ignore()


class _Card(QFrame):
    """One instrument: ticked or not, number of staves, pencil; drag to move it."""
    changed = Signal()
    hovered = Signal(object)
    edit = Signal(object)
    remove = Signal(object)
    drag = Signal(object, object, str)   # (instrument, position globale, start | move | end)

    def __init__(self, name: str, lu: str, count: int, new: bool, color: str, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setFixedHeight(CARD_H)
        self.setAttribute(Qt.WA_Hover, True)
        self.color = color
        hl = QHBoxLayout(self)
        hl.setContentsMargins(10, 0, 4, 0)
        hl.setSpacing(8)
        self.cb = QCheckBox()
        self.cb.setChecked(count > 0)
        self.cb.setToolTip("Instrument présent sur ce système")
        hl.addWidget(self.cb)
        self.name_l = QLabel()
        self.name_l.setObjectName("name")
        hl.addWidget(self.name_l)
        self.sub_l = QLabel()
        self.sub_l.setObjectName("sub")
        self.sub_l.setMinimumWidth(10)
        self.sub_l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hl.addWidget(self.sub_l, 1)
        self.lu = lu
        self.new = new
        self.count_l = QLabel()
        self.count_l.setObjectName("count")
        self.count_l.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.count_l.setMinimumWidth(62)
        hl.addWidget(self.count_l)
        self.slider = _Slider(Qt.Horizontal)
        self.slider.setRange(1, 4)
        self.slider.setPageStep(1)
        self.slider.setTickInterval(1)
        self.slider.setFixedWidth(72)
        self.slider.setFocusPolicy(Qt.StrongFocus)
        self.slider.setValue(max(1, count))
        self.slider.setToolTip("Nombre de portées de l'instrument sur ce système (pupitre divisé, harpe…)")
        hl.addWidget(self.slider)
        self.edit_b = QToolButton()
        self.edit_b.setObjectName("edit")
        self.edit_b.setIcon(_ic("edit", theme.colors()["dim"]))
        self.edit_b.setIconSize(QSize(16, 16))
        self.edit_b.setFixedSize(28, 28)
        self.edit_b.setToolTip("Modifier l'instrument (nom, transposition)")
        self.edit_b.clicked.connect(lambda: self.edit.emit(self))
        hl.addWidget(self.edit_b)
        self.del_b = QToolButton()
        self.del_b.setObjectName("edit")
        self.del_b.setText("✕")
        self.del_b.setFixedSize(28, 28)
        self.del_b.setToolTip("Supprimer cet instrument (créé par erreur) : ses mesures sont fondues dans un "
                              "autre instrument ou supprimées (annulable)")
        self.del_b.clicked.connect(lambda: self.remove.emit(self))
        self.del_b.hide()
        hl.addWidget(self.del_b)
        self.set_name(name)
        self.cb.toggled.connect(self._toggled)
        self.slider.valueChanged.connect(self._slid)
        self._refresh()
        _drag_setup(self)

    def set_name(self, name: str):
        self.name = name
        lbl = (getattr(getattr(self, "obj", None), "display_label", "") or "").strip()
        shown = f"{lbl} ({name})" if lbl and lbl != name else name   # custom label (opera character…)
        self.name_l.setText(shown + ("  · nouveau" if self.new else ""))
        sub = f"lu : {self.lu}" if self.lu else ("à créer en appliquant" if self.new else "")
        fm = QFontMetrics(self.sub_l.font())
        self.sub_l.setText(fm.elidedText(sub, Qt.ElideRight, max(40, self.sub_l.width())))
        self.sub_l.setToolTip(sub)
        self._sub = sub

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        fm = QFontMetrics(self.sub_l.font())
        self.sub_l.setText(fm.elidedText(getattr(self, "_sub", ""), Qt.ElideRight, max(40, self.sub_l.width())))

    def set_color(self, color: str):
        self.color = color
        self._refresh()

    def count(self) -> int:
        return self.slider.value() if self.cb.isChecked() else 0

    def set_count(self, n: int):
        for w in (self.cb, self.slider):
            w.blockSignals(True)
        self.cb.setChecked(n > 0)
        self.slider.setValue(max(1, n))
        for w in (self.cb, self.slider):
            w.blockSignals(False)
        self._refresh()

    def _toggled(self, _on):
        self._refresh()
        self.changed.emit()

    def _slid(self, _v):
        self._refresh()
        self.changed.emit()

    def _refresh(self, hot: bool = False):
        on = self.cb.isChecked()
        self.slider.setVisible(on)
        v = self.slider.value()
        self.count_l.setText((f"{v} portées" if v > 1 else "1 portée") if on else "")
        c = theme.colors()
        col = self.color
        bg = QColor(col)
        bg.setAlpha(40 if hot else 18)
        rgba = f"rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()})"
        if on:
            self.setStyleSheet(
                f"QFrame#card {{ background: {rgba}; border: 1px solid {col if hot else c['border']}; "
                f"border-left: 4px solid {col}; border-radius: 8px; }}"
                f"QLabel#name {{ color: {c['text']}; }} QLabel#count {{ color: {col}; font-weight: 600; }}"
                f"QCheckBox::indicator:checked {{ background: {col}; border-color: {col}; }}"
                f"QSlider::sub-page:horizontal {{ background: {col}; }}"
                f"QSlider::handle:horizontal {{ background: {col}; }}")
        else:
            self.setStyleSheet(
                f"QFrame#card {{ background: {c['alt']}; border: 1px solid {col if hot else c['border']}; "
                f"border-left: 4px solid {c['border']}; border-radius: 8px; }}"
                f"QLabel#name {{ color: {c['dim']}; font-weight: 500; }}")

    def enterEvent(self, ev):  # noqa: N802
        self._refresh(True)
        self.hovered.emit(self)
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self._refresh(False)
        self.hovered.emit(None)
        super().leaveEvent(ev)

    mousePressEvent = _drag_press
    mouseMoveEvent = _drag_move
    mouseReleaseEvent = _drag_release


class _Fold(QFrame):
    """Absent instruments folded ("▸ 3 absent: …") or header to fold them."""
    clicked = Signal()

    def __init__(self, cards, opened: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("fold")
        self.setFixedHeight(FOLD_H)
        self.setCursor(Qt.PointingHandCursor)
        hl = QHBoxLayout(self)
        hl.setContentsMargins(10, 0, 8, 0)
        self.lbl = QLabel()
        self.lbl.setObjectName("foldtext")
        self.lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hl.addWidget(self.lbl, 1)
        n = len(cards)
        names = ", ".join(c.name for c in cards)
        self.text = (f"▾  Replier {'les ' + str(n) + ' instruments absents' if n > 1 else 'l’instrument absent'}"
                     if opened else f"▸  {n} absent{'s' if n > 1 else ''} : {names}")
        self.setToolTip("Cliquer pour replier" if opened else f"Cliquer pour afficher : {names}")
        self.dots = [c.color for c in cards][:12]

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        fm = QFontMetrics(self.lbl.font())
        self.lbl.setText(fm.elidedText(self.text, Qt.ElideRight, max(40, self.lbl.width())))

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()


class _Map(QWidget):
    """Instruments placed opposite their staves on the page; insertion on hover."""
    insert = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.cards: list[_Card] = []
        self.n_staves = 0
        self.hover_gap = None
        self.hover_card = None
        self.on_hover = None    # (staff numbers) → None: page markers
        self.staff_y = None     # () → [y of each read staff in this widget] or None
        self.scroll_page = None  # (pixels) → pixels not scrolled by the page
        self.links = []         # [(staff no., instrument rank, end y)]
        self.unassigned = []    # read staves without an instrument (numbers)
        self.opened = set()     # ids of the unfolded absent instruments
        self.folds = {}         # key → _Fold
        self.items = []         # [(widget, y, rank of the first instrument)]
        self.gaps = []          # [(y, rang d'insertion)]
        self.off = 0.0          # offset when the page can no longer scroll
        self.show_links = True  # line ends to the left of the instruments (not in overview)
        self.show_all = False   # overview: all instruments, without checkboxes
        self.dragging = None    # instrument being moved (follows the mouse)
        self.drop_y = None      # insertion line during the move
        self._sig = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(120)

    # ------------------------------------------------------------ disposition
    def set_cards(self, cards, n_staves):
        for c in self.cards:
            if c not in cards:
                c.hide()   # (not setParent(None): a detached card can flash as a small window)
                c.deleteLater()
        self.cards = list(cards)
        self.n_staves = n_staves
        for c in self.cards:
            c.setParent(self)
            c.cb.setVisible(not self.show_all)
        self.off = 0.0
        self._sig = None
        self.relayout()

    def owners(self) -> list:
        out = []
        for r, c in enumerate(self.cards):
            out += [r] * c.count()
        return out

    def _fold(self, run, opened):
        key = (tuple(id(c) for c in run), opened)
        f = self.folds.get(key)
        if f is None:
            f = _Fold(run, opened, self)
            f.clicked.connect(lambda r=run, o=opened: self._toggle_fold(r, o))
            self.folds[key] = f
        return key, f

    def _toggle_fold(self, run, opened):
        ids = {id(c) for c in run}
        self.opened = (self.opened - ids) if opened else (self.opened | ids)
        self._sig = None
        self.relayout()

    def relayout(self, force: bool = True):
        ys = self.staff_y() if self.staff_y else None
        owners = self.owners()
        sig = (tuple(round(y) for y in ys) if ys else None, tuple(owners), frozenset(self.opened),
               len(self.cards), self.width(), self.height(), round(self.off), self.show_all)
        if not force and sig == self._sig:
            return
        self._sig = sig
        # elements in order: ticked instruments, absent ones folded (or unfolded)
        seq = []   # (widget, height, rank of the 1st instrument, wanted y or None)
        used_folds = set()
        r = 0
        while r < len(self.cards):
            c = self.cards[r]
            if self.show_all and not c.count():
                # overview: all instruments, absent ones not folded
                c.setVisible(True)
                seq.append((c, CARD_H, r, None))
                r += 1
                continue
            if c.count():
                ks = [k for k, o in enumerate(owners[:self.n_staves]) if o == r]
                want = None
                if ys and ks and all(k < len(ys) for k in ks):
                    want = sum(ys[k] for k in ks) / len(ks) - CARD_H / 2
                seq.append((c, CARD_H, r, want))
                r += 1
                continue
            r2 = r
            while r2 < len(self.cards) and not self.cards[r2].count():
                r2 += 1
            run = self.cards[r:r2]
            opened = any(id(x) in self.opened for x in run)
            key, f = self._fold(run, opened)
            used_folds.add(key)
            seq.append((f, FOLD_H, r, None))
            for x in run:
                if opened:
                    seq.append((x, CARD_H, self.cards.index(x), None))
                x.setVisible(opened)
            r = r2
        for key in list(self.folds):
            if key not in used_folds:
                f = self.folds.pop(key)
                f.hide()
                f.deleteLater()
        # placement: opposite the staves, without overlap; folded ones just above the next instrument
        ys_ = []
        prev = 4.0 if not ys else -1e9
        for w, h, rr, want in seq:
            y = max(want if want is not None else prev + MIN_GAP, prev + MIN_GAP)
            ys_.append(y)
            prev = y + h
        if ys_ and ys_[-1] < -1e8:
            ys_ = [y - ys_[0] + 4 for y in ys_]   # no instrument opposite a staff: from the top
        for i in range(len(seq) - 2, -1, -1):
            if seq[i][3] is None:
                if ys_[i] < -1e8:
                    # absent instruments before the first one with a staff (e.g. violins missing from a
                    # system that starts lower): just above it, instead of out of view at the very top
                    ys_[i] = ys_[i + 1] - MIN_GAP - seq[i][1]
                else:
                    ys_[i] = max(ys_[i], min(ys_[i + 1] - MIN_GAP - seq[i][1], ys_[i] + 10_000))
        # content above the top with no staff opposite: brought back to the top
        if ys_ and ys is None:
            ys_ = [y - ys_[0] + 4 for y in ys_]
        top, bottom = (ys_[0], ys_[-1] + seq[-1][1]) if seq else (0, 0)
        lo = min(0.0, self.height() - 6 - bottom)
        hi = max(0.0, 6 - top)
        self.off = min(max(self.off, lo), hi)
        w = self.width()
        self.items = []
        for (wd, h, rr, _), y in zip(seq, ys_):
            y += self.off
            if wd is not self.dragging:
                wd.setGeometry(CARD_X, int(y), w - CARD_X - 4, h)
            wd.show()
            self.items.append((wd, y, h, rr))
        # insertion: between two elements (and before the first, after the last)
        self.gaps = []
        for i, (wd, y, h, rr) in enumerate(self.items):
            above = self.items[i - 1][1] + self.items[i - 1][2] if i else y - 2 * MIN_GAP
            self.gaps.append(((above + y) / 2, rr))
        if self.items:
            wd, y, h, rr = self.items[-1]
            self.gaps.append((y + h + MIN_GAP, len(self.cards)))
        # lines: k-th staff → k-th ticked instrument, staggered ends
        self.links = []
        pos = {id(wd): y for wd, y, h, rr in self.items}
        for k in range(min(self.n_staves, len(owners))):
            r = owners[k]
            grp = owners.count(r)
            j = k - owners.index(r)
            c = self.cards[r]
            y0 = pos.get(id(c))
            if y0 is not None:
                self.links.append((k, r, y0 + CARD_H / 2 + (j - (grp - 1) / 2) * 7))
        self.unassigned = [str(k + 1) for k in range(len(owners), self.n_staves)]
        self.extra = owners[self.n_staves:]
        if self.hover_card is not None:
            self.set_hover_card(self.hover_card)
        self.update()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.relayout()

    def wheelEvent(self, ev):  # noqa: N802
        """Wheel over the list: the page scrolls (the instruments follow); at the end of the page,
        the list alone."""
        dy = ev.angleDelta().y() / 120 * 60
        rest = self.scroll_page(-dy) if self.scroll_page else -dy
        if rest:
            self.off -= rest
        self.relayout()
        ev.accept()

    # ----------------------------------------------------------------- dessin
    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hl = self.cards.index(self.hover_card) if self.hover_card in self.cards else -1
        for k, r, y in (self.links if self.show_links else []):
            col = QColor(self.cards[r].color)
            p.setPen(QPen(col, 3 if r == hl else 2))
            p.drawLine(QPointF(0, y), QPointF(CARD_X - 2, y))
            p.setBrush(QBrush(col))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(CARD_X - 2, y), 3.5, 3.5)
        # ticked instruments without a staff
        pos = {id(wd): y for wd, y, h, rr in self.items}
        for r in sorted(set(self.extra)):
            y = pos.get(id(self.cards[r]))
            if y is None:
                continue
            cy = y + CARD_H / 2
            p.setPen(QPen(QColor(RED), 2, Qt.DashLine))
            p.drawLine(QPointF(4, cy), QPointF(CARD_X - 4, cy))
        if self.drop_y is not None:
            acc = QColor(theme.accent())
            p.setPen(QPen(acc, 3))
            p.drawLine(QPointF(CARD_X, self.drop_y), QPointF(self.width() - 6, self.drop_y))
        if self.hover_gap is not None and self.dragging is None:
            y = self.hover_gap[0]
            acc = QColor(theme.accent())
            x0, x1 = CARD_X + 4, self.width() - 10
            p.setPen(QPen(acc, 2))
            p.drawLine(QPointF(x0 + 16, y), QPointF(x1, y))
            p.setBrush(QBrush(acc))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(x0 + 6, y), 9, 9)
            p.setPen(QPen(QColor("white"), 2.2))
            p.drawLine(QPointF(x0 + 2, y), QPointF(x0 + 10, y))
            p.drawLine(QPointF(x0 + 6, y - 4), QPointF(x0 + 6, y + 4))
        p.end()

    # -------------------------------------------------------------- souris
    def _gap_at(self, pos):
        if pos.x() < CARD_X - 8:
            return None
        best = None
        for gy, rr in self.gaps:
            if abs(pos.y() - gy) <= 7 and (best is None or abs(pos.y() - gy) < abs(pos.y() - best[0])):
                best = (gy, rr)
        return best

    def drop_rank(self, y: float):
        """Insertion rank (in cards) closest to y, and its y."""
        if not self.gaps:
            return None, None
        gy, rr = min(self.gaps, key=lambda g: abs(g[0] - y))
        return rr, gy

    def mouseMoveEvent(self, ev):  # noqa: N802
        g = self._gap_at(ev.position())
        if g != self.hover_gap:
            self.hover_gap = g
            self.setCursor(Qt.PointingHandCursor if g is not None else Qt.ArrowCursor)
            self.setToolTip("Insérer un nouvel instrument ici" if g is not None else "")
            self.update()
        super().mouseMoveEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        if self.hover_gap is not None:
            self.hover_gap = None
            self.setCursor(Qt.ArrowCursor)
            self.update()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton and self.hover_gap is not None:
            g = self.hover_gap[1]
            self.hover_gap = None
            self.update()
            self.insert.emit(g)
            return
        super().mousePressEvent(ev)

    def set_hover_card(self, card):
        self.hover_card = card
        self.update()
        if self.on_hover:
            r = self.cards.index(card) if card in self.cards else -1
            self.on_hover([str(k + 1) for k, rr, _ in self.links if rr == r and r >= 0])


class _Links(QWidget):
    """Transparent overlay over the whole window: number of each read staff, on the page (at the
    visible right edge of the staff), connected by a line to its instrument."""

    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)

    def paintEvent(self, ev):  # noqa: N802
        d = self.dlg
        mp, vw = d.map, d.viewer
        ov = getattr(d, "overview", None)
        if ov is not None and ov.isVisible():
            return   # overview: no lines
        if not hasattr(vw, "mark_anchor"):
            return
        hl = mp.cards.index(mp.hover_card) if mp.hover_card in mp.cards else -1
        vp = vw.view.viewport()
        vrect = QRectF(vp.mapTo(d, vp.rect().topLeft()), QSizeF(vp.size()))
        mrect = QRectF(mp.mapTo(d, mp.rect().topLeft()), QSizeF(mp.size()))
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipRect(QRectF(vrect.left(), vrect.top(), mrect.right() - vrect.left(), vrect.height()).united(mrect))
        dest = {k: (r, y) for k, r, y in mp.links}
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 0.95)
        p.setFont(f)
        chips = []
        for k in range(mp.n_staves):
            a = vw.mark_anchor(str(k + 1))
            if a is None:
                continue
            pa = QPointF(vp.mapTo(d, a))
            visible = vrect.top() <= pa.y() <= vrect.bottom()
            x = min(pa.x(), vrect.right() - 4)
            r, y = dest.get(k, (None, None))
            col = QColor(mp.cards[r].color) if r is not None else QColor(RED)
            chip = QRectF(x - 26, pa.y() - 10, 26, 20)
            if r is not None:
                p1 = QPointF(mrect.left(), mrect.top() + y)
                inside = visible and mrect.top() <= p1.y() <= mrect.bottom()
                p0 = QPointF(chip.right(), min(max(pa.y(), vrect.top()), vrect.bottom()))
                c2 = QColor(col)
                c2.setAlpha(255 if r == hl else (200 if inside else 60))
                pen = QPen(c2, 3 if r == hl else 2)
                if not inside:
                    pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                dx = max(30.0, (p1.x() - p0.x()) * 0.5)
                path = QPainterPath(p0)
                path.cubicTo(QPointF(p0.x() + dx, p0.y()), QPointF(p1.x() - dx, p1.y()), p1)
                p.drawPath(path)
            if visible:
                chips.append((chip, col, k, r == hl and r is not None))
        for chip, col, k, on in chips:
            p.setPen(QPen(QColor("white"), 2) if on else Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRoundedRect(chip, 6, 6)
            p.setPen(QColor("white"))
            p.drawText(chip, Qt.AlignCenter, str(k + 1))
        p.end()



def _stylesheet() -> str:
    c = theme.colors()
    a = theme.accent()
    ah = theme.accent_hover()
    ap = theme.accent_pressed()
    return f"""
    QDialog {{ background: {c['window']}; }}
    QLabel#title {{ font-size: 15pt; font-weight: 600; color: {c['text']}; }}
    QLabel#subtitle, QLabel#help {{ color: {c['dim']}; }}
    QFrame#panel {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QLabel#section {{ font-size: 11pt; font-weight: 600; color: {c['text']}; }}
    QLabel#name {{ font-weight: 600; background: transparent; border: none; }}
    QLabel#sub {{ color: {c['dim']}; font-size: 8.5pt; background: transparent; border: none; }}
    QLabel#count {{ font-size: 8.5pt; background: transparent; border: none; }}
    QFrame#fold {{ background: transparent; border: 1px dashed {c['border']}; border-radius: 8px; }}
    QFrame#fold:hover {{ border-color: {a}; background: {c['alt']}; }}
    QLabel#foldtext {{ color: {c['dim']}; font-size: 8.5pt; background: transparent; border: none; }}
    QToolButton#edit {{ border: none; border-radius: 6px; background: transparent; }}
    QToolButton#edit:hover {{ background: {c['button_hover']}; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 2px solid {c['border']};
                           background: {c['base']}; }}
    QCheckBox::indicator:hover {{ border-color: {a}; }}
    QCheckBox::indicator:checked {{ background: {a}; border-color: {a}; }}
    QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {c['border']}; }}
    QSlider::sub-page:horizontal {{ height: 4px; border-radius: 2px; background: {a}; }}
    QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; border-radius: 7px;
                                 background: {a}; border: 2px solid {c['base']}; }}
    QPushButton {{ border: 1px solid {c['border']}; border-radius: 8px; padding: 8px 18px;
                  background: {c['button']}; color: {c['text']}; font-weight: 500; }}
    QPushButton:hover {{ background: {c['button_hover']}; }}
    QPushButton:disabled {{ color: {c['disabled']}; }}
    QPushButton#primary {{ background: {a}; border: none; color: white; font-weight: 600; }}
    QPushButton#primary:hover {{ background: {ah}; }}
    QPushButton#primary:pressed {{ background: {ap}; }}
    QPushButton#primary:disabled {{ background: {c['border']}; color: {c['disabled']}; }}
    QPushButton#ghost {{ background: transparent; border: none; color: {c['dim']}; }}
    QPushButton#ghost:hover {{ color: {c['text']}; background: {c['button_hover']}; }}
    QLabel#pill {{ border-radius: 11px; padding: 3px 12px; font-weight: 600; color: white; }}
    """




class SystemInstrumentsDialog(QDialog):
    """systems: systems (for navigation); info(k) → {title, rows, n_staves, same};
    rows: [(part, name, current staves, read names)] in score order;
    apply(k, rows, also_the_page) → error message or ""; edit(part): edit the instrument
    (name, transposition)."""

    def __init__(self, parent, systems: list, start: int, info, apply, viewer, instrument_names=None,
                 edit=None, page_of=None, delete=None):
        super().__init__(parent)
        self.page_of = page_of   # (system) → page: preloading of neighbouring pages
        self.delete_fn = delete  # (part) → True if the instrument was deleted
        self.setWindowTitle("Instruments des systèmes")
        self.resize(1360, 900)
        self.setStyleSheet(_stylesheet())
        self.systems = systems
        self.k = start
        self.info = info
        self.apply_fn = apply
        self.edit_fn = edit
        self.viewer = viewer
        if hasattr(viewer, "mark_labels"):
            viewer.mark_labels = False   # numbers drawn by the window, at the visible edge
        self.instrument_names = instrument_names or []
        self.dirty = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(12)
        top = QHBoxLayout()
        tcol = QVBoxLayout()
        tcol.setSpacing(2)
        self.head = QLabel()
        self.head.setObjectName("title")
        self.sub = QLabel()
        self.sub.setObjectName("subtitle")
        tcol.addWidget(self.head)
        tcol.addWidget(self.sub)
        top.addLayout(tcol, 1)
        legend = QLabel("  ".join(f'<span style="color:{col}">●</span> {FAMILY_LABELS[fam]}'
                                  for fam, col in list(FAMILY_COLORS.items())[:5]))
        legend.setObjectName("subtitle")
        top.addWidget(legend, 0, Qt.AlignVCenter)
        top.addSpacing(16)
        self.count_lbl = QLabel()
        self.count_lbl.setObjectName("pill")
        top.addWidget(self.count_lbl, 0, Qt.AlignVCenter)
        lay.addLayout(top)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(10)
        left = QFrame()
        left.setObjectName("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 8, 10, 10)
        ll.addWidget(viewer, 1)
        nav = QHBoxLayout()
        self.prev_sys = QPushButton("Système précédent")
        self.prev_sys.setIcon(_ic("prev"))
        self.prev_sys.clicked.connect(lambda: self._go(self.k - 1))
        self.next_sys = QPushButton("Système suivant")
        self.next_sys.setIcon(_ic("next"))
        self.next_sys.setLayoutDirection(Qt.RightToLeft)
        self.next_sys.clicked.connect(lambda: self._go(self.k + 1))
        self.pos_lbl = QLabel()
        self.pos_lbl.setObjectName("subtitle")
        self.pos_lbl.setAlignment(Qt.AlignCenter)
        self.add_staff = QPushButton("Ajouter une portée")
        self.add_staff.setIcon(_ic("plus"))
        self.add_staff.setCheckable(True)
        self.add_staff.setToolTip("Portée non détectée : tracer sa hauteur sur la page (la largeur est celle "
                                  "du système). Ensuite : glisser pour la déplacer, bord bas pour changer sa "
                                  "hauteur, clic droit pour la retirer.\nPortée détectée à tort (texte, "
                                  "cadre…) : clic droit dessus pour la supprimer (clic droit à nouveau : "
                                  "rétablie).")
        self.add_staff.toggled.connect(self._add_mode)
        nav.addWidget(self.prev_sys)
        nav.addStretch(1)
        nav.addWidget(self.pos_lbl)
        nav.addSpacing(12)
        nav.addWidget(self.add_staff)
        # (button removed from the screen: staves added through the instrument list, on the right; deleted by
        # right-clicking on the page)
        self.add_staff.hide()
        nav.addStretch(1)
        nav.addWidget(self.next_sys)
        ll.addLayout(nav)
        split.addWidget(left)

        right = QFrame()
        right.setObjectName("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 8, 8, 10)
        rl.setSpacing(6)
        help_ = QLabel("Cochez dans l'ordre de la partition les instruments présents ; chaque portée de la page "
                       "est reliée à son instrument. Molette : la page et la liste défilent ensemble. "
                       "Survol entre deux instruments : « + » pour en insérer un.<br><b>Sur la page : clic droit "
                       "sur une portée pour la supprimer</b> (portée détectée à tort ; clic droit à nouveau : "
                       "rétablie) ; « Ajouter une portée non détectée » (barre du mode, menu Reconnaissance, "
                       "Ctrl+Alt+P) pour tracer une portée qui manque.")
        help_.setTextFormat(Qt.RichText)
        help_.setObjectName("help")
        help_.setWordWrap(True)
        help_.setContentsMargins(14, 0, 4, 0)
        rl.addWidget(help_)
        self.map = _Map()
        self.map.insert.connect(self._new_instrument)
        self.map.on_hover = lambda nums: self.viewer.highlight(nums) if hasattr(self.viewer, "highlight") else None
        self.map.staff_y = self._staff_ys
        self.map.scroll_page = self._scroll_page
        rl.addWidget(self.map, 1)
        # scope of the application: this system, similar ones on the page, the following ones, all; "Apply to
        # N systems" button clearly visible next to it
        from PySide6.QtWidgets import QComboBox, QWidget as _QW
        self.page_all = _QW()
        pa = QVBoxLayout(self.page_all)
        pa.setContentsMargins(14, 4, 4, 0)
        pa.setSpacing(6)
        prow = QHBoxLayout()
        prow.setSpacing(8)
        lab_ = QLabel("Appliquer à")
        lab_.setObjectName("subtitle")
        prow.addWidget(lab_)
        self.scope = QComboBox()
        self.scope.setMinimumWidth(150)
        self.scope.currentIndexChanged.connect(lambda _i: self._scope_changed())
        prow.addWidget(self.scope, 1)
        self.scope_b = QPushButton("Appliquer")
        self.scope_b.setObjectName("primary")
        self.scope_b.setMinimumHeight(34)
        self.scope_b.clicked.connect(lambda: self._apply(False))
        prow.addWidget(self.scope_b)
        self.scope_next_b = QPushButton("Appliquer et suivant ›")
        self.scope_next_b.setToolTip("Appliquer, puis passer au système suivant")
        self.scope_next_b.setMinimumHeight(34)
        self.scope_next_b.clicked.connect(lambda: self._apply(True))
        prow.addWidget(self.scope_next_b)
        pa.addLayout(prow)
        rl.addWidget(self.page_all)
        self._help = help_
        import os as _os
        if not _os.environ.get("PS_OLDBAR"):
            help_.hide()   # (lighter interface: help in the tooltip)
            self.map.setToolTip(help_.text().replace("<br>", "\n").replace("<b>", "").replace("</b>", ""))
        split.addWidget(right)
        self._right = right
        import os as _os3
        if not _os3.environ.get("PS_OLDBAR"):
            # fixed width: the page takes the rest (large screen)
            right.setMinimumWidth(460)
            right.setMaximumWidth(600)
            split.setStretchFactor(0, 1)
            split.setStretchFactor(1, 0)
            split.setSizes([1000, 560])
        else:
            split.setStretchFactor(0, 1)
            split.setStretchFactor(1, 1)
            split.setSizes([700, 640])
        lay.addWidget(split, 1)

        bb = QHBoxLayout()
        close = QPushButton("Fermer")
        close.setObjectName("ghost")
        close.clicked.connect(self._close)
        bb.addWidget(close)
        bb.addStretch(1)
        self.apply_b = QPushButton("Appliquer")
        self.apply_b.clicked.connect(lambda: self._apply(False))
        bb.addWidget(self.apply_b)
        self.apply_next_b = QPushButton("Appliquer et système suivant")
        self.apply_next_b.setObjectName("primary")
        self.apply_next_b.setIcon(_ic("next", "#ffffff"))
        self.apply_next_b.setLayoutDirection(Qt.RightToLeft)
        self.apply_next_b.clicked.connect(lambda: self._apply(True))
        self.apply_next_b.setDefault(True)
        bb.addWidget(self.apply_next_b)
        lay.addLayout(bb)
        import os as _os2
        if not _os2.environ.get("PS_OLDBAR"):
            self.apply_b.hide()        # ("Apply" buttons: under the instrument list)
            self.apply_next_b.hide()
        self.added = []        # staves added by hand: [x, y, w, h] (page coordinates)
        self.removed = []      # detected staves deleted by hand: (x, y, w, h)
        self._drag = None
        viewer.view.viewport().installEventFilter(self)
        viewer.view.installEventFilter(self)   # Esc: end of the "add a staff" tool
        for b in (self.prev_sys, self.next_sys, self.apply_b, self.apply_next_b, close, self.add_staff):
            b.setMinimumHeight(38)
            b.setIconSize(QSize(18, 18))
        self.links = _Links(self)
        self.links.raise_()
        # scrolling, zoom, splitter: instruments repositioned and lines redrawn
        self._tick = QTimer(self)
        self._tick.setInterval(40)
        self._tick.timeout.connect(self._follow)
        self._tick.start()
        self._load()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        if hasattr(self, "links"):
            self.links.setGeometry(self.rect())
            self.links.raise_()

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        QTimer.singleShot(0, self._frame)

    def _follow(self):
        self.map.relayout(force=False)
        self.links.update()

    # ------------------------------------------------------- page ↔ list
    def _staff_ys(self):
        """y (in the list) of the middle of each read staff on the displayed page."""
        vw = self.viewer
        if not hasattr(vw, "mark_anchor") or not vw.isVisible():
            return None
        out = []
        for k in range(self.n_staves):
            a = vw.mark_anchor(str(k + 1))
            if a is None:
                return None
            out.append(self.map.mapFrom(self, vw.view.viewport().mapTo(self, a)).y())
        return out

    def _scroll_page(self, dy: float) -> float:
        """Scrolls the page by dy pixels; returns what could not be scrolled."""
        sb = self.viewer.view.verticalScrollBar()
        old = sb.value()
        sb.setValue(int(old + dy))
        return dy - (sb.value() - old)

    def _frame(self):
        """Zoom and position of the page: the whole system in height (a staff tall enough for an
        instrument of the list), the instrument names visible on the left."""
        vw = self.viewer
        page, marks, _ = getattr(vw, "_marks", (-1, [], None))
        if not marks or page != getattr(vw, "index", -2) or not hasattr(vw, "item"):
            return
        x0 = min(m[0] for m in marks)
        y0 = min(m[1] for m in marks)
        y1 = max(m[1] + m[3] for m in marks)
        pw = vw.item.boundingRect().width() or 1
        vh = vw.view.viewport().height()
        vwid = vw.view.viewport().width()
        sys_h = max(1.0, y1 - y0)
        pitch = sys_h / max(1, len(marks))
        scale = vh * 0.94 / sys_h
        scale = max(scale, (CARD_H + MIN_GAP + 2) / pitch)   # instruments opposite their staves
        scale = min(scale, 90 / pitch, vwid / (pw * 0.3))
        vw.fit = False
        vw.scale = scale
        vw._apply()
        # instrument names (often long) in front of the staves: from the page margin
        left = 0.0 if x0 < 0.35 * pw else x0 - 0.15 * pw
        top = y0 - max(0.0, (vh / scale - sys_h) / 2) if sys_h * scale < vh else y0 - 12 / scale
        vw.view.horizontalScrollBar().setValue(int(left * scale))
        vw.view.verticalScrollBar().setValue(int(top * scale))
        self.map.off = 0.0
        self.map.relayout()

    # ------------------------------------------------------------- chargement
    def _load(self):
        d = self.info(self.k)
        self.n_staves = d["n_staves"]
        self.head.setText(d["title"])
        self.sub.setText(f"{d['n_staves']} portée(s) lue(s) sur ce système")
        self.pos_lbl.setText(f"Système {self.k + 1} / {len(self.systems)}")
        self.prev_sys.setEnabled(self.k > 0)
        self.next_sys.setEnabled(self.k < len(self.systems) - 1)
        self.scope.blockSignals(True)
        self.scope.clear()
        n_ = d["n_staves"]
        self.scope.addItem("Ce système", ("one", 1))
        self.scope.addItem(f"Les systèmes semblables de cette page ({d['same'] + 1})", ("page", d["same"] + 1))
        self.scope.addItem(f"Ce système et les suivants semblables ({d.get('same_after', 0) + 1})",
                           ("after", d.get("same_after", 0) + 1))
        self.scope.addItem(f"Tous les systèmes semblables ({d.get('same_all', 0) + 1})",
                           ("all", d.get("same_all", 0) + 1))
        for i_ in range(1, 4):
            if self.scope.itemData(i_)[1] <= 1:
                self.scope.model().item(i_).setEnabled(False)
        self.scope.setToolTip(f"Systèmes semblables : même nombre de portées ({n_})")
        self.scope.setCurrentIndex(0)
        self.scope.blockSignals(False)
        self.page_all.setEnabled(True)
        self._scope_changed()
        mk = getattr(self.viewer, "_marks", (-1, [], None))
        self._mpage, self._base = mk[0], [tuple(m[:4]) for m in mk[1]]
        self.added = []
        self.removed = []
        if hasattr(self, "add_staff"):
            self.add_staff.setChecked(False)
            self.add_staff.setEnabled(bool(self._base))
        cards = [self._card(obj, name, count, lu) for obj, name, count, lu in d["rows"]]
        self.rows = [[c.obj, c] for c in cards]
        self.map.opened = set()
        self.map.set_cards(cards, self.n_staves)
        self.dirty = False
        self._update()
        if self.isVisible():
            QTimer.singleShot(0, self._frame)
        # pages of neighbouring systems prepared while working on this one
        if self.page_of is not None and hasattr(self.viewer, "prefetch"):
            for k in (self.k + 1, self.k - 1):
                if 0 <= k < len(self.systems):
                    try:
                        self.viewer.prefetch(self.page_of(k))
                    except Exception:  # noqa: BLE001
                        pass

    def _card(self, obj, name, count, lu) -> _Card:
        inst = (getattr(obj, "instrument", "") or getattr(obj, "name", "")) if obj is not None else name
        c = _Card(name, lu, count, obj is None, family_color(inst or name))
        c.obj = obj
        if obj is not None and getattr(obj, "display_label", ""):
            c.set_name(name)   # (custom label shown)
        c.drag.connect(self._card_drag)
        c.changed.connect(self._changed)
        c.hovered.connect(self.map.set_hover_card)
        c.edit.connect(self._edit)
        c.remove.connect(self._delete)
        if obj is not None and getattr(self, "delete_fn", None) is not None:
            c.del_b.show()
        return c

    def _delete(self, card):
        """✕ of a score instrument: deleted (measures merged or lost)."""
        if card.obj is None:
            # new instrument not yet applied: simply removed from the list
            self.rows = [r for r in self.rows if r[1] is not card]
            self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
            self._changed()
            return
        if self.delete_fn is None:
            return
        if self.dirty:
            r = QMessageBox.question(self, "Supprimer l'instrument", "Les réglages de ce système ont changé. "
                                     "Les appliquer d'abord ?", QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                                     QMessageBox.Yes)
            if r == QMessageBox.Cancel or (r == QMessageBox.Yes and not self._apply(False, reload=False)):
                return
        if self.delete_fn(card.obj):
            self._load()

    def _go(self, k: int):
        if not (0 <= k < len(self.systems)):
            return
        if self.dirty:
            r = _ask_apply(self, "Instruments des systèmes",
                           "Les réglages de ce système ont changé. Appliquer avant de changer de système ?")
            if r == "cancel":
                return
            if r == "yes" and not self._apply(False, reload=False):
                return
        self.k = k
        self._load()

    def _close(self):
        if self.dirty:
            r = QMessageBox.question(self, "Instruments des systèmes",
                                     "Les réglages de ce système ont changé. Appliquer avant de fermer ?",
                                     QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if r == QMessageBox.Cancel:
                return
            if r == QMessageBox.Yes and not self._apply(False, reload=False):
                return
        self.accept()

    def reject(self):  # Escape
        self._close()

    # ------------------------------------------------- staves added by hand
    def _all_staves(self):
        """Staves of the system, top to bottom: (x, y, w, h, added?) — without the deleted staves."""
        al = [(x, y, w, h, False) for x, y, w, h in self._base if (x, y, w, h) not in self.removed] + \
             [tuple(a) + (True,) for a in self.added]
        return sorted(al, key=lambda m: m[1] + m[3] / 2)

    def _removed_boxes(self) -> list:
        """Deleted staves: [(page, x0, y0, x1, y1)]."""
        return [(self._mpage, x, y, x + w, y + h) for x, y, w, h in self.removed]

    def _added_ranks(self) -> list:
        return [(k, self._mpage, m[1], m[3]) for k, m in enumerate(self._all_staves()) if m[4]]

    def _compose(self):
        """Page markers (read + added staves, renumbered) and list."""
        al = self._all_staves()
        vw = self.viewer
        vw._added_texts = {str(k + 1) for k, m in enumerate(al) if m[4]}
        vw._removed_texts = {"✕"}
        vw._marks = (self._mpage, [(x, y, w, h, str(k + 1)) for k, (x, y, w, h, _) in enumerate(al)]
                     + [(x, y, w, h, "✕") for x, y, w, h in self.removed], None)
        vw._draw_marks()
        self.n_staves = len(al)
        self.map.n_staves = self.n_staves
        n_add, n_rem = len(self.added), len(self.removed)
        self.sub.setText(f"{len(self._base)} portée(s) lue(s)" + (f" + {n_add} ajoutée(s) à la main" if n_add else "")
                         + (f" − {n_rem} supprimée(s)" if n_rem else "") + " sur ce système")
        self.page_all.setEnabled(not (n_add or n_rem) and self.page_all.isEnabled())
        self._update()

    def _hit_base(self, pt):
        """Detected staff (x, y, w, h) under the point, or None."""
        tol = 6 / max(0.05, self.viewer.view.transform().m11())
        for b in self._base:
            x, y, w, h = b
            if x - tol <= pt.x() <= x + w + tol and y - tol <= pt.y() <= y + h + tol:
                return b
        return None

    # ------------------------------------------- instrument proposed for a staff
    def _card_instrument(self, c) -> str:
        """Instrument name (dictionary) of an instrument of the list."""
        from .. import dictionaries as dic
        obj = getattr(c, "obj", None)
        if obj is not None and getattr(obj, "instrument", ""):
            return obj.instrument
        e = dic.match_instrument(getattr(c, "name", "") or "")[0]
        return e["name"] if e else ""

    def _make_card(self, name: str):
        return self._card(None, name, 1, "")

    def _propose_for_new_staff(self, k: int, owners_old: list):
        """Added staff (rank k): a likely instrument based on its neighbours — an absent instrument
        placed between them, otherwise an instrument of their family (next section…) added to the
        list. To check: the proposal is flagged."""
        from .. import dictionaries as dic
        cards = [c for _, c in self.rows]
        prev_r = owners_old[k - 1] if 0 < k <= len(owners_old) else None
        next_r = owners_old[k] if k < len(owners_old) else None
        prev_n = self._card_instrument(cards[prev_r]) if prev_r is not None else ""
        next_n = self._card_instrument(cards[next_r]) if next_r is not None else ""
        lo = prev_r if prev_r is not None else -1
        hi = next_r if next_r is not None else len(cards)
        fams = {dic.family_of(x) for x in (prev_n, next_n) if x}
        between = [r for r in range(lo + 1, hi) if not cards[r].count()]
        if between:
            between.sort(key=lambda r: (dic.family_of(self._card_instrument(cards[r])) not in fams, r))
            c = cards[between[0]]
            c.set_count(1)
            self._changed()
            self.sub.setText(self.sub.text() + f"  ·  portée ajoutée : « {c.name} » proposé, à vérifier")
            return
        used = {self._card_instrument(c) for c in cards if c.count()}
        g = dic.guess_between(prev_n, next_n, used - {prev_n, next_n})
        if not g:
            return
        nums = []
        if prev_r is not None:
            pc = cards[prev_r]
            nt = pc.num.text() if isinstance(pc, _LayoutCard) else ""
            nums = [int(x) for x in re.split(r"[.,\s]+", nt) if x.isdigit()] if nt else dic.parse_label(pc.name)[2]
            if g not in dic.COMMON_INSTRUMENTS and prev_n:
                g = prev_n   # rare instrument between the two: rather the next section
        name = f"{g} {max(nums) + 1}" if g == prev_n and nums else g
        c = self._make_card(name)
        self.rows.insert(hi, [None, c])
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()
        self.sub.setText(self.sub.text() + f"  ·  portée ajoutée : « {name} » proposé, à vérifier")

    def _add_mode(self, on: bool):
        vp = self.viewer.view.viewport()
        vp.setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)

    def _scene(self, ev):
        return self.viewer.view.mapToScene(ev.position().toPoint())

    def _hit_added(self, pt):
        """(rank in added, "move" | "resize") under the point, or None."""
        tol = 12 / max(0.05, self.viewer.view.transform().m11())
        for i, (x, y, w, h) in enumerate(self.added):
            if x - tol <= pt.x() <= x + w + tol and y - tol <= pt.y() <= y + h + tol:
                return i, ("resize" if abs(pt.y() - (y + h)) <= tol else "move")
        return None

    def eventFilter(self, obj, ev):  # noqa: N802
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QGraphicsRectItem
        if obj is self.viewer.view and ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Escape \
                and self.add_staff.isChecked():
            if self._drag is not None and self._drag[0] == "new":
                self.viewer.scene.removeItem(self._drag[2])
                self._drag = None
            self.add_staff.setChecked(False)   # end of the staves drawn one after the other
            return True
        if obj is not self.viewer.view.viewport() or not self._base:
            return False
        t = ev.type()
        if t == QEvent.MouseButtonPress and ev.button() == Qt.RightButton:
            hit = self._hit_added(self._scene(ev))
            if hit is not None:
                self.added.pop(hit[0])
                self.dirty = True
                self._compose()
                return True
            b = self._hit_base(self._scene(ev))
            if b is not None:
                # staff detected by mistake: deleted (or restored)
                owners_old = self.map.owners()
                old = [m[:4] for m in self._all_staves()]
                if b in self.removed:
                    self.removed.remove(b)
                    self.dirty = True
                    self._compose()
                    k = [m[:4] for m in self._all_staves()].index(b)
                    self._propose_for_new_staff(k, owners_old)
                elif len(self._base) - len(self.removed) > 1:
                    k = old.index(b) if b in old else -1
                    self.removed.append(b)
                    self.dirty = True
                    self._compose()
                    # its instrument loses a staff (the count stays correct)
                    if 0 <= k < len(owners_old):
                        c = self.rows[owners_old[k]][1]
                        c.set_count(max(0, c.count() - 1))
                        self._changed()
                return True
            return False
        if t == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
            pt = self._scene(ev)
            if self.add_staff.isChecked():
                it = QGraphicsRectItem(QRectF(pt.x(), pt.y(), 1, 1))
                pen = QPen(QColor(theme.accent()), 3, Qt.DashLine)
                it.setPen(pen)
                self.viewer.scene.addItem(it)
                self._drag = ("new", pt, it)
                return True
            hit = self._hit_added(pt)
            if hit is not None:
                self._drag = (hit[1], pt, hit[0], list(self.added[hit[0]]))
                return True
            return False
        if t == QEvent.MouseMove and self._drag is not None:
            pt = self._scene(ev)
            kind = self._drag[0]
            if kind == "new":
                p0, it = self._drag[1], self._drag[2]
                it.setRect(QRectF(p0, pt).normalized())
            else:
                p0, i, orig = self._drag[1], self._drag[2], self._drag[3]
                x, y, w, h = orig
                if kind == "move":
                    self.added[i] = [x, y + (pt.y() - p0.y()), w, h]
                else:
                    self.added[i] = [x, y, w, max(10.0, h + (pt.y() - p0.y()))]
                self._compose()
            return True
        if t == QEvent.MouseButtonRelease and self._drag is not None:
            kind = self._drag[0]
            if kind == "new":
                it = self._drag[2]
                r = it.rect()
                self.viewer.scene.removeItem(it)
                new_k = None
                owners_old = self.map.owners()
                if r.height() >= 8:
                    # width: that of the system (union of the read staves)
                    x0 = min(m[0] for m in self._base)
                    x1 = max(m[0] + m[2] for m in self._base)
                    box = [x0, r.top(), x1 - x0, r.height()]
                    self.added.append(box)
                    self.dirty = True
                    new_k = [list(m[:4]) for m in self._all_staves()].index(box)
                # (the tool stays on to draw several staves: button again or Esc to finish)
                self._compose()
                if new_k is not None:
                    self._propose_for_new_staff(new_k, owners_old)
            else:
                self.dirty = True
            self._drag = None
            return True
        if t == QEvent.MouseMove and self._drag is None and not self.add_staff.isChecked():
            hit = self._hit_added(self._scene(ev))
            obj.setCursor(Qt.ArrowCursor if hit is None else
                          (Qt.SizeVerCursor if hit[1] == "resize" else Qt.SizeAllCursor))
        return False

    # ----------------------------------------------------------------- lignes
    def _changed(self):
        self.dirty = True
        self._update()

    def _card_drag(self, card, gpos, phase: str):
        """Instrument dragged in the list: follows the mouse; dropped, it takes its new place (the
        k-th staff always goes to the k-th ticked instrument of the list)."""
        mp = self.map
        if card not in mp.cards:
            return
        y = mp.mapFromGlobal(gpos).y()
        if phase == "start":
            mp.dragging = card
            self._drag_dy = y - card.y()
            card.raise_()
            return
        if mp.dragging is not card:
            return
        if phase == "move":
            card.move(card.x(), int(y - self._drag_dy))
            _rr, mp.drop_y = mp.drop_rank(y)
            mp.update()
            return
        # dropped
        rr, _gy = mp.drop_rank(y)
        mp.dragging = None
        mp.drop_y = None
        i = mp.cards.index(card)
        if rr is None or rr in (i, i + 1):
            mp.relayout()
            mp.update()
            return
        row = next(r for r in self.rows if r[1] is card)
        self.rows.remove(row)
        self.rows.insert(rr - 1 if rr > i else rr, row)
        mp.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()

    def _new_instrument(self, at: int):
        text, ok = QInputDialog.getItem(self, "Nouvel instrument", "Instrument (nom et numéro, ex. « Cor 3 ») :",
                                        self.instrument_names, 0, True)
        if not ok or not text.strip():
            return
        c = self._card(None, text.strip(), self._new_count(), "")
        self.rows.insert(at, [None, c])
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()

    def _new_count(self) -> int:
        """Added instrument: present on the displayed system (Page view), absent in the overview (to
        tick in the matrix where it plays)."""
        return 0 if self.map.show_all else 1

    def _edit(self, card: _Card):
        if card.obj is None:
            text, ok = QInputDialog.getItem(self, "Nouvel instrument", "Instrument :", self.instrument_names,
                                            max(0, self.instrument_names.index(card.name))
                                            if card.name in self.instrument_names else 0, True)
            if ok and text.strip():
                card.set_name(text.strip())
                card.set_color(family_color(text.strip()))
                self._changed()
            return
        if self.edit_fn is not None:
            self.edit_fn(card.obj)
            nm = card.obj.full_name() if hasattr(card.obj, "full_name") else card.obj.name
            card.set_name(nm)

    def _update(self):
        cb = getattr(self, "on_update", None)
        if cb is not None:
            try:
                cb()
            except Exception:  # noqa: BLE001
                pass
        n = sum(c.count() for _, c in self.rows)
        okc = n == self.n_staves
        self.count_lbl.setText(f"{n} / {self.n_staves} portées attribuées" if okc else
                               f"{n} / {self.n_staves} portées attribuées — "
                               f"{'en trop' if n > self.n_staves else 'il en manque'}")
        self.count_lbl.setStyleSheet(f"background: {'#2e9d55' if okc else RED};")
        self.apply_b.setEnabled(okc)
        self.apply_next_b.setEnabled(okc)
        if hasattr(self, "scope_b"):
            self.scope_b.setEnabled(okc)
            self.scope_next_b.setEnabled(okc and getattr(self, "k", 0) < len(getattr(self, "systems", []) or []) - 1)
        self.map.relayout()
        if hasattr(self.viewer, "set_mark_colors"):
            cols = {str(k + 1): self.map.cards[r].color for k, r, _ in self.map.links}
            cols.update({t: RED for t in self.map.unassigned})
            self.viewer.set_mark_colors(cols)
        if hasattr(self, "links"):
            self.links.update()

    def rows_out(self) -> list:
        out = []
        prev = None
        for obj, c in self.rows:
            out.append((obj, c.name, c.count(), prev))
            if obj is not None:
                prev = obj
        return out

    def _apply(self, go_next: bool, reload: bool = True) -> bool:
        rows = self.rows_out()
        add = self._added_ranks()
        rem = self._removed_boxes()
        if rem:
            # deleted staves: stored on the page, effective at the re-read
            err = self.apply_fn(self.k, rows, False, added=add, removed=rem)
        else:
            err = (self.apply_fn(self.k, rows, False, added=add) if add
                   else self.apply_fn(self.k, rows, self.scope_key()))
        if err:
            QMessageBox.warning(self, "Instruments des systèmes", err)
            return False
        self.dirty = False
        if (add or rem) and QMessageBox.question(
                self, "Portées modifiées",
                "Relire la page maintenant ?\n\nLes portées ajoutées ou supprimées sont mémorisées sur la "
                "page : la relecture lit les portées ajoutées comme les autres (notes comprises) et ignore "
                "les portées supprimées. Les attributions faites à la main sur cette page sont refaites par "
                "la lecture." + ("\n\nSans relecture, les portées supprimées restent dans la partition."
                                 if rem else ""),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes:
            self.reread_requested = True
            self.accept()
            return True
        n_before = self.n_staves
        if go_next and self.k < len(self.systems) - 1:
            self.k += 1
        if reload:
            self._load()
            if go_next and self.n_staves == n_before:
                self._carry(rows)
        return True

    def scope_key(self) -> str:
        d = self.scope.currentData() if hasattr(self, "scope") else None
        return d[0] if d else "one"

    def _scope_changed(self):
        d = self.scope.currentData() if hasattr(self, "scope") else None
        n = d[1] if d else 1
        if hasattr(self, "scope_b"):
            self.scope_b.setToolTip("Appliquer à ce système" if n <= 1 else f"Appliquer à {n} systèmes")

    def _carry(self, rows):
        """Next system with as many staves: same instruments ticked (to check then apply). The new
        instruments now exist in the score."""
        want = {}
        names = {}
        for obj, name, cnt, _ in rows:
            if cnt:
                if obj is not None:
                    want[id(obj)] = cnt
                else:
                    names[name] = cnt
        changed = False
        for obj, c in self.rows:
            cnt = want.get(id(obj), 0) if obj is not None else 0
            if not cnt and obj is not None:
                cnt = names.get(obj.full_name(), 0) or names.get(obj.name, 0)
            if c.count() != cnt:
                changed = True
            c.set_count(cnt)
        self.dirty = changed
        self._update()
        if changed:
            self.sub.setText(self.sub.text() + "  ·  réglage du système précédent repris, à vérifier puis appliquer")


# ====================================================== full-score instruments
class _LayoutCard(QFrame):
    """One full-score instrument before reading: instrument (selector by families), section
    number, key, staff type (percussion), number of staves."""
    changed = Signal()
    hovered = Signal(object)
    edit = Signal(object)
    remove = Signal(object)
    drag = Signal(object, object, str)

    def __init__(self, spec, count: int, parent=None):
        super().__init__(parent)
        from .. import dictionaries as dic
        from .instrument_picker import InstrumentCombo
        self.setObjectName("card")
        self.setFixedHeight(CARD_H)
        self.setAttribute(Qt.WA_Hover, True)
        self.obj = None
        self.new = False
        self.spec = spec
        self.custom_name = spec.name if not spec.instrument else ""
        self.octave = spec.octave
        # options of the Instrument window (same window as after the reading)
        self.display_label = getattr(spec, "display_label", "") or ""
        self.tones = [dict(t) for t in (getattr(spec, "tones", None) or [])]
        self.no_key = bool(getattr(spec, "no_key", False))
        self.instruments = {i["name"]: i for i in dic.load().get("instruments", [])}
        hl = QHBoxLayout(self)
        hl.setContentsMargins(10, 0, 4, 0)
        hl.setSpacing(6)
        self.cb = QCheckBox()
        self.cb.setChecked(count > 0)
        self.cb.setToolTip("Instrument présent sur ce système")
        hl.addWidget(self.cb)
        self.combo = InstrumentCombo()
        self.combo.setEditable(False)
        from ..i18n_instruments import ui_key, ui_name
        # text displayed in the interface language; the data stays the English identifier
        self.combo.addItem("(autre)", "")
        for nm in self.instruments:
            self.combo.addItem(ui_name(nm), nm)
        self.combo.setCurrentIndex(max(0, self.combo.findData(spec.instrument) if spec.instrument else 0))
        self.combo.setMinimumWidth(130)
        self.combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lu = ", ".join(spec.labels[:2])
        self.combo.setToolTip(f"Nom lu : « {lu} »" if lu else "Aucun nom lu devant la portée")
        hl.addWidget(self.combo, 1)
        from PySide6.QtWidgets import QComboBox, QLineEdit
        self.num = QLineEdit(spec.number)
        self.num.setPlaceholderText("N°")
        self.num.setFixedWidth(42)
        self.num.setToolTip("Numéro(s) de pupitre : « 1 », « 1.2 »…")
        hl.addWidget(self.num)
        self.ton = QComboBox()
        for t in dic.TRANSPOSING_KEYS:
            self.ton.addItem(ui_key(t), t)
        self.ton.setCurrentIndex(max(0, self.ton.findData(spec.instrument_key or "C")))
        self.ton.setFixedWidth(66)
        self.ton.setToolTip("Tonalité de l'instrument (transposition)")
        hl.addWidget(self.ton)
        self.lines = QComboBox()
        for label, v in (("Auto", 0), ("5 l.", 5), ("2 l.", 2), ("1 l.", 1)):
            self.lines.addItem(label, v)
        self.lines.setCurrentIndex(max(0, self.lines.findData(getattr(spec, "lines", 0) or 0)))
        self.lines.setFixedWidth(80)
        sp_ = self.lines.sizePolicy()
        sp_.setRetainSizeWhenHidden(True)   # columns aligned from one instrument to the next
        self.lines.setSizePolicy(sp_)
        self.lines.setToolTip("Type de portée de percussion (1, 2 ou 5 lignes) ; « auto » : détecté à la lecture")
        hl.addWidget(self.lines)
        self.count_l = QLabel()
        self.count_l.setObjectName("count")
        self.count_l.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.count_l.setMinimumWidth(56)
        hl.addWidget(self.count_l)
        self.slider = _Slider(Qt.Horizontal)
        self.slider.setRange(1, 4)
        self.slider.setPageStep(1)
        self.slider.setFixedWidth(60)
        self.slider.setFocusPolicy(Qt.StrongFocus)
        self.slider.setValue(max(1, count))
        self.slider.setToolTip("Nombre de portées de l'instrument (harpe, piano, pupitre divisé)")
        hl.addWidget(self.slider)
        for w in (self.combo, self.ton, self.lines):
            w.setFocusPolicy(Qt.StrongFocus)
            w.installEventFilter(self)
        self.edit_b = QToolButton()
        self.edit_b.setObjectName("edit")
        self.edit_b.setIcon(_ic("edit", theme.colors()["dim"]))
        self.edit_b.setIconSize(QSize(16, 16))
        self.edit_b.setFixedSize(26, 26)
        self.edit_b.setToolTip("Modifier l'instrument (nom, transposition)")
        self.edit_b.clicked.connect(lambda: self.edit.emit(self))
        hl.addWidget(self.edit_b)
        self.del_b = QToolButton()
        self.del_b.setObjectName("edit")
        self.del_b.setText("✕")
        self.del_b.setFixedSize(26, 26)
        self.del_b.setToolTip("Retirer cet instrument")
        self.del_b.clicked.connect(lambda: self.remove.emit(self))
        hl.addWidget(self.del_b)
        self.color = OTHER
        self.combo.currentIndexChanged.connect(self._instrument_changed)
        self.cb.toggled.connect(lambda _: (self._refresh(), self.changed.emit()))
        self.slider.valueChanged.connect(lambda _: (self._refresh(), self.changed.emit()))
        self._update_kind()
        _drag_setup(self)

    mousePressEvent = _drag_press
    mouseMoveEvent = _drag_move
    mouseReleaseEvent = _drag_release

    # filter: no wheel on lists without focus (the page scrolls)
    def eventFilter(self, obj, ev):  # noqa: N802
        from PySide6.QtCore import QEvent
        if ev.type() == QEvent.Wheel and not obj.hasFocus():
            ev.ignore()
            return True
        return False

    @property
    def instrument(self) -> str:
        t = self.combo.currentData()
        return t if t in self.instruments else ""

    @property
    def name(self) -> str:
        return self.custom_name or self.instrument or self.spec.name or "Instrument"

    def _instrument_changed(self, _i):
        ins = self.instruments.get(self.instrument)
        if ins is not None:
            self.custom_name = ""
            self.ton.setCurrentIndex(max(0, self.ton.findData(ins.get("key", "C"))))
            self.octave = ins.get("octave", 0)
        self._update_kind()
        self.changed.emit()

    def _update_kind(self):
        # instrument outside the dictionary: its name instead of "(other)"
        self.combo.setItemText(0, (self.custom_name or self.spec.name or "(autre)") if not self.instrument
                               else "(autre)")
        ins = self.instruments.get(self.instrument)
        perc = ins is None or ins.get("family") == "percussion" or ins.get("clef") == "percussion"
        self.lines.setVisible(perc)
        if not perc:
            self.lines.setCurrentIndex(0)
        self.color = family_color(self.instrument or self.name)
        self._refresh()

    def count(self) -> int:
        return self.slider.value() if self.cb.isChecked() else 0

    def set_count(self, n: int):
        self.cb.setChecked(n > 0)
        self.slider.setValue(max(1, n))

    def set_color(self, color: str):
        self.color = color
        self._refresh()

    def _refresh(self, hot: bool = False):
        on = self.cb.isChecked()
        self.slider.setVisible(on)
        v = self.slider.value()
        self.count_l.setText((f"{v} portées" if v > 1 else "1 portée") if on else "absent")
        c = theme.colors()
        col = self.color
        bg = QColor(col)
        bg.setAlpha(40 if hot else 18)
        rgba = f"rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()})"
        self.setStyleSheet(
            f"QFrame#card {{ background: {rgba if on else c['alt']}; border: 1px solid "
            f"{col if hot else c['border']}; border-left: 4px solid {col if on else c['border']}; "
            f"border-radius: 8px; }}"
            f"QLabel#count {{ color: {col if on else c['dim']}; font-weight: 600; }}"
            f"QCheckBox::indicator:checked {{ background: {col}; border-color: {col}; }}"
            f"QSlider::sub-page:horizontal {{ background: {col}; }} QSlider::handle:horizontal {{ background: {col}; }}"
            f"QToolButton#edit {{ color: {c['dim']}; }}")

    def enterEvent(self, ev):  # noqa: N802
        self._refresh(True)
        self.hovered.emit(self)
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self._refresh(False)
        self.hovered.emit(None)
        super().leaveEvent(ev)

    def specs(self) -> list:
        """Parts: the instrument and its extra staves (harp: "staff 2", divided section: "div. 2")."""
        from ..layout import PartSpec, extra_staff_name
        ins = self.instruments.get(self.instrument) or {}
        base = PartSpec(name=self.name, number=self.num.text().strip(), instrument=self.instrument,
                        instrument_key=self.ton.currentData() or "C", octave=self.octave, clef=ins.get("clef", self.spec.clef or "G"),
                        labels=list(self.spec.labels), lines=int(self.lines.currentData() or 0),
                        display_label=self.display_label, tones=[dict(t) for t in self.tones], no_key=self.no_key)
        out = [base]
        for n in range(2, self.count() + 1):
            # divisi staves / extra staves: same keys of the instrument, same key signature option
            out.append(PartSpec(name=extra_staff_name(base.full_name(), n, self.instrument), number="",
                                instrument=self.instrument, instrument_key=base.instrument_key, octave=base.octave,
                                clef=base.clef, labels=list(self.spec.labels), lines=base.lines,
                                tones=[dict(t) for t in self.tones], no_key=self.no_key))
        return out


class ScoreInstrumentsDialog(SystemInstrumentsDialog):
    """Before reading a full score: instruments of the first music page, same presentation as
    the systems window (page staves connected to the instruments). result_layout() →
    ("score", parts)."""

    def __init__(self, parent, specs: list, reason: str, viewer, page: int, boxes: list, doubts=None):
        from ..layout import extra_staff_root, is_extra_staff
        self._doubts = list(doubts or [])
        self._page = page
        self._boxes = list(boxes)
        # instruments: part + its extra staves
        groups = []
        for sp in specs:
            if groups and is_extra_staff(sp.name) and extra_staff_root(sp.name)[0] == groups[-1][0].full_name():
                groups[-1][1] += 1
            else:
                groups.append([sp, 1])
        self._groups = groups
        self._reason = reason
        self._specs_out = None
        names = [x for x in __import__("partiscan.dictionaries", fromlist=["load"]).load().get("instruments", [])]
        super().__init__(parent, [0], 0, self._layout_info, self._layout_apply, viewer,
                         [__import__("partiscan.dictionaries", fromlist=["display_name"]).display_name(x["name"])
                          for x in names])
        self.setWindowTitle("Instruments du conducteur")
        for w in (self.prev_sys, self.next_sys, self.pos_lbl, self.page_all, self.apply_b):
            w.hide()
        self.apply_next_b.setText("Valider et lire")
        self.apply_next_b.show()   # (before reading: this button validates the window)
        for b in self.findChildren(QPushButton):
            if __import__("partiscan.i18n", fromlist=["is_text"]).is_text(b.text(), "Fermer"):
                b.setText("Annuler")
        self.apply_next_b.setIcon(_ic("next", "#ffffff"))

    def preview_page(self, win, i: int):
        """Before reading: check the other pages. Page i is analysed (staves, read names, clefs) and
        its staves assigned to the instruments as during reading; the panel shows this proposal,
        system by system (read only: the instruments are set on the model page, found again as
        is when returning to it)."""
        from .pre_assign import assign_system, page_info, specs_of
        pages = list(win.project.pages)
        if not (0 <= i < len(pages)):
            return
        raw = getattr(self, "_psys_next", None)
        self._psys_next = None
        model_sys = self._model_sys(win) if i == self._page else None
        model = i == self._page and (raw is None or raw == model_sys)
        sys_req = int(raw or 0)
        same = (i, sys_req) == (getattr(self, "_pv_page", None), getattr(self, "_pv_sys", None))
        if same and getattr(self, "_pv_dirty", False):
            return   # same system, changes in progress: kept as they are
        if not same and not self.confirm_preview():
            return
        self._preview = i
        self._win = win
        self._cur_sys = (model_sys or 0) if model else sys_req
        try:
            win._update_page_nav()   # right away: the requested page and system
        except Exception:  # noqa: BLE001
            pass
        try:
            from .. import crashlog
            crashlog.breadcrumb(f"instruments du conducteur : aperçu de la page {i + 1}")
        except Exception:  # noqa: BLE001
            pass
        self._right.setVisible(True)
        self.links.setVisible(True)
        if not model and self.add_staff.isChecked():
            self.add_staff.setChecked(False)
        self.add_staff.setEnabled(model and bool(getattr(self, "_base", None)))
        if model:
            self._restore_model()
            self._pv_page, self._pv_sys = None, None
            self._cur_sys = model_sys or 0
            QTimer.singleShot(0, win._update_page_nav)
            self.viewer.mark_labels = False
            self._layout_info(self.k)
            self._load_sub()
            QTimer.singleShot(0, self._frame)
            return
        # page analysed before display (staves and names: no more image first without markers)
        info = page_info(win, pages[i], wait=True)
        if getattr(self, "_preview", None) != i:
            return   # another page requested during the wait
        self._save_model()
        self.viewer.mark_labels = False
        try:
            self.viewer.index = -1 if self.viewer.index == i else self.viewer.index
            self.viewer.show_page(i)
        except Exception as ex:  # noqa: BLE001
            self.sub.setText(f"Page {i + 1} : affichage impossible ({type(ex).__name__} : {ex})")
            import traceback
            traceback.print_exc()
            return
        systems = info.get("systems") or []
        if not systems:
            self._pv_page, self._pv_sys, self._pv_dirty, self._cur_sys = i, 0, False, 0
            QTimer.singleShot(0, win._update_page_nav)
            self.viewer.set_marks(i, [], None)
            self._show_counts([0] * len(self.rows), 0)
            self.sub.setText(f"Page {i + 1} : aucune portée détectée (page de garde, page vide ou illisible ?)")
            self.sub.setWordWrap(True)
            return
        s = min(max(0, sys_req), len(systems) - 1)
        sy = systems[s]
        self._pv_page, self._pv_sys, self._pv_dirty = i, s, False
        self._cur_sys = s
        QTimer.singleShot(0, win._update_page_nav)
        boxes = info["boxes"]
        marks = [tuple(boxes[idx][:4]) + (str(k + 1),) for k, idx in enumerate(sy)]
        self.viewer.set_marks(i, marks, None)
        specs, card_of = specs_of(self)
        # previous systems (previous page included): continuity of the assignment
        prev_vis = None
        forced = next((e[1] for e in (getattr(pages[i], "forced_systems", None) or [])
                       if e and e[0] == s and len(e[1]) == len(sy)), None)
        if forced is not None:
            # assignment set in the overview
            idx_of = {}
            for jj, sp in enumerate(specs):
                idx_of.setdefault(sp.full_name(), jj)
            counts, uns = {}, []
            for nm in forced:
                jj = idx_of.get(nm[1:] if nm.startswith("+") else nm)
                if jj is not None:
                    counts[jj] = counts.get(jj, 0) + 1
        else:
            counts, uns, _vis, _per = assign_system(info, s, specs, prev_vis)
        row_n = [0] * len(self.rows)
        for j, n in counts.items():
            row_n[card_of[j]] += n
        self._show_counts(row_n, len(sy))
        unsure = sorted({self.rows[card_of[j]][1].name for j in uns})
        more = f" · système {s + 1} / {len(systems)} (les autres : vue d'ensemble)" if len(systems) > 1 else ""
        self.sub.setText(f"Page {i + 1}{more} : {len(sy)} portée(s) détectée(s). " + (
                             "Attribution réglée à la main (reprise par la lecture) ; " if forced is not None
                             else "Instruments proposés d'après les noms lus et les clés (à corriger ici, puis "
                                  "« Appliquer ») ; ") + "les instruments se règlent sur la page "
                         f"{self._page + 1} (page modèle)." + (" Incertain : " + ", ".join(unsure[:6]) if unsure
                                                               else ""))
        self.sub.setWordWrap(True)
        self._pv_bar_update()
        QTimer.singleShot(0, self._frame)

    # ------------------------------------------------- navigation from system to system
    def _model_sys(self, win) -> int:
        """Rank, on the model page, of the system used as the model (as many staves as the window's
        markers)."""
        from .pre_assign import page_info
        pages = list(win.project.pages)
        if not (0 <= self._page < len(pages)):
            return 0
        info = page_info(win, pages[self._page])
        if not info:
            return 0
        n = len(self._boxes or [])
        return next((j for j, sy in enumerate(info.get("systems") or []) if len(sy) == n), 0)

    def system_count(self, win, i: int, wait: bool = False) -> int:
        from .pre_assign import page_info
        pages = list(win.project.pages)
        if not (0 <= i < len(pages)):
            return 0
        info = page_info(win, pages[i], wait=wait)
        return len(info.get("systems") or []) if info else 0

    def step_system(self, win, delta: int):
        """◀ ▶ of the bar: previous / next system (and previous / next page)."""
        pr = win.project
        pages = list(pr.pages)
        nav = [k for k, p in enumerate(pages) if not pr.is_part_page(p)]
        i = getattr(self, "_preview", self._page)
        if i not in nav:
            return
        s = int(getattr(self, "_cur_sys", 0) or 0)
        n = max(1, self.system_count(win, i, wait=True))
        s2 = s + delta
        i2 = i
        if not (0 <= s2 < n):
            pos = nav.index(i) + (1 if delta > 0 else -1)
            if not (0 <= pos < len(nav)):
                return
            i2 = nav[pos]
            s2 = 0 if delta > 0 else max(0, self.system_count(win, i2, wait=True) - 1)
        self._psys_next = s2
        if pages[i2] is win.current_page:
            self.preview_page(win, i2)
        else:
            win.show_page(pages[i2])

    # ------------------------------------------- preview of a page: editable assignment
    def _changed(self):
        if getattr(self, "_model_saved", None) is not None:
            # page other than the model page: assignment of the displayed system (not the full-score
            # settings), to apply
            self._pv_dirty = True
            self._update()
            self._pv_bar_update()
            return
        super()._changed()

    def _pv_bar_update(self):
        bar = getattr(self, "_pv_bar", None)
        if bar is None:
            from PySide6.QtWidgets import QWidget as _W
            bar = self._pv_bar = _W()
            hl = QHBoxLayout(bar)
            hl.setContentsMargins(14, 4, 4, 0)
            self._pv_lbl = QLabel("")
            self._pv_lbl.setObjectName("subtitle")
            self._pv_lbl.setWordWrap(True)
            hl.addWidget(self._pv_lbl, 1)
            self._pv_apply = QPushButton("Appliquer")
            self._pv_apply.setObjectName("primary")
            self._pv_apply.setMinimumHeight(34)
            self._pv_apply.clicked.connect(self.apply_preview)
            self._pv_cancel = QPushButton("Annuler")
            self._pv_cancel.setMinimumHeight(34)
            self._pv_cancel.clicked.connect(lambda: (self._pv_discard(), None))
            hl.addWidget(self._pv_apply)
            hl.addWidget(self._pv_cancel)
            self._right.layout().addWidget(bar)
        on = getattr(self, "_model_saved", None) is not None and getattr(self, "_pv_page", None) is not None
        bar.setVisible(bool(on))
        if not on:
            return
        n = sum(c.count() for _o, c in self.rows)
        ok = n == self.n_staves
        dirty = bool(getattr(self, "_pv_dirty", False))
        self._pv_lbl.setText(f"Page {self._pv_page + 1}, système {self._pv_sys + 1} : "
                             + ("modifications à appliquer" if dirty else "attribution de ce système")
                             + ("" if ok else f" — {n} / {self.n_staves} portées attribuées"))
        self._pv_apply.setEnabled(dirty and ok)
        self._pv_cancel.setEnabled(dirty)

    def apply_preview(self) -> bool:
        """Assignment of the displayed system (page other than the model page) kept on the page: the
        reading uses it as is."""
        win = getattr(self, "_win", None)
        i, s = getattr(self, "_pv_page", None), getattr(self, "_pv_sys", None)
        if win is None or i is None:
            return True
        if sum(c.count() for _o, c in self.rows) != self.n_staves:
            return False
        from .pre_assign import specs_of
        specs, card_of = specs_of(self)
        names_of = {}
        for jj, r in enumerate(card_of):
            names_of.setdefault(r, []).append(specs[jj].full_name())
        staff = []
        for r, (_o, c) in enumerate(self.rows):
            sps = names_of.get(r) or []
            for t in range(c.count()):
                if sps:
                    staff.append(sps[t] if t < len(sps) else "+" + sps[0])
        pg = list(win.project.pages)[i]
        fs = [e for e in (getattr(pg, "forced_systems", None) or []) if e and e[0] != s]
        fs.append([s, staff])
        pg.forced_systems = fs
        win.project.modified = True
        try:
            win._update_title()
        except Exception:  # noqa: BLE001
            pass
        self._pv_dirty = False
        self._pv_bar_update()
        self.sub.setText(f"Page {i + 1} : attribution réglée à la main (reprise par la lecture).")
        ov = getattr(self, "overview", None)
        if ov is not None:
            ov._later()
        return True

    def _pv_discard(self):
        i, s = getattr(self, "_pv_page", None), getattr(self, "_pv_sys", None)
        self._pv_dirty = False
        win = getattr(self, "_win", None)
        if win is not None and i is not None:
            self._pv_page = None   # (redisplayed as is)
            self._psys_next = s
            self.preview_page(win, i)

    def confirm_preview(self) -> bool:
        """When leaving the displayed system with a modified assignment: apply?"""
        if not getattr(self, "_pv_dirty", False):
            return True
        r = _ask_apply(self, "Instruments du conducteur",
                       "L'attribution des portées de ce système a été modifiée. L'appliquer ?")
        if r == "cancel":
            return False
        if r == "yes":
            return self.apply_preview()
        self._pv_dirty = False
        return True

    def _save_model(self):
        """Settings of the model page set aside while previewing another page."""
        if getattr(self, "_model_saved", None) is None:
            # (per instrument: an instrument added in the meantime does not shift the others)
            self._model_saved = ({id(c): c.count() for _o, c in self.rows}, self.n_staves)

    def _restore_model(self):
        saved, self._model_saved = getattr(self, "_model_saved", None), None
        self._pv_dirty = False
        self._pv_bar_update()
        if saved is None:
            return
        counts, n = saved
        self._show_counts([counts.get(id(c), 0) for _o, c in self.rows], n)

    def _show_counts(self, counts, n_staves):
        for (_o, c), n in zip(self.rows, counts):
            c.blockSignals(True)
            try:
                c.set_count(n)
            finally:
                c.blockSignals(False)
        self.n_staves = n_staves
        self.map.n_staves = n_staves
        dirty = self.dirty
        self._update()
        self.dirty = dirty

    def _load_sub(self):
        self.sub.setText(f"PartiScan a détecté un conducteur ({self._reason}) : {self.n_staves} portées sur le "
                         "premier système. Vérifiez les instruments, puis lancez la lecture."
                         if self._reason else f"{self.n_staves} portées sur le premier système")
        if getattr(self, "_doubts", None):
            self.sub.setText(self.sub.text() + "\nÀ vérifier : " + " ; ".join(self._doubts[:6])
                             + (" …" if len(self._doubts) > 6 else ""))
            self.sub.setWordWrap(True)

    def _layout_info(self, k):
        marks = [(x, y, w, h, str(i + 1)) for i, (x, y, w, h) in enumerate(self._boxes)]
        if self._boxes and self._page >= 0:
            try:
                self.viewer.show_page(self._page)
            except Exception:  # noqa: BLE001
                pass
            self.viewer.set_marks(self._page, marks, None)
        return {"title": "Instruments du conducteur",
                "rows": [(sp, sp.full_name(), n, "") for sp, n in self._groups],
                "n_staves": len(self._boxes) or sum(n for _, n in self._groups), "same": 0}

    def _load(self):
        super()._load()
        self._load_sub()

    def _card(self, obj, name, count, lu):
        c = _LayoutCard(obj, count)
        c.drag.connect(self._card_drag)
        c.changed.connect(self._changed)
        c.hovered.connect(self.map.set_hover_card)
        c.edit.connect(self._edit)
        c.remove.connect(self._remove)
        return c

    def _new_instrument(self, at: int):
        from ..layout import spec_from_label
        text, ok = QInputDialog.getItem(self, "Nouvel instrument", "Instrument :", self.instrument_names, 0, True)
        if not ok or not text.strip():
            return
        sp = spec_from_label(text.strip(), text.strip())
        c = self._card(sp, sp.full_name(), 0, "")   # added absent: to tick where it plays
        self.rows.insert(at, [None, c])
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()

    def _make_card(self, name: str):
        from ..layout import spec_from_label
        sp = spec_from_label(name, name)
        return self._card(sp, sp.full_name(), 1, "")

    def _card_instrument(self, c) -> str:
        return c.instrument if isinstance(c, _LayoutCard) else super()._card_instrument(c)

    def _remove(self, card):
        self.rows = [r for r in self.rows if r[1] is not card]
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()

    def _edit(self, card):
        """Same Instrument window as after the reading (name, transposition, label, keys of the
        instrument, without a key signature)."""
        from .. import dictionaries as dic
        from .dialogs import ask_part
        key = card.ton.currentData() or "C"
        c0, d0 = dic.transposition_of(key, card.octave)
        r = ask_part(self, card.name, c0, d0, card.display_label, card.tones or None, card.no_key)
        if not r:
            return
        nm, c, d, label, tones, no_key = r
        # instrument of the dictionary chosen in the window: the card follows it
        try:
            match = dic.match_instrument(nm)[0]
        except Exception:  # noqa: BLE001
            match = None
        if match is not None and match.get("name") in card.instruments and match.get("name") != card.instrument:
            card.combo.blockSignals(True)
            card.combo.setCurrentIndex(max(0, card.combo.findData(match["name"])))
            card.combo.blockSignals(False)
        tk, to = next(((t, o) for t in dic.TRANSPOSING_KEYS for o in range(-3, 4)
                       if dic.transposition_of(t, o) == (c, d)), (key, card.octave))
        card.ton.blockSignals(True)
        card.ton.setCurrentIndex(max(0, card.ton.findData(tk)))
        card.ton.blockSignals(False)
        card.octave = to
        card.custom_name = "" if nm in (card.instrument or "", dic.display_name(card.instrument or "")) else nm
        card.display_label, card.tones, card.no_key = label, [dict(t) for t in tones], bool(no_key)
        card._update_kind()
        self._changed()

    def _layout_apply(self, k, rows, allp):
        specs = []
        for _, c in self.rows:
            specs += c.specs()
        if not specs:
            return "Aucun instrument."
        self._specs_out = specs
        return ""

    def _apply(self, go_next: bool, reload: bool = True) -> bool:
        # "Validate and read" while previewing another page: back to the model page first
        ov = getattr(self, "overview", None)
        if ov is not None and getattr(ov, "edits", None):
            ov.apply_edits()   # assignments modified in the overview: kept for the reading
        win = getattr(self, "_win", None)
        if win is not None and getattr(self, "_preview", self._page) != self._page:
            self.preview_page(win, self._page)
        err = self._layout_apply(0, None, False)
        if err:
            QMessageBox.warning(self, "Instruments du conducteur", err)
            return False
        self.dirty = False
        self.accept()
        return True

    def _close(self):
        self.reject()

    def reject(self):
        QDialog.reject(self)

    def _update(self):
        super()._update()
        # no reading until all read staves are assigned, except missing markers (undetected staves)
        if not self._boxes:
            self.apply_next_b.setEnabled(True)

    def result_layout(self):
        return "score", (self._specs_out or [])

    def staff_edits(self):
        """(page, added staves [x0, y0, x1, y1], deleted staves [x0, y0, x1, y1]) on the analysed
        page: stored on the page for the reading."""
        add = [[int(x), int(y), int(x + w), int(y + h)] for x, y, w, h in self.added]
        rem = [[int(x0), int(y0), int(x1), int(y1)] for _, x0, y0, x1, y1 in self._removed_boxes()]
        return self._page, add, rem

    def staves(self) -> int:
        return 0
