"""Systems corrected by hand: band operations, staves of a missing system, re-read that keeps
the corrections of the unchanged systems."""
import numpy as np

from partiscan import system_edits as SE
from partiscan.model import BBox, Event, Measure, PageImage, Part, Score, StaffInfo


def test_merge_split_delete_add():
    b = [[0, 100], [101, 200], [201, 300]]
    assert SE.merge(b, 0) == [[0, 200], [201, 300]]
    assert SE.merge(b, 2) == b                     # last band: nothing to merge with
    assert SE.split(b, 1, 150) == [[0, 100], [101, 150], [151, 200], [201, 300]]
    assert SE.split(b, 1, 250) == b                # outside the band
    assert SE.delete(b, 1) == [[0, 100], [201, 300]]
    out, i = SE.add(b, 80, 120)
    assert out == [[0, 79], [80, 120], [121, 200], [201, 300]] and i == 1
    out, i = SE.add(b, 90, 210)                    # swallows the middle band
    assert out == [[0, 89], [90, 210], [211, 300]] and i == 1


def test_split_between_staves():
    centres = [20, 60, 140, 180]
    assert SE.split_y(centres, 0, 200, 100) == 100
    assert SE.split_y(centres, 0, 200, 150) == 160
    assert SE.split_y(centres, 0, 200, 10) is None   # no staff above the click


def test_clean_overlap():
    assert SE.clean([[50, 10], [40, 90], [200, 200]]) == [[10, 45], [46, 90]]


def test_even_staves():
    st = SE.even_staves(0, 400, 10, 500, 2, 10)
    assert st == [[10, 80, 500, 120], [10, 280, 500, 320]]


def _staff_image(tops, space=10, h=600, w=800, dotted=False):
    img = np.zeros((h, w), np.uint8)
    for t in tops:
        for k in range(5):
            y = t + k * space
            img[y:y + 2, 50:750] = 1
            if dotted:
                img[y:y + 2, 50:750:6] = 0   # holes every 6 pixels
    return img


def test_find_staves():
    img = _staff_image([100, 300], dotted=True)
    st = SE.find_staves(img, 50, 450, 40, 760, 10)
    assert len(st) == 2
    assert abs(st[0][1] - 100) <= 2 and abs(st[0][3] - 140) <= 2
    assert SE.find_staves(np.zeros((600, 800), np.uint8), 50, 450, 40, 760, 10) == []


def _m(page, si, n):
    m = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    m.bbox = BBox(page, 0, 0, 10, 10)
    m.staff_index = si
    m.number = str(n)
    return m


def _staff(y, system):
    return StaffInfo(lines=[y + 10 * k for k in range(5)], x0=0, x1=100, system=system)


def test_restore_unchanged_systems():
    page = PageImage(index=0, source="x.png", staff_space=10)
    page.staves = [_staff(100, 0), _staff(300, 1), _staff(500, 2)]
    sc = Score()
    sc.pages = [page]
    p = Part(id="P1", name="Flûte", measures=[_m(0, 0, 1), _m(0, 0, 2), _m(0, 1, 3), _m(0, 2, 4)])
    q = Part(id="P2", name="Hautbois", measures=[_m(0, 0, 1), _m(0, 0, 2), _m(0, 1, 3), _m(0, 2, 4)])
    sc.parts = [p, q]
    corrected = p.measures[0]
    corrected.events[0].duration_type = "half"        # correction made by hand
    snap = SE.page_snapshot(sc, page)
    # re-read: a system added above by hand (staff indices shift), systems 1 and 2 merged, system 0 unchanged
    # but its staff given to another part (P3) by the re-read
    page.staves = [_staff(20, 0), _staff(102, 1), _staff(300, 2), _staff(500, 2)]
    r = Part(id="P3", name="Basson", measures=[_m(0, 0, 0), _m(0, 1, 1), _m(0, 1, 2), _m(0, 2, 3), _m(0, 2, 4)])
    p.measures = [_m(0, 0, 0), _m(0, 1, 1), _m(0, 1, 2), _m(0, 2, 3), _m(0, 2, 4)]
    q.measures = [_m(0, 0, 0), _m(0, 1, 1), _m(0, 1, 2), _m(0, 2, 3), _m(0, 2, 4)]
    sc.parts = [p, q, r]
    assert SE.restore_unchanged(sc, page, snap) == 1
    assert p.measures[1] is corrected and p.measures[1].events[0].duration_type == "half"
    assert corrected.staff_index == 1                 # follows its staff, now the 2nd of the page
    assert r.measures[1].bbox is None and r.measures[1].events[0].measure_rest   # new part: empty there
    assert p.measures[3] is not snap["measures"][1]["P1"][0]


def test_restore_skips_changed_measure_count():
    page = PageImage(index=0, source="x.png", staff_space=10)
    page.staves = [_staff(100, 0)]
    sc = Score()
    p = Part(id="P1", name="Flûte", measures=[_m(0, 0, 1), _m(0, 0, 2)])
    sc.parts = [p]
    snap = SE.page_snapshot(sc, page)
    p.measures = [_m(0, 0, 1), _m(0, 0, 2), _m(0, 0, 3)]
    assert SE.restore_unchanged(sc, page, snap) == 0
