"""Guided tours: every text is translated, the bubbles go through their steps, the tours are
offered once."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget  # noqa: E402

from partiscan.gui import tour  # noqa: E402
from partiscan.i18n_runtime import RUNTIME  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def test_every_text_translated():
    for ch, steps in tour.STEPS.items():
        for _t, title, text in steps:
            for s in (title, text):
                assert s in RUNTIME and all(RUNTIME[s]), (ch, s)
                if "<b>" in s:
                    assert all(v.count("<b>") == s.count("<b>") for v in RUNTIME[s]), s


def test_overlay_steps_and_finish():
    _app()
    w = QWidget()
    w.resize(800, 500)
    lay = QVBoxLayout(w)
    a, b = QLabel("a"), QLabel("b")
    lay.addWidget(a)
    lay.addWidget(b)
    w.show()
    tour.STEPS["_t"] = [(lambda win: a, "x", "y"), (None, "x2", "y2"), (lambda win: None, "x3", "y3")]
    ended = []
    try:
        ov = tour.TourOverlay(w, ["_t"], on_done=ended.append)
        assert ov.hole is not None and ov.hole.intersects(a.geometry())
        assert not ov.bubble.geometry().intersects(ov.hole)
        ov.forward()
        assert ov.hole is None
        ov.forward()
        assert ov.bubble.next.text() in ("Terminer", "Finish")
        ov.forward()
        assert ended == [False]
    finally:
        del tour.STEPS["_t"]


class _Win(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(os.path.join(os.environ.get("TMPDIR", "/tmp"), "ps_tour_test.ini"),
                                  QSettings.IniFormat)
        self.settings.clear()
        self.mode = "home"

    def set_mode(self, m):
        self.mode = m


def test_offered_once():
    _app()
    w = _Win()
    w.resize(600, 400)
    w.show()
    t = tour.Tours(w)
    t.offer_at_start()
    assert t.running() and t.done("main")
    t.current.finish(True)
    assert not t.running()
    t.offer_at_start()
    assert not t.running()          # already seen
    t.reset()
    assert not t.done("main") and t.enabled()
    t._never()
    t.offer_at_start()
    assert not t.running()          # "Don't offer again"
