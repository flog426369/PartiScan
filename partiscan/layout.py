"""Score type (separate part or full score) and instruments of the full score.

- Part ("part"): a single instrument, one staff per system; multi-measure rests are
  recognised there.
- Full score ("score"): several instruments, possibly transposing (B♭, F, E♭…). No
  multi-measure rest. The names written to the left of the staves are used to assign each
  staff to its part, even when the engraver hides empty staves or splits / groups sections
  ("Bsn. 1", "Bsn. 2" then "Bsn. 1.2").
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from . import dictionaries as dic
from .tones import _unpitched as _is_unpitched


@dataclass
class PartSpec:
    name: str                 # displayed name ("Clarinette")
    number: str = ""          # number(s): "1", "1.2"
    instrument: str = ""      # name in the dictionary
    instrument_key: str = "C"
    octave: int = 0
    clef: str = "G"
    labels: list = field(default_factory=list)
    lines: int = 0            # staff lines: 5, 2 or 1 (percussion); 0 = detection
    display_label: str = ""   # custom label (opera character…), see Part.display_label
    tones: list = field(default_factory=list)  # keys of the instrument in the piece, see Part.tones
    no_key: bool = False      # always written without a key signature, see Part.no_key
    was: str = ""             # name before the reading gave it one ("Portée 11"): the assignments set by hand use it

    @property
    def players(self) -> list[int]:
        return [int(x) for x in self.number.replace(",", ".").replace(" ", ".").split(".") if x.isdigit()]

    def transposition(self) -> tuple[int, int]:
        return dic.transposition_of(self.instrument_key, self.octave)

    def full_name(self) -> str:
        return f"{self.name} {self.number}".strip()


@dataclass
class Layout:
    kind: str                       # "part" or "score"
    specs: list[PartSpec]
    reason: str = ""
    staves: int = 1                 # part: staves of the instrument per system
    page: int = -1                  # analysed page (rank in the project)
    boxes: list = field(default_factory=list)  # staves of the analysed system: (x, y, w, h)
    doubts: list = field(default_factory=list)  # full score: points to check (instruments window)


def spec_from_label(label: str, fallback: str = "") -> PartSpec:
    ins, ton, nums = dic.match_instrument(label) if label else (None, "", [])
    number = ".".join(str(n) for n in nums)
    if ins is None:
        base = dic.parse_label(label)[0] if label else ""
        return PartSpec(name=base or fallback or "Instrument", number=number, labels=[label] if label else [])
    instrument_key = ton or ins.get("key", "C")
    octave = ins.get("octave", 0)
    if ton and ton != ins.get("key"):
        octave = ins.get("variants", {}).get(ton, octave)
    shown = ""
    if ins.get("family") == "voices":
        # opera character ("Florestin", "La Meunière") recognised as its voice (learned label): the part is
        # shown with the character's name, the voice stays the instrument
        base = dic.parse_label(label)[0]
        if not any(dic.name_score(base, dic.parse_label(nm)[0]) for nm in dic.label_names(ins)):
            shown = " ".join(label.split())
    return PartSpec(name=dic.display_name(ins["name"]), number=number, instrument=ins["name"], instrument_key=instrument_key, octave=octave,
                    clef=ins.get("clef", "G"), labels=[label], display_label=shown)


def role_spec(label: str) -> PartSpec:
    """Voice part of a character whose name is read in front of a sung staff ("FERN.", "BRUNO")."""
    sp = spec_from_label("Voix")
    shown = " ".join(label.split()).strip(" .,")
    sp.labels, sp.display_label = [label], shown
    return sp


def split_shared_labels(specs: list[PartSpec], first_labels: list[str]) -> None:
    """Same name on several consecutive staves ("4 Cors en Fa" written between the two horn
    staves): the sections are distributed (Horn 1.2, Horn 3.4)."""
    k = 0
    while k < len(specs):
        j = k
        while j + 1 < len(specs) and first_labels[j + 1] and first_labels[j + 1] == first_labels[k]:
            j += 1
        n = j - k + 1
        pl = specs[k].players
        if n > 1 and first_labels[k] and len(pl) >= n and len(pl) % n == 0 and \
                specs[k].instrument not in MULTI_STAFF:
            # (harps, keyboards: "2 Harpes" on 2 staves = both harps on a grand staff, not one staff per harp)
            per = len(pl) // n
            for i in range(n):
                specs[k + i].number = ".".join(str(x) for x in pl[i * per:(i + 1) * per])
        elif n > 1 and first_labels[k] and specs[k].instrument and (
                specs[k].instrument not in _DIVISI_OK or (specs[k].instrument == "Violin" and n == 2)
                and not dic.is_divisi(first_labels[k])):
            # winds: "Bassons" on two staves without numbers → Bassoon 1, Bassoon 2; "Violons" on two staves:
            # 1st and 2nd violins
            if not pl:
                for i in range(n):
                    specs[k + i].number = str(i + 1)
        elif n > 1 and first_labels[k] and specs[k].instrument:
            # same instrument on several staves without sections to distribute: one part on several staves
            # ("Contrebasses divisées en 3", harp on 2 staves)
            root = specs[k].full_name()
            for i in range(1, n):
                specs[k + i].name = extra_staff_name(root, i + 1, specs[k].instrument)
                specs[k + i].number = ""
        k = j + 1


def _solo_block(specs: list[PartSpec]) -> None:
    """The same group of instruments written twice (solo quintet then orchestra quintet, concertino
    then ripieno): the instruments of the first group are named "solo",
    otherwise the two groups would merge into the same parts."""
    keys = [sp.full_name() if sp.instrument else None for sp in specs]
    n = len(specs)
    for L in range(min(8, n // 2), 1, -1):
        for a in range(0, n - 2 * L + 1):
            blk = keys[a:a + L]
            if None in blk or len(set(blk)) < L:
                continue
            for b in range(a + L, n - L + 1):
                if keys[b:b + L] == blk:
                    for sp in specs[a:a + L]:
                        if not sp.name.endswith(" solo"):
                            sp.name = sp.name + " solo"
                    keys = [sp.full_name() if sp.instrument else None for sp in specs]
                    break


def guess_layout(systems_sizes: list[int], first_labels: list[str], text: str = "",
                 lines: Optional[list[int]] = None) -> Layout:
    """Determines the score type from the first page of music.
    lines: number of lines read for each staff (one- or two-line percussion)."""
    low = dic.fold(text)
    biggest = max(systems_sizes) if systems_sizes else 1
    first_labels = dic.complete_bare_numbers(first_labels)
    raw = list(first_labels)
    # strings divided over several staves, named once ("Violoncelle", "zu drei", "gleichen Theilen")
    first_labels = dic.divided_strings(dic.neighbour_fix(first_labels)[0])
    # double bass / contrabassoon from the neighbours; unnamed staff between two instruments of the same
    # family: the most likely one of that family
    first_labels, guessed = dic.neighbour_fix(first_labels, guess=True)
    specs = [spec_from_label(lb, f"Portée {k + 1}") for k, lb in enumerate(first_labels)]
    for k in guessed:
        specs[k].labels = [raw[k]] if raw[k] else []
    split_shared_labels(specs, first_labels)
    # "Corni Fa" then "Corni Fa II": the first one is the 1st
    for a_, b_ in zip(specs, specs[1:]):
        if a_.instrument and a_.instrument == b_.instrument and not a_.number and b_.number == "2" \
                    and a_.name == b_.name:
            a_.number = "1"
    _solo_block(specs)
    doubts = []
    for k, sp in enumerate(specs):
        if not sp.instrument:
            doubts.append(f"portée {k + 1} : instrument non reconnu" + (f" (« {raw[k]} »)" if raw[k] else ""))
        elif k in guessed:
            doubts.append(f"portée {k + 1} : {sp.full_name()} déduit des portées voisines")
    seen = {}
    for k, sp in enumerate(specs):
        if sp.instrument and not is_extra_staff(sp.name):
            key = sp.full_name()
            if key in seen and sp.instrument not in MULTI_STAFF:
                doubts.append(f"portées {seen[key] + 1} et {k + 1} : même nom « {key} »")
            seen.setdefault(key, k)
    for k, n in enumerate(lines or []):
        if k < len(specs) and n in (1, 2):
            specs[k].lines = n
    distinct = {(s.instrument or s.name) for s in specs if s.labels}
    typical = max(set(systems_sizes), key=systems_sizes.count) if systems_sizes else 1
    if biggest <= 1:
        return Layout("part", specs, "une portée par système", 1)
    if typical == 1 and len(distinct) < 2:
        # almost all systems have a single staff: an isolated grouping comes from a sign joining two staves
        # (repeat bracket, stem…)
        return Layout("part", specs, "une portée par système", 1)
    if biggest >= 3 or len(distinct) >= 2:
        return Layout("score", specs, f"{biggest} portées par système", doubts=doubts)
    if any(w in low for w in ("conducteur", "full score", "partitur", "partitura")):
        return Layout("score", specs, "mention « conducteur »", doubts=doubts)
    return Layout("part", specs, "instrument à plusieurs portées", typical)


# ------------------------------------------------------------ attribution
def may_name_a_staff(instrument: str, specs) -> bool:
    """A part still without a name ("Portée 16") may be this instrument: its place agrees with the usual order of a full
    score (the last staves, under the double basses, are not the trumpets)."""
    rank = dic.score_rank(instrument)
    for k, sp in enumerate(specs):
        if sp.instrument or not sp.name.startswith("Portée"):
            continue
        above = next((s.instrument for s in reversed(specs[:k]) if s.instrument), "")
        below = next((s.instrument for s in specs[k + 1:] if s.instrument), "")
        if (not above or dic.score_rank(above) <= rank) and (not below or rank <= dic.score_rank(below)):
            return True
    return False


def _may_be(base: str, name: str) -> bool:
    """The part of unknown instrument called name may be the one abbreviated base, misread ("Corz" for "Cors"); the
    name of a character has nothing to do with it."""
    from .score_names import distance
    a, b = dic.fold(base).strip(". "), dic.fold(dic.parse_label(name)[0]).strip(". ")
    return distance(a, b) <= max(1, len(b) // 3) or dic.name_score(a, b) > 0 or dic.name_score(b, a) > 0


def _names_absent(label: str, ins: dict | None, specs) -> bool:
    """The label is the exact abbreviation of an instrument absent from the full score, and only looks like the one
    found there, ins ("Trp." with trombones and no trumpet yet, "Fl." with a piccolo and no flute)."""
    if ins is not None and dic.exact_name(label, ins):
        return False
    base = dic.parse_label(label)[0]
    if base.strip(". ").lower() in ("tb", "t", "b", "c"):
        return False   # ("Tb.": tuba or trombone, that of the full score)
    full = dic.match_instrument(label)[0]
    if full is None or ins is not None and full["name"] == ins["name"]:
        return False
    # several players on the staff ("Bs. 1 2"): a wind section, neither the violas nor the double basses
    section = ins is not None and len(dic.match_instrument(label)[2]) >= 2 and dic.family_of(ins["name"]) == "strings" \
        and dic.family_of(full["name"]) in ("woodwinds", "brass")
    if not section and not dic.exact_name(label, full):
        return False
    if any(sp.instrument == full["name"] or not sp.instrument and not sp.name.startswith("Portée")
           and _may_be(base, sp.name) for sp in specs) \
            or may_name_a_staff(full["name"], specs):
        return False   # (a part still without a name may be this one)
    if ins is None or section or dic.short_name_of(label):
        return True
    if full["name"] == "Violin" and (set(dic.match_instrument(label)[2]) & {1, 2} or len(base) >= 6 and "." not in label):
        return True   # ("Viol. I", "Violons", on a first page with only violas and cellos)
    # beginning of a longer name: it stays with the instrument of the full score
    return max((dic.name_score(base, dic.parse_label(a)[0]) for a in dic.label_names(ins)), default=0.0) < 2.0


def staff_targets(label: str, specs: list[PartSpec]) -> list[tuple[int, str, int]]:
    """Parts that receive the content of a labelled staff.
    Returns [(part index, mode, parameter)] with mode:
    - "direct": the staff is the part;
    - "voice": the staff contains only some of the sections ("Bsn. 1" for "Basson 1.2") → its
      voices are shifted by "parameter";
    - "select": staff grouping several parts ("Bsn. 1.2" for "Basson 1" and "Basson 2") → the
      part takes voice no. parameter (or everything if there is only one)."""
    if not label or not specs:
        return []
    # opera character ("Florestin", "Meu." for "La Meunière") already carried by one voice part: that part,
    # before the name is turned into its voice type (which designates all the tenors, the first one winning)
    rk = _role_targets(label, specs)
    if len(rk) == 1:
        return [(rk[0], "direct", 0)]
    if (dic.match_instrument(label)[0] or {}).get("name") == "Double Bass" and all(sp.instrument != "Double Bass" for sp in specs):
        # "Basso", "Bassi" of the list, called basso continuo (without cellos above it, or in an older version)
        old = [k for k, sp in enumerate(specs) if sp.instrument == "Basso Continuo"]
        if old:
            return [(old[0], "direct", 0)]
    ins, ton, nums = dic.match_instrument(label, _spec_instruments(specs))
    if _names_absent(label, ins, specs):
        return []
    if ins is not None and ins["name"] != "Bass Voice" and label.strip() in ("Bass voice", "Basse (voix)"):
        return []   # (basses of a chorus, absent from the parts: neither the bassoon nor the double bass)
    if ins is None:
        # label unknown to the dictionary: direct comparison with the part names
        base = dic.parse_label(label)[0]
        best, bs = None, 0.0
        for k, sp in enumerate(specs):
            for nm in [sp.name] + voice_labels(sp):
                sc = dic.name_score(base, dic.parse_label(nm)[0])
                if sc > bs:
                    best, bs = k, sc
        if best is None:
            return []
        cands = [best]
    else:
        cands = [k for k, sp in enumerate(specs) if (sp.instrument or dic.name_id(sp.name)) == ins["name"]]
        if ton:
            same_ton = [k for k in cands if specs[k].instrument_key == ton]
            cands = same_ton or cands
    if not cands:
        return []
    staff = set(nums)
    if not staff:
        exact = [k for k in cands if not specs[k].players]
        return [((exact or cands)[0], "direct", 0)]
    for k in cands:
        if set(specs[k].players) == staff:
            return [(k, "direct", 0)]
    for k in cands:
        pl = sorted(specs[k].players)
        if pl and staff < set(pl):
            return [(k, "voice", pl.index(min(staff)))]
    inside = [k for k in cands if specs[k].players and set(specs[k].players) < staff]
    if inside:
        order = sorted(staff)
        return [(k, "select", order.index(min(specs[k].players)) + 1) for k in inside]
    overlap = [k for k in cands if set(specs[k].players) & staff]
    if overlap:
        return [(overlap[0], "direct", 0)]
    no_num = [k for k in cands if not specs[k].players]
    if not no_num:
        return []  # "Perc. 1" when only "Percussion 2" exists: assignment by position
    return [(no_num[0], "direct", 0)]


def _voice_entries() -> dict:
    return {i["name"]: i for i in dic.load().get("instruments", []) if i.get("family") == "voices"}


def _is_role(label: str, ins) -> bool:
    """Name of a character (not a voice name, not an abbreviation) among the labels of a voice part."""
    lab = " ".join((label or "").split())
    base = dic.parse_label(lab)[0] if lab else ""
    if sum(ch.isalpha() for ch in base) < 5 or lab.endswith((".", ",")):
        return False
    return not any(dic.name_score(base, dic.parse_label(nm)[0]) for nm in dic.label_names(ins))


def role_label(sp) -> str:
    """Character name of a voice part, read in front of its staves ("La Meunière" for the
    mezzo-soprano): the name shown for the part."""
    ins = _voice_entries().get(sp.instrument or dic.name_id(sp.name))
    if ins is None:
        return ""
    for lab in sp.labels or []:
        if _is_role(lab, ins):
            return " ".join(lab.split())
    return ""


def role_key(label: str) -> str:
    """Name reduced for comparison: accents, case, punctuation and ordinal marks removed ("1er Not." and
    "1“ Not." → "1not", "2º Notaire" → "2notaire")."""
    import re as _re
    t = dic.fold(label or "")
    t = _re.sub(r"(\d)\s*(?:[eè]re|[eè]me|er|re|e|o|°|º|“|”|\"|'|’)(?![a-z])", r"\1", t)
    return _re.sub(r"[^a-z0-9]", "", t)


def _fits_role(abbr: str, role: str) -> bool:
    """Abbreviation compatible with a character name: start of the name ("1er Not." / "1' Notaire"), start of
    one of its words ("Meu." / "La Meunière") or its initials ("G-D" / "Le Grand-Duc")."""
    import re as _re
    rk, rr = role_key(abbr), role_key(role)
    if not rk or rr.startswith(rk):
        return True
    letters = _re.sub(r"[^a-z]", "", rk)
    if len(letters) < 2:
        return True
    words = _re.findall(r"[a-z]+", dic.fold(role or ""))
    if any(w.startswith(letters[:4]) for w in words):
        return True
    it = iter(w[0] for w in words)
    return all(ch in it for ch in letters)


def voice_labels(sp, ins=None) -> list:
    """Labels of a part, without the abbreviations of another character given to it by mistake on earlier
    pages ("1er Not." kept by Florestin): such a label would take the staves of that other character."""
    labs = list(sp.labels or [])
    ins = ins or _voice_entries().get(sp.instrument or dic.name_id(sp.name))
    if ins is None:
        return labs
    roles = [x for x in [getattr(sp, "display_label", "")] + labs if x and _is_role(x, ins)]
    if not roles:
        return labs
    return [x for x in labs if x in roles or any(dic.name_score(dic.parse_label(x)[0], dic.parse_label(nm)[0]) >= 2
                                                   for nm in dic.label_names(ins))
            or any(_fits_role(x, r) for r in roles)]


def _role_targets(label: str, specs) -> list:
    """Voice parts designated by a character name: the same name, or its abbreviation ("Meu." for
    "La Meunière", "Flo." for "Florestin")."""
    voices = _voice_entries()
    whole = role_key(label)
    if len(whole) >= 2:   # the character itself, whatever the length of its name ("2º Notaire", "V.-R.")
        own_ = [k for k, sp in enumerate(specs) if (not sp.instrument or sp.instrument in voices)
                and role_key(getattr(sp, "display_label", "") or ("" if sp.instrument else sp.full_name())) == whole]
        if len(own_) == 1:
            return own_
    a = dic._tokens(dic.parse_label(label)[0])
    if not a or sum(len(w) for w in a) < 3:
        return []
    abbrev = len(a) == 1 and len(a[0]) >= 3 and label.strip().endswith(".")
    exact, pref, same, named = [], [], [], []
    for k, sp in enumerate(specs):
        ins = voices.get(sp.instrument or dic.name_id(sp.name))
        if ins is None:
            continue
        rk = role_key(label)
        own = [x for x in [getattr(sp, "display_label", "")] + voice_labels(sp, ins)[1:] if x and not any(
            dic.name_score(dic.parse_label(x)[0], dic.parse_label(nm)[0]) >= 2 for nm in dic.label_names(ins))]
        if len(rk) >= 3 and any(role_key(x) == rk or (_is_role(x, ins) and role_key(x).startswith(rk))
                                for x in own):
            # abbreviation already given to this part, or start of its character ("1er Not." → "1' Notaire")
            same.append(k)
        if len(rk) >= 3 and any(_is_role(x, ins) and role_key(x).startswith(rk) for x in own):
            named.append(k)   # start of its character name: stronger than an abbreviation given before
        roles = [x for x in [getattr(sp, "display_label", "")] + list(sp.labels or []) if x and _is_role(x, ins)]
        for r in roles:
            b = dic._tokens(dic.parse_label(r)[0])
            if b == a:
                exact.append(k)
                break
            if abbrev and any(len(w) >= 5 and w.startswith(a[0]) for w in b):
                pref.append(k)
                break
    if len(set(same)) > 1 and len(set(named)) == 1:
        # "1er Not." also given by mistake to other parts on earlier pages: the part whose character it starts wins
        same = named
    return sorted(set(exact)) or (sorted(set(same)) if len(set(same)) == 1 else []) or sorted(set(pref))


def _spec_instruments(specs: list[PartSpec]):
    """Dictionary restricted to the instruments of the full score (+ their aliases)."""
    allins = {i["name"]: i for i in dic.load().get("instruments", [])}
    out = []
    seen = set()
    for sp in specs:
        key = sp.instrument or dic.name_id(sp.name)
        if key in seen:
            continue
        seen.add(key)
        base = dict(allins.get(sp.instrument) or {"aliases": []})   # (the entry of the dictionary is not changed)
        base["name"] = key
        base["aliases"] = list(base.get("aliases", [])) + [lb for lb in sp.labels if lb]
        out.append(base)
    return out


def five_lines_only(instrument: str) -> bool:
    """Instrument always written on a 5-line staff (anything but percussion: strings, winds, brass, voices,
    keyboards): a one- or two-line staff read for it is a reading error (staff partly erased, rests only)."""
    if not instrument:
        return False
    from . import dictionaries as dic
    ent = dic.match_instrument(instrument)[0]
    if ent is None:
        ent = next((x for x in dic.load().get("instruments", []) if x.get("name") == instrument), None)
    return ent is not None and (ent.get("family") or "") not in ("percussion", "")


def fix_staff_lines(score) -> list:
    """Parts of an instrument that is always on 5 lines brought back to 5 lines. Returns the parts changed."""
    out = []
    for p in score.parts:
        if (getattr(p, "staff_lines", 5) or 5) != 5 and five_lines_only(getattr(p, "instrument", "") or ""):
            p.staff_lines = 5
            out.append(p)
    return out


# ----------------------------------------------------- key signatures and transposition
def apply_specs(score, specs: list[PartSpec]) -> None:
    """Copies names, numbers and transpositions to the parts of the score."""
    for part, sp in zip(score.parts, specs):
        part.name = sp.name
        part.number = sp.number
        part.instrument = sp.instrument
        part.instrument_key = sp.instrument_key
        part.octave = sp.octave
        part.transpose_chromatic, part.transpose_diatonic = sp.transposition()
        part.labels = list(sp.labels)
        if getattr(sp, "lines", 0) in (1, 2, 5) and not (sp.lines != 5 and five_lines_only(sp.instrument or "")):
            part.staff_lines = sp.lines
        # options of the Instrument window chosen before the reading
        if getattr(sp, "display_label", ""):
            part.display_label = sp.display_label
        elif not part.display_label:
            # voice part named by a character ("Florestin") in front of its staves: shown with that name
            part.display_label = role_label(sp)
        if getattr(sp, "tones", None):
            part.tones = [dict(t) for t in sp.tones]
        if getattr(sp, "no_key", False):
            part.no_key = True


def specs_from_score(score) -> list[PartSpec]:
    return [PartSpec(name=p.name, number=p.number, instrument=p.instrument, instrument_key=p.instrument_key or "C",
                     octave=p.octave, labels=list(p.labels), lines=getattr(p, "staff_lines", 5) or 5,
                     display_label=getattr(p, "display_label", "") or "", tones=[dict(t) for t in (p.tones or [])],
                     no_key=bool(getattr(p, "no_key", False)))
            for p in score.parts]


def fix_concert_keys(score) -> int:
    """Transposed full score: at each key signature (start or change), the concert key
    signature is voted by all staves (written key signature − instrument offset), then the
    written key signature of each part is recomputed. Corrects misread key signatures.
    Returns the number of key signatures corrected."""
    from .model import respell_measure
    from . import tones as T
    parts = [p for p in score.parts if p.measures]
    if len(parts) < 2:
        return 0
    n = max(len(p.measures) for p in parts)
    fixed = 0
    read = _system_keys(parts)
    _keys_from_systems(parts, read)
    bare = _no_signs_at_all(parts, read)
    _infer_no_key(score, parts, read, bare)
    if 0 not in bare:
        _infer_transpositions(score, parts)
    try:
        _infer_tone_changes(score, parts, bare)
    except Exception:  # noqa: BLE001 — never blocking
        import traceback
        traceback.print_exc()
    for mi in range(n):
        votes = []
        for p in parts:
            # change of key of the instrument (horn in E → in F): its key signature changes without a change
            # of the concert key; a key written without a key signature does not vote
            if mi < len(p.measures) and p.measures[mi].key is not None and not _is_unpitched(p) \
                    and not p.measures[mi].tone and not T.no_key_at(p, mi):
                votes.append(_norm(p.measures[mi].key - T.shift_at(p, mi)))
        if not votes:
            continue
        # staves present on the system (full score with hidden staves: the absent parts, rests, do not see
        # the key signature change and must not outvote it)
        present = [p for p in parts if mi < len(p.measures) and p.measures[mi].bbox is not None
                   and not _is_unpitched(p)]
        base = len(present) if len(present) >= 2 else len(parts)
        if mi > 0 and len(votes) < 0.3 * base and not _confirmed_change(score, parts, mi, votes):
            # key signature change seen on too few staves: reading error
            for p in parts:
                if mi < len(p.measures) and p.measures[mi].key is not None and not p.measures[mi].tone:
                    p.measures[mi].key = None
                    fixed += 1
            continue
        concert = max(set(votes), key=votes.count)
        if read.get(mi) is not None:
            concert = read[mi]
        elif votes.count(concert) < 0.4 * len(votes):
            continue
        if mi == 0:
            concert = _key_at_start(parts, concert)
        else:
            old = T.concert_key_at(score, mi - 1)
            if _still_printed(parts, mi, old, concert):
                # key signature lost by the reading, not by the piece: the page still prints the former one
                for p in parts:
                    if mi < len(p.measures) and p.measures[mi].key is not None and not p.measures[mi].tone:
                        p.measures[mi].key = None
                        fixed += 1
                continue
        for p in parts:
            if mi >= len(p.measures):
                continue
            want = 0 if _is_unpitched(p) or (concert == 0 and mi in bare) else T.written_key(p, mi, concert)
            m = p.measures[mi]
            prev = score.attributes_at(p, mi - 1)[1] if mi > 0 else None
            if m.key is None and prev == want:
                continue
            if m.key != want:
                fixed += 1
            m.key = want if (mi == 0 or prev != want) else None
    try:
        fixed += _trust_read_written_keys(score, parts)
    except Exception:  # noqa: BLE001 — never blocking
        import traceback
        traceback.print_exc()
    for p in parts:
        for mi in range(len(p.measures)):
            respell_measure(score, p, mi)
    return fixed


def _trust_read_written_keys(score, parts) -> int:
    """Transposing instrument whose written key signature does not follow the strict transposition (old
    editions: clarinet in B flat written with 2 sharps in A major): when every key signature read at the
    starts of systems of a section (from a change of key or of instrument key to the next one) give mostly
    (70 %) the same value, at least twice, and never the computed one, the key signature read is kept."""
    from . import tones as T
    n = 0
    for p in parts:
        if _is_unpitched(p):
            continue
        ms = p.measures
        starts = [k for k, m in enumerate(ms) if k == 0 or m.key is not None or m.tone]
        for j, a in enumerate(starts):
            b = starts[j + 1] if j + 1 < len(starts) else len(ms)
            if T.shift_at(p, a) == 0 or T.no_key_at(p, a):
                continue
            cur = score.attributes_at(p, a)[1]
            reads = [getattr(ms[k], "read_key", None) for k in range(a, b)]
            reads = [r for r in reads if r is not None]
            if len(reads) < 2:
                continue
            r = max(set(reads), key=reads.count)
            # (a stray misreading does not prevent it; the computed key signature never read)
            if r == cur or reads.count(r) < max(2, 0.7 * len(reads)) or cur in reads:
                continue
            # another key of the instrument explains it (clarinet in B♭, not in A): change of instrument key
            concert = _norm(cur - T.shift_at(p, a))
            ins = dic.match_instrument(p.instrument or "")[0] or {}
            cur_t = T.tone_at(p, a).get("key") or p.instrument_key or "C"
            keys = [k for k in [p.instrument_key or "C"] + list(ins.get("variants") or {}) if k != cur_t]
            fits = sorted({k for k in keys if _norm(concert + dic.key_shift(dic.transposition_of(k, 0)[0])) == r})
            if len(fits) == 1 and a == 0 and not ms[0].tone and not getattr(p, "tones", None):
                # from the first measure: it is the key of the instrument, not a change of key (a change left
                # there, then "back" to the former key, came back when the user chose the key of the part)
                p.instrument_key, p.octave = fits[0], 0
                p.transpose_chromatic, p.transpose_diatonic = dic.transposition_of(fits[0], 0)
                if b < len(ms) and not ms[b].tone:
                    ms[b].tone = T.ensure_tone(p, {"key": cur_t, "octave": 0})
            elif len(fits) == 1:
                ms[a].tone = T.ensure_tone(p, {"key": fits[0], "octave": 0})
                if b < len(ms) and not ms[b].tone:
                    # (the instrument of before comes back at the next section)
                    ms[b].tone = T.ensure_tone(p, {"key": cur_t, "octave": 0})
            ms[a].key = r
            n += 1
    return n


def _printed_keys(parts, mi, systems: int = 3) -> list:
    """Key signatures read at the start of the first systems from the measure mi on, one list per system, on
    the staves written at concert pitch (trumpets, horns, timpani… may be written without a key signature)."""
    from . import tones as T
    ps = [p for p in parts if not _is_unpitched(p) and not _flexible(p)]
    n = max((len(p.measures) for p in parts), default=0)
    out = []
    for mj in range(mi, n):
        if not (mj == 0 or any(mj < len(p.measures) and p.measures[mj].new_system for p in parts)):
            continue
        out.append([p.measures[mj].read_key for p in ps
                    if mj < len(p.measures) and p.measures[mj].read_key is not None
                    and T.shift_at(p, mj) == 0 and not T.no_key_at(p, mj)])
        if len(out) >= systems:
            break
    return out


def _still_printed(parts, mi, old, new) -> bool:
    """A key signature that loses signs is often a reading that missed them: "nothing read" counts as
    "no sign", where a key signature read with its signs is hardly ever an invention. The change is refused when
    a good part of the staves still show the former key signature at the next start of system and after."""
    if old is None or not old or abs(new) >= abs(old) or new * old < 0:
        return False
    end = next((k for k in range(mi, max(len(p.measures) for p in parts))
                if any(k < len(p.measures) and p.measures[k].new_system for p in parts)), None)
    if end is None or any(p.measures[k].key is not None for p in parts
                          for k in range(mi + 1, min(end, len(p.measures)))):
        return False   # (changed again before the end of the system: its next start says nothing)
    rows = _printed_keys(parts, mi)
    every = [r for row in rows for r in row]
    return bool(rows) and rows[0].count(old) >= max(2, 0.2 * len(rows[0])) \
        and every.count(old) >= max(3, 0.25 * len(every))


def _key_at_start(parts, concert) -> int:
    """Start of the piece (or of the pages read): no key signature according to the vote, but the same one read on
    a good part of the staves: it is the one printed."""
    if concert != 0:
        return concert
    rows = _printed_keys(parts, 0)
    signs = [r for row in rows for r in row if r]
    if not signs:
        return concert
    k = max(set(signs), key=signs.count)
    total = sum(len(row) for row in rows)
    if rows[0].count(k) >= max(2, 0.25 * len(rows[0])) and signs.count(k) >= max(4, 0.3 * total):
        return k
    return concert


def restore_printed_keys(score) -> list[tuple[int, int]]:
    """Full score saved before the rule of _still_printed: key signature lost in the middle of the piece while the
    pages still print it. The change is removed, with the changes of key of the instruments made up at the
    same measure. Only the pitches follow, never the accidentals read. Returns the (part, measure) changed."""
    from .model import respell_measure
    from . import tones as T
    parts = [p for p in score.parts if p.measures]
    if getattr(score, "kind", "") != "score" or len(parts) < 5:
        return []
    out = []
    for mi in range(1, max(len(p.measures) for p in parts)):
        if not any(mi < len(p.measures) and p.measures[mi].key is not None for p in parts):
            continue
        old, new = T.concert_key_at(score, mi - 1), T.concert_key_at(score, mi)
        if new is None or not _still_printed(parts, mi, old, new):
            continue
        for pi, p in enumerate(score.parts):
            if mi >= len(p.measures):
                continue
            m = p.measures[mi]
            before = T.tone_at(p, mi - 1)
            stray = bool(m.tone) and (m.tone not in {T.tone_id(t["key"], t["octave"]) for t in T.part_tones(p)}
                                      or m.tone == T.tone_id(before["key"], before["octave"]))
            if m.key is None and not stray:
                continue
            if stray:
                m.tone = ""
            m.key = T.written_key(p, mi, old) if m.tone and not _is_unpitched(p) else None
            out.append((pi, mi))
            for k in range(mi, len(p.measures)):
                respell_measure(score, p, k)
    return out


def _confirmed_change(score, parts, mi, votes) -> bool:
    """Key signature change after a double barline in the middle of a system, read on few staves (the others
    took its signs for accidentals): kept when the key signature read at the start of the next system gives
    the same concert key."""
    from . import tones as T
    if not votes:
        return False
    dbl = any(mi - 1 < len(p.measures) and p.measures[mi - 1].barline_right in ("light-light", "light-heavy",
                                                                                 "heavy-light", "heavy")
              for p in parts)
    if not dbl:
        return False
    cand = max(set(votes), key=votes.count)
    n = max(len(p.measures) for p in parts)
    for mj in range(mi + 1, min(n, mi + 40)):
        if not any(mj < len(p.measures) and p.measures[mj].new_system for p in parts):
            continue
        nxt = []
        for p in parts:
            if mj < len(p.measures) and not _is_unpitched(p) and not p.measures[mj].tone and not T.no_key_at(p, mj):
                k = p.measures[mj].key
                if k is None:
                    k = getattr(p.measures[mj], "read_key", None)
                if k is not None:
                    nxt.append(_norm(k - T.shift_at(p, mj)))
        if not nxt:
            continue
        return max(set(nxt), key=nxt.count) == cand and nxt.count(cand) >= 0.5 * len(nxt)
    return False


_DIA = {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 4, 8: 5, 9: 5, 10: 6, 11: 6}


def _fixed(p) -> bool:
    """Part written at concert pitch, with the key signature of the piece."""
    return not _is_unpitched(p) and not _flexible(p) and not _is_drum(p) and p.transpose_chromatic == 0 \
        and not getattr(p, "no_key", False)


def _system_keys(parts) -> dict:
    """{first measure of a system: concert key signature printed there}, from what is read on the staves written at
    concert pitch: at least three of them, and most of them agree. None when they do not tell."""
    fixed = [p for p in parts if _fixed(p)]
    out = {}
    for mi in range(max((len(p.measures) for p in parts), default=0)):
        if mi and not any(mi < len(p.measures) and p.measures[mi].new_system for p in parts):
            continue
        got = [p.measures[mi].read_key for p in fixed if mi < len(p.measures) and p.measures[mi].read_key is not None]
        best = max(set(got), key=got.count) if got else None
        out[mi] = best if len(got) >= 3 and got.count(best) >= 0.6 * len(got) else None
    return out


def _keys_from_systems(parts, read: dict) -> None:
    """Key signatures at the start of the systems, as the whole system prints them: each part on its own waited for
    the next systems to confirm a change, and a part that enters later gave its first key signature to the start of
    the piece."""
    if sum(k is not None for k in read.values()) == 0:
        return
    cur, last = None, 0
    for mi, k in sorted(read.items()):
        between = [p.measures[j].key for p in parts for j in range(last + 1, min(mi, len(p.measures)))
                   if p.measures[j].key is not None and not p.measures[j].tone and _fixed(p)]
        if between:
            cur = max(set(between), key=between.count)
        last = mi
        if k is None:
            continue
        for p in parts:
            if mi >= len(p.measures) or p.measures[mi].tone or _is_unpitched(p):
                continue
            m = p.measures[mi]
            if mi == 0:
                if m.read_key is None and m.bbox is None:
                    m.key = None            # not on this system: nothing to say about it
                elif _fixed(p):
                    m.key = k
            elif k == cur:
                m.key = None                # same as before: no change here
            elif cur is not None and _fixed(p) and m.read_key is not None:
                m.key = k
        cur = k


def _no_signs_at_all(parts, read: dict) -> set:
    """First measures of the systems of the passages where nobody has a key signature, transposing instruments included:
    the clarinet in B♭ does not receive the two sharps it would have in C major."""
    from . import tones as T
    told = [p for p in parts if not _is_unpitched(p) and not _is_drum(p) and not getattr(p, "no_key", False)
            and (not _flexible(p) or "clarinet" in (p.instrument or p.name or "").lower())]
    out, run, seen = set(), [], []

    def close():
        if len(seen) >= 2 and seen.count(0) >= 0.8 * len(seen):
            out.update(run)
        run.clear()
        seen.clear()
    for mi, k in sorted(read.items()):
        if k:
            close()
            continue
        run.append(mi)
        seen += [p.measures[mi].read_key for p in told if mi < len(p.measures)
                 and p.measures[mi].read_key is not None and T.shift_at(p, mi)]
    close()
    return out


def _is_drum(p) -> bool:
    """Unpitched percussion, even on a staff with an ordinary clef (triangle, bass drum)."""
    if "timpani" in (p.instrument or "").lower():
        return False
    ins = dic.match_instrument(p.instrument or "")[0] if p.instrument else None
    return bool(ins) and ins.get("name") in ("Snare Drum", "Bass Drum", "Cymbals", "Triangle", "Drum Set")


def _infer_no_key(score, parts, read: dict, bare: set) -> int:
    """Horns, trumpets, timpani and percussion printed without a key signature while the piece has one (their accidentals
    are written before the notes). They are marked "always without a key signature" instead of receiving one that is
    not on the page, or another key. Returns the number of parts marked."""
    from . import tones as T
    timpani = ("timbal", "timpan", "pauke")

    def name(p):
        return (p.instrument or p.name or "").lower()

    def none_seen(p):
        """Key signatures read where the instrument should have one."""
        return [p.measures[mi].read_key for mi, key in read.items()
                if key is not None and mi not in bare and mi < len(p.measures) and p.measures[mi].read_key is not None
                and _norm(key + T.shift_at(p, mi)) != 0]

    def bare_part(p, least=1):
        seen = none_seen(p)
        return len(seen) >= least and seen.count(0) >= 0.8 * len(seen)

    def accidentals(p):
        """Printed accidentals that a natural horn or trumpet, written in C, hardly ever has."""
        notes = [nt for m in p.measures for e in m.events for nt in e.notes]
        n = sum(1 for nt in notes if nt.accidental in ("sharp", "flat"))
        return n >= 3 and n >= 0.08 * len(notes)
    todo = [p for p in parts if not _is_unpitched(p) and not getattr(p, "tones", None) and not getattr(p, "no_key", False)
            and "clarinet" not in name(p) and (_flexible(p) or _is_drum(p))]
    brass = [p for p in todo if not _is_drum(p) and not any(w in name(p) for w in timpani)]
    known = [r for p in brass if _label_key(p) for r in none_seen(p)]
    # the instruments whose key is printed tell the habit of the edition, for the others too
    habit = len(known) >= 2 and known.count(0) >= 0.8 * len(known)
    out = []
    for p in todo:
        if _is_drum(p):
            ok = bare_part(p)
        elif any(w in name(p) for w in timpani):
            # (tonic and dominant written C and G: transposed, not without a key signature)
            steps = {nt.pitch.step for m in p.measures for e in m.events for nt in e.notes if nt.pitch}
            ok = bare_part(p) and bool(steps - {"C", "G"})
        else:
            ok = habit and not none_seen(p) or bare_part(p) and (habit or accidentals(p) or bool(_label_key(p)) and bare_part(p, 2))
        if ok:
            out.append(p)
    for p in out:
        p.no_key = True
    return len(out)


def _infer_transpositions(score, parts) -> int:
    """Instruments written in several keys (trumpet in C, D, B♭…, horn, clarinet in A or B♭,
    timpani written in C): since the concert key is voted by the non-transposing
    instruments, the key signature read at the start gives the instrument's key when it does
    not match its usual key (e.g. a "Tromba" in D written in C). Returns the number of parts
    whose transposition changed."""
    base = [p.measures[0].key for p in parts if p.measures[0].key is not None and not _is_unpitched(p)
            and p.transpose_chromatic == 0 and not _flexible(p) and not getattr(p, "no_key", False)]
    if len(base) < 3:
        return 0
    concert = max(set(base), key=base.count)
    if base.count(concert) < 0.6 * len(base):
        return 0
    n = 0
    for p in parts:
        k0 = p.measures[0].key
        if k0 is None or _is_unpitched(p) or not _flexible(p) or getattr(p, "tones", None) \
                or getattr(p, "no_key", False):
            # keys of the instrument chosen by the user (instrument changing key): kept
            continue
        if _norm(concert + dic.key_shift(p.transpose_chromatic)) == k0:
            continue
        if _label_key(p):
            # key printed in the instrument's name ("B♭ Trumpet", "Tromba in D"): the key signature read
            # is wrong, not the key of the instrument (it is corrected by the vote of the other staves)
            continue
        cands = [t for t in range(-11, 12) if _norm(concert + dic.key_shift(t)) == k0]
        if not cands:
            continue
        nm_ = (p.instrument or p.name or "").lower()
        if k0 == 0 and any(w in nm_ for w in ("timbal", "timpan", "pauke")) \
                and any(nt.accidental in ("flat", "sharp") for m in p.measures
                                        for e in m.events for nt in e.notes):
            # timpani written without a key signature, accidentals written before the notes (19th-century
            # practice): they are at concert pitch, not "written in C"
            continue
        if "horn" in nm_ or nm_.startswith("cor") and "cornet" not in nm_:
            cands = [t for t in cands if t <= 0] or cands   # (a horn sounds lower than written)
        t = min(cands, key=lambda t: (abs(t), -t))
        p.transpose_chromatic = t
        p.transpose_diatonic = (1 if t >= 0 else -1) * _DIA[abs(t) % 12]
        n += 1
    return n


def _infer_tone_changes(score, parts, bare=()) -> int:
    """Clarinets changing instrument during the piece ("muta in A"): the key signature read on their staff
    (start of system, change after a barline) fits, from a measure on and on the next reading as well, the
    concert key only with another key of the instrument (A instead of B♭): change of key of the instrument
    there. Returns the number of changes."""
    from . import tones as T
    n = max(len(p.measures) for p in parts)
    fixed = [p for p in parts if not _is_unpitched(p) and p.transpose_chromatic == 0 and not _flexible(p)
             and not getattr(p, "no_key", False)]
    if len(fixed) < 3:
        return 0

    def concert_at(mi):
        ks = [score.attributes_at(p, mi)[1] for p in fixed if mi < len(p.measures)]
        ks = [k for k in ks if k is not None]
        if not ks:
            return None
        c = max(set(ks), key=ks.count)
        return c if ks.count(c) >= 0.6 * len(ks) else None
    out = 0
    for p in parts:
        if "clarinet" not in (p.instrument or "").lower() or getattr(p, "no_key", False):
            continue
        ins = dic.match_instrument(p.instrument)[0] or {}
        keys = [p.instrument_key or "C"] + [k for k in (ins.get("variants") or {}) if k != p.instrument_key]
        obs = []
        # (from the first measure: clarinet in B♭ at the start taken for the clarinet in A of its label)
        for mi in range(0, min(n, len(p.measures))):
            m = p.measures[mi]
            r = m.key if m.key is not None else (getattr(m, "read_key", None) if m.new_system else None)
            if mi == 0 and getattr(m, "read_key", None) is not None:
                r = m.read_key
            if r is None or m.tone:
                continue
            c = concert_at(mi)
            if c is None or mi in bare:
                continue
            fits = [k for k in keys if _norm(c + dic.key_shift(dic.transposition_of(k, 0)[0])) == r]
            obs.append((mi, fits))
        for j in range(len(obs) - 1):
            mi, fits = obs[j]
            cur = T.tone_at(p, mi).get("key") or p.instrument_key or "C"
            if len(fits) != 1 or fits[0] == cur:
                continue
            nxt = obs[j + 1][1]
            if nxt != fits:
                continue
            p.measures[mi].tone = T.ensure_tone(p, {"key": fits[0], "octave": 0})
            out += 1
    return out


def _label_key(part) -> str:
    """Key of the instrument written in one of its labels ("B♭ Trumpet 1" → "Bb"), otherwise ""."""
    for lb in getattr(part, "labels", None) or []:
        try:
            ins, ton, _ = dic.match_instrument(lb)
        except Exception:  # noqa: BLE001
            continue
        if ins is not None and ton:
            return ton
    return ""


def _flexible(part) -> bool:
    """Instrument whose key varies between scores."""
    name = (part.instrument or part.name or "").lower()
    return any(w in name for w in ("tromp", "trump", "tromba", "cornet", "cor ", "cor\u00a0", "horn", "corno",
                                   "clarinet", "timbal", "timpan", "pauke")) or name.strip() == "cor"


def _norm(fifths: int) -> int:
    while fifths > 7:
        fifths -= 12
    while fifths < -7:
        fifths += 12
    return fifths


# ------------------------------------------------ extra staves
# An instrument may occupy several staves of a system: divided string section ("Contrebasse div. 2",
# exported as one more MusicXML part) or multi-staff instrument, harp and keyboards ("Harpe 1 portée 2",
# exported with the first staff as a single two-staff part, like the piano).
import re  # noqa: E402

_EXTRA_RX = re.compile(r"^(.*) (div\.|portée) (\d+)$")
MULTI_STAFF = {"Harp", "Piano", "Celesta", "Organ", "Harpsichord", "Accordion"}
_DIVISI_OK = {"Violin", "Viola", "Cello", "Double Bass"} | MULTI_STAFF


def extra_staff_root(name: str) -> tuple[str, int]:
    """"Violon 1 div. 2" → ("Violon 1", 2); "Harpe 1 portée 2" → ("Harpe 1", 2);
    "Alto" → ("Alto", 1)."""
    m = _EXTRA_RX.match(name or "")
    return (m.group(1), int(m.group(3))) if m else (name, 1)


def is_extra_staff(name: str) -> bool:
    return bool(_EXTRA_RX.match(name or ""))


def is_grand_staff_extra(name: str) -> bool:
    """Extra staff of a multi-staff instrument (harp, keyboards)."""
    m = _EXTRA_RX.match(name or "")
    return bool(m) and m.group(2) == "portée"


def extra_staff_name(root: str, n: int, instrument: str = "") -> str:
    return f"{root} {'portée' if instrument in MULTI_STAFF else 'div.'} {n}"
