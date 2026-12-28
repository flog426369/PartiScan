"""Singers of an opera: who is who from one page to the next.

A character is printed in full on its first page ("Le Comte", "Rosalba 1re cousine") and shortened afterwards ("C.",
"Ros."), read more or less well by the OCR ("Ros,", "R0s."), and shown only on the systems where it sings. The names of
all pages are put together here: every form of a name is rewritten as one name, the fullest one read, so that the staff
goes to the same part everywhere. The choir ("S.", "T.", "B.") is told from the instruments with the same abbreviation
by its place, between the winds and the violins.

Only used when voices are named somewhere in the score: in front of a percussion section, an unknown name is that of an
instrument."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from . import dictionaries as dic

_VOICE = {"s": "Soprano", "sop": "Soprano", "soprano": "Soprano", "ms": "Mezzo-soprano", "mezzo": "Mezzo-soprano",
          "a": "Alto Voice", "c": "Alto Voice", "alt": "Alto Voice", "t": "Tenor", "ten": "Tenor", "tenor": "Tenor",
          "b": "Bass Voice", "bas": "Bass Voice", "bass": "Bass Voice", "basse": "Bass Voice", "bar": "Baritone"}
_LETTERS = {"s": 0, "ms": 1, "a": 2, "c": 2, "t": 3, "b": 5}   # one-letter names of a choir, from top to bottom
_SMALL = {"le", "la", "les", "l", "un", "une", "de", "du", "des", "d", "et", "the", "of", "il", "lo", "gli", "i", "der",
          "die", "das", "von", "und", "el", "don"}
_SPLIT = re.compile(r"[a-z]+")
_PART = re.compile(r"(.*[^\W\d_]{3,}.*?)[\s.]+([STB])\.?$")   # "Soldats T.": half of a choir
_PART_FIRST = re.compile(r"([STB])\.\s+(.*[^\W\d_]{3,}.*)$")   # "T. Amis du": the same, its name on several lines


def _norm(text: str) -> str:
    """Name without accents, punctuation and ordinal marks: "1er Buv.", "1“ Buv,", "1eBuv." → "1buv"."""
    t = re.sub(r"[^a-z0-9]", "", dic.fold(text or ""))
    return re.sub(r"^(\d)(?:ere|eme|er|re|nd|me|[eron])(?=[b-df-hj-np-tv-z][a-z])", r"\1", t)


def _number(key: str) -> str:
    return key[0] if key[:1].isdigit() else ""


def _alike(a: str, b: str) -> bool:
    """The same abbreviation, one letter misread."""
    from .score_names import distance
    if _number(a) != _number(b) or min(len(a), len(b)) < 3:
        return False
    return distance(a, b) <= (1 if max(len(a), len(b)) < 8 else 2)


def fits(short: str, full: str) -> int:
    """How well an abbreviation stands for a full name: 4 beginning of the name, 3 of its main word, 2 of another word,
    1 initials, 0 not at all. Numbers must agree ("2e Buv." is not "1er Buveur")."""
    a, b = _norm(short), _norm(full)
    if not a or not b or _number(a) != _number(b):
        return 0
    la = a.lstrip("0123456789")
    if not la:
        return 0
    words = _SPLIT.findall(re.sub(r"\d+\s*(?:ere|eme|er|re|nd|me|[eo°º])?(?![a-z])", " ", dic.fold(full)))
    main = [w for w in words if w not in _SMALL] or words
    if len(la) >= 2 and b.lstrip("0123456789").startswith(la):
        return 4
    if len(la) >= 2 and main and main[0].startswith(la):
        return 3
    if len(la) >= 3 and any(w.startswith(la) for w in main):
        return 2
    initials = "".join(w[0] for w in words)
    if len(la) >= 2 and la in (initials, "".join(w[0] for w in main)):
        return 1
    return 0


class _Row:
    __slots__ = ("sys", "k", "text", "key", "ins", "sure", "zone")


def _rows(staves) -> list:
    """Named staves with their place: zone, between the last wind instrument or kettledrums and the first strings."""
    systems = defaultdict(list)
    for s in staves:
        systems[s.page, s.system].append(s)
    out = []
    for at, ss in systems.items():
        low = next((k for k, s in enumerate(ss) if s.sure and s.alone in ("Violin", "Viola", "Cello", "Double Bass")
                    and _norm(s.read) not in _VOICE), None)
        if low is None:
            continue
        top = max((k for k, s in enumerate(ss[:low]) if s.sure and _norm(s.read) not in _VOICE and (
            dic.family_of(s.ins or s.alone) in ("woodwinds", "brass") or s.ins == "Timpani")), default=-1)
        for k, s in enumerate(ss):
            if not s.read:
                continue
            r = _Row()
            r.sys, r.k, r.text, r.key = at, k, s.read, _norm(s.read)
            r.ins, r.sure, r.zone = s.alone, s.sure, top < k < low
            out.append(r)
    return out


def _voices(rows) -> bool:
    """Voices are named in the score: "Soprano", "Ténor", "Soldats T." above "Soldats B.", "S." "T." "B." in a row."""
    by = defaultdict(list)
    for r in rows:
        if not r.zone:
            continue
        if r.ins and r.sure and dic.family_of(r.ins) == "voices" and len(r.key) > 3:
            return True
        by[r.sys].append(r)
    for rs in by.values():
        for a, b in zip(rs, rs[1:]):
            if b.k != a.k + 1:
                continue
            if a.key in _LETTERS and b.key in _LETTERS and _LETTERS[a.key] < _LETTERS[b.key]:
                return True
            x, y = _PART.match(a.text), _PART.match(b.text)
            if x and y and _norm(x[1]) == _norm(y[1]) and x[2] != y[2]:
                return True
    return False


def _choir(rows, out) -> set:
    """"S.", "T.", "B." in the place of the singers: the choir. "T." under a choir always named "Soldats T.": that one."""
    from .score_names import INSTRUMENT, SINGER, Choice, exact_key
    halves, plain = defaultdict(Counter), False
    for r in rows:
        m = _PART.match(r.text)
        if r.zone and m:
            halves[m[2].lower()][r.text] += 1
        plain = plain or (r.zone and r.ins in _VOICE.values() and len(r.key) > 3 and not m)
    done, where = set(), defaultdict(list)
    # "T. Amis du" over "B.": the tenors of the only choir; "Amis du" alone, its first staff
    named = defaultdict(Counter)
    for r, low in zip(rows, rows[1:]):
        m = _PART_FIRST.match(r.text)
        if r.zone and m and low.sys == r.sys and low.k == r.k + 1 and _LETTERS.get(low.key, -1) > _LETTERS[m[1].lower()]:
            named[_norm(m[2])][m[1].lower()] += 1
    if named and not halves:
        for r in rows:
            m = _PART_FIRST.match(r.text)
            of = named.get(_norm(m[2] if m else r.text))
            if r.zone and of:
                out[exact_key(r.text)] = Choice(INSTRUMENT, ins=_VOICE[m[1].lower() if m else min(of, key=_LETTERS.get)])
                done.add(r.key)
    for r in rows:
        if len(r.key) <= 3 and r.key in _VOICE:
            where[r.key].append(r)
    for key, rs in where.items():
        if sum(r.zone for r in rs) < 0.8 * len(rs):
            continue   # ("A.": violas, under the violins)
        same = halves.get(key) or {}
        c = Choice(INSTRUMENT, ins=_VOICE[key])
        if len({_norm(_PART.match(t)[1]) for t in same}) == 1 and not plain:
            c = Choice(SINGER, name=same.most_common(1)[0][0])
        for r in rs:
            out[exact_key(r.text)] = c
            done.add(r.key)
    return done


def cast(staves, answered=()) -> dict:
    """{form of a printed name (score_names.exact_key): Choice} for the singers of the score. staves: named staves of
    all pages (score_names._staves); answered: forms the user has answered about."""
    from .score_names import SINGER, _PERSON_RX, Choice, exact_key, key_of
    rows = _rows(staves)
    if not _voices(rows):
        return {}
    out = {}
    done = _choir(rows, out)
    by = defaultdict(list)
    for r in rows:
        if r.key and r.key not in done:
            by[r.key].append(r)
    letters = {k: sum(c.isalpha() for c in k) for k in by}

    def usual(k):
        return max(Counter(r.text for r in by[k]).items(), key=lambda e: (e[1], len(e[0])))[0]
    inside = {k for k, rs in by.items() if letters[k] >= 2 and sum(r.zone for r in rs) >= 0.8 * len(rs)}
    unknown = {k for k in inside if not (by[k][0].ins and by[k][0].sure) and _PERSON_RX.search(usual(k))}
    # names in full: not cut by a full stop, or never found shorter
    full = {k for k in unknown if letters[k] >= 5 and not re.search(r"[.,]\s*$", usual(k))}
    short = {k for k in unknown - full if letters[k] >= 3}
    together = defaultdict(set)   # names printed on the same system are those of two characters
    at = defaultdict(set)
    for k, rs in by.items():
        for r in rs:
            at[r.sys].add(k)
    for ks in at.values():
        for k in ks:
            together[k] |= ks - {k}
    # an abbreviation that looks like an instrument ("Per." for the percussion) but stands for a character, never printed
    # in full as an instrument, right in the place of the singers
    names = {k: usual(k) for k in inside}
    sure_full = {r.ins for r in rows if r.sure and letters.get(r.key, 0) >= 7}
    group = {k: k for k in full}
    # the same full name misread, or printed with and without its title
    for k in sorted(full, key=lambda k: (len(by[k]), letters[k])):
        others = [j for j in full if j != k and group[j] == j and j not in together[k]
                  and (_alike(k, j) or fits(names[k], names[j]) >= 3) and (len(by[j]), letters[j]) > (len(by[k]), letters[k])]
        if others:
            group[k] = max(others, key=lambda j: len(by[j]))
    heads = {k for k, g in group.items() if g == k}
    for k in sorted(inside - full, key=lambda k: -len(by[k])):
        ins, sure = by[k][0].ins, by[k][0].sure
        got = sorted(((fits(names[k], names[h]), len(by[h]), h) for h in heads if h not in together[k]
                      and re.search(r"[A-ZÀ-Ý]", names[h])), reverse=True)
        got = [g for g in got if g[0]]
        if ins and sure and (ins in sure_full or not got or got[0][0] < 3 or len(by[k]) < 2):
            continue
        if got and (len(got) == 1 or got[0][0] > got[1][0]):
            group[k] = got[0][2]
    # abbreviations misread ("Plq." for "Piq."), or of a character never printed in full
    rest = sorted((k for k in short if k not in group), key=lambda k: -len(by[k]))
    for k in rest:
        near = [j for j in group if j != k and j not in together[k] and j not in full and _alike(k, j)]
        if near:
            group[k] = group[max(near, key=lambda j: len(by[j]))]
        elif len(by[k]) >= 2:
            group[k] = k
    for k, g in group.items():
        name = " ".join(names[g].split()).strip(" ,")
        for r in by[k]:
            if key_of(r.text) not in answered and exact_key(r.text) not in answered:
                out[exact_key(r.text)] = Choice(SINGER, name=name)
    return out
