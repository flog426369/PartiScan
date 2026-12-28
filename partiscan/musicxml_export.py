"""MusicXML 4.0 export (score-partwise), .musicxml files or compressed .mxl."""
from __future__ import annotations


import zipfile
from fractions import Fraction
import re
from xml.sax.saxutils import escape as _escape

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def escape(text: str) -> str:
    """XML escaping; control characters (forbidden in XML) are removed."""
    return _escape(_CTRL.sub("", str(text)))

from .model import TYPE_QUARTERS, Pitch, DIVISIONS, TYPE_BEAMS, Direction, Event, Measure, Part, Score, attributes_once, is_free

MXL_DYNAMICS = {"p", "pp", "ppp", "pppp", "ppppp", "pppppp", "f", "ff", "fff", "ffff", "fffff", "ffffff",
                "mp", "mf", "sf", "sfp", "sfpp", "fp", "rf", "rfz", "sfz", "sffz", "fz", "n", "pf", "sfzp"}


def _direction_xml(dr: Direction, with_ids: bool) -> str:
    x = _direction_xml1(dr, with_ids)
    if _STAFF[0]:
        x = re.sub(r"<voice>(\d+)</voice>", lambda mo: f"<voice>{int(mo.group(1)) + _STAFF[1]}</voice>"
                   f"<staff>{_STAFF[0]}</staff>", x)
        x = x.replace('number="1"', f'number="{_STAFF[0]}"')
    return x


def _direction_xml1(dr: Direction, with_ids: bool) -> str:
    idattr = f' id="{dr.id}"' if with_ids else ""
    place = f' placement="{dr.placement}"' if dr.placement in ("above", "below") else ""
    sound = ""
    if dr.kind == "dynamic":
        v = dr.value
        base, sub_pos = split_subito(v)
        inner = f"<{base}/>" if base in MXL_DYNAMICS else f"<other-dynamics>{escape(base)}</other-dynamics>"
        dt = f"<dynamics>{inner}</dynamics>"
        if sub_pos:
            # "sub.": separate text direction, just before or after the dynamic
            dyn = (f"<direction{place}{idattr}><direction-type>{dt}</direction-type>"
                   f"<voice>{dr.voice}</voice></direction>")
            sub = (f'<direction{place}><direction-type><words font-style="italic">sub.</words></direction-type>'
                   f"<voice>{dr.voice}</voice></direction>")
            return dyn + sub if sub_pos == "after" else sub + dyn
    elif dr.kind == "wedge":
        dt = f'<wedge type="{dr.value}" number="1"/>'
    elif dr.kind == "movement":
        if not with_ids:
            return ""   # export: title of the movement (movement-title, or rehearsal mark in a single file)
        dt = f'<words font-weight="bold" font-size="16">{escape(dr.value)}</words>'
    elif dr.kind == "rehearsal":
        dt = f'<rehearsal enclosure="rectangle">{escape(dr.value)}</rehearsal>'
    elif dr.kind == "segno":
        dt = "<segno/>"
    elif dr.kind == "coda":
        dt = "<coda/>"
    elif dr.kind == "octave":
        size = 15 if dr.value.startswith("15") else 8
        if dr.value.startswith("stop"):
            size = 15 if dr.value.endswith("15") else 8
            dt = f'<octave-shift type="stop" size="{size}" number="1"/>'
        else:
            # notes written lower than they sound (8va): type "down"
            kind = "down" if dr.value.endswith("a") else "up"
            dt = f'<octave-shift type="{kind}" size="{size}" number="1"/>'
    else:
        style = {"tempo": ' font-weight="bold"', "dyntext": ' font-style="italic"',
                 "technique": "", "text": ""}.get(dr.kind, "")
        dt = f"<words{style}>{escape(dr.value)}</words>"
        if dr.kind == "tempo" and dr.bpm and dr.tempo_type != "gradual":
            sound = f'<sound tempo="{dr.bpm}"/>'
    return (f"<direction{place}{idattr}><direction-type>{dt}</direction-type>"
            f"<voice>{dr.voice}</voice>{sound}</direction>")


def _in_voice(dr: Direction, voice: int) -> Direction:
    """The marking with the number of the voice it is written in. With another number (marking moved to a
    note of the other voice by the second reading), Verovio puts all voices in a single layer: 2nd voice
    shown after the 1st instead of under it."""
    if dr.voice == voice:
        return dr
    import dataclasses
    return dataclasses.replace(dr, voice=voice)


_SUB_RX = re.compile(r"^\s*(?:(sub(?:ito)?\.?)\s+(\w+)|(\w+)\s+(sub(?:ito)?\.?))\s*$", re.I)


def split_subito(value: str):
    """"p sub." → ('p', 'after'); "sub. p" → ('p', 'before'); otherwise (value, '')."""
    m = _SUB_RX.match(value or "")
    if not m:
        return value, ""
    if m.group(2):
        return m.group(2), "before"
    return m.group(3), "after"


def _balanced_wedges(part: Part, measures=None) -> None:
    """A hairpin without an end (or an end without a start) is not exported."""
    open_ = None
    for m in (measures if measures is not None else part.measures):
        for dr in m.directions:
            dr._x_skip = False
            if dr.kind != "wedge":
                continue
            if dr.value in ("crescendo", "diminuendo"):
                if open_ is not None:
                    open_._x_skip = True
                open_ = dr
            elif dr.value == "stop":
                if open_ is None:
                    dr._x_skip = True
                open_ = None
    if open_ is not None:
        open_._x_skip = True


_DIV = [DIVISIONS]   # divisions per quarter note of the file being written


def export_divisions(score: Score) -> int:
    """Divisions per quarter note: 48, or a multiple that exactly represents all durations
    (tuplets of 5, 7, 9…: 1/10 of a quarter note was 4.8 divisions, rounded to 5; Dorico then
    recomputed the barlines: extra barline and time signature)."""
    import math
    d = DIVISIONS
    for p in score.parts:
        for m in p.measures:
            for e in m.events:
                if e.measure_rest or e.grace:
                    continue
                try:
                    den = Fraction(e.quarters()).denominator
                except Exception:  # noqa: BLE001
                    continue
                if d % den:
                    nd = d * den // math.gcd(d, den)
                    if nd > 100000:
                        continue   # aberrant duration: rounded
                    d = nd
    return d


def _dur(q: Fraction) -> int:
    v = q * _DIV[0]
    return int(round(v))


def _pickup_q(score: Score, mi: int):
    """Incomplete opening measure (pickup): its actual duration (the longest written voice of
    the parts), or None. A whole-measure rest of an empty part takes that duration there:
    otherwise the pickup becomes a full measure (Dorico then reads it as a whole measure)."""
    full = None
    best = Fraction(0)
    for p in score.parts:
        if mi >= len(p.measures):
            continue
        if full is None:
            full = score.expected_quarters(p, mi)
        m = p.measures[mi]
        for v in m.voices():
            evs = [e for e in m.voice_events(v) if not e.grace]
            if not evs or any(e.measure_rest for e in evs):
                continue
            best = max(best, sum((e.quarters() for e in evs), Fraction(0)))
    if full is None or not best or best >= full:
        return None
    return best


def _beam_tags(events: list[Event]) -> dict[str, list[tuple[int, str]]]:
    """Computes the <beam> tags for each event of a voice."""
    out: dict[str, list[tuple[int, str]]] = {}
    groups: list[list[Event]] = []
    cur: list[Event] = []
    for e in events:
        beamable = (not e.is_rest and e.duration_type in TYPE_BEAMS and e.beam_group)
        if beamable and cur and cur[-1].beam_group == e.beam_group:
            cur.append(e)
        else:
            if len(cur) > 1:
                groups.append(cur)
            cur = [e] if beamable else []
    if len(cur) > 1:
        groups.append(cur)
    for g in groups:
        levels = [TYPE_BEAMS[e.duration_type] for e in g]
        for i, e in enumerate(g):
            tags = []
            for lv in range(1, levels[i] + 1):
                prev_has = i > 0 and levels[i - 1] >= lv
                next_has = i < len(g) - 1 and levels[i + 1] >= lv
                if prev_has and next_has:
                    t = "continue"
                elif next_has:
                    t = "begin"
                elif prev_has:
                    t = "end"
                else:
                    t = "forward hook" if i < len(g) - 1 else "backward hook"
                tags.append((lv, t))
            out[e.id] = tags
    return out


def _tuplet_marks(events: list[Event]) -> dict[str, str]:
    """Finds the start and end of each tuplet group.

    A group ends: at a group start marked in the editor; when its duration reaches `actual`
    times the value counted (tuplet_base, otherwise that of its first note); or, without tuplet_base, earlier, when it is exactly `actual` times
    one of the note values of the passage and the beaming changes (quarter-eighth followed by
    three beamed eighths: two triplets, not a quarter-note triplet)."""
    from .model import TYPE_QUARTERS
    marks: dict[str, str] = {}
    i = 0
    n = len(events)
    while i < n:
        e = events[i]
        if not e.tuplet:
            i += 1
            continue
        actual, normal = e.tuplet
        base = e.tuplet_base
        span = TYPE_QUARTERS.get(base or e.duration_type, Fraction(1)) * actual  # "non-tupletised" duration
        k = i
        while k < n and events[k].tuplet == e.tuplet:
            k += 1
        exact = {TYPE_QUARTERS.get(x.duration_type, Fraction(1)) * actual for x in events[i:k] if not x.grace}
        acc = Fraction(0)
        j = i
        while j < k:
            if j > i and events[j].tuplet_start:
                break
            ev = events[j]
            acc += ev.quarters() * Fraction(actual, normal)
            j += 1
            if acc >= span:
                break
            if j < k and not base and acc in exact and (events[j - 1].beam_group or None) != (events[j].beam_group or None):
                break
        marks[events[i].id] = "start"
        marks[events[j - 1].id] = "stop" if j - 1 != i else "single"
        i = j
    return marks


def _transpose_xml(part: Part, tr: tuple | None = None, force: bool = False) -> str:
    """tr: (semitones, steps) in force (instrument changing key during the piece); force: written even
    at concert pitch (return to an instrument in C)."""
    c, d = tr if tr is not None else (part.transpose_chromatic, part.transpose_diatonic)
    if not c and not d:
        return "<transpose><diatonic>0</diatonic><chromatic>0</chromatic></transpose>" if force else ""
    octv = int(c / 12)
    oc = f"<octave-change>{octv}</octave-change>" if octv else ""
    return f"<transpose><diatonic>{d - 7 * octv}</diatonic><chromatic>{c - 12 * octv}</chromatic>{oc}</transpose>"


def _clef_xml(c, number: int = 0) -> str:
    num = f' number="{number}"' if number else ""
    if c.sign == "percussion":
        return f"<clef{num}><sign>percussion</sign></clef>"
    oc = f"<clef-octave-change>{c.octave_change}</clef-octave-change>" if c.octave_change else ""
    return f"<clef{num}><sign>{c.sign}</sign><line>{c.line}</line>{oc}</clef>"


def _attributes_xml(m: Measure, first: bool, multi: int = 0, part: Part = None, style: str = "",
                    staff_clefs: list = None, hide_time: bool = False, staff_shown: list = None,
                    transpose: tuple | None = None, free_as: tuple | None = None) -> str:
    """free_as: free time signature, ordinary one that lasts as long as this measure.
    staff_clefs: multi-staff instrument, clef of each staff (None: unchanged);
    staff_shown: [(staff no. or 0, shown?)] — staff hidden or shown again from this system
    on (full score: staff absent from the original)."""
    parts = []
    if first:
        parts.append(f"<divisions>{_DIV[0]}</divisions>")
    if m.key is not None or first:
        parts.append(f"<key><fifths>{m.key or 0}</fifths></key>")
    if m.time is not None or first:
        time = m.time or (4, 4)
        # excerpt (displayed page): time signature in force, but not rewritten at the top of the page
        hide = ' print-object="no"' if hide_time else ""
        # (free, score to display: "C" with the length of the measure, drawn as "X" by verovio_worker.svg_page)
        sym = ""
        if is_free(time):
            sym, time = ' symbol="common"', free_as or (4, 4)
        parts.append(f"<time{hide}{sym}><beats>{time[0]}</beats><beat-type>{time[1]}</beat-type></time>")
    if staff_clefs is not None:
        from .model import Clef
        if first:
            parts.append(f"<staves>{len(staff_clefs)}</staves><part-symbol>brace</part-symbol>")
        for k, c in enumerate(staff_clefs):
            if c is not None or first:
                parts.append(_clef_xml(c or Clef(), k + 1))
    elif m.clef is not None or first:
        from .model import Clef
        parts.append(_clef_xml(m.clef or Clef()))
    lines = f"<staff-lines>{part.staff_lines}</staff-lines>" if (
        first and part is not None and getattr(part, "staff_lines", 5) != 5) else ""
    shown = dict(staff_shown or [])
    if lines and not shown:
        parts.append(f"<staff-details>{lines}</staff-details>")
    for n, on in sorted(shown.items()):
        num = f' number="{n}"' if n else ""
        parts.append(f'<staff-details{num} print-object="{"yes" if on else "no"}">{lines}</staff-details>')
    if part is not None and (first or transpose is not None):
        # transposition of the part, and its change with the key of the instrument (horn in E → in F)
        parts.append(_transpose_xml(part, transpose, force=not first))
    if multi > 1:
        parts.append(f"<measure-style><multiple-rest>{multi}</multiple-rest></measure-style>")
    if style:
        parts.append(style)
    if not parts:
        return ""
    return "<attributes>" + "".join(parts) + "</attributes>"


_SHIFT = [0]
_SHOWN = [{}]  # id(part) → {measure: staff shown?} (system start where it changes)


def staff_visibility(score: Score, first: int = 0, last: int | None = None) -> dict:
    """Read full score: staves hidden system by system, as on the original. A read part (at
    least one measure located on the page) with no located measure on a system is hidden
    there; for each part, the system starts where the staff is hidden or shown again are
    returned: {id(part): {measure: shown?}}."""
    parts = score.parts
    if len(parts) < 2 or not parts[0].measures:
        return {}
    n = len(parts[0].measures)
    last = n - 1 if last is None else min(last, n - 1)
    from .system_align import break_columns
    starts = [0] + sorted(i for i in break_columns(score) if i < n)
    systems = [(a, (starts[k + 1] - 1) if k + 1 < len(starts) else n - 1) for k, a in enumerate(starts)]
    systems = [(max(a, first), b) for a, b in systems if b >= first and a <= last]
    read = [p for p in parts if any(m.bbox is not None for m in p.measures)]
    if len(read) < 2:
        return {}
    out = {}
    for p in read:
        state = True
        ch = {}
        for a, b in systems:
            # unread system (added by hand…): nothing is hidden there
            if not any(q.measures[i].bbox is not None for q in read for i in range(a, min(b + 1, len(q.measures)))):
                on = True
            else:
                on = any(p.measures[i].bbox is not None for i in range(a, min(b + 1, len(p.measures))))
                # hidden staff, but with notes (entered by hand): shown
                if not on and any(e for i in range(a, min(b + 1, len(p.measures)))
                                  for e in p.measures[i].events if e.kind != "rest"):
                    on = True
            if on != state:
                ch[a] = on
                state = on
        if ch:
            out[id(p)] = ch
    return out
_STAFF = [0, 0, 0]  # staff (0: single-staff instrument), offset of the voices, of the slur numbers


def _event_xml(e: Event, beams, tuplet_mark, measure_q: Fraction, with_ids: bool, slurs=None) -> list[str]:
    lines = []
    dur = _dur(measure_q if e.measure_rest else e.quarters())
    heads = e.notes if not e.is_rest else [None]
    for k, n in enumerate(heads):
        nid = (n.id if n is not None else e.id)
        attr = f' id="{nid}"' if with_ids else ""
        x = [f"<note{attr}{' print-object=\"no\"' if (e.is_rest and getattr(e, 'hidden', False)) else ''}>"]
        if e.grace:
            x.append('<grace slash="yes"/>' if e.grace_slash else "<grace/>")
        if e.cue and not e.grace:
            x.append("<cue/>")
        if k > 0:
            x.append("<chord/>")
        if n is None:
            x.append('<rest measure="yes"/>' if e.measure_rest else "<rest/>")
        else:
            alter = f"<alter>{n.pitch.alter}</alter>" if n.pitch.alter else ""
            pp = n.pitch if not _SHIFT[0] else Pitch.from_diatonic(n.pitch.diatonic() + _SHIFT[0])
            x.append(f"<pitch><step>{pp.step}</step>{alter}<octave>{pp.octave}</octave></pitch>")
        if not e.grace:
            x.append(f"<duration>{dur}</duration>")
        if n is not None and n.tie_stop:
            x.append('<tie type="stop"/>')
        if n is not None and n.tie_start:
            x.append('<tie type="start"/>')
        x.append(f"<voice>{e.voice + _STAFF[1]}</voice>")
        if not e.measure_rest:
            x.append(f'<type size="cue">{e.duration_type}</type>' if e.cue else f"<type>{e.duration_type}</type>")
            x.extend(["<dot/>"] * e.dots)
        if n is not None and n.accidental:
            x.append(f"<accidental>{n.accidental}</accidental>")
        if e.tuplet:
            a, nn = e.tuplet
            # value counted by the ratio, when the note has another one
            unit = f"<normal-type>{e.tuplet_base}</normal-type>" \
                if e.tuplet_base and e.tuplet_base != e.duration_type else ""
            x.append(f"<time-modification><actual-notes>{a}</actual-notes>"
                     f"<normal-notes>{nn}</normal-notes>{unit}</time-modification>")
        if n is not None and e.stem:
            x.append(f"<stem>{e.stem}</stem>")
        if n is not None and e.notehead:
            x.append(f"<notehead>{e.notehead}</notehead>")
        if _STAFF[0]:
            x.append(f"<staff>{_STAFF[0]}</staff>")
        if k == 0:
            for lv, t in beams.get(e.id, []):
                x.append(f'<beam number="{lv}">{t}</beam>')
        notations = []
        if n is not None and n.tie_stop:
            notations.append('<tied type="stop"/>')
        if n is not None and n.tie_start:
            notations.append('<tied type="start"/>')
        if k == 0 and not e.is_rest:
            for g in range(getattr(e, "_xg_stop", e.gliss_stop)):
                notations.append(f'<glissando type="stop" number="{g + 1}"/>')
            for g in range(getattr(e, "_xg_start", e.gliss_start)):
                notations.append(f'<glissando type="start" line-type="wavy" number="{g + 1}"/>')
        if k == 0 and slurs:
            for kind, num in slurs:
                notations.append(f'<slur type="{kind}" number="{num + _STAFF[2]}"/>')
        if k == 0 and tuplet_mark:
            if tuplet_mark in ("start", "single"):
                notations.append('<tuplet type="start" bracket="yes"/>')
            if tuplet_mark in ("stop", "single"):
                notations.append('<tuplet type="stop"/>')
        if k == 0:
            arts = []
            if e.staccato:
                arts.append("<staccato/>")
            if e.accent:
                arts.append("<accent/>")
            if e.marcato:
                arts.append('<strong-accent type="up"/>')
            if e.staccatissimo:
                arts.append("<staccatissimo/>")
            if e.tenuto:
                arts.append("<tenuto/>")
            if getattr(e, "breath", False):
                arts.append("<breath-mark/>")
            if getattr(e, "caesura", False):
                arts.append("<caesura/>")
            if arts:
                notations.append("<articulations>" + "".join(arts) + "</articulations>")
            if e.fermata:
                notations.append("<fermata/>")
            orns = []
            if e.trill and not e.is_rest:
                orns.append("<trill-mark/>")
            if e.short_trill and not e.is_rest:
                orns.append("<inverted-mordent/>")
            if e.tremolo_pair and not e.is_rest:
                orns.append(f'<tremolo type="{e.tremolo_pair}">{max(1, min(4, int(e.tremolo or 3)))}</tremolo>')
            elif e.tremolo and not e.is_rest:
                orns.append(f'<tremolo type="single">{max(1, min(4, int(e.tremolo)))}</tremolo>')
            if orns:
                notations.append("<ornaments>" + "".join(orns) + "</ornaments>")
        if notations:
            x.append("<notations>" + "".join(notations) + "</notations>")
        if k == 0 and n is not None:
            for ly in e.lyrics:
                if not ly.text and not ly.extend:
                    continue
                ext = "<extend/>" if ly.extend else ""
                x.append(f'<lyric number="{ly.verse}"><syllabic>{ly.syllabic or "single"}</syllabic>'
                         f'<text>{escape(ly.text)}</text>{ext}</lyric>')
        x.append("</note>")
        lines.append("".join(x))
    return lines


def _ending_number(text: str) -> str:
    nums = [n for n in text.replace(";", ",").replace(".", ",").replace(" ", ",").split(",") if n.strip().isdigit()]
    return ", ".join(n.strip() for n in nums) or "1"


def _left_barline(m: Measure) -> str:
    inner = ""
    if m.repeat_start:
        inner += '<bar-style>heavy-light</bar-style>'
    if m.ending:
        num = _ending_number(m.ending)
        label = ", ".join(n + "." for n in num.split(", "))
        inner += f'<ending number="{num}" type="start">{escape(label)}</ending>'
    if m.repeat_start:
        inner += '<repeat direction="forward"/>'
    return f'<barline location="left">{inner}</barline>' if inner else ""


def _right_barline(m: Measure, ending_num: str = "") -> str:
    end = ""
    if m.ending_end and ending_num:
        kind = "discontinue" if m.ending_end == "discontinue" else "stop"
        end = f'<ending number="{_ending_number(ending_num)}" type="{kind}"/>'
    if m.repeat_end:
        return (f'<barline location="right"><bar-style>light-heavy</bar-style>{end}'
                '<repeat direction="backward"/></barline>')
    if m.barline_right and m.barline_right != "regular":
        return f'<barline location="right"><bar-style>{m.barline_right}</bar-style>{end}</barline>'
    if end:
        return f'<barline location="right">{end}</barline>'
    return ""


def open_ending_at(part: Part, mi: int) -> str:
    """Number of the current volta at measure mi (to close the bracket)."""
    for k in range(mi, -1, -1):
        mk = part.measures[k]
        if k < mi and mk.ending_end:
            return ""
        if mk.ending:
            return mk.ending
    return ""


def _is_rest_measure(m: Measure) -> bool:
    return bool(m.events) and all(e.is_rest and e.measure_rest for e in m.events)


def _multi_rest_span(part: Part, mi: int) -> int:
    """Number of measures actually grouped by a multi-measure rest starting here (limited to
    consecutive rest measures, without a clef/key/time signature change)."""
    m = part.measures[mi]
    if m.multi_rest < 2 or not _is_rest_measure(m):
        return 0
    n = 1
    while n < m.multi_rest and mi + n < len(part.measures):
        nx = part.measures[mi + n]
        if not _is_rest_measure(nx) or nx.clef or nx.key is not None or nx.time or nx.new_system:
            break
        n += 1
    return n if n > 1 else 0


def _balanced_slurs(part: Part, measures=None) -> dict:
    """Removes slur starts without an end (and vice versa) to produce valid MusicXML; returns
    the initial (empty) state of the open slurs per voice."""
    import copy  # noqa: F401
    ms = measures if measures is not None else part.measures
    for v in {e.voice for m in ms for e in m.events}:
        seq = [e for m in ms for e in m.events if e.voice == v]
        depth = 0
        for e in seq:
            e._xs_stop = min(e.slur_stop, depth)
            depth -= e._xs_stop
            e._xs_start = e.slur_start
            depth += e.slur_start
        # starts still open at the end: removed starting from the end
        for e in reversed(seq):
            if depth <= 0:
                break
            k = min(depth, e._xs_start)
            e._xs_start -= k
            depth -= k
    return {}


def _balanced_gliss(part: Part, measures=None) -> None:
    """A glissando without an arrival (or an arrival without a start) is not exported."""
    ms = measures if measures is not None else part.measures
    for m in ms:
        for e in m.events:
            e._xg_start = e._xg_stop = 0
    for v in {e.voice for m in ms for e in m.events}:
        seq = [e for m in ms for e in m.events if e.voice == v and not e.is_rest and not e.grace]
        for i, e in enumerate(seq):
            nxt = seq[i + 1] if i + 1 < len(seq) else None
            e._xg_start = min(e.gliss_start, nxt.gliss_stop) if nxt is not None else 0
            e._xg_stop = 0
        for i, e in enumerate(seq):
            if i > 0:
                e._xg_stop = seq[i - 1]._xg_start


def _hidden_time(q: Fraction) -> tuple:
    """Time signature that lasts q quarter notes (free measure: written hidden in an exported file)."""
    for bt in (4, 8, 16, 32, 64):
        if (q * bt / 4).denominator == 1:
            return int(q * bt / 4), bt
    return max(1, round(q * 16)), 64


def _free_time(score: Score, part: Part, mi: int, first_index: int):
    """Exported file, measure with a free time signature: the hidden time signature to write there (the "X" is
    not known by every software), () if the one before still holds; None: ordinary measure."""
    if not is_free(score.attributes_at(part, mi)[2]):
        return None
    t = _hidden_time(score.expected_quarters(part, mi))
    if mi > first_index and is_free(score.attributes_at(part, mi - 1)[2]) \
            and _hidden_time(score.expected_quarters(part, mi - 1)) == t:
        return ()
    return t


def _measure_at(score: Score, part: Part, mi: int, first_index: int) -> Measure:
    m = part.measures[mi]
    if mi == first_index and mi > 0:
        # start of an excerpt: clef, key signature and time signature in force
        import copy as _copy
        clef, key, time = score.attributes_at(part, mi)
        m = _copy.copy(m)
        m.clef, m.key, m.time = clef, key, time
    return m


def measure_xml(score: Score, part: Part, mi: int, with_ids: bool = True, layout: bool = True,
                slur_state: dict = None, first_index: int = 0, frame: str = "full",
                staff_parts: list = None) -> str:
    """frame: "full" (complete measure), "open" (no final barline nor </measure>), "body" (notes
    and markings only); staff_parts: staves of the instrument ("open")."""
    if slur_state is None:
        slur_state = {}
    m = _measure_at(score, part, mi, first_index)
    mq = score.expected_quarters(part, mi)
    if m.number == "0":
        pq = _pickup_q(score, mi)
        if pq is not None:
            mq = pq   # pickup: whole-measure rest with the duration of the pickup
    out = []
    if frame != "body":
        idattr = f' id="{m.id}"' if with_ids else ""
        implicit = ' implicit="yes"' if m.number == "0" else ""
        out.append(f'<measure number="{escape(m.number)}"{implicit}{idattr}>')
        if layout and mi > first_index:
            # new page: marked during reading or, failing that, deduced from the measure box (on another page
            # of the original than the previously read measure); single part only
            np_ = m.new_page
            if not np_ and m.bbox is not None and getattr(score, "kind", "") == "part":
                pv = next((part.measures[j] for j in range(min(mi, len(part.measures)) - 1, -1, -1)
                           if part.measures[j].bbox is not None), None)
                np_ = pv is not None and pv.bbox.page != m.bbox.page
            if np_:
                out.append('<print new-page="yes"/>')
            elif m.new_system:
                out.append('<print new-system="yes"/>')
        out.append(_left_barline(m))
        # full score: never a multi-measure rest (each measure stays displayed, aligned with the other parts)
        span = 0 if len(score.parts) > 1 else _multi_rest_span(part, mi)
        clefs = None
        if staff_parts:
            clefs = [_measure_at(score, sp, mi, first_index).clef for sp in staff_parts]
        if staff_parts:
            shown = [(k + 1, _SHOWN[0][id(sp)][mi]) for k, sp in enumerate(staff_parts)
                     if mi in _SHOWN[0].get(id(sp), {})]
        else:
            shown = [(0, _SHOWN[0][id(part)][mi])] if mi in _SHOWN[0].get(id(part), {}) else []
        from . import tones as _T
        tr = None
        tone_change = bool(part.measures[mi].tone) and mi > first_index and _T.has_changes(part)
        if _T.has_changes(part) and (mi == first_index or tone_change):
            tr = _T.transposition_at(part, mi)
        free = _free_time(score, part, mi, first_index) if not with_ids else None
        if free is not None:
            import copy as _copy
            m = _copy.copy(m)
            m.time = free or None
        out.append(_attributes_xml(m, mi == first_index, span, part, _repeat_style(part, mi, first_index),
                                   staff_clefs=clefs, staff_shown=shown,
                                   hide_time=bool(free) or 0 < mi == first_index and part.measures[mi].time is None,
                                   transpose=tr if (tone_change or (mi == first_index and tr is not None)) else None,
                                   free_as=_hidden_time(score.expected_quarters(part, mi))
                                   if is_free(m.time) else None))
        # (display: also when the excerpt engraved starts at this measure)
        if tone_change or (with_ids and mi > 0 and part.measures[mi].tone):
            # change of key of the instrument: indication above the staff, and instrument change (MusicXML 4.0)
            t = _T.tone_at(part, mi)
            out.append(f'<direction placement="above"><direction-type><words>{escape(_T.change_text(t, "fr" if with_ids else EXPORT_OPTIONS.get("names", "fr")))}'
                       f'</words></direction-type><sound><instrument-change id="{part.id}-I1"/></sound>'
                       '</direction>')
    ev_ids = {e.id for e in m.events}
    dirs_before: dict = {}
    dirs_after: dict = {}
    voices = m.voices()
    for dr in m.directions:
        if getattr(dr, "_x_skip", False):
            continue
        if dr.event_id in ev_ids:
            after_ = dr.after
            if after_ and dr.kind == "wedge" and dr.value in ("crescendo", "diminuendo"):
                # hairpin start placed after a note (read under a held note, projects read before the rule):
                # written before it, otherwise the hairpin starts at the end of the note — often at the same
                # place as its end — and is not drawn
                after_ = False
            (dirs_after if after_ else dirs_before).setdefault(dr.event_id, []).append(dr)
        elif dr.after and voices and m.voice_events(voices[0]) and not (
                dr.kind == "wedge" and dr.value in ("crescendo", "diminuendo")):
            # end of a hairpin (or marking) placed after the last note, without its note: end of the measure
            # (written at the start, the hairpin had no length and was not drawn)
            dirs_after.setdefault(m.voice_events(voices[0])[-1].id, []).append(dr)
        else:
            # written at the start of the measure, before the notes of the 1st voice: it carries that voice
            # number (another voice makes Verovio put all voices in a single layer: 2nd voice shifted after
            # the 1st)
            out.append(_direction_xml(_in_voice(dr, voices[0]) if voices else dr, with_ids))
    if not m.events and frame != "body":
        # empty measure (all its notes erased): whole-measure rest, otherwise the measure has no duration and
        # software shifts the rest of the part
        out.append(f'<note><rest measure="yes"/><duration>{_dur(mq)}</duration><voice>1</voice></note>')
    for vi, v in enumerate(voices):
        evs = m.voice_events(v)
        if vi > 0:
            prev = sum((_dur(mq if e.measure_rest else e.quarters()) for e in m.voice_events(voices[vi - 1])), 0)
            if prev:
                out.append(f"<backup><duration>{prev}</duration></backup>")
        beams = _beam_tags(evs)
        tmarks = _tuplet_marks([e for e in evs if not e.tremolo_pair])
        st = slur_state.setdefault(v, [])
        for e in evs:
            marks = []
            for _ in range(getattr(e, "_xs_stop", e.slur_stop)):
                if st:
                    marks.append(("stop", st.pop()))
            for _ in range(getattr(e, "_xs_start", e.slur_start)):
                free = next(i for i in range(1, 7) if i not in st) if len(st) < 6 else None
                if free is not None:
                    st.append(free)
                    marks.append(("start", free))
            out.extend(_direction_xml(_in_voice(dr, v), with_ids) for dr in dirs_before.get(e.id, []))
            if getattr(e, "clef", None) is not None and not any(
                    getattr(o, "clef", None) is not None for o in m.events if o.voice in voices[:vi]):
                # clef change in the middle of the measure
                out.append(f"<attributes>{_clef_xml(e.clef, _STAFF[0])}</attributes>")
            out.extend(_event_xml(e, beams, tmarks.get(e.id), mq, with_ids, marks))
            out.extend(_direction_xml(_in_voice(dr, v), with_ids) for dr in dirs_after.get(e.id, []))
    if frame == "full":
        out.append(_right_barline(m, open_ending_at(part, mi) if m.ending_end else ""))
        out.append("</measure>")
    return "\n".join(x for x in out if x)


def _end_position(score: Score, part: Part, mi: int) -> int:
    """Position (divisions) at the end of writing a measure: end of its last voice."""
    m = part.measures[mi]
    voices = m.voices()
    if not voices:
        return 0
    mq = score.expected_quarters(part, mi)
    return sum(_dur(mq if e.measure_rest else e.quarters()) for e in m.voice_events(voices[-1]))


def _staves_measure_xml(score: Score, parts: list, mi: int, with_ids: bool, layout: bool, slur_states: list,
                        first_index: int) -> str:
    """Measure of a multi-staff instrument (piano…) written as a single part."""
    out = []
    try:
        for k, p in enumerate(parts):
            _STAFF[0], _STAFF[1], _STAFF[2] = k + 1, 4 * k, 6 * k
            if k:
                back = _end_position(score, parts[k - 1], mi)
                if back:
                    out.append(f"<backup><duration>{back}</duration></backup>")
            out.append(measure_xml(score, p, mi, with_ids, layout, slur_states[k], first_index,
                                   frame="open" if k == 0 else "body", staff_parts=parts if k == 0 else None))
    finally:
        _STAFF[0] = _STAFF[1] = _STAFF[2] = 0
    m = parts[0].measures[mi]
    out.append(_right_barline(m, open_ending_at(parts[0], mi) if m.ending_end else ""))
    out.append("</measure>")
    return "\n".join(x for x in out if x)


_KEYBOARD = ("piano", "harpe", "harp", "orgue", "organ", "célesta", "celesta", "clavecin", "harpsichord",
             "clavier", "keyboard", "synth", "marimba", "accord")


def _base_name(name: str) -> str:
    n = re.sub(r"\b(md|mg|m\.d\.|m\.g\.|main droite|main gauche|rh|lh|i+|\d+)\b\.?", " ", name.lower())
    return " ".join(n.split())


def multi_staff_spans(score: Score) -> list[tuple[int, int]]:
    """Multi-staff instruments (indices of the first and last part)."""
    ps = score.parts
    if len(ps) < 2:
        return []
    def ok(a, b):
        return b > a and len({len(ps[k].measures) for k in range(a, b + 1)}) == 1
    if score.kind == "part" and any(getattr(p, "group", "") for p in ps):
        # several parts in sequence: only the staves of the same page group (piano)
        out, k = [], 0
        while k < len(ps):
            j = k
            while j + 1 < len(ps) and getattr(ps[j + 1], "group", "") == getattr(ps[k], "group", ""):
                j += 1
            if j > k and ok(k, j):
                out.append((k, j))
            k = j + 1
        return out
    if score.kind == "part":
        return [(0, len(ps) - 1)] if ok(0, len(ps) - 1) else []
    out = []
    # harp, keyboards: "Harpe 1" followed by "Harpe 1 portée 2" → one 2-staff part
    from .layout import extra_staff_root, is_grand_staff_extra
    k = 0
    while k < len(ps) - 1:
        j = k
        while j + 1 < len(ps) and is_grand_staff_extra(ps[j + 1].name) and \
                extra_staff_root(ps[j + 1].name)[0] == ps[k].full_name():
            j += 1
        if j > k and ok(k, j):
            out.append((k, j))
        k = j + 1
    for a, b, g in score.group_spans():
        if g.symbol != "brace" or not ok(a, b) or any(x <= a <= y or x <= b <= y for x, y in out):
            continue
        names = [_base_name(ps[k].name) for k in range(a, b + 1)]
        # brace of a keyboard (2 or 3 staves); not a brace of the whole system or of a family (harps, strings)
        # containing a keyboard among other instruments
        kb = b - a <= 2 and all(any(w in nm for w in _KEYBOARD) or nm.startswith("portée") or not nm
                                for nm in names)
        if (len(set(names)) == 1 and names[0] and b - a <= 3) or kb:
            out.append((a, b))
    return out


def _staves_name(score: Score, a: int, b: int) -> str:
    from .layout import is_grand_staff_extra
    if b > a and is_grand_staff_extra(score.parts[a + 1].name):
        return score.parts[a].full_name()
    names = [_base_name(score.parts[k].name) for k in range(a, b + 1)]
    first = score.parts[a].name
    if names[0] and len(set(names)) == 1 and not names[0].startswith("portée"):
        return re.sub(r"\s*(\d+|MD|M\.D\.|main droite)\.?$", "", first, flags=re.I).strip() or first
    kw = next((score.parts[k].name for k in range(a, b + 1)
               if any(w in score.parts[k].name.lower() for w in _KEYBOARD)), "")
    return kw or ("Piano" if first.lower().startswith("portée") else first)


def _repeat_style(part: Part, mi: int, first_index: int = 0) -> str:
    """Measure repeat (⁒): start of a run of repeated measures, or end (ordinary measure that
    follows). The notes stay written: software that does not know the sign shows the music."""
    m = part.measures[mi]
    prev = part.measures[mi - 1] if mi > first_index else None
    if m.repeat_bars:
        if prev is None or prev.repeat_bars != m.repeat_bars:
            return f'<measure-style><measure-repeat type="start" slashes="1">{m.repeat_bars}</measure-repeat>' \
                   '</measure-style>'
        return ""
    if prev is not None and prev.repeat_bars:
        return '<measure-style><measure-repeat type="stop"/></measure-style>'
    return ""


def directions_in_export_order(m: Measure) -> list[Direction]:
    """Markings of a measure in the order they are written in the MusicXML (used to find the
    clicked marking in the Verovio engraving)."""
    ev_ids = {e.id for e in m.events}
    before: dict = {}
    after: dict = {}
    out = []
    for dr in m.directions:
        if getattr(dr, "_x_skip", False):
            continue
        if dr.event_id in ev_ids:
            (after if dr.after else before).setdefault(dr.event_id, []).append(dr)
        elif dr.after and m.voices() and m.voice_events(m.voices()[0]) and not (
                dr.kind == "wedge" and dr.value in ("crescendo", "diminuendo")):
            after.setdefault(m.voice_events(m.voices()[0])[-1].id, []).append(dr)   # (as in the export)
        else:
            out.append(dr)
    for v in m.voices():
        for e in m.voice_events(v):
            out += before.get(e.id, []) + after.get(e.id, [])
    return out


def to_musicxml(score: Score, with_ids: bool = True, layout: bool = True, credits: bool = True,
                measures: range | None = None, merge_staves: bool = False, hide_staves: bool = False,
                movement: tuple | None = None) -> str:
    """measures: excerpt (measure indices) to export; everything by default.
    merge_staves: a multi-staff instrument (piano…) is written as a single part;
    hide_staves: full score, staves absent from a system of the original hidden on that
    system (staff-details print-object)."""
    _SHOWN[0] = {}
    if hide_staves and layout:
        _SHOWN[0] = staff_visibility(score, measures.start if measures else 0,
                                     (measures.stop - 1) if measures else None)
    _MOVEMENT[0] = movement
    _DIV[0] = export_divisions(score)
    from .model import attributes_memo
    from .tones import changes_memo
    try:
        with attributes_memo(), changes_memo():   # read-only export: clefs / key signatures computed once per part
            return _to_musicxml(score, with_ids, layout, credits, measures, merge_staves)
    finally:
        _MOVEMENT[0] = None
        _SHOWN[0] = {}
        _DIV[0] = DIVISIONS


_MOVEMENT = [None]   # (number, title) of the exported movement (section), or None


def _to_musicxml(score: Score, with_ids: bool, layout: bool, credits: bool, measures, merge_staves: bool) -> str:
    try:
        from .measure_rules import fix_tremolo_pairs
        fix_tremolo_pairs(score)   # incomplete two-note tremolo: on one note
    except Exception:  # noqa: BLE001
        pass
    merged = {a: b for a, b in multi_staff_spans(score)} if merge_staves else {}
    inner = {k for a, b in merged.items() for k in range(a + 1, b + 1)}
    h = ['<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
         '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
         '"http://www.musicxml.org/dtds/partwise.dtd">',
         '<score-partwise version="4.0">']
    if score.title:
        h.append(f"<work><work-title>{escape(score.title)}</work-title></work>")
    mv = _MOVEMENT[0]
    if mv:
        if mv[0]:
            h.append(f"<movement-number>{escape(str(mv[0]))}</movement-number>")
        if mv[1]:
            h.append(f"<movement-title>{escape(mv[1])}</movement-title>")
    h.append("<identification>")
    if score.composer:
        h.append(f'<creator type="composer">{escape(score.composer)}</creator>')
    if score.lyricist:
        h.append(f'<creator type="lyricist">{escape(score.lyricist)}</creator>')
    if score.copyright:
        h.append(f"<rights>{escape(score.copyright)}</rights>")
    h.append("<encoding><software>PartiScan</software></encoding></identification>")
    credit_xml = []
    if credits and score.title:
        credit_xml.append(f'<credit page="1"><credit-type>title</credit-type><credit-words default-x="595" '
                          f'default-y="1610" justify="center" valign="top" font-size="22">'
                          f'{escape(score.title)}</credit-words></credit>')
    if credits and score.subtitle:
        credit_xml.append(f'<credit page="1"><credit-type>subtitle</credit-type><credit-words default-x="595" '
                          f'default-y="1560" justify="center" valign="top" font-size="14">'
                          f'{escape(score.subtitle)}</credit-words></credit>')
    if credits and score.composer:
        credit_xml.append(f'<credit page="1"><credit-type>composer</credit-type><credit-words default-x="1110" '
                          f'default-y="1520" justify="right" valign="bottom">'
                          f'{escape(score.composer)}</credit-words></credit>')
    if credit_xml:
        h.append("<defaults><scaling><millimeters>7.0</millimeters><tenths>40</tenths></scaling>"
                 "<page-layout><page-height>1683</page-height><page-width>1190</page-width>"
                 "<page-margins type=\"both\"><left-margin>70</left-margin><right-margin>70</right-margin>"
                 "<top-margin>70</top-margin><bottom-margin>70</bottom-margin></page-margins></page-layout>"
                 "</defaults>")
    h.extend(credit_xml)
    h.append("<part-list>")
    spans = score.group_spans() if hasattr(score, "group_spans") else []
    spans = [(a, b, g) for a, b, g in spans if merged.get(a) != b]
    for k, p in enumerate(score.parts):
        for n, (a, b, g) in enumerate(spans):
            if a == k:
                nm = f"<group-name>{escape(g.name)}</group-name>" if g.name else ""
                h.append(f'<part-group type="start" number="{n + 1}">{nm}<group-symbol>{g.symbol}</group-symbol>'
                         f'<group-barline>{"yes" if g.barline else "no"}</group-barline></part-group>')
        custom = (getattr(p, "display_label", "") or "").strip()
        name = custom or (_staves_name(score, k, merged[k]) if k in merged else p.full_name())
        if not with_ids and not custom:
            name = _export_name(name)   # export: language chosen for the instrument names (not a custom label)
        elif with_ids and not custom:
            from .i18n import tr as _tr
            name = _tr(name)   # display in PartiScan: names in the interface language, as in the panels
            if k not in merged:
                # key of the instrument after its name ("Trompette en si♭ 1"): the transposition read is seen
                from .i18n_instruments import ui_key
                from .tones import keys_shown
                kys = keys_shown(p)
                if kys:
                    # several keys in the piece (natural horn in E♭ then in G): all of them
                    name = _tr(p.name) + " " + _tr("en #").replace("#", " / ".join(ui_key(x) for x in kys))
                    if p.number:
                        name += " " + p.number
        # display in PartiScan (ids): name on all systems, to see it and right-click it (reassignment) even
        # without an abbreviation (full score only: a separate part has its name on the first system only)
        conductor = getattr(score, "kind", "") == "score" and len(score.parts) > 1
        ab = p.abbreviation or (name if with_ids and conductor else "")
        abbr = f"<part-abbreviation>{escape(ab)}</part-abbreviation>" if ab else ""
        if k not in inner:
            from .tones import has_changes as _has_tones
            inst = (f'<score-instrument id="{p.id}-I1"><instrument-name>{escape(name)}</instrument-name>'
                    '</score-instrument>') if _has_tones(p) else ""
            h.append(f'<score-part id="{p.id}"><part-name>{escape(name)}</part-name>{abbr}{inst}</score-part>')
        for n in sorted((n for n, (a, b, g) in enumerate(spans) if b == k), key=lambda n: -spans[n][0]):
            h.append(f'<part-group type="stop" number="{n + 1}"/>')
    h.append("</part-list>")
    for k, p in enumerate(score.parts):
        if k in inner:
            continue
        if k in merged:
            staves = score.parts[k:merged[k] + 1]
            h.append(f'<part id="{p.id}">')
            rng = range(len(p.measures)) if measures is None else range(
                max(0, measures.start), min(len(p.measures), measures.stop))
            states = []
            for sp in staves:
                sub = [sp.measures[i] for i in rng]
                states.append(_balanced_slurs(sp, sub))
                _balanced_wedges(sp, sub)
                _balanced_gliss(sp, sub)
            for mi in rng:
                h.append(_staves_measure_xml(score, staves, mi, with_ids, layout, states, rng.start))
            h.append("</part>")
            continue
        h.append(f'<part id="{p.id}">')
        # one-line staff: internally the line is the middle line (B4); in the file, the single line
        # corresponds to the bottom line (E4), like Finale and Verovio. 1- or 2-line staff read on a virtual
        # 5-line staff: middle line (and the one below) brought down to the bottom lines, which MusicXML
        # numbers first
        _SHIFT[0] = {1: -4, 2: -2}.get(getattr(p, "staff_lines", 5), 0)
        rng = range(len(p.measures)) if measures is None else range(
            max(0, measures.start), min(len(p.measures), measures.stop))
        sub = [p.measures[i] for i in rng]
        slur_state = _balanced_slurs(p, sub)
        _balanced_wedges(p, sub)
        _balanced_gliss(p, sub)
        for mi in rng:
            h.append(measure_xml(score, p, mi, with_ids, layout, slur_state, first_index=rng.start))
        h.append("</part>")
    h.append("</score-partwise>")
    return "\n".join(h)


# export options (Preferences ▸ XML export)
EXPORT_OPTIONS = {"pad": True, "trim": True, "staves": True, "hide": True, "names": "fr"}


def set_names_language(lang: str) -> None:
    """Language of the instrument names written in the exported file: fr (project names), en,
    de, es (dictionary names translated; other names stay as they are)."""
    EXPORT_OPTIONS["names"] = lang if lang in ("fr", "en", "de", "es") else "fr"


def _export_name(name: str) -> str:
    lang = EXPORT_OPTIONS.get("names", "fr")
    if lang == "fr" or not name:
        return name
    from .i18n_instruments import translate
    t = translate(name, lang)
    if t:
        return t
    # extra staff of an instrument ("Harpe portée 2", "Contrebasse div. 2"): root translated
    import re as _re
    m = _re.match(r"^(.+) (portée|div\.) (\d+)$", name)
    if m:
        root = translate(m.group(1), lang) or m.group(1)
        word = {"en": "staff", "de": "Zeile", "es": "pentagrama"}.get(lang, "") if m.group(2) == "portée" else "div."
        return f"{root} {word} {m.group(3)}"
    return name


def set_export_options(pad: bool, trim: bool, staves: bool = True, hide: bool = True) -> None:
    EXPORT_OPTIONS["pad"], EXPORT_OPTIONS["trim"], EXPORT_OPTIONS["staves"] = bool(pad), bool(trim), bool(staves)
    EXPORT_OPTIONS["hide"] = bool(hide)


_FILL = [(t, d, TYPE_QUARTERS[t] * (2 - Fraction(1, 2 ** d))) for t in
         ("whole", "half", "quarter", "eighth", "16th", "32nd", "64th") for d in (1, 0)]


def _rest_pieces(q: Fraction) -> list:
    """Rests (type, dots) that exactly fill q quarter notes (from the longest to the shortest)."""
    out = []
    for t, d, v in _FILL:
        while q >= v and v > 0:
            out.append((t, d))
            q -= v
    return out


def _exact_plain(q: Fraction):
    pieces = _rest_pieces(q)
    got = sum((TYPE_QUARTERS[t] * (2 - Fraction(1, 2 ** d)) for t, d in pieces), Fraction(0))
    return pieces if got == q else None


def _fill_rests(r: Fraction) -> list:
    """Rests (type, dots, tuplet) with total duration r: ordinary rests if possible, otherwise a
    few tuplet rests (incomplete triplet…) and ordinary rests."""
    plain = _exact_plain(r)
    if plain is not None:
        return [(t, d, None) for t, d in plain]
    for actual, normal in ((3, 2), (5, 4), (6, 4), (7, 4), (9, 8)):
        for t in ("quarter", "eighth", "16th", "32nd", "half"):
            unit = TYPE_QUARTERS[t] * Fraction(normal, actual)
            for c in range(1, actual):
                rest = r - c * unit
                if rest < 0:
                    break
                pl = _exact_plain(rest) if rest > 0 else []
                if pl is not None:
                    return [(tt, dd, None) for tt, dd in pl] + [(t, 0, (actual, normal))] * c
    return [(t, d, None) for t, d in _rest_pieces(r)]


def regularize_measures(score: Score, pad: bool = True, trim: bool = True) -> int:
    """Export copy: each voice of each measure lasts exactly the time signature's duration
    (Dorico, Finale… shift the measures of a file with incomplete or overlong measures). pad:
    rests added at the end of an incomplete voice; trim: what overflows the measure is cut.
    The anacrusis (short 1st measure in all parts) and the last measure that completes it are
    left as they are. Returns the number of voices corrected."""
    from .model import Event
    from .timing import voice_quarters
    if not score.parts:
        return 0
    n_meas = max(len(p.measures) for p in score.parts)

    def short_everywhere(mi):
        vals = []
        for p in score.parts:
            if mi < len(p.measures) and p.measures[mi].events:
                m = p.measures[mi]
                vals.append(max(voice_quarters(m, v) for v in m.voices()) < score.expected_quarters(p, mi))
        return bool(vals) and all(vals)

    skip = set()
    if short_everywhere(0):
        skip.add(0)
        if n_meas > 1 and short_everywhere(n_meas - 1):
            skip.add(n_meas - 1)
    fixed = 0
    for p in score.parts:
        for mi, m in enumerate(p.measures):
            if mi in skip or m.multi_rest or not m.events or any(e.measure_rest for e in m.events):
                continue
            exp = score.expected_quarters(p, mi)
            for v in m.voices():
                evs = [e for e in m.events if e.voice == v]
                q = voice_quarters(m, v)
                if q < exp and pad:
                    last = evs[-1] if evs else None
                    pos = (m.events.index(last) + 1) if last is not None else len(m.events)
                    for t, d, tup in reversed(_fill_rests(exp - q)):
                        m.events.insert(pos, Event(kind="rest", duration_type=t, dots=d, voice=v, tuplet=tup))
                    fixed += 1
                elif q > exp and trim:
                    t = Fraction(0)
                    for e in evs:
                        if e.grace:
                            continue
                        dq = e.quarters()
                        if t >= exp:
                            m.events.remove(e)
                        elif t + dq > exp:
                            room = exp - t
                            pieces = _exact_plain(room) or []
                            k = m.events.index(e)
                            if e.tuplet or not pieces:
                                m.events.remove(e)
                                for tt, dd, tup in reversed(_fill_rests(room)):
                                    m.events.insert(k, Event(kind="rest", duration_type=tt, dots=dd, voice=v,
                                                             tuplet=tup))
                            else:
                                e.duration_type, e.dots = pieces[0]
                                for n_ in e.notes:
                                    n_.tie_start = False
                                for tt, dd in reversed(pieces[1:]):
                                    m.events.insert(k + 1, Event(kind="rest", duration_type=tt, dots=dd, voice=v))
                        t += dq
                    fixed += 1
                    q2 = voice_quarters(m, v)
                    if q2 < exp and pad:  # cut inside a tuplet: complement
                        evs2 = [e for e in m.events if e.voice == v]
                        pos = m.events.index(evs2[-1]) + 1 if evs2 else len(m.events)
                        for tt, dd, tup in reversed(_fill_rests(exp - q2)):
                            m.events.insert(pos, Event(kind="rest", duration_type=tt, dots=dd, voice=v, tuplet=tup))
    return fixed


def drop_restated_attributes(score: Score) -> None:
    """Clef or key signature identical to the one already in force (restated at the start of a
    system or a page by the reading): not written again in the file."""
    for part in score.parts:
        clef, key = None, None
        for k, m in enumerate(part.measures):
            if m.clef is not None:
                if k > 0 and clef is not None and m.clef == clef:
                    m.clef = None
                else:
                    clef = m.clef
            if m.key is not None:
                if k > 0 and key is not None and m.key == key and not m.tone:
                    m.key = None
                else:
                    key = m.key
            for e in m.events:   # clef change in the middle of the measure
                if getattr(e, "clef", None) is not None:
                    clef = e.clef


def prepare_export(score: Score) -> Score:
    """Score as it is written in the file (export options applied)."""
    from .editing import clone
    from .shared_staves import expanded
    sc = clone(expanded(score))   # instruments grouped on one staff: each one has its measures
    sc.freeze_free()   # (parts written one by one: length of the free measures of the full score)
    from .tones import clear_percussion_keys
    clear_percussion_keys(sc)      # never a key signature under a percussion clef
    drop_restated_attributes(sc)   # never the same clef / key signature written twice
    _written_measures(sc)
    return sc


@attributes_once
def _written_measures(sc: Score) -> None:
    """Content of the measures as it is written in the file (their clefs, key and time signatures do not change)."""
    from .conductor_rules import unify_barlines
    unify_barlines(sc)  # same barlines on all staves
    from .slurs import clean_slurs
    clean_slurs(sc)  # never-ending slurs removed (projects read before the rule)
    from .measure_rules import drop_measure_rests
    drop_measure_rests(sc)  # whole-measure rest in addition to notes
    from .measure_rules import merge_rest_measures
    merge_rest_measures(sc)  # measure of rests: a whole-measure rest
    # eighth notes without any beam (measures re-read by HOMR before 0.37.3): by beat
    try:
        from .omr.homr_reader import beam_graces, give_beams, repair_beams
        repair_beams(sc)
        for part in sc.parts:
            for mi, m in enumerate(part.measures):
                if not m.events:
                    continue
                if not any(e.beam_group for e in m.events if not e.grace):
                    give_beams(sc, part, mi, [], m.events)
                beam_graces(m)  # consecutive grace notes
    except Exception:  # noqa: BLE001
        pass
    if EXPORT_OPTIONS["pad"] or EXPORT_OPTIONS["trim"]:
        regularize_measures(sc, EXPORT_OPTIONS["pad"], EXPORT_OPTIONS["trim"])


def export_xml(score: Score, measures: range | None = None, movement: tuple | None = None,
               prepared: Score | None = None) -> str:
    """MusicXML text written on export (file, clipboard), export options applied.
    measures: excerpt (section); movement: (number, title) of the movement."""
    sc = prepared if prepared is not None else prepare_export(score)
    return to_musicxml(sc, with_ids=False, merge_staves=EXPORT_OPTIONS["staves"],
                       hide_staves=EXPORT_OPTIONS["hide"], measures=measures, movement=movement)


def add_section_marks(score: Score, sections) -> None:
    """A single file with sections: title of each section as a rehearsal mark at the start of
    its first measure (1st part), double barline before it (if the barline is single)."""
    if not score.parts:
        return
    for sec in sections or []:
        a = int(sec.get("start", 0))
        title = str(sec.get("title", "") or "").strip()
        p0 = score.parts[0]
        if title and 0 <= a < len(p0.measures):
            p0.measures[a].directions.insert(0, Direction(kind="rehearsal", value=title, placement="above"))
        if a > 0:
            for p in score.parts:
                if a - 1 < len(p.measures) and p.measures[a - 1].barline_right == "regular" \
                        and not p.measures[a - 1].repeat_end:
                    p.measures[a - 1].barline_right = "light-light"


def write_musicxml_text(xml: str, path: str) -> None:
    """.musicxml file, or .mxl (compressed)."""
    if path.lower().endswith(".mxl"):
        container = ('<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
                     '<rootfile full-path="score.musicxml" media-type="application/vnd.recordare.musicxml+xml"/>'
                     '</rootfiles></container>')
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mimetype", "application/vnd.recordare.musicxml", compress_type=zipfile.ZIP_STORED)
            z.writestr("META-INF/container.xml", container)
            z.writestr("score.musicxml", xml)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(xml)


def save_musicxml(score: Score, path: str) -> None:
    xml = export_xml(score)
    if path.lower().endswith(".mxl"):
        container = ('<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
                     '<rootfile full-path="score.musicxml" media-type="application/vnd.recordare.musicxml+xml"/>'
                     '</rootfiles></container>')
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mimetype", "application/vnd.recordare.musicxml", compress_type=zipfile.ZIP_STORED)
            z.writestr("META-INF/container.xml", container)
            z.writestr("score.musicxml", xml)
    else:
        with open(path, "w", encoding="utf-8") as f:
            f.write(xml)
