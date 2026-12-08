"""Table of clefs / key signatures / time signatures (Score.attributes_at during
attributes_memo): same result as the measure-by-measure computation, including clef
changes in the middle of a measure; the table follows length changes and is cleared on
exit."""
import random

from partiscan.model import Clef, Event, Measure, Part, Score, attributes_memo


def _score(seed=3, n_parts=4, n_meas=60):
    rnd = random.Random(seed)
    parts = []
    for _ in range(n_parts):
        ms = []
        for _ in range(n_meas):
            m = Measure(events=[Event() for _ in range(rnd.randint(0, 4))])
            if rnd.random() < 0.15:
                m.clef = Clef(sign=rnd.choice("GFC"), line=rnd.randint(1, 4))
            if rnd.random() < 0.15:
                m.key = rnd.randint(-5, 5)
            if rnd.random() < 0.1:
                m.time = rnd.choice([(3, 4), (6, 8), (2, 2)])
            if m.events and rnd.random() < 0.15:
                m.events[rnd.randrange(len(m.events))].clef = Clef(sign="F", line=4)
            ms.append(m)
        parts.append(Part(measures=ms))
    return Score(parts=parts, kind="score")


def test_table_same_as_direct_computation():
    sc = _score()
    for p in sc.parts:
        ref = [sc.attributes_at(p, i) for i in range(len(p.measures) + 2)]
        with attributes_memo():
            got = [sc.attributes_at(p, i) for i in range(len(p.measures) + 2)]
        assert got == ref


def test_table_follows_added_measure_and_clears():
    sc = _score(n_parts=1, n_meas=5)
    p = sc.parts[0]
    with attributes_memo():
        sc.attributes_at(p, 0)
        p.measures.append(Measure(key=4))
        assert sc.attributes_at(p, 5)[1] == 4
    p.measures[5].key = -2      # outside the batch: direct computation, not the table
    assert sc.attributes_at(p, 5)[1] == -2


def test_nested_batches():
    sc = _score(n_parts=1, n_meas=5)
    p = sc.parts[0]
    with attributes_memo():
        with attributes_memo():
            a = sc.attributes_at(p, 4)
        assert sc.attributes_at(p, 4) == a
