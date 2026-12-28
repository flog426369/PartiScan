"""Two instruments on one staff for a while: stored once, written in each part at export and playback."""
import copy
import re
import xml.etree.ElementTree as ET

import pytest

from partiscan import shared_staves as S
from partiscan.model import BBox, Clef, Direction, Event, Measure, Note, PageImage, Part, Pitch, Score
from partiscan.musicxml_export import export_xml
from partiscan.playback import perform


def note(step="C", octave=3, voice=1, **kw):
    ties = {k: kw.pop(k) for k in ("tie_start", "tie_stop") if k in kw}
    return Event(duration_type="whole", voice=voice, notes=[Note(pitch=Pitch(step, octave), **ties)], **kw)


def rest():
    return Event(kind="rest", duration_type="whole", measure_rest=True)


def score(n_sys=3, per=2):
    """Viola, cello, double bass; systems of `per` measures. The double bass has no staff on system 2."""
    parts = [Part(id=i, name=n, instrument=ins) for i, n, ins in
             (("A", "Alto", "Viola"), ("V", "Violoncelle", "Cello"), ("C", "Contrebasse", "Double Bass"))]
    parts[2].octave, parts[2].transpose_chromatic, parts[2].transpose_diatonic = -1, -12, -7
    for k, p in enumerate(parts):
        for i in range(n_sys * per):
            sy = i // per
            hidden = p.id == "C" and sy == 1
            m = Measure(number=str(i + 1), events=[rest() if hidden else note("CDE"[k], 3)], staff_index=sy * 3 + k,
                        new_system=i % per == 0 and i > 0)
            if not hidden:
                m.bbox = BBox(page=0, x=100 + 200 * (i % per), y=100 + sy * 400 + k * 100, w=200, h=40)
            if i == 0:
                m.clef, m.key, m.time = Clef("C", 3) if k == 0 else Clef("F", 4), 0, (4, 4)
            p.measures.append(m)
    return Score(title="t", parts=parts, kind="score", pages=[PageImage(index=0, source="x")])


def notes_of(xml, pid):
    root = ET.fromstring(re.sub(r"<!DOCTYPE[^>]*>", "", xml))
    part = next(p for p in root.findall("part") if p.get("id") == pid)
    return [[n.findtext("pitch/step") for n in m.findall("note") if n.find("pitch") is not None]
            for m in part.findall("measure")], part


def test_group_is_written_in_both_parts():
    sc = score()
    S.group(sc, 1, [2], 2, 3)
    before = copy.deepcopy(sc)
    xml = export_xml(sc)
    assert notes_of(xml, "V")[0] == [["D"]] * 6
    assert notes_of(xml, "C")[0] == [["E"], ["E"], ["D"], ["D"], ["E"], ["E"]]
    assert sc == before                                   # the project keeps the notes once
    assert not S.expanded(sc).shared_staves


def test_playback_plays_both_with_the_ids_of_the_staff():
    sc = score()
    S.group(sc, 1, [2], 2, 3)
    perf = perform(sc)
    eid = sc.parts[1].measures[2].events[0].id
    heard = {(n.part, n.key) for n in perf.notes if n.eid == eid}
    assert heard == {(1, 50), (2, 38)}                    # the double bass sounds an octave lower


def test_kept_in_the_project_and_ignored_without_group():
    sc = score()
    assert S.expanded(sc) is sc
    S.group(sc, 1, [2], 2, 3, split=True)
    back = Score.from_dict(sc.to_dict())
    assert back.shared_staves == sc.shared_staves and S.spans(back)[0].guests == [2]


def test_group_refused_when_the_guest_has_its_staff():
    sc = score()
    with pytest.raises(ValueError):
        S.group(sc, 1, [2], 0, 1)
    with pytest.raises(ValueError):
        S.group(sc, 2, [1], 2, 3)


def test_group_follows_inserted_and_deleted_measures():
    sc = score()
    S.group(sc, 1, [2], 2, 3)
    for p in sc.parts:
        p.measures.insert(0, Measure(events=[rest()]))
        p.measures.insert(5, Measure(events=[rest()]))    # end of the system
    s = S.spans(sc)[0]
    assert (s.first, s.last) == (3, 5)
    for p in sc.parts:
        del p.measures[3]
        p.measures[3].new_system = True
    s = S.spans(sc)[0]
    assert (s.first, s.last) == (3, 4)


def test_edges_ties_slurs_hairpins_clef_and_key():
    sc = score()
    vc = sc.parts[1].measures
    vc[1].events[0].notes[0].tie_start = vc[2].events[0].notes[0].tie_stop = True
    vc[3].events[0].notes[0].tie_start = vc[4].events[0].notes[0].tie_stop = True
    vc[1].events[0].slur_start = vc[2].events[0].slur_stop = 1
    vc[2].events[0].slur_start = vc[4].events[0].slur_stop = 1
    vc[2].directions = [Direction(kind="wedge", value="crescendo"), Direction(kind="tempo", value="Allegro")]
    vc[4].directions = [Direction(kind="wedge", value="stop")]
    vc[1].clef, vc[1].key = Clef("C", 4), 2
    S.group(sc, 1, [2], 2, 3)
    out = S.expanded(sc).parts[2].measures
    a, b = out[2].events[0], out[3].events[0]
    assert not a.notes[0].tie_stop and not b.notes[0].tie_start
    assert (a.slur_stop, a.slur_start, b.slur_stop) == (0, 1, 1)
    assert [d.value for d in out[2].directions] == ["crescendo"] and out[3].directions[-1].value == "stop"
    assert (out[2].clef.sign, out[2].key) == ("C", 2)
    assert (out[4].clef.sign, out[4].key) == ("F", 0)     # its own clef and key signature come back
    assert vc[2].events[0].notes[0].tie_stop and vc[2].events[0].slur_stop == 1


def test_clef_and_key_in_force_are_not_written_again():
    sc = score()
    S.group(sc, 1, [2], 2, 3)
    out = S.expanded(sc).parts[2].measures
    assert all(m.clef is None and m.key is None for m in out[1:])


def test_two_systems_in_a_row_keep_the_tie_between_them():
    sc = score()
    for m in sc.parts[2].measures[4:]:
        m.bbox, m.events = None, [rest()]
    vc = sc.parts[1].measures
    vc[3].events[0].notes[0].tie_start = vc[4].events[0].notes[0].tie_stop = True
    S.group(sc, 1, [2], 2, 3)
    S.group(sc, 1, [2], 4, 5)
    out = S.expanded(sc).parts[2].measures
    assert out[3].events[0].notes[0].tie_start and out[4].events[0].notes[0].tie_stop


def test_upper_and_lower_voice():
    sc = score()
    vc = sc.parts[1].measures
    vc[2].events = [note("G", 3, 1), note("C", 2, 2)]
    vc[3].events = [Event(duration_type="whole", notes=[Note(pitch=Pitch("C", 2)), Note(pitch=Pitch("A", 3))])]
    S.group(sc, 1, [2], 2, 3, split=True)
    xml = export_xml(sc)
    assert notes_of(xml, "V")[0][2:4] == [["G"], ["A"]]
    assert notes_of(xml, "C")[0][2:4] == [["C"], ["C"]]
    assert len(vc[2].events) == 2 and len(vc[3].events[0].notes) == 2


def test_drop_and_tidy():
    sc = score()
    S.group(sc, 1, [2], 2, 3)
    assert S.span_of(sc, 2, 2, 3).host == 1 and S.span_of(sc, 2, 0, 1) is None
    assert S.drop(sc, ["C"], 2, 3) == 1 and not sc.shared_staves
    S.group(sc, 1, [2], 2, 3)
    sc.parts[2].measures[2].bbox = BBox(page=0, x=0, y=0, w=1, h=1)
    S.tidy(sc)
    assert not sc.shared_staves


def test_kept_for_the_next_reading_of_the_page():
    sc = score()
    page = sc.pages[0]
    s = S.group(sc, 1, [2], 2, 3, split=True)
    S.remember(sc, page, 1, 2, 3)
    assert S.page_groups(page, 1)[0][:3] == ["Violoncelle", ["Contrebasse"], True]
    assert Score.from_dict(sc.to_dict()).pages[0].grouped_systems == page.grouped_systems
    for p in sc.parts:   # read again: other measures, one more system above
        for m in p.measures:
            m.id += "b"
        p.measures[1].new_system = True
    sc.shared_staves = []
    assert S.restore(sc, [0]) == 1 and S.restore(sc, [0]) == 0
    sp = S.spans(sc)[0]
    assert (sp.first, sp.last, sp.host, sp.guests, sp.share.split) == (2, 3, 1, [2], True) and sp.share is not s
    # the reading now finds a staff for the double bass: it wins
    sc.shared_staves = []
    sc.parts[2].measures[2].bbox = BBox(page=0, x=100, y=700, w=200, h=40)
    assert S.restore(sc, [0]) == 0


def test_delete_and_merge_follow_the_groups():
    from partiscan import instrument_merge as M
    from partiscan.editing import Editor
    sc = score()
    S.group(sc, 1, [2], 2, 3)
    ed = Editor(sc)
    ed.delete_part(1)      # the cello goes: its shared staff stays to the double bass
    assert [m.events[0].notes[0].pitch.step for m in sc.parts[1].measures] == ["E", "E", "D", "D", "E", "E"]
    assert not sc.shared_staves
    sc = score()
    twice = Part(id="D", name="Contrebasse", number="2", instrument="Double Bass",
                 measures=[Measure(events=[rest()], new_system=i in (2, 4)) for i in range(6)])
    sc.parts.append(twice)
    S.group(sc, 1, [3], 2, 3)
    ed = Editor(sc)
    assert M.pages_of(ed, twice) == [0]    # grouped: it plays on that page
    with pytest.raises(ValueError):
        M.merge(ed, sc.parts[2], twice)
    S.transfer(sc, twice, sc.parts[2])
    assert S.spans(sc)[0].guests == [2]


def test_same_printed_name():
    assert S.same_name("Vcl. K.B.", "Vc1. K.B.") and S.same_name("Vcl. K.B.", "Vel. K. B.")
    assert not S.same_name("Vcl.", "Vcl. K.B.") and not S.same_name("Viol. 1", "Viol. 2") and not S.same_name("", "")


def test_range_checked_for_each_instrument():
    from partiscan.score_checks import out_of_range
    sc = score()
    sc.parts[1].measures[2].events = [note("C", 7)]
    n = len(out_of_range(sc))
    S.group(sc, 1, [2], 2, 3)
    more = out_of_range(sc)[n:]
    assert [(i.part_index, i.measure_index) for i in more] == [(1, 2)] and "Contrebasse" in more[0].text
