"""Instruments changing key during a piece (natural horn in E, then in F)."""
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score


def _score():
    s = Score(kind="score")
    fl = Part(id="P1", name="Flûte")
    cl = Part(id="P2", name="Clarinette", instrument_key="A", transpose_chromatic=-3, transpose_diatonic=-2)
    hn = Part(id="P3", name="Cor", instrument="Horn", instrument_key="E", octave=-1,
              transpose_chromatic=-8, transpose_diatonic=-5)
    for p, k in ((fl, 1), (cl, -2), (hn, -3)):
        for i in range(4):
            m = Measure(number=str(i + 1), events=[Event(kind="note", duration_type="whole",
                                                         notes=[Note(pitch=Pitch("F", 4))])])
            if i == 0:
                m.clef, m.key, m.time = Clef(), k, (4, 4)
            p.measures.append(m)
        s.parts.append(p)
    return s


def _keys(s, p):
    return [s.attributes_at(p, i)[1] for i in range(len(p.measures))]


def test_tone_change_rewrites_written_key():
    from partiscan.editing import Editor
    from partiscan import tones as T
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    assert ed.set_tone("F", 0)
    hn = s.parts[2]
    assert hn.measures[2].tone == "F:0"
    # concert G major: horn in E writes E♭ major (-3), horn in F writes D major (2)
    assert _keys(s, hn) == [-3, -3, 2, 2]
    assert T.transposition_at(hn, 1) == (-8, -5) and T.transposition_at(hn, 3) == (-7, -4)
    # F♮ written in D major becomes F♯
    assert hn.measures[3].events[0].notes[0].pitch.alter == 1


def test_tone_without_key_signature():
    from partiscan.editing import Editor
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    ed.set_tone("F", 0, no_key=True)
    assert _keys(s, s.parts[2]) == [-3, -3, 0, 0]


def test_back_to_starting_tone_removes_change():
    from partiscan.editing import Editor
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    ed.set_tone("F", 0)
    ed.select(s.parts[2].measures[2].id)
    ed.set_tone("E", -1)
    assert s.parts[2].measures[2].tone == ""
    assert _keys(s, s.parts[2]) == [-3] * 4


def test_roundtrip():
    from partiscan.model import Score as S
    s = _score()
    s.parts[2].tones = [{"key": "E", "octave": -1, "no_key": False}, {"key": "F", "octave": 0, "no_key": True}]
    s.parts[2].measures[2].tone = "F:0"
    s2 = S.from_dict(s.to_dict())
    assert s2.parts[2].tones[1]["no_key"] and s2.parts[2].measures[2].tone == "F:0"


def test_export_transpose_and_instrument_change():
    import re
    from partiscan.editing import Editor
    from partiscan.musicxml_export import export_xml
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    ed.set_tone("F", 0)
    x = export_xml(s)
    x = x if isinstance(x, str) else x.decode()
    part = x[x.index('<part id="P3"'):]
    part = part[:part.index("</part>")]
    ms = re.findall(r"<measure\b.*?</measure>", part, re.S)
    assert "<chromatic>-8</chromatic>" in ms[0] or "<chromatic>4</chromatic>" in ms[0]
    assert "<chromatic>-7</chromatic>" in ms[2] and "<fifths>2</fifths>" in ms[2]
    assert "in Fa" in ms[2] and 'instrument-change id="P3-I1"' in ms[2]
    assert '<score-instrument id="P3-I1">' in x


def test_instrument_window_tones_and_no_key():
    from partiscan.editing import Editor
    s = _score()
    ed = Editor(s)
    hn = s.parts[2]
    # horn in E (start) and in F; "without a key signature" is global for the instrument
    ed.set_part(2, "Cor", -8, -5, None, [{"key": "E", "octave": -1}, {"key": "F", "octave": 0}], no_key=True)
    assert len(hn.tones) == 2
    ed.select(hn.measures[2].id)
    ed.set_tone("F", 0)
    assert _keys(s, hn) == [0, 0, 0, 0]
    # F removed from the list, with a key signature again: the change disappears, back to E
    ed.set_part(2, "Cor", -8, -5, None, [], no_key=False)
    assert hn.measures[2].tone == "" and _keys(s, hn) == [-3] * 4


def test_old_per_key_setting_counts_for_the_whole_instrument():
    from partiscan import tones as T
    s = _score()
    hn = s.parts[2]
    hn.tones = [{"key": "E", "octave": -1, "no_key": False}, {"key": "F", "octave": 0, "no_key": True}]
    assert T.no_key_at(hn, 0) and T.no_key_at(hn, 3)


def test_concert_votes_use_key_in_force():
    from partiscan.editing import Editor
    from partiscan.layout import fix_concert_keys
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    ed.set_tone("F", 0)
    fix_concert_keys(s)
    assert _keys(s, s.parts[2]) == [-3, -3, 2, 2]
    assert _keys(s, s.parts[0]) == [1] * 4


def test_instrument_always_without_key_signature():
    from partiscan.editing import Editor
    from partiscan.model import Score as _S
    from partiscan import musicxml_export as mx
    s = _score()
    ed = Editor(s)
    hn = s.parts[2]
    from partiscan.model import Note as _N
    ev = hn.measures[1].events[0]
    ev.notes = [_N(pitch=Pitch("B", 4, -1)), _N(pitch=Pitch("E", 5, 0), accidental="natural")]
    assert ed.set_part(2, "Cor", -8, -5, None, None, True)
    assert hn.no_key and _keys(s, hn) == [0, 0, 0, 0]
    # the accidentals read are never changed: B without accidental is now B♮, the ♮ of E stays
    assert [n.accidental for n in ev.notes] == [None, "natural"]
    assert [n.pitch.alter for n in ev.notes] == [0, 0]
    ev.notes[0].accidental = "flat"
    from partiscan.model import respell_measure
    respell_measure(s, hn, 1)
    # a key signature change of the piece leaves it without a key signature
    ed.select(s.parts[0].measures[2].id)
    ed.set_key(3, True)
    assert _keys(s, hn) == [0, 0, 0, 0] and _keys(s, s.parts[0])[2] == 3
    # an instrument key change keeps it without a key signature
    ed.select(hn.measures[3].id)
    ed.set_tone("F", 0)
    assert _keys(s, hn)[3] == 0
    x = mx.to_musicxml(s)
    p3 = x.split('<part id="P3">')[1]
    assert "<accidental>flat</accidental>" in p3
    assert all(f.startswith("0<") for f in p3.split("<fifths>")[1:])
    # saved and reopened
    s2 = _S.from_dict(s.to_dict())
    assert s2.parts[2].no_key
    # unticked: the key signature comes back (concert key of the other parts)
    assert ed.set_part(2, "Cor", -8, -5, None, None, False)
    assert not hn.no_key and _keys(s, hn)[0] == -3


def test_no_key_applies_to_divisi_staves():
    from partiscan.editing import Editor
    s = _score()
    hn = s.parts[2]
    hn.name, hn.number = "Horn", "1.2"
    div = Part(id="P4", name="Horn 1.2 div. 2", instrument="Horn", instrument_key="E", octave=-1,
               transpose_chromatic=-8, transpose_diatonic=-5)
    for m in hn.measures:
        div.measures.append(Measure(number=m.number, key=m.key, clef=m.clef, time=m.time,
                                    events=[Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch("F", 4))])]))
    s.parts.append(div)
    ed = Editor(s)
    assert ed.set_part(2, "Horn", -8, -5, None, None, True)
    assert div.no_key and _keys(s, div) == [0, 0, 0, 0]


def test_instrument_options_chosen_before_reading():
    from partiscan.layout import PartSpec, apply_specs, specs_from_score
    s = _score()
    sp = PartSpec(name="Cor", instrument="Horn", instrument_key="E", octave=-1, display_label="Cor solo",
                  tones=[{"key": "E", "octave": -1, "no_key": False}, {"key": "G", "octave": 0, "no_key": False}],
                  no_key=True)
    s.parts[2].tones = []
    apply_specs(s, [specs_from_score(s)[0], specs_from_score(s)[1], sp])
    hn = s.parts[2]
    assert hn.no_key and len(hn.tones) == 2 and hn.display_label == "Cor solo"
    back = specs_from_score(s)[2]
    assert back.no_key and back.tones == hn.tones and back.display_label == "Cor solo"


def test_key_change_before_tone_change_updates_its_key():
    """Concert key signature changed before a change of key of the instrument: the horn in F
    follows (D major concert → horn in F in A major), and a stale project is repaired."""
    from partiscan.editing import Editor
    from partiscan import tones as T
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    ed.set_tone("F", 0)
    hn = s.parts[2]
    ed.select(s.parts[0].measures[1].id)
    assert ed.set_key(2)   # D major concert from measure 2
    assert _keys(s, hn)[2:] == [3, 3]
    hn.measures[2].key = None   # project saved before the rule
    assert T.fix_tone_keys(s) == [(2, 2)] and _keys(s, hn)[2:] == [3, 3]
    assert T.fix_tone_keys(s) == []


def test_no_key_signature_under_percussion_clef():
    from partiscan.editing import Editor
    from partiscan import tones as T
    from partiscan.musicxml_export import export_xml
    s = _score()
    fl = s.parts[0]
    fl.measures[1].clef = Clef(sign="percussion", line=3)   # percussion from measure 2
    fl.measures[3].clef = Clef()                             # pitched again at measure 4
    ed = Editor(s)
    ed.select(s.parts[1].measures[2].id)
    assert ed.set_key(-1)   # clarinet in A: F major written, D major concert at measure 3
    assert _keys(s, fl) == [1, 0, 0, 2]
    assert fl.measures[2].key is None
    assert T.clear_percussion_keys(s) == []
    x = export_xml(s)
    assert x.count("<fifths>0</fifths>") >= 1


def test_keys_of_the_piece_are_those_voted_measure_by_measure():
    from partiscan import tones as T
    s = _score()
    fl, cl, hn = s.parts
    for p, k in ((fl, -1), (cl, 2), (hn, 3)):
        p.measures[2].key = k
    hn.measures[3].key = 0      # (one part alone: no change of the piece)
    told = T.piece_keys(s)
    assert told == {0: 1, 2: -1}
    assert all(T.concert_key_at(s, k) == c for k, c in told.items())
    hn.name, hn.instrument = "Clarinette 2", "Clarinet"   # (a horn may be written without a key signature)
    for p in s.parts:
        p.measures[2].key = 0
    assert T.piece_keys(s) == {0: 1, 2: T.NO_SIGNS}
