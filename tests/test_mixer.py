"""Mixer: strips grouped by family, volume in dB, controls, meters."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.model import Measure, Part, Score  # noqa: E402


@pytest.fixture
def mx():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    w.player.warm_up = lambda *a, **k: None
    w.project.score.parts = [Part(name=n, instrument=n, measures=[Measure()]) for n in
                             ("Flute", "Oboe", "Horn", "Harp", "Violin", "Viola", "Machin")]
    w.show_mixer()
    yield w._mixer
    w._mixer.close()
    w.project.modified = False
    w.close()
    app.processEvents()


def test_families_in_score_order(mx):
    assert [(len(f.strips), bool(f.buttons)) for f in mx.families] == [(2, True), (1, False), (3, True), (1, False)]
    assert [s.pi for s in mx.strips] == list(range(7))


def test_family_buttons(mx):
    calls = []
    mx.main.player.apply_mixer = lambda sc: calls.append(1)
    wood = mx.families[0]
    wood.buttons["mute"].click()
    parts = mx.main.project.score.parts
    assert [p.sound for p in parts[:3]] == [{"mute": True}, {"mute": True}, {}] and len(calls) == 1
    assert wood.strips[0].vol.dim and not mx.strips[2].vol.dim
    mx.strips[1].mute.click()
    assert not wood.buttons["mute"].isChecked()
    mx.strips[4].solo.click()
    assert [s.vol.dim for s in mx.strips] == [True] * 4 + [False] + [True] * 2
    mx._reset()
    assert not any(p.sound for p in parts) and not any(s.vol.dim for s in mx.strips)


def test_decibels():
    from partiscan.gui.mixer import decibel_text
    assert [decibel_text(v) for v in (100, 127, 50, 1, 0)] == ["0,0", "+4,2", "−12,0", "−80,0", "−∞"]
    assert decibel_text(150, 20) == "+3,5"


def test_controls(mx):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    s = mx.strips[0]
    s.vol.setValue(40)
    QTest.mouseDClick(s.vol, Qt.LeftButton, pos=QPoint(28, 100))
    assert s.vol.value() == 100 and s.vol_label.text() == "0,0"
    QTest.keyClick(s.vol, Qt.Key_Up)
    assert s.part.sound == {"volume": 101}
    QTest.mousePress(s.pan, Qt.LeftButton, pos=QPoint(19, 19))
    QTest.mouseMove(s.pan, QPoint(9, 19))
    QTest.mouseRelease(s.pan, Qt.LeftButton, pos=QPoint(9, 19))
    assert s.pan.value() < 0 and s.pan_label.text() == f"G {-s.pan.value()}"
    heard = []
    mx.main.preview_part_sound = lambda p: heard.append(p.name)
    s.name.click()
    assert heard == ["Flute"]


def test_meters_rise_then_fall(mx):
    mx.strips[1].mute.setChecked(True)
    mx._activity({0: 0.8, 1: 0.8})
    mx._step()
    a, b = mx.strips[0].vol, mx.strips[1].vol
    assert a.level == pytest.approx(0.8) and b.level == 0 and mx.master.level > 0
    mx._activity({})
    for _ in range(200):
        mx._step()
    assert a.level == a.peak == 0 and not mx._clock.isActive()


def test_theme_changed_while_the_mixer_exists(mx):
    from partiscan import theme
    old, now = mx.styleSheet(), theme.CURRENT[0]
    try:
        theme.CURRENT[0] = "light" if now == "dark" else "dark"
        mx.rebuild()
        assert mx.styleSheet() != old
    finally:
        theme.CURRENT[0] = now


def test_empty_score():
    from partiscan.gui.mixer import family_of_part
    assert Score().parts == [] and family_of_part(Part(name="Machin")) == ""
