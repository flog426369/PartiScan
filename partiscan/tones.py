"""Keys of an instrument that changes key during a piece (natural horns and trumpets: "in E",
then "in F"…). The part lists the keys used (Part.tones, the first one is the starting key); a
measure marks a change (Measure.tone). Each key can be written without a key signature (natural
brass: accidentals before the notes), which depends on the context.

The transposition in force at a measure replaces Part.transpose_chromatic / transpose_diatonic
(which stay those of the starting key) wherever the written key signature or the concert pitch
is computed."""
from __future__ import annotations

import threading
from contextlib import contextmanager

from . import dictionaries as dic


def tone_id(key: str, octave: int) -> str:
    return f"{key}:{int(octave)}"


def parse_tone(tid: str) -> tuple[str, int]:
    key, _, octv = (tid or "").partition(":")
    try:
        return key or "C", int(octv or 0)
    except ValueError:
        return key or "C", 0


def start_tone(part) -> dict:
    """Starting key of the part, from its transposition (and its first declared key: key signature
    or not)."""
    c, d = part.transpose_chromatic or 0, part.transpose_diatonic or 0
    key, octv = getattr(part, "instrument_key", "") or "C", int(getattr(part, "octave", 0) or 0)
    if dic.transposition_of(key, octv) != (c, d):
        key, octv = next(((k, o) for k in dic.TRANSPOSING_KEYS for o in range(-3, 4)
                          if dic.transposition_of(k, o) == (c, d)), (key, octv))
    tones = list(getattr(part, "tones", None) or [])
    no_key = bool(tones[0].get("no_key")) if tones else False
    return {"key": key, "octave": octv, "no_key": no_key}


def part_tones(part) -> list[dict]:
    """Keys of the part: the starting key first, then the other keys declared (no duplicate)."""
    first = start_tone(part)
    out = [first]
    seen = {tone_id(first["key"], first["octave"])}
    for t in list(getattr(part, "tones", None) or [])[1:]:
        tid = tone_id(t.get("key", "C"), t.get("octave", 0))
        if tid not in seen:
            seen.add(tid)
            out.append({"key": t.get("key", "C"), "octave": int(t.get("octave", 0) or 0),
                        "no_key": bool(t.get("no_key"))})
    return out


def find_tone(part, tid: str) -> dict:
    for t in part_tones(part):
        if tone_id(t["key"], t["octave"]) == tid:
            return t
    key, octv = parse_tone(tid)
    return {"key": key, "octave": octv, "no_key": False}


_CHANGES_MEMO = threading.local()   # (the reading applies its rules in its own thread)


@contextmanager
def changes_memo():
    """Read-only passes over the whole score (checks): has_changes computed once per part instead of
    once per measure."""
    outer = getattr(_CHANGES_MEMO, "tab", None) is not None
    if not outer:
        _CHANGES_MEMO.tab = {}
    try:
        yield
    finally:
        if not outer:
            _CHANGES_MEMO.tab = None


def has_changes(part) -> bool:
    memo = getattr(_CHANGES_MEMO, "tab", None)
    if memo is not None:
        r = memo.get(id(part))
        if r is None:
            r = memo[id(part)] = (part, any(getattr(m, "tone", "") for m in part.measures))
        return r[1]
    return any(getattr(m, "tone", "") for m in part.measures)


def tone_at(part, mi: int) -> dict:
    """Key of the instrument in force at the measure of index mi."""
    if has_changes(part):
        for k in range(min(mi, len(part.measures) - 1), -1, -1):
            tid = getattr(part.measures[k], "tone", "")
            if tid:
                return find_tone(part, tid)
    return start_tone(part)


def transposition_at(part, mi: int) -> tuple[int, int]:
    """(semitones, steps) written → concert pitch at the measure of index mi."""
    if not has_changes(part):
        return part.transpose_chromatic or 0, part.transpose_diatonic or 0
    t = tone_at(part, mi)
    return dic.transposition_of(t["key"], t["octave"])


def shift_at(part, mi: int) -> int:
    """Written key signature − concert key signature at the measure (fifths)."""
    return dic.key_shift(transposition_at(part, mi)[0])


def no_key_at(part, mi: int) -> bool:
    """The instrument is written without a key signature (natural horn…). The setting is global
    for the instrument (Part.no_key, decided in December 2026); a project saved before, where some of
    its keys were written without a key signature, has the whole instrument without one."""
    if getattr(part, "no_key", False):
        return True
    return any(t.get("no_key") for t in (getattr(part, "tones", None) or []) if isinstance(t, dict))


def _norm(k: int) -> int:
    while k > 7:
        k -= 12
    while k < -7:
        k += 12
    return k


def written_key(part, mi: int, concert: int) -> int:
    """Written key signature of the part at the measure for a concert key signature."""
    if no_key_at(part, mi):
        return 0
    return _norm(concert + shift_at(part, mi))


def tone_label(t: dict) -> str:
    """"Mi", "Fa", "Mi♭ (octave -1)"… (French; translated by the interface)."""
    name = dic.display_key(t.get("key", "C"))
    return name


def change_text(t: dict, lang: str = "fr") -> str:
    """Indication written above the staff at a change: "in Fa", "in Mi♭" (lang: language of the
    instrument names of the export: "in F", "in E♭")."""
    fr = dic.display_key(t.get("key", "C"))
    if lang and lang != "fr":
        try:
            from .i18n_instruments import _COL, KEYS
            col = _COL.get(lang)
            if col is not None and fr in KEYS:
                fr = KEYS[fr][col]
        except Exception:  # noqa: BLE001
            pass
    return f"in {fr}"


def _unpitched(part) -> bool:
    for m in part.measures:
        if m.clef is not None:
            return m.clef.sign == "percussion"
    return False


def concert_key_at(score, mi: int, skip=()) -> int | None:
    """Concert key signature at the measure, voted by the pitched parts written with a key
    signature (except those of skip)."""
    return _vote([(p, score.attributes_at(p, mi)[1], shift_at(p, mi)) for p in score.parts
                  if not (p in skip or mi >= len(p.measures) or _unpitched(p) or no_key_at(p, mi))])


def _vote(rows) -> int | None:
    """Concert key signature most often found. rows: [(part, its written key signature, shift_at)]."""
    from collections import Counter
    votes = Counter(_norm(key - shift) for _p, key, shift in rows)
    return votes.most_common(1)[0][0] if votes else None


def ensure_tone(part, t: dict) -> str:
    """Declares the key t in the part (Part.tones) if it is not there yet; returns its id."""
    tones = part_tones(part)
    tid = tone_id(t["key"], t["octave"])
    for x in tones:
        if tone_id(x["key"], x["octave"]) == tid:
            if "no_key" in t:
                x["no_key"] = bool(t["no_key"])
            break
    else:
        tones.append({"key": t["key"], "octave": int(t["octave"]), "no_key": bool(t.get("no_key"))})
    part.tones = tones
    return tid


def piece_keys(score) -> dict | None:
    """Full score: {measure: concert key signature} of the piece at its start and at each change, voted by all the
    instruments. None when there are too few of them to tell."""
    ps = [p for p in score.parts if p.measures and not _unpitched(p) and not no_key_at(p, 0)]
    if getattr(score, "kind", "") != "score" or len(ps) < 3:
        return None
    force = {}   # id(part) → key signature in force at each measure
    for p in ps:
        key, row = 0, []
        for m in p.measures:
            key = key if m.key is None else m.key
            row.append(key)
        force[id(p)] = row
    out: dict = {}
    last = None
    with changes_memo():
        for k in sorted({0} | {k for p in score.parts for k, m in enumerate(p.measures) if m.key is not None}):
            rows = [(p, force[id(p)][k], shift_at(p, k)) for p in ps if k < len(p.measures)]
            c = NO_SIGNS if _no_signs(rows) else _vote(rows)
            if c is not None and c != last:
                out[k] = last = c
    return out if 0 in out else None


NO_SIGNS = "none"    # nobody has a key signature there, transposing instruments included


def _no_signs(rows) -> bool:
    """Passage written without any key signature, whatever the key of the instruments. rows: see _vote."""
    from .layout import _flexible
    told = [key for p, key, shift in rows if shift
            and (not _flexible(p) or "clarinet" in (p.instrument or p.name or "").lower())]
    return len(told) >= 2 and told.count(0) >= 0.8 * len(told) and \
        sum(1 for _p, key, _s in rows if key == 0) >= 0.8 * len(rows)


def follow_piece(score, part, keys: dict | None, m0: int = 0, m1: int | None = None, respell: bool = True) -> bool:
    """Written key signatures of the part on the measures m0..m1 (all by default): those of the piece (piece_keys) for the
    key the instrument is in at each place, whatever was written there before. The accidentals are never changed, only
    the pitches follow. To call after any change of instrument, of key of an instrument, or of the staff given to it.
    respell False: the caller gives the pitches again itself, once, after several changes."""
    if not keys or not part.measures or _unpitched(part):
        return False
    from .model import respell_measures
    n = len(part.measures)
    m1 = n - 1 if m1 is None else min(m1, n - 1)
    at = sorted(keys)

    def piece(k):
        return keys[max((a for a in at if a <= k), default=at[0])]
    after = score.attributes_at(part, m1 + 1)[1] if m1 + 1 < n else None
    for k in range(m0, m1 + 1):
        m = part.measures[k]
        c = piece(k)
        m.key = (0 if c == NO_SIGNS else written_key(part, k, c)) \
            if k in (0, m0) or k in keys or getattr(m, "tone", "") else None
    if after is not None and part.measures[m1 + 1].key is None:
        part.measures[m1 + 1].key = after    # the rest of the part keeps its own
    for k in range(m0, min(m1 + 2, n)):
        m = part.measures[k]
        if k and m.key is not None and not getattr(m, "tone", "") and m.key == score.attributes_at(part, k - 1)[1]:
            m.key = None
    if respell:
        respell_measures(score, part, range(m0, n))
    return True


def declare_changes(part) -> None:
    """The keys of the changes placed on the measures are listed in the part (Part.tones): pages merged
    into the score bring their measures, not the list."""
    for m in part.measures:
        if getattr(m, "tone", ""):
            key, octv = parse_tone(m.tone)
            ensure_tone(part, {"key": key, "octave": octv})


def rewrite_keys(score, part, m0: int, m1: int, concerts: dict | None = None) -> None:
    """Written key signatures of the part on the measures m0..m1 recomputed for the key of the
    instrument in force there (concert key signature unchanged). concerts: {measure: concert key
    signature} known beforehand (otherwise voted by the other parts). The accidentals read
    before the notes are never changed: the pitches follow the new key signature."""
    from .model import respell_measures
    n = len(part.measures)
    m1 = min(m1, n - 1)
    todo = [k for k in range(m0, m1 + 1) if k == m0 or part.measures[k].key is not None
            or getattr(part.measures[k], "tone", "")]
    if m1 + 1 < n:
        todo.append(m1 + 1)
    # key signature changes of the piece that this part had missed (given in concerts)
    todo = sorted(set(todo) | {k for k in (concerts or {}) if m0 <= k <= m1})
    for k in todo:
        c = (concerts or {}).get(k)
        if c is None:
            c = concert_key_at(score, k, skip=(part,))
        if c is None:
            continue
        part.measures[k].key = written_key(part, k, c)
    # repetitions of the key signature in force removed (except at the start of the piece)
    for k in todo:
        if k > 0 and part.measures[k].key is not None \
                and part.measures[k].key == score.attributes_at(part, k - 1)[1] \
                and not getattr(part.measures[k], "tone", ""):
            part.measures[k].key = None
    respell_measures(score, part, range(m0, n))


def key_from_tone(score, part, k: int) -> bool:
    """The key signature written at the measure only follows the change of key of the instrument placed
    there: the piece itself keeps its key signature."""
    if not 0 < k < len(part.measures) or not getattr(part.measures[k], "tone", "") or part.measures[k].key is None:
        return False
    if no_key_at(part, k):
        return True
    return _norm(score.attributes_at(part, k)[1] - shift_at(part, k)) == \
        _norm(score.attributes_at(part, k - 1)[1] - shift_at(part, k - 1))


def fix_tone_keys(score) -> list[tuple[int, int]]:
    """Written key signature at each change of key of the instrument brought back in line with the
    concert key signature (key signature change placed before the change of key of the instrument,
    project saved before the rule: the horn in G kept the key signature of the horn in E). Only the
    pitches follow; the accidentals read are never changed. Returns the (part, measure) changed."""
    from .model import respell_measure
    out = []
    for pi, p in enumerate(score.parts):
        if not has_changes(p) or _unpitched(p):
            continue
        n = len(p.measures)
        for k in range(1, n):
            if not getattr(p.measures[k], "tone", ""):
                continue
            if no_key_at(p, k):
                want = 0
            else:
                c = concert_key_at(score, k, skip=(p,))
                if c is None and not no_key_at(p, k - 1):
                    c = _norm((score.attributes_at(p, k - 1)[1] or 0) - shift_at(p, k - 1))
                if c is None:
                    continue
                want = written_key(p, k, c)
            if score.attributes_at(p, k)[1] == want:
                continue
            p.measures[k].key = want
            out.append((pi, k))
            nxt = next((j for j in range(k + 1, n) if getattr(p.measures[j], "tone", "")), n)
            for j in range(k, nxt):
                respell_measure(score, p, j)
    return out


def clear_percussion_keys(score) -> list[tuple[int, int]]:
    """Under a percussion clef there is never a key signature: key signature 0 where the clef
    becomes percussion, key signature changes ignored while it is in force, and the key signature
    of the piece back when a pitched clef returns. Returns the (part, measure) changed."""
    from .model import respell_measure
    out = []
    for pi, p in enumerate(score.parts):
        if not any((m.clef is not None and m.clef.sign == "percussion")
                   or any(getattr(e, "clef", None) is not None and e.clef.sign == "percussion" for e in m.events)
                   for m in p.measures):
            continue
        clef, shadow, cur = None, None, None
        for k, m in enumerate(p.measures):
            if m.key is not None:
                shadow = m.key   # key signature of the piece, percussion aside
            clef = m.clef or clef
            perc = clef is not None and clef.sign == "percussion"
            want = 0 if perc else shadow
            if want is not None:
                if k == 0 or cur != want:
                    if m.key != want:
                        m.key = want
                        out.append((pi, k))
                        if not perc:
                            respell_measure(score, p, k)
                elif m.key is not None and m.key != want:
                    m.key = None
                    out.append((pi, k))
            if m.key is not None:
                cur = m.key
            for e in m.events:   # clef change in the middle of the measure
                if getattr(e, "clef", None) is not None:
                    clef = e.clef
    return out


def concert_map(score, part) -> dict:
    """{measure: concert key signature} at the start and at each key signature or instrument key
    change of the part: read on the part itself, or voted by the other parts where it is written
    without a key signature."""
    out = {}
    full = getattr(score, "kind", "") == "score"
    others = set()
    if full:
        # measures where the other parts change key signature
        for q in score.parts:
            if q is not part and not _unpitched(q):
                others.update(k for k, m in enumerate(q.measures) if k and m.key is not None)
    for k, m in enumerate(part.measures):
        if not (k == 0 or m.key is not None or getattr(m, "tone", "") or k in others):
            continue
        c = None
        if no_key_at(part, k) or (getattr(score, "kind", "") == "score"):
            # full score: the concert key voted by the other parts (the part's own key signature may be
            # misread, or written for its former key: cornet in A with the key signature of B♭)
            c = concert_key_at(score, k, skip=(part,))
        if c is None and not no_key_at(part, k):
            c = _norm(score.attributes_at(part, k)[1] - shift_at(part, k))
        if c is not None:
            out[k] = c
    return out


def keys_shown(part) -> list[str]:
    """Keys of the instrument to show after its name ("Cor en Mi♭ / Sol"): the starting key then those of
    the changes, in the order of the piece; a single key: the sounding key ("" if not worth showing)."""
    from .dictionaries import sounding_key
    first = sounding_key(part)
    ms = getattr(part, "measures", None)
    out = []
    if ms is not None and has_changes(part):
        out.append(start_tone(part)["key"])
        for m in ms:
            tid = getattr(m, "tone", "")
            if tid:
                k = parse_tone(tid)[0]
                if k not in out:
                    out.append(k)
    elif ms is None and len(getattr(part, "tones", None) or []) > 1:
        out = [first or (getattr(part, "instrument_key", "") or "C")]
        for t in part.tones[1:]:
            k = t.get("key", "C")
            if k not in out:
                out.append(k)
    if len(out) > 1:
        return out
    return [first] if first else []
