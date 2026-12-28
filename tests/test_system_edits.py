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


# ---------------------------------------------------------------- systems made of chosen staves (Page tab)
def _st(*mids):
    return [{"mid": float(m), "removed": False} for m in mids]


def _members(staves, bands):
    return [g for g in SE.staff_groups(staves, bands) if g]


def test_assign_staves_to_system():
    st = _st(100, 160, 220, 400, 460, 520)
    bands = SE.bands_for([[0, 1], [2, 3, 4, 5]], st, 1000, 10)
    # the staff 220 (read with the second system) goes back to the first one
    st2, b2, i, extra = SE.assign(st, bands, [2], 0, 1000, 10)
    assert _members(st2, b2) == [[0, 1, 2], [3, 4, 5]] and i == 0 and extra == []
    # a staff far away: the staves in between come too
    st3, b3, i, extra = SE.assign(st, bands, [4], 0, 1000, 10)
    assert _members(st3, b3) == [[0, 1, 2, 3, 4], [5]] and extra == [2, 3]
    # merging two systems: the staves of the next one given to the first
    st4, b4, _i, _e = SE.assign(st, bands, [2, 3, 4, 5], 0, 1000, 10)
    assert _members(st4, b4) == [[0, 1, 2, 3, 4, 5]]


def test_new_system_from_staves():
    st = _st(100, 160, 220, 280)
    bands = SE.bands_for([[0, 1, 2, 3]], st, 1000, 10)
    st2, b2, i, extra = SE.new_system(st, bands, [2, 3], 1000, 10)   # split in two
    assert _members(st2, b2) == [[0, 1], [2, 3]] and i == 1 and extra == []
    st3, b3, i, _e = SE.new_system(st, bands, [1, 2], 1000, 10)      # middle staves: three systems
    assert _members(st3, b3) == [[0], [1, 2], [3]] and i == 1


def test_ignore_and_delete_system():
    st = _st(100, 160, 400, 460)
    st[1]["manual"] = True
    bands = SE.bands_for([[0, 1], [2, 3]], st, 1000, 10)
    st2, b2 = SE.ignore(st, bands, [0], 1000, 10)
    assert st2[0]["removed"] and _members(st2, b2) == [[1], [2, 3]]
    st3, b3 = SE.ignore(st2, b2, [0], 1000, 10)                       # read again
    assert not st3[0]["removed"] and _members(st3, b3) == [[0, 1], [2, 3]]
    st4, _b4 = SE.ignore(st, bands, [1], 1000, 10)                    # added by hand: removed
    assert len(st4) == 3
    st5, b5 = SE.delete_system(st, bands, 1, 1000, 10)
    assert st5[2]["removed"] and st5[3]["removed"] and _members(st5, b5) == [[0, 1]]


def test_unassigned_staff_stays_outside():
    st = _st(100, 160, 300, 500)
    b = SE.bands_for([[0, 1], [3]], st, 1000, 10)
    assert _members(st, b) == [[0, 1], [3]]


def test_changed_systems():
    st = _st(100, 160, 400, 460)
    bands = SE.bands_for([[0, 1], [2, 3]], st, 1000, 10)
    read = {0: [100, 160], 1: [400, 460]}
    assert SE.changed_systems(st, bands, read, 10) == ([], 0)
    st2, b2, _i, _e = SE.assign(st, bands, [2, 3], 0, 1000, 10)
    assert SE.changed_systems(st2, b2, read, 10) == ([0], 2)


def _mx(page, si, x, w):
    m = _m(page, si, 0)
    m.bbox = BBox(page, x, 0, w, 10)
    return m


def test_skip_plan_unchanged_systems():
    page = PageImage(index=0, source="x.png", staff_space=10)
    page.staves = [_staff(100, 0), _staff(300, 1), _staff(500, 1)]
    sc = Score()
    p = Part(id="P1", name="Flûte", measures=[_mx(0, 0, 50, 100), _mx(0, 0, 150, 100),
                                              _mx(0, 1, 50, 80), _mx(0, 1, 130, 200), _mx(0, 1, 130, 200)])
    sc.parts = [p]
    # the 1st system stays (staff at 120), the 2nd is cut in two
    plan = SE.skip_plan(sc, page, [[120.0], [320.0], [520.0]], 10)
    assert plan == [{"mids": [120.0], "bars": [[50, 100, 1], [150, 100, 1]]}]
    # 2nd system kept too: the multi-measure rest (two measures at the same place) is counted
    plan = SE.skip_plan(sc, page, [[120.0], [320.0, 520.0]], 10)
    assert plan[1] == {"mids": [320.0, 520.0], "bars": [[50, 80, 1], [130, 200, 2]]}


def test_synthetic_staff_gives_the_same_measures():
    from partiscan.omr.recognize import synthetic_result
    from partiscan.omr.engine import _staff_measures

    class _St:
        x0, x1, space, index, n_lines = 40.0, 400.0, 10.0, 0, 5

        def top(self, _x):
            return 100.0

    class _PR:
        page = PageImage(index=0, source="x.png")
    r = synthetic_result(_St(), [[60, 100, 1], [160, 120, 3], [280, 110, 1]])
    ms = _staff_measures(Score(), Part(id="P1", name="x"), {"clef": None, "time": None}, r, _PR(), True)
    assert len(ms) == 5                                    # 1 + multi-measure rest of 3 + 1
    assert [m.bbox.x for m in ms] == [60, 160, 160, 160, 280]


def test_drawn_staff_outside_every_band_joins_the_nearest_system():
    mids = [100, 200, 300, 600, 700, 800]
    # below the last band, with a staff in between
    assert SE.cover([[50, 350], [550, 650]], [800], mids) == [[50, 350], [550, 820]]
    # between two systems: the nearest one, without reaching the other
    assert SE.cover([[50, 250], [550, 850]], [300], mids) == [[50, 450], [550, 850]]
    # above the first one
    assert SE.cover([[150, 350]], [100], mids) == [[80, 350]]
    # already held, or no system at all: nothing changes
    assert SE.cover([[50, 350]], [200], mids) == [[50, 350]]
    assert SE.cover([], [200], mids) == []


def test_reading_keeps_a_drawn_staff_outside_the_bands(monkeypatch):
    from partiscan.omr import staves as S

    def staff(y):
        return S.Staff([S.StaffLine(0, 500, 0.0, y + (k - 2) * 10.0, 2.0) for k in range(5)], 0, 500, 2.0)
    sts = [staff(y) for y in (100, 200, 300, 400)]
    monkeypatch.setattr(S, "FORCED", [[]])
    assert [len(g) for g in S.manual_grouping(sts, [[50, 250]])[1]] == [2]   # staves left out on purpose
    monkeypatch.setattr(S, "FORCED", [[[0, 385, 300, 415]]])
    assert [len(g) for g in S.manual_grouping(sts, [[50, 350]])[1]] == [4]


def test_deleted_system_loses_its_drawn_staves():
    st = [{"mid": y, "removed": False, "manual": y == 700} for y in (100, 200, 600, 700)]
    st2, bands = SE.delete_system(st, [[50, 300], [500, 800]], 1, 1000, 10)
    assert [(s["mid"], s["removed"]) for s in st2] == [(100, False), (200, False), (600, True)]
    assert len(bands) == 1
