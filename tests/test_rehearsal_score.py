"""Full score: a rehearsal mark is placed above the top staff only."""
from partiscan.editing import Editor
from partiscan.model import Direction, Measure, Part, Score, renumber


def test_set_rehearsal_clears_other_staves():
    sc = Score(kind="score")
    sc.parts = [Part(id=f"P{k}", name=f"I{k}", measures=[Measure(time=(4, 4)) for _ in range(3)]) for k in range(3)]
    renumber(sc)
    sc.parts[2].measures[1].directions.append(Direction(kind="rehearsal", value="A"))
    ed = Editor(sc)
    assert ed.set_rehearsal({0: 1}, "B", {1: 1, 2: 1})
    marks = [[d.value for d in p.measures[1].directions if d.kind == "rehearsal"] for p in sc.parts]
    assert marks == [["B"], [], []]
