"""Corrections bar: "Affichage" button (an eye) and its panel, which chooses the types of errors shown and
what is drawn on the score and on the original."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

from ..score_checks import KIND_LABELS

# types of errors, in the order of the panel (the last one only when there are some)
KINDS = list(KIND_LABELS.items())
RARE = ("key_signature",)


def _colors():
    from ..theme import colors
    return colors()


class DisplayButton(QAbstractButton):
    """Eye, "Affichage" (when there is room), number of hidden types, chevron."""
    resized = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setText("Affichage")
        self.setToolTip("Affichage : types d'erreurs, repères et image restaurée")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._short = False
        self._hidden = 0
        self._open = False

    # (called by the bar like its other buttons that lose their text)
    def setToolButtonStyle(self, style):  # noqa: N802
        self._short = style == Qt.ToolButtonIconOnly
        self.updateGeometry()
        self.update()

    def set_hidden(self, n: int):
        """n: number of types of errors not shown."""
        if n != self._hidden:
            self._hidden = n
            self.setAccessibleDescription(str(n) if n else "")
            self.resized.emit()
            self.updateGeometry()
            self.update()

    def set_open(self, on: bool):
        self._open = on
        self.update()

    def _font(self, px: int, bold=False) -> QFont:
        f = QFont(self.font())
        f.setPixelSize(px)
        f.setWeight(QFont.DemiBold if bold else QFont.Normal)
        return f

    def _parts(self) -> tuple:
        """(text, width of the text, width of the badge)."""
        from ..i18n import tr
        txt = "" if self._short else tr(self.text())
        num = max(18, QFontMetrics(self._font(11, True)).horizontalAdvance(str(self._hidden)) + 10) \
            if self._hidden else 0
        return txt, QFontMetrics(self._font(13, True)).horizontalAdvance(txt) if txt else 0, num

    def sizeHint(self):  # noqa: N802
        _t, tw, num = self._parts()
        return QSize(9 + 18 + (tw + 7 if tw else 0) + (num + 5 if num else 0) + 6 + 12 + 8, 32)

    minimumSizeHint = sizeHint

    def paintEvent(self, ev):  # noqa: N802
        from ..theme import accent
        c = _colors()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lit = self._open or self.hasFocus()
        p.setPen(QPen(QColor(accent()) if lit else QColor(128, 128, 128, 140), 1))
        p.setBrush(QColor(128, 128, 128, 75 if self.underMouse() or self._open else 28))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 6, 6)
        col = QColor(c["text"])
        cy = self.height() / 2
        p.setPen(QPen(col, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        # eye: two arcs and the iris
        e = QPainterPath(QPointF(9.5, cy))
        e.cubicTo(QPointF(13, cy - 7.4), QPointF(23, cy - 7.4), QPointF(26.5, cy))
        e.cubicTo(QPointF(23, cy + 7.4), QPointF(13, cy + 7.4), QPointF(9.5, cy))
        p.drawPath(e)
        p.drawEllipse(QPointF(18, cy), 2.6, 2.6)
        x = 9 + 18
        txt, tw, num = self._parts()
        if txt:
            p.setFont(self._font(13, True))
            p.drawText(QRectF(x + 7, 0, tw + 2, self.height()), Qt.AlignLeft | Qt.AlignVCenter, txt)
            x += 7 + tw
        if num:
            r = QRectF(x + 5, cy - 9, num, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(128, 128, 128, 90))
            p.drawRoundedRect(r, 9, 9)
            p.setPen(col)
            p.setFont(self._font(11, True))
            p.drawText(r, Qt.AlignCenter, str(self._hidden))
            x += 5 + num
        p.setPen(QPen(col, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        s = -1 if self._open else 1
        p.drawPolyline([QPointF(x + 7, cy - 2 * s), QPointF(x + 11.5, cy + 2.4 * s), QPointF(x + 16, cy - 2 * s)])


class _Row(QCheckBox):
    """Line of the panel: the whole line can be clicked; colour of the type and number of measures."""

    def __init__(self, text: str, color=None, parent=None):
        super().__init__(text, parent)
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        if color is not None:
            from .issues_panel import _dot_icon
            self.setIcon(_dot_icon(color))
            self.setIconSize(QSize(10, 10))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 9, 0)
        self.num = QLabel("")
        self.num.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.num, 0, Qt.AlignRight | Qt.AlignVCenter)

    def set_count(self, n: int):
        dim = _colors()["dim"]
        self.num.setText(str(n))
        self.num.setStyleSheet("font-size:13px;background:transparent;" +
                               ("font-weight:600;" if n else f"color:{dim};"))
        self.setProperty("none", not n)
        self.style().unpolish(self)
        self.style().polish(self)

    def hitButton(self, pos):  # noqa: N802
        return self.rect().contains(pos)

    def sizeHint(self):  # noqa: N802
        s = super().sizeHint()
        return QSize(s.width() + 60, 32)

    def minimumSizeHint(self):  # noqa: N802
        return self.sizeHint()


class DisplayPanel(QFrame):
    """Panel of the button; it stays open while boxes are ticked."""

    def __init__(self, win, button: DisplayButton):
        super().__init__(win, Qt.Popup)
        from ..theme import accent
        self.win, self.button = win, button
        self._hidden_at = 0.0
        c = _colors()
        self.setObjectName("displaypanel")
        self.setStyleSheet(
            f"QFrame#displaypanel{{background:{c['panel']};border:1px solid rgba(128,128,128,150);}}"
            f"QFrame#displaypanel QCheckBox{{color:{c['text']};font-size:13px;padding-left:9px;spacing:9px;"
            "border-radius:5px;}"
            f"QFrame#displaypanel QCheckBox[none=\"true\"]{{color:{c['dim']};}}"
            "QFrame#displaypanel QCheckBox:hover,QFrame#displaypanel QCheckBox:focus{background:rgba(128,128,128,50);}"
            f"QFrame#displaypanel QLabel{{color:{c['text']};background:transparent;}}"
            f"QFrame#displaypanel QToolButton{{border:0;border-radius:4px;padding:2px 6px;font-size:12px;"
            f"color:{accent()};background:transparent;}}"
            "QFrame#displaypanel QToolButton:hover{background:rgba(128,128,128,60);}")
        v = QVBoxLayout(self)
        v.setContentsMargins(8, 8, 8, 8)
        v.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(9, 0, 3, 3)
        head.setSpacing(2)
        head.addWidget(self._title("Erreurs affichées"), 1)
        self.all_b, self.none_b = QToolButton(self), QToolButton(self)
        for b, txt, off in ((self.all_b, "Toutes", False), (self.none_b, "Aucune", True)):
            b.setText(txt)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, off=off: self._set_all(off))
            head.addWidget(b)
        v.addLayout(head)
        self.rows: dict = {}
        for key, label in KINDS:
            cat = "" if key == "rhythm" else "alt" if key in ("accidentals", "repeated_accidental") else "oth"
            r = _Row(label, win.ISSUE_COLORS[cat], self)
            r.clicked.connect(lambda _on: self._kinds_changed())
            v.addWidget(r)
            self.rows[key] = r
        line = QWidget(self)
        line.setFixedHeight(1)
        line.setStyleSheet("background:rgba(128,128,128,110);")
        v.addSpacing(6)
        v.addWidget(line)
        v.addSpacing(8)
        t2 = self._title("Sur la partition")
        t2.setContentsMargins(9, 0, 0, 3)
        v.addWidget(t2)
        self.marks = _Row("Repères de durée et d'altération", None, self)
        self.marks.setToolTip("Valeur en trop ou manquante (rythme) et notes en cause (altérations)")
        self.marks.clicked.connect(win.set_error_marks)
        self.overlay = _Row("Reconnaissance sur l'original", None, self)
        self.overlay.clicked.connect(lambda _on: win.overlay_act.trigger())
        self.restored = _Row("Image restaurée", None, self)
        self.restored.setToolTip("Basculer entre l'image d'origine et l'image restaurée par le réseau "
                                 "(pages restaurées seulement)")
        self.restored.clicked.connect(lambda on: win.restored_act.setChecked(on))
        for r in (self.marks, self.overlay, self.restored):
            v.addWidget(r)
        self.setMinimumWidth(310)
        button.clicked.connect(self.toggle)

    def _title(self, text: str) -> QLabel:
        t = QLabel(text, self)
        t.setStyleSheet(f"font-size:12px;font-weight:600;color:{_colors()['dim']};")
        return t

    def _set_all(self, off: bool):
        for r in self.rows.values():
            r.setChecked(not off)
        self._kinds_changed()

    def _kinds_changed(self):
        self.win.set_kinds_off({k for k, r in self.rows.items() if not r.isChecked()})
        self.fill()

    def fill(self):
        """Boxes and numbers, from the settings and the errors of the score."""
        w = self.win
        off, n = w._kinds_off(), {}
        for i in getattr(w, "all_issues", None) or []:
            n.setdefault(w._issue_kind(i), set()).add((i.part_index, i.measure_index))
        for key, r in self.rows.items():
            r.setChecked(key not in off)
            r.set_count(len(n.get(key, ())))
            r.setVisible(key not in RARE or key in n or key in off)
        self.marks.setChecked(w.error_marks_on())
        self.overlay.setChecked(w.overlay_act.isChecked())
        self.restored.setChecked(w.restored_act.isChecked())
        page = w.current_page
        self.restored.setVisible(page is not None and os.path.exists(w.project.restored_path(page)))
        self.adjustSize()

    def toggle(self):
        if self.isVisible() or time.monotonic() - self._hidden_at < 0.25:
            self.hide()             # (the click that has just closed the panel does not open it again)
            return
        self.fill()
        b = self.button
        p = b.mapToGlobal(QPoint(0, b.height() + 4))
        scr = b.screen().availableGeometry() if b.screen() else None
        if scr is not None:
            p.setX(max(scr.left(), min(p.x(), scr.right() - self.width())))
        self.move(p)
        self.show()

    def showEvent(self, ev):  # noqa: N802
        super().showEvent(ev)
        self.button.set_open(True)

    def hideEvent(self, ev):  # noqa: N802
        super().hideEvent(ev)
        self._hidden_at = time.monotonic()
        self.button.set_open(False)
