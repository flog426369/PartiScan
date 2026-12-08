"""Background recognition, page by page (like PhotoScore).

Pages are read in order, in batches (the 1st page alone, to start correcting as soon as
possible, then as many pages as there are reading processes). Each batch is read,
assembled and checked (HOMR) outside the interface thread, without touching the score; it
is then inserted into the score by the interface thread. Meanwhile, the user works on the
pages already recognised; the pages waiting or being read are locked (only stopping the
recognition is possible there). The recognised score view shows, on an unrecognised page,
"Page non transcrite" and a button to recognise it.
"""
from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


READ_SHARE = 0.3  # share of a page's gauge for the reading; the rest: check (HOMR)
# (0.7 before 0.49.20, 0.5 in 0.49.20-21, 0.25 in 0.49.22: reading the notes with HOMR takes the most time,
# the gauge stayed stuck at 70 % for a long time)


def homr_stage() -> str:
    """Label of the 2nd stage: with the "HOMR" engine, it is the note reading itself (PartiScan
    read the structure: staves, measures, instruments); otherwise a check."""
    try:
        from ..omr import homr_reader as _HR
        if _HR.ONLY[0]:
            return "lecture des notes (HOMR)"
    except Exception:  # noqa: BLE001
        pass
    return "vérification (HOMR)"


def import_os():
    import os
    return os


class BackgroundReader(QThread):
    batch_started = Signal(list)              # indices of the pages of the batch
    page_progress = Signal(int, float, str)   # page, fraction, stage
    batch_ready = Signal(object, list, list)  # score of the batch, pages, remarks
    homr_ready = Signal(object, list, list)   # copie relue (HOMR), pages, remarques
    all_done = Signal(list, str)              # remarques, erreur

    def __init__(self, project, pages):
        super().__init__()
        self.project = project
        self._lock = threading.Lock()
        self._queue = sorted(pages, key=lambda p: p.index)
        self.cancel = False
        self.current: list[int] = []
        self._merged = threading.Event()
        self._ho_lock = threading.Lock()      # one hand-over to the interface thread at a time
        self._homr_thread = None              # check (HOMR) of the previous batch
        self._homr_idx: list[int] = []
        self.first = True
        self._first_done = False
        self._beat = 0.0      # last sign of life (blocking watchdog)
        self._beat_what = ""

    # ------------------------------------------------ surveillance
    def beat(self, what: str = "") -> None:
        import time as _t
        self._beat = _t.monotonic()
        if what:
            self._beat_what = what

    def _watchdog(self) -> None:
        """Reading with no sign of life for 3 minutes: the stack of each thread is written to the
        log (to find a blockage), once per blockage."""
        import sys as _sys
        import time as _t
        import traceback as _tb
        dumped = 0.0
        limit = float(import_os().environ.get("PS_WATCHDOG", "180") or 180)
        while not self.isFinished() and not self.cancel:
            _t.sleep(5)
            idle = _t.monotonic() - self._beat
            if idle < limit or dumped == self._beat:
                continue
            dumped = self._beat
            try:
                from ..crashlog import log as _log
                names = {th.ident: th.name for th in threading.enumerate()}
                lines = [f"lecture sans progrès depuis {idle:.0f} s (dernière étape : {self._beat_what}) ; "
                         f"file : {len(self._queue)} page(s), en cours : {self.current}, "
                         f"vérification : {self._homr_idx}"]
                for tid, fr in _sys._current_frames().items():
                    lines.append(f"--- fil {names.get(tid, tid)}")
                    lines += [ln.rstrip() for ln in _tb.format_stack(fr)[-12:]]
                _log("\n".join(lines))
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------ file d'attente
    def add(self, pages) -> None:
        with self._lock:
            have = {p.index for p in self._queue} | set(self.current)
            self._queue += [p for p in pages if p.index not in have]
            self._queue.sort(key=lambda p: p.index)

    def pending(self) -> set:
        with self._lock:
            return {p.index for p in self._queue} | set(self.current) | set(self._homr_idx)

    def _next_batch(self):
        from .. import parallel_read as PR
        with self._lock:
            if not self._queue:
                return []
            n = max(1, PR.n_workers(len(self._queue)))
            if not self.first:
                # following batches: two pages per reading process. The HOMR check of a batch happens while
                # the next one is read; with one page per process, each batch waited for its slowest page
                # while the other processes sat idle (PS_BATCHX=1: old splitting)
                try:
                    k = int(import_os().environ.get("PS_BATCHX", "2") or 2)
                except ValueError:
                    k = 2
                n = max(1, min(len(self._queue), n * max(1, k)))
            if self.first and import_os().environ.get("PS_FIRSTALONE"):
                n = 1  # old behaviour: 1st page only
            self.first = False
            batch, self._queue = self._queue[:n], self._queue[n:]
            self.current = [p.index for p in batch] + [i for i in self._homr_idx]
            self.beat(f"lot des pages {batch[0].index + 1}-{batch[-1].index + 1}")
            return batch

    def merged(self) -> None:
        """Called by the interface thread when the batch is inserted."""
        self._merged.set()

    def _handoff(self, signal, obj, idx, w):
        """Hands a result over to the interface thread and waits until it has inserted it (one
        hand-over at a time: the reading and the check of the previous batch overlap)."""
        with self._ho_lock:
            self._merged.clear()
            self.beat(f"remise à l'interface ({'vérification' if signal is self.homr_ready else 'lecture'}, "
                      f"pages {[i + 1 for i in idx]})")
            signal.emit(obj, idx, w)
            while not self._merged.wait(0.2):
                if self.cancel:
                    break
            self.beat("remise faite")

    def _wait_homr(self) -> None:
        t = self._homr_thread
        if t is not None:
            t.join()
        self._homr_thread = None

    def _start_homr(self, idx, warnings) -> None:
        """Check (HOMR) of an inserted batch, in a separate thread: the next batch is read
        meanwhile (previously, the reading processes waited for HOMR to finish)."""
        proxy = self.project.homr_prepare()   # copy taken while the score is stable

        def vprog(n, total, _msg, idx=idx):
            # (progress per page: per_page; here, only the sign of life)
            self.beat()

        def per_page(pg, done, total, idx=idx):
            self.beat()
            if pg in idx:
                f = READ_SHARE + (1.0 - READ_SHARE) * min(1.0, done / max(1, total))
                self.page_progress.emit(int(pg), f, homr_stage())
        vprog.per_page = per_page

        def job():
            try:
                try:
                    from ..omr import homr_reader as _HR
                    with self._lock:
                        _HR.BOOST[0] = not self._queue   # nothing left to read: all cores for HOMR
                except Exception:  # noqa: BLE001
                    pass
                for i in idx:
                    self.page_progress.emit(int(i), READ_SHARE, homr_stage())
                checked, w2 = self.project.homr_batch(idx, progress=vprog, proxy=proxy)
                warnings.extend(w2)
                if not self.cancel:
                    self._handoff(self.homr_ready, checked, idx, w2)
            except Exception:  # noqa: BLE001
                warnings.append("Vérification impossible : " + traceback.format_exc()[-300:])
            finally:
                with self._lock:
                    self._homr_idx = [i for i in self._homr_idx if i not in idx]
                    self.current = [i for i in self.current if i not in idx]
        self._homr_idx = list(idx)
        t = threading.Thread(target=job, name="homr", daemon=True)
        self._homr_thread = t
        t.start()

    # ------------------------------------------------ reading
    def run(self):
        warnings: list[str] = []
        err = ""
        def _pp(i, f, s_):
            self.beat()
            if s_ == "end":
                s_ = "structure lue, en attente de HOMR"
            self.page_progress.emit(int(i), READ_SHARE * float(f), str(s_))
        self.project.page_progress = _pp
        self.beat("start")
        threading.Thread(target=self._watchdog, name="surveillance", daemon=True).start()
        self.project._keep_pool = True   # reading processes kept from one batch to the next
        pipe = not import_os().environ.get("PS_NOPIPELINE")
        try:
            while not self.cancel:
                batch = self._next_batch()
                if not batch:
                    break
                self.batch_started.emit([p.index for p in batch])
                first_idx = batch[0].index if (len(batch) > 1 and not self._first_done) else None
                self._first_done = True

                def early(sc0, idx0, w0):
                    # 1st page: inserted and checked while the next ones are read
                    warnings.extend(w0)
                    if self.cancel or sc0 is None:
                        return
                    self._handoff(self.batch_ready, sc0, idx0, w0)
                    if self.cancel:
                        return
                    checked0, w02 = self.project.homr_batch(idx0)
                    warnings.extend(w02)
                    if not self.cancel:
                        self._handoff(self.homr_ready, checked0, idx0, w02)
                    with self._lock:
                        self.current = [i for i in self.current if i not in idx0]
                new_score, idx, w = self.project.read_batch(
                    batch, progress=None, cancelled=lambda: self.cancel,
                    early=(first_idx, early) if first_idx is not None else None)
                warnings += w
                if self.cancel:
                    break
                if new_score is not None:
                    if pipe:
                        # previous batch still being checked: its result is inserted before this batch (page
                        # order, a single check at a time)
                        self._wait_homr()
                    self._handoff(self.batch_ready, new_score, idx, w)
                    if self.cancel:
                        break
                    if pipe:
                        self._start_homr(idx, warnings)
                    else:
                        # check of the wrong measures (HOMR) on a copy; the page stays locked until the
                        # re-read measures are taken back
                        def vprog(n, total, _msg, idx=idx):
                            f = READ_SHARE + (1.0 - READ_SHARE) * min(1.0, n / max(1, total))
                            for i in idx:
                                self.page_progress.emit(int(i), f, homr_stage())
                        vprog(0, 1, "")
                        checked, w2 = self.project.homr_batch(idx, progress=vprog)
                        warnings += w2
                        if self.cancel:
                            break
                        self._handoff(self.homr_ready, checked, idx, w2)
                with self._lock:
                    self.current = list(self._homr_idx)
        except Exception:  # noqa: BLE001
            err = traceback.format_exc()
        finally:
            try:
                self._wait_homr()   # last check
            except Exception:  # noqa: BLE001
                pass
            try:
                from .. import parallel_read as _PR
                _PR.shutdown_pool()   # reading processes kept between batches: released
            except Exception:  # noqa: BLE001
                pass
            self.project.page_progress = None
            self.project._keep_pool = False
            with self._lock:
                self.current = []
                if self.cancel:
                    self._queue = []
        self.all_done.emit(warnings, err)


class Spinner(QWidget):
    """Waiting animation (rotating arc)."""

    def __init__(self, parent=None, size=46):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._a = 0
        self._t = QTimer(self)
        self._t.setInterval(30)
        self._t.timeout.connect(self._tick)

    def showEvent(self, ev):  # noqa: N802
        self._t.start()
        super().showEvent(ev)

    def hideEvent(self, ev):  # noqa: N802
        self._t.stop()
        super().hideEvent(ev)

    def _tick(self):
        self._a = (self._a + 12) % 360
        self.update()

    def paintEvent(self, _ev):  # noqa: N802
        from ..theme import accent
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(5, 5, self.width() - 10, self.height() - 10)
        pen = QPen(QColor(128, 128, 128, 70), 5)
        p.setPen(pen)
        p.drawEllipse(r)
        pen.setColor(QColor(accent()))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, -self._a * 16, 100 * 16)


class PageOverlay(QWidget):
    """Overlay on the recognised score: page being recognised (animation, stop button) or page
    not transcribed (recognition button)."""
    stop_clicked = Signal()
    read_clicked = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setObjectName("pageoverlay")
        from ..theme import colors
        c = colors()
        self.setStyleSheet(f"QWidget#pageoverlay{{background:rgba(120,120,120,150);}}"
                           f"QWidget#box{{background:{c['label_bg']};border-radius:10px;}}"
                           f"QLabel{{color:{c['label_fg']};font-size:15px;}}")
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        box = QWidget()
        box.setObjectName("box")
        box.setAttribute(Qt.WA_StyledBackground, True)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(28, 20, 28, 20)
        bl.setSpacing(12)
        self.spinner = Spinner()
        bl.addWidget(self.spinner, 0, Qt.AlignHCenter)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        bl.addWidget(self.label)
        self.detail = QLabel()
        self.detail.setAlignment(Qt.AlignCenter)
        self.detail.setStyleSheet("font-size:12px;")
        bl.addWidget(self.detail)
        self.button = QPushButton()
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self._clicked)
        bl.addWidget(self.button, 0, Qt.AlignHCenter)
        lay.addWidget(box, 0, Qt.AlignHCenter)
        lay.addStretch(2)
        self.mode = ""
        self.hide()

    def _clicked(self):
        (self.stop_clicked if self.mode in ("reading", "queued") else self.read_clicked).emit()

    def set_mode(self, mode: str, page_no: int = 0, detail: str = ""):
        """mode: "reading", "queued", "unread" or "" (hidden)."""
        self.mode = mode
        if not mode:
            self.hide()
            return
        if mode == "reading":
            self.label.setText(f"Reconnaissance de la page {page_no} en cours…")
            self.button.setText("Arrêter la reconnaissance")
        elif mode == "queued":
            self.label.setText(f"Page {page_no} en attente de reconnaissance")
            self.button.setText("Arrêter la reconnaissance")
        else:
            self.label.setText(f"Page {page_no} non transcrite")
            self.button.setText("Lire cette page (mode Reconnaissance)")
        self.spinner.setVisible(mode in ("reading", "queued"))
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.follow()
        self.show()
        self.raise_()

    def follow(self):
        """Covers exactly the recognised score view."""
        tgt = getattr(self, "target", None)
        if tgt is not None:
            self.setGeometry(tgt.geometry())
