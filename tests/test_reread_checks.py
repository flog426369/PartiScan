"""Re-read of the changed systems: the checks of the staff assignment (cells checked in the overview,
"Page checked") are kept for the systems that did not change; a re-read of whole pages announces that
they are set back to zero."""
import os
import sys
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="module")
def mw():
    pytest.importorskip("PySide6")
    from partiscan.gui import main_window
    return main_window.MainWindow


def test_checks_kept_for_unchanged_systems(mw):
    page = SimpleNamespace(checked_cells=[], uncertain_systems=[])
    snap = {"checks": [[0, "Flûte"], [1, "Hautbois"], [-1, "*"]], "kept": {0: 0}}
    mw._restore_checks(page, snap)
    assert [0, "Flûte"] in page.checked_cells
    assert [1, "Hautbois"] not in page.checked_cells   # system 1 changed: checked again
    assert [-1, "*"] in page.checked_cells              # no system left uncertain


def test_page_checked_not_kept_with_an_uncertain_system(mw):
    page = SimpleNamespace(checked_cells=[], uncertain_systems=[1])
    snap = {"checks": [[-1, "*"], [0, "Cor"]], "kept": {0: 1}}
    mw._restore_checks(page, snap)
    assert page.checked_cells == [[1, "Cor"]]           # old system 0 is now system 1


def test_verified_count(mw):
    pages = [SimpleNamespace(read=True, checked_cells=[[-1, "*"]]),
             SimpleNamespace(read=True, checked_cells=[]),
             SimpleNamespace(read=False, checked_cells=[[0, "Cor"]])]
    assert mw._verified_count(pages) == 1
    assert "1 page(s)" in mw._verified_text(1)
