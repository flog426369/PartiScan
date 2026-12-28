"""Deletion of a time signature on a large score: pitches given again in one pass, checks after the display; same
score as before, undo included."""
import copy

from partiscan.editing import Editor
from partiscan.gui import time_recheck as T
from partiscan.model import BBox, Clef, Event, Measure, Note, Part, Pitch, Score, respell_measure
from partiscan.timing import bad_timing


def _score(parts=3, n=12):
    out = []
    for i in range(parts):
        p = Part(id=f"P{i}", name=f"Violin {i}")
        for k in range(n):
            m = Measure(time={0: (4, 4), 6: (3, 4)}.get(k), key={0: 2, 5: -3}.get(k), clef=Clef("G", 2) if k == 0 else None,
                        bbox=BBox(page=k // 6, x=0, y=0, w=10, h=10))
            m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch(s, 4))]) for s in "FBE"]
            if k < 6:
                m.events.append(Event(duration_type="quarter", notes=[Note(pitch=Pitch("F", 4), accidental="natural")]))
            p.measures.append(m)
        out.append(p)
    sc = Score(kind="score", parts=out)
    for p in sc.parts:
        for k in range(n):
            respell_measure(sc, p, k)
    return sc


def _content(sc):
    return [[(m.time, m.key, m.number, [(n.pitch.step, n.pitch.alter, n.accidental) for e in m.events for n in e.notes])
             for m in p.measures] for p in sc.parts]


def test_time_signature_deleted_same_music_and_undone():
    sc = _score()
    ed = Editor(sc)
    ed._refresh_all()
    before = copy.deepcopy(_content(sc))
    ed.select("attr:time:" + sc.parts[1].measures[6].id)
    assert ed.remove_attribute_change()
    after = _content(sc)
    assert all(p.measures[6].time is None for p in sc.parts)
    assert [[m[3] for m in p] for p in after] == [[m[3] for m in p] for p in before]
    assert {i.measure_index for i in bad_timing(sc)} >= set(range(6, 11))
    ed.undo()
    assert _content(sc) == before
    ed.redo()
    assert _content(sc) == after


class _Page:
    read = True


class _Project:
    def __init__(self, score):
        self.score, self.pages = score, [_Page(), _Page()]


def test_measures_to_check_again_are_those_of_the_error_list(monkeypatch):
    sc = _score()
    for p in sc.parts:
        p.measures[6].time = None
    copies = {1: {m.id: copy.deepcopy(m) for p in sc.parts for m in p.measures}}
    monkeypatch.setattr(T, "_read_copy", lambda page: copies[1])
    sc.parts[0].measures[8].events.pop()   # corrected by the user: left alone
    want = {(i.part_index, i.measure_index) for i in bad_timing(sc)
            if sc.parts[i.part_index].measures[i.measure_index].bbox.page == 1} - {(0, 8)}
    assert want and T.candidates(_Project(sc), [1]) == want


def test_question_waits_for_the_error_list(monkeypatch):
    from PySide6 import QtCore
    from partiscan.omr import homr_reader
    monkeypatch.setattr(homr_reader, "available", lambda: True)
    later, asked = [], []
    monkeypatch.setattr(QtCore, "QTimer", type("Q", (), {"singleShot": staticmethod(lambda ms, fn: later.append(fn))}))
    monkeypatch.setattr(T, "candidates", lambda pr, pages: {(0, 6)})
    monkeypatch.setattr(T, "_ask", lambda win, n, pages: asked.append(n) and False)

    class Win:
        project = _Project(_score())
        _checks_pending = True
    w = Win()
    T.recheck(w, [1])
    assert not asked and len(later) == 1
    w._checks_pending = False
    later.pop()()
    assert asked == [1] and not later
