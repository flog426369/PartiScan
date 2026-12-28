"""Mixer: a console with one strip per instrument (pan, mute, solo, fader in dB, level meter), grouped by
family, and the master volume. The settings are saved in the project (Part.sound) and heard at once during
playback."""
from __future__ import annotations

import math
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QSlider, QToolButton, QVBoxLayout, QWidget)

from .. import i18n
from .. import playback as PB
from ..dictionaries import FAMILY_LABELS
from ..i18n import tr
from ..playback import GM_NAMES, SOUND_DEFAULTS, audible_parts, program_of, sound_of, unpitched
from .transport import transport_icon

STRIP_W = 67
MASTER_W = 108
NORMAL = 100            # 0 dB
MUTE, SOLO = "#e5484d", "#ffd23f"
# colours of the families: those of Recognition mode, darker (white text on them)
FAMILY = {"woodwinds": "#2f7d55", "brass": "#a8660f", "percussion": "#7450b0", "keyboards": "#ad3b78",
          "strings": "#2b69b0", "voices": "#127b7b", "": "#626b77"}
DARK = {"top": "#3c3c40", "low": "#333336", "gap": "#1f1f22", "name": "#2b2b2e", "hover": "#3f5d7c", "tick": "#77777f",
        "zero": "#d6d6dc", "well": "#19191c", "box": "#1b1b1e", "btn": "#535359", "btn_line": "#1c1c1f", "ring": "#1a1a1d",
        "knob": ("#77777f", "#3a3a3f"), "hand": "#ffffff"}
LIGHT = {"top": "#f0f2f5", "low": "#e1e5ea", "gap": "#b9c0ca", "name": "#f7f8fa", "hover": "#cfe4fb", "tick": "#9aa1ad",
         "zero": "#3c4250", "well": "#3a3d45", "box": "#ffffff", "btn": "#fbfcfd", "btn_line": "#a9b0bb", "ring": "#b4bac4",
         "knob": ("#ffffff", "#c3c8d0"), "hand": "#1f2430"}


def _c() -> dict:
    from ..theme import CURRENT, colors
    return {**colors(), **(DARK if CURRENT[0] == "dark" else LIGHT)}


def decibels(v: int, slope: int = 40) -> float:
    """Level heard for a volume (NORMAL: 0 dB). slope: 40 for the volume of a part (the attenuation of the
    synthesiser), 20 for the master (a gain)."""
    return slope * math.log10(v / NORMAL) if v > 0 else -math.inf


def decibel_text(v: int, slope: int = 40) -> str:
    d = decibels(v, slope)
    if d == -math.inf:
        return "−∞"
    d = round(d, 1)
    t = f"{abs(d):.1f}"
    return ("+" if d > 0 else "−" if d < 0 else "") + (t if i18n.LANG[0] == "en" else t.replace(".", ","))


def pan_text(p: int) -> str:
    """"C", "G 12", "D 30" (letters of the language)."""
    return tr("C (centre)")[0] if not p else tr("G (gauche)" if p < 0 else "D (droite)")[0] + f" {abs(p)}"


def family_of_part(part) -> str:
    """Family of the instrument, "" if unknown."""
    from .. import dictionaries as dic
    name = getattr(part, "instrument", "") or part.name
    try:
        e = dic.entry_of(name) or dic.match_instrument(name)[0]
    except Exception:  # noqa: BLE001
        e = None
    fam = (e or {}).get("family", "")
    return fam if fam in FAMILY_LABELS else ""


def _font(w, px: int, bold: bool = True) -> QFont:
    f = QFont(w.font())
    f.setPixelSize(px)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    return f


def _fit(w, text: str, width: int, px: int = 12, bold: bool = True) -> tuple:
    """(font, text) on one line: smaller, then cut."""
    for size in (px, 11):
        f = _font(w, size, bold)
        if QFontMetrics(f).horizontalAdvance(text) <= width:
            return f, text
    return f, QFontMetrics(f).elidedText(text, Qt.ElideRight, width)


class _Drag(QAbstractSlider):
    """Control moved by dragging from anywhere on it (Shift: finely), arrows and wheel; a double-click puts it
    back to its normal value."""

    def __init__(self, lo: int, hi: int, value: int, normal: int):
        super().__init__()
        self.setRange(lo, hi)
        self.setValue(value)
        self.setSingleStep(1)
        self.setPageStep(10)
        self.normal = normal
        self._from = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.SizeVerCursor)
        self.valueChanged.connect(lambda _v: self.update())

    def _span(self) -> float:
        """Pixels of the whole course."""
        return 160.0

    def mousePressEvent(self, ev):  # noqa: N802
        if ev.button() == Qt.LeftButton:
            self._from = (ev.globalPosition(), float(self.value()))

    def mouseMoveEvent(self, ev):  # noqa: N802
        if self._from is None:
            return
        at, v = self._from
        p = ev.globalPosition()
        d = at.y() - p.y() + (p.x() - at.x() if self.orientation() == Qt.Horizontal else 0)
        k = (self.maximum() - self.minimum()) / self._span() * (0.2 if ev.modifiers() & Qt.ShiftModifier else 1)
        v = max(self.minimum(), min(self.maximum(), v + d * k))
        self._from = (p, v)
        self.setValue(round(v))

    def mouseReleaseEvent(self, _ev):  # noqa: N802
        self._from = None

    def mouseDoubleClickEvent(self, _ev):  # noqa: N802
        self._from = None
        self.setValue(self.normal)

    def focusInEvent(self, ev):  # noqa: N802
        super().focusInEvent(ev)
        self.update()

    def focusOutEvent(self, ev):  # noqa: N802
        super().focusOutEvent(ev)
        self.update()

    def _focus_ring(self, p, r):
        if self.hasFocus():
            from ..theme import accent
            p.setPen(QPen(QColor(accent()), 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r, 4, 4)


class _Knob(_Drag):
    """Pan: rotary button, the arc shows the side and how far."""
    TURN = 135          # degrees on each side

    def __init__(self, value: int):
        super().__init__(-64, 63, value, 0)
        self.setOrientation(Qt.Horizontal)      # (right or up: to the right)
        self.setFixedSize(38, 38)
        self.dim = False

    def paintEvent(self, _ev):  # noqa: N802
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.dim:
            p.setOpacity(0.4)
        m = QPointF(19, 19)
        arc = QRectF(4, 4, 30, 30)
        deg = self.value() / 64 * self.TURN
        p.setPen(QPen(QColor(c["ring"]), 3, Qt.SolidLine, Qt.FlatCap))
        p.drawArc(arc, int((90 + self.TURN) * 16), int(-2 * self.TURN * 16))
        from ..theme import accent
        blue = QColor(accent())
        if self.value():
            p.setPen(QPen(blue, 3, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(arc, 90 * 16, int(-deg * 16))
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(blue)
            p.drawEllipse(QPointF(19, 4), 1.9, 1.9)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawEllipse(m + QPointF(0, 1), 11.3, 11.3)
        g = QLinearGradient(0, 8, 0, 30)
        g.setColorAt(0, QColor(c["knob"][0]))
        g.setColorAt(1, QColor(c["knob"][1]))
        p.setBrush(g)
        p.drawEllipse(m, 10.8, 10.8)
        a = math.radians(deg)
        way = QPointF(math.sin(a), -math.cos(a))
        p.setPen(QPen(QColor(c["hand"]), 2.2, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(m + way * 4, m + way * 9)
        self._focus_ring(p, QRectF(self.rect()).adjusted(1, 1, -1, -1))


class _Fader(_Drag):
    """Volume: console fader with its scale in dB, and the level meter beside it."""
    PAD = 20            # (half of the cap, above and below the course)

    def __init__(self, hi: int, value: int, color: str, marks, slope: int = 40, wide: bool = False):
        super().__init__(0, hi, value, NORMAL)
        self.setOrientation(Qt.Vertical)
        self.color, self.wide, self.dim = QColor(color), wide, False
        self.marks = [(d, NORMAL * 10 ** (d / slope)) for d in marks]
        self.level = self.peak = 0.0
        self._target = 0.0
        self._hold = 0
        self.setMinimumHeight(170)
        self.setFixedWidth(MASTER_W if wide else STRIP_W)

    # ---------------------------------------------------------------- meter
    def feed(self, level: float):
        self._target = max(0.0, min(1.0, level))

    def step(self) -> bool:
        """One image of the meter: quick attack, slow release, and the peak stays a moment. False once still."""
        old = (self.level, self.peak)
        self.level = max(self._target, self.level * 0.88)
        if self.level < 0.005:
            self.level = 0.0
        if self.level >= self.peak:
            self.peak, self._hold = self.level, 30
        elif self._hold > 0:
            self._hold -= 1
        else:
            self.peak = max(self.level, self.peak * 0.95 if self.peak > 0.02 else 0.0)
        if (self.level, self.peak) != old:
            self.update(self._meter().toAlignedRect().adjusted(-1, -3, 1, 3))
        return bool(self.level or self.peak)

    # ---------------------------------------------------------------- places
    def _span(self) -> float:
        return max(1.0, self.height() - 2 * self.PAD)

    def _y(self, v: float) -> float:
        return self.PAD + (1 - v / self.maximum()) * self._span()

    def _slot(self) -> float:
        return 52.0 if self.wide else 28.0

    def _meter(self) -> QRectF:
        return QRectF(80, self.PAD, 12, self._span()) if self.wide else QRectF(50, self.PAD, 7, self._span())

    def paintEvent(self, ev):  # noqa: N802
        c = _c()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.dim:
            p.setOpacity(0.4)
        m, x = self._meter(), self._slot()
        if not m.adjusted(-2, -4, 2, 4).contains(QRectF(ev.rect())):
            self._paint_fader(p, c, x)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["well"]))
        p.drawRect(m)
        if self.level > 0:
            h = m.height() * self.level
            g = QLinearGradient(0, m.top(), 0, m.bottom())
            for at, col in ((0, "#e5484d"), (.09, "#e5484d"), (.091, "#ffc53d"), (.25, "#ffc53d"), (.251, "#3fc46b"),
                            (1, "#3fc46b")):
                g.setColorAt(at, QColor(col))
            p.fillRect(QRectF(m.left(), m.bottom() - h, m.width(), h), g)
            p.setRenderHint(QPainter.Antialiasing, False)
            p.setPen(QPen(QColor(c["well"]), 1))
            y = m.bottom() - 4
            while y > m.bottom() - h:
                p.drawLine(QPointF(m.left(), y), QPointF(m.right() - 1, y))
                y -= 4
        if self.peak > 0.02:
            p.fillRect(QRectF(m.left(), m.bottom() - m.height() * self.peak - 1, m.width(), 2), QColor("#e9e9ee"))

    def _paint_fader(self, p, c, x):
        p.setFont(_font(self, 11, False))
        for d, v in self.marks:
            y = self._y(v)
            p.setPen(QPen(QColor(c["zero" if d == 0 else "tick"]), 1))
            p.drawLine(QPointF(x - 17, y), QPointF(x - 5, y))
            if self.wide:
                p.setPen(QColor(c["dim"]))
                p.drawText(QRectF(4, y - 8, 27, 16), Qt.AlignRight | Qt.AlignVCenter,
                           f"+{d}" if d > 0 else f"−{-d}" if d else "0")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["well"]))
        p.drawRoundedRect(QRectF(x - 2.5, self.PAD - 6, 5, self._span() + 12), 2.5, 2.5)
        # cap: light metal, a line in the colour of the family where the value is read
        y = self._y(self.value())
        w = 33 if self.wide else 29
        cap = QRectF(x - w / 2, y - 19, w, 38)
        for k in (3, 2, 1):
            p.setBrush(QColor(0, 0, 0, 28))
            p.drawRoundedRect(cap.adjusted(-k * .6, k, k * .6, k * 1.7), 5, 5)
        g = QLinearGradient(0, cap.top(), 0, cap.bottom())
        for at, col in ((0, "#eceef2"), (.44, "#b9bac2"), (.45, "#2a2a2e"), (.55, "#2a2a2e"), (.56, "#c4c5cc"),
                        (1, "#85868f")):
            g.setColorAt(at, QColor(col))
        p.setBrush(g)
        p.drawRoundedRect(cap, 4, 4)
        p.fillRect(QRectF(cap.left(), y - 1, w, 2), self.color.lighter(135))
        if self.hasFocus():
            self._focus_ring(p, cap.adjusted(-2.5, -2.5, 2.5, 2.5))


class _Name(QAbstractButton):
    """Name of the instrument (two lines at most) and its sound; a click plays it."""

    def __init__(self, name: str):
        super().__init__()
        self.setText(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setFixedSize(STRIP_W, 48)
        self.sound = ""
        self.dim = False

    def lines(self) -> tuple:
        """(font, lines) of the name."""
        words, w = self.text().split(), self.width() - 3
        one = f"{' '.join(words)}"
        if QFontMetrics(_font(self, 12)).horizontalAdvance(one) <= w:
            return _font(self, 12), [one]
        for px in (12, 11):
            f = _font(self, px)
            fm = QFontMetrics(f)
            for k in range(1, len(words)):
                a, b = " ".join(words[:k]), " ".join(words[k:])
                if fm.horizontalAdvance(a) <= w and fm.horizontalAdvance(b) <= w:
                    return f, [a, b]
            if "-" in one:
                a, b = one.split("-", 1)
                if fm.horizontalAdvance(a + "-") <= w and fm.horizontalAdvance(b) <= w:
                    return f, [a + "-", b]
            if fm.horizontalAdvance(one) <= w:
                return f, [one]
        f.setStretch(90)        # (long word: a little narrower before being cut)
        fm = QFontMetrics(f)
        a, b = (words[0], " ".join(words[1:])) if len(words) > 1 else (one, "")
        return f, [fm.elidedText(t, Qt.ElideRight, w) for t in (a, b) if t]

    def paintEvent(self, _ev):  # noqa: N802
        c = _c()
        p = QPainter(self)
        r = self.rect()
        p.fillRect(r, QColor(c["hover" if self.underMouse() or self.isDown() else "name"]))
        p.fillRect(QRectF(0, 0, r.width(), 1), QColor(c["gap"]))
        f, ls = self.lines()
        hs = [15] * len(ls) + ([14] if self.sound else [])
        y = 1 + (r.height() - sum(hs)) / 2
        p.setFont(f)
        p.setPen(QColor(c["dim" if self.dim else "text"]))
        for t in ls:
            p.drawText(QRectF(0, y, r.width(), 15), Qt.AlignCenter, t)
            y += 15
        if self.sound:
            f, t = _fit(self, self.sound, r.width() - 4, 11, False)
            p.setFont(f)
            p.setPen(QColor(c["dim"]))
            p.drawText(QRectF(0, y, r.width(), 14), Qt.AlignCenter, t)
        if self.hasFocus():
            from ..theme import accent
            p.setPen(QPen(QColor(accent()), 1.4))
            p.drawRect(QRectF(r).adjusted(1, 1, -1, -1))


def _ms_button(text: str, tip: str, name: str, checkable: bool = True) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    b.setObjectName(name)
    b.setCheckable(checkable)
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.TabFocus)
    return b


class _Strip(QFrame):
    def __init__(self, mixer, pi: int, part, color: str):
        super().__init__()
        self.mixer, self.pi, self.part = mixer, pi, part
        self.setObjectName("strip")
        self.setFixedWidth(STRIP_W)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 5, 0, 0)
        v.setSpacing(0)
        s = sound_of(part)
        shown = part.shown_name()
        self.pan = _Knob(int(s["pan"]))
        self.pan.setToolTip("Panoramique (double-clic : au centre)")
        self.pan.setAccessibleName(shown + " : " + tr("Panoramique"))
        v.addWidget(self.pan, 0, Qt.AlignHCenter)
        self.pan_label = QLabel("")
        self.pan_label.setObjectName("small")
        self.pan_label.setAlignment(Qt.AlignCenter)
        self.pan_label.setFixedHeight(15)
        v.addWidget(self.pan_label)
        ms = QHBoxLayout()
        ms.setContentsMargins(5, 5, 5, 0)
        ms.setSpacing(4)
        self.mute = _ms_button("M", "Muet", "mute")
        self.solo = _ms_button("S", "Solo (seuls les instruments en solo sont entendus)", "solo")
        for b, k in ((self.mute, "mute"), (self.solo, "solo")):
            b.setFixedSize(26, 22)
            b.setChecked(bool(s[k]))
            ms.addWidget(b)
        v.addLayout(ms)
        self.vol = _Fader(127, int(s["volume"]), color, (4, 0, -6, -12, -24))
        self.vol.setToolTip("Volume (double-clic : 0 dB)")
        self.vol.setAccessibleName(shown + " : " + tr("Volume"))
        v.addWidget(self.vol, 1)
        self.vol_label = QLabel("")
        self.vol_label.setObjectName("db")
        self.vol_label.setAlignment(Qt.AlignCenter)
        self.vol_label.setFixedSize(52, 20)
        v.addWidget(self.vol_label, 0, Qt.AlignHCenter)
        v.addSpacing(6)
        self.name = _Name(shown)
        self.name.clicked.connect(lambda: self.mixer.preview(self.pi))
        v.addWidget(self.name)
        for w in (self.pan, self.vol):
            w.valueChanged.connect(self._changed)
        for b in (self.mute, self.solo):
            b.toggled.connect(self._changed)
        self.refresh_program()
        self._show_values()

    def refresh_program(self):
        if unpitched(self.part):
            self.name.sound = tr("Percussions")
            more = ""
        else:
            p = program_of(self.part)
            self.name.sound = (self.mixer.preset_names() or {}).get(p) or GM_NAMES[p]
            more = "\n" + tr("Le son se choisit dans la fenêtre Instrument.")
        self.name.setToolTip(self.part.shown_name() + "\n" + tr("Son : #").replace("#", self.name.sound) + "\n" +
                             tr("Un clic fait entendre le son.") + more)
        self.name.update()

    def _show_values(self):
        self.vol_label.setText(decibel_text(self.vol.value()))
        self.pan_label.setText(pan_text(self.pan.value()))

    def _changed(self, *_a):
        snd = dict(getattr(self.part, "sound", None) or {})
        snd.update({"volume": self.vol.value(), "pan": self.pan.value(), "mute": self.mute.isChecked(),
                    "solo": self.solo.isChecked()})
        # only what differs from the defaults is kept in the project
        self.part.sound = {k: v for k, v in snd.items() if SOUND_DEFAULTS.get(k) != v}
        self._show_values()
        self.mixer.changed()

    def set_heard(self, on: bool):
        """An instrument that is not heard (muted, or another one in solo) is dimmed."""
        for w in (self.pan, self.vol, self.name):
            if w.dim == on:
                w.dim = not on
                w.update()

    def set_level(self, lv: float):
        """Level of the notes heard (0…1), after the volume of the strip."""
        self.vol.feed(lv * (self.vol.value() / NORMAL) ** 2)


class _Family(QFrame):
    """Neighbouring instruments of the same family: its name, M and S for all of them."""

    def __init__(self, mixer, fam: str, parts: list):
        super().__init__()
        self.mixer = mixer
        self.color = FAMILY[fam]
        n = len(parts)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.setObjectName("family")
        self.setFixedWidth(n * STRIP_W + n - 1)
        head = QFrame()
        head.setObjectName("famhead")
        head.setFixedHeight(27)
        head.setStyleSheet(f"QFrame#famhead{{background:{self.color};border-top-left-radius:7px;border-top-right-radius:7px;}}"
                           "QLabel{color:#ffffff;background:transparent;}")
        h = QHBoxLayout(head)
        name = tr(FAMILY_LABELS.get(fam, "Autres"))
        lab = QLabel()
        lab.setToolTip(name)
        self.buttons = {}
        if n > 1:
            h.setContentsMargins(9, 0, 5, 0)
            h.setSpacing(3)
            h.addWidget(lab, 1)
            for key, t, tip in (("mute", "M", "Muet : toute la famille"), ("solo", "S", "Solo : toute la famille")):
                b = _ms_button(t, tip, "fam" + key)
                b.setAccessibleName(name + " : " + tr("Muet" if key == "mute" else "Solo"))
                b.setFixedSize(20, 19)
                b.clicked.connect(lambda on, k=key: self._all(k, on))
                h.addWidget(b)
                self.buttons[key] = b
        else:
            h.setContentsMargins(2, 0, 2, 0)
            lab.setAlignment(Qt.AlignCenter)
            h.addWidget(lab, 1)
        if n == 1 and fam == "percussion":
            name = tr("Percu.")
        f, t = _fit(self, name, self.width() - (62 if n > 1 else 4))
        lab.setStyleSheet(f"font-size:{f.pixelSize()}px;font-weight:600;")
        lab.setText(t)
        v.addWidget(head)
        row = QHBoxLayout()
        row.setSpacing(1)
        self.strips = [_Strip(mixer, pi, part, self.color) for pi, part in parts]
        for s in self.strips:
            row.addWidget(s)
        v.addLayout(row, 1)

    def _all(self, key: str, on: bool):
        self.mixer.batch([getattr(s, key) for s in self.strips], on)

    def refresh(self):
        for key, b in self.buttons.items():
            b.setChecked(all(getattr(s, key).isChecked() for s in self.strips))


class _PlayPill(QFrame):
    """Play, stop and the elapsed time, as in the Corrections bar."""
    clicked = Signal()
    stop_clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("pill")
        self.setFixedHeight(36)
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 0, 12, 0)
        h.setSpacing(8)
        self.button = QToolButton()
        self.button.setFixedSize(28, 28)
        self.button.setIconSize(QSize(15, 15))
        self.button.setFocusPolicy(Qt.TabFocus)
        self.button.setToolTip("Lire depuis l'élément sélectionné (Espace) ; sans sélection, depuis le début")
        self.button.clicked.connect(self.clicked)
        h.addWidget(self.button)
        self.stop_b = QToolButton()
        self.stop_b.setObjectName("stop")
        self.stop_b.setFixedSize(28, 28)
        self.stop_b.setIconSize(QSize(18, 18))
        self.stop_b.setFocusPolicy(Qt.TabFocus)
        self.stop_b.setToolTip("Arrêter la lecture (Espace)")
        self.stop_b.pressed.connect(self.stop_clicked)
        h.addWidget(self.stop_b)
        self.time = QLabel("0:00")
        self.time.setMinimumWidth(34)
        self.time.setAlignment(Qt.AlignCenter)
        h.addWidget(self.time)
        self.set_playing(False)

    def set_playing(self, on: bool):
        from ..theme import accent, colors
        c = colors()
        self.button.setIcon(transport_icon("play", "#ffffff" if on else c["base"]))
        self.stop_b.setIcon(transport_icon("stop", accent() if on else c["dim"]))
        edge, tint = QColor(accent()), QColor(accent())
        tint.setAlpha(40)
        self.setStyleSheet(
            f"QFrame#pill{{border:1px solid {edge.name() if on else 'rgba(128,128,128,140)'};border-radius:18px;"
            f"background:{tint.name(QColor.HexArgb) if on else c['base']};}}"
            f"QFrame#pill QToolButton{{border:0;border-radius:14px;background:{accent() if on else c['text']};}}"
            f"QFrame#pill QToolButton:hover{{background:{accent()};}}"
            "QFrame#pill QToolButton#stop{background:transparent;}"
            "QFrame#pill QToolButton#stop:hover{background:rgba(128,128,128,75);}"
            f"QFrame#pill QLabel{{font-size:13px;font-weight:600;color:{accent() if on else c['dim']};"
            "background:transparent;border:0;}")
        if not on:
            self.time.setText("0:00")

    def set_time(self, seconds: float):
        s = max(0, int(seconds))
        self.time.setText(f"{s // 60}:{s % 60:02d}")


class MixerWindow(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle(tr("Mixer"))
        self.setWindowFlag(Qt.Tool, True)
        self.setModal(False)
        self.setObjectName("mixer")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._head())
        desk = QHBoxLayout()
        desk.setContentsMargins(8, 8, 8, 6)
        desk.setSpacing(8)
        self.scroll = QScrollArea()
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        desk.addWidget(self.scroll, 1)
        desk.addWidget(self._master_strip())
        outer.addLayout(desk, 1)
        self.sf_label = QLabel("")
        self.sf_label.setObjectName("foot")
        self.sf_label.setFixedHeight(27)
        outer.addWidget(self.sf_label)
        self.strips: list[_Strip] = []
        self.families: list[_Family] = []
        self._busy = False
        self._act: dict = {}
        self._hit: dict = {}        # sound just auditioned: {part: level}, for its meter
        self._clock = QTimer(self)
        self._clock.setInterval(33)
        self._clock.timeout.connect(self._step)
        self.rebuild()
        pl = main.player
        pl.activity.connect(self._activity)
        pl.presets.connect(lambda _n: [s.refresh_program() for s in self.strips])
        pl.state.connect(self.pill.set_playing)
        pl.clock.connect(self.pill.set_time)
        self._first_size()

    # ---------------------------------------------------------------- parts of the window
    @staticmethod
    def _css() -> str:
        c = _c()
        return (
            f"QFrame#head,QLabel#foot{{background:{c['panel']};}}"
            f"QFrame#head{{border:0;border-bottom:1px solid {c['gap']};}}"
            f"QLabel#foot{{border-top:1px solid {c['gap']};padding-left:14px;color:{c['dim']};font-size:12px;}}"
            "QFrame#family,QFrame#masterbox{border:0;border-radius:7px;background:%s;}" % c["gap"] +
            "QFrame#strip{border:0;background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 %s,stop:1 %s);}"
            % (c["top"], c["low"]) +
            f"QFrame#strip QLabel#small{{font-size:11px;color:{c['dim']};background:transparent;}}"
            f"QFrame#strip QLabel#db{{font-size:12px;font-weight:600;color:{c['text']};background:{c['box']};"
            "border-radius:4px;}"
            f"QToolButton#mute,QToolButton#solo{{border:1px solid {c['btn_line']};border-radius:4px;padding:0;"
            f"background:{c['btn']};color:{c['text']};font-size:12px;font-weight:700;}}"
            "QToolButton#fammute,QToolButton#famsolo{border:0;border-radius:4px;padding:0;background:rgba(0,0,0,62);"
            "color:#ffffff;font-size:11px;font-weight:700;}"
            "QToolButton#mute:hover,QToolButton#solo:hover{background:%s;}" % c["button_hover"] +
            "QToolButton#fammute:hover,QToolButton#famsolo:hover{background:rgba(0,0,0,105);}"
            f"QToolButton#mute:checked,QToolButton#fammute:checked{{background:{MUTE};color:#ffffff;}}"
            f"QToolButton#solo:checked,QToolButton#famsolo:checked{{background:{SOLO};color:#241c00;}}"
            "QToolButton#mute:focus,QToolButton#solo:focus,QToolButton#fammute:focus,QToolButton#famsolo:focus"
            "{border:1px solid #8cc4ff;}")

    def _head(self) -> QFrame:
        head = QFrame()
        head.setObjectName("head")
        head.setFixedHeight(52)
        h = QHBoxLayout(head)
        h.setContentsMargins(14, 0, 14, 0)
        h.setSpacing(10)
        self.pill = _PlayPill()
        self.pill.clicked.connect(lambda: self.main.player.playing or self.main.play())
        self.pill.stop_clicked.connect(self.main.player.stop)
        self.main.player.stop_click.buttons.append(self.pill.stop_b)
        h.addWidget(self.pill)
        h.addSpacing(8)
        h.addWidget(QLabel(tr("Écart des nuances")))
        self.dyn = QSlider(Qt.Horizontal)
        self.dyn.setRange(0, 200)
        self.dyn.setValue(int(round(PB.DYNAMIC_RANGE * 100)))
        self.dyn.setFixedWidth(120)
        self.dyn.setToolTip("Différence de volume entre pianissimo et fortissimo (100 % : écart modéré ; "
                            "0 % : toutes les nuances au même volume). S'applique à la lecture suivante.")
        self.dyn.valueChanged.connect(self._dynamics)
        h.addWidget(self.dyn)
        self.dyn_label = QLabel(f"{self.dyn.value()} %")
        self.dyn_label.setMinimumWidth(44)
        h.addWidget(self.dyn_label)
        h.addStretch(1)
        reset = QPushButton(tr("Réinitialiser"))
        reset.setToolTip("Remet tous les instruments au volume par défaut, au centre, sans muet ni solo")
        reset.clicked.connect(self._reset)
        h.addWidget(reset)
        sf = QPushButton(tr("Banque de sons…"))
        sf.setToolTip("Choisir un autre fichier SoundFont (.sf2, .sf3) pour la lecture")
        sf.clicked.connect(self._choose_soundfont)
        h.addWidget(sf)
        for b in (reset, sf):
            b.setAutoDefault(False)
        return head

    def _master_strip(self) -> QFrame:
        from ..theme import accent
        box = QFrame()
        box.setObjectName("masterbox")
        box.setFixedWidth(MASTER_W)
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        f, t = _fit(self, tr("Volume général"), MASTER_W - 8)
        head = QLabel(t)
        head.setAlignment(Qt.AlignCenter)
        head.setFixedHeight(27)
        self.master_head, self._master_px = head, f.pixelSize()
        v.addWidget(head)
        st = QFrame()
        st.setObjectName("strip")
        sv = QVBoxLayout(st)
        sv.setContentsMargins(0, 4, 0, 10)
        sv.setSpacing(0)
        self.master = _Fader(150, int(round(self.main.player.master * 100)), accent(), (3, 0, -6, -12, -24), 20, True)
        self.master.setToolTip("Volume général (double-clic : 0 dB)")
        self.master.setAccessibleName(tr("Volume général"))
        self.master.valueChanged.connect(self._master)
        sv.addWidget(self.master, 1)
        self.master_label = QLabel(decibel_text(self.master.value(), 20))
        self.master_label.setObjectName("db")
        self.master_label.setAlignment(Qt.AlignCenter)
        self.master_label.setFixedSize(60, 20)
        sv.addWidget(self.master_label, 0, Qt.AlignHCenter)
        v.addWidget(st, 1)
        return box

    def _first_size(self):
        """Wide enough for all the instruments, up to 1180 pixels and to the screen."""
        body = self.scroll.widget()
        want = (body.minimumSizeHint().width() if body is not None else 0) + MASTER_W + 30
        scr = self.main.screen().availableGeometry() if self.main.screen() else None
        most = min(1180, scr.width() - 40) if scr is not None else 1180
        self.resize(max(720, min(most, want)), min(468, scr.height() - 80) if scr is not None else 468)

    def preset_names(self) -> dict:
        return getattr(self.main.player, "preset_names", {}) or {}

    def _restyle(self):
        """Colours of the theme (it can change while the window exists)."""
        from ..theme import accent
        css = self._css()
        if css + accent() == getattr(self, "_styled", ""):
            return
        self._styled = css + accent()
        self.setStyleSheet(css)
        self.master_head.setStyleSheet(
            f"background:{accent()};color:#ffffff;font-size:{self._master_px}px;font-weight:600;"
            "border-top-left-radius:7px;border-top-right-radius:7px;")
        self.master.color = QColor(accent())
        self.pill.set_playing(self.main.player.playing)

    def rebuild(self):
        self._restyle()
        sc = self.main.project.score
        at = self.scroll.horizontalScrollBar().value()
        body = QWidget()
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 2)
        h.setSpacing(5)
        groups: list = []
        for pi, part in enumerate(sc.parts):
            fam = family_of_part(part)
            if not groups or groups[-1][0] != fam:
                groups.append((fam, []))
            groups[-1][1].append((pi, part))
        self.families = [_Family(self, fam, parts) for fam, parts in groups]
        self.strips = [s for f in self.families for s in f.strips]
        for f in self.families:
            h.addWidget(f)
        if not sc.parts:
            h.addWidget(QLabel(tr("Aucun instrument : lisez d'abord des pages.")))
        h.addStretch(1)
        self.scroll.setWidget(body)
        QTimer.singleShot(0, lambda: self.scroll.horizontalScrollBar().setValue(at))
        self._show_heard()
        self._show_soundfont()

    def _show_heard(self):
        heard = audible_parts(self.main.project.score)
        for s in self.strips:
            s.set_heard(heard[s.pi] if s.pi < len(heard) else True)
        for f in self.families:
            f.refresh()

    def _show_soundfont(self):
        path = self.main.player.soundfont()
        if path:
            self.sf_label.setText(tr("Banque de sons : #").replace("#", os.path.basename(path)))
        else:
            self.sf_label.setText(tr("Aucune banque de sons : lecture par le synthétiseur MIDI du système."))

    # ---------------------------------------------------------------- settings
    def changed(self):
        if self._busy:
            return
        self.main.project.modified = True
        self.main.player.apply_mixer(self.main.project.score)
        self._show_heard()

    def batch(self, buttons: list, on: bool):
        """Several buttons at once: heard, and shown, only once."""
        self._busy = True
        try:
            for b in buttons:
                b.setChecked(on)
        finally:
            self._busy = False
        self.changed()

    def _dynamics(self, v):
        self.dyn_label.setText(f"{v} %")
        PB.set_dynamic_range(v / 100)
        self.main.settings.setValue("playback/dynamics", v)

    def _master(self, v):
        self.master_label.setText(decibel_text(v, 20))
        self.main.player.set_master(v / 100)
        self.main.settings.setValue("playback/master", v)

    def _reset(self):
        for s in self.strips:
            snd = {k: v for k, v in (getattr(s.part, "sound", None) or {}).items()
                   if k not in ("volume", "pan", "mute", "solo")}
            s.part.sound = snd
        self.rebuild()
        self.changed()

    def preview(self, pi: int):
        sc = self.main.project.score
        if 0 <= pi < len(sc.parts):
            self.main.preview_part_sound(sc.parts[pi])
            self._hit[pi] = 0.75
            self._clock.start()

    def _choose_soundfont(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Banque de sons"), "", "SoundFont (*.sf2 *.sf3)")
        if not path:
            return
        self.main.settings.setValue("playback/soundfont", path)
        self.main.player.set_soundfont(path)
        self.main.player.warm_up()
        self._show_soundfont()

    # ---------------------------------------------------------------- meters
    def _activity(self, act: dict):
        self._act = act
        if act and self.isVisible() and not self._clock.isActive():
            self._clock.start()

    def _step(self):
        heard = audible_parts(self.main.project.score)
        moving, power = False, 0.0
        for s in self.strips:
            on = s.pi < len(heard) and heard[s.pi]
            hit = self._hit.pop(s.pi, 0.0)
            s.set_level(max(self._act.get(s.pi, 0.0) if on else 0.0, hit))
            moving = s.vol.step() or moving
            power += s.vol.level ** 2
            if hit > 0.05:
                self._hit[s.pi] = hit * 0.93
        # (the sum of the instruments: their powers add up; a tutti fills the meter without staying in the red)
        self.master.feed(min(1.0, 0.55 * power ** 0.25) * min(1.2, self.master.value() / NORMAL))
        moving = self.master.step() or moving
        if not moving and not self._act and not self._hit or not self.isVisible():
            self._clock.stop()

    def keyPressEvent(self, ev):  # noqa: N802
        if ev.key() == Qt.Key_Space and not ev.modifiers():
            self.main.toggle_play()
            return
        super().keyPressEvent(ev)
