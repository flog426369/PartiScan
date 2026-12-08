"""Rhythmic move of a note within its measure (like Dorico), alignment of two voices, flip
(stem, position of a marking), beam recomputation."""
from __future__ import annotations

import copy
from fractions import Fraction

from .model import TYPE_BEAMS, TYPE_QUARTERS, Event, new_id

_SIMPLE = sorted(((q * f, t, d) for t, q in TYPE_QUARTERS.items() if t != "breve"
                  for d, f in ((0, Fraction(1)), (1, Fraction(3, 2)), (2, Fraction(7, 4)))),
                 key=lambda x: -x[0])


def pieces(q: Fraction) -> list:
    """Duration split into note values (longest first): [(type, dots)]."""
    out = []
    q = Fraction(q)
    while q > 0:
        for v, t, d in _SIMPLE:
            if v <= q:
                out.append((t, d))
                q -= v
                break
        else:
            return []
    return out


class MoveOps:
    # ------------------------------------------------------------ move
    def move_note(self, delta: Fraction) -> bool:
        """Moves the selected note (or chord, or rest) by delta quarter notes within its measure,
        like Dorico: where it lands, the rest is shortened accordingly, the note it covers is
        shortened; the space left free becomes a rest."""
        loc = self.current()
        if not loc or loc[2] is None or not delta:
            return False
        pi, mi, e, _ = loc
        if e.grace or e.measure_rest:
            return False
        return self._move_event(pi, mi, e, Fraction(delta), "Déplacer la note")

    def _move_event(self, pi, mi, e, delta, label) -> bool:
        part = self.score.parts[pi]
        m = part.measures[mi]
        v = e.voice
        evs = m.voice_events(v)
        if any(x.tuplet for x in evs if not x.grace) or any(x.measure_rest for x in evs):
            return False  # tuplets: not yet
        line, t = [], Fraction(0)
        for x in evs:
            if x.grace:
                continue
            line.append([t, t + x.quarters(), x])
            t += x.quarters()
        L = max(t, self.score.expected_quarters(part, mi))
        t0 = next(a for a, b, x in line if x is e)
        d = e.quarters()
        t1 = t0 + delta
        if t1 < 0 or t1 + d > L:
            return False
        graces = {}  # grace notes: together with the note that follows them
        pend = []
        for x in evs:
            if x.grace:
                pend.append(x)
            else:
                graces[id(x)] = pend
                pend = []
        self._snapshot(label)
        segs = []  # (start, end, template event or None for a rest)
        for a, b, x in line:
            if x is e:
                continue
            if b <= t1 or a >= t1 + d:
                segs.append((a, b, x))
                continue
            left = a < t1
            if left:
                segs.append((a, t1, x if not x.is_rest else None))
            if b > t1 + d:
                # part after the moved note: the covered note keeps it if it has no part before, otherwise a
                # rest
                segs.append((t1 + d, b, x if (not left and not x.is_rest) else None))
        segs.append((t1, t1 + d, e))
        segs.sort(key=lambda s: s[0])
        # holes (old position of the note…): rests
        out, cur = [], Fraction(0)
        for a, b, x in segs:
            if a > cur:
                out.append((cur, a, None))
            out.append((a, b, x))
            cur = b
        if cur < L:
            out.append((cur, L, None))
        # neighbouring rests merged
        merged = []
        for a, b, x in out:
            if x is not None and x.is_rest:
                x = None
            if x is None and merged and merged[-1][2] is None:
                merged[-1] = (merged[-1][0], b, None)
            else:
                merged.append((a, b, x))
        new, used = [], set()
        for a, b, x in merged:
            q = b - a
            if x is None:
                for tp, dt in pieces(q):
                    new.append(Event(kind="rest", duration_type=tp, dots=dt, voice=v))
                continue
            parts_ = pieces(q)
            if not parts_:
                continue
            new += graces.get(id(x), []) if id(x) not in used else []
            orig_ties = [n.tie_start for n in x.notes]
            for k, (tp, dt) in enumerate(parts_):
                y = x if (k == 0 and id(x) not in used) else copy.deepcopy(x)
                if y is not x:
                    y.id = new_id("e")
                    for n in y.notes:
                        n.id = new_id("n")
                    y.slur_start = y.slur_stop = 0
                used.add(id(x))
                y.duration_type, y.dots = tp, dt
                last = k == len(parts_) - 1
                for j, n in enumerate(y.notes):
                    n.tie_start = True if not last else (orig_ties[j] if j < len(orig_ties) else False)
                    if k > 0:
                        n.tie_stop = True
                if y is e or x is e:
                    y.beam_group = None
                new.append(y)
        # replaces the voice in the measure, in place of its old events
        first = next(i for i, x in enumerate(m.events) if x.voice == v)
        others = [x for x in m.events if x.voice != v]
        m.events = others[:first] + new + others[first:]
        ids = {x.id for x in m.events}
        for dr in m.directions:
            if dr.event_id and dr.event_id not in ids:
                dr.event_id = None
        self._finish(pi, [mi])
        return True

    def align_voices(self) -> bool:
        """Two notes of different voices selected in a measure: the one in the higher voice (2, 3…)
        moves to the time of the other."""
        sel = []
        for eid in self.selected_ids():
            loc = self.locate(eid)
            if loc and loc[2] is not None and not any(loc[2] is s[2] for s in sel):
                sel.append(loc)
        if len(sel) != 2 or sel[0][0] != sel[1][0] or sel[0][1] != sel[1][1] or sel[0][2].voice == sel[1][2].voice:
            return False
        pi, mi = sel[0][0], sel[0][1]
        ref, mov = sorted((sel[0][2], sel[1][2]), key=lambda x: x.voice)
        m = self.score.parts[pi].measures[mi]

        def onset(x):
            t = Fraction(0)
            for y in m.voice_events(x.voice):
                if y is x:
                    return t
                if not y.grace:
                    t += y.quarters()
            return t
        delta = onset(ref) - onset(mov)
        if delta == 0:
            return True
        ok = self._move_event(pi, mi, mov, delta, "Aligner les voix")
        if ok:
            self.select(mov.element_ids()[0])
        return ok

    # ------------------------------------------------------------ inversion
    def flip(self) -> bool:
        """Flips the stem of the selected notes (up ↔ down) or the position of the selected
        marking (above ↔ below the staff)."""
        sd = self.selected_direction()
        if sd is not None:
            self._snapshot("Inverser")
            dr = sd[2]
            dr.placement = "above" if dr.placement != "above" else "below"
            return True
        targets = []
        for eid in self.selected_ids():
            loc = self.locate(eid)
            if loc and loc[2] is not None and not loc[2].is_rest and not any(loc[2] is t[2] for t in targets):
                targets.append(loc)
        if not targets:
            loc = self.current()
            if loc and loc[2] is not None and not loc[2].is_rest:
                targets = [loc]
        if not targets:
            return False
        self._snapshot("Inverser")
        for pi, mi, e, _ in targets:
            e.stem = "down" if self._stem_shown(pi, mi, e) == "up" else "up"
        for pi in {t[0] for t in targets}:
            self._finish(pi, sorted({t[1] for t in targets if t[0] == pi}))
        return True

    def _stem_shown(self, pi, mi, e) -> str:
        """Displayed stem direction: forced, otherwise by voice (two voices: 1 and 3 up), otherwise
        by the position of the note relative to the middle line."""
        if e.stem in ("up", "down"):
            return e.stem
        m = self.score.parts[pi].measures[mi]
        if len(m.voices()) > 1:
            return "up" if e.voice % 2 == 1 else "down"
        clef, _, _ = self.score.attributes_at(self.score.parts[pi], mi)
        # middle line: B4 in treble clef, D3 in bass clef, C4 in alto clef, A3 in tenor clef
        steps = "CDEFGAB"
        middle = {("G", 2): (4, "B"), ("F", 4): (3, "D"), ("C", 3): (4, "C"), ("C", 4): (3, "A"),
                  ("C", 1): (4, "G"), ("G", 1): (5, "D")}.get((clef.sign, clef.line), (4, "B"))
        ref = middle[0] * 7 + steps.index(middle[1]) + 7 * clef.octave_change
        hs = [n.pitch.octave * 7 + steps.index(n.pitch.step) for n in e.notes]
        if not hs:
            return "up"
        far = max(hs, key=lambda h: abs(h - ref))
        return "down" if far >= ref else "up"

    # ------------------------------------------------------------ ligatures
    def rebeam(self) -> bool:
        """Recomputes the beams of the selected measures (otherwise of the measure of the
        selection) using the recognition rules: by beat (quarter note; half note for eighth notes
        in 2/2 and 4/4; dotted quarter in 6/8, 9/8, 12/8; tuplets per group), grace notes
        together."""
        from .omr.homr_reader import beam_graces, give_beams
        targets = list(self.selected_measures())
        if not targets:
            locs = [self.locate(i) for i in self.selected_ids()] or [self.current()]
            targets = sorted({(l[0], l[1]) for l in locs if l})
        if not targets:
            return False
        self._snapshot("Recalculer les ligatures")
        for pi, mi in targets:
            m = self.score.parts[pi].measures[mi]
            for x in m.events:
                if x.duration_type in TYPE_BEAMS:
                    x.beam_group = None
            give_beams(self.score, self.score.parts[pi], mi, [], m.events)
            beam_graces(m)
        for pi in {t[0] for t in targets}:
            self._finish(pi, sorted({t[1] for t in targets if t[0] == pi}))
        return True
