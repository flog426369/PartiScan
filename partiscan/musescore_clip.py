"""Copy of the score to the clipboard in MuseScore's format ("application/musescore/stafflist",
the format MuseScore itself uses to copy and paste measures). In MuseScore, just select the
start measure and paste (Ctrl+V).

MuseScore only accepts the exact version number of its format ("4.70" for MuseScore
Studio 4.7…): the version is set in the preferences.

Copied content: notes, chords, rests, whole-measure rests, dots, tuplets, ties and slurs,
articulations (staccato, accent, marcato, tenuto, staccatissimo), fermata, trills,
tremolos, dynamics and texts. Clefs, key signatures and time signatures are not pasted by
MuseScore: the destination score must have the same ones."""
from __future__ import annotations

from fractions import Fraction
from xml.sax.saxutils import escape

from .model import STEP_SEMITONES, TYPE_QUARTERS, Score

MIME_MS4 = "application/musescore/stafflist"
MIME_MS3 = "application/mscore/stafflist"
VERSIONS = [  # (label, format version)
    ("MuseScore Studio 4.7", "4.70"), ("MuseScore Studio 4.6", "4.60"), ("MuseScore Studio 4.5", "4.50"),
    ("MuseScore 4.4", "4.40"), ("MuseScore 4.3", "4.30"), ("MuseScore 4.2", "4.20"), ("MuseScore 4.1", "4.10"),
    ("MuseScore 4.0", "4.00"), ("MuseScore 3.6", "3.02"),
]
DEFAULT_VERSION = "4.70"
_TPC = {"F": 13, "C": 14, "G": 15, "D": 16, "A": 17, "E": 18, "B": 19}
_TREM = {1: "r8", 2: "r16", 3: "r32", 4: "r64"}


def _frac(q: Fraction) -> str:
    """Duration in quarter notes → fraction of a whole note "n/d" (MuseScore convention)."""
    f = Fraction(q) / 4
    return f"{f.numerator}/{f.denominator}"


def _tpc(step: str, alter: int) -> int:
    return _TPC[step] + 7 * alter


def _location(frac_q: Fraction, voices: int = 0) -> str:
    inner = (f"<voices>{voices}</voices>" if voices else "") + (f"<fractions>{_frac(frac_q)}</fractions>"
                                                                 if frac_q else "")
    return f"<location>{inner}</location>" if inner else ""


def _written(e) -> Fraction:
    return TYPE_QUARTERS.get(e.duration_type, Fraction(1)) * (2 - Fraction(1, 2 ** e.dots))


def _part_total(score, part, n_meas: int) -> Fraction:
    return sum((score.expected_quarters(part, mi) for mi in range(min(n_meas, len(part.measures)))), Fraction(0))


def _voice_offsets(score, part) -> dict:
    """Start (in quarter notes) of the first note of each voice: MuseScore uses it to clear
    the destination ("makeGap") before pasting."""
    offs, pos = {}, Fraction(0)
    for mi, m in enumerate(part.measures):
        for v in sorted({e.voice for e in m.events}):
            offs.setdefault(v, pos)
        pos += score.expected_quarters(part, mi)
    return offs or {1: Fraction(0)}


def staff_list(score: Score, version: str = DEFAULT_VERSION, parts=None) -> str:
    ms3 = version.startswith("3")
    parts = list(range(len(score.parts))) if parts is None else list(parts)
    n_meas = max((len(score.parts[pi].measures) for pi in parts), default=0)
    totals = [_part_total(score, score.parts[pi], n_meas) for pi in parts]
    total = max(totals, default=Fraction(0))
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<StaffList version="{version}" tick="0/1" len="{_frac(total)}" staff="0" staves="{len(parts)}">']
    # MuseScore's reader keeps the current position from one staff to the next: each following staff starts by
    # going back to the beginning.
    prev_end = Fraction(0)
    for k, pi in enumerate(parts):
        part = score.parts[pi]
        out.append(f'<Staff id="{k}">')
        if part.transpose_chromatic:
            out.append(f"<transposeChromatic>{part.transpose_chromatic}</transposeChromatic>")
        if part.transpose_diatonic:
            out.append(f"<transposeDiatonic>{part.transpose_diatonic}</transposeDiatonic>")
        offs = _voice_offsets(score, part)
        out.append("<voiceOffset>" + "".join(
            f'<voice id="{v - 1}">{int(offs[v] * 480)}</voice>' for v in sorted(offs) if 1 <= v <= 4)
            + "</voiceOffset>")
        if prev_end:
            out.append(_location(-prev_end))
        out += _part_body(score, part, ms3, n_meas)
        out.append("</Staff>")
        prev_end = totals[k]
    out.append("</StaffList>")
    return "\n".join(out)


def _ties_and_slurs(part, skip=frozenset()):
    """Distances (in quarter notes) of the ties: {(note id, 'tie_next')…} and slurs per event."""
    tie_next, tie_prev = {}, {}
    slur_next, slur_prev = {}, {}
    for v in sorted({e.voice for m in part.measures for e in m.events}):
        seq = []
        pos = Fraction(0)
        for mi, m in enumerate(part.measures):
            evs = [e for e in m.events if e.voice == v]
            start = pos
            for e in evs:
                if e.id not in skip:
                    seq.append((start, e))
                start += e.quarters() if not e.measure_rest else Fraction(0)
            pos += _measure_len(part, m, mi)
        # ties: next note with the same pitch
        for i, (t, e) in enumerate(seq):
            for n in e.notes:
                if n.tie_start and i + 1 < len(seq):
                    t2, e2 = seq[i + 1]
                    m2 = next((x for x in e2.notes if x.pitch.midi() == n.pitch.midi()), None)
                    if m2 is not None:
                        tie_next[n.id] = t2 - t
                        tie_prev[m2.id] = t - t2
        # slurs: start / end stack
        stack = []
        for t, e in seq:
            for _ in range(e.slur_stop):
                if stack:
                    t0, e0 = stack.pop()
                    slur_next.setdefault(e0.id, []).append(t - t0)
                    slur_prev.setdefault(e.id, []).append(t0 - t)
            for _ in range(e.slur_start):
                stack.append((t, e))
    return tie_next, tie_prev, slur_next, slur_prev


_SCORE_REF = [None]


def _measure_len(part, m, mi) -> Fraction:
    sc = _SCORE_REF[0]
    return sc.expected_quarters(part, mi) if sc is not None else Fraction(4)


def _part_body(score, part, ms3: bool, n_meas: int | None = None) -> list[str]:
    out, skipped = _part_body_pass(score, part, ms3, n_meas, frozenset())
    if skipped:  # slurs recomputed without the discarded notes
        out, _ = _part_body_pass(score, part, ms3, n_meas, frozenset(skipped))
    return out


def _part_body_pass(score, part, ms3, n_meas, skip):
    _SCORE_REF[0] = score
    tie_next, tie_prev, slur_next, slur_prev = _ties_and_slurs(part, skip)
    out, skipped = [], set()
    for mi, m in enumerate(part.measures[:n_meas] if n_meas else part.measures):
        mlen = score.expected_quarters(part, mi)
        voices = sorted({e.voice for e in m.events}) or [1]
        dirs = {}
        for d in m.directions:
            dirs.setdefault(d.event_id, []).append(d)
        cur_voice = 1
        for vi, v in enumerate(voices):
            if vi > 0:
                out.append(_location(-mlen, v - cur_voice))
            elif v != cur_voice:
                out.append(_location(Fraction(0), v - cur_voice))
            cur_voice = v
            evs = m.voice_events(v)
            if vi == 0:
                out += _directions(dirs.get(None, []))
            length = Fraction(0)
            full = False
            i = 0
            while i < len(evs):
                e = evs[i]
                if e.tuplet and not e.measure_rest:
                    a, n = e.tuplet
                    unit = e.tuplet_base or e.duration_type
                    base = TYPE_QUARTERS.get(unit, Fraction(1))
                    group, acc = [], Fraction(0)
                    while i < len(evs) and evs[i].tuplet == e.tuplet and acc < a * base:
                        group.append(evs[i])
                        acc += _written(evs[i])
                        i += 1
                    glen = sum((g.quarters() for g in group), Fraction(0))
                    if full or length + glen > mlen:
                        full = True
                        skipped.update(g.id for g in group)
                        continue  # overfull measure: MuseScore would crash on overlapping notes
                    out.append(f"<Tuplet><normalNotes>{n}</normalNotes><actualNotes>{a}</actualNotes>"
                               f"<baseNote>{unit}</baseNote><Number><style>tuplet</style>"
                               f"<text>{a}</text></Number></Tuplet>")
                    for g in group:
                        out += _directions(dirs.get(g.id, []) + [d for nn in g.notes for d in dirs.get(nn.id, [])])
                        out += _chord_rest(g, mlen, ms3, part, tie_next, tie_prev, slur_next, slur_prev)
                        length += g.quarters()
                    out.append("<endTuplet/>")
                    continue
                elen = mlen if e.measure_rest else e.quarters()
                if full or length + elen > mlen or (e.measure_rest and length):
                    full = True
                    skipped.add(e.id)
                    i += 1
                    continue  # never overflows the measure
                out += _directions(dirs.get(e.id, []) + [d for nn in e.notes for d in dirs.get(nn.id, [])])
                out += _chord_rest(e, mlen, ms3, part, tie_next, tie_prev, slur_next, slur_prev)
                length += elen
                i += 1
            if not evs:
                out.append(f"<Rest><durationType>measure</durationType><duration>{_frac(mlen)}</duration></Rest>")
                length = mlen
            if length < mlen:
                out.append(_location(mlen - length))  # incomplete measure: advance up to the barline
        if cur_voice != 1:
            out.append(_location(Fraction(0), 1 - cur_voice))
    return [x for x in out if x], skipped


def _directions(dirs) -> list[str]:
    out = []
    for d in dirs:
        if d.kind == "dynamic":
            out.append(f"<Dynamic><subtype>{escape(d.value)}</subtype></Dynamic>")
        elif d.kind in ("text", "technique", "dyntext", "tempo"):
            out.append(f"<StaffText><text>{escape(d.value)}</text></StaffText>")
    return out


def _spanner(kind: str, nxt=None, prv=None) -> str:
    if nxt is not None:
        return (f'<Spanner type="{kind}"><{kind}></{kind}><next>{_location(nxt)}</next></Spanner>')
    return f'<Spanner type="{kind}"><prev>{_location(prv)}</prev></Spanner>'


def _chord_rest(e, mlen, ms3, part, tie_next, tie_prev, slur_next, slur_prev) -> list[str]:
    out = []
    if e.fermata:
        out.append("<Fermata><subtype>fermataAbove</subtype></Fermata>")
    if e.is_rest:
        if e.measure_rest:
            out.append(f"<Rest><durationType>measure</durationType><duration>{_frac(mlen)}</duration></Rest>")
        else:
            dots = f"<dots>{e.dots}</dots>" if e.dots else ""
            out.append(f"<Rest>{dots}<durationType>{e.duration_type}</durationType></Rest>")
        return out
    x = ["<Chord>"]
    if e.grace:
        # grace notes: no duration in the measure
        if e.grace_slash:
            x.append("<acciaccatura/>")
        else:
            x.append({"16th": "<grace16/>", "32nd": "<grace32/>", "quarter": "<grace4/>"}.get(
                e.duration_type, "<appoggiatura/>"))
    if e.dots and not e.grace:
        x.append(f"<dots>{e.dots}</dots>")
    x.append(f"<durationType>{e.duration_type}</durationType>")
    for ly in e.lyrics:
        if not ly.text:
            continue
        no = f"<no>{ly.verse - 1}</no>" if ly.verse > 1 else ""
        syl = f"<syllabic>{ly.syllabic}</syllabic>" if ly.syllabic in ("begin", "middle", "end") else ""
        x.append(f"<Lyrics>{no}{syl}<text>{escape(ly.text)}</text></Lyrics>")
    if e.staccato:
        x.append("<Articulation><subtype>articStaccatoAbove</subtype></Articulation>")
    if e.accent:
        x.append("<Articulation><subtype>articAccentAbove</subtype></Articulation>")
    if e.marcato:
        x.append("<Articulation><subtype>articMarcatoAbove</subtype></Articulation>")
    if e.staccatissimo:
        x.append("<Articulation><subtype>articStaccatissimoAbove</subtype></Articulation>")
    if e.tenuto:
        x.append("<Articulation><subtype>articTenutoAbove</subtype></Articulation>")
    tag = "Articulation" if ms3 else "Ornament"
    if e.trill:
        x.append(f"<{tag}><subtype>ornamentTrill</subtype></{tag}>")
    if e.short_trill:
        x.append(f"<{tag}><subtype>ornamentShortTrill</subtype></{tag}>")
    for d in slur_next.get(e.id, []):
        x.append(_spanner("Slur", nxt=d))
    for d in slur_prev.get(e.id, []):
        x.append(_spanner("Slur", prv=d))
    tc, td = part.transpose_chromatic, part.transpose_diatonic
    for n in sorted(e.notes, key=lambda n: n.pitch.diatonic()):
        p = n.pitch
        written_tpc = _tpc(p.step, p.alter)
        midi = 12 * (p.octave + 1) + STEP_SEMITONES[p.step] + p.alter
        y = ["<Note>"]
        head = {"x": "cross", "diamond": "diamond", "slash": "slash", "triangle": "triangle-up"}.get(e.notehead)
        if head:
            y.append(f"<head>{head}</head>")
        if n.id in tie_next:
            y.append(_spanner("Tie", nxt=tie_next[n.id]))
        if n.id in tie_prev:
            y.append(_spanner("Tie", prv=tie_prev[n.id]))
        if tc or td:
            # MuseScore keeps the concert pitch (tpc) and the written pitch (tpc2)
            y.append(f"<pitch>{midi + tc}</pitch><tpc>{written_tpc + 7 * tc - 12 * td}</tpc>"
                     f"<tpc2>{written_tpc}</tpc2>")
        else:
            y.append(f"<pitch>{midi}</pitch><tpc>{written_tpc}</tpc>")
        y.append("</Note>")
        x.append("".join(y))
    if e.tremolo:
        tt = "Tremolo" if ms3 else "TremoloSingleChord"
        x.append(f"<{tt}><subtype>{_TREM.get(int(e.tremolo), 'r16')}</subtype></{tt}>")
    x.append("</Chord>")
    out.append("".join(x))
    return out
