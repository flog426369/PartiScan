"""Ctrl+D / Alt+M: copy or move to the neighbouring instrument."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.editing import Editor  # noqa: E402
from partiscan.model import Clef, Direction, Event, Measure, Note, Part, Pitch, Score  # noqa: E402


def _score():
    parts = []
    for name, tc in (("Flûte", 0), ("Clarinette", -2)):
        m = Measure(number="1", clef=Clef("G", 2), key=0, time=(4, 4))
        for k in range(4):
            m.events.append(Event(kind="rest", duration_type="quarter"))
        p = Part(name=name, instrument=name, measures=[m])
        p.transpose_chromatic, p.transpose_diatonic = tc, (-1 if tc else 0)
        parts.append(p)
    parts[0].measures[0].events[1] = Event(kind="note", duration_type="quarter",
                                           notes=[Note(pitch=Pitch("C", 5))], accent=True)
    return Score(parts=parts, kind="score")


def test_duplicate_next_same_position_transposed():
    sc = _score()
    ed = Editor(sc)
    e = sc.parts[0].measures[0].events[1]
    ed.select(e.element_ids()[0])
    assert ed.to_neighbour_part(1)
    dst = sc.parts[1].measures[0].events
    assert len(dst) == 4 and dst[1].notes and dst[1].accent
    assert (dst[1].notes[0].pitch.step, dst[1].notes[0].pitch.octave) == ("D", 5)  # B-flat clarinet
    assert not sc.parts[0].measures[0].events[1].is_rest  # copy: the source stays


def test_move_direction_and_event():
    sc = _score()
    ed = Editor(sc)
    src = sc.parts[0].measures[0]
    e = src.events[1]
    src.directions.append(Direction(kind="dynamic", value="mf", event_id=e.id))
    ed.select(e.element_ids()[0])
    assert ed.to_neighbour_part(1, move=True)
    assert src.events[1].is_rest and not src.directions
    dm = sc.parts[1].measures[0]
    assert dm.directions and dm.directions[0].event_id == dm.events[1].id
    ed.undo()
    assert not sc.parts[0].measures[0].events[1].is_rest or not ed.score.parts[0].measures[0].events[1].is_rest
