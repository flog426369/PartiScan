"""Lines between the staves and the instruments (Recognition mode): drawn again when something moves or changes,
never while nothing does (the overlay covers the whole window: it kept a processor core busy)."""
import types

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPoint, QRect, QSize  # noqa: E402

from partiscan.gui.system_instruments import _Links  # noqa: E402


class _Area:
    """Stands for a widget: position in the window and size."""
    def __init__(self, x, y, w, h):
        self.at, self.box = QPoint(x, y), QSize(w, h)

    def mapTo(self, _dlg, p):  # noqa: N802
        return p + self.at

    def rect(self):
        return QRect(QPoint(0, 0), self.box)

    def size(self):
        return self.box


def _links():
    cards = [types.SimpleNamespace(color=c) for c in ("#111111", "#222222")]
    mp = _Area(600, 0, 300, 800)
    mp.cards, mp.hover_card, mp.n_staves, mp.links = cards, None, 2, [(0, 0, 40.0), (1, 1, 90.0)]
    page = _Area(0, 0, 600, 800)
    page.scroll = 0
    viewer = types.SimpleNamespace(view=types.SimpleNamespace(viewport=lambda: page),
                                   mark_anchor=lambda t: QPoint(500, 100 * int(t) - page.scroll),
                                   box_anchor=lambda b: QPoint(b[0] + b[2], b[1] - page.scroll))
    dlg = types.SimpleNamespace(map=mp, viewer=viewer, removed=[], unread=set())
    dlg.removed_links = lambda: list(dlg.removed)
    dlg.unread_ranks = lambda: set(dlg.unread)
    drawn = []
    ov = types.SimpleNamespace(dlg=dlg, _drawn=None, update=lambda: drawn.append(1))
    ov.state = lambda: _Links.state(ov)

    def ticks(n=3):
        drawn.clear()
        for _ in range(n):
            _Links.follow(ov)
        return len(drawn)
    return dlg, page, ticks


def test_nothing_drawn_while_nothing_moves():
    _dlg, _page, ticks = _links()
    assert ticks() == 1   # (first drawing)
    assert ticks(20) == 0


@pytest.mark.parametrize("change", [
    lambda d, p: setattr(p, "scroll", 1),
    lambda d, p: setattr(p, "box", QSize(500, 800)),
    lambda d, p: setattr(d.map, "at", QPoint(500, 0)),
    lambda d, p: setattr(d.map, "hover_card", d.map.cards[1]),
    lambda d, p: setattr(d.map, "links", [(0, 1, 90.0), (1, 1, 97.0)]),
    lambda d, p: setattr(d.map.cards[0], "color", "#333333"),
    lambda d, p: setattr(d.map, "n_staves", 1),
    lambda d, p: d.removed.append(((0, 300, 400, 40), 120.0)),
    lambda d, p: d.unread.add(1),
], ids=["scroll", "page size", "splitter", "hover", "instrument", "colour", "staff", "deleted staff", "unread"])
def test_each_change_is_drawn_once(change):
    dlg, page, ticks = _links()
    ticks()
    change(dlg, page)
    assert ticks() == 1
    assert ticks() == 0


def test_no_line_in_the_overview():
    dlg, page, ticks = _links()
    ticks()
    dlg.overview = types.SimpleNamespace(isVisible=lambda: True)
    assert ticks() == 1   # (lines erased)
    page.scroll = 50
    assert ticks() == 0
    dlg.overview.isVisible = lambda: False
    assert ticks() == 1   # (back to the page)
