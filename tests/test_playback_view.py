"""The recognised score during playback: no jump up and down, the staves being watched stay in view."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")


@pytest.fixture(scope="module")
def view():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.score_view import ScoreView
    v = ScoreView()
    v.resize(800, 600)
    v.show()
    end = time.time() + 30
    while not v._ready and time.time() < end:
        app.processEvents()
        time.sleep(.01)
    if not v._ready:
        pytest.skip("web view not available")
    yield v
    v.close()
    v.deleteLater()
    app.processEvents()


def run(view, code):
    from PySide6.QtWidgets import QApplication
    out = []
    view.page().runJavaScript(code, 0, out.append)
    end = time.time() + 20
    while not out and time.time() < end:
        QApplication.processEvents()
        time.sleep(.005)
    assert out, "no answer from the page"
    return out[0]


def page(name, tops=(20, 1300), height=1200):
    """Systems taller than the view: a high note (h), a low one (l), further to the right (hr)."""
    g = ""
    for k, y in enumerate(tops):
        i = f"{name}{k}"
        g += (f'<g class="system"><rect x="50" y="{y}" width="1500" height="{height}" fill="none" stroke="black"/>'
              f'<g class="note" id="{i}h"><rect x="100" y="{y + 60}" width="10" height="10"/></g>'
              f'<g class="note" id="{i}l"><rect x="150" y="{y + height - 60}" width="10" height="10"/></g>'
              f'<g class="note" id="{i}hr"><rect x="1000" y="{y + 60}" width="10" height="10"/></g></g>')
    return f'<svg width="1700" height="2700">{g}</svg>'


def show(view, name, **kw):
    import json
    run(view, f"setScore({json.dumps([page(name, **kw)])}, [], null); 1")


def place(view):
    return [float(x) for x in run(view, "window.scrollX + ' ' + window.scrollY").split()]


def play(view, *ids):
    import json
    run(view, f"play({json.dumps(ids)}); 1")
    return place(view)


def top_of(view, eid):
    return run(view, f"document.getElementById('{eid}').closest('g.system').getBoundingClientRect().top")


def test_replies_between_high_and_low_staves_do_not_move_the_view(view):
    show(view, "a")
    run(view, "window.scrollTo(0, 0); playStart(); 1")
    at = play(view, "a0h")
    for _ in range(3):
        assert play(view, "a0l") == at
        assert play(view, "a0h") == at


def test_start_of_playback_shows_the_notes_heard(view):
    show(view, "b")
    run(view, "window.scrollTo(0, 0); playStart(); 1")
    assert play(view, "b0l")[1] > 400


def test_next_system_and_next_page_keep_the_staves_watched(view):
    show(view, "c")
    run(view, "window.scrollTo(0, 0); playStart(); 1")
    play(view, "c0h")
    run(view, "window.scrollTo(0, 400); 1")         # the user goes down to the low staves
    before = top_of(view, "c0h")
    assert before < -300
    play(view, "c1h")
    assert abs(top_of(view, "c1h") - before) <= 2
    play(view, "d0h")                               # (page not engraved yet)
    show(view, "d")
    play(view, "d0h")
    assert abs(top_of(view, "d0h") - before) <= 2


def test_long_note_does_not_bring_the_view_back(view):
    show(view, "e")
    run(view, "window.scrollTo(0, 0); playStart(); 1")
    play(view, "e0h", "e0l")
    right = play(view, "e0h", "e0hr")
    assert right[0] > 300
    assert play(view, "e0h") == right               # the long note is alone again


def test_measures_of_the_former_excerpt_are_not_sent_back(view):
    show(view, "f")
    view.js("PROG_SCROLL = Infinity; clearTimeout(SCROLL_T)")     # start of an engraving (ScoreView.render)
    play(view, "f0h")
    assert run(view, "PROG_SCROLL === Infinity")
    show(view, "g")
    assert run(view, "PROG_SCROLL !== Infinity && PROG_SCROLL > 0")
