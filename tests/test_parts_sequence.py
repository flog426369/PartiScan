""""Several parts in sequence" project: page groups, completed parts, export."""
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score
from partiscan.project import Project


def _project(n_pages, starts):
    pr = Project()
    pr.score.project_type = "parts"
    for i in range(n_pages):
        pr.score.pages.append(PageImage(index=i, source="x.png", image_file=f"p{i}.png",
                                        part_start=i in starts, part_name=starts.get(i, "")))
    return pr


def _m(page):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    m.bbox = BBox(page, 0, 0, 10, 10)
    return m


def test_page_groups():
    pr = _project(5, {2: "Flûte", 4: "Hautbois"})
    g = pr.page_groups()
    assert [[p.index for p in pgs] for _, _, pgs in g] == [[0, 1], [2, 3], [4]]
    assert [n for _, n, _ in g] == ["", "Flûte", "Hautbois"]
    assert pr.group_of_page()[3] == "p2.png"


def test_arrange_and_pad():
    pr = _project(4, {2: "Flûte"})
    pr.score.rebuild_conductor = False   # simple padding at the end (without realignment on the markers)
    a = Part(id="P1", name="Clarinette", group="p0.png", measures=[_m(0), _m(1), _m(1)])
    b = Part(id="P1", name="Instrument", group="p2.png", measures=[_m(2)])
    pr.score.parts = [b, a]
    pr.arrange_parts()
    ps = pr.score.parts
    assert ps[0] is a and ps[1] is b
    assert ps[0].id != ps[1].id
    assert ps[1].name == "Flûte"
    assert len(ps[1].measures) == 3 and Project._is_pad(ps[1].measures[-1])
    # page 3 read again: only the measures of the part of its group are removed
    b.measures.insert(1, _m(3))
    assert pr.remove_page_measures(3) == 1
    assert len(a.measures) == 3


def test_export_keeps_parts_apart():
    from partiscan.musicxml_export import multi_staff_spans
    sc = Score(kind="part")
    sc.parts = [Part(id="P1", group="g1", measures=[Measure()]), Part(id="P2", group="g1", measures=[Measure()]),
                Part(id="P3", group="g2", measures=[Measure()])]
    assert multi_staff_spans(sc) == [(0, 1)]
