"""Score type (separate part or full score) and instruments of the full score.

- Part ("part"): a single instrument, one staff per system; multi-measure rests are
  recognised there.
- Full score ("score"): several instruments, possibly transposing (B♭, F, E♭…). No
  multi-measure rest. The names written to the left of the staves are used to assign each
  staff to its part, even when the engraver hides empty staves or splits / groups sections
  ("Bsn. 1", "Bsn. 2" then "Bsn. 1.2").
"""
from __future__ import annotations

import os

import copy
from dataclasses import dataclass, field
from typing import Optional

from . import dictionaries as dic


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
    return PartSpec(name=dic.display_name(ins["name"]), number=number, instrument=ins["name"], instrument_key=instrument_key, octave=octave,
                    clef=ins.get("clef", "G"), labels=[label])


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
    then ripieno: Pulcinella, concerti grossi): the instruments of the first group are named "solo",
    otherwise the two groups would merge into the same parts."""
    import os
    if os.environ.get("PS_NOSOLOBLOCK"):
        return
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
    # double bass / contrabassoon from the neighbours; unnamed staff between two instruments of the same
    # family: the most likely one of that family
    first_labels, guessed = dic.neighbour_fix(first_labels, guess=True)
    specs = [spec_from_label(lb, f"Portée {k + 1}") for k, lb in enumerate(first_labels)]
    for k in guessed:
        specs[k].labels = [raw[k]] if raw[k] else []
    split_shared_labels(specs, first_labels)
    if not os.environ.get("PS_NOPAIRNUM"):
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
    ins, ton, nums = dic.match_instrument(label, _spec_instruments(specs))
    if ins is None:
        # label unknown to the dictionary: direct comparison with the part names
        base = dic.parse_label(label)[0]
        best, bs = None, 0.0
        for k, sp in enumerate(specs):
            for nm in [sp.name] + sp.labels:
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
        base = copy.deepcopy(allins.get(sp.instrument, {"name": key, "aliases": []}))
        base["name"] = key
        base["aliases"] = list(base.get("aliases", [])) + [lb for lb in sp.labels if lb]
        out.append(base)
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
        if getattr(sp, "lines", 0) in (1, 2, 5):
            part.staff_lines = sp.lines
        # options of the Instrument window chosen before the reading
        if getattr(sp, "display_label", ""):
            part.display_label = sp.display_label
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


def _is_unpitched(part) -> bool:
    for m in part.measures:
        if m.clef is not None:
            return m.clef.sign == "percussion"
    return False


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
    _infer_transpositions(score, parts)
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
        if mi > 0 and len(votes) < 0.3 * base:
            # key signature change seen on too few staves: reading error
            for p in parts:
                if mi < len(p.measures) and p.measures[mi].key is not None and not p.measures[mi].tone:
                    p.measures[mi].key = None
                    fixed += 1
            continue
        concert = max(set(votes), key=votes.count)
        if votes.count(concert) < 0.4 * len(votes):
            continue
        for p in parts:
            if mi >= len(p.measures):
                continue
            want = 0 if _is_unpitched(p) else T.written_key(p, mi, concert)
            m = p.measures[mi]
            prev = score.attributes_at(p, mi - 1)[1] if mi > 0 else None
            if m.key is None and prev == want:
                continue
            if m.key != want:
                fixed += 1
            m.key = want if (mi == 0 or prev != want) else None
    for p in parts:
        for mi in range(len(p.measures)):
            respell_measure(score, p, mi)
    return fixed


_DIA = {0: 0, 1: 1, 2: 1, 3: 2, 4: 2, 5: 3, 6: 3, 7: 4, 8: 5, 9: 5, 10: 6, 11: 6}


def _infer_transpositions(score, parts) -> int:
    """Instruments written in several keys (trumpet in C, D, B♭…, horn, clarinet in A or B♭,
    timpani written in C): since the concert key is voted by the non-transposing
    instruments, the key signature read at the start gives the instrument's key when it does
    not match its usual key (e.g. a "Tromba" in D written in C). Returns the number of parts
    whose transposition changed."""
    import os
    if os.environ.get("PS_NOINFERTRANS"):
        return 0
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
        cands = [t for t in range(-11, 12) if _norm(concert + dic.key_shift(t)) == k0]
        if not cands:
            continue
        nm_ = (p.instrument or p.name or "").lower()
        if k0 == 0 and any(w in nm_ for w in ("timbal", "timpan", "pauke")) and not os.environ.get(
                "PS_TIMPTRANS") and any(nt.accidental in ("flat", "sharp") for m in p.measures
                                        for e in m.events for nt in e.notes):
            # timpani written without a key signature, accidentals written before the notes (19th-century
            # practice): they are at concert pitch, not "written in C"
            continue
        t = min(cands, key=lambda t: (abs(t), -t))
        p.transpose_chromatic = t
        p.transpose_diatonic = (1 if t >= 0 else -1) * _DIA[abs(t) % 12]
        n += 1
    return n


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
