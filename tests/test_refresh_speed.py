"""Refresh speed-ups (0.51.48): same results as before."""
import random
from fractions import Fraction

from partiscan.model import Event, Measure, Note, Pitch, TYPE_QUARTERS, attributes_memo
from partiscan import score_checks


def _quarters_ref(e):
    if e.grace:
        return Fraction(0)
    q = TYPE_QUARTERS.get(e.duration_type, Fraction(1)) * (2 - Fraction(1, 2 ** e.dots))
    if e.tuplet:
        a, n = e.tuplet
        q = q * Fraction(n, a)
    return q


def _onsets_ref(m):
    out = []
    for v in m.voices():
        t = Fraction(0)
        for e in m.voice_events(v):
            out.append((t, v, e))
            t += _quarters_ref(e)
    out.sort(key=lambda o: (o[0], o[1]))
    return out


def _random_measure(rnd):
    m = Measure()
    for _ in range(rnd.randint(0, 14)):
        e = Event(duration_type=rnd.choice(list(TYPE_QUARTERS)), dots=rnd.choice([0, 0, 1, 2]),
                  voice=rnd.choice([1, 1, 2, 3]), grace=rnd.random() < 0.1)
        if rnd.random() < 0.2:
            e.tuplet = rnd.choice([(3, 2), [3, 2], (5, 4)])   # list: old projects
        if rnd.random() < 0.7:
            e.kind = "note"
            e.notes = [Note(pitch=Pitch(step="C", octave=4))]
        else:
            e.kind = "rest"
        m.events.append(e)
    return m


def test_quarters_cache_identical():
    rnd = random.Random(3)
    for _ in range(300):
        for e in _random_measure(rnd).events:
            assert e.quarters() == _quarters_ref(e)
            e.dots = (e.dots + 1) % 3          # changed afterwards: new value
            assert e.quarters() == _quarters_ref(e)


def test_onsets_identical_with_and_without_memo():
    rnd = random.Random(7)
    ms = [_random_measure(rnd) for _ in range(300)]
    for m in ms:
        ref = [(t, v, id(e)) for t, v, e in _onsets_ref(m)]
        assert [(t, v, id(e)) for t, v, e in score_checks._onsets(m)] == ref
        with attributes_memo():
            a = score_checks._onsets(m)
            assert score_checks._onsets(m) is a      # computed once during the batch
            assert [(t, v, id(e)) for t, v, e in a] == ref


def test_onset_memo_empty_outside_batch():
    m = _random_measure(random.Random(1))
    with attributes_memo():
        a = score_checks._onsets(m)
    m.events.append(Event(duration_type="quarter", voice=1))
    assert len(score_checks._onsets(m)) == len(a) + 1   # outside the batch: recomputed


def test_selected_ids_same_order():
    from partiscan.editing import Editor
    from partiscan.model import Part, Score
    rnd = random.Random(11)
    sc = Score(parts=[Part(measures=[_random_measure(rnd) for _ in range(20)]) for _ in range(4)])
    ed = Editor(sc)
    allids = [i for p in sc.parts for m in p.measures for e in m.events for i in e.element_ids() + [e.id]]
    order = {}
    for k, i in enumerate(allids):
        order.setdefault(i, k)
    for _ in range(50):
        pick = rnd.sample(allids, rnd.randint(1, 6)) + ["inconnu"]
        rnd.shuffle(pick)
        ed.selection, ed.extra = pick[0], pick[1:]
        ref = []
        for i in pick:
            if i in order and i not in ref:
                ref.append(i)
        ref.sort(key=lambda i: [k for k, j in enumerate(allids) if j == i][0])
        assert ed.selected_ids() == ref
