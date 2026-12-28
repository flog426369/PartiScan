"""Pages prepared ahead: shown at once, and never older than the score."""
import json
import os
from concurrent.futures import Future

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWebEngineWidgets")
pytest.importorskip("verovio")

from partiscan.model import BBox, Event, Measure, Note, Part, Pitch, Score  # noqa: E402


class _Pool:
    """Engraving process replaced by an immediate engraving."""
    def __init__(self):
        self.done = 0

    def submit(self, fn, *a):
        self.done += 1
        f = Future()
        f.set_running_or_notify_cancel()
        f.set_result(fn(*a))
        return f


def _score():
    ms = [Measure(number=k + 1, bbox=BBox(k // 2, 10, 10, 100, 40),
                  events=[Event(duration_type="whole", notes=[Note(pitch=Pitch("CDEF"[k], 5))])]) for k in range(4)]
    return Score(parts=[Part(id="P1", name="Flûte", measures=ms)])


@pytest.fixture
def view():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.score_view import ScoreView
    v = ScoreView()
    v._pool = _Pool()
    v.sent = []
    v.js = lambda code: v.sent.append(code)
    yield v
    v._pool = None
    v.deleteLater()
    app.processEvents()


def _shown(v, sc, w):
    v.sent.clear()
    v.render(sc, w)
    code = next(c for c in v.sent if c.startswith("setScore("))
    return json.JSONDecoder().raw_decode(code[len("setScore("):])[0]


def _drawing(pages):
    """What is drawn, without the ids (Verovio draws some at random)."""
    import re
    return re.findall(r' (?:d|x|y|width|height|points|transform)="[^"]*"', "".join(pages))


def test_page_engraved_ahead_is_used(view, monkeypatch):
    sc = _score()
    _shown(view, sc, range(0, 2))
    view.ahead(sc, range(2, 4))
    view.ahead(sc, range(2, 4))
    assert view._pool.done == 1                 # (once)
    real = view._engrave
    monkeypatch.setattr(view, "_engrave", lambda *a: pytest.fail("engraved again"))
    ahead = _shown(view, sc, range(2, 4))
    _shown(view, sc, range(0, 2))               # page seen before: at once as well
    monkeypatch.setattr(view, "_engrave", real)
    view._rendered.clear()
    fresh = _shown(view, sc, range(2, 4))
    assert len(ahead) == len(fresh) and _drawing(ahead) == _drawing(fresh) != []


def test_changed_measure_is_engraved_again(view):
    sc = _score()
    view.ahead(sc, range(2, 4))
    sc.parts[0].measures[2].events[0].notes[0].pitch = Pitch("B", 4)
    calls = []
    real = view._engrave
    view._engrave = lambda *a: calls.append(1) or real(*a)
    _shown(view, sc, range(2, 4))
    assert calls == [1]


def test_lost_process(view):
    sc = _score()

    class Broken:
        def submit(self, *_a):
            f = Future()
            f.set_running_or_notify_cancel()
            f.set_exception(RuntimeError("lost"))
            return f
    view._pool = Broken()
    view.ahead(sc, range(2, 4))
    assert _shown(view, sc, range(2, 4)) and view._ahead_off


def test_image_changed_since(tmp_path):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.page_view import PageView
    path = str(tmp_path / "p.png")
    img = QImage(40, 60, QImage.Format_RGB32)
    img.fill(QColor("white"))
    img.save(path)
    v = PageView()
    v.ahead(path)
    v._images[path].result()
    assert v._image(path)[0].width() == 40 and path not in v._images
    v.ahead(path)
    v._images[path].result()
    img.scaled(80, 60).save(path)               # retouched, rotated… in the meantime
    assert v._image(path)[0].width() == 80
    v._loader.shutdown()
    v.deleteLater()
    app.processEvents()
