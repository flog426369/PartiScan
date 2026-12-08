"""Parts in sequence: instrument per part, length of the parts of the rebuilt full score,
measure number at the start of a page."""
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score
from partiscan.project import Project
from partiscan.score_checks import part_lengths


def _m(page=0, pad=False):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    if not pad:
        m.bbox = BBox(page, 0, 0, 10, 10)
    return m


def test_group_instrument():
    fp = PageImage(index=0, source="x.png", image_file="p0.png", part_start=True, part_name="Clarinette 2",
                   part_instrument="Clarinet")
    a, b = Part(id="P1", name="x"), Part(id="P2", name="y")
    Project._apply_group_instrument([a, b], fp)
    assert a.instrument == "Clarinet" and a.name == "Clarinette" and a.number == "2"
    assert a.transpose_chromatic == -2
    assert b.name == "Clarinette 2 portée 2"


def test_part_lengths():
    sc = Score(kind="part")
    sc.project_type = "parts"
    sc.rebuild_conductor = True
    sc.parts = [Part(id=f"P{k}", measures=[_m() for _ in range(n)] + [_m(pad=True) for _ in range(12 - n)])
                for k, n in enumerate((12, 12, 10))]
    out = part_lengths(sc)
    assert len(out) == 1 and out[0].part_index == 2 and out[0].measure_index == 10
    sc.rebuild_conductor = False
    assert part_lengths(sc) == []


class _St:
    x0, x1 = 100, 1000

    def top(self, x):
        return 300


class _PS:
    staves = [_St()]
    space = 10


class _Sp:
    def __init__(self, t, x0, y1):
        self.text, self.x0, self.x1, self.y1 = t, x0, x0 + 20, y1


def test_first_measure_number():
    f = Project._first_measure_number
    assert f([_Sp("72", 95, 290)], _PS(), 1200) == 72
    assert f([_Sp("72", 600, 290)], _PS(), 1200) is None      # number further along the system
    assert f([_Sp("Presto", 95, 290)], _PS(), 1200) is None


def _proj(n, starts, ptype="parts"):
    pr = Project()
    pr.score.project_type = ptype
    for i in range(n):
        pr.score.pages.append(PageImage(index=i, source="x.png", image_file=f"p{i}.png",
                                        part_start=i in starts, part_name=starts.get(i, "")))
    return pr


def test_group_editing():
    pr = _proj(8, {0: "Flûte", 3: "Hautbois", 6: "Cor"})
    sizes = lambda: [len(g) for _, _, g in pr.page_groups()]  # noqa: E731
    pr.set_group_size(0, 4)
    assert sizes() == [4, 2, 2] and pr.page_groups()[1][1] == "Hautbois"
    pr.insert_group(0, "Clarinette")
    assert sizes() == [3, 1, 2, 2] and pr.page_groups()[1][1] == "Clarinette"
    pr.remove_group(1)
    assert sizes() == [4, 2, 2]
    pr.remove_group(0)
    assert sizes() == [6, 2] and pr.page_groups()[0][1] == "Hautbois"


def test_movement_marker():
    from partiscan.project import _movement_marker as M
    assert M("IV.") and M("Menuetto") and M("(Allegro)") and M("2.")
    assert not M("Violin I") and not M("Oboe") and not M("Flûte 2")


def test_conductor_size():
    pr = _proj(6, {}, "score_parts")
    pr.set_conductor_size(2)
    assert [p.role for p in pr.pages] == ["", "", "part", "part", "part", "part"]
    assert [len(g) for _, _, g in pr.page_groups()] == [4]
