"""Waiting indicators: animated spinner and gauge.

- BusyIndicator: in the status bar, for background jobs (image preparation, part search,
  staff detection…); several jobs at once, the most recent is shown, with the number of
  running jobs.
- wait_for(): waiting for a job the interface needs right away; an overlay covers the
  window with the spinner, the text and the gauge, the interface stays animated (events are
  processed, except clicks and keys).
"""
from __future__ import annotations

import time

from PySide6.QtCore import QEventLoop, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget


def _accent() -> str:
    try:
        from ..theme import accent
        return accent()
    except Exception:  # noqa: BLE001
        return "#1e88e5"


class Spinner(QWidget):
    """Waiting spinner (rotating arc)."""

    def __init__(self, size: int = 18, parent=None, color: str | None = None):
        super().__init__(parent)
        self._size = size
        self._angle = 0
        self._color = color
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(size, size)

    def sizeHint(self):  # noqa: N802
        return QSize(self._size, self._size)

    def start(self):
        if not self._timer.isActive():
            self._timer.start(40)
        self.show()

    def stop(self):
        self._timer.stop()

    def _tick(self):
        self._angle = (self._angle + 24) % 360
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = max(2.0, self._size / 7)
        r = QRectF(w, w, self._size - 2 * w, self._size - 2 * w)
        p.setPen(QPen(QColor(128, 128, 128, 60), w))
        p.drawEllipse(r)
        pen = QPen(QColor(self._color or _accent()), w)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._angle * 16, 100 * 16)
        p.end()


class BusyIndicator(QWidget):
    """Status bar: spinner, text and gauge of the running jobs (key → (text, done, total))."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 8, 0)
        lay.setSpacing(6)
        self.spin = Spinner(16, self)
        self.label = QLabel("")
        self.bar = QProgressBar()
        self.bar.setFixedWidth(140)
        self.bar.setFixedHeight(10)
        self.bar.setTextVisible(False)
        lay.addWidget(self.spin)
        lay.addWidget(self.label)
        lay.addWidget(self.bar)
        self.jobs: dict = {}
        self.hide()

    def start(self, key: str, text: str, total: int = 0):
        self.jobs[key] = [text, 0, int(total or 0), time.time()]
        self._show()

    def update_job(self, key: str, done: int | None = None, total: int | None = None, text: str | None = None):
        j = self.jobs.get(key)
        if j is None:
            return
        if text is not None:
            j[0] = text
        if done is not None:
            j[1] = int(done)
        if total is not None:
            j[2] = int(total)
        self._show()

    def stop(self, key: str):
        self.jobs.pop(key, None)
        self._show()

    def busy(self) -> bool:
        return bool(self.jobs)

    def _show(self):
        if not self.jobs:
            self.spin.stop()
            self.hide()
            return
        key = max(self.jobs, key=lambda k: self.jobs[k][3])
        text, done, total, _t = self.jobs[key]
        more = len(self.jobs) - 1
        self.label.setText(text + (f"  (+{more} autre{'s' if more > 1 else ''})" if more > 0 else ""))
        if total > 0:
            self.bar.setRange(0, total)
            self.bar.setValue(min(done, total))
            self.bar.setToolTip(f"{min(done, total)} / {total}")
        else:
            self.bar.setRange(0, 0)   # no total: animated gauge
        self.spin.start()
        self.show()


class _Veil(QWidget):
    """Overlay on the window: central card with spinner, text and gauge."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("background:rgba(0,0,0,70);")
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignCenter)
        card = QWidget(self)
        card.setObjectName("busycard")
        card.setStyleSheet("QWidget#busycard{background:palette(window);border-radius:10px;}"
                           "QLabel{background:transparent;font-size:15px;}")
        card.setFixedWidth(420)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 18, 22, 18)
        cl.setSpacing(10)
        row = QHBoxLayout()
        self.spin = Spinner(28, card)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        row.addWidget(self.spin)
        row.addWidget(self.label, 1)
        cl.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setTextVisible(True)
        self.bar.setFixedHeight(14)
        cl.addWidget(self.bar)
        outer.addWidget(card)

    def set_state(self, text, done, total):
        self.label.setText(text)
        if total and total > 0:
            self.bar.setRange(0, int(total))
            self.bar.setValue(int(min(done, total)))
            self.bar.setFormat(f"{int(min(done, total))} / {int(total)}")
        else:
            self.bar.setRange(0, 0)
            self.bar.setFormat("")


def wait_for(win, done, text: str, progress=None, delay_ms: int = 250, timeout: float = 0.0) -> bool:
    """Waits until done() is true while keeping the interface animated; beyond delay_ms, an
    overlay shows the spinner, the text and the gauge (progress() → (done, total) or None).
    Clicks and keys are ignored during the wait. Returns done()."""
    if done():
        return True
    t0 = time.time()
    veil = None
    loop = QEventLoop()
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        while not done():
            if timeout and time.time() - t0 > timeout:
                break
            if veil is None and (time.time() - t0) * 1000 >= delay_ms:
                veil = _Veil(win)
                veil.setGeometry(win.rect())
                veil.show()
                veil.raise_()
                veil.spin.start()
            if veil is not None:
                d, n = (progress() if progress else None) or (0, 0)
                veil.set_state(text, d, n)
            loop.processEvents(QEventLoop.ExcludeUserInputEvents | QEventLoop.AllEvents, 50)
            time.sleep(0.02)
    finally:
        QApplication.restoreOverrideCursor()
        if veil is not None:
            veil.spin.stop()
            veil.hide()
            veil.deleteLater()
    return done()


class ReadingBadge(QWidget):
    """Small card at the top of a page view while that page is being read: spinner, text, gauge (the
    rest of the view stays usable)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setObjectName("readbadge")
        self.setStyleSheet("QWidget#readbadge{background:rgba(30,30,30,215);border-radius:9px;}"
                           "QLabel{background:transparent;color:white;font-size:13px;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 7, 14, 7)
        lay.setSpacing(9)
        self.spin = Spinner(18, self)
        self.label = QLabel("")
        self.bar = QProgressBar()
        self.bar.setFixedWidth(110)
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet("QProgressBar{background:rgba(255,255,255,45);border:none;border-radius:4px;}"
                               f"QProgressBar::chunk{{background:{_accent()};border-radius:4px;}}")
        lay.addWidget(self.spin)
        lay.addWidget(self.label)
        lay.addWidget(self.bar)
        self.hide()

    def set_state(self, text: str, frac: float | None):
        self.label.setText(text)
        if frac is None:
            self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, 100)
            self.bar.setValue(int(max(0.0, min(1.0, frac)) * 100))
        self.adjustSize()
        p = self.parentWidget()
        if p is not None:
            self.move(max(0, (p.width() - self.width()) // 2), 12)
        if not self.isVisible():
            self.show()
            self.raise_()
            self.spin.start()

    def done(self):
        self.spin.stop()
        self.hide()
