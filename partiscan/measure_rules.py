"""Plausibility rules for measures (reading, opening a project, export)."""
from __future__ import annotations

from .model import attributes_once



@attributes_once
def drop_measure_rests(score, pages=None) -> int:
    """A measure containing notes does not also have a rest lasting the whole measure: this rest
    is removed, unless the notes are cues (small notes played by another instrument, above a
    whole-measure rest). pages: only the measures of these pages. Returns the number of rests
    removed."""
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if not m.events or getattr(m, "multi_rest", 0):
                continue
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            notes = [e for e in m.events if not e.is_rest and not e.grace]
            if not notes or all(e.cue for e in notes):
                continue
            full = score.expected_quarters(part, mi)
            drop = []
            for e in m.events:
                if not e.is_rest or e.grace:
                    continue
                alone = [x for x in m.voice_events(e.voice) if not x.grace]
                if e.measure_rest or (len(alone) == 1 and full and e.quarters() >= full and not e.tuplet):
                    drop.append(e)
            for e in drop:
                m.events.remove(e)
                for dr in m.directions:
                    if dr.event_id == e.id:
                        dr.event_id = None
                n += 1
    return n



def _misread_measure_rest(score, pi: int, mi: int, full) -> bool:
    """The only rest of a measure, too short to fill it, is a whole-measure rest read with a wrong value:
    the small block of the whole rest is taken for a half rest, or for a dotted quarter rest in 3/4.

    Not concerned:
    - a plain quarter rest or a shorter one: it does not look like a whole rest, and is what remains of
      a measure whose notes were missed, which must stay flagged;
    - a measure that is really short (anacrusis, measure cut by a repeat): the other parts last as long
      as the rest or, in a part alone, the measure before or after completes it."""
    from collections import Counter
    from fractions import Fraction
    from .timing import check_measure, measure_quarters
    part = score.parts[pi]
    m = part.measures[mi]
    if len(m.events) != len(m.voices()):
        return False   # several rests in a voice
    if any(e.hidden or e.tuplet or e.quarters() < Fraction(3, 2) for e in m.events):
        return False
    if not check_measure(score, pi, mi):
        return False   # accepted as it is (anacrusis and the last measure that completes it)
    length = measure_quarters(m)

    def with_notes(mm) -> bool:
        return any(not e.is_rest and not e.grace for e in mm.events)
    others = Counter(measure_quarters(p.measures[mi]) for p in score.parts
                     if p is not part and p.group == part.group and mi < len(p.measures)
                     and with_notes(p.measures[mi]))
    if others:
        return others[length] < max(others.values())
    return not any(0 <= j < len(part.measures) and with_notes(part.measures[j])
                   and measure_quarters(part.measures[j]) + length == full for j in (mi - 1, mi + 1))


@attributes_once
def merge_rest_measures(score, pages=None) -> int:
    """A measure containing only rests receives a whole-measure rest and loses all its other
    rests, in all voices. A measure whose only rest is a half rest (or another value that a misread
    whole-measure rest takes) is such a measure too. The fermata and the markings attached to the rests move to the
    whole-measure rest. Returns the number of measures changed."""
    from .model import Event
    from .timing import voice_quarters
    n = 0
    for pi, part in enumerate(score.parts):
        for mi, m in enumerate(part.measures):
            if not m.events or getattr(m, "multi_rest", 0) or any(e.multi_rest for e in m.events):
                continue
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            if not all(e.is_rest for e in m.events):
                continue
            if not any(e.measure_rest for e in m.events):
                # rests shorter than the measure (anacrusis, or missed note: the measure stays flagged as
                # wrong): nothing is changed
                full = score.expected_quarters(part, mi)
                if full and any(voice_quarters(m, v) < full for v in m.voices()) \
                        and not _misread_measure_rest(score, pi, mi, full):
                    continue
            if len(m.events) == 1 and m.events[0].measure_rest and m.events[0].voice == 1:
                continue
            keep = next((e for e in m.events if e.measure_rest), None)
            if keep is None:
                keep = Event(kind="rest", duration_type="whole", measure_rest=True,
                             bbox=next((e.bbox for e in m.events if e.bbox is not None), None))
            keep.voice, keep.measure_rest, keep.tuplet, keep.dots = 1, True, None, 0
            keep.duration_type = "whole"
            keep.fermata = any(e.fermata for e in m.events)
            ids = {e.id for e in m.events}
            for dr in m.directions:
                if dr.event_id in ids:
                    dr.event_id = keep.id
            m.events = [keep]
            n += 1
    return n


def split_sequential_voices(score, pages=None) -> int:
    """Missed barline (crossed by a slur…): the engine puts two successive measures into two
    superimposed voices. Signature: each voice fills the measure, and the notes of one voice
    are all to the left of those of the other (real voices overlap on the page). The measure
    is split in two, following numbers shifted. Single-staff score only (a full score would
    be split in all parts). Returns the number of measures split."""
    from .model import BBox, Measure
    from .timing import voice_quarters
    if len(score.parts) != 1:
        return 0
    part = score.parts[0]
    n = 0
    mi = 0
    while mi < len(part.measures):
        m = part.measures[mi]
        mi += 1
        vs = m.voices()
        if len(vs) != 2 or not m.events or (pages is not None and (m.bbox is None or m.bbox.page not in pages)):
            continue
        full = score.expected_quarters(part, mi - 1)
        if not full or any(voice_quarters(m, v) != full for v in vs):
            continue
        boxes = {}
        for v in vs:
            evs = [e for e in m.voice_events(v) if not e.grace]
            if len(evs) < 2 or any(e.bbox is None for e in evs):
                boxes = None
                break
            boxes[v] = (min(e.bbox.x for e in evs), max(e.bbox.x + e.bbox.w for e in evs))
        if not boxes:
            continue
        a, b = sorted(vs, key=lambda v: boxes[v][0])
        if boxes[a][1] >= boxes[b][0]:
            continue  # the voices overlap: real voices
        cut = (boxes[a][1] + boxes[b][0]) / 2
        second = [e for e in m.events if e.voice == b or (e.grace and e.bbox is not None and e.bbox.x > cut)]
        first = [e for e in m.events if e not in second]
        for e in m.events:
            e.voice = 1
        m2 = Measure(number=m.number, events=second, barline_right=m.barline_right, repeat_end=m.repeat_end,
                     ending_end=m.ending_end, staff_index=m.staff_index)
        m.events, m.barline_right, m.repeat_end, m.ending_end = first, "regular", False, ""
        ids2 = {x for e in second for x in e.element_ids()} | {e.id for e in second}
        m2.directions = [d for d in m.directions if d.event_id in ids2]
        m.directions = [d for d in m.directions if d not in m2.directions]
        if m.bbox is not None:
            bb = m.bbox
            x_cut = int(cut)
            m2.bbox = BBox(page=bb.page, x=x_cut, y=bb.y, w=max(1, bb.x + bb.w - x_cut), h=bb.h)
            m.bbox = BBox(page=bb.page, x=bb.x, y=bb.y, w=max(1, x_cut - bb.x), h=bb.h)
        part.measures.insert(mi, m2)
        # numbers: the added measure and the following ones move up by one
        for k in range(mi, len(part.measures)):
            num = part.measures[k].number
            if num.isdigit():
                part.measures[k].number = str(int(num) + 1)
        n += 1
        mi += 1
    return n


def share_voice_rests(score, pages=None) -> int:
    """Two voices on one staff: a rest written once at the start (or the end) of the measure
    applies to both voices (sixteenth notes in thirds, opposite stems, preceded by a common
    eighth rest). The engine puts it in one voice, the other is short by as much: the rest is
    copied into the voice that is too short. Returns the number of rests added."""
    from .model import Event
    from .timing import voice_quarters
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if not m.events or (pages is not None and (m.bbox is None or m.bbox.page not in pages)):
                continue
            vs = m.voices()
            if len(vs) != 2:
                continue
            full = score.expected_quarters(part, mi)
            if not full:
                continue
            q = {v: voice_quarters(m, v) for v in vs}
            fulls = [v for v in vs if q[v] == full]
            shorts = [v for v in vs if q[v] < full]
            if len(fulls) != 1 or len(shorts) != 1:
                continue
            a, b = fulls[0], shorts[0]
            seq_a = [e for e in m.voice_events(a) if not e.grace]
            seq_b = [e for e in m.voice_events(b) if not e.grace]
            if not seq_b or any(e.is_rest for e in (seq_b[0], seq_b[-1])):
                continue
            lead = []
            for e in seq_a:
                if not e.is_rest:
                    break
                lead.append(e)
            trail = []
            for e in reversed(seq_a):
                if not e.is_rest or e in lead:
                    break
                trail.insert(0, e)
            missing = full - q[b]
            tail_hidden = None
            for use_lead, use_trail in ((True, True), (True, False), (False, True)):
                tot = sum((e.quarters() for e in (lead if use_lead else []) + (trail if use_trail else [])), 0)
                if tot and tot == missing:
                    break
            else:
                # common rest at the start, then the second voice stops where the first one has a rest (common
                # rest too, the voices then merge into chords): the rest of the measure is a hidden rest
                tot = sum((e.quarters() for e in lead), 0)
                if not lead or not (0 < tot < missing):
                    continue
                stop = tot + q[b]
                t_ = 0
                at_rest = False
                for e in seq_a:
                    if t_ == stop:
                        at_rest = e.is_rest
                        break
                    t_ += e.quarters()
                if not at_rest:
                    continue
                use_lead, use_trail = True, False
                tail_hidden = missing - tot
            # the rest must be at the same place that the notes of the other voice do not cover: before the
            # 1st note (and after the last) of the short voice
            def copy_(e):
                return Event(kind="rest", duration_type=e.duration_type, dots=e.dots, voice=b,
                             tuplet=e.tuplet, bbox=e.bbox)
            if use_lead and lead:
                if lead[-1].bbox is not None and seq_b[0].bbox is not None and lead[-1].bbox.x > seq_b[0].bbox.x:
                    continue
                k = m.events.index(seq_b[0])
                for e in reversed(lead):
                    m.events.insert(k, copy_(e))
                    n += 1
            if use_trail and trail:
                k = m.events.index(seq_b[-1]) + 1
                for e in reversed(trail):
                    m.events.insert(k, copy_(e))
                    n += 1
            if tail_hidden:
                from .editing_passages import rests_for
                k = m.events.index(seq_b[-1]) + 1
                for e in reversed(rests_for(tail_hidden, voice=b)):
                    e.hidden = True
                    m.events.insert(k, e)
                    n += 1
    return n


def drop_flag_heads(score, pages=None) -> int:
    """Flag of an isolated eighth note read as a notehead: a ghost quarter note, at the same
    abscissa as the eighth note, 3 to 6 steps further on the stem side (stem down: below),
    with the eighth note's stem the other way. It is removed. Returns the number of notes
    removed."""
    flagged = ("eighth", "16th", "32nd", "64th")
    n = 0
    for part in score.parts:
        for m in part.measures:
            if not m.events or (pages is not None and (m.bbox is None or m.bbox.page not in pages)):
                continue
            evs = [e for e in m.events if not e.is_rest and not e.grace and e.bbox is not None and len(e.notes) == 1]
            drop = []
            for a in evs:
                if a.duration_type not in flagged or a.beam_group or a.stem not in ("up", "down"):
                    continue
                da = a.notes[0].pitch.diatonic()
                for b in evs:
                    if b is a or b in drop or b.duration_type != "quarter" or b.dots or b.voice != a.voice:
                        continue
                    if abs(b.bbox.x - a.bbox.x) > 0.5 * a.bbox.w or b.stem == a.stem:
                        continue
                    db = b.notes[0].pitch.diatonic()
                    if (a.stem == "down" and 3 <= da - db <= 6) or (a.stem == "up" and 3 <= db - da <= 6):
                        drop.append(b)
            for b in drop:
                m.events.remove(b)
                for dr in m.directions:
                    if dr.event_id == b.id:
                        dr.event_id = None
                n += 1
    return n


def sustained_tremolos(score, pages=None) -> int:
    """Note held for the whole measure with a tremolo stroke ("𝅗𝅥." with a thick stroke on the
    stem: repeated eighth notes): the stroke is read as flags and the note becomes a lone
    sixteenth or thirty-second note in the measure. A lone, too short note with a read tremolo
    or a value of a sixteenth or less takes back the duration of the measure and keeps (or
    receives) a one-stroke tremolo. Returns the number of notes changed."""
    from fractions import Fraction
    from .model import TYPE_QUARTERS
    fits = {}
    for t, q in TYPE_QUARTERS.items():
        if t == "breve":
            continue
        for d in (0, 1, 2):
            fits.setdefault(q * (2 - Fraction(1, 2 ** d)), (t, d))
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            if len(m.events) != 1:
                continue
            e = m.events[0]
            if e.is_rest or e.grace or e.cue or not e.notes or e.tuplet or e.tremolo_pair:
                continue
            full = score.expected_quarters(part, mi)
            if not full or e.quarters() >= full or full not in fits:
                continue
            if not (e.tremolo or TYPE_QUARTERS.get(e.duration_type, 1) <= Fraction(1, 4)):
                continue
            e.duration_type, e.dots = fits[full]
            e.tremolo = e.tremolo or 1
            e.beam_group = None
            n += 1
    return n


BASS_ONLY = {"Double Bass", "Contrabassoon", "Tuba", "Timpani"}


def fix_bass_clefs(score, pages=None) -> int:
    """Instruments always written in bass clef (double bass, contrabassoon, tuba, timpani): a
    treble clef read at the start of a system is a reading error; it becomes a bass clef and
    the notes keep their place on the staff. Returns the number of clefs corrected."""
    from .model import Clef, Pitch
    from .model import respell_measure
    n = 0
    for part in score.parts:
        if (part.instrument or "") not in BASS_ONLY:
            continue
        ms = part.measures
        for mi, m in enumerate(ms):
            if m.clef is None or m.clef.sign != "G" or not (mi == 0 or m.new_system or m.new_page):
                continue
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            new = Clef("F", 4)
            shift = new.bottom_line_diatonic() - m.clef.bottom_line_diatonic()
            end = next((k for k in range(mi + 1, len(ms)) if ms[k].clef is not None), len(ms))
            m.clef = new
            for k in range(mi, end):
                for e in ms[k].events:
                    for nt in e.notes:
                        nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic() + shift, nt.pitch.alter)
                if respell_measure is not None:
                    try:
                        respell_measure(score, part, k)
                    except Exception:  # noqa: BLE001
                        pass
            n += 1
    return n


def fix_tremolo_pairs(score, pages=None) -> int:
    """Incomplete two-note tremolo ("start" without an "end" right after it in the same voice
    and measure, or an isolated "end"): becomes a single-note tremolo. Otherwise Verovio only
    shows the ledger lines, without the notehead. Returns the number of notes repaired."""
    n = 0
    for part in score.parts:
        for m in part.measures:
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            if not any(e.tremolo_pair for e in m.events):
                continue
            ok = set()
            for v in {e.voice for e in m.events}:
                seq = [e for e in m.events if e.voice == v and not e.grace]
                for a, b in zip(seq, seq[1:]):
                    if a.tremolo_pair == "start" and b.tremolo_pair == "stop" and not a.is_rest and not b.is_rest:
                        ok.update((id(a), id(b)))
            for e in m.events:
                if e.tremolo_pair and id(e) not in ok:
                    e.tremolo_pair = ""
                    if not e.tremolo:
                        e.tremolo = 1
                    n += 1
    return n


def dedupe_measure_rests(score) -> int:
    """Several whole-measure rests in the same voice of a measure (staves merged into one
    part): only one is kept; otherwise the measure becomes far too wide. Returns the number
    of rests removed."""
    n = 0
    for part in score.parts:
        for m in part.measures:
            seen = set()
            keep = []
            for e in m.events:
                if e.measure_rest:
                    if e.voice in seen:
                        n += 1
                        continue
                    seen.add(e.voice)
                keep.append(e)
            if len(keep) != len(m.events):
                m.events = keep
    return n


def drop_lone_graces(score, pages: set | None = None) -> int:
    """Voice of a measure made only of grace notes (nothing to ornament): these notes are
    removed; a measure left with nothing becomes a whole-measure rest. Returns the number of
    notes removed."""
    from .model import Event
    n = 0
    for part in score.parts:
        for m in part.measures:
            if not m.events or (pages is not None and (m.bbox is None or m.bbox.page not in pages)):
                continue
            lone = {v for v in {e.voice for e in m.events}
                    if all(e.grace for e in m.events if e.voice == v)}
            if not lone:
                continue
            gone = {e.id for e in m.events if e.voice in lone}
            m.events = [e for e in m.events if e.voice not in lone]
            n += len(gone)
            if m.directions:
                m.directions = [d for d in m.directions if d.event_id not in gone]
            if not m.events:
                m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
    return n


def pair_tremolos(score, pages=None) -> int:
    """Two-note tremolo read as two single-note tremolos (two half notes joined by strokes,
    without common stems): in a voice lasting exactly twice the measure, made of pairs of
    notes of the same value each carrying a tremolo, each pair becomes a two-note tremolo (the
    two half notes are together worth one half note). Returns the number of pairs formed."""
    from fractions import Fraction
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            if not any(e.tremolo for e in m.events):
                continue
            exp = score.expected_quarters(part, mi)
            for v in sorted({e.voice for e in m.events}):
                seq = [e for e in m.events if e.voice == v and not e.grace]
                # tremolo pair without its 2:1 value (removed by a rhythm rule so that the measure adds up):
                # two single-note tremolos (slashed stems taken for strokes between the notes), unless the
                # voice then lasts twice the measure (real pair, handled below)
                loose = [e for e in seq if e.tremolo_pair and not e.tuplet]
                if loose:
                    total = sum((e.quarters() for e in seq), Fraction(0))
                    if total != 2 * exp:
                        for e in loose:
                            e.tremolo_pair = ""
                            e.tremolo = e.tremolo or 1
                            n += 1
                    else:
                        for e in loose:
                            e.tremolo_pair = ""   # re-formed into pairs below
                if len(seq) < 2 or len(seq) % 2:
                    continue
                if any(e.is_rest or not e.tremolo or e.tremolo_pair or e.tuplet or e.measure_rest for e in seq):
                    continue
                total = sum((e.quarters() for e in seq), Fraction(0))
                if total != 2 * exp:
                    continue
                pairs = list(zip(seq[0::2], seq[1::2]))
                if any(a.duration_type != b.duration_type or a.dots != b.dots for a, b in pairs):
                    continue
                for a, b in pairs:
                    for x in (a, b):
                        x.tuplet = (2, 1)
                        x.beam_group = None
                    a.tremolo_pair, b.tremolo_pair = "start", "stop"
                    a.tremolo = b.tremolo = max(a.tremolo, b.tremolo)
                    n += 1
    return n


def drop_lone_voice_rests(score, pages=None) -> int:
    """Secondary voice made only of rests that do not fill the measure (an eighth rest or a half
    rest read alone in voice 2): they serve no purpose and made the measure count as wrong;
    removed. Returns the number of rests removed."""
    from .timing import voice_quarters
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if pages is not None and (m.bbox is None or m.bbox.page not in pages):
                continue
            voices = sorted({e.voice for e in m.events})
            if len(voices) < 2:
                continue
            exp = score.expected_quarters(part, mi)
            for v in voices:
                if v == min(voices):
                    continue
                evs = [e for e in m.events if e.voice == v]
                if not evs or not all(e.is_rest for e in evs) or any(e.measure_rest for e in evs):
                    continue
                if voice_quarters(m, v) == exp:
                    continue
                if not any(not e.is_rest for e in m.events if e.voice != v):
                    continue
                m.events = [e for e in m.events if e.voice != v]
                ids = {e.id for e in evs}
                first = next((e for e in m.events if not e.grace), None)
                for d in m.directions:
                    if d.event_id in ids and first is not None:
                        # marking attached to the rest: moved to the first note
                        d.event_id, d.voice = first.id, first.voice
                n += len(evs)
    return n
