import os
import sys
import tempfile
from fractions import Fraction

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.editing import Editor, _interval_fifths  # noqa: E402
from partiscan.midi_export import export_midi  # noqa: E402
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score, respell_measure  # noqa: E402
from partiscan.musicxml_export import save_musicxml, to_musicxml  # noqa: E402
from partiscan.musicxml_import import load_musicxml, parse_musicxml  # noqa: E402
from partiscan.timing import bad_timing  # noqa: E402


def simple_score():
    s = Score(title="Test", composer="Moi")
    p = Part(id="P1", name="Flûte")
    m1 = Measure(number="1", clef=Clef(), key=-1, time=(4, 4))
    m1.events = [Event(kind="note", duration_type="quarter", notes=[Note(pitch=Pitch("B", 4))]),
                 Event(kind="note", duration_type="quarter", notes=[Note(pitch=Pitch("C", 5))]),
                 Event(kind="rest", duration_type="half")]
    m2 = Measure(number="2")
    m2.events = [Event(kind="note", duration_type="half", dots=1, notes=[Note(pitch=Pitch("F", 4))])]
    p.measures = [m1, m2]
    s.parts = [p]
    for i in range(2):
        respell_measure(s, p, i)
    return s


def test_key_applies_flat():
    s = simple_score()
    assert s.parts[0].measures[0].events[0].notes[0].pitch.alter == -1  # B flat from the key signature


def test_bad_timing():
    s = simple_score()
    issues = bad_timing(s)
    assert len(issues) == 1 and issues[0].measure_index == 1
    assert issues[0].found == Fraction(3)


def test_musicxml_roundtrip():
    s = simple_score()
    xml = to_musicxml(s)
    s2 = parse_musicxml(xml)
    assert s2.title == "Test" and s2.composer == "Moi"
    ev = s2.parts[0].measures[1].events[0]
    assert ev.duration_type == "half" and ev.dots == 1
    assert s2.parts[0].measures[0].events[0].notes[0].pitch.alter == -1


def test_mxl_and_midi_files():
    s = simple_score()
    d = tempfile.mkdtemp()
    save_musicxml(s, os.path.join(d, "a.mxl"))
    s2 = load_musicxml(os.path.join(d, "a.mxl"))
    assert len(s2.parts[0].measures) == 2
    export_midi(s, os.path.join(d, "a.mid"))
    data = open(os.path.join(d, "a.mid"), "rb").read()
    assert data[:4] == b"MThd" and data.count(b"MTrk") == 2


def test_editor_duration_undo():
    s = simple_score()
    ed = Editor(s)
    nid = s.parts[0].measures[1].events[0].notes[0].id
    ed.select(nid)
    ed.toggle_dot()  # removes the dot
    ed.set_duration("whole")
    assert not bad_timing(s)
    ed.undo()
    ed.undo()
    assert s.parts[0].measures[1].events[0].dots == 1
    ed.redo()
    assert s.parts[0].measures[1].events[0].dots == 0


def test_editor_pitch_and_accidental():
    s = simple_score()
    ed = Editor(s)
    n = s.parts[0].measures[0].events[1].notes[0]  # do5
    ed.select(n.id)
    ed.move_pitch(-1)  # B4 → flat from the key signature
    n = s.find(n.id)[3]
    assert n.pitch.step == "B" and n.pitch.alter == -1
    ed.set_accidental("natural")
    assert s.find(n.id)[3].pitch.alter == 0


def test_editor_split_and_merge():
    s = simple_score()
    ed = Editor(s)
    first = s.parts[0].measures[0].events[0]
    ed.select(first.notes[0].id)
    ed.split_measure_after()
    assert len(s.parts[0].measures) == 3
    assert len(s.parts[0].measures[1].events) == 2
    ed.merge_with_next()
    assert len(s.parts[0].measures) == 2


def test_editor_insert_and_chord():
    s = simple_score()
    ed = Editor(s)
    ed.select(s.parts[0].measures[0].events[0].notes[0].id)
    ed.insert_note_after("D")
    loc = ed.current()
    assert loc[3].pitch.step == "D" and len(s.parts[0].measures[0].events) == 4
    ed.add_to_chord("F")
    assert len(ed.current()[2].notes) == 2


def test_transpose():
    assert _interval_fifths(1, 2) == 2  # seconde majeure
    s = simple_score()
    ed = Editor(s)
    ed.transpose(1, 2)  # ascending major second: F major → G major
    assert s.parts[0].measures[0].key == 1
    p = s.parts[0].measures[0].events[0].notes[0].pitch
    assert (p.step, p.alter, p.octave) == ("C", 0, 5)
    p = s.parts[0].measures[1].events[0].notes[0].pitch
    assert (p.step, p.alter) == ("G", 0)


def test_score_serialisation():
    s = simple_score()
    s2 = Score.from_dict(s.to_dict())
    assert to_musicxml(s2) == to_musicxml(s)


def test_multirest_edit_and_export():
    s = simple_score()
    ed = Editor(s)
    ed.select(s.parts[0].measures[1].events[0].notes[0].id)
    ed.set_multirest(4)
    p = s.parts[0]
    assert len(p.measures) == 5 and p.measures[1].multi_rest == 4
    assert all(e.measure_rest for m in p.measures[1:] for e in m.events)
    assert not bad_timing(s)
    xml = to_musicxml(s)
    assert "<multiple-rest>4</multiple-rest>" in xml
    s2 = parse_musicxml(xml)
    assert s2.parts[0].measures[1].multi_rest == 4 and len(s2.parts[0].measures) == 5
    ed.set_multirest(2)  # raccourcir
    assert len(p.measures) == 3
    ed.set_multirest(1)  # expand: the measures remain
    assert len(p.measures) == 3 and p.measures[1].multi_rest == 0
    assert "<multiple-rest>" not in to_musicxml(s)


def test_tie_keeps_accidental_across_barline():
    s = simple_score()
    p = s.parts[0]
    n1 = Note(pitch=Pitch("F", 4), accidental="sharp", tie_start=True)
    p.measures[0].events[2] = Event(kind="note", duration_type="half", notes=[n1])
    n2 = Note(pitch=Pitch("F", 4), tie_stop=True)
    p.measures[1].events = [Event(kind="note", duration_type="half", notes=[n2]),
                            Event(kind="note", duration_type="half", notes=[Note(pitch=Pitch("F", 4))])]
    for i in range(2):
        respell_measure(s, p, i)
    assert n2.pitch.alter == 1  # extended by the tie
    assert p.measures[1].events[1].notes[0].pitch.alter == 0  # the next note follows the key signature


def test_slur_editing_and_export():
    s = simple_score()
    ed = Editor(s)
    p = s.parts[0]
    a = p.measures[0].events[0]
    b = p.measures[1].events[0]
    ed.select(a.notes[0].id)
    ed.extend_to(b.notes[0].id)
    assert "ajoutée" in ed.slur_action()
    assert a.slur_start == 1 and b.slur_stop == 1
    xml = to_musicxml(s)
    assert xml.count('<slur type="start"') == 1 and xml.count('<slur type="stop"') == 1
    s2 = parse_musicxml(xml)
    assert s2.parts[0].measures[0].events[0].slur_start == 1
    # turn a tie into a slur
    a.slur_start = b.slur_stop = 0
    c = p.measures[0].events[1]
    a.notes[0].tie_start = True
    ed.select(a.notes[0].id)
    assert "transformée" in ed.slur_action()
    assert not a.notes[0].tie_start and a.slur_start == 1 and c.slur_stop == 1
    # supprimer
    ed.select(a.notes[0].id)
    ed.slur_action()
    assert a.slur_start == 0 and c.slur_stop == 0
    # a single note: slur up to the next note
    ed.select(a.notes[0].id)
    assert "suivante" in ed.slur_action()
    assert a.slur_start == 1 and c.slur_stop == 1


def test_grace_lyrics_notehead_gliss_roundtrip():
    s = simple_score()
    ed = Editor(s)
    p = s.parts[0]
    a, c = p.measures[0].events[0], p.measures[0].events[1]
    from partiscan.timing import measure_quarters
    q0 = measure_quarters(p.measures[0])
    ed.select(a.notes[0].id)
    ed.insert_note_after("D", dtype="eighth", grace="slash")
    g = p.measures[0].events[1]
    assert g.grace and g.grace_slash and measure_quarters(p.measures[0]) == q0
    ed.select(a.notes[0].id)
    assert ed.set_notehead("x") and ed.toggle_gliss()
    assert ed.set_lyric(a.notes[0].id, 1, "Glo", "begin")
    assert ed.next_note(a.notes[0].id) == c.notes[0].id  # the grace note is skipped
    ed.set_lyric(c.notes[0].id, 1, "ria", "end", extend=True)
    s2 = parse_musicxml(to_musicxml(s))
    e2 = s2.parts[0].measures[0].events
    assert e2[0].notehead == "x" and e2[0].gliss_start == 1 and e2[0].lyrics[0].text == "Glo"
    assert e2[1].grace and e2[1].grace_slash
    assert e2[2].gliss_stop == 1 and e2[2].lyrics[0].syllabic == "end" and e2[2].lyrics[0].extend


def test_chromatic_and_measure_range():
    s = simple_score()
    ed = Editor(s)
    p = s.parts[0]
    n = p.measures[0].events[0].notes[0]
    before = n.pitch.midi()
    ed.select(n.id)
    assert ed.move_chromatic(1) and n.pitch.midi() == before + 1
    assert ed.move_chromatic(-1) and n.pitch.midi() == before
    ed.select(n.id)
    ed.extend_to(p.measures[1].events[0].notes[0].id)  # same voice: notes
    assert not ed.selected_measures()
    ed.select_measures([(0, 0)])
    assert ed.measure_range_to(0, 1) and ed.selected_measures() == [(0, 0), (0, 1)]


def test_unbalanced_slurs_export_valid():
    s = simple_score()
    s.parts[0].measures[0].events[0].slur_start = 1  # no end
    s.parts[0].measures[1].events[0].slur_stop = 2   # extra ends
    xml = to_musicxml(s)
    assert xml.count('<slur type="start"') == xml.count('<slur type="stop"')


def test_dictionaries_and_labels():
    from partiscan import dictionaries as dic
    assert dic.match_instrument("Cl. en Si♭ 1")[0]["name"] == "Clarinet"
    assert dic.match_instrument("Cr. en Fa 1.2")[2] == [1, 2]
    assert dic.match_instrument("Sax. bar.")[0]["name"] == "Baritone Saxophone"
    assert dic.match_term("pizz.", "techniques")["term"] == "pizz."
    assert dic.match_term("tu<", "texts")["term"] == "Tutti"   # badly encoded beam
    assert dic.dynamic_text("mf") == "mf" and dic.dynamic_text("mz") is None
    assert dic.key_shift(-2) == 2 and dic.key_shift(-9) == 3 and dic.key_shift(-7) == 1


def test_staff_targets_condensed_and_split():
    from partiscan.layout import PartSpec, staff_targets
    specs = [PartSpec("Basson", "1.2", "Bassoon"), PartSpec("Cor", "1", "Horn", "F"), PartSpec("Cor", "2", "Horn", "F")]
    assert staff_targets("Bsn. 2", specs) == [(0, "voice", 1)]
    assert staff_targets("Cr. en Fa 1.2", specs) == [(1, "select", 1), (2, "select", 2)]
    assert staff_targets("Cr. en Fa 2", specs) == [(2, "direct", 0)]


def test_directions_roundtrip_and_editing():
    s = simple_score()
    ed = Editor(s)
    a = s.parts[0].measures[0].events[0]
    b = s.parts[0].measures[1].events[0]
    ed.select(a.notes[0].id)
    ed.set_dynamic("pp")
    ed.wedge_action("crescendo")
    ed.select(b.notes[0].id)
    ed.wedge_action("crescendo")
    ed.add_text("tempo", "Allegro", "relative", 132)
    ed.toggle_articulation("fermata")
    xml = to_musicxml(s)
    assert "<pp/>" in xml and 'wedge type="crescendo"' in xml and 'wedge type="stop"' in xml
    assert 'sound tempo="132"' in xml and "<fermata/>" in xml
    s2 = parse_musicxml(xml)
    kinds = sorted((d.kind, d.value) for m in s2.parts[0].measures for d in m.directions)
    assert ("dynamic", "pp") in kinds and ("tempo", "Allegro") in kinds and ("wedge", "stop") in kinds
    ed.select(a.notes[0].id)
    ed.set_dynamic(None)
    assert not any(d.kind == "wedge" for m in s.parts[0].measures for d in m.directions)


def test_concert_keys_from_transposition():
    from partiscan.layout import fix_concert_keys
    s = simple_score()
    import copy
    p2 = copy.deepcopy(s.parts[0])
    p2.id = "P2"
    p3 = copy.deepcopy(s.parts[0])
    p3.id = "P3"
    s.parts += [p2, p3]
    s.parts[0].measures[0].key = -2           # flute (concert pitch): B♭ major
    s.parts[1].transpose_chromatic = -2       # B♭ clarinet: read -2 by mistake
    s.parts[1].measures[0].key = -2
    s.parts[2].transpose_chromatic = -2
    s.parts[2].measures[0].key = 0
    s.parts[0].measures[0].key = -2
    p_extra = copy.deepcopy(s.parts[0])
    p_extra.id = "P4"
    s.parts.append(p_extra)
    fix_concert_keys(s)
    assert s.parts[1].measures[0].key == 0 and s.parts[0].measures[0].key == -2


def test_learning_store_roundtrip(tmp_path, monkeypatch):
    import numpy as np
    from partiscan import learning as L, params as P
    monkeypatch.setenv("PARTISCAN_LEARNING_DIR", str(tmp_path / "store"))
    L._cache.clear()
    key = "part|old|average"
    pd = L.get_profile(key)
    mask = np.ones((10, 6), np.uint8)
    feat = np.arange(553, dtype=np.float32) / 100
    assert pd.examples["symbols"].add(feat, "sharp", mask, "correction", (20.0, 4.0, 2.0))
    assert not pd.examples["symbols"].add(feat, "sharp", mask, "correction")   # doublon
    pd.params = {"head_open": 0.54}
    L.save_profile(pd)
    out = tmp_path / "a.pslearn"
    assert L.export_learning(str(out)) == 1
    monkeypatch.setenv("PARTISCAN_LEARNING_DIR", str(tmp_path / "other"))
    L._cache.clear()
    rep = L.import_learning(str(out))
    assert "1 exemple" in rep[0]
    assert L.get_profile(key).params == {"head_open": 0.54}
    with L.use_profile(key):
        assert P.P("head_open") == 0.54
        from partiscan.omr.classifier import active_classifier, default_classifier
        base = default_classifier()
        if base is not None:
            assert len(active_classifier().y) == len(base.y) + 1
    assert P.P("head_open") == P.PARAMS["head_open"].default
    L._cache.clear()


def test_corrections_recorded():
    from partiscan.model import BBox
    s = simple_score()
    ed = Editor(s)
    n = s.parts[0].measures[0].events[0].notes[0]
    n.bbox = BBox(0, 10, 10, 5, 5)
    ed.select(n.id)
    ed.set_accidental("sharp")
    assert s.corrections[-1]["kind"] == "accidental" and s.corrections[-1]["label"] == "sharp"
    ed.undo()
    assert not s.corrections   # an undone correction is not learned


def test_restore_guided_fills_gaps_only():
    import numpy as np
    import pytest
    from partiscan.omr import restore as R
    if not R.available():
        pytest.skip("modèle de restauration ou ONNX Runtime absent")
    # broken stem and faint barline on a white background, staff space 18 px
    gray = np.full((256, 256), 245, np.uint8)
    gray[60:200, 100:102] = 40
    gray[118:132, 100:102] = 245          # gap in the stem
    gray[40:220, 180:183] = 150           # faint barline
    binary = (gray < 128).astype(np.uint8)
    out = R.guided_binary(gray, binary, 18.0, None)
    assert out.shape == binary.shape and out.dtype == np.uint8
    # nothing is added far from the existing ink
    far = np.ones_like(binary)
    far[50:210, 90:112] = 0
    far[30:230, 170:193] = 0
    assert int((out & far).sum()) == 0


def test_restore_mode_and_digital():
    from partiscan.omr import restore as R
    old = R.mode()
    try:
        R.set_mode("never")
        assert not R.wanted("poor")
        R.set_mode("auto")
        assert not R.wanted("digital")
        assert not R.wanted("good")
        R.set_mode("inconnu")
        assert R.mode() == "auto"
    finally:
        R.set_mode(old)


def test_regroup_systems_and_part_layout():
    from partiscan.layout import guess_layout
    from partiscan.omr.engine import regroup_systems
    # part: a repeat bracket joined two staves → grouped one by one
    assert regroup_systems([[0], [1], [2, 3], [4]], 1) == [[0], [1], [2], [3], [4]]
    # piano: two staves per system
    assert regroup_systems([[0, 1], [2], [3], [4, 5]], 2) == [[0, 1], [2, 3], [4, 5]]
    lay = guess_layout([1, 1, 1, 2, 1, 1], ["", ""])
    assert lay.kind == "part" and lay.staves == 1
    lay = guess_layout([2, 2, 2], ["", ""])
    assert lay.kind == "part" and lay.staves == 2


def test_trill_tremolo_musicxml_roundtrip(tmp_path):
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    from partiscan.musicxml_export import save_musicxml
    from partiscan.musicxml_import import load_musicxml
    s = Score(title="t")
    p = Part(id="P1", name="Flûte")
    m = Measure(number="1", clef=Clef(), key=0, time=(4, 4))
    m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch("C", 0, 5))], trill=True),
                Event(duration_type="quarter", notes=[Note(pitch=Pitch("D", 0, 5))], short_trill=True),
                Event(duration_type="half", notes=[Note(pitch=Pitch("E", 0, 5))], tremolo=3)]
    p.measures = [m]
    s.parts = [p]
    f = tmp_path / "o.musicxml"
    save_musicxml(s, str(f))
    txt = f.read_text(encoding="utf-8")
    assert "<trill-mark/>" in txt and "<inverted-mordent/>" in txt and '<tremolo type="single">3</tremolo>' in txt
    ev = load_musicxml(str(f)).parts[0].measures[0].events
    assert ev[0].trill and ev[1].short_trill and ev[2].tremolo == 3


def test_prepare_capture_upscales_small_staves():
    import numpy as np
    from partiscan.omr.image import prepare_capture
    g = np.full((120, 600), 255, np.uint8)
    for k in range(5):                      # staff with an 8 px staff space (screenshot)
        g[30 + 8 * k, 20:580] = 0
    out = prepare_capture(g)
    assert out.shape[1] > 2 * g.shape[1]    # enlarged towards the working scale
    assert out[0, 0] == 255                 # marge blanche


def test_barline_insert_remove_all_parts():
    from partiscan.editing import Editor
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    s = Score(kind="score")
    for k in range(2):
        p = Part(id=f"P{k + 1}", name=f"I{k}")
        m = Measure(number="1", clef=Clef(), key=0, time=(4, 4))
        if k == 0:
            m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch(st, 0, 5))]) for st in "CDEF"]
        else:
            m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
        p.measures = [m, Measure(number="2", events=[Event(kind="rest", duration_type="whole", measure_rest=True)])]
        s.parts.append(p)
    ed = Editor(s)
    after = s.parts[0].measures[0].events[1].notes[0].id
    assert ed.insert_barline(0, 0, after)
    assert [len(p.measures) for p in s.parts] == [3, 3]
    assert len(s.parts[0].measures[0].events) == 2 and len(s.parts[0].measures[1].events) == 2
    assert s.parts[1].measures[1].events[0].measure_rest      # whole-measure rest in both halves
    assert ed.selected_barline() == (0, 0)
    assert ed.remove_barline(0, 0)
    assert [len(p.measures) for p in s.parts] == [2, 2]
    assert len(s.parts[0].measures[0].events) == 4
    assert len(s.parts[1].measures[0].events) == 1


def test_multi_selection_tuplet_and_insert():
    from partiscan.editing import Editor
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    s = Score()
    p = Part(id="P1", name="Fl")
    m = Measure(number="1", clef=Clef(), key=0, time=(4, 4))
    m.events = [Event(duration_type="eighth", notes=[Note(pitch=Pitch(st, 0, 5))]) for st in "CDEFGABC"]
    m2 = Measure(number="2", key=2, events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    p.measures = [m, m2]
    s.parts = [p]
    ed = Editor(s)
    ids = [e.element_ids()[0] for e in m.events]
    ed.select(ids[0])
    ed.extend(1)
    ed.extend(1)
    assert len(ed.selected_ids()) == 3
    assert ed.apply(ed.set_duration, "16th")
    assert [e.duration_type for e in m.events[:4]] == ["16th", "16th", "16th", "eighth"]
    ed.undo()
    assert [e.duration_type for e in s.parts[0].measures[0].events[:3]] == ["eighth"] * 3
    m = s.parts[0].measures[0]
    ed.select(ids[0])
    ed.extend_to(ids[2])
    assert ed.set_tuplet_ratio(3, 2) and ed.selected_tuplet()
    assert ed.set_tuplet_ratio(None) and all(e.tuplet is None for e in m.events)
    ed.toggle_in_selection(ids[5])
    assert ids[5] in ed.selected_ids()
    # key signature of measure 2: removable change
    assert ed.select_attribute("key", 0, 1) and ed.selected_attribute() == ("key", 0, 1)
    assert ed.remove_attribute_change() and s.parts[0].measures[1].key is None
    # insertion at the start of an empty measure (whole-measure rest replaced)
    m2 = s.parts[0].measures[1]
    ed.select(m2.id)
    assert ed.insert_note_after("D", dtype="half")
    assert m2.events[0].duration_type == "half" and not any(e.measure_rest for e in m2.events)
    assert ed.remove_event() and not m2.events


def test_keymap_presets():
    from partiscan.keymap import PRESETS, Keymap
    for name in PRESETS:
        assert not Keymap(preset=name).conflicts(), name
    k = Keymap(preset="Dorico")
    assert k.action_for("N", "KeyN", False, True, False) == "insert_mode"
    assert k.action_for(",", "Comma", False, False, False) == "rest"
    assert k.action_for("[", "BracketLeft", False, False, False) == "accent"
    # durations as in Dorico (6 quarter, 5 eighth), top row and keypad; intervals on Alt+digit
    assert k.action_for("6", "Digit6", False, False, False) == "dur_quarter"
    assert k.action_for("-", "Digit6", False, False, False) == "dur_quarter"       # AZERTY
    assert k.action_for("5", "Numpad5", False, False, False) == "dur_eighth"
    assert k.action_for("7", "Digit7", False, False, False) == "dur_half"
    assert k.action_for("3", "Digit3", False, False, True) == "int_up3"
    assert k.action_for("3", "Digit3", False, True, True) == "int_dn3"
    assert k.action_for("=", "Equal", False, False, False) == "sharp"
    assert k.action_for("0", "Digit0", False, False, False) == "natural"
    assert k.action_for("/", "Slash", False, False, False) == "grace"
    # macOS: Option changes the character, the physical key is taken
    assert k.action_for("≠", "Equal", False, False, True) == "dsharp"
    assert k.action_for("¶", "Digit7", False, False, True) == "int_up7"
    assert k.action_for("Dead", "KeyN", False, False, True) == "move_prev"
    assert k.action_for("≥", "Period", False, False, True) == "ddot"
    k = Keymap(preset="Sibelius")
    assert k.action_for("4", "Numpad4", False, False, False) == "dur_quarter"
    assert k.action_for("Enter", "NumpadEnter", False, False, False) == "tie"
    k = Keymap(preset="MuseScore")
    assert k.action_for("+", "Equal", False, True, False) == "tie"
    assert Keymap.from_json(k.to_json()).mapping == k.mapping


def test_musescore_clipboard_format():
    import xml.dom.minidom as md
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    from partiscan.musescore_clip import staff_list
    s = Score()
    p = Part(id="P1", name="Cl", transpose_chromatic=-2, transpose_diatonic=-1)
    m = Measure(number="1", clef=Clef(), key=0, time=(2, 4))
    n1 = Note(pitch=Pitch("G", 4), tie_start=True)
    m.events = [Event(duration_type="eighth", notes=[Note(pitch=Pitch("C", 5))], tuplet=(3, 2)) for _ in range(3)]
    m.events.append(Event(duration_type="quarter", notes=[n1], staccato=True, tremolo=2))
    m2 = Measure(number="2", events=[Event(duration_type="half", notes=[Note(pitch=Pitch("G", 4), tie_stop=True)])])
    p.measures = [m, m2]
    s.parts = [p]
    x = staff_list(s, "4.60")
    doc = md.parseString(x.encode())
    root = doc.documentElement
    assert root.tagName == "StaffList" and root.getAttribute("version") == "4.60" and root.getAttribute("len") == "1/1"
    assert x.count("<Tuplet>") == 1 and x.count("<endTuplet/>") == 1
    assert "<pitch>65</pitch><tpc>13</tpc><tpc2>15</tpc2>" in x       # written G → concert F (B♭ clarinet)
    assert '<Spanner type="Tie"><Tie></Tie><next><location><fractions>1/4</fractions>' in x
    assert "<TremoloSingleChord><subtype>r16</subtype>" in x and "articStaccatoAbove" in x


def _simulate_paste(xml):
    """MuseScore-style reading (read460::pasteStaff): current position shared between the
    staves, relative <location>. Returns {(staff, voice): [(start, end)]}."""
    import xml.etree.ElementTree as ET
    from fractions import Fraction as F
    TQ = {"whole": F(1), "half": F(1, 2), "quarter": F(1, 4), "eighth": F(1, 8), "16th": F(1, 16),
          "32nd": F(1, 32)}
    root = ET.fromstring(xml)
    tick, out = F(0), {}
    for st in root.findall("Staff"):
        track = 0
        assert st.find("voiceOffset") is not None
        tup = None
        for el in st:
            if el.tag == "location":
                v = el.find("voices")
                fr = el.find("fractions")
                track += int(v.text) if v is not None else 0
                tick += F(fr.text) if fr is not None else 0
            elif el.tag == "Tuplet":
                tup = F(int(el.find("normalNotes").text), int(el.find("actualNotes").text))
            elif el.tag == "endTuplet":
                tup = None
            elif el.tag in ("Chord", "Rest"):
                dt = el.find("durationType").text
                d = F(el.find("duration").text) if dt == "measure" else TQ[dt]
                dots = el.find("dots")
                if dots is not None:
                    d = d * (2 - F(1, 2 ** int(dots.text)))
                if tup is not None and dt != "measure":
                    d *= tup
                out.setdefault((st.get("id"), track), []).append((tick, tick + d))
                tick += d
    return out, F(root.get("len"))


def test_musescore_clipboard_multi_staff():
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    from partiscan.musescore_clip import staff_list
    s = Score()
    for k in range(3):
        p = Part(id=f"P{k}", name=f"I{k}")
        ms = []
        for j in range(3):
            m = Measure(number=str(j + 1), clef=Clef(), key=0, time=(3, 4) if j == 0 else None)
            m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch("C", 5))]) for _ in range(3)]
            if k == 1 and j == 1:  # two voices, and an overfull measure
                m.events += [Event(duration_type="half", voice=2, notes=[Note(pitch=Pitch("E", 4))]),
                             Event(duration_type="quarter", voice=2)]
                m.events.append(Event(duration_type="half", notes=[Note(pitch=Pitch("D", 5))]))
            if k == 2 and j == 2:
                m.events = [Event(duration_type="half", voice=2, notes=[Note(pitch=Pitch("G", 4))])]
            ms.append(m)
        p.measures = ms
        s.parts.append(p)
    x = staff_list(s)
    spans, total = _simulate_paste(x)
    for key, lst in spans.items():
        lst.sort()
        assert lst[0][0] >= 0 and lst[-1][1] <= total, key
        assert all(a[1] <= b[0] for a, b in zip(lst, lst[1:])), key  # no overlapping note
    assert spans[("1", 0)][0][0] == 0 and spans[("2", 0)][0][0] == 0
    assert ("1", 1) in spans and ("2", 1) in spans


def test_new_articulations_roundtrip():
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    from partiscan.musicxml_export import to_musicxml
    from partiscan.musicxml_import import parse_musicxml
    from partiscan.musescore_clip import staff_list
    s = Score()
    p = Part(id="P1", name="Fl")
    m = Measure(number="1", clef=Clef(), key=0, time=(1, 4))
    m.events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch("A", 4))], tenuto=True, marcato=True,
                      staccatissimo=True)]
    p.measures = [m]
    s.parts = [p]
    e = parse_musicxml(to_musicxml(s)).parts[0].measures[0].events[0]
    assert e.tenuto and e.marcato and e.staccatissimo and not e.accent
    x = staff_list(s)
    assert "articTenutoAbove" in x and "articMarcatoAbove" in x and "articStaccatissimoAbove" in x


def test_spanner_selection_and_removal():
    from partiscan.editing import Editor
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    s = Score()
    p = Part(id="P1", name="Fl")
    a, b = Note(pitch=Pitch("C", 5), tie_start=True), Note(pitch=Pitch("C", 5), tie_stop=True)
    e1 = Event(duration_type="half", notes=[a], slur_start=1)
    e2 = Event(duration_type="half", notes=[b])
    e3 = Event(duration_type="whole", notes=[Note(pitch=Pitch("D", 5))], slur_stop=1)
    p.measures = [Measure(number="1", clef=Clef(), key=0, time=(4, 4), events=[e1, e2]),
                  Measure(number="2", events=[e3])]
    s.parts = [p]
    ed = Editor(s)
    assert ed.select_spanner("slur", a.id, e3.notes[0].id) and ed.selection_valid()
    assert ed.remove_spanner() and e1.slur_start == 0 and e3.slur_stop == 0
    assert ed.select_spanner("tie", a.id, b.id) and ed.remove_spanner()
    assert not a.tie_start and not b.tie_stop
    ed.undo()
    assert s.parts[0].measures[0].events[0].notes[0].tie_start
    assert ed.select_part(0) and ed.selected_part() == 0
    assert ed.set_part(0, "Clarinette", -2, -1) and s.parts[0].transpose_chromatic == -2


def test_interval_below_and_keymap_keys():
    from partiscan.editing import Editor
    from partiscan.keymap import Keymap
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    s = Score()
    p = Part(id="P1", name="Fl")
    e = Event(duration_type="whole", notes=[Note(pitch=Pitch("E", 5)), Note(pitch=Pitch("G", 5))])
    p.measures = [Measure(number="1", clef=Clef(), key=0, time=(4, 4), events=[e])]
    s.parts = [p]
    ed = Editor(s)
    ed.select(e.id)
    assert ed.add_interval(-2)  # third below the lowest note
    assert sorted(n.pitch.step + str(n.pitch.octave) for n in e.notes) == ["C5", "E5", "G5"]
    k = Keymap()
    assert k.action_for("é", "Digit2", False, False, False) == "int_up2"       # AZERTY, top row
    assert k.action_for('"', "Digit3", False, True, False) == "int_dn3"      # Shift+3: third below
    assert k.action_for("", "Digit3", True, False, False) == "tup3"          # Ctrl+3: triplet
    assert k.action_for("5", "Numpad5", False, False, False) == "dur_quarter"  # numeric keypad
    assert Keymap.from_json('{"preset": "Dorico", "mapping": {"dur_quarter": "5"}}').shortcut("dur_quarter") == "6"


def test_endings_roundtrip_and_start():
    from partiscan.editing import Editor
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    from partiscan.musicxml_export import to_musicxml
    from partiscan.musicxml_import import parse_musicxml
    from partiscan.timing import bad_timing
    s = Score()
    p = Part(id="P1", name="Fl")
    p.measures = [Measure(number=str(i + 1), events=[Event(duration_type="whole",
                                                           notes=[Note(pitch=Pitch("C", 5))])]) for i in range(4)]
    p.measures[0].clef, p.measures[0].key, p.measures[0].time = Clef(), 0, (4, 4)
    p.measures[1].ending, p.measures[1].repeat_end, p.measures[1].ending_end = "1", True, "stop"
    p.measures[2].ending, p.measures[3].ending_end = "2", "discontinue"
    s.parts = [p]
    x = to_musicxml(s)
    assert '<ending number="1" type="start">1.</ending>' in x and '<ending number="2" type="discontinue"/>' in x
    q = parse_musicxml(x).parts[0].measures
    assert q[1].ending == "1" and q[1].ending_end == "stop" and q[1].repeat_end
    assert q[2].ending == "2" and q[3].ending_end == "discontinue"
    # forced pickup
    p.measures[0].events = [Event(duration_type="quarter", notes=[Note(pitch=Pitch("C", 5))])]
    ed = Editor(s)
    assert ed.set_start(3, 4, True) and p.measures[0].number == "0" and p.measures[0].time == (3, 4)
    assert ed.set_start(3, 4, False) and p.measures[0].number == "1"
    assert any(i.measure_index == 0 for i in bad_timing(s))  # no more pickup: measure too short


def test_slur_and_wedge_on_selection():
    from partiscan.editing import Editor
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    s = Score()
    p = Part(id="P1", name="Fl")
    evs = [Event(duration_type="quarter", notes=[Note(pitch=Pitch(st, 5))]) for st in "CDEF"]
    p.measures = [Measure(number="1", clef=Clef(), key=0, time=(4, 4), events=evs)]
    s.parts = [p]
    ed = Editor(s)
    ed.select(evs[0].notes[0].id)
    ed.extend_to(evs[3].notes[0].id)
    assert "sélection" in ed.slur_action()
    assert evs[0].slur_start == 1 and evs[3].slur_stop == 1
    assert "sélection" in ed.wedge_action("crescendo")
    ws = [d for d in p.measures[0].directions if d.kind == "wedge"]
    assert [(d.value, d.event_id) for d in ws] == [("crescendo", evs[0].id), ("stop", evs[3].id)]


def _score4(n_meas=3):
    from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score
    s = Score()
    p = Part(id="P1", name="Fl")
    for k in range(n_meas):
        evs = [Event(duration_type="quarter", notes=[Note(pitch=Pitch(st, 5))]) for st in "CDEF"]
        m = Measure(number=str(k + 1), events=evs)
        if k == 0:
            m.clef, m.key, m.time = Clef(), 0, (4, 4)
        p.measures.append(m)
    s.parts = [p]
    return s


def test_copy_paste_repeat_and_measures():
    from partiscan.editing import Editor
    from partiscan.timing import bad_timing
    s = _score4()
    ed = Editor(s)
    m0, m1, m2 = s.parts[0].measures
    ed.select(m0.events[0].notes[0].id)
    ed.extend_to(m0.events[1].notes[0].id)
    assert "2" in ed.copy_selection()
    ed.select(m1.events[2].notes[0].id)
    assert ed.paste()
    assert [e.notes[0].pitch.step for e in m1.events] == ["C", "D", "C", "D"] and not bad_timing(s)
    # measures
    assert ed.select_measures([(0, 0)]) and ed.extend_measures(1)
    assert ed.selected_measures() == [(0, 0), (0, 1)]
    ed.copy_selection()
    ed.select_measures([(0, 2)])
    assert ed.paste() and len(s.parts[0].measures) == 4
    assert [e.notes[0].pitch.step for e in s.parts[0].measures[3].events] == ["C", "D", "C", "D"]
    assert ed.select_measures([(0, 3)]) and ed.transpose_measures(1, 2)
    assert s.parts[0].measures[3].events[0].notes[0].pitch.step == "D"
    assert ed.delete_measures() and len(s.parts[0].measures) == 3
    # R
    ed.select(m0.events[3].notes[0].id)
    assert ed.repeat_event() and len(m0.events) == 5 and m0.events[4].notes[0].pitch.step == "F"


def test_spanner_shift_and_filter():
    from partiscan.editing import Editor
    from partiscan.model import Direction
    s = _score4(1)
    ed = Editor(s)
    m = s.parts[0].measures[0]
    a, b, c, d = m.events
    a.slur_start, b.slur_stop = 1, 1
    assert ed.select_spanner("slur", a.notes[0].id, b.notes[0].id)
    assert ed.shift_spanner(1) and b.slur_stop == 0 and c.slur_stop == 1
    assert ed.shift_spanner(-1, end=True) and b.slur_stop == 1
    m.directions += [Direction(kind="wedge", value="crescendo", event_id=a.id),
                     Direction(kind="wedge", value="stop", event_id=b.id, after=True),
                     Direction(kind="dynamic", value="p", event_id=a.id)]
    ed.select(m.directions[0].id)
    assert ed.shift_spanner(1)
    assert [x.event_id for x in m.directions if x.value == "stop"] == [c.id]
    assert ed.move_spanner_end("end", d.notes[0].id)
    assert [x.event_id for x in m.directions if x.value == "stop"] == [d.id]
    ed.select_measures([(0, 0)])
    assert ed.filter_count("dynamics") == 3 and ed.filter_delete("dynamics") == 3 and not m.directions
    ed.select_measures([(0, 0)])
    assert ed.filter_delete("slurs") == 1 and a.slur_start == 0 and b.slur_stop == 0
    ed.select_measures([(0, 0)])
    assert ed.filter_select("notes") == 4 and len(ed.selected_ids()) == 4


def test_time_with_pickup_split():
    from partiscan.editing import Editor
    s = _score4(2)
    ed = Editor(s)
    m0 = s.parts[0].measures[0]
    third = m0.events[2]
    assert ed.set_time_with_pickup(2, 4, True, third.notes[0].id)
    ms = s.parts[0].measures
    assert len(ms) == 3 and ms[0].number == "0" and len(ms[0].events) == 2 and ms[0].time == (2, 4)
    assert ms[1].events[0] is third and s.pickup is True


def test_instrument_rules_defaults_and_strip():
    from partiscan import dictionaries as dic
    from partiscan.instrument_rules import Rules, apply_rules, default_allowed
    from partiscan.model import Lyric
    ins = {i["name"]: i for i in dic.defaults()["instruments"]}
    assert default_allowed(ins["Soprano"]) == {"lyrics", "slurs"}
    assert "gliss" in default_allowed(ins["Harp"]) and "gliss" not in default_allowed(ins["Violin"])
    assert "slurs" not in default_allowed(ins["Snare Drum"]) and "heads" in default_allowed(ins["Snare Drum"])
    assert default_allowed(None) >= {"lyrics", "heads"}
    s = simple_score()
    s.parts[0].name = "Clarinette"
    e = s.parts[0].measures[0].events[0]
    e.lyrics = [Lyric("la")]
    e.notehead = "x"
    e.tremolo = 2
    e.slur_start = 1
    apply_rules(s, Rules())
    assert not e.lyrics and not e.notehead and not e.tremolo and e.slur_start == 1
    e.lyrics = [Lyric("la")]
    apply_rules(s, Rules(), override={"lyrics"})
    assert e.lyrics and e.slur_start == 0
    r = Rules.from_json(Rules({"Clarinet": ["lyrics"]}).to_json())
    assert r.allowed(ins["Clarinet"]) == {"lyrics"}


def test_musescore_clip_grace_lyrics_heads():
    from partiscan.model import Event, Lyric, Note, Pitch
    from partiscan.musescore_clip import staff_list
    s = simple_score()
    m = s.parts[0].measures[0]
    g = Event(kind="note", duration_type="eighth", grace=True, grace_slash=True, notes=[Note(pitch=Pitch("D", 5))])
    m.events.insert(0, g)
    m.events[1].lyrics = [Lyric("Glo", 1, "begin")]
    m.events[1].notehead = "x"
    xml = staff_list(s)
    assert "<acciaccatura/>" in xml and "<syllabic>begin</syllabic><text>Glo</text>" in xml
    assert "<head>cross</head>" in xml


def test_measure_repeat_editing_and_roundtrip():
    from partiscan.editing import Editor
    s = _score4()
    ed = Editor(s)
    p = s.parts[0]
    assert ed.select_measures([(0, 1)]) and ed.set_measure_repeat(1)
    m1 = p.measures[1]
    assert m1.repeat_bars == 1
    assert [e.notes[0].pitch.step for e in m1.events] == [e.notes[0].pitch.step for e in p.measures[0].events]
    assert not bad_timing(s)
    xml = to_musicxml(s)
    assert 'measure-repeat type="start"' in xml and 'measure-repeat type="stop"' in xml
    back = parse_musicxml(xml)
    assert back.parts[0].measures[1].repeat_bars == 1 and not back.parts[0].measures[0].repeat_bars
    assert ed.set_measure_repeat(0) and m1.repeat_bars == 0 and m1.events
    # no 2-measure repeat on the 2nd measure
    assert not ed.set_measure_repeat(2)


def test_subito_dynamics():
    from partiscan import dictionaries as dic
    from partiscan.musicxml_export import split_subito
    assert dic.dynamic_text("sP") == "sP"
    assert split_subito("p sub.")[0] == "p"
    assert split_subito("sub. p")[0] == "p"
    assert split_subito("sfp")[0] == "sfp" or not split_subito("sfp")[1]


def test_rhythm_solver_uses_system_grid():
    from partiscan.model import BBox
    from partiscan.omr.rhythm_solver import solve_score
    s = Score()
    xs = [100, 200, 300, 400]
    for k in range(3):
        p = Part(id=f"P{k + 1}", name=f"P{k + 1}")
        m = Measure(number="1", clef=Clef(), key=0, time=(4, 4))
        m.bbox = BBox(0, 50, 0, 400, 50)
        for x in xs:
            e = Event(kind="note", duration_type="quarter", notes=[Note(pitch=Pitch("C", 5))])
            e.bbox = BBox(0, x, 0, 10, 10)
            m.events.append(e)
        p.measures = [m]
        s.parts.append(p)
    # 3rd part: a quarter note read as a half note (measure too long)
    bad = s.parts[2].measures[0]
    bad.events[1].duration_type = "half"
    assert bad_timing(s)
    assert solve_score(s) == 1
    assert not bad_timing(s) and bad.events[1].duration_type == "quarter"


def test_single_line_staff_roundtrip():
    s = Score()
    p = Part(id="P1", name="Triangle")
    p.staff_lines = 1
    m = Measure(number="1", clef=Clef("percussion", 2), key=0, time=(4, 4))
    m.events = [Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch("B", 4))])]
    p.measures = [m]
    s.parts = [p]
    xml = to_musicxml(s)
    assert "<staff-lines>1</staff-lines>" in xml and "<step>E</step>" in xml  # single line = bottom line
    back = parse_musicxml(xml)
    assert back.parts[0].staff_lines == 1
    assert back.parts[0].measures[0].events[0].notes[0].pitch.step == "B"


def test_two_voice_split_with_whole_and_tacet():
    from partiscan.model import BBox
    from partiscan.omr.engine import _split_two_voices
    m = Measure(number="1")
    m.bbox = BBox(0, 0, 0, 200, 100)
    w = Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch("B", 5))])
    r = Event(kind="rest", duration_type="half")
    r.bbox = BBox(0, 50, 70, 10, 10)
    h = Event(kind="note", duration_type="half", stem="down", notes=[Note(pitch=Pitch("A", 5))])
    mr = Event(kind="rest", duration_type="whole", measure_rest=True)
    m.events = [w, r, h, mr]
    _split_two_voices(m, Fraction(4))
    assert w.voice == 1 and r.voice == 2 and h.voice == 2 and mr.voice == 3


def test_ocr_instrument_labels():
    from partiscan import dictionaries as dic
    cases = {"B Clarinet 1": ("Clarinet", "Bb"), "E Alto Sax. 1, 2": ("Alto Saxophone", "Eb"),
             "Tpt.l": ("Trumpet", ""), "C1.2,3": ("Clarinet", ""), "FHorn 1,2": ("Horn", "F"),
             "Tbll.1,2": ("Trombone", ""), "Milt. Perc": ("Mallets", ""), "Fl./Picc.": ("Flute", ""),
             "Clarinet 1": ("Clarinet", "")}
    for label, (name, ton) in cases.items():
        e, t, _ = dic.match_instrument(label)
        assert e is not None and e["name"] == name, label
        if ton:
            assert t == ton, label
    assert dic.match_instrument("C1.2,3")[2] == [2, 3]


def test_internal_data_in_english():
    """0.51.54: English identifiers in the dictionaries and the project."""
    from partiscan import dictionaries as dic
    from partiscan.model import Score
    e = dic.entry_of("Clarinet")
    assert e["family"] == "woodwinds" and e["key"] == "Bb" and dic.display_name("Clarinet") == "Clarinette"
    assert dic.display_name("Viola") == "Alto" and dic.name_id("Alto") == "Viola"
    s = Score.from_dict({"style": "modern", "quality": "good", "parts": [
        {"id": "P1", "name": "Clarinette en Si♭ 1", "instrument": "Clarinet", "instrument_key": "Bb", "measures": []}]})
    assert (s.style, s.quality, s.parts[0].instrument, s.parts[0].instrument_key) == ("modern", "good", "Clarinet", "Bb")
    assert "instrument_key" in s.to_dict()["parts"][0] and "tonalite" not in s.to_dict()["parts"][0]


def test_key_in_label_is_not_overridden_by_a_misread_key_signature():
    """"B♭ Trumpet 1" whose key signature at the start was misread: still a B♭ trumpet (not in C or D),
    its key signature is corrected; a trumpet without a key in its label keeps the inference."""
    from partiscan.layout import fix_concert_keys
    import copy
    s = simple_score()
    base = s.parts[0]
    base.measures[0].key = -1                 # concert: F major
    s.parts = []
    for k in range(4):
        p = copy.deepcopy(base)
        p.id = f"P{k}"
        s.parts.append(p)
    for k, (label, read) in enumerate([("B Trumpet 1", -1), ("B Trumpet 2, 3", -3), ("Tromba", 1)]):
        p = copy.deepcopy(base)
        p.id = f"T{k}"
        p.name = p.instrument = "Trumpet"
        p.labels = [label]
        p.instrument_key = "Bb" if label.startswith("B") else "C"
        p.transpose_chromatic, p.transpose_diatonic = (-2, -1) if label.startswith("B") else (0, 0)
        p.measures[0].key = read
        s.parts.append(p)
    fix_concert_keys(s)
    t1, t2, t3 = s.parts[4:]
    assert (t1.transpose_chromatic, t2.transpose_chromatic) == (-2, -2)
    assert t1.measures[0].key == t2.measures[0].key == 1
    assert t3.transpose_chromatic == -2       # no key in the label: inferred from the key signature


def test_key_of_the_instrument_shown_after_its_name_in_the_recognised_score():
    import re
    import copy
    from partiscan import musicxml_export as X
    s = simple_score()
    s.kind = "score"
    t = copy.deepcopy(s.parts[0])
    t.id, t.name, t.instrument, t.number = "P2", "Trompette", "Trumpet", "1"
    t.instrument_key, t.transpose_chromatic, t.transpose_diatonic = "Bb", -2, -1
    tb = copy.deepcopy(s.parts[0])
    tb.id, tb.name, tb.instrument = "P3", "Trombone", "Trombone"
    s.parts += [t, tb]
    shown = re.findall(r"<part-name>([^<]*)</part-name>", X.to_musicxml(s, with_ids=True))
    assert shown[1] == "Trompette en Si♭ 1" and shown[2] == "Trombone"
    assert re.findall(r"<part-name>([^<]*)</part-name>", X.export_xml(s))[1] == "Trompette 1"


def test_forced_systems_with_the_same_name_on_two_staves():
    """Two soloists named alike ("Tenor", "Tenor"): each staff goes to its own part (the second one
    was lost: its staff appeared as not recognised)."""
    from types import SimpleNamespace
    from partiscan.omr.engine import _forced_plan
    from partiscan.layout import PartSpec
    specs = [PartSpec(name=n) for n in ("Flute", "Tenor", "Tenor", "Violin")]
    page = SimpleNamespace(forced_systems=[[0, ["Flute", "Tenor", "Tenor", "Violin"]]])
    plan = _forced_plan(page, 0, [10, 11, 12, 13], specs, len(specs))
    assert [plan[i][0][0][0] for i in (10, 11, 12, 13)] == [0, 1, 2, 3]
    # a staff of the same name further down, after another part: the part of that name further down in
    # the list (Meunière: Tenor, Tenor, Soprano, Tenor → 4 Tenor parts in the list, the last one after Soprano)
    specs = [PartSpec(name=n) for n in ("Tenor", "Tenor", "Tenor", "Tenor", "Soprano", "Tenor")]
    page = SimpleNamespace(forced_systems=[[0, ["Tenor", "Tenor", "Soprano", "Tenor"]]])
    plan = _forced_plan(page, 0, [1, 2, 3, 4], specs, len(specs))
    assert [plan[i][0][0][0] for i in (1, 2, 3, 4)] == [0, 1, 4, 5]
    # a part renamed after the assignment (opera character): found by its instrument
    specs = [PartSpec(name="La Meunière", instrument="Mezzo-soprano"), PartSpec(name="Tenor", instrument="Tenor")]
    page = SimpleNamespace(forced_systems=[[0, ["Mezzo-soprano", "Tenor"]]])
    plan = _forced_plan(page, 0, [7, 8], specs, len(specs))
    assert plan is not None and [plan[i][0][0][0] for i in (7, 8)] == [0, 1]


def test_instruments_panel_card_shows_the_key():
    from partiscan.gui.system_instruments import _with_key
    from partiscan.model import Part
    from partiscan.layout import PartSpec
    hn = Part(name="Cor", instrument="Horn", number="1.2", instrument_key="G", transpose_chromatic=-5,
              transpose_diatonic=-3)
    assert _with_key("Cor 1.2", hn) == "Cor en Sol 1.2"
    assert _with_key("Trombone", Part(name="Trombone", instrument="Trombone")) == "Trombone"
    sp = PartSpec(name="Cornet", number="1.2", instrument="Cornet", instrument_key="A")
    assert _with_key("Cornet 1.2", sp) == "Cornet en La 1.2"
    assert _with_key("Flûte", None) == "Flûte"


def test_opera_character_shown_with_its_name(monkeypatch):
    """A character recognised as its voice through a learned label ("Florestin" → Tenor): the part is shown
    with the character's name, the voice stays the instrument; a voice name stays as it is."""
    from partiscan import dictionaries as dic
    from partiscan.layout import spec_from_label
    monkeypatch.setattr(dic, "learned", lambda: {dic.label_key("Florestin"): "Tenor"})
    monkeypatch.setenv("PS_LEARNROLES", "1")   # (character names are no longer learned: older files)
    dic._MI_CACHE.clear()
    sp = spec_from_label("Florestin")
    assert sp.instrument == "Tenor" and sp.display_label == "Florestin"
    assert spec_from_label("Ténor").display_label == ""
    dic._MI_CACHE.clear()


def test_character_names_follow_their_part_not_learned(monkeypatch):
    """Opera characters: not learned for other scores; within the score, the name or its abbreviation
    designates the voice part that carries it ("Meu." → the mezzo "La Meunière", not the cornet; "Florestin"
    → its tenor, not the first tenor); the part is shown with the character's name."""
    from types import SimpleNamespace
    from partiscan import dictionaries as dic
    from partiscan.layout import PartSpec, apply_specs, role_label, staff_targets
    monkeypatch.setattr(dic, "learned", lambda: {dic.label_key("Florestin"): "Tenor"})
    dic._MI_CACHE.clear()
    assert dic.match_instrument("Florestin")[0] is None
    specs = [PartSpec(name="Cornet", instrument="Cornet", instrument_key="A", labels=["Cornet", "Meu."]),
             PartSpec(name="Mezzo-soprano", instrument="Mezzo-soprano", labels=["Mezzo-soprano", "La Meunière"]),
             PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor"]),
             PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "Florestin"])]
    assert staff_targets("Meu.", specs) == [(1, "direct", 0)]
    assert staff_targets("Florestin", specs) == [(3, "direct", 0)]
    assert role_label(specs[1]) == "La Meunière" and role_label(specs[2]) == "" and role_label(specs[0]) == ""
    sc = SimpleNamespace(parts=[SimpleNamespace(name="", display_label="", tones=[], no_key=False)
                                for _ in specs])
    apply_specs(sc, specs)
    assert [p.display_label for p in sc.parts] == ["", "La Meunière", "", "Florestin"]
    assert dic.learn_label("Dorimont", "Baritone Voice") is False
    dic._MI_CACHE.clear()


def test_key_of_the_instrument_read_in_front_of_the_staves():
    """"2 Cors en mi b" on page 1, "2 Cors en sol" on page 7: the horn starts in E♭ (whatever key the list of
    instruments gave it) and changes to G where the name says so; its divisi staff follows."""
    from types import SimpleNamespace as NS
    from partiscan import tones as T
    from partiscan.model import Measure, Part, Score
    from partiscan.omr.engine import _tones_from_labels

    def ms():
        out = []
        for k in range(4):
            m = Measure(number=k + 1)
            m.bbox = NS(page=0 if k < 2 else 6)
            m.staff_index = 4
            m.new_system = k in (0, 2)
            out.append(m)
        return out
    hn = Part(id="P1", name="Horn", instrument="Horn", instrument_key="G", octave=-1, measures=ms())
    dv = Part(id="P2", name="Horn div. 2", instrument="Horn", instrument_key="G", octave=-1, measures=ms())
    sc = Score(parts=[hn, dv])
    pages = [NS(page=NS(index=0), instrument_names={4: "2 Cors en mi b"}),
             NS(page=NS(index=6), instrument_names={4: "2 Cors en sol"})]
    _tones_from_labels(sc, pages)
    assert hn.instrument_key == "Eb" and T.tone_at(hn, 1)["key"] == "Eb" and T.tone_at(hn, 3)["key"] == "G"
    assert dv.instrument_key == "Eb" and T.tone_at(dv, 3)["key"] == "G"


def test_validated_list_longer_than_the_first_system():
    """Instruments validated for the whole score (more than the staves of page 1): the staves take the
    instruments their names designate, the others are absent (the horn no longer on the bassoon, the voice no
    longer on the horn); the key read in front of the staff wins."""
    from partiscan.layout import PartSpec, spec_from_label
    from partiscan.project import Project
    specs = [PartSpec(name="Flute", instrument="Flute", labels=["Flûte"]),
             PartSpec(name="Piccolo", instrument="Piccolo", labels=["Piccolo"]),
             PartSpec(name="Bassoon", instrument="Bassoon", labels=["Basson"]),
             PartSpec(name="Horn", instrument="Horn", instrument_key="G", octave=-1, labels=["Cors"]),
             PartSpec(name="Cornet", instrument="Cornet", instrument_key="A", labels=["Cornet", "Meu."]),
             PartSpec(name="Mezzo-soprano", instrument="Mezzo-soprano", labels=["La Meunière"]),
             PartSpec(name="Violin", number="1", instrument="Violin", labels=["Violons I"])]
    read = [spec_from_label(x, "Portée") for x in ["Flûte", "1 Basson", "2 Cors en mi b", "La Meunière", "Violons I"]]
    absent = Project._absent_specs(specs, read)
    assert absent == {1, 4}
    assert specs[3].instrument_key == "Eb"


def test_working_folder_emptied_during_the_session(tmp_path):
    """Temporary folder emptied by a cleaner while the project is open: the images are taken again from
    the saved project (display, reading, saving) instead of a project saved without its pages."""
    import shutil
    import numpy as np
    from partiscan.model import PageImage
    from partiscan.omr.image import save_png
    from partiscan.project import Project
    pr = Project()
    img = np.full((40, 60), 255, np.uint8)
    pg = PageImage(index=0, source="x.png", source_page=0, image_file="page_000.png", dpi=300, width=60, height=40)
    save_png(os.path.join(pr.workdir, pg.image_file), img)
    pg.read = True
    pr.score.pages = [pg]
    f = str(tmp_path / "p.psproj")
    pr.save(f)
    shutil.rmtree(pr.workdir)
    assert os.path.exists(pr.page_image_path(pg))
    shutil.rmtree(pr.workdir)
    pr.save(f)
    pr2 = Project.open(f)
    assert os.path.exists(pr2.page_image_path(pg, render=False))
    pr.path = None
    shutil.rmtree(pr.workdir)
    import pytest
    with pytest.raises(OSError):
        pr.save(str(tmp_path / "q.psproj"))


def test_character_names_read_on_the_pages_name_the_voice_parts():
    """Character written in front of a voice staff on any page ("Dorimont" on page 7): the part is shown
    with that name and keeps it among its labels (its abbreviation finds it on the following pages)."""
    from types import SimpleNamespace as NS
    from partiscan.model import Measure, PageImage, Part, StaffInfo
    from partiscan.project import Project
    pr = Project()
    pg = PageImage(index=0, source="x.png")
    pg.staves = [StaffInfo(lines=[0, 1, 2, 3, 4], x0=0, x1=10, system=0, label="Flûte"),
                 StaffInfo(lines=[0, 1, 2, 3, 4], x0=0, x1=10, system=0, label="Dorimont")]
    pr.score.pages = [pg]
    pr.score.kind = "score"
    fl = Part(id="P1", name="Flute", instrument="Flute", labels=["Flûte"])
    bv = Part(id="P2", name="Baritone Voice", instrument="Baritone Voice", labels=["Baryton (voix)"])
    for p, si in ((fl, 0), (bv, 1)):
        m = Measure(number=1)
        m.bbox = NS(page=0)
        m.staff_index, m.new_system = si, True
        p.measures = [m]
    pr.score.parts = [fl, bv]
    pr._after_merge()
    assert bv.display_label == "Dorimont" and "Dorimont" in bv.labels and fl.display_label == ""


def test_name_corrected_by_hand_leaves_the_wrong_instrument():
    from partiscan.editing_staves import _drop_label
    from partiscan.model import Part, Score
    cor = Part(id="P1", name="Cornet", instrument="Cornet", labels=["Cornet", "Meu."])
    mez = Part(id="P2", name="Mezzo-soprano", instrument="Mezzo-soprano", labels=["La Meunière", "Meu."])
    sc = Score(parts=[cor, mez])
    sc.layout_choices = {"specs": [{"name": "Cornet", "instrument": "Cornet", "labels": ["Cornet", "Meu."]}]}
    _drop_label(sc, "Meu.", mez)
    assert cor.labels == ["Cornet"] and "Meu." in mez.labels
    assert sc.layout_choices["specs"][0]["labels"] == ["Cornet"]


def test_instrument_with_several_keys_shows_them_all():
    from partiscan.model import Measure, Part
    from partiscan.tones import keys_shown
    hn = Part(id="P1", name="Horn", instrument="Horn", instrument_key="Eb", octave=-1,
              transpose_chromatic=-9, transpose_diatonic=-5, measures=[Measure(number=k + 1) for k in range(3)])
    assert keys_shown(hn) == ["Eb"]
    hn.measures[2].tone = "G:0"
    assert keys_shown(hn) == ["Eb", "G"]


def test_abbreviation_given_to_one_voice_part_finds_it_again():
    """"1 Not." assigned by hand to the first notary (another tenor than Florestin): the following pages find
    that part by this abbreviation; reassigning it removes it from the other tenor."""
    from partiscan.editing_staves import _drop_label
    from partiscan.layout import PartSpec, staff_targets
    from partiscan.model import Part, Score
    specs = [PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "Florestin"]),
             PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "1' Notaire", "1 Not."])]
    assert staff_targets("1 Not.", specs) == [(1, "direct", 0)]
    a = Part(id="P1", name="Tenor", instrument="Tenor", labels=["Ténor", "Florestin", "1 Not."])
    b = Part(id="P2", name="Tenor", instrument="Tenor", labels=["Ténor", "1' Notaire", "1 Not."])
    _drop_label(Score(parts=[a, b]), "1 Not.", b)
    assert "1 Not." not in a.labels and "1 Not." in b.labels


def test_numbered_character_abbreviations():
    from partiscan.layout import PartSpec, staff_targets
    specs = [PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "Florestin"]),
             PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "1' Notaire"]),
             PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "2º Notaire"])]
    for lab, k in (("1 Not.", 1), ("1er Not.", 1), ("1“ Not.", 1), ("2°Not.", 2)):
        assert staff_targets(lab, specs) == [(k, "direct", 0)], lab


def test_transposing_part_key_signatures_follow_the_full_score():
    """Cornet set in A whose key signatures were those of another key: validating its instrument rewrites
    them from the concert key of the full score (like the clarinet in A), changes it had missed included."""
    from partiscan import tones as T
    from partiscan.editing import Editor
    from partiscan.model import Measure, Part, Score

    def ms(keys):
        out = []
        for k in range(4):
            m = Measure(number=k + 1)
            m.key = keys.get(k)
            out.append(m)
        return out
    vn = Part(id="P1", name="Violin", instrument="Violin", measures=ms({0: 0, 3: 3}))
    vc = Part(id="P2", name="Cello", instrument="Cello", measures=ms({0: 0, 3: 3}))
    cn = Part(id="P3", name="Cornet", instrument="Cornet", instrument_key="Bb", transpose_chromatic=-3,
              transpose_diatonic=-2, tones=[{"key": "A", "octave": 0}, {"key": "Bb", "octave": 0}], measures=ms({0: -5}))
    sc = Score(parts=[vn, vc, cn])
    sc.kind = "score"
    Editor(sc).set_part(2, "Cornet", -3, -2, None, T.part_tones(cn), False)
    assert cn.instrument_key == "A"
    assert cn.measures[0].key == -3 and cn.measures[3].key == 0


def test_overview_orange_cell_click_marks_it_checked():
    """Overview: a click on an orange cell marks it checked (kept on the page); the system leaves the uncertain
    ones once all its present cells are checked."""
    from types import SimpleNamespace as NS
    from partiscan.gui.overview import mark_cell_checked
    pg = NS(index=0, uncertain_systems=[1], checked_cells=[])
    win = NS(project=NS(pages=[pg], modified=False))
    data = {"systems": [(0, 0), (0, 1)], "rows": [("Flûte", ""), ("Cor", "")],
            "cells": {(0, 1): 1, (1, 1): 1}, "doubt": set(), "sys_doubt": {1}}
    assert mark_cell_checked(win, data, 0, 1)
    assert pg.checked_cells == [[1, "Flûte"]] and pg.uncertain_systems == [1]
    assert mark_cell_checked(win, data, 1, 1)
    assert pg.uncertain_systems == [] and data["checked"] == {(0, 1), (1, 1)}


def test_abbreviation_goes_to_the_character_it_starts():
    """"1er Not." given by mistake to other voice parts on earlier pages: the part whose character it starts
    ("1' Notaire") wins."""
    from partiscan.layout import PartSpec, _role_targets
    specs = [PartSpec(name="Soprano", instrument="Soprano", display_label="Rosalba 1re cousine",
                      labels=["Soprano", "Rosalba 1re cousine", "1er Not,"]),
             PartSpec(name="Tenor", instrument="Tenor", display_label="Florestin", labels=["Ténor", "Florestin", "1 Not."]),
             PartSpec(name="Tenor", instrument="Tenor", display_label="1' Notaire", labels=["Ténor", "1' Notaire"])]
    assert _role_targets("1er Not,", specs) == [2]


def test_abbreviation_of_another_character_ignored():
    """"1er Not." kept by Florestin from a wrong earlier assignment: ignored, the staff goes to the 1st notary."""
    from partiscan.layout import PartSpec, _fits_role, staff_targets
    assert not _fits_role("1er Not.", "Florestin") and _fits_role("Meu.", "La Meunière") and _fits_role("G-D", "Le Grand-Duc")
    specs = [PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "Florestin", "1 Not.", "1er Not."]),
             PartSpec(name="Tenor", instrument="Tenor", labels=["Ténor", "1' Notaire"])]
    assert staff_targets("1er Not.", specs) == [(1, "direct", 0)]


def test_common_and_cut_time_readings_vote_together():
    """Change to "C" read as "C" on some staves and "¢" on the others: one time signature, kept (4/4)."""
    from partiscan.model import Measure, Part
    from partiscan.omr.engine import _share_time_signatures
    parts = []
    for k in range(8):
        ms = [Measure(number=str(i + 1)) for i in range(3)]
        ms[0].time = (2, 4)
        ms[1].time = (4, 4) if k % 2 else (2, 2)
        parts.append(Part(id=f"P{k}", name=f"P{k}", measures=ms))
    _share_time_signatures(parts)
    assert all(p.measures[1].time == (4, 4) for p in parts)


def test_concert_pitch_follows_key_change_marked_on_measures():
    """Cornet "changer en si b": key change marked on the measures without a list of keys; the accidental
    check compares the concert pitch with the transposition of that key."""
    from partiscan import score_checks as SC
    from partiscan.model import Event, Measure, Note, Part, Pitch, Score
    ms = [Measure(number=str(i + 1)) for i in range(2)]
    ms[1].tone = "Bb"
    q = Part(id="P1", name="Cornet", instrument="Cornet", instrument_key="A", transpose_chromatic=-3,
             transpose_diatonic=-2, measures=ms)
    p = Pitch(step="C", octave=5)
    ms[1].key, ms[1].events = 2, [Event(notes=[Note(pitch=p)])]
    rows = SC._sounding_rows(Score(parts=[q], kind="score"), 1)
    assert [r[0][3] for r in rows.values()] == [(p.midi() - 2) % 12]


def test_time_change_applies_to_parts_absent_from_the_system():
    """Full score: 4/4 written on the system where some parts are absent (rests added): they take it too."""
    from partiscan.model import Measure, Part, Score
    from partiscan.project import Project
    def part(name, change):
        ms = [Measure(number=str(i + 1)) for i in range(3)]
        ms[0].time = (2, 4)
        if change:
            ms[1].time = (4, 4)
        return Part(id=name, name=name, measures=ms)
    sc = Score(parts=[part("A", True), part("B", True), part("C", False)])
    sc.kind = "score"
    pr = Project.__new__(Project)
    pr.score, pr.modified = sc, False
    assert Project._share_time_changes(pr) == 1
    assert sc.parts[2].measures[1].time == (4, 4)


def test_above_label_glued_roman_and_misread():
    from partiscan.omr.text import _clean_above_label as c
    assert c("Cor.III.IV.") == "Cor. III.IV."
    assert c("Oor.I.II.") == "Cor. I.II."
    assert c("Fiag.") == "Fag."
    assert c("Viol.I.") == "Viol. I."


def test_above_label_more_misreads():
    from partiscan.omr.text import _clean_above_label as c
    assert c("Filg.") == "Fag."
    assert c("Cor.Í.IV.") == "Cor. III.IV."



def test_ordinal_label_l_read_as_one():
    from partiscan import dictionaries as d
    assert d.parse_label("2.Vio1.")[2] == [2]
    assert d.parse_label("F1.")[2] == [1]
