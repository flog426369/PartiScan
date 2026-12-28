"""Instrument appearing in the middle of the score: placed at its position in the full score."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.layout import PartSpec  # noqa: E402
from partiscan.model import BBox, Measure, Part, Score  # noqa: E402
from partiscan.omr.engine import _note_neighbours, placement_order  # noqa: E402
from partiscan.project import Project  # noqa: E402


class _PR:
    pass


def _parts(*names):
    return [Part(id=f"P{k + 1}", name=n) for k, n in enumerate(names)]


def _new(parts, name, sys_, si, idx, staff_part, pr):
    parts.append(Part(id=f"N{len(parts)}", name=name))
    pi = len(parts) - 1
    parts[pi]._new_in = (si, idx)
    staff_part[(si, idx)] = pi
    return pi


def test_new_part_goes_under_the_staff_above():
    parts = _parts("Flûte", "Hautbois", "Cor", "Trompette", "Violon")
    pr = _PR()
    # system: Flute, Oboe, [Celesta], Trumpet, Violin (the horn is hidden: usual order between the two neighbours)
    sys_ = [10, 11, 12, 13, 14]
    pr._staff_part = {(0, 10): 0, (0, 11): 1, (0, 13): 3, (0, 14): 4}
    pi = _new(parts, "Célesta", sys_, 0, 12, pr._staff_part, pr)
    _note_neighbours(parts, [pi], pr, 0, sys_)
    order = placement_order(parts)
    assert [parts[k].name for k in order] == ["Flûte", "Hautbois", "Cor", "Célesta", "Trompette", "Violon"]


def test_new_part_at_top_goes_above_the_staff_below():
    parts = _parts("Flûte", "Violon")
    pr = _PR()
    sys_ = [0, 1, 2]
    pr._staff_part = {(0, 1): 0, (0, 2): 1}
    pi = _new(parts, "Piccolo", sys_, 0, 0, pr._staff_part, pr)
    _note_neighbours(parts, [pi], pr, 0, sys_)
    assert [parts[k].name for k in placement_order(parts)] == ["Piccolo", "Flûte", "Violon"]


def test_two_new_parts_keep_their_order_and_can_chain():
    parts = _parts("Flûte", "Violon")
    pr = _PR()
    sys_ = [0, 1, 2, 3]
    pr._staff_part = {(0, 0): 0, (0, 3): 1}
    a = _new(parts, "Célesta", sys_, 0, 1, pr._staff_part, pr)
    b = _new(parts, "Harpe", sys_, 0, 2, pr._staff_part, pr)
    _note_neighbours(parts, [a, b], pr, 0, sys_)
    assert [parts[k].name for k in placement_order(parts)] == ["Flûte", "Célesta", "Harpe", "Violon"]


def test_unchanged_order_without_new_parts():
    parts = _parts("A", "B", "C")
    assert placement_order(parts) == [0, 1, 2]


def _measure(page):
    m = Measure()
    m.bbox = BBox(page=page, x=0, y=0, w=10, h=10)
    return m


def test_merge_inserts_new_part_by_name_and_keeps_other_parts_aligned():
    pr = Project()
    pr.score = Score(parts=[Part(id="P1", name="Flûte", measures=[_measure(0)]),
                            Part(id="P2", name="Trompette", measures=[_measure(0)]),
                            Part(id="P3", name="Violon", measures=[_measure(0)])])
    # re-reading page 1: the celesta appears between flute and trumpet
    new = Score(parts=[Part(id="X1", name="Flûte", measures=[_measure(1)]),
                       Part(id="X2", name="Célesta", measures=[_measure(1)]),
                       Part(id="X3", name="Trompette", measures=[_measure(1)]),
                       Part(id="X4", name="Violon", measures=[_measure(1)])])
    pr._merge(new, [1])
    names = [p.name for p in pr.score.parts]
    assert names == ["Flûte", "Célesta", "Trompette", "Violon"]
    assert [len(p.measures) for p in pr.score.parts] == [2, 2, 2, 2]
    # the trumpet keeps its page 0 and receives the trumpet's page 1 (not the celesta's)
    tr = pr.score.parts[2]
    assert tr.id == "P2" and tr.measures[1] is new.parts[2].measures[0]
    assert pr.score.parts[1].measures[0].bbox is None  # celesta absent from page 0


def test_merge_falls_back_to_index_when_names_differ():
    pr = Project()
    pr.score = Score(parts=[Part(id="P1", name="Portée 1", measures=[_measure(0)])])
    new = Score(parts=[Part(id="X1", name="Flûte", measures=[_measure(1)]),
                       Part(id="X2", name="Violon", measures=[_measure(1)])])
    pr._merge(new, [1])
    assert [len(p.measures) for p in pr.score.parts] == [2, 2]
    assert pr.score.parts[0].measures[1] is new.parts[0].measures[0]


def test_specs_follow_the_part_order():
    pr = Project()
    pr.score = Score(parts=[Part(name="Flûte"), Part(name="Célesta"), Part(name="Violon")])
    specs = [PartSpec(name="Flûte", labels=["Fl."]), PartSpec(name="Violon"), PartSpec(name="Célesta", labels=["Cel."])]
    out = pr._specs_matching_parts(specs)
    assert [s.name for s in out] == ["Flûte", "Célesta", "Violon"]
    assert out[0] is specs[0] and out[1].labels == ["Cel."]


def test_assemble_places_instrument_appearing_on_page_2(monkeypatch):
    """Full path: names read in front of the staves → assemble → merge into the project."""
    import numpy as np
    from types import SimpleNamespace
    from partiscan.model import Event, PageImage
    from partiscan.omr import engine
    from partiscan.omr.engine import PageRead, assemble
    from partiscan.omr.staves import PageStaves

    def fake_measures(score, part, st, r, pr, first_system=False, allow_multirest=True):
        m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
        m.bbox = BBox(page=pr.page.index, x=0, y=r.staff.index, w=10, h=10)
        m._src = (pr.page.index, r.staff.index)
        return [m]

    monkeypatch.setattr(engine, "_staff_measures", fake_measures)

    def page(i, labels):
        staves = [SimpleNamespace(index=k) for k in range(len(labels))]
        ps = PageStaves(staves=staves, systems=[list(range(len(labels)))], space=10, line_thickness=2)
        res = [SimpleNamespace(staff=s) for s in staves]
        pg = PageImage(index=i, source="x.pdf", source_page=i)
        return PageRead(page=pg, gray=np.zeros((2, 2)), staves=ps, results=res,
                        instrument_names=dict(enumerate(labels)))

    specs = [PartSpec(name="Flûte", instrument="Flûte", labels=["Fl."]),
             PartSpec(name="Trompette", instrument="Trompette", labels=["Tpt."]),
             PartSpec(name="Violon", instrument="Violon", labels=["Vln."])]
    pages = [page(0, ["Fl.", "Tpt.", "Vln."]), page(1, ["Fl.", "Celesta", "Tpt.", "Vln."])]
    score, warns = assemble(pages, kind="score", specs=specs)
    names = [p.name for p in score.parts]
    assert names[0] == "Flûte" and names[2:] == ["Trompette", "Violon"], names
    assert "lesta" in names[1]
    assert [len(p.measures) for p in score.parts] == [2, 2, 2, 2]
    # the trumpet does have its staff on every page (and not the celesta's)
    tr = score.parts[2]
    assert [getattr(m, "_src", None) for m in tr.measures] == [(0, 1), (1, 2)]
    assert [s.name for s in score._specs] == names
    assert any("rangé" in w for w in warns)

    # project: full reading, then re-reading of page 2 only → same order, nothing shifted
    pr = Project()
    pr.score.kind = "score"
    pr.specs = list(specs)
    pr._merge(score, [0, 1])
    pr.specs = pr._specs_matching_parts(score._specs)
    sc2, _ = assemble([page(1, ["Fl.", "Celesta", "Tpt.", "Vln."])], kind="score", specs=pr.current_specs())
    assert [p.name for p in sc2.parts] == names  # the celesta is now known, at its position
    pr._merge(sc2, [1])
    assert [p.name for p in pr.score.parts] == names
    assert [getattr(m, "_src", None) for m in pr.score.parts[2].measures] == [(0, 1), (1, 2)]
