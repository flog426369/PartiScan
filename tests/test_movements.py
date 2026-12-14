"""Changes of movement placed in the score: double barline, movements of the export, removal."""
from partiscan import movements as MV
from partiscan.editing import Editor
from partiscan.model import Event, Measure, Part, Score, renumber
from partiscan.musicxml_export import to_musicxml


def _score(n=6):
    sc = Score(kind="score", title="Suite")
    for k in range(2):
        p = Part(id=f"P{k}", name=f"I{k}")
        for mi in range(n):
            p.measures.append(Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                                      events=[Event(kind="rest", duration_type="whole", measure_rest=True)]))
        sc.parts.append(p)
    renumber(sc)
    return sc


def test_insert_and_remove():
    sc = _score()
    ed = Editor(sc)
    assert ed.set_movement(3, "Menuet", "Prélude")
    assert [p.measures[2].barline_right for p in sc.parts] == ["light-light"] * 2
    assert sc.sections == [{"title": "Prélude", "start": 0, "end": 2}, {"title": "Menuet", "start": 3, "end": 5}]
    assert MV.locked(sc)
    # shown in the score view, not in the exported file (movement-title there)
    assert "Menuet" in to_musicxml(sc, with_ids=True) and "Menuet" not in to_musicxml(sc, with_ids=False)
    # title changed
    ed.set_movement(3, "Gigue")
    assert sc.sections[1]["title"] == "Gigue" and len(MV.marks(sc)) == 2
    # removal: normal measure again, movements emptied
    dr = MV.at(sc, 3)[1]
    ed.select(dr.id)
    assert ed.delete()
    assert [p.measures[2].barline_right for p in sc.parts] == ["regular"] * 2
    assert MV.marks(sc) == [] and sc.sections == [] and not MV.locked(sc)


def test_three_movements_and_existing_double_bar():
    sc = _score(9)
    for p in sc.parts:
        p.measures[5].barline_right = "light-heavy"
    ed = Editor(sc)
    ed.set_movement(3, "II")
    ed.set_movement(6, "III")
    assert [(x["start"], x["end"]) for x in sc.sections] == [(0, 2), (3, 5), (6, 8)]
    assert sc.sections[0]["title"] == "Suite"
    ed.select(MV.at(sc, 6)[1].id)
    ed.delete()
    assert sc.parts[0].measures[5].barline_right == "light-heavy"   # left as it was
    assert [(x["start"], x["end"]) for x in sc.sections] == [(0, 2), (3, 8)]


def test_undo():
    sc = _score()
    ed = Editor(sc)
    ed.set_movement(2, "B", "A")
    assert ed.undo()
    assert MV.marks(ed.score) == []


def test_rename_from_export():
    sc = _score()
    ed = Editor(sc)
    ed.set_movement(3, "Menuet", "Prélude")
    assert ed.rename_movement(0, "Ouverture") and ed.rename_movement(3, "Gigue")
    assert [x["title"] for x in sc.sections] == ["Ouverture", "Gigue"]
    assert not ed.rename_movement(3, "Gigue") and not ed.rename_movement(3, "  ")
    ed.undo()
    assert [x["title"] for x in sc.sections] == ["Ouverture", "Menuet"]
