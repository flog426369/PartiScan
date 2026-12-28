"""Work modes (like MuseScore or Dorico): Source → Recognition → Corrections → Export.

- ModeBar: mode tabs in the command bar; a mode is accessible only if the previous step is
  done (tooltip: what is missing).
- SourcePane: pages of the document (open, paste, rotate, crop, split, contrast, network
  restoration) and score type; "Next ▸".
- StructurePane: Recognition mode — launching the reading and the staves and instruments
  window (full score).
- ExportPane: MusicXML, MIDI, sending to Dorico / MuseScore / Sibelius, options.
"""
from __future__ import annotations


from ..i18n import tr
from ..platform_keys import for_os
from .ask import ask
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMenu, QMessageBox,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QToolButton, QVBoxLayout, QWidget)

MODES = ("source", "structure", "edition", "export")
MODE_LABELS = {"source": "1. Source", "structure": "2. Reconnaissance", "edition": "3. Corrections", "export": "4. Export"}


def _tr_ui(text: str) -> str:
    from ..i18n import tr
    return tr(text)


def _colors():
    from .. import theme
    return theme.colors()


def _accent():
    from ..theme import accent
    return accent()



def _ui_name(name: str) -> str:
    from ..i18n_instruments import ui_name
    return ui_name(name)


def _ui_family(fam: str) -> str:
    from ..i18n_instruments import ui_family
    return ui_family(fam)

class ModeBar(QWidget):
    """Mode tabs: text, active mode underlined with the main colour."""
    mode_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(2)
        c = _colors()
        self.buttons: dict[str, QToolButton] = {}
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for k, m in enumerate(("home",) + MODES):
            b = QToolButton()
            b.setText("Accueil" if m == "home" else MODE_LABELS[m])
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                f"QToolButton{{color:{c['bar_fg']};background:transparent;border:0;"
                "border-bottom:3px solid transparent;border-radius:0;padding:6px 9px 4px 9px;"
                "font-size:15px;font-weight:600;}"
                f"QToolButton:hover{{background:{c['bar_hover']};}}"
                f"QToolButton:checked{{border-bottom:3px solid {_accent()};}}"
                "QToolButton:disabled{color:rgba(128,128,128,140);}")
            b.clicked.connect(lambda _=False, m=m: self.mode_requested.emit(m))
            self.group.addButton(b)
            self.buttons[m] = b
            lay.addWidget(b)

    def set_current(self, mode: str):
        b = self.buttons.get(mode)
        if b is not None:
            b.setChecked(True)

    def set_pending(self, mode: str, on: bool):
        """Orange dot in front of the mode name: changes not yet applied."""
        b = self.buttons.get(mode)
        if b is None or bool(b.property("pending")) == bool(on):
            return
        b.setProperty("pending", bool(on))
        if on:
            pm = QPixmap(14, 14)
            pm.fill(Qt.transparent)
            from PySide6.QtGui import QPainter
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#d9730d"))
            p.drawEllipse(2, 2, 10, 10)
            p.end()
            b.setIcon(QIcon(pm))
            b.setIconSize(QSize(10, 10))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setToolTip((b.toolTip() + "\n" if b.toolTip() else "") + "Modifications pas encore appliquées")
        else:
            b.setIcon(QIcon())
            b.setToolButtonStyle(Qt.ToolButtonTextOnly)

    def set_state(self, mode: str, enabled: bool, visible: bool = True, tip: str = ""):
        b = self.buttons[mode]
        b.setVisible(visible)
        b.setEnabled(enabled)
        b.setToolTip(tip)


# ---------------------------------------------------------------------- Source
def _red_square():
    """Red square icon (the Stop button while the recognition runs)."""
    from PySide6.QtGui import QIcon, QPainter, QPixmap
    pm = QPixmap(48, 48)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#e0312b"))
    p.drawRoundedRect(6, 6, 36, 36, 5, 5)
    p.end()
    return QIcon(pm)


def _tool_button(text, icon_name=None, tip="", menu=None, primary=False):
    from .icons import flat_icon
    c = _colors()
    b = QToolButton()
    b.setText(text)
    b.setToolTip(tip or text)
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if icon_name else Qt.ToolButtonTextOnly)
    if icon_name:
        ic = flat_icon(icon_name, "#ffffff" if primary else c["text"])
        if ic is not None:
            b.setIcon(ic)
            b.setIconSize(QSize(18, 18))
    if menu is not None:
        b.setMenu(menu)
        b.setPopupMode(QToolButton.InstantPopup)
    if primary:
        b.setStyleSheet(f"QToolButton{{background:{_accent()};color:#ffffff;border:0;border-radius:5px;"
                        "padding:6px 14px;font-weight:600;font-size:13px;}"
                        "QToolButton:hover{background:" + QColor(_accent()).lighter(112).name() + ";}"
                        "QToolButton:disabled{background:rgba(128,128,128,90);}")
    else:
        b.setStyleSheet("QToolButton{border:1px solid rgba(128,128,128,90);border-radius:5px;padding:5px 8px;"
                        "font-size:13px;}QToolButton:hover{background:rgba(128,128,128,45);}"
                        "QToolButton::menu-indicator{subcontrol-position:right center;right:4px;}"
                        "QToolButton[popupMode=\"1\"]{padding-right:22px;}"
                        "QToolButton::menu-button{border:0;border-left:1px solid rgba(128,128,128,90);"
                        "background:transparent;width:18px;}")
    return b


def mode_bar_frame(name: str):
    """Frame of a mode's toolbar (same look in all modes) and its layout."""
    c = _colors()
    bar = QFrame()
    bar.setObjectName(name)
    bar.setStyleSheet(f"QFrame#{name}{{background:{c['panel']};border-bottom:1px solid {c['border']};}}"
                      f"QFrame#{name} QToolButton, QFrame#{name} QLabel{{color:{c['text']};}}")
    bar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    bl = QHBoxLayout(bar)
    bl.setContentsMargins(8, 6, 8, 6)
    bl.setSpacing(5)
    return _BarScroll(bar, c), bl


class _BarScroll(QScrollArea):
    """Bar of a mode that does not need its full width: on a narrow screen, it scrolls
    horizontally (otherwise the window overflows the screen, the Score panel no longer
    widens and the bottom right is cut off)."""

    def __init__(self, bar, c):
        super().__init__()
        self.bar = bar
        self.area = self
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setStyleSheet(f"QScrollArea{{background:{c['panel']};border:0;}}")
        self.setWidget(bar)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.horizontalScrollBar().rangeChanged.connect(lambda *_: QTimer.singleShot(0, self._fit))
        self.horizontalScrollBar().rangeChanged.connect(lambda *_: QTimer.singleShot(0, self._compact))
        self.compactable = []      # buttons reduced to their icon when the bar lacks room
        self.on_compact = None     # called with True (lack of room) or False: shorter texts
        self._compact_at = None    # width needed with their text
        self._fit()

    def minimumSizeHint(self):  # noqa: N802
        return QSize(80, self.height())

    def sizeHint(self):  # noqa: N802
        return QSize(self.bar.sizeHint().width(), self.height())

    def _fit(self):
        h = self.bar.sizeHint().height()
        sb = self.horizontalScrollBar()
        if sb.maximum() > 0:
            h += sb.sizeHint().height()
        if self.minimumHeight() != h or self.maximumHeight() != h:
            self.setFixedHeight(h)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        QTimer.singleShot(0, self._fit)
        QTimer.singleShot(0, self._compact)

    def _compact(self):
        """Narrow window: the buttons with an icon lose their text (tooltip kept), rather than
        pushing the end of the bar out of view; the text comes back when there is room."""
        if not self.compactable:
            return
        room = self.viewport().width()
        if self._compact_at is None:
            need = self.bar.minimumSizeHint().width()
            if need > room:
                self._compact_at = need
                for b in self.compactable:
                    b.setToolButtonStyle(Qt.ToolButtonIconOnly)
                if self.on_compact is not None:
                    self.on_compact(True)
        elif room >= self._compact_at:
            self._compact_at = None
            for b in self.compactable:
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            if self.on_compact is not None:
                self.on_compact(False)


def segmented(options, on_change=None, tip: str = ""):
    """Exclusive choice as joined buttons (bottom bar: Before | After, Page | Overview).
    options: [(key, label, tooltip)]. Returns (widget, {key: button})."""
    w = QWidget()
    w.setObjectName("segmented")
    w.setAttribute(Qt.WA_StyledBackground, True)
    w.setStyleSheet("QWidget#segmented{background:rgba(128,128,128,40);border-radius:6px;}"
                    "QWidget#segmented QToolButton{border:0;border-radius:5px;padding:2px 10px;font-size:12px;}"
                    "QWidget#segmented QToolButton:hover{background:rgba(128,128,128,60);}"
                    f"QWidget#segmented QToolButton:checked{{background:{_accent()};color:#ffffff;font-weight:600;}}")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(2, 2, 2, 2)
    lay.setSpacing(2)
    grp = QButtonGroup(w)
    grp.setExclusive(True)
    btns = {}
    for key, label, t in options:
        b = QToolButton()
        b.setText(label)
        b.setCheckable(True)
        b.setFocusPolicy(Qt.NoFocus)
        b.setToolTip(t or tip or label)
        grp.addButton(b)
        lay.addWidget(b)
        btns[key] = b
        if on_change is not None:
            b.clicked.connect(lambda _=False, k=key: on_change(k))
    w._group = grp
    return w, btns


def vsep():
    sep = QFrame()
    sep.setFrameShape(QFrame.VLine)
    sep.setStyleSheet("color:rgba(128,128,128,90);")
    return sep


def _nav_pill(w, prev_b, next_b, name="errnav"):
    """Navigator "◀ N … to check ▶": a single pill tinted with the theme colour, thin chevrons in
    that colour (same look in every mode)."""
    from .icons import flat_icon
    acc = QColor(_accent())
    r_, g_, b_ = acc.red(), acc.green(), acc.blue()
    w.setObjectName(name)
    w.setAttribute(Qt.WA_StyledBackground, True)
    w.setStyleSheet(f"QWidget#{name}{{background:rgba({r_},{g_},{b_},28);"
                    f"border:1px solid rgba({r_},{g_},{b_},110);border-radius:9px;}}")
    for b, icon_name in ((prev_b, "prev"), (next_b, "next")):
        b.setText("")
        b.setIcon(flat_icon(icon_name, acc.lighter(115).name()))
        b.setIconSize(QSize(16, 16))
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        b.setFixedSize(30, 28)
        b.setCursor(Qt.PointingHandCursor)
        b.setStyleSheet("QToolButton{background:transparent;border:0;border-radius:7px;padding:0;}"
                        f"QToolButton:hover{{background:rgba({r_},{g_},{b_},60);}}"
                        f"QToolButton:pressed{{background:rgba({r_},{g_},{b_},95);}}")


def count_text(n: int, noun: tuple, suffix: str = "à vérifier") -> str:
    """"1 page à vérifier", "3 points à vérifier": the counter names what it counts."""
    return f"{n} {noun[0] if n == 1 else noun[1]} {suffix}"


class CheckNav(QWidget):
    """"To check" list of a mode: ◀ "N to check ▾" ▶ (F8 / Shift+F8). provider() gives [(text,
    action)]; step(±1) goes to the next / previous item; the menu lists them."""

    def __init__(self, provider, step=None, empty: str = "Rien à vérifier", parent=None,
                 noun: tuple = ("point", "points")):
        super().__init__(parent)
        self.provider = provider
        self.noun = noun
        self._step = step
        self.empty = empty
        self.k = -1
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.prev_b = _tool_button("◀", None, "Élément précédent à vérifier (Maj+F8)")
        self.prev_b.clicked.connect(lambda: self.step(-1))
        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._fill)
        self.lbl = _tool_button("", None, "Éléments à vérifier dans ce mode", self.menu)
        self.next_b = _tool_button("▶", None, "Élément suivant à vérifier (F8)")
        self.next_b.clicked.connect(lambda: self.step(1))
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)
        _nav_pill(self, self.prev_b, self.next_b, "checknav")
        self.lbl.setStyleSheet("QToolButton{border:0;background:transparent;padding:0 8px;}"
                               "QToolButton::menu-indicator{image:none;width:0;}")
        for b in (self.prev_b, self.lbl, self.next_b):
            lay.addWidget(b)
        self.refresh()

    def _show_if(self, on: bool):
        """Visible only if there is something to check (without a parent: nothing to show)."""
        if not on:
            self.hide()
        elif self.parentWidget() is not None:
            self.show()

    def items(self):
        try:
            return list(self.provider() or [])
        except Exception:  # noqa: BLE001 — liste indicative
            return []

    def refresh(self, items=None):
        items = self.items() if items is None else items
        n = len(items)
        self.lbl.setText(count_text(n, self.noun) + " ▾" if n else self.empty)
        c = "#d9730d" if n else "rgba(128,128,128,200)"
        self.lbl.setStyleSheet(self.lbl.styleSheet().split("/*n*/")[0] + f"/*n*/QToolButton{{color:{c};font-weight:600;}}")
        for b in (self.prev_b, self.next_b):
            b.setEnabled(n > 0)
            b.setVisible(n > 0)   # nothing to check: arrows hidden (shorter bar)
        if self.empty == "Rien à vérifier":
            self._show_if(n > 0)   # nothing to check: the mention disappears from the bar
        return n

    def _fill(self):
        self.menu.clear()
        items = self.items()
        for k, (text, fn) in enumerate(items[:40]):
            self.menu.addAction(text, lambda k=k, fn=fn: (setattr(self, "k", k), fn()))
        if len(items) > 40:
            a = self.menu.addAction(f"… et {len(items) - 40} autre(s) (flèches ou F8)")
            a.setEnabled(False)
        if not items:
            a = self.menu.addAction(self.empty)
            a.setEnabled(False)

    def step(self, d: int):
        if self._step is not None:
            self._step(d)
            self.refresh()
            return
        items = self.items()
        if not items:
            self.refresh(items)
            return
        self.k = (self.k + d) % len(items) if self.k >= 0 or d > 0 else len(items) - 1
        self.k = min(self.k, len(items) - 1)
        items[self.k][1]()
        self.refresh(items)


class Notice(QFrame):
    """Information banner built into a mode (instead of a window): text and buttons."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("notice")
        from ..theme import colors as _cols, status as _st
        s_, c_ = _st("info"), _cols()
        self.setStyleSheet(f"QFrame#notice{{background:{s_['bg']};border-bottom:1px solid {s_['border']};}}"
                           f"QFrame#notice QLabel{{color:{s_['fg']};font-size:13px;}}"
                           f"QFrame#notice QToolButton{{color:{s_['fg']};border:1px solid {s_['border']};"
                           f"border-radius:5px;padding:3px 10px;background:{c_['base']};font-size:12px;}}"
                           f"QFrame#notice QToolButton:hover{{background:{s_['bg']};}}")
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(12, 6, 8, 6)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        self.lay.addWidget(self.text, 1)
        self._buttons = []
        self.hide()

    def show_notice(self, text: str, buttons=()):
        """buttons: [(label, action)]; a "✕" closes the banner."""
        for b in self._buttons:
            b.hide()   # (not setParent(None): a detached widget can flash as a small window)
            b.deleteLater()
        self._buttons = []
        for lbl, fn in list(buttons) + [("✕", None)]:
            b = QToolButton()
            b.setText(lbl)
            b.clicked.connect(lambda _=False, fn=fn: (fn() if fn else None, self.hide()))
            self.lay.addWidget(b)
            self._buttons.append(b)
        self.text.setText(text)
        self.show()


def next_button(text: str, tip: str = ""):
    """"Next step" button: always on the right of the mode bar, solid blue."""
    return _tool_button(text, None, tip or text, primary=True)


class SourcePane(QWidget):
    """Source mode: the page (or the selection of pages in the panel) and its processing.
    win: main window (provides the page operations)."""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        c = _colors()
        bar, bl = mode_bar_frame("sourcebar")
        w = win
        w._mode_common(bl)
        # documents
        m_open = QMenu(self)
        m_open.addAction("Ouvrir des PDF ou des images…", w.open_files)
        m_open.addAction("Coller une copie d'écran (ajouter les pages)", lambda: w.paste_capture(replace=False))
        m_open.addAction("Coller une copie d'écran (remplacer la partition)", lambda: w.paste_capture(replace=True))
        bl.addWidget(_tool_button("Ajouter", "open",
                                  for_os("Ajouter des pages : ouvrir un document ou coller une copie d'écran "
                                         "(Win+Maj+S), en ajout ou en remplacement"), m_open))
        self.checks = CheckNav(lambda: w._checks_source(), empty="Rien à vérifier")
        bl.addWidget(self.checks)
        # page(s)
        m_rot = QMenu(self)
        m_rot.addAction("90° à gauche", lambda: w._rotate_pages(self.pages(), 1))
        m_rot.addAction("90° à droite", lambda: w._rotate_pages(self.pages(), -1))
        m_rot.addAction("Retourner (180°)", lambda: w._rotate_pages(self.pages(), 2))
        m_cut = QMenu(self)
        from .source_tools import fill_split_menu
        fill_split_menu(m_cut, lambda how: w._split_pages(self.pages(), how), c["text"])
        self.del_b = _tool_button("Supprimer", None, "Supprimer la page ou les pages sélectionnées")
        self.del_b.clicked.connect(lambda: self.pages() and w._delete_pages(self.pages()))
        self._page_menus = (m_rot, m_cut)
        self.del_b.hide()
        from .source_tools import TOOL_ICONS, _icon
        self.auto_b = _tool_button("Optimiser", None, "Optimiser automatiquement la page ou les pages sélectionnées "
                                   "(résolution, redressement, recadrage, contraste, nettoyage, restauration)")
        self.auto_b.setIcon(_icon(TOOL_ICONS["auto"], c["text"]))
        self.auto_b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.auto_b.clicked.connect(lambda: self.pages() and w.auto_prep_now(self.pages()))
        bl.addWidget(self.auto_b)
        self.auto_b.hide()   # ("Optimise automatically": main action of the right panel)
        self.compare_b = _tool_button("Avant / après", None, "Basculer entre l'image traitée (après) et l'image "
                                      "d'origine, sans les traitements (avant) ; l'image affichée est indiquée en "
                                      "haut à gauche de la page")
        self.compare_b.setIcon(_icon(TOOL_ICONS["compare"], c["text"]))
        self.compare_b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.compare_b.setCheckable(True)
        self.compare_b.toggled.connect(lambda _on: self._show_image())
        # (Before / After: bottom bar, with the zoom; see below)
        bl.addStretch(1)
        # project type: "Project information" screen (no longer in this bar); here, only "Detection…" during
        # automatic detection
        self._override = ""      # user's choice (otherwise: detection)
        self._detecting = False
        self.kind_label = QLabel("")
        self.kind_label.setStyleSheet("color:rgba(128,128,128,220);font-size:12px;")
        bl.addWidget(self.kind_label)
        bl.addSpacing(6)
        # next step (Ctrl+Enter); main action: blue button of the window (blue_button)
        self.next_b = next_button("2. Reconnaissance ▸", "Étape suivante (Ctrl+Entrée) : détecter les portées, "
                                  "vérifier les instruments, lire")
        self.next_b.clicked.connect(lambda: w.source_next())
        bl.addWidget(self.next_b)
        self.next_b.hide()   # next step: the mode tab (single row)
        self.bar = bar
        lay.addWidget(bar)
        # tools (left) | page | image settings (right)
        from .page_viewer import PageViewer
        from .source_tools import CanvasTools, PrepPanel, ToolStrip
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.strip = ToolStrip()
        # operations on the page (or the selected pages), with the tools: icons, submenus
        from .source_tools import PAGE_ICONS, _icon as _ic2, strip_button
        m_rot2 = QMenu(self)
        for key_, txt_, k_ in (("rot_left", "90° à gauche", 1), ("rot_right", "90° à droite", -1),
                               ("rot_180", "Retourner (180°)", 2)):
            m_rot2.addAction(_ic2(PAGE_ICONS[key_], c["text"]), txt_,
                             lambda k_=k_: self.pages() and w._rotate_pages(self.pages(), k_))
        m_cut2 = QMenu(self)
        fill_split_menu(m_cut2, lambda how: w._split_pages(self.pages(), how), c["text"])
        for m_ in (m_rot2,):
            m_.setStyle(m_cut2.style())   # large icons, like the Split menu
        self.rot_b = strip_button(PAGE_ICONS["rotate"], "Pivoter la page (ou les pages sélectionnées)",
                                  menu=m_rot2)
        self.cut_b = strip_button(PAGE_ICONS["split"], "Découper : feuille qui porte plusieurs pages",
                                  menu=m_cut2)
        self.del2_b = strip_button(PAGE_ICONS["delete"], "Supprimer la page ou les pages sélectionnées (Suppr "
                                   "dans le volet Partition)")
        self.del2_b.clicked.connect(lambda: self.pages() and w._delete_pages(self.pages()))
        self.strip.insert_group([self.rot_b, self.cut_b, self.del2_b])
        body.addWidget(self.strip)
        self.viewer = PageViewer(self._load, 0, 0, header=False)
        # display options of the mode, in the bottom bar: original (before) or processed image
        seg, sb = segmented([("before", "Avant", "Image d'origine, sans les traitements"),
                             ("after", "Après", "Image traitée (celle qui est lue)")],
                            lambda k: self.compare_b.setChecked(k == "before"))
        sb["after"].setChecked(True)
        self.compare_b.toggled.connect(lambda on: sb["before" if on else "after"].setChecked(True))
        self.compare_seg = seg
        self.viewer.add_bar_widget(seg)
        body.addWidget(self.viewer, 1)
        self.panel = PrepPanel()
        body.addWidget(self.panel)
        # advanced settings panel: closed at each opening; toolbar button
        self.panel.setVisible(False)
        self.strip.panel_b.setChecked(False)
        self.strip.panel_b.toggled.connect(self._panel_toggled)
        # size of the eraser and of the pen: right-click on the tool
        for key, spin, lab in (("erase", self.panel.eraser, "Taille de la gomme"),
                               ("line", self.panel.pen, "Largeur du trait")):
            b_ = self.strip.buttons[key]
            b_.setToolTip(b_.toolTip() + " — clic droit : " + lab.lower())
            b_.setContextMenuPolicy(Qt.CustomContextMenu)
            b_.customContextMenuRequested.connect(
                lambda _p, b_=b_, spin=spin, lab=lab: self._size_menu(b_, spin, lab))
        lay.addLayout(body, 1)
        self.info = self.viewer.info   # bottom bar: page information and zoom
        # displayed image (before / after), at the top left of the page
        self.shown_badge = QLabel(self.viewer.view)
        self.shown_badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.shown_badge.move(12, 10)
        self.shown_badge.hide()
        self.tools = CanvasTools(self.viewer, self._crop_drawn, self._line_drawn, self._stroke_drawn,
                                 lambda: (self.panel.eraser.value(), self.panel.pen.value()))
        self.strip.tool_changed.connect(self._tool_changed)
        self.panel.held_changed.connect(self._held_changed)
        self.panel.apply_asked.connect(self.apply_held)
        self._space_cache = {}

    def _size_menu(self, btn, spin, label):
        """Right-click on the eraser or the pen: its size."""
        from PySide6.QtWidgets import QSpinBox, QWidgetAction
        m = QMenu(self)
        m.addSection(label)
        box = QWidget()
        hl = QHBoxLayout(box)
        hl.setContentsMargins(12, 4, 12, 4)
        sb = QSpinBox()
        sb.setRange(spin.minimum(), spin.maximum())
        sb.setSuffix(spin.suffix())
        sb.setValue(spin.value())
        sb.valueChanged.connect(spin.setValue)
        hl.addWidget(sb)
        wa = QWidgetAction(m)
        wa.setDefaultWidget(box)
        m.addAction(wa)
        for v in ((8, 16, 24, 48, 96) if spin is self.panel.eraser else (1, 2, 3, 5, 8)):
            a = m.addAction(f"{v} px", lambda v=v: spin.setValue(v))
            a.setCheckable(True)
            a.setChecked(spin.value() == v)
        m.exec(btn.mapToGlobal(btn.rect().topRight()))

    # pages concerned: selection of the panel, otherwise the displayed page
    def pages(self):
        sel = self.win._selected_pages()
        if sel:
            return sel
        return [self.win.current_page] if self.win.current_page is not None else []

    def _load(self, i):
        from .page_viewer import gray_to_qimage
        pages = list(self.win.project.pages)
        if not (0 <= i < len(pages)):
            return QImage()
        held = self._held_prep(pages[i])
        if held is not None:
            return gray_to_qimage(self._held_image(pages[i], held))
        return gray_to_qimage(self.win.project.load_page_gray(pages[i]))

    def _held_prep(self, page):
        """Settings of the displayed page with the changes of the panel not applied yet (None: nothing to preview)."""
        panel = getattr(self, "panel", None)
        if panel is None or not panel.has_held() or page is not self._page():
            return None
        return self._resolve(page, panel.held())

    def _resolve(self, page, held, auto=None) -> dict:
        """Settings of a page with held changes: those left to PartiScan are worked out for this page.
        auto: automatic optimisation already computed."""
        from .. import source_prep as SP
        from .source_tools import AUTO, OPS
        base = held.get("base")
        prep = ({} if base == "orig" else dict(auto if auto is not None else self._auto_prep(page))
                if base == "auto" else dict(getattr(page, "prep", None) or {}))
        for op in OPS:   # (in this order: the angle depends on the scale, the frame on both)
            if op not in held:
                continue
            val = held[op]
            if val == AUTO:
                key = (page.image_file, getattr(page, "orig_file", ""), op, prep.get("scale"),
                       prep.get("deskew") if op == "crop" else None)
                memo = self.__dict__.setdefault("_auto_memo", {})
                if key not in memo:
                    if len(memo) > 50:
                        memo.clear()
                    memo[key] = self._auto_value(page, op, prep)
                val = memo[key]
            if val or op in ("scale", "deskew", "clean", "restore"):
                prep[op] = dict(val) if op == "levels" else val
            else:
                prep.pop(op, None)
        if any(op in held for op in OPS):
            prep["auto"] = [k for k in prep.get("auto", []) if k not in held]
        return {} if SP.is_empty(prep) else prep

    def _auto_value(self, page, op, prep):
        from .. import source_prep as SP
        base = self.win.project.base_gray(page)
        if op == "scale":
            sp = self._space(page)
            return round(max(0.5, min(2.5, SP.TARGET_SPACE / sp)), 3) if sp > 4 else prep.get("scale", 1.0)
        if op == "deskew":
            from ..omr.image import binarize, estimate_skew
            return round(float(estimate_skew(binarize(SP.apply_scale(base, float(prep.get("scale", 1.0) or 1.0))))), 2)
        return SP.content_box(SP.pre_crop(base, prep))

    def _auto_prep(self, page) -> dict:
        """Automatic optimisation of a page (kept: also needed when it is applied)."""
        key = (page.image_file, getattr(page, "orig_file", ""))
        if getattr(self, "_auto_cache", (None, None))[0] != key:
            from .. import source_prep as SP
            pr = self.win.project
            base, digital = pr.base_gray(page), pr.page_digital(page)
            prep = SP.auto(base, digital, "" if digital else SP.page_quality(base))
            SP.final_quality(prep, "")
            self._auto_cache = (key, prep)
        return self._auto_cache[1]

    def _held_image(self, page, prep):
        """Preview of the settings not applied yet: nothing changes in the project."""
        key = self._image_key(page, prep)
        if getattr(self, "_held_cache", (None, None))[0] != key:
            from PySide6.QtWidgets import QApplication
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self._held_cache = (key, self.win.project.processed(page, prep))
            finally:
                QApplication.restoreOverrideCursor()
        return self._held_cache[1]

    @staticmethod
    def _image_key(page, prep):
        return (page.image_file, getattr(page, "orig_file", ""), repr(sorted(prep.items())))

    def refresh(self):
        """Pages or displayed page changed."""
        pr = self.win.project
        pages = list(pr.pages)
        cur = self.win.current_page
        i = pages.index(cur) if cur in pages else 0
        v = self.viewer
        v.count = len(pages)
        v.index = -1
        v.__dict__.pop("_pre", None)
        # same page as before (retouch: eraser, pen, setting): the view does not move (it went back to the top
        # of the page after each eraser stroke)
        key = pages[i].image_file if pages else None
        keep = None
        if key is not None and key == getattr(self, "_view_key", None):
            keep = (v.view.horizontalScrollBar().value(), v.view.verticalScrollBar().value(), v.fit)
            v.fit = False
        self._view_key = key
        if pages:
            v.show_page(i)
            if keep is not None:
                v.fit = keep[2]
                v.view.horizontalScrollBar().setValue(keep[0])
                v.view.verticalScrollBar().setValue(keep[1])
        else:
            v.item.setPixmap(QPixmap())
            v.label.setText("Aucune page : Ajouter")
        for b in (self.del_b, self.auto_b, self.compare_b) + tuple(
                getattr(self, k_, None) for k_ in ("rot_b", "cut_b", "del2_b") if getattr(self, k_, None)):
            b.setEnabled(bool(pages))
        self._sync_kind()
        if pages and not pr.score.parts and getattr(self.win, "_detected_layout", None) is None \
                and self.win.bg is None and not self._detecting and self.win.mode == "source":
            from PySide6.QtCore import QTimer
            self._detecting = True
            QTimer.singleShot(0, self._detect)
        self._update_next()
        page = cur if cur in pages else (pages[0] if pages else None)
        self._sync_panel(page)
        self._update_badge(page)
        if self.strip.tool() == "crop" or self.compare_b.isChecked():
            self._show_image()
        if page is not None:
            bits = [f"Page {pages.index(page) + 1} / {len(pages)}"]
            if getattr(page, "prep", None):
                from ..source_prep import describe
                bits.append(", ".join(describe(page.prep)))
            if page.read:
                bits.append("lue — " + (f"{len(page.staves)} portée(s)" if page.staves else "aucune portée"))
            n_sel = len(self.win._selected_pages())
            if n_sel > 1:
                bits.append(f"{n_sel} pages sélectionnées : les outils s'appliquent à toutes")
            self.info.setText(" · ".join(bits))
        else:
            self.info.setText(for_os("Ouvrez un PDF ou des images, ou collez une copie d'écran (Win+Maj+S)."))

    # -------------------------------------------------- image preparation
    def _page(self):
        pr = self.win.project
        pages = list(pr.pages)
        cur = self.win.current_page
        return cur if cur in pages else (pages[0] if pages else None)

    def _scope_pages(self):
        key = self.panel.scope()
        if key == "all":
            return list(self.win.project.pages)
        if key == "sel":
            return self.win._selected_pages()
        p = self._page()
        return [p] if p is not None else []

    def update_scope(self):
        """Number of pages of each choice of the footer, and of those already read."""
        def n(pages):
            return len(pages), sum(1 for p in pages if p.read)
        page = self._page()
        self.panel.set_counts(page=n([page] if page is not None else []), sel=n(self.win._selected_pages()),
                              all=n(list(self.win.project.pages)))

    def _space(self, page):
        k = (page.image_file, getattr(page, "orig_file", ""))
        if k not in self._space_cache:
            from ..source_prep import staff_space
            try:
                self._space_cache[k] = staff_space(self.win.project.base_gray(page))
            except Exception:  # noqa: BLE001
                self._space_cache[k] = 0.0
        return self._space_cache[k]

    def _sync_panel(self, page, widgets=True):
        if page is None:
            self.panel.show_prep({}, {}, "Aucune page.")
            return
        prep = getattr(page, "prep", None) or {}
        from ..source_prep import describe
        tip = ", ".join(describe(prep)) if prep else "image d'origine, sans traitement."
        busy = not prep and page.index in getattr(self.win, "_prep_busy", set())
        txt = f"Page {page.index + 1} : " + ("préparation automatique en cours…" if busy else
                                             "déjà lue" if page.read else "pas encore lue")
        self.panel.show_prep(prep, self._held_prep(page), txt, tip, self._space(page), widgets)
        self.update_scope()

    def _held_changed(self, sync: bool):
        """Change held by the panel, or dropped: preview of the page."""
        from PySide6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._sync_panel(self._page(), sync)
            self._show_image()
        finally:
            QApplication.restoreOverrideCursor()

    def _panel_toggled(self, on):
        if not on and not self.leave_settings():
            self.strip.panel_b.setChecked(True)
            return
        self.panel.setVisible(on)

    def leave_settings(self) -> bool:
        """Something else is about to be done: settings not applied yet are applied or dropped, as the user
        chooses. False: the user stays here."""
        panel = self.panel
        panel._flush()
        if not panel.has_held() or getattr(self, "_asking", False):
            return not panel.has_held()
        page = self._page()
        if page is None or (panel.scope() == "page" and not panel.changes()):
            panel.drop()   # (nothing would change)
            return True
        from ..i18n import tr
        lines = [f"•  {tr(s)} : {tr(a)} → {tr(b)}" for s, a, b in panel.changes()] or \
            [f"•  {tr(panel.foot_title.text())}"]
        note = panel.note_text()
        text = (tr("Ces réglages ne sont encore qu'un aperçu.") + "\n\n" + "\n".join(lines)
                + ("\n\n" + note if note else ""))
        sb = QMessageBox.StandardButton
        self._asking = True
        try:
            r = ask(self.win, tr(f"Appliquer les réglages de la page {page.index + 1} ?"), text,
                    sb.Yes | sb.No | sb.Cancel, yes=panel.apply_text(), no="Ne pas appliquer", cancel="Rester ici")
        finally:
            self._asking = False
        if r == sb.Yes:
            return self.apply_held()
        if r == sb.No:
            panel.drop()
            return True
        return False

    def _update_badge(self, page):
        """Marker at the top left of the page: original (before) or processed (after) image."""
        b = self.shown_badge
        # badge only for the unusual state (original image shown): the processed image is the normal view,
        # already shown by the Before / After switch of the bottom bar
        before = self.compare_b.isChecked()
        if page is None or not (before or self._held_prep(page) is not None):
            b.hide()
            return
        txt, col = (("AVANT — image d'origine, sans traitement", "#d9730d") if before else
                    ("APERÇU — réglages pas encore appliqués", "#2f6fbf"))
        b.setText(txt)
        b.setStyleSheet(f"QLabel{{background:{col};color:white;font-weight:700;font-size:12px;"
                        "padding:4px 10px;border-radius:10px;}")
        b.adjustSize()
        b.show()
        b.raise_()

    def _show_image(self):
        """Displayed image: processed (normal), original (before / after), or straightened without
        cropping with the current frame (Crop tool)."""
        page = self._page()
        v = self.viewer
        self.tools.show_crop(None)
        self._update_badge(page)
        if page is None:
            return
        tool = self.strip.tool()
        # same page as before (retouch: eraser, pen, setting): the view does not move
        same = getattr(self, "_shown_key", None) == (page.image_file, tool, self.compare_b.isChecked())
        self._shown_key = (page.image_file, tool, self.compare_b.isChecked())
        keep = (v.view.horizontalScrollBar().value(), v.view.verticalScrollBar().value(), v.fit) if same else None
        if not self.compare_b.isChecked() and tool != "crop":
            v.index = -1
            v.__dict__.pop("_pre", None)
            if keep is not None:
                v.fit = False   # no new fit to width (it went back to the top of the page)
            v.show_page(list(self.win.project.pages).index(page))
            if keep is not None:
                v.fit = keep[2]
                v.view.horizontalScrollBar().setValue(keep[0])
                v.view.verticalScrollBar().setValue(keep[1])
            return
        from .page_viewer import gray_to_qimage
        from .. import source_prep as SP
        pr = self.win.project
        base = pr.base_gray(page)
        prep = self._held_prep(page) or getattr(page, "prep", None) or {}
        if self.compare_b.isChecked():
            g = base
        else:
            g = SP.apply(base, prep, skip=("crop", "strokes"))
        v.item.setPixmap(QPixmap.fromImage(gray_to_qimage(g)))
        v.scene.setSceneRect(v.item.boundingRect())
        if v.fit:
            v.fit_width()
        if tool == "crop" and not self.compare_b.isChecked():
            x0, y0, x1, y1 = SP.crop_px(g.shape, prep.get("crop") or [])
            self.tools.show_crop((x0, y0, x1 - x0, y1 - y0))

    def _tool_changed(self, tool):
        self.tools.set_tool(tool)
        self._show_image()
        hints = {"crop": "Recadrer : tracez le cadre à garder ; « Page entière » dans le panneau pour l'annuler.",
                 "deskew": "Redresser : tracez un trait le long d'une ligne de portée.",
                 "erase": "Gomme : glissez sur ce qu'il faut effacer (taille dans le panneau).",
                 "line": "Trait : tracez le trait à ajouter (largeur dans le panneau)."}
        if tool in hints:
            self.win.statusBar().showMessage(hints[tool], 8000)

    def apply_held(self) -> bool:
        """Held settings applied to the pages chosen in the footer (one undo step). False: nothing could be done,
        they are still held."""
        w, panel = self.win, self.panel
        held, pages, page = panel.held(), self._scope_pages(), self._page()
        if not held:
            return True
        if not pages or w._page_locked_msg():
            return False
        w.wait_preps()   # (can take pages without music out)
        pages = [p for p in pages if any(p is q for q in w.project.pages)]
        autos, images = {}, {}
        if held.get("base") == "auto":
            autos, images = w._auto_prep_parallel(pages)
            if len(held) > 1:
                images = {}
        kept = getattr(self, "_held_cache", None)
        shown = self._held_prep(page) if page is not None else None
        if kept is not None and shown and kept[0] == self._image_key(page, shown):
            images[page.index] = kept[1]   # (already computed for the preview)
            autos.pop(page.index, None)
        preps = {}

        def upd(p, _prep):
            preps[p.index] = self._resolve(p, held, autos.get(p.index))
            return dict(preps[p.index])
        names = {"scale": "Résolution", "deskew": "Redressement", "crop": "Recadrage", "levels": "Contraste",
                 "clean": "Nettoyage", "restore": "Restauration"}
        base = {"auto": "Optimisation automatique", "orig": "Image d'origine"}
        label = base.get(held.get("base")) or (names[next(iter(held))] if len(held) == 1 else "Réglages de l'image")
        panel.forget()
        self._held_cache = (None, None)
        panel.set_scope("page")
        done = w.prep_pages(pages, upd, label, images)
        if done:
            n = len(pages)
            w.statusBar().showMessage("Réglages appliqués à la page." if n == 1 else
                                      f"Réglages appliqués à {n} pages.", 4000)
            if held.get("base") == "auto":
                from ..source_prep import describe
                w.notif_button.add("Optimisation automatique", "\n".join(
                    f"Page {p.index + 1} : " + (", ".join(describe(p.prep)) or "rien à faire") for p in pages))
        self._sync_panel(self._page())
        self._show_image()
        return True

    def _tool_ready(self, page) -> bool:
        """Drawing on the page: what is drawn is applied at once, so held settings are settled first. False: the
        image is no longer the one that was drawn on."""
        self.panel._flush()
        if not self.panel.has_held():
            return True
        shown = self._held_prep(page)
        if not self.leave_settings():
            return False
        from .source_tools import OPS, norm
        now = getattr(page, "prep", None) or {}
        return all(norm(op, now.get(op)) == norm(op, shown.get(op)) for op in OPS)

    def _crop_drawn(self, x, y, wd, ht):
        page = self._page()
        if page is None:
            return
        r = self.viewer.item.boundingRect()
        W, H = max(1.0, r.width()), max(1.0, r.height())
        if not self._tool_ready(page):
            return
        box = [max(0.0, x / W), max(0.0, y / H), min(1.0, (x + wd) / W), min(1.0, (y + ht) / H)]

        def upd(_p, prep):
            prep["crop"] = [round(v, 4) for v in box]
            prep["auto"] = [k for k in prep.get("auto", []) if k != "crop"]
            return prep
        self.win.prep_pages([page], upd, "Recadrage")
        self._show_image()

    def _precrop_offset(self, page, prep):
        from .. import source_prep as SP
        base = self.win.project.base_gray(page)
        s = float(prep.get("scale", 1.0) or 1.0)
        shape = (int(round(base.shape[0] * s)), int(round(base.shape[1] * s)))
        x0, y0, _x1, _y1 = SP.crop_px(shape, prep.get("crop") or [])
        return x0, y0

    def _line_drawn(self, kind, x0, y0, x1, y1):
        page = self._page()
        if page is None or not self._tool_ready(page):
            return
        from .. import source_prep as SP
        if kind == "deskew":
            da = SP.angle_from_line(x0, y0, x1, y1)

            def upd(_p, prep):
                prep["deskew"] = round(float(prep.get("deskew", 0) or 0) + da, 2)
                prep["auto"] = [k for k in prep.get("auto", []) if k != "deskew"]
                return prep
            self.win.prep_pages([page], upd, "Redressement")
            return
        prep0 = dict(getattr(page, "prep", None) or {})
        ox, oy = self._precrop_offset(page, prep0)
        w_ = int(self.panel.pen.value())

        def upd(_p, prep):
            prep["strokes"] = list(prep.get("strokes", [])) + [
                {"t": "line", "w": w_, "pts": [[round(x0 + ox, 1), round(y0 + oy, 1)],
                                               [round(x1 + ox, 1), round(y1 + oy, 1)]]}]
            return prep
        self.win.prep_pages([page], upd, "Trait")

    def _stroke_drawn(self, pts):
        page = self._page()
        if page is None or not pts or not self._tool_ready(page):
            return
        prep0 = dict(getattr(page, "prep", None) or {})
        ox, oy = self._precrop_offset(page, prep0)
        w_ = int(self.panel.eraser.value())

        def upd(_p, prep):
            prep["strokes"] = list(prep.get("strokes", [])) + [
                {"t": "erase", "w": w_, "pts": [[round(x + ox, 1), round(y + oy, 1)] for x, y in pts]}]
            return prep
        self.win.prep_pages([page], upd, "Gomme")

    def _detect(self):
        """Detection of the score type (staves and names of the first music page), in the
        background: the interface stays usable, "Detection…" is displayed next to the type."""
        def done():
            self._detecting = False
            self.kind_label.setText("")
            self._sync_kind()
            self._update_next()
            self.win.update_modes()
        if self.win.start_kind_detection(done):
            self.kind_label.setText("Détection du type de partition…")
        else:
            done()

    def _sync_kind(self):
        """(Project type: Project information window.)"""
        return

    def reset_kind(self):
        """New document: type to be detected again."""
        self._override = ""

    def chosen_kind(self) -> str:
        pr = self.win.project
        if pr.score.parts:
            return pr.score.kind or ("score" if len(pr.score.parts) > 1 else "part")
        pt = getattr(pr.score, "project_type", "") or ""
        if pt:
            return "score" if pt in ("score", "score_parts") else "part"
        if self._override:
            return self._override
        lay = getattr(self.win, "_detected_layout", None)
        return str(getattr(lay, "kind", "") or "")

    def _update_next(self):
        pr = self.win.project
        self.next_b.setEnabled(bool(pr.pages))

    # -------------------------------------------------- processing
    def adjust(self):
        pages = self.pages()
        if not pages:
            return
        pr = self.win.project
        g = pr.load_page_gray(pages[0])
        op = pr.orig_path(pages[0])
        if op:
            from ..omr.image import load_image
            try:
                g = load_image(op)
            except Exception:  # noqa: BLE001
                pass
        adj = getattr(pages[0], "adjust", None) or {}
        dlg = ContrastDialog(self, g, adj.get("contrast", 1.0), adj.get("brightness", 0), len(pages))
        if dlg.exec() != QDialog.Accepted:
            return
        self.win.adjust_pages(pages, dlg.contrast(), dlg.brightness())


class ContrastDialog(QDialog):
    """Contrast and brightness, with a preview on a reduced excerpt of the page."""

    def __init__(self, parent, gray, contrast=1.0, brightness=0, n_pages=1):
        super().__init__(parent)
        import cv2
        self.setWindowTitle("Contraste et luminosité")
        h, w = gray.shape
        s = min(1.0, 900.0 / max(w, h))
        self.small = cv2.resize(gray, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA) if s < 1 else gray
        lay = QVBoxLayout(self)
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(520, 520)
        lay.addWidget(self.view, 1)
        form = QFormLayout()
        self.c = QSlider(Qt.Horizontal)
        self.c.setRange(50, 300)
        self.c.setValue(int(round(float(contrast) * 100)))
        self.b = QSlider(Qt.Horizontal)
        self.b.setRange(-120, 120)
        self.b.setValue(int(brightness))
        self.cl, self.bl = QLabel(), QLabel()
        rc = QHBoxLayout()
        rc.addWidget(self.c, 1)
        rc.addWidget(self.cl)
        rb = QHBoxLayout()
        rb.addWidget(self.b, 1)
        rb.addWidget(self.bl)
        form.addRow("Contraste", rc)
        form.addRow("Luminosité", rb)
        lay.addLayout(form)
        note = QLabel(f"S'applique à {n_pages} page(s). L'image d'origine est gardée : « Rétablir » la retrouve."
                      " Les pages déjà lues sont à relire pour en tenir compte.")
        note.setWordWrap(True)
        note.setStyleSheet("color:gray;")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Reset)
        bb.button(QDialogButtonBox.Reset).setText("Rétablir l'original")
        bb.button(QDialogButtonBox.Reset).clicked.connect(lambda: (self.c.setValue(100), self.b.setValue(0)))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.c.valueChanged.connect(self._update)
        self.b.valueChanged.connect(self._update)
        self.resize(640, 760)
        self._update()

    def contrast(self) -> float:
        return self.c.value() / 100.0

    def brightness(self) -> int:
        return self.b.value()

    def _update(self):
        from ..project import adjust_gray
        from .page_viewer import gray_to_qimage
        self.cl.setText(f"{self.contrast():.2f}")
        self.bl.setText(f"{self.brightness():+d}")
        img = gray_to_qimage(adjust_gray(self.small, self.contrast(), self.brightness()))
        pm = QPixmap.fromImage(img)
        self.view.setPixmap(pm.scaled(self.view.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._update()


# ------------------------------------------------------------------- Structure
class StructurePane(QWidget):
    """Hosts the staves and instruments window (embedded, frameless)."""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar, bl = mode_bar_frame("recbar")
        win._mode_common(bl)
        self.checks = CheckNav(lambda: win._checks_structure(), empty="Rien à vérifier")
        bl.addWidget(self.checks)
        # reading of the page; the arrow: the groups Reading and Checking of the Recognition menu
        m = QMenu(self)
        win.reading.fill(m)
        self.read_b = _tool_button("Lire", None, "", m)
        self.read_b.setPopupMode(QToolButton.MenuButtonPopup)
        self.read_b.setAccessibleName("Lecture et vérification des pages")
        self.read_b.clicked.connect(lambda: win.reading.bar_clicked(self.read_b))
        bl.addWidget(self.read_b)
        # previous / next system and adding a staff: those of the displayed window (full-score instruments),
        # grouped in the mode bar
        self.proxies = {}
        for key, txt, tip in (("prev_sys", "◀ Système", "Système précédent"),
                              ("next_sys", "Système ▶", "Système suivant"),
                              ("add_staff", "Ajouter une portée", "")):
            # (◀ ▶ of the bar: from system to system; these two buttons stay hidden)
            b = _tool_button(txt, "plus" if key == "add_staff" else None, tip)
            b.clicked.connect(lambda _=False, k=key: self._proxy_click(k))
            b.hide()
            bl.addWidget(b)
            self.proxies[key] = b
        self.proxies["add_staff"].setCheckable(True)
        c_ = _colors()
        self.proxies["add_staff"].setStyleSheet(self.proxies["add_staff"].styleSheet() +
                                                f"QToolButton:checked{{background:{_accent()};color:#ffffff;}}")
        self.sys_lbl = QLabel("")
        self.sys_lbl.setStyleSheet(f"color:{c_['text']};font-size:13px;padding-left:6px;")
        self.sys_lbl.hide()   # (system: in the page number of the bar)
        bl.addWidget(self.sys_lbl)
        self.next_b = next_button("3. Corrections ▸", "Étape suivante (Ctrl+Entrée) : corriger la partition lue")
        self.next_b.clicked.connect(lambda: win.set_mode("edition"))
        bl.addWidget(self.next_b)
        bl.addStretch(1)   # buttons grouped on the left (otherwise they spread over the whole width)
        self.next_b.hide()   # next step: the mode tab (single row)
        self.bar = bar
        lay.addWidget(bar)
        self.notice = Notice()
        lay.addWidget(self.notice)
        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        from ..theme import colors as _cols, status as _st
        w_, c_ = _st("warn"), _cols()
        self.banner.setStyleSheet(f"background:{w_['bg']};color:{w_['fg']};padding:6px 12px;"
                                  f"border-bottom:1px solid {w_['border']};")
        self.banner.hide()
        lay.addWidget(self.banner)
        self.overview = None
        self.names = None
        self.host = QVBoxLayout()
        self.host.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self.host, 1)
        from PySide6.QtCore import QTimer
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(300)
        self._sync_timer.timeout.connect(lambda: self.isVisible() and self._sync())
        self._sync_timer.start()
        self.empty = QLabel("")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        self.host.addWidget(self.empty)
        self.dialog = None

    def clear(self):
        if self.overview is not None:
            ov, self.overview = self.overview, None
            ov.hide()
            ov.setParent(None)
            ov.deleteLater()
        if self.names is not None:
            self.names.hide()
            self.names.setParent(None)
            self.names.deleteLater()
            self.names = None
            self.view_tabs = None
        for b in self.proxies.values():
            b.hide()
        self._bound = {}
        self._pos = None
        self.sys_lbl.setText("")
        if self.dialog is not None:
            d, self.dialog = self.dialog, None
            try:
                d.finished.disconnect()
            except (RuntimeError, TypeError, AttributeError):
                pass
            d.hide()
            d.setParent(None)
            d.deleteLater()
        self.empty.hide()

    def set_message(self, text: str):
        self.clear()
        self.banner.hide()
        self.empty.setText(text)
        self.empty.show()

    def set_dialog(self, dlg, banner: str = ""):
        self.clear()
        # navigation buttons of the window: taken into the mode bar; bottom buttons (Close…) removed
        self._bound = {}
        for key, b in self.proxies.items():
            t = getattr(dlg, key, None)
            if key == "add_staff":
                # undetected staff: button of the mode bar (the window's one is hidden)
                b.setVisible(t is not None)
                if t is not None:
                    self._bound[key] = t
                    t.hide()
                    b.setText("Portée")
                    b.setToolTip(t.toolTip())
                    vw = getattr(dlg, "viewer", None)
                    if hasattr(vw, "add_side_widget"):
                        # Page view: vertical toolbar to the left of the page (as in Source mode)
                        from .source_tools import STAFF_ADD_ICON, side_strip, strip_button
                        fr, sl = side_strip()
                        sb_ = strip_button(STAFF_ADD_ICON, "Ajouter une portée non détectée : tracer sa hauteur "
                                           "sur la page. L'outil reste actif pour en tracer plusieurs : "
                                           "cliquer à nouveau sur le bouton ou Échap pour terminer.",
                                           checkable=True)
                        sb_.setChecked(t.isChecked())
                        sb_.toggled.connect(lambda on, t=t: t.isChecked() != on and t.setChecked(on))
                        t.toggled.connect(lambda on, s=sb_: s.isChecked() != on and s.setChecked(on))
                        sl.addWidget(sb_)
                        # systems of the page corrected on the page itself: a system chosen, then its staves
                        # (page_systems: no window)
                        from .page_systems import ICONS as _SI, TIPS as _ST, PageSystemsLayer
                        sep_ = QFrame()
                        sep_.setFrameShape(QFrame.HLine)
                        sep_.setStyleSheet(f"color:{_colors()['border']};")
                        sl.addSpacing(4)
                        sl.addWidget(sep_)
                        sl.addSpacing(4)
                        from .page_systems import tool_icon as _ti
                        layer_ = PageSystemsLayer(self.win, dlg, vw)
                        for key_ in ("draw_system", "assign", "ignore", "delete", "reread"):
                            if key_ == "reread":
                                sl.addSpacing(10)
                            draw_ = key_ == "draw_system"
                            b_ = strip_button(_SI[key_], _ST[key_], checkable=draw_)
                            if draw_:
                                # (checked: white icon on the main colour; greyed when disabled)
                                b_.toggled.connect(lambda on, b=b_, l_=layer_: (
                                    b.setIcon(_ti(_SI["draw_system"], "#ffffff" if on else "")),
                                    l_.drawing != on and l_.set_drawing(on)))
                            else:
                                b_.clicked.connect(lambda _=False, k=key_, l_=layer_: l_.action(k))
                            b_.setIcon(_ti(_SI[key_]))
                            b_.setEnabled(False)   # greyed until a staff or a system is chosen
                            sl.addWidget(b_)
                            layer_.buttons[key_] = b_
                        dlg.systems_layer = layer_
                        layer_.set_editing(True, quiet=True)   # systems always shown in the Page tab
                        sl.addStretch(1)
                        vw.add_side_widget(fr)
                        dlg.side = fr
                        b.setVisible(False)
                        if hasattr(dlg, "tools_ready"):
                            dlg.tools_ready()
                continue
            usable = t is not None and not t.isHidden()
            b.setVisible(False)
            if usable:
                self._bound[key] = t
                t.hide()
        pos = getattr(dlg, "pos_lbl", None)
        self._pos = pos if pos is not None and not pos.isHidden() else None
        if self._pos is not None:
            self._pos.hide()
        from PySide6.QtWidgets import QPushButton
        for b in dlg.findChildren(QPushButton):
            from ..i18n import is_text
            if is_text(b.text(), "Fermer", "Annuler", "Valider et lire"):
                b.hide()
        dlg.setParent(self, Qt.Widget)
        dlg.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.host.addWidget(dlg, 1)
        self.dialog = dlg
        dlg.show()
        self._add_overview(dlg)
        # warning of the mode shown in full (the useful sentence, not only its title)
        self.banner.setText(banner)
        self.banner.setToolTip("")
        self.banner.setVisible(bool(banner))
        self._sync()
        self.win.page_states_later()   # (state of the page on top of the instruments)

    # ------------------------------------------------ overview (read full score)
    def _add_overview(self, dlg):
        """Overview: second tab of the left part of the instruments window (instead of the page); the
        instruments panel stays on the right, connected to the column of the chosen system.
        "Page | Overview" tabs at the bottom, level with the zoom."""
        from .system_instruments import ScoreInstrumentsDialog, SystemInstrumentsDialog
        if not isinstance(dlg, SystemInstrumentsDialog) \
                or not hasattr(dlg.viewer, "add_bar_widget"):
            return
        from .overview import OverviewPanel
        left = dlg.viewer.parentWidget()
        ll = left.layout() if left is not None else None
        if ll is None:
            return
        if isinstance(dlg, ScoreInstrumentsDialog):
            # before reading: staves detected page by page, to check the structure
            from .overview import PreReadOverview
            ov = PreReadOverview(self.win, dlg, self._open_page_from_overview)
            ov.hide()
            ll.insertWidget(ll.indexOf(dlg.viewer) + 1, ov, 1)
            self._add_view_tabs(ll, ov)
            self.view_tabs.setTabToolTip(self._tab_of("all"), "Portées détectées sur chaque système de chaque page : contrôler "
                                            "la structure avant de lancer la lecture")
            self.overview = ov
            dlg.overview = ov
            dlg.on_update = lambda: ov.isVisible() and ov._later()   # panel settings: matrix up to date
            return
        ov = OverviewPanel(self.win, self._select_from_overview)
        ov.grid.clicked.disconnect()
        ov.grid.clicked.connect(self._overview_click)
        # corrections are made in the right panel (applied as in Page view)
        for w_ in (ov.pend, ov.apply_b, ov.cancel_b):
            w_.hide()
        ov._edits_changed = lambda: None
        ov.grid.tip_suffix = ("\nClic : présent / absent · clic droit : portées, vérifié, copier ce système · "
                              "clic sur l'en-tête : afficher le système (onglet Page)")
        ov.grid.mark_key.disconnect()
        ov.grid.mark_key.connect(self._overview_mark)
        from .overview import ORANGE
        if getattr(ov, "leg", None) is not None:
            from ..i18n import tr as _t   # (rich text in pieces: each one translated)
            show_ = _t("clic sur l'en-tête (page, système) : l'afficher")
            ov.leg.setText(f"<span style='color:#3b82f6'>■</span> {_t('portée sur ce système')} &nbsp; "
                           f"<span style='color:gray'>▢</span> {_t('absent')} &nbsp; ■2 {_t('deux portées')} "
                           f"&nbsp; ▌{_t('changement de ton')} "
                           f"&nbsp; <span style='color:{ORANGE}'>▣</span> {_t('à vérifier')} &nbsp;·&nbsp; "
                           f"{_t('clic : présent / absent')} &nbsp;·&nbsp; "
                           f"{_t('clic droit : portées, copier le système')} &nbsp;·&nbsp; "
                           f"{_t('Ctrl+clic sur deux cases, puis clic droit : grouper')} &nbsp;·&nbsp; "
                           f"{show_}")
        dlg.on_update = self._overview_pending
        ov.grid.context.disconnect()
        ov.grid.context.connect(self._overview_menu)
        ov.grid.header_clicked.connect(self._open_from_overview)
        ov.grid.row_edit.connect(self._row_edit)
        ov.grid.row_menu.connect(self._row_menu)
        ov.grid.row_moved.connect(self._row_moved)
        ov.grid.add_row.connect(self._row_added)
        ov.hide()
        ll.insertWidget(ll.indexOf(dlg.viewer) + 1, ov, 1)
        self._add_view_tabs(ll, ov)
        self.overview = ov
        dlg.overview = ov
        # after each application or system change: the overview follows
        orig_load = dlg._load

        def follow():
            if self.overview is not None and self.overview.isVisible():
                self.overview.refresh()
                self._mark_column()

        def load_and_follow(orig=orig_load):
            orig()
            follow()
        dlg._load = load_and_follow
        dlg.on_applied = follow

    def _add_view_tabs(self, ll, ov):
        """"Page | Names | Overview" tabs, at the bottom of the area (attached to the content above)."""
        from PySide6.QtWidgets import QTabBar
        c_ = _colors()
        from .names_panel import NAMES_TAB, NamesPanel
        tabs = QTabBar()
        tabs.setShape(QTabBar.RoundedSouth)
        tabs.setDrawBase(False)
        tabs.setExpanding(False)
        tabs.setFocusPolicy(Qt.NoFocus)
        tabs.setUsesScrollButtons(False)
        for key, text, tip in (("page", "Page", "Système par système, avec la page"),
                               ("names", NAMES_TAB, "Noms des instruments imprimés devant les portées : ceux à vérifier"),
                               ("all", "Vue d'ensemble", "Tous les instruments sur tous les systèmes")):
            k = tabs.addTab(text)
            tabs.setTabData(k, key)
            tabs.setTabToolTip(k, tip)
        tabs.setStyleSheet(
            f"QTabBar::tab{{background:{c_['alt']};color:{c_['dim']};border:1px solid {c_['border']};"
            "border-top:none;border-bottom-left-radius:6px;border-bottom-right-radius:6px;"
            "padding:6px 20px;margin-right:2px;font-size:13px;font-weight:600;min-width:110px;}"
            f"QTabBar::tab:selected{{background:{c_['base']};color:{c_['text']};"
            f"border-bottom:3px solid {_accent()};}}"
            f"QTabBar::tab:hover:!selected{{color:{c_['text']};}}")
        tabs.currentChanged.connect(lambda i: self.show_view(tabs.tabData(i)))
        self.names = NamesPanel(self.win)
        self.names.hide()
        ll.insertWidget(ll.indexOf(ov) + 1, self.names, 1)
        ll.insertWidget(ll.indexOf(self.names) + 1, tabs, 0, Qt.AlignLeft)
        self.view_tabs = tabs
        self.names_changed()

    def names_changed(self):
        """Names of the instruments answered, or of more pages known: badge of the tab, and the tab if it is shown."""
        t = getattr(self, "view_tabs", None)
        if t is None or self.names is None:
            return
        from .names import unanswered
        from .names_panel import NAMES_TAB
        try:
            n = len(unanswered(self.win))
            k = self._tab_of("names")
            text = tr(NAMES_TAB) + (f"  ({n})" if n else "")
            if t.tabText(k) != text:
                t.setTabText(k, text)
            if self.names.isVisible():
                self.names.refresh()
        except RuntimeError:   # panel closed in the meantime
            pass

    def _tab_of(self, key: str) -> int:
        t = self.view_tabs
        return next(k for k in range(t.count()) if t.tabData(k) == key)

    def _set_tab(self, key: str):
        t = getattr(self, "view_tabs", None)
        if t is None:
            return
        i = self._tab_of(key)
        if t.currentIndex() != i:
            t.blockSignals(True)
            t.setCurrentIndex(i)
            t.blockSignals(False)

    def shown_view(self) -> str:
        """View shown in the left part (see show_view)."""
        for key, w in (("all", self.overview), ("names", self.names)):
            if w is not None and w.isVisible():
                return key
        return "page"

    def show_view(self, key: str):
        """"page" (the page of the system), "names" (names of the instruments to check) or "all" (overview), in the
        left part."""
        ov, d = self.overview, self.dialog
        if ov is None or d is None:
            return
        cur = self.shown_view()
        from .overview import PreReadOverview
        pre = isinstance(ov, PreReadOverview)
        if key != cur:
            # changes waiting: applied (or their ticks kept if the number of staves does not match)
            if pre and cur == "all":
                ov.leave()
            elif pre:
                d.leave()
            else:
                d.flush()
            if pre and key == "all":
                ov.take_kept()
        self._set_tab(key)
        if self.names is not None:
            self.names.setVisible(key == "names")
        d.map.show_links = key != "all"
        # overview: all instruments in the panel, without checkboxes (presence: matrix)
        d.map.show_all = key == "all"
        for _o, c_ in d.rows:
            c_.cb.setVisible(key != "all" and not c_.grouped())
        # (the instruments are managed in the list of the overview: no panel beside it)
        d._right.setVisible(key == "page")
        if pre and key == "all" and hasattr(d, "_restore_model"):
            d._restore_model()   # panel: settings of the model page
        if pre:
            # before reading: instruments panel always there in the overview; Page view: only on the model
            # page
            d.links.setVisible(key == "page")
        else:
            d.links.setVisible(key != "names")
        d.viewer.wait_shown = key == "all" and not pre   # (its image is loaded when the page is shown again)
        if key == "all":
            d.viewer.hide()
            ov.show()
            ov.refresh()
            if pre:
                ov.detect_all()   # detection of all pages, displayed progressively
            else:
                self._mark_column(scroll=True)
        elif key == "names":
            ov.hide()
            d.viewer.hide()
            self.names.refresh()
        else:
            ov.hide()
            d.viewer.show()
            if pre and (getattr(d, "_preview", d._page) != d._page or getattr(d, "_pv_page", None) is not None):
                if getattr(d, "_psys_next", None) is None:
                    d._psys_next = getattr(d, "_cur_sys", None)
                d.preview_page(self.win, d._preview)   # preview of the displayed system
            else:
                QTimer.singleShot(0, d._frame)
        d.map.off = 0.0
        d.map.relayout()
        d.links.update()

    def _mark_column(self, scroll: bool = False):
        ov, d = self.overview, self.dialog
        if ov is None or d is None:
            return
        ov.grid.sel_col = d.k
        ov.grid.sel = None
        ov.grid.update()
        if scroll and ov.grid.data.get("systems"):
            r = ov.grid.cell_rect(0, min(d.k, len(ov.grid.data["systems"]) - 1))
            ov.area.ensureVisible(r.center().x(), r.center().y(), 120, 40)

    def _open_page_from_overview(self, rk: int, sys_: int = 0):
        """Before reading: click on a system of the overview → Page tab on it."""
        pages = list(self.win.project.pages)
        d = self.dialog
        if d is None or not (0 <= rk < len(pages)):
            return
        d._preview = rk
        d._psys_next = sys_
        self.show_view("page")   # (preview of page rk, system sys_)
        if self.win.current_page is not pages[rk]:
            d._psys_next = sys_
            self.win.show_page(pages[rk])

    def _overview_click(self, row: int, k: int):
        d = self.dialog
        if d is None:
            return
        if k != d.k:
            self._select_from_overview(k)   # (changes of the displayed system applied)
            if k != d.k:
                return
        # one click = one action: the left click always changes the presence (orange cell included);
        # "checked": right-click ▸ Mark as checked, or V
        g = self.overview.grid
        if g.group_at(row, k) is not None:
            return   # instruments grouped on one staff: only shown (ungrouped by right-click)
        objs = g.data.get("objs") or []
        card = next((c for o, c in d.rows if 0 <= row < len(objs) and o is objs[row]), None)
        if card is not None:
            card.set_count(0 if card.count() else 1)
            d._changed()

    # instruments of the score, from the names of the overview
    def _row_card(self, row: int):
        objs = self.overview.grid.data.get("objs") or []
        return next((c for o, c in self.dialog.rows if 0 <= row < len(objs) and o is objs[row]), None)

    def _rows_done(self):
        """List of the instruments changed: instruments panel and overview shown again."""
        self.dialog._load()   # (the overview follows)
        self._mark_column()

    def _row_edit(self, row: int):
        card = self._row_card(row)
        if card is not None:
            self.dialog._edit(card)
            self._rows_done()

    def _row_remove(self, row: int):
        card = self._row_card(row)
        if card is not None:
            self.dialog._delete(card)
            self._mark_column()

    def _row_added(self):
        d = self.dialog
        d.leave()
        d._load()
        n = len(d.rows)
        d._new_instrument(n)
        if len(d.rows) > n:
            d.flush()
            d._take_made()
            self._rows_done()

    def _row_moved(self, row: int, to: int):
        objs = self.overview.grid.data.get("objs") or []
        if not 0 <= row < len(objs):
            return
        part, before = objs[row], objs[to] if to < len(objs) else None
        self.dialog.leave()
        if self.win.move_instrument(part, before):
            self._rows_done()

    def _row_menu(self, row: int, gpos):
        from ..instrument_merge import pages_of
        from .merge_dialog import row_menu
        g = self.overview.grid
        objs = g.data.get("objs") or []
        row_menu(self, gpos, row, [(o.instrument, o.name, g.label(r)) for r, o in enumerate(objs)],
                 lambda r: pages_of(self.win.editor, objs[r]), self._row_edit, self._row_merge, self._row_remove)

    def _row_merge(self, row: int, other: int):
        from ..instrument_merge import pages_of
        from .merge_dialog import MergeDialog
        d, g, win = self.dialog, self.overview.grid, self.win
        a, b = sorted((row, other))
        two = [g.data["objs"][r] for r in (a, b)]
        box = MergeDialog(self, [(g.label(r), g.data["rows"][r][1], pages_of(win.editor, o))
                                 for r, o in zip((a, b), two)], len(win.project.pages))
        if not box.exec():
            return
        d.leave()
        if win.merge_instruments(two[box.kept()], two[1 - box.kept()]):
            self._rows_done()

    def _overview_mark(self, row: int, k: int):
        """Orange cell of the overview marked checked (right-click ▸ Mark as checked, or V)."""
        d, ov = self.dialog, self.overview
        if d is None or ov is None:
            return
        g = ov.grid
        if not g.is_doubt(row, k) or (k == d.k and getattr(d, "dirty", False)):
            return
        from .overview import mark_cell_checked
        if mark_cell_checked(self.win, g.data, row, k):
            g.update()
            self.win._update_title()
            self.win.refresh_pages()
            ov.refresh()
            self._mark_column()
            self.win._refresh_checks()

    def _overview_pending(self):
        """Not yet applied settings of the displayed system: shown in its column."""
        ov, d = self.overview, self.dialog
        if ov is None or d is None:
            return
        g = ov.grid
        objs = g.data.get("objs") or []
        g.edits = {}
        if getattr(d, "dirty", False) and objs:
            e = {}
            for o, c in d.rows:
                if o is not None and o in objs:
                    e[objs.index(o)] = c.count()
            g.edits = {d.k: e}
        g.update()

    def _select_from_overview(self, k: int):
        """Click on a column of the overview: this system in the right panel."""
        d = self.dialog
        if d is None or not hasattr(d, "_go"):
            return
        if k != d.k:
            d._go(k)
        self._mark_column()
        d.links.update()

    def _open_from_overview(self, k: int):
        d = self.dialog
        self.show_view("page")
        if d is not None and hasattr(d, "_go"):
            d._go(k)

    def _overview_menu(self, row, k, gpos):
        """Right-click in the overview: staves of the instrument (right panel) and copy of the system
        to similar systems ("Apply to")."""
        d, ov = self.dialog, self.overview
        if d is None or ov is None:
            return
        self._select_from_overview(k)
        if d.k != k:
            return
        g = ov.grid
        m = QMenu(self)
        pg, no = g.data["systems"][k]
        objs = g.data.get("objs") or []
        card = None
        if row >= 0 and row < len(objs):
            card = next((c for o, c in d.rows if o is objs[row]), None)
            grp = g.group_at(row, k)
            m.addSection((" / ".join(g.label(r) for r in sorted([grp[0], *grp[1]])) if grp is not None
                          else g.label(row)) + f" — page {pg + 1}, système {no + 1}")
            picked = [next(c for o, c in d.rows if o is objs[r]) for r in g.picked(row, k)]
            if picked:
                self._group_actions(m, picked)
            if card is not None and card.grouped():
                d._group_menu(m, card)
            elif card is not None and not picked:
                cur = card.count()
                for n, lab in ((0, "Absent"), (1, "1 portée"), (2, "2 portées"), (3, "3 portées"), (4, "4 portées")):
                    a = m.addAction(lab, lambda n=n, c=card: (c.set_count(n), d._changed()))
                    a.setCheckable(True)
                    a.setChecked(n == cur)
                m.addSeparator()
            if g.is_doubt(row, k):
                a = m.addAction("Marquer comme vérifié\tV", lambda: self._overview_mark(row, k))
                a.setEnabled(not getattr(d, "dirty", False))
                a.setToolTip("" if a.isEnabled() else "Appliquez d'abord les modifications de ce système.")
                m.setDefaultAction(a)
                m.addSeparator()
        else:
            m.addSection(f"Page {pg + 1}, système {no + 1}")
        for key, txt in (("page", "Copier ce système sur les systèmes semblables de la page"),
                         ("after", "Copier ce système sur les systèmes semblables suivants"),
                         ("all", "Copier ce système sur toute la partition (systèmes semblables)")):
            n = d.same.get(key, 0)
            a = m.addAction(f"{txt} ({n})", lambda key=key: d.copy_to(key))
            a.setEnabled(bool(n) and d.counts_ok() and not d.added and not d.removed)
        m.addSeparator()
        m.addAction("Ouvrir ce système (onglet Page)", lambda: self._open_from_overview(k))
        m.exec(gpos)

    def _group_actions(self, m, cards):
        """Cells selected together in a column: put on one staff, that of the first one that has a staff."""
        d = self.dialog
        host = next(c for c in cards if c.count())
        others = [c for c in cards if c is not host]

        def group():
            self.overview.grid.multi = (-1, ())
            for c in others:
                d.group_cards(c, host)
            return d.flush()
        m.addAction("Grouper sur une seule portée", group)
        if host.obj is not None and all(c.obj is not None and not c.count() for c in others) and not d.dirty:
            objs = [c.obj for c in others]
            alike = d.alike_fn(d.k, host.obj, objs)

            def everywhere():
                self.overview.grid.multi = (-1, ())
                d.group_fn([d.cur_range(d.k), *alike], host.obj, objs)
                d._load()
            if alike:
                m.addAction(f"Grouper partout où la portée s'appelle « {d.staff_name(d.k, host.obj)} » "
                            f"({len(alike) + 1})", everywhere)
        m.addSeparator()

    def _proxy_click(self, key):
        t = getattr(self, "_bound", {}).get(key)
        if t is None:
            return
        if key == "add_staff":
            t.setChecked(self.proxies[key].isChecked())
        else:
            t.click()
        self._sync()

    def _sync(self):
        """State of the buttons taken from the window."""
        for key, t in getattr(self, "_bound", {}).items():
            try:
                b = self.proxies[key]
                b.setEnabled(t.isEnabled())
                if key == "add_staff" and b.isChecked() != t.isChecked():
                    b.setChecked(t.isChecked())
            except RuntimeError:   # window destroyed
                pass
        pos = getattr(self, "_pos", None)
        try:
            t_ = pos.text() if pos is not None and self.dialog is not None else ""
        except RuntimeError:
            t_ = ""
        if t_ != getattr(self, "_pos_seen", None):
            self._pos_seen = t_
            self.win._update_page_nav()   # "Page 3 · System 2 / 22" in the bar

# ---------------------------------------------------------------------- Export
class ExportPane(QWidget):
    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        c = _colors()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar, bl = mode_bar_frame("exportbar")
        win._mode_common(bl)
        self.checks = CheckNav(win._checks_export, empty="Prêt à exporter")
        bl.addWidget(self.checks)
        sv = _tool_button("Enregistrer le projet", "save", "Enregistrer le projet PartiScan (Ctrl+S)")
        sv.clicked.connect(win.save_act.trigger)
        bl.addWidget(sv)
        bl.addStretch(1)
        self.next_b = _tool_button("Exporter en MusicXML", "xml", "Enregistrer un fichier .musicxml ou .mxl "
                                   "(Ctrl+E)", primary=True)
        self.next_b.clicked.connect(win.export_musicxml)
        bl.addWidget(self.next_b)
        self.next_b.hide()   # ("Export" button under the chosen destination)
        self.bar = bar
        outer.addWidget(bar)
        self.excluded: set = set()   # unticked parts (not exported)
        box = QWidget()
        box.setMaximumWidth(1250)
        cols = QHBoxLayout(box)
        cols.setContentsMargins(32, 24, 32, 24)
        cols.setSpacing(24)
        left = QWidget()
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        cols.addWidget(left, 3)
        title = QLabel("Exporter la partition")
        title.setStyleSheet("font-size:20px;font-weight:700;")
        lay.addWidget(title)
        self.summary = QLabel("")
        self.summary.setTextFormat(Qt.RichText)
        self.summary.linkActivated.connect(lambda _l: win.set_mode("edition"))
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet(f"color:{c['dim']};font-size:13px;")
        lay.addWidget(self.summary)
        # destinations
        g1 = QGroupBox("Destination")
        grid = QGridLayout(g1)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        items = [
            ("Fichier MusicXML…", "xml", win.export_musicxml, "Enregistrer un fichier .musicxml ou .mxl (Ctrl+E)"),
            ("Vers Dorico", "export", lambda: win.export_to("dorico"), "Ouvrir directement dans Dorico"),
            ("Vers MuseScore", "export", lambda: win.export_to("musescore"), "Ouvrir directement dans MuseScore"),
            ("Vers Sibelius", "export", lambda: win.export_to("sibelius"), "Ouvrir directement dans Sibelius"),
            ("Copier pour MuseScore", "clipboard", win.copy_for_musescore,
             "Partition au presse-papiers, à coller dans MuseScore (Ctrl+V sur la 1re mesure)"),
            ("Fichier MIDI…", "save", win.export_midi, "Enregistrer un fichier MIDI"),
        ]
        self.dest_buttons = []
        # lighter interface: a destination choice and an "Export" button
        g1.setTitle("")
        self.dest = QComboBox()
        for lbl, ic, fn, tip in items:
            self.dest.addItem(lbl.rstrip("…"), fn)
            self.dest.setItemData(self.dest.count() - 1, tip, Qt.ToolTipRole)
        k0 = self.dest.findText(str(win.settings.value("export_dest", "") or ""))
        self.dest.setCurrentIndex(max(0, k0))
        self.dest.currentIndexChanged.connect(lambda _i: win.settings.setValue("export_dest",
                                                                               self.dest.currentText()))
        self.dest.setMinimumHeight(40)
        self.dest.setStyleSheet("font-size:15px;")
        lab_ = QLabel("Destination :")
        lab_.setStyleSheet("font-size:15px;font-weight:600;")
        grid.addWidget(lab_, 0, 0)
        grid.addWidget(self.dest, 0, 1)
        go = _tool_button("Exporter", "export", "Exporter vers la destination choisie", primary=True)
        go.setMinimumHeight(40)
        go.setMinimumWidth(160)
        go.clicked.connect(lambda: self.dest.currentData()())
        grid.addWidget(go, 0, 2)
        grid.setColumnStretch(1, 1)
        self.dest_buttons.append(go)
        lay.addWidget(g1)
        # options
        g2 = QGroupBox("Options du fichier exporté (toutes les destinations)")
        ol = QVBoxLayout(g2)
        s = win.settings

        def flag(key, default="true"):
            return str(s.value(key, default)).lower() in ("true", "1")
        self.split_multi = QCheckBox("Séparer les portées à plusieurs instruments (« Cor 1.2 » → Cor 1 et Cor 2)")
        self.split_multi.setToolTip("Conducteur : chaque portée qui réunit plusieurs pupitres numérotés devient une "
                                    "portée par instrument dans le fichier exporté (voix 1 → 1er instrument, voix 2 "
                                    "→ 2e ; accords répartis de haut en bas ; unissons sur les deux). La partition "
                                    "du projet n'est pas modifiée.")
        self.split_multi.setChecked(flag("export_split_multi", "false"))
        self.split_multi.toggled.connect(lambda on: s.setValue("export_split_multi", on))
        ol.addWidget(self.split_multi)
        self.opts = {}
        for key, lbl, tip in (
                ("export_pad", "Compléter les mesures incomplètes par des silences", ""),
                ("export_trim", "Couper ce qui dépasse la fin de la mesure", ""),
                ("export_staves", "Piano, harpe, orgue : un seul instrument à plusieurs portées", ""),
                ("export_hide", "Conducteur : masquer les portées absentes d'un système de l'original", "")):
            cb = QCheckBox(lbl)
            cb.setChecked(flag(key))
            cb.toggled.connect(lambda _on, k=key: self._opt_changed())
            ol.addWidget(cb)
            self.opts[key] = cb
        note = QLabel("Ces options ne touchent que le fichier écrit, pas la partition du projet.")
        note.setStyleSheet(f"color:{c['dim']};")
        ol.addWidget(note)
        files_box = self._files_box(c)
        # file options and sections: "Advanced options", closed (number of active options)
        self.adv_b = QToolButton()
        self.adv_b.setCheckable(True)
        self.adv_b.setStyleSheet("QToolButton{border:0;font-size:15px;font-weight:600;text-align:left;"
                                 "padding:4px 0;}")
        adv = QWidget()
        al_ = QVBoxLayout(adv)
        al_.setContentsMargins(0, 0, 0, 0)
        al_.setSpacing(12)
        al_.addWidget(g2)
        al_.addWidget(files_box)
        adv.setVisible(False)
        self.adv_b.toggled.connect(adv.setVisible)
        self.adv_b.toggled.connect(lambda _on: self._adv_title())
        lay.addWidget(self.adv_b)
        lay.addWidget(adv)
        for cb_ in list(self.opts.values()) + [self.split_multi, self.per_part]:
            cb_.toggled.connect(lambda _on: self._adv_title())
        self._adv_title()
        lay.addStretch(1)
        # exported parts
        from PySide6.QtWidgets import QListWidget
        g3 = QGroupBox("Parties exportées")
        pl = QVBoxLayout(g3)
        self.parts_list = QListWidget()
        self.parts_list.setToolTip("Décochez les parties à laisser hors du fichier (la partition du projet n'est "
                                   "pas modifiée)")
        self.parts_list.itemChanged.connect(self._part_toggled)
        self.chips_box = None
        # parts as tickable chips (no more large list)
        from .issues_panel import FlowLayout
        self.chips_box = QWidget()
        self.chips_lay = FlowLayout(self.chips_box, 6)
        self.chips_box.setToolTip(self.parts_list.toolTip())
        pl.addWidget(self.chips_box)
        self.parts_list.hide()
        pl.addWidget(self.parts_list, 1)
        prow = QHBoxLayout()
        for txt, on in (("Toutes", True), ("Aucune", False)):
            b = _tool_button(txt, None, "")
            b.clicked.connect(lambda _=False, on=on: self._check_all(on))
            prow.addWidget(b)
        prow.addStretch(1)
        self.parts_count = QLabel("")
        self.parts_count.setStyleSheet(f"color:{c['dim']};")
        prow.addWidget(self.parts_count)
        pl.addLayout(prow)
        # parts under the destination (no more half-empty right column)
        lay.insertWidget(lay.indexOf(g1) + 1, g3)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(box, 10)
        row.addStretch(1)
        outer.addLayout(row, 1)

    # ------------------------------------------------ files: instruments, sections, check
    def _files_box(self, c):
        from PySide6.QtWidgets import (QAbstractItemView, QHeaderView, QRadioButton, QTableWidget)
        s = self.win.settings

        def flag(key, default):
            return str(s.value(key, default)).lower() in ("true", "1")
        g = QGroupBox("Fichiers MusicXML")
        gl = QVBoxLayout(g)
        self.per_part = QCheckBox("Un fichier par instrument (« Titre - Flûte.musicxml »…)")
        self.per_part.setToolTip("Chaque partie cochée dans « Parties exportées » dans son propre fichier "
                                 "(piano, harpe : leurs portées restent ensemble)")
        self.per_part.setChecked(flag("export_per_part", "false"))
        self.per_part.toggled.connect(lambda on: s.setValue("export_per_part", on))
        gl.addWidget(self.per_part)
        t = QLabel("Sections (mouvements) : de la mesure… à la mesure…, avec un titre")
        gl.addWidget(t)
        self.sec_table = QTableWidget(0, 3)
        self.sec_table.setHorizontalHeaderLabels(["Titre", "De la mesure", "À la mesure"])
        self.sec_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.sec_table.verticalHeader().setVisible(False)
        self.sec_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.sec_table.setMaximumHeight(150)
        self.sec_table.itemChanged.connect(self._sections_edited)
        gl.addWidget(self.sec_table)
        row = QHBoxLayout()
        add = _tool_button("Ajouter une section", "plus", "Nouvelle section après la dernière")
        add.clicked.connect(self._add_section)
        rm = _tool_button("Supprimer", None, "Supprimer la section sélectionnée")
        rm.clicked.connect(self._remove_section)
        row.addWidget(add)
        row.addWidget(rm)
        row.addStretch(1)
        gl.addLayout(row)
        self._sec_buttons = (add, rm)
        self.sec_files = QRadioButton("Un fichier par section (Dorico : Importer ▸ Flows, un flow par fichier)")
        self.sec_single = QRadioButton("Un seul fichier : titres des sections en repères, double barre avant")
        (self.sec_single if str(s.value("export_sections", "files")) == "single" else self.sec_files).setChecked(True)
        self.sec_files.toggled.connect(lambda on: s.setValue("export_sections", "files" if on else "single"))
        gl.addWidget(self.sec_files)
        gl.addWidget(self.sec_single)
        return g

    def _measure_labels(self):
        sc = self.win.project.score
        return [m.number for m in sc.parts[0].measures] if sc.parts else []

    def _sections_locked(self) -> bool:
        """Changes of movement placed in the score: the movements follow it (not editable here)."""
        from .. import movements
        return movements.locked(self.win.project.score)

    def _fill_sections(self):
        from PySide6.QtWidgets import QAbstractItemView, QTableWidgetItem
        from .. import movements
        sc = self.win.project.score
        if movements.sync(sc):
            self.win.project.modified = True
        locked = movements.locked(sc)
        self.sec_table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.sec_table.setToolTip("Mouvements définis dans la partition (Notation ▸ Barres et reprises ▸ Changement de "
                                  "mouvement) : double-clic pour modifier un titre ; les mesures se modifient dans "
                                  "la partition." if locked else
                                  "Double-clic pour modifier le titre ou les mesures de début et de fin")
        for b_ in getattr(self, "_sec_buttons", ()):
            b_.setEnabled(not locked)
            if b_.property("tip0") is None:
                b_.setProperty("tip0", b_.toolTip())
            b_.setToolTip("Mouvements définis dans la partition" if locked else b_.property("tip0"))
        nums = self._measure_labels()
        self.sec_table.blockSignals(True)
        self.sec_table.setRowCount(0)
        for sec in sc.sections:
            r = self.sec_table.rowCount()
            self.sec_table.insertRow(r)
            a, b = int(sec.get("start", 0)), int(sec.get("end", 0))
            self.sec_table.setItem(r, 0, QTableWidgetItem(str(sec.get("title", ""))))
            for c_, v in ((1, a), (2, b)):
                it = QTableWidgetItem(nums[v] if 0 <= v < len(nums) else str(v + 1))
                if locked:   # measures: set by the changes of movement of the score
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.sec_table.setItem(r, c_, it)
        self.sec_table.blockSignals(False)
        en = len(sc.sections) > 0
        self.sec_files.setEnabled(en)
        self.sec_single.setEnabled(en)

    def _index_of(self, text, default):
        nums = self._measure_labels()
        text = str(text or "").strip()
        if text in nums:
            return nums.index(text)
        try:
            return max(0, min(len(nums) - 1, int(text) - 1))
        except ValueError:
            return default

    def _sections_edited(self, _it=None):
        if self._sections_locked():
            # titles only: they are the changes of movement of the score
            sc = self.win.project.score
            todo = []
            for r in range(min(self.sec_table.rowCount(), len(sc.sections))):
                it = self.sec_table.item(r, 0)
                title = it.text().strip() if it is not None else ""
                if title and title != str(sc.sections[r].get("title", "")):
                    todo.append((int(sc.sections[r]["start"]), title))
            for mi, title in todo:
                self.win._edit_op(self.win.editor.rename_movement, mi, title)
            self._fill_sections()
            return
        sc = self.win.project.score
        n = len(self._measure_labels())
        out = []
        for r in range(self.sec_table.rowCount()):
            get = (lambda c_, r=r: self.sec_table.item(r, c_).text() if self.sec_table.item(r, c_) else "")
            a = self._index_of(get(1), 0)
            b = self._index_of(get(2), n - 1)
            out.append({"title": get(0).strip(), "start": min(a, b), "end": max(a, b)})
        out.sort(key=lambda x: x["start"])
        if out != sc.sections:
            sc.sections = out
            self.win.project.modified = True
            self.win._update_title()
        self._fill_sections()

    def _add_section(self):
        if self._sections_locked():
            return
        sc = self.win.project.score
        n = len(self._measure_labels())
        if not n:
            return
        start = (max(int(x["end"]) for x in sc.sections) + 1) if sc.sections else 0
        if start >= n:
            start = n - 1
        sc.sections = sc.sections + [{"title": f"Section {len(sc.sections) + 1}", "start": start, "end": n - 1}]
        # the previous section stops before the new one
        if len(sc.sections) > 1 and int(sc.sections[-2]["end"]) >= start > int(sc.sections[-2]["start"]):
            sc.sections[-2]["end"] = start - 1
        self.win.project.modified = True
        self.win._update_title()
        self._fill_sections()

    def _remove_section(self):
        if self._sections_locked():
            return
        r = self.sec_table.currentRow()
        sc = self.win.project.score
        if 0 <= r < len(sc.sections):
            sc.sections = [x for k, x in enumerate(sc.sections) if k != r]
            self.win.project.modified = True
            self.win._update_title()
            self._fill_sections()

    def _opt_changed(self):
        s = self.win.settings
        for k, cb in self.opts.items():
            s.setValue(k, cb.isChecked())
        from ..musicxml_export import set_export_options
        set_export_options(*(self.opts[k].isChecked() for k in ("export_pad", "export_trim", "export_staves",
                                                                "export_hide")))

    def refresh(self):
        sc = self.win.project.score
        score = (sc.kind or ("score" if len(sc.parts) > 1 else "part")) == "score"
        self.split_multi.setVisible(score)
        self.opts["export_hide"].setVisible(score)
        pr = self.win.project
        if pr.is_parts():
            # parts in sequence: one file per part, except a rebuilt full score
            key = (id(pr), bool(getattr(sc, "rebuild_conductor", False)))
            if getattr(self, "_parts_key", None) != key:
                self._parts_key = key
                self.per_part.setChecked(not key[1])
        n = max((len(p.measures) for p in sc.parts), default=0)
        bad = len(getattr(self.win, "issues", None) or [])
        txt = f"{sc.title or 'Partition sans titre'} — {len(sc.parts)} partie(s), {n} mesure(s)."
        if bad:
            txt += f" Attention : {bad} mesure(s) au rythme faux — <a href='#fix'>les corriger</a>."
        self.summary.setText(txt)
        self._fill_parts()
        self._fill_sections()

    def _fill_parts(self):
        from PySide6.QtWidgets import QListWidgetItem
        sc = self.win.project.score
        ids = {q.id for q in sc.parts}
        self.excluded &= ids
        self.parts_list.blockSignals(True)
        self.parts_list.clear()
        for q in sc.parts:
            it = QListWidgetItem(q.full_name() if hasattr(q, "full_name") else q.name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Unchecked if q.id in self.excluded else Qt.Checked)
            it.setData(Qt.UserRole, q.id)
            self.parts_list.addItem(it)
        self.parts_list.blockSignals(False)
        self._fill_chips()
        self._update_count()

    def _adv_title(self):
        n = sum(1 for cb_ in list(self.opts.values()) + [self.split_multi, self.per_part]
                if cb_.isChecked() and cb_.isVisibleTo(self))
        arrow = "▾" if self.adv_b.isChecked() else "▸"
        self.adv_b.setText(f"{arrow}  Options avancées et sections · {n} option(s) active(s)")

    def _fill_chips(self):
        if self.chips_box is None:
            return
        while self.chips_lay.count():
            it = self.chips_lay.takeAt(0)
            w_ = it.widget() if it is not None else None
            if w_ is not None:
                w_.hide()   # (not setParent(None): a detached widget can flash as a small window)
                w_.deleteLater()
        for q in self.win.project.score.parts:
            b = QToolButton()
            b.setText(q.full_name() if hasattr(q, "full_name") else q.name)
            b.setCheckable(True)
            b.setChecked(q.id not in self.excluded)
            b.setStyleSheet("QToolButton{border:1px solid rgba(128,128,128,120);border-radius:12px;padding:3px 12px;}"
                            f"QToolButton:checked{{background:{_accent()};color:#ffffff;border-color:{_accent()};}}")
            b.toggled.connect(lambda on, pid=q.id: self._chip_toggled(pid, on))
            self.chips_lay.addWidget(b)
        self.chips_box.updateGeometry()

    def _chip_toggled(self, pid, on):
        if on:
            self.excluded.discard(pid)
        else:
            self.excluded.add(pid)
        self._update_count()

    def _part_toggled(self, it):
        pid = it.data(Qt.UserRole)
        if it.checkState() == Qt.Checked:
            self.excluded.discard(pid)
        else:
            self.excluded.add(pid)
        self._update_count()

    def _check_all(self, on: bool):
        self.excluded = set() if on else {q.id for q in self.win.project.score.parts}
        self._fill_parts()

    def _update_count(self):
        sc = self.win.project.score
        n = len(sc.parts) - len(self.excluded)
        self.parts_count.setText(f"{n} / {len(sc.parts)}")
        for b in self.dest_buttons + [self.next_b]:
            if b.property("tip0") is None:
                b.setProperty("tip0", b.toolTip())
            b.setEnabled(n > 0)
            b.setToolTip(b.property("tip0") if n > 0 else "Aucune partie cochée")


class _SearchField(QToolButton):
    """Search field of the Corrections bar: 230 px wide, it narrows (text cut with "…", then the
    magnifier alone) when the window is too narrow for the bar."""
    ICON = 34

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QSizePolicy

        from .icons import flat_icon
        self._full = text
        self.setIcon(flat_icon("search", _colors()["dim"]) or self.icon())
        self.setIconSize(QSize(18, 18))
        self.setAccessibleName(text)
        self.setMinimumWidth(self.ICON)
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._fit_text()

    def set_short(self, on: bool):
        self.setMaximumWidth(self.ICON if on else 16777215)

    def sizeHint(self):  # noqa: N802
        return QSize(230, 32)

    def resizeEvent(self, ev):  # noqa: N802
        super().resizeEvent(ev)
        self._fit_text()

    def _fit_text(self):
        room, fm = self.width() - 48, self.fontMetrics()
        text = room >= fm.horizontalAdvance(self._full[:4] + "…")
        self.setText(fm.elidedText(self._full, Qt.ElideRight, room) if text else "")
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if text else Qt.ToolButtonIconOnly)


class _Air(QWidget):
    """Space between two groups of a bar: it shares with the other ones the room that is left, up to a limit."""

    def __init__(self, least: int, most: int):
        super().__init__()
        self.least = least
        self.setMinimumWidth(least)
        self.setMaximumWidth(most)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)


class EditionPane(QWidget):
    """Corrections mode: mode toolbar above the editing area. Its groups (page, view, playback, search) are
    set apart by the same space, which follows the width of the window."""

    def __init__(self, win, edition, parent=None):
        super().__init__(parent)
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar, bl = mode_bar_frame("editbar")
        bl.setSpacing(0)
        win._mode_common(bl)
        nav = [bl.itemAt(i) for i in range(bl.count())]     # (tightened on a narrow window)
        for it in nav:
            if it.spacerItem() is not None:
                it.changeSize(0, 0)                         # (spaces of its own, below)
            elif type(it.widget()) is QFrame:
                it.widget().hide()

        airs = []

        def air(at=-1):
            airs.append(_Air(22, 60))
            bl.insertWidget(at if at >= 0 else bl.count(), airs[-1], 100)
        air(0)
        air()
        # full score / part: just to the right of the page navigation
        from PySide6.QtWidgets import QComboBox as _QCB
        self.view_combo = _QCB()
        self.view_combo.setMinimumWidth(160)
        self.view_combo.setFocusPolicy(Qt.NoFocus)
        self.view_combo.setStyleSheet("QComboBox{font-weight:600;}")
        self.view_combo.setToolTip("Conducteur, ou vue d'ensemble d'une partie : toutes ses mesures, sur la "
                                   "largeur de l'écran (W sur une note : sa partie, puis retour au conducteur)")
        self.view_combo.activated.connect(lambda i: win.set_view(self.view_combo.itemData(i)))
        bl.addWidget(self.view_combo)
        bl.addSpacing(6)
        # types of errors and marks shown (an eye), with their panel
        from .display_menu import DisplayButton, DisplayPanel
        self.display_b = DisplayButton()
        self.display_panel = DisplayPanel(win, self.display_b)
        # (wider with its number: the bar may lack room)
        self.display_b.resized.connect(lambda: QTimer.singleShot(0, bar._compact))
        bl.addWidget(self.display_b)
        # jump bar (command, measure, page, part): a search field in the bar, opened by its shortcut too
        c_ = _colors()
        jb = self.jump_b = _SearchField(_tr_ui("Commande, mesure, page, partie…"))
        jb.setCursor(Qt.IBeamCursor)
        jb.setFocusPolicy(Qt.NoFocus)
        jb.setStyleSheet(f"QToolButton{{text-align:left;border:1px solid {c_['border']};border-radius:6px;"
                         f"padding:0 7px;color:{c_['dim']};background:{c_['base']};}}"
                         f"QToolButton:hover{{border-color:{_accent()};}}")
        try:
            sc_ = win.jump_bar_act.shortcut().toString(QKeySequence.NativeText)
        except Exception:  # noqa: BLE001
            sc_ = ""
        jb.setToolTip(_tr_ui("Rechercher une commande ou aller à une mesure, une page, une partie")
                      + (f"  ({sc_})" if sc_ else ""))
        jb.clicked.connect(lambda: win.show_jump_bar())
        # (the measures to correct: Score panel only)
        # score statistics (dashboard: errors by type and by measure, time, engine)
        self.stats_b = _tool_button("Statistiques", "stats", "Tableau de bord de la partition : erreurs par type "
                                    "et par mesure, temps de reconnaissance, moteur utilisé")
        self.stats_b.clicked.connect(lambda: win.show_stats())
        bl.addWidget(self.stats_b)
        self.stats_b.hide()   # (File ▸ Statistiques…: room for the modes and the playback)
        rr = self.reset_b = _tool_button("Réinitialiser", "reset", "Abandonner les corrections des pages sélectionnées "
                                         "dans le volet Partition : leurs mesures reviennent à la lecture (annulable). "
                                         "Pour relire une page : mode 2. Reconnaissance.")
        rr.clicked.connect(lambda: win.reset_corrections(use_selection=True))
        bar.compactable = [self.stats_b, rr, self.display_b]

        def on_compact(short):
            self.view_combo.setMinimumWidth(127 if short else 160)
            self.view_combo.setMaximumWidth(134 if short else 16777215)
            for a in airs:
                a.setMinimumWidth(4 if short else a.least)
            bl.setContentsMargins(4 if short else 8, 6, 4 if short else 8, 6)
            jb.set_short(short)
            if getattr(win, "transport", None) is not None:
                win.transport.set_short(short)
            bl.activate()
        bar.on_compact = on_compact
        bl.addWidget(rr)
        rr.hide()   # (room for the playback buttons; "Reset" stays in the right-click menu of the pages)
        # full score or a single part (like Dorico's layouts; W key) and focus mode: display options, in the
        # bottom bar
        self.view_label = QLabel("Afficher :")
        self.focus_b = QToolButton()
        self.focus_b.setCheckable(True)
        self.focus_b.setFocusPolicy(Qt.NoFocus)
        from .icons import svg_icon as _svg
        body_ = ('<rect x="3" y="3" width="18" height="18" rx="2" stroke-dasharray="2.5 2.5"/>'
                 '<path d="M14 4h6v6M10 20H4v-6M20 4l-6.5 6.5M4 20l6.5-6.5"/>')

        def _fic(col, body_=body_):
            return _svg('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                        f'stroke="{col}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">'
                        f'{body_}</svg>', 40)
        fg_ = _colors().get("label_fg", _colors()["text"])
        self.focus_b.setIcon(_fic(fg_))
        self.focus_b.setIconSize(QSize(18, 18))
        self.focus_b.toggled.connect(lambda on: self.focus_b.setIcon(_fic("#ffffff" if on else fg_)))
        self.focus_b.setToolTip("Partition reconnue agrandie (Ctrl+F11) : la partition et les palettes "
                                "seulement ; volets, barre du mode et original cachés")
        self.focus_b.setStyleSheet("QToolButton{border:1px solid transparent;border-radius:3px;padding:1px;}"
                                   "QToolButton:hover{background:rgba(128,128,128,50);}"
                                   f"QToolButton:checked{{background:{_accent()};border-color:{_accent()};}}")
        self.focus_b.clicked.connect(lambda on: win.toggle_concentration(on))
        # full score / part: in the mode bar (top); focus: bottom bar
        self.view_label.deleteLater()
        self.view_label = None
        kp = getattr(win, "selection_bar", None)
        if kp is not None and hasattr(kp, "add_after_zoom"):
            kp.add_after_zoom(self.focus_b)   # to the right of the zoom
        elif kp is not None and hasattr(kp, "add_bar_widget"):
            kp.add_bar_widget(self.focus_b)
        air()
        bl.addStretch(1)
        tp_ = getattr(win, "transport", None)
        if tp_ is not None:
            bl.addWidget(tp_)   # playback: at the top right, before the search
            air()
        bl.addWidget(jb)   # search: at the right end of the bar
        self.next_b = next_button("4. Export ▸", "Étape suivante (Ctrl+Entrée) : exporter la partition")
        self.next_b.clicked.connect(lambda: win.set_mode("export"))
        bl.addWidget(self.next_b)
        self.next_b.hide()   # next step: the mode tab (single row)
        air()
        self.bar = bar
        lay.addWidget(bar)
        self.notice = Notice()
        lay.addWidget(self.notice)
        lay.addWidget(edition, 1)


# ------------------------------------------------- Recognition: separate part
class PartPanel(QWidget):
    """Recognition mode, separate part: the page with its recognised staves (numbered by system)
    and the instrument, editable (before reading: instrument proposed for the reading and
    staves per system; after: name and transposition of the part)."""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QSpinBox
        from .page_viewer import PageViewer
        from .instrument_picker import InstrumentCombo
        from .. import dictionaries as dic
        self.win = win
        c = _colors()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.viewer = PageViewer(self._load, len(win.project.pages), 0, header=False)
        self.viewer.mark_labels = True
        lay.addWidget(self.viewer, 1)
        side = QFrame()
        side.setObjectName("partside")
        side.setFixedWidth(330)
        side.setStyleSheet(f"QFrame#partside{{background:{c['panel']};border-left:1px solid {c['border']};}}"
                           f"QFrame#partside QLabel, QFrame#partside QToolButton{{color:{c['text']};}}")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(14, 14, 14, 14)
        sl.setSpacing(10)
        self.side, self.side_layout = side, sl
        t = QLabel("Partie séparée")
        self.title_lbl = t
        t.setStyleSheet("font-size:17px;font-weight:700;")
        sl.addWidget(t)
        self.state = QLabel("")
        self.state.setWordWrap(True)
        sl.addWidget(self.state)
        sl.addWidget(QLabel("Instrument :"))
        self.instruments = dic.load().get("instruments", [])
        self.combo = InstrumentCombo()
        self.combo.addItem(_tr_ui("Instrument non reconnu"), None)
        for ins in self.instruments:
            self.combo.addItem(f"{_ui_name(ins['name'])}  ({_ui_family(ins.get('family', ''))})", ins["name"])
        sl.addWidget(self.combo)
        self.detected = QLabel("")
        self.detected.setWordWrap(True)
        self.detected.setStyleSheet(f"color:{c['dim']};")
        sl.addWidget(self.detected)
        row = QHBoxLayout()
        self.staves_lbl = QLabel("Portées par système :")
        row.addWidget(self.staves_lbl)
        self.staves = QSpinBox()
        self.staves.setRange(1, 4)
        self.staves.setToolTip("1 pour une flûte, 2 pour un piano ou une harpe")
        self.staves.valueChanged.connect(lambda _v: self.show_current())
        row.addWidget(self.staves)
        row.addStretch(1)
        sl.addLayout(row)
        self.combo.currentIndexChanged.connect(self._combo_changed)
        # objects to recognise (before reading; formerly a window at launch)
        from ..instrument_rules import OBJECTS
        self.obj_title = QLabel("Objets à reconnaître :")
        self.obj_title.setStyleSheet("font-weight:600;margin-top:6px;")
        sl.addWidget(self.obj_title)
        self.obj_boxes = {}
        for key, lbl in OBJECTS:
            cb = QCheckBox(lbl)
            cb.setStyleSheet(f"color:{c['text']};")
            self.obj_boxes[key] = cb
            sl.addWidget(cb)
        self.one_line = QCheckBox("Portée de percussion à une ligne")
        self.one_line.setStyleSheet(f"color:{c['text']};")
        sl.addWidget(self.one_line)
        self.remember = QCheckBox("Mémoriser ces choix pour cet instrument")
        self.remember.setStyleSheet(f"color:{c['text']};")
        sl.addWidget(self.remember)
        self.combo.currentIndexChanged.connect(lambda _i: self._fill_objects())
        sl.addStretch(1)
        note = QLabel("Les portées reconnues sont encadrées sur la page, numérotées par système.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color:{c['dim']};")
        sl.addWidget(note)
        self.note_lbl = note
        lay.addWidget(side)
        self._init = True   # (the values shown at the opening change nothing)
        self._init_values()
        self._init = False
        self._extra_init()
        # lighter interface: no more permanent explanation paragraphs; in the title tooltip
        note.hide()
        self.title_lbl.setToolTip("\n\n".join(t_ for t_ in (self.state.text(), note.text()) if t_))
        self.state.hide()
        self.show_current()

    def _extra_init(self):
        """(Several parts in sequence: list of the parts.)"""
        return

    # no "finished" signal: endless panel (StructurePane.clear removes it)
    def _load(self, i):
        from .page_viewer import gray_to_qimage
        pages = list(self.win.project.pages)
        if not (0 <= i < len(pages)):
            return QImage()
        return gray_to_qimage(self.win.project.load_page_gray(pages[i]))

    def _entry(self):
        name = self.combo.currentData()
        return next((i for i in self.instruments if i["name"] == name), None)

    def _init_values(self):
        from .. import dictionaries as dic
        w = self.win
        pr = w.project
        read = bool(pr.score.parts)
        if read:
            name = pr.score.parts[0].name
            self.detected.setText(f"Lu sur la partition : « {name} »" if name else "")
        else:
            name = getattr(w, "_part_choice", "") or ""
            if not name:
                try:
                    name = w.run_waiting(pr.guess_part_name, "Lecture du nom de l'instrument…")
                except Exception:  # noqa: BLE001
                    name = ""
                self.detected.setText(f"Détecté sur la page : « {name} »" if name else
                                      "Aucun nom d'instrument lu sur la page.")
        entry = None
        if name:
            entry = next((i for i in self.instruments if i["name"] == name), None) or \
                dic.match_instrument(name, self.instruments)[0]
        self.combo.setCurrentIndex(max(0, self.combo.findData(entry["name"])) if entry else 0)
        lay_ = getattr(w, "_detected_layout", None)
        n = int(pr.score.staves_per_system or 0) or (getattr(lay_, "staves", 0) if lay_ is not None
                                                      and getattr(lay_, "kind", "") == "part" else 0) or 1
        self.staves.blockSignals(True)
        self.staves.setValue(max(1, min(4, n)))
        self.staves.blockSignals(False)
        self.staves.setEnabled(not read)
        self.staves_lbl.setEnabled(not read)
        for w_ in [self.obj_title, self.one_line, self.remember] + list(self.obj_boxes.values()):
            w_.setVisible(not read)
        self._fill_objects()
        self.state.setText("Partition lue : changez l'instrument si besoin ; il est appliqué aussitôt." if read else
                           "Vérifiez l'instrument et le nombre de portées par système, puis « Lire ».")
        if pr.is_parts():
            groups = pr.page_groups()
            lst = " ; ".join(f"{k + 1}. {n or 'sans nom'} (p. {g[0].index + 1}–{g[-1].index + 1})"
                             for k, (_gid, n, g) in enumerate(groups))
            self.state.setText(f"Conducteur reconstitué depuis des parties : {len(groups)} partie(s) — {lst}. Chaque partie "
                               "est lue séparément et prend le nom de son groupe de pages (volet Partition, clic droit "
                               "▸ Parties à la suite pour corriger). Les réglages ci-dessous valent pour toutes.")

    def _combo_changed(self, _i):
        if self.win.project.score.parts and not getattr(self, "_init", True):
            self.apply()

    def reload(self):
        """Score changed elsewhere (Ctrl+Z): values read again."""
        self._init = True
        self._init_values()
        self._init = False

    def _fill_objects(self):
        rules = getattr(self.win, "instrument_rules", None)
        if rules is None:
            return
        e = self._entry()
        allowed = rules.allowed(e)
        for key, cb in self.obj_boxes.items():
            cb.setChecked(key in allowed)
        self.one_line.setChecked(bool(rules.one_line_default(e)))

    def objects_result(self):
        """Like the old "Objects to recognise" window: (objects, entry, remember, don't ask again,
        one line, staves per system)."""
        allowed = {k for k, cb in self.obj_boxes.items() if cb.isChecked()}
        return (allowed, self._entry(), self.remember.isChecked(), False, self.one_line.isChecked(),
                self.staves.value() if not self.win.project.score.parts else None)

    def choice(self) -> str:
        """Chosen instrument (dictionary name); "" if not recognised."""
        return str(self.combo.currentData() or "")

    def apply(self):
        """Read part: name and transposition based on the chosen instrument."""
        from .. import dictionaries as dic
        w = self.win
        e = self._entry()
        if e is None or not w.project.score.parts:
            return
        ch, di = dic.transposition_of(e.get("key", ""), int(e.get("octave", 0) or 0))
        if w.editor.set_part(0, dic.display_name(e["name"]), ch, di):
            w.project.modified = True
            w.refresh()
            w._update_title()
            self.detected.setText(f"Instrument de la partie : « {dic.display_name(e['name'])} »")
            w.statusBar().showMessage(f"Instrument de la partie : {dic.display_name(e['name'])}.", 5000)

    def show_current(self):
        """Displayed page of the panel, with its staves."""
        w = self.win
        pages = list(w.project.pages)
        if not pages:
            return
        cur = w.current_page if w.current_page in pages else pages[0]
        i = pages.index(cur)
        v = self.viewer
        if v.count != len(pages):
            v.count = len(pages)
            v.index = -1
        v.show_page(i)
        marks = self._marks(cur)
        v.set_marks(i, marks)
        n_sys = len({m[4] for m in marks})
        busy = not marks and not cur.read
        v.info.setText(f"Page {i + 1} / {len(pages)} · " + ("détection des portées…" if busy else
                       f"{len(marks)} portée(s)" + (f", {n_sys} système(s)" if marks else ""))
                       + ("" if cur.read else " · page non lue"))

    def _marks(self, page):
        return staff_marks(self.win, page, max(1, self.staves.value()), on_ready=self.show_current)


class _PartRow(QFrame):
    """One part (group of pages): name, instrument, staves per system."""

    def __init__(self, panel, k: int, first, pages, read: bool, next_pages=None, can_remove: bool = True):
        super().__init__()
        from PySide6.QtWidgets import QLineEdit, QSpinBox
        from .instrument_picker import InstrumentCombo
        from ..layout import MULTI_STAFF
        c = _colors()
        self.panel, self.first, self.pages, self.k = panel, first, pages, k
        self.setObjectName("partrow")
        self.setStyleSheet(f"QFrame#partrow{{border:1px solid {c['border']};border-radius:6px;}}"
                           f"QFrame#partrow[current=\"true\"]{{border:2px solid {_accent()};}}")
        g = QGridLayout(self)
        g.setContentsMargins(8, 6, 8, 6)
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        txt = f"Partie {k + 1} · p. {pages[0].index + 1}" + (f"–{pages[-1].index + 1}" if len(pages) > 1 else "")
        head = QLabel(f'<a href="#" style="color:{c["text"]};text-decoration:none;font-weight:600;">{txt}</a>')
        head.setToolTip("Afficher la première page de cette partie")
        head.setCursor(Qt.PointingHandCursor)
        head.linkActivated.connect(lambda _l: panel.goto(first))
        hl = QHBoxLayout()
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(head, 1)
        self.del_b = QToolButton()
        self.del_b.setText("✕")
        self.del_b.setAutoRaise(True)
        self.del_b.setToolTip("Supprimer cette partie : ses pages rejoignent la partie précédente")
        self.del_b.setEnabled(can_remove)
        self.del_b.clicked.connect(lambda: panel.edit("remove", k))
        hl.addWidget(self.del_b)
        g.addLayout(hl, 0, 0, 1, 2)
        self._add_pages_slider(g, 3, pages, next_pages, lambda n: panel.edit("size", k, n))
        self.name = QLineEdit(getattr(first, "part_name", "") or "")
        self.name.setPlaceholderText("Nom de la partie (lu en haut de la page)")
        self.name.setToolTip("Nom de la partie, avec le numéro de pupitre (« Clarinette 2 »)")
        self.name.editingFinished.connect(self._name_done)
        g.addWidget(self.name, 1, 0, 1, 2)
        self.combo = InstrumentCombo()
        from .. import dictionaries as dic
        guess = dic.match_instrument(getattr(first, "part_name", "") or "")[0] \
            if getattr(first, "part_name", "") else None
        self.combo.addItem(f"D'après le nom : {_ui_name(guess['name'])}" if guess else "Instrument d'après le nom", "")
        self.combo.setMinimumWidth(120)
        self.combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        for ins in panel.instruments:
            self.combo.addItem(f"{_ui_name(ins['name'])}  ({_ui_family(ins.get('family', ''))})", ins["name"])
        cur = getattr(first, "part_instrument", "") or ""
        self.combo.setCurrentIndex(max(0, self.combo.findData(cur)) if cur else 0)
        self.combo.setToolTip("Instrument de la partie (transposition, clés, objets à reconnaître)")
        self.combo.currentIndexChanged.connect(self._instrument_changed)
        g.addWidget(self.combo, 2, 0)
        self.staves = QSpinBox()
        self.staves.setRange(0, 4)
        self.staves.setSpecialValueText("portées : auto")
        n = int(getattr(first, "part_staves", 0) or 0) or (2 if cur in MULTI_STAFF else 0)
        self.staves.setValue(n)
        self.staves.setSuffix(" portée(s)")
        self.staves.setFixedWidth(118)
        self.staves.setToolTip("Portées de l'instrument par système (2 pour un piano ou une harpe)"
                               + ("\nPartie déjà lue : relire ses pages pour changer ce nombre." if read else ""))
        self.staves.setEnabled(not read)
        self.staves.valueChanged.connect(self._staves_changed)
        g.addWidget(self.staves, 2, 1)
        g.setColumnStretch(0, 1)

    def _add_pages_slider(self, g, row, pages, next_pages, on_set):
        """Page count slider: moves the boundary with the next part."""
        box = QHBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        total = len(pages) + len(next_pages or [])
        self.slider.setRange(1, max(1, total - 1) if next_pages else len(pages))
        self.slider.setValue(len(pages))
        self.slider.setPageStep(1)
        self.slider.setTracking(False)   # applied on release
        self.slider.setEnabled(bool(next_pages))
        self.slider.setToolTip("Nombre de pages de la partie (la partie suivante commence après)"
                               if next_pages else "Dernière partie : elle va jusqu'à la fin")
        self.count = QLabel(f"{len(pages)} page(s)")
        self.count.setMinimumWidth(64)
        self.slider.sliderMoved.connect(lambda v: self.count.setText(f"{v} page(s)"))
        self.slider.valueChanged.connect(lambda v: v != len(pages) and on_set(v))
        box.addWidget(self.slider, 1)
        box.addWidget(self.count)
        g.addLayout(box, row, 0, 1, 2)

    def _name_done(self):
        t = self.name.text().strip()
        if t != (getattr(self.first, "part_name", "") or ""):
            self.panel.changed(self.first, part_name=t)

    def _instrument_changed(self, _i):
        from ..layout import MULTI_STAFF
        nm = str(self.combo.currentData() or "")
        if self.staves.isEnabled() and nm in MULTI_STAFF and self.staves.value() <= 1:
            self.staves.blockSignals(True)
            self.staves.setValue(2)
            self.staves.blockSignals(False)
            self.panel.changed(self.first, part_staves=2, quiet=True)
        self.panel.changed(self.first, part_instrument=nm)

    def _staves_changed(self, v):
        self.panel.changed(self.first, part_staves=int(v))


class _ConductorRow(_PartRow):
    """Full score + parts: the full score (first pages); slider for its number of pages."""

    def __init__(self, panel, pages, next_pages):
        QFrame.__init__(self)
        c = _colors()
        self.panel, self.first, self.pages, self.k = panel, pages[0], pages, -1
        self.setObjectName("partrow")
        self.setStyleSheet(f"QFrame#partrow{{border:1px solid {c['border']};border-radius:6px;}}"
                           f"QFrame#partrow[current=\"true\"]{{border:2px solid {_accent()};}}")
        g = QGridLayout(self)
        g.setContentsMargins(8, 6, 8, 6)
        txt = f"Conducteur · p. {pages[0].index + 1}" + (f"–{pages[-1].index + 1}" if len(pages) > 1 else "")
        head = QLabel(f'<a href="#" style="color:{c["text"]};text-decoration:none;font-weight:600;">{txt}</a>')
        head.setToolTip("Afficher le conducteur (instruments du conducteur)")
        head.linkActivated.connect(lambda _l: panel.goto(pages[0]))
        g.addWidget(head, 0, 0, 1, 2)
        self._add_pages_slider(g, 1, pages, next_pages, lambda n: panel.edit("conductor", -1, n))


class _GapPlus(QWidget):
    """Space between two parts: "+" on hover to insert a part at that place."""

    def __init__(self, on_click, parent=None):
        super().__init__(parent)
        self.setFixedHeight(18)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.b = QToolButton()
        self.b.setText("+")
        self.b.setToolTip("Ajouter une partie ici")
        self.b.setStyleSheet(f"QToolButton{{background:{_accent()};color:white;border:0;border-radius:8px;"
                             "font-weight:700;min-width:16px;min-height:16px;max-height:16px;padding:0;}")
        self.b.clicked.connect(on_click)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet(f"color:{_accent()};")
        self.line = line
        lay.addWidget(self.b)
        lay.addWidget(line, 1)
        self.b.setVisible(False)
        self.line.setVisible(False)
        self.setAttribute(Qt.WA_Hover, True)
        self.setToolTip("Ajouter une partie ici")

    def enterEvent(self, ev):  # noqa: N802
        self.b.setVisible(True)
        self.line.setVisible(True)
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self.b.setVisible(False)
        self.line.setVisible(False)
        super().leaveEvent(ev)


class PartsPanel(PartPanel):
    """Recognition mode, "several parts in sequence" project: the page with its staves, the list
    of parts (name, instrument, staves per system) and detection of the part starts (the full score
    is always rebuilt from the parts)."""

    def _init_values(self):
        # (no single instrument to guess: each part has its own)
        self.detected.setText("")
        self.staves.blockSignals(True)
        self.staves.setRange(0, 4)
        self.staves.setValue(0)   # staves per system: detected, unless a part sets them
        self.staves.blockSignals(False)

    def _extra_init(self):
        from PySide6.QtWidgets import QScrollArea
        for w_ in (self.combo, self.detected, self.staves, self.staves_lbl, self.obj_title, self.one_line,
                   self.remember, *self.obj_boxes.values()):
            w_.hide()
        for lb in self.side.findChildren(QLabel):
            if __import__("partiscan.i18n", fromlist=["is_text"]).is_text(lb.text(), "Instrument :"):
                lb.hide()
        from .dialogs import project_type_label
        self.title_lbl.setText(project_type_label("parts"))
        self.note_lbl.setText("Les portées reconnues sont encadrées sur la page. Corriger les débuts de parties : "
                              "clic droit sur une miniature ▸ Parties à la suite.")
        sl = self.side_layout
        at = sl.indexOf(self.combo)
        self.side.setFixedWidth(380)
        if self.win.project.is_score_parts():
            self.title_lbl.setText(project_type_label("score_parts"))
        self.detect_b = QPushButton("Détecter les débuts de parties")
        self.detect_b.setToolTip("Chercher les pages où commence une partie (nom de l'instrument en haut de la "
                                 "page, premier système en retrait ou plus bas, pas de numéro de mesure)")
        self.detect_b.clicked.connect(lambda: self.win.detect_parts(force=True))
        sl.insertWidget(at, self.detect_b)
        self.rows_area = QScrollArea()
        self.rows_area.setWidgetResizable(True)
        self.rows_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rows_area.setFrameShape(QFrame.NoFrame)
        self.rows_box = QWidget()
        self.rows_lay = QVBoxLayout(self.rows_box)
        self.rows_lay.setContentsMargins(0, 0, 4, 0)
        self.rows_lay.setSpacing(6)
        self.rows_area.setWidget(self.rows_box)
        self.rows_area.setStyleSheet("QScrollArea{background:transparent;border:0;}")
        self.rows_area.viewport().setAutoFillBackground(False)
        self.rows_box.setAutoFillBackground(False)
        self.rows_box.setObjectName("rowsbox")
        self.rows_box.setStyleSheet("QWidget#rowsbox{background:transparent;}")
        sl.insertWidget(at + 2, self.rows_area, 10)
        self.rows = []
        self.fill_rows()

    def fill_rows(self):
        """List of the parts (after a detection or a correction of the groups)."""
        from .. import dictionaries as dic
        self.instruments = dic.load().get("instruments", [])
        for r in self.rows:
            r.hide()   # (not setParent(None): a detached widget can flash as a small window)
            r.deleteLater()
        self.rows = []
        while self.rows_lay.count():
            it = self.rows_lay.takeAt(0)
            w_ = it.widget() if it is not None else None
            if w_ is not None and not any(w_ is r for r in self.rows):
                w_.hide()   # (not setParent(None): a detached widget can flash as a small window)
                w_.deleteLater()
        pr = self.win.project
        groups = pr.page_groups()
        sp = pr.is_score_parts()
        if sp:
            cond = [p for p in sorted(pr.pages, key=lambda q: q.index) if not pr.is_part_page(p)]
            if cond:
                row = _ConductorRow(self, cond, groups[0][2] if groups else [])
                self.rows_lay.addWidget(row)
                self.rows.append(row)
        self.rows_lay.addWidget(_GapPlus(lambda: self.edit("insert", -1)))
        for k, (_gid, _n, pgs) in enumerate(groups):
            nxt = groups[k + 1][2] if k + 1 < len(groups) else None
            row = _PartRow(self, k, pgs[0], pgs, any(p.read for p in pgs), nxt, can_remove=len(groups) > 1)
            self.rows_lay.addWidget(row)
            self.rows.append(row)
            self.rows_lay.addWidget(_GapPlus(lambda k=k: self.edit("insert", k)))
        self.rows_lay.addStretch(1)
        n = len(groups)
        read = bool(pr.score.parts)
        if sp:
            self.state.setText(f"Conducteur + {n} partie(s) séparée(s) : elles sont lues pour corriger le conducteur. "
                               "Réglez le nombre de pages de chacune (curseur), ajoutez (« + » entre deux parties) "
                               "ou supprimez (✕) une partie.")
        else:
            self.state.setText(f"{n} partie(s). Vérifiez le nom, l'instrument et le nombre de pages de chacune "
                               "(curseur ; « + » entre deux parties pour en ajouter, ✕ pour en supprimer)" +
                               (" ; les changements sont appliqués aux parties lues." if read else
                                ", puis « Lire » : chaque partie est lue séparément."))
        self._mark_current()

    def edit(self, op, k, n=0):
        QTimer.singleShot(0, lambda: self.win.edit_part_groups(op, k, n))

    def _mark_current(self):
        cur = self.win.current_page
        for r in self.rows:
            on = any(p is cur for p in r.pages)
            if bool(r.property("current")) != on:
                r.setProperty("current", on)
                r.style().unpolish(r)
                r.style().polish(r)
                if on:
                    self.rows_area.ensureWidgetVisible(r)

    def goto(self, page):
        self.win.show_page(page)
        self.show_current()

    def show_current(self):
        super().show_current()
        if hasattr(self, "rows"):
            self._mark_current()

    def changed(self, first, quiet: bool = False, **kw):
        """Setting of a part modified: kept on its first page; parts already read: name, instrument
        and transposition applied at once (undoable)."""
        w = self.win
        pr = w.project
        if not quiet:
            w._page_undo("Instrument de la partie", [])
        for k, v in kw.items():
            setattr(first, k, v)
        pr.modified = True
        pr.check_groups()
        if pr.score.parts and ("part_instrument" in kw or "part_name" in kw):
            pr.arrange_parts()
            w.refresh()
        w.refresh_pages()
        w._update_title()

    def objects_result(self):
        # objects to recognise: according to the instrument of each part (per-instrument rules)
        return (None, None, False, False, False, None)

    def choice(self) -> str:
        return ""

    def apply(self):
        return


def _detect_boxes(win, page):
    """Staves detected on the image of an unread page (worker thread)."""
    from ..omr.image import prepare
    from ..omr.staves import detect_staves
    _g, binary, _a = prepare(win.project.load_page_gray(page), True)
    ps = detect_staves(binary)
    out = []
    for st in ps.staves:
        xm = (st.x0 + st.x1) / 2
        top, bot = float(st.top(xm)), float(st.bottom(xm))
        sp = (bot - top) / 4.0
        out.append((float(st.x0), top - sp, float(st.x1 - st.x0), bot - top + 2 * sp, int(st.system)))
    return out


def staff_marks(win, page, per: int = 1, on_ready=None):
    """Staves of a page for display: [(x, y, w, h, system no.)] — read staves, otherwise detected
    (kept per page; per: staves per system of a separate part)."""
    boxes = []
    if page.read and page.staves:
        for st in page.staves:
            if not st.lines:
                continue
            sp = (st.lines[-1] - st.lines[0]) / 4.0 if len(st.lines) > 1 else 10.0
            boxes.append((st.x0, st.lines[0] - sp, st.x1 - st.x0, st.lines[-1] - st.lines[0] + 2 * sp, st.system))
        sysno = {s_: k + 1 for k, s_ in enumerate(sorted({b[4] for b in boxes}))}
        return [(x, y, w_, h, str(sysno[s_])) for x, y, w_, h, s_ in boxes]
    cache = win.__dict__.setdefault("_staff_boxes", {})
    from .pre_assign import _staff_key
    key = _staff_key(page)
    got = cache.get(key)
    if got is None or hasattr(got, "done"):
        # background detection: the interface stays usable; on_ready() at the end
        if got is None:
            from concurrent.futures import ThreadPoolExecutor
            ex = win.__dict__.get("_bg_pool")
            if ex is None:
                ex = win._bg_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="detect")
            got = cache[key] = ex.submit(_detect_boxes, win, page)
            pend = win.__dict__.setdefault("_staff_pending", set())
            pend.add(key)
            try:
                win.busy().start("staves", "Détection des portées" + (f" ({len(pend)} pages)" if len(pend) > 1 else ""))
            except Exception:  # noqa: BLE001
                pass

        def poll(fut=got):
            if not fut.done():
                QTimer.singleShot(150, poll)
                return
            try:
                cache[key] = fut.result()
            except Exception:  # noqa: BLE001
                cache[key] = []
            pend = win.__dict__.setdefault("_staff_pending", set())
            pend.discard(key)
            try:
                if pend:
                    win.busy().update_job("staves", text=f"Détection des portées ({len(pend)} pages)")
                else:
                    win.busy().stop("staves")
            except Exception:  # noqa: BLE001
                pass
            if on_ready is not None:
                try:
                    on_ready()
                except RuntimeError:   # panel destroyed in the meantime
                    pass
        from PySide6.QtCore import QTimer
        QTimer.singleShot(150, poll)
        return []
    if per > 1:
        return [(x, y, w_, h, str(k // per + 1)) for k, (x, y, w_, h, _s) in enumerate(cache[key])]
    sysno = {s_: k + 1 for k, s_ in enumerate(sorted({b[4] for b in cache[key]}))}
    return [(x, y, w_, h, str(sysno[s_])) for x, y, w_, h, s_ in cache[key]]


class ReadingPanel(QWidget):
    """Recognition mode during reading: the displayed page of the panel with its staves (read,
    otherwise detected) and its reading progress. While a page of a full score waits, its staves and its systems
    can be corrected: its reading uses them."""

    draws_staves = True   # (staves drawn: stored on the page by PageSystemsLayer)

    def __init__(self, win, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QTimer
        from .page_viewer import PageViewer
        self.win = win
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.viewer = PageViewer(self._load, len(win.project.pages), 0, header=False)
        lay.addWidget(self.viewer, 1)
        self._state = None
        self.side = self.systems_layer = None   # toolbar and systems of the page (StructurePane.set_dialog)
        if win.project.score.kind == "score":
            from PySide6.QtWidgets import QPushButton
            self.add_staff = QPushButton(self)
            self.add_staff.setCheckable(True)
            self.add_staff.hide()
            self.add_staff.toggled.connect(self._drawing)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(700)
        self.show_current()

    def _drawing(self, on: bool):
        vp = self.viewer.view.viewport()
        if on:
            vp.setCursor(Qt.CrossCursor)
        else:
            vp.unsetCursor()

    def tools_ready(self):
        self.show_current()

    def _editable(self, page) -> bool:
        from .reading_guard import view_of
        return self.systems_layer is not None and view_of(self.win, page) == "wait"

    def _load(self, i):
        from .page_viewer import gray_to_qimage
        pages = list(self.win.project.pages)
        if not (0 <= i < len(pages)):
            return QImage()
        return gray_to_qimage(self.win.project.load_page_gray(pages[i]))

    def _page(self):
        pages = list(self.win.project.pages)
        if not pages:
            return None, -1
        cur = self.win.current_page if self.win.current_page in pages else pages[0]
        return cur, pages.index(cur)

    def show_current(self):
        cur, i = self._page()
        if cur is None:
            return
        v = self.viewer
        if v.count != len(self.win.project.pages):
            v.count = len(self.win.project.pages)
            v.index = -1
        v.show_page(i)
        per = max(1, int(self.win.project.score.staves_per_system or 1)) \
            if self.win.project.score.kind == "part" else 1
        edit = self._editable(cur)
        # (staves to be corrected: drawn with their systems)
        marks = [] if edit else staff_marks(self.win, cur, per, on_ready=self.show_current)
        if self.systems_layer is not None:
            if not edit and self.add_staff.isChecked():
                self.add_staff.setChecked(False)
            self.side.setVisible(edit)
            if self.systems_layer.editing != edit:
                self.systems_layer.set_editing(edit, quiet=True)
        v.set_marks(i, marks)
        self._state = (i, bool(cur.read), edit)
        self._tick()

    def _tick(self):
        cur, i = self._page()
        if cur is None:
            return
        edit = self._editable(cur)
        if self._state != (i, bool(cur.read), edit):
            self.show_current()   # page changed or read in the meantime: read staves
            return
        d = self.win.page_delegate
        if i in d.progress:
            st = d.stage.get(i) or ""
            # each piece translated on its own (the whole line, assembled, is not in the catalogue)
            what = _tr_ui("lecture en cours") + " — " + \
                (_tr_ui(st) + " · " if st and st not in ("start", "end") else "") + \
                f"{int(100 * d.progress.get(i, 0))} %"
        elif i in d.waiting:
            what = _tr_ui("en attente de lecture") + (" : " + _tr_ui("portées et systèmes modifiables") if edit else "")
        elif cur.read:
            what = _tr_ui("lue — portées reconnues")
        else:
            what = _tr_ui("non lue — portées détectées")
        n = len(getattr(self.viewer, "_marks", (0, []))[1])
        if edit and self.systems_layer.m is not None:
            n = sum(1 for st in self.systems_layer.m["staves"] if not st.get("removed"))
        self.viewer.info.setText(_tr_ui(f"Page {i + 1} / {len(self.win.project.pages)}") + " · "
                                 + _tr_ui(f"{n} portée(s)") + " · " + what)
