"""Systems window: tools of the left bar (omitted system, split, merge, delete, staff added or
ignored), undo, result stored on the page."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")


class _Line:
    def __init__(self, y):
        self.yv = y

    def y(self, _x):
        return self.yv


class _Staff:
    def __init__(self, top, space=10, x0=50, x1=750):
        self.lines = [_Line(top + k * space) for k in range(5)]
        self.x0, self.x1, self.space = x0, x1, space

    def top(self, _x):
        return self.lines[0].yv

    def bottom(self, _x):
        return self.lines[-1].yv


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _image(tops, h=1000, w=800):
    """Page with dotted staves (not detected): black on white grey image, and its binary."""
    g = np.full((h, w), 255, np.uint8)
    b = np.zeros((h, w), np.uint8)
    for t in tops:
        for k in range(5):
            y = t + 10 * k
            b[y:y + 2, 50:750] = 1
            b[y:y + 2, 50:750:6] = 0
    g[b > 0] = 0
    from partiscan.gui.page_viewer import gray_to_qimage
    return gray_to_qimage(g), b


def _dialog(app, staves, systems, tops_undetected=(), bands=None, manual=None, removed=None):
    from partiscan.gui.systems_dialog import SystemsDialog
    img, b = _image(list(tops_undetected))
    return SystemsDialog(None, img, staves, systems, bands or [], 1, manual=manual, removed=removed, binary=b)


def test_split_merge_delete_undo(app):
    staves = [_Staff(100), _Staff(200), _Staff(300), _Staff(500)]
    d = _dialog(app, staves, [[0, 1, 2], [3]])
    v = d.view
    assert len(v.bands) == 2
    d.split_at(250)                               # between the 2nd and the 3rd staff
    assert len(v.bands) == 3
    from partiscan.gui.systems_dialog import grouping
    assert [len(g) for g in grouping(d.staves, v.bands)] \
        == [2, 1, 1]
    v.selected = 1
    d.action("merge")
    assert len(v.bands) == 2
    v.selected = 1
    d.action("delete")
    assert len(v.bands) == 1
    d.action("undo")
    d.action("undo")
    assert len(v.bands) == 3
    d.action("redo")
    assert len(v.bands) == 2
    assert d.result_bands() == [list(b) for b in v.bands]


def test_omitted_system_found(app):
    staves = [_Staff(100), _Staff(200)]
    d = _dialog(app, staves, [[0, 1]], tops_undetected=[600, 700])
    d.add_system(560, 800)                        # band over the two dotted staves
    man, rem = d.result_staves()
    assert len(man) == 2 and abs(man[0][1] - 600) <= 3 and not rem
    assert len(d.view.bands) == 2
    assert d.result_bands()                       # stored explicitly


def test_omitted_system_created(app, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    monkeypatch.setattr(QInputDialog, "getInt", staticmethod(lambda *a, **k: (3, True)))
    staves = [_Staff(100), _Staff(200)]
    d = _dialog(app, staves, [[0, 1]])
    d.add_system(500, 800)                        # blank band: 3 staves created
    man, _rem = d.result_staves()
    assert len(man) == 3


def test_add_and_ignore_staff(app):
    staves = [_Staff(100), _Staff(200), _Staff(500)]
    d = _dialog(app, staves, [[0, 1], [2]], removed=[[0, 0, 10, 10]])
    d.add_staff(290, 330)                         # below the 1st system: it grows to take it
    man, rem = d.result_staves()
    assert len(man) == 1
    from partiscan.gui.systems_dialog import grouping
    assert [len(g) for g in grouping(d.staves, d.view.bands) if g] == [3, 1]
    d.toggle_staff_at(400, 520)                   # last staff ignored
    man, rem = d.result_staves()
    assert len(rem) == 2                          # + the old frame kept as it was
    d.toggle_staff_at(400, 520)                   # brought back
    d.toggle_staff_at(400, 310)                   # staff added by hand: removed
    man, rem = d.result_staves()
    assert not man and rem == [[0, 0, 10, 10]]


def test_ignored_staff_shown_again(app):
    staves = [_Staff(100), _Staff(200)]
    d = _dialog(app, staves, [[0, 1]], removed=[[50, 200, 750, 240]])
    assert [st["removed"] for st in d.staves] == [False, True]
    assert d.result_staves() == ([], [[50, 200, 750, 240]])
