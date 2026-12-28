"""Score panel ("Partition"): its title bar, with the two tabs of Corrections mode, the progress of the project
at the top (number and bar) and, at the bottom, the reading in progress and what matters in the displayed mode
(page_state.mode_card) with the previous and next buttons."""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton,
                               QToolTip, QVBoxLayout, QWidget)

from .. import page_state as PS
from .busy import Spinner
from .pages_panel import STATE_LOOK

GREY = "#5f6875"
# segments of the bar: (states, colour), from left to right
SEGMENTS = (((PS.CLEAN, PS.USED), STATE_LOOK["clean"][0]), ((PS.REREAD,), STATE_LOOK["reread"][0]),
            ((PS.IMAGE,), STATE_LOOK["image"][0]), ((PS.CONFIRM,), STATE_LOOK["confirm"][0]),
            ((PS.FIX,), STATE_LOOK["fix"][0]), ((PS.READING,), STATE_LOOK["reading"][0]),
            ((PS.READY, PS.QUEUED, PS.ANALYSIS), GREY))

ICONS = {
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01" stroke-width="2.6"/>',
    "cards": '<rect x="4" y="4" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1"/>'
             '<rect x="4" y="13.5" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.6h.01" stroke-width="2.4"/>',
    "legend": '<circle cx="12" cy="12" r="9"/><path d="M9.4 9.6a2.7 2.7 0 1 1 3.9 2.5c-.9.5-1.3 1-1.3 1.9"/>'
              '<path d="M12 17h.01" stroke-width="2.4"/>',
}


def _colors():
    from ..theme import colors
    return colors()


def _icon(name: str, color: str):
    from .icons import svg_icon
    return svg_icon('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                    f'stroke="{color}" color="{color}" stroke-width="1.8" stroke-linecap="round" '
                    f'stroke-linejoin="round">{ICONS[name]}</svg>', 48)


def _text(s: str) -> str:
    """Text put together here (part of it in bold): translated and with its plurals before it is shown."""
    from .. import i18n
    from ..plurals import plurals
    return plurals(i18n.tr(s), i18n.LANG[0])


# ------------------------------------------------------------------ title bar
class PanelTab(QAbstractButton):
    """Tab in the title bar: its name, a number in a badge (0: none), underlined when it is the displayed one."""
    PAD = 7

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.count = 0

    def set_count(self, n: int):
        if n != self.count:
            self.count = n
            self.updateGeometry()
            self.update()

    def _fonts(self):
        f, g = QFont(self.font()), QFont(self.font())
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold)
        g.setPixelSize(12)
        g.setBold(True)
        return f, g

    def _widths(self):
        f, g = self._fonts()
        return (QFontMetrics(f).horizontalAdvance(_text(self.text())),
                QFontMetrics(g).horizontalAdvance(str(self.count)) + 12 if self.count else 0)

    def sizeHint(self):  # noqa: N802
        w, n = self._widths()
        return QSize(w + 2 * self.PAD + (n + 6 if n else 0), 30)

    minimumSizeHint = sizeHint  # noqa: N815

    def paintEvent(self, ev):  # noqa: N802
        from ..theme import accent
        c = _colors()
        f, g = self._fonts()
        w, n = self._widths()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        r = self.rect()
        if self.underMouse() or self.hasFocus():
            p.setBrush(QColor(128, 128, 128, 45))
            p.drawRoundedRect(QRectF(r.adjusted(1, 3, -1, -4)), 4, 4)
        p.setFont(f)
        p.setPen(QColor(c["text"] if self.isChecked() else c["dim"]))
        p.drawText(r.adjusted(self.PAD, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, _text(self.text()))
        p.setPen(Qt.NoPen)
        if n:
            b = QRectF(self.PAD + w + 6, r.center().y() - 9, n, 19)
            p.setBrush(QColor(STATE_LOOK[PS.FIX][0]))
            p.drawRoundedRect(b, 4, 4)
            p.setFont(g)
            p.setPen(QColor("white"))
            p.drawText(b, Qt.AlignCenter, str(self.count))
            p.setPen(Qt.NoPen)
        if self.isChecked():
            p.setBrush(QColor(accent()))
            p.drawRect(0, r.bottom() - 2, r.width(), 3)


class PanelTitle(QWidget):
    """Title bar of the panel: its name, or its tabs in Corrections mode (pages, errors), the view (cards or
    reduced list), the information on the score, the legend. It is also what the panel is dragged by, to the
    other side of the window."""
    HEIGHT = 38
    tab_clicked = Signal(str)       # "pages" or "errors"
    view_clicked = Signal()
    info_clicked = Signal()
    legend_clicked = Signal()
    menu_asked = Signal(object)     # global position of a right-click

    def __init__(self, parent=None):
        super().__init__(parent)
        c = _colors()
        self.setObjectName("scoretitle")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#scoretitle{{background:{c['panel']};border-bottom:1px solid {c['border']};}}"
                           f"QWidget#scoretitle QLabel{{color:{c['text']};font-weight:600;font-size:13px;}}"
                           "QWidget#scoretitle QToolButton{border:0;border-radius:4px;padding:2px;}"
                           "QWidget#scoretitle QToolButton:hover{background:rgba(128,128,128,60);}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 7, 0)
        lay.setSpacing(2)
        self.name = QLabel("Partition")
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.name.setMinimumWidth(0)
        self.info_b = self._button("info", self.info_clicked)
        self.info_b.setToolTip("Informations sur la partition (Ctrl+I)")
        lay.addWidget(self.info_b)      # (before the title: it is about the score, not the panel)
        lay.addWidget(self.name, 1)
        self.tabs = {"pages": PanelTab("Partition", self), "errors": PanelTab("Erreurs", self)}
        self.tabs["errors"].setToolTip("Erreurs à corriger, page par page (Ctrl+Maj+E)")
        for key, t in self.tabs.items():
            t.clicked.connect(lambda _=False, k=key: self.tab_clicked.emit(k))
            t.hide()
            lay.addWidget(t)
        self._tab = ""
        self._gap = QWidget(self)
        self._gap.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._gap.hide()
        lay.addWidget(self._gap, 1)
        self.view_b = self._button("list", self.view_clicked)
        self.legend_b = self._button("legend", self.legend_clicked)
        self.legend_b.setToolTip("Légende des pastilles")
        for b in (self.view_b, self.legend_b):
            lay.addWidget(b)
        self.set_view(False)

    def _button(self, icon, signal):
        b = QToolButton(self)
        b.setIcon(_icon(icon, _colors()["text"]))
        b.setIconSize(QSize(18, 18))
        b.setFixedSize(26, 26)
        b.setFocusPolicy(Qt.NoFocus)
        b.clicked.connect(lambda: signal.emit())
        return b

    def set_view(self, rows: bool):
        """The button shows the other view, the one a click gives."""
        self.view_b.setIcon(_icon("cards" if rows else "list", _colors()["text"]))
        self.view_b.setToolTip("Grandes miniatures" if rows else "Liste réduite (aperçu au survol de l'image)")

    def set_tab(self, tab: str):
        """tab: "pages" or "errors", the displayed one; "": no tabs, the name of the panel instead."""
        self._tab = tab
        for key, t in self.tabs.items():
            t.setChecked(key == tab)
        self._fit()

    def set_errors(self, n: int):
        self.tabs["errors"].set_count(n)
        self.tabs["errors"].setAccessibleName(_text(f"{n} erreur(s)"))
        self._fit()

    def contextMenuEvent(self, ev):  # noqa: N802
        self.menu_asked.emit(ev.globalPos())

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fit()

    def _fit(self):
        """The buttons give way to the tabs, then to the name, in a narrow panel."""
        tabs = bool(self._tab)
        self.name.setVisible(not tabs)
        self._gap.setVisible(tabs)
        for t in self.tabs.values():
            t.setVisible(tabs)
        room = self.width() - 15 - (sum(t.sizeHint().width() + 2 for t in self.tabs.values()) if tabs else 30)
        view = self._tab != "errors"
        self.view_b.setVisible(view and room >= 28)
        self.legend_b.setVisible(room >= (56 if view else 28))
        self.info_b.setVisible(room >= (84 if view else 56))

    def minimumSizeHint(self):  # noqa: N802
        return QSize(64, self.HEIGHT)

    def sizeHint(self):  # noqa: N802
        return QSize(super().sizeHint().width(), self.HEIGHT)


# ------------------------------------------------------------------ bar
class StateBar(QWidget):
    """Progress of the project: one segment per state, its length in proportion to its pages."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.counts: dict = {}
        self.setFixedHeight(11)     # (thin bar, but easy to hover)
        self.setMouseTracking(True)

    def set_counts(self, counts: dict):
        self.counts = dict(counts)
        self.update()

    def segments(self) -> list:
        """[(x, width, colour, states)] in pixels; every state with pages can be seen."""
        n = [(keys, col, sum(self.counts.get(k, 0) for k in keys)) for keys, col in SEGMENTS]
        n = [x for x in n if x[2]]
        if not n:
            return []
        gap, total = 2, sum(x[2] for x in n)
        room = max(1, self.width() - gap * (len(n) - 1))
        ws = [max(4.0, room * k / total) for _keys, _c, k in n]
        extra = sum(ws) - room
        if extra > 0:                       # the widest one gives the room taken by the small ones
            ws[ws.index(max(ws))] -= extra
        out, x = [], 0.0
        for (keys, col, _k), w in zip(n, ws):
            out.append((x, w, col, keys))
            x += w + gap
        return out

    def paintEvent(self, ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        y = self.height() / 2 - 2
        segs = self.segments()
        if not segs:
            segs = [(0, self.width(), GREY, ())]
        for x, w, col, _keys in segs:
            p.setBrush(QColor(col))
            p.drawRoundedRect(QRectF(x, y, max(0.0, w), 4), 1.5, 1.5)

    def event(self, ev):
        if ev.type() == QEvent.ToolTip:
            from ..i18n import tr
            for x, w, _c, keys in self.segments():
                if x - 1 <= ev.pos().x() <= x + w + 1:
                    QToolTip.showText(ev.globalPos(), "\n".join(f"{tr(PS.LABELS[k])} : {self.counts[k]}"
                                                                for k in keys if self.counts.get(k)), self)
                    return True
        return super().event(ev)


class _Elided(QLabel):
    """One line of text, cut with "…" when the panel is narrow (whole in the tooltip)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def set_full(self, s: str):
        self.full = s
        self._fit()

    def _fit(self):
        t = self.fontMetrics().elidedText(self.full, Qt.ElideRight, max(10, self.width()))
        self.setText(t)
        self.setToolTip(self.full if t != self.full else "")

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fit()


# ------------------------------------------------------------------ summary
class PanelFoot(QWidget):
    """Bottom of the panel, the same under both tabs: nothing moves under the mouse from one mode to the other."""
    resized = Signal(int)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self.resized.emit(self.width())

    def minimumSizeHint(self):  # noqa: N802
        return QSize(64, super().minimumSizeHint().height())


class PagesSummary(QWidget):
    """Progress of the score, at the top of the pages, and foot of the panel (foot, put under the pages and the
    errors by the window): what is left in the mode, and the buttons that go through it."""
    stop_clicked = Signal()
    aside_clicked = Signal()
    step_clicked = Signal(int)
    narrow_changed = Signal()

    NARROW = 150

    def __init__(self, delegate, parent=None):
        super().__init__(parent)
        from .modes import _red_square, _tool_button
        self.delegate = delegate
        self.counts: dict = {}
        self.card_data = None
        self._shown = None
        self._narrow = False
        self._reading = None
        self._n_aside = 0
        c = _colors()
        self.setObjectName("scoresummary")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#scoresummary{{background:{c['panel']};border-bottom:1px solid {c['border']};}}"
                           f"QWidget#scoresummary QLabel{{color:{c['text']};}}")
        self.foot = PanelFoot(parent)
        self.foot.setObjectName("scorefoot")
        self.foot.setAttribute(Qt.WA_StyledBackground, True)
        self.foot.setStyleSheet(f"QWidget#scorefoot{{background:{c['panel']};}}"
                                f"QWidget#scorefoot QLabel{{color:{c['text']};}}"
                                f"QWidget#scorefoot QFrame#card{{border:0;border-top:1px solid {c['border']};}}")
        self.foot.resized.connect(self._width_changed)
        fl = QVBoxLayout(self.foot)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 10, 10)
        lay.setSpacing(5)
        # number of pages done, and bar
        self.title = QLabel("")
        self.title.setTextFormat(Qt.RichText)
        self.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.title)
        self.bar = StateBar(self)
        lay.addWidget(self.bar)
        # full score + parts: the pages of the parts are counted apart
        self.title2 = QLabel("")
        self.title2.setTextFormat(Qt.RichText)
        self.title2.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.bar2 = StateBar(self)
        for w in (self.title2, self.bar2):
            lay.addWidget(w)
            w.hide()
        # reading in progress, "Stop" next to it (the pages already read stay editable)
        self.reading = QFrame(self.foot)
        self.reading.setObjectName("card")
        rl = QVBoxLayout(self.reading)
        rl.setContentsMargins(12, 7, 10, 8)
        rl.setSpacing(2)
        r1 = QHBoxLayout()
        r1.setSpacing(7)
        self.reading_spin = Spinner(16, self.reading)   # turns as long as the reading lasts
        r1.addWidget(self.reading_spin)
        t = QLabel("Lecture")
        t.setStyleSheet("font-weight:600;font-size:13px;")
        r1.addWidget(t, 1)
        self.stop_b = _tool_button("Arrêter", None, "Arrêter la lecture en cours")
        self.stop_b.setStyleSheet("QToolButton{border:1px solid rgba(128,128,128,90);border-radius:4px;"
                                  "padding:2px 6px;font-size:12px;}QToolButton:hover{background:rgba(128,128,128,45);}")
        self.stop_b.setIcon(_red_square())
        self.stop_b.setIconSize(QSize(11, 11))
        self.stop_b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.stop_b.clicked.connect(lambda: self.stop_clicked.emit())
        r1.addWidget(self.stop_b)
        rl.addLayout(r1)
        self.reading_lbl = _Elided(self.reading)
        self.reading_lbl.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        rl.addWidget(self.reading_lbl)
        self.reading.hide()
        fl.addWidget(self.reading)
        # the card of the mode
        self.card = QFrame(self.foot)
        self.card.setObjectName("card")
        cl = QVBoxLayout(self.card)
        cl.setContentsMargins(10, 9, 10, 11)
        cl.setSpacing(1)
        self.card_title = _CardTitle(self.card)
        cl.addWidget(self.card_title)
        self.card_sub = _Elided(self.card)
        self.card_sub.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        cl.addWidget(self.card_sub)
        self.card_row = QWidget(self.card)
        r2 = QHBoxLayout(self.card_row)
        r2.setContentsMargins(0, 7, 0, 0)
        r2.setSpacing(8)
        self.prev_b = self._card_button("Précédente", "prev")
        self.next_b = self._card_button("Suivante", "next", right=True)
        self.prev_b.clicked.connect(lambda: self.step_clicked.emit(-1))
        self.next_b.clicked.connect(lambda: self.step_clicked.emit(1))
        for b in (self.prev_b, self.next_b):
            r2.addWidget(b)
        cl.addWidget(self.card_row)
        self.card.hide()
        fl.addWidget(self.card)
        # pages without music, taken out of the pages (Source mode)
        self.aside = QLabel("")
        self.aside.setTextFormat(Qt.RichText)
        self.aside.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.aside.setToolTip("Pages sans musique (couverture, préface…) : ni lues, ni comptées. Elles sont à la fin "
                              "de la liste.")
        self.aside.linkActivated.connect(lambda _l: self.aside_clicked.emit())
        self.aside.hide()
        lay.addWidget(self.aside)
        self.hide()

    def _card_button(self, text, icon, right=False):
        """Button of the card, easy to catch; right: its icon after the text."""
        from ..theme import accent
        from .icons import flat_icon
        b = QPushButton(self.foot)
        b.full = text
        b.setText(text)
        b.setIcon(flat_icon(icon, _colors()["text"]) or b.icon())
        b.setIconSize(QSize(16, 16))
        b.setLayoutDirection(Qt.RightToLeft if right else Qt.LeftToRight)
        b.setFixedHeight(36)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.TabFocus)
        b.setStyleSheet("QPushButton{border:1px solid rgba(128,128,128,140);border-radius:5px;"
                        "background:rgba(128,128,128,28);padding:0 4px;min-height:34px;"
                        "font-size:13px;font-weight:600;}"
                        "QPushButton:hover{background:rgba(128,128,128,75);}"
                        f"QPushButton:focus{{border-color:{accent()};}}")
        return b

    # ------------------------------------------------ what is shown
    def _fit_buttons(self):
        """The two buttons share the width, with their text if there is room for it."""
        f = QFont(self.font())
        f.setPixelSize(13)
        f.setWeight(QFont.DemiBold)
        fm = QFontMetrics(f)                # (font of the buttons; 38: icon, space around, border)
        texts = [fm.horizontalAdvance(_text(b.full)) for b in (self.prev_b, self.next_b)]
        alone = max(texts) > (self.foot.width() - 20 - 8) / 2 - 38
        for b in (self.prev_b, self.next_b):
            b.setText("" if alone else b.full)
            b.setMinimumWidth(0 if self._narrow else 32)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_narrow(self, on: bool):
        """Narrow panel: the number and the bar only."""
        if on != self._narrow:
            self._narrow = on
            self._shown = None
            self._title_texts()
            self._show_parts()
            self.narrow_changed.emit()

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._width_changed(self.width())

    def _width_changed(self, w: int):
        """(The top is not laid out while the errors are displayed: the foot tells the width too.)"""
        self.set_narrow(w < self.NARROW)
        self._fit_buttons()

    def minimumSizeHint(self):  # noqa: N802
        return QSize(64, super().minimumSizeHint().height())

    def _show_parts(self):
        wide = not self._narrow
        self.card.setVisible(wide and self.card_data is not None)
        reading = wide and self._reading is not None
        self.reading.setVisible(reading)
        if reading:
            self.reading_spin.start()
        else:
            self.reading_spin.stop()   # (nothing is redrawn at rest)
        self.aside.setVisible(wide and self._n_aside > 0)
        self.title2.setVisible(wide and bool(self.bar2.counts))
        self.bar2.setVisible(bool(self.bar2.counts))

    def set_aside(self, n: int):
        """n: pages without music taken out of the pages, shown in Source mode only (0: nothing)."""
        if n != self._n_aside:
            self._n_aside = n
            c = _colors()
            from ..theme import accent
            self.aside.setText(f"<span style='font-size:12px;color:{c['dim']}'>{_text(f'{n} page(s) ignorée(s)')} · </span>"
                               f"<a href='#' style='font-size:12px;color:{accent()};text-decoration:none'>"
                               f"{_text('Afficher')}</a>")
            self._show_parts()

    def set_reading(self, current, waiting: int = 0, stopping: bool = False):
        """current: number of pages being read (None: no reading); waiting: pages after them; stopping: "Stop"
        clicked, the reading is about to end."""
        new = None if current is None else (current, waiting, stopping)
        if new == self._reading:
            return
        self._reading = new
        if new is not None:
            self.stop_b.setEnabled(not stopping)
            self.reading_lbl.set_full(_text("Arrêt en cours…") if stopping else
                                      _text(f"{current} en lecture, {waiting} en attente") if waiting else
                                      _text(f"{current} en lecture"))
        self._show_parts()

    def set_card(self, card, arrows: tuple = ("", "")):
        """card: page_state.Card or None; arrows: tooltips of the previous and next arrows."""
        self.card_data = card
        if card is not None:
            self.card_title.set_full(_text(card.title))
            self.card_sub.set_full(_text(card.sub))
            self.card_sub.setVisible(bool(card.sub))
            self.card_row.setVisible(bool(card.keys))
            self._fit_buttons()
            for b, tip in ((self.prev_b, arrows[0]), (self.next_b, arrows[1])):
                b.setToolTip(tip)
                b.setAccessibleName(tip)
        self._show_parts()

    def _title_texts(self):
        done, total, d2, t2, grouped = getattr(self, "_numbers", (0, 0, 0, 0, False))

        def rich(text: str) -> str:
            text = _text(text)
            m = re.match(r"\s*(\d+)(.*)$", text, re.S)
            if m is None:
                return text
            return (f"<span style='font-size:20px;font-weight:700'>{m.group(1)}</span>"
                    f"<span style='font-size:13px'>{m.group(2)}</span>")
        if self._narrow:
            self.title.setText(rich(f"{done}") + f"<span style='font-size:12px'> / {total}</span>")
        elif grouped:
            self.title.setText(rich(f"{done} sur {total}, conducteur"))
        else:
            self.title.setText(rich(f"{done} sur {total} terminée(s)"))
        self.title.setToolTip(_text(f"{done} page(s) sur {total} sans rien à signaler"))
        if grouped:
            self.title2.setText(re.sub("font-size:20px", "font-size:13px", rich(f"{d2} sur {t2}, parties lues")))

    def set_states(self, states: dict, parts=()):
        """parts: indexes of the pages of separate parts (full score + parts): counted apart."""
        def count(sts):
            n: dict = {}
            for st in sts:
                n[st.key] = n.get(st.key, 0) + 1
            return n
        parts = set(parts)
        mine = count(st for i, st in states.items() if i not in parts)
        theirs = count(st for i, st in states.items() if i in parts)
        sig = (tuple(sorted(mine.items())), tuple(sorted(theirs.items())))
        if sig == self._shown:
            return
        self._shown = sig
        self.counts = count(states.values())
        self.setVisible(bool(states))
        if not mine and theirs:
            mine, theirs = theirs, {}     # (parts alone, their full score is not there yet)

        def numbers(n):
            return n.get(PS.CLEAN, 0) + n.get(PS.USED, 0), sum(n.values()) - n.get(PS.NOMUSIC, 0)
        self._numbers = (*numbers(mine), *numbers(theirs), bool(theirs))
        self._title_texts()
        self.bar.set_counts(mine)
        self.bar2.set_counts(theirs)
        self._show_parts()


class _CardTitle(QLabel):
    """Title of the card, on one line."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.full = ""
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(20)

    def set_full(self, s: str):
        self.full = s
        self._fit()

    def _fit(self):
        """Whole text if it fits, if need be in the size below (German, Spanish), else cut."""
        for px in (15, 13, 12):
            f = QFont(self.font())
            f.setPixelSize(px)
            f.setBold(True)
            fm = QFontMetrics(f)
            if fm.horizontalAdvance(self.full) <= max(10, self.width() - 2):
                break
        t = fm.elidedText(self.full, Qt.ElideRight, max(10, self.width() - 2))
        css = f"font-weight:600;font-size:{px}px;"
        if css != self.styleSheet():
            self.setStyleSheet(css)
        self.setText(t)
        self.setToolTip(self.full if t != self.full else "")

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fit()
