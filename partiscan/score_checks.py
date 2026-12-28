"""Reading rules and "to check" controls (error list).

Correcting rules (can be disabled in the preferences, see conductor_rules.RULES):
- whole-note chords: two (or more) notes that each last the whole measure, read one after
  the other in the same voice, form a chord (parts and full scores);
- cues: in a separate part, a measure whose heads are all clearly smaller than those of the
  rest of the part is a cue (small notes);
- accidentals (full score): the same note at the same time, at concert pitch, has the same
  accidental in all parts (transposing instruments included; two spellings of the same
  pitch — F♯ and G♭ — are not in conflict);
- dynamics (full score): two parts with the same rhythm in a measure: a dynamic written in
  one is copied into the other, unless one of the two was not playing in the previous
  measure (separate entry).

Reporting controls (error list, without changing anything):
- accidental repeated for the same note in the same measure;
- accidental conflict between parts left without a majority (full score);
- chords or several voices on a monophonic instrument (separate part, except cues and
  shared "1.2" sections);
- key signature at the start of a line inconsistent with the instrument's key (full
  score);
- forgotten time signature: several wrong measures in a row that all have the same other
  duration.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from fractions import Fraction
from functools import lru_cache
from statistics import median

from . import dictionaries as dic
from .model import _ATTR_MEMO, ACCIDENTAL_ALTER, Pitch, attributes_once, is_free, respell_measure
from .shared_staves import spans

ALTER_ACC = {0: "natural", 1: "sharp", -1: "flat", 2: "double-sharp", -2: "flat-flat"}
MONO_FAMILIES = {"woodwinds", "brass", "voices"}
# names of the kinds of errors (filter of the errors, Display panel, statistics)
KIND_LABELS = {"rhythm": "Rythme faux", "accidentals": "Altérations différentes entre parties",
               "repeated_accidental": "Altérations répétées dans une même mesure", "range": "Hors tessiture",
               "monophonic": "Notes simultanées sur instrument monodique", "length": "Problème d'alignement des mesures",
               "time_signature": "Chiffrage oublié", "key_signature": "Armure de début de ligne"}


@dataclass
class AccidentalConflict:
    """The same note at the same moment, with different accidentals in several parts and no majority."""
    key: str             # its notes and how they sound: another key as soon as one of them changes
    measure_index: int
    notes: list = field(default_factory=list)   # [(part index, note identifier)]


@dataclass
class SuspectIssue:
    part_index: int
    measure_index: int
    voice: int = 1
    kind: str = ""
    text: str = ""
    found: Fraction = field(default=Fraction(0))
    expected: Fraction = field(default=Fraction(0))
    ids: list = field(default_factory=list)   # notes concerned (shown in colour on the score)
    conflicts: list = field(default_factory=list)   # "accidentals": AccidentalConflict of the measure

    def describe(self, score) -> str:
        part = score.parts[self.part_index]
        m = part.measures[self.measure_index]
        return f"{part.full_name()} — mesure {m.number} : {self.text}"


# ----------------------------------------------------------------- outils
_ENTRY_CACHE: dict = {}


def _entry(part):
    k = part.instrument or part.name
    if k not in _ENTRY_CACHE:
        _ENTRY_CACHE[k] = dic.entry_of(part.instrument) or dic.match_instrument(k)[0]
    return _ENTRY_CACHE[k]


def _onsets(m):
    memo = getattr(_ATTR_MEMO, "ons", None)
    if memo is not None:
        ent = memo.get(id(m))
        if ent is not None and ent[0] is m:
            return ent[1]
    out = _onsets_calc(m)
    if memo is not None:
        memo[id(m)] = (m, out)   # the measure is kept: its id stays its own
    return out


def _onsets_calc(m):
    if len(m.events) == 1:   # (whole-measure rest: most of the measures of a large full score)
        return [(_ZERO, m.events[0].voice, m.events[0])]
    # a single pass over the chords (instead of one per voice); same final order
    out = []
    at: dict = {}
    for e in m.events:
        v = e.voice
        t = at.get(v, _ZERO)
        out.append((t, v, e))
        q = e.quarters()
        if q:
            at[v] = t + q
        elif v not in at:
            at[v] = t
    if len(at) > 1:   # (a single voice: already in order)
        out.sort(key=lambda o: (o[0], o[1]))
    return out


_ZERO = Fraction(0)


@lru_cache(maxsize=None)
def _natural_midi(dia: int) -> int:
    """MIDI number of a diatonic step without accidental."""
    return Pitch.from_diatonic(dia).midi()


def _players(part) -> int:
    import re
    return len([x for x in re.split(r"[.,+/&\s]+", part.number or "") if x])


# ----------------------------------------------------------------- correcting rules
@attributes_once
def merge_whole_chords(score) -> int:
    """Stacked notes that each last the whole measure, read one after the other in the same
    voice (offset whole notes of a chord): merged into a chord."""
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            exp = score.expected_quarters(part, mi)
            for v in m.voices():
                evs = [e for e in m.voice_events(v) if not e.grace]
                if len(evs) < 2 or any(e.is_rest or e.measure_rest or e.tuplet for e in evs):
                    continue
                if not all(e.quarters() == exp for e in evs):
                    continue
                first = evs[0]
                have = {(nt.pitch.step, nt.pitch.octave) for nt in first.notes}
                for e in evs[1:]:
                    for nt in e.notes:
                        if (nt.pitch.step, nt.pitch.octave) not in have:
                            first.notes.append(nt)
                            have.add((nt.pitch.step, nt.pitch.octave))
                    m.events.remove(e)
                    n += 1
                first.notes.sort(key=lambda nt: nt.pitch.diatonic())
                respell_measure(score, part, mi)
    return n


def _head_w(e):
    """Median width of the chord's heads (more reliable than the height, which staff lines and
    ledger lines distort)."""
    ws = [nt.bbox.w for nt in e.notes if nt.bbox is not None and nt.bbox.w > 0]
    return median(ws) if ws else None


CUE_RATIO = 0.84


def mark_cues(score) -> int:
    """Separate part: measure whose heads are clearly smaller than those of most of the part
    (median width < 84 %) → cue in small notes. A measure of one or two notes next to a cue
    follows the same rule with a slightly wider margin (end of the cue)."""
    if score.kind == "score" or len(score.parts) != 1:
        return 0
    part = score.parts[0]
    all_w = [w for m in part.measures for e in m.events if not e.is_rest and not e.grace and not e.cue
             for w in [_head_w(e)] if w]
    if len(all_w) < 20:
        return 0
    ref = median(all_w)
    ratios = []
    for m in part.measures:
        ws = [w for e in m.events if not e.is_rest and not e.grace for w in [_head_w(e)] if w]
        ratios.append((median(ws) / ref, len(ws)) if ws else (None, 0))
    cue = [r is not None and k >= 2 and r < CUE_RATIO for r, k in ratios]
    for i, (r, k) in enumerate(ratios):
        if not cue[i] and r is not None and k >= 1 and r < CUE_RATIO + 0.04:
            if (i > 0 and cue[i - 1]) or (i + 1 < len(cue) and cue[i + 1]):
                cue[i] = True
    n = 0
    for m, c in zip(part.measures, cue):
        if c and not all(e.cue for e in m.events if not e.grace and not e.is_rest):
            for e in m.events:
                if not e.grace:
                    e.cue = True
            n += 1
    return n


def _sounding_rows(score, mi):
    """{(time, concert step % 7): [(part, note, concert alter, concert midi % 12)]}"""
    rows: dict = {}
    # parts whose written key signature does not match the concert key of the majority (horns and trumpets
    # written without a key signature, transposition poorly known): their concert pitches are uncertain, they
    # do not vote and are not corrected
    from .layout import _norm
    from .tones import no_key_at, shift_at, transposition_at
    keys = {}
    for pi, part in enumerate(score.parts):
        if mi < len(part.measures):
            k = score.attributes_at(part, mi)[1] or 0
            keys[pi] = k - shift_at(part, mi)
    vals = list(keys.values())
    concert = max(set(vals), key=vals.count) if vals else 0
    for pi, part in enumerate(score.parts):
        if mi >= len(part.measures) or part.staff_lines == 1:
            continue
        if not any(e.notes for e in part.measures[mi].events):
            continue   # rests only: most of the measures of a large full score
        if pi in keys and _norm(keys[pi]) != _norm(concert):
            continue
        # horns, trumpets, timpani written without a key signature: instrument key uncertain
        if no_key_at(part, mi) or ((score.attributes_at(part, mi)[1] or 0) == 0 and (_entry(part) or {}).get("name") in (
                "Horn", "Trumpet", "Cornet", "Timpani")):
            continue
        ent = _entry(part)
        if ent is not None and ent.get("family") == "percussion" and ent.get("name") not in (
                "Timpani", "Glockenspiel", "Xylophone", "Marimba", "Vibraphone", "Tubular Bells"):
            continue
        chromatic, steps = transposition_at(part, mi)   # (the same for all the notes of the measure)
        for t, v, e in _onsets(part.measures[mi]):
            if e.is_rest or e.grace or e.cue:
                continue
            for nt in e.notes:
                dia, midi = nt.pitch.diatonic() + steps, nt.pitch.midi() + chromatic
                nat = _natural_midi(dia)
                rows.setdefault((t, dia % 7), []).append((pi, nt, midi - nat, midi % 12, dia))
    return rows


def _neighbours(lst, k):
    """Notes at the same time and the same step within two octaves of note k: only they count
    (unison, doubling at the octave or the double octave). A low pedal under a high chromatic
    line (low C, C♯ three octaves higher) is not a doubling."""
    d0 = lst[k][4]
    return [x for x in lst if abs(x[4] - d0) <= 14]


def _conflicts(score, mi):
    """Accidental conflicts of a measure: [(list of notes, ranked accidentals)], one entry per
    note disagreeing with its neighbours (within an octave)."""
    out = []
    for (t, deg), lst in _sounding_rows(score, mi).items():
        if len({x[2] for x in lst}) < 2:
            continue
        for k in range(len(lst)):
            nb = _neighbours(lst, k)
            alters: dict = {}
            for x in nb:
                alters.setdefault(x[2], set()).add(x[0])
            if len(alters) < 2:
                continue
            ranked = sorted(alters.items(), key=lambda kv: -len(kv[1]))
            out.append((lst[k], nb, ranked))
    return out


@attributes_once
def unify_accidentals(score) -> int:
    """Full score: same note (same concert step, at the unison or the octave) at the same time
    → same accidental; the majority of the neighbouring parts wins (tie: nothing is changed,
    the error list reports it). Another spelling of the same pitch (F♯ / G♭) is not a
    conflict, since the step differs."""
    n = 0
    n_meas = max((len(p.measures) for p in score.parts), default=0)
    accepted = {part.split(":")[0] for key in score.accidentals_ok for part in key.split("|")}
    for mi in range(n_meas):
        touched: dict = {}
        for me, nb, ranked in _conflicts(score, mi):
            pi, nt, alt = me[0], me[1], me[2]
            if nt.id in accepted:
                continue   # kept as it is by the user
            # an accidental seen on the score takes precedence over the key signature: missed signs are much
            # more frequent than invented ones
            expl = {a for a in {x[2] for x in nb} if any(x[2] == a and x[1].accidental for x in nb)}
            n_with = {a: len({x[0] for x in nb if x[2] == a}) for a in expl}
            if len(expl) == 1 and len({x[0] for x in nb}) >= 3 and n_with[next(iter(expl))] >= 2:
                good = next(iter(expl))
                if alt == good or nt.accidental:
                    continue
            else:
                if len(ranked[0][1]) == len(ranked[1][1]) or len(ranked[0][1]) < 2:
                    continue
                good = ranked[0][0]
                if alt == good or pi in ranked[0][1] or (nt.accidental):
                    continue
            target = nt.pitch.alter + (good - alt)
            if abs(target) > 2:
                continue
            nt.accidental = ALTER_ACC[target]
            nt.pitch.alter = target
            touched.setdefault(pi, set()).add(id(nt))
            n += 1
        for pi, ids in touched.items():
            part = score.parts[pi]
            respell_measure(score, part, mi)
            _drop_needless(score, part, mi, ids)
            respell_measure(score, part, mi)
    return n


def _drop_needless(score, part, mi, ids):
    """Accidental set by the rule while the key signature (or a previous accidental in the
    measure) already gives that pitch: removed, so as not to add one too many."""
    from .model import key_alter
    _, key, _ = score.attributes_at(part, mi)
    active: dict = {}
    for _, _, e in _onsets(part.measures[mi]):
        for nt in e.notes:
            k = (nt.pitch.step, nt.pitch.octave)
            cur = active.get(k, key_alter(key, nt.pitch.step))
            if nt.accidental in ACCIDENTAL_ALTER:
                a = ACCIDENTAL_ALTER[nt.accidental]
                if id(nt) in ids and a == cur:
                    nt.accidental = None
                    continue
                active[k] = a


def accidental_conflicts(score, kept: dict | None = None) -> list:
    """Conflicts without a majority (only two parts, or a tie): to check. kept: see suspects."""
    if score.kind != "score":
        return []
    out = []
    n_meas = max((len(p.measures) for p in score.parts), default=0)
    kept = {} if kept is None else kept
    for mi in range(n_meas):
        if mi in kept:
            out += kept[mi]
            continue
        kept[mi] = []
        found: dict = {}   # part -> its conflicts
        for c in _tied_conflicts(score, mi):
            for pi in dict.fromkeys(pi for pi, _ in c.notes):
                found.setdefault(pi, []).append(c)
        for pi in sorted(found):
            kept[mi].append(SuspectIssue(pi, mi, kind="accidentals", text=(
                "altération différente d'une autre partie pour la même note au même moment (sons réels)"),
                ids=_conflict_ids(pi, found[pi]), conflicts=found[pi]))
        out += kept[mi]
    return out


def _tied_conflicts(score, mi) -> list:
    """Conflicts without a majority of a measure, one per group of notes to compare with each other."""
    groups: list = []   # [{id(note): entry of _sounding_rows}]
    for _me, nb, ranked in _conflicts(score, mi):
        if len(ranked[0][1]) != len(ranked[1][1]):
            continue
        new = {id(x[1]): x for x in nb}
        for g in [g for g in groups if not new.keys().isdisjoint(g)]:
            groups.remove(g)
            new = {**g, **new}
        groups.append(new)
    return [AccidentalConflict("|".join(sorted(f"{x[1].id}:{x[4]}:{x[2]}" for x in g.values())), mi,
                               [(x[0], x[1].id) for x in sorted(g.values(), key=lambda x: (x[0], -x[4]))])
            for g in groups]


def _conflict_ids(pi, conflicts) -> list:
    return list(dict.fromkeys(i for c in conflicts for p, i in c.notes if p == pi))


def conflict_accepted(score, c) -> bool:
    """Conflict accepted as it is, or one of its measures declared correct: the notes of the other parts
    are not in error either."""
    from .page_state import is_ok
    return c.key in score.accidentals_ok or any(
        is_ok(score, score.parts[pi].measures[c.measure_index], "accidentals") for pi in {pi for pi, _ in c.notes})


def split_accepted(score, issue) -> tuple:
    """(issue limited to the conflicts left to check, issue limited to the accepted ones); None: there are none."""
    done = [c for c in issue.conflicts if conflict_accepted(score, c)]
    if not done:
        return issue, None
    left = [c for c in issue.conflicts if c not in done]
    return tuple(replace(issue, conflicts=cs, ids=_conflict_ids(issue.part_index, cs)) if cs else None
                 for cs in (left, done))


def accept_conflicts(score, conflicts) -> None:
    """These notes are right as they are: no longer reported until one of them changes."""
    score.accidentals_ok += [c.key for c in conflicts if c.key not in score.accidentals_ok]


def check_conflicts_again(score, conflicts) -> None:
    """Undoes accept_conflicts, and "accidentals" declared correct on the measures concerned."""
    keys = {c.key for c in conflicts}
    score.accidentals_ok = [k for k in score.accidentals_ok if k not in keys]
    for c in conflicts:
        for pi, _ in c.notes:
            mid = score.parts[pi].measures[c.measure_index].id
            ent = score.measures_ok.get(mid)
            if ent and "accidentals" in ent[1]:
                kinds = [k for k in ent[1] if k != "accidentals"]
                if kinds:
                    score.measures_ok[mid] = [ent[0], kinds]
                else:
                    del score.measures_ok[mid]


@attributes_once
def share_dynamics(score) -> int:
    """Full score: two parts with the same rhythm in a measure; a dynamic written in one is
    copied into the other at the same place. No copy if one of the two was not playing in the
    previous measure (separate entry: the dynamic may legitimately differ)."""
    from .model import Direction
    from .timing import voice_quarters
    n = 0
    parts = score.parts
    n_meas = max((len(p.measures) for p in parts), default=0)

    def plays(p, mi):
        return mi >= 0 and mi < len(p.measures) and any(not e.is_rest for e in p.measures[mi].events)

    for mi in range(n_meas):
        groups: dict = {}
        for pi, p in enumerate(parts):
            if mi >= len(p.measures) or p.staff_lines == 1:
                continue
            m = p.measures[mi]
            if not m.events or any(e.measure_rest for e in m.events) or len(m.voices()) != 1:
                continue
            v = m.voices()[0]
            if voice_quarters(m, v) != score.expected_quarters(p, mi):
                continue
            seq = [e for e in m.voice_events(v) if not e.grace]
            if sum(1 for e in seq if not e.is_rest) < 1:
                continue
            key = tuple((e.is_rest, e.duration_type, e.dots, e.tuplet) for e in seq)
            groups.setdefault(key, []).append((pi, m, seq))
        for members in groups.values():
            if len(members) < 2:
                continue
            for k in range(len(members[0][2])):
                found = None
                for pi, m, seq in members:
                    dyn = [d for d in m.directions if d.kind == "dynamic" and d.event_id == seq[k].id]
                    if dyn:
                        found = (pi, dyn[0])
                        break
                if found is None:
                    continue
                src_pi, dyn = found
                for pi, m, seq in members:
                    if pi == src_pi:
                        continue
                    if any(d.kind == "dynamic" and d.event_id == seq[k].id for d in m.directions):
                        continue
                    if any(d.kind == "dynamic" and d.event_id in {e.id for e in seq[max(0, k - 1):k + 2]}
                           for d in m.directions):
                        continue
                    # separate entry: one of the two was not playing in the previous measure
                    if mi > 0 and (not plays(parts[pi], mi - 1) or not plays(parts[src_pi], mi - 1)):
                        continue
                    m.directions.append(Direction(kind="dynamic", value=dyn.value, placement=dyn.placement,
                                                  event_id=seq[k].id, voice=seq[k].voice))
                    n += 1
            n += _share_wedges(members, parts, plays, mi)
    return n


def _share_wedges(members, parts, plays, mi) -> int:
    """Same rhythm in the measure, same family: a hairpin that starts and ends in the measure of one part is
    copied to the parts of the family that have none there (violins 1 and 2…)."""
    from . import dictionaries as dic
    from .model import Direction
    n = 0

    def fam(pi):
        p = parts[pi]
        return dic.family_of(getattr(p, "instrument", "") or p.name) or ""

    for pi, m, seq in members:
        pos = {e.id: k for k, e in enumerate(seq)}
        starts = [d for d in m.directions if d.kind == "wedge" and d.value in ("crescendo", "diminuendo")
                  and d.event_id in pos]
        for st in starts:
            k0 = pos[st.event_id]
            stop = next((d for d in m.directions if d.kind == "wedge" and d.value == "stop" and d.event_id in pos
                         and pos[d.event_id] >= k0), None)
            if stop is None:
                continue
            k1 = pos[stop.event_id]
            for pj, mj, seqj in members:
                if pj == pi or not fam(pi) or fam(pj) != fam(pi):
                    continue
                if any(d.kind == "wedge" for d in mj.directions):
                    continue   # its own hairpins (read): left as they are
                if mi > 0 and (not plays(parts[pj], mi - 1)) != (not plays(parts[pi], mi - 1)):
                    continue   # separate entry
                mj.directions.append(Direction(kind="wedge", value=st.value, placement=st.placement,
                                               event_id=seqj[k0].id, voice=seqj[k0].voice))
                mj.directions.append(Direction(kind="wedge", value="stop", placement=stop.placement,
                                               event_id=seqj[k1].id, after=stop.after, voice=seqj[k1].voice))
                n += 1
    return n


# ----------------------------------------------------------------- controls (error list)
def repeated_accidentals(score, kept: dict | None = None) -> list:
    """kept: see suspects."""
    out = []
    kept = {} if kept is None else kept
    for pi, part in enumerate(score.parts):
        for mi, m in enumerate(part.measures):
            if (pi, mi) in kept:
                out += kept[pi, mi]
                continue
            kept[pi, mi] = []
            if not any(nt.accidental for e in m.events for nt in e.notes):
                continue
            seen: dict = {}
            hit = []
            for _, _, e in _onsets(m):
                if e.grace:
                    continue
                for nt in e.notes:
                    if nt.accidental not in ACCIDENTAL_ALTER or nt.tie_stop:
                        continue
                    k = (nt.pitch.step, nt.pitch.octave)
                    a = ACCIDENTAL_ALTER[nt.accidental]
                    if seen.get(k) == a:
                        hit.append(nt.id)
                    seen[k] = a
            if hit:
                kept[pi, mi] = [SuspectIssue(pi, mi, kind="repeated_accidental",
                                             text="altération répétée pour la même note dans la mesure", ids=hit)]
                out += kept[pi, mi]
    return out


def monophonic(score) -> list:
    if score.kind == "score" or len(score.parts) != 1:
        return []
    part = score.parts[0]
    ent = _entry(part)
    if ent is None or ent.get("family") not in MONO_FAMILIES or _players(part) >= 2:
        return []
    out = []
    for mi, m in enumerate(part.measures):
        evs = [e for e in m.events if not e.cue and not e.grace]
        voices = {e.voice for e in evs if not e.measure_rest and not e.is_rest}
        chord = any(len(e.notes) >= 2 for e in evs if not e.is_rest)
        if chord or len(voices) >= 2:
            out.append(SuspectIssue(0, mi, kind="monophonic", text=(
                "accord" if chord else "plusieurs voix") + f" sur un instrument monodique ({dic.display_name(ent['name'])})"))
    return out


def out_of_range(score) -> list:
    """Notes left outside the instrument's range (not corrected): to check."""
    from . import conductor_rules as CR
    out = []
    for pi, mi, ev, nt in CR.out_of_range_notes(score):
        from .model import STEP_LABELS_FR
        name = STEP_LABELS_FR.get(nt.pitch.step, nt.pitch.step) + {1: "♯", -1: "♭", 2: "𝄪", -2: "𝄫"}.get(
            nt.pitch.alter, "") + str(nt.pitch.octave)
        out.append(SuspectIssue(pi, mi, ev.voice, "range",
                                f"{name} hors de la tessiture de l'instrument (lecture à vérifier)"))
    seen = {(i.part_index, i.measure_index, i.text) for i in out}
    for s in spans(score):   # staff shared by several instruments: within the range of each one
        for g in s.guests if not s.share.split else ():
            rng = CR.part_range(score.parts[g])
            for mi in range(s.first, min(s.last + 1, len(score.parts[s.host].measures))) if rng is not None else ():
                for ev in score.parts[s.host].measures[mi].events:
                    for nt in ev.notes:
                        text = (f"{nt.pitch.label()} hors de la tessiture de « {score.parts[g].full_name()} », qui joue "
                                "sur la même portée")
                        if not rng[0] <= nt.pitch.midi() <= rng[1] and (s.host, mi, text) not in seen:
                            seen.add((s.host, mi, text))
                            out.append(SuspectIssue(s.host, mi, ev.voice, "range", text))
    return out


def part_lengths(score) -> list:
    """Parts in sequence merged into a full score: a part shorter or longer than most (misread
    multi-measure rest, missing or extra measures) shifts everything that follows relative to
    the other parts."""
    if (getattr(score, "project_type", "") or "") != "parts" or not getattr(score, "rebuild_conductor", False):
        return []
    from collections import Counter

    def pad(m):
        return m.bbox is None and not m.directions and len(m.events) == 1 and m.events[0].measure_rest \
            and not m.time and m.key is None and m.clef is None
    out = []
    from .parts_align import is_align_pad
    for pi, p in enumerate(score.parts):
        # rests added to realign the part on a common landmark (start of a section)
        k = 0
        ms = p.measures
        while k < len(ms):
            if not is_align_pad(ms[k]):
                k += 1
                continue
            j = k
            while j < len(ms) and is_align_pad(ms[j]):
                j += 1
            n_ = j - k
            out.append(SuspectIssue(pi, k, kind="length", text=(
                f"{n_} mesure(s) de pause ajoutée(s) ici pour recaler la partie sur les autres au début de la "
                "section suivante : cette partie a lu moins de mesures dans la section (mesure ou pause de "
                "plusieurs mesures manquée ?), ou une autre partie en a lu en trop. Corriger la section puis "
                "supprimer ces mesures si besoin.")))
            k = j
    lens = []
    for pi, p in enumerate(score.parts):
        n = len(p.measures)
        while n and pad(p.measures[n - 1]):
            n -= 1
        lens.append(n)
    if len(lens) < 2:
        return out
    ref, cnt = Counter(lens).most_common(1)[0]
    if cnt < 2:
        return out
    for pi, n in enumerate(lens):
        if n == ref or n == 0:
            continue
        d = ref - n
        mi = min(n, ref) if d > 0 else ref
        mi = max(0, min(mi, len(score.parts[pi].measures) - 1))
        out.append(SuspectIssue(pi, mi, kind="length", text=(
            (f"Partie plus courte de {abs(d)} mesure(s)" if d > 0 else f"Partie plus longue de {abs(d)} mesure(s)")
            + " que la plupart des autres "
            f"({n} au lieu de {ref}) : pause de plusieurs mesures mal lue, mesures manquées ou en trop ? "
            "Tout ce qui suit l'écart est décalé dans le conducteur.")))
    return out


def missed_time_change(score, kept: dict | None = None) -> list:
    """Forgotten time signature: from a measure on, several consecutive columns are wrong in
    most parts and have the same duration there, other than that of the current time
    signature (12/8 not read after a 3/4). Reported at the first measure of the run. kept: see suspects."""
    if not score.parts:
        return []
    from collections import Counter
    parts = score.parts
    kept = {} if kept is None else kept
    n = max(len(p.measures) for p in parts)

    def dur(m):
        vs: dict = {}
        for e in m.events:
            if e.grace:
                continue
            if e.measure_rest:
                return None
            vs[e.voice] = vs.get(e.voice, 0) + e.quarters()
        return max(vs.values()) if vs else None

    def col(mi):
        """(read durations, number of wrong measures, counted measures) of the column."""
        if mi not in kept:
            kept[mi] = count(mi)
        return kept[mi]

    def count(mi):
        ds, wrong, tot = [], 0, 0
        for p in parts:
            if mi >= len(p.measures) or getattr(p.measures[mi], "repeat_bars", 0):
                continue
            d = dur(p.measures[mi])
            if d is None:
                continue
            tot += 1
            ds.append(d)
            wrong += d != score.expected_quarters(p, mi)
        return ds, wrong, tot

    def bad(c):
        return c[2] > 0 and c[1] >= max(1, 0.5 * c[2])
    out = []
    mi = 0
    while mi < n:
        c0 = col(mi)
        if not bad(c0):
            mi += 1
            continue
        pool = list(c0[0])
        k = mi + 1
        while k < n and not any(k < len(p.measures) and p.measures[k].time for p in parts):
            ck = col(k)
            if not bad(ck):
                break
            pool += ck[0]
            k += 1
        exp = score.expected_quarters(parts[0], mi)
        if k - mi >= 4 and pool and not is_free(score.attributes_at(parts[0], mi)[2]):
            q, cnt = Counter(pool).most_common(1)[0]
            if q != exp and cnt >= 0.3 * len(pool) and sum(1 for d in pool if d == exp) <= 0.25 * len(pool):
                _c, _k, t = score.attributes_at(parts[0], mi)
                q_ = Fraction(q)
                sug = f"{int(q_)}/4" if q_.denominator == 1 else (
                    f"{int(q_ * 2)}/8" if (q_ * 2).denominator == 1 else "")
                if q_ == 6:
                    sug = "6/4 ou 12/8"
                elif q_ == 3 and t[1] == 8:
                    sug = "3/4 ou 6/8"
                out.append(SuspectIssue(0, mi, kind="time_signature", text=(
                    f"Chiffrage oublié ? À partir d'ici, {k - mi} mesures de suite sont fausses et durent le plus "
                    f"souvent {q_} noire(s), au lieu de {t[0]}/{t[1]}"
                    + (f" : ajouter un chiffrage ({sug}) ?" if sug else "."))))
        mi = max(k, mi + 1)
    return out


def system_shift(score) -> list:
    """Measures of one column read on different systems (full score), or at different places of the
    same system (barline missing on one staff): parts shifted against each other. Reported at the
    first measure of each run."""
    from . import system_align
    bad = system_align.misaligned_columns(score)
    out = []
    prev = None
    for mi in system_align.shifted_columns(score):
        if mi not in bad and (prev is None or mi != prev + 1):
            out.append(SuspectIssue(0, mi, kind="length", text=(
                "Portées décalées : à partir d'ici, les portées du système n'ont pas les mêmes mesures (barre de "
                "mesure manquante ou en trop sur l'une d'elles). Édition ▸ Portées ▸ Réaligner les parties sur les "
                "systèmes pour les remettre en place.")))
        prev = mi
    prev = None
    for mi in bad:
        if prev is None or mi != prev + 1:
            out.append(SuspectIssue(0, mi, kind="length", text=(
                "Parties décalées : cette mesure mêle des mesures de systèmes différents selon les parties. "
                "Édition ▸ Portées ▸ Réaligner les parties sur les systèmes pour les remettre en place.")))
        prev = mi
    return out


def suspects(score, kept: dict | None = None) -> list:
    """"To check" controls for the error list. kept: results of the controls that look at one measure, or at one
    column of measures, at a time; those found there are used as they are (live_checks forgets those of the measures
    changed since)."""
    from .model import attributes_memo
    from .tones import changes_memo
    out = []
    # (key signature at the start of a line: no longer reported — the expected key signature, voted by the
    # other staves, is the right one)
    with attributes_memo(), changes_memo():   # read-only controls: clefs / key signatures computed once
        for fn in (repeated_accidentals, monophonic, accidental_conflicts, out_of_range, part_lengths,
                   missed_time_change, system_shift):
            try:
                if kept is not None and fn in (repeated_accidentals, accidental_conflicts, missed_time_change):
                    out += fn(score, kept.setdefault(fn.__name__, {}))
                else:
                    out += fn(score)
            except Exception:  # noqa: BLE001
                pass
    # a single line per measure and per kind of control
    seen, uniq = set(), []
    for i in out:
        k = (i.part_index, i.measure_index, i.kind)
        if k not in seen:
            seen.add(k)
            uniq.append(i)
    return uniq
