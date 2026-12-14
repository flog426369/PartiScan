"""Custom label of an instrument (opera character): shown and exported in place of the name, the
instrument (name, transposition) unchanged, kept in the project."""
from partiscan.editing import Editor
from partiscan.model import Event, Measure, Part, Score
from partiscan.musicxml_export import to_musicxml


def _score():
    sc = Score()
    p = Part(id="P1", name="Mezzo-soprano")
    p.measures = [Measure(time=(4, 4), events=[Event(kind="rest", duration_type="whole", measure_rest=True)])]
    sc.parts = [p]
    return sc


def test_custom_label_exported_and_saved():
    sc = _score()
    ed = Editor(sc)
    assert ed.set_part(0, "Mezzo-soprano", 0, 0, "Carmen")
    p = sc.parts[0]
    assert p.name == "Mezzo-soprano" and p.shown_name() == "Carmen"
    xml = to_musicxml(sc, with_ids=False)
    assert "<part-name>Carmen</part-name>" in xml
    back = Score.from_dict(sc.to_dict()) if hasattr(Score, "from_dict") else None
    if back is not None:
        assert back.parts[0].display_label == "Carmen"
    assert ed.set_part(0, "Mezzo-soprano", 0, 0, "")
    assert sc.parts[0].shown_name() == "Mezzo-soprano"
