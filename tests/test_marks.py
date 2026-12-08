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
