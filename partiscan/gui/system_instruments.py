"""Instruments present on the systems of a full score. For each system, the instruments it
shows are ticked in score order (number of staves of a divided section or of a harp:
slider 1 to 6); the k-th read staff goes to the k-th ticked instrument. A line connects
each numbered staff on the page to its instrument; the instruments sit opposite their
staves and follow the scrolling of the page (the wheel over the list scrolls the page).
Colours by instrument family; absent instruments folded (click to unfold). Hovering the
space between two instruments shows "+": new instrument inserted at that place; the
pencil edits the instrument. "Apply" changes the score at once. Opened by right-clicking
an instrument name."""
from __future__ import annotations

import re
from contextlib import contextmanager

from PySide6.QtCore import QPointF, QRectF, QSize, QSizeF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSizePolicy, QSlider, QSplitter, QToolButton, QVBoxLayout, QWidget)

from shiboken6 import isValid

from .. import theme
from ..dictionaries import FAMILY_LABELS

MAX_STAVES = 6     # staves of one instrument on a system (divided section)
CARD_X = 26        # left margin of the instruments: end of the lines coming from the page
CARD_H = 34        # height of an instrument
GROUP_FOOT = 34    # below the instruments grouped on one staff: who plays what, ungroup
GROUP_EDGE = 9     # an instrument dropped this near the edge of another one is moved, not grouped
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



class _StateCard(QFrame):
    """State of the displayed page and its reasons, on top of the instruments."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 2, 8, 4)
        lay.setSpacing(10)
        self.badge = QLabel()
        self.badge.setFixedSize(30, 30)
        lay.addWidget(self.badge, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.name = QLabel("")
        self.name.setStyleSheet(f"color:{theme.colors()['text']};font-size:13px;font-weight:600;")
        self.why = QLabel("")
        self.why.setObjectName("subtitle")
        self.why.setWordWrap(True)
        col.addWidget(self.name)
        col.addWidget(self.why)
        lay.addLayout(col, 1)
        self.hide()

    def set_state(self, delegate, st):
        from .pages_panel import legend_pixmap
        from ..i18n import tr
        self.setVisible(st is not None)
        if st is None:
            return
        self.badge.setPixmap(legend_pixmap(delegate, st.key, count=st.count))
        self.name.setText(st.label)
        self.why.setText("\n".join(tr(r) for r in st.reasons[:4]))
        self.why.setVisible(bool(st.reasons))


class _Slider(QSlider):
    """Slider ignores the wheel while it does not have focus (the list scrolls)."""

    def wheelEvent(self, ev):  # noqa: N802
        if self.hasFocus():
            super().wheelEvent(ev)
        else:
            ev.ignore()


def _with_key(shown: str, obj) -> str:
    """Name of the card followed by the key of the instrument ("Cor en Sol 1.2"), the key used to
    transpose (seen at once when it is wrong)."""
    if obj is None:
        return shown
    try:
        from ..i18n import tr
        from ..i18n_instruments import ui_key
        from ..tones import keys_shown
        kys = keys_shown(obj)
    except Exception:  # noqa: BLE001
        return shown
    if not kys:
        return shown
    shown = tr(shown)   # before the key: "Clarinette in A" would no longer be translated
    k_ = tr("en #").replace("#", " / ".join(ui_key(x) for x in kys))   # (several keys: "Cor en Mi♭ / Sol")
    num = (getattr(obj, "number", "") or "").strip()
    if num and shown.endswith(" " + num):
        return f"{shown[:-len(num) - 1]} {k_} {num}"
    return f"{shown} {k_}"


class _NewName(str):
    """Name of an instrument to create, with the settings chosen in the Instrument window (.settings)."""
    settings = None


class _Member:
    """Instruments grouped on one staff: the host has the staff, its guests have none."""
    host = None      # card of the instrument whose staff this one shares
    guests = ()      # cards of the instruments that share the staff of this one
    split = False    # host: the upper voice for the first instrument, the lower one for the other

    def grouped(self) -> bool:
        return self.host is not None or bool(self.guests)

    def _show_grouped(self) -> bool:
        """Staff settings hidden while the instrument is grouped. Returns whether it is."""
        g = self.grouped()
        self.cb.setVisible(not g and not getattr(self.parent(), "show_all", False))
        if g:
            self.slider.hide()
            self.count_l.setText("même portée")
        return g


class _Card(_Member, QFrame):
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
        self.slider.setRange(1, max(MAX_STAVES, count))   # (a page read with more keeps them)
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
        shown = _with_key(shown, getattr(self, "obj", None))
        self.name_l.setText(shown + ("  · nouveau" if self.new else ""))
        sub = f"lu : {self.lu}" if self.lu else ("créé à la relecture de la page" if self.new else "")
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
        self.slider.setMaximum(max(MAX_STAVES, n))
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
        on = self._show_grouped() or on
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


def _shown_name(card) -> str:
    """Name of an instrument as its card shows it (interface language), with its section number."""
    from ..i18n import tr
    lab = getattr(card, "name_l", None) if getattr(card, "spec", None) is not None else None
    return (lab.text() if lab is not None else "") or tr(card.name)


def place_owners(owners: list, near: list) -> list:
    """Fewer staves assigned than staves on the system: which staves are left without an instrument (None). owners:
    instrument of each assigned staff, in order; near: instrument proposed for each staff of the system (None: name
    unknown to the list). Each instrument stays opposite the staves proposed for it, as far as the order allows."""
    n, t = len(near), len(owners)
    if t >= n:
        return list(owners)
    best = [[0] * (t + 1) for _ in range(n + 1)]   # best[k][j]: staves k… receive the instruments j…
    for k in range(n - 1, -1, -1):
        for j in range(t, -1, -1):
            if t - j > n - k:
                best[k][j] = -n
                continue
            take = best[k + 1][j + 1] + (owners[j] == near[k]) if j < t else -n
            best[k][j] = max(take, best[k + 1][j] if t - j <= n - k - 1 else -n)
    out, j = [], 0
    for k in range(n):
        if j < t and best[k + 1][j + 1] + (owners[j] == near[k]) == best[k][j]:
            out.append(owners[j])
            j += 1
        else:
            out.append(None)
    return out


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
        from ..i18n import tr
        names = ", ".join(_shown_name(c) for c in cards)
        self.text = ("▾  " + (tr(f"Replier les {n} instruments absents") if n > 1 else tr("Replier l'instrument absent"))
                     if opened else "▸  " + tr(f"{n} absent(s) :") + f" {names}")
        self.setToolTip("Cliquer pour replier" if opened else f"Cliquer pour afficher : {names}")
        self.dots = [c.color for c in cards][:12]

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        fm = QFontMetrics(self.lbl.font())
        self.lbl.setText(fm.elidedText(self.text, Qt.ElideRight, max(40, self.lbl.width())))

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self.clicked.emit()


class _GroupBox(QFrame):
    """Frame around the instruments grouped on one staff, with who plays what and "Ungroup" below them."""

    def __init__(self, host, on_split, on_ungroup, parent=None):
        super().__init__(parent)
        self.setObjectName("group")
        self.setStyleSheet(f"QFrame#group {{ background: transparent; border: 2px solid {host.color}; "
                           "border-radius: 10px; }")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 8, 4)
        lay.setSpacing(6)
        two = len(host.guests) == 1
        lay.addWidget(self._dim("Notes :"), 0, Qt.AlignBottom)
        self.all_b = self._button("Tout aux deux" if two else "Tout à tous",
                                  "Chaque instrument joue toutes les notes de la portée")
        self.split_b = self._button("Haut / bas", "La voix du haut pour le premier instrument, celle du bas pour le "
                                    "dernier ; une note seule est jouée par tous")
        for b, v in ((self.all_b, False), (self.split_b, True)):
            b.setCheckable(True)
            b.setChecked(host.split == v)
            b.clicked.connect(lambda _=False, v_=v: on_split(host, v_))
            lay.addWidget(b, 0, Qt.AlignBottom)
        lay.addStretch(1)
        self.off_b = self._button("Dégrouper", "Une portée par instrument de nouveau : la portée reste à "
                                  "l'instrument qui la porte, l'autre est absent de ce système")
        self.off_b.clicked.connect(lambda: on_ungroup(host))
        lay.addWidget(self.off_b, 0, Qt.AlignBottom)

    @staticmethod
    def _dim(text):
        w = QLabel(text)
        w.setObjectName("foldtext")
        w.setFixedHeight(24)
        return w

    @staticmethod
    def _button(text, tip):
        b = QToolButton()
        b.setText(text)
        b.setToolTip(tip)
        b.setFixedHeight(24)
        c = theme.colors()
        b.setStyleSheet(f"QToolButton {{ border: 1px solid {c['border']}; border-radius: 6px; padding: 0 8px; "
                        f"background: {c['base']}; color: {c['text']}; }}"
                        f"QToolButton:hover {{ background: {c['button_hover']}; }}"
                        f"QToolButton:checked {{ background: {theme.accent()}; border-color: {theme.accent()}; "
                        "color: white; }")
        return b


class _Map(QWidget):
    """Instruments placed opposite their staves on the page; insertion on hover."""
    insert = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.cards: list[_Card] = []
        self.n_staves = 0
        self.near = None        # preview: instrument (card) proposed for each staff, None if its name is not in the list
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
        self.stacked = {}       # id(card) → (box, y, height) of its group
        self.drop_y = None      # insertion line during the move
        self.drop_card = None   # instrument the moved one would be grouped with
        self.boxes = {}         # key → _GroupBox
        self.on_split = self.on_ungroup = lambda *_a: None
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
            c.cb.setVisible(not self.show_all and not c.grouped())
        self.off = 0.0
        self._sig = None
        self.relayout()

    def owners(self) -> list:
        out = []
        for r, c in enumerate(self.cards):
            out += [r] * c.count()
        if self.near and len(self.near) == self.n_staves and len(out) < self.n_staves:
            ranks = {id(c): r for r, c in enumerate(self.cards)}
            return place_owners(out, [ranks.get(id(c)) for c in self.near])
        return out

    def _fold(self, run, opened):
        key = (tuple(id(c) for c in run), opened)
        f = self.folds.get(key)
        if f is None:
            f = _Fold(run, opened, self)
            f.clicked.connect(lambda r=run, o=opened: self._toggle_fold(r, o))
            self.folds[key] = f
        return key, f

    def _box(self, host):
        key = (id(host), tuple(id(g) for g in host.guests), host.split, host.color)
        b = self.boxes.get(key)
        if b is None:
            b = self.boxes[key] = _GroupBox(host, lambda h, v: self.on_split(h, v), lambda h: self.on_ungroup(h), self)
        return key, b

    def members(self, host) -> list:
        """Instruments of a group, in the order of the score."""
        return [c for c in self.cards if c is host or c in host.guests]

    def _toggle_fold(self, run, opened):
        ids = {id(c) for c in run}
        self.opened = (self.opened - ids) if opened else (self.opened | ids)
        self._sig = None
        self.relayout()

    def relayout(self, force: bool = True):
        ys = self.staff_y() if self.staff_y else None
        owners = self.owners()
        groups = tuple((id(c), c.split) + tuple(id(g) for g in c.guests) for c in self.cards if c.guests)
        sig = (tuple(round(y) for y in ys) if ys else None, tuple(owners), frozenset(self.opened),
               len(self.cards), self.width(), self.height(), round(self.off), self.show_all, groups)
        if not force and sig == self._sig:
            return
        self._sig = sig
        # elements in order: ticked instruments, absent ones folded (or unfolded)
        seq = []   # (widget, height, rank of the 1st instrument, wanted y or None)
        used_folds, used_boxes = set(), set()
        stacked = {}   # id(group box) → its instruments
        r = 0
        while r < len(self.cards):
            c = self.cards[r]
            if c.host is not None:   # (placed with the instrument whose staff it shares)
                r += 1
                continue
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
                if c.guests:
                    key, box = self._box(c)
                    used_boxes.add(key)
                    stacked[id(box)] = self.members(c)
                    h = CARD_H * len(stacked[id(box)]) + GROUP_FOOT + 6
                    seq.append((box, h, r, None if want is None else want + CARD_H / 2 - (h - GROUP_FOOT) / 2))
                else:
                    seq.append((c, CARD_H, r, want))
                r += 1
                continue
            r2 = r
            while r2 < len(self.cards) and not self.cards[r2].count():
                r2 += 1
            run = [x for x in self.cards[r:r2] if x.host is None]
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
        for key in list(self.boxes):
            if key not in used_boxes:
                b = self.boxes.pop(key)
                b.hide()
                b.deleteLater()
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
        # group at the bottom of the list: seen with its settings, whatever the height of its staff
        if ys and used_boxes:
            low = self.height() - 4.0
            for i in range(len(seq) - 1, -1, -1):
                if seq[i][3] is None and i == len(seq) - 1 and len(seq) > 1:
                    low = max(low, self.height() - 4.0 + seq[i][1] + MIN_GAP)   # (folded ones below: scrolled to)
                shift = ys_[i] + seq[i][1] - low
                if shift <= 0 or ys_[i] > self.height():
                    break
                ys_[i] -= shift
                low = ys_[i] - MIN_GAP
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
            for j, x in enumerate(stacked.get(id(wd), ())):
                if x is not self.dragging:
                    x.setGeometry(CARD_X + 3, int(y) + 3 + j * CARD_H, w - CARD_X - 10, CARD_H)
                    x.raise_()
                x.show()
        self.stacked = {id(x): (wd, y, h) for wd, y, h, rr in self.items for x in stacked.get(id(wd), ())}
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
        pos = self._tops()
        for k in range(min(self.n_staves, len(owners))):
            r = owners[k]
            if r is None:
                continue
            grp = owners.count(r)
            j = k - owners.index(r)
            c = self.cards[r]
            y0 = pos.get(id(c))
            if y0 is not None:
                self.links.append((k, r, y0 + CARD_H / 2 + (j - (grp - 1) / 2) * 7))
        self.unassigned = [str(k + 1) for k in range(self.n_staves) if k >= len(owners) or owners[k] is None]
        self.extra = owners[self.n_staves:]
        if self.hover_card is not None:
            self.set_hover_card(self.hover_card)
        self.update()

    def _tops(self) -> dict:
        """{id(card): y}: where the line of its staff arrives, less half a card (middle of a group)."""
        pos = {id(wd): y for wd, y, h, rr in self.items}
        pos.update({i: y + (h - GROUP_FOOT) / 2 - CARD_H / 2 for i, (_b, y, h) in self.stacked.items()})
        return pos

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
        pos = self._tops()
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
        if self.drop_card is not None:
            _b, y, h = self._zone(self.drop_card)
            acc = QColor(theme.accent())
            p.setPen(QPen(acc, 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(CARD_X - 3, y - 3, self.width() - CARD_X + 1, h + 6), 10, 10)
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

    def _zone(self, card) -> tuple:
        """(widget, y, height) of a card in the list, or of its group."""
        if id(card) in self.stacked:
            return self.stacked[id(card)]
        return next(((wd, y, h) for wd, y, h, _r in self.items if wd is card), (card, card.y(), card.height()))

    def group_target(self, y: float, moved):
        """Instrument whose staff the moved one would share if it were dropped at y, or None: one of the two must
        have a staff."""
        if self.show_all or self.n_staves <= 0:
            return None
        for c in self.cards:
            if c is moved or c.host is not None or (moved.grouped() and c in (moved.host, *moved.guests)) or \
                    not (c.count() or moved.count()) or c.isHidden():
                continue
            _w, y0, h = self._zone(c)
            if y0 + GROUP_EDGE <= y <= y0 + h - GROUP_EDGE:
                return c
        return None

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
        self._drawn = None   # state() of the last drawing asked by follow()

    def state(self):
        """Everything paintEvent draws from: same state, same drawing."""
        d = self.dlg
        mp, vw = d.map, d.viewer
        ov = getattr(d, "overview", None)
        if (ov is not None and ov.isVisible()) or not hasattr(vw, "mark_anchor"):
            return ()   # nothing drawn
        vp = vw.view.viewport()
        return (vp.mapTo(d, vp.rect().topLeft()), vp.size(), mp.mapTo(d, mp.rect().topLeft()), mp.size(),
                mp.cards.index(mp.hover_card) if mp.hover_card in mp.cards else -1,
                [(k, y, r, mp.cards[r].color) for k, r, y in mp.links],
                [vw.mark_anchor(str(k + 1)) for k in range(mp.n_staves)],
                [(vw.box_anchor(b), y) for b, y in d.removed_links()], d.unread_ranks())

    def follow(self):
        """Redrawn only if something moved or changed: this overlay covers the whole window, and drawing it again
        draws everything under it."""
        s = self.state()
        if s != self._drawn:
            self._drawn = s
            self.update()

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

        def line(pa, chip, y, col, on, dashed):
            """Staff → instrument. Dashed: not read yet, or deleted; pale: one end is off the screen."""
            p1 = QPointF(mrect.left(), mrect.top() + y)
            inside = vrect.top() <= pa.y() <= vrect.bottom() and mrect.top() <= p1.y() <= mrect.bottom()
            p0 = QPointF(chip.right(), min(max(pa.y(), vrect.top()), vrect.bottom()))
            c2 = QColor(col)
            c2.setAlpha(255 if on else (200 if inside else 60))
            p.setPen(QPen(c2, 3 if on else 2, Qt.DashLine if dashed else Qt.SolidLine))
            p.setBrush(Qt.NoBrush)
            dx = max(30.0, (p1.x() - p0.x()) * 0.5)
            path = QPainterPath(p0)
            path.cubicTo(QPointF(p0.x() + dx, p0.y()), QPointF(p1.x() - dx, p1.y()), p1)
            p.drawPath(path)

        # deleted staves: dashed grey line to the instrument they had
        for b, y in d.removed_links():
            pa = QPointF(vp.mapTo(d, vw.box_anchor(b)))
            x = min(pa.x(), vrect.right() - 4)
            line(pa, QRectF(x - 26, pa.y() - 10, 26, 20), y, QColor(140, 145, 152), False, True)
        unread = d.unread_ranks()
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
                line(pa, chip, y, col, r == hl, k in unread)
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
    QLabel#title {{ font-size: 20px; font-weight: 600; color: {c['text']}; }}
    QLabel#subtitle, QLabel#help {{ color: {c['dim']}; }}
    QFrame#panel {{ background: {c['base']}; border: 1px solid {c['border']}; border-radius: 12px; }}
    QLabel#section {{ font-size: 15px; font-weight: 600; color: {c['text']}; }}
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
    apply(k, rows, **staves) → error message or ""; edit(part): edit the instrument (name,
    transposition); copy(k, rows, scope) → (error, number of systems).

    No "Apply" button: a change is applied as soon as as many staves are assigned as the system has.
    The changes made on a system until it is left are one single undo step (kept by the window that
    opens the panel). While the number does not match, nothing is applied: the ticks are kept (keep)
    and found again when coming back to the system (kept)."""

    AUTO_MS = 250   # several ticks in a row, a slider dragged: applied once
    own_window = False   # opened as a window: "Next system" is already below the page

    def __init__(self, parent, systems: list, start: int, info, apply, viewer, instrument_names=None,
                 edit=None, page_of=None, delete=None, copy=None, parts=None, keep=None, kept=None, left=None,
                 reach=None):
        super().__init__(parent)
        self.copy_fn = copy      # result copied to similar systems
        self.reach_fn = reach    # how many systems a copy would reach ({"page", "after", "all"})
        self.parts_fn = parts    # instruments of the score as they are now (an undo replaces them)
        self.keep_fn, self.kept_fn = keep, kept
        self.left_fn = left      # system left: its undo step is closed
        self.on_applied = None   # called after each application (overview)
        # instruments grouped on one staff: other systems like this one, group them, name of a staff
        self.alike_fn = self.group_fn = self.staff_name = None
        self.cur_range = lambda k: self.systems[k]
        self.only_groups = False   # the last change only grouped or ungrouped instruments
        self.followed = 0        # following systems that took the change too
        self.manual0 = []        # staves drawn by hand already stored on the page
        self._forced = None
        self._auto = QTimer(self)
        self._auto.setSingleShot(True)
        self._auto.setInterval(self.AUTO_MS)
        self._auto.timeout.connect(self.flush)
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
        # every colour of the list: the six families (voices included) and the instruments not identified
        legend = QLabel("  ".join([f'<span style="color:{col}">●</span> {FAMILY_LABELS[fam]}'
                                   for fam, col in FAMILY_COLORS.items()]
                                  + [f'<span style="color:{OTHER}">●</span> Autres']))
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
        self.state_card = _StateCard()
        rl.addWidget(self.state_card)
        rl.addWidget(help_)
        self.map = _Map()
        self.map.insert.connect(self._new_instrument)
        self.map.on_split, self.map.on_ungroup = self.set_split, self.ungroup
        self.map.on_hover = lambda nums: self.viewer.highlight(nums) if hasattr(self.viewer, "highlight") else None
        self.map.staff_y = self._staff_ys
        self.map.scroll_page = self._scroll_page
        rl.addWidget(self.map, 1)
        # what was done on this system, offered to the similar ones; next system
        from PySide6.QtWidgets import QWidget as _QW
        self.page_all = _QW()
        prow = QHBoxLayout(self.page_all)
        prow.setContentsMargins(14, 4, 4, 0)
        prow.setSpacing(8)
        self.also = QLabel("")
        self.also.setObjectName("subtitle")
        self.also.setWordWrap(True)
        self.also.setTextFormat(Qt.RichText)
        self.also.setTextInteractionFlags(Qt.LinksAccessibleByMouse | Qt.LinksAccessibleByKeyboard)
        self.also.setToolTip("Copier les instruments de ce système sur d'autres systèmes qui ont autant de portées. "
                             "Ctrl+Z annule la copie seule.")
        self.also.linkActivated.connect(self.copy_to)
        prow.addWidget(self.also, 1)
        rl.addWidget(self.page_all)
        self._help = help_
        help_.hide()   # (lighter interface: help in the tooltip)
        self.map.setToolTip(help_.text().replace("<br>", "\n").replace("<b>", "").replace("</b>", ""))
        split.addWidget(right)
        self._right = right
        # fixed width: the page takes the rest (large screen)
        right.setMinimumWidth(460)
        right.setMaximumWidth(600)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1000, 560])
        lay.addWidget(split, 1)

        bb = QHBoxLayout()
        close = QPushButton("Fermer")
        close.setObjectName("ghost")
        close.clicked.connect(self._close)
        bb.addWidget(close)
        bb.addStretch(1)
        # (before reading only: "Validate and read")
        self.apply_next_b = QPushButton("Valider et lire")
        self.apply_next_b.setObjectName("primary")
        self.apply_next_b.setIcon(_ic("next", "#ffffff"))
        self.apply_next_b.setLayoutDirection(Qt.RightToLeft)
        self.apply_next_b.clicked.connect(lambda: self._apply())
        self.apply_next_b.setDefault(True)
        bb.addWidget(self.apply_next_b)
        lay.addLayout(bb)
        self.apply_next_b.hide()
        self.added = []        # staves added by hand: [x, y, w, h] (page coordinates)
        self._also_done = set()
        self._removed_cards = {}   # deleted staff → card of the instrument it had
        self.removed = []      # detected staves deleted by hand: (x, y, w, h)
        self.moved = []        # among them: staves put in another system on the page (not deleted)
        self._drag = None
        viewer.view.viewport().installEventFilter(self)
        viewer.view.installEventFilter(self)   # Esc: end of the "add a staff" tool
        for b in (self.prev_sys, self.next_sys, self.apply_next_b, close, self.add_staff):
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
        self.links.follow()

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
        try:
            pw = vw.item.boundingRect().width() or 1
        except RuntimeError:   # page redrawn meanwhile: framed again when it is shown
            return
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
    def show_position(self):
        """Rank of the system among those of the score."""
        self.pos_lbl.setText(f"Système {self.k + 1} / {len(self.systems)}")
        self.prev_sys.setEnabled(self.k > 0)
        self.next_sys.setEnabled(self.k < len(self.systems) - 1)

    def _load(self):
        d = self.info(self.k)
        self.n_staves = d["n_staves"]
        self.head.setText(d["title"])
        self.sub.setText(f"{d['n_staves']} portée(s) lue(s) sur ce système")
        self.show_position()
        self.same = {"page": d["same"], "after": d.get("same_after", 0), "all": d.get("same_all", 0)}
        self.followed = 0
        self.also.setText("")
        self._auto.stop()
        mk = getattr(self.viewer, "_marks", (-1, [], None))
        self._mpage, self._base = mk[0], [tuple(m[:4]) for m in mk[1]]
        self.added = []
        self.removed = []
        self._removed_cards = {}
        self.moved = []
        if hasattr(self, "add_staff"):
            self.add_staff.setChecked(False)
            self.add_staff.setEnabled(bool(self._base))
        cards = [self._card(obj, name, count, lu) for obj, name, count, lu in d["rows"]]
        self.rows = [[c.obj, c] for c in cards]
        self._show_groups([[self._card_of(h), [self._card_of(g) for g in gs], sp]
                           for h, gs, sp in d.get("groups") or []])
        self.map.opened = set()
        self.map.set_cards(cards, self.n_staves)
        # staves read without instrument (no measures): numbered with the others, to assign by hand
        self._unread = [tuple(float(v) for v in b) for b in (d.get("unread") or [])]
        # staves drawn by hand on the page since its reading: shown until it is read again
        self.manual0 = [tuple(float(v) for v in b) for b in (d.get("manual") or [])]
        self._forced = d.get("forced")
        if (self._unread or self.manual0) and self._base:
            self.added = [list(b) for b in self._unread + self.manual0]
            self._compose()
            self._use_forced()
        self.dirty = False
        self._update()
        st_ = self.kept_fn(self.k) if self.kept_fn is not None else None
        if st_ is not None:
            self.set_state(*st_)
            self.sub.setText(self.sub.text() + "  ·  portées mal attribuées, à compléter")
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
        if obj is not None:
            c.set_name(name)   # (custom label, key of the instrument)
        c.drag.connect(self._card_drag)
        c.changed.connect(self._changed)
        c.hovered.connect(self.map.set_hover_card)
        c.edit.connect(self._edit)
        c.remove.connect(self._delete)
        if obj is not None and getattr(self, "delete_fn", None) is not None:
            c.del_b.show()
        self._menu_setup(c)
        return c

    # ---------------------------------------------- instruments grouped on one staff
    def _card_of(self, obj):
        return next((c for o, c in self.rows if o is obj), None)

    def _show_groups(self, groups):
        """groups: [[card of the host, cards of its guests, split]]; every other instrument has its own staff."""
        for _o, c in self.rows:
            c.host, c.guests, c.split = None, [], False
        for h, gs, sp in groups:
            gs = [g for g in gs if g is not None and g is not h and not g.count()]
            if h is None or not h.count() or not gs:
                continue
            h.guests, h.split = gs, bool(sp)
            for g in gs:
                g.host = h
        for _o, c in self.rows:
            c._refresh()

    def groups_now(self) -> list:
        """[[card of the host, cards of its guests, split]]."""
        return [[c, list(c.guests), c.split] for _o, c in self.rows if c.guests]

    def _tidy_groups(self):
        """An instrument that has received a staff of its own, or removed from the list, leaves its group."""
        there = {id(c) for _o, c in self.rows}
        self._show_groups([[h, [g for g in gs if id(g) in there], sp] for h, gs, sp in self.groups_now()])

    def groups_out(self) -> list:
        """[(rank of the host, ranks of its guests, split)], ranks in rows_out()."""
        rank = {id(c): k for k, (_o, c) in enumerate(self.rows)}
        return [(rank[id(h)], sorted(rank[id(g)] for g in gs), sp) for h, gs, sp in self.groups_now()]

    def group_cards(self, card, target, split: bool = False):
        """The two instruments (or their groups) share one staff: that of target, or that of card if target has
        none."""
        target, card = target.host or target, card
        if not target.count():
            target, card = card.host or card, target
        if not target.count() or card is target or card in target.guests:
            return
        self._leave_group(card)
        with_ = [card, *card.guests]
        for c in with_:
            c.blockSignals(True)
            try:
                c.host, c.guests = None, []
                c.set_count(0)
            finally:
                c.blockSignals(False)
        self._show_groups([g for g in self.groups_now() if g[0] is not target]
                          + [[target, [*target.guests, *with_], split or target.split]])
        self._groups_changed()

    def _leave_group(self, card):
        h = card.host
        if h is not None:
            self._show_groups([[a, [g for g in gs if g is not card], sp] for a, gs, sp in self.groups_now()])

    def ungroup(self, card):
        """A guest leaves its group, absent from the system; the instrument that has the staff: end of the
        group."""
        if not card.grouped():
            return
        if card.host is not None:
            self._leave_group(card)
        else:
            self._show_groups([g for g in self.groups_now() if g[0] is not card])
        self._groups_changed()

    def set_split(self, card, on: bool):
        h = card.host or card
        if h.guests:
            h.split = bool(on)
            self._groups_changed()

    def _alike(self, card, grouped: bool = False) -> list:
        """Other systems where the group of the card can be made too (grouped: where it is)."""
        h = card.host or card
        if self.alike_fn is None or not h.guests or h.obj is None or any(g.obj is None for g in h.guests):
            return []
        return self.alike_fn(self.k, h.obj, [g.obj for g in h.guests], grouped)

    def group_alike(self, card, on: bool = True):
        """The group of the card made, or undone, on the other systems where its staff has the same name."""
        if not self.flush():
            return
        h = card.host or card
        ranges, args = self._alike(card, grouped=not on), (h.obj, [g.obj for g in h.guests], h.split)
        if not on:
            ranges = [*ranges, self.cur_range(self.k)]
        if ranges:
            self.group_fn(ranges, *args, on)
            self._load()

    def _groups_changed(self):
        self.map.opened -= {id(c) for _o, c in self.rows if c.grouped()}
        self._changed()

    def _group_menu(self, m, card):
        """Right-click on an instrument: groups."""
        h = card.host or card
        if card.grouped():
            for txt, v in (("Toutes les notes à tous les instruments du groupe", False),
                           ("Voix du haut / voix du bas", True)):
                a = m.addAction(txt, lambda v_=v: self.set_split(h, v_))
                a.setCheckable(True)
                a.setChecked(h.split == v)
            m.addAction("Dégrouper", lambda: self.ungroup(card))
            if not self.dirty:
                n = len(self._alike(card))
                if n:
                    m.addAction(f"Grouper aussi partout où la portée s'appelle « {self.staff_name(self.k, h.obj)} » "
                                f"({n})", lambda: self.group_alike(card))
                n = len(self._alike(card, grouped=True))
                if n:
                    m.addAction(f"Dégrouper sur les {n + 1} systèmes groupés", lambda: self.group_alike(card, False))
        else:
            sub = m.addMenu("Grouper sur la même portée que")
            for _o, c in self.rows:
                if c is not card and c.host is None and (c.count() or card.count()):
                    sub.addAction(" / ".join(self._card_label(x) for x in self.map.members(c)),
                                  lambda c_=c: self.group_cards(card, c_))
            sub.setEnabled(bool(sub.actions()))
        m.addSeparator()

    def _menu_setup(self, c):
        """Right-click on an instrument: replace it by an absent instrument, edit it."""
        c.setContextMenuPolicy(Qt.CustomContextMenu)
        c.customContextMenuRequested.connect(lambda pos, c_=c: self._card_menu(c_, pos))

    @staticmethod
    def _card_label(c) -> str:
        nl = getattr(c, "name_l", None)
        txt = nl.text() if nl is not None else ""
        return (txt.replace("  · nouveau", "").strip() or getattr(c, "name", "") or "Instrument")

    def _card_menu(self, card, pos):
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        n = card.count()
        absent = [c for _o, c in self.rows if c is not card and not c.count()]
        sub = m.addMenu("Remplacer par un instrument absent")
        for c in absent:
            sub.addAction(self._card_label(c), lambda c_=c: self._replace_by(card, c_))
        sub.setEnabled(bool(absent) and n > 0)
        if not n:
            sub.setToolTip("Instrument absent de ce système")
        m.addSeparator()
        if not self.map.show_all:
            self._group_menu(m, card)
        m.addAction("Modifier l'instrument…", lambda: self._edit(card))
        m.exec(card.mapToGlobal(pos))

    def _replace_by(self, card, other):
        """The staves of card go to the absent instrument other, put at its place in the list (the k-th staff
        goes to the k-th ticked instrument)."""
        n = card.count()
        if n <= 0 or other.count():
            return
        row_o = next((r for r in self.rows if r[1] is other), None)
        if row_o is None:
            return
        self.rows.remove(row_o)
        at = next(i for i, r in enumerate(self.rows) if r[1] is card)
        self.rows.insert(at, row_o)
        other.set_count(n)
        card.set_count(0)
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()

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
        self.leave()
        if self.delete_fn(card.obj):
            self._load()

    def _go(self, k: int):
        if not (0 <= k < len(self.systems)):
            return
        self.leave()
        self.k = k
        self._load()

    def _close(self):
        self.leave()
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
        mv = set(map(tuple, getattr(self, "moved", []) or []))
        return [(self._mpage, x, y, x + w, y + h) for x, y, w, h in self.removed if (x, y, w, h) not in mv]

    def removed_links(self) -> list:
        """Deleted staves whose instrument is known: [((x, y, w, h), y of the instrument in the list)]."""
        mv = set(map(tuple, getattr(self, "moved", []) or []))
        ys = {id(wd): y for wd, y, h, rr in self.map.items}
        out = []
        for b, c in self._removed_cards.items():
            if b not in self.removed or b in mv or c not in self.map.cards:
                continue
            y = ys.get(id(c))
            if y is None:   # instrument folded with the absent ones: the line goes to its group
                r = self.map.cards.index(c)
                fold = max(((rr, y0) for wd, y0, h, rr in self.map.items if isinstance(wd, _Fold) and rr <= r),
                           default=None)
                if fold is None:
                    continue
                y = fold[1] + FOLD_H / 2 - CARD_H / 2
            out.append((b, y + CARD_H / 2))
        return out

    def unread_ranks(self) -> set:
        """Ranks of the staves shown whose notes are not read yet (staff drawn by hand, page not read)."""
        return {k for k, m in enumerate(self._all_staves()) if m[4] or not self._page_read()}

    def _page_read(self) -> bool:
        pr = next((p for w in (self.window(), self.parent()) if (p := getattr(w, "project", None)) is not None), None)
        pages = getattr(pr, "pages", None) or []
        return not (0 <= self._mpage < len(pages)) or bool(getattr(pages[self._mpage], "read", False))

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
        unread_ = set(getattr(self, "_unread", None) or [])
        n_un = sum(1 for a in self.added if tuple(float(v) for v in a) in unread_)
        n_add, n_rem = len(self.added) - n_un, len(self.removed)
        from ..i18n import tr
        self.sub.setText(" ".join([tr(f"{len(self._base)} portée(s) lue(s) sur ce système")]
                                  + ([tr(f"+ {n_un} sans instrument")] if n_un else [])
                                  + ([tr(f"+ {n_add} ajoutée(s) à la main")] if n_add else [])
                                  + ([tr(f"− {n_rem} supprimée(s)")] if n_rem else [])))
        self._update()

    def drop_staff(self, b, moved: bool = False) -> bool:
        """Staff (x, y, w, h) of the system deleted: no instrument can be linked to it, its
        instrument loses a staff. False if not possible (last staff of the system). moved: staff put in
        another system by the systems of the page (detached, not deleted)."""
        b = tuple(b)
        if b in self.removed or b not in [tuple(x) for x in self._base] \
                or len(self._base) - len(self.removed) <= 1:
            return False
        if moved:
            self.moved = list(getattr(self, "moved", [])) + [b]
        owners_old = self.map.owners()
        old = [m[:4] for m in self._all_staves()]
        k = old.index(b) if b in old else -1
        self.removed.append(b)
        was = self.dirty
        self._compose()
        # its instrument loses a staff (the count stays correct)
        if 0 <= k < len(owners_old) and owners_old[k] is not None:
            c = self.rows[owners_old[k]][1]
            self._removed_cards[b] = c
            c.set_count(max(0, c.count() - 1))
        self._use_forced()
        self._structure_changed(was)
        return True

    def _structure_changed(self, was_dirty: bool):
        """Staff deleted or read again. By the systems tools of the page: already stored on the page (their own
        undo step), nothing to apply here unless instruments were being changed."""
        if hasattr(self, "systems_layer") and not was_dirty:
            self.dirty = False
            self._auto.stop()
            self._update()
        else:
            self._changed()

    def _use_forced(self):
        """System whose staves changed since the reading: instruments already chosen for its next reading."""
        names = self._forced
        if not names or not (self.added or self.removed) or len(names) != self.n_staves:
            return
        cards = {}
        for obj, c in self.rows:
            cards.setdefault(obj.full_name() if hasattr(obj, "full_name") else c.name, []).append(c)
        want, last = {}, {}
        for nm in names:   # ("+name": one more staff of the instrument just above; same name twice: two instruments)
            key = nm[1:] if nm.startswith("+") else nm
            free = cards.get(key) or []
            c = last.get(key) if nm.startswith("+") or (not free and key in last) else (free.pop(0) if free else None)
            if c is None:
                return
            last[key] = c
            want[id(c)] = want.get(id(c), 0) + 1
        for _o, c in self.rows:
            c.set_count(want.get(id(c), 0))
        self._update()

    def staff_back(self, mid: float):
        """Staff deleted before the reading of the page, put back: shown among the staves of the system,
        with a likely instrument (it is read with the page)."""
        if not self.flush():
            return
        before = {m[:4] for m in self._all_staves()}
        owners_old = self.map.owners()
        self._load()
        k = next((k for k, m in enumerate(self._all_staves())
                  if m[4] and m[:4] not in before and m[1] <= mid <= m[1] + m[3]), None)
        if k is not None and len(self.map.owners()) < self.n_staves:
            self._propose_for_new_staff(k, owners_old)

    def restore_staff(self, b) -> bool:
        """Deleted staff read again: an instrument is proposed for it."""
        b = tuple(b)
        if b not in self.removed:
            return False
        owners_old = self.map.owners()
        self.removed.remove(b)
        if b in getattr(self, "moved", []):
            self.moved.remove(b)
        was = self.dirty
        self._compose()
        k = [m[:4] for m in self._all_staves()].index(b)
        self._propose_for_new_staff(k, owners_old)
        self._structure_changed(was)
        return True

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
        name = g
        if g == prev_n and nums:
            k_ = max(nums) + 1
            g = dic.display_name(g)
            used = {n_ for o, c in self.rows for n_ in (c.name, o.full_name() if hasattr(o, "full_name") else "")}
            while f"{g} {k_}" in used:
                k_ += 1
            name = f"{g} {k_}"
        else:
            name = dic.display_name(name)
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
                owners_old = self.map.owners()
                box = tuple(self.added[hit[0]])
                k_ = next((i for i, m in enumerate(self._all_staves()) if m[4] and m[:4] == box), -1)
                self.added.pop(hit[0])
                self._compose()
                if 0 <= k_ < len(owners_old) and owners_old[k_] is not None:   # its instrument loses the staff
                    c = self.rows[owners_old[k_]][1]
                    c.set_count(max(0, c.count() - 1))
                self._changed()
                return True
            b = self._hit_base(self._scene(ev))
            if b is not None:
                # staff detected by mistake: deleted (or restored)
                if b in self.removed:
                    self.restore_staff(b)
                else:
                    self.drop_staff(b)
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
                self._changed()   # (staff moved or resized)
            self._drag = None
            return True
        if t == QEvent.MouseMove and self._drag is None and not self.add_staff.isChecked():
            hit = self._hit_added(self._scene(ev))
            obj.setCursor(Qt.ArrowCursor if hit is None else
                          (Qt.SizeVerCursor if hit[1] == "resize" else Qt.SizeAllCursor))
        return False

    # ----------------------------------------------------------------- lignes
    def _changed(self):
        self._tidy_groups()
        self.dirty = True
        self.also.setText("")
        self._update()
        self._auto.start()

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
            mp.drop_card = mp.group_target(y, card)
            _rr, mp.drop_y = (None, None) if mp.drop_card is not None or self._in_own_group(card, y) else \
                mp.drop_rank(y)
            mp.update()
            return
        # dropped
        rr, _gy = mp.drop_rank(y)
        on, own = mp.group_target(y, card), self._in_own_group(card, y)
        mp.dragging = None
        mp.drop_y = mp.drop_card = None
        if on is not None:   # on another instrument: they share one staff
            self.group_cards(card, on)
            return
        if own or card.grouped():   # out of its group: a staff of its own again (its place in the list stays)
            mp.relayout()
            mp.update()
            if not own:
                self.ungroup(card)
            return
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

    def _in_own_group(self, card, y: float) -> bool:
        if not card.grouped():
            return False
        _b, y0, h = self.map._zone(card)
        return y0 <= y <= y0 + h

    @contextmanager
    def _asking(self):
        """Window of an instrument open over the panel: a page read meanwhile does not build the list again (the
        instrument being set would no longer be in it); the panel follows once the window is closed."""
        self.asking = getattr(self, "asking", 0) + 1
        try:
            yield
        finally:
            self.asking -= 1

    def _ask_new(self, settings=None):
        """Instrument window (same as for an existing instrument) for an instrument to create. Returns
        (name, settings) or None; settings: transposition, label, keys, without key signature."""
        from .dialogs import ask_part
        st = dict(settings or {})
        with self._asking():
            r = ask_part(self, st.get("name", ""), st.get("chromatic", 0), st.get("diatonic", 0), st.get("label", ""),
                         st.get("tones") or None, st.get("no_key", False))
        if not r or not (r[0] or "").strip():
            return None
        nm, c, d, label, tones, no_key = r
        return nm.strip(), {"name": nm.strip(), "chromatic": c, "diatonic": d, "label": label or "",
                            "tones": [dict(t) for t in tones or []], "no_key": bool(no_key)}

    def _new_instrument(self, at: int):
        r = self._ask_new()
        if r is None:
            return
        c = self._card(None, r[0], self._new_count(), "")
        c.new_settings = r[1]
        self.rows.insert(at, [None, c])
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self._changed()

    def _new_count(self) -> int:
        """Added instrument: present on the displayed system (Page view), absent in the overview (to
        tick in the matrix where it plays)."""
        return 0 if self.map.show_all else 1

    def _edit(self, card: _Card):
        if card.obj is None:
            r = self._ask_new(getattr(card, "new_settings", None) or {"name": card.name})
            if r is not None:
                card.new_settings = r[1]
                card.set_name(r[0])
                card.set_color(family_color(r[0]))
                self._changed()
            return
        if self.edit_fn is not None:
            self.leave()   # (the settings of the instrument are an undo step of their own)
            with self._asking():
                self.edit_fn(card.obj)
            if not isValid(self) or not any(c is card for _o, c in self.rows):
                return   # (list built again meanwhile: it already shows the instrument as it is)
            self._take_parts()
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
        self.apply_next_b.setEnabled(okc)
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
            nm = c.name
            if obj is None and getattr(c, "new_settings", None):
                nm = _NewName(nm)
                nm.settings = c.new_settings   # (Instrument window: transposition, label, keys)
            out.append((obj, nm, c.count(), prev))
            if obj is not None:
                prev = obj
        return out

    # ------------------------------------------------- applied without a button
    def counts_ok(self) -> bool:
        return sum(c.count() for _, c in self.rows) == self.n_staves

    def flush(self) -> bool:
        """Changes waiting applied now, if as many staves are assigned as the system has. False if some
        remain (number that does not match, or refused)."""
        self._auto.stop()
        if self.dirty and self.counts_ok():
            self._apply()
        return not self.dirty

    def leave(self):
        """System left (other system, page or mode, window closed): changes applied, or their ticks kept if the
        number of staves does not match."""
        if not self.flush() and self.keep_fn is not None:
            self.keep_fn(self.k, self.state(), self.n_staves)
        self.dirty = False
        self._take_made()
        if self.left_fn is not None:
            self.left_fn()

    def discard(self):
        """Changes waiting forgotten."""
        self._auto.stop()
        self.dirty = False

    def state(self) -> list:
        """Rows of the panel: [(identifier of the part or None, name, settings, staves, rank of the instrument whose
        staff it shares or None, upper / lower voices)]."""
        rank = {id(c): k for k, (_o, c) in enumerate(self.rows)}
        return [(getattr(o, "id", None) if o is not None else None, c.name, getattr(c, "new_settings", None), c.count(),
                 rank.get(id(c.host)), c.split) for o, c in self.rows]

    def set_state(self, rows: list, n_staves: int):
        """Ticks kept when the system was left, found again (nothing if its staves changed since)."""
        by_id = {getattr(o, "id", None): (o, c) for o, c in self.rows if o is not None}
        if n_staves != self.n_staves or any(i is not None and i not in by_id for i, *_ in rows):
            return
        out = []
        for i, name, settings, n, *_g in rows:
            if i is not None:
                o, c = by_id.pop(i)
            else:
                o, c = None, self._card(None, name, n, "")
                c.new_settings = settings
            c.set_count(n)
            out.append([o, c])
        self.rows = out + [[o, c] for o, c in by_id.values()]
        self._show_groups([[h[1], [out[j][1] for j, e in enumerate(rows) if len(e) > 4 and e[4] == k], rows[k][-1]]
                           for k, h in enumerate(out) if any(len(e) > 4 and e[4] == k for e in rows)])
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        self.dirty = True
        self._update()

    def _take_parts(self):
        """Instruments of the list taken again from the score (an undo replaces the objects by copies), and
        those created by the last application."""
        if self.parts_fn is None:
            return
        parts = self.parts_fn()
        by_id = {getattr(p, "id", None): p for p in parts}
        for r in self.rows:
            if r[0] is not None and getattr(r[0], "id", None) in by_id:
                r[0] = r[1].obj = by_id[r[0].id]
        known = {id(r[0]) for r in self.rows if r[0] is not None}
        new = [p for p in parts if id(p) not in known]
        cards = [c for o, c in self.rows if o is None]
        for c, p in zip(cards, new if len(new) == len(cards) else []):
            c.made = p
            c.new = False
            c.set_name(c.name)

    def _take_made(self):
        """System left: its new instruments are now instruments of the score like the others."""
        for r in self.rows:
            p = getattr(r[1], "made", None)
            if r[0] is None and p is not None:
                r[0] = r[1].obj = p

    def _apply(self) -> bool:
        if self.moved:
            # staves put in another system: only the re-read of the page links them to their new system
            self.dirty = False
            return True
        rows = self.rows_out()
        unread = set(getattr(self, "_unread", None) or [])
        if self.added or self.removed:
            # the staves are not those of the reading: everything is stored on the page, for its next reading
            drawn = [b for b in self.added if tuple(float(v) for v in b) not in unread]
            rem = [] if hasattr(self, "systems_layer") else self._removed_boxes()
            err = self.apply_fn(self.k, rows, staves={"added": drawn, "before": list(self.manual0), "removed": rem,
                                                      "page": self._mpage, "n": self.n_staves,
                                                      "count": len(self.added)}, groups=self.groups_out())
        else:
            err = self.apply_fn(self.k, rows, groups=self.groups_out())
        if err:
            QMessageBox.warning(self, "Instruments des systèmes", err)
            self._load()   # (what the score has, again)
            return False
        self.dirty = False
        self._take_parts()
        self._show_also()
        self._update()
        if self.on_applied is not None:
            self.on_applied()
        return True

    def _show_also(self, done: str = ""):
        """"Changed on this system. Also on: …" (done: choice just made)."""
        from ..i18n import tr
        if self.added or self.removed:
            self.also.setText(tr("Noté sur la page, repris à sa relecture (bouton bleu)."))
            return
        if self.copy_fn is None or self.k < 0:
            return
        if self.only_groups and not done:
            # (a group is copied by the name of the staff, not by the place of the system's staves)
            h = next((c for _o, c in self.rows if c.guests), None)
            n = len(self._alike(h)) if h is not None else 0
            link = tr(f"les {n} systèmes où la portée s'appelle « {self.staff_name(self.k, h.obj)} »") if n else ""
            self.also.setText(tr("Modifié sur ce système.")
                              + (f" {tr('Aussi sur :')} <a href='group' style='color:{theme.accent()}'>{link}</a>"
                                 if n else ""))
            return
        if not done and self.reach_fn is not None:
            self.same = self.reach_fn(self.k)
        s = getattr(self, "same", {})
        if done:
            self._also_done |= {"page", "after", "all"} if done == "all" else {done}
        else:
            self._also_done = set()
        out = []
        for key, txt in (("page", f"les {s.get('page', 0)} semblables de cette page"),
                         ("after", f"les {s.get('after', 0)} suivants"),
                         ("all", f"les {s.get('all', 0)} de la partition")):
            n = s.get(key, 0)
            if not n or (key == "all" and n == s.get("after", 0)):
                continue
            if n == 1:
                txt = {"page": "l'autre semblable de cette page", "after": "le suivant",
                       "all": "l'autre de la partition"}[key]
            out.append(f"✓ {tr(txt)}" if key in self._also_done else
                       f"<a href='{key}' style='color:{theme.accent()}'>{tr(txt)}</a>")
        head = tr("Modifié sur ce système.")
        if self.followed:
            head += " " + tr(f"Repris sur {self.followed} système(s) suivant(s).")
        self.also.setText(head + (f" {tr('Aussi sur :')} " + " · ".join(out) if out else ""))

    def copy_to(self, scope: str) -> bool:
        """Instruments of this system copied to the similar systems ("page", "after", "all"): one undo step.
        "group": the group alone, where the staff has the same name."""
        if scope == "group":
            h = next((c for _o, c in self.rows if c.guests), None)
            if h is not None:
                self.group_alike(h)
            return h is not None
        if self.copy_fn is None or not self.flush():
            return False
        self._take_made()
        if self.left_fn is not None:
            self.left_fn()
        err, _n = self.copy_fn(self.k, self.rows_out(), scope, self.groups_out())
        if err:
            QMessageBox.warning(self, "Instruments des systèmes", err)
            return False
        self._take_parts()
        self._show_also(scope)
        if self.on_applied is not None:
            self.on_applied()
        return True


# ====================================================== full-score instruments
class _LayoutCard(_Member, QFrame):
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
        # same card as after the reading: name (label, key, section number) and name read; everything
        # else is set in the Instrument window (pencil).
        self.name_l = QLabel()
        self.name_l.setObjectName("name")
        self.sub_l = QLabel()
        self.sub_l.setObjectName("sub")
        self.sub_l.setMinimumWidth(10)
        self.sub_l.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._sub = f"lu : {', '.join(spec.labels[:2])}" if spec.labels else ""
        hl.addWidget(self.name_l)
        hl.addWidget(self.sub_l, 1)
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
        for w_ in (self.combo, self.num, self.ton):
            w_.hide()
        hl.removeWidget(self.combo)
        hl.removeWidget(self.num)
        hl.removeWidget(self.ton)
        self.count_l = QLabel()
        self.count_l.setObjectName("count")
        self.count_l.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.count_l.setMinimumWidth(56)
        hl.addWidget(self.count_l)
        self.slider = _Slider(Qt.Horizontal)
        self.slider.setRange(1, max(MAX_STAVES, count))   # (a page read with more keeps them)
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
        from .. import dictionaries as dic
        return self.custom_name or dic.display_name(self.instrument) or self.spec.name or "Instrument"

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
        self._show_name()
        self._refresh()

    def _show_name(self):
        """Name as on the cards after the reading: "Florestin (Ténor)", "Cor en Mi♭ / Sol 1"."""
        try:
            from ..i18n_instruments import ui_name
            sp = self.specs()[0]
            nm = ui_name(self.instrument) if self.instrument and not self.custom_name else self.name
            nm = f"{nm} {sp.number}".strip()
            lbl = (self.display_label or "").strip()
            shown = f"{lbl} ({nm})" if lbl and lbl != nm else nm
            shown = _with_key(shown, sp)
        except Exception:  # noqa: BLE001
            shown = self.name
        self.name_l.setText(shown)
        self.name_l.setToolTip(shown)
        fm = QFontMetrics(self.sub_l.font())
        self.sub_l.setText(fm.elidedText(self._sub, Qt.ElideRight, max(40, self.sub_l.width())))
        self.sub_l.setToolTip(self._sub)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        fm = QFontMetrics(self.sub_l.font())
        self.sub_l.setText(fm.elidedText(self._sub, Qt.ElideRight, max(40, self.sub_l.width())))

    def count(self) -> int:
        return self.slider.value() if self.cb.isChecked() else 0

    def set_count(self, n: int):
        self.cb.setChecked(n > 0)
        self.slider.setMaximum(max(MAX_STAVES, n))
        self.slider.setValue(max(1, n))

    def set_color(self, color: str):
        self.color = color
        self._refresh()

    def _refresh(self, hot: bool = False):
        on = self.cb.isChecked()
        self.slider.setVisible(on)
        v = self.slider.value()
        self.count_l.setText((f"{v} portées" if v > 1 else "1 portée") if on else "absent")
        on = self._show_grouped() or on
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
            f"QLabel#name {{ color: {c['text'] if on else c['dim']}; font-weight: {600 if on else 500}; "
            f"background: transparent; border: none; }}"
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

    def __init__(self, parent, specs: list, reason: str, viewer, page: int, boxes: list, doubts=None, absent=None):
        from ..layout import extra_staff_root, is_extra_staff
        self.win0 = parent
        self._doubts = list(doubts or [])
        self._page = page
        self._boxes = list(boxes)
        absent = set(absent or ())
        # instruments: part + its extra staves (an instrument absent from the system: 0 staff, unticked)
        groups = []
        for k, sp in enumerate(specs):
            n = 0 if k in absent else 1
            if groups and is_extra_staff(sp.name) and extra_staff_root(sp.name)[0] == groups[-1][0].full_name():
                groups[-1][1] += n
            else:
                groups.append([sp, n])
        self._groups = groups
        self._reason = reason
        self._specs_out = None
        names = [x for x in __import__("partiscan.dictionaries", fromlist=["load"]).load().get("instruments", [])]
        super().__init__(parent, [0], 0, self._layout_info, self._layout_apply, viewer,
                         [__import__("partiscan.dictionaries", fromlist=["display_name"]).display_name(x["name"])
                          for x in names])
        self.setWindowTitle("Instruments du conducteur")
        for w in (self.prev_sys, self.next_sys, self.pos_lbl, self.page_all):
            w.hide()
        self.apply_next_b.show()   # (before reading: this button validates the window)
        for b in self.findChildren(QPushButton):
            if __import__("partiscan.i18n", fromlist=["is_text"]).is_text(b.text(), "Fermer"):
                b.setText("Annuler")
        self.apply_next_b.setIcon(_ic("next", "#ffffff"))

    def preview_page(self, win, i: int):
        """Before reading: check the other pages. Page i is analysed (staves, read names, clefs) and
        its staves assigned to the instruments as during reading; the panel shows this proposal,
        system by system. The list of instruments is the one of the score, whatever the page: added, renamed
        or removed here, an instrument is so for all pages."""
        from ..i18n import tr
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
        pane = getattr(win, "structure_pane", None)
        if pane is None or pane.dialog is not self or pane.shown_view() != "names":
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
        prev_vis = near = None
        shared = []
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
                near = (near or []) + [None if jj is None else self.rows[card_of[jj]][1]]
                if jj is not None:
                    counts[jj] = counts.get(jj, 0) + 1
        else:
            counts, uns, _vis, per, shared = assign_system(info, s, specs, prev_vis)
            near = [None if j is None else self.rows[card_of[j]][1] for j in per]
        row_n = [0] * len(self.rows)
        for j, n in counts.items():
            row_n[card_of[j]] += n
        self._show_counts(row_n, len(sy), near)
        unsure = sorted({self.rows[card_of[j]][1].name for j in uns})
        more = f" · système {s + 1} / {len(systems)} (les autres : vue d'ensemble)" if len(systems) > 1 else ""
        self.sub.setText(f"Page {i + 1}{more} : {len(sy)} portée(s) détectée(s). " + (
                             "Attribution réglée à la main (reprise par la lecture)." if forced is not None
                             else "Instruments proposés d'après les noms lus et les clés (à corriger ici).") + (f"  ·  {tr('Incertain :')} " + ", ".join(unsure[:6]) if unsure
                                                               else ""))
        self.sub.setWordWrap(True)
        kept = win.kept_counts(("pre", i, s))
        if kept is not None and kept[1] == len(sy) and len(kept[0]) == len(self.rows):
            self._show_counts(kept[0], len(sy), near)   # ticks kept when the system was left
            self._pv_dirty = True
        self._show_page_groups(pages[i], s, [[self.rows[card_of[h]][1], [self.rows[card_of[g]][1] for g in gs], sp]
                                             for h, gs, sp in shared])
        self._pv_ticks = self._ticks()
        self._pv_bar_update()
        QTimer.singleShot(0, self._frame)

    def refresh_system(self, win, i: int, y0: float, y1: float) -> int:
        """Before reading, systems of page i changed by hand (Page tab): staves and names of the page
        analysed again (not the notes), then the system lying between y0 and y1 shown with the
        instruments proposed for its staves. On the model page, the model system (the one holding
        most of the former model staves) takes its new staves. Returns the rank of the system shown
        (-1: none found)."""
        from .pre_assign import assign_system, page_info, specs_of
        pages = list(win.project.pages)
        if not (0 <= i < len(pages)):
            return -1
        info = page_info(win, pages[i], wait=True)
        systems = (info or {}).get("systems") or []
        boxes = (info or {}).get("boxes") or []
        if not systems:
            return -1

        def centre(idx):
            b = boxes[idx]
            return b[1] + b[3] / 2

        def inside(sy):
            return sum(1 for idx in sy if y0 <= centre(idx) <= y1)
        s = max(range(len(systems)), key=lambda j: (inside(systems[j]), -j))
        if not inside(systems[s]):
            return -1
        self._win = win
        if i == self._page and self._boxes:
            # model system: the one holding most of the former model staves
            olds = [b[1] + b[3] / 2 for b in self._boxes]
            sp = max(4.0, min((b[3] for b in self._boxes), default=40.0) / 3)
            near = [sum(1 for idx in sy if any(abs(centre(idx) - c) < sp for c in olds)) for sy in systems]
            m = max(range(len(systems)), key=lambda j: (near[j], -j))
            new = [tuple(float(v) for v in boxes[idx][:4]) for idx in systems[m]]
            if new != [tuple(b) for b in self._boxes]:
                if getattr(self, "_preview", self._page) != self._page or getattr(self, "_pv_page", None) is not None:
                    self._pv_dirty = False
                    self._psys_next = None
                    self.preview_page(win, self._page)   # back to the model system
                if len(new) != len(self._boxes):
                    specs, card_of = specs_of(self)
                    counts = assign_system(info, m, specs, None)[0]
                    row_n = [0] * len(self.rows)
                    for j, n in counts.items():
                        row_n[card_of[j]] += n
                    self._boxes = new
                    self._show_counts(row_n, len(new))
                else:
                    self._boxes = new
                self._base = [tuple(b) for b in self._boxes]
                self.added, self.removed = [], []
                self.viewer.mark_labels = False
                self._layout_info(self.k)
                self._load_sub()
                self.links.update()
                QTimer.singleShot(0, self._frame)
            if s == m:
                if getattr(self, "_pv_page", None) is not None or getattr(self, "_preview", i) != i:
                    self._pv_dirty = False
                    self._psys_next = None
                    self.preview_page(win, self._page)
                return s
        self._pv_page, self._pv_dirty = None, False
        self._psys_next = s
        self.preview_page(win, i)
        return s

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
            # page other than the first one: ticks = assignment of the displayed system only; the list of the
            # instruments (added, renamed, moved, removed) is the one of the score
            self._tidy_groups()
            if self._list_sig() != self._model_list:
                self._list_dirty = self.dirty = True
            if self._ticks() != getattr(self, "_pv_ticks", None):
                self._pv_dirty = True
            self._update()
            self._pv_bar_update()
            self._auto.start()
            return
        super()._changed()

    def flush(self) -> bool:
        self._auto.stop()
        if getattr(self, "_model_saved", None) is not None:
            if getattr(self, "_list_dirty", False):
                self._store_list()
            return not getattr(self, "_pv_dirty", False) or self.apply_preview()
        if self.dirty and self.win0 is not None and hasattr(self.win0, "store_first_instruments") \
                and (self.counts_ok() or not self._boxes):
            specs, absent, staff = self._list_out()
            forced = None
            if self._boxes and len(staff) == len(self._boxes) and not (self.added or self.removed):
                forced = {self._model_sys(self.win0): staff}   # taken as it is by the reading, as on the other pages
            groups = {self._model_sys(self.win0): self._named_groups()} if forced else None
            self.win0.store_first_instruments(self._page, len(self._boxes), specs, absent, forced,
                                              self.__dict__.pop("_renamed", None), groups)
        return True   # ("dirty" stays: settings made by hand, the panel is not opened again on its own)

    # list of the instruments of the score (the same from any page)
    def _ticks(self) -> list:
        return [(id(c), c.count(), id(c.host) if c.host is not None else 0, c.split)
                for _o, c in self.rows if c.count() or c.host is not None]

    def _named_groups(self) -> list:
        """Groups shown, as they are kept on the page (shared_staves.page_groups)."""
        return [[h.specs()[0].full_name(), [g.specs()[0].full_name() for g in gs], sp, 0.0]
                for h, gs, sp in self.groups_now()]

    def _show_page_groups(self, page, system, read=()):
        """Groups kept on the page for this system, shown; without one, those read in front of its staves (read)."""
        from ..shared_staves import page_groups
        by = {}
        for _o, c in self.rows:
            by.setdefault(c.specs()[0].full_name(), c)
        self._show_groups([[by.get(h), [by.get(g) for g in gs], sp]
                           for h, gs, sp, *_y in (page_groups(page, system) if page is not None else [])] or list(read))
        self._update()

    def _list_sig(self) -> list:
        return [(id(c), repr(c.specs()[0])) for _o, c in self.rows]

    def _list_out(self) -> tuple:
        """(parts, ranks of the absent ones, names of the staves): list of the instruments with the ticks of the
        first page of music, also while another page is displayed."""
        saved = getattr(self, "_model_saved", None)
        specs, absent, staff = [], [], []
        for _o, c in self.rows:
            cur = c.count()
            n = cur if saved is None else saved[0].get(id(c), 0)
            c.blockSignals(True)
            try:
                c.set_count(n)
                own = c.specs()
            finally:
                c.set_count(cur)
                c.blockSignals(False)
            if not n:
                absent.append(len(specs))
            staff += [sp.full_name() for sp in own[:n]]
            specs += own
        return specs, absent, staff

    def _store_list(self):
        """List changed while another page is displayed: kept with the score."""
        self._list_dirty = False
        self._model_list = self._list_sig()
        if self.win0 is not None and hasattr(self.win0, "store_first_instruments"):
            specs, absent, _staff = self._list_out()
            self.win0.store_first_instruments(self._page, len(self._boxes), specs, absent, None,
                                              self.__dict__.pop("_renamed", None))

    def add_arrivals(self, found: list):
        """Instruments that arrive on the following pages (arrivals.find): added to the list, absent here."""
        i, s = getattr(self, "_pv_page", None), getattr(self, "_cur_sys", None)
        for a in reversed(found):   # (in the order of the list: the ranks above stay right)
            c = self._card(a["spec"], a["spec"].full_name(), 0, "")   # absent here: ticked where it plays
            c.cb.setVisible(not self.map.show_all)
            self.rows.insert(a["after"] + 1, [None, c])
        self._list_completed(i, s)

    def drop_arrivals(self, specs: list):
        """Instruments added by add_arrivals taken out of the list."""
        self._drop(lambda c: any(getattr(c, "spec", None) is sp for sp in specs))

    def drop_card(self, card):
        self._drop(lambda c: c is card)

    def _drop(self, out):
        i, s = getattr(self, "_pv_page", None), getattr(self, "_cur_sys", None)
        self.rows = [r for r in self.rows if not out(r[1])]
        self._list_completed(i, s)

    def _list_completed(self, i, s):
        self.map.set_cards([cc for _, cc in self.rows], self.n_staves)
        if i is None:
            self._changed()
        else:   # assignment of the displayed system proposed again
            if not getattr(self, "_pv_dirty", False):
                self._pv_page, self._psys_next = None, s
                self._store_list()
                self.preview_page(self._win, i)
            else:
                self._changed()
        ov = getattr(self, "overview", None)
        if ov is not None:
            ov._later()

    def leave(self):
        self.confirm_preview()
        if getattr(self, "_model_saved", None) is None:
            self.flush()

    def discard(self):
        super().discard()
        self._pv_dirty = False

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
            self._right.layout().addWidget(bar)
        on = getattr(self, "_model_saved", None) is not None and getattr(self, "_pv_page", None) is not None
        bar.setVisible(bool(on))
        if not on:
            return
        n = sum(c.count() for _o, c in self.rows)
        ok = n == self.n_staves
        dirty = bool(getattr(self, "_pv_dirty", False))
        self._pv_lbl.setText(f"Page {self._pv_page + 1}, système {self._pv_sys + 1} : "
                             + ("compte à compléter" if dirty and not ok else "attribution de ce système")
                             + ("" if ok else f" — {n} / {self.n_staves} portées attribuées"))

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
        win.store_forced(i, {s: staff}, {s: self._named_groups()})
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

    def confirm_preview(self) -> bool:
        """Displayed system left: its assignment is kept for the reading, or its ticks if the number of
        staves does not match."""
        if not self.flush() and getattr(self, "_pv_page", None) is not None:
            self._win.keep_counts(("pre", self._pv_page, self._pv_sys), [c.count() for _o, c in self.rows],
                                  self.n_staves, self._pv_page, self._pv_sys)
        self._pv_dirty = False
        return True

    def _save_model(self):
        """Settings of the model page set aside while previewing another page."""
        if getattr(self, "_model_saved", None) is None:
            # (per instrument: an instrument added in the meantime does not shift the others)
            self._model_saved = ({id(c): c.count() for _o, c in self.rows}, self.n_staves, self.groups_now())
            self._model_list, self._list_dirty = self._list_sig(), False

    def _restore_model(self):
        saved, self._model_saved = getattr(self, "_model_saved", None), None
        self._pv_dirty = False
        self._pv_bar_update()
        if saved is None:
            return
        counts, n, groups = saved
        self._show_counts([counts.get(id(c), 0) for _o, c in self.rows], n, groups=groups)

    def _show_counts(self, counts, n_staves, near=None, groups=()):
        """near: instrument (card) proposed for each staff, None for a staff whose name is not in the list; groups:
        see _show_groups."""
        self.map.near = near
        self._show_groups([])
        for (_o, c), n in zip(self.rows, counts):
            c.blockSignals(True)
            try:
                c.set_count(n)
            finally:
                c.blockSignals(False)
        self._show_groups(groups)
        self.n_staves = n_staves
        self.map.n_staves = n_staves
        dirty = self.dirty
        self._update()
        self.dirty = dirty

    def _load_sub(self):
        self.sub.setText(f"PartiScan a détecté un conducteur ({self._reason}) : {self.n_staves} portées sur le "
                         "premier système. Vérifiez les instruments, puis « Lire »."
                         if self._reason else f"{self.n_staves} portées sur le premier système")
        if getattr(self, "_doubts", None):
            from ..i18n import tr
            self.sub.setText(self.sub.text() + "\n" + tr("À vérifier :") + " "
                             + " ; ".join(tr(d) for d in self._doubts[:6])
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
        win = self.win0
        pages = getattr(getattr(win, "project", None), "pages", None) or []
        if 0 <= self._page < len(pages):
            self._show_page_groups(pages[self._page], self._model_sys(win))
        self._load_sub()

    def _card(self, obj, name, count, lu):
        c = _LayoutCard(obj, count)
        c.drag.connect(self._card_drag)
        c.changed.connect(self._changed)
        c.hovered.connect(self.map.set_hover_card)
        c.edit.connect(self._edit)
        c.remove.connect(self._remove)
        self._menu_setup(c)
        return c

    def _new_instrument(self, at: int):
        from ..layout import spec_from_label
        r = self._ask_new()
        if r is None:
            return
        sp = spec_from_label(r[0], r[0])
        c = self._card(sp, sp.full_name(), 0, "")   # added absent: to tick where it plays
        if r[1] is not None:
            self._card_result(c, (r[0], r[1]["chromatic"], r[1]["diatonic"], r[1]["label"], r[1]["tones"],
                                  r[1]["no_key"]), changed=False)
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
        num0 = card.num.text().strip()
        with self._asking():
            r = ask_part(self, f"{card.name} {num0}".strip(), c0, d0, card.display_label, card.tones or None, card.no_key)
        if not r or not any(c is card for _o, c in self.rows):
            return
        old = [sp.full_name() for sp in card.specs()]
        self._card_result(card, r, changed=False)
        new = [sp.full_name() for sp in card.specs()]
        ren = self.__dict__.setdefault("_renamed", {})
        for a, b in zip(old, new):
            first = next((k for k, v in ren.items() if v == a), a)
            ren[first] = b
        self._changed()

    def _card_result(self, card, r, changed: bool = True):
        """Result of the Instrument window (name, semitones, steps, label, keys, no key signature) on a card."""
        from .. import dictionaries as dic
        import re
        key = card.ton.currentData() or "C"
        nm, c, d, label, tones, no_key = r
        # section number typed after the name ("Violon 2", "Cor 1.2"): kept apart, as read
        mnum = re.match(r"^(.*\S)\s+(\d+(?:[.,]\d+)*)$", nm.strip())
        if mnum:
            nm, num = mnum.group(1), mnum.group(2)
        else:
            num = ""
        card.num.setText(num)
        # instrument of the dictionary chosen in the window: the card follows it
        try:
            match = dic.match_instrument(nm)[0]
        except Exception:  # noqa: BLE001
            match = None
        target = match.get("name") if match is not None and match.get("name") in card.instruments else ""
        if target != card.instrument and (target or not getattr(card, "_old", False)):
            card.combo.blockSignals(True)
            card.combo.setCurrentIndex(max(0, card.combo.findData(target)))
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
        if changed:
            self._changed()

    def _layout_apply(self, k, rows, allp):
        specs = []
        for _, c in self.rows:
            specs += c.specs()
        if not specs:
            return "Aucun instrument."
        self._specs_out = specs
        return ""

    def _apply(self) -> bool:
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
