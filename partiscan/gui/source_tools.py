"""Source mode: image preparation tools, like a drawing program.

- ToolStrip: vertical toolbar (hand, crop, straighten, eraser, line);
- PrepPanel: settings panel (automatic, resolution, deskewing, cropping, colours and
  contrast, cleaning, restoration, tools), applied to the displayed page, to the selected
  pages or to all pages;
- CanvasTools: mouse gestures on the image (frame, straightening line, eraser, line).
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QGraphicsView, QHBoxLayout,
                               QLabel, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QToolButton, QVBoxLayout,
                               QWidget)


def _c():
    from ..theme import colors
    return colors()


def _acc():
    from ..theme import accent
    return accent()


def _icon(body: str, color: str):
    from .icons import svg_icon
    return svg_icon(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
                    f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{body}</svg>', 48)


TOOL_ICONS = {
    "hand": '<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V12M11 11V4a1.5 1.5 0 0 1 3 0v7M14 11V5.5a1.5 1.5 0 0 1 3 0V13'
            'M17 9.5a1.5 1.5 0 0 1 3 0V15a6 6 0 0 1-6 6h-1.5a6 6 0 0 1-4.8-2.4L4.6 14.4a1.6 1.6 0 0 1 2.5-2L8 13.5"/>',
    "crop": '<path d="M6 2v14a2 2 0 0 0 2 2h14"/><path d="M18 22V8a2 2 0 0 0-2-2H2"/>',
    "deskew": '<path d="M3 17L21 7"/><path d="M3 21h18" stroke-dasharray="2 2.5"/><path d="M15 20.5a7 7 0 0 0-1.8-6"/>',
    "erase": '<path d="M7 21h10"/><path d="M5.5 14.5l8-8a2 2 0 0 1 2.8 0l3.2 3.2a2 2 0 0 1 0 2.8L12 20H8.3'
             'a2 2 0 0 1-1.4-.6l-1.4-1.4a2 2 0 0 1 0-2.8z"/><path d="M9.5 10.5l6 6"/>',
    "line": '<path d="M4 20L20 4"/><circle cx="4" cy="20" r="1.6"/><circle cx="20" cy="4" r="1.6"/>',
    "auto": '<path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8L19 13M17.8 6.2L19 5M3 21l9-9M12.2 6.2L11 5"/>',
    "orig": '<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v5h5"/>',
    "compare": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16"/><path d="M7 9l2 3-2 3"/>',
}
PAGE_ICONS = {
    "rotate": '<rect x="3.5" y="9" width="11" height="12" rx="1.5"/><path d="M9 4.5h4.5a5.5 5.5 0 0 1 5.5 5.5v3"/>'
              '<path d="M16.5 10.5L19 13l2.5-2.5"/>',
    "rot_left": '<path d="M3.5 12a8.5 8.5 0 1 0 2.8-6.3"/><path d="M3.5 3.5v5h5"/>',
    "rot_right": '<path d="M20.5 12a8.5 8.5 0 1 1-2.8-6.3"/><path d="M20.5 3.5v5h-5"/>',
    "rot_180": '<path d="M4.5 11a7.5 7.5 0 0 1 14-3.5"/><path d="M19.5 13a7.5 7.5 0 0 1-14 3.5"/>'
               '<path d="M19 3v5h-5"/><path d="M5 21v-5h5"/>',
    "split": '<circle cx="6" cy="6" r="2.8"/><circle cx="6" cy="18" r="2.8"/><path d="M8.2 7.8L20 19"/>'
             '<path d="M8.2 16.2L20 5"/>',
    "delete": '<path d="M4 7h16"/><path d="M9.5 7V4.5h5V7"/><path d="M6.5 7l1 13h9l1-13"/><path d="M10 11v5.5M14 11v5.5"/>',
}
TOOL_TIPS = {
    "hand": "Déplacer la page (glisser) — Ctrl+molette : zoom",
    "crop": "Recadrer : tracer le cadre à garder sur la page entière",
    "deskew": "Redresser : tracer un trait le long d'une ligne de portée ; la page tourne pour la rendre horizontale",
    "erase": "Gomme : effacer des taches ou des marques (taille dans le panneau)",
    "line": "Trait : tracer un trait (relier une portée coupée, une barre de système interrompue…)",
}


STAFF_ADD_ICON = ('<path d="M2 5h12M2 9h12M2 13h12M2 17h12"/><path d="M19 8v9M14.5 12.5h9"/>')


def side_strip():
    """Vertical toolbar (same look as the Source mode one): (frame, layout)."""
    c = _c()
    fr = QFrame()
    fr.setObjectName("toolstrip")
    fr.setStyleSheet(f"QFrame#toolstrip{{background:{c['panel']};border-right:1px solid {c['border']};}}"
                     "QFrame#toolstrip QToolButton{border:0;border-radius:6px;padding:6px;}"
                     "QFrame#toolstrip QToolButton:hover{background:rgba(128,128,128,50);}"
                     f"QFrame#toolstrip QToolButton:checked{{background:{_acc()};}}"
                     "QFrame#toolstrip QToolButton::menu-indicator{image:none;width:0;}")
    lay = QVBoxLayout(fr)
    lay.setContentsMargins(5, 8, 5, 8)
    lay.setSpacing(4)
    fr.setFixedWidth(46)
    return fr, lay


def strip_button(body: str, tip: str, checkable: bool = False, menu=None):
    """Icon-only button of a vertical bar; checked: white icon on the main colour."""
    b = QToolButton()
    b.setIconSize(QSize(22, 22))
    b.setToolTip(tip)
    b.setCheckable(checkable)
    b.setIcon(_icon(body, _c()["text"]))
    if checkable:
        b.toggled.connect(lambda on, b=b: b.setIcon(_icon(body, "#ffffff" if on else _c()["text"])))
    if menu is not None:
        b.setMenu(menu)
        b.setPopupMode(QToolButton.InstantPopup)
    return b


class ToolStrip(QFrame):
    """Vertical tool bar (a single active tool)."""
    tool_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        c = _c()
        self.setObjectName("toolstrip")
        self.setStyleSheet(f"QFrame#toolstrip{{background:{c['panel']};border-right:1px solid {c['border']};}}"
                           "QToolButton{border:0;border-radius:6px;padding:6px;}"
                           "QToolButton:hover{background:rgba(128,128,128,50);}"
                           f"QToolButton:checked{{background:{_acc()};}}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(5, 8, 5, 8)
        lay.setSpacing(4)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        for key in ("hand", "crop", "deskew", "erase", "line"):
            b = QToolButton()
            b.setCheckable(True)
            b.setIconSize(QSize(22, 22))
            b.setToolTip(TOOL_TIPS[key])
            b.setProperty("tool", key)
            self._paint(b, key, False)
            b.toggled.connect(lambda on, b=b, k=key: (self._paint(b, k, on), on and self.tool_changed.emit(k)))
            self.group.addButton(b)
            lay.addWidget(b)
            self.buttons[key] = b
        # advanced options (settings panel, collapsed by default), with the tools
        self.panel_b = QToolButton()
        self.panel_b.setCheckable(True)
        self.panel_b.setIconSize(QSize(22, 22))
        self.panel_b.setToolTip("Réglages avancés de l'image (résolution, redressement, recadrage, "
                                "contraste, nettoyage, restauration)")
        self.panel_b.setIcon(_icon('<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/>'
                                   '<circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/>'
                                   '<circle cx="18" cy="18" r="2"/>', _c()["text"]))
        self.panel_b.toggled.connect(lambda on: self.panel_b.setIcon(_icon(
            '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/>'
            '<circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>', "#ffffff" if on else _c()["text"])))
        sep_ = QFrame()
        sep_.setFrameShape(QFrame.HLine)
        sep_.setStyleSheet("color:rgba(128,128,128,90);")
        lay.addWidget(sep_)
        self._sep = sep_
        lay.addWidget(self.panel_b)
        lay.addStretch(1)
        self.buttons["hand"].setChecked(True)
        self.setFixedWidth(46)

    def insert_group(self, widgets):
        """Group of buttons (operations on the page) inserted after the tools, separated from them."""
        lay = self.layout()
        at = lay.indexOf(self._sep)
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color:rgba(128,128,128,90);")
        lay.insertWidget(at, sep)
        for k, w in enumerate(widgets):
            lay.insertWidget(at + 1 + k, w)

    @staticmethod
    def _paint(b, key, on):
        b.setIcon(_icon(TOOL_ICONS[key], "#ffffff" if on else _c()["text"]))

    def set_tool(self, key):
        b = self.buttons.get(key)
        if b is not None and not b.isChecked():
            b.setChecked(True)

    def tool(self) -> str:
        b = self.group.checkedButton()
        return b.property("tool") if b is not None else "hand"


_FOLD = []   # collapsible sections created (title, button, content)


def _section(title, fold: bool = False):
    """Panel section; fold: collapsed under a "▸ Title   value" header (lightening: fine
    settings closed, their value visible)."""
    import os as _os
    c = _c()
    box = QFrame()
    box.setObjectName("prepsec")
    box.setStyleSheet(f"QFrame#prepsec{{border-top:1px solid {c['border']};}}")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 8, 0, 4)
    lay.setSpacing(5)
    if not fold or _os.environ.get("PS_OLDBAR"):
        t = QLabel(title)
        t.setStyleSheet("font-weight:700;font-size:13px;")
        lay.addWidget(t)
        return box, lay
    from PySide6.QtWidgets import QWidget as _QW
    head = QPushButton()
    head.setCheckable(True)
    head.setFlat(True)
    head.setCursor(Qt.PointingHandCursor)
    head.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    head.setStyleSheet(f"QPushButton{{border:0;text-align:left;font-weight:700;font-size:13px;color:{c['text']};"
                       "padding:2px 0;background:transparent;}QPushButton:checked{background:transparent;}")
    lay.addWidget(head)
    body = _QW()
    bl = QVBoxLayout(body)
    bl.setContentsMargins(0, 2, 0, 0)
    bl.setSpacing(5)
    body.setVisible(False)
    lay.addWidget(body)
    head.toggled.connect(body.setVisible)
    head._title = title
    head._value = ""

    def upd(value=None, head=head):
        if value is not None:
            head._value = value
        arrow = "▾" if head.isChecked() else "▸"
        head.setText(f"{arrow}  {head._title}" + (f"   ·  {head._value}" if head._value else ""))
    head.toggled.connect(lambda _on: upd())
    head.set_value = upd
    upd()
    box._head = head
    return box, bl


class PrepPanel(QScrollArea):
    """Image settings: each change calls changed(op, value). Pages already read (hold_check() true):
    the changes are held and applied together by the "Appliquer" button (applied(dict)), so that the
    user is not asked about re-reading at each setting."""
    changed = Signal(str, object)
    applied = Signal(dict)        # held changes {op: value}, applied together
    action = Signal(str)          # "auto", "orig", "crop_auto", "crop_none", "deskew_auto"…

    def __init__(self, parent=None):
        super().__init__(parent)
        c = _c()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFixedWidth(310)
        w = QWidget()
        w.setObjectName("preppanel")
        w.setStyleSheet(f"QWidget#preppanel{{background:{c['panel']};}}"
                        f"QWidget#preppanel QLabel{{color:{c['text']};}}")
        self.setWidget(w)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        self._heads = {}
        head = QLabel("Réglages avancés")
        head.setStyleSheet("font-size:16px;font-weight:700;")
        lay.addWidget(head)
        row = QHBoxLayout()
        row.addWidget(QLabel("Appliquer à :"))
        self.scope = QComboBox()
        self.scope.addItem("Cette page", "page")
        self.scope.addItem("Pages sélectionnées", "sel")
        self.scope.addItem("Toutes les pages", "all")
        self.scope.setToolTip("Pages modifiées par les réglages du panneau (les outils de dessin : page affichée)")
        row.addWidget(self.scope, 1)
        lay.addLayout(row)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        lay.addWidget(self.summary)
        # held changes (pages already read): applied together
        self.hold_check = None
        self._held = {}
        self.apply_box = QFrame()
        self.apply_box.setObjectName("applybox")
        self.apply_box.setStyleSheet(f"QFrame#applybox{{border:1px solid {_acc()};border-radius:6px;}}")
        al = QVBoxLayout(self.apply_box)
        al.setContentsMargins(8, 6, 8, 8)
        al.setSpacing(6)
        self.apply_lbl = QLabel("")
        self.apply_lbl.setWordWrap(True)
        self.apply_lbl.setStyleSheet("font-size:12px;")
        al.addWidget(self.apply_lbl)
        ar = QHBoxLayout()
        self.apply_b = QPushButton("Appliquer")
        self.apply_b.setStyleSheet(f"QPushButton{{background:{_acc()};color:white;border:0;border-radius:5px;"
                                   "padding:5px 12px;font-weight:600;}")
        self.apply_b.setToolTip("Applique en une fois les réglages modifiés aux pages choisies")
        self.apply_b.clicked.connect(self._apply_held)
        ar.addWidget(self.apply_b)
        cb_ = QPushButton("Annuler")
        cb_.setToolTip("Abandonne les réglages modifiés : retour aux réglages de la page")
        cb_.clicked.connect(self._drop_held)
        ar.addWidget(cb_)
        ar.addStretch(1)
        al.addLayout(ar)
        self.apply_box.setVisible(False)
        lay.addWidget(self.apply_box)
        # automatique
        box, bl = _section("Automatique")
        b = QPushButton("Optimiser automatiquement")
        b.setStyleSheet(f"QPushButton{{background:{_acc()};color:white;border:0;border-radius:5px;padding:6px 10px;"
                        "font-weight:600;}")
        b.setToolTip("PartiScan choisit les réglages de chaque page (résolution, redressement, recadrage, "
                     "contraste, nettoyage, restauration des scans de faible qualité)")
        b.clicked.connect(lambda: self.action.emit("auto"))
        bl.addWidget(b)
        o = QPushButton("Rétablir l'image d'origine")
        o.clicked.connect(lambda: self.action.emit("orig"))
        bl.addWidget(o)
        lay.addWidget(box)
        import os as _os
        if not _os.environ.get("PS_OLDBAR"):
            fine_lbl = QLabel("RÉGLAGES FINS")
            fine_lbl.setStyleSheet(f"color:{c['dim']};font-size:11px;font-weight:600;padding-top:6px;")
            lay.addWidget(fine_lbl)
        # resolution
        box, bl = _section("Résolution", fold=True)
        self._heads["Résolution"] = getattr(box, "_head", None)
        r = QHBoxLayout()
        r.addWidget(QLabel("Échelle :"))
        self.scale = QDoubleSpinBox()
        self.scale.setRange(0.5, 2.5)
        self.scale.setSingleStep(0.05)
        self.scale.setDecimals(2)
        self.scale.setPrefix("× ")
        self.scale.setToolTip("Taille de l'image : la lecture est la plus sûre avec un interligne d'environ "
                              "16 pixels")
        r.addWidget(self.scale, 1)
        ab = QPushButton("Auto")
        ab.clicked.connect(lambda: self.action.emit("scale_auto"))
        r.addWidget(ab)
        bl.addLayout(r)
        self.space_lbl = QLabel("")
        self.space_lbl.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        bl.addWidget(self.space_lbl)
        lay.addWidget(box)
        # redressement
        box, bl = _section("Redressement", fold=True)
        self._heads["Redressement"] = getattr(box, "_head", None)
        r = QHBoxLayout()
        r.addWidget(QLabel("Angle :"))
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-15, 15)
        self.angle.setSingleStep(0.05)
        self.angle.setDecimals(2)
        self.angle.setSuffix(" °")
        r.addWidget(self.angle, 1)
        ab = QPushButton("Auto")
        ab.clicked.connect(lambda: self.action.emit("deskew_auto"))
        r.addWidget(ab)
        bl.addLayout(r)
        h = QLabel("Outil Redresser : tracer un trait le long d'une ligne de portée.")
        h.setWordWrap(True)
        h.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        bl.addWidget(h)
        lay.addWidget(box)
        # recadrage
        box, bl = _section("Recadrage", fold=True)
        self._heads["Recadrage"] = getattr(box, "_head", None)
        r = QHBoxLayout()
        for txt, key in (("Auto", "crop_auto"), ("Page entière", "crop_none")):
            pb = QPushButton(txt)
            pb.clicked.connect(lambda _=False, k=key: self.action.emit(k))
            r.addWidget(pb)
        bl.addLayout(r)
        h = QLabel("Outil Recadrer : tracer le cadre à garder.")
        h.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        bl.addWidget(h)
        lay.addWidget(box)
        # couleurs
        box, bl = _section("Couleurs et contraste", fold=True)
        self._heads["Couleurs et contraste"] = getattr(box, "_head", None)
        self.levels = QComboBox()
        self.levels.addItem("Inchangés", "")
        self.levels.addItem("Automatiques", "auto")
        self.levels.addItem("Réglage manuel", "manual")
        bl.addWidget(self.levels)
        self.contrast = QSlider(Qt.Horizontal)
        self.contrast.setRange(50, 300)
        self.brightness = QSlider(Qt.Horizontal)
        self.brightness.setRange(-120, 120)
        self.c_lbl, self.b_lbl = QLabel(""), QLabel("")
        for lbl, sl, vl in (("Contraste", self.contrast, self.c_lbl), ("Luminosité", self.brightness, self.b_lbl)):
            rr = QHBoxLayout()
            ll = QLabel(lbl)
            ll.setFixedWidth(72)
            rr.addWidget(ll)
            rr.addWidget(sl, 1)
            vl.setFixedWidth(40)
            rr.addWidget(vl)
            bl.addLayout(rr)
        lay.addWidget(box)
        # nettoyage
        box, bl = _section("Nettoyage", fold=True)
        self._heads["Nettoyage"] = getattr(box, "_head", None)
        r = QHBoxLayout()
        self.clean = QSlider(Qt.Horizontal)
        self.clean.setRange(0, 3)
        self.clean.setPageStep(1)
        self.clean.setTickPosition(QSlider.TicksBelow)
        self.clean.setTickInterval(1)
        self.clean_lbl = QLabel("")
        self.clean_lbl.setFixedWidth(80)
        r.addWidget(self.clean, 1)
        r.addWidget(self.clean_lbl)
        bl.addLayout(r)
        h = QLabel("Fond aplani (taches, ombre de reliure), poussière et petites taches retirées.")
        h.setWordWrap(True)
        h.setStyleSheet(f"color:{c['dim']};font-size:12px;")
        bl.addWidget(h)
        lay.addWidget(box)
        # restauration
        box, bl = _section("Restauration par réseau", fold=True)
        self._heads["Restauration par réseau"] = getattr(box, "_head", None)
        self.restore = QComboBox()
        self.restore.addItem("Aucune", "")
        self.restore.addItem("Réparation (traits pâles ou interrompus)", "light")
        self.restore.addItem("Reconstruction complète (très mauvais scan)", "full")
        self.restore.setToolTip("Le réseau de restauration comble les traits interrompus et retire les taches. "
                                "Le résultat est visible ici, avant la reconnaissance.")
        bl.addWidget(self.restore)
        lay.addWidget(box)
        # outils
        box, bl = _section("Outils", fold=True)
        self._heads["Outils"] = getattr(box, "_head", None)
        self._tools_box = box
        r = QHBoxLayout()
        r.addWidget(QLabel("Gomme :"))
        self.eraser = QSpinBox()
        self.eraser.setRange(2, 200)
        self.eraser.setValue(24)
        self.eraser.setSuffix(" px")
        r.addWidget(self.eraser)
        r.addSpacing(10)
        r.addWidget(QLabel("Trait :"))
        self.pen = QSpinBox()
        self.pen.setRange(1, 30)
        self.pen.setValue(3)
        self.pen.setSuffix(" px")
        r.addWidget(self.pen)
        bl.addLayout(r)
        lay.addWidget(box)
        import os as _os4
        if not _os4.environ.get("PS_OLDBAR"):
            box.hide()   # (eraser and line size: right-click on the tool)
        lay.addStretch(1)
        self._quiet = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(450)
        self._timer.timeout.connect(self._flush)
        self._pending = {}
        self.scale.valueChanged.connect(lambda v: self._emit("scale", round(v, 3), slow=True))
        self.angle.valueChanged.connect(lambda v: self._emit("deskew", round(v, 2), slow=True))
        self.levels.currentIndexChanged.connect(lambda _i: self._levels_changed())
        self.contrast.valueChanged.connect(lambda _v: self._levels_changed(slow=True))
        self.brightness.valueChanged.connect(lambda _v: self._levels_changed(slow=True))
        self.clean.valueChanged.connect(lambda v: (self._clean_text(), self._emit("clean", int(v), slow=True)))
        self.restore.currentIndexChanged.connect(lambda _i: self._emit("restore", self.restore.currentData() or ""))
        for w_ in (self.scale, self.angle, self.eraser, self.pen):
            w_.valueChanged.connect(lambda _v: self.update_heads())
        for w_ in (self.levels, self.restore):
            w_.currentIndexChanged.connect(lambda _i: self.update_heads())
        self.clean.valueChanged.connect(lambda _v: self.update_heads())
        self.update_heads()

    # -------------------------------------------------- valeurs
    def _clean_text(self):
        self.clean_lbl.setText({0: "aucun", 1: "léger", 2: "moyen", 3: "fort"}[self.clean.value()])

    def _levels_changed(self, slow=False):
        mode = self.levels.currentData() or ""
        man = mode == "manual"
        self.contrast.setEnabled(man)
        self.brightness.setEnabled(man)
        self.c_lbl.setText(f"{self.contrast.value() / 100:.2f}")
        self.b_lbl.setText(f"{self.brightness.value():+d}")
        if mode == "":
            val = {}
        elif mode == "auto":
            val = {"auto": True}
        else:
            val = {"auto": False, "contrast": round(self.contrast.value() / 100, 2),
                   "brightness": int(self.brightness.value())}
        self._emit("levels", val, slow=slow)

    def _emit(self, op, val, slow=False):
        if self._quiet:
            return
        self._pending[op] = val
        if slow:
            self._timer.start()
        else:
            self._flush()

    def _flush(self):
        self._timer.stop()
        pend, self._pending = self._pending, {}
        if not pend:
            return
        held = bool(self._held)
        if not held:
            try:
                held = bool(self.hold_check is not None and self.hold_check())
            except Exception:  # noqa: BLE001
                held = False
        if held:
            self._held.update(pend)
            self._show_held()
            return
        for op, val in pend.items():
            self.changed.emit(op, val)

    # -------------------------------------------------- held changes ("Appliquer" button)
    def _show_held(self):
        if not self._held:
            self.apply_box.setVisible(False)
            return
        self.apply_lbl.setText("Réglages modifiés, pas encore appliqués. Les pages déjà lues seront à relire.")
        self.apply_box.setVisible(True)

    def has_held(self) -> bool:
        return bool(self._held)

    def _apply_held(self):
        self._flush()
        held, self._held = dict(self._held), {}
        self.apply_box.setVisible(False)
        if held:
            self.applied.emit(held)

    def _drop_held(self):
        self._timer.stop()
        self._pending = {}
        self._held = {}
        self.apply_box.setVisible(False)
        self.action.emit("revert")

    def _set_widgets(self, op, val):
        """Widget of a setting set to this value (quietly)."""
        if op == "scale":
            self.scale.setValue(float(val))
        elif op == "deskew":
            self.angle.setValue(float(val))
        elif op == "clean":
            self.clean.setValue(int(val))
        elif op == "restore":
            self.restore.setCurrentIndex(max(0, self.restore.findData(val or "")))
        elif op == "levels":
            lv = val or {}
            self.levels.setCurrentIndex(0 if not lv else (1 if lv.get("auto") else 2))
            if lv and not lv.get("auto"):
                self.contrast.setValue(int(round(float(lv.get("contrast", 1.0)) * 100)))
                self.brightness.setValue(int(lv.get("brightness", 0)))

    def show_prep(self, prep: dict, summary: str = "", space: float = 0.0):
        """Values of the displayed page, without triggering a change."""
        p = prep or {}
        self._quiet = True
        try:
            self.scale.setValue(float(p.get("scale", 1.0) or 1.0))
            self.angle.setValue(float(p.get("deskew", 0) or 0))
            lv = p.get("levels") or {}
            self.levels.setCurrentIndex(0 if not lv else (1 if lv.get("auto") else 2))
            self.contrast.setValue(int(round(float(lv.get("contrast", 1.0)) * 100)) if lv and not lv.get("auto")
                                   else 100)
            self.brightness.setValue(int(lv.get("brightness", 0)) if lv and not lv.get("auto") else 0)
            self.clean.setValue(int(p.get("clean", 0) or 0))
            self.restore.setCurrentIndex(max(0, self.restore.findData(p.get("restore") or "")))
            for op_, val_ in self._held.items():   # changes not yet applied stay shown
                self._set_widgets(op_, val_)
            self._clean_text()
            man = self.levels.currentData() == "manual"
            self.contrast.setEnabled(man)
            self.brightness.setEnabled(man)
            self.c_lbl.setText(f"{self.contrast.value() / 100:.2f}")
            self.b_lbl.setText(f"{self.brightness.value():+d}")
        finally:
            self._quiet = False
        self.summary.setText(summary)
        sc = float(p.get("scale", 1.0) or 1.0)
        self.space_lbl.setText(f"Interligne : {space * sc:.0f} px (visé : 16 px)" if space else "")
        self._crop_val = "recadrée" if p.get("crop") else "page entière"
        self.update_heads()

    def update_heads(self):
        """Value of each collapsed section, next to its title."""
        h = getattr(self, "_heads", {}) or {}
        vals = {"Résolution": f"× {self.scale.value():.2f}".replace(".", ","),
                "Redressement": f"{self.angle.value():.2f}°".replace(".", ","),
                "Recadrage": getattr(self, "_crop_val", ""),
                "Couleurs et contraste": self.levels.currentText().lower(),
                "Nettoyage": self.clean_lbl.text(),
                "Restauration par réseau": (self.restore.currentText().split(" (")[0].lower()
                                            if self.restore.currentData() else "aucune"),
                "Outils": f"gomme {self.eraser.value()} px, trait {self.pen.value()} px"}
        for k, v in vals.items():
            hd = h.get(k)
            if hd is not None and hasattr(hd, "set_value"):
                hd.set_value(v)


class CanvasTools(QObject):
    """Gestures on the displayed image (viewer: PageViewer). The callbacks receive coordinates
    of the displayed image."""

    def __init__(self, viewer, on_crop, on_line, on_stroke, sizes):
        super().__init__(viewer)
        self.v = viewer
        self.on_crop, self.on_line, self.on_stroke = on_crop, on_line, on_stroke
        self.sizes = sizes      # () → (eraser size, line width)
        self.tool = "hand"
        self._start = None
        self._pts = []
        self._item = None
        self.crop_rect = None   # cadre actuel (outil Recadrer)
        self._crop_items = []
        viewer.view.viewport().installEventFilter(self)

    def set_tool(self, tool):
        self.tool = tool
        view = self.v.view
        view.setDragMode(QGraphicsView.ScrollHandDrag if tool == "hand" else QGraphicsView.NoDrag)
        cur = {"hand": Qt.OpenHandCursor, "crop": Qt.CrossCursor, "deskew": Qt.CrossCursor,
               "erase": Qt.PointingHandCursor, "line": Qt.CrossCursor}.get(tool, Qt.ArrowCursor)
        view.viewport().setCursor(cur)
        self._clear_tmp()

    def _scene(self):
        return self.v.scene

    def _clear_tmp(self):
        if self._item is not None:
            try:
                self._scene().removeItem(self._item)
            except RuntimeError:
                pass
            self._item = None
        self._start = None
        self._pts = []

    def show_crop(self, rect):
        """Current crop frame (coordinates of the displayed image): overlay outside the frame."""
        for it in self._crop_items:
            try:
                self._scene().removeItem(it)
            except RuntimeError:
                pass
        self._crop_items = []
        self.crop_rect = rect
        if rect is None:
            return
        sc = self._scene()
        full = self.v.item.boundingRect()
        path = QPainterPath()
        path.addRect(full)
        inner = QPainterPath()
        inner.addRect(QRectF(*rect))
        veil = sc.addPath(path.subtracted(inner), QPen(Qt.NoPen), QBrush(QColor(0, 0, 0, 110)))
        frame = sc.addRect(QRectF(*rect), QPen(QColor(_acc()), 3, Qt.DashLine))
        veil.setZValue(5)
        frame.setZValue(6)
        self._crop_items = [veil, frame]

    def eventFilter(self, obj, ev):  # noqa: N802
        t = ev.type()
        if self.tool == "hand" or t not in (QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease):
            return False
        if t == QEvent.MouseButtonPress and ev.button() != Qt.LeftButton:
            return False
        p = self.v.view.mapToScene(ev.position().toPoint())
        sc = self._scene()
        er, pw = self.sizes()
        if t == QEvent.MouseButtonPress:
            self._clear_tmp()
            self._start = p
            self._pts = [(p.x(), p.y())]
            if self.tool == "crop":
                self._item = sc.addRect(QRectF(p, p), QPen(QColor(_acc()), 3))
            elif self.tool in ("deskew", "line"):
                pen = QPen(QColor(_acc()) if self.tool == "deskew" else QColor(0, 0, 0), max(2, pw), Qt.SolidLine,
                           Qt.RoundCap)
                self._item = sc.addLine(p.x(), p.y(), p.x(), p.y(), pen)
            elif self.tool == "erase":
                path = QPainterPath(p)
                self._item = sc.addPath(path, QPen(QColor(255, 255, 255, 220), er, Qt.SolidLine, Qt.RoundCap,
                                                   Qt.RoundJoin))
            if self._item is not None:
                self._item.setZValue(10)
            return True
        if self._start is None:
            return False
        if t == QEvent.MouseMove:
            if self.tool == "crop":
                self._item.setRect(QRectF(self._start, p).normalized())
            elif self.tool in ("deskew", "line"):
                self._item.setLine(self._start.x(), self._start.y(), p.x(), p.y())
            elif self.tool == "erase":
                self._pts.append((p.x(), p.y()))
                path = QPainterPath(QPointF(*self._pts[0]))
                for x, y in self._pts[1:]:
                    path.lineTo(x, y)
                self._item.setPath(path)
            return True
        # release
        s = self._start
        pts = list(self._pts) + [(p.x(), p.y())]
        self._clear_tmp()
        if self.tool == "crop":
            r = QRectF(s, p).normalized()
            if r.width() > 20 and r.height() > 20:
                self.on_crop(r.x(), r.y(), r.width(), r.height())
        elif self.tool == "deskew":
            if abs(p.x() - s.x()) > 20:
                self.on_line("deskew", s.x(), s.y(), p.x(), p.y())
        elif self.tool == "line":
            if abs(p.x() - s.x()) + abs(p.y() - s.y()) > 3:
                self.on_line("line", s.x(), s.y(), p.x(), p.y())
        elif self.tool == "erase":
            self.on_stroke(pts)
        return True


def split_icon(how, color: str = "#444444", size: int = 40):
    """Icon of a split type: sheet and cut lines (None: automatic detection, 2: left | right,
    "h": top / bottom, 4: in four)."""
    from PySide6.QtCore import QRectF, Qt as _Qt
    from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
    pm = QPixmap(size, size)
    pm.fill(_Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    col = QColor(color)
    r = QRectF(size * 0.14, size * 0.1, size * 0.72, size * 0.8)
    p.setPen(QPen(col, max(1.5, size / 22)))
    p.setBrush(QColor(255, 255, 255, 230))
    p.drawRoundedRect(r, 2, 2)
    # stylised music lines in each piece
    cut = QColor("#d9730d")
    pen = QPen(cut, max(1.5, size / 18), _Qt.DashLine)
    cx, cy = r.center().x(), r.center().y()
    p.setBrush(_Qt.NoBrush)
    if how in (2, 4):
        p.setPen(pen)
        p.drawLine(int(cx), int(r.top() + 2), int(cx), int(r.bottom() - 2))
    if how in ("h", 4):
        p.setPen(pen)
        p.drawLine(int(r.left() + 2), int(cy), int(r.right() - 2), int(cy))
    if how is None:
        # magic wand: automatic detection
        p.setPen(QPen(cut, max(2.0, size / 14), _Qt.SolidLine, _Qt.RoundCap))
        p.drawLine(int(r.left() + size * 0.1), int(r.bottom() - size * 0.1), int(cx + size * 0.08), int(cy - size * 0.06))
        p.setPen(QPen(cut, max(1.5, size / 22)))
        sx, sy = cx + size * 0.14, cy - size * 0.14
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            p.drawLine(int(sx + dx * size * 0.05), int(sy + dy * size * 0.05),
                       int(sx + dx * size * 0.12), int(sy + dy * size * 0.12))
    p.end()
    return QIcon(pm)


SPLIT_CHOICES = ((None, "Détection automatique"), (2, "En 2 : gauche | droite"), ("h", "En 2 : haut / bas"),
                 (4, "En 4 : 2 en haut, 2 en bas"))


def fill_split_menu(menu, fn, color: str = "#444444"):
    """"Split" menu: one entry per split type, with its icon; fn(how)."""
    for how, label in SPLIT_CHOICES:
        menu.addAction(split_icon(how, color, 56), label, lambda h=how: fn(h))
    from PySide6.QtWidgets import QProxyStyle, QStyle

    class _Big(QProxyStyle):
        def pixelMetric(self, m, opt=None, w=None):  # noqa: N802
            if m == QStyle.PM_SmallIconSize:
                return 30
            return super().pixelMetric(m, opt, w)
    st = _Big()
    st.setParent(menu)
    menu.setStyle(st)
