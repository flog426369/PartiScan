"""Selecting and deleting marks (trill, breath mark, volta); slur filter."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.editing import Editor  # noqa: E402
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score  # noqa: E402


def _score():
    ms = []
    for k in range(3):
        m = Measure(number=str(k + 1), clef=Clef("G", 2) if k == 0 else None, key=0, time=(4, 4))
        for _ in range(2):
            m.events.append(Event(kind="note", duration_type="half", notes=[Note(pitch=Pitch("C", 5))]))
        ms.append(m)
    return Score(parts=[Part(name="Flûte", instrument="Flûte", measures=ms)])


def test_trill_and_breath_marks():
    sc = _score()
    ed = Editor(sc)
    e = sc.parts[0].measures[0].events[0]
    e.trill, e.breath = True, True
    assert ed.select_mark("trill", e.element_ids()[0]) and ed.switch_mark("mordent")
    assert e.short_trill and not e.trill
    assert ed.select_mark("breath", e.element_ids()[0]) and ed.remove_mark() and not e.breath


def test_volta_removed():
    sc = _score()
    m = sc.parts[0].measures[1]
    m.ending, m.ending_end = "1", "stop"
    ed = Editor(sc)
    assert ed.select_mark("volta", m.id) and ed.remove_mark()
    assert m.ending == "" and m.ending_end == ""


def test_filter_selects_all_slurs():
    sc = _score()
    ev = [e for m in sc.parts[0].measures for e in m.events]
    ev[0].slur_start, ev[1].slur_stop, ev[2].slur_start, ev[4].slur_stop = 1, 1, 1, 1
    ed = Editor(sc)
    ed.select_measures([(0, 0), (0, 1), (0, 2)])
    assert ed.filter_select("slurs") == 2
    assert ed.remove_spanner() and all(e.slur_start == 0 and e.slur_stop == 0 for e in ev)


def test_fermata_selected_and_removed():
    sc = _score()
    ed = Editor(sc)
    e = sc.parts[0].measures[2].events[1]
    e.fermata = True
    assert ed.select_mark("fermata", e.element_ids()[0]) and ed.remove_mark() and not e.fermata
    # on a whole-measure rest too
    r = Event(kind="rest", duration_type="whole", measure_rest=True)
    sc.parts[0].measures[1].events[:] = [r]
    r.fermata = True
    assert ed.select_mark("fermata", r.element_ids()[0]) and ed.remove_mark() and not r.fermata


def test_fermata_clickable_in_view():
    src = open(os.path.join(os.path.dirname(__file__), "..", "partiscan", "gui", "score_view.py"), encoding="utf-8").read()
    assert "g.caesura, g.fermata');" in src and '"fermata@startid"' in src


def test_volta_found_from_any_of_its_measures():
    # on the following system, a click on the continuation gives a measure inside the volta
    sc = _score()
    ms = sc.parts[0].measures
    ms[1].ending, ms[2].ending_end = "1", "stop"
    ed = Editor(sc)
    assert ed.volta_at(0) == "" and ed.volta_at(1) == ed.volta_at(2) == ms[1].id
    assert ed.select_mark("volta", ed.volta_at(2)) and ed.remove_mark()
    assert not any(m.ending or m.ending_end for m in ms)


def test_volta_bracket_engraved_before_its_first_measure():
    # the click on a bracket relies on this structure (score_view.voltaMeasure)
    import re

    import pytest
    verovio = pytest.importorskip("verovio")
    from partiscan.musicxml_export import to_musicxml
    sc = _score()
    ms = sc.parts[0].measures
    ms[1].ending, ms[1].ending_end, ms[1].repeat_end = "1", "stop", True
    tk = verovio.toolkit()
    assert tk.loadData(to_musicxml(sc))
    groups = re.findall(r'<g\b[^>]*class="([^"]*)"', tk.renderToSVG(1))
    k = next(i for i, c in enumerate(groups) if c.startswith("ending"))
    assert groups[k + 1] == "voltaBracket"
    assert next(c for c in groups[k + 1:] if "measure" in c.split()) == "measure"
    assert sum(c == "measure" for c in groups[:k]) == 1


class _Staff:
    x0, x1, line_thickness = 50.0, 950.0, 2.0

    def top(self, x):
        return 200.0

    def bottom(self, x):
        return 280.0


def _voltas(draw):
    from types import SimpleNamespace

    import cv2
    import numpy as np

    from partiscan.omr.voltas import read_voltas
    img = np.zeros((400, 1000), np.uint8)
    for k in range(5):
        cv2.line(img, (50, 200 + 20 * k), (950, 200 + 20 * k), 1, 2)
    draw(lambda a, b: cv2.line(img, a, b, 1, 2))
    r = SimpleNamespace(staff=_Staff(), voltas=[])
    read_voltas(img.astype(bool), [r], 20.0)
    return r.voltas


def test_long_framed_text_is_not_a_volta():
    def bracket(line):
        line((400, 120), (730, 120))
        line((400, 120), (400, 185))
        line((730, 120), (730, 185))

    def low_bracket(line):   # its hooks stop just above the staff
        line((400, 140), (730, 140))
        line((400, 140), (400, 194))
        line((730, 140), (730, 194))

    def frame(line):
        bracket(line)
        line((400, 185), (730, 185))
    assert len(_voltas(bracket)) == 1 and len(_voltas(low_bracket)) == 1
    assert _voltas(frame) == []
