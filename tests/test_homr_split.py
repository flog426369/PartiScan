"""HOMR alone: a system cut differently by PartiScan (missed barline) takes HOMR's measures when
every staff agrees."""
from types import SimpleNamespace

from partiscan.model import BBox, Event, Measure, Note, Part, Pitch, Score, StaffInfo, renumber
from partiscan.omr.homr_reader import _take_homr_measures


def _m(x, w, notes, staff):
    m = Measure(time=None)
    m.bbox = BBox(page=0, x=x, y=0, w=w, h=40)
    m.staff_index = staff
    for j, p in enumerate(notes):
        e = Event(duration_type="half", notes=[Note(pitch=Pitch(p, 4))])
        e.bbox = BBox(page=0, x=x + 5 + j * w // len(notes), y=10, w=8, h=8)
        m.events.append(e)
    return m


def _homr(n):
    out = []
    for _ in range(n):
        m = Measure()
        m.events = [Event(duration_type="half", notes=[Note(pitch=Pitch("C", 5))]),
                    Event(duration_type="half", notes=[Note(pitch=Pitch("D", 5))])]
        out.append(m)
    return out


def test_system_takes_homr_measures():
    sc = Score(kind="part")
    parts = []
    for k in range(2):
        p = Part(id=f"P{k}", name="Pno")
        # PartiScan missed a barline: the first measure covers two (wide frame)
        p.measures = [_m(0, 400, "CDEF", k), _m(400, 200, "GA", k)]
        p.measures[0].time = (4, 4)
        parts.append(p)
    sc.parts = parts
    renumber(sc)
    d = parts[0].measures[0]
    from partiscan.model import Direction
    d.directions.append(Direction(kind="dynamic", value="p", event_id=d.events[2].id))
    pages = [SimpleNamespace(staves=[StaffInfo(lines=[0, 10, 20, 30, 40], x0=0, x1=600, system=0),
                                     StaffInfo(lines=[50, 60, 70, 80, 90], x0=0, x1=600, system=0)])]
    project = SimpleNamespace(score=sc, pages=pages)
    lines = {(0, k): [(k, mi, m.bbox) for mi, m in enumerate(parts[k].measures)] for k in range(2)}
    split = {(0, k): (lines[(0, k)], _homr(3)) for k in range(2)}
    st = {}
    assert _take_homr_measures(project, lines, split, st) == 1
    for p in parts:
        assert len(p.measures) == 3
        assert [m.bbox.x for m in p.measures] == [0, 200, 400]     # old barline kept, wide one cut
    # the dynamic (on the 3rd note, second half of the wide measure) goes to the 2nd measure
    assert [len(m.directions) for m in parts[0].measures] == [0, 1, 0]


def test_staves_disagree_left_to_check():
    sc = Score(kind="part")
    parts = []
    for k in range(2):
        p = Part(id=f"P{k}", name="Pno")
        p.measures = [_m(0, 400, "CDEF", k), _m(400, 200, "GA", k)]
        p.measures[0].time = (4, 4)
        parts.append(p)
    sc.parts = parts
    renumber(sc)
    pages = [SimpleNamespace(staves=[StaffInfo(lines=[0, 10, 20, 30, 40], x0=0, x1=600, system=0),
                                     StaffInfo(lines=[50, 60, 70, 80, 90], x0=0, x1=600, system=0)])]
    project = SimpleNamespace(score=sc, pages=pages)
    lines = {(0, k): [(k, mi, m.bbox) for mi, m in enumerate(parts[k].measures)] for k in range(2)}
    split = {(0, 0): (lines[(0, 0)], _homr(3)), (0, 1): (lines[(0, 1)], _homr(4))}
    st = {}
    assert _take_homr_measures(project, lines, split, st) == 0
    assert st["systemes_a_verifier"] == 1 and len(parts[0].measures) == 2


def _two_staves(sc, measures_of):
    parts = []
    for k in range(2):
        p = Part(id=f"P{k}", name="Pno")
        p.measures = measures_of(k)
        p.measures[0].time = (4, 4)
        parts.append(p)
    sc.parts = parts
    renumber(sc)
    pages = [SimpleNamespace(staves=[StaffInfo(lines=[0, 10, 20, 30, 40], x0=0, x1=600, system=0),
                                     StaffInfo(lines=[50, 60, 70, 80, 90], x0=0, x1=600, system=0)])]
    return parts, SimpleNamespace(score=sc, pages=pages)


def _next_system(k):
    m = _m(0, 600, "CD", k)
    m.bbox = BBox(page=1, x=0, y=0, w=600, h=40)
    m.new_system = True
    return m


def test_alignment_padding_dropped():
    """The staff with fewer measures had an empty measure added at the reading: once both staves take
    HOMR's count, it goes (otherwise the two hands are shifted by one measure)."""
    sc = Score(kind="part")

    def measures_of(k):
        if k == 0:
            return [_m(0, 400, "CDEF", k), _m(400, 200, "GA", k), _next_system(k)]
        return [_m(0, 600, "CDEFGA", k), Measure(), _next_system(k)]
    parts, project = _two_staves(sc, measures_of)
    lines = {(0, k): [(k, mi, m.bbox) for mi, m in enumerate(parts[k].measures)
                      if m.bbox is not None and m.bbox.page == 0] for k in range(2)}
    split = {(0, k): (lines[(0, k)], _homr(3)) for k in range(2)}
    assert _take_homr_measures(project, lines, split, {}) == 1
    assert [len(p.measures) for p in parts] == [4, 4]
    assert all(p.measures[3].new_system for p in parts)


def test_background_insertion_not_repeated():
    """Background reading: the copy of a later batch holds the measures HOMR added on the earlier pages;
    they must not be inserted a second time."""
    import copy

    from partiscan.project import Project
    sc = Score(kind="part")
    parts, project = _two_staves(sc, lambda k: [_m(0, 400, "CDEF", k), _m(400, 200, "GA", k)])
    pr = Project.__new__(Project)
    pr.score = sc
    pr._after_reread_rules = lambda *_a: None
    pr.modified = False

    def batch():
        proxy = SimpleNamespace(score=copy.deepcopy(pr.score), pages=project.pages)
        ps = proxy.score.parts
        lines = {(0, k): [(k, mi, m.bbox) for mi, m in enumerate(ps[k].measures)] for k in range(2)}
        if all(len(p.measures) == 2 for p in ps):
            split = {(0, k): (lines[(0, k)], _homr(3)) for k in range(2)}
            _take_homr_measures(proxy, lines, split, {})
        return proxy.score
    pr.apply_homr(batch(), [0], merge_parts=False)
    assert [len(p.measures) for p in sc.parts] == [3, 3]
    pr.apply_homr(batch(), [1], merge_parts=False)     # next batch (other page): nothing new here
    assert [len(p.measures) for p in sc.parts] == [3, 3]
    assert all(len({m.id for m in p.measures}) == 3 for p in sc.parts)
