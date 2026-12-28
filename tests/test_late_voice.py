"""Second voice that starts later in the measure (after a rest shared by the two voices, or after
chords written in the first voice): it stays at its place, with hidden rests before and after it."""
from fractions import Fraction

from partiscan.model import Event, Measure, Note, Part, Pitch, Score, renumber
from partiscan.musicxml_export import to_musicxml
from partiscan.musicxml_import import parse_musicxml
from partiscan.omr.homr.transformer.vocabulary import EncodedSymbol
from partiscan.omr.homr_reader import _complete_voices, _syms_to_measures
from partiscan.timing import check_measure


def _s(rhythm, pitch="_", position="upper"):
    return EncodedSymbol(rhythm, pitch, "_", "_", "_", position)


def _mark(rhythm):
    return EncodedSymbol(rhythm, ".", ".", ".", ".", ".")


def _score(m, time):
    m.time = time
    p = Part(id="P1", name="Ob.")
    p.measures = [Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)], time=time), m,
                  Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])]
    sc = Score()
    sc.parts = [p]
    renumber(sc)
    return sc


def _starts(m, voice):
    """[(start, step or "r" / "h" (hidden rest))] of the voice."""
    t, out = Fraction(0), []
    for e in m.voice_events(voice):
        if e.grace:
            continue
        out.append((t, ("h" if e.hidden else "r") if e.is_rest else e.notes[0].pitch.step))
        t += e.quarters()
    return out


def test_rest_shared_by_the_two_voices():
    syms = [_s("clef_G2"), _s("rest_8")]
    for r, a, b in (("note_16", "C5", "A4"), ("note_16", "D5", "B4"), ("note_8", "E5", "C5")):
        syms += [_s(r, a), _mark("chord"), _s(r, b, "upper2")]
    m = _syms_to_measures(syms + [_mark("barline")])[0]
    q = Fraction(1, 4)
    assert _starts(m, 1) == [(0, "r"), (2 * q, "C"), (3 * q, "D"), (4 * q, "E")]
    assert _starts(m, 2) == [(0, "h"), (2 * q, "A"), (3 * q, "B"), (4 * q, "C")]
    assert not check_measure(_score(m, (3, 8)), 0, 1)


def test_voice_that_starts_on_the_third_beat():
    syms = [_s("clef_G2")]
    for _ in range(4):
        syms += [_s("note_8", "C5"), _mark("chord"), _s("note_8", "A4")]
    syms += [_s("note_8", "C5"), _mark("chord"), _s("note_4", "A4", "upper2"), _s("note_8", "F5"),
             _s("note_8", "E5", "upper2"), _mark("chord"), _s("rest_8"), _s("note_8", "D5", "upper2"),
             _mark("barline")]
    m = _syms_to_measures(syms)[0]
    assert _starts(m, 2) == [(0, "h"), (2, "A"), (3, "E"), (Fraction(7, 2), "D")]
    sc = _score(m, (4, 4))
    assert check_measure(sc, 0, 1)              # the first voice stops before the end
    _complete_voices(sc, sc.parts[0], 1, m.events)
    assert not check_measure(sc, 0, 1)
    assert _starts(m, 1)[-1] == (Fraction(7, 2), "h")


def _ev(dtype, step=None, voice=1):
    return Event(kind="note" if step else "rest", duration_type=dtype, voice=voice,
                 notes=[Note(pitch=Pitch(step, 4))] if step else [])


def test_not_completed_without_a_full_voice():
    ev = [_ev("quarter", "C"), _ev("quarter", "A", 2), _ev("quarter", "B", 2)]
    sc = _score(Measure(events=ev), (4, 4))
    _complete_voices(sc, sc.parts[0], 1, ev)
    assert len(ev) == 3
    one = [_ev("quarter", "C")]                 # a single voice too short stays an error
    sc = _score(Measure(events=one), (4, 4))
    _complete_voices(sc, sc.parts[0], 1, one)
    assert len(one) == 1


def test_musicxml_file_with_a_late_voice_and_a_grace_note():
    def note(step, dur, typ, voice, grace=""):
        d = "" if grace else f"<duration>{dur}</duration>"
        return (f"<note>{grace}<pitch><step>{step}</step><octave>4</octave></pitch>{d}<voice>{voice}</voice>"
                f"<type>{typ}</type></note>")
    xml = ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>A</part-name></score-part>'
           '</part-list><part id="P1"><measure number="1"><attributes><divisions>2</divisions>'
           '<time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
           + note("G", 8, "whole", 1) + "<backup><duration>4</duration></backup>"
           + note("D", 0, "eighth", 2, "<grace/>") + note("C", 4, "half", 2)
           + "</measure></part></score-partwise>")
    m = parse_musicxml(xml).parts[0].measures[0]
    assert _starts(m, 2) == [(0, "h"), (2, "C")]
    assert [e.grace for e in m.voice_events(2)] == [False, True, False]   # the grace note stays before its note
    # saved and read again: same places
    again = parse_musicxml(to_musicxml(_score(m, (4, 4)))).parts[0].measures[1]
    assert [t for t, _ in _starts(again, 2)] == [0, 2]
