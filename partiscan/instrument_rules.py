"""Objects recognised depending on the instrument.

Some objects only make sense for some instruments: lyrics for voices, cross or diamond
noteheads for percussion… Recognising them elsewhere only brings errors. Each instrument
of the dictionary therefore has the list of objects to keep; the others are removed after
recognition. Default settings derived from the instrument family, modifiable
(Recognition ▸ Objects recognised per instrument)."""
from __future__ import annotations

import json

OBJECTS = [
    ("lyrics", "Paroles"),
    ("tremolos", "Trémolos"),
    ("slurs", "Liaisons de phrasé"),
    ("heads", "Têtes en croix, losange, carré"),
    ("gliss", "Glissandos"),
    ("ornaments", "Ornements baroques (mordants, pralltriller)"),
]
OBJECT_LABELS = dict(OBJECTS)
ALL = {k for k, _ in OBJECTS}
OFF_BY_DEFAULT = {"ornaments"}  # rare (baroque music): often false positives
UNKNOWN = "(instrument non identifié)"


def default_allowed(entry) -> set:
    """Objects recognised by default for an entry of the instrument dictionary (None:
    unidentified instrument → everything is recognised)."""
    if not entry:
        return set(ALL) - OFF_BY_DEFAULT
    fam = (entry.get("family") or "").lower()
    name = (entry.get("name") or "").lower()
    allowed = set()
    if fam == "voices":
        allowed |= {"lyrics", "slurs"}
    elif fam == "strings":
        allowed |= {"tremolos", "slurs"}
        if "harp" in name:
            allowed.add("gliss")
    elif fam == "percussion":
        allowed |= {"tremolos", "heads", "gliss"}
    else:
        allowed |= {"slurs"}
    return allowed


class Rules:
    """Objects recognised per instrument: default settings + user changes (only the
    differences are saved)."""

    def __init__(self, overrides: dict | None = None):
        self.overrides = {k: set(v) for k, v in (overrides or {}).items()}

    def allowed(self, entry) -> set:
        key = entry["name"] if entry else UNKNOWN
        if key in self.overrides:
            return set(self.overrides[key])
        return default_allowed(entry)

    def one_line_default(self, entry) -> bool:
        """One-line staff remembered for this instrument ("one_line" pseudo-object)."""
        return "one_line" in self.allowed(entry)

    def set_allowed(self, entry_or_name, allowed: set, default: set) -> None:
        key = entry_or_name["name"] if isinstance(entry_or_name, dict) else entry_or_name
        if set(allowed) == set(default):
            self.overrides.pop(key, None)
        else:
            self.overrides[key] = set(allowed)

    def to_json(self) -> str:
        return json.dumps({k: sorted(v) for k, v in self.overrides.items()}, ensure_ascii=False)

    @staticmethod
    def from_json(text) -> "Rules":
        try:
            d = json.loads(text) if text else {}
        except (TypeError, ValueError):
            d = {}
        return Rules(d if isinstance(d, dict) else {})


def entry_for_part(part, instruments=None):
    """Dictionary entry for a part (chosen instrument, otherwise its name)."""
    from . import dictionaries as dic
    instruments = instruments if instruments is not None else dic.load().get("instruments", [])
    if getattr(part, "instrument", ""):
        for ins in instruments:
            if ins["name"] == part.instrument:
                return ins
    entry, _, _ = dic.match_instrument(part.name or "", instruments)
    return entry


def is_voice(entry) -> bool:
    return bool(entry) and (entry.get("family") or "").lower() == "voices"


_FILL_TYPES = ("eighth", "quarter", "16th", "half")


def _unpair_voice_measure(m, expected) -> int:
    """Two-note tremolo on a voice (impossible: a singer does not alternate two notes): it is
    a beam read as tremolo strokes. The pair is removed; when the measure no longer adds up and
    its notes are all of a uniform value that fills it, they get that value and one beam."""
    import os
    from fractions import Fraction
    paired = [e for e in m.events if e.tremolo_pair]
    if not paired:
        return 0
    for e in paired:
        e.tremolo, e.tremolo_pair = 0, ""
        if e.tuplet == (2, 1):
            e.tuplet = None
    if expected and not os.environ.get("PS_NOVOICEUNPAIR"):
        for v in sorted({e.voice for e in m.events}):
            seq = [e for e in m.events if e.voice == v and not e.grace]
            if not any(e in paired for e in seq):
                continue
            total = sum((e.quarters() for e in seq), Fraction(0))
            if total == expected or any(e.tuplet or e.dots for e in seq):
                continue
            from .model import TYPE_QUARTERS
            for t in _FILL_TYPES:
                if TYPE_QUARTERS.get(t) and TYPE_QUARTERS[t] * len(seq) == expected:
                    run = [e for e in seq if e in paired]
                    for e in seq:
                        e.duration_type = t
                    if t in ("eighth", "16th") and len(run) >= 2:
                        g = "bv" + (run[0].id or "x")
                        for e in run:
                            if not e.is_rest:
                                e.beam_group = g
                    break
    return len(paired)


def strip_objects(part, allowed: set, voice: bool = False, expected=None) -> int:
    """Removes the objects not allowed from the part; returns the number removed.
    voice: the part is a voice, where two-note tremolos are removed too (expected(mi) gives
    the expected length of measure mi of part.measures, to repair the values)."""
    n = 0
    for mi, m in enumerate(part.measures):
        if voice and "tremolos" not in allowed:
            n += _unpair_voice_measure(m, expected(mi) if expected else None)
        for e in m.events:
            if "lyrics" not in allowed and e.lyrics:
                n += len(e.lyrics)
                e.lyrics = []
            # tremolo between two notes (fingered tremolo): possible on any instrument
            if "tremolos" not in allowed and e.tremolo and not e.tremolo_pair:
                n += 1
                e.tremolo = 0
            if "slurs" not in allowed and (e.slur_start or e.slur_stop):
                n += e.slur_start
                e.slur_start = e.slur_stop = 0
            if "heads" not in allowed and e.notehead:
                n += 1
                e.notehead = ""
            if "ornaments" not in allowed and e.short_trill:
                n += 1
                e.short_trill = False
            if "gliss" not in allowed and (e.gliss_start or e.gliss_stop):
                n += e.gliss_start
                e.gliss_start = e.gliss_stop = 0
    return n


def apply_rules(score, rules: Rules, override: set | None = None) -> None:
    """Applies the rules to each part. override: objects confirmed when starting the
    recognition of a separate part (take precedence)."""
    for part in score.parts:
        if override is not None and len(score.parts) == 1:
            allowed = set(override)
        else:
            allowed = (rules or Rules()).allowed(entry_for_part(part))
        strip_objects(part, allowed, voice=is_voice(entry_for_part(part)),
                      expected=lambda i, _p=part: _safe_expected(score, _p, i))


def _safe_expected(score, part, mi):
    try:
        return score.expected_quarters(part, mi)
    except Exception:  # noqa: BLE001
        return None
