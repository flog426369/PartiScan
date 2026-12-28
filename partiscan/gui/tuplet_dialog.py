"""Custom tuplet: number of notes, note value counted and time they take."""
from __future__ import annotations

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QSpinBox, QVBoxLayout

from ..model import TYPE_LABELS_FR, TYPES


class TupletDialog(QDialog):
    """`actual` notes of the chosen value in the time of `normal` notes of the same value."""

    def __init__(self, parent, actual: int = 3, normal: int = 2, base: str = "eighth"):
        super().__init__(parent)
        self.setWindowTitle("N-olet personnalisé")
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.base = QComboBox()
        for t in TYPES:
            self.base.addItem(TYPE_LABELS_FR[t], t)
        self.base.setCurrentIndex(max(0, self.base.findData(base)))
        self.actual = QSpinBox()
        self.actual.setRange(2, 64)
        self.actual.setValue(actual)
        self.normal = QSpinBox()
        self.normal.setRange(1, 64)
        self.normal.setValue(normal)
        form.addRow("Note de base :", self.base)
        form.addRow("Nombre de notes :", self.actual)
        form.addRow("Dans le temps de :", self.normal)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def values(self) -> tuple[int, int, str]:
        return self.actual.value(), self.normal.value(), self.base.currentData()
