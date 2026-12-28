"""Editor keyboard shortcuts, with three models taken from engraving software: Dorico,
MuseScore and Sibelius.

A shortcut is written as in Qt: "Shift+N", "Ctrl+3", "5", "[", "Num+Enter" (numeric
keypad), "Space", "Delete"… The letters A to G (notes) and the arrows stay fixed in all
models.

As in Sibelius and PhotoScore, the numeric keypad digits choose the duration and those of
the top row add an interval (Shift: below); Ctrl+digit creates a tuplet (Ctrl+3: triplet),
as in MuseScore. The Dorico model follows Dorico: the digits (top row or keypad) choose the
duration (6 quarter, 5 eighth…) and Alt+digit adds an interval (Shift+Alt: below)."""
from __future__ import annotations

import json
import re

INTERVAL_NAMES = {2: "seconde", 3: "tierce", 4: "quarte", 5: "quinte", 6: "sixte", 7: "septième", 8: "octave",
                  9: "neuvième", 10: "dixième", 11: "onzième", 12: "douzième", 13: "treizième", 15: "double octave"}

# (action, label)
ACTIONS = [
    ("insert_mode", "Mode insertion (saisie de notes)"),
    ("dur_whole", "Ronde"), ("dur_half", "Blanche"), ("dur_quarter", "Noire"), ("dur_eighth", "Croche"),
    ("dur_16th", "Double croche"), ("dur_32nd", "Triple croche"),
    ("dot", "Point d'augmentation"), ("ddot", "Double point"),
    ("rest", "Silence (en insertion : saisie de silences)"),
    ("sharp", "Dièse"), ("flat", "Bémol"), ("natural", "Bécarre"),
    ("dsharp", "Double dièse"), ("dflat", "Double bémol"),
    ("tie", "Liaison de prolongation"), ("slur", "Liaison de phrasé"),
    ("grace", "Notes ornementales barrées (saisie / conversion)"), ("grace_appo", "Appoggiatures (saisie / conversion)"),
    ("gliss", "Glissando vers la note suivante"), ("lyrics", "Paroles"),
    ("tuplet", "N-olet : menu des rapports"),
    ("tup2", "Duolet"), ("tup3", "Triolet"), ("tup4", "Quartolet"), ("tup5", "Quintolet"), ("tup6", "Sextolet"),
    ("tup7", "Septolet"), ("tup9", "Nonolet"),
    ("accent", "Accent"), ("staccato", "Staccato"), ("tenuto", "Tenuto"), ("marcato", "Marcato"),
    ("staccatissimo", "Staccatissimo"),
] + [(f"int_up{n}", f"Intervalle au-dessus : {INTERVAL_NAMES[n]} (+{n})") for n in range(2, 9)] + [
    (f"int_dn{n}", f"Intervalle au-dessous : {INTERVAL_NAMES[n]} (−{n})") for n in range(2, 9)] + [
    ("int_custom", "Intervalle personnalisé…"),
    ("cresc", "Soufflet crescendo"), ("dim", "Soufflet diminuendo"),
    ("voice1", "Voix 1"), ("voice2", "Voix 2"), ("voice3", "Voix 3"), ("voice4", "Voix 4"),
    ("swap_voices", "Inverser les voix 1 et 2 (sélection, ou mesure de la note)"),
    ("input_voice2", "Mode saisie : saisir dans la voix 2 (sous la note sélectionnée) / revenir à la voix 1"),
    ("align_voices", "Aligner deux notes de voix différentes (la voix 2 vient au moment de la voix 1)"),
    ("flip", "Inverser (hampe, ou position au-dessus / au-dessous de la portée)"),
    ("note_left", "Déplacer la note vers la gauche (valeur de la grille)"),
    ("note_right", "Déplacer la note vers la droite (valeur de la grille)"),
    ("rebeam", "Recalculer les ligatures"),
    ("mrepeat1", "Mesure répétée : répète la mesure précédente (⁒)"),
    ("mrepeat2", "Mesure répétée : répète les deux mesures précédentes"),
    ("line_break", "Saut de ligne avant la mesure (poser / retirer)"),
    ("toggle_view", "Conducteur ↔ partie de la note sélectionnée"),
    ("rehearsal", "Repère (lettre, chiffre, numéro de mesure)"),
    ("repeat", "Répéter la note (ou l'accord) après elle"),
    ("copy", "Copier le passage"), ("cut", "Couper le passage"), ("paste", "Coller"),
    ("octave_up", "Monter d'une octave (note, accord ou passage)"),
    ("octave_down", "Descendre d'une octave (note, accord ou passage)"),
    ("staff_up", "Note à la même position sur la portée au-dessus"),
    ("staff_down", "Note à la même position sur la portée au-dessous"),
    ("dup_next", "Dupliquer sur l'instrument suivant"), ("dup_prev", "Dupliquer sur l'instrument précédent"),
    ("move_next", "Déplacer sur l'instrument suivant"), ("move_prev", "Déplacer sur l'instrument précédent"),
    ("edit", "Modifier le texte / l'armure / le n-olet sélectionné"),
    ("delete", "Supprimer (la note disparaît)"),
    ("delete_rest", "Supprimer en gardant un silence"),
    ("jump_bar", "Barre de saut : rechercher une commande, aller à une mesure, une page, une partie"),
    ("play", "Lire / arrêter la lecture (depuis l'élément sélectionné)"),
    ("play_start", "Lire depuis le début"),
    ("play_p", "Lire / arrêter (raccourci court)"),
    ("mixer", "Mixer"),
]
LABELS = dict(ACTIONS)

PRESETS = {
    "MuseScore": {
        "insert_mode": "N",
        "dur_whole": "Num+7", "dur_half": "Num+6", "dur_quarter": "Num+5", "dur_eighth": "Num+4",
        "dur_16th": "Num+3", "dur_32nd": "Num+2",
        "dot": ".", "rest": "0",
        # MuseScore has no default accidental shortcut (toolbar); "+" is the tie
        "sharp": "", "flat": "", "natural": "",
        "dsharp": "Alt++", "dflat": "Alt+-", "ddot": "Alt+.",
        "tie": "+", "slur": "S", "tuplet": "",
        "grace": ":", "grace_appo": "", "gliss": "", "lyrics": "Ctrl+L",
        "accent": "Shift+V", "staccato": "Shift+S", "tenuto": "Shift+N", "marcato": "Shift+O",
        "staccatissimo": "",
        **{f"int_up{n}": str(n) for n in range(2, 9)}, **{f"int_dn{n}": f"Shift+{n}" for n in range(2, 9)},
        **{f"tup{n}": f"Ctrl+{n}" for n in (2, 3, 4, 5, 6, 7, 9)},
        "int_custom": "",
        "cresc": "<", "dim": ">",
        "voice1": "Ctrl+Alt+1", "voice2": "Ctrl+Alt+2", "voice3": "Ctrl+Alt+3", "voice4": "Ctrl+Alt+4",
        "edit": "F2", "delete": "Delete", "delete_rest": "Ctrl+Delete", "repeat": "R", "copy": "Ctrl+C", "cut": "Ctrl+X", "paste": "Ctrl+V",
        "swap_voices": "V", "align_voices": "", "flip": "Alt+X", "note_left": "Alt+Left",
        "note_right": "Alt+Right", "rebeam": "", "dup_next": "Ctrl+D", "dup_prev": "Ctrl+Shift+D", "move_next": "Alt+M", "move_prev": "Alt+N",
        "staff_up": "", "staff_down": "", "toggle_view": "W", "rehearsal": "",
        "octave_up": "Ctrl+Up", "octave_down": "Ctrl+Down",
    },
    "Dorico": {
        "insert_mode": "Shift+N",
        # as in Dorico: digits of the top row (and of the numeric keypad), 8 whole … 6 quarter, 5 eighth … 3 32nd
        "dur_whole": "8", "dur_half": "7", "dur_quarter": "6", "dur_eighth": "5",
        "dur_16th": "4", "dur_32nd": "3",
        "dot": ".", "rest": ",",
        "sharp": "=", "flat": "-", "natural": "0",
        "dsharp": "Alt+=", "dflat": "Alt+-", "ddot": "Alt+.",
        "tie": "T", "slur": "S", "tuplet": ";",
        "grace": "/", "grace_appo": "", "gliss": "", "lyrics": "Shift+L",
        "accent": "[", "staccato": "]", "tenuto": "'", "marcato": "", "staccatissimo": "",
        # the digits being the durations, the intervals take Alt (above) and Shift+Alt (below)
        **{f"int_up{n}": f"Alt+{n}" for n in range(2, 9)}, **{f"int_dn{n}": f"Shift+Alt+{n}" for n in range(2, 9)},
        **{f"tup{n}": f"Ctrl+{n}" for n in (2, 3, 4, 5, 6, 7, 9)},
        "int_custom": "",
        "cresc": "<", "dim": ">",
        "voice1": "Ctrl+Alt+1", "voice2": "Ctrl+Alt+2", "voice3": "Ctrl+Alt+3", "voice4": "Ctrl+Alt+4",
        "edit": "Enter", "delete": "Delete", "delete_rest": "Ctrl+Delete", "repeat": "R", "copy": "Ctrl+C", "cut": "Ctrl+X", "paste": "Ctrl+V",
        "swap_voices": "V", "align_voices": "", "flip": "Alt+X", "note_left": "Alt+Left",
        "note_right": "Alt+Right", "rebeam": "", "dup_next": "Ctrl+D", "dup_prev": "Ctrl+Shift+D", "move_next": "Alt+M", "move_prev": "Alt+N",
        "staff_up": "", "staff_down": "", "toggle_view": "W", "rehearsal": "Shift+A",
        "octave_up": "Ctrl+Alt+Up", "octave_down": "Ctrl+Alt+Down",
    },
    "Sibelius": {
        "insert_mode": "N",
        # numeric keypad, first layout
        "dur_whole": "Num+6", "dur_half": "Num+5", "dur_quarter": "Num+4", "dur_eighth": "Num+3",
        "dur_16th": "Num+2", "dur_32nd": "Num+1",
        "dot": "Num+.", "rest": "Num+0",
        "sharp": "Num+8", "flat": "Num+9", "natural": "Num+7",
        "dsharp": "Alt+Num+8", "dflat": "Alt+Num+9", "ddot": "Alt+Num+.",
        "tie": "Num+Enter", "slur": "S", "tuplet": "",
        "grace": ":", "grace_appo": "", "gliss": "", "lyrics": "Ctrl+L",
        "accent": "/", "staccato": "*", "tenuto": "", "marcato": "", "staccatissimo": "",
        **{f"int_up{n}": str(n) for n in range(2, 9)}, **{f"int_dn{n}": f"Shift+{n}" for n in range(2, 9)},
        **{f"tup{n}": f"Ctrl+{n}" for n in (2, 3, 4, 5, 6, 7, 9)},
        "int_custom": "",
        "cresc": "<", "dim": ">",
        "voice1": "Alt+1", "voice2": "Alt+2", "voice3": "Alt+3", "voice4": "Alt+4",
        "edit": "Enter", "delete": "Delete", "delete_rest": "Ctrl+Delete", "repeat": "R", "copy": "Ctrl+C", "cut": "Ctrl+X", "paste": "Ctrl+V",
        "swap_voices": "V", "align_voices": "", "flip": "Alt+X", "note_left": "Alt+Left",
        "note_right": "Alt+Right", "rebeam": "", "dup_next": "Ctrl+D", "dup_prev": "Ctrl+Shift+D", "move_next": "Alt+M", "move_prev": "Alt+N",
        "staff_up": "", "staff_down": "", "toggle_view": "W", "rehearsal": "",
        "octave_up": "Ctrl+Up", "octave_down": "Ctrl+Down",
    },
}
# actions without a shortcut in the original software: a default shortcut anyway (all editor commands have a
# shortcut, in all three models)
FALLBACK = {
    "tuplet": "Ctrl+Alt+T", "grace_appo": "Alt+G", "gliss": "Alt+L",
    "tenuto": "Ctrl+Alt+E", "marcato": "Ctrl+Alt+K", "staccatissimo": "Ctrl+Alt+S",
    "int_custom": "Alt+I", "align_voices": "Ctrl+Alt+V", "rebeam": "Ctrl+Alt+B",
    # (not Ctrl+Alt+↑↓: the octave in Dorico)
    "staff_up": "Ctrl+Alt+Shift+Up", "staff_down": "Ctrl+Alt+Shift+Down", "rehearsal": "Ctrl+Alt+M",
    "mrepeat1": "Ctrl+Alt+R", "mrepeat2": "Ctrl+Alt+Shift+R", "line_break": "Ctrl+Alt+Enter",
    "jump_bar": "J",   # comme Dorico
}
# playback: Space in all three programs; the mixer: F3 in Dorico, F10 in MuseScore, M in Sibelius
for _p, _mixer in (("MuseScore", "F10"), ("Dorico", "F3"), ("Sibelius", "M")):
    PRESETS[_p].update({"play": "Space", "play_start": "Shift+Space", "mixer": _mixer, "play_p": "P"})
PRESETS["MuseScore"].update({"sharp": "=", "flat": "-", "natural": "Ctrl+Alt+N",
                             "line_break": "Enter"})          # (MuseScore: Enter = line break)
PRESETS["Dorico"].update({"marcato": "Shift+[", "staccatissimo": "Shift+]"})
# input in voice 2: Shift+V (Dorico's new voice); MuseScore keeps Shift+V for the accent
PRESETS["Dorico"]["input_voice2"] = "Shift+V"
PRESETS["Sibelius"]["input_voice2"] = "Shift+V"
PRESETS["MuseScore"]["input_voice2"] = "Alt+Shift+V"
for _p in PRESETS.values():
    for _k, _v in FALLBACK.items():
        if not _p.get(_k):
            _p[_k] = _v
    for _k, _l in ACTIONS:
        _p.setdefault(_k, "")

DEFAULT_PRESET = "MuseScore"
KEYMAP_VERSION = 9  # 2: durations on the numeric keypad, intervals on the top row; 3: Shift+digit below, Ctrl+digit tuplets

# Dorico model before version 9 (durations shifted by one and on the keypad only, sharp and natural
# swapped, grace notes on ":"): saved values still equal to these take the new Dorico shortcuts
_DORICO_V8 = {
    "dur_whole": "Num+7", "dur_half": "Num+6", "dur_quarter": "Num+5", "dur_eighth": "Num+4",
    "dur_16th": "Num+3", "dur_32nd": "Num+2",
    "sharp": "0", "natural": "=", "dsharp": "Alt+0", "grace": ":",
    **{f"int_up{n}": str(n) for n in range(2, 9)}, **{f"int_dn{n}": f"Shift+{n}" for n in range(2, 9)},
    "voice1": "Alt+1", "voice2": "Alt+2", "voice3": "Alt+3", "voice4": "Alt+4",
}

_ALIASES = {"RETURN": "ENTER", "DEL": "DELETE", "ESC": "ESCAPE", " ": "SPACE", "BACKSPACE": "BACKSPACE"}
_CODE_KEYS = {"Equal": "=", "Minus": "-", "Period": ".", "Comma": ",", "Slash": "/", "Semicolon": ";",
              "Quote": "'", "BracketLeft": "[", "BracketRight": "]", "Backslash": "\\"}
_JS_NAMES = {"ArrowLeft": "Left", "ArrowRight": "Right", "ArrowUp": "Up", "ArrowDown": "Down", " ": "Space",
             "Esc": "Escape", "Del": "Delete", "Return": "Enter"}


def normalize(seq: str):
    """"Ctrl+Shift+n" → (frozenset({'CTRL', 'SHIFT'}), 'N'). A lone "+" is a key."""
    if not seq:
        return None
    s = seq.strip()
    parts = []
    if s.endswith("++"):
        parts = s[:-2].split("+") + ["+"] if len(s) > 2 else ["+"]
    elif s == "+":
        parts = ["+"]
    else:
        parts = s.split("+")
    parts = [p for p in parts if p != ""] or ["+"]
    key = parts[-1]
    mods = set()
    for m in parts[:-1]:
        m = m.upper()
        if m in ("CTRL", "CONTROL"):
            mods.add("CTRL")
        elif m == "SHIFT":
            mods.add("SHIFT")
        elif m == "ALT":
            mods.add("ALT")
        elif m in ("NUM", "KEYPAD"):
            mods.add("NUM")
        elif m in ("META", "CMD"):
            mods.add("META")
    k = key.upper()
    k = _ALIASES.get(k, k)
    return frozenset(mods), k


_STEP = re.compile(r"(?:[A-Za-z]+\+)*(?:[A-Za-z0-9]+|.)")


def split_steps(seq: str) -> list[str]:
    """Multi-step shortcut ("Shift+R, 3", Qt notation) → ['Shift+R', '3'].
    A lone comma (",") or one inside a combination ("Ctrl+,") stays a key."""
    s = (seq or "").strip()
    out, i = [], 0
    while i < len(s):
        m = _STEP.match(s, i)
        if not m:
            break
        out.append(m.group(0))
        i = m.end()
        if s.startswith(", ", i):
            i += 2
        elif i < len(s) and s[i] == " ":
            i += 1
    return out


def normalize_seq(seq: str):
    """Shortcut (one or more steps) → tuple of normalised keys, or None."""
    steps = [normalize(x) for x in split_steps(seq)]
    if not steps or any(x is None for x in steps):
        return None
    return tuple(steps)


def candidates(key: str, code: str, ctrl: bool, shift: bool, alt: bool) -> list:
    """Possible combinations for a pressed key, from the most to the least specific (Shift is
    ignored for a symbol already "upper case" such as "+" or "<")."""
    k = _JS_NAMES.get(key, key)
    if code and code.startswith("Digit") and len(code) == 6:
        k = code[5:]
    if not k:
        return []
    num = code.startswith("Numpad") if code else False
    if num and code == "NumpadEnter":
        k = "Enter"
    if num and code == "NumpadDecimal":
        k = "."
    if num and len(code) == 7 and code[6:].isdigit():
        k = code[6:]
    if code and code.startswith("Digit") and len(code) == 6:
        k = code[5:]  # digit row, whatever the keyboard (AZERTY: & é " ' …)
    if alt and code and not (len(k) == 1 and " " < k < "\x7f") and not num:
        # macOS: Option changes the character (Option+= gives "≠", Option+N a dead key): the physical key is taken
        if code.startswith("Key") and len(code) == 4:
            k = code[3]
        elif code in _CODE_KEYS:
            k = _CODE_KEYS[code]
    base = normalize(k if k != "+" else "+")
    if base is None:
        return []
    _, kk = base
    mods = set()
    if ctrl:
        mods.add("CTRL")
    if alt:
        mods.add("ALT")
    out = []
    with_shift = mods | ({"SHIFT"} if shift else set())
    if num:
        out.append((frozenset(with_shift | {"NUM"}), kk))
        out.append((frozenset(mods | {"NUM"}), kk))
    out.append((frozenset(with_shift), kk))
    if shift and not (len(kk) == 1 and kk.isalpha()):
        out.append((frozenset(mods), kk))
    if code and code.startswith("Digit") and len(key) == 1 and key != " " and not key.isdigit():
        # digit row of a keyboard where the digits need Shift (AZERTY): a shortcut saved with the character of
        # the key (Alt+" for Alt+3) works too, after the digit
        char = normalize(key)[1]
        out.append((frozenset(with_shift), char))
        if shift:
            out.append((frozenset(mods), char))
    return out


class Keymap:
    def __init__(self, mapping: dict | None = None, preset: str = DEFAULT_PRESET):
        self.preset = preset if preset in PRESETS else DEFAULT_PRESET
        self.mapping = dict(PRESETS[self.preset])
        if mapping:
            self.mapping.update({k: v for k, v in mapping.items() if k in LABELS})
        self._index()

    def _index(self):
        """Shortcut index: single-step (lookup) and multi-step (chords), with the starts of
        multi-step shortcuts (prefixes)."""
        self.lookup, self.chords, self.prefixes = {}, {}, set()
        for act, seq in list(self.mapping.items()) + list(getattr(self, "extra", {}).items()):
            n = normalize_seq(seq)
            if n is None:
                continue
            if len(n) == 1:
                self.lookup.setdefault(n[0], act)
            else:
                self.chords.setdefault(n, act)
                for i in range(1, len(n)):
                    self.prefixes.add(n[:i])

    def set_extra(self, extra: dict) -> None:
        """Extra shortcuts (palette entries): {id: shortcut}."""
        self.extra = dict(extra or {})
        self._index()

    def action_for(self, key: str, code: str, ctrl: bool, shift: bool, alt: bool):
        for c in candidates(key, code, ctrl, shift, alt):
            if c in self.lookup:
                return self.lookup[c]
        return None

    def resolve(self, pending: tuple, key: str, code: str, ctrl: bool, shift: bool, alt: bool):
        """Key pressed after the shortcut start "pending" (empty: none).
        Returns ("action", name), ("prefix", shortcut start) or None."""
        cands = candidates(key, code, ctrl, shift, alt)
        if pending:
            for c in cands:
                seq = tuple(pending) + (c,)
                if seq in self.chords:
                    return ("action", self.chords[seq])
                if seq in self.prefixes:
                    return ("prefix", seq)
            return None
        for c in cands:
            if c in self.lookup:
                return ("action", self.lookup[c])
        for c in cands:
            if (c,) in self.prefixes:
                return ("prefix", (c,))
        return None

    def action_with(self, seq: str):
        """Action that already uses this shortcut (or of which it is the start / that it starts)."""
        n = normalize_seq(seq)
        if n is None:
            return None
        for act, s2 in list(self.mapping.items()) + list(getattr(self, "extra", {}).items()):
            m = normalize_seq(s2)
            if m is None:
                continue
            k = min(len(m), len(n))
            if m[:k] == n[:k]:
                return act
        return None

    def shortcut(self, action: str) -> str:
        return self.mapping.get(action, "")

    def conflicts(self) -> list:
        """Identical shortcuts, or where one is the start of the other ("Shift+R" and
        "Shift+R, 3"): [(shortcut, existing action, conflicting action)]."""
        seen, out = [], []
        for act, seq in self.mapping.items():
            n = normalize_seq(seq)
            if n is None:
                continue
            for m, other in seen:
                k = min(len(m), len(n))
                if m[:k] == n[:k]:
                    out.append((seq, other, act))
                    break
            else:
                seen.append((n, act))
        return out

    # ------------------------------------------------------------ settings
    def to_json(self) -> str:
        return json.dumps({"preset": self.preset, "mapping": self.mapping, "version": KEYMAP_VERSION},
                          ensure_ascii=False)

    @staticmethod
    def from_json(text: str | None) -> "Keymap":
        try:
            d = json.loads(text) if text else {}
        except (ValueError, TypeError):
            d = {}
        ver = d.get("version", 1)
        mapping = d.get("mapping") if ver >= 3 else None  # old format: model
        if mapping and ver < 4 and mapping.get("swap_voices") == "Alt+X":
            # 4: swap voices moves to "V" (old default Alt+X)
            mapping = {k: v for k, v in mapping.items() if k != "swap_voices"}
        if mapping and ver < 5 and mapping.get("flip") == "X":
            # 5: flip (stem…) moves to Alt+X
            mapping = {k: v for k, v in mapping.items() if k != "flip"}
        if mapping and ver < 6:
            # 6: Alt+↑↓ and Alt+Shift+↑↓ reserved for pitch (diatonic / chromatic, like Dorico): a custom
            # action on these keys hid them
            pitch_keys = {"ALT+UP", "ALT+DOWN", "ALT+SHIFT+UP", "ALT+SHIFT+DOWN", "SHIFT+ALT+UP",
                          "SHIFT+ALT+DOWN"}
            mapping = {k: v for k, v in mapping.items()
                       if str(v or "").upper().replace(" ", "").replace("ARROW", "") not in pitch_keys}
        if mapping and ver < 7:
            # 7: all actions have a default shortcut; actions left without a shortcut (empty value saved) take
            # the model's one
            mapping = {k: v for k, v in mapping.items() if str(v or "").strip()}
        if mapping and ver < 8:
            # 8: Ctrl+Alt+↑↓ (old default of "staff above / below") is the octave, as in Dorico
            mapping = {k: v for k, v in mapping.items()
                       if not (k in ("staff_up", "staff_down") and
                               str(v or "").replace(" ", "") in ("Ctrl+Alt+Up", "Ctrl+Alt+Down"))}
        if mapping and ver < 9 and d.get("preset") == "Dorico":
            # 9: Dorico durations as in Dorico (6 quarter, 5 eighth…), intervals on Alt+digit
            def _same(a, b):
                return normalize_seq(str(a or "")) == normalize_seq(b)
            mapping = {k: v for k, v in mapping.items() if not (k in _DORICO_V8 and _same(v, _DORICO_V8[k]))}
        return Keymap(mapping, d.get("preset", DEFAULT_PRESET))
