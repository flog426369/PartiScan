"""Key signature lost by the reading in the middle of the piece, and changes of key of an instrument left on
the measures when its key is chosen (trumpets put in C, measure 63)."""
from partiscan import layout as L
from partiscan import tones as T
from partiscan.editing import Editor
from partiscan.model import Clef, Event, Measure, Note, Part, Pitch, Score


def _score(rows, trumpet=None, systems=2):
    """rows: for each part, the key signature read at the start of each system (None: not read)."""
    s = Score(kind="score")
    for k, reads in enumerate(rows):
        name = "Trumpet" if k == trumpet else "Violin"
        p = Part(id=f"P{k}", name=f"{name} {k}", instrument=name, instrument_key="C")
        for i in range(len(reads) * systems):
            m = Measure(number=str(i + 1),
                        events=[Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch("F", 5, 0))])])
            if i % systems == 0:
                m.new_system, m.read_key = True, reads[i // systems]
            if i == 0:
                m.clef, m.key, m.time = Clef(), reads[0], (4, 4)
            p.measures.append(m)
        s.parts.append(p)
    return s


def _keys(s, mi):
    return [s.attributes_at(p, mi)[1] for p in s.parts]


def test_sharps_missed_on_some_staves_are_not_a_change():
    s = _score([[2, 0, 0, 0]] * 4 + [[2, 2, 2, None], [2, 2, 2, 2]])
    for p in s.parts[:4]:
        p.measures[2].key = 0
    L.fix_concert_keys(s)
    assert _keys(s, 2) == [2] * 6 and _keys(s, 7) == [2] * 6
    assert s.parts[0].measures[2].events[0].notes[0].pitch.alter == 1


def test_real_change_to_no_key_signature_is_kept():
    s = _score([[2, 0, 0, 0]] * 5 + [[2, 2, 0, 0]])   # (one staff misread)
    for p in s.parts[:5]:
        p.measures[2].key = 0
    L.fix_concert_keys(s)
    assert _keys(s, 2) == [0] * 6


def test_key_signature_missed_at_the_start_on_half_of_the_staves():
    s = _score([[0, 0]] * 4 + [[2, 2]] * 3)
    L.fix_concert_keys(s)
    assert _keys(s, 0) == [2] * 7


def test_project_saved_before_is_put_right():
    s = _score([[2, 0]] * 4 + [[2, 2]] * 3, trumpet=0)
    for p in s.parts[1:]:
        p.measures[2].key = 0
    s.parts[0].measures[2].tone = "Bb:0"     # not in the list of keys of the part
    assert L.restore_printed_keys(s)
    assert _keys(s, 2) == [2] * 7 and not T.has_changes(s.parts[0])
    assert L.restore_printed_keys(s) == []


def test_single_key_chosen_removes_the_changes_read():
    s = _score([[2, None]] * 5, trumpet=0)
    t = s.parts[0]
    t.instrument_key, t.transpose_chromatic, t.transpose_diatonic = "Bb", -2, -1
    t.measures[0].key, t.measures[2].tone = 4, "Bb:0"
    ed = Editor(s)
    assert ed.set_part(0, "Trumpet 0", 0, 0, "", [], False)
    t = ed.score.parts[0]
    assert not T.has_changes(t)
    assert _keys(ed.score, 0) == [2] * 5 and _keys(ed.score, 3) == [2] * 5


def _piece(trumpet=0):
    """Six instruments, 2 sharps, then 1 flat from measure 5 on."""
    s = _score([[2, 2, -1, -1]] * 6, trumpet=trumpet)
    for p in s.parts:
        p.measures[4].key = -1
    return s


def test_instrument_changed_follows_the_piece_whatever_was_written():
    s = _piece()
    s.parts[0].measures[0].key, s.parts[0].measures[2].key, s.parts[0].measures[4].key = -3, 5, None   # misread
    ed = Editor(s)
    ed.set_part(0, "Trumpet", -2, -1, "", [], False)              # in B♭
    p = ed.score.parts[0]
    assert [ed.score.attributes_at(p, k)[1] for k in (0, 3, 4, 7)] == [4, 4, 1, 1]
    ed.set_part(0, "Trumpet", 0, 0, "", [], False)                # in C
    p = ed.score.parts[0]
    assert [ed.score.attributes_at(p, k)[1] for k in (0, 3, 4, 7)] == [2, 2, -1, -1]
    assert p.measures[0].events[0].notes[0].pitch.alter == 1 and p.measures[5].events[0].notes[0].pitch.alter == 0


def test_key_signature_inserted_by_hand_is_followed_too():
    ed = Editor(_piece())
    ed.select_measure(1, 6) if hasattr(ed, "select_measure") else None
    ed.attribute_target = lambda: (1, 6)
    ed.set_key(3)
    ed.set_part(0, "Trumpet", -2, -1, "", [{"key": "Bb", "octave": 0}, {"key": "C", "octave": 0}], False)
    ed.attribute_target = lambda: (0, 2)
    ed.set_tone("C", 0)
    p = ed.score.parts[0]
    assert [ed.score.attributes_at(p, k)[1] for k in (0, 2, 4, 6)] == [4, 2, -1, 3]
    ed.set_part(0, "Trumpet", 0, 0, "", [], False)
    p = ed.score.parts[0]
    assert [ed.score.attributes_at(p, k)[1] for k in (0, 2, 4, 6)] == [2, 2, -1, 3] and not T.has_changes(p)


def test_instrument_without_key_signature():
    ed = Editor(_piece())
    ed.set_part(0, "Horn", -7, -4, "", [], True)
    assert _keys(ed.score, 0)[0] == 0 and _keys(ed.score, 5)[0] == 0
    ed.set_part(0, "Horn", -7, -4, "", [], False)
    assert _keys(ed.score, 0)[0] == 3 and _keys(ed.score, 5)[0] == 0


def test_new_instrument_and_staff_given_to_another_one():
    ed = Editor(_piece())
    p = ed.insert_part(1, "Oboe", like=0)
    assert [ed.score.attributes_at(p, k)[1] for k in (0, 4)] == [2, -1]
    p.transpose_chromatic, p.transpose_diatonic, p.instrument_key = -2, -1, "Bb"
    ed._swap_range(0, 1, 2, 5)
    assert [ed.score.attributes_at(ed.score.parts[1], k)[1] for k in (2, 4)] == [4, 1]
    assert [ed.score.attributes_at(ed.score.parts[0], k)[1] for k in (0, 2, 4, 7)] == [2, 2, -1, -1]


def test_horn_and_timpani_printed_without_key_signature():
    s = _score([[2, 2, 2, 2]] * 5 + [[0, 0, 0, 0]] * 2)
    horn, timp = s.parts[5:]
    horn.name = horn.instrument = "Horn"
    horn.labels, horn.instrument_key, horn.transpose_chromatic, horn.transpose_diatonic = ["Horn in F"], "F", -7, -4
    timp.name = timp.instrument = "Timpani"
    L.fix_concert_keys(s)
    assert horn.no_key and _keys(s, 0)[5] == 0 and _keys(s, 5)[5] == 0
    assert timp.no_key and timp.transpose_chromatic == 0


def test_one_system_misread_does_not_remove_the_key_signature_of_the_horn():
    s = _score([[2, 2, 2, 2]] * 5 + [[3, 0, 3, 3]])
    horn = s.parts[5]
    horn.name = horn.instrument = "Horn"
    horn.labels, horn.instrument_key, horn.transpose_chromatic, horn.transpose_diatonic = ["Horn in F"], "F", -7, -4
    L.fix_concert_keys(s)
    assert not horn.no_key and _keys(s, 3)[5] == 3


def _clarinets(s, *ks):
    for k in ks:
        p = s.parts[k]
        p.name = p.instrument = "Clarinet"
        p.instrument_key, p.transpose_chromatic, p.transpose_diatonic = "Bb", -2, -1


def test_nobody_has_a_key_signature_then_everybody():
    """Whole orchestra: no sign on the clarinets in B♭ either, then three flats; a part that enters there does not take them
    to the first measure."""
    s = _score([[0, -3]] * 6 + [[0, -1]] * 2)
    _clarinets(s, 6, 7)
    for p in s.parts:
        p.measures[2].key = p.measures[2].read_key
    late = s.parts[0]
    late.measures[0].key, late.measures[0].read_key, late.measures[2].key = -3, None, None
    L.fix_concert_keys(s)
    assert _keys(s, 1) == [0] * 8 and _keys(s, 3) == [-3] * 6 + [-1] * 2
    ed = Editor(s)
    ed.set_part(1, "Trumpet", -2, -1, "", [], False)
    assert [ed.score.attributes_at(ed.score.parts[1], k)[1] for k in (0, 1, 2, 3)] == [0, 0, -1, -1]
    ed.set_part(6, "Clarinet", -3, -2, "", [], False)                 # (in A)
    assert [ed.score.attributes_at(ed.score.parts[6], k)[1] for k in (0, 1, 2, 3)] == [0, 0, -6, -6]


def test_c_major_still_gives_its_sharps_to_the_clarinet():
    s = _score([[0, 0]] * 6 + [[2, 2]] * 2)
    _clarinets(s, 6, 7)
    L.fix_concert_keys(s)
    assert _keys(s, 3) == [0] * 6 + [2] * 2


def test_change_of_one_sign_printed_on_the_whole_system_is_kept():
    from partiscan.omr.engine import validate_key_changes
    s = _score([[2, 1, 1]] * 5)
    L.fix_concert_keys(s)
    validate_key_changes(s)
    assert _keys(s, 1) == [2] * 5 and _keys(s, 2) == [1] * 5
