"""Lyrics input, in the manner of Dorico: type a syllable under the selected note, Space
moves to the next note, "-" too while joining the two syllables with a hyphen, "_" adds an
extender line (melisma), Backspace on an empty field goes back to the previous note, Enter
or Escape finishes."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QSpinBox, QToolButton, QWidget


class LyricLine(QLineEdit):
    """Input field for a syllable; reports the key that validates it."""
    commit = Signal(str, str)  # text, key: " ", "-", "_", "enter", "esc", "back"

    def keyPressEvent(self, ev):  # noqa: N802
        t, k = ev.text(), ev.key()
        if t == " ":
            self.commit.emit(self.text(), " ")
            return
        if t == "-":
            self.commit.emit(self.text(), "-")
            return
        if t == "_":
            self.commit.emit(self.text(), "_")
            return
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.commit.emit(self.text(), "enter")
            return
        if k == Qt.Key_Escape:
            self.commit.emit(self.text(), "esc")
            return
        if k == Qt.Key_Backspace and not self.text():
            self.commit.emit("", "back")
            return
        if k == Qt.Key_Tab:
            self.commit.emit(self.text(), " ")
            return
        super().keyPressEvent(ev)


class LyricsBar(QWidget):
    commit = Signal(str, str)
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("LyricsBar{background:#fff7d6;border-bottom:1px solid #e0c96b;}"
                           "QLabel{color:#5b4a00;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 3, 6, 3)
        lay.setSpacing(6)
        lay.addWidget(QLabel("<b>Paroles</b> — couplet"))
        self.verse = QSpinBox()
        self.verse.setRange(1, 9)
        self.verse.setFixedWidth(46)
        lay.addWidget(self.verse)
        self.line = LyricLine()
        self.line.setPlaceholderText("syllabe")
        self.line.setFixedWidth(180)
        self.line.commit.connect(self.commit)
        lay.addWidget(self.line)
        self.where = QLabel("")
        lay.addWidget(self.where)
        hint = QLabel("Espace : note suivante · « - » : trait d'union · « _ » : prolongation · "
                      "Retour arrière (vide) : note précédente · Entrée / Échap : terminer")
        hint.setStyleSheet("color:#7a6a20;font-size:11px;")
        lay.addWidget(hint, 1)
        close = QToolButton()
        close.setText("✕")
        close.setAutoRaise(True)
        close.clicked.connect(self.closed)
        lay.addWidget(close)
        self.hide()

    def show_for(self, text: str, where: str):
        self.line.setText(text)
        self.line.selectAll()
        self.where.setText(where)
        self.show()
        self.line.setFocus()
