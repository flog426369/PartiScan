"""Instruments of a system changed: no clef or key signature written again where it is already in
force (they were shown again at the start of the system, with a courtesy clef and key signature at the
end of the previous line)."""
from partiscan.editing import Editor
from partiscan.model import BBox, Clef, Event, Measure, Note, Part, Pitch, Score, renumber


def _score():
    sc = Score(kind="score")
    for k, name in enumerate(("Violon", "Alto", "Voix")):
        p = Part(id=f"P{k}", name=name)
        for mi in range(3):
            m = Measure(time=(4, 4) if mi == 0 else None, key=4 if mi == 0 else None,
                        clef=Clef("G", 2) if mi == 0 else None, new_system=mi > 0)
            m.events.append(Event(duration_type="whole", notes=[Note(pitch=Pitch("E", 4))]))
            if name != "Voix" or mi != 1:   # the voice is absent from the second system
                m.bbox = BBox(page=0, x=100, y=100 + 1000 * mi + 200 * k, w=500, h=80)
            p.measures.append(m)
        sc.parts.append(p)
    renumber(sc)
    return sc


def test_no_attributes_written_again():
    sc = _score()
    ed = Editor(sc)
    vln, alto, voix = sc.parts
    # second system: the staff read as violin is in fact the voice
    ed.set_system_instruments(1, 1, [(2, 1), (1, 1)])
    assert voix.measures[1].bbox is not None and vln.measures[1].bbox is None
    for p in sc.parts:
        for mi in (1, 2):
            assert p.measures[mi].key is None, (p.name, mi)
            assert p.measures[mi].clef is None, (p.name, mi)
        assert sc.attributes_at(p, 2)[:2] == (Clef("G", 2), 4)


def test_real_change_kept():
    sc = _score()
    vln, alto, voix = sc.parts
    voix.measures[0].key = 2        # the voice is in another key: the moved staff keeps its own
    ed = Editor(sc)
    ed.set_system_instruments(1, 1, [(2, 1), (1, 1)])
    assert voix.measures[1].key == 4
    assert voix.measures[2].key == 2   # and the voice goes back to its key on the next system
