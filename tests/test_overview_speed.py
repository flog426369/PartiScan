"""Overview of the instruments on a large score: only what is visible is drawn, one respelling per change, hidden page
loaded later; same results."""
import copy

import pytest

from partiscan.editing import Editor, MarkSnap
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score, respell_measure, respell_measures


def _part(name, n=12):
    p = Part(id=name, name=name, instrument=name)
    for k in range(n):
        m = Measure(time=(4, 4) if k == 0 else None, key={0: 2, 5: -3}.get(k), clef=Clef("G", 2) if k == 0 else None)
        if k % 3 == 2:
            m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
        else:
            m.events = [Event(duration_type="half", notes=[Note(pitch=Pitch("F", 4), accidental="natural" if k == 3 else None)]),
                        Event(duration_type="half", notes=[Note(pitch=Pitch(s, 4)) for s in ("F", "B")])]
        p.measures.append(m)
    return p


def _alters(p):
    return [[n.pitch.alter for e in m.events for n in e.notes] for m in p.measures]


def test_pitches_given_again_together_or_one_by_one():
    a, b = _part("Violin"), _part("Violin")
    sc = Score(kind="score", parts=[a, b])
    for k in range(len(a.measures)):
        respell_measure(sc, a, k)
    respell_measures(sc, b, range(len(b.measures)))
    assert _alters(a) == _alters(b)
    assert _alters(a)[0] == [1, 1, 0] and _alters(a)[3] == [0, 0, 0] and _alters(a)[6] == [0, 0, -1]


def test_step_taken_back_then_applied_again():
    sc = Score(kind="score", parts=[_part("Violin"), _part("Viola")])
    ed = Editor(sc)
    ed._snapshot("x", marks=True)
    sc.parts[0].name = "other"
    data = ed.undo_stack[-1][1].data
    ed.take_back()
    assert sc.parts[0].name == "Violin" and not ed.undo_stack and not ed.redo_stack
    ed._snapshot("x", marks=True)
    assert isinstance(ed.undo_stack[-1][1], MarkSnap) and ed.undo_stack[-1][1].data is data and ed._same_state is None
    sc.parts[1].name = "third"
    ed._snapshot("y")   # (used once only)
    assert ed.undo_stack[-1][1] is not data
    ed.undo()
    ed.undo()
    assert [p.name for p in sc.parts] == ["Violin", "Viola"] and ed.can_redo()


@pytest.fixture(scope="module")
def app():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    return QApplication.instance() or QApplication([])


def test_cells_left_out_change_nothing_to_the_picture(app):
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QImage, QRegion
    from partiscan.gui.overview import _Grid
    nr, ns = 30, 40
    d = {"rows": [(f"Instrument {r}", "#2e9d55") for r in range(nr)], "systems": [(k // 2, k % 2) for k in range(ns)],
         "cells": {(r, k): 1 + (r + k) % 2 for r in range(nr) for k in range(ns) if (r * k) % 3},
         "doubt": {(r, r) for r in range(nr)}, "sys_doubt": set(), "n_staves": [20] * ns}
    g = _Grid()
    g.set_data(copy.deepcopy(d))
    g.sel_col, g.sel = 17, (12, 17)

    def shot(rect):
        im = QImage(rect.size(), QImage.Format_RGB32)
        im.fill(0)
        g.render(im, QPoint(0, 0), QRegion(rect))
        return im
    for rect in (QRect(503, 301, 420, 260), QRect(0, 0, 400, 90), QRect(290, 95, 31, 31)):
        rows, systems = g._shown(rect)
        assert len(rows) < 12 and len(systems) < 16
        part = shot(rect)
        g._shown = lambda _r: (range(nr), list(range(ns)))   # (every cell drawn, as before)
        assert part == shot(rect)
        del g._shown
    g.deleteLater()


def test_hidden_page_loaded_when_shown(app):
    from PySide6.QtGui import QImage
    from partiscan.gui.page_viewer import PageViewer
    asked = []

    def load(i):
        asked.append(i)
        im = QImage(300 + i, 400, QImage.Format_RGB32)
        im.fill(0)
        return im
    v = PageViewer(load, 5, 0)
    v.show()
    v.hide()
    v.wait_shown = True
    n = len(asked)
    v.show_page(2)
    v.prefetch(3)
    v.show_page(4)
    assert v.index == 4 and len(asked) == n and "5 / 5" in v.label.text()
    v.show()
    assert asked[n:] == [4] and v.item.pixmap().width() == 304
    v.hide()
    v.deleteLater()
