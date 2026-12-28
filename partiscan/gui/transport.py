"""Playback controls of the recognised score (Corrections bar): play, stop, play from the start,
speed, mixer."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QSlider, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from .icons import flat_icon, svg_icon

ICONS = {
    "play": '<path d="M7 4.5v15l12-7.5z" fill="{c}"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="{c}"/>',
    "start": '<path d="M5 5v14" stroke="{c}" stroke-width="2.2" stroke-linecap="round"/>'
             '<path d="M9 5.5v13l10-6.5z" fill="{c}"/>',
    "mixer": '<g stroke="{c}" stroke-width="1.9" stroke-linecap="round"><path d="M6 4v16M12 4v16M18 4v16"/></g>'
             '<g fill="{c}"><rect x="3.5" y="13" width="5" height="3" rx="1"/><rect x="9.5" y="7" width="5" '
             'height="3" rx="1"/><rect x="15.5" y="11" width="5" height="3" rx="1"/></g>',
}


def transport_icon(name: str, color: str):
    body = ICONS[name].replace("{c}", color)
    return svg_icon(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none">{body}</svg>', 40)


class TransportBar(QWidget):
    play_clicked = Signal()        # play from the selection
    stop_clicked = Signal()
    start_clicked = Signal()       # play from the start
    speed_changed = Signal(int)    # percentage
    fixed_changed = Signal(int)    # fixed tempo (quarter = …), 0: the tempos of the score
    mixer_clicked = Signal()

    def __init__(self, parent=None, color: str = "#202020"):
        super().__init__(parent)
        self._color = color
        self._on = False
        self.setFixedHeight(36)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(5, 0, 6, 0)
        lay.setSpacing(3)
        css = ("QToolButton{border:0;border-radius:13px;padding:1px;}"
               "QToolButton:hover{background:rgba(128,128,128,75);}")

        def btn(name, tip):
            b = QToolButton()
            b.setIcon(transport_icon(name, color))
            b.setIconSize(QSize(18, 18))
            b.setFixedSize(28, 28)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(tip)
            b.setStyleSheet(css)
            return b
        self.start_b = btn("start", "Lire depuis le début (Maj+Espace)")
        self.start_b.clicked.connect(self.start_clicked)
        lay.addWidget(self.start_b)
        # round button, the main one
        self.play_b = btn("play", "Lire depuis l'élément sélectionné (Espace) ; sans sélection, depuis le début")
        self.play_b.setFixedSize(30, 30)
        self.play_b.setIconSize(QSize(16, 16))
        self.play_b.clicked.connect(self.play_clicked)
        lay.addWidget(self.play_b)
        # always at the same place, and it only stops: a click made while the window is busy never starts
        # the playback again
        self.stop_b = btn("stop", "Arrêter la lecture (Espace)")
        self.stop_b.pressed.connect(self.stop_clicked)
        lay.addWidget(self.stop_b)
        self.time_label = QLabel("0:00")     # (always there when there is room: nothing moves under the mouse)
        self.time_label.setAlignment(Qt.AlignCenter)
        self.time_label.setMinimumWidth(42)
        lay.addWidget(self.time_label)
        # tempo button ("♩ = 120"): its panel sets the speed (field and slider) and a fixed tempo
        self._bpm = 0.0
        self._short = False
        self.tempo_b = QToolButton()
        self.tempo_b.setFocusPolicy(Qt.NoFocus)
        self.tempo_b.setFixedHeight(28)
        self.tempo_b.setIcon(flat_icon("down", color) or self.tempo_b.icon())
        self.tempo_b.setIconSize(QSize(14, 14))
        self.tempo_b.setLayoutDirection(Qt.RightToLeft)     # (chevron after the text)
        self.tempo_b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.tempo_b.setStyleSheet(css + "QToolButton{padding:1px 7px;font-size:13px;font-weight:600;}")
        self.tempo_b.setToolTip("Tempo de lecture : vitesse et tempo fixe")
        self.tempo_b.clicked.connect(self._open_panel)
        lay.addWidget(self.tempo_b)
        self.panel = _TempoPanel(self)
        self.speed = self.panel.speed           # (kept: settings and tests use transport.speed)
        self.fixed_box = self.panel.fixed_box
        self.fixed = self.panel.fixed
        self.speed.valueChanged.connect(self.speed_changed)
        self.speed.valueChanged.connect(lambda _v: self._update_text())
        self.panel.fixed_changed.connect(self.fixed_changed)
        self.panel.fixed_changed.connect(lambda _v: self._update_text())
        self._update_text()
        line = QWidget()
        line.setFixedSize(1, 18)
        line.setStyleSheet("background:rgba(128,128,128,130);")
        lay.addWidget(line)
        self._line = line
        self.mixer_b = btn("mixer", "Mixer : volume, panoramique, muet et solo de chaque instrument")
        self.mixer_b.clicked.connect(self.mixer_clicked)
        lay.addWidget(self.mixer_b)
        self.set_playing(False)

    def set_short(self, on: bool) -> None:
        """Narrow window: no elapsed time, and the buttons closer to each other."""
        self._short = on
        self.time_label.setVisible(not on)
        self._line.setVisible(not on)
        self.tempo_b.setToolButtonStyle(Qt.ToolButtonTextOnly if on else Qt.ToolButtonTextBesideIcon)
        self._fit_tempo()

    def _fit_tempo(self) -> None:
        """The tempo is never cut with "…" (narrow window: the bar has no room to promise)."""
        self.tempo_b.setMinimumWidth(0 if self._short else self.tempo_b.sizeHint().width())

    def paintEvent(self, ev):  # noqa: N802
        """One rounded block for all the buttons, in the main colour while playing."""
        from ..theme import accent, colors
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        fill, edge = QColor(colors()["base"]), QColor(128, 128, 128, 140)
        if self._on:
            edge = QColor(accent())
            fill = QColor(edge)
            fill.setAlpha(40)
        p.setPen(QPen(edge, 1))
        p.setBrush(fill)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

    def _open_panel(self):
        self.panel.adjustSize()
        p = self.tempo_b.mapToGlobal(QPoint(self.tempo_b.width() // 2 - self.panel.width() // 2,
                                            self.tempo_b.height() + 4))
        scr = self.tempo_b.screen().availableGeometry() if self.tempo_b.screen() else None
        if scr is not None:
            p.setX(max(scr.left(), min(p.x(), scr.right() - self.panel.width())))
        self.panel.move(p)
        self.panel.show()

    def fixed_tempo(self) -> int:
        return self.fixed.value() if self.fixed_box.isChecked() else 0

    def set_tempo(self, bpm: float) -> None:
        """Tempo of the score at the playback position (quarter = …)."""
        self._bpm = float(bpm or 0)
        self._update_text()

    def _update_text(self):
        fx = self.fixed_tempo()
        bpm = fx or self._bpm
        txt = f"♩ = {round(bpm)}" if bpm else "♩ = —"
        if self.speed.value() != 100:
            txt += f"  ·  {self.speed.value()} %"
        self.tempo_b.setText(txt)
        self.tempo_b.setChecked(False)
        self.tempo_b.setStyleSheet(self.tempo_b.styleSheet().split("/*fx*/")[0] +
                                   ("/*fx*/QToolButton{color:#ffffff;background:#1f6fd1;}"
                                    if fx else ""))
        self._fit_tempo()

    def set_playing(self, on: bool) -> None:
        from ..theme import accent, colors
        c = colors()
        self._on = bool(on)
        self.play_b.setIcon(transport_icon("play", "#ffffff" if on else c["base"]))
        self.play_b.setStyleSheet("QToolButton{border:0;border-radius:15px;background:%s;}"
                                  "QToolButton:hover{background:%s;}" %
                                  ((accent(), accent()) if on else (c["text"], accent())))
        self.stop_b.setIcon(transport_icon("stop", accent() if on else c["dim"]))
        self.time_label.setStyleSheet(f"font-size:13px;font-weight:600;color:{accent() if on else c['dim']};")
        if not on:
            self.time_label.setText("0:00")
        self.update()

    def set_time(self, seconds: float) -> None:
        s = max(0, int(seconds))
        self.time_label.setText(f"{s // 60}:{s % 60:02d}")


class _TempoPanel(QFrame):
    """Panel of the tempo button: speed (field + slider) and fixed tempo."""
    fixed_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setFrameShape(QFrame.StyledPanel)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        lab = QLabel("Vitesse")
        g.addWidget(lab, 0, 0, 1, 3)
        self.speed = QSpinBox()
        self.speed.setRange(25, 200)
        self.speed.setSingleStep(5)
        self.speed.setValue(100)
        self.speed.setSuffix(" %")
        self.speed.setToolTip("Vitesse de lecture (100 % : le tempo de la partition)")
        self.speed.setFixedWidth(80)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(25, 200)
        self.slider.setValue(100)
        self.slider.setMinimumWidth(220)
        self.slider.valueChanged.connect(self.speed.setValue)
        self.speed.valueChanged.connect(lambda x: self.slider.value() != x and self.slider.setValue(x))
        g.addWidget(self.speed, 1, 0)
        g.addWidget(self.slider, 1, 1, 1, 2)
        self.fixed_box = QCheckBox("Tempo fixe")
        lab.setStyleSheet("font-weight:600;color:%s;" % self.fixed_box.palette().color(self.fixed_box.foregroundRole()).name())
        self.fixed_box.setToolTip("Lire toute la partition à ce tempo : les indications de tempo, rit. et "
                                  "accel. de la partition sont ignorées")
        self.fixed = QSpinBox()
        self.fixed.setRange(20, 300)
        self.fixed.setValue(100)
        self.fixed.setPrefix("♩ = ")
        self.fixed.setFixedWidth(80)
        self.fixed.setEnabled(False)
        self.fixed_box.toggled.connect(self.fixed.setEnabled)
        self.fixed_box.toggled.connect(lambda _on: self.fixed_changed.emit(self.value()))
        self.fixed.valueChanged.connect(lambda _x: self.fixed_box.isChecked() and self.fixed_changed.emit(self.value()))
        g.addWidget(self.fixed_box, 2, 0, 1, 2)
        g.addWidget(self.fixed, 2, 2, Qt.AlignRight)
        v.addLayout(g)
        note = QLabel("Pendant la lecture, s'applique à partir de la mesure en cours.")
        note.setStyleSheet("color:gray;font-size:12px;")
        v.addWidget(note)

    def value(self) -> int:
        return self.fixed.value() if self.fixed_box.isChecked() else 0
