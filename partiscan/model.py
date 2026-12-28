"""Data model of the recognised score.

The model is both *musical* (pitches, durations, measures) and *graphical*:
each element keeps its bounding box in the image of the original page,
which lets the editor show the original next to the result.
"""
from __future__ import annotations

import contextlib
import copy
import functools
import threading
import uuid
from dataclasses import dataclass, field, asdict
from fractions import Fraction
from typing import Optional

DIVISIONS = 48  # subdivisions per quarter note (divisible by 2, 3, 4, 16)

TYPES = ["whole", "half", "quarter", "eighth", "16th", "32nd", "64th"]
TYPE_QUARTERS = {
    "breve": Fraction(8), "whole": Fraction(4), "half": Fraction(2),
    "quarter": Fraction(1), "eighth": Fraction(1, 2), "16th": Fraction(1, 4),
    "32nd": Fraction(1, 8), "64th": Fraction(1, 16),
}
TYPE_BEAMS = {"eighth": 1, "16th": 2, "32nd": 3, "64th": 4}
TYPE_LABELS_FR = {
    "breve": "Brève", "whole": "Ronde", "half": "Blanche", "quarter": "Noire",
    "eighth": "Croche", "16th": "Double croche", "32nd": "Triple croche",
    "64th": "Quadruple croche",
}
STEPS = "CDEFGAB"
STEP_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
STEP_LABELS_FR = {"C": "Do", "D": "Ré", "E": "Mi", "F": "Fa", "G": "Sol", "A": "La", "B": "Si"}
ACCIDENTAL_ALTER = {"sharp": 1, "flat": -1, "natural": 0, "double-sharp": 2, "flat-flat": -2}
SHARP_ORDER = "FCGDAEB"
FLAT_ORDER = "BEADGCF"


def new_id(prefix: str = "e") -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


@dataclass
class BBox:
    page: int
    x: int
    y: int
    w: int
    h: int

    def center(self):
        return self.x + self.w / 2, self.y + self.h / 2

    def contains(self, x, y, margin=0):
        return (self.x - margin <= x <= self.x + self.w + margin
                and self.y - margin <= y <= self.y + self.h + margin)


@dataclass
class Pitch:
    step: str = "C"
    octave: int = 4
    alter: int = 0

    def diatonic(self) -> int:
        return self.octave * 7 + STEPS.index(self.step)

    @staticmethod
    def from_diatonic(d: int, alter: int = 0) -> "Pitch":
        return Pitch(STEPS[d % 7], d // 7, alter)

    def midi(self) -> int:
        return 12 * (self.octave + 1) + STEP_SEMITONES[self.step] + self.alter

    def label(self) -> str:
        acc = {1: "♯", -1: "♭", 2: "𝄪", -2: "𝄫"}.get(self.alter, "")
        return f"{STEP_LABELS_FR[self.step]}{acc}{self.octave}"


@dataclass
class Clef:
    sign: str = "G"
    line: int = 2
    octave_change: int = 0

    def bottom_line_diatonic(self) -> int:
        """Diatonic pitch of the bottom line of the staff (5 lines)."""
        # position of the clef's reference line, counted from the bottom line
        ref = {"G": Pitch("G", 4), "F": Pitch("F", 3), "C": Pitch("C", 4)}.get(self.sign)
        if ref is None:  # percussion / TAB: treated as a treble clef
            ref = Pitch("G", 4)
        line = self.line if self.sign in "GFC" else 2
        return ref.diatonic() - 2 * (line - 1) + 7 * self.octave_change

    def label(self) -> str:
        names = {("G", 2): "Sol", ("F", 4): "Fa 4e", ("F", 3): "Fa 3e",
                 ("C", 3): "Ut 3e", ("C", 4): "Ut 4e", ("C", 1): "Ut 1re"}
        base = names.get((self.sign, self.line), f"{self.sign}{self.line}")
        if self.octave_change == -1:
            base += " 8vb"
        elif self.octave_change == 1:
            base += " 8va"
        return base


@dataclass
class Note:
    """A notehead (a chord contains several Notes)."""
    id: str = field(default_factory=lambda: new_id("n"))
    pitch: Pitch = field(default_factory=Pitch)
    accidental: Optional[str] = None  # *displayed* accidental: sharp, flat, natural…
    tie_start: bool = False
    tie_stop: bool = False
    bbox: Optional[BBox] = None


@dataclass
class Lyric:
    """Lyric syllable under a note."""
    text: str = ""
    verse: int = 1
    syllabic: str = "single"  # single / begin / middle / end
    extend: bool = False      # extender line (melisma)


NOTEHEADS = {"": "Normale", "x": "Croix", "diamond": "Losange", "square": "Carrée", "triangle": "Triangle",
             "slash": "Barre oblique"}


_QUARTERS: dict = {}


def _quarters(grace, duration_type, dots, tuplet) -> Fraction:
    if grace:
        return Fraction(0)
    q = TYPE_QUARTERS.get(duration_type, Fraction(1))
    q = q * (2 - Fraction(1, 2 ** dots))
    if tuplet:
        actual, normal = tuplet
        q = q * Fraction(normal, actual)
    return q


@dataclass
class Event:
    """Chord (one or more heads on the same stem) or rest."""
    id: str = field(default_factory=lambda: new_id("r"))
    kind: str = "note"  # "note" or "rest"
    duration_type: str = "quarter"
    dots: int = 0
    notes: list[Note] = field(default_factory=list)
    voice: int = 1
    tuplet: Optional[tuple[int, int]] = None  # (actual, normal), e.g. (3, 2) for a triplet
    tuplet_start: bool = False  # start of a tuplet group (set in the editor)
    tuplet_base: str = ""  # note value counted by the ratio ("eighth"); empty: that of the 1st note of the group
    beam_group: Optional[str] = None
    stem: Optional[str] = None  # "up" / "down"
    measure_rest: bool = False
    multi_rest: int = 0  # multi-measure rest (number of measures, on the 1st)
    grace: bool = False
    cue: bool = False     # cue note (not played)
    grace_slash: bool = False  # slashed grace note (acciaccatura); otherwise appoggiatura
    notehead: str = ""         # notehead shape: x, diamond, square… (empty: normal)
    gliss_start: int = 0       # glissandos starting from this chord
    gliss_stop: int = 0        # glissandos arriving at it
    lyrics: list = field(default_factory=list)  # Lyric
    slur_start: int = 0  # number of phrasing slurs starting on this chord
    slur_stop: int = 0   # number of phrasing slurs ending on it
    staccato: bool = False
    accent: bool = False
    tenuto: bool = False
    marcato: bool = False  # accent fort (^)
    staccatissimo: bool = False
    fermata: bool = False
    breath: bool = False    # breath mark (comma) after the note
    caesura: bool = False   # caesura (//) after the note
    trill: bool = False   # trill sign (tr)
    short_trill: bool = False  # short trill, pralltriller (zigzag without a bar)
    tremolo: int = 0      # measured tremolo: number of strokes on the stem (1 to 4)
    # tremolo between two notes (strokes between the stems): "start" on the 1st note, "stop" on the 2nd; the
    # two notes together are worth the written value (2:1 tuplet)
    tremolo_pair: str = ""
    hidden: bool = False  # rest not printed (second voice that stops while the other voice goes on)
    bbox: Optional[BBox] = None
    confidence: float = 1.0
    clef: Optional["Clef"] = None   # clef change in the middle of the measure, just before this chord

    @property
    def is_rest(self) -> bool:
        return self.kind == "rest"

    def quarters(self) -> Fraction:
        # duration computed once per combination (value, dots, tuplet): called hundreds of thousands of times
        # at each check of a large full score
        tup = self.tuplet
        try:
            key = (bool(self.grace), self.duration_type, self.dots, tup)
            q = _QUARTERS.get(key)
        except TypeError:   # tuplet as a list
            tup = tuple(tup)
            key = (bool(self.grace), self.duration_type, self.dots, tup)
            q = _QUARTERS.get(key)
        if q is None:
            q = _QUARTERS[key] = _quarters(self.grace, self.duration_type, self.dots, tup)
        return q

    def element_ids(self) -> list[str]:
        return [n.id for n in self.notes] if self.notes else [self.id]

    def label(self) -> str:
        t = TYPE_LABELS_FR.get(self.duration_type, self.duration_type)
        if self.dots:
            t += " pointée" if self.dots == 1 else " doublement pointée"
        if self.tuplet:
            t += f" ({self.tuplet[0]}:{self.tuplet[1]})"
        if self.grace:
            t = ("Petite note barrée" if self.grace_slash else "Appoggiature") + f" ({t.lower()})"
        if self.is_rest:
            if self.multi_rest > 1:
                return f"Pause de {self.multi_rest} mesures"
            return f"Silence — {t}" if not self.measure_rest else "Pause (mesure entière)"
        return f"{', '.join(n.pitch.label() for n in self.notes)} — {t}"


DIRECTION_KINDS = {
    "dynamic": "Nuance", "wedge": "Soufflet", "dyntext": "Nuance (texte)", "tempo": "Tempo",
    "technique": "Technique de jeu", "text": "Texte",
    "segno": "Segno", "coda": "Coda", "octave": "Ligne d'octave",
    "rehearsal": "Repère", "movement": "Mouvement",
}


@dataclass
class Direction:
    """Marking attached to a place in the measure: dynamic ("mf"), hairpin (crescendo /
    diminuendo / end), dynamic word ("cresc."), tempo, playing technique, free text ("Solo")."""
    id: str = field(default_factory=lambda: new_id("d"))
    kind: str = "dynamic"
    value: str = ""            # "mf", "crescendo"/"diminuendo"/"stop", text…
    placement: str = "below"   # above / below
    event_id: Optional[str] = None  # event the marking is attached to (None: start)
    after: bool = False        # placed after the event (end of a hairpin at the end of the measure…)
    voice: int = 1
    tempo_type: str = ""       # tempos: "relative" / "gradual"
    bpm: int = 0
    bbox: Optional[BBox] = None
    prev_bar: str = ""         # change of movement: barline before it when the double barline was added

    def label(self) -> str:
        if self.kind == "wedge":
            return {"crescendo": "Soufflet crescendo", "diminuendo": "Soufflet diminuendo",
                    "stop": "Fin de soufflet"}.get(self.value, "Soufflet")
        return f"{DIRECTION_KINDS.get(self.kind, self.kind)} : {self.value}"


@dataclass
class Measure:
    id: str = field(default_factory=lambda: new_id("m"))
    number: str = "1"
    events: list[Event] = field(default_factory=list)
    clef: Optional[Clef] = None      # clef change at the start of the measure
    key: Optional[int] = None        # key signature (fifths) if changed
    read_key: Optional[int] = None   # key signature read at the start of a system (key signature check)
    time: Optional[tuple[int, int]] = None  # time signature if changed
    barline_right: str = "regular"   # regular, light-light, light-heavy, none
    repeat_start: bool = False
    repeat_end: bool = False
    new_system: bool = False
    new_page: bool = False
    multi_rest: int = 0  # 1st measure of an N-measure rest ("H-bar" display)
    ending: str = ""      # volta (1st, 2nd ending measure…) starting here: "1", "2", "1, 2"
    ending_end: str = ""  # volta ending here: "stop" (closed bracket) or "discontinue" (open)
    repeat_bars: int = 0  # measure repeat (⁒ sign): repeats the previous measure (1) or the two previous ones (2)
    tone: str = ""        # change of key of the instrument (horn in E → in F) from this measure: "F:0" (see tones.py)
    directions: list[Direction] = field(default_factory=list)
    bbox: Optional[BBox] = None
    staff_index: int = 0  # index of the staff on the page (for the overlay)

    def voices(self) -> list[int]:
        return sorted({e.voice for e in self.events}) or [1]

    def voice_events(self, voice: int) -> list[Event]:
        return [e for e in self.events if e.voice == voice]


@dataclass
class Part:
    id: str = field(default_factory=lambda: new_id("P"))
    name: str = "Instrument"
    abbreviation: str = ""
    measures: list[Measure] = field(default_factory=list)
    instrument: str = ""        # name in the instrument dictionary
    number: str = ""            # part number(s): "1", "1.2"…
    instrument_key: str = "C"   # transposing instrument: "Bb", "F"… (see dictionaries.TRANSPOSING_KEYS)
    octave: int = 0
    transpose_chromatic: int = 0  # written → concert pitch (semitones)
    transpose_diatonic: int = 0
    labels: list = field(default_factory=list)  # labels read on the pages
    staff_lines: int = 5        # 1: one-line percussion staff
    group: str = ""             # "several parts in sequence" project: group of pages read for this part
    display_label: str = ""     # label chosen by the user (opera character, role…): shown and exported in
    #                             place of the instrument name, which still gives the instrument
    tones: list = field(default_factory=list)  # keys of the instrument used in the piece (horns, trumpets):
    #                             [{"key": "E", "octave": -1, "no_key": True}…], the first one is the starting key
    #                             (see tones.py); empty: a single key, with a key signature
    no_key: bool = False        # instrument always written without a key signature (natural horns, brass):
    #                             every accidental before the notes, whatever the key of the piece
    # playback (Instrument window, mixer): only the settings that differ from the defaults, see
    # playback.SOUND_DEFAULTS: program (-1: from the instrument), volume, pan, mute, solo, pizz_program,
    # mute_program
    sound: dict = field(default_factory=dict)

    def full_name(self) -> str:
        return f"{self.name} {self.number}".strip() if self.number else self.name

    def shown_name(self) -> str:
        """Name shown in front of the staff and exported (part-name): the custom label, otherwise the
        instrument name and number."""
        return (self.display_label or "").strip() or self.full_name()


@dataclass
class StaffInfo:
    """Staff detected on a page (for display and re-reading)."""
    lines: list[float]  # y coordinates of the 5 lines
    x0: int
    x1: int
    system: int = 0
    part_index: int = 0
    label: str = ""     # instrument name read in front of the staff


@dataclass
class PageImage:
    index: int
    source: str            # fichier d'origine
    source_page: int = 0   # page number in the original PDF
    image_file: str = ""   # greyscale PNG (in the project folder)
    dpi: int = 300
    width: int = 0
    height: int = 0
    read: bool = False
    staff_space: float = 0.0
    staves: list[StaffInfo] = field(default_factory=list)
    message: str = ""
    quality: str = ""   # "digital", "good", "average", "poor"
    quality_metrics: dict = field(default_factory=dict)
    restored: bool = False  # image restored by the network before reading
    crop: list = field(default_factory=list)  # part of the sheet (fractions x0, y0, x1, y1): sheet with several pages
    uncertain_systems: list = field(default_factory=list)  # full score: systems whose staff assignment is uncertain
    # Recognition overview: cells checked by hand [[system on the page, part full name]]; [-1, "*"]: whole page
    checked_cells: list = field(default_factory=list)
    manual_staves: list = field(default_factory=list)  # staves added by hand [x0, y0, x1, y1] (not detected)
    removed_staves: list = field(default_factory=list)  # staves detected by mistake, deleted by hand [x0, y0, x1, y1]
    # systems set by hand [[y0, y1], …]: the staves whose middle falls in a band form one system, the staves
    # outside every band are not read (empty: systems detected automatically)
    manual_systems: list = field(default_factory=list)
    # full score, assignment set before reading: [[system, [part of each staff]]] (full part name; "+name":
    # extra staff of this part)
    forced_systems: list = field(default_factory=list)
    # instruments grouped on one staff, for the next reading (see shared_staves.page_groups)
    grouped_systems: list = field(default_factory=list)
    adjust: dict = field(default_factory=dict)  # Source mode: image settings {"contrast": 1.0, "brightness": 0}
    orig_file: str = ""   # original image kept when the image is retouched (reversible settings)
    restore_mode: str = ""  # network restoration for this page: "" (general setting), "always", "never"
    source_dirty: bool = False  # page already read then retouched in Source mode (to re-read)
    prep: dict = field(default_factory=dict)  # Source mode: image processing (see source_prep)
    read_sig: dict = field(default_factory=dict)  # fingerprint of the measures at the end of reading (corrections made)
    read_copy: str = ""  # measures of the page as read (zlib + pickle, base64): reset the corrections
    # "several parts in sequence" project: the page starts a part (name of the part)
    part_start: bool = False
    part_name: str = ""
    part_instrument: str = ""   # instrument chosen for the part (dictionary), otherwise from the name
    part_staves: int = 0        # staves of the part per system (0: general setting)
    # "full score + parts" project: "part" for a separate part page (read to correct the full score, not shown
    # in Corrections mode); empty: full-score page
    role: str = ""
    # last reading: duration (seconds), duration per step (OCR, symbols…), engine
    read_seconds: float = 0.0
    read_phases: dict = field(default_factory=dict)
    read_engine: str = ""
    # state of the page (page_state)
    prep_quality: str = ""   # quality of the scan judged by the automatic preparation, before the reading
    image_ok: bool = False   # poor scan: image accepted by the user
    confirm: list = field(default_factory=list)  # reasons to confirm the page, other than its uncertain systems
    read_struct: dict = field(default_factory=dict)  # staves and systems set by hand that the reading used
    # comparison with the detection made at the last change of the systems: {"kind", "n", "struct"}
    reread: dict = field(default_factory=dict)
    regrouped: bool = False  # page read, then given to another part (source_dirty is set too)
    keep: bool = False       # page without music put back by the user (or screenshot): never removed
    music: str = ""          # staves looked for by the automatic preparation: "yes", "none" (for sure), "" (unknown)
    turns: int = 0           # quarter turns given to the image since the import (the text of the PDF no longer fits)
    side_ok: bool = False    # right way up: judged by the automatic preparation, or turned by hand
    aside_next: list = field(default_factory=list)   # page set aside: images of the pages that followed it


@dataclass
class StaffGroup:
    """Staff group of a full score (woodwinds, brass, strings…): from part `first` to part
    `last` (identifiers), sign at the start of the system (bracket, brace…) and barlines
    crossing the staves of the group."""
    first: str
    last: str
    symbol: str = "bracket"   # bracket, brace, square, line, none
    barline: bool = True
    name: str = ""


@dataclass
class SharedStaff:
    """Several instruments written on one staff for a while (see shared_staves): the notes are those of part
    `host`; `guests` (part identifiers) have no staff there and play the same ones."""
    host: str
    guests: list = field(default_factory=list)
    measures: list = field(default_factory=list)   # identifiers of the measures of the host
    split: bool = False    # the upper voice for the first instrument, the lower one for the other
    whole: bool = True     # the group lasts for the whole system; otherwise exactly the measures above
    # group that begins or ends inside a measure: identifier of its first and last event (kept in the
    # project, not entered nor used yet)
    start_event: str = ""
    end_event: str = ""


GROUP_SYMBOLS = ("bracket", "brace", "square", "line", "none")


_ATTR_MEMO = threading.local()


@contextlib.contextmanager
def attributes_memo(onsets: bool = True):
    """During a batch of readings that changes neither clefs, key signatures nor time signatures
    (checks of the error list): Score.attributes_at answers from a table computed once per
    part, instead of re-reading the part from the first measure at each call (quadratic cost:
    interface freeze on large full scores). onsets: False when the notes themselves may change meanwhile."""
    outer = getattr(_ATTR_MEMO, "tab", None)
    if outer is None:
        _ATTR_MEMO.tab = {}
        _ATTR_MEMO.ons = {} if onsets else None   # chord onsets of each measure (score_checks._onsets)
    try:
        yield
    finally:
        if outer is None:
            _ATTR_MEMO.tab = None
            _ATTR_MEMO.ons = None


def attributes_once(fn):
    """Rule applied to the whole score that asks for the clefs, key signatures or time signatures in force without
    changing any of them, nor the changes of key of the instruments: they are looked for once per part."""
    @functools.wraps(fn)
    def rule(*args, **kw):
        from .tones import changes_memo
        with attributes_memo(onsets=False), changes_memo():
            return fn(*args, **kw)
    return rule


def forget_attributes(part) -> None:
    """Clef, key signature or time signature of this part changed inside attributes_memo."""
    memo = getattr(_ATTR_MEMO, "tab", None)
    if memo is not None:
        memo.pop(id(part), None)


# free time signature "X": the measures have no expected length, up to the next time signature. Kept as a time
# signature like the others (zero beats), so that it is set, undone, saved and shared by the parts as they are
FREE_TIME = (0, 4)


def is_free(time) -> bool:
    return bool(time) and time[0] == 0


def time_text(time) -> str:
    """Time signature as displayed: "3/4", "X"."""
    return "X" if is_free(time) else f"{time[0]}/{time[1]}"


def _attributes_table(part) -> list:
    """Effective (clef, key signature, time signature) of each measure, in a single pass; same
    result as Score.attributes_at measure by measure."""
    out = []
    clef, key, time = Clef(), 0, (4, 4)
    for m in part.measures:
        if m.clef is not None:
            clef = m.clef
        if m.key is not None:
            key = m.key
        if m.time is not None:
            time = m.time
        out.append((clef, key, time))
        for e in m.events:   # clef change in the middle of the measure: applies to the following ones
            if getattr(e, "clef", None) is not None:
                clef = e.clef
    return out


@dataclass
class Score:
    title: str = ""
    subtitle: str = ""
    composer: str = ""
    lyricist: str = ""
    copyright: str = ""
    parts: list[Part] = field(default_factory=list)
    pages: list[PageImage] = field(default_factory=list)
    kind: str = ""   # "part" (separate part) or "score" (full score); empty: unknown
    style: str = ""    # "modern" or "old" engraving
    quality: str = ""  # "digital", "good", "average", "poor"
    corrections: list = field(default_factory=list)  # safe corrections, for training
    staves_per_system: int = 0  # separate part: staves of the instrument per system (0: detection)
    pickup: Optional[bool] = None  # 1st measure as a pickup: None = according to its duration, True / False = forced
    staff_groups: list[StaffGroup] = field(default_factory=list)  # staff groups (full score)
    # instruments that share the staff of another one on some systems (see shared_staves)
    shared_staves: list[SharedStaff] = field(default_factory=list)
    # instruments validated in the full-score window (before reading): reused if the window comes back
    # (re-read from the start…); {"page", "n", "specs": [dict]}
    layout_choices: dict = field(default_factory=dict)
    # project type (Information screen): "part", "parts" (parts in sequence), "score", "score_parts" (full
    # score + parts); empty: not chosen (detection)
    project_type: str = ""
    # note recognition engine chosen for this project (empty: default engine)
    engine: str = ""
    read_log: list = field(default_factory=list)  # readings: [{date, pages, seconds, engine}]
    # parts in sequence: full score rebuilt from the parts (continuous display); always on since
    # 0.54 (the option was removed from the interface: the type itself means "rebuild")
    rebuild_conductor: bool = True
    # full score + parts: read separate parts (they correct the full score)
    aux_parts: list = field(default_factory=list)
    parts_checked: list = field(default_factory=list)  # full-score measures already compared with the parts (id)
    parts_checked_sig: list = field(default_factory=list)  # parts read during this comparison
    # sections (movements) of the export: [{"title", "start", "end"}] (measure indices, end included)
    sections: list = field(default_factory=list)
    # interface state restored on opening: mode, page, exported parts…
    ui_state: dict = field(default_factory=dict)
    # measures declared correct by the user: {measure id: [fingerprint, [kinds of errors]]} (page_state)
    measures_ok: dict = field(default_factory=dict)
    # different accidentals between parts accepted by the user: AccidentalConflict.key (score_checks)
    accidentals_ok: list = field(default_factory=list)
    # pages without music (cover, preface…) removed at the opening of the document: not numbered, not read, kept
    # in the project to be put back at any time
    set_aside: list[PageImage] = field(default_factory=list)

    # ------------------------------------------------------------------ state
    def attributes_at(self, part: Part, mi: int):
        """Effective clef, key signature and time signature at the measure of index mi."""
        memo = getattr(_ATTR_MEMO, "tab", None)
        if memo is not None and 0 <= mi < len(part.measures):
            ent = memo.get(id(part))
            if ent is None or ent[0] is not part or len(ent[1]) != len(part.measures):
                ent = memo[id(part)] = (part, _attributes_table(part))   # (the part stays alive: safe id)
            return ent[1][mi]
        # from the measure backwards: the nearest clef, key signature and time signature are in force
        clef = key = time = None
        ms = part.measures[: mi + 1]
        for k in range(len(ms) - 1, -1, -1):
            m = ms[k]
            if clef is None:
                if k < mi:   # clef change in the middle of a previous measure
                    for e in reversed(m.events):
                        if getattr(e, "clef", None) is not None:
                            clef = e.clef
                            break
                if clef is None:
                    clef = m.clef
            if key is None:
                key = m.key
            if time is None:
                time = m.time
            if clef is not None and key is not None and time is not None:
                break
        return (Clef() if clef is None else clef, 0 if key is None else key, (4, 4) if time is None else time)

    def expected_quarters(self, part: Part, mi: int) -> Fraction:
        _, _, (beats, beat_type) = self.attributes_at(part, mi)
        if not beats:
            return self.free_length(part, mi)
        return Fraction(beats * 4, beat_type)

    def free_length(self, part: Part, mi: int) -> Fraction:
        """Free time signature: length of the measure, that of its longest part (a whole-measure rest lasts as
        long as the others). Only rests: the last time signature before the free one."""
        kept = self.__dict__.get("_free_q")
        if kept is not None and mi in kept:
            return kept[mi]
        best = Fraction(0)
        for p in self.parts:
            if mi < len(p.measures):
                per: dict = {}
                for e in p.measures[mi].events:
                    if not e.measure_rest:
                        per[e.voice] = per.get(e.voice, Fraction(0)) + e.quarters()
                best = max([best, *per.values()])
        if best:
            return best
        t = next((m.time for m in reversed(part.measures[:mi + 1]) if m.time and not is_free(m.time)), (4, 4))
        return Fraction(t[0] * 4, t[1])

    def free_lengths(self) -> dict:
        """{measure index: length} of the measures with a free time signature."""
        out: dict = {}
        for p in self.parts:
            free = False
            for mi, m in enumerate(p.measures):
                free = is_free(m.time) if m.time else free
                if free and mi not in out:
                    out[mi] = self.free_length(p, mi)
        return out

    def freeze_free(self, full=None) -> None:
        """Copy of the score that loses parts (export, display of some parts): the free measures keep the length
        they have in the full score."""
        kept = (full if full is not None else self).free_lengths()
        if kept:
            self._free_q = kept

    def find(self, element_id: str):
        """Returns (part_index, measure_index, event, note) for an identifier."""
        for pi, p in enumerate(self.parts):
            for mi, m in enumerate(p.measures):
                if m.id == element_id:
                    return pi, mi, None, None
                for dr in m.directions:
                    if dr.id == element_id:
                        return pi, mi, None, None
                for e in m.events:
                    if e.id == element_id:
                        return pi, mi, e, (e.notes[0] if e.notes else None)
                    for n in e.notes:
                        if n.id == element_id:
                            return pi, mi, e, n
        return None

    def all_events(self):
        for pi, p in enumerate(self.parts):
            for mi, m in enumerate(p.measures):
                for e in m.events:
                    yield pi, mi, m, e


    def group_spans(self) -> list[tuple[int, int, "StaffGroup"]]:
        """Valid groups as part indices (first, last), without overlap."""
        idx = {p.id: k for k, p in enumerate(self.parts)}
        out = []
        for g in self.staff_groups:
            a, b = idx.get(g.first), idx.get(g.last)
            if a is None or b is None:
                continue
            a, b = min(a, b), max(a, b)
            if b == a and g.symbol not in ("brace", "bracket", "square"):
                continue
            # nested groups allowed (secondary bracket inside a bracket); no overlap
            if any((x < a <= y < b) or (a < x <= b < y) or (x == a and y == b and h.symbol == g.symbol)
                   for x, y, h in out):
                continue
            out.append((a, b, g))
        return sorted(out, key=lambda t: (t[0], -t[1]))

    # ------------------------------------------------------------ serialisation
    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Score":
        def bbox(b):
            return BBox(**b) if b else None

        def note(n):
            return Note(id=n["id"], pitch=Pitch(**n["pitch"]), accidental=n.get("accidental"),
                        tie_start=n.get("tie_start", False), tie_stop=n.get("tie_stop", False),
                        bbox=bbox(n.get("bbox")))

        def event(e):
            kw = {k: v for k, v in e.items() if k not in ("notes", "bbox", "tuplet", "lyrics", "clef")
                  and k in Event.__dataclass_fields__}
            ev = Event(**kw)
            ev.lyrics = [Lyric(**{k: v for k, v in ly.items() if k in Lyric.__dataclass_fields__})
                         for ly in e.get("lyrics", [])]
            ev.notes = [note(n) for n in e.get("notes", [])]
            ev.bbox = bbox(e.get("bbox"))
            ev.tuplet = tuple(e["tuplet"]) if e.get("tuplet") else None
            ev.clef = Clef(**e["clef"]) if e.get("clef") else None
            return ev

        def measure(m):
            kw = {k: v for k, v in m.items() if k not in ("events", "clef", "bbox", "time", "directions")}
            ms = Measure(**kw)
            for dd in m.get("directions", []):
                dk = {k: v for k, v in dd.items() if k != "bbox"}
                dr = Direction(**dk)
                dr.bbox = bbox(dd.get("bbox"))
                ms.directions.append(dr)
            ms.events = [event(e) for e in m.get("events", [])]
            ms.clef = Clef(**m["clef"]) if m.get("clef") else None
            ms.time = tuple(m["time"]) if m.get("time") else None
            ms.bbox = bbox(m.get("bbox"))
            return ms

        s = Score(**{k: d.get(k, "") for k in ("title", "subtitle", "composer", "lyricist", "copyright", "kind",
                                              "style", "quality")})
        s.staves_per_system = int(d.get("staves_per_system", 0) or 0)
        s.pickup = d.get("pickup")
        s.corrections = list(d.get("corrections", []))
        s.layout_choices = dict(d.get("layout_choices", {}) or {})
        s.project_type = str(d.get("project_type", "") or "")
        s.engine = str(d.get("engine", "") or "")
        s.read_log = list(d.get("read_log", []) or [])
        s.rebuild_conductor = True   # always rebuilt (option removed; old projects too)
        s.sections = [dict(x) for x in (d.get("sections", []) or []) if isinstance(x, dict)]
        s.ui_state = dict(d.get("ui_state", {}) or {})
        s.measures_ok = {str(k): [str(v[0]), [str(x) for x in v[1]]]
                         for k, v in (d.get("measures_ok", {}) or {}).items()}
        s.accidentals_ok = [str(k) for k in d.get("accidentals_ok", []) or []]
        s.staff_groups = [StaffGroup(**{k: v for k, v in g.items() if k in StaffGroup.__dataclass_fields__})
                          for g in d.get("staff_groups", []) or []]
        s.shared_staves = [SharedStaff(**{k: v for k, v in g.items() if k in SharedStaff.__dataclass_fields__})
                           for g in d.get("shared_staves", []) or []]
        for p in d.get("parts", []):
            kw = {k: v for k, v in p.items() if k != "measures" and k in Part.__dataclass_fields__}
            part = Part(**kw)
            part.measures = [measure(m) for m in p.get("measures", [])]
            s.parts.append(part)
        for p in d.get("aux_parts", []) or []:
            kw = {k: v for k, v in p.items() if k != "measures" and k in Part.__dataclass_fields__}
            part = Part(**kw)
            part.measures = [measure(m) for m in p.get("measures", [])]
            s.aux_parts.append(part)
        s.parts_checked = list(d.get("parts_checked", []) or [])
        s.parts_checked_sig = list(d.get("parts_checked_sig", []) or [])
        def page_image(pg):
            kw = {k: v for k, v in pg.items() if k != "staves" and k in PageImage.__dataclass_fields__}
            page = PageImage(**kw)
            page.staves = [StaffInfo(**{k: v for k, v in st.items() if k in StaffInfo.__dataclass_fields__})
                           for st in pg.get("staves", [])]
            if page.read and not page.read_struct:
                # project saved by a version without page states: its structure is taken as the one read
                from .page_state import structure
                page.read_struct = structure(page)
            return page
        s.pages = [page_image(pg) for pg in d.get("pages", [])]
        s.set_aside = [page_image(pg) for pg in d.get("set_aside", []) or []]
        return s


def fill_measure_repeats(score: "Score") -> int:
    """Measure repeats (⁒): the content of the repeated measures is copied (correct duration,
    playback, note export). Returns the number of measures filled."""
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            k = m.repeat_bars
            if not k or mi - k < 0:
                continue
            src = part.measures[mi - k]
            if any(not e.is_rest for e in m.events):
                continue  # notes already written
            m.events = [_fresh_copy(e) for e in src.events]
            n += 1
    return n


def _fresh_copy(e: "Event") -> "Event":
    x = copy.deepcopy(e)
    x.id = new_id("r" if x.is_rest else "e")
    x.bbox = None
    x.slur_start = x.slur_stop = 0
    x.gliss_start = x.gliss_stop = 0
    x.lyrics = []
    if x.beam_group:
        x.beam_group = x.beam_group + "c"
    for nn in x.notes:
        nn.id = new_id("n")
        nn.bbox = None
        nn.tie_start = nn.tie_stop = False
    return x


def key_alter(fifths: int, step: str) -> int:
    """Accidental given to a note by the key signature."""
    if fifths > 0 and step in SHARP_ORDER[:fifths]:
        return 1
    if fifths < 0 and step in FLAT_ORDER[:-fifths]:
        return -1
    return 0


def respell_measure(score: Score, part: Part, mi: int) -> None:
    """Recomputes the actual accidentals of a measure from the key signature and the displayed
    accidentals (scope of an accidental = the measure)."""
    m = part.measures[mi]
    if not any(e.notes for e in m.events):
        return   # rests only: most of the measures of a full score
    _, key, _ = score.attributes_at(part, mi)
    onsets = []
    for voice in m.voices():
        t = Fraction(0)
        for e in m.voice_events(voice):
            onsets.append((t, voice, e))
            t += e.quarters()
    active: dict[tuple[str, int], int] = {}
    prev_tied = _tie_sources(part, mi)
    for _, _, e in sorted(onsets, key=lambda o: (o[0], o[1])):
        for n in e.notes:
            k = (n.pitch.step, n.pitch.octave)
            if n.accidental in ACCIDENTAL_ALTER:
                active[k] = ACCIDENTAL_ALTER[n.accidental]
                n.pitch.alter = active[k]
            elif n.tie_stop and k in prev_tied.get(e.voice, {}):
                # note held by a tie: it keeps the accidental of the tied note
                n.pitch.alter = prev_tied[e.voice][k]
            else:
                n.pitch.alter = active.get(k, key_alter(key, n.pitch.step))
        tied = {}
        for n in e.notes:
            if n.tie_start:
                tied[(n.pitch.step, n.pitch.octave)] = n.pitch.alter
        prev_tied[e.voice] = tied


def respell_measures(score: Score, part: Part, measures) -> None:
    """respell_measure on several measures: their key signatures are looked for once (measure by measure, each one went
    back to the start of the piece: several seconds on a long full score)."""
    with attributes_memo():
        for mi in measures:
            respell_measure(score, part, mi)


def infer_accidentals(score: Score, part: Part, mi: int) -> int:
    """Inverse of respell_measure: missing displayed accidentals deduced from the actual pitches
    (MusicXML file without <accidental>, reading from other software), so that
    respell_measure finds them again. Accidentals already displayed are kept. Returns the
    number of accidentals added."""
    names = {1: "sharp", -1: "flat", 0: "natural", 2: "double-sharp", -2: "flat-flat"}
    _, key, _ = score.attributes_at(part, mi)
    m = part.measures[mi]
    onsets = []
    for voice in m.voices():
        t = Fraction(0)
        for e in m.voice_events(voice):
            onsets.append((t, voice, e))
            t += e.quarters()
    active: dict = {}
    prev_tied = _tie_sources(part, mi)
    n_added = 0
    for _, _, e in sorted(onsets, key=lambda o: (o[0], o[1])):
        for n in e.notes:
            k = (n.pitch.step, n.pitch.octave)
            if n.accidental in ACCIDENTAL_ALTER:
                active[k] = ACCIDENTAL_ALTER[n.accidental]
                continue
            if n.tie_stop and k in prev_tied.get(e.voice, {}):
                continue
            cur = active.get(k, key_alter(key, n.pitch.step))
            if n.pitch.alter != cur and n.pitch.alter in names:
                n.accidental = names[n.pitch.alter]
                active[k] = n.pitch.alter
                n_added += 1
        tied = {}
        for n in e.notes:
            if n.tie_start:
                tied[(n.pitch.step, n.pitch.octave)] = n.pitch.alter
        prev_tied[e.voice] = tied
    return n_added


def _tie_sources(part: Part, mi: int) -> dict:
    """Notes tied at the end of the previous measure (per voice): {(step, octave): alter}."""
    out: dict = {}
    if mi == 0:
        return out
    prev = part.measures[mi - 1]
    for v in prev.voices():
        evs = [e for e in prev.voice_events(v) if not e.is_rest]
        if evs:
            out[v] = {(n.pitch.step, n.pitch.octave): n.pitch.alter for n in evs[-1].notes if n.tie_start}
    return out


def renumber(score: Score) -> None:
    """Renumbers the measures (1, 2, 3…) in all parts. An incomplete first measure (anacrusis)
    gets number 0. The decision is common to all parts (vote): the numbers must be identical."""
    from .timing import measure_quarters
    votes = []
    for part in score.parts:
        if part.measures:
            first = part.measures[0]
            if first.events and not any(e.measure_rest for e in first.events):
                votes.append(0 < measure_quarters(first) < score.expected_quarters(part, 0))
    start = 0 if votes and sum(votes) > len(votes) / 2 else 1
    if getattr(score, "pickup", None) is not None:
        start = 0 if score.pickup else 1
    for part in score.parts:
        for i, m in enumerate(part.measures):
            m.number = str(start + i)
