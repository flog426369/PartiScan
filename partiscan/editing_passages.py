"""Editing operations on passages: selection of several measures, copy-paste, note repeat
(R), adjustment of hairpins and slurs, selection filter (in the manner of Dorico).

Mixed into the Editor class (editing.py)."""
from __future__ import annotations

import copy
from fractions import Fraction

from .model import Event, Measure, new_id, renumber, respell_measure

_REST_TYPES = [("whole", Fraction(4)), ("half", Fraction(2)), ("quarter", Fraction(1)), ("eighth", Fraction(1, 2)),
               ("16th", Fraction(1, 4)), ("32nd", Fraction(1, 8))]


def rests_for(q: Fraction, voice: int = 1) -> list[Event]:
    """Rests that fill duration q (in quarter notes)."""
    out = []
    q = Fraction(q)
    for t, v in _REST_TYPES:
        while q >= v:
            dotted = v * Fraction(3, 2)
            e = Event(kind="rest", duration_type=t, voice=voice)
            if q >= dotted and t != "whole":
                e.dots = 1
                q -= dotted
            else:
                q -= v
            out.append(e)
    return out


def _fresh(e: Event) -> Event:
    """Independent copy of an event (new ids)."""
    x = copy.deepcopy(e)
    x.id = new_id("r" if x.is_rest else "e")
    x.bbox = None
    x.beam_group = None
    for n in x.notes:
        n.id = new_id("n")
        n.bbox = None
    return x


class PassageOps:
    # ------------------------------------------------------- selected measures
    def select_measures(self, items: list[tuple[int, int]]) -> bool:
        """Selection of measures [(part, measure)]; the first becomes the current selection (for
        operations that act on one measure)."""
        items = [(pi, mi) for pi, mi in items
                 if 0 <= pi < len(self.score.parts) and 0 <= mi < len(self.score.parts[pi].measures)]
        if not items:
            return False
        items = sorted(set(items))
        pi, mi = items[0]
        anchor = getattr(self, "measure_anchor", None)
        self.select(self.score.parts[pi].measures[mi].id)
        self.measure_sel = items
        self.measure_anchor = anchor if anchor in items else items[0]
        return True

    def measure_range_to(self, pi: int, mi: int) -> bool:
        """Shift+click: rectangle of measures between the anchor (selected measure or note) and
        measure (pi, mi), as in Dorico or MuseScore."""
        a = None
        if self.selected_measures():
            a = getattr(self, "measure_anchor", None) or self.selected_measures()[0]
        else:
            loc = self.locate(self.anchor) if self.anchor else self.locate()
            if loc:
                a = (loc[0], loc[1])
        if a is None:
            return self.select_measures([(pi, mi)])
        p0, p1 = sorted((a[0], pi))
        m0, m1 = sorted((a[1], mi))
        items = [(p, m) for p in range(p0, p1 + 1) for m in range(m0, m1 + 1)]
        self.measure_anchor = a
        ok = self.select_measures(items)
        self.measure_anchor = a
        return ok

    def selected_measures(self) -> list[tuple[int, int]]:
        sel = getattr(self, "measure_sel", None) or []
        if not sel:
            return []
        loc = self.locate()
        if not loc or loc[2] is not None or (loc[0], loc[1]) not in sel:
            return []  # the current selection is no longer one of these measures
        return [(pi, mi) for pi, mi in sel
                if 0 <= pi < len(self.score.parts) and 0 <= mi < len(self.score.parts[pi].measures)]

    def toggle_measure(self, pi: int, mi: int) -> bool:
        cur = self.selected_measures()
        if (pi, mi) in cur:
            cur = [x for x in cur if x != (pi, mi)]
            return self.select_measures(cur) if cur else (self.select(None) or True)
        return self.select_measures(cur + [(pi, mi)])

    def extend_measures(self, direction: int) -> bool:
        """Shift+← → with measures selected: adds the neighbouring measure."""
        cur = self.selected_measures()
        if not cur:
            return False
        pi = cur[0][0]
        mis = [mi for p, mi in cur if p == pi]
        nxt = (max(mis) + 1) if direction > 0 else (min(mis) - 1)
        if not (0 <= nxt < len(self.score.parts[pi].measures)):
            return False
        return self.select_measures(cur + [(pi, nxt)])

    def clear_measures(self) -> bool:
        """Clears the selected measures (whole-measure rests)."""
        cur = self.selected_measures()
        if not cur:
            return False
        self._snapshot("Mesures vidées")
        for pi, mi in cur:
            m = self.score.parts[pi].measures[mi]
            m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
            m.directions = []
            m.multi_rest = 0
            m.repeat_bars = 0
        return True

    def toggle_line_break(self) -> bool:
        """Line break (new system) before the 1st selected measure (or that of the note): added if
        there is none, removed otherwise (a page break too)."""
        cur = sorted(self.selected_measures())
        if not cur:
            loc = self.current()
            if loc:
                cur = [(loc[0], loc[1])]
        if not cur or cur[0][1] == 0:
            return False
        mi = cur[0][1]
        parts = [p for p in self.score.parts if mi < len(p.measures)]
        on = not any(p.measures[mi].new_system or p.measures[mi].new_page for p in parts)
        self._snapshot("Saut de ligne" if on else "Saut de ligne retiré")
        for p in parts:
            p.measures[mi].new_system = on
            if not on:
                p.measures[mi].new_page = False
        self.last_message = (f"Saut de ligne {'posé' if on else 'retiré'} avant la mesure "
                             f"{parts[0].measures[mi].number}.")
        return True

    def set_measure_repeat(self, n: int) -> bool:
        """Selected measures: measure repeat sign (n = 1 or 2 measures); the content is copied
        from the previous measures. n = 0: removes the sign (the notes stay written)."""
        from .model import _fresh_copy
        cur = sorted(self.selected_measures())
        if not cur:
            loc = self.current()   # a selected note: its measure
            if loc:
                cur = [(loc[0], loc[1])]
        if not cur or any(n and mi < n for _, mi in cur):
            return False
        self._snapshot("Mesure répétée" if n else "Signe de mesure répétée retiré")
        for pi, mi in cur:
            m = self.score.parts[pi].measures[mi]
            m.repeat_bars = n
            if n:
                src = self.score.parts[pi].measures[mi - n]
                m.events = [_fresh_copy(e) for e in src.events]
                m.multi_rest = 0
        return True

    def delete_measures(self) -> bool:
        """Deletes the selected measures (in all parts, to keep the measures aligned)."""
        cur = self.selected_measures()
        if not cur:
            return False
        idx = sorted({mi for _, mi in cur}, reverse=True)
        self._snapshot("Mesures supprimées")
        for p in self.score.parts:
            for mi in idx:
                if mi < len(p.measures) and len(p.measures) > 1:
                    old = p.measures.pop(mi)
                    if mi == 0 and p.measures:
                        f = p.measures[0]
                        f.clef = f.clef or old.clef
                        f.key = f.key if f.key is not None else old.key
                        f.time = f.time or old.time
        renumber(self.score)
        self.measure_sel = []
        pi = cur[0][0]
        part = self.score.parts[pi]
        k = min(min(idx), len(part.measures) - 1)
        self.select(part.measures[k].id if part.measures else None)
        return True

    def transpose_selection(self, steps: int, semitones: int) -> bool:
        """Transposes the selection: selected measures, otherwise the selected notes (chords)."""
        from .editing import display_accidentals
        from .model import STEP_SEMITONES, Pitch
        if self.selected_measures():
            return self.transpose_measures(steps, semitones)
        targets, seen = [], set()
        for eid in self.selected_ids() or ([self.selection] if self.selection else []):
            loc = self.locate(eid)
            if not loc or loc[2] is None:
                continue
            pi, mi, e, n = loc[:4]
            notes = [n] if (n is not None and getattr(n, "id", None) == eid) else list(e.notes)
            for x in notes:
                if id(x) not in seen:
                    seen.add(id(x))
                    targets.append((pi, mi, x))
        if not targets:
            return False
        self._snapshot("Transposition de la sélection")
        for _, _, n in targets:
            old = n.pitch.midi()
            np_ = Pitch.from_diatonic(n.pitch.diatonic() + steps)
            np_.alter = max(-2, min(2, old + semitones - (12 * (np_.octave + 1) + STEP_SEMITONES[np_.step])))
            n.pitch = np_
        for pi, mi in sorted({(pi, mi) for pi, mi, _ in targets}):
            display_accidentals(self.score, self.score.parts[pi], mi)
        return True

    def transpose_measures(self, steps: int, semitones: int) -> bool:
        from .editing import display_accidentals
        from .model import STEP_SEMITONES, Pitch
        cur = self.selected_measures()
        if not cur:
            return False
        self._snapshot("Transposition des mesures")
        for pi, mi in cur:
            p = self.score.parts[pi]
            for e in p.measures[mi].events:
                for n in e.notes:
                    old = n.pitch.midi()
                    np_ = Pitch.from_diatonic(n.pitch.diatonic() + steps)
                    np_.alter = max(-2, min(2, old + semitones - (12 * (np_.octave + 1) + STEP_SEMITONES[np_.step])))
                    n.pitch = np_
            display_accidentals(self.score, p, mi)
        return True

    # ------------------------------------------------------------ presse-papiers
    def copy_selection(self) -> str:
        """Copy: selected measures, otherwise selected notes and rests (with the dynamics and texts
        attached to them). Returns a description."""
        cur = self.selected_measures()
        if cur:
            rows: dict[int, list] = {}
            for pi, mi in cur:
                rows.setdefault(pi, []).append(copy.deepcopy(self.score.parts[pi].measures[mi]))
            self.clip = {"kind": "measures", "rows": [rows[k] for k in sorted(rows)]}
            n = max(len(r) for r in rows.values())
            return f"{n} mesure(s) copiée(s)"
        ids = self.selected_ids() or ([self.selection] if self.selection else [])
        evs, dirs = [], []
        for eid in ids:
            loc = self.locate(eid)
            if not loc or loc[2] is None:
                continue
            e = loc[2]
            if any(e is x for x in evs):
                continue
            evs.append(e)
            dirs += [(e.id, copy.deepcopy(d)) for _, d in self.attached_directions(e)]
        if not evs:
            return ""
        self.clip = {"kind": "events", "events": [copy.deepcopy(e) for e in evs], "dirs": dirs}
        return f"{len(evs)} élément(s) copié(s)"

    def can_paste(self) -> bool:
        return bool(getattr(self, "clip", None))

    def paste(self) -> bool:
        clip = getattr(self, "clip", None)
        loc = self.current()
        if not clip or not loc:
            return False
        import os as _os
        dest = self.selected_measures()
        if len(dest) > 1 and not _os.environ.get("PS_NOPASTEFILL"):
            # several measures selected (like Dorico): the copied passage is repeated to fill the whole
            # selection
            return self._paste_fill(clip, dest)
        if clip["kind"] == "measures":
            return self._paste_measures(loc[0], loc[1], clip["rows"])
        if loc[2] is None:
            m = self.score.parts[loc[0]].measures[loc[1]]
            if not m.events:
                return False
            target = m.events[0]
        else:
            target = loc[2]
        return self._paste_events(loc[0], target, clip)

    def _paste_fill(self, clip, dest) -> bool:
        """Paste over several selected measures: copied measures repeated over the whole width of
        the selection, for each selected staff (a single copied staff: pasted on each one); copied
        notes: pasted at the start of each selected measure."""
        parts = sorted({pi for pi, _ in dest})
        cols = sorted({mi for _, mi in dest})
        if clip["kind"] == "measures":
            rows = clip["rows"]
            if not rows or not any(rows):
                return False
            self._snapshot("Coller des mesures")
            snap = self._snapshot
            self._snapshot = lambda *_a, **_k: None   # (a single undo for the whole paste)
            try:
                for k, pi in enumerate(parts):
                    row = rows[k % len(rows)] if len(rows) > 1 else rows[0]
                    if not row:
                        continue
                    for j, mi in enumerate(range(cols[0], cols[-1] + 1)):
                        if (pi, mi) not in dest:
                            continue
                        self._paste_measures(pi, mi, [[row[j % len(row)]]])
            finally:
                self._snapshot = snap
            return True
        done = False
        self._snapshot("Coller")
        snap = self._snapshot
        self._snapshot = lambda *_a, **_k: None
        try:
            for pi, mi in sorted(dest):
                m = self.score.parts[pi].measures[mi]
                if not m.events:
                    continue
                v0 = clip["events"][0].voice if clip.get("events") else 1
                target = next((e for e in m.events if e.voice == v0), m.events[0])
                done = self._paste_events(pi, target, clip) or done
        finally:
            self._snapshot = snap
        return done

    def _paste_measures(self, pi: int, mi: int, rows) -> bool:
        self._snapshot("Coller des mesures")
        for k, row in enumerate(rows):
            p_i = pi + k
            if p_i >= len(self.score.parts):
                break
            part = self.score.parts[p_i]
            for j, src in enumerate(row):
                t = mi + j
                while t >= len(part.measures):
                    part.measures.append(Measure(events=[Event(kind="rest", duration_type="whole",
                                                               measure_rest=True)]))
                dst = part.measures[t]
                m2 = copy.deepcopy(src)
                mapping = {}
                for e in m2.events:
                    old = e.id
                    e.id = new_id("e")
                    mapping[old] = e.id
                    e.bbox = None
                    for n in e.notes:
                        oldn = n.id
                        n.id = new_id("n")
                        mapping[oldn] = n.id
                        n.bbox = None
                for d in m2.directions:
                    d.id = new_id("d")
                    d.bbox = None
                    d.event_id = mapping.get(d.event_id, d.event_id)
                dst.events = m2.events
                dst.directions = m2.directions
                dst.multi_rest = 0
                rb = getattr(m2, "repeat_bars", 0) or 0
                dst.repeat_bars = rb if t >= rb else 0   # measure repeat sign included
                if dst.repeat_bars:
                    # the sign stands for the measures preceding the destination
                    from .model import _fresh_copy
                    dst.events = [_fresh_copy(e) for e in part.measures[t - rb].events]
        renumber(self.score)
        for p in self.score.parts:
            for k in range(len(p.measures)):
                respell_measure(self.score, p, k)
        return True

    def _paste_events(self, pi: int, target: Event, clip) -> bool:
        part = self.score.parts[pi]
        voice = target.voice
        seq = [(mi, e) for mi, m in enumerate(part.measures) for e in m.events if e.voice == voice]
        start = next((i for i, (_, e) in enumerate(seq) if e is target), None)
        if start is None:
            return False
        src = [_fresh(e) for e in clip["events"]]
        idmap = {}
        for old, new in zip(clip["events"], src):
            idmap[old.id] = new.id
            for on, nn in zip(old.notes, new.notes):
                idmap[on.id] = nn.id
        for e in src:
            e.voice = voice
            e.measure_rest = False
        total = sum((e.quarters() for e in src), Fraction(0))
        # replaced events: from the target, until the pasted duration is covered
        consumed, acc = [], Fraction(0)
        for mi, e in seq[start:]:
            if acc >= total:
                break
            q = self.score.expected_quarters(part, mi) if e.measure_rest else e.quarters()
            consumed.append((mi, e, q))
            acc += q
        self._snapshot("Coller")
        filler = rests_for(acc - total, voice) if acc > total else []
        stream = src + filler
        # capacity of each touched measure = duration of the replaced events
        by_measure: dict[int, list] = {}
        for mi, e, q in consumed:
            by_measure.setdefault(mi, []).append((e, q))
        mis = sorted(by_measure)
        k = 0
        for j, mi in enumerate(mis):
            m = part.measures[mi]
            cap = sum((q for _, q in by_measure[mi]), Fraction(0))
            first = by_measure[mi][0][0]
            pos = m.events.index(first)
            for e, _ in by_measure[mi]:
                m.events.remove(e)
            placed, used = [], Fraction(0)
            while k < len(stream):
                q = stream[k].quarters()
                if used + q <= cap or (j == len(mis) - 1) or used == 0:
                    placed.append(stream[k])
                    used += q
                    k += 1
                    if used >= cap and j < len(mis) - 1:
                        break
                else:
                    break
            if used < cap and j < len(mis) - 1:
                placed += rests_for(cap - used, voice)
            m.events[pos:pos] = placed
        # attached dynamics and texts
        for old_eid, d in clip.get("dirs", []):
            new_eid = idmap.get(old_eid)
            if not new_eid:
                continue
            loc = self.score.find(new_eid)
            if not loc:
                continue
            d.id = new_id("d")
            d.bbox = None
            d.event_id = new_eid
            part.measures[loc[1]].directions.append(d)
        if src:
            self.select(src[0].element_ids()[0])
            self.extra = [e.element_ids()[0] for e in src[1:]]
        for mi in mis:
            respell_measure(self.score, part, mi)
        return True

    # ----------------------------------------------------------------- R key
    def repeat_event(self) -> bool:
        """Repeats the selected note (or chord, rest) right after it."""
        loc = self._event_of_selection()
        if not loc:
            return False
        pi, mi, e, _ = loc
        m = self.score.parts[pi].measures[mi]
        self._snapshot("Répéter")
        x = _fresh(e)
        x.slur_start = x.slur_stop = 0
        x.measure_rest = False
        x.multi_rest = 0
        for n in x.notes:
            n.tie_start = n.tie_stop = False
            n.accidental = None
        m.events.insert(m.events.index(e) + 1, x)
        self.select(x.element_ids()[0])
        respell_measure(self.score, self.score.parts[pi], mi)
        return True

    # --------------------------------------------- hairpins and slurs: adjustment
    def _wedge_pair(self):
        """(start measure, start direction, end measure, end direction) of the selected hairpin."""
        sd = self.selected_direction()
        if sd is None or sd[2].kind != "wedge":
            return None
        pi, mi, start = sd
        part = self.score.parts[pi]
        if start.value == "stop":
            return None
        seq = [(k, d) for k, m in enumerate(part.measures) for d in m.directions if d.kind == "wedge"]
        idx = next(i for i, (_, d) in enumerate(seq) if d is start)
        for k, d in seq[idx + 1:]:
            if d.value == "stop":
                return pi, mi, start, k, d
            break
        return None

    def _event_seq(self, pi: int, voice: int):
        return [(mi, e) for mi, m in enumerate(self.score.parts[pi].measures) for e in m.events
                if e.voice == voice]

    def shift_spanner(self, delta: int, end: bool = True) -> bool:
        """Lengthens (delta > 0) or shortens (delta < 0) the selected hairpin or slur by one note,
        at the end (end) or at the start."""
        wp = self._wedge_pair()
        if wp is not None:
            pi, ms, start, me, stop = wp
            part = self.score.parts[pi]
            anchor = stop if end else start
            m_of = me if end else ms
            loc = self.score.find(anchor.event_id) if anchor.event_id else None
            if not loc or loc[2] is None:
                return False
            seq = self._event_seq(pi, loc[2].voice)
            i = next(k for k, (_, e) in enumerate(seq) if e is loc[2])
            j = i + (delta if end else -delta)
            other = self.score.find((start if end else stop).event_id)
            oi = next((k for k, (_, e) in enumerate(seq) if other and e is other[2]), None)
            if not (0 <= j < len(seq)) or (oi is not None and (j <= oi if end else j >= oi)):
                return False
            self._snapshot("Soufflet")
            nmi, ne = seq[j]
            part.measures[m_of].directions.remove(anchor)
            anchor.event_id = ne.id
            part.measures[nmi].directions.append(anchor)
            self.select(start.id)
            return True
        sp = self.selected_spanner()
        if sp is None or sp[0] != "slur":
            return False
        _, la, lb = sp
        pi = la[0]
        seq = self._event_seq(pi, la[2].voice)
        ia = next(k for k, (_, e) in enumerate(seq) if e is la[2])
        ib = next(k for k, (_, e) in enumerate(seq) if e is lb[2])
        if end:
            jb = ib + delta
            if not (ia < jb < len(seq)):
                return False
            self._snapshot("Liaison")
            lb[2].slur_stop -= 1
            seq[jb][1].slur_stop += 1
            ib = jb
        else:
            ja = ia - delta
            if not (0 <= ja < ib):
                return False
            self._snapshot("Liaison")
            la[2].slur_start -= 1
            seq[ja][1].slur_start += 1
            ia = ja
        a, b = seq[ia][1], seq[ib][1]
        self.select(f"slur:{a.element_ids()[0]}:{b.element_ids()[0]}")
        return True

    def move_spanner_end(self, which: str, element_id: str) -> bool:
        """Handle moved: the start ("start") or the end ("end") of the selected hairpin or slur
        goes onto the given element."""
        target = self.locate(element_id)
        if not target or target[2] is None:
            return False
        wp = self._wedge_pair()
        if wp is not None:
            pi, ms, start, me, stop = wp
            seq = self._event_seq(pi, target[2].voice)
            a = self.score.find(start.event_id)
            b = self.score.find(stop.event_id)
            pos = {id(e): k for k, (_, e) in enumerate(seq)}
            if target[0] != pi or id(target[2]) not in pos:
                return False
            t = pos[id(target[2])]
            if which == "end" and a and id(a[2]) in pos and t <= pos[id(a[2])]:
                return False
            if which == "start" and b and id(b[2]) in pos and t >= pos[id(b[2])]:
                return False
            self._snapshot("Soufflet")
            d, mo = (stop, me) if which == "end" else (start, ms)
            self.score.parts[pi].measures[mo].directions.remove(d)
            d.event_id = target[2].id
            self.score.parts[pi].measures[target[1]].directions.append(d)
            self.select(start.id)
            return True
        sp = self.selected_spanner()
        if sp is None or sp[0] != "slur":
            return False
        _, la, lb = sp
        seq = self._event_seq(la[0], la[2].voice)
        pos = {id(e): k for k, (_, e) in enumerate(seq)}
        if target[0] != la[0] or id(target[2]) not in pos:
            return False
        t = pos[id(target[2])]
        if which == "end":
            if t <= pos[id(la[2])]:
                return False
            self._snapshot("Liaison")
            lb[2].slur_stop -= 1
            target[2].slur_stop += 1
            a, b = la[2], target[2]
        else:
            if t >= pos[id(lb[2])]:
                return False
            self._snapshot("Liaison")
            la[2].slur_start -= 1
            target[2].slur_start += 1
            a, b = target[2], lb[2]
        self.select(f"slur:{a.element_ids()[0]}:{b.element_ids()[0]}")
        return True

    # ---------------------------------------------------------------- voix
    def swap_voices(self) -> bool:
        """Swaps the two voices of the selection (passage or measures): the upper voice becomes the
        lower one and vice versa. Refused if the selection does not contain exactly two voices."""
        evs = self._range_events()
        voices = sorted({e.voice for _, _, e in evs})
        if len(voices) < 2:
            # a selected note: its whole measure
            loc = self.current()
            if loc and loc[2] is not None:
                evs = [(loc[0], loc[1], x) for x in self.score.parts[loc[0]].measures[loc[1]].events]
                voices = sorted({e.voice for _, _, e in evs})
        if len(voices) != 2:
            return False
        a, b = voices
        self._snapshot("Voix inversées")
        touched = {}
        for pi, mi, e in evs:
            e.voice = b if e.voice == a else a
            touched.setdefault(pi, set()).add(mi)
        for pi, mis in touched.items():
            self._finish(pi, sorted(mis))
        return True

    # ---------------------------------------------------------------- filtre
    def _range_events(self):
        """Events covered by the selection: selected measures, otherwise selected notes and rests.
        [(pi, mi, event)]"""
        out = []
        cur = self.selected_measures()
        if cur:
            for pi, mi in cur:
                out += [(pi, mi, e) for e in self.score.parts[pi].measures[mi].events]
            return out
        for eid in self.selected_ids():
            loc = self.locate(eid)
            if loc and loc[2] is not None and not any(loc[2] is x for _, _, x in out):
                out.append((loc[0], loc[1], loc[2]))
        return out

    def _slurs_in(self, evs) -> list:
        """Slurs that start in the given events: [(id of the start note, id of the end note)]."""
        starts = {id(e) for _, _, e in evs if e.slur_start}
        out = []
        for pi in sorted({pi for pi, _, _ in evs}):
            for v in {e.voice for m in self.score.parts[pi].measures for e in m.events}:
                stack = []
                for _, e in self._event_seq(pi, v):
                    for _ in range(e.slur_stop):
                        if stack:
                            a = stack.pop()
                            if id(a) in starts:
                                out.append((a.element_ids()[0], e.element_ids()[0]))
                    stack += [e] * e.slur_start
        return out

    def filter_select(self, what: str) -> int:
        """Keeps only the notes ("notes"), rests ("rests") or slurs ("slurs") in the selection.
        Returns the number kept."""
        evs = self._range_events()
        if what == "slurs":
            pairs = self._slurs_in(evs)
            if not pairs:
                return 0
            self.measure_sel = []
            self.select(f"slur:{pairs[0][0]}:{pairs[0][1]}")
            self.slur_multi = pairs  # Delete removes them all
            return len(pairs)
        if what == "breaths":
            # the signs themselves (Delete removes them, without touching the notes)
            ms = []
            for _, _, e in evs:
                for kind in ("breath", "caesura"):
                    if getattr(e, kind, False):
                        ms.append((kind, e.element_ids()[0]))
            self.measure_sel = []
            return self.select_marks(ms)
        if what == "dynamics":
            # the dynamics and hairpins themselves (Delete removes them; a dynamic of the palette
            # replaces them)
            found = self.range_dynamic_ids()
            self.measure_sel = []
            return self.select_directions(found)
        if what == "mrepeat":
            # measure repeats (⁒): selected as measures (Delete or "Clear": rests)
            items = [(pi, mi) for pi, mi in self._covered_measures()
                     if self.score.parts[pi].measures[mi].repeat_bars]
            if not items:
                return 0
            self.measure_sel = []
            self.select_measures(items)
            return len(items)
        marks = {"articulations": _has_artic, "breaths": lambda e: e.breath or e.caesura,
                 "fermatas": lambda e: e.fermata, "grace": lambda e: e.grace, "cues": lambda e: e.cue}
        if what.startswith("voice"):
            v = int(what[5:])
            marks[what] = lambda e, v=v: e.voice == v
        if what in marks:
            keep = [e for _, _, e in evs if marks[what](e)]
        else:
            keep = [e for _, _, e in evs if (not e.is_rest if what == "notes" else e.is_rest and not e.measure_rest)]
        if not keep:
            return 0
        ids = [e.element_ids()[0] for e in keep]
        self.measure_sel = []
        self.selection = ids[0]
        self.extra = ids[1:]
        self.anchor = ids[0]
        return len(ids)

    def range_dynamic_ids(self) -> list:
        """Dynamics and hairpins (their start) of the selection: identifiers."""
        evs = self._range_events()
        ids_ = {e.id for _, _, e in evs}
        found, seen = [], set()
        for pi, mi, e in evs:
            for d in self.score.parts[pi].measures[mi].directions:
                if d.kind in ("dynamic", "wedge") and d.value != "stop" and \
                        (d.event_id in ids_ or d.event_id is None) and d.id not in seen:
                    seen.add(d.id)
                    found.append(d.id)
        return found

    def _covered_measures(self) -> list:
        """Measures covered by the selection (measures, or those of the chosen notes)."""
        cur = self.selected_measures()
        if cur:
            return sorted(cur)
        return sorted({(pi, mi) for pi, mi, _ in self._range_events()})

    def filter_count(self, what: str) -> int:
        evs = self._range_events()
        ids = {e.id for _, _, e in evs}
        if what.startswith("voice"):
            v = int(what[5:])
            return sum(1 for _, _, e in evs if e.voice == v)
        if what == "grace":
            return sum(1 for _, _, e in evs if e.grace)
        if what == "cues":
            return sum(1 for _, _, e in evs if e.cue)
        if what == "mrepeat":
            return sum(1 for pi, mi in self._covered_measures() if self.score.parts[pi].measures[mi].repeat_bars)
        if what == "notes":
            return sum(1 for _, _, e in evs if not e.is_rest)
        if what == "rests":
            return sum(1 for _, _, e in evs if e.is_rest)
        if what == "slurs":
            return sum(e.slur_start for _, _, e in evs)
        if what == "tuplets":
            return sum(1 for _, _, e in evs if e.tuplet)
        if what == "articulations":
            return sum(1 for _, _, e in evs if _has_artic(e))
        if what == "breaths":
            return sum(1 for _, _, e in evs if e.breath or e.caesura)
        if what == "fermatas":
            return sum(1 for _, _, e in evs if e.fermata)
        kinds = {"dynamics": ("dynamic", "wedge"), "texts": ("text", "technique", "dyntext"), "tempos": ("tempo",)}[what]
        n = 0
        seen = set()
        for pi, mi, e in evs:
            for d in self.score.parts[pi].measures[mi].directions:
                if d.kind in kinds and (d.event_id in ids or d.event_id is None) and id(d) not in seen:
                    seen.add(id(d))
                    n += 1
        return n

    def filter_delete(self, what: str) -> int:
        """Deletes, within the selection, the elements of a category: "notes" (become rests),
        "slurs", "tuplets", "articulations", "dynamics" (dynamics and hairpins), "texts",
        "tempos"."""
        evs = self._range_events()
        n = self.filter_count(what)
        if not n:
            return 0
        self._snapshot("Filtre : suppression")
        ids = {e.id for _, _, e in evs}
        if what == "notes":
            for _, _, e in evs:
                if not e.is_rest:
                    e.kind, e.notes = "rest", []
        elif what == "rests":
            pass
        elif what == "mrepeat":
            # measure repeats → whole-measure rests
            for pi, mi in self._covered_measures():
                m = self.score.parts[pi].measures[mi]
                if m.repeat_bars:
                    m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
                    m.directions = []
                    m.repeat_bars = 0
        elif what.startswith("voice") or what in ("grace", "cues"):
            if what.startswith("voice"):
                v = int(what[5:])
                hit = lambda e: e.voice == v  # noqa: E731
            else:
                hit = (lambda e: e.grace) if what == "grace" else (lambda e: e.cue)  # noqa: E731
            touched = {}
            for pi, mi, e in evs:
                if not hit(e):
                    continue
                m = self.score.parts[pi].measures[mi]
                if e.grace or (what.startswith("voice") and v > 1):
                    # grace note, or secondary voice: removed (it does not count in the measure)
                    m.events = [x for x in m.events if x is not e]
                    m.directions = [d for d in m.directions if d.event_id != e.id]
                else:
                    # cue, voice 1: rests of the same duration
                    e.kind, e.notes, e.cue = "rest", [], False
                touched.setdefault(pi, set()).add(mi)
            for pi, mis in touched.items():
                for mi in mis:
                    m = self.score.parts[pi].measures[mi]
                    if not m.events:
                        m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
        elif what == "slurs":
            touched = {pi for pi, _, _ in evs}
            for _, _, e in evs:
                e.slur_start = 0
            # fins orphelines
            for pi in touched:
                for v in {e.voice for _, m in enumerate(self.score.parts[pi].measures) for e in m.events}:
                    depth = 0
                    for _, e in self._event_seq(pi, v):
                        depth += e.slur_start
                        k = min(e.slur_stop, depth)
                        e.slur_stop = k
                        depth -= k
        elif what == "tuplets":
            for _, _, e in evs:
                e.tuplet = None
        elif what == "articulations":
            for _, _, e in evs:
                e.staccato = e.accent = e.tenuto = e.marcato = e.staccatissimo = False
        elif what == "breaths":
            for _, _, e in evs:
                e.breath = e.caesura = False
        elif what == "fermatas":
            for _, _, e in evs:
                e.fermata = False
        else:
            kinds = {"dynamics": ("dynamic", "wedge"), "texts": ("text", "technique", "dyntext"),
                     "tempos": ("tempo",)}[what]
            for pi, mi, _ in evs:
                m = self.score.parts[pi].measures[mi]
                m.directions = [d for d in m.directions if not (d.kind in kinds and
                                                                (d.event_id in ids or d.event_id is None))]
            if what == "dynamics":
                for pi in {pi for pi, _, _ in evs}:
                    self._drop_orphan_wedges(pi)
        return n

    # ------------------------------------------- vers l'instrument voisin (Ctrl+D, Alt+M)
    def _onset(self, m: Measure, e: Event) -> Fraction:
        t = Fraction(0)
        for x in m.events:
            if x is e:
                return t
            if x.voice == e.voice and not x.grace:
                t += x.quarters()
        return t

    def _event_at(self, part, mi: int, t: Fraction, voice: int = 1):
        m = part.measures[mi]
        if not m.events:
            return None
        vs = sorted({e.voice for e in m.events})
        voice = voice if voice in vs else vs[0]
        acc = Fraction(0)
        for x in m.events:
            if x.voice != voice or x.grace:
                continue
            if x.measure_rest:
                return x if t == 0 else None
            if acc == t:
                return x
            acc += x.quarters()
        return None

    def _transpose_events(self, evs, src_part, dst_part) -> None:
        """Written pitches: same concert pitch in the destination instrument."""
        from .model import STEP_SEMITONES, Pitch
        dc = src_part.transpose_chromatic - dst_part.transpose_chromatic
        dd = src_part.transpose_diatonic - dst_part.transpose_diatonic
        if not dc and not dd:
            return
        for e in evs:
            for n in e.notes:
                old = n.pitch.midi()
                np_ = Pitch.from_diatonic(n.pitch.diatonic() + dd)
                np_.alter = max(-2, min(2, old + dc - (12 * (np_.octave + 1) + STEP_SEMITONES[np_.step])))
                n.pitch = np_
                n.accidental = None

    def to_neighbour_part(self, direction: int, move: bool = False) -> str:
        """Copies (or moves) the selection to the next (+1) or previous (-1) instrument, same
        measure, same rhythmic position. Returns a message or ""."""
        parts = self.score.parts
        verb = "déplacé" if move else "copié"
        # whole measures
        cur = self.selected_measures()
        if cur:
            if any(not (0 <= pi + direction < len(parts)) for pi, _ in cur):
                return ""
            self._snapshot("Mesures vers l'instrument voisin")
            for pi, mi in cur:
                src, dst = parts[pi], parts[pi + direction]
                if mi >= len(dst.measures):
                    continue
                m2 = copy.deepcopy(src.measures[mi])
                mapping = {}
                for e in m2.events:
                    mapping[e.id] = e.id = new_id("e")
                    e.bbox = None
                    for n in e.notes:
                        n.id, n.bbox = new_id("n"), None
                self._transpose_events(m2.events, src, dst)
                for d in m2.directions:
                    d.id, d.bbox = new_id("d"), None
                    d.event_id = mapping.get(d.event_id, d.event_id)
                dm = dst.measures[mi]
                dm.events, dm.directions, dm.multi_rest = m2.events, m2.directions, 0
                if move:
                    sm = src.measures[mi]
                    sm.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
                    sm.directions = []
            for pi, mi in cur:
                for k in (pi, pi + direction):
                    respell_measure(self.score, parts[k], mi)
            self.select_measures([(pi + direction, mi) for pi, mi in cur])
            return f"{len(cur)} mesure(s) {verb}e(s)"
        # marking (dynamic, text, tempo…)
        sd = self.selected_direction()
        if sd is not None:
            pi, mi, dr = sd
            if not (0 <= pi + direction < len(parts)) or mi >= len(parts[pi + direction].measures):
                return ""
            self._snapshot("Indication vers l'instrument voisin")
            d2 = copy.deepcopy(dr)
            d2.id, d2.bbox = new_id("d"), None
            if dr.event_id:
                loc = self.score.find(dr.event_id)
                ev = loc[2] if loc else None
                tgt = None
                if ev is not None:
                    tgt = self._event_at(parts[pi + direction], mi, self._onset(parts[pi].measures[mi], ev),
                                         ev.voice)
                d2.event_id = tgt.id if tgt is not None else None
                d2.voice = tgt.voice if tgt is not None else 1
            parts[pi + direction].measures[mi].directions.append(d2)
            if move:
                parts[pi].measures[mi].directions.remove(dr)
            self.selection = d2.id
            return f"Indication {verb}e"
        # notes and rests
        ids = self.selected_ids() or ([self.selection] if self.selection else [])
        evs = []
        for eid in ids:
            loc = self.locate(eid)
            if loc and loc[2] is not None and not any(loc[2] is x for _, _, x in evs):
                evs.append((loc[0], loc[1], loc[2]))
        if not evs:
            return ""
        pi = evs[0][0]
        if any(p != pi for p, _, _ in evs) or not (0 <= pi + direction < len(parts)):
            return ""
        src_part, dst_part = parts[pi], parts[pi + direction]
        # score order
        order = {id(e): (mi, k) for mi, m in enumerate(src_part.measures) for k, e in enumerate(m.events)}
        evs.sort(key=lambda t: order.get(id(t[2]), (0, 0)))
        _, mi0, first = evs[0]
        if mi0 >= len(dst_part.measures):
            return ""
        target = self._event_at(dst_part, mi0, self._onset(src_part.measures[mi0], first), first.voice)
        if target is None:
            return "position introuvable"
        clip = {"kind": "events", "events": [copy.deepcopy(e) for _, _, e in evs],
                "dirs": [(e.id, copy.deepcopy(d)) for _, _, e in evs for _, d in self.attached_directions(e)]}
        for e in clip["events"]:
            e.slur_start = e.slur_stop = 0
            for n in e.notes:
                n.tie_start = n.tie_stop = False
        self._transpose_events(clip["events"], src_part, dst_part)
        # a single undo for the whole
        self._snapshot("Vers l'instrument voisin")
        batch, self._batch = self._batch, True
        try:
            if move:
                for _, mi, e in evs:
                    for m, d in self.attached_directions(e):
                        m.directions.remove(d)
                    if not e.is_rest:
                        e.kind, e.notes, e.beam_group = "rest", [], None
                        for a in ("staccato", "accent", "tenuto", "marcato", "staccatissimo", "fermata",
                                  "trill", "short_trill"):
                            setattr(e, a, False)
                        e.slur_start = e.slur_stop = 0
            ok = self._paste_events(pi + direction, target, clip)
        finally:
            self._batch = batch
        if not ok:
            return ""
        for _, mi, _ in evs:
            respell_measure(self.score, src_part, mi)
        return f"{len(evs)} élément(s) {verb}(s)"


def _has_artic(e) -> bool:
    return bool(e.staccato or e.accent or e.tenuto or e.marcato or e.staccatissimo)
