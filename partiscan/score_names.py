"""Names printed in front of the staves of a full score: which ones are doubtful, and what the user answered.

The answers are proper to the score (Score.ui_state). They are applied by rewriting the names read, before anything
is done with them: the preview before the reading and the reading itself then follow the same path as for a name
printed in full."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import dictionaries as dic

STORE = "names"     # answers, in Score.ui_state
INSTRUMENT, NOT_A_NAME, SINGER = "ins", "none", "role"
_STRINGS = ("Violin", "Viola", "Cello", "Double Bass")
_ALIKE = str.maketrans({"0": "o", "1": "l", "i": "l", "|": "l", "8": "b", "5": "s", "6": "b", "9": "g"})
_PAIR_RX = re.compile(r"\s+(?:e|et|u|und|and|y)\.?\s+|\s*[&+]\s*|(?<=\w)e\s+(?=gr\b)", re.I)
# word written as the name of a character: "Gonzalès", "BRUNO", "1er Buv.", not "DPaien"
_PERSON_RX = re.compile(r"(?<![^\W\d_])(?:[A-ZÀ-Ý][a-zà-ÿ]{2,}|[A-ZÀ-Ý]{3,})(?![^\W\d_])")
# highest section number usual for an instrument (others: 4)
_MOST = {"Horn": 8, "Violin": 4, "Trumpet": 6, "Trombone": 6, "Clarinet": 6, "Cornet": 4, "Percussion": 9}


# instrument often written just below another one, with an abbreviation close to its own ("Cl.tti" / "Cl.ne")
_COUSINS = {"Flute": "Piccolo", "Oboe": "English Horn", "Clarinet": "Bass Clarinet", "Bassoon": "Contrabassoon",
            "Horn": "Cornet", "Trombone": "Bass Trombone"}


@dataclass(frozen=True)
class Choice:
    """What a printed name designates: an instrument (with a section number if the one read is wrong, and the second
    instrument of a staff shared by two), a singer, or nothing (text that is not a name).
    name: instrument already in the score, chosen by its own name (without its number); num is then its number, and the
    numbers read are not used. Without ins, the key read is not used either. Singer: the name of the character in full,
    if the one printed is shortened (cast)."""
    kind: str = INSTRUMENT
    ins: str = ""
    num: tuple = ()
    also: str = ""
    name: str = ""

    def store(self) -> dict:
        d = {"kind": self.kind, "ins": self.ins, "num": list(self.num), "also": self.also,
             "name": self.name}
        return {k: v for k, v in d.items() if v}

    @staticmethod
    def load(d) -> "Choice | None":
        if not isinstance(d, dict) or d.get("kind") not in (INSTRUMENT, NOT_A_NAME, SINGER) \
                or (d["kind"] == INSTRUMENT and not (d.get("ins") or d.get("name"))):
            return None
        return Choice(d["kind"], str(d.get("ins", "")), tuple(int(n) for n in d.get("num") or ()),
                      str(d.get("also", "")), str(d.get("name", "")))


@dataclass
class Doubt:
    keys: list                                      # forms of the name (key_of), several if they are the same doubt
    shown: list                                     # names as they were read
    places: list = field(default_factory=list)      # (page rank, system, staff of the page)
    why: str = ""
    detail: tuple = ()                              # values of the reason (see reason)
    choices: list = field(default_factory=list)     # the first one is the suggestion

    @property
    def numbers(self) -> tuple:
        """Section numbers read, if they are the same everywhere."""
        got = {tuple(dic.match_instrument(x)[2]) for x in self.shown}
        return got.pop() if len(got) == 1 else ()


def part_choice(doubt, part, specs) -> Choice:
    """Answer that gives the name to an instrument already in the score (part, one of specs): the staves read under
    every form of the name go to it, whatever the numbers and the key read."""
    from .layout import staff_targets
    k = next(i for i, sp in enumerate(specs) if sp is part)
    num = tuple(part.players)
    ways = [Choice(ins=part.instrument, num=num, name=part.name), Choice(num=num, name=part.name)]
    if part.instrument and (num or not any(dic.match_instrument(x)[2] for x in doubt.shown)):
        ways.insert(0, Choice(ins=part.instrument, num=num))
    for c in ways:
        if all([t[0] for t in staff_targets(rewrite(x, c), specs)][:1] == [k] for x in doubt.shown):
            return c
    return ways[-1]


def new_choice(name: str) -> Choice:
    """Answer that gives the name to an instrument just created ("Ondes Martenot", "Tuba wagnérien 2")."""
    from .layout import spec_from_label
    sp = spec_from_label(name, name)
    if sp.instrument:
        return Choice(ins=sp.instrument, num=tuple(sp.players) if sp.number else ())
    return Choice(name=sp.name, num=tuple(sp.players) if sp.number else ())


@dataclass
class Survey:
    doubts: list = field(default_factory=list)
    sure: list = field(default_factory=list)        # (instrument, staves), in the order of a full score
    unnamed: int = 0                                # staves without a printed name
    cast: dict = field(default_factory=dict)        # names of the singers, known from the other pages {form: Choice}

    @property
    def sure_staves(self) -> int:
        return sum(n for _i, n in self.sure)


# ------------------------------------------------------------------ keys
def _compact(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", dic.fold(text or ""))


def exact_key(label: str) -> str:
    return "=" + _compact(label)


def key_of(label: str) -> str:
    """Form of a name, without its numbers, key or punctuation ("Oh. I." and "Oh. II." are one name)."""
    base = dic.label_key(dic.without_paren_key(label or ""))
    return base if sum(c.isalpha() for c in base) >= 1 else exact_key(label)


# ------------------------------------------------------------------ answers
def answers(score) -> dict:
    """{form: Choice} of the score."""
    got = {k: Choice.load(v) for k, v in ((getattr(score, "ui_state", None) or {}).get(STORE) or {}).items()}
    return {k: v for k, v in got.items() if v is not None}


def set_answer(score, keys, choice) -> None:
    """Answer of the user for the forms; None: taken back."""
    d = dict(score.ui_state.get(STORE) or {})
    for k in keys:
        d.pop(k, None)
        if choice is not None:
            d[k] = choice.store()
    if d:
        score.ui_state[STORE] = d
    else:
        score.ui_state.pop(STORE, None)


def to_check(label: str, system: int) -> str:
    """Reason to check the page, for a doubtful name left without an answer."""
    return f"Nom à vérifier : « {' '.join(label.split())} » (système {system + 1})"


def answer_for(label: str, known: dict):
    if not label or not known:
        return None
    return known.get(exact_key(label)) or known.get(key_of(label))


def rewrite(label: str, choice) -> str:
    """Name to use instead of the one read: the instrument in full, with the key and the numbers printed."""
    if choice is None:
        return label
    if choice.kind == SINGER:
        return choice.name or label
    if choice.kind == NOT_A_NAME:
        # ("zu drei", "geth.": nothing to take out, they tell that the staff goes on with the one above)
        return label if dic.shares_name_above(label) or dic.is_playing_text(label) else ""
    _i, key, nums = dic.match_instrument(label)
    name = choice.name or dic.display_name(choice.ins)
    if "(" in name and not choice.name:
        return name   # ("Basse (voix)": neither a key nor a number)
    nums = choice.num or (() if choice.name else tuple(nums))
    key = f" in {key}" if key and choice.ins and choice.ins != "Timpani" else ""
    return name + key + (" " + ".".join(str(n) for n in nums) if nums else "")


def apply_names(names: dict, known: dict) -> tuple:
    """Names of the staves {staff: name} after the answers, and the staves of singers."""
    if not known:
        return dict(names or {}), set()
    out, singers = {}, set()
    for i, lb in (names or {}).items():
        c = answer_for(lb, known)
        out[i] = rewrite(lb, c)
        if c is not None and c.kind == SINGER:
            singers.add(i)
    return out, singers


def apply_info(info: dict, known: dict) -> None:
    """Analysis of a page before the reading: its names after the answers. The names read stay in "read"."""
    if not info.get("systems"):
        return
    read = info.setdefault("read", dict(info.get("raw") or info.get("labels") or {}))
    raw, singers = apply_names(read, known)
    labels = dict(raw)
    for sy in info["systems"]:
        for i, lb in zip(sy, dic.complete_bare_numbers([raw.get(i, "") or "" for i in sy])):
            if lb:
                labels[i] = lb
    info["raw"], info["labels"], info["singers"] = raw, labels, singers


# ------------------------------------------------------------------ doubts
def distance(a: str, b: str) -> int:
    """Letters that differ between two short names, those an OCR takes for one another counted as the same."""
    a, b = a.translate(_ALIKE), b.translate(_ALIKE)
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def _name(ins) -> str:
    return ins["name"] if ins else ""


def _letters(text: str) -> int:
    return sum(c.isalpha() for c in text or "")


def _dictionary_alone(label: str) -> str:
    """Instrument of the dictionary, without the names learned from other scores."""
    lk = dic.learned().get(dic.label_key(label))
    if not lk:
        return _name(dic.match_instrument(label)[0])
    kept = dic.learned()
    saved = dict(kept)
    kept.clear()
    try:
        return _name(dic._match_instrument(label)[0])
    finally:
        kept.update(saved)


def two_instruments(label: str) -> tuple:
    """The two instruments of a staff they share ("3. Pos. u. Tub.", "Vcl. K.B."), or ()."""
    t = re.sub(r"^\W+", "", re.sub(r"\([^()]*\)?", " ", label or ""))
    if "/" in t or _letters(t) < 4:
        return ()
    cuts = [_PAIR_RX.split(t, 1)] if _PAIR_RX.search(t) else []
    words = t.split()
    if not cuts and len(words) == 2:
        cuts = [words]
    for a, b in cuts:
        ia, ib = dic.match_instrument(a)[0], dic.match_instrument(b)[0]
        if ia and ib and ia["name"] != ib["name"] and min(_letters(a), _letters(b)) >= 2:
            both = [_name(ia), _name(ib)]
            if {dic.family_of(x) for x in both} & {"voices", "keyboards"}:
                continue   # ("Alto Flute", "Bass Drum": one name)
            if len(cuts[0]) == 2 and cuts[0] is words and not (
                    dic.exact_name(a, ia) and dic.exact_name(b, ib)
                    and dic.score_rank(both[0]) < dic.score_rank(both[1])
                    and not dic.exact_name(label, dic.match_instrument(label)[0] or ia)):
                continue
            return tuple(both)
    return ()


@dataclass
class _Staff:
    page: int
    system: int
    staff: int
    read: str           # printed name
    ins: str            # instrument in the end, with its neighbours
    alone: str          # instrument of the name alone
    sure: bool
    above: str = ""     # instruments of the staves just above and below
    below: str = ""
    scan: bool = True
    over_strings: bool = False


def _staves(infos) -> list:
    """Every staff of the pages: (page rank, analysis) in order. The names are those read, before the answers."""
    from .omr.engine import system_labels
    out = []
    for rk, info in infos:
        read = info.get("read") or info.get("raw") or info.get("labels") or {}
        for j, sy in enumerate(info.get("systems") or []):
            full = system_labels(read, sy, (info.get("groups") or {}).get(j))[0]
            row = []
            for i in sy:
                lb = " ".join((read.get(i) or "").split())
                alone = dic.match_instrument(lb)[0] if lb else None
                end = dic.match_instrument(full[i])[0] if full.get(i) else None
                row.append(_Staff(rk, j, i, lb, _name(end), _name(alone), bool(alone) and _sure(lb, alone),
                                  scan=not info.get("layer")))
            low = max((k for k, s in enumerate(row) if s.ins in _STRINGS[:2] and s.sure), default=-1)
            first = next((k for k, s in enumerate(row) if s.ins in _STRINGS and s.sure), low)
            for k, s in enumerate(row):
                s.above = row[k - 1].ins if k else "^"
                s.below = row[k + 1].ins if k + 1 < len(row) else "$"
                s.over_strings = k < first
            out += row
    return out


def _sure(label: str, ins: dict) -> bool:
    return dic.exact_name(label, ins) or dic.sure_name(label, ins) or dic_known(key_of(label), ins["name"], 0)


def _in_order(ins: str, s: _Staff) -> bool:
    """The instrument may be at this place of a full score."""
    r = dic.score_rank(ins)
    return (s.above in ("", "^") or dic.score_rank(s.above) <= r) and \
        (s.below in ("", "$") or r <= dic.score_rank(s.below))


def survey(infos, known=None) -> Survey:
    """Names of the pages analysed: doubtful ones (those answered included), instruments read without a doubt, staves
    without a name. infos: [(page rank, analysis)] in the order of the pages."""
    from .cast import cast
    known = known or {}
    rows = _staves(infos)
    singers = cast(rows, known)
    forms, slots, count = defaultdict(list), defaultdict(Counter), Counter()
    unnamed = 0
    for s in rows:
        if not s.read:
            unnamed += 1
            continue
        forms[key_of(s.read)].append(s)
        if s.alone and s.sure and s.alone == s.ins:
            slots[s.above, s.below][s.ins] += 1
            count[key_of(s.read), s.ins] += 1
    good = {k: i for (k, i), n in count.most_common()[::-1] if n >= 1 and dic_known(k, i, n)}
    systems = defaultdict(list)
    for s in rows:
        systems[s.page, s.system].append(s)
    doubts, taken = [], set()
    for key, ss in forms.items():
        ss = [s for s in ss if exact_key(s.read) not in singers]
        if not ss:
            continue
        for d in _doubts_of(key, ss, forms, slots, good, systems):
            _add(doubts, d)
    for d in doubts:
        taken |= set(d.places)
    # an answer given to a name that is no longer doubtful (after another answer) stays shown with the others
    for key, ss in forms.items():
        left = [s for s in ss if (s.page, s.system, s.staff) not in taken and answer_for(s.read, known)]
        if left:
            c = answer_for(left[0].read, known)
            k = exact_key(left[0].read) if exact_key(left[0].read) in known else key
            doubts.append(_doubt([k], left, "answered", (), [c]))
            taken |= set(doubts[-1].places)
    sure = Counter()
    for s in rows:
        if s.read and (s.page, s.system, s.staff) not in taken:
            if exact_key(s.read) in singers:
                c = singers[exact_key(s.read)]
                sure[c.name or c.ins] += 1
            elif s.ins:
                sure[s.ins] += 1
            elif not s.scan and _letters(s.read) >= 3:
                sure[s.read] += 1   # (name of a digital page, read without an error: a character)
            else:
                unnamed += 1
    order = sorted(sure.items(), key=lambda e: dic.score_rank(e[0]) if dic.family_of(e[0]) else
                   dic.score_rank("Voice"))
    doubts.sort(key=lambda d: (-len(d.places), d.places[0]))
    return Survey(doubts, order, unnamed, singers)


def dic_known(key: str, ins: str, n: int) -> bool:
    """A form that tells the instrument for sure: used to recognise the misread ones."""
    e = next((x for x in dic.load().get("instruments", []) if x["name"] == ins), None)
    return n >= 2 or (e is not None and any(_compact(dic.parse_label(a)[0]) == key for a in dic.label_names(e)))


def _doubt(keys, ss, why, detail, choices) -> Doubt:
    seen, out = set(), []
    for c in choices:
        if c is not None and c not in seen and (c.kind != INSTRUMENT or c.ins or c.name):
            seen.add(c)
            out.append(c)
    shown = [x for x, _n in Counter(s.read for s in ss).most_common()]
    return Doubt(list(keys), shown, [(s.page, s.system, s.staff) for s in ss], why, detail, out[:4])


def _add(doubts, d) -> None:
    """The same question asked once: "Bass", "Bässe", "Ba88" under the cellos."""
    same = next((x for x in doubts if x.why == d.why == "context" and x.choices[0] == d.choices[0]), None)
    if same is None:
        doubts.append(d)
        return
    if len(d.places) > len(same.places):
        same.detail = d.detail
    same.keys += [k for k in d.keys if k not in same.keys]
    same.shown += [x for x in d.shown if x not in same.shown]
    same.places = sorted(same.places + d.places)
    same.choices = (same.choices + [c for c in d.choices if c not in same.choices])[:4]


def _most(values):
    got = Counter(v for v in values if v)
    return got.most_common(1)[0][0] if got else ""


def _doubts_of(key, ss, forms, slots, good, systems) -> list:
    out = []
    text = ss[0].read
    base = dic.parse_label(dic._ocr_fix(text))[0]
    if dic.is_playing_text(text) or key.startswith("=") and _letters(text) < 2 \
            or re.fullmatch(r"\W*(?:[IVX]+\W*)+", text):
        return []   # (numbers or playing indications: the name is on the staff above)
    if re.fullmatch(r"\W*(?:in\s+)?(?:[A-H]|do|ut|r[ée]|mi|fa|sol|la|si)(?:[♭#b]|e?s|is)?(?:\W|\d)*", text, re.I) \
            and not (re.fullmatch(r"\W*[A-Z]\.\W*", text) and len(ss) >= 3):
        return []   # (key alone)
    pair = two_instruments(text)
    if pair:
        host = ss[0].ins or pair[0]
        first = [pair[0]] if ss[0].ins not in pair else [host]
        both = Choice(ins=first[0], also=next(p for p in pair if p != first[0]))
        return [_doubt([key], ss, "two", (), [both, Choice(ins=pair[0]), Choice(ins=pair[1])])]
    alone, ins = _most(s.alone for s in ss), _most(s.ins for s in ss)
    if not alone:
        return _unknown(key, ss, base, ins, forms, slots, good)
    # section number that cannot be: "Fag. 8.", "Trp. Sin B" (3 in B)
    wrong = [s for s in ss if _bad_number(s)]
    for lb in dict.fromkeys(s.read for s in wrong):
        same = [s for s in wrong if s.read == lb]
        nums = tuple(dic.match_instrument(lb)[2])
        fixed = tuple(3 if n in (5, 8) else n for n in nums) or (3,)
        out.append(_doubt([exact_key(lb)], same, "number", (), [
            Choice(ins=same[0].ins or alone, num=fixed), Choice(ins=same[0].ins or alone, num=nums)]))
    ss = [s for s in ss if s not in wrong]
    if not ss:
        return out
    changed = [s for s in ss if s.ins and s.ins != s.alone and dic.family_of(s.ins) != "voices"]
    if changed:
        keys = [key]
        if len(changed) < 0.5 * len(ss):
            # ("Horn" once for "Engl. Horn", "Horn 1.2." everywhere else: an answer for all would be wrong)
            own = {exact_key(s.read) for s in changed}
            if own & {exact_key(s.read) for s in ss if s not in changed}:
                return out   # (same form for both: only the place tells, and it does)
            keys, ss = sorted(own), changed
        near = _most(s.above for s in changed if s.above != "^")
        out.append(_doubt(keys, ss, "context", (near,), [
            Choice(ins=_most(s.ins for s in changed)), Choice(ins=alone), *_others(base, (alone,))]))
        return out
    if any(s.ins and dic.family_of(s.ins) == "voices" for s in ss):
        return out
    learnt = dic.learned().get(dic.label_key(text))
    if learnt == alone and not all(_in_order(alone, s) for s in ss):
        real = _dictionary_alone(text)
        if real != alone:
            out.append(_doubt([key], ss, "learned", (alone,), [
                *_place(ss, slots, good, base), Choice(ins=real), Choice(ins=alone)] if real or _place(
                ss, slots, good, base) else [Choice(NOT_A_NAME), Choice(ins=alone)]))
            return out
    if all(s.sure for s in ss) or learnt == alone:
        return out
    # form close to one often read for the same instrument, or always at the usual place of the instrument
    if any(i == alone and k != key and distance(k, key) <= 1 for k, i in good.items()):
        return out
    double = [s for s in ss if alone in _COUSINS and any(o is not s and o.ins == alone and o.read and not _same_form(
        key, key_of(o.read)) for o in systems[s.page, s.system])]
    known_place = sum(slots[s.above, s.below][alone] > 0 or (
        s.above not in ("",) and s.below not in ("",) and _in_order(alone, s)) for s in ss)
    if len(double) < 0.5 * len(ss):
        double = []
    if not double and (known_place >= max(1, 0.6 * len(ss))) and not (
            len(ss) <= 2 and len(_compact(base)) <= 3 and any(s.over_strings for s in ss) and alone not in good.values()):
        return out
    if double:
        out.append(_doubt([key], ss, "double", (alone,), [Choice(ins=_COUSINS[alone]), Choice(ins=alone)]))
        return out
    out.append(_guess(key, ss, base, forms, slots, good, extra=[Choice(ins=alone)]))
    return out


def _same_form(a: str, b: str) -> bool:
    """"Cor.1.II." and "Cor. III,IV.", "Vh." and "Wh."."""
    n = min(len(a), len(b))
    return distance(a, b) <= 1 or n >= 3 and a[:n] == b[:n]


def _bad_number(s) -> bool:
    if re.search(r"(?<![A-Za-z])S\s?in\b", s.read):
        return True   # ("Trp. Sin B": 3 in B)
    nums = dic.match_instrument(s.read)[2]
    ins = s.ins or s.alone
    if not nums or len(nums) > 1 and nums[-1] - nums[0] == len(nums) - 1 and nums[0] <= 4:
        return False
    return max(nums) > _MOST.get(ins, 4) and dic.family_of(ins) in ("woodwinds", "brass") \
        and dic.score_rank(ins) < 9000


def _others(base: str, without=()) -> list:
    """Other instruments the abbreviation may stand for, the closest first."""
    got = []
    for e in dic.load().get("instruments", []):
        if e["name"] in without:
            continue
        sc = max((dic.name_score(base, dic.parse_label(n)[0]) for n in dic.label_names(e)), default=0)
        if sc >= 1:
            got.append((-(sc + (0.3 if e["name"] in dic.COMMON_INSTRUMENTS or e["name"] == "Cornet" else 0)), e["name"]))
    return [Choice(ins=n) for _s, n in sorted(got)[:2]]


def _place(ss, slots, good, base) -> list:
    """Instrument read elsewhere in the score between the same neighbours."""
    votes = Counter()
    for s in ss:
        if s.above and s.below:
            votes.update(slots.get((s.above, s.below)) or {})
    return [Choice(ins=n) for n, k in votes.most_common(2) if k >= 1]


def _close(key, ss, good, slots) -> str:
    """Instrument whose name, read elsewhere in the score, is this one with a few letters misread."""
    k = key.lstrip("=")
    k = re.sub(r"^(?:[1-9])(?=[a-z0-9]{2})", "", k) if key.startswith("=") else k
    best = []
    here = {c.ins for c in _place(ss, slots, good, "")}
    for form, ins in good.items():
        if len(form) < 2 or min(len(form), len(k)) < 2:
            continue
        d, n = distance(k, form), max(len(k), len(form))
        placed = ins in here or all(_in_order(ins, s) for s in ss)
        if d == 0 or (d <= n / 3 and n >= 4) or (placed and d <= n / 2 and (ins in here or n >= 5 or d <= 1)):
            best.append((d / n, not placed, form, ins))
    return min(best)[3] if best else ""


def _unknown(key, ss, base, ins, forms, slots, good) -> list:
    if any(s.ins and dic.family_of(s.ins) == "voices" for s in ss):
        return []   # (choir: "S.", "A.", "T.", "B.")
    if not any(s.scan for s in ss) and _letters(base) >= 3:
        return []   # digital page: the name is right, it is that of a character or of a rare instrument
    if ins or dic.shares_name_above(ss[0].read):
        return []   # (the staff above gives the instrument: "zu drei")
    if _letters(base) < 2 and len(ss) < 3:
        return []   # spot or notehead: as if there were no name
    return [_guess(key, ss, base, forms, slots, good)]


def _guess(key, ss, base, forms, slots, good, extra=()) -> Doubt:
    """Name not recognised: the closest one read elsewhere, the instrument of this place, a singer, or no name."""
    close = _close(key, ss, good, slots)
    place = _place(ss, slots, good, base)
    order = _most(dic.guess_between(s.above.strip("^$"), s.below.strip("^$")) for s in ss
                  if s.above.strip("^$") and s.below.strip("^$"))
    if order in {s.above for s in ss} | {s.below for s in ss}:
        order = ""
    singer = any(s.over_strings for s in ss) and _PERSON_RX.search(ss[0].read) is not None
    if close:
        return _doubt([key], ss, "misread", (close,), [Choice(ins=close), *place, *extra, Choice(NOT_A_NAME)])
    starts = order and any(dic.fold(n).startswith(dic.fold(base)[:1]) for n in (dic.display_name(order), order))
    if place and not singer:
        return _doubt([key], ss, "place", (ss[0].above, ss[0].below), [*place, *extra, Choice(NOT_A_NAME)])
    if singer:
        return _doubt([key], ss, "singer", (), [Choice(SINGER), *extra, *place, Choice(NOT_A_NAME)])
    if starts and len(ss) >= 2:
        return _doubt([key], ss, "place", (ss[0].above, ss[0].below), [Choice(ins=order), *extra, Choice(NOT_A_NAME)])
    return _doubt([key], ss, "unknown", (), [Choice(NOT_A_NAME), *extra, Choice(ins=order)])


def suggestions(doubts, known) -> dict:
    """What the reading uses: the answers and, without one, the suggestion when it is another instrument than the one
    the name would give."""
    out = {}
    for d in doubts:
        c = d.choices[0] if d.choices else None
        if c is not None and c.kind == INSTRUMENT and d.why in ("misread", "place", "number", "double", "learned"):
            out.update({k: Choice(ins=c.ins, num=c.num) for k in d.keys})
    out.update(known)
    return out
