"""Reassignment of the staves of a full score: a staff read on a system is assigned to
another instrument (right-click on the instrument name), or to a new instrument. The
order of the instruments is the same on all pages: a staff can only go to an instrument
absent (hidden) from the system, located between the visible instrument that precedes it
and the one that follows it."""
from __future__ import annotations


import copy

from . import shared_staves, tones
from .model import BBox, Event, Measure, Part
from .system_align import break_columns

# content specific to a staff (the rest — number, time signature, barlines, repeats, system breaks — is common
# to all parts)
STAFF_FIELDS = ("events", "directions", "bbox", "staff_index", "clef", "key", "read_key",
                "multi_rest", "repeat_bars")
SHARED_FIELDS = ("number", "time", "barline_right", "repeat_start", "repeat_end", "new_system",
                 "new_page", "ending", "ending_end")


def _rest_measure() -> Measure:
    return Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])


class StaffOps:
    # ------------------------------------------------------------ systems
    def system_ranges(self) -> list[tuple[int, int]]:
        """Systems of the original: [(first measure, last measure)], from the system and page breaks."""
        parts = self.score.parts
        if not parts or not parts[0].measures:
            return []
        ms = parts[0].measures
        starts = [0] + sorted(i for i in break_columns(self.score) if i < len(ms))
        return [(a, (starts[k + 1] - 1) if k + 1 < len(starts) else len(ms) - 1)
                for k, a in enumerate(starts)]

    def system_of(self, mi: int) -> tuple[int, int] | None:
        for a, b in self.system_ranges():
            if a <= mi <= b:
                return a, b
        return None

    def staff_visible(self, pi: int, m0: int, m1: int) -> bool:
        """The part has a staff read on this system (measures located on the original)."""
        ms = self.score.parts[pi].measures
        return any(ms[i].bbox is not None for i in range(m0, min(m1 + 1, len(ms))))



    def staff_label(self, pi: int, m0: int, m1: int) -> str:
        """Instrument name read in front of the staff of the part on this system."""
        ms = self.score.parts[pi].measures
        for i in range(m0, min(m1 + 1, len(ms))):
            b = ms[i].bbox
            if b is None:
                continue
            page = next((p for p in self.score.pages if p.index == b.page), None)
            if page is None or not page.staves:
                return ""
            cy = b.y + b.h / 2
            st = min(page.staves, key=lambda s: abs((s.lines[0] + s.lines[-1]) / 2 - cy) if s.lines else 1e9)
            return getattr(st, "label", "") or ""
        return ""


    # --------------------------------------------------------- reassignment
    def _swap_range(self, a: int, b: int, m0: int, m1: int) -> None:
        pa, pb = self.score.parts[a], self.score.parts[b]
        # effective clefs and key signatures: explicit at the start of the passage and after it, so that each
        # part keeps its own outside the passage
        n = min(len(pa.measures), len(pb.measures))
        m1 = min(m1, n - 1)
        keys = tones.piece_keys(self.score)
        att = {}
        for p in (pa, pb):
            att[id(p)] = (self.score.attributes_at(p, m0)[:2],
                          self.score.attributes_at(p, m1 + 1)[:2] if m1 + 1 < n else None)
        for i in range(m0, m1 + 1):
            ma, mb = pa.measures[i], pb.measures[i]
            for f in STAFF_FIELDS:
                va, vb = getattr(ma, f), getattr(mb, f)
                setattr(ma, f, vb)
                setattr(mb, f, va)
        # start of the passage: the clef and key signature come from the other part
        for p, q in ((pa, pb), (pb, pa)):
            (clef, key), _ = att[id(q)]
            m = p.measures[m0]
            if m.clef is None:
                m.clef = copy.deepcopy(clef)
            if m.key is None:
                m.key = key
        # after the passage: each part gets its own back
        if m1 + 1 < n:
            for p in (pa, pb):
                (clef, key) = att[id(p)][1]
                m = p.measures[m1 + 1]
                if m.clef is None:
                    m.clef = copy.deepcopy(clef)
                if m.key is None:
                    m.key = key
        # the staff changes hands: its key signature is that of the piece for the instrument that receives it
        for p in (pa, pb):
            tones.follow_piece(self.score, p, keys, m0, m1)


    def delete_part(self, pi: int, merge_into: int | None = None) -> tuple[int, int]:
        """Deletes instrument pi (created by mistake). merge_into: its staves go to that
        instrument on every system where the latter has no read staff; otherwise (or where both
        have a staff) its measures are lost. Returns (merged systems, lost systems)."""
        sc = self.score
        n = len(sc.parts)
        if not (0 <= pi < n) or n < 2 or (merge_into is not None and not (0 <= merge_into < n and merge_into != pi)):
            return (0, 0)
        part = sc.parts[pi]
        self._snapshot(f"Instrument « {part.full_name()} » supprimé")
        moved = lost = 0
        batch, self._batch = self._batch, True
        try:
            for a, b in self.system_ranges():
                if not self.staff_visible(pi, a, b):
                    continue
                sp = shared_staves.span_of(sc, pi, a, b)
                if sp is not None and sp.host == pi:
                    # the staff stays to the instruments that shared it
                    heir = sp.guests[0]
                    self._swap_range(pi, heir, a, b)
                    shared_staves.transfer_host(sc, sp, heir)
                    continue
                if merge_into is not None and not self.staff_visible(merge_into, a, b):
                    self._swap_range(pi, merge_into, a, b)
                    moved += 1
                else:
                    lost += 1
            if merge_into is not None:
                shared_staves.transfer(sc, part, sc.parts[merge_into])
            shared_staves.drop(sc, [part.id], 0, len(part.measures))
            # staff groups: bounds moved to the neighbours, empty group removed
            ids = [q.id for q in sc.parts]
            k = ids.index(part.id)
            keep = []
            for g in sc.staff_groups:
                if g.first == part.id and g.last == part.id:
                    continue
                if g.first == part.id and k + 1 < n:
                    g.first = ids[k + 1]
                if g.last == part.id and k > 0:
                    g.last = ids[k - 1]
                keep.append(g)
            sc.staff_groups = keep
            sc.parts.pop(pi)
            if merge_into is not None:
                dst = merge_into - (1 if merge_into > pi else 0)
                self._finish(dst, range(len(sc.parts[dst].measures)), structural=True)
            else:
                from .model import renumber
                renumber(sc)
        finally:
            self._batch = batch
        self.selection = None
        self.extra = []
        return moved, lost

    def insert_part(self, at: int, name: str, like: int | None = None) -> Part:
        """New part at index at (rests everywhere, structure of the first part); like: part whose
        initial clef and key signature it takes."""
        sc = self.score
        ref = sc.parts[0]
        part = Part(name=name)
        for i, rm in enumerate(ref.measures):
            m = _rest_measure()
            for f in SHARED_FIELDS:
                setattr(m, f, copy.deepcopy(getattr(rm, f)))
            part.measures.append(m)
        if part.measures:
            src = sc.parts[like] if like is not None else ref
            clef, key, _ = sc.attributes_at(src, 0)
            part.measures[0].clef = copy.deepcopy(clef)
            part.measures[0].key = key
        keys = tones.piece_keys(sc)
        sc.parts.insert(at, part)
        tones.follow_piece(sc, part, keys)   # (the changes of key signature of the piece too)
        return part


    def reorder_parts(self, roots: list) -> bool:
        """Order of the instruments chosen in the instruments panel: roots = the parts (sections, not
        their divisi staves) from top to bottom. Each divisi part follows its section; the parts not
        named keep their place at the end. Returns True if the order changed."""
        sc = self.score
        cur = list(sc.parts)
        if not roots or any(p not in cur for p in roots):
            return False
        placed, new = set(), []
        for rp in roots:
            if id(rp) in placed:
                continue
            new.append(rp)
            placed.add(id(rp))
            root = rp.full_name()
            for p in cur:
                if id(p) not in placed and p is not rp:
                    r_, n_ = self.divisi_root(p.name)
                    if n_ > 1 and r_ == root:
                        new.append(p)
                        placed.add(id(p))
        new += [p for p in cur if id(p) not in placed]
        if [id(p) for p in new] == [id(p) for p in cur]:
            return False
        # the systems are read on the first part (system and page breaks): the new first part takes those of
        # the old one (a part created later, absent on the systems, may lack them)
        old0, new0 = cur[0], new[0]
        if new0 is not old0:
            for a, b in zip(old0.measures, new0.measures):
                b.new_system, b.new_page = a.new_system, a.new_page
        sc.parts[:] = new
        # staff groups (braces, brackets): bounds put back in top-to-bottom order
        ids = [q.id for q in sc.parts]
        for g in sc.staff_groups:
            if g.first in ids and g.last in ids and ids.index(g.first) > ids.index(g.last):
                g.first, g.last = g.last, g.first
        self.selection = None
        self.extra = []
        return True

    # ------------------------------------------------- instruments of a system
    def system_staves(self, m0: int, m1: int) -> list[int]:
        """Parts visible on the system, from top to bottom (according to their position on the
        original)."""
        out = []
        for pi, p in enumerate(self.score.parts):
            b = next((p.measures[i].bbox for i in range(m0, min(m1 + 1, len(p.measures)))
                      if p.measures[i].bbox is not None), None)
            if b is not None:
                out.append((b.page, b.y, pi))
        return [pi for _, _, pi in sorted(out)]

    @staticmethod
    def divisi_root(name: str) -> tuple[str, int]:
        """"Violon 1 div. 2" → ("Violon 1", 2); "Alto" → ("Alto", 1)."""
        from .layout import extra_staff_root
        return extra_staff_root(name)

    def divisi_part(self, base: int, n: int) -> int:
        """Part of the n-th staff (n ≥ 2) of the section of part base (created if needed, placed
        under the section and its other divisi)."""
        sc = self.score
        bp = sc.parts[base]
        root = bp.full_name()
        from .layout import extra_staff_name
        name = extra_staff_name(root, n, bp.instrument)
        for j, p in enumerate(sc.parts):
            if p.full_name() == name or p.name == name:
                return j
        at = base + 1
        while at < len(sc.parts) and self.divisi_root(sc.parts[at].name)[0] == root:
            at += 1
        part = self.insert_part(at, name, like=base)
        for f in ("instrument", "instrument_key", "octave", "transpose_chromatic", "transpose_diatonic", "staff_lines"):
            if hasattr(bp, f):
                setattr(part, f, copy.deepcopy(getattr(bp, f)))
        part.number = ""
        for g in sc.staff_groups:
            if g.last == bp.id:
                g.last = part.id
        self.created_parts = getattr(self, "created_parts", []) + [(at, base)]
        return at

    def free_neighbours(self, pi: int, m0: int, m1: int) -> tuple[list[int], list[int]]:
        """Instruments that can receive the staff of part pi on the system: those without a staff there, just
        before pi and just after it in the score, up to the next instrument that has one. The extra staff of
        a section ("Violon 1 div. 2") is offered only when this section keeps a staff on the system. Two empty
        lists if pi has no staff there."""
        parts = self.score.parts
        vis = set(self.system_staves(m0, m1))
        if pi not in vis:
            return [], []
        for s in shared_staves.spans_on(self.score, m0, m1):
            if s.host != pi:
                vis |= set(s.guests)   # (present on the staff of another instrument)
        roots = {parts[k].full_name() for k in vis if k != pi}

        def run(ks):
            out = []
            for k in ks:
                if k in vis:
                    break
                root, n = self.divisi_root(parts[k].name)
                if n == 1 or root in roots:
                    out.append(k)
            return out
        return run(range(pi - 1, -1, -1))[::-1], run(range(pi + 1, len(parts)))

    def reassign_staff(self, pi: int, to: int, m0: int, m1: int, record: bool = True) -> list[tuple[str, int]]:
        """The staff of part pi on the system goes to part to, which has none there; the other staves do not
        change. Returns [(read name, part)] for learning."""
        if pi == to or not self.staff_visible(pi, m0, m1) or self.staff_visible(to, m0, m1):
            raise ValueError("portée absente du système, ou instrument déjà présent")
        shared_staves.drop(self.score, [self.score.parts[pi].id, self.score.parts[to].id], m0, m1)
        return self.set_system_instruments(m0, m1, [(to, 1)], record=record, only=pi)

    def set_system_instruments(self, m0: int, m1: int, wanted: list[tuple[int, int]],
                               record: bool = True, added=None, only: int | None = None,
                               respell: bool = True) -> list[tuple[str, int]]:
        """Instruments present on the system (m0..m1), from top to bottom: wanted =
        [(part, number of staves)]; a section on several staves receives divisi parts. The k-th
        read staff goes to the k-th requested part; the other parts are hidden on this system.
        added = [(rank, page, y, h)]: undetected staves added by hand (rank among all staves,
        from top to bottom); their measures are rests framed on the measures of the other staves.
        only: part whose staff alone is concerned (the others keep their instrument).
        respell False: the caller gives the pitches again itself from m0 on (_finish), after several systems.
        Returns [(read name, part)] for learning."""
        sc = self.score
        if record:
            self._snapshot("Instruments du système")
        self.created_parts = []
        src = [sc.parts[pi] for pi in (self.system_staves(m0, m1) if only is None else [only])]
        # target parts (creations shift the indices: the objects are kept)
        base_objs = [(sc.parts[pi], cnt) for pi, cnt in wanted]
        targets = []
        for bp, cnt in base_objs:
            bi = sc.parts.index(bp)
            targets.append(bp)
            for n in range(2, cnt + 1):
                targets.append(sc.parts[self.divisi_part(bi, n)])
                bi = sc.parts.index(bp)
        src_objs = src
        added = sorted(added or [])
        if len(targets) != len(src_objs) + len(added):
            raise ValueError(f"{len(targets)} portées demandées pour {len(src_objs) + len(added)} portées")
        m1 = min(m1, min(len(p.measures) for p in sc.parts) - 1)
        nxt = m1 + 1 if m1 + 1 < len(sc.parts[0].measures) else None
        affected = list({id(p): p for p in src_objs + targets}.values())
        after = {id(p): sc.attributes_at(p, nxt)[:2] for p in affected} if nxt is not None else {}
        content = []
        keys = tones.piece_keys(sc)
        for p in src_objs:
            clef, key, _ = sc.attributes_at(p, m0)
            content.append(([{f: copy.deepcopy(getattr(p.measures[i], f)) for f in STAFF_FIELDS}
                             for i in range(m0, m1 + 1)], clef, key, self.staff_label(sc.parts.index(p), m0, m1)))
        # added staves: rests, measure width taken from a read staff
        for rank, page, y, h in added:
            rows = []
            for i in range(m0, m1 + 1):
                ref = next((q.measures[i].bbox for q in src_objs if q.measures[i].bbox is not None), None)
                row = {f: copy.deepcopy(getattr(Measure(), f)) for f in STAFF_FIELDS}
                row["events"] = [Event(kind="rest", duration_type="whole", measure_rest=True)]
                if ref is not None:
                    row["bbox"] = BBox(page=page, x=ref.x, y=int(y), w=ref.w, h=int(h))
                rows.append(row)
            content.insert(min(rank, len(content)), (rows, None, None, ""))
        blank = Measure()
        for p in affected:
            for i in range(m0, m1 + 1):
                m = p.measures[i]
                for f in STAFF_FIELDS:
                    setattr(m, f, copy.deepcopy(getattr(blank, f)))
                m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
        learned = []
        for p, (rows, clef, key, label) in zip(targets, content):
            for i, row in zip(range(m0, m1 + 1), rows):
                for f, v in row.items():
                    setattr(p.measures[i], f, v)
            if p.measures[m0].clef is None and clef is not None:
                p.measures[m0].clef = copy.deepcopy(clef)
            if p.measures[m0].key is None and key is not None:
                p.measures[m0].key = key
            if label:
                learned.append((label, sc.parts.index(p)))
                if self.divisi_root(p.name)[1] == 1 and label not in p.labels:
                    p.labels = list(p.labels) + [label]
                # the name corrected by hand no longer designates the instrument that had wrongly received it
                # ("Meu." kept by the cornet took the following pages there again)
                _drop_label(sc, label, p)
        if nxt is not None:
            for p in affected:
                clef, key = after[id(p)]
                m = p.measures[nxt]
                if m.clef is None and clef is not None:
                    m.clef = copy.deepcopy(clef)
                if m.key is None and key is not None:
                    m.key = key
        for p in affected:
            # the staff changes hands: the key signature of the piece, for the instrument that receives it
            tones.follow_piece(sc, p, keys, m0, m1, respell=respell)
        shared_staves.tidy(sc)   # a grouped instrument that has lost or received a staff
        # clef and key signature written again although already in force on this staff: removed (otherwise
        # shown again at the start of the system, with a courtesy clef and key signature at the end of the
        # previous line)
        for p in affected:
            for i in (m0, nxt):
                if i is None or i <= 0 or i >= len(p.measures):
                    continue
                m = p.measures[i]
                own_clef, own_key = m.clef, m.key
                m.clef, m.key = None, None
                pclef, pkey, _ = sc.attributes_at(p, i)   # in force without them (clef changes inside the
                m.clef, m.key = own_clef, own_key         # previous measure included)
                if m.key is not None and m.key == pkey:
                    m.key = None
                if m.clef is not None and pclef is not None and \
                        (m.clef.sign, m.clef.line, m.clef.octave_change) == \
                        (pclef.sign, pclef.line, pclef.octave_change):
                    m.clef = None
        if record:
            for p in affected:
                self._finish(sc.parts.index(p), range(m0, len(p.measures)))
        return learned


def _drop_label(sc, label: str, keep) -> None:
    """Removes a staff name from the parts of another instrument than `keep` (and from the stored list of
    instruments of the full-score window)."""
    from .layout import _voice_entries
    ins = keep.instrument or keep.name
    # a voice: the name designates one character, also among the other parts of the same voice ("1 Not." kept
    # by Florestin, another tenor)
    voice = ins in _voice_entries()
    for q in sc.parts:
        if q is not keep and ((q.instrument or q.name) != ins or voice) and label in (q.labels or [])[1:]:
            q.labels = [x for x in q.labels if x != label]
    mem = getattr(sc, "layout_choices", None) or {}
    kn = keep.full_name()
    for d in mem.get("specs", []) or []:
        labs = d.get("labels") or []
        other = (d.get("instrument") or d.get("name")) != ins
        if voice and not other:
            other = f"{d.get('name', '')} {d.get('number', '')}".strip() != kn or labs[:1] != (keep.labels or [])[:1]
        if other and label in labs[1:]:
            d["labels"] = [x for x in labs if x != label]
