"""Performance of the recognised score: what audio playback and MIDI export play.

The score is "performed" once into a flat list of timed notes and controller changes:

* repeats and voltas unfolded (playing order of the measures);
* concert pitch (transposing instruments, changes of key of natural horns; notes under an octave line
  are already read at their sounding pitch);
* tempo map: tempo markings (metronome marks, Italian / French / German / English words),
  gradual changes (rit., accel.), relative changes (più mosso, a tempo, Tempo I), fermatas and
  caesuras;
* dynamics: ppp … fff (channel expression), hairpins and "cresc." / "dim." (ramps), sforzandi and
  fp (accented attack);
* articulations: staccato, staccatissimo, tenuto, accent, marcato, slurs (legato), breath marks;
* ornaments: trills, short trills, measured tremolos, two-note tremolos, grace notes;
* playing techniques: pizz. / arco, mute (con sord. / senza sord.).

Times are kept twice: in quarter notes of the unfolded timeline (MIDI export) and in seconds
(audio playback). The module has no Qt dependency: it is tested directly."""
from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from . import dictionaries as dic
from .model import STEPS, Pitch, Score, key_alter

DEFAULT_TEMPO = 100.0

# ---------------------------------------------------------------------- instruments → General MIDI
# exact dictionary names (Part.instrument), then keywords of the shown names (several languages)
GM_EXACT = {
    "Baritone Horn": 58, "Bass Trombone": 57, "Cornet": 56, "Euphonium": 58, "Flugelhorn": 56,
    "Horn": 60, "Trombone": 57, "Trumpet": 56, "Tuba": 58,
    "Accordion": 21, "Celesta": 8, "Harpsichord": 6, "Organ": 19, "Piano": 0,
    "Crotales": 9, "Glockenspiel": 9, "Mallets": 12, "Marimba": 12, "Timpani": 47, "Tubular Bells": 14,
    "Vibraphone": 11, "Xylophone": 13,
    "Bass Guitar": 33, "Basso Continuo": 42, "Cello": 42, "Double Bass": 43, "Guitar": 24, "Harp": 46,
    "Mandola": 25, "Mandolin": 25, "Viola": 41, "Violin": 40,
    "Baritone Voice": 52, "Bass Voice": 52, "Choir": 52, "Contralto": 52, "Mezzo-soprano": 52,
    "Soprano": 52, "Tenor": 52, "Voice": 52,
    "Alto Clarinet": 71, "Alto Flute": 73, "Alto Saxophone": 65, "Baritone Saxophone": 67,
    "Bass Clarinet": 71, "Bass Saxophone": 67, "Bassoon": 70, "Clarinet": 71, "Contrabass Clarinet": 71,
    "Contrabassoon": 70, "English Horn": 69, "Flute": 73, "Oboe": 68, "Piccolo Clarinet": 71,
    "Piccolo": 72, "Soprano Saxophone": 64, "Tenor Saxophone": 66,
}
# unpitched percussion of the dictionary: General MIDI drum key (channel 10)
DRUM_EXACT = {
    "Bass Drum": 36, "Castanets": 85, "Cymbals": 49, "Snare Drum": 38, "Tam-tam": 52, "Tambourine": 54,
    "Tom-tom": 45, "Triangle": 81, "Wood Block": 76,
}
# (keyword, program); the order matters: the most specific first
GM_KEYWORDS = [
    ("contrebasson", 70), ("contrabassoon", 70), ("contrafagott", 70), ("controfagotto", 70),
    ("contrebasse", 43), ("double bass", 43), ("contrabbass", 43), ("kontrabass", 43), ("contrabass", 43),
    ("violoncell", 42), ("cello", 42), ("piccolo", 72), ("ottavino", 72), ("petite flûte", 72), ("pikkolo", 72),
    ("flûte en sol", 73), ("flûte", 73), ("flute", 73), ("flauto", 73), ("flöte", 73),
    ("cor anglais", 69), ("english horn", 69), ("corno inglese", 69), ("englischhorn", 69),
    ("hautbois", 68), ("oboe", 68), ("oboi", 68),
    ("clarinette basse", 71), ("clarinet", 71), ("clarinette", 71), ("clarinetto", 71), ("klarinette", 71),
    ("cor de basset", 71), ("basset", 71),
    ("basson", 70), ("bassoon", 70), ("fagott", 70),
    ("saxophone soprano", 64), ("sax soprano", 64), ("soprano sax", 64),
    ("saxophone alto", 65), ("sax alto", 65), ("alto sax", 65),
    ("saxophone ténor", 66), ("sax ténor", 66), ("sax tenor", 66), ("tenor sax", 66),
    ("baryton", 67), ("baritone sax", 67), ("saxophone", 65), ("sax", 65),
    ("cornet", 56), ("bugle", 56), ("flugel", 56), ("trompette", 56), ("trumpet", 56), ("tromba", 56),
    ("trombe", 56), ("trompete", 56),
    ("trombone", 57), ("posaune", 57), ("euphonium", 58), ("tuba", 58), ("ophicléide", 58), ("saxhorn", 58),
    ("cor", 60), ("horn", 60), ("corno", 60), ("corni", 60),
    ("timbale", 47), ("timpani", 47), ("pauke", 47), ("timp", 47),
    ("xylophon", 13), ("vibraphon", 11), ("glockenspiel", 9), ("jeu de timbres", 9), ("marimba", 12),
    ("cloche", 14), ("campane", 14), ("glocken", 14), ("bells", 14), ("célesta", 8), ("celesta", 8),
    ("harpe", 46), ("harp", 46), ("arpa", 46), ("harfe", 46),
    ("piano", 0), ("klavier", 0), ("clavecin", 6), ("harpsichord", 6), ("cembalo", 6),
    ("orgue", 19), ("organ", 19), ("organo", 19), ("orgel", 19), ("accordéon", 21), ("accordion", 21),
    ("guitare", 24), ("guitar", 24), ("chitarra", 24), ("gitarre", 24), ("mandolin", 25),
    ("alto", 41), ("viola", 41), ("bratsche", 41),
    ("violon", 40), ("violin", 40), ("violino", 40), ("violine", 40), ("geige", 40),
    ("chœur", 52), ("choeur", 52), ("choir", 52), ("coro", 52), ("chor", 52), ("voix", 52), ("voice", 52),
    ("soprano", 52), ("mezzo", 52), ("contralto", 52), ("ténor", 52), ("tenor", 52), ("basse", 52),
    ("bass", 43), ("basso", 43),
]
DRUM_KEYWORDS = [
    ("grosse caisse", 36), ("bass drum", 36), ("gran cassa", 36), ("große trommel", 36), ("grosse trommel", 36),
    ("caisse claire", 38), ("snare", 38), ("tamburo", 38), ("kleine trommel", 38), ("tambour", 38),
    ("cymbale", 49), ("cymbal", 49), ("piatti", 49), ("becken", 49),
    ("tam-tam", 52), ("tamtam", 52), ("gong", 52), ("tambourin", 54), ("tambourine", 54), ("tamburello", 54),
    ("triangle", 81), ("triangolo", 81), ("castagnette", 85), ("castanet", 85), ("nacchere", 85),
    ("wood block", 76), ("woodblock", 76), ("bloc", 76), ("fouet", 39), ("whip", 39), ("frusta", 39),
    ("tom", 45), ("batterie", 38), ("drum", 38), ("percussion", 38),
]
STRING_PROGRAMS = {40, 41, 42, 43}
PIZZ_PROGRAM = 45
MUTED_TRUMPET = 59


def _gm_entry(part):
    name = getattr(part, "instrument", "") or ""
    if name in GM_EXACT or name in DRUM_EXACT:
        return name
    try:
        m = dic.match_instrument(part.name)[0]
    except Exception:  # noqa: BLE001
        m = None
    return (m or {}).get("name", "")


def unpitched(part) -> bool:
    """Unpitched percussion (percussion clef, one-line staff, or such a dictionary instrument)."""
    ent = _gm_entry(part)
    if ent in GM_EXACT:
        return False        # pitched instrument of the dictionary (a one-line staff is a misreading)
    if ent in DRUM_EXACT or getattr(part, "staff_lines", 5) == 1:
        return True
    for m in part.measures:
        if m.clef is not None:
            if m.clef.sign == "percussion":
                return True
            break
    return False


def auto_program(part) -> int:
    """General MIDI program chosen for the instrument of the part."""
    ent = _gm_entry(part)
    if ent in GM_EXACT:
        return GM_EXACT[ent]
    return program_for(f"{getattr(part, 'instrument', '')} {part.name}")


def program_for(name: str) -> int:
    low = (name or "").lower()
    for k, p in GM_KEYWORDS:
        if k in low:
            return p
    return 0


def drum_key_for(part) -> int:
    """General MIDI drum key of an unpitched instrument (0: from the staff position)."""
    ent = _gm_entry(part)
    if ent in DRUM_EXACT:
        return DRUM_EXACT[ent]
    low = f"{getattr(part, 'instrument', '')} {part.name}".lower()
    for k, key in DRUM_KEYWORDS:
        if k in low:
            return key
    return 0


def _drum_from_position(written_midi: int, notehead: str) -> int:
    """Drum set written on a staff: notehead x → cymbals / hi-hat, otherwise by height."""
    if notehead == "x":
        return 42 if written_midi < 79 else 49
    if written_midi <= 65:     # bottom space: bass drum
        return 36
    if written_midi <= 74:     # middle: snare
        return 38
    return 48                  # high: tom


# ------------------------------------------------------------------------- sound settings of a part
SOUND_DEFAULTS = {"program": -1, "volume": 100, "pan": 0, "mute": False, "solo": False,
                  "pizz_program": -1, "mute_program": -1}


def sound_of(part) -> dict:
    """Sound settings of a part (Part.sound), completed with the defaults: program (-1:
    automatic, from the instrument), volume 0-127, pan -64…63, mute, solo, pizz. and mute
    programs (-1: automatic)."""
    s = dict(SOUND_DEFAULTS)
    s.update({k: v for k, v in (getattr(part, "sound", None) or {}).items() if k in SOUND_DEFAULTS})
    return s


def program_of(part) -> int:
    p = int(sound_of(part).get("program", -1))
    return p if 0 <= p <= 127 else auto_program(part)


def pizz_program_of(part) -> int | None:
    s = sound_of(part)
    p = int(s.get("pizz_program", -1))
    if 0 <= p <= 127:
        return p
    return PIZZ_PROGRAM if program_of(part) in STRING_PROGRAMS else None


def mute_program_of(part) -> int | None:
    s = sound_of(part)
    p = int(s.get("mute_program", -1))
    if 0 <= p <= 127:
        return p
    return MUTED_TRUMPET if program_of(part) == 56 else None


def audible_parts(score: Score) -> list[bool]:
    """Mute / solo of the mixer: parts heard."""
    snd = [sound_of(p) for p in score.parts]
    solo = any(s["solo"] for s in snd)
    return [(s["solo"] if solo else not s["mute"]) for s in snd]


# ------------------------------------------------------------------------------ dynamics, tempos
# expression (CC11) of each dynamic: TinySoundFont attenuates as 40·log10(value / 127) dB, so these
# values give fff 0 dB … p −16 dB … ppp −24 dB (the velocity adds a little brightness / attack)
DYNAMIC_LEVELS = {"pppppp": 18, "ppppp": 22, "pppp": 26, "ppp": 32, "pp": 40, "p": 50, "mp": 62, "mf": 76,
                  "f": 92, "ff": 108, "fff": 120, "ffff": 127, "fffff": 127, "ffffff": 127}
# spread of the dynamics heard (mixer "Écart des nuances", 1.0: pp ≈ −10 dB, ff ≈ −1.5 dB of expression,
# plus a moderate velocity difference); the levels above are the nominal scale, compressed by expression_of
DYNAMIC_RANGE = 1.0


def set_dynamic_range(r: float) -> None:
    global DYNAMIC_RANGE
    DYNAMIC_RANGE = max(0.0, min(2.0, float(r)))


def expression_of(level: float) -> int:
    """CC11 value of a dynamic level: half the nominal attenuation, times the chosen spread."""
    import math
    db = 40 * math.log10(max(1.0, min(127.0, level)) / 127) * 0.5 * DYNAMIC_RANGE
    return int(max(1, min(127, round(127 * 10 ** (db / 40)))))


def velocity_of(level: float, accent: float = 0.0) -> float:
    """Velocity of a note: a narrow spread around mf (attack and brightness, not loudness)."""
    return 72 + (level - DYNAMIC_LEVELS["mf"]) * 0.22 * DYNAMIC_RANGE + accent * 0.5


ACCENT_DYNAMICS = {"sf": 30, "sfz": 30, "sffz": 38, "fz": 30, "ffz": 34, "rf": 22, "rfz": 24, "sfzp": 30,
                   "sfp": 30, "fp": 26, "sfpp": 30, "pf": 10}
# fp, sfp… : accented attack, then piano
AFTER_ACCENT = {"fp": "p", "sfp": "p", "sfpp": "pp", "sfzp": "p"}
_DYN_TOKEN = re.compile(r"(?<![a-z])(s?f+z?p*|r?fz|rf|f+p+|m[pf]|p+f?)(?![a-z])")
_CRESC = re.compile(r"cresc|crescendo|accresc|anim|augment|anschwell", re.I)
_DIM = re.compile(r"dim|decresc|morendo|smorz|perdendo|calando|diminu|en mourant|s'éteignant|estinguendo|"
                  r"mancando|abnehm", re.I)

_SLOWER = re.compile(r"rit|rall|allarg|calando|morendo|smorz|slarg|retenu|retenant|ralent|élarg|elarg|cédez|cédant|"
                     r"zurück|langsamer|breiter|slow|broad", re.I)
_FASTER = re.compile(r"accel|string|stretto|incalz|press|serr|anim|accél|schneller|drängend|speed|faster", re.I)
_A_TEMPO = re.compile(r"a\s*tempo|in\s*tempo|im\s*tempo|au\s*mouvement|mouvement|l'istesso|wieder|"
                      r"tempo\s*(i\b|1\b|primo)|1er\s*mouvement|1º", re.I)
_TEMPO_PRIMO = re.compile(r"tempo\s*(i\b|1\b|primo)|1er\s*mouvement|1º", re.I)
_REL_FASTER = re.compile(r"più\s*(mosso|vivo|allegro|presto|animato|moto)|plus\s*vite|un\s*peu\s*plus\s*vite|"
                         r"etwas\s*schneller|poco\s*più\s*mosso|avec\s*(beaucoup\s*d')?animation|"
                         r"rasch", re.I)
_REL_SLOWER = re.compile(r"meno\s*mosso|più\s*(lento|calmo|largo|tranquillo)|plus\s*lent|moins\s*vite|"
                         r"etwas\s*langsamer|meno\s*allegro|ritenuto|riten\.", re.I)
_MM = re.compile(r"=\s*(?:c\.?\s*|ca\.?\s*)?(\d{2,3})")


def dynamic_tokens(text: str) -> list[str]:
    low = (text or "").lower().replace(".", " ")
    return [t for t in _DYN_TOKEN.findall(low) if t in DYNAMIC_LEVELS or t in ACCENT_DYNAMICS]


def tempo_words_bpm(text: str) -> float:
    """Tempo of a word (Allegro, Lent, Schnell…) from the dictionary; 0 if unknown."""
    low = (text or "").lower()
    m = _MM.search(low)
    if m:
        return float(m.group(1))
    best, blen = 0.0, 0
    for t in dic.TEMPOS:
        term = t["term"].lower()
        if t.get("bpm") and term in low and len(term) > blen:
            # "Allegretto" must not take the tempo of "Allegro": the longest term found wins
            if re.search(r"(?<![a-zà-ÿ])" + re.escape(term) + r"(?![a-zà-ÿ])", low):
                best, blen = float(t["bpm"]), len(term)
    return best


# --------------------------------------------------------------------------------- data structures
@dataclass
class PNote:
    t: float            # start (seconds)
    d: float            # duration (seconds)
    part: int
    key: int            # MIDI key (concert pitch, or drum key)
    vel: int
    ids: tuple          # identifiers to highlight (note heads)
    eid: str            # event (chord) identifier
    q: float = 0.0      # start (quarter notes of the unfolded timeline)
    dq: float = 0.0     # duration (quarter notes)
    drum: bool = False


@dataclass
class PCtrl:
    t: float
    part: int
    kind: str           # "program" (value: program), "cc" (num, value)
    num: int = 0
    value: int = 0
    q: float = 0.0


@dataclass
class Performance:
    notes: list[PNote] = field(default_factory=list)
    ctrls: list[PCtrl] = field(default_factory=list)
    duration: float = 0.0
    order: list[int] = field(default_factory=list)          # measure indices in playing order
    measure_q: list[float] = field(default_factory=list)    # start of each played measure (quarters)
    measure_t: list[float] = field(default_factory=list)    # … (seconds)
    event_t: dict = field(default_factory=dict)             # event / note id → first start (seconds)
    tempo_segments: list = field(default_factory=list)      # [(q0, seconds per quarter)] (MIDI export)
    programs: list = field(default_factory=list)            # starting program of each part
    drums: list = field(default_factory=list)               # unpitched parts
    speed: float = 1.0

    def bpm_at(self, t: float) -> float:
        """Tempo of the score (quarter = …, without the playback speed) at time t (seconds)."""
        segs = self.tempo_segments
        if not segs:
            return 0.0
        k = 0
        for i, mt in enumerate(self.measure_t):
            if mt <= t + 1e-6:
                k = i
            else:
                break
        q = self.measure_q[k] if k < len(self.measure_q) else 0.0
        if k < len(self.measure_t) and t > self.measure_t[k]:
            # inside the measure: quarters elapsed at the rate of its start (enough for the display)
            j = max(0, bisect.bisect_right([a for a, _ in segs], q) - 1)
            q += (t - self.measure_t[k]) / max(1e-6, segs[j][1])
        j = max(0, bisect.bisect_right([a for a, _ in segs], q + 1e-9) - 1)
        spq = segs[j][1] * max(self.speed, 0.05)   # segments include the speed
        return 60.0 / spq if spq > 0 else 0.0

    def time_of_measure(self, mi: int) -> float:
        for k, m in enumerate(self.order):
            if m == mi:
                return self.measure_t[k]
        return 0.0

    def time_of(self, element_id: str | None, mi: int | None = None) -> float:
        """Start time of an element (note, chord, rest), otherwise of its measure."""
        if element_id and element_id in self.event_t:
            return self.event_t[element_id]
        return self.time_of_measure(mi) if mi is not None else 0.0

    def only(self, parts) -> "Performance":
        """The same performance restricted to some parts (indices): playback of the selected staves."""
        keep = set(parts)
        return replace(self, notes=[n for n in self.notes if n.part in keep],
                       ctrls=[c for c in self.ctrls if c.part in keep])

    def sounding(self, t: float) -> list[PNote]:
        """Notes sounding at time t (seconds)."""
        k = bisect.bisect_right(self._starts(), t)
        out = []
        for n in self.notes[max(0, k - 400):k]:
            if n.t <= t < n.t + max(n.d, 0.08):
                out.append(n)
        return out

    def _starts(self):
        st = getattr(self, "_st", None)
        if st is None or len(st) != len(self.notes):
            st = self._st = [n.t for n in self.notes]
        return st


# ------------------------------------------------------------------------------------- unfolding
def play_order(score: Score) -> list[int]:
    """Measure indices in playing order: repeat barlines and voltas (1st / 2nd endings)."""
    if not score.parts:
        return []
    n = max(len(p.measures) for p in score.parts)

    def flag(mi, name):
        return any(mi < len(p.measures) and getattr(p.measures[mi], name) for p in score.parts)

    def ending(mi):
        for p in score.parts:
            if mi < len(p.measures) and p.measures[mi].ending:
                return p.measures[mi].ending
        return ""

    # volta spans: start measure → (numbers, end measure)
    voltas = {}
    mi = 0
    while mi < n:
        e = ending(mi)
        if e:
            nums = {int(x) for x in re.findall(r"\d+", e)} or {1}
            end = mi
            k = mi
            while k < n:
                if any(k < len(p.measures) and p.measures[k].ending_end for p in score.parts) or flag(k, "repeat_end"):
                    end = k
                    break
                if k > mi and ending(k):
                    end = k - 1
                    break
                k += 1
            else:
                end = n - 1
            voltas[mi] = (nums, end)
            mi = end + 1
        else:
            mi += 1

    order = []
    start = 0           # start of the current repeated section
    passes = {}         # repeat end measure → passes done
    mi = 0
    guard = 0
    cur_pass = 1
    while mi < n and guard < n * 8:
        guard += 1
        if flag(mi, "repeat_start") and passes.get(("s", mi)) is None:
            start = mi
            passes[("s", mi)] = True
            cur_pass = 1
        if mi in voltas:
            nums, end = voltas[mi]
            if cur_pass not in nums:
                # volta of another pass: skipped
                mi = end + 1
                continue
        order.append(mi)
        if flag(mi, "repeat_end"):
            done = passes.get(mi, 0)
            # number of passes: the largest volta number reaching this repeat, otherwise 2
            total = 2
            for vs, (nums, end) in voltas.items():
                if vs <= mi and end >= start:
                    total = max(total, max(nums) + (1 if end == mi and max(nums) == cur_pass else 0))
            if done + 1 < total:
                passes[mi] = done + 1
                cur_pass = done + 2
                mi = start
                passes[("s", start)] = True
                continue
            passes[mi] = done + 1
            cur_pass = 1
            start = mi + 1
        mi += 1
    return order


# ----------------------------------------------------------------------------------------- tempo
class TempoMap:
    """Seconds per quarter note along the unfolded timeline (quarters), piecewise constant."""

    def __init__(self):
        self.q = [0.0]
        self.rate = [60.0 / DEFAULT_TEMPO]
        self.sec = [0.0]

    @staticmethod
    def build(points, holds, gaps, total_q, speed=1.0):
        """points: [(q, seconds per quarter)] (changes; ramps already sampled); holds: [(q0, q1,
        factor)] (fermatas); gaps: [(q, seconds)] (caesuras)."""
        tm = TempoMap()
        cuts = {0.0, float(total_q)}
        for q, _ in points:
            cuts.add(q)
        for a, b, _ in holds:
            cuts.add(a)
            cuts.add(b)
        cuts = sorted(c for c in cuts if 0 <= c <= total_q)
        # (by position only: at the same place the later point wins — a tempo marking at the very start
        # faster than the default tempo sorted before it and was ignored)
        pts = sorted(points, key=lambda p: p[0])
        qs, rates = [], []
        for c in cuts:
            k = bisect.bisect_right([p[0] for p in pts], c + 1e-9) - 1
            r = pts[k][1] if k >= 0 else 60.0 / DEFAULT_TEMPO
            f = 1.0
            for a, b, fac in holds:
                if a - 1e-9 <= c < b - 1e-9:
                    f = max(f, fac)
            qs.append(c)
            rates.append(r * f / max(speed, 0.05))
        tm.q, tm.rate = qs, rates
        tm.gaps = sorted(gaps)
        tm.sec = [0.0]
        for i in range(1, len(qs)):
            tm.sec.append(tm.sec[-1] + (qs[i] - qs[i - 1]) * rates[i - 1])
        return tm

    def seconds(self, q: float) -> float:
        k = max(0, bisect.bisect_right(self.q, q) - 1)
        s = self.sec[k] + (q - self.q[k]) * self.rate[k]
        for gq, gs in getattr(self, "gaps", []):
            if gq < q - 1e-9:
                s += gs
            else:
                break
        return s

    def rate_at(self, q: float) -> float:
        return self.rate[max(0, bisect.bisect_right(self.q, q) - 1)]


# ---------------------------------------------------------------------------------- performance
def _onsets(m):
    """{event id: (onset, duration, event)} of a measure (each voice from the start)."""
    out = {}
    for v in m.voices():
        t = Fraction(0)
        for e in m.voice_events(v):
            out[e.id] = (t, e.quarters(), e)
            t += e.quarters()
    return out


def _dir_pos(dr, ons, length):
    """Position (quarters in the measure) of a marking."""
    if dr.event_id and dr.event_id in ons:
        t, d, _ = ons[dr.event_id]
        return float(t + d) if dr.after else float(t)
    return float(length) if dr.after else 0.0


def perform(score: Score, tempo: float = DEFAULT_TEMPO, speed: float = 1.0, repeats: bool = True,
            fixed: float = 0.0) -> Performance:
    """Performance of the whole score. tempo: tempo when the score gives none (quarter =
    tempo); speed: playback speed factor (1: as written); fixed: fixed tempo (quarter = fixed), the
    tempo markings of the score ignored (0: as written)."""
    from . import tones as T
    from .model import attributes_memo
    from .shared_staves import expanded
    score = expanded(score, fresh_ids=False)   # instruments grouped on one staff: all are heard
    with attributes_memo(), T.changes_memo():
        return _perform(score, tempo, speed, repeats, fixed)


def _perform(score, tempo, speed, repeats, fixed=0.0) -> Performance:
    perf = Performance()
    perf.speed = float(speed)
    if not score.parts:
        return perf
    n_meas = max(len(p.measures) for p in score.parts)
    order = play_order(score) if repeats else list(range(n_meas))
    perf.order = order

    # length of each measure (quarters): the longest part
    lengths = []
    for mi in range(n_meas):
        length = Fraction(0)
        for part in score.parts:
            if mi >= len(part.measures):
                continue
            m = part.measures[mi]
            expected = score.expected_quarters(part, mi)
            for v in m.voices():
                tv = sum(((expected if e.measure_rest else e.quarters()) for e in m.voice_events(v)), Fraction(0))
                length = max(length, tv)
            if not m.events:
                length = max(length, expected)
        if length == 0:
            length = score.expected_quarters(score.parts[0], mi)
        lengths.append(length)
    mq = []
    q = Fraction(0)
    for mi in order:
        mq.append(q)
        q += lengths[mi]
    total_q = float(q)
    perf.measure_q = [float(x) for x in mq]

    ons_cache = {}

    def ons(pi, mi):
        key = (pi, mi)
        r = ons_cache.get(key)
        if r is None:
            r = ons_cache[key] = _onsets(score.parts[pi].measures[mi])
        return r

    # ---- tempo map
    base = 60.0 / max(20.0, float(fixed or tempo))
    points = [(0.0, base)]
    holds, gaps = [], []
    first_rate = None
    seen_dirs = set()
    tempo_marks = []     # (q, direction)
    for k, mi in enumerate(order):
        for pi, part in enumerate(score.parts):
            if mi >= len(part.measures):
                continue
            m = part.measures[mi]
            for dr in m.directions:
                if dr.kind == "tempo":
                    pos = float(mq[k]) + _dir_pos(dr, ons(pi, mi), lengths[mi])
                    sig = (round(pos, 4), dr.value.strip().lower(), dr.bpm)
                    if sig in seen_dirs:
                        continue   # same marking on every staff
                    seen_dirs.add(sig)
                    tempo_marks.append((pos, dr))
            for eid, (t, d, e) in ons(pi, mi).items():
                pos = float(mq[k] + t)
                if e.fermata:
                    holds.append((pos, pos + float(d if d else Fraction(1)), 1.9))
                if e.caesura:
                    gaps.append((pos + float(d), 0.45))
    tempo_marks.sort(key=lambda x: x[0])
    if fixed:
        tempo_marks = []   # fixed tempo: markings, rit. and accel. ignored (fermatas kept)
    cur = base
    ramp_from = None
    before = base   # tempo in effect before the last change ("a tempo" goes back to it)
    for i, (pos, dr) in enumerate(tempo_marks):
        txt = dr.value or ""
        nxt = tempo_marks[i + 1][0] if i + 1 < len(tempo_marks) else total_q
        gradual = dr.tempo_type == "gradual" or (not dr.bpm and (_SLOWER.search(txt) or _FASTER.search(txt))
                                                 and not tempo_words_bpm(txt) and not _A_TEMPO.search(txt))
        bpm = float(dr.bpm) if dr.bpm and dr.tempo_type != "gradual" else tempo_words_bpm(txt)
        if gradual and not bpm:
            factor = 0.72 if _SLOWER.search(txt) else (1 / 0.8 if _FASTER.search(txt) else 1.0)
            if "poco" in txt.lower() or "un peu" in txt.lower() or "etwas" in txt.lower():
                factor = 1 + (factor - 1) * 0.5
            if "molto" in txt.lower() or "beaucoup" in txt.lower():
                factor = 1 + (factor - 1) * 1.5
            # ramp over the following music, until the next marking (at most 4 quarter… measures)
            span = min(nxt - pos, 4 * 4.0)
            span = max(span, 1.0)
            target = cur / factor
            before = cur
            steps = max(2, int(span * 4))
            for s in range(1, steps + 1):
                points.append((pos + span * s / steps, cur + (target - cur) * s / steps))
            cur = target
            ramp_from = pos
            continue
        prev_cur = cur
        if _TEMPO_PRIMO.search(txt) and first_rate is not None:
            cur = first_rate
        elif _A_TEMPO.search(txt) and not bpm:
            cur = before
        elif bpm:
            cur = 60.0 / bpm
            if first_rate is None:
                first_rate = cur
        elif _REL_FASTER.search(txt):
            cur = cur / 1.15
        elif _REL_SLOWER.search(txt):
            cur = cur * 1.15
        else:
            continue
        if not (_A_TEMPO.search(txt) and not bpm):
            before = prev_cur
        points.append((pos, cur))
        ramp_from = None
    del ramp_from
    tm = TempoMap.build(points, holds, gaps, total_q, speed)
    perf.tempo_segments = list(zip(tm.q, tm.rate))
    perf.measure_t = [tm.seconds(float(x)) for x in mq]

    # ---- notes, per part
    for pi, part in enumerate(score.parts):
        _perform_part(perf, score, pi, part, order, mq, lengths, ons, tm)
    perf.notes.sort(key=lambda n: (n.t, n.part, n.key))
    perf.ctrls.sort(key=lambda c: (c.t, c.part, c.kind != "program"))
    perf.duration = max([n.t + n.d for n in perf.notes] + [tm.seconds(total_q)])
    return perf


def _perform_part(perf, score, pi, part, order, mq, lengths, ons, tm):
    from . import tones as T
    drums = unpitched(part)
    prog = program_of(part)
    pizz_prog = pizz_program_of(part)
    mute_prog = mute_program_of(part)
    drum_key = drum_key_for(part) if drums else 0
    perf.programs.append(prog)
    perf.drums.append(drums)
    snd = sound_of(part)
    perf.ctrls.append(PCtrl(0.0, pi, "program", value=prog))
    perf.ctrls.append(PCtrl(0.0, pi, "cc", 7, int(snd["volume"])))
    perf.ctrls.append(PCtrl(0.0, pi, "cc", 10, max(0, min(127, 64 + int(snd["pan"])))))

    # markings of the part, in playing order
    marks = []                      # (q, direction)
    for k, mi in enumerate(order):
        if mi >= len(part.measures):
            continue
        m = part.measures[mi]
        o = ons(pi, mi)
        for dr in m.directions:
            marks.append((float(mq[k]) + _dir_pos(dr, o, lengths[mi]), dr))
    marks.sort(key=lambda x: x[0])

    # dynamic curve: breakpoints (q, level), linear between two consecutive points (a step: two points
    # at the same time)
    curve = [(0.0, DYNAMIC_LEVELS["mf"])]
    accents = {}                    # q (rounded) → extra velocity of the attack
    techniques = []                 # (q, "pizz"/"arco"/"mute"/"open")

    def reached(q):
        """Level the curve reaches at q (inside a ramp not finished yet: the level of the ramp)."""
        if len(curve) >= 2 and curve[-1][0] > q + 1e-9:
            (q0, l0), (q1, l1) = curve[-2], curve[-1]
            if q1 > q0:
                return l0 + (l1 - l0) * (max(q, q0) - q0) / (q1 - q0)
        return curve[-1][1]

    def add(q, lv):
        if len(curve) >= 2 and curve[-1][0] > q + 1e-9:
            # a later marking interrupts a ramp: the ramp stops at the level reached
            curve[-1] = (max(q, curve[-2][0]), reached(q))
        curve.append((q, lv))

    def level_at(q):
        k = bisect.bisect_right(cq, q + 1e-9) - 1
        if k < 0:
            return curve[0][1]
        if k + 1 < len(curve):
            q0, l0 = curve[k]
            q1, l1 = curve[k + 1]
            if q1 > q0 and l1 != l0:
                return l0 + (l1 - l0) * (q - q0) / (q1 - q0)
        return curve[k][1]

    def next_level(q0, limit):
        for pos, dr in marks:
            if q0 - 1e-6 <= pos <= limit and dr.kind in ("dynamic", "dyntext"):
                for tok in dynamic_tokens(dr.value):
                    if tok in DYNAMIC_LEVELS:
                        return pos, DYNAMIC_LEVELS[tok]
        return None

    cur = DYNAMIC_LEVELS["mf"]
    wedge = None                    # open hairpin (q0, sign)
    for pos, dr in marks:
        val = (dr.value or "").lower()
        cur = reached(pos)
        words_ramp = dr.kind == "dyntext" and (_CRESC.search(val) or _DIM.search(val))
        if dr.kind == "dynamic" or (dr.kind == "dyntext" and not words_ramp):
            for tok in dynamic_tokens(val):
                if tok in ACCENT_DYNAMICS:
                    accents[round(pos, 3)] = max(accents.get(round(pos, 3), 0), ACCENT_DYNAMICS[tok])
                    tok = AFTER_ACCENT.get(tok, "")
                if tok in DYNAMIC_LEVELS:
                    lv = DYNAMIC_LEVELS[tok]
                    if wedge is not None:      # hairpin without an end: it leads to this dynamic
                        add(wedge[0], cur)
                        add(pos, lv)
                        wedge = None
                    add(pos, cur)
                    add(pos, lv)
                    cur = lv
        elif dr.kind == "wedge":
            if val == "stop":
                if wedge is None:
                    continue
                nxt = next_level(pos, pos + 2.0)
                sign = wedge[1]
                if nxt and (nxt[1] - cur) * sign > 0:
                    end, target = nxt
                else:
                    end, target = pos, max(10, min(127, cur + 18 * sign))
                add(wedge[0], cur)
                add(max(end, wedge[0]), target)
                cur = target
                wedge = None
            else:
                wedge = (pos, -1 if ("dim" in val or "decresc" in val) else 1)
        elif words_ramp:
            sign = -1 if _DIM.search(val) and not re.search(r"(?<!de)cresc", val) else 1
            nxt = next_level(pos + 1e-3, pos + 16.0)
            if nxt and (nxt[1] - cur) * sign > 0:
                end, target = nxt
            else:
                end, target = pos + 8.0, max(10, min(127, cur + 26 * sign))
            add(pos, cur)
            add(end, target)
            cur = target
        elif dr.kind == "technique":
            if "pizz" in val:
                techniques.append((pos, "pizz"))
            elif "arco" in val or val.startswith("ord") or "naturel" in val:
                techniques.append((pos, "arco"))
            elif re.search(r"senza\s*sord|sans\s*sourdine|ôtez|otez|ohne\s*dämpfer|open|ouvert|offen|no mute|"
                           r"via\s*sord", val):
                techniques.append((pos, "open"))
            elif re.search(r"sord|sourdine|dämpfer|mute|bouché|gestopft|stopped", val):
                techniques.append((pos, "mute"))
    if wedge is not None:
        add(wedge[0], cur)
        add(wedge[0] + 4.0, max(10, min(127, cur + 18 * wedge[1])))
    cq = [c[0] for c in curve]

    # expression controller (CC11): steps, and ramps sampled every 32nd note
    last = None
    for i, (q, lv) in enumerate(curve):
        if i + 1 < len(curve) and curve[i + 1][0] > q and curve[i + 1][1] != lv:
            q1, l1 = curve[i + 1]
            steps = max(2, int((q1 - q) * 8))
            for s in range(steps):
                qq = q + (q1 - q) * s / steps
                v = expression_of(lv + (l1 - lv) * s / steps)
                if v != last:
                    perf.ctrls.append(PCtrl(tm.seconds(qq), pi, "cc", 11, v, q=qq))
                    last = v
        elif expression_of(lv) != last:
            last = expression_of(lv)
            perf.ctrls.append(PCtrl(tm.seconds(q), pi, "cc", 11, last, q=q))

    # program changes (pizz. / arco, mute)
    state = {"pizz": False, "mute": False}
    mute_soft = []      # (q, on): muted without a special program (strings, horns): softer
    for q, what in sorted(techniques):
        before = (state["pizz"], state["mute"])
        if what == "pizz":
            state["pizz"] = True
        elif what == "arco":
            state["pizz"] = False
        elif what == "mute":
            state["mute"] = True
        elif what == "open":
            state["mute"] = False
        if (state["pizz"], state["mute"]) == before or drums:
            continue
        p = prog
        if state["pizz"] and pizz_prog is not None:
            p = pizz_prog
        elif state["mute"] and mute_prog is not None:
            p = mute_prog
        perf.ctrls.append(PCtrl(tm.seconds(q) - 0.002, pi, "program", value=p, q=q))
        mute_soft.append((q, state["mute"] and mute_prog is None))

    def muted_soft(q):
        on = False
        for mq_, v in mute_soft:
            if mq_ <= q + 1e-9:
                on = v
        return on

    def pizz_at(q):
        on = False
        for tq, what in sorted(techniques):
            if tq > q + 1e-9:
                break
            if what == "pizz":
                on = True
            elif what == "arco":
                on = False
        return on

    # notes
    raw = []      # [q, dq, key, vel, gate, ids, eid, tie_start, tie_stop, is_grace]
    slur_depth = {}
    for k, mi in enumerate(order):
        if mi >= len(part.measures):
            continue
        m = part.measures[mi]
        tr_c = T.transposition_at(part, mi)[0] if not drums else 0
        expected = score.expected_quarters(part, mi)
        _, keysig, _ = score.attributes_at(part, mi)
        for v in m.voices():
            evs = m.voice_events(v)
            tv = Fraction(0)
            pending_graces = []
            for idx, e in enumerate(evs):
                d = expected if e.measure_rest else e.quarters()
                q0 = float(mq[k] + tv)
                if e.grace:
                    if not e.is_rest:
                        pending_graces.append(e)
                    continue
                if not e.is_rest and not e.cue:
                    perf.event_t.setdefault(e.id, tm.seconds(q0))
                    for n in e.notes:
                        perf.event_t.setdefault(n.id, tm.seconds(q0))
                elif e.is_rest:
                    perf.event_t.setdefault(e.id, tm.seconds(q0))
                depth = slur_depth.get(v, 0) + e.slur_start
                in_slur = depth > 0 and not (e.slur_stop and depth - e.slur_stop <= 0)
                slur_depth[v] = max(0, depth - e.slur_stop)
                if e.is_rest or e.cue or not e.notes:
                    pending_graces = []
                    tv += d
                    continue
                lvl = level_at(q0)
                acc = accents.get(round(q0, 3), 0)
                vel = velocity_of(lvl, acc)
                gate = 0.92
                if in_slur:
                    gate = 1.0
                if e.tenuto:
                    gate, vel = 1.0, vel + 4
                if e.staccato:
                    gate, vel = 0.45, vel - 2
                if e.staccatissimo:
                    gate = 0.28
                if e.accent:
                    vel += 10
                if e.marcato:
                    vel, gate = vel + 14, min(gate, 0.75)
                if e.breath:
                    gate = min(gate, 0.8)
                if muted_soft(q0):
                    vel -= 12
                if pizz_at(q0):
                    gate = min(gate, 0.6)
                vel = int(max(8, min(127, vel)))

                def key_of(n, _tr=tr_c):
                    if drums:
                        return drum_key or _drum_from_position(n.pitch.midi(), e.notehead)
                    return n.pitch.midi() + _tr

                dq = float(d)
                # grace notes before the chord: on the beat, they take time from it
                if pending_graces:
                    steal = 0.0
                    rate = tm.rate_at(q0)
                    short = min(dq / 4, 0.075 / max(rate, 1e-3))
                    for g in pending_graces:
                        if g.grace_slash or len(pending_graces) > 1:
                            gd = short
                        else:
                            from .model import TYPE_QUARTERS
                            gd = min(float(TYPE_QUARTERS.get(g.duration_type, Fraction(1, 2))), dq / 2)
                        for n in g.notes:
                            raw.append([q0 + steal, gd, key_of(n), max(8, vel - 6), 1.0, (n.id,), g.id,
                                        False, False])
                        perf.event_t.setdefault(g.id, tm.seconds(q0 + steal))
                        steal += gd
                    q0 += steal
                    dq -= steal
                    pending_graces = []
                ids_all = tuple(n.id for n in e.notes)
                # ornaments
                if (e.trill or e.short_trill) and not drums and dq > 0:
                    main = e.notes[-1]
                    up = Pitch(STEPS[(STEPS.index(main.pitch.step) + 1) % 7],
                               main.pitch.octave + (1 if main.pitch.step == "B" else 0))
                    up.alter = key_alter(keysig, up.step)
                    k_main, k_up = key_of(main), up.midi() + tr_c
                    sub = 0.125 if tm.rate_at(q0) > 0.45 else 1 / 6
                    count = max(2, int(dq / sub)) if e.trill else 3
                    for j in range(count):
                        if e.short_trill and j == 2:
                            raw.append([q0 + j * sub, dq - j * sub, k_main, vel, gate, ids_all, e.id,
                                        False, False])
                            break
                        raw.append([q0 + j * sub, sub, k_up if j % 2 else k_main, vel, 1.0, ids_all, e.id,
                                    False, False])
                    tv += d
                    continue
                if e.tremolo and dq > 0:
                    sub = {1: 0.5, 2: 0.25, 3: 0.125}.get(e.tremolo, 0.0625)
                    if sub < dq:
                        count = max(1, int(round(dq / sub)))
                        for j in range(count):
                            for n in e.notes:
                                raw.append([q0 + j * sub, sub, key_of(n), vel, 0.9, (n.id,), e.id, False, False])
                        tv += d
                        continue
                if e.tremolo_pair == "start" and idx + 1 < len(evs) and evs[idx + 1].tremolo_pair == "stop" \
                        and evs[idx + 1].notes:
                    other = evs[idx + 1]
                    span = dq + float(other.quarters())
                    sub = {1: 0.5, 2: 0.25, 3: 0.125}.get(e.tremolo or 3, 0.125)
                    count = max(2, int(round(span / sub)))
                    for j in range(count):
                        src = e if j % 2 == 0 else other
                        for n in src.notes:
                            raw.append([q0 + j * sub, sub, key_of(n), vel, 0.95, (n.id,), src.id, False, False])
                    perf.event_t.setdefault(other.id, tm.seconds(q0 + dq))
                    for n in other.notes:
                        perf.event_t.setdefault(n.id, tm.seconds(q0 + dq))
                    tv += d
                    continue
                if e.tremolo_pair == "stop" and idx > 0 and evs[idx - 1].tremolo_pair == "start":
                    tv += d
                    continue
                for n in e.notes:
                    raw.append([q0, dq, key_of(n), vel, gate, (n.id,), e.id, n.tie_start, n.tie_stop])
                tv += d
    # ties merged (same key, contiguous)
    raw.sort(key=lambda x: (x[2], x[0]))
    merged = []
    open_ties = {}
    for nt in raw:
        if nt[8] and nt[2] in open_ties:
            prev = open_ties[nt[2]]
            if abs(prev[0] + prev[1] - nt[0]) < 1e-6:
                prev[1] += nt[1]
                prev[4] = nt[4]
                prev[5] = prev[5] + nt[5]
                if not nt[7]:
                    del open_ties[nt[2]]
                continue
        merged.append(nt)
        if nt[7]:
            open_ties[nt[2]] = nt
        else:
            open_ties.pop(nt[2], None)
    for q0, dq, key, vel, gate, ids, eid, _ts, _tp in merged:
        if not 0 <= key <= 127:
            continue
        t0 = tm.seconds(q0)
        t1 = tm.seconds(q0 + dq)
        dur = max(0.03, (t1 - t0) * gate)
        if gate >= 1.0:
            dur += 0.015   # legato: slight overlap
        perf.notes.append(PNote(t0, dur, pi, int(key), int(vel), ids, eid, q0, dq * gate, drums))


# ------------------------------------------------------------------------- compatibility (old API)
def performance_events(score: Score, tempo_qpm: float = DEFAULT_TEMPO):
    """[(time in quarters, part, MIDI pitch, duration in quarters, velocity, note id)] and the start of
    each measure (quarters), without repeats (old playback interface)."""
    perf = perform(score, tempo_qpm, repeats=False)
    evs = [(n.q, n.part, n.key, n.dq, n.vel, n.ids[0] if n.ids else n.eid) for n in perf.notes]
    return evs, list(perf.measure_q)


# General MIDI program names (shown when the SoundFont does not name its presets)
GM_NAMES = [
    "Acoustic Grand Piano", "Bright Acoustic Piano", "Electric Grand Piano", "Honky-tonk Piano", "Electric Piano 1",
    "Electric Piano 2", "Harpsichord", "Clavinet", "Celesta", "Glockenspiel", "Music Box", "Vibraphone", "Marimba",
    "Xylophone", "Tubular Bells", "Dulcimer", "Drawbar Organ", "Percussive Organ", "Rock Organ", "Church Organ",
    "Reed Organ", "Accordion", "Harmonica", "Tango Accordion", "Acoustic Guitar (nylon)", "Acoustic Guitar (steel)",
    "Electric Guitar (jazz)", "Electric Guitar (clean)", "Electric Guitar (muted)", "Overdriven Guitar",
    "Distortion Guitar", "Guitar Harmonics", "Acoustic Bass", "Electric Bass (finger)", "Electric Bass (pick)",
    "Fretless Bass", "Slap Bass 1", "Slap Bass 2", "Synth Bass 1", "Synth Bass 2", "Violin", "Viola", "Cello",
    "Contrabass", "Tremolo Strings", "Pizzicato Strings", "Orchestral Harp", "Timpani", "String Ensemble 1",
    "String Ensemble 2", "Synth Strings 1", "Synth Strings 2", "Choir Aahs", "Voice Oohs", "Synth Voice",
    "Orchestra Hit", "Trumpet", "Trombone", "Tuba", "Muted Trumpet", "French Horn", "Brass Section",
    "Synth Brass 1", "Synth Brass 2", "Soprano Sax", "Alto Sax", "Tenor Sax", "Baritone Sax", "Oboe",
    "English Horn", "Bassoon", "Clarinet", "Piccolo", "Flute", "Recorder", "Pan Flute", "Blown Bottle",
    "Shakuhachi", "Whistle", "Ocarina", "Lead 1 (square)", "Lead 2 (sawtooth)", "Lead 3 (calliope)",
    "Lead 4 (chiff)", "Lead 5 (charang)", "Lead 6 (voice)", "Lead 7 (fifths)", "Lead 8 (bass + lead)",
    "Pad 1 (new age)", "Pad 2 (warm)", "Pad 3 (polysynth)", "Pad 4 (choir)", "Pad 5 (bowed)", "Pad 6 (metallic)",
    "Pad 7 (halo)", "Pad 8 (sweep)", "FX 1 (rain)", "FX 2 (soundtrack)", "FX 3 (crystal)", "FX 4 (atmosphere)",
    "FX 5 (brightness)", "FX 6 (goblins)", "FX 7 (echoes)", "FX 8 (sci-fi)", "Sitar", "Banjo", "Shamisen", "Koto",
    "Kalimba", "Bagpipe", "Fiddle", "Shanai", "Tinkle Bell", "Agogo", "Steel Drums", "Woodblock", "Taiko Drum",
    "Melodic Tom", "Synth Drum", "Reverse Cymbal", "Guitar Fret Noise", "Breath Noise", "Seashore", "Bird Tweet",
    "Telephone Ring", "Helicopter", "Applause", "Gunshot",
]


def element_keys(score: Score, pi: int, mi: int, event, note=None) -> list[int]:
    """MIDI keys (concert pitch, or drum keys) of a clicked note, or of all the notes of a chord."""
    from . import tones as T
    if event is None or event.is_rest or not event.notes:
        return []
    part = score.parts[pi]
    drums = unpitched(part)
    notes = [note] if note is not None else list(event.notes)
    if drums:
        dk = drum_key_for(part)
        return sorted({dk or _drum_from_position(n.pitch.midi(), event.notehead) for n in notes})
    tr_c = T.transposition_at(part, mi)[0]
    return [n.pitch.midi() + tr_c for n in notes]


def preview_keys(part) -> list[int]:
    """A few notes to audition the sound of a part (Instrument window, mixer): an arpeggio in the
    middle of the instrument's range."""
    if unpitched(part):
        k = drum_key_for(part) or 38
        return [k, k, k]
    prog = program_of(part)
    base = 60
    if prog in (42, 57, 70, 47, 32, 33, 34, 35):
        base = 48
    elif prog in (43, 58):
        base = 36
    elif prog in (72, 9, 13, 8, 14, 11):
        base = 72
    return [base, base + 4, base + 7, base + 12]
