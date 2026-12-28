"""Mistakes that no other test sees: a module that does not compile is only imported when its window opens."""
import os
import pathlib
import re

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = pathlib.Path(__file__).resolve().parent.parent / "partiscan"


def test_every_module_compiles():
    for path in sorted(ROOT.rglob("*.py")):
        compile(path.read_text(encoding="utf-8"), str(path), "exec")


def test_build_files_find_what_they_use():
    """The clean-up of lot BD removed a function that only the building of the packages used."""
    from partiscan import third_party
    specs = sorted((ROOT.parent / "packaging").rglob("*.spec"))
    assert specs
    for path in specs:
        for name in re.findall(r"\bTP\.(\w+)", path.read_text(encoding="utf-8-sig")):
            assert hasattr(third_party, name), (path.parent.name, name)
    assert "pyside6" in third_party.known_dists()


def test_models_hold_no_path_of_the_pc():
    """The export of a model writes the paths of the training folder in it, with the name of the user."""
    for path in sorted(ROOT.rglob("*.onnx")):
        assert not re.search(rb"[A-Z]:\\+Users|/home/", path.read_bytes()), path.name


def test_statistics_window_opens(monkeypatch):
    """Lot AZ left this window with a syntax error: it no longer opened."""
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    from partiscan import stats as S
    from partiscan.gui.stats_dialog import StatsDialog
    from partiscan.model import Event, Measure, Note, Part, Pitch, Score
    note = Event(kind="note", duration_type="whole", notes=[Note(Pitch("C", 4))])
    score = Score(parts=[Part(id="P1", name="Flute", measures=[Measure(events=[note])])])
    monkeypatch.setattr(S, "load_history", lambda: [dict(
        source="other.pdf", kind="part", style="modern", quality="good", pages=1, measures=10, bad=1, notes=5,
        seconds=3)])
    dialog = StatsDialog(None, score, [])
    assert any("90" in w.text() for w in dialog.findChildren(QLabel))   # mean of the other scores
    dialog.deleteLater()
    app.processEvents()


def test_name_of_an_instrument_before_reading():
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.system_instruments import _LayoutCard
    from partiscan.layout import PartSpec
    card = _LayoutCard(PartSpec(name="Flute", instrument="Flute"), 1)
    assert card.name == "Flûte"
    card.deleteLater()
    app.processEvents()
