"""Two instruments created for a single one, merged when they are never on the same page."""
import pytest

from partiscan import instrument_merge as IM
from partiscan import tones as T
from partiscan.editing import Editor
from partiscan.model import BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, renumber


def _score(layout: dict, **kw):
    """layout: {name: pages where it has a staff}; one system of two measures per page (3 pages)."""
    sc = Score(kind="score")
    sc.pages = [PageImage(index=k, source=f"p{k}.png") for k in range(3)]
    for k, (name, pages) in enumerate(layout.items()):
        p = Part(id=f"P{k}", name=name.strip(), **kw.get(name, {}))
        for mi in range(6):
            pg = mi // 2
            m = Measure(time=(4, 4) if mi == 0 else None, key=0 if mi == 0 else None,
                        clef=Clef("G", 2) if mi == 0 else None, new_system=mi in (2, 4), new_page=mi in (2, 4))
            if pg in pages:
                m.events.append(Event(duration_type="whole", notes=[Note(pitch=Pitch("CDEFGAB"[k], 4))]))
                m.bbox = BBox(page=pg, x=100 + 500 * (mi % 2), y=100 + 200 * k, w=500, h=80)
            else:
                m.events.append(Event(kind="rest", duration_type="whole", measure_rest=True))
            p.measures.append(m)
        sc.parts.append(p)
    renumber(sc)
    return sc


def _steps(p):
    return "".join(m.events[0].notes[0].pitch.step if m.events[0].notes else "-" for m in p.measures)


def test_merge_gives_every_staff_to_the_one_kept():
    sc = _score({"Flûte": [0], "Flûte ": [1, 2], "Violon": [0, 1, 2]})
    ed = Editor(sc)
    a, b, v = sc.parts
    b.labels = ["Fl."]
    assert IM.duplicates(ed) == [(a, b)]
    res = IM.merge(ed, a, b)
    assert (res.systems, res.tone_changes) == (2, 0)
    assert [p.id for p in sc.parts] == ["P0", "P2"]
    assert _steps(a) == "CCDDDD" and _steps(v) == "EEEEEE"
    assert all(m.bbox is not None for m in a.measures) and a.labels == ["Fl."]
    assert all(m.clef is None and m.key is None for m in a.measures[1:])
    assert ed.system_ranges() == [(0, 1), (2, 3), (4, 5)]
    ed.undo()
    assert [p.id for p in ed.score.parts] == ["P0", "P1", "P2"]
    assert _steps(ed.score.parts[1]) == "--DDDD"


def test_refused_on_a_common_page():
    sc = _score({"Flûte": [0, 1], "Hautbois": [1, 2], "Violon": [0, 1, 2]})
    ed = Editor(sc)
    assert IM.common_pages(ed, sc.parts[0], sc.parts[1]) == [1]
    with pytest.raises(ValueError):
        IM.merge(ed, sc.parts[0], sc.parts[1])
    assert len(sc.parts) == 3 and not ed.undo_stack


def test_first_part_removed_keeps_the_breaks():
    sc = _score({"Flûte": [0], "Violon": [0, 1, 2], "Fl.": [1, 2]})
    for p in sc.parts[1:]:
        for m in p.measures:
            m.new_system = m.new_page = False
    ed = Editor(sc)
    IM.merge(ed, sc.parts[2], sc.parts[0])
    assert ed.system_ranges() == [(0, 1), (2, 3), (4, 5)]


def test_place_follows_the_pages():
    # the one kept was listed under the violin, but every staff received is above it
    sc = _score({"Flûte": [0, 1], "Violon": [0, 1, 2], "Fl.": []})
    ed = Editor(sc)
    IM.merge(ed, sc.parts[2], sc.parts[0])
    assert [p.name for p in sc.parts] == ["Fl.", "Violon"]


def test_divisi_staves_follow():
    sc = _score({"Flûte": [0], "Fl.": [1, 2], "Fl. div. 2": [2], "Violon": [0, 1, 2]})
    ed = Editor(sc)
    assert IM.merge(ed, sc.parts[0], sc.parts[1]).systems == 2
    assert [p.name for p in sc.parts] == ["Flûte", "Flûte div. 2", "Violon"]
    assert _steps(sc.parts[0]) == "CCDDDD" and _steps(sc.parts[1]) == "----EE"


def test_both_have_divisi_staves():
    sc = _score({"Flûte": [0], "Flûte div. 2": [0], "Fl.": [2], "Fl. div. 2": [2], "Violon": [0, 1, 2]})
    ed = Editor(sc)
    IM.merge(ed, sc.parts[0], sc.parts[2])
    assert [p.name for p in sc.parts] == ["Flûte", "Flûte div. 2", "Violon"]
    assert _steps(sc.parts[0]) == "CC--EE" and _steps(sc.parts[1]) == "DD--FF"


HORN_F = dict(instrument="Horn", instrument_key="F", transpose_chromatic=-7, transpose_diatonic=-4)
HORN_E = dict(instrument="Horn", instrument_key="E", octave=-1, transpose_chromatic=-8, transpose_diatonic=-5)


def test_horns_in_two_keys_become_one_that_changes_key():
    sc = _score({"Cor": [0], "Cor ": [2], "Violon": [0, 1, 2]}, **{"Cor": HORN_F, "Cor ": HORN_E})
    sc.parts[0].measures[0].key = 1
    sc.parts[1].measures[0].key = -4
    ed = Editor(sc)
    a = sc.parts[0]
    res = IM.merge(ed, a, sc.parts[1])
    assert res.tone_changes == 1
    assert [m.tone for m in a.measures] == ["", "", "", "", "E:-1", ""]
    assert T.transposition_at(a, 1) == (-7, -4) and T.transposition_at(a, 5) == (-8, -5)
    assert [sc.attributes_at(a, i)[1] for i in range(6)] == [1, 1, 1, 1, -4, -4]


def test_other_instruments_take_the_transposition_kept():
    cl = dict(instrument="Clarinet", instrument_key="Bb", transpose_chromatic=-2, transpose_diatonic=-1)
    sc = _score({"Clarinette": [0], "Cl.": [1, 2], "Violon": [0, 1, 2]},
                **{"Clarinette": cl, "Cl.": dict(instrument="Clarinet")})
    ed = Editor(sc)
    IM.merge(ed, sc.parts[0], sc.parts[1])
    assert not T.has_changes(sc.parts[0]) and T.transposition_at(sc.parts[0], 5) == (-2, -1)
    assert _steps(sc.parts[0]) == "CCDDDD"


def test_marks_and_stored_list_follow():
    sc = _score({"Flûte": [0], "Fl.": [1, 2], "Violon": [0, 1, 2]})
    sc.pages[1].forced_systems = [[0, ["Fl.", "+Fl.", "Violon"]]]
    sc.pages[1].checked_cells = [[0, "Fl."], [-1, "*"]]
    sc.layout_choices = {"page": 0, "n": 3, "specs": [{"name": "Flûte"}, {"name": "Fl."}, {"name": "Violon"}]}
    ed = Editor(sc)
    IM.merge(ed, sc.parts[0], sc.parts[1])
    assert sc.pages[1].forced_systems == [[0, ["Flûte", "+Flûte", "Violon"]]]
    assert sc.pages[1].checked_cells == [[0, "Flûte"], [-1, "*"]]
    assert [d["name"] for d in sc.layout_choices["specs"]] == ["Flûte", "Violon"]
