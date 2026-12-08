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


def strip_objects(part, allowed: set) -> int:
    """Removes the objects not allowed from the part; returns the number removed."""
    n = 0
    for m in part.measures:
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
        strip_objects(part, allowed)
