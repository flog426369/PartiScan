"""Octave lines: the octave is kept when the second reading replaces the notes; the line is followed at its
own height."""
import copy

import numpy as np
import pytest

from partiscan.model import BBox, Direction, Event, Measure, Note, PageImage, Part, Pitch, Score
from partiscan.octave_lines import at_written_place, covered, find_stop
from partiscan.omr import homr_reader
from partiscan.omr.expressions import _octave_line_end


def _note(step, octave, x, grace=False):
    return Event(kind="note", duration_type="quarter", grace=grace, notes=[Note(pitch=Pitch(step, octave))],
                 bbox=BBox(0, x, 100, 20, 20))


def _score():
    """Two measures of four quarter notes, printed C5 D5 E5 F5; line from the 3rd note to the 6th."""
    ms = [Measure(number=str(k + 1), bbox=BBox(0, 1000 * k, 60, 1000, 160), staff_index=0,
                  events=[_note(s, 5, 1000 * k + 100 + 200 * i) for i, s in enumerate("CDEF")]) for k in range(2)]
    sc = Score(parts=[Part(id="P1", name="Flute", measures=ms)], kind="part")
    sc.pages = [PageImage(index=0, source="", image_file="")]
    a, b = ms[0].events[2], ms[1].events[1]
    for e in ms[0].events[2:] + ms[1].events[:2]:
        e.notes[0].pitch.octave += 1     # raised by the reading
    ms[0].directions = [Direction(kind="octave", value="8va", placement="above", event_id=a.id)]
    ms[1].directions = [Direction(kind="octave", value="stop", placement="above", event_id=b.id, after=True)]
    return sc


def _octaves(sc):
    return [[e.notes[0].pitch.octave for e in m.events] for m in sc.parts[0].measures]


def test_written_place_then_sounding_pitch():
    sc = _score()
    with at_written_place(sc):
        assert _octaves(sc) == [[5, 5, 5, 5], [5, 5, 5, 5]]
    assert _octaves(sc) == [[5, 5, 6, 6], [6, 6, 5, 5]]
    with pytest.raises(RuntimeError):
        with at_written_place(sc):
            raise RuntimeError     # reading cancelled
    assert _octaves(sc) == [[5, 5, 6, 6], [6, 6, 5, 5]]
    with at_written_place(sc, {3}):     # line on another page: untouched
        assert _octaves(sc) == [[5, 5, 6, 6], [6, 6, 5, 5]]


def test_grace_note_before_the_line_is_not_under_it():
    sc = _score()
    m = sc.parts[0].measures[0]
    m.events.insert(2, _note("B", 4, 450, grace=True))
    part, start = sc.parts[0], m.directions[0]
    assert m.events[2] not in [e for _, e in covered(part, 0, start, find_stop(part, 0, start))]


@pytest.mark.parametrize("everything", [False, True])
def test_second_reading_keeps_the_octave(monkeypatch, everything):
    sc = _score()
    printed = [Measure(events=[_note(s, 5, 0) for s in "CDEF"]) for _ in range(2)]
    monkeypatch.setattr(homr_reader, "available", lambda force=False: True)
    monkeypatch.setattr(homr_reader, "_line_crop", lambda *a, **k: None)
    monkeypatch.setattr(homr_reader, "_predict_all", lambda jobs, *a, **k: {n: copy.deepcopy(printed) for n in jobs})

    class P:
        score = sc
        pages = sc.pages

        def load_page_gray(self, page):
            return np.zeros((10, 10), np.uint8)
    st = homr_reader.reread_bad_measures(P(), everything=everything)
    assert st["remplacees"] == 2
    assert _octaves(sc) == [[5, 5, 6, 6], [6, 6, 5, 5]]


def _line(d=20):
    """Dashed line at row 100 from column 60 to 500, "8" on the left (rows 82 to 118)."""
    img = np.zeros((300, 1200), np.uint8)
    for x in range(60, 500, 14):
        img[99:102, x:x + 9] = 1
    return img


def _end(img):
    return _octave_line_end(img, 50, 82, 118, 20.0)


def test_line_followed_next_to_high_notes():
    img = _line()
    assert abs(_end(img) - 496) <= 8
    img[108:128, 200:226] = 1     # heads close under the line
    img[108:128, 300:326] = 1
    img[60:150, 380:383] = 1      # stem crossing it
    assert abs(_end(img) - 496) <= 8


def test_line_ends_at_its_hook():
    img = _line()
    img[104:109, 494:497] = 1     # dashed hook
    img[113:118, 494:497] = 1
    img[99:102, 523:570] = 1      # ledger line of the next note, at the same height
    img[90:112, 530:556] = 1
    assert abs(_end(img) - 496) <= 8


def test_no_line_after_the_digit():
    img = np.zeros((300, 1200), np.uint8)
    assert _end(img) is None
    img[85:115, 60:400] = 1       # thick
    assert _end(img) is None
    img[:] = 0
    img[99:102, 60:90] = 1        # too short
    assert _end(img) is None


def test_slur_or_frame_after_a_digit_is_not_a_line():
    img = np.zeros((300, 1200), np.uint8)
    for x in range(60, 300):
        y = int(112 - 24 * (1 - ((x - 180) / 120) ** 2))     # slur over a tuplet number
        img[y:y + 3, x] = 1
    assert _end(img) is None
    img[:] = 0
    img[60:63, 90:138] = img[110:113, 90:138] = 1            # frame of a rehearsal mark
    img[60:113, 90:92] = img[60:113, 136:138] = 1
    assert _end(img) is None
