"""Editing commands for the recognised score, with undo/redo.

All commands act on the current selection (identifier of a note, a rest or a measure) and
recompute the accidentals."""
from __future__ import annotations

import os
import re

import contextlib
import copy
import gc
import pickle
import uuid
import zlib
from fractions import Fraction
from typing import Optional

from . import collection
from .model import (STEP_SEMITONES, TYPE_QUARTERS, TYPES, Clef, Direction, Event, Measure, Note, Part,
                    Pitch, Score, key_alter, new_id, renumber, respell_measure,
                    respell_measures)

MAX_UNDO = 200
# operations that change nothing outside the measure of the note they apply to
LOCAL_OPS = {"move_pitch", "move_chromatic", "set_accidental", "set_duration", "toggle_dot", "toggle_articulation",
             "add_interval"}
# operations on the pitch: they also apply to the notes of the selected measures
PITCH_OPS = {"move_pitch", "move_chromatic"}
# operations on the whole chord: applied once per chord, even if several of its notes are selected
CHORD_OPS = {"set_duration", "toggle_dot", "toggle_rest", "toggle_articulation", "set_tremolo", "set_dynamic",
             "set_grace", "set_notehead"}
TYPE_BEAMS_ = ("eighth", "16th", "32nd", "64th")


def display_accidentals(score: Score, part: Part, mi: int) -> None:
    """Recomputes the *displayed* accidentals from the actual pitches (used after a
    transposition)."""
    _, key, _ = score.attributes_at(part, mi)
    m = part.measures[mi]
    state: dict[tuple[str, int], int] = {}
    onsets = []
    for v in m.voices():
        t = Fraction(0)
        for e in m.voice_events(v):
            onsets.append((t, v, e))
            t += e.quarters()
    for _, _, e in sorted(onsets, key=lambda o: (o[0], o[1])):
        for n in e.notes:
            k = (n.pitch.step, n.pitch.octave)
            cur = state.get(k, key_alter(key, n.pitch.step))
            if n.pitch.alter != cur:
                n.accidental = {1: "sharp", -1: "flat", 0: "natural", 2: "double-sharp", -2: "flat-flat"}[n.pitch.alter]
                state[k] = n.pitch.alter
            elif n.tie_stop:
                n.accidental = None
            else:
                n.accidental = None


def chromatic_step(p: Pitch, semitones: int) -> Pitch:
    """Pitch at ±1 semitone, spelled simply (no double accidental)."""
    up = semitones > 0
    target = p.midi() + (1 if up else -1)
    alter = p.alter + (1 if up else -1)
    if -1 <= alter <= 1 and not (alter != 0 and (p.step, alter) in (("E", 1), ("B", 1), ("F", -1), ("C", -1))):
        return Pitch(p.step, p.octave, alter)
    d = p.diatonic() + (1 if up else -1)
    q = Pitch.from_diatonic(d)
    q.alter = target - Pitch(q.step, q.octave, 0).midi()
    if abs(q.alter) > 1:  # e.g. B♯ → C♯: the closest step is kept
        q = Pitch.from_diatonic(d + (1 if up else -1))
        q.alter = target - Pitch(q.step, q.octave, 0).midi()
    return q


SPECIAL = ("bar:", "tup:", "attr:", "slur:", "tie:", "part:", "mark:", "eclef:")  # selections that are not notes


def retune_part(score, p, old_chromatic: int, keys: bool = True) -> bool:
    """Instrument of a part changed (name, transposition): the dictionary instrument follows the
    name when it has this transposition ("Clarinette solo" in B♭: Clarinette — range, clefs),
    and the written key signatures follow the transposition (concert key signature unchanged:
    a bassoon in F major turned into a B♭ clarinet is written in G major). Returns True if the
    key signatures changed."""
    from . import dictionaries as dic
    try:
        e, ton, _nums = dic.match_instrument(p.name)
    except Exception:  # noqa: BLE001
        e, ton = None, ""
    if e is not None:
        tn = ton or e.get("key", "C") or "C"
        octv = int(e.get("octave", 0) or 0)
        if ton and ton != e.get("key"):
            octv = int((e.get("variants") or {}).get(ton, octv))
        if dic.transposition_of(tn, octv) == (p.transpose_chromatic, p.transpose_diatonic):
            p.instrument, p.instrument_key, p.octave = e["name"], tn, octv
        elif e.get("name") == p.instrument:
            # key chosen in the window ("Cornet" set in A): the key of the instrument follows its transposition
            hit = next(((k, o) for k in dic.TRANSPOSING_KEYS for o in range(-2, 3)
                        if dic.transposition_of(k, o) == (p.transpose_chromatic, p.transpose_diatonic)), None)
            if hit is not None:
                p.instrument_key, p.octave = hit
    if not keys:
        return False
    shift = dic.key_shift(p.transpose_chromatic) - dic.key_shift(old_chromatic)
    if not shift:
        return False
    for m in p.measures:
        if m.key is not None:
            k = m.key + shift
            k = k - 12 if k > 7 else (k + 12 if k < -7 else k)
            m.key = k
    from .model import respell_measure
    for mi in range(len(p.measures)):
        respell_measure(score, p, mi)
    return True


from .editing_passages import PassageOps  # noqa: E402
from .editing_moves import MoveOps  # noqa: E402
from .editing_staves import StaffOps  # noqa: E402


class PageSnap:
    """Complete state for undoing an operation on the pages (rotate, crop, contrast, move,
    delete, split, read…): score with its pages, and copy of the image files affected (path →
    copy; None: file absent)."""

    def __init__(self, data: Packed, files: list):
        self.data = data
        self.files = files


PAGE_MARKS = ("uncertain_systems", "checked_cells", "confirm", "forced_systems", "manual_staves", "removed_staves",
              "reread", "grouped_systems", "manual_systems")


@contextlib.contextmanager
def _no_collection():
    """Without the collection of cycles: with hundreds of thousands of objects, it took half the time."""
    on = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if on:
            gc.enable()


def _dumps(o) -> bytes:
    with _no_collection():
        return pickle.dumps(o, pickle.HIGHEST_PROTOCOL)


def _loads(data):
    with _no_collection():
        return pickle.loads(data.bytes() if isinstance(data, Packed) else data)


def clone(o):
    """Independent copy, several times faster than copy.deepcopy on a whole score."""
    return _loads(_dumps(o))


class Packed:
    """Serialised state kept for undo, compressed in the background (six to eight times smaller: with a large full
    score, two hundred steps took several gigabytes)."""
    SMALL = 100_000
    _pool = None

    def __init__(self, raw: bytes):
        self._raw, self._small = raw, None
        if len(raw) > self.SMALL:
            if Packed._pool is None:
                from concurrent.futures import ThreadPoolExecutor
                Packed._pool = ThreadPoolExecutor(1, thread_name_prefix="undo")
            try:
                Packed._pool.submit(self._pack)
            except RuntimeError:   # (program closing)
                pass

    def _pack(self):
        self._small = zlib.compress(self._raw, 1)
        self._raw = None   # (last: bytes() finds one or the other at any time)

    def bytes(self) -> bytes:
        raw = self._raw
        return raw if raw is not None else zlib.decompress(self._small)


class CellSnap:
    """State of the only measures changed by an operation (Editor._snapshot, cells)."""

    def __init__(self, score, cells):
        self.cells = [(pi, mi, score.parts[pi].measures[mi].id) for pi, mi in cells]
        self.data = _dumps(([score.parts[pi].measures[mi] for pi, mi in cells], score.corrections, score.measures_ok,
                            score.accidentals_ok))

    def again(self, score) -> "CellSnap":
        """The same measures as they are now."""
        return CellSnap(score, [c for c in (self._place(score, *k) for k in self.cells) if c is not None])

    @staticmethod
    def _place(score, pi, mi, mid):
        if pi < len(score.parts) and mi < len(score.parts[pi].measures) and score.parts[pi].measures[mi].id == mid:
            return pi, mi
        loc = score.find(mid)   # (pages read in the meantime: the measure has moved)
        return loc[:2] if loc else None

    def restore(self, score) -> list:
        measures, score.corrections, score.measures_ok, score.accidentals_ok = _loads(self.data)
        out = []
        for key, m in zip(self.cells, measures):
            at = self._place(score, *key)
            if at is not None:
                score.parts[at[0]].measures[at[1]] = m
                out.append(at)
        return out


class MarkSnap:
    """State of the score, with the state marks of its pages (Editor._snapshot, marks=True)."""

    def __init__(self, data: Packed, marks: dict, page=None):
        self.data = data
        self.marks = marks
        self.page = page   # index of the page whose staves or systems were changed (None: operation on the score)


class Editor(PassageOps, MoveOps, StaffOps):
    def __init__(self, score: Score):
        self.score = score
        self.undo_stack: list[tuple[str, Score, Optional[str]]] = []
        self.redo_stack: list[tuple[str, Score, Optional[str]]] = []
        self._same_state: Optional[Packed] = None   # state of the score, when it is known to be this one (take_back)
        self.selection: Optional[str] = None
        self.extra: list[str] = []   # other selected elements (multiple selection)
        self.anchor: Optional[str] = None  # start of an extended selection (Shift+arrow, Shift+click)
        self._batch = False
        self.dir_multi: Optional[list[str]] = None  # several selected markings (dynamics…)
        self.pending_slur: Optional[str] = None  # identifier of the pending start note
        self.pending_wedge: Optional[tuple[str, str]] = None  # (start event, crescendo|diminuendo)
        self.measure_sel: list[tuple[int, int]] = []  # selected measures (double-click, Shift+arrows)
        self.clip = None  # internal clipboard (copy-paste of a passage)
        self.touched: Optional[set] = None   # columns changed since the last checks; None: anything (live_checks)
        self.busy_pages = set   # pages being read: their marks belong to the reading, not to undo

    # ---------------------------------------------------------- infrastructure
    def _freeze(self) -> Packed:
        """State of the score for undo: serialised (pickle), much faster than a deep copy and more
        compact; the pages (images) are not concerned."""
        pages, aside = self.score.pages, self.score.set_aside
        self.score.pages, self.score.set_aside = [], []
        try:
            return Packed(_dumps(self.score))
        finally:
            self.score.pages, self.score.set_aside = pages, aside

    def _marks(self) -> dict:
        """State marks of the pages (page_state) that an operation on the score can change."""
        import copy
        return {p.image_file: {k: copy.deepcopy(getattr(p, k)) for k in PAGE_MARKS if hasattr(p, k)}
                for p in self.score.pages}

    def _snapshot(self, label: str, marks: bool = False, cells=None):
        """marks: the state marks of the pages come back with the score (instruments of a system). cells: [(part,
        measure)], the only measures the operation changes, neither their number nor their clef, key and time
        signatures: the rest of the score is not copied."""
        if self._batch:
            return
        if cells and not any(e.clef for pi, mi in cells for e in self.score.parts[pi].measures[mi].events):
            snap = CellSnap(self.score, cells)
            self._touch(cells)
        else:
            snap = self._same_state or self._freeze()
            snap = MarkSnap(snap, self._marks()) if marks else snap
            self.touched = None
        self._same_state = None
        self.undo_stack.append((label, snap, self.selection))
        if len(self.undo_stack) > MAX_UNDO:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def _touch(self, cells):
        if self.touched is not None:
            self.touched |= {mi for _, mi in cells}

    def take_touched(self) -> Optional[set]:
        """Columns of measures changed since the last call; None: anything may have changed."""
        cols, self.touched = self.touched, set()
        return cols

    def _freeze_pages(self, paths) -> "PageSnap":
        import shutil
        import tempfile
        d = getattr(self, "workdir", None) or tempfile.gettempdir()
        bk_dir = os.path.join(d, "_annulation")
        os.makedirs(bk_dir, exist_ok=True)
        files = []
        for p in dict.fromkeys(paths):
            if p and os.path.exists(p):
                bk = os.path.join(bk_dir, f"{uuid.uuid4().hex[:12]}_{os.path.basename(p)}")
                try:
                    shutil.copy2(p, bk)
                except OSError:
                    bk = None
                files.append((p, bk))
            elif p:
                files.append((p, None))
        return PageSnap(Packed(_dumps(self.score)), files)

    def snapshot_pages(self, label: str, paths=()):
        """Before an operation on the pages: complete state (score, pages, images)."""
        if self._batch:
            return
        self.touched = None
        self.undo_stack.append((label, self._freeze_pages(paths), self.selection))
        if len(self.undo_stack) > MAX_UNDO:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def last_label(self, redo: bool = False) -> Optional[str]:
        st = self.redo_stack if redo else self.undo_stack
        return st[-1][0] if st else None

    def take_back(self) -> None:
        """Last step undone to be applied again at once with other choices (instruments panel): nothing to redo, and the
        state given back serves for the next snapshot (_same_state, to be forgotten if the score changes before)."""
        snap = self.undo_stack[-1][1]
        self._restore(self.undo_stack, None)
        self._same_state = snap.data if isinstance(snap, MarkSnap) else None

    def _restore(self, src: list, dst: Optional[list]) -> Optional[str]:
        if not src:
            return None
        label, snap, sel = src.pop()
        if isinstance(snap, CellSnap):
            if dst is not None:
                dst.append((label, snap.again(self.score), self.selection))
            self._touch(snap.restore(self.score))
            self.selection = self.anchor = sel
            self.extra = []
            return label
        self.touched = None
        if isinstance(snap, PageSnap):
            # operation on the pages: score, pages and images restored together
            import os
            import shutil
            dst.append((label, self._freeze_pages([p for p, _ in snap.files]), self.selection))
            for path, bk in snap.files:
                try:
                    if bk is None:
                        if os.path.exists(path):
                            os.remove(path)
                    else:
                        shutil.copy2(bk, path)
                except OSError:
                    pass
            full = _loads(snap.data)
            self.score.__dict__.update(full.__dict__)
            self.selection = sel
            self.extra = []
            self.anchor = sel
            self.page_restored = True
            return label
        if isinstance(snap, MarkSnap):
            if dst is not None:
                dst.append((label, MarkSnap(self._freeze(), self._marks(), snap.page), self.selection))
            busy = self.busy_pages()
            for p in self.score.pages:
                if p.index in busy:
                    continue
                for k, v in snap.marks.get(p.image_file, {}).items():
                    setattr(p, k, v)
            snap = snap.data
        elif dst is not None:
            dst.append((label, self._freeze(), self.selection))
        if isinstance(snap, Packed):
            snap = _loads(snap)
        pages, aside = self.score.pages, self.score.set_aside   # the pages are not concerned by undo
        self.score.__dict__.update(snap.__dict__)
        self.score.pages, self.score.set_aside = pages, aside
        collection.replaced_measures()
        self.selection = sel
        self.extra = []
        self.anchor = sel
        return label

    def undo(self) -> Optional[str]:
        return self._restore(self.undo_stack, self.redo_stack)

    def redo(self) -> Optional[str]:
        return self._restore(self.redo_stack, self.undo_stack)

    def can_undo(self):
        return bool(self.undo_stack)

    def can_redo(self):
        return bool(self.redo_stack)

    def locate(self, element_id: Optional[str] = None):
        eid = element_id or self.selection
        if not eid:
            return None
        if eid.startswith("eclef:"):
            eid = eid[6:]   # clef in the middle of the measure: the chord that carries it
        elif eid.startswith("mark:tone:"):
            eid = eid[10:]   # change of key of the instrument: its measure
        return self.score.find(eid)

    def current(self):
        """(part_index, measure_index, event|None, note|None) of the selection."""
        return self.locate()

    def _finish(self, pi: int, mi_list, structural: bool = False):
        part = self.score.parts[pi]
        respell_measures(self.score, part, [mi for mi in mi_list if 0 <= mi < len(part.measures)])
        if structural:
            renumber(self.score)

    def select(self, element_id: Optional[str]):
        self.slur_multi = None
        self.mark_multi = None
        self.dir_multi = None
        self.selection = element_id
        self.extra = []
        self.anchor = element_id
        self.measure_sel = []
        self.measure_anchor = None

    # ------------------------------------------------------ multiple selection
    def selected_ids(self) -> list[str]:
        """Selected elements (notes or rests), in score order."""
        ids = [i for i in [self.selection] + self.extra if i and not i.startswith(SPECIAL)]
        seen, out = set(), []
        order = {}
        want = set(ids)
        k = 0
        # traversal stopped as soon as all chosen elements are found (a single selected note: no more table of
        # the whole score at each refresh)
        for pi, p in enumerate(self.score.parts):
            if not want:
                break
            for m in p.measures:
                if not want:
                    break
                for e in m.events:
                    if want:
                        for eid in e.element_ids() + [e.id]:
                            if eid in want and eid not in order:
                                order[eid] = k
                                want.discard(eid)
                    k += 1
        for i in ids:
            if i not in seen and i in order:
                seen.add(i)
                out.append(i)
        return sorted(out, key=lambda i: order[i])

    def selection_valid(self) -> bool:
        sel = self.selection or ""
        if not sel:
            return False
        if sel.startswith("bar:"):
            return self.score.find(sel[4:]) is not None
        if sel.startswith("tup:"):
            return self.selected_tuplet() is not None
        if sel.startswith("attr:"):
            return self.selected_attribute() is not None
        if sel.startswith(("slur:", "tie:")):
            return self.selected_spanner() is not None
        if sel.startswith("part:"):
            return self.selected_part() is not None
        if sel.startswith("mark:"):
            return self.selected_mark() is not None
        return self.score.find(sel) is not None

    def is_multi(self) -> bool:
        return len(self.selected_ids()) > 1

    def toggle_in_selection(self, element_id: str) -> None:
        """Ctrl+click: adds the element to the selection, or removes it."""
        if not element_id:
            return
        cur = [i for i in [self.selection] + self.extra if i]
        if element_id in cur:
            cur.remove(element_id)
        else:
            cur.append(element_id)
        cur = [i for i in cur if not i.startswith(SPECIAL)]
        self.selection = cur[-1] if cur else None
        self.extra = cur[:-1]
        self.anchor = self.anchor if self.anchor in cur else self.selection

    def extend_to(self, element_id: str) -> bool:
        """Shift+click / Shift+arrow: selection from the anchor to the element (same part, same
        voice)."""
        a = self.locate(self.anchor) if self.anchor else None
        b = self.locate(element_id)
        if not b or b[2] is None:
            return False
        if self.selected_measures() or (a and (a[2] is None or a[0] != b[0])):
            # from a measure, or towards another staff: range of measures
            return self.measure_range_to(b[0], b[1])
        if not a:
            self.select(element_id)
            return True
        if a[2].voice != b[2].voice:
            return self.measure_range_to(b[0], b[1])
        seq = self._voice_sequence(b[0], b[2].voice)
        ia = next(i for i, (_, x) in enumerate(seq) if x is a[2])
        ib = next(i for i, (_, x) in enumerate(seq) if x is b[2])
        lo, hi = min(ia, ib), max(ia, ib)
        # (chords: all their notes)
        ids = [i for _, x in seq[lo:hi + 1] for i in x.element_ids()]
        head = element_id
        self.selection = head
        self.extra = [i for i in ids if i != head]
        return True

    def extend(self, direction: int) -> bool:
        nb = self.neighbour(direction)
        if nb is None:
            return False
        if self.anchor is None:
            self.anchor = self.selection
        return self.extend_to(nb)

    def extend_vertical(self, direction: int) -> bool:
        """Shift+↑ / Shift+↓: extends the selection to the note at the same time on the staff above /
        below (like Dorico); in the other direction, reduces it."""
        cur = self.selection
        if not cur or cur.startswith(SPECIAL):
            return False
        nb = self.part_neighbour(direction)
        if nb is None or nb == cur:
            return False
        if self.anchor is None:
            self.anchor = cur
        if nb in self.extra:
            # back towards the starting element: the selection shrinks
            self.extra = [i for i in self.extra if i != nb]
        elif cur not in self.extra:
            self.extra.append(cur)
        self.selection = nb
        return True

    def apply(self, op, *args) -> bool:
        """Applies an editing operation to each selected element (a single undo for the whole)."""
        ids = self.selected_ids()
        whole = op.__name__ in PITCH_OPS and self.selected_measures()
        if whole:
            ids = [n.id for pi, mi in whole for e in self.score.parts[pi].measures[mi].events for n in e.notes]
            if not ids:
                return False
        elif len(ids) <= 1 or (op.__name__ == "toggle_tie" and len(self._selected_note_events()) > 1):
            return op(*args)   # (toggle_tie: ties the whole selection by itself)
        primary, anchor = self.selection, self.anchor
        cells = None
        if op.__name__ in LOCAL_OPS:
            locs = [loc for loc in map(self.locate, ids) if loc]
            if all(loc[2] is not None for loc in locs):
                cells = sorted({loc[:2] for loc in locs})
        self._snapshot(getattr(op, "__name__", "Modification"), cells=cells)
        self._batch = True
        changed = False
        new_ids = []
        done = set()
        try:
            for eid in (reversed(ids) if op.__name__ == "delete" else ids):
                loc = self.locate(eid)
                if not loc:
                    continue
                if op.__name__ in CHORD_OPS and loc[2] is not None:
                    if loc[2].id in done:
                        new_ids.append(eid)
                        continue
                    done.add(loc[2].id)
                if op.__name__ == "set_voice" and loc[2] is not None and len(loc[2].notes) > 1 and \
                        set(loc[2].element_ids()) <= set(ids):
                    # whole chord: it changes voice as it is, not note by note
                    if loc[2].id not in done:
                        done.add(loc[2].id)
                        self.selection = loc[2].id
                        changed = bool(op(*args)) or changed
                    new_ids.append(eid)
                    continue
                self.selection = eid
                changed = bool(op(*args)) or changed
                if self.selection:
                    new_ids.append(self.selection)
        finally:
            self._batch = False
        if whole:
            self.selection = primary   # the measures stay selected
            return changed
        keep = [i for i in new_ids if self.locate(i)]
        self.selection = primary if primary in keep else (keep[-1] if keep else None)
        self.extra = [i for i in keep if i != self.selection]
        self.anchor = anchor if anchor in keep else self.selection
        return changed

    # ------------------------------------------------------------- n-olets
    def select_tuplet(self, element_ids: list[str]) -> bool:
        evs = []
        for eid in element_ids:
            loc = self.locate(eid)
            if loc and loc[2] is not None and loc[2].tuplet and loc[2].id not in [e.id for _, _, e in evs]:
                evs.append((loc[0], loc[1], loc[2]))
        if not evs:
            return False
        self.selection = "tup:" + ",".join(e.element_ids()[0] for _, _, e in evs)
        self.extra = []
        return True

    def selected_tuplet(self):
        sel = self.selection or ""
        if not sel.startswith("tup:"):
            return None
        out = []
        for eid in sel[4:].split(","):
            loc = self.locate(eid)
            if loc and loc[2] is not None:
                out.append((loc[0], loc[1], loc[2]))
        return out or None

    def set_tuplet_ratio(self, actual: Optional[int], normal: Optional[int] = None, base: str = "") -> bool:
        """Selected tuplet (or selected notes): new ratio, or None to remove it. base: note value
        counted by the ratio; a selected tuplet is then filled again from its first note, while
        selected notes are grouped as they are."""
        group = self.selected_tuplet()
        if group is None:
            ids = self.selected_ids()
            group = [(lc[0], lc[1], lc[2]) for lc in (self.locate(i) for i in ids) if lc and lc[2] is not None]
        if not group:
            return False
        self._snapshot("N-olet")
        val = (int(actual), int(normal)) if actual else None
        if val and base and self.selected_tuplet() is not None:
            for _, _, e in group:
                e.tuplet, e.tuplet_base, e.tuplet_start = None, "", False
            pi, mi, first = group[0]
            filled = self._fill_tuplet(pi, mi, first, *val, base)
            self.selection = "tup:" + ",".join(e.element_ids()[0] for e in filled)
            self.extra = []
            return True
        if val and not base:
            base = self._mixed_base([e for _, _, e in group], val[0])
        for _, _, e in group:
            e.tuplet = val
            e.tuplet_base = base if val else ""
        self._mark_tuplet_group([e for _, _, e in group])
        self._beam_tuplet([e for _, _, e in group] if val else [], sorted({(pi, mi) for pi, mi, _ in group}))
        for pi, mi in {(pi, mi) for pi, mi, _ in group}:
            self._finish(pi, [mi])
        first = group[0][2].element_ids()[0]
        if val:
            self.selection = "tup:" + ",".join(e.element_ids()[0] for _, _, e in group)
        else:
            self.selection = first
        self.extra = []
        return True

    # ------------------------------------------------- clef, key signature, time signature
    def attribute_origin(self, kind: str, pi: int, mi: int) -> int:
        """Measure where the change (clef, key signature or time signature) in force at measure mi is
        placed (a key signature restated at the start of a system is not a change)."""
        part = self.score.parts[pi]
        if kind in ("time", "key"):
            # time signature, key signature: common to all parts; a part may carry the change at another
            # measure than the one clicked (batches read separately): the change closest to the measure,
            # across all parts
            # (key signature that only follows a change of key of another instrument: not a change of the piece)
            from .tones import key_from_tone
            skip = (lambda p, k: p is not part and key_from_tone(self.score, p, k)) if kind == "key" else None
            return max(self._origin_in(p, kind, mi, skip) for p in self.score.parts)
        return self._origin_in(part, kind, mi)

    @staticmethod
    def _origin_in(part, kind: str, mi: int, skip=None) -> int:
        for k in range(min(mi, len(part.measures) - 1), -1, -1):
            if getattr(part.measures[k], kind) is not None and not (skip and skip(part, k)):
                return k
        return 0

    # ------------------------------------------- signs: trill, breath mark, volta
    MARK_ATTR = {"trill": "trill", "mordent": "short_trill", "breath": "breath", "caesura": "caesura",
                 "fermata": "fermata"}

    def select_mark(self, kind: str, element_id: str) -> bool:
        """Selection of a sign attached to a note (trill, mordent, breath mark, caesura), of a volta or
        of a change of key of the instrument, "tone" (element_id: identifier of the measure)."""
        if kind not in ("volta", "tone") and kind not in self.MARK_ATTR:
            return False
        loc = self.score.find(element_id) if element_id else None
        if not loc or (kind == "tone" and not self.score.parts[loc[0]].measures[loc[1]].tone):
            return False
        self.selection = f"mark:{kind}:{element_id}"
        self.mark_multi = None
        e = loc[2]
        self.extra = [e.element_ids()[0]] if e is not None else []
        return True

    def volta_at(self, mi: int) -> str:
        """Identifier of the measure where the volta in force at measure mi starts, in a part that
        carries it ("" if there is none)."""
        for k in range(mi, -1, -1):
            for p in self.score.parts:
                if k < len(p.measures) and p.measures[k].ending:
                    return p.measures[k].id
        return ""

    def select_marks(self, marks) -> int:
        """Several signs at once (filter: all breath marks and caesuras of the selection); marks:
        [(type, note identifier)]. Delete removes them all."""
        marks = [(k, i) for k, i in marks if k in self.MARK_ATTR and self.score.find(i)]
        if not marks:
            return 0
        self.select(f"mark:{marks[0][0]}:{marks[0][1]}")
        self.extra = []
        self.mark_multi = marks
        return len(marks)

    def selected_marks(self):
        """All selected signs: [(type, part, measure, event)]."""
        multi = getattr(self, "mark_multi", None)
        if multi and (self.selection or "").startswith("mark:"):
            out = []
            for kind, eid in multi:
                loc = self.score.find(eid)
                if loc:
                    out.append((kind, loc[0], loc[1], loc[2]))
            return out
        mk = self.selected_mark()
        return [mk] if mk else []

    def selected_mark(self):
        """(type, part, measure, event|None) of the selected sign."""
        sel = self.selection or ""
        if not sel.startswith("mark:"):
            return None
        _, kind, eid = sel.split(":", 2)
        loc = self.score.find(eid)
        if not loc or (kind == "tone" and not self.score.parts[loc[0]].measures[loc[1]].tone):
            return None
        return kind, loc[0], loc[1], loc[2]

    def remove_mark(self) -> bool:
        mk = self.selected_mark()
        if not mk:
            return False
        kind, pi, mi, e = mk
        if kind == "volta":
            m = self.score.parts[pi].measures[mi]
            self.selection = m.events[0].element_ids()[0] if m.events else m.id
            return self.set_ending("")
        if kind == "tone":
            # back to the key in force before: the written key signature and the pitches follow
            from .tones import tone_at
            t = tone_at(self.score.parts[pi], mi - 1)
            return self.set_tone(t["key"], t["octave"])
        if e is None:
            return False
        self._snapshot("Suppression du signe")
        for kind_, _, _, e_ in self.selected_marks():
            if e_ is not None and kind_ in self.MARK_ATTR:
                setattr(e_, self.MARK_ATTR[kind_], False)
        self.mark_multi = None
        self.selection = e.element_ids()[0]
        self.extra = []
        return True

    def switch_mark(self, new_kind: str) -> bool:
        """Trill ↔ short trill, breath mark ↔ caesura."""
        mk = self.selected_mark()
        if not mk or mk[3] is None or new_kind not in self.MARK_ATTR:
            return False
        kind, _, _, e = mk
        self._snapshot("Signe modifié")
        setattr(e, self.MARK_ATTR[kind], False)
        setattr(e, self.MARK_ATTR[new_kind], True)
        self.selection = f"mark:{new_kind}:{e.element_ids()[0]}"
        return True

    def select_attribute(self, kind: str, pi: int, mi: int) -> bool:
        if not (0 <= pi < len(self.score.parts)) or not self.score.parts[pi].measures:
            return False
        k = self.attribute_origin(kind, pi, mi)
        self.selection = f"attr:{kind}:{self.score.parts[pi].measures[k].id}"
        self.extra = []
        return True

    def select_event_clef(self, element_id: str) -> bool:
        """Selects the clef change carried by a chord (or rest) in the middle of a measure."""
        loc = self.score.find(element_id) if element_id else None
        if not loc or loc[2] is None or getattr(loc[2], "clef", None) is None:
            return False
        self.select(f"eclef:{loc[2].id}")
        return True

    def selected_event_clef(self):
        """(part, measure, chord) of the selected clef change in the middle of a measure, or None."""
        sel = self.selection or ""
        if not sel.startswith("eclef:"):
            return None
        loc = self.score.find(sel[6:])
        if not loc or loc[2] is None or getattr(loc[2], "clef", None) is None:
            return None
        return loc[0], loc[1], loc[2]

    def remove_event_clef(self) -> bool:
        """Deletes the selected clef change in the middle of a measure: the notes that follow keep their
        place on the staff (read again with the clef in force before it)."""
        a = self.selected_event_clef()
        if not a:
            return False
        pi, mi, ev = a
        part = self.score.parts[pi]
        from fractions import Fraction
        m = part.measures[mi]
        at: dict = {}
        starts = []
        for e in m.events:
            t = at.get(e.voice, Fraction(0))
            starts.append((t, e))
            at[e.voice] = t + (e.quarters() or 0)
        t0 = next((t for t, e in starts if e is ev), Fraction(0))
        old = self.score.attributes_at(part, mi)[0]
        for t, e in sorted(starts, key=lambda x: x[0]):
            if t < t0 and e is not ev and getattr(e, "clef", None) is not None:
                old = e.clef
        if not self._mid_clef(part, mi, ev, old):
            self._snapshot("Suppression de la clé")
        ev.clef = None
        respell_measure(self.score, part, mi)
        self.select(ev.element_ids()[0])
        return True

    def selected_attribute(self):
        """(type, part, measure) of the selected clef / key signature / time signature."""
        sel = self.selection or ""
        if not sel.startswith("attr:"):
            return None
        _, kind, mid = sel.split(":", 2)
        loc = self.score.find(mid)
        return (kind, loc[0], loc[1]) if loc else None

    def remove_attribute_change(self) -> bool:
        """Deletes a clef, key signature or time signature change (not the initial one)."""
        a = self.selected_attribute()
        if not a or a[2] == 0:
            return False
        kind, pi, mi = a
        from . import tones as T
        if kind == "key" and T.key_from_tone(self.score, self.score.parts[pi], mi):
            # key signature due to the change of key of the instrument alone: that change is deleted
            return self.select_mark("tone", self.score.parts[pi].measures[mi].id) and self.remove_mark()
        self._snapshot("Suppression du changement")
        parts = self.score.parts if kind in ("key", "time") else [self.score.parts[pi]]
        if kind == "time":
            # the time signature deleted wherever it is in force at this measure (a part may carry it one
            # measure earlier): the previous time signature applies
            val = self.score.parts[pi].measures[mi].time or self.score.attributes_at(self.score.parts[pi], mi)[2]
            for p in parts:
                k = self._origin_in(p, "time", mi)
                if 0 < k and p.measures[k].time == val:
                    p.measures[k].time = None
        for p in parts:
            if mi < len(p.measures):
                setattr(p.measures[mi], kind, None)
        self._refresh_all()
        if kind == "key":
            T.fix_tone_keys(self.score)   # an instrument that changes key there keeps its own key signature
        m = self.score.parts[pi].measures[mi]
        self.selection = m.events[0].element_ids()[0] if m.events else m.id
        return True

    def shift_target(self):
        """Parts and starting measure of a shift: parts of the selection (notes, measures, passage
        over several staves), from the first selected measure. Returns (parts, measure) or None."""
        locs = list(self.selected_measures() or [])
        for eid in [self.selection] + list(self.extra or []):
            if not eid or eid.startswith(SPECIAL):
                continue
            loc = self.locate(eid)
            if loc:
                locs.append((loc[0], loc[1]))
        if not locs:
            loc = self.current()
            if not loc:
                return None
            locs = [(loc[0], loc[1])]
        pis = sorted({pi for pi, _ in locs})
        return pis, min(mi for _, mi in locs)

    def shift_measures(self, pis, mi: int, n: int) -> bool:
        """Shifts the content of parts pis by n measures from measure mi:
        n > 0: n rest measures inserted before measure mi (the music moves back);
        n < 0: the |n| measures preceding measure mi are deleted (the music moves forward).
        The other parts do not move; the parts are padded at the end with rests to keep the same
        length. Clef, key signature and time signature follow the music; those of the deleted
        measures pass to the measure that replaces them."""
        parts = self.score.parts
        pis = [pi for pi in pis if 0 <= pi < len(parts)]
        if not pis or n == 0 or mi < 0:
            return False
        if n < 0 and any(mi + n < 0 or mi > len(parts[pi].measures) for pi in pis):
            return False
        self._snapshot("Décaler les mesures")
        from .model import Event as _Ev, Measure as _M

        def rest():
            return _M(events=[_Ev(kind="rest", duration_type="whole", measure_rest=True)])
        for pi in pis:
            ms = parts[pi].measures
            if n > 0:
                at = min(mi, len(ms))
                for _ in range(n):
                    ms.insert(at, rest())
            else:
                a0 = mi + n
                gone = ms[a0:mi]
                del ms[a0:mi]
                if a0 < len(ms):
                    tgt = ms[a0]
                    for m in reversed(gone):
                        for a in ("clef", "key", "time"):
                            if getattr(m, a) is not None and getattr(tgt, a) is None:
                                setattr(tgt, a, getattr(m, a))
                    if gone and gone[0].new_system and not tgt.new_system:
                        tgt.new_system, tgt.new_page = True, gone[0].new_page
        self._equalize_lengths()
        self._refresh_all()
        m = parts[pis[0]].measures[min(max(0, mi + n if n < 0 else mi + n), len(parts[pis[0]].measures) - 1)]
        self.select(m.events[0].element_ids()[0] if m.events else m.id)
        return True

    def _equalize_lengths(self) -> None:
        """Same number of measures in all parts (rests added or removed at the end)."""
        from .model import Event as _Ev, Measure as _M
        parts = self.score.parts
        if len(parts) < 2:
            return

        def pad_like(m):
            return m.bbox is None and len(m.events) == 1 and m.events[0].measure_rest and not m.directions \
                and m.time is None and m.key is None and m.clef is None
        for p in parts:
            while len(p.measures) > 1 and pad_like(p.measures[-1]):
                p.measures.pop()
        top = max(len(p.measures) for p in parts)
        for p in parts:
            while len(p.measures) < top:
                p.measures.append(_M(events=[_Ev(kind="rest", duration_type="whole", measure_rest=True)]))

    def align_targets(self) -> dict:
        """One note (or one measure) selected in each part to realign: {part: measure} (first
        selected measure of each part)."""
        out: dict = {}
        locs = list(self.selected_measures() or [])
        for eid in [self.selection] + list(self.extra or []):
            if not eid or eid.startswith(SPECIAL):
                continue
            loc = self.locate(eid)
            if loc:
                locs.append((loc[0], loc[1]))
        for pi, mi in locs:
            out[pi] = min(out.get(pi, mi), mi)
        return out

    @staticmethod
    def _muted(m) -> bool:
        return not any(not e.is_rest for e in m.events)

    def align_plan(self, mode: str = "insert", targets: dict | None = None, floor: dict | None = None):
        """Plan of the realignment of the selected notes (same measure in all parts).
        "insert" mode: the lagging parts receive rest measures just before the note (alignment on
        the most advanced one); "delete": the parts ahead lose measures before the note
        (alignment on the least advanced one), preferably silent measures (rests, empty) close to
        the note. Returns (operations, measures with lost notes);
        operations: [(part, measure of the note, n)] (insert) or [(part, [measures])] (delete)."""
        tg = self.align_targets() if targets is None else dict(targets)
        if len(tg) < 2:
            return [], 0
        parts = self.score.parts
        ops, lost = [], 0
        if mode == "insert":
            top = max(tg.values())
            for pi, mi in sorted(tg.items()):
                if mi < top:
                    ops.append((pi, mi, top - mi))
            return ops, 0
        low = min(tg.values())
        for pi, mi in sorted(tg.items()):
            d = mi - low
            if d <= 0:
                continue
            ms = parts[pi].measures
            lo = max(-1, (floor or {}).get(pi, 0) - 1)   # not before an already aligned marker
            pick = [k for k in range(mi - 1, max(lo, mi - 1 - (d + 40)), -1) if self._muted(ms[k])][:d]
            if len(pick) < d:
                # not enough silent measures: the measures preceding the note
                rest_ = [k for k in range(mi - 1, lo, -1) if k not in pick]
                pick += rest_[:d - len(pick)]
            if len(pick) < d:
                return [], 0   # impossible without undoing a previous alignment
            lost += sum(1 for k in pick if not self._muted(ms[k]))
            ops.append((pi, sorted(pick)))
        return ops, lost

    def apply_align(self, mode: str, ops, snapshot: bool = True) -> bool:
        if not ops:
            return False
        from .model import Event as _Ev, Measure as _M
        parts = self.score.parts
        if snapshot:
            self._snapshot("Réaligner les parties")
        for op in ops:
            if mode == "insert":
                pi, mi, n = op
                ms = parts[pi].measures
                for _ in range(n):
                    ms.insert(mi, _M(events=[_Ev(kind="rest", duration_type="whole", measure_rest=True)]))
            else:
                pi, idx = op
                ms = parts[pi].measures
                for k in sorted(idx, reverse=True):
                    gone = ms.pop(k)
                    if k < len(ms):
                        tgt = ms[k]
                        for a in ("clef", "key", "time"):
                            if getattr(gone, a) is not None and getattr(tgt, a) is None:
                                setattr(tgt, a, getattr(gone, a))
                        if gone.new_system and not tgt.new_system:
                            tgt.new_system, tgt.new_page = True, gone.new_page
        self._equalize_lengths()
        self._refresh_all()
        return True

    # ------------------------------------------------------------- rehearsal marks
    @staticmethod
    def _mark_key(v: str) -> str:
        return " ".join(str(v or "").split()).upper()

    def set_rehearsal(self, targets: dict, value: str, clear: dict | None = None) -> bool:
        """Rehearsal mark (letter, digit or measure number) at the start of the measure, part by
        part: targets {part: measure}. Empty value: mark removed. clear {part: measure}: marks
        removed there (full score: the mark only above the top staff)."""
        from .model import Direction
        value = " ".join(str(value or "").split())
        parts = self.score.parts
        targets = {pi: mi for pi, mi in targets.items() if 0 <= pi < len(parts)
                   and 0 <= mi < len(parts[pi].measures)}
        if not targets:
            return False
        self._snapshot("Repère" if value else "Retrait du repère")
        for pi, mi in (clear or {}).items():
            if 0 <= pi < len(parts) and 0 <= mi < len(parts[pi].measures) and pi not in targets:
                m = parts[pi].measures[mi]
                m.directions = [d for d in m.directions if d.kind != "rehearsal"]
        for pi, mi in targets.items():
            m = parts[pi].measures[mi]
            m.directions = [d for d in m.directions if d.kind != "rehearsal"]
            if value:
                m.directions.insert(0, Direction(kind="rehearsal", value=value, placement="above"))
        return True

    def rehearsal_marks(self) -> dict:
        """{mark (normalised): {part: measure}} (first occurrence in each part)."""
        out: dict = {}
        for pi, p in enumerate(self.score.parts):
            for mi, m in enumerate(p.measures):
                for d in m.directions:
                    if d.kind == "rehearsal" and d.value:
                        out.setdefault(self._mark_key(d.value), {}).setdefault(pi, mi)
        return out

    def align_on_marks(self, mode: str = "insert"):
        """Parts realigned so that each rehearsal mark (same text in at least two parts) falls in the
        same measure, from the first to the last. Returns (aligned marks, measures added or
        removed, measures with removed notes); nothing is done if there is nothing to align."""
        marks = self.rehearsal_marks()
        keys = [k for k, v in marks.items() if len(v) >= 2]
        if not keys:
            return 0, 0, 0
        self._snapshot("Aligner les repères")
        batch, self._batch = self._batch, True
        done = moved = lost = 0
        floor: dict = {}
        try:
            for _ in range(len(keys)):
                cur = self.rehearsal_marks()
                todo = [(min(v.values()), k) for k, v in cur.items() if k in keys and len(v) >= 2
                        and len(set(v.values())) > 1]
                if not todo:
                    break
                _, k = min(todo)
                ops, ls = self.align_plan(mode, cur[k], floor=floor)
                if not ops:
                    keys.remove(k)
                    continue
                self.apply_align(mode, ops, snapshot=False)
                done += 1
                lost += ls
                moved += sum(op[2] if mode == "insert" else len(op[1]) for op in ops)
                keys.remove(k)
                floor = {pi: mi + 1 for pi, mi in self.rehearsal_marks().get(k, {}).items()}
        finally:
            self._batch = batch
        return done, moved, lost

    def remove_system_break(self, mi: int) -> bool:
        """Deletes the system (or page) break before measure mi: the clef and key signature restated
        at the start of the line disappear with it."""
        parts = self.score.parts
        if mi <= 0 or not parts or mi >= len(parts[0].measures):
            return False
        if not any(p.measures[mi].new_system or p.measures[mi].new_page for p in parts if mi < len(p.measures)):
            return False
        self._snapshot("Saut de système")
        for p in parts:
            if mi < len(p.measures):
                p.measures[mi].new_system = False
                p.measures[mi].new_page = False
        return True

    # ------------------------------------------------------------- texts
    def edit_direction(self, did: str, value: str) -> bool:
        for pi, p in enumerate(self.score.parts):
            for mi, m in enumerate(p.measures):
                for dr in m.directions:
                    if dr.id == did:
                        value = value.strip()
                        if not value or value == dr.value:
                            return False
                        self._snapshot("Texte")
                        dr.value = value
                        return True
        return False

    def _record(self, kind: str, label: str = "", bbox=None) -> None:
        """Safe correction, stored in the score for training (Training ▸ Integrate the
        corrections)."""
        from dataclasses import asdict
        c = {"kind": kind, "label": label}
        if bbox is not None:
            c["bbox"] = asdict(bbox)
            c["page"] = bbox.page
        self.score.corrections.append(c)

    # ------------------------------------------------------------- navigation
    def _voice_sequence(self, pi: int, voice: int):
        seq = []
        for mi, m in enumerate(self.score.parts[pi].measures):
            for e in m.events:
                if e.voice == voice:
                    seq.append((mi, e))
        return seq

    def neighbour(self, direction: int) -> Optional[str]:
        loc = self.current()
        if not loc:
            return None
        pi, mi, e, n = loc
        if e is None:  # selected measure
            m = self.score.parts[pi].measures[mi]
            if m.events:
                return m.events[0].element_ids()[0]
            return None
        seq = self._voice_sequence(pi, e.voice)
        idx = next(i for i, (_, x) in enumerate(seq) if x is e)
        j = idx + direction
        if 0 <= j < len(seq):
            return seq[j][1].element_ids()[0]
        return None

    # ------------------------------------------------ grille rythmique (Dorico)
    @staticmethod
    def _dur_of(q: Fraction):
        """(value, dots) of a duration in quarter notes, or None if it cannot be written as a single
        value."""
        from .model import TYPE_QUARTERS as _TQ
        for t, base in _TQ.items():
            for dots in (0, 1, 2):
                if base * (2 - Fraction(1, 2 ** dots)) == q:
                    return t, dots
        return None

    def change_length(self, delta: Fraction) -> bool:
        """Lengthens (delta > 0) or shortens (delta < 0) the selected notes by the value of the
        rhythmic grid, like Alt+Shift+→/← in Dorico. Lengthening takes the place of the following
        rests; shortening leaves a rest."""
        from .editing_passages import rests_for
        ids = self.selected_ids() or ([self.selection] if self.selection else [])
        evs = []
        for i in ids:
            loc = self.locate(i)
            if loc and loc[2] is not None and not loc[2].grace and not loc[2].measure_rest \
                    and all(loc[2] is not x[2] for x in evs):
                evs.append(loc)
        if not evs:
            return False
        delta = Fraction(delta)
        plan = []
        for pi, mi, e, _ in evs:
            if e.tuplet:
                return False
            new = self._dur_of(e.quarters() + delta)
            if new is None or e.quarters() + delta <= 0:
                return False
            plan.append((pi, mi, e, new))
        self._snapshot("Durée (grille)")
        touched = set()
        for pi, mi, e, (t, dots) in plan:
            m = self.score.parts[pi].measures[mi]
            e.duration_type, e.dots = t, dots
            voice = [x for x in m.events if x.voice == e.voice and not x.grace]
            k = voice.index(e)
            if delta > 0:
                need = delta
                for x in voice[k + 1:]:
                    if need <= 0 or not x.is_rest or x.measure_rest:
                        break
                    q = x.quarters()
                    if q <= need:
                        m.events.remove(x)
                        need -= q
                    else:
                        rest = rests_for(q - need, x.voice)
                        pos = m.events.index(x)
                        m.events[pos:pos + 1] = rest
                        need = 0
            else:
                pos = m.events.index(e) + 1
                m.events[pos:pos] = rests_for(-delta, e.voice)
            touched.add((pi, mi))
        for pi, mi in touched:
            self._finish(pi, [mi])
        return True

    def caret_back(self) -> Optional[str]:
        """Insert mode, left arrow: the cursor stops at the start of each measure (before its first
        note), to be able to insert there."""
        loc = self.current()
        if not loc:
            return None
        pi, mi, e, _ = loc
        part = self.score.parts[pi]
        if e is None:
            # start of measure → last note of the previous measure
            for j in range(mi - 1, -1, -1):
                pm = part.measures[j]
                evs = [x for x in pm.events if not x.grace] or pm.events
                if evs:
                    v1 = [x for x in evs if x.voice == 1] or evs
                    return v1[-1].element_ids()[0]
                return pm.id
            return None
        seq = self._voice_sequence(pi, e.voice)
        idx = next(i for i, (_, x) in enumerate(seq) if x is e)
        if idx == 0 or seq[idx - 1][0] != mi:
            return part.measures[mi].id  # 1st note of the measure: start of the measure
        return seq[idx - 1][1].element_ids()[0]

    def advance_caret(self, grid: Fraction) -> Optional[str]:
        """Insert mode: advances the cursor by the grid value. A rest longer than the grid is split
        (grid rest + remainder); returns the element reached."""
        from .editing_passages import rests_for
        loc = self.current()
        if not loc:
            return None
        pi, mi, e, _ = loc
        if e is None:
            m = self.score.parts[pi].measures[mi]
            nxt = m.events[0] if m.events else None
            if nxt is None and mi + 1 < len(self.score.parts[pi].measures):
                return self.score.parts[pi].measures[mi + 1].id  # empty measure: the next one
        else:
            seq = self._voice_sequence(pi, e.voice)
            idx = next(i for i, (_, x) in enumerate(seq) if x is e)
            if idx + 1 >= len(seq):
                return None
            if seq[idx + 1][0] != mi:
                # end of measure: the cursor stops at the start of the next measure
                return self.score.parts[pi].measures[seq[idx + 1][0]].id
            mi, nxt = seq[idx + 1]
        if nxt is None:
            return None
        grid = Fraction(grid)
        if nxt.is_rest and not nxt.tuplet and nxt.quarters() > grid and self._dur_of(grid):
            m = self.score.parts[pi].measures[mi]
            self._snapshot("Curseur (grille)")
            if nxt.measure_rest:
                total = self.score.expected_quarters(self.score.parts[pi], mi)
            else:
                total = nxt.quarters()
            t, dots = self._dur_of(grid)
            first = Event(kind="rest", duration_type=t, dots=dots, voice=nxt.voice)
            pos = m.events.index(nxt)
            m.events[pos:pos + 1] = [first] + rests_for(total - grid, nxt.voice)
            self._finish(pi, [mi])
            return first.element_ids()[0]
        return nxt.element_ids()[0]

    def chord_neighbour(self, direction: int) -> Optional[str]:
        loc = self.current()
        if not loc or loc[2] is None or loc[3] is None:
            return None
        e, n = loc[2], loc[3]
        notes = sorted(e.notes, key=lambda x: x.pitch.diatonic())
        i = notes.index(n) + direction
        return notes[i].id if 0 <= i < len(notes) else None

    def part_neighbour(self, direction: int) -> Optional[str]:
        loc = self.current()
        if not loc:
            return None
        pi, mi = loc[0], loc[1]
        pj = pi + direction
        if not (0 <= pj < len(self.score.parts)) or mi >= len(self.score.parts[pj].measures):
            return None
        m = self.score.parts[pj].measures[mi]
        if not m.events:
            return m.id
        e = loc[2]
        if e is None:
            return m.events[0].element_ids()[0]
        # same time in the measure on the neighbouring staff (like Dorico)
        t = Fraction(0)
        for x in self.score.parts[pi].measures[mi].events:
            if x is e:
                break
            if x.voice == e.voice and not x.grace:
                t += x.quarters()
        voice = min(x.voice for x in m.events)
        u, best = Fraction(0), None
        for x in m.events:
            if x.voice != voice or x.grace:
                continue
            if best is None or u <= t:
                best = x
            u += x.quarters()
            if u > t:
                break
        return (best or m.events[0]).element_ids()[0]

    # ---------------------------------------------------------------- durations
    def set_duration(self, dtype: str) -> bool:
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, _ = loc
        self._snapshot("Durée", cells=[(pi, mi)])
        if e.is_rest and e.bbox is not None and dtype != e.duration_type and not e.measure_rest:
            self._record("rest", dtype, e.bbox)
        e.duration_type = dtype
        e.measure_rest = False
        self._finish(pi, [mi])
        return True

    def toggle_dot(self, count: int = 1) -> bool:
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, _ = loc
        self._snapshot("Point", cells=[(pi, mi)])
        e.dots = 0 if e.dots == count else count
        self._finish(pi, [mi])
        return True

    def _beam_tuplet(self, group: list, measures) -> None:
        """Beams when adding a tuplet: the notes of the tuplet (eighths and shorter) form a beamed
        group; a neighbouring note left alone from its old group loses its beam. Tuplet removed
        (empty group): beams recomputed by beat."""
        from .model import TYPE_BEAMS
        if not group:
            try:
                from .omr.homr_reader import give_beams
                for pi, mi in measures:
                    m = self.score.parts[pi].measures[mi]
                    for e in m.events:
                        if not e.grace:
                            e.beam_group = None
                    give_beams(self.score, self.score.parts[pi], mi, [], m.events)
            except Exception:  # noqa: BLE001
                pass
            return
        old = {e.beam_group for e in group if e.beam_group}
        bg = new_id("b")
        beamable = [e for e in group if not e.is_rest and not e.grace and e.duration_type in TYPE_BEAMS]
        for e in group:
            if e.grace:
                continue
            e.beam_group = bg if (e in beamable and len(beamable) > 1) else None
        ids = {id(e) for e in group}
        for pi, mi in measures:
            m = self.score.parts[pi].measures[mi]
            for g in old:
                rest_ = [e for e in m.events if e.beam_group == g and id(e) not in ids]
                if len(rest_) == 1:
                    rest_[0].beam_group = None

    def _mark_tuplet_group(self, group: list) -> None:
        """Explicit boundaries of the modified group: it does not merge with a neighbouring tuplet
        (two consecutive eighth-note triplets stay two groups)."""
        if not group:
            return
        loc = self.locate(group[0].id)
        if not loc:
            return
        seq = [x for _, x in self._voice_sequence(loc[0], group[0].voice)]
        ids = {id(x) for x in group}
        idx = [k for k, x in enumerate(seq) if id(x) in ids]
        if not idx:
            return
        a, b = min(idx), max(idx)
        for k in range(a, b + 1):
            seq[k].tuplet_start = k == a and seq[k].tuplet is not None
        if b + 1 < len(seq) and seq[b + 1].tuplet:
            seq[b + 1].tuplet_start = True

    @staticmethod
    def _written(e) -> Fraction:
        """Written duration, without the ratio of the tuplet."""
        return TYPE_QUARTERS.get(e.duration_type, Fraction(1)) * (2 - Fraction(1, 2 ** e.dots))

    def _mixed_base(self, group: list, actual: int) -> str:
        """Note value counted by a tuplet made of the given notes, when it is not that of the first
        note (quarter + eighth: triplet of eighths); empty otherwise."""
        notes = [e for e in group if not e.grace]
        if not notes:
            return ""
        unit = TYPE_QUARTERS.get(notes[0].duration_type, Fraction(1)) * actual
        acc = Fraction(0)
        for e in notes:
            acc += self._written(e)
            if acc > unit:
                break
            if acc == unit:
                acc = Fraction(0)
        if not acc:
            return ""   # one or more whole groups counted in the value of the first note
        total = sum((self._written(e) for e in notes), Fraction(0))
        return next((t for t, q in TYPE_QUARTERS.items() if q * actual == total), "")

    def _tuplet_group_of(self, mi: int, pi: int, e) -> list:
        """Notes and rests of the tuplet that contains e."""
        from .musicxml_export import _tuplet_marks
        evs = [x for x in self.score.parts[pi].measures[mi].events if x.voice == e.voice and not x.tremolo_pair]
        marks = _tuplet_marks(evs)
        group: list = []
        for x in evs:
            if marks.get(x.id) in ("start", "single"):
                group = []
            if x.tuplet:
                group.append(x)
            if marks.get(x.id) in ("stop", "single"):
                if any(y is e for y in group):
                    return group
                group = []
        return [e]

    def _fill_tuplet(self, pi: int, mi: int, e, actual: int, normal: int, base: str) -> list:
        """Tuplet of `actual` values `base` in the time of `normal`, from e to the end of its measure
        at most. The following notes of the voice are taken until the tuplet is full, whatever their
        number; a rest that is too long is cut. A note that is too long is left out, and rests
        complete the tuplet. The time taken from rests (or from e, when it is longer than the whole
        tuplet) is given back after the tuplet, unless the measure was too long. Returns the events of the tuplet."""
        from .editing_passages import rests_for
        m = self.score.parts[pi].measures[mi]
        voice = [x for x in m.events if x.voice == e.voice and not x.grace]
        overflow = max(Fraction(0), sum((x.quarters() for x in voice), Fraction(0))
                       - self.score.expected_quarters(self.score.parts[pi], mi))
        left = TYPE_QUARTERS.get(base, Fraction(1)) * actual
        group, before, from_rests = [], Fraction(0), Fraction(0)
        spare = Fraction(0)    # end of a rest that was cut
        for x in voice[next(i for i, y in enumerate(voice) if y is e):]:
            if left <= 0 or x.measure_rest or x.tremolo_pair:
                break
            q = self._written(x)
            if q > left and x is e:
                # tuplet shorter than the note itself: the note takes the value counted
                before += x.quarters()
                from_rests += x.quarters()
                x.duration_type, x.dots = base, 0
                group.append(x)
                left -= self._written(x)
                continue
            if q > left:
                if not x.is_rest or x.tuplet:
                    break
                spare = q - left
                cut = rests_for(left, x.voice)
                pos = m.events.index(x)
                m.events[pos:pos + 1] = cut
                group += cut
                before += left
                from_rests += left
                left = Fraction(0)
                break
            group.append(x)
            before += x.quarters()
            if x.is_rest:
                from_rests += x.quarters()
            left -= q
        end = m.events.index(group[-1]) + 1
        if left > 0:
            pad = self._tuplet_rests(left, base, e.voice)
            m.events[end:end] = pad
            group += pad
            end += len(pad)
        for x in group:
            x.tuplet, x.tuplet_base = (actual, normal), base
        lost = before - sum((x.quarters() for x in group), Fraction(0)) - overflow
        back = spare + max(Fraction(0), min(lost, from_rests))
        if back > 0:
            m.events[end:end] = rests_for(back, e.voice)
        self._mark_tuplet_group(group)
        self._beam_tuplet(group, [(pi, mi)])
        self._finish(pi, [mi])
        return group

    @staticmethod
    def _tuplet_rests(q: Fraction, base: str, voice: int) -> list:
        """Rests that complete a tuplet: the short ones first, then one per value counted."""
        from .editing_passages import rests_for
        unit = TYPE_QUARTERS.get(base, Fraction(1))
        out = rests_for(q % unit, voice)
        out.reverse()
        return out + [Event(kind="rest", duration_type=base, voice=voice) for _ in range(int(q // unit))]

    def set_staff_groups(self, groups: list) -> bool:
        """Replaces the staff groups (brackets, braces, joined barlines)."""
        from .model import StaffGroup
        new = [StaffGroup(first=g.first, last=g.last, symbol=g.symbol, barline=g.barline, name=g.name)
               for g in groups]
        old = [(g.first, g.last, g.symbol, g.barline, g.name) for g in self.score.staff_groups]
        if old == [(g.first, g.last, g.symbol, g.barline, g.name) for g in new]:
            return False
        self._snapshot("Groupes de portées")
        self.score.staff_groups = new
        return True

    _DIVISI_RX = re.compile(r"^\s*(?:a\s*[2-4]\.?|à\s*[2-4]|zu\s*[2-4]|div\.?|divisi|div\.\s*a\s*[2-4]|"
                            r"unis\.?|unison|unisono|[1-4]\.?\s*(?:solo|only)?)\s*$", re.I)

    def split_part(self, pi: int | None = None, count: int = 0) -> bool:
        """Splits the instruments written on one staff ("Cor 1.2", "Trp 1.2.3"): one staff per
        instrument is added just below. Per measure:
        - several voices: voice 1 → 1st instrument, voice 2 → 2nd…, (fewer voices than
          instruments: the closest voice);
        - one voice in chords: notes distributed from top to bottom (fewer notes than
          instruments: the closest one);
        - lone note (unison, "a 2") and rests: on all staves.
        The "a 2", "div.", "unis." indications are removed; dynamics and other indications
        copied; the new staves join the groups of the original. count: number of instruments (0:
        based on the number, the voices and the chords)."""
        import copy as _copy
        from .model import Event, new_id
        if pi is None:
            loc = self.current()
            pi = loc[0] if loc else None
            if pi is None:
                rg = self.selected_part_range()
                pi = rg[0] if rg else None
        if pi is None or not (0 <= pi < len(self.score.parts)):
            return False
        src = self.score.parts[pi]
        nums = [x for x in re.split(r"[.,+/&\s]+", src.number or "") if x]
        if count < 2:
            nv = max((len({e.voice for e in m.events}) for m in src.measures), default=1)
            nc = max((len(e.notes) for m in src.measures for e in m.events), default=1)
            count = len(nums) if len(nums) >= 2 else max(2, min(4, max(nv, nc)))
        count = max(2, min(6, count))
        self._snapshot("Séparer les instruments de la portée")
        if len(nums) >= count:
            labels = nums[:count - 1] + [".".join(nums[count - 1:])]
        elif nums and nums[0].isdigit():
            labels = [str(int(nums[0]) + k) for k in range(count)]
        else:
            labels = [str(k + 1) for k in range(count)]
        copies = [_copy.deepcopy(src) for _ in range(count - 1)]
        parts = [src] + copies
        for k, P in enumerate(parts):
            P.number = labels[k]
            if k:
                P.id = new_id("P")
                P.labels = []

        def midi(n):
            try:
                return n.pitch.midi()
            except Exception:  # noqa: BLE001
                return 0

        def pick(k, size):  # element (0 = top) for instrument k out of count
            return 0 if size <= 1 else round(k * (size - 1) / (count - 1))

        for mi in range(len(src.measures)):
            ms = [P.measures[mi] for P in parts]
            voices = sorted({e.voice for e in ms[0].events})
            for k, m in enumerate(ms):
                if len(voices) >= 2:
                    keepv = voices[pick(k, len(voices))]
                    evs = [e for e in m.events if e.voice == keepv]
                    for e in evs:
                        e.voice = 1
                    m.directions = [d for d in m.directions
                                    if d.event_id is None or any(d.event_id == e.id for e in evs)]
                    m.events = evs
                else:
                    for e in m.events:
                        if not e.is_rest and len(e.notes) >= 2:
                            order = sorted(e.notes, key=midi, reverse=True)
                            e.notes = [order[pick(k, len(order))]]
                if not m.events:
                    m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
                # sharing indications that became useless
                m.directions = [d for d in m.directions
                                if not (d.kind in ("text", "technique")
                                        and self._DIVISI_RX.match(str(d.value or "")))]
                if k:
                    m.id = new_id("m")
                    remap = {}
                    for e in m.events:
                        old = e.id
                        e.id = new_id("r")
                        remap[old] = e.id
                        for n in e.notes:
                            n.id = new_id("n")
                    for dr in m.directions:
                        dr.id = new_id("d")
                        if dr.event_id:
                            dr.event_id = remap.get(dr.event_id)
        for k, P in enumerate(copies):
            self.score.parts.insert(pi + 1 + k, P)
        for g in self.score.staff_groups:
            if g.last == src.id:
                g.last = copies[-1].id
        self.select(None)
        return True

    def selected_part_range(self):
        """Parts covered by the selection (measures, passage or elements): (first, last) as
        indices, or None."""
        pis = {pi for pi, _ in (self.selected_measures() or [])}
        if not pis:
            for eid in [self.selection] + list(getattr(self, "extra", []) or []):
                loc = self.locate(eid) if eid else None
                if loc:
                    pis.add(loc[0])
        return (min(pis), max(pis)) if pis else None

    def group_selected_staves(self, symbol: str, barline: bool = True) -> bool:
        """Groups the staves of the selection (bracket, brace, secondary bracket, line); replaces a
        group with the same sign on the same staves and removes those that would overlap the new
        one."""
        rg = self.selected_part_range()
        if rg is None or len(self.score.parts) < 2:
            return False
        a, b = rg
        if a == b and symbol not in ("brace", "bracket", "square"):
            return False
        idx = {p.id: k for k, p in enumerate(self.score.parts)}
        keep = []
        for g in self.score.staff_groups:
            x, y = idx.get(g.first), idx.get(g.last)
            if x is None or y is None:
                continue
            x, y = min(x, y), max(x, y)
            if (x, y) == (a, b) and (g.symbol == symbol or (symbol != "square") == (g.symbol != "square")):
                continue  # same staves: replaced
            if x < a <= y < b or a < x <= b < y:
                continue  # overlap: removed
            keep.append(g)
        from .model import StaffGroup
        keep.append(StaffGroup(first=self.score.parts[a].id, last=self.score.parts[b].id, symbol=symbol,
                               barline=barline))
        return self.set_staff_groups(keep)

    def ungroup_selected_staves(self) -> bool:
        """Removes the groups whose staves are all in the selection (or, failing that, the smallest
        group containing the selection)."""
        rg = self.selected_part_range()
        if rg is None:
            return False
        a, b = rg
        idx = {p.id: k for k, p in enumerate(self.score.parts)}
        spans = []
        for g in self.score.staff_groups:
            x, y = idx.get(g.first), idx.get(g.last)
            if x is not None and y is not None:
                spans.append((min(x, y), max(x, y), g))
        inside = [g for x, y, g in spans if a <= x and y <= b]
        if not inside:
            cont = sorted([(y - x, g) for x, y, g in spans if x <= a and b <= y], key=lambda t: t[0])
            inside = [cont[0][1]] if cont else []
        if not inside:
            return False
        return self.set_staff_groups([g for g in self.score.staff_groups if g not in inside])

    def toggle_tuplet(self, actual: int = 3, normal: int = 2, base: str = "") -> bool:
        """Tuplet from the selected note. The ratio counts the value of this note (an eighth: three
        eighths in the time of two), or base if it is given. Same ratio again without base: the
        tuplet of the note is removed."""
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, _ = loc
        if e.grace or e.measure_rest or e.tremolo_pair:
            return False
        self._snapshot("N-olet")
        if e.tuplet and tuple(e.tuplet) == (actual, normal) and not base:
            for x in self._tuplet_group_of(mi, pi, e):
                x.tuplet, x.tuplet_base, x.tuplet_start = None, "", False
            self._beam_tuplet([], [(pi, mi)])
            self._finish(pi, [mi])
            return True
        self._fill_tuplet(pi, mi, e, actual, normal, base or e.duration_type)
        return True

    def toggle_rest(self) -> bool:
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, _ = loc
        part = self.score.parts[pi]
        self._snapshot("Note/silence")
        if e.is_rest:
            clef, _, _ = self.score.attributes_at(part, mi)
            n = Note(pitch=Pitch.from_diatonic(clef.bottom_line_diatonic() + 4))
            e.kind, e.notes, e.measure_rest = "note", [n], False
            if e.duration_type not in TYPES:
                e.duration_type = "whole"
            self.selection = n.id
        else:
            e.kind, e.notes = "rest", []
            e.beam_group = None
            self.selection = e.id
        self._finish(pi, [mi])
        return True

    def set_measure_rest(self) -> bool:
        loc = self.current()
        if not loc:
            return False
        pi, mi = loc[0], loc[1]
        m = self.score.parts[pi].measures[mi]
        self._snapshot("Pause de mesure")
        r = Event(kind="rest", duration_type="whole", measure_rest=True)
        m.events = [r]
        self.selection = r.id
        return True

    def set_multirest(self, n: int) -> bool:
        """Turns the selected measure into an n-measure rest ("H" bar). The missing measures are
        added in all parts; if the rest gets shorter, the extra rest measures are removed when
        all parts rest at that place. n = 1: rest expanded into single measures."""
        loc = self.current()
        if not loc or n < 1:
            return False
        pi, mi = loc[0], loc[1]
        part = self.score.parts[pi]
        self._snapshot("Pause multiple")

        def is_rest(m):
            return bool(m.events) and all(e.is_rest and e.measure_rest for e in m.events)
        m = part.measures[mi]
        # current extent of the rest
        k = 1
        if m.multi_rest > 1:
            while k < m.multi_rest and mi + k < len(part.measures) and is_rest(part.measures[mi + k]):
                k += 1
        r = Event(kind="rest", duration_type="whole", measure_rest=True)
        m.events = [r]
        m.multi_rest = n if n > 1 else 0
        if n > k:
            for p in self.score.parts:
                at = min(mi + k, len(p.measures))
                for _ in range(n - k):
                    p.measures.insert(at, Measure(events=[Event(kind="rest", duration_type="whole",
                                                                measure_rest=True)]))
        elif 1 < n < k:
            span = range(mi + n, mi + k)
            if all(j < len(p.measures) and is_rest(p.measures[j]) for p in self.score.parts for j in span):
                for p in self.score.parts:
                    del p.measures[mi + n: mi + k]
        self.selection = r.id
        renumber(self.score)
        return True

    # --------------------------------------------------------------- hauteurs
    def _target_notes(self):
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return None, []
        pi, mi, e, n = loc
        return loc, ([n] if n is not None and self.selection == n.id else list(e.notes))

    def move_pitch(self, steps: int) -> bool:
        loc, notes = self._target_notes()
        if not notes:
            return False
        pi, mi = loc[0], loc[1]
        self._snapshot("Hauteur", cells=[(pi, mi)])
        octave = steps % 7 == 0
        for n in notes:
            # octave: the same note (alteration kept); otherwise the natural degree
            n.pitch = Pitch.from_diatonic(n.pitch.diatonic() + steps, n.pitch.alter if octave else 0)
            n.accidental = None
        if octave:
            display_accidentals(self.score, self.score.parts[pi], mi)
        self._finish(pi, [mi])
        return True

    def move_chromatic(self, semitones: int) -> bool:
        """Raises / lowers by a semitone (sharps going up, flats going down, like Dorico); the
        displayed accidental is recomputed."""
        loc, notes = self._target_notes()
        if not notes:
            return False
        pi, mi = loc[0], loc[1]
        self._snapshot("Hauteur (chromatique)", cells=[(pi, mi)])
        for n in notes:
            n.pitch = chromatic_step(n.pitch, semitones)
        part = self.score.parts[pi]
        display_accidentals(self.score, part, mi)
        self._finish(pi, [mi])
        return True

    def set_accidental(self, acc: Optional[str]) -> bool:
        loc, notes = self._target_notes()
        if not notes:
            return False
        pi, mi = loc[0], loc[1]
        self._snapshot("Altération", cells=[(pi, mi)])
        for n in notes:
            new = None if (acc is None or n.accidental == acc) else acc
            if new is not None and new != n.accidental and n.bbox is not None:
                self._record("accidental", new, n.bbox)
            n.accidental = new
        self._finish(pi, [mi])
        return True

    def _nearest_pitch(self, step: str, ref: Pitch, above: Optional[bool] = None) -> Pitch:
        best = None
        for octv in range(ref.octave - 2, ref.octave + 3):
            p = Pitch(step, octv)
            dd = p.diatonic() - ref.diatonic()
            if above is True and dd <= 0:
                continue
            if above is False and dd >= 0:
                continue
            if best is None or abs(dd) < abs(best.diatonic() - ref.diatonic()):
                best = p
        return best

    def _ref_pitch(self, pi, mi, e) -> Pitch:
        if e is not None and e.notes:
            return max(e.notes, key=lambda n: n.pitch.diatonic()).pitch
        seq = self._voice_sequence(pi, e.voice if e else 1)
        if e is not None:
            idx = next((i for i, (_, x) in enumerate(seq) if x is e), 0)
            for _, x in reversed(seq[:idx]):
                if x.notes:
                    return x.notes[0].pitch
        clef, _, _ = self.score.attributes_at(self.score.parts[pi], mi)
        return Pitch.from_diatonic(clef.bottom_line_diatonic() + 4)

    def insert_note_after(self, step: str, rest: bool = False, dtype: Optional[str] = None,
                          dots: Optional[int] = None, grace: str = "", voice: Optional[int] = None) -> bool:
        """Inserts a note (or a rest) after the selected element; a selected measure: at the start
        of the measure. dtype / dots: input duration (insert mode), otherwise that of the selected
        element. voice: input voice (insert mode); selected element in another voice: the note goes
        into this voice at the time of the selected element (see insert_in_voice)."""
        loc = self.current()
        if not loc:
            return False
        pi, mi, e, _ = loc
        if voice and (e.voice if e is not None else 1) != voice and not grace:
            return self.insert_in_voice(step, voice, rest, dtype, dots)
        part = self.score.parts[pi]
        m = part.measures[mi]
        self._snapshot("Insertion", cells=[(pi, mi)])
        if e is None:
            ref = self._ref_pitch(pi, mi, None)
            new = Event(kind="rest" if rest else "note", duration_type=dtype or "quarter", dots=dots or 0)
            pos = 0
            # a whole-measure rest makes room for the entered notes
            if m.events and all(x.measure_rest for x in m.events):
                m.events = []
        else:
            ref = self._ref_pitch(pi, mi, e)
            new = Event(kind="rest" if rest else "note",
                        duration_type=dtype or (e.duration_type if not e.measure_rest else "quarter"),
                        dots=e.dots if dots is None and dtype is None else (dots or 0), voice=e.voice)
            pos = m.events.index(e) + 1
            if e.measure_rest:
                m.events.remove(e)
                pos = 0
        if grace and not rest:
            self._make_grace(new, e, grace)
        if not rest:
            n = Note(pitch=self._nearest_pitch(step, ref))
            new.notes = [n]
            self.selection = n.id
        else:
            self.selection = new.id
        if not new.grace and e is not None and e.tuplet:
            self._take_tuplet_rests(m, e, new)
            pos = m.events.index(e) + 1
        m.events.insert(pos, new)
        self._finish(pi, [mi])
        return True

    def _take_tuplet_rests(self, m, e, new) -> None:
        """Note entered after e, inside a tuplet: it takes the place of the rests that follow e in
        this tuplet, when they are long enough."""
        need, taken = self._written(new), []
        seq = [x for x in m.events if x.voice == e.voice and not x.grace]
        for x in seq[next((i for i, y in enumerate(seq) if y is e), len(seq)) + 1:]:
            if need <= 0 or not x.is_rest or x.tuplet != e.tuplet or x.tuplet_start \
                    or x.tuplet_base != e.tuplet_base:
                break
            taken.append(x)
            need -= self._written(x)
        if need > 0 or not taken:
            return
        new.tuplet, new.tuplet_base = e.tuplet, e.tuplet_base
        rest = self._tuplet_rests(-need, e.tuplet_base or e.duration_type, e.voice)
        for x in rest:
            x.tuplet, x.tuplet_base = e.tuplet, e.tuplet_base
        pos = m.events.index(taken[0])
        m.events[pos:pos] = rest
        for x in taken:
            m.events.remove(x)
        if not new.is_rest and new.duration_type in TYPE_BEAMS_ and not e.is_rest and e.duration_type in TYPE_BEAMS_:
            e.beam_group = new.beam_group = e.beam_group or new_id("b")

    def insert_in_voice(self, step: str, voice: int, rest: bool = False, dtype: Optional[str] = None,
                        dots: Optional[int] = None) -> bool:
        """Insert mode, input voice other than that of the selected element (e.g. voice 2 under a
        note of voice 1): the note goes into this voice at the time where the selected element
        starts (start of the measure if a measure is selected). The voice is created with rests up
        to there if needed; a rest of the voice at this place gives way to the note. The following
        notes are entered after it, in the same voice."""
        from .editing_passages import rests_for
        loc = self.current()
        if not loc:
            return False
        pi, mi, e, _ = loc
        part = self.score.parts[pi]
        m = part.measures[mi]
        # time of the selected element in its voice
        t = Fraction(0)
        if e is not None and not e.measure_rest:
            for x in m.voice_events(e.voice):
                if x is e:
                    break
                if not x.grace:
                    t += x.quarters()
        self._snapshot("Insertion", cells=[(pi, mi)])
        new = Event(kind="rest" if rest else "note",
                    duration_type=dtype or (e.duration_type if e is not None and not e.measure_rest else "quarter"),
                    dots=dots or 0, voice=voice)
        if not rest:
            ref = self._ref_pitch(pi, mi, e)
            new.notes = [Note(pitch=self._nearest_pitch(step, ref))]
        q = new.quarters()
        cur = m.voice_events(voice)
        if cur and all(x.measure_rest for x in cur):
            for x in cur:
                m.events.remove(x)
            cur = []
        pos_t, k_list = Fraction(0), None
        for k, x in enumerate(cur):
            if x.grace:
                continue
            end = pos_t + x.quarters()
            if pos_t >= t:
                k_list = k   # first event of the voice at (or after) this time: the note goes before it
                if x.is_rest and pos_t == t and x.quarters() >= q:
                    # rest at this place: the note takes its place, the rest of its duration stays a rest
                    idx = m.events.index(x)
                    m.events[idx:idx + 1] = [new] + rests_for(x.quarters() - q, voice)
                    k_list = -1
                break
            if x.is_rest and end > t and end - t >= q:
                # rest that covers this time: split around the note
                idx = m.events.index(x)
                m.events[idx:idx + 1] = rests_for(t - pos_t, voice) + [new] + rests_for(end - t - q, voice)
                k_list = -1
                break
            pos_t = end
        if k_list is None:
            # after the last event of the voice (or new voice): rests up to this time
            fill = rests_for(t - pos_t, voice) if t > pos_t else []
            idx = (m.events.index(cur[-1]) + 1) if cur else len(m.events)
            m.events[idx:idx] = fill + [new]
        elif k_list >= 0:
            m.events.insert(m.events.index(cur[k_list]), new)
        self.selection = new.notes[0].id if new.notes else new.id
        self.extra = []
        self.anchor = self.selection
        self._finish(pi, [mi])
        return True

    @staticmethod
    def _make_grace(new: Event, prev: Optional[Event], kind: str) -> None:
        """Entered grace note (kind: "slash" slashed, "appo" appoggiatura); consecutive flagged grace
        notes are beamed together."""
        new.grace = True
        new.grace_slash = kind == "slash"
        if new.duration_type in ("whole", "half", "quarter") and kind == "slash":
            new.duration_type = "eighth"
        new.dots = 0
        if prev is not None and prev.grace and new.duration_type in TYPE_BEAMS_ and \
                prev.duration_type in TYPE_BEAMS_ and not prev.is_rest:
            if not prev.beam_group:
                prev.beam_group = new_id("g")
            new.beam_group = prev.beam_group

    def insert_at(self, pi: int, mi: int, after_id: Optional[str], diatonic: Optional[int],
                  dtype: str = "quarter", dots: int = 0, rest: bool = False, grace: str = "") -> bool:
        """Mouse insertion (insert mode): note of a given diatonic pitch (or rest) after the element
        after_id of measure mi, or at the start of the measure."""
        if not (0 <= pi < len(self.score.parts)) or not (0 <= mi < len(self.score.parts[pi].measures)):
            return False
        m = self.score.parts[pi].measures[mi]
        pos, voice = 0, 1
        if after_id:
            for k, x in enumerate(m.events):
                if x.id == after_id or any(n.id == after_id for n in x.notes):
                    pos, voice = k + 1, x.voice
                    break
        self._snapshot("Insertion", cells=[(pi, mi)])
        if m.events and all(x.measure_rest for x in m.events):
            m.events = []
            pos = 0
        new = Event(kind="rest" if rest or diatonic is None else "note", duration_type=dtype, dots=dots,
                    voice=voice)
        if grace and new.kind == "note":
            self._make_grace(new, m.events[pos - 1] if 0 < pos <= len(m.events) else None, grace)
        if new.kind == "note":
            n = Note(pitch=Pitch.from_diatonic(int(diatonic)))
            new.notes = [n]
            self.selection = n.id
        else:
            self.selection = new.id
        m.events.insert(min(pos, len(m.events)), new)
        self.extra = []
        self.anchor = self.selection
        self._finish(pi, [mi])
        return True

    def remove_event(self) -> bool:
        """Removes the selected element from the measure (insert mode: Backspace); the cursor goes
        back to the previous element."""
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, _ = loc
        m = self.score.parts[pi].measures[mi]
        prev = self.neighbour(-1)
        self._snapshot("Suppression", cells=[(pi, mi)])
        m.events.remove(e)
        gone = set(e.element_ids()) | {e.id}
        m.directions = [d for d in m.directions if d.event_id not in gone]
        self.selection = prev if prev and self.locate(prev) else m.id
        self.extra = []
        self._finish(pi, [mi])
        return True

    def add_to_chord(self, step: str) -> bool:
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return False
        pi, mi, e, _ = loc
        self._snapshot("Accord", cells=[(pi, mi)])
        top = max(e.notes, key=lambda n: n.pitch.diatonic()).pitch
        n = Note(pitch=self._nearest_pitch(step, top, above=True))
        e.notes.append(n)
        e.notes.sort(key=lambda x: x.pitch.diatonic())
        self.selection = n.id
        self._finish(pi, [mi])
        return True

    def add_interval(self, steps: int) -> bool:
        """Adds a note to the chord at the given interval, in steps (2 = third above, -2 = third
        below…) from the selected note, otherwise from the highest note (above) or the lowest
        (below)."""
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return False
        pi, mi, e, n = loc
        self._snapshot("Intervalle", cells=[(pi, mi)])
        pick = max if steps >= 0 else min
        base = n.pitch if n is not None else pick(e.notes, key=lambda x: x.pitch.diatonic()).pitch
        nn = Note(pitch=Pitch.from_diatonic(base.diatonic() + steps))
        e.notes.append(nn)
        e.notes.sort(key=lambda x: x.pitch.diatonic())
        self.selection = nn.id
        self._finish(pi, [mi])
        return True

    def _find_direction(self, did: str):
        for pi, p in enumerate(self.score.parts):
            for mi, m in enumerate(p.measures):
                for dr in m.directions:
                    if dr.id == did:
                        return pi, mi, dr
        return None

    def selected_directions(self) -> list:
        """All selected markings (dynamics, hairpins…): [(part, measure, marking)]."""
        multi = getattr(self, "dir_multi", None)
        if multi and self.selection in multi:
            return [x for x in (self._find_direction(i) for i in multi) if x is not None]
        sd = self.selected_direction()
        return [sd] if sd is not None else []

    def select_directions(self, ids) -> int:
        """Several markings at once (Ctrl+click, rectangle, filter). Returns their number."""
        ids = list(dict.fromkeys(i for i in ids if self._find_direction(i) is not None))
        if not ids:
            return 0
        self.select(ids[-1])
        self.dir_multi = ids if len(ids) > 1 else None
        return len(ids)

    def toggle_direction(self, did: str) -> int:
        """Ctrl+click on a marking: added to the selected markings, or removed."""
        cur = [d.id for _, _, d in self.selected_directions()]
        if did in cur:
            cur.remove(did)
        else:
            cur.append(did)
        if not cur:
            self.select(None)
            return 0
        return self.select_directions(cur)

    def delete_directions(self, ids) -> bool:
        """Deletes several markings (one undo step)."""
        ids = [i for i in ids if self._find_direction(i) is not None]
        if not ids:
            return False
        self._snapshot("Suppression des indications")
        batch, self._batch = self._batch, True
        try:
            first = self._find_direction(ids[0])
            for i in ids:
                self.remove_direction(i)
        finally:
            self._batch = batch
        self.select(self.score.parts[first[0]].measures[first[1]].id)
        return True

    def set_directions_value(self, value: str) -> bool:
        """New value for the selected dynamics (the other markings are left as they are)."""
        sel = [(pi, mi, d) for pi, mi, d in self.selected_directions() if d.kind == "dynamic" and d.value != value]
        if not sel or not value.strip():
            return False
        self._snapshot("Nuances")
        for _, _, d in sel:
            if d.bbox is not None:
                self._record("dynamic", value, d.bbox)
            d.value = value.strip()
        return True

    def selected_direction(self):
        """(part, measure, marking) if the selection is a marking."""
        if not self.selection:
            return None
        for pi, p in enumerate(self.score.parts):
            for mi, m in enumerate(p.measures):
                for dr in m.directions:
                    if dr.id == self.selection:
                        return pi, mi, dr
        return None

    def delete(self, keep_rest: bool = False) -> bool:
        """Delete: the note (or chord) disappears from the voice; keep_rest (Ctrl+Delete): it is
        replaced by a rest of the same duration. A chord note: removed alone."""
        sds = self.selected_directions()
        if len(sds) > 1:
            return self.delete_directions([d.id for _, _, d in sds])
        sd = self.selected_direction()
        if sd is not None:
            pi, mi, dr = sd
            ok = self.remove_direction(dr.id)
            self.selection = self.score.parts[pi].measures[mi].id
            return ok
        loc = self.current()
        if not loc:
            return False
        pi, mi, e, n = loc
        m = self.score.parts[pi].measures[mi]
        if e is None:
            return self.delete_measure()
        self._snapshot("Suppression", cells=[(pi, mi)])
        if n is not None and self.selection == n.id and len(e.notes) > 1:
            e.notes.remove(n)
            self.selection = e.notes[0].id
        elif not e.is_rest and (keep_rest or e.measure_rest):
            e.kind, e.notes = "rest", []
            e.beam_group = None
            self.selection = e.id
        else:
            if not e.is_rest:
                # the previous note of the voice is no longer tied to it
                seq = [x for x in m.voice_events(e.voice) if not x.grace]
                k = next((i for i, x in enumerate(seq) if x is e), 0)
                if k > 0:
                    for nt in seq[k - 1].notes:
                        nt.tie_start = False
                for dr in m.directions:
                    if dr.event_id == e.id:
                        dr.event_id = None
            idx = m.events.index(e)
            m.events.remove(e)
            rest_ids = [x.element_ids()[0] for x in m.events]
            self.selection = rest_ids[min(idx, len(rest_ids) - 1)] if rest_ids else m.id
        self._finish(pi, [mi])
        return True

    def _selected_note_events(self) -> list:
        """Notes of the multiple selection (or of the selected measures), in score order, of the
        same part: [(pi, mi, event)]."""
        out = []
        ids = self.selected_ids()
        if len(ids) >= 2:
            for i in ids:
                loc = self.locate(i)
                if loc and loc[2] is not None and not loc[2].is_rest and \
                        all(loc[2] is not x[2] for x in out):
                    out.append((loc[0], loc[1], loc[2]))
        elif self.selected_measures():
            for pi, mi in sorted(self.selected_measures()):
                m = self.score.parts[pi].measures[mi]
                out += [(pi, mi, e) for e in m.events if not e.is_rest and not e.grace]
        if out:
            pi0 = out[0][0]
            out = [x for x in out if x[0] == pi0]
        return out

    @staticmethod
    def _tie_pair(n, nxt, on: bool) -> bool:
        """Tie from note n to the same note (same name, same octave, same accidental) of the next
        event. Without an identical note, no tie: F♯ and F♮ are two different notes. Returns True
        if the tie is placed (or removed)."""
        if not on:
            n.tie_start = False
            if nxt is not None:
                for n2 in nxt.notes:
                    if n2.pitch.step == n.pitch.step and n2.pitch.octave == n.pitch.octave:
                        n2.tie_stop = False
            return True
        if nxt is None:
            return False
        same = [n2 for n2 in nxt.notes if n2.pitch.step == n.pitch.step and n2.pitch.octave == n.pitch.octave
                and (n2.pitch.alter or 0) == (n.pitch.alter or 0)]
        if not same and (n.pitch.alter or 0):
            # first note altered, the second not (accidental omitted, as it is carried by the tie in the
            # engraving, or not read): the tie is placed and the tied note takes the accidental
            same = [n2 for n2 in nxt.notes if n2.pitch.step == n.pitch.step and n2.pitch.octave == n.pitch.octave
                    and not (n2.pitch.alter or 0)]
            for n2 in same:
                n2.pitch.alter = n.pitch.alter
        if not same:
            return False
        n.tie_start = True
        for n2 in same:
            n2.tie_stop = True
        return True

    def toggle_tie(self) -> bool:
        multi = self._selected_note_events()
        if len(multi) >= 2:
            # several notes: each tied to the next (the last, to nothing)
            pi = multi[0][0]
            seqs = {}
            pairs = []
            for k, (pi_, mi, e) in enumerate(multi[:-1]):
                seq = seqs.setdefault(e.voice, self._voice_sequence(pi, e.voice))
                idx = next((i for i, (_, x) in enumerate(seq) if x is e), None)
                nxt = seq[idx + 1][1] if idx is not None and idx + 1 < len(seq) else None
                pairs.append((mi, e, nxt))
                if nxt is not None:
                    seqs.setdefault("_mis", set()).add(seq[idx + 1][0])
            on = not all(n.tie_start for _, e, _ in pairs for n in e.notes)
            self._snapshot("Liaisons")
            done = 0
            for mi, e, nxt in pairs:
                for n in e.notes:
                    done += self._tie_pair(n, nxt if (nxt is not None and not nxt.is_rest) else None, on)
            self.last_message = "" if done else "Aucune note identique à lier (même nom, octave et altération)."
            self._finish(pi, sorted({mi for _, mi, _ in multi} | seqs.get("_mis", set())))
            return True
        loc, notes = self._target_notes()
        if not notes:
            return False
        pi, mi, e, _ = loc
        seq = self._voice_sequence(pi, e.voice)
        idx = next(i for i, (_, x) in enumerate(seq) if x is e)
        nxt = seq[idx + 1][1] if idx + 1 < len(seq) else None
        self._snapshot("Liaison")
        done = 0
        for n in notes:
            done += self._tie_pair(n, nxt if (nxt is not None and not nxt.is_rest) else None, not n.tie_start)
        self.last_message = "" if done else "Pas de liaison : la note suivante n'est pas identique (nom, octave, altération)."
        mis = [mi] + ([seq[idx + 1][0]] if nxt is not None and seq[idx + 1][0] != mi else [])
        self._finish(pi, mis)
        return True

    def slur_action(self) -> str:
        """S key. Returns a message describing the action performed (or '' if nothing).
        - tie on the note → turned into a phrasing slur;
        - phrasing start already on the note → slur deleted;
        - otherwise, 1st press: pending start; 2nd press on another note: end.
        Several selected notes: the slur goes from the first to the last."""
        span = self._selection_span()
        if span is None:
            ev_ = self._selected_note_events()
            if len(ev_) >= 2:
                span = ((ev_[0][0], ev_[0][1], ev_[0][2]), (ev_[-1][0], ev_[-1][1], ev_[-1][2]))
        if span is not None:
            (pa, ma, a), (pb, mb, b) = span
            self.pending_slur = None
            self._snapshot("Liaison de phrasé")
            a.slur_start += 1
            b.slur_stop += 1
            return "Liaison de phrasé ajoutée sur la sélection."
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return ""
        pi, mi, e, _ = loc
        seq = self._voice_sequence(pi, e.voice)
        pos = {id(x): i for i, (_, x) in enumerate(seq)}
        if self.pending_slur:
            start = self.locate(self.pending_slur)
            self.pending_slur = None
            if start and start[2] is not None and start[2] is not e and id(start[2]) in pos:
                a, b = start[2], e
                if pos[id(a)] > pos[id(b)]:
                    a, b = b, a
                self._snapshot("Liaison de phrasé")
                a.slur_start += 1
                b.slur_stop += 1
                return "Liaison de phrasé ajoutée."
            return "Liaison annulée."
        nxt = seq[pos[id(e)] + 1][1] if pos[id(e)] + 1 < len(seq) else None
        nxt_note = next((x for _, x in seq[pos[id(e)] + 1:] if not x.is_rest), None)
        tied = [n for n in e.notes if n.tie_start]
        if tied:
            self._snapshot("Prolongation → phrasé")
            for n in tied:
                n.tie_start = False
                if nxt is not None:
                    for n2 in nxt.notes:
                        if n2.pitch.diatonic() == n.pitch.diatonic():
                            n2.tie_stop = False
            if nxt is not None:
                e.slur_start += 1
                nxt.slur_stop += 1
            self._finish(pi, list(range(mi, min(mi + 2, len(self.score.parts[pi].measures)))))
            return "Liaison de prolongation transformée en liaison de phrasé."
        if e.slur_start:
            self._snapshot("Suppression de liaison")
            e.slur_start -= 1
            depth = 1
            for _, x in seq[pos[id(e)] + 1:]:
                if x.slur_stop and depth == 1:
                    x.slur_stop -= 1
                    break
                depth += x.slur_start - x.slur_stop
            return "Liaison de phrasé supprimée."
        if nxt_note is not None:
            # a single selected note: slur up to the next note
            self._snapshot("Liaison de phrasé")
            e.slur_start += 1
            nxt_note.slur_stop += 1
            return "Liaison de phrasé ajoutée jusqu'à la note suivante (Alt+Maj+→ pour l'allonger)."
        return "Pas de note après celle-ci pour terminer la liaison."

    # ------------------------------------------------------------ indications
    def _event_of_selection(self):
        loc = self.current()
        if not loc or loc[2] is None:
            return None
        return loc

    def attached_directions(self, e: Event) -> list[tuple[Measure, Direction]]:
        out = []
        for p in self.score.parts:
            for m in p.measures:
                if any(x is e for x in m.events):
                    out += [(m, dr) for dr in m.directions if dr.event_id == e.id]
        return out

    def set_dynamic(self, value: Optional[str]) -> bool:
        """Dynamic of the selected note (replaces the previous one; None: removes the dynamics and
        hairpins attached to the note). Selected dynamics (markings): their value is replaced
        (None: they are deleted)."""
        sds = self.selected_directions()
        if sds:
            if value is None:
                return self.delete_directions([d.id for _, _, d in sds])
            return self.set_directions_value(value)
        loc = self._event_of_selection()
        if not loc:
            return False
        pi, mi, e, _ = loc
        m = self.score.parts[pi].measures[mi]
        self._snapshot("Nuance" if value else "Retrait des nuances", cells=[(pi, mi)] if value else None)
        for _, dr in self.attached_directions(e):
            if dr.kind == "dynamic" and dr.bbox is not None and dr.value != value:
                self._record("dynamic" if value else "not_dynamic", value or "", dr.bbox)
        if value is None:
            ids = {dr.id for _, dr in self.attached_directions(e) if dr.kind in ("dynamic", "wedge", "dyntext")}
            # hairpin: its end is removed too
            for p in self.score.parts:
                for mm in p.measures:
                    mm.directions = [d for d in mm.directions if d.id not in ids]
            self._drop_orphan_wedges(pi)
            return True
        m.directions = [d for d in m.directions if not (d.event_id == e.id and d.kind == "dynamic")]
        m.directions.append(Direction(kind="dynamic", value=value, placement="below", event_id=e.id, voice=e.voice))
        return True

    def add_text(self, kind: str, value: str, tempo_type: str = "", bpm: int = 0) -> bool:
        loc = self._event_of_selection()
        if not loc or not value:
            return False
        pi, mi, e, _ = loc
        m = self.score.parts[pi].measures[mi]
        self._snapshot("Texte")
        place = "below" if kind == "dyntext" else "above"
        m.directions.append(Direction(kind=kind, value=value, placement=place, event_id=e.id, voice=e.voice,
                                      tempo_type=tempo_type, bpm=bpm))
        return True

    def move_direction(self, step: int) -> bool:
        """Selected marking (not a hairpin) attached to the next (step = 1) or previous (-1) note,
        like ←/→ in MuseScore; it may change measure."""
        sd = self.selected_direction()
        if sd is None or sd[2].kind == "wedge":
            return False
        pi, mi, d = sd
        part = self.score.parts[pi]
        seq = [(k, e) for k, m in enumerate(part.measures) for e in m.events
               if not e.grace and e.voice == (d.voice or 1)]
        if not seq:
            seq = [(k, e) for k, m in enumerate(part.measures) for e in m.events if not e.grace]
        idx = None
        for j, (k, e) in enumerate(seq):
            if k == mi and (e.id == d.event_id or (d.event_id is None)):
                idx = j
                break
        if idx is None:
            idx = next((j for j, (k, _) in enumerate(seq) if k >= mi), len(seq) - 1)
        j = idx + step
        if not (0 <= j < len(seq)):
            return False
        k, e = seq[j]
        self._snapshot("Déplacement de l'indication")
        part.measures[mi].directions.remove(d)
        d.event_id = e.id
        d.after = False
        d.voice = e.voice
        d.bbox = None
        part.measures[k].directions.append(d)
        return True

    def remove_direction(self, did: str) -> bool:
        for pi, p in enumerate(self.score.parts):
            for m in p.measures:
                for dr in m.directions:
                    if dr.id == did:
                        self._snapshot("Suppression d'une indication")
                        if dr.kind == "dynamic" and dr.bbox is not None:
                            self._record("not_dynamic", "", dr.bbox)
                        if dr.kind == "octave" and not dr.value.startswith("stop"):
                            self._remove_octave_line(pi, m, dr)
                            return True
                        if dr.kind == "movement":
                            from . import movements
                            return movements.remove_mark(self.score, dr)   # (barline restored)
                        m.directions.remove(dr)
                        if dr.kind == "wedge":
                            self._drop_orphan_wedges(pi)
                        return True
        return False

    def set_movement(self, mi: int, title: str, first_title: Optional[str] = None) -> bool:
        """Change of movement at the start of measure mi (Barline menu), with its title; the start of
        the first movement is created at measure 1 if needed (first_title)."""
        from . import movements
        if not self.score.parts or not (0 <= mi < len(self.score.parts[0].measures)):
            return False
        self._snapshot("Changement de mouvement")
        dr = movements.set_mark(self.score, mi, title, first_title)
        self.selection = dr.id
        self.extra = []
        return True

    def rename_movement(self, mi: int, title: str) -> bool:
        """Title of the movement starting at measure mi changed (Export mode table)."""
        from . import movements
        title = (title or "").strip()
        cur = movements.at(self.score, mi)
        if not title or not self.score.parts or (cur is not None and cur[1].value.strip() == title):
            return False
        self._snapshot("Titre du mouvement")
        movements.set_mark(self.score, mi, title)
        return True

    def _remove_octave_line(self, pi: int, m0, start) -> None:
        """Octave line deleted (often misread): its end too, and the notes it covered go back to the
        written pitch (the reading had transposed them)."""
        from .octave_lines import SHIFTS, covered, find_stop
        part = self.score.parts[pi]
        mi0 = part.measures.index(m0)
        shift = SHIFTS.get(start.value, 0)
        stop = find_stop(part, mi0, start)
        touched = set()
        if shift:
            for mi, e in covered(part, mi0, start, stop):
                for nt in e.notes:
                    nt.pitch.octave -= shift
                touched.add(mi)
        m0.directions.remove(start)
        if stop:
            part.measures[stop[0]].directions.remove(stop[1])
        if touched:
            self._finish(pi, sorted(touched))

    def _drop_orphan_wedges(self, pi: int) -> None:
        """Removes hairpin ends without a start and starts without an end."""
        part = self.score.parts[pi]
        open_ = None
        for m in part.measures:
            for dr in list(m.directions):
                if dr.kind != "wedge":
                    continue
                if dr.value == "stop":
                    if open_ is None:
                        m.directions.remove(dr)
                    open_ = None
                else:
                    if open_ is not None:
                        open_[0].directions.remove(open_[1])
                    open_ = (m, dr)
        if open_ is not None:
            open_[0].directions.remove(open_[1])

    def _selection_span(self, allow_rests: bool = False):
        """Multiple selection: ((pi, mi, 1st event), (pi, mi, last)) in the same part, or None."""
        ids = self.selected_ids()
        if len(ids) < 2:
            return None
        locs = [self.locate(i) for i in ids]
        locs = [l for l in locs if l and l[2] is not None and (allow_rests or not l[2].is_rest)]
        if len(locs) < 2:
            return None
        pi = locs[0][0]
        locs = [l for l in locs if l[0] == pi]
        a, b = locs[0], locs[-1]
        if a[2] is b[2]:
            return None
        return (pi, a[1], a[2]), (pi, b[1], b[2])

    def wedge_action(self, kind: str) -> str:
        """Hairpin: over the selection (from the first to the last note), otherwise 1st press on the
        start note, 2nd on the end note."""
        span = self._selection_span(allow_rests=True)
        if span is not None:
            (pi, ma, a), (_, mb, b) = span
            self.pending_wedge = None
            self._snapshot("Soufflet")
            part = self.score.parts[pi]
            part.measures[ma].directions.append(Direction(kind="wedge", value=kind, event_id=a.id, voice=a.voice))
            part.measures[mb].directions.append(Direction(kind="wedge", value="stop", event_id=b.id, after=True,
                                                          voice=b.voice))
            return "Soufflet ajouté sur la sélection."
        loc = self._event_of_selection()
        if not loc:
            return ""
        pi, mi, e, _ = loc
        if self.pending_wedge:
            sid, k = self.pending_wedge
            self.pending_wedge = None
            st = self.locate(sid)
            if not st or st[2] is None or st[0] != pi:
                return "Soufflet annulé."
            a = (st[1], st[2])
            b = (mi, e)
            seq = [x for _, x in self._voice_sequence(pi, st[2].voice)] + \
                [x for _, x in self._voice_sequence(pi, e.voice) if e.voice != st[2].voice]
            order = {id(x): i for i, x in enumerate(seq)}
            if order.get(id(b[1]), 0) < order.get(id(a[1]), 0):
                a, b = b, a
            self._snapshot("Soufflet")
            part = self.score.parts[pi]
            part.measures[a[0]].directions.append(Direction(kind="wedge", value=k, event_id=a[1].id,
                                                            voice=a[1].voice))
            part.measures[b[0]].directions.append(Direction(kind="wedge", value="stop", event_id=b[1].id,
                                                            after=True, voice=b[1].voice))
            return "Soufflet ajouté."
        self.pending_wedge = (e.element_ids()[0], kind)
        return "Début du soufflet posé : sélectionnez la dernière note et appuyez de nouveau."

    def duplicate_direction_at(self, pi: int, mi: int, at_id: Optional[str]) -> bool:
        """Alt+click with a dynamic (or a text, a tempo) selected: copy attached to the clicked note
        (at_id), or to the start of the measure."""
        sd = self.selected_direction()
        if sd is None or not (0 <= pi < len(self.score.parts)) or not (0 <= mi < len(self.score.parts[pi].measures)):
            return False
        src = sd[2]
        if src.kind == "wedge":
            return False
        m = self.score.parts[pi].measures[mi]
        ev = None
        if at_id:
            loc = self.locate(at_id)
            if loc and loc[0] == pi and loc[1] == mi and loc[2] is not None:
                ev = loc[2]
        self._snapshot("Copie de l'indication")
        d = copy.deepcopy(src)
        d.id = new_id("d")
        d.bbox = None
        d.event_id = ev.id if ev is not None else None
        d.after = False
        d.voice = ev.voice if ev is not None else 1
        # not the same marking twice at the same place
        m.directions = [x for x in m.directions if not (x.kind == d.kind and x.event_id == d.event_id
                                                         and x.kind == "dynamic")]
        m.directions.append(d)
        self.selection = d.id
        self.extra = []
        return True

    def duplicate_at(self, pi: int, mi: int, pos: Optional[int], after_id: Optional[str]) -> bool:
        """Copy of the selected event (Alt+click) into measure mi of part pi, after the event
        after_id (or at the start of the measure). pos: vertical position (half staff spaces above
        the bottom line) of the highest note."""
        loc = self._event_of_selection()
        if not loc or not (0 <= pi < len(self.score.parts)) or not (0 <= mi < len(self.score.parts[pi].measures)):
            return False
        _, _, src, _ = loc
        part = self.score.parts[pi]
        m = part.measures[mi]
        self._snapshot("Copie")
        e = copy.deepcopy(src)
        e.id = new_id("r")
        e.bbox = None
        e.beam_group = None
        e.slur_start = e.slur_stop = 0
        e.measure_rest = False if not src.measure_rest else src.measure_rest
        e.multi_rest = 0
        for n in e.notes:
            n.id = new_id("n")
            n.bbox = None
            n.tie_start = n.tie_stop = False
        if pos is not None and e.notes:
            clef, _, _ = self.score.attributes_at(part, mi)
            top = max(n.pitch.diatonic() for n in e.notes)
            shift = clef.bottom_line_diatonic() + pos - top
            for n in e.notes:
                n.pitch = Pitch.from_diatonic(n.pitch.diatonic() + shift)
                n.accidental = None
        idx = 0
        if after_id:
            for k, x in enumerate(m.events):
                if x.id == after_id or any(n.id == after_id for n in x.notes):
                    idx = k + 1
                    e.voice = x.voice
                    break
        m.events.insert(idx, e)
        self.selection = e.element_ids()[0]
        self._finish(pi, [mi])
        return True

    def toggle_articulation(self, name: str) -> bool:
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        self._snapshot("Articulation", cells=[loc[:2]])
        e = loc[2]
        setattr(e, name, not getattr(e, name))
        return True

    # ------------------------------------------------- ligatures
    def _beam_targets(self):
        evs = self._range_events()
        if not evs:
            loc = self.current()
            evs = [(loc[0], loc[1], loc[2])] if loc and loc[2] is not None else []
        return evs

    def beam_group(self) -> bool:
        """Groups the selected eighths (and shorter) under one beam, per measure and per voice; a
        single selected note: joined to the next one."""
        from .model import TYPE_BEAMS
        evs = self._beam_targets()
        if len(evs) == 1:
            pi, mi, e = evs[0]
            m = self.score.parts[pi].measures[mi]
            seq = [x for x in m.voice_events(e.voice) if not x.grace]
            k = next((i for i, x in enumerate(seq) if x is e), -1)
            if 0 <= k < len(seq) - 1:
                evs.append((pi, mi, seq[k + 1]))
        groups: dict = {}
        for pi, mi, e in evs:
            if e.grace or e.is_rest or e.duration_type not in TYPE_BEAMS:
                continue
            groups.setdefault((pi, mi, e.voice), []).append(e)
        groups = {k: v for k, v in groups.items() if len(v) >= 2}
        if not groups:
            return False
        self._snapshot("Grouper les ligatures")
        for (pi, mi, v), sel in groups.items():
            m = self.score.parts[pi].measures[mi]
            seq = [x for x in m.voice_events(v) if not x.grace]
            ids = {id(x) for x in sel}
            idx = [i for i, x in enumerate(seq) if id(x) in ids]
            gid = new_id("b")
            for x in seq[min(idx):max(idx) + 1]:
                if not x.is_rest and x.duration_type in TYPE_BEAMS:
                    x.beam_group = gid
        return True

    def beam_ungroup(self) -> bool:
        """Ungroup: the selected notes leave their beam (flags); a single selected note: the beam is
        cut before it."""
        evs = [t for t in self._beam_targets() if t[2].beam_group]
        if not evs:
            return False
        self._snapshot("Dégrouper les ligatures")
        if len(evs) == 1:
            pi, mi, e = evs[0]
            m = self.score.parts[pi].measures[mi]
            seq = [x for x in m.voice_events(e.voice) if not x.grace]
            k = next((i for i, x in enumerate(seq) if x is e), 0)
            old = e.beam_group
            before = [x for x in seq[:k] if x.beam_group == old]
            if before:
                gid = new_id("b")
                for x in seq[k:]:
                    if x.beam_group != old:
                        break
                    x.beam_group = gid
                # a lone note under a "beam": flag
                for g in (old, gid):
                    mem = [x for x in seq if x.beam_group == g]
                    if len(mem) == 1:
                        mem[0].beam_group = None
                return True
        for _, _, e in evs:
            e.beam_group = None
        return True

    def toggle_cue(self) -> bool:
        """Cue (small notes): the whole selection (notes, rests or measures) becomes small notes, or
        back to normal if it already was entirely."""
        evs = [e for _, _, e in self._range_events() if not e.grace]
        if not evs:
            loc = self.current()
            evs = [loc[2]] if loc and loc[2] is not None else []
        if not evs:
            return False
        self._snapshot("Réplique (petites notes)")
        val = not all(e.cue for e in evs)
        for e in evs:
            e.cue = val
        return True

    def _selected_notes_events(self):
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return None
        return loc

    def set_grace(self, kind: str) -> bool:
        """kind: "slash" (slashed grace note), "appo" (appoggiatura) or "" (normal note)."""
        loc = self._selected_notes_events()
        if not loc:
            return False
        pi, mi, e, _ = loc
        self._snapshot("Note ornementale")
        if not kind:
            e.grace = e.grace_slash = False
            if e.beam_group and e.beam_group.startswith("g"):
                e.beam_group = None
        else:
            e.grace = True
            e.grace_slash = kind == "slash"
            if e.duration_type in ("whole", "half"):
                e.duration_type = "eighth" if kind == "slash" else "quarter"
            e.dots = 0
            e.tuplet = None
        self._finish(pi, [mi])
        return True

    def set_notehead(self, shape: str) -> bool:
        loc = self._selected_notes_events()
        if not loc:
            return False
        self._snapshot("Forme de tête")
        loc[2].notehead = shape or ""
        return True

    def toggle_gliss(self) -> bool:
        """Glissando from the selected note to the next note (or removal)."""
        loc = self._selected_notes_events()
        if not loc:
            return False
        pi, mi, e, _ = loc
        seq = self._voice_sequence(pi, e.voice)
        idx = next(i for i, (_, x) in enumerate(seq) if x is e)
        nxt = next((x for _, x in seq[idx + 1:] if not x.is_rest and not x.grace), None)
        if nxt is None and not e.gliss_start:
            return False
        self._snapshot("Glissando")
        if e.gliss_start:
            e.gliss_start = 0
            if nxt is not None:
                nxt.gliss_stop = max(0, nxt.gliss_stop - 1)
        else:
            e.gliss_start = 1
            nxt.gliss_stop = max(1, nxt.gliss_stop)
        return True

    def set_lyric(self, element_id: str, verse: int, text: str, syllabic: str = "single",
                  extend: bool = False, snapshot: bool = True) -> bool:
        """Syllable of verse `verse` under note element_id (empty text: removal)."""
        from .model import Lyric
        loc = self.locate(element_id)
        if not loc or loc[2] is None or loc[2].is_rest:
            return False
        e = loc[2]
        if snapshot:
            self._snapshot("Paroles")
        e.lyrics = [ly for ly in e.lyrics if ly.verse != verse]
        if text or extend:
            e.lyrics.append(Lyric(text=text, verse=verse, syllabic=syllabic, extend=extend))
            e.lyrics.sort(key=lambda ly: ly.verse)
        return True

    def lyric_of(self, element_id: str, verse: int):
        loc = self.locate(element_id)
        if not loc or loc[2] is None:
            return None
        return next((ly for ly in loc[2].lyrics if ly.verse == verse), None)

    def next_note(self, element_id: str, direction: int = 1) -> Optional[str]:
        """Next (or previous) note of the same voice, skipping rests and grace notes."""
        loc = self.locate(element_id)
        if not loc or loc[2] is None:
            return None
        seq = self._voice_sequence(loc[0], loc[2].voice)
        idx = next(i for i, (_, x) in enumerate(seq) if x is loc[2])
        rng = seq[idx + 1:] if direction > 0 else list(reversed(seq[:idx]))
        nx = next((x for _, x in rng if not x.is_rest and not x.grace), None)
        return nx.element_ids()[0] if nx is not None else None

    def set_tremolo(self, strokes: int) -> bool:
        """Measured tremolo on the selected note (0: none)."""
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return False
        self._snapshot("Trémolo")
        self._record("tremolo")
        loc[2].tremolo = max(0, min(4, int(strokes)))
        return True

    _TYPE_ORDER = ["64th", "32nd", "16th", "eighth", "quarter", "half", "whole", "breve"]

    def tremolo_partner(self, e, pi: int, mi: int):
        """Other note of a two-note tremolo (same measure, same voice)."""
        evs = [x for x in self.score.parts[pi].measures[mi].events if x.voice == e.voice and not x.grace]
        i = next((k for k, x in enumerate(evs) if x is e), None)
        if i is None:
            return None
        if e.tremolo_pair == "start":
            return evs[i + 1] if i + 1 < len(evs) else None
        if e.tremolo_pair == "stop":
            return evs[i - 1] if i > 0 else None
        return evs[i + 1] if i + 1 < len(evs) else None

    def set_tremolo_pair(self, strokes: int) -> bool:
        """Two-note tremolo (in the manner of Sibelius / Dorico): two notes of the same value are
        entered (two quarters for a half-note tremolo), the selected note and the next one. They
        are displayed with the doubled value (two halves) and together keep their total duration:
        the beat count stays correct. strokes: number of strokes (1 to 4); 0 removes the tremolo."""
        loc = self.current()
        if not loc or loc[2] is None or loc[2].is_rest:
            return False
        pi, mi, e, _ = loc
        o = self.tremolo_partner(e, pi, mi)
        order = self._TYPE_ORDER
        if e.tremolo_pair:
            if o is None:
                return False
            self._snapshot("Trémolo entre deux notes")
            if strokes <= 0:
                for x in (e, o):
                    k = order.index(x.duration_type) if x.duration_type in order else 0
                    x.duration_type = order[max(0, k - 1)]
                    x.tuplet = None
                    x.tremolo_pair = ""
                    x.tremolo = 0
            else:
                e.tremolo = o.tremolo = max(1, min(4, int(strokes)))
            return True
        if strokes <= 0 or o is None or o.is_rest or o.tremolo_pair:
            return False
        if o.duration_type != e.duration_type or o.dots != e.dots or e.tuplet or o.tuplet \
                or e.duration_type not in order[:-1]:
            return False
        self._snapshot("Trémolo entre deux notes")
        a, b = (e, o)
        for x in (a, b):
            x.duration_type = order[order.index(x.duration_type) + 1]
            x.tuplet = (2, 1)
            x.tremolo = max(1, min(4, int(strokes)))
            x.beam_group = None
        a.tremolo_pair, b.tremolo_pair = "start", "stop"
        return True

    def set_voice(self, voice: int) -> bool:
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, n = loc
        if n is not None and self.selection != e.id and len(e.notes) >= 2 and not e.is_rest and e.voice != voice:
            return self._note_to_voice(pi, mi, e, n, voice)
        if e.voice != voice and not e.grace and not e.measure_rest and not e.is_rest:
            # the event keeps its time in the measure, in the target voice
            return self._event_to_voice(pi, mi, e, voice)
        self._snapshot("Voix")
        self._record("voice")
        e.voice = voice
        self._finish(pi, [mi])
        return True

    def _event_to_voice(self, pi, mi, e, voice) -> bool:
        """A whole event moves into another existing voice: it is placed at the same time (rests
        added before it if needed, or rest replaced), and leaves its original voice."""
        from .editing_passages import rests_for
        m = self.score.parts[pi].measures[mi]
        self._snapshot("Voix")
        self._record("voice")
        t = Fraction(0)
        for x in m.voice_events(e.voice):
            if x is e:
                break
            if not x.grace:
                t += x.quarters()
        ex = e.bbox.x if e.bbox is not None else None
        q = e.quarters()
        full = self.score.expected_quarters(self.score.parts[pi], mi)
        old_total = sum((x.quarters() for x in m.voice_events(e.voice) if not x.grace), Fraction(0))
        k0 = m.events.index(e)
        if full and old_total <= full:
            # the original voice keeps its duration: a rest takes the place of the note
            m.events[k0:k0 + 1] = rests_for(q, e.voice)
        else:
            m.events.remove(e)  # voice too long (note read in sequence instead of simultaneously)
        e.voice = voice
        if not any(x.voice == voice for x in m.events):
            # new voice: rests before the note, then up to the end of the measure
            after = (full - t - q) if full else Fraction(0)
            k = len(m.events)
            m.events[k:k] = rests_for(t, voice) + [e] + (rests_for(after, voice) if after > 0 else [])
            self._finish(pi, [mi])
            return True
        self._place_voice_by_x(pi, mi, voice, extra=[(ex, t)] if ex is not None else [])
        tv = Fraction(0)
        last = None
        for x in m.voice_events(voice):
            if x.grace:
                continue
            if tv + x.quarters() > t:
                break
            tv += x.quarters()
            last = x
        tgt = [x for x in m.voice_events(voice) if not x.grace]
        nxt = tgt[tgt.index(last) + 1] if last is not None and tgt.index(last) + 1 < len(tgt) else \
            (tgt[0] if last is None and tgt else None)
        if nxt is not None and tv == t and nxt.is_rest and not nxt.measure_rest and nxt.quarters() >= q:
            k = m.events.index(nxt)
            m.events[k:k + 1] = [e] + rests_for(nxt.quarters() - q, voice)
        elif nxt is not None and tv == t and nxt.measure_rest:
            k = m.events.index(nxt)
            total = self.score.expected_quarters(self.score.parts[pi], mi)
            after = (total - t - q) if total else Fraction(0)
            m.events[k:k + 1] = rests_for(t, voice) + [e] + (rests_for(after, voice) if after > 0 else [])
        else:
            pad = rests_for(t - tv, voice) if t > tv else []
            k = m.events.index(last) + 1 if last is not None else (m.events.index(nxt) if nxt is not None
                                                                     else len(m.events))
            m.events[k:k] = pad + [e]
        self._finish(pi, [mi])
        return True

    def _place_voice_by_x(self, pi, mi, voice, extra=()) -> None:
        """Incomplete voice starting in the middle of the measure (the engraving does not write its
        initial rests): its events are aligned on the time of the events of the other voices at
        the same x, the gaps filled with rests."""
        from .editing_passages import rests_for
        m = self.score.parts[pi].measures[mi]
        full = self.score.expected_quarters(self.score.parts[pi], mi)
        tgt = [x for x in m.voice_events(voice) if not x.grace]
        if not full or not tgt or sum((x.quarters() for x in tgt), Fraction(0)) >= full:
            return
        if any(x.bbox is None for x in tgt):
            return
        ref = list(extra)
        for v in {x.voice for x in m.events if x.voice != voice}:
            t = Fraction(0)
            for x in m.voice_events(v):
                if x.grace:
                    continue
                if x.bbox is not None:
                    ref.append((x.bbox.x, t))
                t += x.quarters()
        if not ref:
            return
        onsets = []
        for x in tgt:
            w = max(10, x.bbox.w)
            rx, rt = min(ref, key=lambda r: abs(r[0] - x.bbox.x))
            if abs(rx - x.bbox.x) > 1.2 * w:
                return  # no safe anchor: the voice stays as it is
            onsets.append(rt)
        cur = Fraction(0)
        seq = []
        for x, on in zip(tgt, onsets):
            if on < cur:
                return  # inconsistent: nothing is changed
            if on > cur:
                seq += rests_for(on - cur, voice)
            seq.append(x)
            cur = on + x.quarters()
        if cur > full:
            return
        k = m.events.index(tgt[0])
        rest_ = [x for x in m.events if x not in tgt]
        k = min(k, len(rest_))
        m.events = rest_[:k] + seq + rest_[k:]

    def _note_to_voice(self, pi, mi, e, n, voice) -> bool:
        """A chord note moves alone into another voice: it becomes a one-note chord, at the same time
        and of the same duration, in the requested voice (padded with rests before it if that
        voice does not reach this time)."""
        import copy as _copy
        from .editing_passages import rests_for
        from .model import new_id
        m = self.score.parts[pi].measures[mi]
        self._snapshot("Voix")
        self._record("voice")
        t = Fraction(0)
        for x in m.voice_events(e.voice):
            if x is e:
                break
            t += x.quarters()
        ne = _copy.deepcopy(e)
        ne.id = new_id("r")
        ne.voice = voice
        ne.notes = [n]
        ne.lyrics = []
        ne.slur_start = ne.slur_stop = 0
        e.notes = [x for x in e.notes if x is not n]
        self._place_voice_by_x(pi, mi, voice)
        # place in the target voice: after the events ending before t
        tv = Fraction(0)
        last = None
        for x in m.voice_events(voice):
            if tv + x.quarters() > t:
                break
            tv += x.quarters()
            last = x
        nxt = None
        for x in m.voice_events(voice):
            if (last is None and x is not None) or (last is not None and m.events.index(x) > m.events.index(last)):
                nxt = x
                break
        if nxt is not None and tv == t:
            if not nxt.is_rest and nxt.quarters() == ne.quarters():
                # a chord of the same duration already exists at this time: the note is added to it
                nxt.notes.append(n)
                self.selection = n.id
                self._finish(pi, [mi])
                return True
            if nxt.is_rest and not nxt.measure_rest and nxt.quarters() >= ne.quarters():
                # rest at this time: replaced by the note (and the rest of the rest)
                k = m.events.index(nxt)
                m.events[k:k + 1] = [ne] + rests_for(nxt.quarters() - ne.quarters(), voice)
                self.selection = n.id
                self._finish(pi, [mi])
                return True
            if nxt.measure_rest:
                k = m.events.index(nxt)
                total = self.score.expected_quarters(self.score.parts[pi], mi)
                m.events[k:k + 1] = []
                after = (total - t - ne.quarters()) if total else Fraction(0)
                m.events[k:k] = rests_for(t, voice) + [ne] + (rests_for(after, voice) if after > 0 else [])
                self.selection = n.id
                self._finish(pi, [mi])
                return True
        pad = rests_for(t - tv, voice) if t > tv else []
        seq = pad + [ne]
        if last is not None:
            k = m.events.index(last) + 1
        else:
            k = m.events.index(e) + 1
        m.events[k:k] = seq
        self.selection = n.id
        self._finish(pi, [mi])
        return True

    # ---------------------------------------------------------------- measures
    # Barlines apply to all staves (full score, piano): measures of the same rank stay aligned from one part
    # to another.
    def selected_barline(self):
        """(part, measure) of the selected barline (end-of-measure barline), or None."""
        sel = self.selection or ""
        if not sel.startswith("bar:"):
            return None
        loc = self.score.find(sel[4:])
        return (loc[0], loc[1]) if loc else None

    def _split_part(self, part, mi: int, t: Fraction) -> None:
        m = part.measures[mi]
        new = Measure(staff_index=m.staff_index)
        if m.events and all(x.measure_rest for x in m.events):
            # whole-measure rest: one rest in each of the two measures
            new.events = [Event(kind="rest", duration_type="whole", measure_rest=True, voice=x.voice)
                          for x in m.events]
        else:
            keep = []
            for v in m.voices():
                acc = Fraction(0)
                for x in m.voice_events(v):
                    (keep if acc < t else new.events).append(x)
                    acc += x.quarters()
            moved = {nid for x in new.events for nid in x.element_ids()}
            m.events = keep
            new.directions = [d for d in m.directions if d.event_id in moved]
            m.directions = [d for d in m.directions if d.event_id not in moved]
        new.barline_right = m.barline_right
        new.repeat_end = m.repeat_end
        m.barline_right = "regular"
        m.repeat_end = False
        if m.bbox is not None:
            new.bbox = copy.deepcopy(m.bbox)
        part.measures.insert(mi + 1, new)

    def _merge_part(self, part, mi: int) -> None:
        m, nx = part.measures[mi], part.measures[mi + 1]
        m_rest = bool(m.events) and all(x.measure_rest for x in m.events)
        nx_rest = bool(nx.events) and all(x.measure_rest for x in nx.events)
        if m_rest and nx_rest:
            pass
        elif m_rest:
            m.events = list(nx.events)
        else:
            m.events.extend(x for x in nx.events if not x.measure_rest)
        m.directions.extend(nx.directions)
        m.barline_right = nx.barline_right
        m.repeat_end = nx.repeat_end
        part.measures.pop(mi + 1)

    def _refresh_all(self) -> None:
        renumber(self.score)
        for p in self.score.parts:
            respell_measures(self.score, p, range(len(p.measures)))

    def insert_barline(self, pi: int, mi: int, after_id: Optional[str]) -> bool:
        """Barline after element after_id of measure mi (part pi), in all parts, at the same time."""
        if not (0 <= pi < len(self.score.parts)) or not (0 <= mi < len(self.score.parts[pi].measures)):
            return False
        m = self.score.parts[pi].measures[mi]
        target = None
        for x in m.events:
            if after_id and (x.id == after_id or any(n.id == after_id for n in x.notes)):
                target = x
                break
        if target is None:
            return False
        t = Fraction(0)
        for x in m.voice_events(target.voice):
            t += x.quarters()
            if x is target:
                break
        self._snapshot("Barre de mesure")
        self._record("barline_added")
        for p in self.score.parts:
            if mi < len(p.measures):
                self._split_part(p, mi, t)
        self._refresh_all()
        self.selection = "bar:" + self.score.parts[pi].measures[mi].id
        return True

    def remove_barline(self, pi: int, mi: int) -> bool:
        """Deletes the end barline of measure mi in all parts."""
        part = self.score.parts[pi] if 0 <= pi < len(self.score.parts) else None
        if part is None or mi + 1 >= len(part.measures):
            return False
        self._snapshot("Suppression de barre")
        self._record("barline_removed")
        for p in self.score.parts:
            if mi + 1 < len(p.measures):
                self._merge_part(p, mi)
        self._refresh_all()
        m = part.measures[mi]
        self.selection = m.events[0].element_ids()[0] if m.events else m.id
        return True

    def split_measure_after(self) -> bool:
        """Inserts a barline after the selected element (all parts)."""
        loc = self.current()
        if not loc or loc[2] is None:
            return False
        pi, mi, e, _ = loc
        return self.insert_barline(pi, mi, e.element_ids()[0])

    def merge_with_next(self) -> bool:
        """Deletes the barline at the end of the selected measure (all parts)."""
        bl = self.selected_barline()
        if bl:
            return self.remove_barline(*bl)
        loc = self.current()
        if not loc:
            return False
        return self.remove_barline(loc[0], loc[1])

    def insert_measure(self, after: bool = True) -> bool:
        loc = self.current()
        if not loc:
            return False
        mi = loc[1]
        at = mi + 1 if after else mi
        self._snapshot("Mesure insérée")
        first_id = None
        for p in self.score.parts:
            nm = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
            p.measures.insert(min(at, len(p.measures)), nm)
            if p is self.score.parts[loc[0]]:
                first_id = nm.events[0].id
        self.selection = first_id
        renumber(self.score)
        return True

    def delete_measure(self) -> bool:
        loc = self.current()
        if not loc:
            return False
        mi = loc[1]
        self._snapshot("Mesure supprimée")
        for p in self.score.parts:
            if mi < len(p.measures):
                old = p.measures.pop(mi)
                if p.measures and mi == 0:
                    first = p.measures[0]
                    first.clef = first.clef or old.clef
                    first.key = first.key if first.key is not None else old.key
                    first.time = first.time or old.time
        part = self.score.parts[loc[0]]
        if part.measures:
            m = part.measures[min(mi, len(part.measures) - 1)]
            self.selection = m.events[0].element_ids()[0] if m.events else m.id
        else:
            self.selection = None
        renumber(self.score)
        for p in self.score.parts:
            for k in range(len(p.measures)):
                respell_measure(self.score, p, k)
        return True

    def set_clef(self, clef: Clef) -> bool:
        loc = self.current()
        if not loc:
            return False
        pi, mi = loc[0], loc[1]
        part = self.score.parts[pi]
        ev = loc[2] if len(loc) > 2 else None
        if ev is not None and self._mid_clef(part, mi, ev, clef):
            return True
        self._snapshot("Clé")
        # the clef changes how positions are read: the position on the staff is kept
        old_clef, _, _ = self.score.attributes_at(part, mi)
        shift = clef.bottom_line_diatonic() - old_clef.bottom_line_diatonic()
        end = len(part.measures)
        for k in range(mi + 1, len(part.measures)):
            if part.measures[k].clef is not None:
                end = k
                break
        # up to the next change of clef, also in the middle of a measure (the notes after it keep theirs)
        span = []
        for k in range(mi, end):
            mk = part.measures[k]
            span.append((k, self._before_clef(mk)))
            if any(getattr(e, "clef", None) is not None for e in mk.events):
                break
        part.measures[mi].clef = clef
        for k, evs in span:
            for e in evs:
                for n in e.notes:
                    n.pitch = Pitch.from_diatonic(n.pitch.diatonic() + shift, n.pitch.alter)
            respell_measure(self.score, part, k)
        from . import tones as T
        T.clear_percussion_keys(self.score)   # percussion clef: no key signature (back with a pitched clef)
        return True

    def _mid_clef(self, part, mi, ev, clef) -> bool:
        """Clef placed just before the selected chord (or rest), when it is not at the start of
        the measure: change in the middle of the measure; the notes that follow keep their place
        on the staff, up to the next clef. False: chord at the start of the measure (clef of the
        measure)."""
        from fractions import Fraction
        m = part.measures[mi]
        at: dict = {}
        starts = []
        for e in m.events:
            t = at.get(e.voice, Fraction(0))
            starts.append((t, e))
            at[e.voice] = t + (e.quarters() or 0)
        t0 = next((t for t, e in starts if e is ev), None)
        if t0 is None or t0 == 0 or ev.grace:
            return False
        self._snapshot("Clé")
        # clef in force just before the chord (start of the measure or earlier change in the measure)
        old = self.score.attributes_at(part, mi)[0]
        for t, e in sorted(starts, key=lambda x: x[0]):
            if t < t0 and getattr(e, "clef", None) is not None:
                old = e.clef
        # clef already changed at this moment (replaced): the notes are placed relative to it
        cur_ = next((e.clef for t, e in starts if t == t0 and getattr(e, "clef", None) is not None), None)
        if cur_ is not None:
            old = cur_
        shift = clef.bottom_line_diatonic() - old.bottom_line_diatonic()
        # the change applies to every voice of the staff from that moment: carried by the first chord
        # (in score order) at that moment
        for e in m.events:
            if e is not ev and getattr(e, "clef", None) is not None and \
                    next(t for t, x in starts if x is e) == t0:
                e.clef = None
        ev.clef = clef
        nxt = min((t for t, e in starts if t > t0 and getattr(e, "clef", None) is not None), default=None)
        for t, e in starts:
            if t >= t0 and (nxt is None or t < nxt):
                for n in e.notes:
                    n.pitch = Pitch.from_diatonic(n.pitch.diatonic() + shift, n.pitch.alter)
        if nxt is None:
            for k in range(mi + 1, len(part.measures)):
                mk = part.measures[k]
                if mk.clef is not None:
                    break
                stop = False
                for e in mk.events:
                    if getattr(e, "clef", None) is not None:
                        stop = True   # (its own change: the notes before it are shifted below)
                        break
                for e in self._before_clef(mk):
                    for n in e.notes:
                        n.pitch = Pitch.from_diatonic(n.pitch.diatonic() + shift, n.pitch.alter)
                respell_measure(self.score, part, k)
                if stop:
                    break
        respell_measure(self.score, part, mi)
        return True

    @staticmethod
    def _before_clef(m):
        """Chords of the measure before its first change of clef in the middle of the measure."""
        from fractions import Fraction
        at: dict = {}
        starts = []
        for e in m.events:
            t = at.get(e.voice, Fraction(0))
            starts.append((t, e))
            at[e.voice] = t + (e.quarters() or 0)
        cut = min((t for t, e in starts if getattr(e, "clef", None) is not None), default=None)
        return [e for t, e in starts if cut is None or t < cut]

    def attribute_target(self):
        """(part, measure) where to place a key or time signature: the measure following the
        selected barline, otherwise the measure of the selection."""
        bar = self.selected_barline()
        if bar is not None:
            pi, mi = bar
            if mi + 1 < len(self.score.parts[pi].measures):
                return pi, mi + 1
            return None
        loc = self.current()
        return (loc[0], loc[1]) if loc else None

    def set_key(self, fifths: int, all_parts: bool = True) -> bool:
        loc = self.attribute_target()
        if not loc:
            return False
        pi, mi = loc[0], loc[1]
        self._snapshot("Armure")
        parts = self.score.parts if all_parts else [self.score.parts[pi]]
        # chosen key signature: that of the selected part (written); the other parts receive the written key
        # signature of their instrument (transposing: B♭ clarinet a tone higher, F horn a fifth higher…);
        # percussion without a key signature
        from .layout import _is_unpitched
        src = self.score.parts[pi]
        from . import tones as T
        concert = fifths - (0 if _is_unpitched(src) else T.shift_at(src, mi))
        for p in parts:
            if mi < len(p.measures):
                if p is src and not T.no_key_at(p, mi):
                    want = fifths
                elif _is_unpitched(p):
                    want = 0
                else:
                    # key of the instrument in force (horn in E then in F), none if written without one
                    want = T.written_key(p, mi, concert)
                p.measures[mi].key = want
                for k in range(mi, len(p.measures)):
                    if k > mi and p.measures[k].key is not None:
                        break
                    respell_measure(self.score, p, k)
        # later changes of key of the instrument (horn in E → in G): their written key signature follows the
        # new concert key signature
        T.fix_tone_keys(self.score)
        T.clear_percussion_keys(self.score)   # never a key signature under a percussion clef
        return True

    def set_tone(self, key: str, octave: int, no_key: bool | None = None) -> bool:
        """Change of key of the instrument (natural horn "in E" → "in F") at the selected measure (or
        after the selected barline), for the part and its divisi staves: the written key signature
        follows (concert key signature unchanged), or none if this key is written without a key
        signature. The starting key of the part removes the change."""
        from . import tones as T
        loc = self.attribute_target()
        if not loc:
            return False
        pi, mi = loc[0], loc[1]
        sc = self.score
        src = sc.parts[pi]
        root = self.divisi_root(src.full_name())[0]
        group = [p for p in sc.parts if p is src or self.divisi_root(p.full_name())[0] == root]
        self._snapshot("Changement de ton d'instrument")
        # concert key signatures before the change (the part's own reading, independent of the other parts)
        for p in group:
            concerts = {}
            for k in range(mi, len(p.measures) + 1):
                if k >= len(p.measures):
                    break
                if k == mi or p.measures[k].key is not None or p.measures[k].tone:
                    c = T.concert_key_at(sc, k, skip=tuple(group))
                    if c is None and not T.no_key_at(p, k):
                        c = T._norm(sc.attributes_at(p, k)[1] - T.shift_at(p, k))
                    if c is not None:
                        concerts[k] = c
            t = {"key": key, "octave": int(octave)}
            if no_key is not None:
                t["no_key"] = bool(no_key)
            tid = T.ensure_tone(p, t)
            before = T.tone_at(p, mi - 1) if mi > 0 else None
            first = T.part_tones(p)[0]
            if (before is not None and T.tone_id(before["key"], before["octave"]) == tid) or \
                    (mi == 0 and T.tone_id(first["key"], first["octave"]) == tid):
                p.measures[mi].tone = ""    # same key as before: no change
            else:
                p.measures[mi].tone = tid
            nxt = next((k for k in range(mi + 1, len(p.measures)) if p.measures[k].tone), len(p.measures))
            if nxt < len(p.measures) and nxt not in concerts:
                c = T.concert_key_at(sc, nxt, skip=tuple(group))
                if c is not None:
                    concerts[nxt] = c
            T.rewrite_keys(sc, p, mi, nxt - 1, concerts)
        if (self.selection or "").startswith("mark:tone:") and self.selected_mark() is None:
            m = src.measures[mi]    # the selected change no longer exists
            self.selection = m.events[0].element_ids()[0] if m.events else m.id
        return True

    def set_time(self, beats: int, beat_type: int) -> bool:
        loc = self.attribute_target()
        if not loc:
            return False
        mi = loc[1]
        self._snapshot("Chiffrage")
        for p in self.score.parts:
            if mi < len(p.measures):
                p.measures[mi].time = (beats, beat_type)
        renumber(self.score)
        return True

    def set_time_with_pickup(self, beats: int, beat_type: int, pickup: bool, split_before: Optional[str] = None) -> bool:
        """Time signature of the first measure with a pickup. split_before: note of the 1st measure
        before which the time signature is inserted — the notes preceding it form the pickup
        (measure 0), the full measure starts at this note."""
        if not self.score.parts:
            return False
        self._snapshot("Chiffrage et levée")
        if split_before:
            loc = self.locate(split_before)
            if loc and loc[1] == 0 and loc[2] is not None:
                pi, _, e, _ = loc
                m0 = self.score.parts[pi].measures[0]
                t = Fraction(0)
                for x in m0.voice_events(e.voice):
                    if x is e:
                        break
                    t += x.quarters()
                if t > 0:
                    for p in self.score.parts:
                        if p.measures:
                            self._split_part(p, 0, t)
                    pickup = True
        for p in self.score.parts:
            if p.measures:
                p.measures[0].time = (beats, beat_type)
                if len(p.measures) > 1 and p.measures[1].time == (beats, beat_type):
                    p.measures[1].time = None
        self.score.pickup = bool(pickup)
        self.score.time_missing = False
        renumber(self.score)
        for p in self.score.parts:
            for k in range(min(2, len(p.measures))):
                respell_measure(self.score, p, k)
        return True

    def set_start(self, beats: int, beat_type: int, pickup) -> bool:
        """Initial time signature (all staves) and pickup of the 1st measure (True / False forced,
        None: according to the duration)."""
        if not self.score.parts:
            return False
        self._snapshot("Début de la partition")
        for p in self.score.parts:
            if p.measures:
                p.measures[0].time = (beats, beat_type)
        self.score.pickup = pickup
        self.score.time_missing = False
        renumber(self.score)
        return True

    def set_ending(self, number: str) -> bool:
        """Volta (1st, 2nd ending…) starting at the selected measure; "" removes it."""
        loc = self.current()
        if not loc:
            return False
        mi = loc[1]
        self._snapshot("Volta")
        for p in self.score.parts:
            if mi < len(p.measures):
                m = p.measures[mi]
                if number:
                    m.ending = number
                    has_end = False
                    for k in range(mi, len(p.measures)):
                        if k > mi and p.measures[k].ending:
                            break
                        if p.measures[k].ending_end:
                            has_end = True
                            break
                    if not has_end:
                        m.ending_end = "stop"
                else:
                    # removal: the start and end of this volta
                    m.ending = ""
                    for k in range(mi, len(p.measures)):
                        if k > mi and p.measures[k].ending:
                            break
                        if p.measures[k].ending_end:
                            p.measures[k].ending_end = ""
                            break
        return True

    def set_ending_end(self, kind: str) -> bool:
        """The current volta ends at the selected measure: "stop" (closed bracket) or "discontinue"
        (open)."""
        loc = self.current()
        if not loc:
            return False
        mi = loc[1]
        self._snapshot("Fin de volta")
        for p in self.score.parts:
            if mi >= len(p.measures):
                continue
            start = next((k for k in range(mi, -1, -1) if p.measures[k].ending), None)
            if start is None:
                continue
            for k in range(start, len(p.measures)):
                if k > start and p.measures[k].ending:
                    break
                p.measures[k].ending_end = ""
            p.measures[mi].ending_end = kind
        return True

    def set_barline(self, style: str) -> bool:
        """Type of the barline at the end of the selected measure, or of the selected barline (a
        start repeat goes to the measure that follows it)."""
        bar = self.selected_barline()
        if bar is not None:
            mi = bar[1]
            if style == "repeat-start":
                mi += 1
                if mi >= max((len(p.measures) for p in self.score.parts), default=0):
                    return False
        else:
            loc = self.current()
            if not loc:
                return False
            mi = loc[1]
        self._snapshot("Barre")
        for p in self.score.parts:
            if mi < len(p.measures):
                m = p.measures[mi]
                if style == "repeat-end":
                    m.repeat_end = not m.repeat_end
                elif style == "repeat-start":
                    m.repeat_start = not m.repeat_start
                else:
                    m.barline_right = style
        return True

    # ------------------------------------------------------------ transposition
    def transpose(self, steps: int, semitones: int, part_index: Optional[int] = None) -> bool:
        """Transposes (diatonic steps, semitones) the whole score or one part."""
        self._snapshot("Transposition")
        fifths_shift = _interval_fifths(steps, semitones)
        parts = self.score.parts if part_index is None else [self.score.parts[part_index]]
        for p in parts:
            for m in p.measures:
                if m.key is not None:
                    k = m.key + fifths_shift
                    while k > 7:
                        k -= 12
                    while k < -7:
                        k += 12
                    m.key = k
                for e in m.events:
                    for n in e.notes:
                        old_midi = n.pitch.midi()
                        np_ = Pitch.from_diatonic(n.pitch.diatonic() + steps)
                        np_.alter = old_midi + semitones - (12 * (np_.octave + 1) + STEP_SEMITONES[np_.step])
                        if abs(np_.alter) > 2:
                            np_.alter = max(-2, min(2, np_.alter))
                        n.pitch = np_
            for mi in range(len(p.measures)):
                display_accidentals(self.score, p, mi)
        return True

    # --------------------------------------------------------------- divers
    def set_metadata(self, **kw) -> bool:
        self._snapshot("Titre")
        for k, v in kw.items():
            setattr(self.score, k, v)
        return True


    def _rename_section(self, part, name: str) -> None:
        """New name of an instrument: followed by its divisi staves and by the names kept on the pages."""
        from .instrument_merge import _rename_marks, section
        from .layout import extra_staff_name
        old = part.full_name()
        new = f"{name} {part.number}".strip() if part.number else name
        if new == old or self.divisi_root(part.name)[1] > 1:
            return
        for n, q in section(self, part)[1:]:
            q.name = extra_staff_name(new, n, part.instrument)
        if sum(1 for q in self.score.parts if q.full_name() == old) == 1:
            _rename_marks(self.score, old, new)

    def set_part(self, pi: int, name: str, chromatic: int, diatonic: int, label: str | None = None,
                 tones: list | None = None, no_key: bool | None = None) -> bool:
        """Name and transposition of the instrument (written pitches unchanged); label: custom label
        shown and exported in place of the name (None: unchanged); tones: keys of the instrument in the
        piece, the starting key first ([{"key", "octave", "no_key"}], [] for a single key with a key
        signature, None: unchanged); no_key: instrument always written without a key signature
        (accidentals before the notes; None: unchanged)."""
        from . import tones as T
        if not (0 <= pi < len(self.score.parts)):
            return False
        self._snapshot("Instrument", marks=True)
        sc = self.score
        p = sc.parts[pi]
        # divisi staves of the instrument written in the same key: they follow it
        from .instrument_merge import section
        old = (p.transpose_chromatic, p.transpose_diatonic, bool(p.no_key))
        group = [p] + [q for _n, q in section(self, p)[1:]
                       if (q.transpose_chromatic, q.transpose_diatonic, bool(q.no_key)) == old]
        # key signatures of the piece, before the change: the written ones are worked out from them
        keys = T.piece_keys(sc)
        self._rename_section(p, name)
        p.name = name
        if label is not None:
            p.display_label = label
        for q in group:
            q_ch = q.transpose_chromatic
            concerts = T.concert_map(sc, q) if keys is None else None
            tuned = bool(q.tones) or bool(tones) or bool(q.no_key) or bool(no_key) or \
                (tones is not None and T.has_changes(q))
            q.transpose_chromatic, q.transpose_diatonic = chromatic, diatonic
            if keys is None and not tuned:
                retune_part(sc, q, q_ch)   # separate part: nothing else tells the key of the piece
                continue
            retune_part(sc, q, q_ch, keys=False)
            if q is not p:
                q.instrument, q.instrument_key, q.octave = p.instrument, p.instrument_key, p.octave
            if no_key is not None:
                q.no_key = bool(no_key)
            if tones is not None:
                q.tones = [dict(t) for t in tones]
                kept = {T.tone_id(t["key"], t["octave"]) for t in T.part_tones(q)}
                first = T.part_tones(q)[0]
                for m in q.measures:
                    # change to a key that is no longer in the list (found by the reading or put there before), or
                    # to the starting key at the start: removed
                    if m.tone and (m.tone not in kept or len(kept) == 1):
                        m.tone = ""
                if q.measures and q.measures[0].tone == T.tone_id(first["key"], first["octave"]):
                    q.measures[0].tone = ""
            if not T.follow_piece(sc, q, keys):
                T.rewrite_keys(sc, q, 0, len(q.measures) - 1, concerts)
        return True

    # ------------------------------------------------------ instrument (staff)
    def select_part(self, pi: int) -> bool:
        if not (0 <= pi < len(self.score.parts)):
            return False
        self.select(f"part:{pi}")
        return True

    def selected_part(self):
        sel = self.selection or ""
        if not sel.startswith("part:"):
            return None
        try:
            pi = int(sel[5:])
        except ValueError:
            return None
        return pi if 0 <= pi < len(self.score.parts) else None

    # ------------------------------------------------------ slurs (selection)
    def select_spanner(self, kind: str, start_id: str, end_id: str) -> bool:
        """Phrasing slur ("slur") or tie ("tie") designated by its start and end notes."""
        if kind not in ("slur", "tie") or not self.locate(start_id) or not self.locate(end_id):
            return False
        self.select(f"{kind}:{start_id}:{end_id}")
        return True

    def selected_spanner(self):
        """(type, (pi, mi, ev, note) start, (…) end) of the selected slur."""
        sel = self.selection or ""
        if not sel.startswith(("slur:", "tie:")):
            return None
        kind, _, rest = sel.partition(":")
        a, _, b = rest.partition(":")
        la, lb = self.locate(a), self.locate(b)
        if not la or not lb or la[2] is None or lb[2] is None:
            return None
        if kind == "slur" and (la[2].slur_start <= 0 or lb[2].slur_stop <= 0):
            return None
        if kind == "tie" and not ((la[3] is not None and la[3].tie_start) or any(n.tie_start for n in la[2].notes)):
            return None
        return kind, la, lb

    def remove_spanner(self) -> bool:
        sp = self.selected_spanner()
        if sp is None:
            return False
        multi = getattr(self, "slur_multi", None)
        if multi and sp[0] == "slur" and self.selection == f"slur:{multi[0][0]}:{multi[0][1]}":
            # slurs selected by the filter: all removed
            self._snapshot("Supprimer les liaisons")
            batch, self._batch = self._batch, True
            try:
                for a, b in multi:
                    la, lb = self.locate(a), self.locate(b)
                    if la and lb and la[2] is not None and lb[2] is not None and la[2].slur_start > 0 \
                            and lb[2].slur_stop > 0:
                        la[2].slur_start -= 1
                        lb[2].slur_stop -= 1
            finally:
                self._batch = batch
            self.slur_multi = None
            la = self.locate(multi[0][0])
            self.select(la[2].element_ids()[0] if la and la[2] is not None else None)
            return True
        kind, la, lb = sp
        self._snapshot("Supprimer la liaison")
        if kind == "slur":
            la[2].slur_start -= 1
            lb[2].slur_stop -= 1
        else:
            na = la[3] if la[3] is not None else next(n for n in la[2].notes if n.tie_start)
            na.tie_start = False
            nb = lb[3] if lb[3] is not None else next((n for n in lb[2].notes if n.pitch.midi() == na.pitch.midi()),
                                                     None)
            if nb is not None:
                nb.tie_stop = False
        self.select(la[3].id if la[3] is not None else la[2].element_ids()[0])
        return True


def _interval_fifths(steps: int, semitones: int) -> int:
    """Number of fifths corresponding to an interval (for the key signature)."""
    # search for the number of fifths f such that 7f ≡ semitones (mod 12) and 4f ≡ steps (mod 7)
    for f in range(-12, 13):
        if (7 * f - semitones) % 12 == 0 and (4 * f - steps) % 7 == 0:
            return f
    return 0
