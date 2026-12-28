"""Consistency rules of a full score, applied after assembly, once the instruments are known:

- clefs consistent with the instrument (viola: alto clef; bassoon: bass, tenor, treble…);
- notes outside the written range of the instrument ignored (except percussion,
  keyboards, harp);
- measure with a wrong rhythm: rhythm taken from another instrument whose attacks are
  aligned and whose measure is correct;
- articulations and dynamics shared between instruments of the same family playing the
  same rhythm;
- "a 2", "unis.": a single voice (doubled voices merged);
- key signature read as a rest at the start of a system: spurious rest removed.

Each rule can be disabled (PS_NO… variables) to measure its effect.
"""
from __future__ import annotations

import os
from fractions import Fraction

from . import dictionaries as dic
from .model import Clef, Direction, Pitch, attributes_once, forget_attributes, respell_measure
from .tones import _norm as _norm_key

# ----------------------------------------------------------------- connaissances
# written range (MIDI, notes as written in the part), fairly wide
RANGES = {
    "Piccolo": (60, 98), "Flute": (58, 99), "Alto Flute": (58, 96), "Oboe": (57, 94),
    "English Horn": (57, 92), "Bassoon": (33, 77), "Contrabassoon": (33, 72),
    "Piccolo Clarinet": (51, 96), "Clarinet": (50, 98), "Alto Clarinet": (50, 94),
    "Bass Clarinet": (36, 94), "Contrabass Clarinet": (36, 90),
    "Soprano Saxophone": (56, 94), "Alto Saxophone": (56, 94), "Tenor Saxophone": (56, 94),
    "Baritone Saxophone": (56, 94), "Bass Saxophone": (56, 92),
    "Horn": (40, 86), "Trumpet": (52, 89), "Cornet": (52, 89), "Flugelhorn": (52, 87),
    "Trombone": (36, 79), "Bass Trombone": (31, 74), "Euphonium": (36, 86), "Baritone Horn": (36, 86),
    "Tuba": (24, 82), "Violin": (55, 103), "Viola": (48, 91), "Cello": (36, 86), "Basso Continuo": (24, 76),
    "Double Bass": (28, 82), "Guitar": (50, 90), "Bass Guitar": (28, 72),
    "Mandolin": (55, 96), "Mandola": (55, 93),
    "Soprano": (57, 88), "Mezzo-soprano": (53, 84), "Contralto": (50, 81), "Tenor": (45, 79),
    "Baritone Voice": (40, 72), "Bass Voice": (36, 69),
    "Timpani": (36, 57),
}
# allowed clefs (code: sign + line); the treble 8vb clef counts as treble
CLEFS = {
    "Bassoon": {"F4", "C4", "G2"}, "Contrabassoon": {"F4", "C4"},
    "Bass Clarinet": {"G2", "F4"}, "Contrabass Clarinet": {"G2", "F4"},
    "Horn": {"G2", "F4"}, "Trombone": {"F4", "C4", "C3", "G2"}, "Bass Trombone": {"F4", "C4"},
    "Euphonium": {"F4", "C4", "G2"}, "Baritone Horn": {"F4", "G2"}, "Tuba": {"F4", "G2"},
    "Viola": {"C3", "G2"}, "Cello": {"F4", "C4", "G2"}, "Basso Continuo": {"F4", "C4"}, "Double Bass": {"F4", "C4", "G2"},
    "Bass Guitar": {"F4"}, "Mandola": {"G2", "C3"}, "Baritone Voice": {"F4", "G2"}, "Bass Voice": {"F4"},
    "Tenor": {"G2", "C4"}, "Timpani": {"F4"},
}
SKIP_FAMILIES = {"percussion", "keyboards"}
SKIP_NAMES = {"Harp", "Piano", "Celesta", "Organ", "Harpsichord", "Accordion"}
UNISON = {"a 2", "a2", "a 3", "a3", "unis.", "unis", "unisson", "unisono", "a due", "à 2"}
DIVISI = {"div.", "div", "divisi"}


def _entry(part):
    e = dic.entry_of(part.instrument)
    if e is None:
        e, _, _ = dic.match_instrument(part.instrument or part.name)
    return e


# pitched percussion checked anyway (range, clef)
PITCHED_PERC = {"Timpani"}


def _checked(part) -> bool:
    e = _entry(part)
    if e is None or part.staff_lines == 1:
        return False
    if e.get("name") in PITCHED_PERC:
        return True
    return e.get("family") not in SKIP_FAMILIES and e.get("name") not in SKIP_NAMES


def _clef_code(c: Clef) -> str:
    return f"{c.sign}{c.line}"


def _default_clef(e) -> Clef:
    c = (e.get("clef") or "G")
    if c == "F":
        return Clef("F", 4)
    if c.startswith("C") and len(c) == 2:
        return Clef("C", int(c[1]))
    return Clef("G", 2)


# ----------------------------------------------------------------- clefs
def fix_clefs(score) -> int:
    """Clef incompatible with the instrument (alto clef on a flute…): replaced by the usual clef
    of the instrument, the notes keeping their position on the staff."""
    n = 0
    for part in score.parts:
        if not _checked(part):
            continue
        e = _entry(part)
        allowed = CLEFS.get(e["name"], {_clef_code(_default_clef(e))})
        cur_shift = 0
        for mi, m in enumerate(part.measures):
            if m.clef is not None:
                if m.clef.sign == "percussion" and part.staff_lines == 5 and not os.environ.get("PS_NOPERCCLEF"):
                    # percussion clef on a pitched instrument: old C clef (two thick bars and two
                    # hooks), read as two bars
                    new = next((Clef("C", ln) for ln in (4, 3, 1) if f"C{ln}" in allowed), _default_clef(e))
                    cur_shift = new.bottom_line_diatonic() - m.clef.bottom_line_diatonic()
                    m.clef = new
                    n += 1
                elif m.clef.sign in "GFC" and _clef_code(m.clef) not in allowed:
                    new = _default_clef(e)
                    cur_shift = new.bottom_line_diatonic() - m.clef.bottom_line_diatonic()
                    m.clef = new
                    n += 1
                else:
                    cur_shift = 0
            if cur_shift:
                for ev in m.events:
                    for nt in ev.notes:
                        nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic() + cur_shift, nt.pitch.alter)
                respell_measure(score, part, mi)
    return n


# ----------------------------------------------------------------- tessiture
def part_range(part, margin: int = 2):
    """Written range (MIDI low, high) of the instrument of the part, or None."""
    if not _checked(part):
        return None
    rng = RANGES.get(_entry(part)["name"])
    if rng is None:
        return None
    return rng[0] - margin, rng[1] + margin


DOUBTFUL = 0.35  # beyond this share of out-of-range notes, the instrument is doubtful


def out_of_range_notes(score, margin: int = 2) -> list:
    """[(part, measure, event, note)] out of range (grace notes included).
    A part with many notes outside the range is not the instrument we think (misread name,
    other instrument): it is left aside."""
    out = []
    for pi, part in enumerate(score.parts):
        rng = part_range(part, margin)
        if rng is None:
            continue
        lo, hi = rng
        found, total = [], 0
        for mi, m in enumerate(part.measures):
            for ev in m.events:
                if ev.is_rest:
                    continue
                for nt in ev.notes:
                    total += 1
                    if not lo <= nt.pitch.midi() <= hi:
                        found.append((pi, mi, ev, nt))
        if found and len(found) > DOUBTFUL * total:
            continue
        out += found
    return out


def _octave_shift(nt, steps):
    nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic() + steps, nt.pitch.alter)


def fix_out_of_range(score, margin: int = 2) -> int:
    """Out-of-range notes: an out-of-range note comes from a reading error. In order:
    - note of a chord whose other notes are playable: removed;
    - grace note, or lone note in an overlong measure: sign read by mistake, removed;
    - whole measure shifted by one or two octaves (missed 8va, misread clef): the whole
      measure is brought back into the range if a single shift brings all its notes back;
    - isolated note: moved by one or two octaves, towards its neighbours, if that brings it
      back into the range.
    What remains is reported in the error list (score_checks: "range").
    score._range_seen: number of out-of-range notes found before correction (calibration
    first re-reads the page with other settings when there are any)."""
    from .timing import measure_quarters
    seen = len(out_of_range_notes(score, margin))
    score._range_seen = getattr(score, "_range_seen", 0) + seen
    if not seen:
        return 0
    n = 0
    concerned = {pi for pi, _, _, _ in out_of_range_notes(score, margin)}
    for pi_, part in enumerate(score.parts):
        rng = part_range(part, margin)
        if rng is None or pi_ not in concerned:
            continue
        lo, hi = rng
        ok = lambda nt: lo <= nt.pitch.midi() <= hi  # noqa: E731
        # playable pitches of the part, in order: neighbours of an isolated note
        seq = [(mi, ev) for mi, m in enumerate(part.measures) for ev in m.events
               if not ev.is_rest and ev.notes and not ev.grace]
        for mi, m in enumerate(part.measures):
            notes = [nt for ev in m.events if not ev.is_rest for nt in ev.notes]
            bad_all = [nt for nt in notes if not ok(nt)]
            if not bad_all:
                continue
            # whole measure shifted by one or two octaves
            if len(bad_all) >= 2 and len(bad_all) >= 0.5 * len(notes):
                for sh in (-7, 7, -14, 14):
                    if all(lo <= Pitch.from_diatonic(nt.pitch.diatonic() + sh, nt.pitch.alter).midi() <= hi
                           for nt in notes):
                        for nt in notes:
                            _octave_shift(nt, sh)
                        n += len(bad_all)
                        respell_measure(score, part, mi)
                        break
                else:
                    sh = None
                if sh is not None:
                    continue
            for ev in list(m.events):
                if ev.is_rest or not ev.notes:
                    continue
                bad = [nt for nt in ev.notes if not ok(nt)]
                if not bad:
                    continue
                if len(bad) < len(ev.notes):
                    ev.notes = [nt for nt in ev.notes if nt not in bad]
                    n += len(bad)
                    continue
                exp = score.expected_quarters(part, mi)
                if ev.grace or measure_quarters(m) > exp:
                    m.events.remove(ev)
                    n += 1
                    continue
                if not os.environ.get("PS_RANGEOCTAVE"):
                    # isolated out-of-range note: sign read by mistake as a note (trill, fermata, dynamic…),
                    # removed; a rest of the same duration keeps the beat count
                    ev.kind, ev.notes = "rest", []
                    for a in ("tie_start", "tie_stop"):
                        if hasattr(ev, a):
                            setattr(ev, a, False)
                    ev.slur_start = ev.slur_stop = 0
                    ev.tremolo, ev.tremolo_pair, ev.trill, ev.short_trill = 0, "", False, False
                    n += 1
                    if not any(not x.is_rest for x in m.events):
                        # no note left: whole-measure rest
                        r_ = next(x for x in m.events if x.is_rest)
                        r_.duration_type, r_.dots, r_.tuplet, r_.measure_rest = "whole", 0, None, True
                        r_.voice = 1
                        m.events = [r_]
                        break
                    continue
                # isolated note: the octave closest to its playable neighbours
                k = next((i for i, (_, x) in enumerate(seq) if x is ev), None)
                near = [x.notes[0].pitch.midi() for _, x in (seq[max(0, k - 3):k] + seq[k + 1:k + 4] if k is not None else [])
                        if all(ok(y) for y in x.notes)]
                ref = sorted(near)[len(near) // 2] if near else (lo + hi) / 2
                best = None
                for sh in (-7, 7, -14, 14):
                    cand = [Pitch.from_diatonic(nt.pitch.diatonic() + sh, nt.pitch.alter).midi() for nt in ev.notes]
                    if all(lo <= c <= hi for c in cand):
                        d = abs(cand[0] - ref)
                        if best is None or d < best[0]:
                            best = (d, sh)
                if best is not None:
                    for nt in ev.notes:
                        _octave_shift(nt, best[1])
                    n += len(ev.notes)
                    respell_measure(score, part, mi)
    return n


def drop_out_of_range(score, margin: int = 2) -> int:
    from .timing import measure_quarters
    n = 0
    for part in score.parts:
        if not _checked(part):
            continue
        rng = RANGES.get(_entry(part)["name"])
        if rng is None:
            continue
        lo, hi = rng[0] - margin, rng[1] + margin
        for mi, m in enumerate(part.measures):
            for ev in list(m.events):
                if ev.is_rest or not ev.notes:
                    continue
                bad = [nt for nt in ev.notes if not lo <= nt.pitch.midi() <= hi]
                if not bad:
                    continue
                if len(bad) < len(ev.notes):
                    ev.notes = [nt for nt in ev.notes if nt not in bad]
                    n += len(bad)
                    continue
                # lone out-of-range note: sign read as a note (text, digit…) if the measure is too long;
                # otherwise it is kept (pitch to check)
                exp = score.expected_quarters(part, mi)
                if measure_quarters(m) > exp and not ev.grace:
                    m.events.remove(ev)
                    n += 1
                elif ev.grace:
                    m.events.remove(ev)
                    n += 1
    return n


# ----------------------------------------------------------------- rythme
def _x(e):
    bb = e.bbox or next((nt.bbox for nt in e.notes if nt.bbox is not None), None)
    return None if bb is None else bb.x + bb.w / 2


def _seq(m, voice=1):
    return [e for e in m.voice_events(voice) if not e.grace]


def _match(ev, xs, eg, xg, tol):
    """Matches each reference event (eg) with the closest read event (ev), one to one, in order.
    Returns the list of ev indices, or None."""
    out, j = [], 0
    for b, xb in zip(eg, xg):
        best = None
        for i in range(j, len(ev)):
            d = abs(xs[i] - xb)
            if d <= tol and (best is None or d < best[0]):
                best = (d, i)
            if xs[i] > xb + tol:
                break
        if best is None:
            return None
        out.append(best[1])
        j = best[1] + 1
    return out


@attributes_once
def borrow_rhythms(score, only=None) -> int:
    """Wrong measure: another instrument on the same page plays at the same places (aligned
    attacks, same alternation of notes / rests) and its measure is correct: its rhythmic values
    (not its pitches) are taken. Signs read in excess (isolated whole note or rest, often in
    the 2nd voice, where no other instrument attacks) are deleted."""
    from .timing import voice_quarters
    n = 0
    parts = score.parts
    if len(parts) < 2:
        return 0
    n_meas = max(len(p.measures) for p in parts)
    for mi in range(n_meas):
        if only is not None and mi not in only:
            continue
        ok, bad = [], []
        for pi, p in enumerate(parts):
            if mi >= len(p.measures):
                continue
            m = p.measures[mi]
            if not m.events or any(e.measure_rest for e in m.events):
                continue
            exp = score.expected_quarters(p, mi)
            vs = m.voices()
            if len(vs) == 1 and voice_quarters(m, vs[0]) == exp:
                ok.append((pi, m))
            elif len(vs) <= 2 and any(voice_quarters(m, v) != exp for v in vs):
                main = max(vs, key=lambda v: len(_seq(m, v)))
                if len(vs) == 2 and len(_seq(m, [v for v in vs if v != main][0])) > 2:
                    continue  # vraie 2e voix
                bad.append((pi, m, exp, main))
        for pi, m, exp, main in bad:
            ev = sorted((e for e in m.events if not e.grace), key=lambda e: _x(e) or 0)
            xs = [_x(e) for e in ev]
            if None in xs or m.bbox is None:
                continue
            tol = max(6.0, 0.035 * m.bbox.w)
            fam = (_entry(parts[pi]) or {}).get("family")
            refs = [(pj, mg) for pj, mg in ok if mg.bbox is not None and mg.bbox.page == m.bbox.page]
            attacks = [x for _, mg in refs for x in (_x(e) for e in _seq(mg, mg.voices()[0])) if x is not None]
            best = None
            for pj, mg in refs:
                eg = _seq(mg, mg.voices()[0])
                if len(eg) > len(ev) or len(ev) - len(eg) > 2:
                    continue
                xg = [_x(e) for e in eg]
                if None in xg:
                    continue
                idx = _match(ev, xs, eg, xg, tol)
                if idx is None and len(ev) == len(eg) and not os.environ.get("PS_NOBORROWSEQ") \
                        and [e.is_rest for e in ev] == [e.is_rest for e in eg] \
                        and all(abs(a - b) <= 1.5 * tol for a, b, e in zip(xs, xg, eg) if not e.is_rest) \
                        and all(abs(a - b) <= 4 * tol for a, b in zip(xs, xg)):
                    # same sequence of notes and rests, aligned notes: the place of a rest (estimated after
                    # the HOMR re-read) may deviate more
                    idx = list(range(len(ev)))
                if idx is None:
                    continue
                mt = [ev[i] for i in idx]
                if any(a.is_rest != b.is_rest for a, b in zip(mt, eg)):
                    continue
                # an open notehead (half, whole) does not become filled, nor the reverse
                if any(not a.is_rest and (a.duration_type in HOLLOW) != (b.duration_type in HOLLOW)
                       for a, b in zip(mt, eg)):
                    continue
                extra = [ev[i] for i in range(len(ev)) if i not in set(idx)]
                # an extra sign falls on no attack of the other instruments
                if any(min((abs(_x(e) - x) for x in attacks), default=1e9) <= tol for e in extra):
                    continue
                if any(len(e.notes) > 1 for e in extra):
                    continue
                if sum((e.quarters() for e in eg), Fraction(0)) != exp:
                    continue
                score_ = (len(extra), 0 if (_entry(parts[pj]) or {}).get("family") == fam else 1,
                          max((abs(xs[i] - b) for i, b in zip(idx, xg)), default=0))
                if best is None or score_ < best[0]:
                    best = (score_, eg, mt, extra)
            if best is None:
                continue
            _, eg, mt, extra = best
            for a, b in zip(mt, eg):
                a.duration_type, a.dots, a.tuplet = b.duration_type, b.dots, b.tuplet
                a.voice = main
            for e in extra:
                m.events.remove(e)
            n += 1
    return n


# ----------------------------------------------------------------- articulations, dynamics
HOLLOW = {"half", "whole", "breve"}
ARTS = ("staccato", "accent", "tenuto", "marcato", "staccatissimo")


@attributes_once
def share_marks(score, only=None) -> int:
    """Same family, same rhythm, same measure: articulations and dynamics shared.
    only: indices of the measures to process (all by default)."""
    from .timing import voice_quarters
    n = 0
    parts = score.parts
    n_meas = max((len(p.measures) for p in parts), default=0)
    fams = [(_entry(p) or {}).get("family") for p in parts]
    for mi in range(n_meas):
        if only is not None and mi not in only:
            continue
        groups: dict = {}
        for pi, p in enumerate(parts):
            if mi >= len(p.measures) or fams[pi] in (None, "percussion") or p.staff_lines == 1:
                continue
            m = p.measures[mi]
            if not m.events or any(e.measure_rest for e in m.events) or len(m.voices()) != 1:
                continue
            if voice_quarters(m, m.voices()[0]) != score.expected_quarters(p, mi):
                continue
            seq = _seq(m, m.voices()[0])
            if sum(1 for e in seq if not e.is_rest) < 2:
                continue
            key = (fams[pi], m.bbox.page if m.bbox is not None else None,
                   tuple((e.is_rest, e.duration_type, e.dots, e.tuplet) for e in seq))
            groups.setdefault(key, []).append((p, m, seq))
        for members in groups.values():
            if len(members) < 2:
                continue
            # articulations: union, note by note
            for k in range(len(members[0][2])):
                evs = [mem[2][k] for mem in members]
                if evs[0].is_rest:
                    continue
                for a in ARTS:
                    if any(getattr(e, a) for e in evs):
                        for e in evs:
                            if not getattr(e, a):
                                setattr(e, a, True)
                                n += 1
            # dynamics: that of one instrument copied to those that have none at that place ("dynamics" rule,
            # more general, when it is active)
            if "dynamics" not in DISABLED and not os.environ.get("PS_NODYNSHARE"):
                continue
            for k in range(len(members[0][2])):
                found = None
                for p, m, seq in members:
                    dyn = [d for d in m.directions if d.kind == "dynamic" and d.event_id == seq[k].id]
                    if dyn:
                        found = dyn[0]
                        break
                if found is None:
                    continue
                for p, m, seq in members:
                    if any(d.kind == "dynamic" and d.event_id == seq[k].id for d in m.directions):
                        continue
                    if any(d.kind == "dynamic" for d in m.directions
                           if d.event_id in {e.id for e in seq[max(0, k - 1):k + 2]}):
                        continue  # another dynamic very close: not doubled
                    m.directions.append(Direction(kind="dynamic", value=found.value, placement=found.placement,
                                                  event_id=seq[k].id, voice=seq[k].voice))
                    n += 1
    return n


# ----------------------------------------------------------------- a 2 / unis. / div.
def apply_unison(score) -> int:
    """Under "a 2" or "unis.", the staff has only one voice: the events of the 2nd voice that
    double the 1st (same time, same duration) are merged into it. "div." ends the unison."""
    n = 0
    for part in score.parts:
        unison = False
        for m in part.measures:
            for d in m.directions:
                v = (d.value or "").strip().lower()
                if d.kind in ("technique", "text"):
                    if v in UNISON:
                        unison = True
                    elif v in DIVISI:
                        unison = False
            if not unison or len(m.voices()) < 2:
                continue
            v1, others = m.voices()[0], m.voices()[1:]
            t = Fraction(0)
            on1 = {}
            for e in m.voice_events(v1):
                on1[t] = e
                t += e.quarters()
            for v in others:
                t = Fraction(0)
                for e in list(m.voice_events(v)):
                    tgt = on1.get(t)
                    q = e.quarters()
                    if tgt is not None and tgt.quarters() == q and not tgt.is_rest:
                        if not e.is_rest:
                            have = {(nt.pitch.step, nt.pitch.octave, nt.pitch.alter) for nt in tgt.notes}
                            for nt in e.notes:
                                if (nt.pitch.step, nt.pitch.octave, nt.pitch.alter) not in have:
                                    tgt.notes.append(nt)
                        m.events.remove(e)
                        n += 1
                    t += q
            if not any(e.voice != v1 for e in m.events):
                for e in m.events:
                    e.voice = 1
    return n


# ----------------------------------------------------------------- key signature read as a rest
@attributes_once
def drop_key_rests(score) -> int:
    """System start whose key signature was not read (the majority of staves corrected it): the
    sharps or flats of the key signature were read as duration signs (rest, or half notehead
    for a flat). The first signs of the measure, very close to its start, are removed if,
    without them, the measure becomes correct."""
    from .timing import measure_quarters
    n = 0
    for part in score.parts:
        if not _checked(part):
            continue
        for mi, m in enumerate(part.measures):
            if not (getattr(m, "new_system", False) or mi == 0) or m.bbox is None:
                continue
            read = getattr(m, "_read_key", None)
            _, key, _ = score.attributes_at(part, mi)
            if read == key or not key:
                continue
            exp = score.expected_quarters(part, mi)
            q = measure_quarters(m)
            if q <= exp:
                continue
            seq = [e for e in m.events if not e.grace]
            limit = m.bbox.x + 0.18 * m.bbox.w
            drop = []
            for e in seq[:3]:
                x = _x(e)
                if x is None or x > limit or e.measure_rest:
                    break
                drop.append(e)
                rest = [o for o in m.events if o not in drop]
                saved = m.events
                m.events = rest
                ok = measure_quarters(m) == exp
                m.events = saved
                if ok:
                    for d in drop:
                        m.events.remove(d)
                    n += len(drop)
                    break
    return n


# ----------------------------------------------------------------- slurs, hairpins
def _empty(m) -> bool:
    return not any(not e.is_rest for e in m.events)


def drop_empty_spanners(score) -> int:
    """A phrasing slur or a hairpin does not pass over an empty measure (rests only): these are
    misattributed strokes (slur of another staff, text line…). A slur neither starts nor ends
    on a rest."""
    n = 0
    for p in score.parts:
        ms = p.measures
        empty = [_empty(m) for m in ms]

        def spans_empty(a, b):
            return any(empty[k] for k in range(min(a, b) + 1, max(a, b)))

        for v in {e.voice for m in ms for e in m.events}:
            # same pairing as the MusicXML export (grace notes included)
            seq = [(mi, e) for mi, m in enumerate(ms) for e in m.events if e.voice == v]
            stack = []
            for mi, e in seq:
                for _ in range(e.slur_stop):
                    if not stack:
                        break
                    ma, a = stack.pop()
                    if spans_empty(ma, mi) or a.is_rest or e.is_rest:
                        a.slur_start -= 1
                        e.slur_stop -= 1
                        n += 1
                stack += [(mi, e)] * e.slur_start
        # hairpins: start (crescendo / diminuendo) then end (stop), in order
        pos = {}
        for mi, m in enumerate(ms):
            for k, e in enumerate(m.events):
                pos[e.id] = (mi, k)
        wedges = []
        for mi, m in enumerate(ms):
            for dr in m.directions:
                if dr.kind == "wedge":
                    mk = pos.get(dr.event_id, (mi, -1 if not dr.after else 10 ** 6))
                    wedges.append((mk[0], mk[1] + (0.5 if dr.after else 0), m, dr))
        wedges.sort(key=lambda t: (t[0], t[1]))
        open_ = None
        for mi, _, m, dr in wedges:
            if dr.value != "stop":
                open_ = (mi, m, dr)
                continue
            if open_ is None:
                continue
            ma, m0, d0 = open_
            open_ = None
            if spans_empty(ma, mi) or empty[ma]:
                if d0 in m0.directions:
                    m0.directions.remove(d0)
                if dr in m.directions:
                    m.directions.remove(dr)
                n += 1
    return n


# ----------------------------------------------------------------- grace notes, dynamics
GRACE_FIX = {"whole": "eighth", "half": "eighth", "64th": "32nd", "128th": "32nd"}


def fix_grace_durations(score) -> int:
    """Slashed grace notes: almost always eighths or sixteenths, more rarely thirty-seconds or
    quarters, never other values (nor dotted)."""
    n = 0
    for part in score.parts:
        for m in part.measures:
            for e in m.events:
                if not (e.grace and e.grace_slash):
                    continue
                new = GRACE_FIX.get(e.duration_type)
                if new or e.dots:
                    e.duration_type = new or e.duration_type
                    e.dots = 0
                    n += 1
    return n


def move_dynamics_off_rests(score, reach: int = 4) -> int:
    """No dynamic under a rest: it goes to the next note of the part (same voice preferably,
    within the following "reach" measures), otherwise it is removed."""
    n = 0
    for part in score.parts:
        ms = part.measures
        where = {}
        for mi, m in enumerate(ms):
            for k, e in enumerate(m.events):
                where[e.id] = (mi, k, e)
        for mi, m in enumerate(ms):
            for d in list(m.directions):
                if d.kind != "dynamic" or not d.event_id or d.event_id not in where:
                    continue
                _, k, ev = where[d.event_id]
                if not ev.is_rest:
                    continue
                target = None
                for mj in range(mi, min(len(ms), mi + reach + 1)):
                    cands = [e for i, e in enumerate(ms[mj].events)
                             if not e.is_rest and not e.grace and (mj > mi or i > k)]
                    same = [e for e in cands if e.voice == ev.voice]
                    pick = (same or cands)
                    if pick:
                        # first note in time (the order of events follows the voices)
                        target = (mj, pick[0])
                        break
                m.directions.remove(d)
                n += 1
                if target is None and not os.environ.get("PS_NODYNBACK"):
                    # no note afterwards (end of hairpin under the rests, "> pp"): the dynamic stays after the
                    # preceding note
                    for mj in range(mi, max(-1, mi - 2), -1):
                        cands = [e for i, e in enumerate(ms[mj].events)
                                 if not e.is_rest and not e.grace and (mj < mi or i < k)]
                        same = [e for e in cands if e.voice == ev.voice]
                        if same or cands:
                            te = (same or cands)[-1]
                            if not any(x.kind == "dynamic" and x.event_id == te.id and x.after
                                       for x in ms[mj].directions):
                                d.event_id, d.voice, d.after = te.id, te.voice, True
                                ms[mj].directions.append(d)
                            break
                    continue
                if target is None:
                    continue
                mj, te = target
                if any(x.kind == "dynamic" and x.event_id == te.id for x in ms[mj].directions):
                    continue  # the note already has its dynamic
                d.event_id, d.voice, d.after = te.id, te.voice, False
                ms[mj].directions.append(d)
    return n


RULES = [("clefs", "Corriger les clés impossibles pour l'instrument", "PS_NOCLEFRULE"),
         ("key_signature", "Retirer les silences lus à la place d'une armure", "PS_NOKEYREST"),
         ("range", "Ramener dans la tessiture les notes impossibles pour l'instrument", "PS_NORANGE"),
         ("grace_notes", "Corriger la durée des petites notes barrées", "PS_NOGRACEFIX"),
         ("dynamics_under_rest", "Déplacer les nuances lues sous un silence", "PS_NODYNREST"),
         ("rest_voices", "Supprimer une voix fausse faite seulement de silences", "PS_NORESTVOICE"),
         ("rhythm", "Reprendre le rythme d'un instrument qui joue la même chose", "PS_NOBORROW"),
         ("unison", "Fondre en une voix les passages « a 2 » / « unis. »", "PS_NOUNISON"),
         ("articulations", "Compléter les articulations au sein d'une famille", "PS_NOSHAREMARKS"),
         ("key_changes", "Appliquer un changement d'armure à tous les instruments", "PS_NOKEYCHANGERULE"),
         ("slurs", "Supprimer les liaisons et soufflets au-dessus de mesures vides", "PS_NOEMPTYSPAN"),
         ("accidentals", "Harmoniser les altérations d'une même note entre les parties", "PS_NOACCRULE"),
         ("dynamics", "Recopier les nuances entre parties au même rythme", "PS_NODYNSHARE"),
         ("chords", "Regrouper en accord les rondes lues à la suite", "PS_NOWHOLECHORD"),
         ("cues", "Repérer les répliques (mesures en petites notes)", "PS_NOCUE"),
         ("beams", "Uniformiser les ligatures des rythmes identiques", "PS_NOCOMMONBEAMS")]
# explanation displayed in the preferences (what the rule does, when it applies)
RULE_HELP = {
    "clefs": "Une clé qui n'existe pas pour l'instrument (clé d'ut 3e sur une flûte, clé de fa sur un "
            "violon…) vient d'une erreur de lecture : elle est remplacée par la clé habituelle de l'instrument. "
            "Les notes gardent leur place sur la portée, donc leur hauteur est recalculée.",
    "key_signature": "En début de système, quand la plupart des portées ont une armure et pas celle-ci, ses dièses ou "
              "bémols ont souvent été lus comme des silences ou des têtes de note. Ces premiers signes, collés au "
              "début de la mesure, sont retirés si la mesure devient alors juste.",
    "range": "Une note que l'instrument ne peut pas jouer est presque toujours une erreur : note d'accord en "
                 "trop retirée, mesure entière décalée d'une ou deux octaves (8va manqué, clé mal lue) ramenée, "
                 "note isolée rapprochée de ses voisines. Ce qui ne peut être corrigé est signalé dans les mesures "
                 "à corriger. S'applique aussi aux parties séparées.",
    "grace_notes": "Les petites notes barrées (acciaccatures) sont presque toujours des croches ou des doubles "
                     "croches, rarement des triples croches ou des noires, jamais pointées : une autre valeur lue "
                     "est ramenée à la plus proche de ces durées. S'applique aussi aux parties séparées.",
    "dynamics_under_rest": "Une nuance placée sous un silence concerne la note qui suit : elle est déplacée sur "
                            "la note suivante de la partie (dans les 4 mesures), sinon supprimée. S'applique aussi "
                            "aux parties séparées.",
    "rest_voices": "Dans une mesure à plusieurs voix, une voix (2e, 3e ou 4e) qui ne contient que des silences "
                   "et dont la durée est fausse vient en général de signes lus en trop (silences, taches) : ses "
                   "silences sont supprimés. Une voix juste, ou qui contient une note, est gardée. S'applique "
                   "aussi aux parties séparées.",
    "rhythm": "Mesure fausse (durée incorrecte) alors qu'un autre instrument de la même page attaque aux mêmes "
              "endroits avec une mesure juste : ses valeurs rythmiques sont reprises (les hauteurs lues sont "
              "gardées). Les signes isolés lus en trop, là où personne n'attaque, sont supprimés.",
    "unison": "Sous « a 2 » ou « unis. », la portée ne porte qu'une voix : les notes de la 2e voix qui doublent "
               "exactement la 1re (même instant, même durée) sont fusionnées. « div. » met fin à l'unisson.",
    "articulations": "Dans une même famille (bois, cuivres, cordes), deux instruments qui jouent le même rythme dans la "
              "même mesure ont en général les mêmes articulations : celles lues sur l'un sont ajoutées à l'autre. "
              "Les percussions ne sont pas concernées.",
    "key_changes": "Un changement d'armure en cours de morceau vaut pour tout l'orchestre (avec le même "
                            "écart pour les instruments transpositeurs) : lu sur la majorité des portées, il est "
                            "ajouté aux autres ; lu sur une seule, il est ignoré, sauf s'il accompagne un "
                            "changement d'instrument (« prendre », « muta in »…).",
    "slurs": "Une liaison de phrasé ou un soufflet ne passe pas au-dessus d'une mesure qui ne contient que des "
                "silences, et une liaison ne commence ni ne finit sur un silence : ce sont des traits attribués à "
                "la mauvaise portée (ou une ligne de texte), ils sont supprimés. S'applique aussi aux parties "
                "séparées.",
    "accidentals": "Une même note jouée au même moment par plusieurs parties (même degré en sons réels, à "
                   "l'unisson ou à l'octave) a la même altération partout : la majorité l'emporte. En cas "
                   "d'égalité rien n'est changé, la mesure est signalée. Une autre écriture du même son (fa♯ / "
                   "sol♭) n'est pas corrigée.",
    "dynamics": "Deux parties qui jouent le même rythme dans une mesure ont en général la même nuance : celle lue "
               "dans l'une est recopiée au même endroit dans l'autre. Pas de recopie si l'une des deux n'a pas "
               "joué à la mesure précédente (entrée séparée, nuance possiblement différente).",
    "chords": "Des notes qui durent chacune toute la mesure (rondes d'un accord légèrement décalées) lues à la "
               "suite dans une même voix sont réunies en un accord. S'applique aussi aux parties séparées.",
    "cues": "Partie séparée : une mesure dont les têtes de note sont nettement plus petites que dans le reste "
                 "de la partie est une réplique (notes d'un autre instrument, à ne pas jouer) : elle est marquée "
                 "en petites notes.",
    "beams": "Quand le même rythme revient dans plusieurs mesures, le groupement de ligatures le plus "
                 "fréquent est appliqué partout (les ligatures mal lues sont ainsi corrigées). S'applique aussi "
                 "aux parties séparées.",
}
GENERAL = {"slurs", "chords", "cues", "range", "grace_notes",
           "dynamics_under_rest", "rest_voices", "beams"}  # also for separate parts
DISABLED: set = set()  # preferences: disabled rules (keys of RULES)


# ------------------------------------------------------------ ligatures majoritaires
@attributes_once
def common_beams(score, min_count: int = 2) -> int:
    """Same rhythm in several measures (all parts of a full score, or of a separate part): the
    most frequent beam grouping applies everywhere. A voice is compared with a voice: same
    time signature, same sequence of figures (dots, tuplets, rests, grace notes). A grouping
    more frequent than each of the others is needed, present at least min_count times.
    Returns the number of voices regrouped."""
    from collections import Counter
    from .model import TYPE_BEAMS, new_id

    def beamable(e):
        return not e.grace and not e.is_rest and not e.measure_rest and e.duration_type in TYPE_BEAMS

    seqs: dict = {}
    for part in score.parts:
        if part.staff_lines == 1:
            continue  # one-line percussion: its own groupings
        for mi, m in enumerate(part.measures):
            if not m.events or m.multi_rest:
                continue
            try:
                tkey = tuple(score.attributes_at(part, mi)[2])
            except Exception:  # noqa: BLE001
                tkey = None
            for v in sorted({e.voice for e in m.events}):
                evs = [e for e in m.events if e.voice == v and not e.grace]
                if sum(1 for e in evs if beamable(e)) < 2:
                    continue
                rhythm = (tkey, tuple((e.duration_type, e.dots, e.tuplet, e.is_rest) for e in evs))
                ids, pat = {}, []
                for e in evs:
                    if beamable(e) and e.beam_group:
                        pat.append(ids.setdefault(e.beam_group, len(ids)))
                    else:
                        pat.append(None)
                # single-note group: no beam
                cnt = Counter(x for x in pat if x is not None)
                pat = tuple(x if x is not None and cnt[x] > 1 else None for x in pat)
                seqs.setdefault(rhythm, []).append((evs, pat))
    n = 0
    for rhythm, items in seqs.items():
        if len(items) < min_count + 1:
            continue
        freq = Counter(pat for _, pat in items).most_common()
        best, c = freq[0]
        if c < min_count or (len(freq) > 1 and freq[1][1] == c):
            continue  # tie: no dominant grouping
        for evs, pat in items:
            if pat == best:
                continue
            if not os.environ.get("PS_NOBEAMKEEP") and any(
                    g is None and p_ is not None for g, p_ in zip(best, pat)):
                # the majority grouping would take notes out of a beam read on the image: a beam read is a
                # strong clue (a misreading loses beams, it rarely invents them) — the voice is left as it is
                continue
            gids: dict = {}
            for e, g in zip(evs, best):
                if g is None:
                    if beamable(e):
                        e.beam_group = None
                else:
                    e.beam_group = gids.setdefault(g, new_id("b"))
            n += 1
    return n


@attributes_once
def drop_wrong_rest_voices(score) -> int:
    """Voice other than the first, made only of rests, whose duration is wrong (neither the
    duration of the measure nor that of the first voice, for a pickup): its rests are deleted.
    Returns the number of voices deleted."""
    from .timing import voice_quarters
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            vs = m.voices()
            if len(vs) < 2:
                continue
            exp = score.expected_quarters(part, mi)
            first = voice_quarters(m, vs[0])
            for v in vs[1:]:
                evs = m.voice_events(v)
                if not evs or any(not e.is_rest or e.measure_rest for e in evs):
                    continue
                q = voice_quarters(m, v)
                if q in (exp, first):
                    continue
                gone = {e.id for e in evs}
                m.events = [e for e in m.events if e.id not in gone]
                # markings that were attached to these rests: at the start of the measure
                for d in m.directions:
                    if d.event_id in gone:
                        d.event_id, d.voice = None, vs[0]
                n += 1
    return n


def apply_general(score) -> int:
    """Rules valid for any score (separate part included)."""
    from . import score_checks as SC
    fns = {"slurs": drop_empty_spanners, "chords": SC.merge_whole_chords, "cues": SC.mark_cues,
           "range": fix_out_of_range, "grace_notes": fix_grace_durations,
           "dynamics_under_rest": move_dynamics_off_rests, "rest_voices": drop_wrong_rest_voices,
           "beams": common_beams}
    n = 0
    for name, _, env in RULES:
        if name not in GENERAL or os.environ.get(env) or name in DISABLED:
            continue
        try:
            n += fns[name](score)
        except Exception:  # noqa: BLE001
            pass
    return n


def apply_all(score) -> dict:
    out = {}
    if os.environ.get("PS_NOCONDRULES"):
        return out
    from . import score_checks as SC
    fns = {"clefs": fix_clefs, "key_signature": drop_key_rests,
           "rhythm": borrow_rhythms, "unison": apply_unison, "articulations": share_marks,
           "key_changes": lambda sc: len(unify_key_changes(sc)),
           "accidentals": SC.unify_accidentals, "dynamics": SC.share_dynamics}
    for name, _, env in RULES:
        if name in GENERAL:
            continue  # apply_general
        if os.environ.get(env) or name in DISABLED:
            continue
        try:
            out[name] = fns[name](score)
        except Exception as ex:  # noqa: BLE001 — optional rules
            out[name] = f"erreur {type(ex).__name__}"
    return out


# ----------------------------------------------------------------- changements d'armure
_CHANGE_RX = None


def _instrument_change(score, part, mi) -> bool:
    """Instrument change indication ("to Picc.", "muta in", "prendre", instrument name) just
    before or at this measure."""
    import re
    global _CHANGE_RX
    if _CHANGE_RX is None:
        _CHANGE_RX = re.compile(r"\b(to|muta|prendre|prenez|prends|change[rz]?|take|nach|wechsel)\b", re.I)
    for k in (mi - 1, mi):
        if not (0 <= k < len(part.measures)):
            continue
        for d in part.measures[k].directions:
            if d.kind not in ("text", "technique") or not d.value:
                continue
            if _CHANGE_RX.search(d.value):
                return True
            e, _, _ = dic.match_instrument(d.value)
            if e is not None and e.get("name") != (_entry(part) or {}).get("name"):
                return True
    return False


def _shift(part, mi: int = 0) -> int:
    """Written key signature − concert key signature of the part at the measure (transposing
    instrument, key of the instrument in force)."""
    from .tones import shift_at
    return shift_at(part, mi)


def reattach_dynamics(score) -> int:
    """Dynamic read under a note but attached to the start of the measure (its note replaced after the attachment,
    reading by HOMR): attached to the note whose centre is nearest to its own, if it is not the first one and lies
    within 3 staff spaces. Returns the number of dynamics moved."""
    if os.environ.get("PS_NOREATTACHDYN"):
        return 0
    n = 0
    for p in score.parts:
        for m in p.measures:
            if not m.directions or m.bbox is None:
                continue
            evs = [e for e in m.events if e.bbox is not None and not getattr(e, "grace", False)
                   and e.bbox.page == m.bbox.page and e.bbox.w < 0.5 * m.bbox.w]
            if len(evs) < 2:
                continue
            sp = max(4.0, m.bbox.h / 4.0)
            for d in m.directions:
                if d.kind != "dynamic" or d.event_id or d.after or d.bbox is None or d.bbox.page != m.bbox.page:
                    continue
                x = d.bbox.x + d.bbox.w / 2
                e = min(evs, key=lambda e: abs(e.bbox.x + e.bbox.w / 2 - x))
                first = min(evs, key=lambda e: e.bbox.x)
                if e is first or abs(e.bbox.x + e.bbox.w / 2 - x) > 3 * sp:
                    continue
                d.event_id = e.id
                d.voice = getattr(e, "voice", d.voice)
                n += 1
    return n


@attributes_once
def unify_key_changes(score, only=None) -> list:
    """Full score: a key signature change applies to all instruments (the new concert key
    signature voted by the parts that change, written for each transposition). Read on a small minority of parts, it is a reading error: ignored,
    except for an instrument change. Read on at least 40% of the parts (and at least 2), it
    is carried over to the others. Returns the modified (part, measure)."""
    from collections import Counter
    from .tones import no_key_at
    if os.environ.get("PS_NOKEYCHANGERULE") or "key_changes" in DISABLED:
        return []
    if getattr(score, "kind", "") != "score" or len(score.parts) < 3:
        return []
    parts = score.parts
    pitched = [pi for pi, p in enumerate(parts)
               if p.staff_lines != 1 and p.measures
               and (score.attributes_at(p, 0)[0] is None or score.attributes_at(p, 0)[0].sign != "percussion")]
    if len(pitched) < 3:
        return []
    n_meas = max(len(p.measures) for p in parts)
    out = []
    for mi in range(1, n_meas):
        if only is not None and mi not in only:
            continue
        before, changes = {}, {}
        for pi in pitched:
            p = parts[pi]
            if mi >= len(p.measures):
                continue
            if p.measures[mi].tone or no_key_at(p, mi):
                continue   # change of key of the instrument, or written without a key signature: no vote
            old = score.attributes_at(p, mi - 1)[1] or 0
            before[pi] = old
            k = p.measures[mi].key
            if k is not None and k != old:
                changes[pi] = k - old
        if not changes:
            continue
        deltas = Counter(changes.values())
        d, nd = deltas.most_common(1)[0]
        # new concert key signature voted by the parts that change: it does not depend on the old key
        # signature of each part (a part that missed an earlier change would otherwise shift all the others)
        concerts = Counter(_norm_key(old + ch - _shift(parts[pi], mi)) for pi, ch in changes.items()
                           for old in (before[pi],))
        c, nc = concerts.most_common(1)[0]
        if max(nd, nc) >= 2 and len(changes) >= 0.4 * len(before):
            # real change: carried over to all parts (except those written without a key signature)
            keyed_old = [before[pi] for pi in changes if before[pi] != 0]
            for pi, old in before.items():
                want = _norm_key(c + _shift(parts[pi], mi)) if nc >= nd else _norm_key(old + d)
                if old == 0 and keyed_old and want != 0 and not any(
                        parts[pi].measures[j].key not in (None, 0) for j in range(mi)):
                    continue  # horn, timpani… without a key signature
                cur = parts[pi].measures[mi].key
                new_key = None if want == old else want
                if cur != new_key:
                    parts[pi].measures[mi].key = new_key
                    forget_attributes(parts[pi])
                    out.append((pi, mi))
        else:
            for pi in changes:
                if _instrument_change(score, parts[pi], mi):
                    continue
                parts[pi].measures[mi].key = None
                forget_attributes(parts[pi])
                out.append((pi, mi))
    return out


# ----------------------------------------------------------------- barlines
_BAR_KEYS = ("barline_right", "repeat_start", "repeat_end")


def unify_barlines(score) -> int:
    """All staves of a system have the same barlines: style of the final barline, repeats. Vote
    over the parts (a lone thick barline, reading of a double barline, counts as a double
    barline; final barline at the last measure)."""
    from collections import Counter
    if os.environ.get("PS_NOBARUNIFY") or len(score.parts) < 2:
        return 0
    parts = score.parts
    n_meas = max(len(p.measures) for p in parts)
    n = _drop_false_endings(score)
    for mi in range(n_meas):
        ms = [p.measures[mi] for p in parts if mi < len(p.measures)]
        if len(ms) < 2:
            continue
        last = mi == n_meas - 1
        styles = Counter("light-heavy" if (m.barline_right == "heavy" and last)
                         else "light-light" if m.barline_right == "heavy" else (m.barline_right or "regular")
                         for m in ms)
        best = max(styles, key=lambda st: (styles[st], st != "regular"))
        rs = sum(m.repeat_start for m in ms) * 2 >= len(ms)
        re_ = sum(m.repeat_end for m in ms) * 2 >= len(ms)
        for m in ms:
            if m.barline_right != best or m.repeat_start != rs or m.repeat_end != re_:
                m.barline_right, m.repeat_start, m.repeat_end = best, rs, re_
                n += 1
    return n


def _drop_false_endings(score) -> int:
    """Volta without a repeat: a 1st ending ends on a repeat barline (in at least one part);
    another ending follows a 1st ending. Otherwise it is a spurious reading (boxed rehearsal
    mark "17" read as "1"…): removed."""
    import re
    parts = score.parts
    rep_end = {mi for p in parts for mi, m in enumerate(p.measures) if m.repeat_end}
    firsts = set()
    n = 0
    for p in parts:
        for mi, m in enumerate(p.measures):
            if not m.ending:
                continue
            nums = {int(x) for x in re.findall(r"\d+", m.ending)}
            end = next((j for j in range(mi, min(len(p.measures), mi + 16)) if p.measures[j].ending_end), mi)
            span = set(range(mi, end + 1))
            if 1 in nums:
                ok = bool(span & rep_end) or bool({end + 1} & rep_end)
            else:
                ok = any(f < mi for f in firsts) or any(
                    q.measures[j].ending and "1" in q.measures[j].ending for q in parts
                    for j in range(max(0, mi - 16), mi) if j < len(q.measures))
            if ok:
                if 1 in nums:
                    firsts.add(mi)
                continue
            m.ending = ""
            for j in span:
                if j < len(p.measures):
                    p.measures[j].ending_end = ""
            n += 1
    return n


def after_reread(score, measures) -> list:
    """Rules re-applied after the re-read of wrong measures (HOMR), on the read measures: signs
    shared within a family, key signature changes. Returns the (part, measure) whose key
    signature changed."""
    if os.environ.get("PS_NOCONDRULES") or getattr(score, "kind", "") != "score":
        return []
    keys_ = []
    try:
        keys_ = unify_key_changes(score, only=measures)
    except Exception:  # noqa: BLE001
        keys_ = []
    if "articulations" not in DISABLED and not os.environ.get("PS_NOSHAREMARKS"):
        try:
            share_marks(score, only=measures)
        except Exception:  # noqa: BLE001
            pass
    if not os.environ.get("PS_NOBORROW") and not os.environ.get("PS_NOBORROWHOMR") and "rhythm" not in DISABLED:
        # measures re-read by HOMR still wrong: the rhythm of another instrument playing at the same places
        # (e.g. strings with the same rhythm, one misread rest)
        try:
            fixed = borrow_rhythms(score, only=measures)
            if fixed:
                score._borrowed_after = getattr(score, "_borrowed_after", 0) + fixed
        except Exception:  # noqa: BLE001
            pass
    return keys_
