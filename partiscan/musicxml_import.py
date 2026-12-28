"""MusicXML import (partwise, .musicxml/.xml/.mxl) into the internal model.

Used to open the result of an external engine (oemer…) and in the tests."""
from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from fractions import Fraction

from .model import (TYPE_QUARTERS, Clef, Direction, Event, Lyric, Measure, Note, Part, Pitch, Score, StaffGroup, new_id)


def _directions(el) -> list[Direction]:
    """Markings of a <direction> element (dynamics, hairpins, texts)."""
    out = []
    place = el.get("placement") or "below"
    voice = int(el.findtext("voice", "1") or 1)
    snd = el.find("sound")
    bpm = int(float(snd.get("tempo"))) if snd is not None and snd.get("tempo") else 0
    # subito dynamic: <dynamics> and the word "sub." in the same direction
    types = [c for dt in el.findall("direction-type") for c in dt]
    dyn_i = [i for i, c in enumerate(types) if c.tag == "dynamics"]
    sub_i = [i for i, c in enumerate(types) if c.tag == "words" and
             (c.text or "").strip().lower().rstrip(".") in ("sub", "subito")]
    sub_pos = ""
    if dyn_i and sub_i:
        sub_pos = "before" if sub_i[0] < dyn_i[0] else "after"
    for dt in el.findall("direction-type"):
        for c in dt:
            if c.tag == "dynamics":
                for dyn in c:
                    v = (dyn.text or "").strip() if dyn.tag == "other-dynamics" else dyn.tag
                    if v:
                        if sub_pos == "after":
                            v = f"{v} sub."
                        elif sub_pos == "before":
                            v = f"sub. {v}"
                        out.append(Direction(kind="dynamic", value=v, placement=place, voice=voice))
            elif c.tag == "words" and sub_pos and (c.text or "").strip().lower().rstrip(".") in ("sub", "subito"):
                continue
            elif c.tag == "wedge" and c.get("type") in ("crescendo", "diminuendo", "stop"):
                out.append(Direction(kind="wedge", value=c.get("type"), placement=place, voice=voice))
            elif c.tag == "words" and (c.text or "").strip():
                out.append(_classify_words(c.text.strip(), place, voice, bpm))
    return out


def _merge_subito(m: Measure) -> None:
    """"sub." written next to a dynamic (separate direction): a single dynamic "p sub." (or
    "sub. p")."""
    dyns = [d for d in m.directions if d.kind == "dynamic" and "sub" not in d.value]
    for k, d in enumerate(list(m.directions)):
        if d.kind not in ("text", "technique", "dyntext") or d.value.strip().lower().rstrip(".") not in ("sub", "subito"):
            continue
        same = [x for x in dyns if x.event_id == d.event_id]
        if not same:
            continue
        dyn = same[0]
        before = m.directions.index(d) < m.directions.index(dyn)
        dyn.value = f"sub. {dyn.value}" if before else f"{dyn.value} sub."
        m.directions.remove(d)
        dyns.remove(dyn)


def _classify_words(text: str, place: str, voice: int, bpm: int) -> Direction:
    from .dictionaries import match_term
    for cat, kind in (("tempos", "tempo"), ("dynamic_words", "dyntext"), ("techniques", "technique")):
        it = match_term(text, cat, whole=True)
        if it is not None:
            d = Direction(kind=kind, value=text, placement=place, voice=voice)
            if kind == "tempo":
                d.tempo_type = it.get("type", "") if isinstance(it, dict) else ""
                d.bpm = bpm or (it.get("bpm", 0) if isinstance(it, dict) else 0)
            return d
    return Direction(kind="text", value=text, placement=place, voice=voice)


def _read(path: str) -> str:
    if path.lower().endswith(".mxl"):
        with zipfile.ZipFile(path) as z:
            root = None
            if "META-INF/container.xml" in z.namelist():
                c = ET.fromstring(z.read("META-INF/container.xml"))
                rf = c.find(".//rootfile")
                if rf is not None:
                    root = rf.get("full-path")
            if root is None:
                root = next(n for n in z.namelist() if n.endswith((".xml", ".musicxml")) and "META-INF" not in n)
            return z.read(root).decode("utf-8")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _type_from_duration(q: Fraction):
    for t, base in TYPE_QUARTERS.items():
        for dots in (0, 1, 2):
            if base * (2 - Fraction(1, 2 ** dots)) == q:
                return t, dots
    return "quarter", 0


def _el_staff(el) -> int:
    try:
        return max(1, int((el.findtext("staff") or "1").strip()))
    except ValueError:
        return 1


def _split_staves(root) -> None:
    """Part with several staves (piano from Dorico, MuseScore, HOMR…): one part per staff,
    joined by a brace, the way PartiScan reads them."""
    import copy
    pl = root.find("part-list")
    for pel in list(root.findall("part")):
        try:
            n = max(int(t.text) for t in pel.iter("staves") if (t.text or "").strip().isdigit())
        except ValueError:
            continue
        if n < 2:
            continue
        pid = pel.get("id")
        ids = [pid] + [f"{pid}-{k}" for k in range(2, n + 1)]
        # voices of each staff, renumbered 1, 2…
        vmap = [dict() for _ in range(n)]
        for note in pel.iter("note"):
            st = min(n, _el_staff(note)) - 1
            v = (note.findtext("voice") or "1").strip()
            vmap[st].setdefault(v, str(len(vmap[st]) + 1))
        news = [ET.Element("part", {"id": i}) for i in ids]
        for mel in pel.findall("measure"):
            ms = [ET.SubElement(news[k], "measure", dict(mel.attrib)) for k in range(n)]
            has_note = [False] * n
            pos, cursor = 0, [0] * n  # position (divisions) of the original stream and of each staff

            def dur_of(el):
                try:
                    return int(float(el.findtext("duration", "0") or 0))
                except ValueError:
                    return 0
            for child in mel:
                tag = child.tag
                if tag in ("backup", "forward"):
                    pos = max(0, pos - dur_of(child)) if tag == "backup" else pos + dur_of(child)
                    continue
                if tag == "note" and child.find("chord") is None and child.find("grace") is None:
                    st = min(n, _el_staff(child)) - 1
                    if cursor[st] != pos:
                        mv = ET.SubElement(ms[st], "forward" if pos > cursor[st] else "backup")
                        ET.SubElement(mv, "duration").text = str(abs(pos - cursor[st]))
                    pos += dur_of(child)
                    cursor[st] = pos
                if tag in ("note", "direction"):
                    st = min(n, _el_staff(child)) - 1
                    c = copy.deepcopy(child)
                    for x in c.findall("staff"):
                        c.remove(x)
                    v = c.find("voice")
                    if v is not None:
                        v.text = vmap[st].get((v.text or "1").strip(), v.text)
                    ms[st].append(c)
                    has_note[st] |= tag == "note"
                elif tag == "attributes":
                    for k in range(n):
                        c = copy.deepcopy(child)
                        for x in list(c):
                            if x.tag in ("staves", "part-symbol"):
                                c.remove(x)
                            elif x.tag in ("clef", "staff-details", "key", "time") and x.get("number"):
                                if x.get("number") != str(k + 1):
                                    c.remove(x)
                                else:
                                    del x.attrib["number"]
                            elif x.tag in ("clef", "staff-details") and k > 0:
                                c.remove(x)  # no number: 1st staff
                        ms[k].append(c)
                elif tag in ("barline", "print"):
                    for k in range(n):
                        ms[k].append(copy.deepcopy(child))
                else:
                    ms[0].append(copy.deepcopy(child))
            for k in range(1, n):
                if not has_note[k]:
                    ET.SubElement(ms[k], "forward")  # empty measure: whole-measure rest
        idx = list(root).index(pel)
        root.remove(pel)
        for k, el in enumerate(news):
            root.insert(idx + k, el)
        if pl is not None:
            sp = next((x for x in pl.findall("score-part") if x.get("id") == pid), None)
            if sp is not None:
                at = list(pl).index(sp)
                name = (sp.findtext("part-name") or pid).strip()
                g = ET.Element("part-group", {"type": "start", "number": f"ps{pid}"})
                ET.SubElement(g, "group-symbol").text = "brace"
                ET.SubElement(g, "group-barline").text = "yes"
                pl.insert(at, g)
                for k in range(1, n):
                    e2 = ET.Element("score-part", {"id": ids[k]})
                    ET.SubElement(e2, "part-name").text = name
                    pl.insert(at + 1 + k, e2)
                pl.insert(at + 1 + n, ET.Element("part-group", {"type": "stop", "number": f"ps{pid}"}))


def parse_musicxml(text: str) -> Score:
    root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    if root.tag == "score-timewise":
        raise ValueError("Le format MusicXML « timewise » n'est pas pris en charge.")
    _split_staves(root)
    s = Score()
    s.title = (root.findtext("work/work-title") or root.findtext("movement-title") or "").strip()
    for c in root.findall("identification/creator"):
        if c.get("type") == "composer":
            s.composer = (c.text or "").strip()
        elif c.get("type") == "lyricist":
            s.lyricist = (c.text or "").strip()
    names = {}
    for sp in root.findall("part-list/score-part"):
        names[sp.get("id")] = (sp.findtext("part-name") or sp.get("id")).strip()
    # staff groups (part-group start … stop around the score-parts)
    open_groups: dict[str, dict] = {}
    last_pid = None
    pl = root.find("part-list")
    for el in (list(pl) if pl is not None else []):
        if el.tag == "score-part":
            last_pid = el.get("id")
            for g in open_groups.values():
                g.setdefault("first", last_pid)
        elif el.tag == "part-group":
            num = el.get("number", "1")
            if el.get("type") == "start":
                sym = (el.findtext("group-symbol") or "none").strip()
                open_groups[num] = {"symbol": sym if sym in ("bracket", "brace", "square", "line", "none")
                                    else "bracket",
                                    "barline": (el.findtext("group-barline") or "no").strip() in ("yes", "Mensurstrich"),
                                    "name": (el.findtext("group-name") or "").strip()}
            elif el.get("type") == "stop" and num in open_groups:
                g = open_groups.pop(num)
                if g.get("first") and last_pid:
                    s.staff_groups.append(StaffGroup(first=g["first"], last=last_pid, symbol=g["symbol"],
                                                     barline=g["barline"], name=g["name"]))
    for pel in root.findall("part"):
        pid = pel.get("id") or new_id("P")
        part = Part(id=pid, name=names.get(pid, pid))
        divisions = 1
        repeat_state = [0]  # measure repeats (⁒) in progress
        pending: list[Direction] = []  # markings waiting for the next note
        clef_carry = None   # change of clef after the last note of a measure: at the start of the next one
        for mel in pel.findall("measure"):
            m = Measure(number=mel.get("number", str(len(part.measures) + 1)))
            m.clef, clef_carry = clef_carry, None
            clef_mid = None     # change of clef in the middle of the measure: carried by the next chord
            if mel.get("id"):
                m.id = mel.get("id")
            pr = mel.find("print")
            if pr is not None:
                m.new_system = pr.get("new-system") == "yes" or pr.get("new-page") == "yes"
                m.new_page = pr.get("new-page") == "yes"
            last_event: dict[int, Event] = {}
            pos = Fraction(0)          # position courante (noires)
            vend: dict[int, Fraction] = {}  # end of each voice already started

            def gap_rests(voice, q):
                """<forward> gap in a voice (HOMR, absolute positions): equivalent rests."""
                from .musicxml_export import _exact_plain
                for t, d in (_exact_plain(q) or []):
                    m.events.append(Event(kind="rest", voice=voice, duration_type=t, dots=d))
            for child in mel:
                tag = child.tag
                if tag in ("forward", "backup"):
                    q = Fraction(int(float(child.findtext("duration", "0") or 0)), divisions)
                    pos = pos + q if tag == "forward" else max(Fraction(0), pos - q)
                    continue
                if tag == "attributes":
                    d = child.findtext("divisions")
                    if d:
                        divisions = int(float(d))
                    k = child.find("key/fifths")
                    if k is not None:
                        m.key = int(k.text)
                    t = child.find("time")
                    if t is not None and t.find("senza-misura") is not None:
                        from .model import FREE_TIME
                        m.time = FREE_TIME
                    elif t is not None and t.findtext("beats"):
                        try:
                            m.time = (int(t.findtext("beats").split("+")[0]), int(t.findtext("beat-type")))
                        except ValueError:
                            pass
                    rp = child.find("measure-style/measure-repeat")
                    if rp is not None:
                        if rp.get("type") == "start":
                            try:
                                repeat_state[0] = int((rp.text or "1").strip() or 1)
                            except ValueError:
                                repeat_state[0] = 1
                        elif rp.get("type") == "stop":
                            repeat_state[0] = 0
                    mr = child.find("measure-style/multiple-rest")
                    if mr is not None and (mr.text or "").strip().isdigit():
                        m.multi_rest = int(mr.text)
                    tr = child.find("transpose")
                    if tr is not None and not part.measures:
                        oc = int(tr.findtext("octave-change", "0") or 0)
                        part.transpose_chromatic = int(float(tr.findtext("chromatic", "0") or 0)) + 12 * oc
                        part.transpose_diatonic = int(tr.findtext("diatonic", "0") or 0) + 7 * oc
                    sl = child.findtext("staff-details/staff-lines")
                    if sl and sl.strip().isdigit() and not part.measures:
                        part.staff_lines = int(sl)
                    c = child.find("clef")
                    if c is not None:
                        c_ = Clef(c.findtext("sign", "G"), int(c.findtext("line", "2") or 2),
                                  int(c.findtext("clef-octave-change", "0")))
                        if not m.events:
                            m.clef = c_          # before the first note: clef of the measure
                        else:
                            clef_mid = (c_, pos)  # after notes (HOMR: small clef at the end of a measure)
                elif tag == "direction":
                    for dr in _directions(child):
                        if child.get("id"):
                            dr.id = child.get("id") if not pending else dr.id
                        pending.append(dr)
                        m.directions.append(dr)
                elif tag == "barline":
                    end = child.find("ending")
                    if end is not None:
                        if end.get("type") == "start":
                            m.ending = end.get("number", "1")
                        elif end.get("type") in ("stop", "discontinue"):
                            m.ending_end = end.get("type")
                    rep = child.find("repeat")
                    if rep is not None:
                        if rep.get("direction") == "forward":
                            m.repeat_start = True
                        else:
                            m.repeat_end = True
                    elif child.get("location", "right") == "right" and child.find("bar-style") is not None:
                        m.barline_right = child.findtext("bar-style", "regular")
                elif tag == "note":
                    voice = int(child.findtext("voice", "1") or 1)
                    if child.find("chord") is None and child.find("grace") is None:
                        # gap in a started voice (<forward>, HOMR): rests
                        if voice in vend and pos > vend[voice]:
                            gap_rests(voice, pos - vend[voice])
                        elif vend and voice not in vend and pos > 0:
                            # voice that starts later than the others: hidden rests before it (and before
                            # its grace notes), otherwise it would go back to the start of the measure
                            k0 = len(m.events)
                            lead = [x for x in m.events if x.voice == voice]   # grace notes only
                            gap_rests(voice, pos)
                            for x in m.events[k0:]:
                                x.hidden = True
                            if lead and len(m.events) > k0:
                                m.events[:] = [x for x in m.events if not any(x is y for y in lead)] + lead
                        pos += Fraction(int(float(child.findtext("duration", "0") or 0)), divisions)
                        vend[voice] = pos
                    is_chord = child.find("chord") is not None
                    grace = child.find("grace") is not None
                    rest = child.find("rest")
                    dur = Fraction(int(float(child.findtext("duration", "0") or 0)), divisions)
                    ntype = child.findtext("type")
                    dots = len(child.findall("dot"))
                    tm = child.find("time-modification")
                    tuplet = None
                    if tm is not None:
                        tuplet = (int(tm.findtext("actual-notes", "3")), int(tm.findtext("normal-notes", "2")))
                    if is_chord and voice in last_event and rest is None:
                        ev = last_event[voice]
                    else:
                        ev = Event(kind="rest" if rest is not None else "note", voice=voice, grace=grace)
                        tt = child.find("type")
                        ev.cue = child.find("cue") is not None or (tt is not None and tt.get("size") == "cue")
                        if grace:
                            ev.grace_slash = child.find("grace").get("slash") == "yes"
                        nh = (child.findtext("notehead") or "").strip()
                        if nh in ("x", "diamond", "square", "triangle", "slash", "cross"):
                            ev.notehead = "x" if nh == "cross" else nh
                        for gl in child.findall("notations/glissando") + child.findall("notations/slide"):
                            if gl.get("type") == "start":
                                ev.gliss_start += 1
                            elif gl.get("type") == "stop":
                                ev.gliss_stop += 1
                        for ly in child.findall("lyric"):
                            txt = "".join(t.text or "" for t in ly.findall("text"))
                            try:
                                verse = int(ly.get("number", "1"))
                            except ValueError:
                                verse = 1
                            ev.lyrics.append(Lyric(text=txt, verse=verse,
                                                   syllabic=ly.findtext("syllabic", "single") or "single",
                                                   extend=ly.find("extend") is not None))
                        if child.get("id") and rest is not None:
                            ev.id = child.get("id")
                        if ntype:
                            ev.duration_type, ev.dots = ntype, dots
                        else:
                            q = dur * (Fraction(tuplet[0], tuplet[1]) if tuplet else 1)
                            ev.duration_type, ev.dots = _type_from_duration(q)
                        ev.tuplet = tuplet
                        if tuplet:
                            ev.tuplet_base = tm.findtext("normal-type") or ""
                        if tuplet and any(t.get("type") == "start" for t in child.findall("notations/tuplet")):
                            ev.tuplet_start = True
                        if rest is not None and (rest.get("measure") == "yes" or not ntype):
                            ev.measure_rest = True
                        ev.stem = child.findtext("stem") if child.findtext("stem") in ("up", "down") else None
                        b = child.find("beam")
                        if b is not None and b.text in ("begin", "continue", "end"):
                            prev = last_event.get(voice)
                            if b.text != "begin" and prev is not None and prev.beam_group:
                                ev.beam_group = prev.beam_group
                            else:
                                ev.beam_group = new_id("b")
                        arts = child.find("notations/articulations")
                        if arts is not None:
                            ev.staccato = arts.find("staccato") is not None
                            ev.accent = arts.find("accent") is not None
                            ev.marcato = arts.find("strong-accent") is not None
                            ev.staccatissimo = arts.find("staccatissimo") is not None
                            ev.tenuto = arts.find("tenuto") is not None
                        ev.fermata = child.find("notations/fermata") is not None
                        orn = child.find("notations/ornaments")
                        if orn is not None:
                            ev.trill = orn.find("trill-mark") is not None
                            ev.short_trill = orn.find("inverted-mordent") is not None
                            tr = orn.find("tremolo")
                            if tr is not None and tr.get("type") in ("start", "stop"):
                                ev.tremolo_pair = tr.get("type")
                                try:
                                    ev.tremolo = max(1, min(4, int((tr.text or "3").strip())))
                                except ValueError:
                                    ev.tremolo = 3
                            elif tr is not None and tr.get("type", "single") == "single":
                                try:
                                    ev.tremolo = max(1, min(4, int((tr.text or "3").strip())))
                                except ValueError:
                                    ev.tremolo = 3
                        for sl in child.findall("notations/slur"):
                            if sl.get("type") == "start":
                                ev.slur_start += 1
                            elif sl.get("type") == "stop":
                                ev.slur_stop += 1
                        if clef_mid is not None and not grace and pos - dur >= clef_mid[1]:
                            ev.clef, clef_mid = clef_mid[0], None
                        m.events.append(ev)
                        last_event[voice] = ev
                        for dr in pending:
                            dr.event_id = ev.id
                        pending = []
                    if rest is None:
                        p = child.find("pitch")
                        if p is None:  # unpitched
                            p = child.find("unpitched")
                            pitch = Pitch(p.findtext("display-step", "B"), int(p.findtext("display-octave", "4")))
                        else:
                            pitch = Pitch(p.findtext("step"), int(p.findtext("octave")),
                                          int(round(float(p.findtext("alter", "0") or 0))))
                        n = Note(pitch=pitch, accidental=child.findtext("accidental") or None)
                        if child.get("id"):
                            n.id = child.get("id")
                        for tie in child.findall("tie"):
                            if tie.get("type") == "start":
                                n.tie_start = True
                            elif tie.get("type") == "stop":
                                n.tie_stop = True
                        ev.notes.append(n)
            if pending:  # markings after the last note: attached to it
                lastv = [e for e in m.events if not e.grace]
                for dr in pending:
                    if lastv:
                        dr.event_id, dr.after = lastv[-1].id, True
                pending = []
            if not m.events and mel.find("forward") is not None:
                # empty measure filled by <forward> (Dorico, multi-measure rests): whole-measure rest
                m.events.append(Event(kind="rest", duration_type="whole", measure_rest=True))
            clef_carry = clef_mid[0] if clef_mid is not None else None
            m.repeat_bars = repeat_state[0]
            _merge_subito(m)
            part.measures.append(m)
        if part.staff_lines == 1:
            # single line written as the bottom line (E4): internally, the middle line
            for m_ in part.measures:
                for e_ in m_.events:
                    for n_ in e_.notes:
                        n_.pitch = Pitch.from_diatonic(n_.pitch.diatonic() + 4)
        s.parts.append(part)
        # file without <accidental> (HOMR, some software): displayed accidentals deduced from the pitches,
        # otherwise a natural would be lost at the first recomputation
        from .model import infer_accidentals
        for mi in range(len(part.measures)):
            try:
                infer_accidentals(s, part, mi)
            except Exception:  # noqa: BLE001
                pass
    return s


def load_musicxml(path: str) -> Score:
    return parse_musicxml(_read(path))
