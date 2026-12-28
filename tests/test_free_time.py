"""Free time signature "X": length given by the notes, voices compared, export hidden."""
import os
import re
import sys
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.editing import Editor  # noqa: E402
from partiscan.model import FREE_TIME, Event, Measure, Note, Part, Pitch, Score, renumber  # noqa: E402
from partiscan.musicxml_export import export_xml, to_musicxml  # noqa: E402
from partiscan.timing import bad_timing  # noqa: E402


def _q(n, voice=1):
    return [Event(kind="note", duration_type="quarter", voice=voice, notes=[Note(pitch=Pitch("C", 5, 0))]) for _ in range(n)]


def _rest():
    return [Event(kind="rest", duration_type="whole", measure_rest=True)]


def _score(*parts, free=1, end=3):
    """parts: number of quarter notes of each measure (0: whole-measure rest). X at measure free, 4/4 at end."""
    sc = Score(kind="score" if len(parts) > 1 else "part")
    for k, ns in enumerate(parts):
        ms = [Measure(events=_q(n) if n else _rest()) for n in ns]
        ms[0].time = (4, 4)
        ms[free].time = FREE_TIME
        if end < len(ms):
            ms[end].time = (4, 4)
        sc.parts.append(Part(id=f"P{k}", name=f"P{k}", measures=ms))
    renumber(sc)
    return sc


def _bad(sc):
    return [(i.part_index, i.measure_index) for i in bad_timing(sc)]


def test_free_measures_have_no_expected_length():
    sc = _score([4, 7, 5, 4, 5])
    assert _bad(sc) == [(0, 4)]   # up to the next time signature
    sc.parts[0].measures[1].events += _q(3, voice=2)
    assert (0, 1) in _bad(sc)     # voices of different lengths: a real error
    sc = _score([7, 4], free=0)
    sc.parts[0].measures[0].events += _q(3, voice=2)
    assert _bad(sc) == [(0, 0)]   # (not taken for a pickup)


def test_longest_part_gives_the_length():
    sc = _score([4, 7, 5, 4], [4, 0, 4, 4])
    assert sc.expected_quarters(sc.parts[1], 1) == 7
    assert _bad(sc) == [(1, 2)]
    # only rests: the time signature before
    sc = _score([4, 0, 5, 4], [4, 0, 5, 4])
    assert sc.expected_quarters(sc.parts[1], 1) == 4


def test_set_undo_save():
    sc = _score([4, 7, 5, 4], free=0, end=9)
    sc.parts[0].measures[0].time = (4, 4)
    ed = Editor(sc)
    ed.selection = sc.parts[0].measures[1].events[0].id
    assert _bad(sc)
    ed.set_time(*FREE_TIME)
    assert ed.score.parts[0].measures[1].time == FREE_TIME and not _bad(ed.score)
    again = Score.from_dict(ed.score.to_dict())
    assert again.parts[0].measures[1].time == FREE_TIME
    ed.undo()
    assert _bad(ed.score)


def test_reading_does_not_remove_it():
    from partiscan.omr.engine import validate_time_changes
    sc = _score([4, 4, 4, 4, 4, 4, 4, 4])
    assert validate_time_changes(sc) == [] and sc.parts[0].measures[1].time == FREE_TIME


def _times(xml):
    out = []
    for m in re.findall(r"<measure .*?</measure>", xml, re.S):
        t = re.search(r"<time( print-object=\"no\")?>.*?<beats>(\d+)</beats><beat-type>(\d+)", m, re.S)
        out.append((bool(t.group(1)), f"{t.group(2)}/{t.group(3)}") if t else None)
    return out


def test_export_hidden_time_signatures():
    sc = _score([4, 7, 7, 4, 4], [4, 0, 0, 4, 4])
    xml = export_xml(sc)
    parts = re.findall(r"<part id.*?</part>", xml, re.S)
    want = [(False, "4/4"), (True, "7/4"), None, (False, "4/4"), None]
    assert [_times(p) for p in parts] == [want, want]
    assert "senza-misura" not in xml
    # a part alone keeps the lengths of the full score
    import copy
    from partiscan.musicxml_export import prepare_export
    pre = prepare_export(sc)
    sub = copy.copy(pre)
    sub.parts = pre.parts[1:]
    assert _times(export_xml(sc, prepared=sub)) == want
    # length that is not a number of quarter notes
    from partiscan.musicxml_export import _hidden_time
    assert _hidden_time(Fraction(7, 2)) == (7, 8) and _hidden_time(Fraction(9, 4)) == (9, 16)


def test_import():
    from partiscan.musicxml_import import load_musicxml
    xml = to_musicxml(_score([4, 7, 5, 4]))
    shown = '<time symbol="common"><beats>7</beats><beat-type>4</beat-type></time>'
    assert xml.count(shown) == 1
    xml = xml.replace(shown, "<time><senza-misura>X</senza-misura></time>")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "x.musicxml")
        with open(path, "w", encoding="utf-8") as f:
            f.write(xml)
        assert load_musicxml(path).parts[0].measures[1].time == FREE_TIME


def test_x_is_drawn():
    import pytest
    pytest.importorskip("verovio")
    from partiscan.verovio_worker import FREE_TIME_PATH, render_svg
    svg = render_svg('{"font": "Bravura", "breaks": "none"}', to_musicxml(_score([4, 7, 5, 4])))
    assert svg.count(FREE_TIME_PATH) == 1 and "#E08A" in svg
    # whole-measure rests under it (Verovio 6.3 crashed on <senza-misura>), only rests, X at the first measure
    for sc in (_score([4, 7, 5, 4], [4, 0, 5, 4]), _score([4, 0, 0, 4], [4, 0, 0, 4]),
               _score([7, 0, 4], [0, 4, 4], free=0, end=2)):
        assert FREE_TIME_PATH in render_svg('{"font": "Bravura", "breaks": "none"}', to_musicxml(sc))


def test_playback_real_length():
    from partiscan.playback import perform
    sc = _score([4, 7, 5, 4], [4, 0, 5, 4])
    perf = perform(sc, tempo=60)
    last = sc.parts[1].measures[2].events[0]
    assert abs(perf.event_t[last.id] - perf.event_t[sc.parts[0].measures[1].events[0].id] - 7) < 0.3
