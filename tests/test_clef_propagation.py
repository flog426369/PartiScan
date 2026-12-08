"""Clef change in the middle of a measure: kept in mind for the following systems (reading),
and a clef placed earlier stops at it (editing)."""
from partiscan.editing import Editor
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.project import Project


def _part():
    p = Part(id="P2", name="Pno")
    for k in range(4):
        m = Measure(time=(2, 4), key=0)
        m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch("G", 2))]),
                    Event(duration_type="quarter", notes=[Note(pitch=Pitch("F", 2))])]
        p.measures.append(m)
    p.measures[0].clef = Clef("F", 4)
    return p


def test_system_clef_kept_after_mid_measure_change():
    sc = Score(kind="part")
    p = _part()
    p.measures[1].events[1].clef = Clef("G", 2)     # treble in the middle of measure 2
    p.measures[3].clef = Clef("F", 4)                # new system: bass clef printed again
    p.measures[3].new_system = True
    sc.parts = [p]
    renumber(sc)
    pr = Project()
    pr.score = sc
    pr._normalize_attributes()
    assert p.measures[3].clef == Clef("F", 4)        # not taken for a repetition of the first clef
    assert sc.attributes_at(p, 3)[0] == Clef("F", 4)


def test_set_clef_stops_at_mid_measure_clef():
    sc = Score(kind="part")
    p = _part()
    p.measures[0].clef = Clef("G", 2)
    p.measures[2].events[1].clef = Clef("G", 2)     # change in the middle of measure 3
    sc.parts = [p]
    renumber(sc)
    ed = Editor(sc)
    ed.select(p.measures[1].events[0].notes[0].id)
    assert ed.set_clef(Clef("F", 4))
    assert p.measures[1].events[0].notes[0].pitch.diatonic() == Pitch("G", 2).diatonic() - 12
    assert p.measures[2].events[0].notes[0].pitch.diatonic() == Pitch("G", 2).diatonic() - 12
    assert p.measures[2].events[1].notes[0].pitch == Pitch("F", 2)   # after the treble clef: unchanged
    assert p.measures[3].events[0].notes[0].pitch == Pitch("G", 2)



def test_missing_clef_keeps_written_place():
    """Treble clef missed in a bass staff (the reader computed the pitches with it): the notes come back
    to their written place in bass clef; placing the treble clef then gives the pitches of the original."""
    from partiscan.model import BBox, PageImage, StaffInfo
    sc = Score(kind="part")
    p = _part()
    lines = [100.0, 110.0, 120.0, 130.0, 140.0]
    for m in p.measures:
        m.bbox = BBox(page=0, x=0, y=100, w=100, h=40)
        for e in m.events:
            e.notes[0].pitch = Pitch("F", 4)           # read in treble clef: bottom space...
            e.notes[0].bbox = BBox(page=0, x=10, y=130, w=10, h=10)   # ...written in the bottom space
    p.measures[2].events[1].notes[0].pitch = Pitch("A", 2)   # (this measure: already in its place)
    p.measures[2].events[1].notes[0].bbox = BBox(page=0, x=10, y=130, w=10, h=10)
    sc.parts = [p]
    renumber(sc)
    pr = Project()
    pr.score = sc
    sc.pages = [PageImage(index=0, source="x", staves=[StaffInfo(lines=lines, x0=0, x1=500)])]
    done = pr.align_pitches_to_written()
    assert done == ["1", "2", "4"]
    assert p.measures[0].events[0].notes[0].pitch == Pitch("A", 2)     # bottom space in bass clef
    assert p.measures[2].events[0].notes[0].pitch == Pitch("F", 4)     # mixed measure: left alone
    ed = Editor(sc)
    ed.select(p.measures[0].events[0].notes[0].id)
    ed.set_clef(Clef("G", 2))
    assert ed.score.parts[0].measures[0].events[0].notes[0].pitch == Pitch("F", 4)


def test_homr_pitches_keep_written_place():
    """HOMR saw a bass clef (end of the previous measure) that PartiScan does not have: the adopted
    notes keep their written place under PartiScan's treble clef."""
    from partiscan.omr.homr_reader import _homr_clefs, to_written_place
    sc = Score(kind="part")
    p = _part()
    p.measures[0].clef = Clef("G", 2)
    sc.parts = [p]
    renumber(sc)
    hm = [Measure(), Measure()]
    hm[0].events = [Event(duration_type="half", notes=[Note(pitch=Pitch("E", 4))]),
                    Event(duration_type="half", notes=[Note(pitch=Pitch("E", 4))])]
    hm[0].events[1].clef = None
    hm[1].clef = Clef("F", 4)                        # seen by HOMR only
    hm[1].events = [Event(duration_type="half", notes=[Note(pitch=Pitch("E", 2))])]
    cl = _homr_clefs(sc, [(0, 0, None), (0, 1, None)], hm)
    assert cl[1] == Clef("F", 4)
    assert to_written_place(hm[1].events, cl[1], Clef("G", 2)) == 1
    assert hm[1].events[0].notes[0].pitch == Pitch("C", 4)     # written place: first ledger line below
    assert to_written_place(hm[0].events, cl[0], Clef("G", 2)) == 0


def test_musicxml_clef_after_notes(tmp_path):
    """Clef after notes (HOMR: small clef at the end of a measure): change in the middle of the measure
    on the next chord, or at the start of the next measure; it is no longer lost."""
    from partiscan.musicxml_import import load_musicxml
    xml = """<?xml version="1.0"?><score-partwise><part-list><score-part id="P1"><part-name>P</part-name>
</score-part></part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions><clef><sign>G</sign>
<line>2</line></clef></attributes><note><pitch><step>E</step><octave>4</octave></pitch><duration>2</duration>
<voice>1</voice><type>half</type></note><attributes><clef><sign>F</sign><line>4</line></clef></attributes><note>
<pitch><step>E</step><octave>2</octave></pitch><duration>2</duration><voice>1</voice><type>half</type></note>
<attributes><clef><sign>G</sign><line>2</line></clef></attributes></measure><measure number="2"><note><pitch>
<step>E</step><octave>4</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type></note></measure>
</part></score-partwise>"""
    f = tmp_path / "t.musicxml"
    f.write_text(xml)
    ms = load_musicxml(str(f)).parts[0].measures
    assert ms[0].events[1].clef == Clef("F", 4)
    assert ms[1].clef == Clef("G", 2)


def test_written_place_drops_homr_mid_clef():
    from partiscan.omr.homr_reader import to_written_place
    evs = [Event(duration_type="half", notes=[Note(pitch=Pitch("E", 4))]),
           Event(duration_type="half", notes=[Note(pitch=Pitch("E", 2))])]
    evs[1].clef = Clef("F", 4)
    assert to_written_place(evs, Clef("G", 2), Clef("G", 2), drop_clefs=True) == 1
    assert evs[1].clef is None and evs[1].notes[0].pitch == Pitch("C", 4)
    assert evs[0].notes[0].pitch == Pitch("E", 4)
