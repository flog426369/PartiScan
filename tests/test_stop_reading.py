""""Stop" during a reading: the check of the measures (HOMR) is given up too, and the pages say so."""
import threading
import time
import types

import pytest

from partiscan.omr import homr_reader as H
from partiscan.page_progress import Cancelled
from tests.test_end_of_reading import win  # noqa: F401


@pytest.fixture
def slow(monkeypatch):
    read = []

    def line(img):
        time.sleep(0.05)
        read.append(img)
        return []
    monkeypatch.setattr(H, "_read_line", line)
    monkeypatch.setattr(H, "homr_workers", lambda n=0: 2)
    monkeypatch.setattr(H, "CANCEL", [None])
    return read


def test_lines_not_started_are_given_up(slow):
    H.CANCEL[0] = lambda: len(slow) >= 4
    with pytest.raises(Cancelled):
        H._predict_all({n: ("line", n) for n in range(200)})
    assert len(slow) <= 8
    H.CANCEL[0] = None
    assert len(H._predict_all({n: ("line", n) for n in range(4)})) == 4


def test_stop_during_the_check_ends_the_reading(slow, monkeypatch):
    pytest.importorskip("PySide6")
    from partiscan.gui.background_read import BackgroundReader
    from partiscan.project import Project
    checking = threading.Event()
    pages = [types.SimpleNamespace(index=0)]
    pr = types.SimpleNamespace(homr_prepare=lambda: None, page_progress=None,
                               read_batch=lambda batch, **k: (object(), [0], []))
    pr._homr_aux = lambda *a: None

    def reread(*a, **k):
        checking.set()
        H._predict_all({n: ("line", n) for n in range(2000)})   # 50 s
    monkeypatch.setattr(H, "available", lambda force=False: True)
    monkeypatch.setattr(H, "reread_bad_measures", reread)
    pr.homr_batch = lambda idx, progress=None, proxy=None: Project.homr_batch(pr, idx, progress, proxy or pr)
    bg = BackgroundReader(pr, pages)
    bg._handoff = lambda *a: None   # (no interface here)
    bg.start()
    assert checking.wait(20)
    time.sleep(0.2)
    t0 = time.monotonic()
    bg.cancel = True
    assert bg.wait(5000) and time.monotonic() - t0 < 3
    assert H.CANCEL[0] is None and len(slow) < 100


def test_pages_read_without_the_check_are_to_read_again(win):  # noqa: F811
    from partiscan.model import PageImage
    from partiscan.page_state import reread_reasons
    pages = [PageImage(index=i, source="", read=True) for i in range(3)]
    win.project.score.pages = pages
    win.bg = types.SimpleNamespace(cancel=False, current=[1], wait=lambda: None, pending=lambda: {1, 2})
    win._refresh_page_states()
    assert win.pages_summary.stop_b.isEnabled()
    win.stop_background_read()
    assert win.bg.cancel and not win.pages_summary.stop_b.isEnabled()
    assert "Arrêt" in win.said[-1]
    win._bg_merged, win._bg_checked = {0, 1}, {0}
    win.finish()
    assert [bool(reread_reasons(p)) for p in pages] == [False, True, False]
    assert any("1 page" in t for t in win.said)
    win.project.score.pages = []
