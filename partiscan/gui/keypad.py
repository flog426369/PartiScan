"""Input palette (durations, accidentals, articulations, slurs, dynamics, texts, voices)
with music icons, and an information area about the selection."""
from __future__ import annotations

from PySide6.QtCore import QSize, Signal
from PySide6.QtWidgets import (QGridLayout, QGroupBox, QLabel, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from .icons import icon

COLUMNS = 6

BUTTONS = [
    ("Durées", [
        ("whole", "Ronde", "7"), ("half", "Blanche", "6"), ("quarter", "Noire", "5"),
        ("eighth", "Croche", "4"), ("16th", "Double croche", "3"), ("32nd", "Triple croche", "2"),
        ("dot", "Point d'augmentation", "."), ("ddot", "Double point", ""), ("triplet", "Triolet", "Ctrl+3"),
        ("rest", "Note ↔ silence", "0"), ("mrest", "Pause de mesure", ""), ("multirest", "Pause multiple…", "Ctrl+M"),
    ]),
    ("Altérations", [
        ("sharp", "Dièse", "+"), ("flat", "Bémol", "-"), ("natural", "Bécarre", "="),
        ("dsharp", "Double dièse", ""), ("dflat", "Double bémol", ""), ("noacc", "Aucune altération", ""),
    ]),
    ("Articulations et liaisons", [
        ("staccato", "Staccato", ""), ("accent", "Accent", ""), ("fermata", "Point d'orgue", ""),
        ("trill", "Trille (tr)", ""), ("short_trill", "Trille courte (pralltriller)", ""), ("trem1", "Trémolo 1 barre", ""), ("trem2", "Trémolo 2 barres", ""),
        ("trem3", "Trémolo 3 barres", ""), ("notrem", "Retirer le trémolo", ""),
        ("tie", "Liaison de prolongation (notes identiques)", "T"),
        ("slur", "Liaison de phrasé : début puis fin", "S"),
    ]),
    ("Nuances et soufflets", [
        ("dyn_ppp", "ppp", ""), ("dyn_pp", "pp", ""), ("dyn_p", "p", ""), ("dyn_mp", "mp", ""),
        ("dyn_mf", "mf", ""), ("dyn_f", "f", ""), ("dyn_ff", "ff", ""), ("dyn_fff", "fff", ""),
        ("dyn_fp", "fp", ""), ("dyn_sf", "sf", ""), ("dyn_sfz", "sfz", ""), ("dyn_sfp", "sfp", ""),
        ("cresc", "Soufflet crescendo : première note puis dernière", "<"),
        ("dim", "Soufflet diminuendo : première note puis dernière", ">"),
        ("nodyn", "Retirer les nuances et soufflets de la note", ""),
    ]),
    ("Textes", [
        ("tempo", "Tempo…", ""), ("technique", "Technique de jeu…", ""), ("freetext", "Texte (Solo, Tutti…)…", ""),
        ("dyntext", "Nuance en texte (cresc., dim.)…", ""),
    ]),
    ("Voix et accords", [
        ("voice1", "Voix 1", "Alt+1"), ("voice2", "Voix 2", "Alt+2"), ("voice3", "Voix 3", "Alt+3"),
        ("int2", "Ajouter une tierce", ""), ("int4", "Ajouter une quinte", ""), ("int7", "Ajouter une octave", ""),
        ("delete", "Supprimer", "Suppr"),
    ]),
]


class Palette(QWidget):
    action = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        color = self.palette().color(self.foregroundRole()).name()
        for title, items in BUTTONS:
            box = QGroupBox(title)
            grid = QGridLayout(box)
            grid.setSpacing(2)
            grid.setContentsMargins(4, 4, 4, 4)
            for k, (name, label, key) in enumerate(items):
                b = QToolButton()
                ic = icon(name, color)
                if ic is not None:
                    b.setIcon(ic)
                    b.setIconSize(QSize(30, 30))
                else:
                    b.setText(label)
                b.setFixedSize(42, 42)
                b.setAutoRaise(False)
                b.setFocusPolicy(b.focusPolicy().NoFocus)
                b.setToolTip(f"{label}  ({key})" if key else label)
                b.clicked.connect(lambda _=False, n=name: self.action.emit(n))
                grid.addWidget(b, k // COLUMNS, k % COLUMNS)
            lay.addWidget(box)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(90)
        # explicit colours: readable whatever the Windows theme (light or dark)
        from ..theme import colors
        c = colors()
        self.info.setStyleSheet(f"QLabel{{background:{c['base']};color:{c['text']};border:1px solid {c['border']};"
                                "border-radius:4px;padding:6px;}")
        box = QGroupBox("Sélection")
        v = QVBoxLayout(box)
        v.addWidget(self.info)
        lay.addWidget(box)
        lay.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        self.set_info("")

    def set_info(self, html: str):
        self.info.setText(html or "<i>Cliquez sur une note de la partition ou de l'original.</i>")

