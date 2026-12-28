"""Large full scores: the short cuts (undo of a few measures, checks of the measures changed, faster saving) give the
same result as the whole work."""
import copy
import json
import random
from dataclasses import asdict

import pytest

from partiscan import collection
from partiscan.editing import CellSnap, Editor, Packed
from partiscan.live_checks import LiveChecks
from partiscan.model import BBox, Clef, Direction, Event, Lyric, Measure, Note, Part, Pitch, Score, attributes_memo
from partiscan.model import attributes_once, forget_attributes
from partiscan.project import _json_plain


def _score(seed=1, parts=5, n=30):
    r = random.Random(seed)
    out = []
    for i in range(parts):
        p = Part(id=f"P{i}", name=("Flute", "Violin", "Viola", "Horn", "Cello")[i % 5])
        for k in range(n):
            m = Measure(time={0: (4, 4), 9: (3, 4), 20: (0, 4)}.get(k), key={0: 2, 12: -1}.get(k),
                        clef=Clef("G", 2) if k == 0 else None, bbox=BBox(page=k // 10, x=0, y=0, w=10, h=10),
                        repeat_bars=1 if k == 15 else 0)
            for _ in range(r.choice((0, 2, 3, 4))):
                m.events.append(Event(duration_type=r.choice(("quarter", "quarter", "half", "eighth")), notes=[
                    Note(pitch=Pitch(r.choice("CDEFGAB"), r.choice((3, 4, 5, 6))),
                         accidental=r.choice((None, None, "sharp", "natural")))]))
            if not m.events:
                m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
            p.measures.append(m)
        out.append(p)
    return Score(kind="score", parts=out)


def _state(sc):
    return json.dumps(asdict(sc), sort_keys=True, default=str)


OPS = [("move_pitch", 1), ("move_pitch", 7), ("move_chromatic", 1), ("set_accidental", "flat"), ("set_duration", "eighth"),
       ("set_duration", "half"), ("toggle_dot",), ("toggle_articulation", "staccato"), ("set_dynamic", "f"),
       ("add_interval", 2), ("add_to_chord", "G"), ("insert_note_after", "E"), ("insert_note_after", "E", True),
       ("insert_in_voice", "C", 2), ("remove_event",), ("delete",), ("delete", True)]


@pytest.mark.parametrize("seed", range(6))
def test_undo_of_measures_and_checks_of_measures(seed):
    r = random.Random(seed)
    sc = _score(seed)
    ed, live = Editor(sc), LiveChecks()
    ed._refresh_all()
    live.run(sc)
    ed.take_touched()
    states, local = [_state(sc)], 0
    for _ in range(40):
        ids = [e.element_ids()[0] for p in sc.parts for m in p.measures for e in m.events if e.notes]
        ed.select(r.choice(ids))
        op, *args = r.choice(OPS)
        if op in ("move_pitch", "set_duration", "toggle_dot") and r.random() < .4:
            ed.extra = r.sample(ids, 3)
        assert ed.apply(getattr(ed, op), *args)
        local += isinstance(ed.undo_stack[-1][1], CellSnap)
        states.append(_state(sc))
        columns = ed.take_touched()
        if r.random() < .3:   # another change that is not limited to a measure
            ed.select(ids[0])
            if ed.set_barline(r.choice(("light-light", "regular"))):
                states.append(_state(sc))
                columns = ed.take_touched()
        assert live.run(sc, columns) == LiveChecks().run(sc)
    assert local > 25
    for before in reversed(states[:-1]):
        assert ed.undo()
        assert _state(sc) == before
        assert live.run(sc, ed.take_touched()) == LiveChecks().run(sc)
    assert not ed.can_undo()
    for after in states[1:]:
        assert ed.redo()
        assert _state(sc) == after


def test_measure_moved_since_the_edit_is_found_again():
    sc = _score()
    ed = Editor(sc)
    m = next(m for m in sc.parts[1].measures[5:] if m.events[0].notes)
    ed.select(m.events[0].notes[0].id)
    before = m.events[0].notes[0].pitch.diatonic()
    ed.move_pitch(1)
    for p in sc.parts:
        p.measures.insert(0, Measure())   # (page read in the meantime)
    ed.undo()
    k = next(k for k, x in enumerate(sc.parts[1].measures) if x.id == m.id)
    assert sc.parts[1].measures[k].events[0].notes[0].pitch.diatonic() == before


def test_clef_in_the_middle_of_the_measure_whole_state_kept():
    sc = _score()
    ed = Editor(sc)
    m = next(m for m in sc.parts[0].measures if m.events[0].notes)
    m.events[0].clef = Clef("F", 4)
    ed.select(m.events[0].notes[0].id)
    ed.remove_event()
    assert not isinstance(ed.undo_stack[-1][1], CellSnap) and ed.take_touched() is None


def test_undo_state_compressed():
    raw = b"measure" * 100_000
    p = Packed(raw)
    Packed._pool.submit(lambda: None).result()
    assert p._raw is None and len(p._small) < len(raw) / 5 and p.bytes() == raw


def test_saved_file_unchanged():
    sc = _score()
    sc.parts[0].measures[0].events[0].lyrics = [Lyric(text="la")]
    sc.parts[0].measures[0].directions = [Direction(kind="dynamic", value="f", bbox=BBox(0, 1, 2, 3, 4))]
    sc.measures_ok = {"m1": ["x", ["range"]]}
    assert json.dumps(sc, ensure_ascii=False, default=_json_plain) == \
        json.dumps(sc.to_dict(), ensure_ascii=False, default=_json_plain)


def test_attributes_looked_for_once():
    sc = _score()
    p = sc.parts[0]

    @attributes_once
    def rule(score):
        a = score.attributes_at(p, 14)[1]
        p.measures[13].key = 4
        forget_attributes(p)
        return a, score.attributes_at(p, 14)[1]
    assert rule(sc) == (-1, 4) and rule.__name__ == "rule"
    with attributes_memo():
        assert sc.attributes_at(p, 14)[1] == 4


def test_every_object_found_again_at_closing():
    mark = copy.copy(Score())
    collection.new_score()
    try:
        assert any(o is mark for o in collection.all_objects())
    finally:
        import gc
        gc.unfreeze()
