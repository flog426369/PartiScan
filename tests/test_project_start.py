"""One path per project type once the pages are opened (project_start), states of the pages of parts."""
import os
import sys
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")

from partiscan.gui import project_start as S  # noqa: E402
from partiscan.layout import Layout, PartSpec  # noqa: E402
from partiscan.model import PageImage  # noqa: E402
from partiscan.page_state import page_state, project_states  # noqa: E402
from partiscan.project import Project  # noqa: E402


def _layout(*names, doubts=(), staves=1):
    lay = Layout(kind="score" if names else "part", staves=staves, specs=[PartSpec(n, instrument=n) for n in names])
    lay.boxes = [(0, 0, 1, 1)] * len(names)
    lay.doubts = list(doubts)
    return lay


class Win:
    """The few things of the main window that the paths use."""

    def __init__(self, lay, ptype="", n=2, **pages):
        self.project = Project()
        self.project.score.project_type = ptype
        for k in range(n):
            self.project.score.pages.append(PageImage(k, "x.pdf", k, f"p{k}.png", 2000, 3000, **pages))
        self._detected_layout, self.mode, self.bg, self.log = lay, "source", None, []
        self.settings = types.SimpleNamespace(value=lambda k, d=None: d)
        self.editor = types.SimpleNamespace(undo_stack=[])
        self.structure_pane = types.SimpleNamespace(notice=types.SimpleNamespace(
            show_notice=lambda txt, btns: self.log.append((txt, btns))))
        self.dialog = types.SimpleNamespace(dirty=False)

    wait_preps = update_modes = lambda self: None
    _remember_detected = show_page = lambda self, *_a: None

    def _ensure_kind(self):
        pt = self.project.score.project_type
        return ("score" if pt in ("score", "score_parts") else "part") if pt else self._detected_layout.kind

    def statusBar(self):
        return types.SimpleNamespace(showMessage=lambda *a: None)

    def set_mode(self, m, force=False):
        self.mode = m

    def read_pages(self, pages):
        self.log.append("read")
        self.bg = pages

    def structure_launch(self):
        self.log.append("launch")

    def page_states(self):
        return project_states(self.project)

    def _pre_read_dialog(self):
        return self.dialog

    def _apply_project_type(self, t):
        self.project.score.project_type = t


def test_part_goes_straight_to_the_corrections():
    w = Win(_layout(staves=2), "part", prep_quality="poor")   # poor scan: read all the same
    S.begin(w)
    sc = w.project.score
    assert (w.log, w.mode, sc.kind, sc.staves_per_system) == (["read"], "edition", "part", 2)


def test_screenshot_goes_straight_to_the_corrections():
    for lay, kind in ((_layout(), "part"), (_layout("Flute", "Oboe"), "score")):
        w = Win(lay, n=1)
        S.begin(w, capture=True)
        assert (w.log, w.mode, w.project.score.kind) == (["read"], "edition", kind)
    w = Win(_layout("Flute", "Oboe", doubts=["Oboe"]), n=1)
    S.begin(w, capture=True)
    assert (w.log, w.mode) == ([], "structure")


def test_full_score_read_on_its_own_when_nothing_is_to_check():
    w = Win(_layout("Flute", "Oboe"), "score")
    S.begin(w)
    assert (w.log, w.mode) == ([], "structure")   # (the names of the other pages first)
    S.names_ready(w, new=False)
    assert w.log == ["launch"]
    # an instrument that arrives, a poor page, a doubt, a change made meanwhile: not read
    w = Win(_layout("Flute", "Oboe"), "score")
    S.begin(w)
    S.names_ready(w, new=True)
    S.names_ready(w, new=False)
    assert w.log == []
    for w in (Win(_layout("Flute", "Oboe"), "score", prep_quality="poor"), Win(_layout("Flute", "Portée 2", doubts=[1]))):
        S.begin(w)
        S.names_ready(w, new=False)
        assert (w.log, w.mode) == ([], "structure")
    w = Win(_layout("Flute", "Oboe"), "score")
    S.begin(w)
    w.editor.undo_stack.append(1)
    S.names_ready(w, new=False)
    assert w.log == []


def test_parts_open_on_their_list():
    for t in ("parts", "score_parts"):
        w = Win(_layout("Flute", "Oboe") if t == "score_parts" else _layout(), t)
        S.begin(w)
        assert (w.log, w.mode) == ([], "structure")


def test_part_with_several_instruments_asks():
    w = Win(_layout("Flute", "Oboe"), "part")
    S.begin(w)
    (txt, btns), = w.log
    assert "Plusieurs instruments" in txt and w.mode == "structure"
    btns[1][1]()
    assert w.log[1:] == ["read"] and w.mode == "edition"


def _parts(ptype="parts"):
    pr = Project()
    pr.score.project_type = ptype
    for k in range(4):
        p = PageImage(k, "x.pdf", k, f"p{k}.png", 2000, 3000)
        p.role = "part" if ptype == "score_parts" and k else ""
        pr.score.pages.append(p)
    return pr


def test_parts_to_confirm():
    pr = _parts()
    a, b, c, d = pr.pages
    pr.set_part_starts([(a, "Flûte"), (b, "Hautbois"), (d, "")])
    pr.check_groups({id(b)})
    assert (a.confirm, b.confirm, c.confirm, d.confirm) == ([], [pr.WHY_START], [], [pr.WHY_INSTRUMENT])
    assert page_state(d).key == "confirm"
    d.part_instrument = "Bassoon"
    pr.check_groups()
    assert d.confirm == [] and b.confirm == [pr.WHY_START]   # (nothing else changed)
    b.confirm, b.checked_cells = [], [[-1, "*"]]             # "Confirm and next"
    pr.check_groups()
    assert b.confirm == []


def test_staves_of_a_part():
    pr = _parts()
    reads = [types.SimpleNamespace(page=p, staves=types.SimpleNamespace(systems=s))
             for p, s in zip(pr.pages, ([[0, 1], [2, 3]], [[0, 1], [2]], [[0], [1], [2], [3]]))]
    pr._check_group_staves(reads, 2)
    assert [p.confirm for p in pr.pages[:3]] == [[], [pr.WHY_STAVES], []]


def test_page_of_another_part_says_so():
    p = PageImage(0, "x.pdf", 0, "p.png", 2000, 3000)
    p.read = p.source_dirty = p.regrouped = True
    assert page_state(p).reasons == ["Page passée à une autre partie"]


def test_pages_of_parts_are_never_to_correct():
    pr = _parts("score_parts")
    for p in pr.pages:
        p.read = True
    assert [s.key for s in project_states(pr, {0: 3, 1: 3}).values()] == ["fix", "used", "used", "used"]


def _first_read(mode, dialog, n_selected):
    """read_command of the main window on a score never read, n_selected pages selected."""
    from partiscan.gui.main_window import MainWindow
    pages, log = [PageImage(k, "x.pdf", k, f"p{k}.png", 2000, 3000) for k in range(5)], []
    win = types.SimpleNamespace(
        mode=mode, bg=None, project=types.SimpleNamespace(score=types.SimpleNamespace(parts=[]), pages=pages),
        structure_pane=types.SimpleNamespace(dialog=dialog), leave_settings=lambda: True,
        _selected_pages=lambda: pages[1:1 + n_selected], _target_pages=lambda: pages[1:1 + max(1, n_selected)],
        structure_launch=lambda only=None: log.append(only and [p.index for p in only]),
        _route_first_read=lambda: log.append("open"))
    MainWindow.read_command(win)
    return log


def test_selected_pages_are_read_the_first_time():
    assert _first_read("structure", object(), 3) == [[1, 2, 3]]
    assert _first_read("structure", object(), 1) == [None]      # nothing chosen: every unread page
    assert _first_read("source", None, 3) == ["open"]           # instruments not displayed yet


def _new_project(monkeypatch, ptype, lay, auto):
    """_full_start of the main window (project created from a card of the home screen)."""
    from partiscan.gui.main_window import MainWindow
    w = Win(lay)
    w.settings = types.SimpleNamespace(value=lambda k, d=None: auto if k == "auto_recognize" else d)
    monkeypatch.setattr(w.project, "read_metadata", lambda: ("", "", "", ""), raising=False)
    w.run_waiting = lambda job, *_a: job()
    w._update_title = lambda: None
    MainWindow._full_start(w, ptype)
    return w


def test_new_part_is_read_even_without_the_automatic_reading(monkeypatch):
    for auto in ("true", "false"):
        w = _new_project(monkeypatch, "part", _layout(), auto)
        assert (w.log, w.mode) == (["read"], "edition")
        w = _new_project(monkeypatch, "part", _layout("Flute", "Oboe"), auto)
        assert "Plusieurs instruments" in w.log[0][0] and w.mode == "structure"
    w = _new_project(monkeypatch, "score", _layout("Flute", "Oboe"), "false")
    assert (w.log, w.mode) == ([], "source")   # (a full score waits, as asked in the Preferences)
