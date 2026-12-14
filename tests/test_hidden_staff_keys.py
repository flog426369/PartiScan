"""Full score with staves hidden on some systems: a key signature change read on the staves
present must not be outvoted by the absent parts, nor wait for a confirmation from systems
where the staff is not printed."""
from partiscan.model import BBox, Clef, Event, Measure, Part, Score


def _rest():
    return [Event(kind="rest", duration_type="whole", measure_rest=True)]


def _score(n_parts, present, n_meas=6, change_at=3):
    """n_parts parts; the first `present` ones are printed on the system starting at change_at
    (key change to 2 sharps), the others are hidden (no bbox)."""
    s = Score(kind="score")
    for k in range(n_parts):
        p = Part(id=f"P{k}", name=f"Violin {k}")
        for i in range(n_meas):
            m = Measure(number=str(i + 1), events=_rest())
            if i == 0:
                m.clef, m.key, m.time = Clef(), 4, (4, 4)
            m.new_system = i in (0, change_at)
            if k < present or i < change_at:
                m.bbox = BBox(page=0, x=10 * i, y=100 * k, w=10, h=10)
            if i == change_at and k < present:
                m.key = 2
            p.measures.append(m)
        s.parts.append(p)
    return s


def test_concert_key_change_on_present_staves_kept():
    from partiscan.layout import fix_concert_keys
    s = _score(12, 3)
    fix_concert_keys(s)
    for p in s.parts:
        assert s.attributes_at(p, 3)[1] == 2   # absent parts change key with the others
        assert s.attributes_at(p, 2)[1] == 4


def test_concert_key_change_on_too_few_present_staves_dropped():
    from partiscan.layout import fix_concert_keys
    s = _score(12, 12)
    for p in s.parts[1:]:
        p.measures[3].key = None
    fix_concert_keys(s)
    assert all(s.attributes_at(p, 3)[1] == 4 for p in s.parts)


def test_stabilise_key_ignores_systems_without_the_staff():
    from partiscan.omr.engine import _stabilise_keys
    p = Part(id="P1", name="Cello")
    reads = [4, 4, 2, None, None, 2]    # systems 3 and 4: staff hidden (not read)
    for i, r in enumerate(reads):
        m = Measure(number=str(i + 1), events=_rest(), new_system=True)
        m._read_key = r
        m.key = r
        p.measures.append(m)
    _stabilise_keys([p])
    assert p.measures[2].key == 2
