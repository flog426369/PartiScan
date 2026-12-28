"""A measure with a single rest: a whole-measure rest, unless notes were missed or the measure is short."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.measure_rules import merge_rest_measures  # noqa: E402
from partiscan.model import BBox, Event, Measure, Note, Part, Pitch, Score  # noqa: E402
from partiscan.timing import check_measure  # noqa: E402


def _n(dt="quarter", **kw):
    return Event(kind="note", duration_type=dt, notes=[Note(pitch=Pitch("C", 5, 0))], **kw)


def _r(dt, **kw):
    return Event(kind="rest", duration_type=dt, **kw)


def _score(*parts, time=(4, 4)):
    sc = Score(parts=[Part(name=f"P{i}", measures=[Measure(events=list(evs)) for evs in ms])
                      for i, ms in enumerate(parts)])
    for p in sc.parts:
        p.measures[0].time = time
    return sc


def _bar(n=4):
    return [_n() for _ in range(n)]


@pytest.mark.parametrize("rest, beats, time", [
    (dict(dt="half"), 4, (4, 4)),
    (dict(dt="half"), 3, (3, 4)),
    (dict(dt="quarter", dots=1), 3, (3, 4)),
    (dict(dt="whole"), 6, (6, 4)),
])
def test_single_rest_fills_the_measure(rest, beats, time):
    box = BBox(0, 10, 10, 20, 8)
    sc = _score([_bar(beats), [_r(**rest, bbox=box, fermata=True)], _bar(beats)], [_bar(beats) for _ in range(3)],
                time=time)
    assert check_measure(sc, 0, 1)
    assert merge_rest_measures(sc) == 1
    e, = sc.parts[0].measures[1].events
    assert e.measure_rest and e.duration_type == "whole" and not e.dots and e.bbox == box and e.fermata
    assert check_measure(sc, 0, 1) == []
    assert merge_rest_measures(sc) == 0


def test_part_alone():
    sc = _score([_bar(), [_r("half")], _bar()])
    assert merge_rest_measures(sc) == 1


def test_one_rest_in_each_voice():
    sc = _score([_bar(), [_r("half"), _r("half", voice=2)], _bar()])
    assert merge_rest_measures(sc) == 1
    assert len(sc.parts[0].measures[1].events) == 1


@pytest.mark.parametrize("dt", ["quarter", "eighth"])
def test_short_rest_stays_flagged(dt):
    # what remains of a measure whose notes were missed
    sc = _score([_bar(), [_r(dt)], _bar()], [_bar() for _ in range(3)])
    assert merge_rest_measures(sc) == 0 and check_measure(sc, 0, 1)


def test_short_measure_left_alone():
    # measure cut by a repeat: the other part has two beats as well
    sc = _score([_bar(), [_r("half")], _bar()], [_bar(), _bar(2), _bar()])
    assert merge_rest_measures(sc) == 0
    # one other part misread as too short does not make a short measure
    sc = _score([_bar(), [_r("half")], _bar()], [_bar(), _bar(2), _bar()], [_bar()] * 3, [_bar()] * 3)
    assert merge_rest_measures(sc) == 1


def test_short_measure_in_a_part_alone():
    sc = _score([_bar(), _bar(2), [_r("half")], _bar()])
    assert merge_rest_measures(sc) == 0


def test_anacrusis_left_alone():
    sc = _score([[_r("half")], _bar(), _bar()])
    assert merge_rest_measures(sc) == 0


def test_pages_read_only():
    sc = _score([_bar(), [_r("half")], _bar()])
    sc.parts[0].measures[1].bbox = BBox(3, 0, 0, 100, 40)
    assert merge_rest_measures(sc, {2}) == 0
    assert merge_rest_measures(sc, {3}) == 1
