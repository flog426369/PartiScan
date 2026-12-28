"""Notifications that fade away (instead of the static messages of the status bar).

A status-bar message (statusBar().showMessage) is shown at the bottom left of the window,
in a bubble that fades away by itself; right after an undoable change, the bubble offers
"Undo". Each message is kept in the bell's history (debug mode). A message can carry a detailed
report ("Details" button: reading remarks, comparison with the parts, export conformance).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QGraphicsOpacityEffect, QFrame, QHBoxLayout, QLabel, QStatusBar, QToolButton


class Toast(QFrame):
    """Notification bubble, above the central area of the window."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 8, 10)
        lay.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        lay.addWidget(self.dot, 0, Qt.AlignTop)
        self._apply_style()
        self.text = QLabel("")
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(380)
        lay.addWidget(self.text, 1)
        self.undo_b = QToolButton()
        self.undo_b.setText("Annuler")
        self.undo_b.setCursor(Qt.PointingHandCursor)
        self.undo_b.clicked.connect(self._undo)
        lay.addWidget(self.undo_b)
        self._details = None
        self.details_b = QToolButton()
        self.details_b.setText("Détails")
        self.details_b.setCursor(Qt.PointingHandCursor)
        self.details_b.clicked.connect(self._show_details)
        self.details_b.hide()
        lay.addWidget(self.details_b)
        close = QToolButton()
        close.setObjectName("close")
        close.setText("✕")
        close.setToolTip("Fermer")
        close.clicked.connect(self._fade_out)
        lay.addWidget(close)
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(1.0)
        self.setGraphicsEffect(self._fx)
        self._anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._anim.setDuration(350)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._anim_done)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self.hide()

    def show_message(self, text: str, timeout_ms: int = 0, undo: bool = False, details=None,
                     action=None):
        """action: (text, function) of a button in place of "Undo"."""
        text = " ".join(str(text or "").split())
        if not text:
            return
        self.text.setText(text)
        self._action = action[1] if action else None
        self.undo_b.setText(action[0] if action else "Annuler")
        self.undo_b.setVisible(bool(undo or action))
        self._details = details
        self.details_b.setVisible(details is not None)
        if details is not None:
            timeout_ms = max(int(timeout_ms or 0), 10000)
        self._apply_style()   # follows a change of main colour
        self._anim.stop()
        self._fx.setOpacity(1.0)
        self.adjustSize()
        self._place()
        self.show()
        self.raise_()
        # duration: that of the message (at least 4 s, more for a long text), 6 s by default
        t = timeout_ms if timeout_ms and timeout_ms > 0 else 6000
        t = max(4000, min(15000, t, 2500 + 45 * len(text)) if timeout_ms else t)
        self._timer.start(t)

    def attach_details(self, title: str, text: str) -> bool:
        """Detailed report added to the bubble on screen; False if no bubble is shown."""
        if not self.isVisible() or self._fx.opacity() < 0.5:
            return False
        self._details = (title, text)
        self.details_b.show()
        self._anim.stop()
        self._fx.setOpacity(1.0)
        self.adjustSize()
        self._place()
        self._timer.start(10000)
        return True

    def _show_details(self):
        if self._details is not None:
            show_details(self.win, *self._details)

    def _place(self):
        w = self.win
        cw = w.centralWidget()
        if cw is None:
            return
        r = cw.geometry()
        sz = self.sizeHint()
        self.resize(min(sz.width(), 460), sz.height())
        # bottom left: on the right, the bubble covered the palettes and the buttons used while correcting
        x = r.left() + 18
        y = r.bottom() - self.height() - 18
        tabs = getattr(getattr(w, "structure_pane", None), "view_tabs", None)
        try:
            if tabs is not None and tabs.isVisible():   # Recognition mode: above the tabs of the bottom, not on them
                y = tabs.mapTo(w, tabs.rect().topLeft()).y() - self.height() - 8
        except RuntimeError:
            pass   # (tabs of a pane being rebuilt)
        self.move(x, max(r.top() + 8, y))

    def _undo(self):
        fn, self._action = getattr(self, "_action", None), None
        if fn is not None:
            self._fade_out()
            fn()
            return
        a = getattr(self.win, "undo_act", None)
        if a is not None and a.isEnabled():
            a.trigger()
        self._fade_out()

    def _fade_out(self):
        self._timer.stop()
        self._anim.stop()
        self._anim.setStartValue(self._fx.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _anim_done(self):
        if self._fx.opacity() <= 0.01:
            self.hide()

    def _apply_style(self):
        """Dark bubble ("snackbar"); links and dot in the chosen main colour, lightened for the dark background."""
        from PySide6.QtGui import QColor
        from ..theme import accent
        c = QColor(accent())
        h, s_, l_, _a = c.getHslF()
        link = QColor.fromHslF(h, min(1.0, s_), max(l_, 0.68)).name()
        hover = QColor.fromHslF(h, min(1.0, s_), max(l_, 0.80)).name()
        self.setStyleSheet("QFrame#toast{background:#2a2c31;border-radius:10px;}"
                           "QFrame#toast QLabel{color:#e8e9eb;font-size:13px;}"
                           f"QFrame#toast QToolButton{{color:{link};border:0;background:transparent;font-size:13px;"
                           "font-weight:600;padding:0 4px;}"
                           f"QFrame#toast QToolButton:hover{{color:{hover};}}"
                           "QFrame#toast QToolButton#close{color:#9da1a8;font-weight:400;}")
        if hasattr(self, "dot"):
            self.dot.setStyleSheet(f"background:{link};border-radius:4px;")

    def enterEvent(self, ev):  # noqa: N802 — the bubble stays while the mouse is over it
        self._timer.stop()
        self._anim.stop()
        self._fx.setOpacity(1.0)
        super().enterEvent(ev)

    def leaveEvent(self, ev):  # noqa: N802
        self._timer.start(2500)
        super().leaveEvent(ev)


class ToastStatusBar(QStatusBar):
    """Status bar whose messages (called from Python) are shown as bubbles."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.toast = Toast(win)
        self._last = ("", 0.0)

    def showMessage(self, text, timeout=0):  # noqa: N802
        text = str(text or "")
        if not text.strip() or text.strip() == "Prêt":
            return super().showMessage(text, timeout)
        win = self.win
        details = win.__dict__.pop("_toast_details", None)   # report attached to this message
        # undoable message: a change has just been made (undo stack changed)
        ua = getattr(win, "undo_act", None)
        undo = time.time() - float(getattr(win, "_undo_changed_at", 0.0)) < 1.5 and ua is not None \
            and ua.isEnabled()
        from ..i18n import tr
        text = tr(text)   # bubble and history in the interface language
        self.toast.show_message(text, int(timeout or 0), undo, details)
        if text != self._last[0] or time.time() - self._last[1] > 30:
            nb = getattr(win, "notif_button", None)
            if nb is not None and hasattr(nb, "add_quiet"):
                nb.add_quiet(text)
        self._last = (text, time.time())
        super().clearMessage()


def show_details(win, title: str, text: str):
    """Detailed report of a notification, in a small window."""
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit, QVBoxLayout
    from ..i18n import tr
    dlg = QDialog(win)
    dlg.setWindowTitle(tr(title))
    dlg.setAttribute(Qt.WA_DeleteOnClose)
    lay = QVBoxLayout(dlg)
    ed = QPlainTextEdit()
    ed.setReadOnly(True)
    ed.setPlainText("\n".join(tr(line) for line in str(text or "").split("\n")))
    lay.addWidget(ed)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.rejected.connect(dlg.reject)
    lay.addWidget(bb)
    dlg.resize(560, 360)
    dlg.show()
    return dlg


def install(win):
    """Status-bar messages → bubble; history in the bell."""
    sb = ToastStatusBar(win)
    win.setStatusBar(sb)
    win.toast = sb.toast
    return sb.toast
