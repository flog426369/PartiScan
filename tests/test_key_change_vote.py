"""Key signature change carried over to the whole full score: the new concert key signature is
voted, not the offset (a part that missed an earlier change must not shift the others)."""
from partiscan.model import Clef, Event, Measure, Part, Score


def _score(olds, news, transp=None):
    s = Score(kind="score")
    for k, (old, new) in enumerate(zip(olds, news)):
        p = Part(id=f"P{k}", name=f"Violin {k}")
        p.transpose_chromatic = (transp or {}).get(k, 0)
        for i in range(3):
            m = Measure(number=str(i + 1), events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
            if i == 0:
                m.clef, m.key, m.time = Clef(), old, (4, 4)
            if i == 2:
                m.key = new
            p.measures.append(m)
        s.parts.append(p)
    return s


def test_parts_that_missed_a_change_do_not_shift_the_others():
    from partiscan.conductor_rules import unify_key_changes
    # 3 parts already in E major (4 sharps), 4 parts left in C major that read E major at measure 3
    s = _score([4, 4, 4, 0, 0, 0, 0], [None, None, None, 4, 4, 4, 4])
    unify_key_changes(s)
    assert [s.attributes_at(p, 2)[1] for p in s.parts] == [4] * 7


def test_change_carried_over_written_for_the_transposition():
    from partiscan.conductor_rules import unify_key_changes
    # concert G major → D major; part 3: clarinet in A (written a minor third higher: B♭ → F)
    s = _score([1, 1, 1, -2, 1], [2, 2, 2, None, None], transp={3: -3})
    unify_key_changes(s)
    assert [s.attributes_at(p, 2)[1] for p in s.parts] == [2, 2, 2, -1, 2]
