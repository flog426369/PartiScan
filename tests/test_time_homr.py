"""Full score whose time signature PartiScan did not read (2/4 stuck to the key signature, 4/4
supposed): HOMR's time signature, read on most staves of the system, is taken; time signature
changed by the user after the reading: the wrong measures not corrected are checked again."""
import base64
import copy
import pickle
import zlib

from partiscan.model import BBox, Event, Measure, PageImage, Part, Score
from partiscan.omr.homr_reader import _take_homr_system_time
from partiscan.gui import time_recheck as T


def _m(n_eighths, time=None, page=0, x=0):
    m = Measure(events=[Event(kind="rest", duration_type="eighth") for _ in range(n_eighths)])
    m.time = time
    m.bbox = BBox(page, x, 0, 100, 50)
    return m


def _score(n_parts=4, n_meas=3, eighths=8):
    sc = Score(kind="score")
    for k in range(n_parts):
        sc.parts.append(Part(id=f"P{k + 1}", measures=[_m(eighths, x=100 * i) for i in range(n_meas)]))
    return sc


def _todo(sc):
    todo, read, jobs = [], {}, {}
    for pi, p in enumerate(sc.parts):
        ms = [(pi, mi, m.bbox) for mi, m in enumerate(p.measures)]
        todo.append(((0, pi), ms, [(pi, mi) for pi, mi, _ in ms]))
    return todo, read, jobs


def _homr_line(n_meas, eighths, time):
    hm = [_m(eighths) for _ in range(n_meas)]
    hm[0].time = time
    return hm


def test_homr_time_taken_for_the_system():
    sc = _score()
    sc.time_missing = True
    todo, read, jobs = _todo(sc)
    for n in range(3):   # 3 staves out of 4 read 2/4 by HOMR, measures of 2 quarter notes
        jobs[n] = ("line", None)
        read[n] = _homr_line(3, 4, (2, 4))
    assert _take_homr_system_time(sc, todo, read, jobs) == 1
    assert all(p.measures[0].time == (2, 4) for p in sc.parts)
    assert sc.time_missing is False


def test_homr_time_kept_when_measures_do_not_fill_it():
    sc = _score()
    todo, read, jobs = _todo(sc)
    for n in range(3):   # HOMR "sees" 2/4 but its measures last 4 quarter notes: PartiScan's 4/4 stays
        jobs[n] = ("line", None)
        read[n] = _homr_line(3, 8, (2, 4))
    assert _take_homr_system_time(sc, todo, read, jobs) == 0
    assert all(p.measures[0].time is None for p in sc.parts)


def test_single_staff_does_not_decide():
    sc = _score()
    todo, read, jobs = _todo(sc)
    jobs[0] = ("line", None)
    read[0] = _homr_line(3, 4, (2, 4))
    for n in (1, 2, 3):
        jobs[n] = ("line", None)
        read[n] = _homr_line(3, 4, None)
    assert _take_homr_system_time(sc, todo, read, jobs) == 0


def _project(sc):
    class P:
        pass
    pr = P()
    pr.score = sc
    pg = PageImage(index=0, source="x.pdf")
    pg.read = True
    copy_ = {q.id: [m for m in q.measures] for q in sc.parts}
    pg.read_copy = base64.b64encode(zlib.compress(pickle.dumps(copy.deepcopy(copy_)))).decode("ascii")
    sc.pages = [pg]
    pr.pages = sc.pages
    return pr


def test_time_change_rechecks_uncorrected_measures():
    # read as 4/4 (measures of 8 eighths), the user sets 2/4: the measures become wrong
    sc = _score(n_parts=2, n_meas=2, eighths=8)
    before = T.time_map(sc)
    pr = _project(sc)
    for p in sc.parts:
        p.measures[0].time = (2, 4)
    after = T.time_map(sc)
    assert all(before[k][0] != after[k][0] for k in after)
    # the user corrected one measure himself (now 4 eighths): it is not a candidate
    sc.parts[1].measures[1].events = sc.parts[1].measures[1].events[:4]
    todo = T.candidates(pr, [0])
    assert (1, 1) not in todo and len(todo) == 3
    # HOMR's re-reading (copy): right measures taken, a measure still wrong is not
    checked = copy.deepcopy(sc)
    checked.parts[0].measures[0].events = checked.parts[0].measures[0].events[:4]
    checked.parts[0].measures[1].events = checked.parts[0].measures[1].events[:4]
    checked.parts[1].measures[0].events = checked.parts[1].measures[0].events[:6]
    calls = []
    assert T.apply(pr, checked, todo, lambda: calls.append(1)) == 2
    assert calls == [1]
    assert len(sc.parts[0].measures[0].events) == 4 and len(sc.parts[1].measures[0].events) == 8
