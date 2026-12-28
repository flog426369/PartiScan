"""Automatic preparation of the images in the background, shown on the pages of the Score panel like a reading:
the page fills from left to right, the next ones wait under a grey veil."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QObject, QTimer


class PrepProgress(QObject):
    """A preparation does not report its progress: the filling follows the time taken by the pages already
    prepared, slows down if the page takes longer and never reaches the end by itself; no figure is shown."""
    STEP = 100          # ms between two images of the animation
    FIRST = 5.0         # seconds expected for the first pages

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self._since: dict = {}      # future → start of its preparation, as seen from here
        self._took: list = []       # time taken by the last pages
        self._timer = QTimer(self)
        self._timer.setInterval(self.STEP)
        self._timer.timeout.connect(self.tick)

    def start(self):
        if not self._timer.isActive():
            self._took = []
            self._timer.start()
        self.tick()

    def tick(self):
        jobs = self.win.__dict__.get("_prep_jobs") or []
        now = time.monotonic()
        for fut in [f for f in self._since if f.done()]:
            self._took = (self._took + [now - self._since.pop(fut)])[-6:]
        mine = [(p, f) for pr, p, f in jobs if pr is self.win.project]
        now_, later = self.shares([j for j in mine if not j[1].done()], now)
        now_.update({p.index: 1.0 for p, f in mine if f.done()})     # (image about to be replaced)
        self.win.page_delegate.set_preparing(now_, later)
        if not jobs:
            self._since = {}
            self._timer.stop()

    def workers(self) -> int:
        ex = self.win.__dict__.get("_prep_proc_pool") or self.win.__dict__.get("_prep_pool")
        return max(1, getattr(ex, "_max_workers", 1))

    def shares(self, jobs, now: float) -> tuple:
        """({page: share done}, pages waiting) of the jobs [(page, future)], taken in this order by the workers."""
        n = self.workers()
        for _p, fut in jobs[:n]:
            self._since.setdefault(fut, now)
        usual = max(0.5, sum(self._took) / len(self._took) if self._took else self.FIRST)
        return ({p.index: 1 - math.exp(-1.6 * (now - self._since[fut]) / usual) for p, fut in jobs[:n]},
                {p.index for p, _fut in jobs[n:]})
