"""Instrument window: name, dictionary instrument, keys of the instrument in the piece and key signature.

The keys in which the instrument can be written are shown as buttons (horn in B♭ alto … B♭ basso,
clarinet in B♭, A, C…): a click adds or removes a key; the starting key is chosen in the list of
the keys kept, which also says how each one sounds. Being written without a key signature is a
setting of the whole instrument. An instrument that is not in the dictionary is described in the
window (family, key, octave) and can be kept in the user's instruments for the next projects.

The "Sound" card (recognised score only) sets the playback of the part: SoundFont program (automatic:
from the instrument), programs for pizz. and with a mute, volume and pan, with an audition button.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLayout, QLineEdit, QPushButton, QRadioButton,
                               QScrollArea, QSizePolicy, QSlider, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from .. import dictionaries as dic
from ..i18n import tr
from ..theme import accent, colors

CUSTOM = "__custom__"
FAMILIES = ["woodwinds", "brass", "percussion", "keyboards", "strings", "voices"]
OCTAVES = [(-2, "2 plus bas"), (-1, "1 plus bas"), (0, "telle quelle"), (1, "1 plus haut")]


class FlowLayout(QLayout):
    """Buttons placed in rows, going to the next row when the width is used up."""

    def __init__(self, parent=None, spacing=8):
        super().__init__(parent)
        self._items = []
        self._sp = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802
        return Qt.Orientations(0)

    def hasHeightForWidth(self):  # noqa: N802
        return True

    def heightForWidth(self, w):  # noqa: N802
        return self._place(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):  # noqa: N802
        super().setGeometry(rect)
        self._place(rect, False)

    def sizeHint(self):  # noqa: N802
        return QSize(560, self.heightForWidth(560))   # (the window is about 760 px wide)

    def minimumSize(self):  # noqa: N802
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        return s

    def _place(self, rect, test):
        x, y, line = rect.x(), rect.y(), 0
        for it in self._items:
            if it.widget() is not None and not it.widget().isVisibleTo(it.widget().parentWidget()):
                continue
            hint = it.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x, y, line = rect.x(), y + line + self._sp, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self._sp
            line = max(line, hint.height())
        return y + line - rect.y()


def tone_label(key: str, octave: int, among=()) -> str:
    """Name of a key of the instrument: "Fa", "Si♭ aigu" / "Si♭ grave" when the list has the key twice,
    "Do (1 octave plus bas)" for a key outside the list."""
    from ..i18n_instruments import ui_key
    name = ui_key(key)
    same = sorted({o for k, o in among if k == key})
    if len(same) > 1 and octave in same:
        return f"{name} {tr('aigu') if octave == same[-1] else tr('grave')}"
    if among and (key, octave) not in among and octave:
        return f"{name} ({tr('octave')} {octave:+d})"
    return name


def sounds_text(key: str, octave: int) -> str:
    from .layout_dialogs import describe_transposition
    c, _ = dic.transposition_of(key, octave)
    return tr(describe_transposition(c))


def _chip(text: str, checkable=True) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setCheckable(checkable)
    b.setCursor(Qt.PointingHandCursor)
    b.setObjectName("chip")
    b.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return b


def _segmented(labels):
    """Joined buttons, one checked."""
    w = QWidget()
    w.setObjectName("seg")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    grp = QButtonGroup(w)
    grp.setExclusive(True)
    btns = []
    for k, lab in enumerate(labels):
        b = QToolButton()
        b.setText(lab)
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setObjectName("segfirst" if k == 0 else ("seglast" if k == len(labels) - 1 else "segmid"))
        grp.addButton(b, k)
        h.addWidget(b)
        btns.append(b)
    h.addStretch(1)
    return w, grp, btns


def _card(title: str):
    f = QFrame()
    f.setObjectName("card")
    v = QVBoxLayout(f)
    v.setContentsMargins(16, 12, 16, 14)
    v.setSpacing(8)
    head = QHBoxLayout()
    t = QLabel(title.upper())
    t.setObjectName("cardtitle")
    head.addWidget(t)
    head.addStretch(1)
    v.addLayout(head)
    return f, v, head, t


class InstrumentDialog(QDialog):
    def __init__(self, parent, name: str, chromatic: int, diatonic: int, label: str = "",
                 tones: list | None = None, no_key: bool = False, sound: dict | None = None, part=None,
                 preview=None, preset_names: dict | None = None, create: bool = False):
        """create: instrument in no list, only its name, family, key and octave are asked."""
        super().__init__(parent)
        self.create = create
        self.sound = dict(sound) if sound is not None else None
        self._part = part
        self._preview = preview
        self._preset_names = dict(preset_names or {})
        self.setWindowTitle("Instrument")
        self.setMinimumWidth(720)
        self._name0 = name
        c = colors()
        acc = accent()
        self.setStyleSheet(
            f"QFrame#card{{background:{c['panel']};border:1px solid {c['border']};border-radius:10px;}}"
            f"QLabel#cardtitle{{color:{c['dim']};font-size:11px;font-weight:700;letter-spacing:1px;}}"
            f"QLabel#title{{font-size:20px;font-weight:700;}}"
            f"QLabel#sub, QLabel#note{{color:{c['dim']};}}"
            f"QLabel#warn{{background:rgba(224,122,31,0.14);border:1px solid rgba(224,122,31,0.55);"
            f"border-radius:8px;padding:8px 12px;}}"
            f"QLabel#summary{{background:{c['base']};border-radius:8px;padding:8px 12px;}}"
            f"QLabel#start{{color:#ffffff;background:{acc};border-radius:8px;padding:1px 7px;font-size:11px;}}"
            f"QToolButton#chip{{background:{c['base']};border:1px solid {c['border']};border-radius:15px;"
            f"padding:5px 13px;font-weight:600;min-width:34px;}}"
            f"QToolButton#chip:hover{{border-color:{acc};}}"
            f"QToolButton#chip:checked{{background:{acc};border-color:{acc};color:#ffffff;}}"
            f"QToolButton#segfirst, QToolButton#segmid, QToolButton#seglast{{background:{c['base']};"
            f"border:1px solid {c['border']};padding:5px 12px;}}"
            "QToolButton#segfirst{border-top-left-radius:6px;border-bottom-left-radius:6px;}"
            "QToolButton#seglast{border-top-right-radius:6px;border-bottom-right-radius:6px;}"
            "QToolButton#segmid, QToolButton#seglast{border-left:0;}"
            f"QToolButton#segfirst:checked, QToolButton#segmid:checked, QToolButton#seglast:checked"
            f"{{background:{acc};border-color:{acc};color:#ffffff;}}"
            f"QToolButton#link{{border:0;background:transparent;color:{acc};}}"
            f"QToolButton#link:hover{{text-decoration:underline;}}")
        self.instruments = dic.load().get("instruments", [])
        # current key and octave, from the transposition
        cur = next(((t, o) for t in dic.TRANSPOSING_KEYS for o in range(-3, 4)
                    if dic.transposition_of(t, o) == (chromatic, diatonic)), ("C", 0))
        given = [(t.get("key", "C"), int(t.get("octave", 0) or 0)) for t in (tones or []) if isinstance(t, dict)]
        self.start = given[0] if given else cur
        if given and dic.transposition_of(*self.start) != (chromatic, diatonic):
            self.start = cur
        self.selected = [self.start] + [t for t in given[1:] if t != self.start]
        self.extras: list = []    # keys added with "Other key…" (outside the instrument's list)
        self.no_key = bool(no_key) or any(t.get("no_key") for t in (tones or []) if isinstance(t, dict))

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(22, 16, 22, 12)
        lay.setSpacing(12)
        scroll.setWidget(body)
        self._tabs = None
        if sound is not None:
            # recognised score: playback settings in a second tab (the window stays within the screen)
            self._tabs = QTabWidget()
            self._tabs.setDocumentMode(True)
            self._tabs.addTab(scroll, tr("Instrument"))
            outer.addWidget(self._tabs, 1)
        else:
            outer.addWidget(scroll, 1)

        # header: family colour, name, family
        head = QHBoxLayout()
        self.badge = QLabel()
        self.badge.setFixedSize(44, 44)
        self.badge.setAlignment(Qt.AlignCenter)
        head.addWidget(self.badge)
        tl = QVBoxLayout()
        tl.setSpacing(0)
        self.title = QLabel(name or tr("Instrument"))
        self.title.setObjectName("title")
        self.sub = QLabel("")
        self.sub.setObjectName("sub")
        tl.addWidget(self.title)
        tl.addWidget(self.sub)
        head.addLayout(tl, 1)
        lay.addLayout(head)
        self.warn = QLabel("")
        self.warn.setObjectName("warn")
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)

        # ---- instrument
        card, v, _, _ = _card(tr("Instrument"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.setColumnMinimumWidth(0, 140)
        from .instrument_picker import InstrumentCombo
        from ..i18n_instruments import ui_name
        self.ins_box = InstrumentCombo()
        for ins in self.instruments:
            self.ins_box.addItem(ui_name(ins["name"]), ins)
        self.ins_box.addItem(tr("Autre instrument (personnalisé)"), CUSTOM)
        self.name_le = QLineEdit(name)
        self.label_le = QLineEdit(label or "")
        self.label_le.setPlaceholderText("facultatif : personnage, rôle, soliste…")
        self.label_le.setToolTip("Libellé affiché devant la portée et exporté à la place du nom de l'instrument "
                                 "(personnage d'opéra, rôle, soliste…). L'instrument reste celui choisi ci-dessus "
                                 "(transposition, tessiture, règles).")
        for r, (lab, w) in enumerate((("Instrument", self.ins_box), ("Nom affiché", self.name_le),
                                      ("Libellé de rôle", self.label_le))):
            lb_ = QLabel(tr("Nom") if create else tr(lab))
            g.addWidget(lb_, r, 0)
            g.addWidget(w, r, 1)
            if create and w is not self.name_le:
                lb_.hide()
                w.hide()
        v.addLayout(g)
        lay.addWidget(card)

        # ---- custom instrument
        self.custom_card, v, _, _ = _card(tr("Instrument personnalisé"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)
        g.setColumnMinimumWidth(0, 140)
        from ..i18n_instruments import ui_family, ui_key
        fam_w = QWidget()
        fl = FlowLayout(fam_w)
        self.fam_grp = QButtonGroup(self)
        self.fam_btns = {}
        for f in FAMILIES:
            b = _chip(ui_family(f))
            self.fam_grp.addButton(b)
            fl.addWidget(b)
            self.fam_btns[f] = b
        key_w = QWidget()
        kl = FlowLayout(key_w)
        self.key_grp = QButtonGroup(self)
        self.key_btns = {}
        for k in dic.KEY_ORDER:
            b = _chip(ui_key(k))
            self.key_grp.addButton(b)
            kl.addWidget(b)
            self.key_btns[k] = b
        oct_w, self.oct_grp, self.oct_btns = _segmented([tr(t) for _, t in OCTAVES])
        self.summary = QLabel("")
        self.summary.setObjectName("summary")
        self.keep = QCheckBox("Garder cet instrument dans mes instruments (projets suivants)")
        self.keep.setChecked(True)
        g.addWidget(QLabel(tr("Famille")), 0, 0, Qt.AlignTop)
        g.addWidget(fam_w, 0, 1)
        g.addWidget(QLabel(tr("Instrument en")), 1, 0, Qt.AlignTop)
        g.addWidget(key_w, 1, 1)
        g.addWidget(QLabel(tr("Octave")), 2, 0)
        g.addWidget(oct_w, 2, 1)
        v.addLayout(g)
        v.addWidget(self.summary)
        v.addWidget(self.keep)
        if create:
            self.keep.hide()    # (always kept: this is how the following pages recognise it)
        lay.addWidget(self.custom_card)

        # ---- keys in the piece
        card, v, hh, self.tones_title = _card(tr("Tons dans la pièce"))
        other = QToolButton()
        other.setObjectName("link")
        other.setText(tr("Autre ton…"))
        other.setCursor(Qt.PointingHandCursor)
        other.setToolTip("Ajouter un ton qui n'est pas dans la liste de l'instrument")
        other.clicked.connect(self._add_other)
        hh.addWidget(other)
        self.chips_w = QWidget()
        self.chips = FlowLayout(self.chips_w)
        v.addWidget(self.chips_w)
        n = QLabel("Un clic ajoute ou retire un ton. Le ton de départ se choisit dans la liste ci-dessous.")
        n.setObjectName("note")
        n.setWordWrap(True)
        v.addWidget(n)
        self.table_w = QWidget()
        self.table = QGridLayout(self.table_w)
        self.table.setContentsMargins(0, 4, 0, 4)
        self.table.setHorizontalSpacing(18)
        self.table.setVerticalSpacing(6)
        v.addWidget(self.table_w)
        arm = QHBoxLayout()
        lab = QLabel(tr("Armure"))
        lab.setMinimumWidth(140)
        arm.addWidget(lab)
        seg, self.key_sig_grp, _ = _segmented([tr("Avec armure"), tr("Toujours sans armure")])
        self.key_sig_grp.button(1 if self.no_key else 0).setChecked(True)
        seg.setToolTip("Cors, trompettes et autres cuivres écrits sans altération à la clé : la tonalité reste "
                       "prise en compte, mais toutes les altérations sont écrites devant les notes, dans toute la "
                       "pièce et quel que soit le ton.")
        arm.addWidget(seg, 1)
        v.addLayout(arm)
        n2 = QLabel("L'armure vaut pour l'instrument dans toute la pièce, quel que soit le ton. Le changement "
                    "de ton se place sur une mesure : palette des armures ▸ « Changement de ton d'instrument ».")
        n2.setObjectName("note")
        n2.setWordWrap(True)
        v.addWidget(n2)
        lay.addWidget(card)
        card.setVisible(not create)
        if self.sound is not None:
            if self._tabs is not None:
                s_scroll = QScrollArea()
                s_scroll.setWidgetResizable(True)
                s_scroll.setFrameShape(QFrame.NoFrame)
                s_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
                s_body = QWidget()
                s_lay = QVBoxLayout(s_body)
                s_lay.setContentsMargins(22, 16, 22, 12)
                s_lay.setSpacing(12)
                self._build_sound(s_lay)
                s_lay.addStretch(1)
                s_scroll.setWidget(s_body)
                self._tabs.addTab(s_scroll, tr("Lecture audio"))
            else:
                self._build_sound(lay)
        lay.addStretch(1)

        foot = QFrame()
        foot.setObjectName("foot")
        fh = QHBoxLayout(foot)
        fh.setContentsMargins(22, 10, 22, 12)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        fh.addWidget(bb)
        outer.addWidget(foot)

        # ---- starting state
        match = dic.match_instrument(name)[0] if name and not create else None
        idx = -1
        if match is not None:
            idx = next((k for k in range(self.ins_box.count())
                        if isinstance(self.ins_box.itemData(k), dict)
                        and self.ins_box.itemData(k).get("name") == match["name"]), -1)
        self.unknown = idx < 0 and not create
        self.ins_box.setCurrentIndex(idx if idx >= 0 else self.ins_box.count() - 1)
        self._custom_base = cur
        fam0 = (match or {}).get("family") or "brass"
        self.fam_btns.get(fam0, self.fam_btns["brass"]).setChecked(True)
        self._set_custom_base(cur, rebuild=False)
        for t in self.selected:
            if t not in self._available():
                self.extras.append(t)
        self.ins_box.currentIndexChanged.connect(self._instrument_changed)
        self.key_grp.buttonClicked.connect(lambda _b: self._custom_changed())
        self.oct_grp.buttonClicked.connect(lambda _b: self._custom_changed())
        self.fam_grp.buttonClicked.connect(lambda _b: self._update_head())
        self.name_le.textChanged.connect(lambda _t: self._update_head())
        self._refresh()
        self._scroll = scroll
        self._body = body

    # ------------------------------------------------------------ sound
    def _program_combo(self, auto_text: str, value: int) -> QComboBox:
        from ..playback import GM_NAMES
        cb = QComboBox()
        cb.addItem(auto_text, -1)
        for p in range(128):
            cb.addItem(f"{p + 1:3d}  {self._preset_names.get(p) or GM_NAMES[p]}", p)
        cb.setMaxVisibleItems(20)
        k = cb.findData(int(value))
        cb.setCurrentIndex(k if k >= 0 else 0)
        return cb

    def _build_sound(self, lay):
        from .. import playback as PB
        snd = PB.sound_of(type("P", (), {"sound": self.sound})())
        card, v, _, _ = _card(tr("Son"))
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(8)
        g.setColumnMinimumWidth(0, 140)
        part = self._part
        auto = PB.auto_program(part) if part is not None else 0
        drums = PB.unpitched(part) if part is not None else False
        names = self._preset_names
        auto_name = names.get(auto) or PB.GM_NAMES[auto]
        self.prog_box = self._program_combo(tr("Automatique (d'après l'instrument) : #").replace("#", auto_name),
                                            snd["program"])
        self.pizz_box = self._program_combo(tr("Automatique"), snd["pizz_program"])
        self.pizz_box.setToolTip("Son joué après « pizz. » (jusqu'à « arco ») ; automatique : Pizzicato Strings "
                                 "pour les cordes, sinon le son de l'instrument")
        self.mute_box = self._program_combo(tr("Automatique"), snd["mute_program"])
        self.mute_box.setToolTip("Son joué avec la sourdine (« con sord. », « sourdine »… jusqu'à « senza sord. ») ; "
                                 "automatique : Muted Trumpet pour les trompettes, sinon le son de l'instrument, "
                                 "plus doux")
        self.vol_sl = QSlider(Qt.Horizontal)
        self.vol_sl.setRange(0, 127)
        self.vol_sl.setValue(int(snd["volume"]))
        self.pan_sl = QSlider(Qt.Horizontal)
        self.pan_sl.setRange(-64, 63)
        self.pan_sl.setValue(int(snd["pan"]))
        self.pan_sl.setToolTip("Panoramique : à gauche, au centre (double-clic), à droite")
        self.pan_sl.mouseDoubleClickEvent = lambda _e: self.pan_sl.setValue(0)
        rows = [("Son", self.prog_box), ("Son en pizz.", self.pizz_box), ("Son avec sourdine", self.mute_box),
                ("Volume", self.vol_sl), ("Panoramique", self.pan_sl)]
        if drums:
            rows = rows[3:]
            note = QLabel("Percussion sans hauteur : kit de batterie General MIDI (le son vient du nom de "
                          "l'instrument : grosse caisse, caisse claire, cymbales…).")
            note.setObjectName("note")
            note.setWordWrap(True)
            v.addWidget(note)
        for r, (lab, w) in enumerate(rows):
            g.addWidget(QLabel(tr(lab)), r, 0)
            g.addWidget(w, r, 1)
        v.addLayout(g)
        hb = QHBoxLayout()
        listen = QPushButton(tr("Écouter"))
        listen.setToolTip("Joue quelques notes avec ce son")
        listen.clicked.connect(self._listen)
        listen.setEnabled(self._preview is not None)
        hb.addWidget(listen)
        hb.addStretch(1)
        v.addLayout(hb)
        n = QLabel("Ces réglages servent à la lecture audio et à l'export MIDI ; le volume, le panoramique, "
                   "le muet et le solo se règlent aussi dans le mixer.")
        n.setObjectName("note")
        n.setWordWrap(True)
        v.addWidget(n)
        lay.addWidget(card)

    def sound_result(self) -> dict | None:
        """Sound settings chosen (only what differs from the defaults), None without the Sound card."""
        if self.sound is None:
            return None
        from ..playback import SOUND_DEFAULTS
        snd = dict(self.sound)
        if hasattr(self, "prog_box"):
            snd.update({"program": int(self.prog_box.currentData()), "pizz_program": int(self.pizz_box.currentData()),
                        "mute_program": int(self.mute_box.currentData()), "volume": self.vol_sl.value(),
                        "pan": self.pan_sl.value()})
        return {k: v for k, v in snd.items() if SOUND_DEFAULTS.get(k) != v}

    def _listen(self):
        if self._preview is not None:
            self._preview(self.sound_result() or {})

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        # tall enough to show everything without scrolling (within the screen)
        geo = self.screen().availableGeometry() if self.screen() else None
        scr = geo.height() if geo is not None else 900
        want = self._body.sizeHint().height() + 70 + (40 if getattr(self, "_tabs", None) is not None else 0)
        self.resize(max(self.width(), 760), min(max(want, 480), scr - 60))
        if geo is not None:
            # whole window on the screen (its bottom with the OK button was out of view)
            fr = self.frameGeometry()
            x = min(max(fr.x(), geo.x()), geo.right() - fr.width())
            y = min(max(fr.y(), geo.y()), geo.bottom() - fr.height())
            if (x, y) != (fr.x(), fr.y()):
                self.move(x, y)

    # ------------------------------------------------------------ state
    def _ins(self):
        d = self.ins_box.currentData()
        return d if isinstance(d, dict) else None

    def accept(self):
        if self.create:
            name = self.name_le.text().strip()
            if not name:
                self.name_le.setFocus()
                return
            if _known(name):
                self.warn.setText(tr("« # » est déjà dans la liste des instruments : choisissez-le, ou donnez un autre "
                                     "nom.").replace("#", dic.parse_label(name)[0] or name, 1))
                self.warn.setVisible(True)
                return
        super().accept()

    def is_custom(self) -> bool:
        return self.ins_box.currentData() == CUSTOM

    def _available(self) -> list:
        """Keys offered as buttons: those of the instrument (or the key of the custom instrument)."""
        if self.is_custom():
            base = [self._custom_base]
        else:
            base = dic.instrument_tones(self._ins())
        out = list(base)
        for t in self.extras + self.selected:
            if t not in out:
                out.append(t)
        return sorted(out, key=lambda t: -dic.transposition_of(*t)[0])

    def _set_custom_base(self, tone, rebuild=True):
        self._custom_base = tone
        k, o = tone
        if k in self.key_btns:
            self.key_btns[k].setChecked(True)
        for (ov, _), b in zip(OCTAVES, self.oct_btns):
            b.setChecked(ov == o)
        if not any(b.isChecked() for b in self.oct_btns):
            self.oct_btns[2].setChecked(True)
        if rebuild:
            self._refresh()

    def _custom_changed(self):
        k = next((k for k, b in self.key_btns.items() if b.isChecked()), "C")
        o = next((ov for (ov, _), b in zip(OCTAVES, self.oct_btns) if b.isChecked()), 0)
        old = self._custom_base
        self._custom_base = (k, o)
        # the instrument's key is its starting key
        self.selected = [(k, o)] + [t for t in self.selected if t not in (old, (k, o))]
        self.start = (k, o)
        self._refresh()

    def _instrument_changed(self, _i=None):
        ins = self._ins()
        if ins is not None:
            t = (ins.get("key", "C") or "C", int(ins.get("octave", 0) or 0))
            self.selected, self.start, self.extras = [t], t, []
            cur = self.name_le.text().strip()
            if not cur or cur == self._name0:
                num = " ".join(str(n) for n in dic.parse_label(self._name0)[2]) if self._name0 else ""
                if self._name0.startswith("Portée "):
                    num = ""   # ("Portée 8": rank of a staff without a name, not a section number)
                self.name_le.setText(f"{dic.display_name(ins['name'])} {num}".strip())
            fam = ins.get("family")
            if fam in self.fam_btns:
                self.fam_btns[fam].setChecked(True)
        else:
            self.selected = [self._custom_base] + [t for t in self.selected if t != self._custom_base]
            self.start = self._custom_base
        self._refresh()

    def _toggle(self, tone, on):
        if on and tone not in self.selected:
            self.selected.append(tone)
        elif not on and tone in self.selected:
            if len(self.selected) == 1:
                self._refresh()   # at least one key: the button stays checked
                return
            self.selected.remove(tone)
            if self.start == tone:
                self.start = self.selected[0]
        self._refresh()

    def _add_other(self):
        from .dialogs import _pick_tone
        r = _pick_tone(self, self.start[0], self.start[1])
        if not r:
            return
        t = (r[0], int(r[1]))
        if t not in self._available():
            self.extras.append(t)
        if t not in self.selected:
            self.selected.append(t)
        self._refresh()

    def _set_start(self, tone):
        self.start = tone
        if self.is_custom():
            self._set_custom_base(tone, rebuild=False)
        self._refresh_table()
        self._update_head()

    # ------------------------------------------------------------ display
    def _update_head(self):
        from .system_instruments import FAMILY_COLORS, OTHER
        from ..i18n_instruments import ui_family, ui_name
        ins = self._ins()
        fam = (ins or {}).get("family") if not self.is_custom() else \
            next((f for f, b in self.fam_btns.items() if b.isChecked()), "")
        col = FAMILY_COLORS.get(fam, OTHER)
        nm = self.name_le.text().strip() or self._name0 or tr("Instrument")
        self.title.setText(nm)
        letter = (nm[:1] or "?").upper()
        self.badge.setText(letter)
        self.badge.setStyleSheet(f"background:{col};color:#ffffff;border-radius:11px;font-size:20px;"
                                 "font-weight:700;")
        bits = [ui_family(fam)] if fam else []
        bits.append(tr("Instrument personnalisé") if self.is_custom() else ui_name(ins["name"]) if ins else "")
        self.sub.setText(" · ".join(b for b in bits if b))
        unknown_custom = self.is_custom() and self.unknown
        if unknown_custom:
            self.warn.setText(tr("« # » n'est pas dans le dictionnaire des instruments : décrivez-le ci-dessous. "
                                 "Gardé dans vos instruments, il sera reconnu dans les projets suivants.")
                              .replace("#", nm, 1))
        self.warn.setVisible(unknown_custom)
        if self.is_custom():
            c0 = dic.transposition_of(*self._custom_base)[0]
            self.summary.setText("" + (tr("L'écrit sonne tel qu'il est écrit (sons réels).") if c0 == 0 else
                                          tr("L'écrit") + " " + sounds_text(*self._custom_base) + "."))
            self.tones_title.setText(tr("Tons dans la pièce").upper())
        else:
            self.tones_title.setText(tr("Tons dans la pièce").upper())

    def _refresh(self):
        self.custom_card.setVisible(self.is_custom())
        if self.start not in self.selected:
            self.selected.insert(0, self.start)
        while self.chips.count():
            it = self.chips.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
        avail = self._available()
        for t in avail:
            b = _chip(tone_label(*t, among=avail))
            b.setParent(self.chips_w)
            b.setChecked(t in self.selected)
            b.setToolTip(sounds_text(*t))
            b.toggled.connect(lambda on, t=t: self._toggle(t, on))
            self.chips.addWidget(b)
            b.show()
        self.chips_w.updateGeometry()
        self._refresh_table()
        self._update_head()

    def _refresh_table(self):
        while self.table.count():
            it = self.table.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
        avail = self._available()
        heads = (tr("Ton"), tr("Ton de départ"), tr("Son réel"))
        for col, h in enumerate(heads):
            lab = QLabel(h)
            lab.setObjectName("note")
            self.table.addWidget(lab, 0, col)
        grp = QButtonGroup(self.table_w)
        order = [t for t in avail if t in self.selected]
        for r, t in enumerate(order, start=1):
            nm = QLabel(f"<b>{tone_label(*t, among=avail)}</b>")
            self.table.addWidget(nm, r, 0)
            cell = QWidget()
            ch = QHBoxLayout(cell)
            ch.setContentsMargins(0, 0, 0, 0)
            rb = QRadioButton()
            grp.addButton(rb)
            rb.setChecked(t == self.start)
            rb.toggled.connect(lambda on, t=t: on and self._set_start(t))
            ch.addWidget(rb)
            if t == self.start:
                tag = QLabel(tr("début"))
                tag.setObjectName("start")
                ch.addWidget(tag)
            ch.addStretch(1)
            self.table.addWidget(cell, r, 1)
            self.table.addWidget(QLabel(sounds_text(*t)), r, 2)
        self.table.setColumnStretch(2, 1)

    # ------------------------------------------------------------ result
    def result_tuple(self):
        name = self.name_le.text().strip() or self._name0
        c, d = dic.transposition_of(*self.start)
        avail = self._available()
        order = [self.start] + [t for t in avail if t in self.selected and t != self.start]
        out = [{"key": k, "octave": int(o)} for k, o in order]
        no_key = self.key_sig_grp.checkedId() == 1
        if len(out) == 1:
            out = []   # a single key: nothing to keep
        if self.is_custom() and self.keep.isChecked() and name:
            self._save_custom(name)
        return name, c, d, self.label_le.text().strip(), out, no_key

    def _save_custom(self, name: str):
        """Custom instrument added to the user's dictionary (recognised by its name afterwards)."""
        base = (dic.parse_label(name)[0] or name).strip()
        d = dic.load()
        ins = list(d.get("instruments", []))
        if _known(name):
            return
        fam = next((f for f, b in self.fam_btns.items() if b.isChecked()), "brass")
        key, octv = self._custom_base
        extra = [[k, o] for k, o in self.selected if (k, o) != (key, octv)]
        ins.append({"name": base, "aliases": [], "family": fam, "key": key, "octave": int(octv),
                    "clef": "G", "variants": {}, "tones": extra, "custom": True})
        d = dict(d)
        d["instruments"] = ins
        try:
            dic.save(d)
        except OSError:
            pass


def _known(name: str) -> bool:
    """The dictionary already has an instrument of this name (its number left aside)."""
    base = (dic.parse_label(name)[0] or name).strip().lower()
    return any(x.get("name", "").lower() == base or dic.display_name(x.get("name", "")).lower() == base
               for x in dic.load().get("instruments", []) if isinstance(x, dict))


def create_instrument(parent, name: str = "") -> str:
    """Small window that describes an instrument in no list. Returns its name (with its number), "" if given up."""
    dlg = InstrumentDialog(parent, name, 0, 0, create=True)
    dlg.setWindowTitle(tr("Créer un instrument"))
    dlg.setMinimumWidth(640)
    dlg.resize(680, 580)
    dlg.name_le.setFocus()
    if dlg.exec() != QDialog.Accepted:
        return ""
    return dlg.result_tuple()[0]


def ask_part(parent, name: str, chromatic: int, diatonic: int, label: str = "", tones: list | None = None,
             no_key: bool = False, sound: dict | None = None, part=None, preview=None,
             preset_names: dict | None = None):
    """Instrument window. Returns (name, semitones, steps, label, tones, no_key) or None; tones:
    [{"key", "octave"}], the starting key first ([] for a single key). sound (recognised score): sound
    settings of the part, replaced in place by those chosen (Sound card)."""
    dlg = InstrumentDialog(parent, name, chromatic, diatonic, label, tones, no_key, sound, part, preview,
                           preset_names)
    if dlg.exec() != QDialog.Accepted:
        return None
    if sound is not None:
        new = dlg.sound_result() or {}
        sound.clear()
        sound.update(new)
    return dlg.result_tuple()
