"""Toolbars of the editing area, inspired by Dorico:
- on the left, input and correction of notes and rests (insert mode, durations, dot,
  rest, tuplet, accidentals, slurs, articulations, intervals, voices);
- on the right, the other objects (clefs, key signatures, time signatures, tempos,
  dynamics, ornaments, fermatas, barlines and repeats, texts, measures), each one opening a
  menu of choices;
- above the score, an information bar about the selection."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QLabel, QScrollArea, QToolButton, QVBoxLayout,
                               QWidget)

from .icons import icon

def _c():
    from ..theme import colors
    return colors()


def bar_style() -> str:
    """Toolbars: theme colours (dark or light)."""
    from ..theme import accent, accent_hover
    c = _c()
    return f"""
QWidget#bar {{ background:{c['bar']}; }}
QToolButton {{ background:transparent; border:1px solid transparent; border-radius:4px; color:{c['bar_fg']}; }}
QToolButton:hover {{ background:{c['bar_hover']}; border-color:{c['bar_hover_border']}; }}
QToolButton:checked {{ background:{accent()}; border-color:{accent_hover()}; }}
QFrame#sep {{ background:{c['bar_sep']}; max-height:1px; min-height:1px; }}
"""

# (action name, tooltip, shortcut); None: separator
NOTE_TOOLS = [
    ("insert", "Mode insertion : curseur, saisie au clavier (N)", "N"), ("delete", "Supprimer", "Suppr"),
    None,
    ("whole", "Ronde", "7"), ("half", "Blanche", "6"),
    ("quarter", "Noire", "5"), ("eighth", "Croche", "4"),
    ("16th", "Double croche", "3"), ("32nd", "Triple croche", "2"),
    ("dot", "Point d'augmentation (double-clic : double point)", "."),
    ("rest", "Note ↔ silence (en mode insertion : silence)", "0"), ("tuplet", "N-olet (triolet, quintolet…)", "Ctrl+3"),
    ("intervals", "Ajouter un intervalle (au-dessus, au-dessous, personnalisé)", ""),
    None,
    ("natural", "Bécarre", "="), ("flat", "Bémol (double-clic : double bémol)", "-"),
    ("sharp", "Dièse (double-clic : double dièse)", "+"),
    None,
    ("tie", "Liaison de prolongation", "T"), ("slur", "Liaison de phrasé vers la note suivante (ou sur la sélection)", "S"),
    ("grace", "Petites notes barrées : saisie (mode insertion) ou conversion", ":"),
    ("appo", "Appoggiatures : saisie (mode insertion) ou conversion", ""),
    ("notehead", "Forme de tête : croix, losange…", ""),
    ("beam_join", "Grouper sous une ligature (notes sélectionnées, ou la note et la suivante)", ""),
    ("beam_split", "Dégrouper la ligature (notes sélectionnées, ou couper avant la note)", ""),
    None,
    ("accent", "Accent", ""), ("marcato", "Marcato", ""),
    ("staccato", "Staccato", ""), ("staccatissimo", "Staccatissimo", ""),
    ("tenuto", "Tenuto", ""),
    None,
    ("voice1", "Voix 1 (hampes en haut)", ""), ("voice2", "Voix 2 (hampes en bas)", ""),
]
DURATIONS = ("whole", "half", "quarter", "eighth", "16th", "32nd")

OBJECT_TOOLS = [
    ("tb_clef", "Clés"), ("tb_key", "Armures"), ("tb_time", "Chiffrages de mesure"),
    ("tb_tempo", "Tempos"), ("tb_dyn", "Nuances et soufflets"), ("tb_orn", "Ornements (trilles)"),
    ("tb_trem", "Trémolos"),
    ("tb_hold", "Point d'orgue, respiration, césure"), ("tb_bar", "Barres de mesure, reprises et voltas"), ("tb_text", "Textes"),
    ("tb_measure", "Mesures"), ("rehearsal", "Repère : lettre, chiffre, numéro de mesure (clic sur un repère : le modifier)"),
    ("gliss", "Glissando vers la note suivante"), ("lyrics", "Paroles (saisie syllabe par syllabe, Ctrl+L)"),
]
OBJECT_ACTIONS = ("gliss", "lyrics")  # direct action buttons (no menu)


class _Button(QToolButton):
    """Button with double-click (dot → double dot, sharp → double sharp…) and right-click (set
    its keyboard shortcut)."""
    doubled = Signal()
    right_clicked = Signal()

    has_double = False

    def contextMenuEvent(self, ev):  # noqa: N802
        self.right_clicked.emit()
        ev.accept()

    def mouseDoubleClickEvent(self, ev):  # noqa: N802
        if self.has_double and ev.button() == Qt.LeftButton:
            self.doubled.emit()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)


DOUBLE = {"dot": "ddot", "sharp": "dsharp", "flat": "dflat"}


def _button(name: str, tip: str, key: str = "", size: int = 38) -> QToolButton:
    b = _Button()
    if name.startswith("voice"):
        # voice symbol in the voice colour; pressed: accent background like the other buttons, symbol in
        # white to stay readable
        from .icons import voice_icon
        ic = voice_icon(name)
    else:
        ic = icon(name, _c()["bar_fg"])
    if ic is not None:
        b.setIcon(ic)
        b.setIconSize(QSize(size - 12, size - 12))
    else:
        b.setText(tip[:2])
    b.setFixedSize(size, size)
    b.setFocusPolicy(Qt.NoFocus)
    b.setToolTip(f"{tip}  ({key})" if key else tip)
    return b


class NoteToolbar(QWidget):
    """Left bar: notes and rests."""
    action = Signal(str)
    shortcut_request = Signal(str)  # right-click on a button: its name

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(bar_style())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()  # small screens: the palette scrolls
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        bg = _c()["bar"]
        scroll.setStyleSheet(f"QScrollArea{{background:{bg};}} QScrollBar:vertical{{width:6px;background:{bg};}}"
                             f"QScrollBar::handle:vertical{{background:{_c()['bar_hover_border']};border-radius:3px;}}")
        inner = QWidget()
        inner.setObjectName("bar")
        inner.setAttribute(Qt.WA_StyledBackground, True)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(4, 6, 4, 6)
        lay.setSpacing(4)
        grid = QGridLayout()
        grid.setSpacing(2)
        k = 0
        cols = 2
        self.buttons: dict[str, QToolButton] = {}
        self.dur_group = QButtonGroup(self)
        self.dur_group.setExclusive(True)
        for item in NOTE_TOOLS + [None]:
            if item is None:
                lay.addLayout(grid)
                sep = QFrame()
                sep.setObjectName("sep")
                lay.addWidget(sep)
                grid = QGridLayout()
                grid.setSpacing(2)
                k = 0
                cols = 2
                continue
            name, tip, key = item
            if name == "natural":
                cols = 3  # natural, flat, sharp on one row
            b = _button(name, tip, key, size=36)
            if cols == 3:
                b.setFixedSize(25, 36)
                b.setIconSize(QSize(20, 24))
            if name in ("insert", "grace", "appo"):
                b.setCheckable(True)
            if name in DURATIONS:
                b.setCheckable(True)
                self.dur_group.addButton(b)
            b.clicked.connect(lambda _=False, n=name: self.action.emit(n))
            b.right_clicked.connect(lambda n=name: self.shortcut_request.emit(n))
            if name in DOUBLE:
                b.has_double = True
                b.doubled.connect(lambda n=DOUBLE[name]: self.action.emit(n))
            self.buttons[name] = b
            grid.addWidget(b, k // cols, k % cols)
            k += 1
        lay.addStretch(1)
        self.setFixedWidth(90)
        self.set_insert_mode(False)

    TIPS = {"insert": ("insert_mode", "Mode insertion : clic pour poser une note, ou clavier"),
            "whole": ("dur_whole", "Ronde"), "half": ("dur_half", "Blanche"), "quarter": ("dur_quarter", "Noire"),
            "eighth": ("dur_eighth", "Croche"), "16th": ("dur_16th", "Double croche"),
            "32nd": ("dur_32nd", "Triple croche"), "dot": ("dot", "Point d'augmentation — double-clic : double point"),
            "rest": ("rest", "Silence : en insertion, active la saisie de silences (choisissez ensuite la durée) ; "
                             "sinon note ↔ silence"),
            "tuplet": ("tup3", "N-olet : menu (Ctrl+2, Ctrl+3… : duolet, triolet… directement)"), "natural": ("natural", "Bécarre"),
            "flat": ("flat", "Bémol — double-clic : double bémol"),
            "sharp": ("sharp", "Dièse — double-clic : double dièse"), "tie": ("tie", "Liaison de prolongation"),
            "slur": ("slur", "Liaison de phrasé vers la note suivante (ou sur la sélection)"),
            "accent": ("accent", "Accent"),
            "grace": ("grace", "Petites notes barrées : en mode insertion, les notes saisies sont des petites notes "
                               "jusqu'à une nouvelle pression ; sinon convertit la note sélectionnée"),
            "appo": ("grace_appo", "Appoggiatures : saisie (mode insertion) ou conversion de la note sélectionnée"),
            "staccato": ("staccato", "Staccato"), "delete": ("delete", "Supprimer"),
            "tenuto": ("tenuto", "Tenuto"), "marcato": ("marcato", "Marcato"),
            "staccatissimo": ("staccatissimo", "Staccatissimo"),
            "intervals": ("int_up3", "Ajouter un intervalle : menu (au-dessus, au-dessous, personnalisé) ; "
                                     "chiffres de la rangée du haut : au-dessus, Maj+chiffre : au-dessous"),
            "voice1": ("voice1", "Voix 1"), "voice2": ("voice2", "Voix 2"), "voice3": ("voice3", "Voix 3"),
            "voice4": ("voice4", "Voix 4")}

    def set_shortcuts(self, keymap):
        """Tooltips with the shortcuts of the chosen model."""
        for name, (act, tip) in self.TIPS.items():
            b = self.buttons.get(name)
            if b is not None:
                sc = keymap.shortcut(act)
                sc2 = keymap.shortcut(DOUBLE[name]) if name in DOUBLE else ""
                sc = sc.replace(", ", " puis ")
                keys = " ; ".join(x for x in (sc, sc2 and f"double : {sc2}") if x)
                b.setToolTip(f"{tip}  ({keys})" if keys else tip)

    STATE_KEYS = DURATIONS + ("dot", "ddot", "rest", "tuplet", "natural", "flat", "sharp", "tie", "slur", "grace",
                              "appo", "notehead", "accent", "marcato", "staccato", "staccatissimo", "tenuto",
                              "voice1", "voice2", "voice3", "voice4")

    def show_state(self, active: set, insert: bool) -> None:
        """Buttons lit according to the selection (voice, duration, accidental, articulations,
        slurs, grace note…). In insert mode, only the voice follows the selection."""
        self.dur_group.setExclusive(False)
        for k in self.STATE_KEYS:
            b = self.buttons.get(k)
            if b is None:
                continue
            if insert and not k.startswith("voice"):
                continue
            b.setCheckable(True)
            b.setChecked(k in active)
        self.dur_group.setExclusive(True)

    def set_insert_mode(self, on: bool, dtype: str = "quarter", dots: int = 0, rest: bool = False, grace: str = ""):
        self.buttons["insert"].setChecked(on)
        self.buttons["grace"].setChecked(on and grace == "slash")
        self.buttons["appo"].setChecked(on and grace == "appo")
        self.buttons["rest"].setCheckable(True)
        self.buttons["rest"].setChecked(on and rest)
        for d in DURATIONS:
            self.buttons[d].setChecked(on and d == dtype)
        if not on:
            # outside insert mode, durations apply to the selection: no button pressed
            self.dur_group.setExclusive(False)
            for d in DURATIONS:
                self.buttons[d].setChecked(False)
            self.dur_group.setExclusive(True)
        self.buttons["dot"].setCheckable(True)
        self.buttons["dot"].setChecked(on and dots == 1)


class ObjectToolbar(QWidget):
    """Right bar: other objects; each button opens a menu."""
    panel = Signal(str, object)  # name, button (to position the menu)
    shortcut_request = Signal(str)  # right-click on a button: its name

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(bar_style())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 6, 4, 6)
        lay.setSpacing(3)
        self.buttons: dict[str, QToolButton] = {}
        for name, tip in OBJECT_TOOLS:
            if name == OBJECT_ACTIONS[0]:
                sep = QFrame()
                sep.setObjectName("sep")
                lay.addWidget(sep)
            b = _button(name, tip, size=40)
            if name in OBJECT_ACTIONS:
                b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=name, w=b: self.panel.emit(n, w))
            b.right_clicked.connect(lambda n=name: self.shortcut_request.emit(n))
            lay.addWidget(b)
            self.buttons[name] = b
        lay.addStretch(1)
        self.setFixedWidth(50)

    def show_state(self, active: set) -> None:
        for k in OBJECT_ACTIONS:
            self.buttons[k].setChecked(k in active)


GRID_VALUES = [("32nd", "Triple croche", "1/8"), ("16th", "Double croche", "1/4"), ("eighth", "Croche", "1/2"),
               ("quarter", "Noire", "1"), ("half", "Blanche", "2"), ("whole", "Ronde", "4")]


class SelectionBar(QWidget):
    """Bottom bar: current selection, rhythmic grid (like Dorico: step of the input cursor and
    of Alt+Shift+←/→) and zoom of the recognised score."""
    grid_changed = Signal(str)
    zoom_changed = Signal(int)
    layout_changed = Signal(str)  # "stacked" (original on top) or "side" (original on the left)
    zoom_button = Signal(str)     # "out", "in", "fit" (click)
    zoom_button_right = Signal(str)  # right-click: set the shortcut

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QComboBox, QHBoxLayout, QSlider
        c = _c()
        self.setObjectName("selbar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(f"QWidget#selbar{{background:{c['label_bg']};}} QLabel{{color:{c['label_fg']};}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 2, 8, 2)
        lay.setSpacing(8)
        self.label = QLabel()
        self.label.setTextFormat(Qt.RichText)
        self.label.setMinimumWidth(100)
        from PySide6.QtWidgets import QSizePolicy
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        import os as _os
        old_ = bool(_os.environ.get("PS_OLDBAR"))
        if old_:
            lay.addWidget(QLabel("Grille :"))
        self.grid = QComboBox()
        gcol = self.grid.palette().text().color().name()   # (list text colour)
        for key, label, _ in GRID_VALUES:
            ic = None if old_ else icon(key, gcol)
            if ic is not None:
                # note value (like the durations palette); the name as a tooltip
                self.grid.addItem(ic, "", key)
                self.grid.setItemData(self.grid.count() - 1, f"Grille : {label.lower()}", Qt.ToolTipRole)
            else:
                self.grid.addItem(label, key)
        if not old_:
            self.grid.setIconSize(QSize(22, 22))
            self.grid.setMinimumWidth(58)
        self.grid.setToolTip("Grille rythmique : avance du curseur de saisie (→ en mode insertion) et valeur dont "
                             "Alt+Maj+→ / Alt+Maj+← allongent ou raccourcissent les notes (Alt+[ / Alt+] : grille "
                             "plus fine / plus large)")
        self.grid.setFocusPolicy(Qt.NoFocus)
        self.grid.currentIndexChanged.connect(lambda _i: self.grid_changed.emit(self.grid.currentData()))
        lay.addWidget(self.grid)
        lay.addSpacing(10)
        lay.addWidget(self.label, 1)
        lay.addSpacing(10)
        # display options of the mode (Show: full score / part, focus): inserted here
        self._lay = lay
        self._extra = lay.count()
        lay.addWidget(QLabel("Zoom :"))
        from .icons import svg_icon as _svg
        fgc = c["label_fg"]

        def zbtn(key, body, tip):
            b = QToolButton()
            b.setIcon(_svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{fgc}" '
                           f'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{body}</svg>', 40))
            b.setIconSize(QSize(18, 18))
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(tip + " (clic droit : raccourci clavier)")
            b.setStyleSheet("QToolButton{border:1px solid transparent;border-radius:3px;padding:1px;}"
                            "QToolButton:hover{background:rgba(128,128,128,50);}")
            b.clicked.connect(lambda _=False, k=key: self.zoom_button.emit(k))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _p, k=key: self.zoom_button_right.emit(k))
            return b
        lay.addWidget(zbtn("out", '<circle cx="11" cy="11" r="7"/><path d="M8 11h6M16.5 16.5L21 21"/>',
                           "Réduire la partition"))
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(15, 120)  # 200 % at most
        self.zoom.setFixedWidth(140)
        self.zoom.setFocusPolicy(Qt.NoFocus)
        self.zoom.setToolTip("Zoom de la partition reconnue (Ctrl++ / Ctrl+-)")
        self.zoom_label = QLabel("100 %")
        self.zoom_label.setMinimumWidth(42)
        self.zoom.valueChanged.connect(self._zoom_moved)
        lay.addWidget(self.zoom)
        lay.addWidget(zbtn("in", '<circle cx="11" cy="11" r="7"/><path d="M8 11h6M11 8v6M16.5 16.5L21 21"/>',
                           "Agrandir la partition"))
        lay.addWidget(self.zoom_label)
        lay.addWidget(zbtn("fit", '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><rect x="8" y="8" width="8" '
                                  'height="8" rx="1"/>', "Afficher toute la page reconnue"))
        self._after_zoom = lay.count()   # ("enlarged score" button: just to the right of the zoom)
        # layout: original above the recognised score, or on the left
        from PySide6.QtWidgets import QButtonGroup as _BG
        from .icons import svg_icon
        fg = c["label_fg"]

        def lay_icon(side):
            r = ('<rect x="2" y="3" width="9" height="18" rx="1.5"/><rect x="13" y="3" width="9" height="18" rx="1.5"/>'
                 if side else
                 '<rect x="3" y="2" width="18" height="9" rx="1.5"/><rect x="3" y="13" width="18" height="9" rx="1.5"/>')
            return svg_icon(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
                            f'stroke="{fg}" stroke-width="1.8">{r}</svg>', 40)
        self.layout_group = _BG(self)
        self.layout_buttons = {}
        for key, side, tip in (("stacked", False, "Original en haut, partition reconnue en bas"),
                               ("side", True, "Original à gauche, partition reconnue à droite")):
            b = QToolButton()
            b.setIcon(lay_icon(side))
            b.setIconSize(QSize(18, 18))
            b.setCheckable(True)
            b.setAutoRaise(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(tip)
            b.setStyleSheet("QToolButton{border:1px solid transparent;border-radius:3px;padding:1px;}"
                            "QToolButton:checked{background:rgba(128,128,128,90);}"
                            "QToolButton:hover{background:rgba(128,128,128,50);}")
            b.clicked.connect(lambda _=False, k=key: self.layout_changed.emit(k))
            self.layout_group.addButton(b)
            self.layout_buttons[key] = b
            lay.addWidget(b)
        self.layout_buttons["stacked"].setChecked(True)
        self._html = ""
        self.set_info("")

    def add_bar_widget(self, w):
        self._lay.insertWidget(self._extra, w)
        self._extra += 1
        self._after_zoom += 1

    def add_after_zoom(self, w):
        """Widget placed just to the right of the zoom controls."""
        self._lay.insertWidget(self._after_zoom, w)
        self._after_zoom += 1

    def _zoom_moved(self, v):
        self.zoom_label.setText(f"{round(v * 100 / 60)} %")
        if not getattr(self, "_quiet", False):
            self.zoom_changed.emit(int(v))

    def set_zoom(self, v: int):
        self._quiet = True
        self.zoom.setValue(int(v))
        self.zoom_label.setText(f"{round(int(v) * 100 / 60)} %")
        self._quiet = False

    def set_layout(self, key: str):
        b = self.layout_buttons.get(key)
        if b is not None:
            b.setChecked(True)

    def set_grid(self, key: str):
        k = self.grid.findData(key)
        if k >= 0:
            self.grid.setCurrentIndex(k)

    def grid_value(self) -> str:
        return self.grid.currentData() or "eighth"

    def step_grid(self, d: int):
        k = max(0, min(self.grid.count() - 1, self.grid.currentIndex() + d))
        self.grid.setCurrentIndex(k)

    def set_summary(self, text: str):  # old band: no longer shown
        pass

    def set_info(self, html: str):
        self._html = html
        import os as _os
        hint = ("<i>Clic : note ; Ctrl+clic, Maj+clic : plusieurs ; double-clic : mesure ; glisser dans "
                "le vide : déplacer la partition ; N : mode insertion ; F1 : aide</i>")
        # (lightening: no more permanent help line; it stays as a tooltip)
        txt = (html or ("" if not _os.environ.get("PS_OLDBAR") else hint)).replace("<br>", " — ")
        self.label.setText(txt)
        self.label.setToolTip(txt or hint.replace("<i>", "").replace("</i>", ""))
