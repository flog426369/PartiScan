"""Plausibility rules for phrasing slurs (applied when reading and when opening a project).

- A slur stops just before a crotchet rest, a half rest or a whole rest (a rest of a
  quarter note or longer): its end is placed on the last note before the rest.
- A slur does not span more than 8 measures: beyond that, it is removed (start read
  without an end, missed end…).
Slurs are followed voice by voice, in measure order.
"""
from __future__ import annotations

import os
from fractions import Fraction

MAX_MEASURES = 8
LONG_REST = Fraction(1)  # quarter rest or longer


def clean_slurs(score) -> int:
    """Applies the rules (phrasing slurs and ties); returns the number of slurs changed or
    removed."""
    if os.environ.get("PS_NOSLURRULES"):
        return 0
    n = clean_ties(score)
    for part in score.parts:
        voices = sorted({e.voice for m in part.measures for e in m.events})
        for v in voices:
            n += _clean_voice(part, v)
    return n


def _clean_voice(part, v) -> int:
    seq = []  # (measure index, event), in order
    for mi, m in enumerate(part.measures):
        for e in m.voice_events(v):
            seq.append((mi, e))  # grace notes included (appoggiatura slur)
    n = 0
    open_ = []  # open slurs: (start measure index, start event)
    last_note = None
    for mi, e in seq:
        if e.is_rest:
            if open_ and (e.measure_rest or e.quarters() >= LONG_REST):
                if last_note is not None and last_note[1] is not open_[-1][1]:
                    # end just before the rest
                    last_note[1].slur_stop += len(open_)
                else:
                    for _, s in open_:
                        s.slur_start = max(0, s.slur_start - 1)
                n += len(open_)
                open_ = []
            continue
        # ends read on this note
        stops = e.slur_stop
        while stops and open_:
            open_.pop()
            stops -= 1
        if stops:
            e.slur_stop -= stops  # end without a start: removed
            n += stops
        # liaisons trop longues
        keep = []
        for smi, s in open_:
            if mi - smi >= MAX_MEASURES:
                s.slur_start = max(0, s.slur_start - 1)
                n += 1
            else:
                keep.append((smi, s))
        open_ = keep
        for _ in range(e.slur_start):
            open_.append((mi, e))
        last_note = (mi, e)
    # slurs never closed
    for _, s in open_:
        s.slur_start = max(0, s.slur_start - 1)
        n += 1
    return n


def clean_ties(score) -> int:
    """Tie: the tied note is the next one in the same voice (grace notes excepted) and has the
    same pitch. Otherwise (a rest or another note in between, different pitch), the tie is
    removed; so is a tie end without a start."""
    n = 0
    for part in score.parts:
        voices = sorted({e.voice for m in part.measures for e in m.events})
        for v in voices:
            seq = [e for m in part.measures for e in m.voice_events(v) if not e.grace]
            for i, e in enumerate(seq):
                nxt = seq[i + 1] if i + 1 < len(seq) else None
                for note in e.notes:
                    if not note.tie_start:
                        continue
                    ok = nxt is not None and not nxt.is_rest and any(
                        x.pitch.diatonic() == note.pitch.diatonic() and x.pitch.alter == note.pitch.alter
                        for x in nxt.notes)
                    if not ok:
                        note.tie_start = False
                        n += 1
                # tie ends without a start on the previous note
                prev = seq[i - 1] if i > 0 else None
                for note in e.notes:
                    if note.tie_stop and not (prev is not None and any(
                            x.tie_start and x.pitch.diatonic() == note.pitch.diatonic() for x in prev.notes)):
                        note.tie_stop = False
                        n += 1
    return n
