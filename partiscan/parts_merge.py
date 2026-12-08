"""Full score + parts: reading the separate parts corrects the reading of the full score.

The parts (often digital PDFs, or better engraved than the full score) are read as
separate parts; they are not shown in Corrections mode. For each part:

1. it is attached to a staff of the full score (instrument, then content: rhythm and
   pitches of the measures); two parts may go to the same staff ("Cor 1.2": parts Horn 1
   and Horn 2, as chords or as two voices);
2. its measures are aligned with those of the full score (sequence alignment: a measure
   missed or added on one side does not shift what follows; multi-measure rests
   expanded);
3. the possible transposition between the part and the full score (full score in C,
   transposed parts) is measured on the measures with the same rhythm;
4. each measure is compared:
   - the full score has priority for: the number of measures, and the rhythm when another
     instrument of the same family plays that rhythm in the full score;
   - the part has priority for: a measure wrong in the full score and correct in the part
     is replaced; accidentals (and pitches when the part is better engraved) and
     articulations; the rhythm when the full score finds no support in its family.

Everything works on the model (no interface): merge(score, parts, …) returns a report.
"""
from __future__ import annotations

import copy
import os
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction

from .model import Pitch, STEP_SEMITONES, new_id

ARTICS = ("staccato", "accent", "tenuto", "marcato", "staccatissimo", "fermata", "trill", "short_trill")
QUALITY_RANK = {"digital": 4, "good": 3, "average": 2, "poor": 1, "": 2}


@dataclass
class MergeReport:
    pairs: list = field(default_factory=list)       # [(part name, staff name, score, offset)]
    unmatched: list = field(default_factory=list)   # parts without a staff
    replaced: int = 0          # wrong measures replaced by the part
    rhythm_part: int = 0       # rhythm of the part preferred (no support in the family)
    rhythm_kept: int = 0       # rhythm of the full score kept (support in the family)
    accidentals: int = 0       # accidentals taken from the part
    pitches: int = 0           # pitches taken from the part
    articulations: int = 0     # articulations reprises
    count_diff: list = field(default_factory=list)  # [(staff, full-score measures without a part, extra measures of the part)]
    touched: set = field(default_factory=set)        # (pi, mi) changed
    log: list = field(default_factory=list)          # [(pi, mi, decision)]
    matched: set = field(default_factory=set)        # full-score staves compared with a part

    def lines(self) -> list:
        out = []
        for pn, cn, s, sh in self.pairs:
            t = f"« {pn} » → {cn}"
            if sh:
                t += f" (transposée de {sh[1]:+d} demi-ton(s))"
            out.append(t)
        if self.unmatched:
            out.append("Parties sans portée correspondante : " + ", ".join(self.unmatched))
        out.append(f"{self.replaced} mesure(s) fausse(s) remplacée(s) par la partie ; rythme de la partie pris "
                   f"{self.rhythm_part} fois, rythme du conducteur gardé {self.rhythm_kept} fois (même rythme dans "
                   f"sa famille) ; {self.accidentals} altération(s), {self.pitches} hauteur(s) et "
                   f"{self.articulations} articulation(s) reprises.")
        for cn, a, b in self.count_diff:
            if a or b:
                out.append(f"{cn} : {a} mesure(s) du conducteur sans équivalent dans la partie, {b} mesure(s) de la "
                           "partie sans équivalent au conducteur (mesures manquées ou en trop d'un côté).")
        return out


# ---------------------------------------------------------------- measures
def _events(m, cue_as_rest=True):
    """Useful events of a measure per voice: [(start, duration, rest?, event)].
    Grace notes do not count; cues (small notes of a part) are rests."""
    out = {}
    for v in m.voices():
        t = Fraction(0)
        seq = []
        for e in m.voice_events(v):
            if e.grace:
                continue
            q = e.quarters()
            rest = e.is_rest or (cue_as_rest and e.cue)
            seq.append((t, q, rest, e))
            t += q
        out[v] = seq
    return out


_MEMO: dict = {}   # during merge(): attacks and pitches of each measure (id → value)


def _onsets(m) -> set:
    k = ("o", id(m))
    hit = _MEMO.get(k)
    if hit is not None and hit[0] is m:
        return hit[1]
    v = frozenset(t for seq in _events(m).values() for t, q, rest, e in seq if not rest)
    if _MEMO.get("on"):
        _MEMO[k] = (m, v)
    return v


def _is_rest_measure(m) -> bool:
    return not _onsets(m)


def _total(m) -> Fraction:
    k = ("t", id(m))
    hit = _MEMO.get(k)
    if hit is not None and hit[0] is m:
        return hit[1]
    v = _total0(m)
    if _MEMO.get("on"):
        _MEMO[k] = (m, v)
    return v


def _total0(m) -> Fraction:
    return max((sum((q for _, q, _, _ in seq), Fraction(0)) for seq in _events(m).values()), default=Fraction(0))


def _pitches_at(m, shift=0) -> dict:
    """Start → set of (diatonic) steps played."""
    k = ("p", id(m), shift)
    hit = _MEMO.get(k)
    if hit is not None and hit[0] is m:
        return hit[1]
    out = _pitches_at0(m, shift)
    if _MEMO.get("on"):
        _MEMO[k] = (m, out)
    return out


def _pitches_at0(m, shift=0) -> dict:
    out = {}
    for seq in _events(m).values():
        for t, q, rest, e in seq:
            if rest:
                continue
            s = out.setdefault(t, set())
            for n in e.notes:
                s.add(n.pitch.diatonic() + shift)
    return out


def measure_sim(c, p, shift=None) -> float:
    """Similarity of two measures (0 to 1): common attacks, and pitches if shift (diatonic
    offset part → full score) is known."""
    a, b = _onsets(c), _onsets(p)
    if not a and not b:
        return 0.7 if _total(c) == _total(p) or not _total(c) or not _total(p) else 0.5
    if not a or not b:
        return 0.0
    r = len(a & b) / len(a | b)
    if shift is None:
        return r
    pa, pb = _pitches_at(c), _pitches_at(p, shift)
    common = a & b
    if not common:
        return 0.5 * r
    hit = sum(1 for t in common if pa.get(t) and pb.get(t) and (pa[t] & pb[t]))
    return 0.5 * r + 0.5 * hit / len(common)


def align(cms, pms, shift=None, gap=0.35):
    """Measure alignment (dynamic programming): [(full-score i, part j)].
    Start and end of the part are free (excerpt of the full score, or longer part)."""
    n, m = len(cms), len(pms)
    if not n or not m:
        return []
    NEG = -1e9
    # band around the diagonal (long scores): a part does not drift by more than a few dozen measures against
    # the full score; the complete computation (n × m similarities, 500,000 for a long string quartet) blocked
    # the interface for nearly a minute at each batch
    band = None
    if n * m > 40000 and not os.environ.get("PS_NOALIGNBAND"):
        W = max(48, abs(n - m) + 32)
        band = (W, m / n)

    def inband(i, j):
        return band is None or abs(j - i * band[1]) <= band[0]

    sims = [[measure_sim(cms[i], pms[j], shift) if inband(i, j) else -9.0 for j in range(m)] for i in range(n)]
    S = [[NEG] * (m + 1) for _ in range(n + 1)]
    B = [[None] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        S[0][j] = 0.0           # measures of the part before the excerpt: no penalty
    for i in range(1, n + 1):
        S[i][0] = S[i - 1][0] - gap
        B[i][0] = "u"
        for j in range(1, m + 1):
            best, how = S[i - 1][j - 1] + sims[i - 1][j - 1] - 0.25, "d"
            v = S[i - 1][j] - gap
            if v > best:
                best, how = v, "u"
            v = S[i][j - 1] - gap
            if v > best:
                best, how = v, "l"
            S[i][j], B[i][j] = best, how
    # free end on the part side
    j = max(range(m + 1), key=lambda k: S[n][k])
    i = n
    path = []
    while i > 0 and j > 0:
        how = B[i][j]
        if how == "d":
            path.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif how == "u":
            i -= 1
        else:
            j -= 1
    path.reverse()
    return [(i, j, sims[i][j]) for i, j in path]


# ---------------------------------------------------------------- transposition
def measure_shift(pairs, cms, pms, plausible=None):
    """Offset (steps, semitones) part → full score, measured on the notes with the same start in
    the aligned measures; (0, 0) without a clear clue. A real transposition keeps the same
    semitone offset on almost all notes; a clef misread on one side gives the same step
    offset but varying semitones: it is not taken for a transposition (local_shifts handles
    it)."""
    offs = Counter()
    for i, j, _s in pairs:
        offs.update(_note_offsets(cms[i], pms[j]))
    tot = sum(offs.values())
    if not tot:
        return (0, 0)
    (d, s), n = offs.most_common(1)[0]
    if (d, s) == (0, 0):
        return (0, 0)
    same_d = sum(k for (dd, _ss), k in offs.items() if dd == d)
    share, share_s = n / tot, n / max(1, same_d)
    if n >= 8 and share >= 0.6 and share_s >= 0.9:
        return (d, s)
    if plausible is not None and s in plausible and n >= 6 and share >= 0.5 and share_s >= 0.75:
        return (d, s)
    return (0, 0)


def _note_offsets(cm, pm):
    """Offsets (steps, semitones) full score − part of the top notes with the same start."""
    out = []
    cn = {t: e for seq in _events(cm).values() for t, q, r, e in seq if not r and e.notes}
    for seq in _events(pm).values():
        for t, q, r, e in seq:
            if r or not e.notes or t not in cn:
                continue
            a = max(cn[t].notes, key=lambda n: n.pitch.diatonic()).pitch
            b = max(e.notes, key=lambda n: n.pitch.diatonic()).pitch
            out.append((a.diatonic() - b.diatonic(), a.midi() - b.midi()))
    return out


def plausible_shifts(cpart, apart) -> set:
    """Allowed transpositions between a part and its full-score staff (semitones): none,
    octaves, or the offset between the two instruments (full score in C, transposed part, or
    the reverse)."""
    ta = int(getattr(apart, "transpose_chromatic", 0) or 0)
    tc = int(getattr(cpart, "transpose_chromatic", 0) or 0)
    base = {0, ta - tc, ta, -tc}
    return {b + 12 * k for b in base for k in (-2, -1, 0, 1, 2)}


def local_shifts(amap, cms, pms, glob):
    """Offset to apply to the pitches of the part, measure by measure: the general offset,
    except where the neighbouring measures all show another offset (clef misread on one side,
    octave passage): the register of the full score is then kept."""
    offs = {i: _note_offsets(cms[i], pms[j]) for i, (j, x) in amap.items()}
    out = {}
    for i in amap:
        votes = Counter()
        for k in range(i - 3, i + 4):
            for d, s in offs.get(k, []):
                votes[(d, s)] += 1
        tot = sum(votes.values())
        if tot >= 3:
            dv = Counter()
            for (d, s_), n in votes.items():
                dv[d] += n
            d, n = dv.most_common(1)[0]
            if d != glob[0] and n >= 0.6 * tot:
                out[i] = (d, None)   # clef misread on one side: steps, key-signature accidentals
                continue
        out[i] = glob
    return out


def _shift_pitch(p: Pitch, shift, key=0) -> Pitch:
    d, s = shift
    if s is None:
        from .model import key_alter
        q = Pitch.from_diatonic(p.diatonic() + d)
        q.alter = key_alter(key or 0, q.step)
        return q
    if not d and not s:
        return Pitch(p.step, p.octave, p.alter)
    q = Pitch.from_diatonic(p.diatonic() + d)
    q.alter = p.midi() + s - (12 * (q.octave + 1) + STEP_SEMITONES[q.step])
    return q


# ---------------------------------------------------------------- rattachement
def _family(name: str) -> str:
    try:
        from . import dictionaries as dic
        return dic.family_of(name) or ""
    except Exception:  # noqa: BLE001
        return ""


def _instrument(part) -> str:
    ins = getattr(part, "instrument", "") or ""
    if ins:
        return ins
    try:
        from . import dictionaries as dic
        e = dic.match_instrument(part.full_name())[0]
        return e["name"] if e else ""
    except Exception:  # noqa: BLE001
        return ""


def match_parts(cparts, aparts, mrange=None):
    """Full-score staff of each part: {part index: (staff index, similarity, alignment)}.
    mrange: measures of the full score to consider."""
    out = {}
    for ai, ap in enumerate(aparts):
        ins_a = _instrument(ap)
        fam_a = _family(ins_a) if ins_a else ""
        best = None
        for ci, cp in enumerate(cparts):
            cms = cp.measures if mrange is None else cp.measures[mrange.start:mrange.stop]
            # attachment judged on an excerpt (the first 64 measures): fast
            cms = cms[:64]
            path = align(cms, ap.measures[:len(cms) + 48])
            if not path:
                continue
            busy = [s for i, j, s in path if not (_is_rest_measure(cms[i]) and _is_rest_measure(ap.measures[j]))]
            if not busy:
                continue
            sc = sum(busy) / max(1, sum(1 for m in cms if not _is_rest_measure(m)))
            ins_c = _instrument(cp)
            if ins_a and ins_c == ins_a:
                sc += 0.15
            elif fam_a and ins_c and _family(ins_c) == fam_a:
                sc += 0.05
            if best is None or sc > best[1]:
                best = (ci, sc, path)
        if best is not None and best[1] >= 0.3:
            out[ai] = best
    return out


# ---------------------------------------------------------------- comparaison
def _rhythm(m, cue_as_rest=True):
    """Rhythm of a measure: per voice, [(start, duration, rest?)] (voices renumbered in order;
    consecutive rests are merged)."""
    out = []
    for v, seq in sorted(_events(m, cue_as_rest).items()):
        r = []
        for t, q, rest, e in seq:
            if rest and r and r[-1][2]:
                r[-1] = (r[-1][0], r[-1][1] + q, True)
            else:
                r.append((t, q, rest))
        if all(x[2] for x in r):
            r = [(Fraction(0), sum((x[1] for x in r), Fraction(0)), True)] if r else []
        out.append(tuple(r))
    out = [x for x in out if x and not all(y[2] for y in x)] or out[:1]
    return tuple(out)


def _attacks(m):
    return tuple(sorted(_onsets(m)))


def _valid(score, part, mi, m) -> bool:
    """Measure m (of part part, at rank mi of the full score) lasts what the full score's time
    signature requires (all its voices)."""
    exp = score.expected_quarters(part, mi)
    evs = _events(m, cue_as_rest=False)
    if not evs:
        return False
    for v, seq in evs.items():
        if any(e.measure_rest for _, _, _, e in seq):
            continue
        q = sum((q for _, q, _, _ in seq), Fraction(0))
        if q != exp and not (mi == 0 and q < exp):
            return False
    return True


def _fresh(e, shift, keep_bbox=None, key=0):
    x = copy.deepcopy(e)
    x.id = new_id("r" if x.is_rest else "e")
    x.bbox = keep_bbox.bbox if keep_bbox is not None else None
    x.lyrics = []
    if x.cue:
        # cue in the part: rest in the full score
        x.kind, x.notes, x.cue = "rest", [], False
        for a in ARTICS:
            setattr(x, a, False)
        x.slur_start = x.slur_stop = 0
    if x.beam_group:
        x.beam_group = "pm" + x.beam_group
    olds = list(keep_bbox.notes) if keep_bbox is not None else []
    olds.sort(key=lambda n: n.pitch.diatonic())
    for k, n in enumerate(sorted(x.notes, key=lambda n: n.pitch.diatonic())):
        n.id = new_id("n")
        n.pitch = _shift_pitch(n.pitch, shift, key)
        n.accidental = None
        n.bbox = olds[k].bbox if k < len(olds) else (olds[-1].bbox if olds else None)
    return x


def _candidate(pms, shift, cm, key=0):
    """Measure proposed by one or two parts (two parts on one staff: chords with the same
    rhythm, otherwise voices 1 and 2). The events take the boxes of the full-score notes with
    the same start (the original page shows them)."""
    cev = {}
    for seq in _events(cm, cue_as_rest=False).values():
        for t, q, r, e in seq:
            cev.setdefault((t, r), e)
    if len(pms) == 1:
        out = []
        for v, seq in _events(pms[0], cue_as_rest=False).items():
            for t, q, r, e in seq:
                out.append(_fresh(e, shift, cev.get((t, r)), key))
        for e in pms[0].events:
            if e.grace:
                out.append(_fresh(e, shift, None, key))
        return _order(out)
    a, b = pms[0], pms[1]
    ra, rb = _rhythm(a), _rhythm(b)
    if ra == rb and len(ra) == 1:
        # same rhythm: chords (unison: a single note)
        out = []
        sb = {t: e for seq in _events(b, cue_as_rest=False).values() for t, q, r, e in seq}
        for v, seq in _events(a, cue_as_rest=False).items():
            for t, q, r, e in seq:
                x = _fresh(e, shift, cev.get((t, r)), key)
                eb = sb.get(t)
                if eb is not None and not r and not eb.is_rest:
                    have = {n.pitch.midi() for n in x.notes}
                    for n in eb.notes:
                        p = _shift_pitch(n.pitch, shift, key)
                        if p.midi() not in have:
                            nn = copy.deepcopy(n)
                            nn.id, nn.pitch, nn.accidental, nn.bbox = new_id("n"), p, None, None
                            x.notes.append(nn)
                            have.add(p.midi())
                    x.notes.sort(key=lambda n: n.pitch.diatonic())
                elif eb is not None and r and not eb.is_rest:
                    x = _fresh(eb, shift, cev.get((t, False)), key)
                out.append(x)
        return _order(out)
    out = []
    for k, pm in enumerate((a, b)):
        for v, seq in _events(pm, cue_as_rest=False).items():
            if v != min(_events(pm, cue_as_rest=False)):
                continue
            for t, q, r, e in seq:
                x = _fresh(e, shift, cev.get((t, r)) if k == 0 else None, key)
                x.voice = k + 1
                out.append(x)
    return _order(out)


def _order(evs):
    return sorted(evs, key=lambda e: e.voice)


def _family_support(score, pi, mi, rhythm) -> bool:
    """Another instrument of the same family plays this rhythm (attacks) in this measure of the
    full score."""
    fam = _family(_instrument(score.parts[pi]))
    if not fam or not rhythm:
        return False
    for k, p in enumerate(score.parts):
        if k == pi or mi >= len(p.measures):
            continue
        if _family(_instrument(p)) != fam:
            continue
        if _attacks(p.measures[mi]) == rhythm:
            return True
    return False


def _copy_details(cm, pm, shift, report, pitches_from_part: bool, accidentals: bool = True):
    """Same rhythm: accidentals (and pitches, better engraved part) and articulations of the
    part taken note by note."""
    ce = _events(cm, cue_as_rest=False)
    pe = _events(pm)
    pmap = {}
    for seq in pe.values():
        for t, q, r, e in seq:
            if not r:
                pmap.setdefault(t, []).append(e)
    changed = False
    for seq in ce.values():
        for t, q, r, e in seq:
            if r or t not in pmap:
                continue
            src = [x for x in pmap[t] if x.quarters() == q] or pmap[t]
            if len(src) != 1:
                continue
            s = src[0]
            cn = sorted(e.notes, key=lambda n: n.pitch.diatonic())
            sn = sorted(s.notes, key=lambda n: n.pitch.diatonic())
            if len(cn) != len(sn) and sn and shift[1] is not None and (
                    pitches_from_part or {n.pitch.diatonic() for n in cn}
                    <= {_shift_pitch(n.pitch, shift).diatonic() for n in sn}):
                # incomplete chord on one side: the notes of the part (a missed chord note is much more
                # frequent than an invented note)
                if len(sn) > len(cn) or pitches_from_part:
                    olds = cn
                    new = []
                    for k, b in enumerate(sn):
                        nn = copy.deepcopy(b)
                        nn.id = new_id("n")
                        nn.pitch = _shift_pitch(b.pitch, shift)
                        nn.accidental = None
                        nn.bbox = olds[min(k, len(olds) - 1)].bbox if olds else None
                        nn.tie_start = any(o.tie_start and o.pitch.diatonic() == nn.pitch.diatonic() for o in olds) \
                            or b.tie_start
                        nn.tie_stop = any(o.tie_stop and o.pitch.diatonic() == nn.pitch.diatonic() for o in olds) \
                            or b.tie_stop
                        new.append(nn)
                    e.notes = new
                    report.pitches += abs(len(sn) - len(cn))
                    changed = True
            elif len(cn) == len(sn):
                for a, b in zip(cn, sn):
                    if shift[1] is None:
                        break
                    p = _shift_pitch(b.pitch, shift)
                    if a.pitch.diatonic() == p.diatonic():
                        if accidentals and a.pitch.alter != p.alter:
                            a.pitch = Pitch(a.pitch.step, a.pitch.octave, p.alter)
                            report.accidentals += 1
                            changed = True
                    elif pitches_from_part and abs(a.pitch.diatonic() - p.diatonic()) <= 2:
                        a.pitch = p
                        report.pitches += 1
                        changed = True
            for art in ARTICS:
                v = bool(getattr(s, art, False))
                if bool(getattr(e, art, False)) != v:
                    setattr(e, art, v)
                    report.articulations += 1
                    changed = True
    return changed


def merge(score, aux_parts, quality_of=None, report=None, mrange=None, eligible=None) -> MergeReport:
    """Corrects the full score `score` (in place) from the read parts `aux_parts`.
    quality_of(part) → engraving quality of the part ("digital", "good"…), to decide whom
    to trust for the pitches. eligible(measure) → the full-score measure may be corrected (not
    already checked, nor corrected by hand)."""
    _MEMO.clear()
    _MEMO["on"] = True
    try:
        return _merge(score, aux_parts, quality_of, report, mrange, eligible)
    finally:
        _MEMO.clear()


def _merge(score, aux_parts, quality_of, report, mrange, eligible):
    rep = report or MergeReport()
    if not score.parts or not aux_parts:
        return rep
    cq = QUALITY_RANK.get(getattr(score, "quality", "") or "", 2)
    matches = match_parts(score.parts, aux_parts, mrange)
    by_c: dict = {}
    for ai, (ci, s, path) in matches.items():
        by_c.setdefault(ci, []).append((ai, s, path))
    for ai, ap in enumerate(aux_parts):
        if ai not in matches:
            rep.unmatched.append(ap.full_name())
    off = mrange.start if mrange is not None else 0
    if not os.environ.get("PS_NOPARTJOIN"):
        aux_parts = list(aux_parts)
        for ci, lst in by_c.items():
            joined = _join_pieces(aux_parts, lst, len(score.parts[ci].measures))
            if joined is not None:
                aux_parts.append(joined[0])
                cms0 = score.parts[ci].measures if mrange is None else score.parts[ci].measures[mrange.start:mrange.stop]
                cms0 = cms0[:64]
                by_c[ci] = [(len(aux_parts) - 1, joined[1], align(cms0, joined[0].measures[:len(cms0) + 48]))]
    for ci, lst in by_c.items():
        rep.matched.add(ci)
        cp = score.parts[ci]
        lst.sort(key=lambda x: -x[1])
        lst = lst[:2]
        cms = cp.measures if mrange is None else cp.measures[mrange.start:mrange.stop]
        aligned = []
        for ai, s, path in lst:
            ap = aux_parts[ai]
            sh = measure_shift([(i, j, x) for i, j, x in path if x >= 0.6], cms, ap.measures,
                               plausible_shifts(cp, ap))
            path2 = align(cms, ap.measures, sh[0])
            amap = {i: (j, x) for i, j, x in path2}
            aligned.append((ai, (local_shifts(amap, cms, ap.measures, sh), sh), amap))
            rep.pairs.append((ap.full_name(), cp.full_name(), round(s, 2), sh if sh != (0, 0) else None))
            missing = sum(1 for i in range(len(cms)) if i not in aligned[-1][2])
            extra_rng = sorted(j for j, _ in aligned[-1][2].values())
            extra = (extra_rng[-1] - extra_rng[0] + 1 - len(extra_rng)) if extra_rng else 0
            rep.count_diff.append((cp.full_name(), missing, extra))
        pq = max((QUALITY_RANK.get(quality_of(aux_parts[ai]) if quality_of else "", 2) for ai, _, _ in aligned),
                 default=2)
        for i, cm in enumerate(cms):
            mi = i + off
            if eligible is not None and not eligible(cm):
                continue
            # part(s) of this measure, confidently aligned (a neighbour also matches)
            src = []
            for ai, sh, amap in aligned:
                if i not in amap:
                    continue
                j, x = amap[i]
                if aux_parts[ai].measures[j].bbox is None and not os.environ.get("PS_NOPADSKIP"):
                    continue   # padding measure (part that does not cover this passage), not read
                # confidence: rhythm only (a clef misread on one side distorts the pitch similarity)
                x = max(x, measure_sim(cms[i], aux_parts[ai].measures[j]))
                near = [max(amap[k][1], measure_sim(cms[k], aux_parts[ai].measures[amap[k][0]]))
                        for k in (i - 1, i + 1, i - 2, i + 2) if k in amap]
                if x < 0.5 and not (near and max(near) >= 0.6):
                    continue
                src.append((aux_parts[ai].measures[j], sh[0].get(i, sh[1]), sh[1]))
            if not src:
                continue
            pms = [x[0] for x in src]
            sh = src[0][1]
            glob_sh = src[0][2]
            key = score.attributes_at(cp, mi)[1]
            cand_events = _candidate(pms, sh, cm, key)
            from .model import Measure
            cand = Measure(events=cand_events)
            c_ok = _valid(score, cp, mi, cm)
            p_ok = _valid(score, cp, mi, cand) and all(_valid(score, cp, mi, m) for m in pms)
            if not p_ok:
                continue
            if not os.environ.get("PS_NORESTGUARD") and _is_rest_measure(cand) and \
                    sum(1 for e in cm.events if not e.is_rest and not e.grace) >= 2:
                # the part is silent where the full score has notes: a rest measure (failed reading of the
                # part, bad alignment) does not empty the staff
                rep.log.append((ci, mi, "pause refusée"))
                continue
            same_rhythm = _attacks(cm) == _attacks(cand) and _rhythm(cm) == _rhythm(cand)
            if c_ok and same_rhythm:
                if len(pms) == 1 and _copy_details(cm, pms[0], sh, rep, pq > cq and sh == glob_sh,
                                                   accidentals=sh == glob_sh):
                    rep.touched.add((ci, mi))
                    rep.log.append((ci, mi, "détails"))
                continue
            if c_ok and not same_rhythm:
                if _attacks(cm) == _attacks(cand):
                    # same attacks, different durations (rests, held notes): the part
                    if len(pms) == 1:
                        _replace(cm, cand_events)
                        rep.rhythm_part += 1
                        rep.touched.add((ci, mi))
                        rep.log.append((ci, mi, "durées"))
                    continue
                if _family_support(score, ci, mi, _attacks(cm)):
                    rep.rhythm_kept += 1
                    rep.log.append((ci, mi, "gardé"))
                    continue
                _replace(cm, cand_events)
                rep.rhythm_part += 1
                rep.touched.add((ci, mi))
                rep.log.append((ci, mi, "rythme"))
                continue
            # measure wrong in the full score, correct in the part: replaced
            _replace(cm, cand_events)
            rep.replaced += 1
            rep.touched.add((ci, mi))
            rep.log.append((ci, mi, "remplacée"))
    from .editing import display_accidentals
    for ci, mi in sorted(rep.touched):
        try:
            # concert pitches taken from the part: displayed accidentals recomputed
            display_accidentals(score, score.parts[ci], mi)
        except Exception:  # noqa: BLE001
            pass
    return rep


def _real_count(part) -> int:
    """Read measures of a part (without the rest padding added at the end)."""
    ms = part.measures
    k = len(ms)
    while k > 0 and ms[k - 1].bbox is None:
        k -= 1
    return k


def _join_pieces(aux_parts, lst, n_cond: int):
    """A part read in two pieces (pages filed in two groups: name misread at the top of a page
    in the middle): two "parts" attached to the same staff, each read on only part of the
    piece then padded with rests. Put end to end (page order), they become the whole part
    again. Without this, the padding rests of one replaced the measures of the full score
    (staff emptied). Returns (part, score) or None (genuinely distinct parts: "Cor 1" and
    "Cor 2" on one staff)."""
    if len(lst) < 2:
        return None
    pieces = []
    for ai, s, _path in lst:
        ap = aux_parts[ai]
        k = _real_count(ap)
        if k == 0:
            continue
        pages = [m.bbox.page for m in ap.measures[:k] if m.bbox is not None]
        pieces.append((min(pages) if pages else 0, ai, k, s))
    if len(pieces) < 2:
        return None
    total = sum(k for _, _, k, _ in pieces)
    # pieces: each clearly shorter than the full score, together roughly its length
    if total > 1.15 * n_cond or any(k > 0.85 * n_cond for _, _, k, _ in pieces) or total < 0.6 * n_cond:
        return None
    pieces.sort()
    first = aux_parts[pieces[0][1]]
    joined = copy.copy(first)
    joined.measures = [m for _, ai, k, _ in pieces for m in aux_parts[ai].measures[:k]]
    joined.measures += [m for m in first.measures[pieces[0][2]:]][:max(0, n_cond - len(joined.measures))]
    score_ = max(s for _, _, _, s in pieces)
    return joined, score_


def _replace(cm, events):
    """Events of the measure replaced; markings attached to a vanished event move to the new
    event at the same time (otherwise to the start of the measure)."""
    from .model import Measure
    ids = {e.id for e in events}
    old_on = {}
    for v, seq in _events(cm, cue_as_rest=False).items():
        for t, q, r, e in seq:
            old_on[e.id] = (t, v)
    new_on = {}
    for v, seq in _events(Measure(events=list(events)), cue_as_rest=False).items():
        for t, q, r, e in seq:
            new_on.setdefault((t, v), e.id)
            new_on.setdefault((t, None), e.id)
    for d in cm.directions:
        if d.event_id and d.event_id not in ids:
            tv = old_on.get(d.event_id)
            d.event_id = (new_on.get(tv) or new_on.get((tv[0], None))) if tv else None
    cm.events = list(events)
    for k in [k for k in _MEMO if isinstance(k, tuple) and k[1] == id(cm)]:
        _MEMO.pop(k, None)


def enabled() -> bool:
    return not os.environ.get("PS_NOPARTSMERGE")
