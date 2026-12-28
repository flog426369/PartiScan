"""Recognition of the symbols of a page, staff by staff.

Steps (for each staff):
  1. connected components of the image without staff lines;
  2. classification of isolated symbols (clefs, accidentals, rests, time signatures,
     dots…) by the classifier;
  3. structural analysis of the other components: black heads (morphological opening),
     open heads (holes), stems (vertical opening), beams and flags (counting at the end
     of the stem), barlines;
  4. assembly: chords, durations, dots, accidentals, clef/key/time signature, splitting
     into measures.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import os
import cv2
import numpy as np

from ..model import BBox, Clef, Event, Note, Pitch
from ..params import P
from .classifier import active_classifier
from .features import component_features
from .rest_numbers import pixel_number
from .staves import PageStaves, Staff

ACCIDENTALS = {"sharp", "flat", "natural", "double_sharp", "double_flat"}
ACC_MUSICXML = {"sharp": "sharp", "flat": "flat", "natural": "natural",
                "double_sharp": "double-sharp", "double_flat": "flat-flat"}
REST_TYPES = {"rest_quarter": "quarter", "rest_8th": "eighth", "rest_16th": "16th", "rest_32nd": "32nd"}
BEAM_TYPES = {0: "quarter", 1: "eighth", 2: "16th", 3: "32nd", 4: "64th"}



@dataclass(eq=False)   # (compared by identity: two pieces of the same size are not the same one)
class Comp:
    x: int
    y: int
    w: int
    h: int
    mask: np.ndarray
    label: str = ""
    conf: float = 0.0
    dist: float = 99.0

    @property
    def x1(self):
        return self.x + self.w

    @property
    def y1(self):
        return self.y + self.h

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2


@dataclass
class Head:
    cx: float
    cy: float
    x0: int
    y0: int
    x1: int
    y1: int
    filled: bool
    pos: int = 0
    stem: Optional[int] = None
    accidental: Optional[str] = None
    used: bool = False
    note: object = None


@dataclass
class Stem:
    x: float
    y0: int
    y1: int
    w: int
    heads: list[int] = field(default_factory=list)
    beams: int = 0
    group: int = -1
    direction: str = "up"
    tremolo: int = 0


@dataclass
class StaffResult:
    staff: Staff
    clef: Optional[Clef] = None
    key: Optional[int] = None
    time: Optional[tuple[int, int]] = None
    clef_changes: list[tuple[float, Clef]] = field(default_factory=list)
    time_changes: list[tuple[float, tuple[int, int]]] = field(default_factory=list)
    numbers_above: list[tuple[float, int, float]] = field(default_factory=list)
    barlines: list[tuple[float, str]] = field(default_factory=list)
    events: list[tuple[float, Event]] = field(default_factory=list)  # (x, event)
    header_end: float = 0.0
    repeat_marks: list[tuple[float, str]] = field(default_factory=list)
    directions: list = field(default_factory=list)  # (x, Direction): dynamics, hairpins, texts
    voltas: list = field(default_factory=list)  # (x0, x1, number, left hook, right hook)
    key_changes: list = field(default_factory=list)  # (x, fifths): key signature change after a barline
    simile_marks: list = field(default_factory=list)  # (x, 1 or 2): measure repeat sign ⁒
    tentative: list = field(default_factory=list)  # (x, Event): discarded possible readings (solver)
    clef_end: float = 0.0   # right edge of the clef at the start of the staff (0: not seen)


def _os_env(k):
    """Debugging switches (PS_NO… environment variables): disable a recent recognition step to
    measure its effect."""
    import os
    return os.environ.get(k)


NETPOS_FR = float(__import__("os").environ.get("PS_NETPOSFR", "0.2"))


def _components(img: np.ndarray, min_area: int):
    if img.size == 0 or img.shape[0] < 2 or img.shape[1] < 2:
        return np.zeros(img.shape, np.int32), []
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(img), connectivity=8)
    comps = []
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if a < min_area:
            continue
        comps.append((i, int(x), int(y), int(w), int(h), int(a)))
    return lab, comps


class StaffReader:
    def __init__(self, removed: np.ndarray, binary: np.ndarray, staff: Staff, y_lo: int, y_hi: int,
                 page_index: int, expected_key: Optional[int] = None):
        self.staff = staff
        self.d = staff.space
        self.page = page_index
        self.y_lo, self.y_hi = y_lo, y_hi
        self.x_lo = max(0, int(staff.x0 - 2))
        self.x_hi = min(removed.shape[1], int(staff.x1 + 2))
        self.R = removed[y_lo:y_hi, self.x_lo:self.x_hi].copy()
        self.B = binary[y_lo:y_hi, self.x_lo:self.x_hi]
        self.page_ink = self.B   # (stays whole when the signs given to a neighbouring staff are erased from B)
        self.expected_key = expected_key
        self.clf = active_classifier()
        # low-resolution page: the grey image serves the fine decisions
        g = LOWRES_GRAY[0]
        self.G = g[y_lo:y_hi, self.x_lo:self.x_hi] if g is not None and g.shape == binary.shape else None

    # ------------------------------------------------------------- utilitaires
    def pos(self, y_local, x_local) -> float:
        return float(self.staff.y_to_pos(y_local + self.y_lo, x_local + self.x_lo))

    def gx(self, x_local):
        return x_local + self.x_lo

    def gy(self, y_local):
        return y_local + self.y_lo

    def bbox(self, x0, y0, x1, y1) -> BBox:
        return BBox(self.page, int(self.gx(x0)), int(self.gy(y0)), int(x1 - x0), int(y1 - y0))

    # ---------------------------------------------------------- 1. composants
    def classify_components(self):
        d = self.d
        self._remove_ledger_lines()
        lab, raw = _components(self.R, max(3, int(0.02 * d * d)))
        raw = self._merge_fragments(lab, raw)
        comps = []
        for (ids, x, y, w, h) in raw:
            mask = np.isin(lab[y:y + h, x:x + w], ids).astype(np.uint8)
            comps.append(Comp(x, y, w, h, mask))
        self._classify(comps)
        # time signatures whose two numbers touch: cut at the 3rd line
        extra = []
        for c in comps:
            if c.label in ("barline",) or c.label.startswith("clef") and c.dist < 4:
                continue
            if 3.3 * d <= c.h <= 5.0 * d and 0.6 * d <= c.w <= 3.2 * d:
                parts = self._split_middle(c)
                if parts:
                    self._classify(parts)
                    in_header = c.x < (self.staff.x0 - self.x_lo) + 12 * d
                    if _os_env("PS_DBGSPLIT"):
                        print("SPLIT", int(self.gx(c.x)), int(c.y + self.y_lo), c.label, round(c.dist, 2),
                              [(p.label, round(p.dist, 2)) for p in parts], in_header, flush=True)
                    lim = P("symbol_accept") + (2.0 if in_header else 0.0)
                    if all(p.label.startswith("ts_") and p.dist < lim for p in parts) and \
                            (in_header or max(p.dist for p in parts) < c.dist + 1.0):
                        for p in parts:  # accepted thanks to the context (header)
                            p.dist = min(p.dist, P("symbol_accept") - 0.01)
                        c.label = "split"
                        extra.extend(parts)
        comps = self._joined_quarter_rests([c for c in comps if c.label != "split"] + extra)
        self.lab = lab
        self.comps = comps

    def _joined_quarter_rests(self, comps: list[Comp]) -> list[Comp]:
        """Quarter rest whose thin middle has gone in the scan: its two halves pass for digits, one above the other. They
        are joined again when each looks like nothing known and the whole looks like a rest."""
        d = self.d
        tops, lows = [], []
        for c in comps:
            if c.dist < 5.0 or not 0.7 * d <= c.w <= 1.3 * d or c.label.startswith("clef"):
                continue
            pos = self.pos(c.cy, c.cx)
            if 4.3 <= pos <= 5.6 and 1.2 * d <= c.h <= 2.4 * d:
                tops.append(c)
            elif 1.5 <= pos <= 2.8 and 0.8 * d <= c.h <= 1.6 * d:
                lows.append(c)
        for a in tops:
            for b in lows:
                if abs(a.cx - b.cx) > 0.4 * d or not -0.3 * d <= b.y - a.y1 <= 0.5 * d:
                    continue
                x0, x1, y0, y1 = min(a.x, b.x), max(a.x1, b.x1), min(a.y, b.y), max(a.y1, b.y1)
                mask = np.zeros((y1 - y0, x1 - x0), np.uint8)
                for c in (a, b):
                    mask[c.y - y0:c.y1 - y0, c.x - x0:c.x1 - x0] |= c.mask
                whole = Comp(x0, y0, x1 - x0, y1 - y0, mask)
                self._classify([whole])
                if whole.label == "rest_quarter" and whole.dist < P("symbol_accept"):
                    comps = [c for c in comps if c is not a and c is not b] + [whole]
                    break
        return comps

    def _merge_fragments(self, lab, raw):
        """Re-joins the pieces of a symbol cut by the erasing of a staff line (flats, thin
        naturals…)."""
        d = self.d
        gap = self.staff.line_thickness + 3
        n = len(raw)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        order = sorted(range(n), key=lambda i: raw[i][1])
        for ii, i in enumerate(order):
            _, xi, yi, wi, hi, _ = raw[i]
            for j in order[ii + 1:]:
                _, xj, yj, wj, hj, _ = raw[j]
                if xj > xi + wi + gap:
                    break
                dx = max(0, xj - (xi + wi), xi - (xj + wj))
                dy = max(0, yj - (yi + hi), yi - (yj + hj))
                if max(dx, dy) > gap:
                    continue
                x0, x1 = min(xi, xj), max(xi + wi, xj + wj)
                y0, y1 = min(yi, yj), max(yi + hi, yj + hj)
                if x1 - x0 > 1.6 * d or y1 - y0 > 3.6 * d or max(hi, hj) > 3.2 * d:
                    continue
                if dx == 0 and dy == 0:
                    continue  # boxes that overlap without touching: distinct symbols
                # the cut must coincide with a staff line
                if dy > 0:
                    ya, yb = min(yi + hi, yj + hj), max(yi, yj)
                else:
                    ya, yb = max(yi, yj), min(yi + hi, yj + hj)
                xc = self.gx((x0 + x1) / 2)
                if any(ya - gap <= ly - self.y_lo <= yb + gap for ly in self.staff.line_ys(xc)):
                    parent[find(j)] = find(i)
        groups: dict[int, list[int]] = {}
        for i in range(n):
            groups.setdefault(find(i), []).append(i)
        out = []
        for g in groups.values():
            xs0 = min(raw[i][1] for i in g)
            ys0 = min(raw[i][2] for i in g)
            xs1 = max(raw[i][1] + raw[i][3] for i in g)
            ys1 = max(raw[i][2] + raw[i][4] for i in g)
            out.append(([raw[i][0] for i in g], xs0, ys0, xs1 - xs0, ys1 - ys0))
        return out

    def _remove_ledger_lines(self):
        """Erases the ledger lines (above/below the staff). A real ledger line is straight, touches a
        notehead (for the first one) or rests on the previous ledger line: a horizontal passage of
        a slur at the same height is therefore not erased."""
        d = self.d
        st = self.staff
        lt = max(1.0, st.line_thickness)
        maxlen = int(round(lt + max(2.0, 0.6 * lt))) + 1
        R = self.R
        H, W = R.shape
        xs = np.arange(W)
        xg = xs + self.x_lo
        kern = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(1.3 * d)), 1))
        horiz = cv2.morphologyEx(R, cv2.MORPH_OPEN, kern)
        k = max(3, int(round(0.5 * d)))
        heads = cv2.morphologyEx(R, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        for direction in ((10, 22, 2), (-2, -14, -2)):
            prev_cols = None
            for level, pos in enumerate(range(*direction)):
                yc = np.round(st.pos_to_y(pos, xg) - self.y_lo).astype(int)
                if yc.max() < 0 or yc.min() >= H:
                    break
                has = np.zeros(W, bool)
                ok = (yc >= 2) & (yc < H - 2)
                # vertical tolerance: the ledger lines of old engravings do not fall exactly at the staff
                # space of the staff
                tol = max(2, int(round(0.25 * d)))
                for o in range(-tol, tol + 1):
                    yy = np.clip(yc + o, 0, H - 1)
                    has |= ok & (horiz[yy, xs] > 0)
                # segments horizontaux candidats
                keep = np.zeros(W, bool)
                idx = np.nonzero(has)[0]
                if len(idx):
                    splits = np.nonzero(np.diff(idx) > 1)[0]
                    starts = np.concatenate([[idx[0]], idx[splits + 1]])
                    ends = np.concatenate([idx[splits], [idx[-1]]])
                    for x0, x1 in zip(starts, ends):
                        if x1 - x0 > 10 * d:
                            continue  # too long for a ledger line
                        if level == 0:
                            y = int(np.median(yc[x0:x1 + 1]))
                            # the head may be several lines further (very high or very low note): it is looked
                            # for on the side where the stack continues
                            up = direction[2] > 0
                            ya = y - int((5.5 if up else 1.2) * d)
                            yb = y + int((1.2 if up else 5.5) * d)
                            win = heads[max(0, ya): yb + 1, max(0, x0 - 2): x1 + 3]
                            if not win.any():
                                continue
                            # ledger lines of neighbouring notes welded together (bleeding ink): a long
                            # segment is accepted only if it carries several heads
                            if x1 - x0 > 4.5 * d:
                                cols = win.any(axis=0)
                                if cols.mean() < 0.35:
                                    continue
                        else:
                            if prev_cols is None or prev_cols[x0:x1 + 1].mean() < 0.5:
                                continue
                        keep[x0:x1 + 1] = True
                prev_cols = keep
                if not keep.any():
                    break
                for x in np.nonzero(keep)[0]:
                    y = yc[x]
                    band = horiz[max(0, y - tol): y + tol + 1, x]
                    if not band.any():
                        continue
                    yy = max(0, y - tol) + int(np.argmax(band))
                    a_ = yy
                    while a_ > 0 and R[a_ - 1, x]:
                        a_ -= 1
                    b_ = yy
                    while b_ < H - 1 and R[b_ + 1, x]:
                        b_ += 1
                    if b_ - a_ + 1 <= maxlen:
                        R[a_:b_ + 1, x] = 0

    def _classify(self, comps):
        d = self.d
        st = self.staff
        todo, feats = [], []
        for c in comps:
            xg = self.gx(c.cx)
            top = float(st.top(xg)) - self.y_lo
            bot = float(st.bottom(xg)) - self.y_lo
            if (c.w <= 0.8 * d and c.h >= 3.5 * d and c.y <= top + 0.45 * d and c.y1 >= bot - 0.45 * d
                    and c.mask.mean() >= 0.75):
                c.label, c.conf, c.dist = "barline", 1.0, 0.0
                continue
            if self._is_multirest_bar(c, top, bot):
                c.label, c.conf, c.dist = "multirest", 1.0, 0.0
                continue
            nb = self._old_rest_block(c, comps)
            if nb:
                # breve rest (2 measures) or long rest (4 measures), old engraving
                c.label, c.conf, c.dist = "multirest", 1.0, 0.0
                c._block = nb
                continue
            if c.w > 12 * d or c.h > 12 * d:
                c.label, c.conf, c.dist = "note", 0.5, 99.0
                continue
            todo.append(c)
            feats.append(component_features(c.mask, d, self.pos(c.y, c.cx), self.pos(c.y1, c.cx)))
        if self.clf is not None and todo:
            for c, (lbl, conf, dist) in zip(todo, self.clf.predict(np.stack(feats))):
                c.label, c.conf, c.dist = lbl, conf, dist

    def _old_rest_block(self, c: Comp, comps=()) -> int:
        """Solid vertical block between two lines (breve rest: 2 measures) or over two staff spaces
        (long rest: 4 measures). Returns the number of measures."""
        d = self.d
        if not (0.3 * d <= c.w <= 1.0 * d):
            return 0
        if 0.75 * d <= c.h <= 1.3 * d:
            n = 2
        elif 1.7 * d <= c.h <= 2.35 * d:
            n = 4
        else:
            return 0
        # solid, except the thin bands left by the erased staff lines
        m = c.mask > 0
        if m.mean() < 0.7 or (m.mean(axis=1) >= 0.6).mean() < 0.75:
            return 0
        p_top, p_bot = self.pos(c.y, c.cx), self.pos(c.y1, c.cx)
        hi, lo = max(p_top, p_bot), min(p_top, p_bot)
        if lo < -0.5 or hi > 8.5:
            return 0
        # sitting on the staff lines (even positions)
        if abs(hi - 2 * round(hi / 2)) > 0.45 or abs(lo - 2 * round(lo / 2)) > 0.45:
            # slightly overflowing block (scan ink): centred between two lines (breve) or on a line (long),
            # edges within a third of a staff space of their lines
            mid = (hi + lo) / 2
            if abs(hi - 2 * round(hi / 2)) > 0.65 or \
                    abs(lo - 2 * round(lo / 2)) > 0.65 or \
                    abs(mid - (2 * round((mid - 1) / 2) + 1 if n == 2 else 2 * round(mid / 2))) > 0.35:
                return 0
        # the two halves of a whole note cut by the line erasing: two rounded blocks of the same height,
        # separated by the white of the head
        if m.mean() < 0.76:
            return 0
        for o in comps:
            if o is not c and abs(o.h - c.h) < 0.25 * d and abs(o.y - c.y) < 0.3 * d and \
                    0 < max(o.x - c.x1, c.x - o.x1) < 0.6 * d:
                return 0
        return n

    def _is_multirest_bar(self, c: Comp, top: float, bot: float) -> bool:
        """Thick horizontal bar of a multi-measure rest ("H bar"), centred on the 3rd line, with or
        without small vertical strokes at the ends."""
        d = self.d
        mid = (top + bot) / 2
        if self._is_thin_h_bar(c, mid):
            return True
        if c.w < 2.5 * d or c.h > 3.2 * d or c.h < 0.3 * d:
            return False
        if not (top + 0.8 * d <= c.cy <= bot - 0.8 * d):
            return False
        rows = c.mask.mean(axis=1)
        full = rows >= 0.85
        if full.sum() < 0.3 * d:
            return False
        ys = np.nonzero(full)[0] + c.y
        return bool(abs(ys.mean() - mid) < 0.8 * d)

    def _is_thin_h_bar(self, c: Comp, mid: float) -> bool:
        """"H" bar whose horizontal stroke is thin, or short: two vertical strokes of two staff spaces, joined on the
        3rd line, and nothing else."""
        d = self.d
        if not (1.6 * d <= c.w <= 14 * d and 1.6 * d <= c.h <= 2.5 * d and abs(c.cy - mid) <= 0.35 * d):
            return False
        m = c.mask > 0
        e = max(2, int(round(0.55 * d)))   # (width of a vertical stroke, at most)
        if min(m[:, :e].any(axis=1).mean(), m[:, -e:].any(axis=1).mean()) < 0.9:
            return False
        inner = m[:, e:-e]
        full = np.nonzero(inner.mean(axis=1) >= 0.85)[0]
        if len(full) < 0.15 * d or full[-1] - full[0] + 1 > 0.6 * d or abs(c.y + full.mean() - mid) > 0.35 * d:
            return False
        k = max(1, int(round(0.12 * d)))   # (rough edges of the stroke)
        rest = np.delete(inner, slice(max(0, full[0] - k), full[-1] + 1 + k), axis=0)
        return bool(rest.size and rest.mean() <= 0.05)

    def _split_middle(self, c: Comp):
        xg = self.gx(c.cx)
        ymid = int(round(float(self.staff.pos_to_y(4, xg)) - self.y_lo)) - c.y
        if ymid <= 2 or ymid >= c.h - 2:
            return None
        half = max(1, int(round(self.staff.line_thickness / 2)) + 1)
        out = []
        for (r0, r1) in ((0, ymid - half), (ymid + half + 1, c.h)):
            r0, r1 = max(0, r0), min(c.h, r1)
            if r1 - r0 < 2 or c.w < 2:
                continue  # empty slice: OpenCV crashes on an empty image
            sub = np.ascontiguousarray(c.mask[r0:r1])
            n, lab, stats, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
            pieces = []
            for i in range(1, n):
                x, y, w, h, a = stats[i]
                if a < 0.05 * self.d * self.d:
                    continue
                pieces.append(Comp(c.x + x, c.y + r0 + y, w, h, (lab[y:y + h, x:x + w] == i).astype(np.uint8)))
            if len(pieces) > 1:
                # a digit cut into pieces by the line erasing: the half-slice in one piece is also tried
                self._classify(pieces)
                if not all(p.label.startswith("ts_") for p in pieces):
                    ys, xs = np.nonzero(sub)
                    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
                    whole = Comp(c.x + x0, c.y + r0 + y0, x1 - x0, y1 - y0, sub[y0:y1, x0:x1].copy())
                    self._classify([whole])
                    if whole.label.startswith("ts_"):
                        pieces = [whole]
            out.extend(pieces)
        return out if len(out) >= 2 else None

    SIZE_RULES = {  # (min width, max, min height, max) in staff spaces
        "head_whole": (1.2, 2.8, 0.65, 1.4), "whole_stack": (1.2, 4.0, 1.5, 4.5), "head_breve": (1.6, 3.5, 0.65, 1.6),
        "rest_quarter": (0.5, 1.6, 1.6, 3.8), "rest_8th": (0.5, 1.6, 1.2, 2.6),
        "rest_16th": (0.6, 1.9, 2.0, 3.6), "rest_32nd": (0.7, 2.2, 2.8, 4.8),
        "rest_block": (0.8, 2.2, 0.3, 0.9), "sharp": (0.55, 1.4, 2.0, 3.8), "flat": (0.45, 1.2, 1.6, 3.2),
        "natural": (0.35, 1.0, 2.0, 3.8), "double_sharp": (0.6, 1.4, 0.6, 1.5),
        "double_flat": (0.9, 2.2, 1.6, 3.2), "clef_G": (1.6, 3.6, 4.5, 9.0), "clef_F": (1.6, 3.6, 2.4, 4.5),
        "clef_C": (1.5, 3.5, 3.0, 5.0), "clef_G8vb": (1.6, 3.6, 5.0, 10.0), "tuplet_3": (0.4, 1.6, 0.6, 2.0),
    }

    def plausible(self, c: Comp) -> bool:
        r = self.SIZE_RULES.get(c.label)
        if r is None:
            if c.label.startswith("ts_"):
                r = (0.5, 3.0, 1.4, 2.8) if c.label not in ("ts_common", "ts_cut") else (1.0, 2.6, 1.6, 4.0)
            else:
                return True
        d = self.d
        k = 0.75 if c.label.startswith("clef") else 1.0
        return r[0] * k * d <= c.w <= r[1] * d * 1.1 and r[2] * k * d <= c.h <= r[3] * d * 1.1

    def is_symbol(self, c: Comp) -> bool:
        if not c.label or c.dist > P("symbol_accept") or c.conf < P("symbol_conf"):
            return False
        if not self.plausible(c):
            return False
        d = self.d
        if c.label == "dot":
            return c.w < 0.8 * d and c.h < 0.8 * d
        if c.label in ("note", "whole_stack"):
            return False
        if c.label == "multirest":
            return True
        if c.label == "barline":
            return True
        if c.label.startswith("clef") and not self._clef_placement_ok(c, check_dist=False):
            return False  # tight chord with its accidentals taken for a clef: structure
        if c.label == "flat" and self._stem_on_right(c):
            return False  # half note with an upward stem (grace note) taken for a flat
        if c.label.startswith("rest") and c.label != "rest_block" and self._looks_like_note(c):
            # a head at the end of a straight stem: note (with tremolo…) taken for a rest
            return False
        if c.label == "other":
            # text / slurs: only if it is visibly not a group of notes
            return c.dist < P("symbol_accept") * 0.8 and not self._has_long_vertical(c)
        return True

    def _stem_on_right(self, c: Comp) -> bool:
        """The longest vertical stroke is in the right half (flat: on the left)."""
        m = c.mask > 0
        if m.shape[1] < 3:
            return False
        runs = []
        for x in range(m.shape[1]):
            col = m[:, x]
            best = cur = 0
            for v in col:
                cur = cur + 1 if v else 0
                best = max(best, cur)
            runs.append(best)
        xs = int(np.argmax(runs))
        return runs[xs] >= 1.5 * self.d and xs > 0.6 * (m.shape[1] - 1)

    def _join_whole_halves(self, comps: list) -> list:
        """Whole note whose thin top and bottom (light on a scan, or erased with a staff or ledger line)
        are gone: two crescents side by side, of the same height, each too narrow for a head. They are
        joined into one whole-note head (otherwise the measure is read as a rest)."""
        d = self.d
        # (a half beside the time signature can be read as a small digit: "ts_5" one space high, too
        # small for a digit of the time signature, which is two spaces high)
        cand = [c for c in comps if (c.label in ("head_whole", "head_breve")
                                     or (c.label.startswith("ts_") and c.h <= 1.1 * d))
                and c.w < 1.2 * d and 0.65 * d <= c.h <= 1.5 * d]
        # chord of whole notes a third apart (one shape two spaces high, "8"), cut the same way: the
        # right half is often read as a digit "3"
        cand += [c for c in comps if c.label in ("whole_stack", "ts_3", "ts_8", "ts_0")
                 and c.w < 1.2 * d and 1.6 * d <= c.h <= 3.2 * d]
        if len(cand) < 2:
            return comps
        cand.sort(key=lambda c: c.x)
        drop, add = set(), []
        for i, a in enumerate(cand):
            if id(a) in drop:
                continue
            for b in cand[i + 1:]:
                if id(b) in drop:
                    continue
                gap = b.x - a.x1
                if gap > 0.6 * d:
                    break
                if gap < -1 or abs(b.cy - a.cy) > 0.3 * d or abs(b.h - a.h) > 0.3 * d:
                    continue
                x0, y0 = a.x, min(a.y, b.y)
                x1, y1 = max(a.x1, b.x1), max(a.y1, b.y1)
                if not (1.2 * d <= x1 - x0 <= 2.6 * d):
                    continue
                m = np.zeros((y1 - y0, x1 - x0), np.uint8)
                m[a.y - y0: a.y1 - y0, a.x - x0: a.x1 - x0] |= a.mask
                m[b.y - y0: b.y1 - y0, b.x - x0: b.x1 - x0] |= b.mask
                # the white of the head between them: the joined head is hollow in its middle (the two
                # crescents can touch column to column when their inner edges are slanted: the hole is then
                # inside the joined shape)
                if gap < 1:
                    hh_, ww_ = m.shape
                    core_ = m[hh_ // 3: hh_ - hh_ // 3, max(0, a.x1 - x0 - 3): a.x1 - x0 + 3]
                    if gap < 0 or core_.size == 0 or core_.mean() > 0.5:
                        continue
                j = Comp(x0, y0, x1 - x0, y1 - y0, m)
                self._classify([j])
                stack_ = y1 - y0 > 1.5 * d
                if stack_:
                    # (stack: the left half read as such, and the hollow between the two halves)
                    hh_, ww_ = m.shape
                    core_ = m[hh_ // 6: hh_ - hh_ // 6, max(0, a.x1 - x0 - 2): a.x1 - x0 + 2]
                    if a.label != "whole_stack" or core_.size == 0 or core_.mean() > 0.5:
                        continue
                elif not (a.label.startswith("head") and b.label.startswith("head")) \
                        and j.label not in ("head_whole", "head_breve"):
                    continue   # (a half read as a digit: the joined shape must be a whole note itself)
                if _os_env("PS_DBGWHOLE"):
                    print("HALVES", self.page, round(self.gx(j.cx)), round(self.gy(j.cy)), j.label,
                          round(j.dist, 2), round(j.conf, 2), flush=True)
                if j.label not in ("head_whole", "head_breve"):
                    # the joined shape is read as something else: kept as a whole-note head if both halves were
                    j.label, j.conf, j.dist = "head_whole", max(a.conf, b.conf), min(a.dist, b.dist)
                j.label = "whole_stack" if stack_ else "head_whole"
                j._halves = True
                add.append(j)
                drop.update((id(a), id(b)))
                break
        if not add:
            return comps
        return [c for c in comps if id(c) not in drop] + add

    def _looks_like_note(self, c: Comp) -> bool:
        d = self.d
        col = c.mask.astype(np.int16)
        p = np.pad(col.T, ((0, 0), (1, 1)))
        dd = np.diff(p, axis=1)
        _, s_ = np.nonzero(dd == 1)
        _, e_ = np.nonzero(dd == -1)
        if not len(s_) or (e_ - s_).max() < 2.8 * d:
            return False
        k = max(3, int(round(0.7 * d)))
        op = cv2.morphologyEx(c.mask.astype(np.uint8), cv2.MORPH_OPEN,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        n, _, st, _ = cv2.connectedComponentsWithStats(op, connectivity=8)
        return any(st[i, 4] >= 0.45 * d * d and st[i, 2] >= 0.8 * d for i in range(1, n))

    def _has_long_vertical(self, c: Comp) -> bool:
        col = c.mask.astype(np.int16)
        p = np.pad(col.T, ((0, 0), (1, 1)))
        dd = np.diff(p, axis=1)
        _, s = np.nonzero(dd == 1)
        _, e = np.nonzero(dd == -1)
        return bool(len(s) and (e - s).max() > 2.6 * self.d)

    # ------------------------------------------------------- 2. structure
    def analyse_structure(self):
        d = self.d
        H, W = self.R.shape
        sym_mask = np.zeros_like(self.R)
        struct = np.zeros_like(self.R)
        self.symbols: list[Comp] = []
        self.comps = self._join_whole_halves(self.comps)
        for c in self.comps:
            region = (slice(c.y, c.y1), slice(c.x, c.x1))
            if self.is_symbol(c) or (c.label == "whole_stack" and getattr(c, "_halves", False)):
                # (chord of whole notes rebuilt from its two halves: read as such, its holes being open)
                self.symbols.append(c)
                sym_mask[region] |= c.mask
            else:
                struct[region] |= c.mask
        self.struct = struct
        # --- black heads: opening by a disc
        k = max(3, int(round(P("head_open") * d)))
        ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
        opened = cv2.morphologyEx(struct, cv2.MORPH_OPEN, ker)
        heads: list[Head] = []
        self._thick_bars = []   # thick barlines (repeat, double barline): (x, y0, y1, width)
        hlab, hc = _components(opened, int(0.25 * d * d))
        for (hi_, x, y, w, h, a) in hc:
            if w < 0.7 * d or h < 0.55 * d or w > 4 * d:
                continue
            fill = a / float(w * h)
            if h >= 3.5 * d and w <= 1.4 * d:
                # thick and solid vertical stroke (thick barline of a repeat, heavy-ink engraving): it passes
                # the disc opening, and cut in height it would give a stack of false black heads
                sub_ = hlab[y:y + h, x:x + w] == hi_
                rw = sub_.sum(axis=1)
                rows_ = rw[rw > 0]
                if len(rows_) >= 0.95 * h and fill >= 0.72:
                    med = float(np.median(rows_))
                    if med <= 1.15 * d and float(np.percentile(rows_, 10)) >= 0.75 * med:
                        xs_ = np.arange(w)
                        cen = (sub_ * xs_).sum(axis=1)[rw > 0] / rows_
                        if np.abs(np.diff(cen)).max(initial=0) <= 0.25 * d:
                            self._thick_bars.append((x + float(cen.mean()), y, y + h, med))
                            continue
            if fill < P("head_fill"):
                continue
            ny = max(1, int(round(h / (0.92 * d)))) if h > 1.45 * d else 1
            nx = max(1, int(round(w / (1.2 * d)))) if w > 1.9 * d else 1
            if ny >= 2 and nx == 1:
                # heads stacked in thirds: height ≈ (k − 1) staff spaces + one head; the number of heads
                # giving the most plausible head height is kept
                def _hh(k_):
                    return h - (k_ - 1) * d
                best_k = min((k_ for k_ in (ny - 1, ny, ny + 1) if k_ >= 1 and 0.6 * d <= _hh(k_) <= 1.5 * d),
                             key=lambda k_: abs(_hh(k_) - 1.0 * d), default=ny)
                if best_k >= 1:
                    ny = best_k
            if nx > 1 and ny == 1 and h > 1.2 * d:
                # offset head (second): two heads diagonally
                ny = 2
            sub = opened[y:y + h, x:x + w]
            for iy in range(ny):
                for ix in range(nx):
                    sx0, sx1 = int(ix * w / nx), int((ix + 1) * w / nx)
                    sy0, sy1 = int(iy * h / ny), int((iy + 1) * h / ny)
                    part = sub[sy0:sy1, sx0:sx1]
                    if part.sum() < 0.3 * d * d:
                        continue
                    ys, xs = np.nonzero(part)
                    hcx = int(round(x + sx0 + xs.mean()))
                    hcy = int(round(y + sy0 + ys.mean()))
                    if _run_through(struct[:, hcx], hcy) < 0.72 * d or _run_through(struct[hcy, :], hcx) < 0.85 * d:
                        continue
                    # "ghost" head on a beam (thickened by an accent, a slur…): the beam continues on both
                    # sides with its stroke thickness
                    hx0 = x + sx0 + int(xs.min())
                    hx1 = x + sx0 + int(xs.max()) + 1
                    lx, rx = int(hx0 - 0.25 * d), int(hx1 + 0.25 * d)
                    if 0 <= lx and rx < struct.shape[1]:
                        rl = _run_through(struct[:, lx], hcy) if struct[hcy, lx] else 0
                        rr = _run_through(struct[:, rx], hcy) if struct[hcy, rx] else 0
                        if 0.25 * d <= rl <= 1.4 * d and 0.25 * d <= rr <= 1.4 * d:
                            continue
                    heads.append(Head(float(x + sx0 + xs.mean()), float(y + sy0 + ys.mean()),
                                      x + sx0 + int(xs.min()), y + sy0 + int(ys.min()),
                                      x + sx0 + int(xs.max()) + 1, y + sy0 + int(ys.max()) + 1, True))
        # --- open heads: closed holes of the right size
        filled_heads = list(heads)
        for hd in self._hollow_heads(struct):
            if any(f.x0 - 0.2 * d <= hd.cx <= f.x1 + 0.2 * d and f.y0 - 0.3 * d <= hd.cy <= f.y1 + 0.3 * d
                   for f in filled_heads):
                continue
            heads.append(hd)
        # --- small heads (grace notes): finer opening, outside the heads already seen
        k2 = max(3, int(round(0.4 * d)))
        smalls: list[Head] = []
        if k2 < k:
            op2 = cv2.morphologyEx(struct, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k2, k2)))
            _, hc2 = _components(op2, int(0.12 * d * d))
            for (_, x, y, w, h, a) in hc2:
                # down to cue notes ("Tutti" engraved small): about 0.85 × 0.95
                if not (0.5 * d <= w <= 1.0 * d and 0.42 * d <= h <= 1.15 * d):
                    continue
                if a / float(w * h) < 0.55:
                    continue
                if any(hd.x0 - 0.2 * d < x + w / 2 < hd.x1 + 0.2 * d and hd.y0 - 0.2 * d < y + h / 2 < hd.y1 + 0.2 * d
                       for hd in heads):
                    continue
                hcx, hcy = int(x + w / 2), int(y + h / 2)
                rv, rh_ = _run_through(struct[:, hcx], hcy), _run_through(struct[hcy, :], hcx)
                if rv < 0.45 * d or rh_ < 0.55 * d:
                    continue
                if rh_ > 1.25 * d or rv > 1.2 * d:
                    continue  # piece of a beam, flag or thick slur
                hd = Head(float(x + w / 2), float(y + h / 2), x, y, x + w, y + h, True)
                hd.small = True
                smalls.append(hd)
        # --- stems: vertical opening
        L = max(5, int(round(P("stem_open") * d)))
        # vertical closing: re-joins interrupted stems and barlines (scans)
        kc = int(round(P("stem_close") * d))
        src = cv2.morphologyEx(struct, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, kc))) \
            if kc >= 2 else struct
        vopen = cv2.morphologyEx(src, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L)))
        # the heads are removed from the stem image (do thick black heads pass the vertical opening? no)
        stems: list[Stem] = []
        slab, sc = _components(vopen, int(L * 0.8))
        wmax = max(0.4 * d, 3 * self.staff.line_thickness)
        for (i, x, y, w, h, a) in sc:
            if h < P("stem_min") * d:
                continue
            if w > wmax:
                # stem welded to a tight chord (heads stacked tall enough to pass the vertical opening): only
                # the columns with the height of a stem are kept
                if w > 3 * d:
                    continue
                sub = slab[y:y + h, x:x + w] == i
                if w <= 0.8 * d and h >= 3.5 * d:
                    # thick vertical stroke (barline of a heavy-ink scan, slightly slanted): each row stays
                    # thin, the stroke is straight
                    rw = sub.sum(axis=1)
                    rows_ = np.nonzero(rw)[0]
                    if len(rows_) >= 0.9 * h and float(np.median(rw[rows_])) <= max(0.45 * d, 3 * self.staff.line_thickness):
                        xs_ = np.arange(w)
                        cen = (sub[rows_] * xs_).sum(axis=1) / rw[rows_]
                        if np.abs(np.diff(cen)).max(initial=0) <= 0.25 * d and \
                                abs(float(cen[:max(1, len(cen) // 4)].mean()) - float(cen[-max(1, len(cen) // 4):].mean())) <= 0.35 * d:
                            stems.append(Stem(x + float(cen.mean()), y, y + h, float(np.median(rw[rows_]))))
                            continue
                cnt = sub.sum(axis=0)
                tall = np.nonzero(cnt >= max(P("stem_min") * d, 0.8 * cnt.max()))[0]
                groups_ = []
                if len(tall) and tall[-1] - tall[0] + 1 <= wmax and tall[-1] - tall[0] + 1 == len(tall):
                    groups_ = [tall]
                else:
                    # stack of beams (thirty-seconds) welded to the stems: the columns clearly taller than the
                    # beam are the stems, one per group
                    base = float(np.median(cnt[cnt > 0])) if (cnt > 0).any() else 0.0
                    tall = np.nonzero(cnt >= max(P("stem_min") * d, base + 1.0 * d))[0]
                    if len(tall):
                        cuts = np.nonzero(np.diff(tall) > 1)[0]
                        for g_ in np.split(tall, cuts + 1):
                            if 0 < len(g_) <= wmax:
                                groups_.append(g_)
                for g_ in groups_:
                    rows = np.nonzero(sub[:, g_].any(axis=1))[0]
                    xs = np.arange(x + g_[0], x + g_[-1] + 1)
                    cols = sub[:, g_].sum(axis=0)
                    xm = float((cols * xs).sum() / max(cols.sum(), 1))
                    stems.append(Stem(xm, y + int(rows[0]), y + int(rows[-1]) + 1, len(g_)))
                continue
            cols = (slab[y:y + h, x:x + w] == i).sum(axis=0)
            xs = np.arange(x, x + w)
            xm = float((cols * xs).sum() / max(cols.sum(), 1))
            stems.append(Stem(xm, y, y + h, w))
        # short stems (grace notes): shorter opening, kept separately
        short: list[Stem] = []
        if smalls:
            L2 = max(4, int(round(1.4 * d)))
            vo2 = cv2.morphologyEx(src, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, L2)))
            lab2, sc2 = _components(vo2, int(L2 * 0.8))
            for (i, x, y, w, h, a) in sc2:
                if h < 1.4 * d or h >= max(P("stem_min") * d, L) + 0.3 * d or w > max(0.35 * d, 3 * self.staff.line_thickness):
                    continue
                cols = (lab2[y:y + h, x:x + w] == i).sum(axis=0)
                xs = np.arange(x, x + w)
                xm = float((cols * xs).sum() / max(cols.sum(), 1))
                if any(abs(o.x - xm) < 0.3 * d and o.y0 - 0.3 * d <= y + h / 2 <= o.y1 + 0.3 * d for o in stems):
                    continue
                short.append(Stem(xm, y, y + h, w))
        self._net_heads(heads, smalls)
        self.short_stems = short
        self.heads = heads
        self.small_cands = smalls
        self.stems = stems
        self.vopen = vopen
        self._attach_heads()
        self._find_barlines()
        self._beams()

    def _net_probs(self):
        """Probability map of the segmentation network (or None), cached."""
        if hasattr(self, "_net"):
            return self._net
        self._net = None
        try:
            from . import symbol_net
            if symbol_net.available():
                xm = self.gx(self.B.shape[1] / 2)
                top = float(self.staff.top(xm)) - self.y_lo
                bot = float(self.staff.bottom(xm)) - self.y_lo
                self._net = symbol_net.segment(self.B, top, bot, self.d,
                                               keep=("black_head", "half_head", "whole_head", "stem", "beam", "accidental"))
        except Exception:  # noqa: BLE001 — the network is optional
            self._net = None
        return self._net

    def _net_head_positions(self, events) -> None:  # noqa: C901
        """Head halfway between a line and a space (distorted centre: open head sitting on a removed
        line, stem or ledger line attached): the network, which sees the whole staff, gives the
        centre of the head; its position decides."""
        net = self._net_probs()
        if net is None:
            return
        prob, y0 = net
        from .symbol_net import CLASSES
        ph = prob[CLASSES.index("black_head")] + prob[CLASSES.index("half_head")] + prob[CLASSES.index("whole_head")]
        d = self.d
        Hn, Wn = ph.shape
        for x, ev, hs in events:
            ys = sorted(h.cy for h in hs)
            if any(b - a < 1.5 * d for a, b in zip(ys, ys[1:])):
                continue  # tight chord: mixed windows
            for h in hs:
                p_ = self.pos(h.cy, h.cx)
                fr = abs(p_ - round(p_))
                if fr < NETPOS_FR:
                    continue
                r0, r1 = int(h.cy - 0.75 * d - y0), int(h.cy + 0.75 * d - y0) + 1
                c0, c1 = int(h.x0), int(h.x1) + 1
                if r0 < 0 or r1 > Hn or c0 < 0 or c1 > Wn:
                    continue
                w = ph[r0:r1, c0:c1]
                w = np.where(w > 0.3, w, 0.0)
                tot = float(w.sum())
                if tot < 0.25 * d * d:
                    continue
                cy = float((w.sum(axis=1) * np.arange(r0, r1)).sum() / tot) + y0
                q = self.pos(cy, h.cx)
                if abs(q - round(q)) < 0.3 and int(round(q)) != h.pos and abs(q - p_) < 0.9:
                    h.pos = int(round(q))

    def _net_accidentals(self, events, header_end) -> None:
        """Accidentals stuck to another sign (slur, neighbouring stem, beam): they do not form a
        separate symbol and the rules do not see them. The network sees them ("accidental"
        class): a spot just to the left of a head left without an accidental is classified by its
        shape — flat (top above the head, belly at its height), sharp (wide, symmetric), natural
        (narrow, symmetric)."""
        net = self._net_probs()
        if net is None:
            return
        prob, y0 = net
        from .symbol_net import CLASSES
        pa = prob[CLASSES.index("accidental")]
        if not pa.any():
            return
        d = self.d
        Hn, Wn = pa.shape
        allh = [h for _, ev, hs in events for h in hs]
        if not allh:
            return
        # first note of the staff: just after the key signature, which the network also sees
        x_first = min(h.x0 for h in allh)
        for h in allh:
            if h.accidental is not None or getattr(h, "small", False):
                continue
            if h.x0 - x_first < 1.0 * d:
                continue
            xa, xb = int(h.x0 - 1.7 * d), int(h.x0 + 0.1 * d)
            if xa < header_end + 0.5 * d:
                continue
            ya, yb = int(h.cy - 2.8 * d) - y0, int(h.cy + 2.0 * d) - y0
            if xa < 0 or ya < 0 or yb > Hn or xb > Wn:
                continue
            win = pa[ya:yb, xa:xb] > 0.5
            _dbg = False
            if _os_env("PS_DBGNACC"):
                import os as _o
                _ax, _ay = [float(v) for v in _o.environ["PS_DBGNACC"].split(",")]
                _dbg = abs(self.gx(h.cx) - _ax) < 1.0 * d and abs(self.gy(h.cy) - _ay) < 1.0 * d
                if _dbg:
                    print("NACC win", int(win.sum()), round(float(pa[ya:yb, xa:xb].max()), 2), flush=True)
            # pixels of other heads (tight chord, previous note): not an accidental
            for o in allh:
                if o is h:
                    continue
                oy0, oy1 = int(o.y0) - y0 - ya, int(o.y1) - y0 - ya
                ox0, ox1 = int(o.x0) - xa, int(o.x1) - xa
                if oy1 > 0 and ox1 > 0 and oy0 < win.shape[0] and ox0 < win.shape[1]:
                    win[max(0, oy0):max(0, oy1), max(0, ox0):max(0, ox1)] = False
            if win.sum() < 0.8 * d * d:
                continue
            nl, lab = cv2.connectedComponents(win.astype(np.uint8), connectivity=8)
            if nl <= 1:
                continue
            sizes = np.bincount(lab.ravel())[1:]
            k = int(np.argmax(sizes)) + 1
            if sizes[k - 1] < 0.8 * d * d:
                continue
            ys, xs = np.nonzero(lab == k)
            gap = (xb - xa) - 1 - xs.max() - int(0.1 * d)  # from the right edge of the spot to the head
            if not (-0.3 * d <= gap <= 0.9 * d):
                continue
            ytop = ys.min() + ya + y0
            ybot = ys.max() + ya + y0
            top, bot = h.cy - ytop, ybot - h.cy
            w = xs.max() - xs.min() + 1
            if _dbg:
                print("NACC shape", gap, top, bot, w, flush=True)
            if not (0.8 * d <= top <= 3.0 * d and -0.3 * d <= bot <= 2.2 * d):
                continue
            # shape: the ink (staff removed) under the spot, classified by the symbol classifier — a natural
            # stuck to a stem otherwise looks like a flat
            if self.clf is None:
                continue
            bx0, bx1 = xa + xs.min(), xa + xs.max() + 1
            by0, by1 = ytop - 0, ybot + 1
            blob = (lab[ys.min():ys.max() + 1, xs.min():xs.max() + 1] == k).astype(np.uint8)
            kd = max(3, int(round(0.25 * d))) | 1
            blob = cv2.dilate(blob, np.ones((kd, kd), np.uint8))
            ink = self.R[by0:by1, bx0:bx1]
            if ink.shape != blob.shape or not ink.any():
                continue
            mask = ((ink > 0) & (blob > 0)).astype(np.uint8)
            ys2, xs2 = np.nonzero(mask)
            if len(ys2) < 0.5 * d * d:
                continue
            mask = mask[ys2.min():ys2.max() + 1, xs2.min():xs2.max() + 1]
            cy0, cy1 = by0 + ys2.min(), by0 + ys2.max() + 1
            cx_ = bx0 + (xs2.min() + xs2.max()) / 2
            feat = component_features(mask, d, self.pos(cy0, cx_), self.pos(cy1, cx_))
            lbl, conf, dist = self.clf.predict(np.stack([feat]))[0]
            if _dbg:
                print("NACC clf", lbl, round(float(conf), 2), round(float(dist), 2), mask.shape, flush=True)
            if lbl not in ACCIDENTALS or dist > P("symbol_accept"):
                continue
            acc = ACC_MUSICXML[lbl]
            # an accidental already read right next to it, at this height: it is its own
            if any(o.accidental is not None and o is not h and abs(o.cy - h.cy) < 1.0 * d and
                   0 <= h.x0 - o.x1 <= 0.3 * d for o in allh):
                if _dbg:
                    print("NACC skip voisin", flush=True)
                continue
            # chord (or two voices): the spot is the accidental already read of a head in the same column, at
            # the height of the spot (G sharp above an E)
            if any(
                    o is not h and o.accidental is not None and not getattr(o, "_net_acc", False)
                    and abs(o.x0 - h.x0) < 0.6 * d and ytop <= o.cy <= ybot
                    and abs(o.cy - (ytop + ybot) / 2) < abs(h.cy - (ytop + ybot) / 2) for o in allh):
                continue
            h.accidental = acc
            h._net_acc = True
            if _dbg:
                print("NACC set", acc, flush=True)

    def _net_heads(self, heads, smalls) -> None:
        """Heads proposed by the network and not seen by the rules (added), and filled / open clue
        for each head (used by the solver)."""
        net = self._net_probs()
        if net is None:
            return
        prob, y0 = net
        from .symbol_net import CLASSES
        ib, ih, iw = CLASSES.index("black_head"), CLASSES.index("half_head"), CLASSES.index("whole_head")
        d = self.d
        Hn = prob.shape[1]

        def window(h):
            a, b = int(h.y0 - y0), int(h.y1 - y0)
            if b <= 0 or a >= Hn:
                return None
            return prob[:, max(0, a):min(Hn, b), int(h.x0):int(h.x1)]

        il = CLASSES.index("beam")
        beamlike = []
        for h in heads:
            w = window(h)
            if w is None or w.size == 0:
                continue
            pb, ph, pw = float(w[ib].mean()), float(w[ih].mean()), float(w[iw].mean())
            h.net_pb = pb
            if h.filled and pb + ph + pw < 0.08 and float(w[il].mean()) > 0.5:
                beamlike.append(h)  # piece of a beam taken for a head
                continue
            if pb + ph + pw > 0.2:
                h.net_hollow = (ph + pw) / (pb + ph + pw)
                h.hollow_score = h.net_hollow - 0.5  # replaces the clue from the page templates
        if beamlike:
            heads[:] = [h for h in heads if h not in beamlike]
        # missed heads: sharp network zones without a head from the rules
        import cv2
        for idx, filled in ((ib, True), (ih, False)):
            mask = (prob[idx] > 0.6).astype(np.uint8)
            n, lab, st, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
            for i in range(1, n):
                x, y, w_, h_, a = st[i]
                if a < 0.35 * d * d or not (0.6 * d <= w_ <= 1.8 * d and 0.5 * d <= h_ <= 1.4 * d):
                    continue
                cx, cy = x + w_ / 2, y + h_ / 2 + y0
                if any(o.x0 - 0.3 * d <= cx <= o.x1 + 0.3 * d and o.y0 - 0.4 * d <= cy <= o.y1 + 0.4 * d
                       for o in heads + smalls):
                    continue
                hd = Head(float(cx), float(cy), int(x), int(y + y0), int(x + w_), int(y + y0 + h_), filled)
                hd.from_net = True
                heads.append(hd)

    def _hollow_heads(self, struct) -> list[Head]:
        """Open heads: closed holes looked for in the image *with* staff lines (erasing the lines
        opens the heads sitting in a space), re-joining the holes cut in two by a line."""
        d = self.d
        B = np.ascontiguousarray(self.B)
        R = self.R
        H, W = B.shape
        lt = self.staff.line_thickness
        contours, hier = cv2.findContours(B, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:
            return []
        holes = []
        for ci, hh in enumerate(hier[0]):
            if hh[3] < 0:
                continue
            x, y, w, h = cv2.boundingRect(contours[ci])
            if w > 1.6 * d or h > 1.2 * d or w < 0.15 * d:
                continue
            holes.append([x, y, x + w, y + h, cv2.contourArea(contours[ci]), [ci]])
        # merging of holes separated by a staff line
        holes.sort(key=lambda t: (t[0], t[1]))
        merged = []
        used = [False] * len(holes)
        for i, a_ in enumerate(holes):
            if used[i]:
                continue
            cur = list(a_)
            for j in range(i + 1, len(holes)):
                if used[j]:
                    continue
                b_ = holes[j]
                if b_[0] > cur[2]:
                    break
                ov = min(cur[2], b_[2]) - max(cur[0], b_[0])
                gap = max(b_[1] - cur[3], cur[1] - b_[3])
                if ov > 0.3 * min(cur[2] - cur[0], b_[2] - b_[0]) and -1 <= gap <= lt + 3 and \
                        max(cur[3], b_[3]) - min(cur[1], b_[1]) <= 1.1 * d:
                    cur = [min(cur[0], b_[0]), min(cur[1], b_[1]), max(cur[2], b_[2]), max(cur[3], b_[3]),
                           cur[4] + b_[4], cur[5] + b_[5]]
                    used[j] = True
            merged.append(cur)
        out = []
        for (x0, y0, x1, y1, area, cids) in merged:
            w, h = x1 - x0, y1 - y0
            if not (0.45 * d <= w <= 1.35 * d and 0.4 * d <= h <= 1.15 * d):
                continue
            if area < 0.28 * w * h or area > 0.82 * w * h:
                continue
            # shape: a head hole is elliptical (no flat edge along a line)
            hm = np.zeros((h + 2, w + 2), np.uint8)
            cv2.drawContours(hm, [contours[c] for c in cids], -1, 1, thickness=-1, offset=(-x0 + 1, -y0 + 1))
            if len(cids) > 1:
                hm = cv2.morphologyEx(hm, cv2.MORPH_CLOSE,
                                      cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(lt) + 5)))
            rows = hm.sum(axis=1)
            rows = rows[rows > 0]
            if len(rows) >= 3 and len(cids) == 1:
                edge = max(rows[:2].max(), rows[-2:].max())
                if edge > 0.8 * rows.max():
                    continue
            cy = (y0 + y1) // 2
            cx = (x0 + x1) // 2

            def ring_span(yy):
                # from the centre of the hole: white up to the ring, then the ring (a slanted head cut by a
                # line has two offset half-holes)
                row = R[int(np.clip(yy, 0, H - 1))]
                l_ = cx
                while l_ > 0 and not row[l_] and cx - l_ < d:
                    l_ -= 1
                lim = l_
                while l_ > 0 and row[l_] and lim - l_ < d:
                    l_ -= 1
                r_ = cx
                while r_ < W - 1 and not row[r_] and r_ - cx < d:
                    r_ += 1
                lim = r_
                while r_ < W - 1 and row[r_] and r_ - lim < d:
                    r_ += 1
                return l_, r_
            # central row without a staff line (image R) for the width of the ring; if a line crosses the
            # head, its row is erased: the neighbouring rows are also taken
            spans = [ring_span(cy + off) for off in (0, -0.22 * d, 0.22 * d)]
            l, r = max(spans, key=lambda t: t[1] - t[0])
            col = B[:, cx]
            t = y0 - 1
            while t > 0 and col[t] and y0 - t < d:
                t -= 1
            bt = y1
            while bt < H - 1 and col[bt] and bt - y1 < d:
                bt += 1
            tw, th = r - l, bt - t
            if not (1.05 * d <= tw <= 2.5 * d and 0.65 * d <= th <= 1.6 * d):
                continue
            if not (0.1 <= area / float(tw * th) <= 0.48):
                continue
            # the ring must belong to the "structure" components (not to a classified symbol)
            if not any(struct[int(np.clip(cy + off, 0, H - 1)), min(W - 1, l + 1)] or
                       struct[int(np.clip(cy + off, 0, H - 1)), max(0, r - 1)] for off in (0, -0.22 * d, 0.22 * d)):
                continue

            def vrun(xc):
                xc = int(np.clip(xc, 0, W - 1))
                return _run_through(R[:, xc], cy) if R[cy, xc] else 0
            if min(vrun((l + x0) / 2), vrun((r + x1) / 2)) > 1.7 * d:
                continue  # sharp
            out.append(Head(float(cx), float(cy), l + 1, t + 1, r, bt, False))
        out.sort(key=lambda hd: (hd.x0, hd.y0))
        keep: list[Head] = []
        for hd in out:
            if not any(abs(k.cx - hd.cx) < 0.5 * d and abs(k.cy - hd.cy) < 0.5 * d for k in keep):
                keep.append(hd)
        return keep

    def _beam_near(self, hi) -> int:
        """Longest horizontal ink run crossing head hi (and just above): a beam passes there, an
        isolated head does not."""
        h = self.heads[hi]
        d = self.d
        x_ = int(round(h.cx))
        best = 0
        if not (0 <= x_ < self.struct.shape[1]):
            return 0
        for y_ in range(max(0, int(h.y0 - 0.6 * d)), min(self.struct.shape[0], int(h.y1 + 0.6 * d) + 1)):
            best = max(best, _run_through(self.struct[y_, :], x_))
        return best

    def _attach_heads(self):
        d = self.d
        cands: dict[int, list[tuple[float, int]]] = {}
        for si, s in enumerate(self.stems):
            for hi, h in enumerate(self.heads):
                if not (s.y0 - 0.6 * d <= h.cy <= s.y1 + 0.6 * d):
                    continue
                near_right = abs(s.x - h.x1) <= 0.4 * d
                near_left = abs(s.x - h.x0) <= 0.4 * d
                inside = h.x0 - 0.2 * d <= s.x <= h.x1 + 0.2 * d
                if not (near_right or near_left or inside):
                    continue
                dist = min(abs(s.x - h.x1), abs(s.x - h.x0))
                if (near_right or near_left) and not (near_right and near_left):
                    # side of the stem: up-stem to the right of the head, down-stem to the left. The other
                    # side only exists for the second of a chord; between two neighbouring stems (two voices a
                    # second apart), the one on the right side wins (an upward "stem" to the left of a head is
                    # often the stroke of a flat: left to the flat-belly rule, without a penalty)
                    up_ = abs(h.cy - s.y1) < abs(h.cy - s.y0)
                    if not up_ and not near_left:
                        dist += 0.5 * d
                cands.setdefault(hi, []).append((dist, si))
        if _os_env("PS_DBGATT"):
            import os as _o
            _ax, _ay = [float(v) for v in _o.environ["PS_DBGATT"].split(",")]
            for hi, h in enumerate(self.heads):
                if abs(self.gx(h.cx) - _ax) < 1.5 * d and abs(self.gy(h.cy) - _ay) < 1.5 * d:
                    print("ATT", hi, round(self.gx(h.x0)), round(self.gx(h.x1)), round(self.gy(h.cy)), cands.get(hi),
                          [(si, round(self.gx(s.x)), round(self.gy(s.y0)), round(self.gy(s.y1)))
                           for si, s in enumerate(self.stems) if abs(self.gx(s.x) - _ax) < 2 * d], flush=True)
        banned: set[int] = set()
        for _ in range(3):
            for s in self.stems:
                s.heads = []
            for h in self.heads:
                h.stem = None
            for hi, lst in cands.items():
                for dist, si in sorted(lst):
                    if si in banned:
                        continue
                    self.heads[hi].stem = si
                    self.stems[si].heads.append(hi)
                    break
            changed = False
            for si, s in enumerate(self.stems):
                if not s.heads:
                    continue
                if len(s.heads) >= 2:
                    # open head(s) at one end of the stem, lone "black head" at the other end: it is the thick
                    # stroke of a measured tremolo (slashed half note = repeated eighths), not a note
                    hs_ = [(hi, self.heads[hi]) for hi in s.heads]
                    top_ = [(hi, h) for hi, h in hs_ if h.cy - s.y0 < 0.9 * d]
                    bot_ = [(hi, h) for hi, h in hs_ if s.y1 - h.cy < 0.9 * d]
                    if top_ and bot_ and s.y1 - s.y0 > 2.4 * d and not set(i for i, _ in top_) & set(i for i, _ in bot_):
                        for one, other in ((top_, bot_), (bot_, top_)):
                            if len(one) == 1 and one[0][1].filled and all(not h.filled for _, h in other) \
                                    and one[0][1].y1 - one[0][1].y0 <= 1.4 * d:
                                hi = one[0][0]
                                cands.pop(hi, None)
                                self.heads[hi].stroke = True
                                self.heads[hi].used = True
                                s._slash_trem = 1
                                changed = True
                                break
                        if changed:
                            continue
                if len(s.heads) >= 2:
                    # piece of a head (flat, cut by a staff line) stuck to a whole head of the same stem:
                    # duplicate
                    def _frag(hi):
                        a = self.heads[hi]
                        if a.y1 - a.y0 >= 0.55 * d:
                            return False
                        for hj in s.heads:
                            b = self.heads[hj]
                            if hj == hi or b.y1 - b.y0 < 0.8 * d:
                                continue
                            ox = min(a.x1, b.x1) - max(a.x0, b.x0)
                            gap = max(a.y0, b.y0) - min(a.y1, b.y1)
                            if ox >= 0.7 * (a.x1 - a.x0) and gap <= 0.0:
                                return True
                        return False
                    fr = [hi for hi in s.heads if _frag(hi)]
                    if fr:
                        for hi in fr:
                            cands.pop(hi, None)
                            self.heads[hi].stroke = True
                            self.heads[hi].used = True
                        changed = True
                        continue
                # "open head" at the foot of a stroke rising from its left edge: it is the belly of a flat
                # (an up-stem is to the right of the head)
                ys_ = [self.heads[h].cy for h in s.heads]
                up_ = np.mean(ys_) > (s.y0 + s.y1) / 2
                fl = [hi for hi in s.heads if not self.heads[hi].filled and up_
                      and s.x < self.heads[hi].cx - 0.2 * d and self.heads[hi].x1 - self.heads[hi].x0 < 1.1 * d]
                if fl:
                    for hi in fl:
                        cands.pop(hi, None)
                        self.heads[hi].stroke = True
                        self.heads[hi].used = True
                        self.heads[hi]._flatbowl = True
                    changed = True
                    continue
                if len(s.heads) >= 2:
                    # "head" touching a long beam (partial flag of a sixteenth in a dotted group) while
                    # another head of the stem is free: end of a beam, not a head
                    bn = {hi: self._beam_near(hi) for hi in s.heads}
                    free = [hi for hi in s.heads if bn[hi] <= 1.8 * d]
                    hooked = [hi for hi in s.heads if bn[hi] > 2.8 * d]
                    if free and hooked:
                        for hi in hooked:
                            cands.pop(hi, None)
                            self.heads[hi].stroke = True
                            self.heads[hi].used = True
                        changed = True
                        continue
                ys = [self.heads[h].cy for h in s.heads]
                mid = (s.y0 + s.y1) / 2
                s.direction = "up" if np.mean(ys) > mid else "down"
                if len(s.heads) >= 2:
                    # flat "head" at the end of the stem (tremolo stroke, tenuto) while the other heads have
                    # the normal height of a head
                    hh = lambda k: self.heads[k].y1 - self.heads[k].y0  # noqa: E731
                    tip = min(s.heads, key=lambda k: self.heads[k].cy) if s.direction == "up" else \
                        max(s.heads, key=lambda k: self.heads[k].cy)
                    others = [k for k in s.heads if k != tip]
                    if hh(tip) < 0.8 * d and all(hh(k) >= 0.95 * d for k in others) and \
                            min(abs(self.heads[tip].cy - self.heads[k].cy) for k in others) > 1.2 * d:
                        cands.pop(tip, None)
                        self.heads[tip].stroke = True
                        self.heads[tip].used = True
                        changed = True
                        continue
                # a stem must extend beyond the heads by at least ~1.6 staff spaces
                ext = (min(ys) - s.y0) if s.direction == "up" else (s.y1 - max(ys))
                if ext < 1.6 * d and len(s.heads) >= 2 and max(ys) - min(ys) > 1.5 * d:
                    # "head" at each end: one is the thick end of a beam (old engraving, bleeding ink). The
                    # beam extends horizontally towards the neighbouring stem, not a head.
                    def hrun(hi):
                        h = self.heads[hi]
                        y_, x_ = int(round(h.cy)), int(round(h.cx))
                        if not (0 <= y_ < self.struct.shape[0] and 0 <= x_ < self.struct.shape[1]):
                            return 0
                        return _run_through(self.struct[y_, :], x_)
                    top_h = min(s.heads, key=lambda k: self.heads[k].cy)
                    bot_h = max(s.heads, key=lambda k: self.heads[k].cy)
                    rt, rb = hrun(top_h), hrun(bot_h)
                    fake = bot_h if rb > 1.8 * d and rt <= 1.6 * d else \
                        top_h if rt > 1.8 * d and rb <= 1.6 * d else None
                    if fake is None:
                        # partial sixteenth flag (dotted group) stuck under the beam: the "head" touches a
                        # long horizontal beam
                        def beam_near(hi):
                            h = self.heads[hi]
                            x_ = int(round(h.cx))
                            best = 0
                            for y_ in range(max(0, int(h.y0 - 0.5 * d)), min(self.struct.shape[0], int(h.y1) + 1)):
                                if 0 <= x_ < self.struct.shape[1]:
                                    best = max(best, _run_through(self.struct[y_, :], x_))
                            return best
                        if s.direction == "up" and beam_near(top_h) > 2.8 * d and beam_near(bot_h) <= 1.8 * d:
                            fake = top_h
                        elif s.direction == "down" and beam_near(bot_h) > 2.8 * d and beam_near(top_h) <= 1.8 * d:
                            fake = bot_h
                    if fake is not None:
                        cands.pop(fake, None)
                        # end of a beam: neither an isolated note, nor erased before counting
                        self.heads[fake].stroke = True
                        self.heads[fake].used = True
                        changed = True
                        continue
                if ext < 1.6 * d:
                    banned.add(si)
                    changed = True
            if not changed:
                break
        for si in banned:
            for h in self.stems[si].heads:
                self.heads[h].stem = None
            self.stems[si].heads = []
        # small heads (grace notes): on a free stem, on one side of the stem
        free = [si for si, s in enumerate(self.stems) if not s.heads]
        n_long = len(self.stems)
        shorts = list(getattr(self, "short_stems", []))
        for h in getattr(self, "small_cands", []):
            best = None
            for si in free + [n_long + k for k in range(len(shorts))]:
                s = self.stems[si] if si < n_long else shorts[si - n_long]
                if si >= n_long and s.heads:
                    continue
                if s.y1 - s.y0 > 4.0 * d:
                    continue  # grace-note stem: short (a little longer if beamed)
                if not (s.y0 - 0.4 * d <= h.cy <= s.y1 + 0.4 * d):
                    continue
                dist = min(abs(s.x - h.x1), abs(s.x - h.x0))
                if dist > 0.3 * d:
                    continue
                ys = [self.heads[k].cy for k in s.heads] + [h.cy]
                up = np.mean(ys) > (s.y0 + s.y1) / 2
                ext = (min(ys) - s.y0) if up else (s.y1 - max(ys))
                if ext < 1.3 * d:
                    continue
                # up-stem to the right of the head, down-stem to the left (a flat has its "stem" on the left,
                # going up)
                hw_ = h.x1 - h.x0
                if (up and (abs(s.x - h.x1) > 0.3 * d or s.x - h.cx < 0.3 * hw_)) or \
                        (not up and (abs(s.x - h.x0) > 0.3 * d or h.cx - s.x < 0.3 * hw_)):
                    continue
                if best is None or dist < best[0]:
                    best = (dist, si, up)
            if best is not None:
                si = best[1]
                if si >= n_long:
                    s = shorts[si - n_long]
                    if s not in self.stems:
                        self.stems.append(s)
                    si = self.stems.index(s)
                else:
                    s = self.stems[si]
                self.heads.append(h)
                s.heads.append(len(self.heads) - 1)
                s.direction = "up" if best[2] else "down"
                h.stem = si

        # cross heads (percussion, spoken notes…) at the end of the stems left free
        from .noteheads import find_x_heads
        dbx_ = _os_env("PS_DBGXH")
        for si, s in enumerate(self.stems):
            if dbx_:
                bx0, bx1, by0, by1 = (float(v) for v in dbx_.split(","))
                if bx0 <= self.gx(s.x) <= bx1 and by0 <= self.gy((s.y0 + s.y1) / 2) <= by1:
                    print("XSTEM", round(self.gx(s.x)), round(self.gy(s.y0)), round(self.gy(s.y1)), len(s.heads),
                          [(round(self.gx(self.heads[k].cx)), round(self.gy(self.heads[k].cy)), getattr(self.heads[k], "shape", ""))
                           for k in s.heads],
                          None if s.heads else find_x_heads(self.R, s.x, s.y0, s.y1, s.w, d), flush=True)
            if s.heads or s.y1 - s.y0 > 7 * d:
                continue
            for (x0, y0, x1, y1, up) in find_x_heads(self.R, s.x, s.y0, s.y1, s.w, d):
                h = Head((x0 + x1) / 2, (y0 + y1) / 2, x0, y0, x1, y1, True)
                h.shape = "x"
                h.stem = si
                self.heads.append(h)
                s.heads.append(len(self.heads) - 1)
                s.direction = "up" if up else "down"
        self._hollow_heads_on_free_stems()

    def apply_page_templates(self, tpl) -> None:
        """Each head compared with the page templates: "open" clue (positive: rather open) kept for
        the solver; head clearly of the other type retyped. Stems left free: head looked for with
        the page templates."""
        t_f, t_h = tpl[0], tpl[1]
        d = self.d
        for h in self.heads:
            if getattr(h, "shape", "") or getattr(h, "small", False) or hasattr(h, "net_hollow"):
                continue
            c = _head_crop(self.R, h, d)
            if c is None:
                continue
            c = c.copy()
            col = c.mean(axis=0)
            c[:, col > 0.85] = 0
            sf, sh = _tpl_corr(c, t_f), _tpl_corr(c, t_h)
            h.hollow_score = sh - sf
            # no direct retyping (heads with ledger lines fool the comparison): the clue serves the rhythm
            # solver, which only changes a head if the measure requires it
        self._page_tpl = tpl
        self._hollow_heads_on_free_stems()

    def _hollow_heads_on_free_stems(self):
        """Half note whose head was not seen (scan: ring broken by a ledger line, a slur arriving at
        it): an open head is looked for by correlation at the end of the stems left free."""
        from .noteheads import _template
        d = self.d
        st = self.staff
        R = self.R.astype(np.float32)
        H, W = R.shape
        w, h = max(5, int(round(1.25 * d))), max(5, int(round(1.0 * d)))
        t = max(1, int(round(0.16 * d)))
        tpl_h = _template("oval_h", w, h, t)
        tpl_f = _template("oval_f", w, h, t)
        page_tpl = getattr(self, "_page_tpl", None)
        if page_tpl is not None:
            # page templates, at the scale of the staff space
            pw, ph = int(round(1.5 * d)), int(round(1.2 * d))
            tpl_f = cv2.resize(page_tpl[0], (pw, ph), interpolation=cv2.INTER_LINEAR)
            tpl_h = cv2.resize(page_tpl[1], (pw, ph), interpolation=cv2.INTER_LINEAR)
            w, h = pw, ph
        for si, s in enumerate(self.stems):
            if s.heads or not (2.4 * d <= s.y1 - s.y0 <= 4.8 * d):
                continue
            xg = self.gx(s.x)
            top = float(st.top(xg)) - self.y_lo
            bot = float(st.bottom(xg)) - self.y_lo
            if s.y0 <= top + 0.5 * d and s.y1 >= bot - 0.5 * d:
                continue  # possible barline
            best = None
            for up in (True, False):
                if up:  # head at the bottom, to the left of the stem
                    xa, xb = int(s.x - 1.6 * d), int(s.x + 0.3 * d)
                    ya, yb = int(s.y1 - 0.9 * d), int(s.y1 + 0.9 * d)
                else:  # head at the top, to the right
                    xa, xb = int(s.x - 0.3 * d), int(s.x + 1.6 * d)
                    ya, yb = int(s.y0 - 0.9 * d), int(s.y0 + 0.9 * d)
                xa, ya, xb, yb = max(0, xa), max(0, ya), min(W, xb), min(H, yb)
                crop = R[ya:yb, xa:xb].copy()
                if crop.shape[0] < h or crop.shape[1] < w or crop.std() < 1e-3:
                    continue
                k = int(round(s.x)) - xa  # the stem does not count
                crop[:, max(0, k - 2):k + 3] = 0
                rh = cv2.matchTemplate(crop, tpl_h, cv2.TM_CCOEFF_NORMED)
                rf = cv2.matchTemplate(crop, tpl_f, cv2.TM_CCOEFF_NORMED)
                sc = float(rh.max())
                if sc >= 0.5 and sc > float(rf.max()) + 0.05:
                    yy, xx = np.unravel_index(int(np.argmax(rh)), rh.shape)
                    if best is None or sc > best[0]:
                        best = (sc, xa + xx, ya + yy, up)
            if best is None:
                continue
            _, hx, hy, up = best
            hd = Head(hx + w / 2.0, hy + h / 2.0, hx, hy, hx + w, hy + h, False)
            if any(
                    min(o.x1, hd.x1) - max(o.x0, hd.x0) > 0.5 * w and min(o.y1, hd.y1) - max(o.y0, hd.y0) > 0.5 * h
                    for o in self.heads):
                # on an already found head (the stroke of a neighbouring flat taken for a stem)
                continue
            hd.stem = si
            self.heads.append(hd)
            s.heads.append(len(self.heads) - 1)
            s.direction = "up" if up else "down"

    def _slanted_line(self, c) -> bool:
        """Slightly slanted straight stroke (barline of a skewed scan, crossing the whole system):
        each row is thin, the centre slides regularly. A zigzag quarter rest, on the other hand,
        goes back and forth."""
        d = self.d
        m = c.mask > 0
        rw = m.sum(axis=1)
        rows = np.nonzero(rw)[0]
        if len(rows) < 0.95 * m.shape[0] or c.h < 3.5 * d:
            return False
        if float(np.median(rw[rows])) > max(0.45 * d, 3 * self.staff.line_thickness):
            return False
        cen = (m[rows] * np.arange(m.shape[1])).sum(axis=1) / rw[rows]
        # fitted line: small deviation everywhere, small slope
        a, b = np.polyfit(rows.astype(float), cen, 1)
        return abs(a) <= 0.03 and float(np.abs(cen - (a * rows + b)).max()) <= 0.2 * d

    def _find_barlines(self):
        d = self.d
        st = self.staff
        self.barlines: list[tuple[float, float]] = []  # (x local, largeur)
        for s in self.stems:
            if s.heads:
                continue
            xg = self.gx(s.x)
            top = st.top(xg) - self.y_lo
            bot = st.bottom(xg) - self.y_lo
            if st.n_lines == 1:
                mid = (top + bot) / 2  # one-line staff: short barline centred on the line
                is_bar = s.y0 <= mid - 0.4 * d and s.y1 >= mid + 0.4 * d and s.y1 - s.y0 <= 4.6 * d
            else:
                is_bar = s.y0 <= top + 0.5 * d and s.y1 >= bot - 0.5 * d
            if is_bar and s.w <= P("barline_max_w") * d:
                # no mass of ink (head) attached to the ends: otherwise it is a stem. Only the ink connected
                # to the stroke counts: a neighbouring note separated from the barline by white does not
                # prevent it from being a barline.
                H, W = self.struct.shape
                if not hasattr(self, "_struct_lab"):
                    self._struct_lab = cv2.connectedComponents(self.struct.astype(np.uint8), connectivity=8)[1]
                lab = self._struct_lab
                if not hasattr(self, "_thick"):
                    # thick ink only: a notehead resists the opening, a thin slur touching the barline (tie
                    # over the barline) does not
                    k = max(3, int(round(0.4 * d))) | 1
                    self._thick = cv2.morphologyEx(self.struct.astype(np.uint8), cv2.MORPH_OPEN,
                                                   cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).astype(bool)
                sx = int(min(W - 1, max(0, round(s.x))))
                col = lab[int(s.y0):int(s.y1) + 1, max(0, sx - 2):sx + 3]
                ids = set(np.unique(col[col > 0]).tolist())
                ok = True
                for yy in (s.y0, s.y1):
                    y0, y1 = max(0, int(yy - 0.7 * d)), min(H, int(yy + 0.7 * d))
                    x0, x1 = max(0, int(s.x - 1.5 * d)), min(W, int(s.x + 1.5 * d))
                    mass = (self.struct[y0:y1, x0:x1].astype(bool) & ~self.vopen[y0:y1, x0:x1].astype(bool)
                            & np.isin(lab[y0:y1, x0:x1], list(ids)) & self._thick[y0:y1, x0:x1])
                    if mass.sum() > P("barline_mass") * d * d:
                        ok = False
                if ok:
                    # a head attached to one end of the stroke (left at the bottom, right at the top): stem of
                    # a note (sixteenth of a dotted group, attached to a beam above the staff), not a barline
                    for hd in self.heads:
                        if hd.stem is not None:
                            continue
                        if (abs(hd.cy - s.y1) < 0.8 * d and s.x - 1.5 * d <= hd.cx <= s.x + 0.2 * d and
                                hd.x1 >= s.x - 0.35 * d) or \
                                (abs(hd.cy - s.y0) < 0.8 * d and s.x - 0.2 * d <= hd.cx <= s.x + 1.5 * d and
                                 hd.x0 <= s.x + 0.35 * d):
                            ok = False
                            break
                if ok and st.n_lines > 1:
                    # quarter rest of old engraving: large almost vertical stroke,
                    # thickened over a good part of its height, starting from the top line but stopping above
                    # the last line. A barline is thin and goes down to the bottom (a thick final barline too:
                    # it is not concerned).
                    r_ = max(1, int(0.35 * d))
                    xi = int(round(s.x))
                    band = self._thick[max(0, int(s.y0)):int(s.y1) + 1, max(0, xi - r_):xi + r_ + 1].any(axis=1)
                    if band.size and band.mean() >= 0.4 and (bot - s.y1) > 0.1 * d:
                        ok = False
                if ok:
                    self.barlines.append((s.x, s.w))
        for bx, by0, by1, bw in getattr(self, "_thick_bars", []):
            xg = self.gx(bx)
            top = st.top(xg) - self.y_lo
            bot = st.bottom(xg) - self.y_lo
            if st.n_lines > 1 and by0 <= top + 0.5 * d and by1 >= bot - 0.5 * d and \
                    not any(abs(x - bx) < 0.5 * d for x, _ in self.barlines):
                self.barlines.append((bx, bw))
        if st.n_lines == 1:
            # one-line staff: short barline (1 to 4 staff spaces), too short to be seen as a vertical stroke;
            # often classified as another sign
            for c in self.comps:
                if c.label == "barline" or c.w > max(0.35 * d, 3 * st.line_thickness):
                    continue
                if not (1.2 * d <= c.h <= 4.6 * d):
                    continue
                xg = self.gx(c.cx)
                mid = (float(st.top(xg)) + float(st.bottom(xg))) / 2 - self.y_lo
                if c.y > mid - 0.4 * d or c.y1 < mid + 0.4 * d:
                    continue
                if (c.mask > 0).mean(axis=0).max() < 0.85:
                    continue  # stroke solid over its whole height, not a sharp or a flat
                if any(abs(x - c.cx) < 0.6 * d for x, _ in self.barlines):
                    continue
                if any(abs(sx.x - c.cx) < 0.6 * d for sx in self.stems if sx.heads):
                    continue
                c.label = "barline"
                self.barlines.append((float(c.cx), c.w))
        for c in self.comps:
            if c.label == "barline":
                xg = self.gx(c.cx)
                top = float(st.top(xg)) - self.y_lo
                bot = float(st.bottom(xg)) - self.y_lo
                if st.n_lines == 1:
                    top, bot = top + 1.2 * d, bot - 1.2 * d
                if c.y > top + 0.5 * d or c.y1 < bot - 0.5 * d:
                    c.label = "other"  # rehearsal-mark frame, repeat bracket…: not a barline
                    continue
                if (c.mask > 0).mean(axis=0).max() < 0.75 and \
                        not self._slanted_line(c):
                    # not a straight stroke over the whole height: thick zigzag quarter rest (scan), read as a
                    # barline; it is a rest
                    c.label = "other"
                    continue
                # chord stem crossing the whole staff (heads above and below, old engraving) taken for a
                # barline: stemless black heads attached to the stroke, one of them outside the staff → it
                # is a stem
                hs = [i for i, hd in enumerate(self.heads) if hd.stem is None and hd.filled
                      and c.x - 0.6 * d <= hd.cx <= c.x1 + 0.6 * d and c.y - 0.9 * d <= hd.cy <= c.y1 + 0.9 * d]
                out_ = [i for i in hs if self.heads[i].cy < top - 0.3 * d or self.heads[i].cy > bot + 0.3 * d]
                if len(hs) >= 2 and out_:
                    c.label = "other"
                    colcov = (c.mask > 0).sum(axis=0)
                    xl = float(c.x + int(np.argmax(colcov)))
                    hy = [self.heads[i].cy for i in hs]
                    down = (c.y1 - max(hy)) > (min(hy) - c.y)
                    y0 = int(min(c.y, min(self.heads[i].y0 for i in hs)))
                    y1 = int(max(c.y1, max(self.heads[i].y1 for i in hs)))
                    self._paint_stem(xl, y0, y1)
                    self.stems.append(Stem(xl, y0, y1, 2, list(hs), 0, -1, "down" if down else "up"))
                    for i in hs:
                        self.heads[i].stem = len(self.stems) - 1
                    continue
                ys, xs = np.nonzero(c.mask)
                self.barlines.append((float(c.x + xs.mean()), c.w))
        self.barlines.sort()

    def _beam_row(self, x: float, y_from: int, step: int, max_len: float) -> Optional[int]:
        """Starting from y_from in direction step (±1), first row (within max_len pixels) where a beam
        (horizontal run of at least 2.5 staff spaces) crosses column x."""
        H, W = self.struct.shape
        xi = int(round(x))
        if not (0 <= xi < W):
            return None
        y = int(y_from)
        for _ in range(int(max_len)):
            y += step
            if not (0 <= y < H):
                return None
            for dx in (0, -1, 1, -2, 2):
                xx = xi + dx
                if 0 <= xx < W and self.struct[y, xx] and _run_through(self.struct[y, :], xx) >= 2.5 * self.d:
                    # a beam is thick (not a slur, a hairpin, a line)
                    th = 0
                    yy = y
                    while 0 <= yy < H and self.struct[yy, xx] and _run_through(self.struct[yy, :], xx) >= 2.0 * self.d:
                        th += 1
                        yy += step
                    if th < 0.3 * self.d:
                        return None
                    # up to the opposite edge of the beam (and of the attached beams)
                    while 0 <= y + step < H and self.struct[y + step, xx]:
                        y += step
                    return y
        return None

    def _paint_stem(self, x: float, y0: int, y1: int) -> None:
        """Fills the gap of a broken stem (for grouping by beam)."""
        xi = int(round(x))
        H, W = self.struct.shape
        self.struct[max(0, int(y0)):min(H, int(y1) + 1), max(0, xi - 1):min(W, xi + 1)] = 1

    def _bridge_stems(self):
        """Stems broken by the scan (old engraving, thin strokes): a stem stopping just before a beam
        is extended up to it; a stemless black head, with a stem stub turned towards a nearby
        beam, receives one."""
        d = self.d
        for st in self.stems:
            if not st.heads:
                continue
            if st.direction == "up":
                y = self._beam_row(st.x, st.y0, -1, 1.6 * d)
                if y is not None and y < st.y0 - 1:
                    self._paint_stem(st.x, y, st.y0)
                    st.y0 = y
                    st._bridged = int(y + 0.2 * d)
            else:
                y = self._beam_row(st.x, st.y1, 1, 1.6 * d)
                if y is not None and y > st.y1 + 1:
                    self._paint_stem(st.x, st.y1, y)
                    st.y1 = y
                    st._bridged = int(y - 0.2 * d)
        H, W = self.struct.shape
        for hi, h in enumerate(self.heads):
            if h.stem is not None or not h.filled or getattr(h, "stroke", False) or getattr(h, "small", False):
                continue
            for up in (True, False):
                x = h.x1 - 1 if up else h.x0 + 1
                xi = int(round(x))
                if not (0 <= xi < W):
                    continue
                # stem stub starting from the head (up on the right, down on the left)
                y = int(h.y0 if up else h.y1)
                step = -1 if up else 1
                n = 0
                while 0 <= y + step < H and any(0 <= xi + dx < W and self.struct[y + step, xi + dx] for dx in (-1, 0, 1)):
                    y += step
                    n += 1
                if n < 0.8 * d:
                    # no stem stub attached to the head: stem detached by a small gap (scan), which joins a
                    # beam
                    yb = self._beam_row(x, int(h.y0 if up else h.y1), step, 4.5 * d)
                    if yb is None:
                        continue
                    ya_, yb_ = sorted((int(h.y0 if up else h.y1), yb))
                    colm = self.struct[ya_:yb_ + 1, max(0, xi - 2):min(W, xi + 3)].any(axis=1)
                    if len(colm) < 1.5 * d or colm.mean() < 0.4:
                        continue
                    # longest gap of the stem: a stroke erased with a staff line
                    gaps_ = np.diff(np.concatenate([[-1], np.nonzero(colm)[0], [len(colm)]])) - 1
                    if gaps_.max() > 1.3 * d:
                        continue
                else:
                    yb = self._beam_row(x, y, step, 1.6 * d)
                    if yb is None:
                        continue
                y0, y1 = (yb, int(h.cy)) if up else (int(h.cy), yb)
                if y1 - y0 < 2.4 * d:
                    continue
                self._paint_stem(x, y0, y1)
                self.stems.append(Stem(float(x), y0, y1, 2, [hi], 0, -1, "up" if up else "down"))
                h.stem = len(self.stems) - 1
                break
        self._net_stems()
        self._ledger_hollow_heads()

    def _ledger_hollow_heads(self) -> None:
        """Open head on a ledger line: when the line is removed, the ring is cut into two arcs and the
        head is not recognised; a headless stem remains. At the end (outside the staff) of a
        headless stem, a ring is looked for in the original image (lines included)."""
        d = self.d
        B = self.B > 0
        H, W = B.shape
        hw, hh = 0.6 * d, 0.42 * d
        yy, xx = np.mgrid[-int(hh) - 1:int(hh) + 2, -int(hw) - 1:int(hw) + 2]
        ell = (xx / hw) ** 2 + (yy / hh) ** 2 <= 1.0
        inner = (xx / (hw * 0.5)) ** 2 + (yy / (hh * 0.45)) ** 2 <= 1.0
        ring = ell & ~((xx / (hw * 0.75)) ** 2 + (yy / (hh * 0.65)) ** 2 <= 1.0)
        lt_ = max(1.0, float(self.staff.line_thickness or 0.12 * d))
        for si, s in enumerate(self.stems):
            if s.heads or s.y1 - s.y0 < 2.3 * d:
                continue
            xg = self.gx(s.x)
            top = float(self.staff.top(xg)) - self.y_lo
            bot = float(self.staff.bottom(xg)) - self.y_lo
            best = None
            for up, tip in ((True, s.y1), (False, s.y0)):
                if top - 0.4 * d < tip < bot + 0.4 * d:
                    continue  # end inside the staff: not a ledger-line case
                other = s.y0 if up else s.y1
                if (up and other > bot + 0.3 * d) or (not up and other < top - 0.3 * d):
                    continue  # the stem must reach the staff (not a letter "f" below)
                cx0 = s.x - 0.55 * d if up else s.x + 0.55 * d
                for dy in np.arange(-0.6 * d, 0.61 * d, 1.0):
                    for dx in (-0.15 * d, 0.0, 0.15 * d):
                        cx, cy = cx0 + dx, tip + dy
                        # at the height of a ledger line (even position outside the staff)
                        pp = self.pos(cy, cx)
                        rp = int(round(pp))
                        if abs(pp - rp) > 0.3 or rp % 2 or -1 <= rp <= 9:
                            continue
                        if any(abs(o.cx - cx) < 0.9 * d and abs(o.cy - cy) < 0.8 * d for o in self.heads):
                            continue
                        y0, x0 = int(round(cy)) - ell.shape[0] // 2, int(round(cx)) - ell.shape[1] // 2
                        if y0 < 0 or x0 < 0 or y0 + ell.shape[0] > H or x0 + ell.shape[1] > W:
                            continue
                        sub = B[y0:y0 + ell.shape[0], x0:x0 + ell.shape[1]]
                        # rows crossed by a (ledger) line: ink on both sides, outside the head — not a black
                        # head, a slur, a text
                        ext = max(2, int(round(0.15 * d)))
                        if x0 - ext < 0 or x0 + ell.shape[1] + ext > W:
                            continue
                        left = B[y0:y0 + ell.shape[0], x0 - ext:x0].mean(axis=1)
                        right = B[y0:y0 + ell.shape[0], x0 + ell.shape[1]:x0 + ell.shape[1] + ext].mean(axis=1)
                        line_rows = (left > 0.8) & (right > 0.8)
                        # thin line (thickness of a staff line): not a beam
                        if line_rows.sum() > 1.8 * lt_ + 1:
                            continue
                        mid = ell.shape[0] // 2
                        # the targeted case: a ledger line crossing the head through its middle
                        if not line_rows[max(0, mid - int(0.2 * d) - 1):mid + int(0.2 * d) + 2].any():
                            continue
                        # … and extending beyond the head on both sides
                        ly = y0 + mid
                        xl, xr = int(cx - hw - 0.12 * d), int(cx + hw + 0.12 * d)
                        if xl < 0 or xr >= W or not (B[max(0, ly - 2):ly + 3, xl].any() and B[max(0, ly - 2):ly + 3, xr].any()):
                            continue
                        inn = inner & ~line_rows[:, None]
                        if inn.sum() < 3:
                            continue
                        # left and right edges of the ring, just above and below the line: black for a real
                        # head (not the space between two ledger lines, nor letters)
                        cyl, cxl = int(round(cy)) - y0, int(round(cx)) - x0
                        q = max(2, int(round(0.22 * d)))
                        side_ok = True
                        for rr in (cyl - q, cyl + q):
                            if not (0 <= rr < sub.shape[0]):
                                side_ok = False
                                break
                            lpart = sub[rr, max(0, cxl - int(hw) - 1):cxl - int(0.45 * hw)]
                            rpart = sub[rr, cxl + int(0.45 * hw) + 1:cxl + int(hw) + 2]
                            if not (lpart.any() and rpart.any()):
                                side_ok = False
                                break
                        if not side_ok:
                            continue
                        r_ = sub[ring].mean()
                        c_ = sub[inn].mean()
                        sc = r_ - c_
                        if r_ > 0.6 and c_ < 0.2 and (best is None or sc > best[0]):
                            best = (sc, cx, cy, up)
            if best is None:
                continue
            _, cx, cy, up = best
            hd = Head(float(cx), float(cy), int(cx - hw), int(cy - hh), int(cx + hw), int(cy + hh), False)
            if _os_env("PS_DBGLEDGER"):
                print("LEDGERHEAD", self.page, round(self.gx(cx)), round(self.gy(cy)), flush=True)
            hd.stem = si
            self.heads.append(hd)
            s.heads.append(len(self.heads) - 1)
            s.direction = "up" if up else "down"

    def _net_stems(self):
        """Stems too thin or too pale for the classic analysis (old engraving): a head left without a
        stem receives one if the network sees a stem starting from its edge (right going up, left
        going down) and the ink is there."""
        net = self._net_probs()
        if net is None:
            return
        prob, y0n = net
        from .symbol_net import CLASSES
        P_ = prob[CLASSES.index("stem")]
        Hn, Wn = P_.shape
        d = self.d
        B = self.B
        H, W = B.shape
        for hi, h in enumerate(self.heads):
            if h.stem is not None or getattr(h, "stroke", False) or getattr(h, "small", False):
                continue
            # black heads confirmed by the network only (a doubtful head — text, articulation — does not need
            # a stem)
            if not h.filled or getattr(h, "net_pb", 1.0 if getattr(h, "from_net", False) else 0.0) < 0.3:
                continue
            best = None
            for up in (True, False):
                xe = h.x1 if up else h.x0
                for xi in range(int(xe - 0.35 * d), int(xe + 0.35 * d) + 1):
                    if not (0 <= xi < Wn):
                        continue
                    step = -1 if up else 1
                    yy = int(h.cy - y0n)
                    if not (0 <= yy < Hn):
                        continue
                    # the stem starts from the head: allows a start within half a staff space
                    start = None
                    for k in range(int(0.9 * d)):
                        y_ = yy + step * k
                        if 0 <= y_ < Hn and P_[y_, xi] > 0.4:
                            start = y_
                            break
                    if start is None:
                        continue
                    y_ = start
                    gap = 0
                    end = start
                    while 0 <= y_ + step < Hn and abs(y_ - yy) < 5 * d:
                        y_ += step
                        if P_[y_, xi] > 0.4:
                            end, gap = y_, 0
                        else:
                            gap += 1
                            if gap > 0.3 * d:
                                break
                    L = abs(end - yy)
                    if L < 2.3 * d:
                        continue
                    ya, yb = sorted((yy, end))
                    col = B[max(0, ya + y0n):min(H, yb + y0n + 1), max(0, xi - 1):min(W, xi + 2)].any(axis=1)
                    if col.size == 0 or col.mean() < 0.6:
                        continue
                    if best is None or L > best[0]:
                        best = (L, xi, ya + y0n, yb + y0n, up)
            if best is None:
                continue
            L, xi, ya, yb, up = best
            near = [o for o in self.stems if o.y1 > o.y0 and abs(o.x - xi) < 0.5 * d and o.y0 < yb and ya < o.y1]
            if near:
                o = near[0]
                if o.heads:
                    continue
                # stem already found but left without a head: the head goes to it
                o.heads.append(hi)
                o.y0, o.y1 = min(o.y0, int(h.cy)), max(o.y1, int(h.cy))
                o.direction = "up" if up else "down"
                h.stem = self.stems.index(o)
                continue
            self._paint_stem(float(xi), int(ya), int(yb))
            self.stems.append(Stem(float(xi), int(ya), int(yb), 2, [hi], 0, -1, "up" if up else "down"))
            h.stem = len(self.stems) - 1

    def _beams(self):
        """Counts beams/flags at the end of each stem and groups the stems connected by the same
        beam."""
        d = self.d
        H, W = self.struct.shape
        self._bridge_stems()
        # a thickened tremolo stroke may pass for a head: a real head is on one side of the stem, the stroke
        # is centred on the stem. It may also cut the stem in two: the half carrying only the "stroke-head" is
        # attached to the neighbouring stem in its extension.
        def straddles(h, st):
            return abs(h.cx - st.x) < 0.3 * d or min(st.x - h.x0, h.x1 - st.x) > 0.25 * d

        def stroke_like(h, st):
            if h.filled:
                return straddles(h, st)
            # "open head" formed by the white between two strokes: only next to a real black head on the same
            # stem (a chord does not mix the two)
            return straddles(h, st) and any(self.heads[k].filled and not straddles(self.heads[k], st)
                                            for k in st.heads)
        for s in self.stems:
            if not s.heads:
                continue
            bad = [hi for hi in s.heads if stroke_like(self.heads[hi], s)]
            if not bad:
                continue
            keep = [hi for hi in s.heads if hi not in bad]
            if not keep:
                # cut stem: another stem in its extension carries the real head
                partner = [o for o in self.stems if o is not s and o.heads and abs(o.x - s.x) < 0.4 * d
                           and (abs(o.y0 - s.y1) < 1.6 * d or abs(s.y0 - o.y1) < 1.6 * d or
                                (o.y0 <= s.y1 and s.y0 <= o.y1))
                           and any(not stroke_like(self.heads[k], o) for k in o.heads)]
                if not partner:
                    continue
                o = partner[0]
                o.y0, o.y1 = min(o.y0, s.y0), max(o.y1, s.y1)
                s.y1 = s.y0  # absorbed stem
            for hi in bad:
                self.heads[hi].stem = None
                self.heads[hi].used = True
                self.heads[hi].stroke = True
            s.heads = keep
        rem = self.struct.copy()
        for h in self.heads:
            if h.filled and not getattr(h, "stroke", False):
                y0, y1 = max(0, int(h.y0 - 1)), min(H, int(h.y1 + 1))
                x0, x1 = max(0, int(h.x0 - 1)), min(W, int(h.x1 + 1))
                rem[y0:y1, x0:x1] = 0
        stems_only = cv2.bitwise_and(self.vopen, self.struct)
        # a stack of welded beams passes the vertical opening: only the columns of the found stems count
        # as stems (otherwise the beam is erased before counting)
        smask = np.zeros_like(self.struct)
        for st_ in self.stems:
            xa = int(round(st_.x - st_.w / 2 - 1))
            xb = int(round(st_.x + st_.w / 2 + 1)) + 1
            smask[max(0, int(st_.y0)):min(H, int(st_.y1) + 1), max(0, xa):min(W, xb)] = 1
        wide = cv2.bitwise_and(stems_only, cv2.bitwise_not(smask * 255) // 255)
        # opening components wider than a stem: beam, not stem
        nw, lw, sw, _ = cv2.connectedComponentsWithStats(stems_only, connectivity=8)
        wmax_ = max(0.4 * d, 3 * self.staff.line_thickness)
        big = np.zeros(nw, bool)
        big[1:] = sw[1:, cv2.CC_STAT_WIDTH] > 2 * wmax_
        stems_only = np.where(big[lw] & (wide > 0), 0, stems_only).astype(stems_only.dtype)
        rem = cv2.bitwise_and(rem, cv2.bitwise_not(stems_only * 255) // 255)
        self._tremolos(rem)
        # grouping: stems + rest, connected components
        conn = cv2.bitwise_or(rem, stems_only)
        n, lab = cv2.connectedComponents(conn, connectivity=8)
        # 1st pass: ink runs at the end of each stem
        samples = {}
        all_lens = []
        for si, s in enumerate(self.stems):
            if not s.heads:
                continue
            x = int(round(s.x))
            if s.direction == "up":
                tip = s.y0
                ys = np.arange(max(0, int(tip - 0.3 * d)), min(H, int(tip + 3.2 * d)))
                fys = np.arange(max(0, int(tip - 0.2 * d)), min(H, int(tip + 2.2 * d)))
            else:
                tip = s.y1
                ys = np.arange(max(0, int(tip - 3.2 * d)), min(H, int(tip + 0.3 * d)))
                fys = np.arange(max(0, int(tip - 2.2 * d)), min(H, int(tip + 0.2 * d)))
            labs = lab[s.y0:s.y1, max(0, x - 1):x + 2]
            vals = labs[labs > 0]
            s.group = int(np.bincount(vals).argmax()) if len(vals) else -1
            by = getattr(s, "_bridged", None)
            if by is not None:
                # broken stem extended up to the beam: group of the beam
                win = lab[max(0, by - 2):by + 3, max(0, x - 3):x + 4]
                wv = win[win > 0]
                if len(wv):
                    s.group = int(np.bincount(wv).argmax())
            sides = []
            for side in (-1, 1):
                cols = []
                for off in (0.25, 0.4, 0.55):
                    xc = int(round(x + side * (s.w / 2 + off * d)))
                    if 0 <= xc < W:
                        L = _runs(rem[ys, xc], 0.18 * d, 3.2 * d)
                        cols.append(L)
                        all_lens.extend(L)
                sides.append(cols)
            flags = []
            for off in (0.25, 0.4, 0.55):
                xc = int(round(x + s.w / 2 + off * d))
                if 0 <= xc < W:
                    flags.append(_runs(rem[fys, xc], 0.15 * d, 3.2 * d))
            samples[si] = (sides, flags)
        # thickness of a single beam on this staff
        small = [L for L in all_lens if L <= 0.9 * d]
        bt = float(np.median(small)) if len(small) >= 3 else 0.5 * d
        bt = min(max(bt, 0.3 * d), 0.75 * d)

        def count(lens):
            return sum(max(1, int(round((L + 0.5 * bt) / (1.5 * bt)))) for L in lens)
        # 2nd pass: counting
        for si, (sides, flags) in samples.items():
            s = self.stems[si]
            best = 0
            for cols in sides:
                if cols:
                    best = max(best, int(np.median([count(c) for c in cols])))
            s._flag = int(np.median([count(f) for f in flags])) if flags else 0
            s.beams = min(best, 4)
            if s._flag == 0 and best == 0:
                s._flag = self._far_flag(s, rem)
            if _os_env("PS_DBGFLAG2"):
                import os as _o
                _ax, _ay = [float(v) for v in _o.environ["PS_DBGFLAG2"].split(",")]
                if abs(self.gx(s.x) - _ax) < 1.5 * d and abs(self.gy((s.y0 + s.y1) / 2) - _ay) < 3 * d:
                    print("FLAG2", round(self.gx(s.x)), round(self.gy(s.y0)), round(self.gy(s.y1)), s.direction,
                          s.beams, s._flag, flags, round(bt, 1), round(d, 1), flush=True)
        if _os_env("PS_DBGSTEMS"):
            _bx0, _bx1, _by0, _by1 = (float(v) for v in _os_env("PS_DBGSTEMS").split(","))
            for s in self.stems:
                if s.heads and _bx0 <= self.gx(s.x) <= _bx1 and _by0 <= self.gy((s.y0 + s.y1) / 2) <= _by1:
                    print("STEM", round(self.gx(s.x)), round(self.gy(s.y0)), round(self.gy(s.y1)), s.direction,
                          "group", s.group, "beams", s.beams, "flag", getattr(s, "_flag", None), flush=True)
        # groups: at least two stems sharing a beam
        from collections import Counter
        cnt = Counter(s.group for s in self.stems if s.heads and s.group >= 0)
        for s in self.stems:
            if s.group >= 0 and cnt[s.group] < 2:
                s.group = -1
            if s.group < 0 and s.heads:
                s.beams = min(4, getattr(s, "_flag", s.beams))
            if s.group >= 0 and s.beams == 0:
                # attached to the group without a beam seen at the end of the stem (slur touching the
                # neighbouring beam…): doubtful duration
                s.beams = 1
                s._dur_weak = True
        self._beams_on_lines()
        self._weak_flags(rem)

    def _beams_on_lines(self) -> None:
        """Beam lying exactly on a staff line: erased with the line, it is no longer seen (or its
        pieces are taken for rests). Neighbouring stems stopping on the same line, connected on
        the original image by a stroke thicker than a line, form a group of eighths."""
        d = self.d
        st = self.staff
        lt = max(1.0, float(st.line_thickness))
        B = self.B
        H, W = B.shape

        def vrun(x, y):
            # ink in the column around the line (line + beam attached or not)
            x, y = int(round(x)), int(round(y))
            if not (0 <= x < W):
                return 0
            a_, b_ = max(0, int(y - 0.45 * d)), min(H, int(y + 0.45 * d) + 1)
            return int(B[a_:b_, x].sum())
        cands = []
        for s in self.stems:
            if not s.heads or (getattr(s, "_flag", 0) and s.group < 0):
                continue
            tip = s.y0 if s.direction == "up" else s.y1
            ly = [float(v) - self.y_lo for v in st.line_ys(self.gx(s.x))]
            near = min(ly, key=lambda v: abs(v - tip))
            if abs(near - tip) > lt + 0.45 * d:
                continue
            cands.append((s.x, (near + tip) / 2.0, s))
        cands.sort(key=lambda t: t[0])
        groups, cur = [], []
        for x, y, s in cands:
            if cur:
                x0, y0, s0 = cur[-1]
                ok = x - x0 <= 4.5 * d and s0.direction == s.direction
                if ok:
                    xs = np.linspace(x0 + 0.3 * d, x - 0.3 * d, 12)
                    ys = np.linspace(y0, y, 12)
                    thick = [vrun(xx, yy) for xx, yy in zip(xs, ys)]
                    ok = sum(1 for t in thick if t >= lt + max(2.0, 0.15 * d)) >= 9
                if ok:
                    cur.append((x, y, s))
                    continue
                if len(cur) >= 2:
                    groups.append(cur)
            cur = [(x, y, s)]
        if len(cur) >= 2:
            groups.append(cur)
        base = 100000
        for k, g in enumerate(groups):
            if all(s_.beams for _, _, s_ in g):
                continue  # beam already seen
            known = [s_.group for _, _, s_ in g if s_.group >= 0]
            gid = known[0] if known else base + k
            for _, _, s_ in g:
                if not s_.beams:
                    s_.beams = 1
                if s_.group < 0:
                    s_.group = gid
            # pieces of the beam left after erasing the lines: not whole rests, half rests or whole-note heads
            xa, xb = g[0][0], g[-1][0]
            ya, yb = min(y for _, y, _ in g) - 0.8 * d, max(y for _, y, _ in g) + 0.8 * d
            for c in self.comps:
                if c.label in ("rest_block", "head_breve", "head_whole") and xa - 0.2 * d <= c.cx <= xb + 0.2 * d \
                        and ya <= c.cy <= yb and c.h <= 1.0 * d:
                    c.label = "other"

    def _far_flag(self, s, rem) -> int:
        """Flag of an eighth whose stem ends inside the staff: cut by the erased lines, only pieces
        moving away from the stem going down (or up) remain. They are looked for further and
        lower than an ordinary flag, outside the noteheads."""
        d = self.d
        H, W = rem.shape
        x = s.x + s.w / 2
        if s.direction == "up":
            y0, y1 = int(s.y0), int(s.y0 + 3.0 * d)
        else:
            y0, y1 = int(s.y1 - 3.0 * d), int(s.y1)
        y0, y1 = max(0, y0), min(H, y1)
        if y1 - y0 < 2 * d:
            return 0
        heads = [h for h in self.heads if h.x1 > x - 0.2 * d and h.x0 < x + 1.4 * d and h.y1 > y0 and h.y0 < y1]
        pts = []
        for off in (0.3, 0.5, 0.7, 0.9, 1.1):
            xc = int(round(x + off * d))
            if not (0 <= xc < W):
                continue
            col = rem[y0:y1, xc].astype(bool).copy()
            for h in heads:
                if h.x0 - 1 <= xc <= h.x1 + 1:
                    col[max(0, int(h.y0) - y0):max(0, int(h.y1) - y0 + 1)] = False
            c8 = col.astype(np.int8)
            p_ = np.diff(np.concatenate([[0], c8, [0]]))
            st_, en_ = np.nonzero(p_ == 1)[0], np.nonzero(p_ == -1)[0]
            good = [(a, b) for a, b in zip(st_, en_) if 0.2 * d <= b - a <= 1.6 * d]
            if good:
                # piece closest to the end of the stem
                a, b = min(good, key=lambda ab: ab[0]) if s.direction == "up" else max(good, key=lambda ab: ab[1])
                pts.append((off, (a + b) / 2.0))
        if len(pts) < 3:
            return 0
        # a flag moves away from the stem going away from the end (towards the head)
        ys_ = [y for _, y in pts]
        trend = ys_[-1] - ys_[0] if s.direction == "up" else ys_[0] - ys_[-1]
        mono = all((ys_[k + 1] - ys_[k]) * (1 if s.direction == "up" else -1) >= -0.15 * d for k in range(len(ys_) - 1))
        return 1 if trend >= 0.5 * d and mono else 0

    def _weak_flags(self, rem: np.ndarray) -> None:
        """Doubtful flag: the ink seen at the end of the stem belongs to a very long stroke (slur,
        extended ledger line) and not to a flag."""
        d = self.d
        H, W = rem.shape
        n, lab, st, _ = cv2.connectedComponentsWithStats(rem, connectivity=8)
        for s in self.stems:
            if not s.heads or s.group >= 0 or s.beams < 1:
                continue
            tip = s.y0 if s.direction == "up" else s.y1
            if s.direction == "up":
                fy0, fy1 = int(tip - 0.2 * d), int(tip + 2.2 * d)
            else:
                fy0, fy1 = int(tip - 2.2 * d), int(tip + 0.2 * d)
            xc0, xc1 = int(s.x + s.w / 2 + 0.2 * d), int(s.x + s.w / 2 + 0.6 * d)
            win = lab[max(0, fy0):min(H, fy1), max(0, xc0):min(W, xc1)]
            ids = [i for i in np.unique(win) if i > 0]
            # very long stroke (slur) or small bit of ink (ledger line at the end of the stem): a real flag
            # goes down along the stem over more than a staff space
            if ids and all(st[i, cv2.CC_STAT_WIDTH] > 3.5 * d or
                           (st[i, cv2.CC_STAT_HEIGHT] < 1.1 * d and st[i, cv2.CC_STAT_AREA] < 0.3 * d * d)
                           for i in ids):
                s._dur_weak = True

    def _tremolos(self, rem: np.ndarray) -> None:
        """Measured tremolos: short oblique strokes crossing the stem between the head and the end
        (or the beam). A stroke crosses the stem: it is seen on both sides, unlike a flag or a
        partial beam; it does not join another stem, unlike a beam. The strokes found are erased
        from "rem" so as not to be counted as beams."""
        d = self.d
        H, W = rem.shape
        n, lab, stats, _ = cv2.connectedComponentsWithStats(rem, connectivity=8)
        if n <= 1:
            return
        ok = np.zeros(n, bool)
        for i in range(1, n):
            x, y, w, h, a = stats[i]
            ok[i] = 0.15 * d <= w <= 1.15 * d and 0.2 * d <= h <= 1.6 * d and a >= 0.06 * d * d
        for s in self.stems:
            if not s.heads:
                continue
            hs = [self.heads[i] for i in s.heads]
            if s.direction == "up":
                ya, yb = s.y0 + 0.1 * d, min(h.y0 for h in hs) - 0.25 * d
            else:
                ya, yb = max(h.y1 for h in hs) + 0.25 * d, s.y1 - 0.1 * d
            if yb - ya < 0.6 * d:
                continue
            ys = np.arange(max(0, int(ya)), min(H, int(yb)))
            x = s.x
            counts, comps = [], set()
            for side in (-1, 1):
                best = 0
                for off in (0.3, 0.45):
                    xc = int(round(x + side * (s.w / 2 + off * d)))
                    if not (0 <= xc < W):
                        continue
                    col = lab[ys, xc]
                    good = np.isin(col, np.flatnonzero(ok)) & (col > 0)
                    runs = _runs(good.astype(np.uint8), 0.18 * d, 1.0 * d)
                    best = max(best, len(runs))
                    comps.update(int(c) for c in np.unique(col[good]))
                counts.append(best)
            k = min(counts)
            if k <= 0:
                continue
            # each component must touch the stem (stroke crossing it)
            touching = []
            for c in comps:
                x0c, y0c, wc, hc, _ = stats[c]
                if x0c <= x + s.w / 2 + 1.5 and x0c + wc >= x - s.w / 2 - 1.5:
                    touching.append(c)
            if not touching:
                continue
            s.tremolo = min(4, k)
            for c in comps:
                x0c, y0c, wc, hc, _ = stats[c]
                sub = lab[y0c:y0c + hc, x0c:x0c + wc] == c
                rem[y0c:y0c + hc, x0c:x0c + wc][sub] = 0

    # ------------------------------------------------------------ 3. assemblage
    def assemble(self) -> StaffResult:
        d = self.d
        st = self.staff
        res = StaffResult(staff=st)
        syms = sorted(self.symbols, key=lambda c: c.x)
        x_start = st.x0 - self.x_lo
        clef_comp = None
        cands_clef = [c for c in syms if c.label.startswith("clef") and c.x < x_start + 4 * d and c.h > 2.5 * d]
        # a group bracket or the system line (scan) may pass for a treble clef: a clef well placed on the
        # staff is preferred
        good = [c for c in cands_clef if self._clef_placement_ok(c, check_dist=False)]
        if len(good) >= 2:
            # curled end of the brace or of the system line (old engraving) taken for a treble clef: a real
            # clef follows it closely — that is the one
            g2 = [c for c in good[1:] if c.x - good[0].x1 < 2.5 * d and c.x > good[0].x + 0.5 * d]
            if g2 and good[0].label.startswith("clef_G"):
                good = g2 + [c for c in good if c is not good[0] and c not in g2]
        if cands_clef:
            clef_comp = (good or cands_clef)[0]
        if _os_env("PS_DBGCLEF"):
            print("CLEF", self.page, st.index, [(c.label, round(c.dist, 2), int(c.x), round(c.h / d, 2),
                  round(self.pos(c.cy, c.cx), 2)) for c in syms if c.x < x_start + 4 * d and c.h > 1.5 * d],
                  "->", clef_comp.label if clef_comp else None, flush=True)
            if clef_comp is None:
                print("  comps", [(c.label, round(c.dist, 2), int(c.x), int(c.w), round(c.h / d, 2), round(self.pos(c.cy, c.cx), 2))
                                  for c in self.comps if c.x < x_start + 5 * d], flush=True)
        after = clef_comp.x1 if clef_comp is not None else x_start
        # "C" of an old engraving taken for an isolated open head: not a note
        for c in syms:
            if c.label in ("ts_0", "ts_common", "ts_cut") and 1.6 * d <= c.h <= 2.6 * d and \
                    abs(self.pos(c.cy, c.cx) - 4) < 1.0 and after < c.x < after + 6 * d:
                for h in self.heads:
                    if h.stem is None and not h.filled and c.x <= h.cx <= c.x1 + 1.0 * d and c.y <= h.cy <= c.y1 \
                            and h.x0 < c.x1 + 0.3 * d:
                        h.stroke = True
        # flags (often double) at the end of a stem, outside the head: the small loop they form is not a
        # whole note; the stem keeps its flags
        for h in self.heads:
            if h.stem is not None or h.filled or getattr(h, "stroke", False):
                continue
            for s in self.stems:
                if not s.heads or s.beams > 0:
                    continue
                tip = s.y1 if s.direction == "down" else s.y0
                if s.x - 0.4 * d <= h.x0 <= s.x + 0.5 * d and h.y0 - 0.6 * d <= tip <= h.y1 + 0.6 * d \
                            and all(abs(self.heads[k].cy - h.cy) > 1.2 * d for k in s.heads):
                    h.stroke = True
                    if not getattr(s, "_flag", 0):
                        s._flag = 2 if (h.y1 - h.y0) >= 0.9 * d else 1
                        if s.group < 0:
                            s.beams = s._flag
                    break
        # short stem and flags of an eighth / sixteenth merged into a spot under (or over) the head: read
        # as a whole note, and the head stays without a stem. Stemless black head + "whole note" just
        # below / above, connected by a vertical stroke → the stem and its flags.
        Bb = self.B > 0
        for hi_, f in enumerate(self.heads):
            if f.stem is not None or not f.filled or getattr(f, "stroke", False) or getattr(f, "small", False):
                continue
            for h in self.heads:
                if h is f or h.stem is not None or h.filled or getattr(h, "stroke", False):
                    continue
                dy = h.cy - f.cy
                if abs(h.cx - f.cx) > 0.7 * d or not (1.5 * d <= abs(dy) <= 3.6 * d):
                    continue
                down = dy > 0
                ya, yb = (int(f.cy), int(h.cy)) if down else (int(h.cy), int(f.cy))
                best = None
                # stem at the edge of the head: left going down, right going up; the flags go to the right
                # of the stem
                edge = int(f.x0) if down else int(f.x1)
                for x in range(edge - 2, edge + 3):
                    if 0 <= x < Bb.shape[1]:
                        cov = Bb[ya:yb, x].mean() if yb > ya else 0
                        if best is None or cov > best[0]:
                            best = (cov, x)
                if best is None or best[0] < 0.85:
                    continue
                xs_ = best[1]
                if h.cx < xs_ + 0.15 * d:
                    continue
                y0s, y1s = (int(f.y0), int(h.y1)) if down else (int(h.y0), int(f.y1))
                nfl = 2 if (h.y1 - h.y0) >= 1.0 * d else 1
                self.stems.append(Stem(float(xs_), y0s, y1s, 2, [hi_], nfl, -1, "down" if down else "up"))
                self.stems[-1]._flag = nfl
                f.stem = len(self.stems) - 1
                h.stroke = True
                break
        if clef_comp is not None:
            # key signature of sharps welded into a single component (heavy-ink engraving): not recognised, it
            # passed for a note (black head and stem) just after the clef
            syms = self._welded_sharps(clef_comp, syms)
        cands = ([self.heads[h].x0 for s in self.stems for h in s.heads] +
                 [h.x0 for h in self.heads if h.stem is None and not h.filled and not getattr(h, "stroke", False)] +
                 [c.x for c in syms if c.label.startswith("rest") or c.label == "head_whole"] +
                 [bx for (bx, _) in self.barlines if bx > x_start + 3 * d])
        # time signature at the start of the staff (two stacked digits): nothing before it is a note (belly of
        # a key-signature flat taken for a black head)
        ts_head = None
        digs = [c for c in syms if c.label.startswith("ts_") and c.label[3:].isdigit()
                and after < c.x < after + 9 * d and -1.0 <= self.pos(c.cy, c.cx) <= 9.0]
        for a_ in digs:
            if any(b_ is not a_ and abs(b_.cx - a_.cx) < 0.5 * d and b_.cy > a_.cy + 1.2 * d for b_ in digs):
                if not any(bx < a_.x for (bx, _) in self.barlines if bx > after):
                    ts_head = a_.x
                break
        if ts_head is not None:
            after = max(after, ts_head - 0.1 * d)
        cands = [v for v in cands if v > after]
        first_event_x = min(cands + [self.R.shape[1]])
        # ---- header: clef, key signature, time signature
        header_end = 0.0
        if clef_comp is not None:
            res.clef = self._clef_from(clef_comp)
            header_end = clef_comp.x1
            res.clef_end = float(self.gx(clef_comp.x1))
        key_accs = []
        ts_digits = []
        clef_frags: list = []
        for c in syms:
            if c.x1 > first_event_x + 0.2 * d:
                break
            if c is clef_comp or c.x < header_end - 0.2 * d and c is not clef_comp and c.label in ACCIDENTALS:
                continue
            if clef_comp is not None and (c.x + c.x1) / 2 <= (clef_comp.x + clef_comp.x1) / 2:
                continue  # before the clef (brace, group bracket…)
            if clef_comp is not None and clef_comp.label == "clef_F" and not key_accs and not ts_digits \
                    and c.label not in ("sharp", "flat") and c.w <= 0.8 * d and c.x1 <= clef_comp.x1 + 1.3 * d \
                    and c.h <= 2.2 * d and 4.0 <= self.pos(c.cy, c.cx) <= 8.0:
                header_end = max(header_end, c.x1)
                continue   # dots of the bass clef (welded: read as "3", rest…): not a time signature
            if c.label == "double_flat":
                c.label = "flat"
            if clef_comp is not None and res.clef is not None and res.clef.sign == "C" \
                    and c.label.startswith("ts_") and not key_accs and not ts_digits \
                    and c.x <= clef_comp.x1 + 0.4 * d and c.y >= clef_comp.y - 0.3 * d \
                    and c.y1 <= clef_comp.y1 + 0.3 * d \
                    and any(o.label in ("sharp", "flat") and c.x1 - 0.2 * d <= o.x <= c.x1 + 1.0 * d for o in syms):
                # piece of the clef (lobes of a C clef read as a "9"): not a time signature
                clef_frags.append(c)
                header_end = max(header_end, c.x1)
                continue
            if ts_head is not None and c.label.startswith("ts_") and c.x1 < ts_head + 0.2 * d:
                continue  # welded flats read as a time signature ("¢") before the real time signature
            if c.label.startswith("ts_") and key_accs and not ts_digits and key_accs[-1].label == "sharp" \
                    and c.x - key_accs[-1].x1 < 0.8 * d and 0.55 * key_accs[-1].h <= c.h <= 1.3 * key_accs[-1].h \
                    and c.x1 > key_accs[-1].x1 + 0.3 * d and 0.0 <= self.pos(c.cy, c.cx) <= 8.0 \
                    and self._count_verticals(c) in (1, 2) \
                    and not any(o is not c and o.label.startswith("ts_") and abs(o.cx - c.cx) < 0.6 * d for o in syms):
                c.label = "sharp"   # key-signature sharp (heavy ink) read as a digit
            if c.label in ("sharp", "flat") and clef_comp is not None and not ts_digits:
                key_accs.append(c)
            elif c.label.startswith("ts_") and -1.0 <= self.pos(c.cy, c.cx) <= 9.0:
                if self._slash_like(c) and self._has_simile_dot(c):
                    break  # measure repeat sign at the start of the staff, not a time signature
                ts_digits.append(c)
        # a last sharp/flat very close to the first note: accidental; two accidentals one above the other just
        # before the first note: those of a chord (a key signature never stacks two signs in the same column)
        col_ = [c for c in key_accs if key_accs and abs(c.cx - key_accs[-1].cx) < 0.5 * d]
        if len(col_) >= 2 and not ts_digits \
                and first_event_x - min(c.x1 for c in col_) < 1.5 * d:
            key_accs = [c for c in key_accs if c not in col_]
        elif key_accs and not ts_digits and first_event_x - key_accs[-1].x1 < 1.2 * d and \
                getattr(key_accs[-1], "_n_sharps", 0) < 2 and \
                not (ts_head is None and clef_comp is not None and {c.label for c in key_accs} == {"flat"}
                     and self._flat_chain(key_accs) > len(key_accs)):
            n_exp = abs(self.expected_key) if self.expected_key is not None else None
            if n_exp is None or len(key_accs) > n_exp:
                key_accs = key_accs[:-1]
        kinds = {c.label for c in key_accs}
        flat_strokes = 0
        if ts_head is not None and clef_comp is not None and kinds <= {"flat"} and \
                not any(c.label == "sharp" for c in syms if clef_comp.x1 < c.x < ts_head):
            # key-signature flats between the clef and the time signature: one vertical stroke each (attached
            # bellies make the symbol recognition lose flats)
            flat_strokes = len(self._header_strokes(clef_comp.x1 + 0.15 * d, ts_head - 0.15 * d))
        elif ts_head is None and clef_comp is not None and key_accs and kinds == {"flat"}:
            # no time signature (following pages): the flats following the first one, at regular intervals,
            # belong to it (belly read as a rest or a head)
            chain = self._flat_chain(key_accs, xs=True)
            if len(chain) > len(key_accs):
                flat_strokes = len(chain)
                header_end = max(header_end, chain[-1] + 0.75 * d)
        if _os_env("PS_DBGKEY"):
            print("KEY", int(self.y_lo), [(c.label, int(c.x), int(c.w), int(c.y), int(c.h)) for c in syms
                                                   if c.x1 < first_event_x + 0.2 * self.d][:12],
                  "accs", [(c.label, int(c.x), int(c.w)) for c in key_accs], flush=True)
        if len(kinds) == 1:
            n = 0
            for c in key_accs:
                if c.w < 1.45 * d:
                    n += 1  # too narrow for two welded signs (the belly of a flat counts as one stroke)
                    continue
                v = self._count_verticals(c)
                n += max(1, v // 2) if c.label == "sharp" else max(1, v)
            n = min(n, 7)
            if "flat" in kinds and flat_strokes > n:
                n = min(flat_strokes, 7)
            res.key = n if "sharp" in kinds else -n
        elif not key_accs and flat_strokes:
            res.key = -min(flat_strokes, 7)
        elif not key_accs and clef_comp is not None:
            res.key = 0
        for c in key_accs:
            header_end = max(header_end, c.x1)
        if ts_digits:
            res.time = self._time_from(ts_digits)
            if res.time is not None and res.time[1] not in (1, 2, 4, 8, 16, 32) or \
                    res.time is not None and res.time[1] == 1 and res.time[0] > 4:
                res.time = None  # "19/1": not a time signature
            if res.time is None and key_accs and len(kinds) == 1 and "flat" in kinds:
                # key-signature flat broken in two (stem and belly, scan) read as digits: each group stuck
                # after the key signature is one more flat
                last = max(c.x1 for c in key_accs)
                rest_ = sorted(ts_digits, key=lambda c: c.x)
                extra = []
                while rest_:
                    grp_ = [c for c in rest_ if c.x <= last + 0.6 * d and c.x < rest_[0].x + 0.8 * d]
                    if not grp_ or rest_[0].x > last + 0.6 * d:
                        break
                    gw = max(c.x1 for c in grp_) - min(c.x for c in grp_)
                    gh = max(c.y1 for c in grp_) - min(c.y for c in grp_)
                    if not (0.45 * d <= gw <= 1.5 * d and 1.6 * d <= gh <= 3.6 * d):
                        break
                    extra.append(grp_)
                    last = max(c.x1 for c in grp_)
                    rest_ = [c for c in rest_ if c not in grp_]
                if extra and not rest_:
                    res.key -= len(extra)
                    res.key = max(-7, res.key)
                    for g_ in extra:
                        key_accs.extend(g_)
                        header_end = max(header_end, max(c.x1 for c in g_))
                    ts_digits = []
        if ts_digits:
            if res.time is None:
                # "C" of an old engraving, read as a "0" (plus a detached piece): a single sign of about two
                # staff spaces centred on the 3rd line
                gx0 = min(c.x for c in ts_digits)
                grp = list(ts_digits) + [c for c in syms if c not in ts_digits and gx0 <= c.x < max(
                    x.x1 for x in ts_digits) + 0.6 * d and abs(self.pos(c.cy, c.cx) - 4) < 1.2 and c.h >= 1.2 * d]
                gy0, gy1 = min(c.y for c in grp), max(c.y1 for c in grp)
                gx1 = max(c.x1 for c in grp)
                if all(c.label in ("ts_0", "ts_common", "ts_cut") for c in ts_digits) and \
                        1.6 * d <= gy1 - gy0 <= 2.6 * d and gx1 - gx0 <= 2.2 * d and \
                        abs(self.pos((gy0 + gy1) / 2, (gx0 + gx1) / 2) - 4) < 0.8:
                    bar = [v for v in self.comps if v not in grp and v.w <= 0.5 * d and v.h >= 2.4 * d
                           and gx0 - 0.1 * d <= v.cx <= gx1 + 0.3 * d and v.y < gy0 and v.y1 > gy1]
                    res.time = (2, 2) if bar else (4, 4)
                    ts_digits = grp + bar
            header_end = max(header_end, max(c.x1 for c in ts_digits))
        if res.time is None and (clef_comp is not None or self.staff.n_lines == 5):
            # digits of an unusual font (old engraving): two stacked components between the key signature and
            # the first note, read among digits only
            lo = max([header_end] + [c.x1 for c in key_accs])
            # the "first note" may be the time signature itself (read as a head)
            st_ = self._stacked_time(lo - 0.3 * d, first_event_x + 2.5 * d)
            if st_ is not None:
                res.time, comps_ = st_
                ts_digits = list(comps_)
                header_end = max(header_end, max(c.x1 for c in comps_))
                self._ts_span = (self.gx(min(c.x for c in comps_)), self.gx(max(c.x1 for c in comps_)))
        res.header_end = self.gx(header_end)
        if _os_env("PS_DBGKEY"):
            print("TIME", int(self.y_lo), res.time, res.key, [(c.label, int(c.x)) for c in ts_digits], flush=True)
        used = set(id(c) for c in key_accs + ts_digits + clef_frags + ([clef_comp] if clef_comp else []))
        # ---- barlines (and repeat dots)
        bars = self._barline_types([b for b in self.barlines if b[0] > header_end - 0.5 * d or header_end == 0])
        typed = []
        for x, t in bars:
            near = [c for c in syms if c.label == "dot" and id(c) not in used and abs(c.cx - x) < 1.4 * d
                    and 2 <= self.pos(c.cy, c.cx) <= 6]
            left = [c for c in near if c.cx < x]
            right = [c for c in near if c.cx > x]
            if len(left) >= 2:
                t = "repeat-end"
                used.update(id(c) for c in left)
            if len(right) >= 2:
                t = "repeat-both" if t == "repeat-end" else "repeat-start"
                used.update(id(c) for c in right)
            typed.append((x, t))
        res.barlines = [(self.gx(x), t) for x, t in typed]
        # ---- measure repeats (⁒): thick oblique stroke between two dots
        res.simile_marks = [(self.gx(x), n) for x, n in self._simile_marks(syms, used, header_end)]
        # ---- notated events
        events: list[tuple[float, Event, list[Head]]] = []
        ref = self._head_reference()
        for s in self.stems:
            if not s.heads:
                continue
            hs = [self.heads[i] for i in s.heads]
            if max(h.x1 for h in hs) < header_end:
                continue
            if len(hs) == 1 and not hs[0].filled and s.group < 0:
                fix = self._flags_read_as_half(s, hs[0])
                if fix is not None:
                    hs[0].used = True
                    if _os_env("PS_DBGFLAG"):
                        print("FIX", [(int(self.gx(o.x)), o.heads, o.y0 + self.y_lo, o.y1 + self.y_lo) for o in self.stems
                                      if o is not s and abs(o.x - s.x) < 1.6 * d], flush=True)
                    real = [o for o in self.stems if o is not s and not o.heads and abs(o.x - s.x) < 1.6 * d]
                    if real:
                        # the real stem (without a recognised head): the note is attached to it
                        o = real[0]
                        s.x, s.y0, s.y1, s.w = o.x, o.y0, o.y1, o.w
                    hs, s.beams, s.direction = [fix[0]], fix[1], fix[2]
            filled = sum(h.filled for h in hs) >= len(hs) / 2
            scores = [h.hollow_score for h in hs if getattr(h, "hollow_score", None) is not None]
            if filled:
                t = BEAM_TYPES.get(s.beams, "64th")
            else:
                t = "half"
            ev = Event(kind="note", duration_type=t, stem=s.direction)
            ev.tremolo = s.tremolo
            if getattr(s, "_slash_trem", 0) and not ev.tremolo:
                ev.tremolo = s._slash_trem
            if not filled and not ev.tremolo and s.group < 0:
                # thick tremolo stroke at the end of a half note's stem, seen as a black head left free
                far = s.y0 if s.direction == "up" else s.y1
                for o in self.heads:
                    if o.stem is None and o.filled and not getattr(o, "small", False) and \
                            o.x0 - 0.1 * d <= s.x <= o.x1 + 0.1 * d and abs(o.cy - far) < 0.9 * d and \
                            o.y1 - o.y0 <= 1.4 * d:
                        ev.tremolo = 1
                        o.stroke = True
                        o.used = True
                        break
            if s.group >= 0:
                ev.beam_group = f"g{self.page}_{self.staff.index}_{s.group}"
            ev._stem = s
            if filled and getattr(s, "_dur_weak", False):
                ev._dur_weak = True
            if scores:
                ev._hollow_score = float(np.mean(scores))
            shapes = {getattr(h, "shape", None) or self._shape_of(h, s) for h in hs}
            if len(shapes) == 1 and "" not in shapes:
                ev.notehead = shapes.pop()
            if filled and not ev.notehead and self._small_heads(hs, s, ref):
                ev._grace_cand = True
            events.append((s.x, ev, hs))
        self._mark_graces(events)
        events = [e for e in events if not getattr(e[1], "_drop", False)]
        loose = [h for h in self.heads if h.stem is None and not h.filled and not getattr(h, "stroke", False)
                 and h.x0 > header_end
                 and self._ledger_ok(h.x0, h.x1, h.cy)]
        # stemless "open head" stuck just before a note, at its height: the hollow of a natural or a
        # sharp, not a whole note
        stemmed = [self.heads[i] for st in self.stems for i in st.heads]
        loose = [h for h in loose if not any(
            -0.2 * d <= o.x0 - h.x1 <= 0.7 * d and abs(o.cy - h.cy) <= 1.2 * d for o in stemmed)]
        # nor straddling a barline (loop of a flag closed by the barline)
        loose = [h for h in loose if not any(h.x0 - 0.1 * d < bx < h.x1 + 0.1 * d for bx, _ in self.barlines)]
        loose.sort(key=lambda h: h.cx)
        chords: list[list[Head]] = []
        for h in loose:
            for ch in chords:
                if abs(np.mean([k.cx for k in ch]) - h.cx) <= 0.6 * d and \
                        min(abs(k.cy - h.cy) for k in ch) <= 2.2 * d:
                    ch.append(h)
                    break
            else:
                chords.append([h])
        for ch in chords:
            ev = Event(kind="note", duration_type="whole")
            events.append((float(np.mean([(h.x0 + h.x1) / 2 for h in ch])), ev, ch))
        deferred = []
        for c in syms + [None]:
            if c is None:
                # short rests set aside: tremolo strokes of a whole or half note (stem welded to the strokes),
                # otherwise real rests
                for x in deferred:
                    used.add(id(x))
                    if self._tremolo_glyph(x, events):
                        continue
                    ev = Event(kind="rest", duration_type=REST_TYPES[x.label])
                    ev.bbox = self.bbox(x.x, x.y, x.x1, x.y1)
                    ev._comp = x
                    events.append((x.cx, ev, []))
                break
            if _os_env("PS_DBGWHOLE") and c.label in ("head_whole", "head_breve", "whole_stack"):
                print("WHOLE0", self.page, round(self.gx(c.cx)), round(self.gy(c.cy)), "staff_top",
                      round(float(self.staff.top((self.staff.x0 + self.staff.x1) / 2))), id(c) in used, flush=True)
            if id(c) in used:
                continue
            if c.label in ("head_whole", "head_breve", "whole_stack"):
                if _os_env("PS_DBGWHOLE"):
                    print("WHOLE", self.page, round(self.gx(c.cx)), round(self.gy(c.cy)), c.w, c.h,
                          round(self.pos(c.cy, c.cx), 1), c.x < header_end, flush=True)
                if c.x < header_end or not self._ledger_ok(c.x, c.x1, c.cy):
                    continue
                n_h = max(1, int(round(c.h / (1.0 * d)))) if c.label == "whole_stack" else 1
                hs_ = []
                for k in range(n_h):
                    y0 = c.y + k * c.h / n_h
                    y1 = c.y + (k + 1) * c.h / n_h
                    hs_.append(Head(c.cx, (y0 + y1) / 2, c.x, int(y0), c.x1, int(y1), False))
                events.append((c.cx, Event(kind="note", duration_type="breve" if c.label == "head_breve" else "whole"),
                               hs_))
                used.add(id(c))
            elif c.label == "multirest":
                n = self._multirest_count(c, syms, used)
                ev = Event(kind="rest", duration_type="whole", measure_rest=True)
                ev.multi_rest = n
                if getattr(c, "_block", 0):
                    ev._block = c._block  # number of measures given by the block itself
                    ev._number = n if n > 1 else 0
                ev.bbox = self.bbox(c.x, c.y, c.x1, c.y1)
                ev._comp = c
                events.append((c.cx, ev, []))
                used.add(id(c))
            elif c.label.startswith("rest"):
                if c.x < header_end + (0.4 * d if (ts_digits or res.time) else 0):
                    continue  # stuck to the time signature: piece of the "¢" or of a digit (scan)
                if any(o.label in ("ts_cut", "ts_common") and o is not c and abs(o.cx - c.cx) < 1.3 * d
                       and o.y < c.y1 and c.y < o.y1 for o in syms):
                    continue  # stroke of the "¢" detached on a scan
                # a rest is on the staff (or right next to it): otherwise it is a dynamic, a text…
                cpos = self.pos(c.cy, c.cx)
                lim = (-1.5, 9.5) if c.label == "rest_block" else (-3.0, 11.0)
                if not (lim[0] <= cpos <= lim[1]):
                    continue
                if c.label in ("rest_32nd", "rest_64th", "rest_16th") and self._stacked_flats(c, events):
                    used.add(id(c))
                    continue
                if c.label in ("rest_32nd", "rest_64th", "rest_16th") and c.h >= 2.5 * d and \
                        not getattr(c, "_deferred", False):
                    c._deferred = True
                    deferred.append(c)  # decided after the whole notes (possible tremolo)
                    continue
                if c.label == "rest_block" and \
                        any(h.x0 < c.x and c.x - 0.5 * d <= h.x1 for h in self.heads if h.stem is not None) and \
                        any(h.x1 > c.x1 and h.x0 <= c.x1 + 0.5 * d for h in self.heads if h.stem is not None):
                    # block squeezed between two neighbouring notes: piece of a slur, not a rest
                    used.add(id(c))
                    continue
                if c.label == "rest_block":
                    # whole / half rest: a solid block (several consecutive full rows), not a piece of slur
                    # (thin curved stroke)
                    mk = c.mask > 0
                    full = mk.mean(axis=1) >= 0.8
                    run_, best_ = 0, 0
                    for v in full:
                        run_ = run_ + 1 if v else 0
                        best_ = max(best_, run_)
                    # tremolo stroke: slanted parallelogram (the top of the left edge and that of the right
                    # edge are not at the same height)
                    cols_ = np.nonzero(mk.any(axis=0))[0]
                    q_ = max(1, len(cols_) // 4)
                    def _ytop(cs):
                        return float(np.mean([np.argmax(mk[:, j]) for j in cs]))
                    slant = abs(_ytop(cols_[:q_]) - _ytop(cols_[-q_:])) if len(cols_) >= 4 else 0.0
                    if mk.mean() < 0.55 or best_ < max(2, 0.2 * d) or slant > 0.18 * d:
                        if _os_env("PS_DBGBLOCK"):
                            print("BLOCKREJ", self.page, round(self.gx(c.cx)), round(self.gy(c.cy)), c.w, c.h,
                                  round(float(mk.mean()), 2), best_, round(d, 1), flush=True)
                        c._not_rest = True  # possible tremolo stroke (seen further on)
                        used.add(id(c))
                        continue
                if c.label in ("rest_quarter", "rest_8th"):
                    gh = self._grace_from_rest(c)
                    if gh is not None and _os_env("PS_DBGGR"):
                        print("GRACEREST", self.page, round(self.gx(c.cx)), round(self.gy(c.cy)), c.w, c.h, round(d, 1),
                              flush=True)
                        for r_ in (c.mask > 0)[::2]:
                            print("   ", ''.join('#' if v else '.' for v in r_))
                    if gh is not None:
                        # flagged grace note (head welded to the stem and flag) read as a quarter rest:
                        # ornamental grace note
                        ev = Event(kind="note", duration_type="eighth", stem="up")
                        ev.grace = True
                        ev.bbox = self.bbox(c.x, c.y, c.x1, c.y1)
                        events.append((gh.cx, ev, [gh]))
                        used.add(id(c))
                        continue
                if c.label == "rest_block":
                    t = self._block_rest_type(c)
                else:
                    t = REST_TYPES[c.label]
                ev = Event(kind="rest", duration_type=t)
                ev.bbox = self.bbox(c.x, c.y, c.x1, c.y1)
                ev._comp = c
                events.append((c.cx, ev, []))
                used.add(id(c))
        # stacked whole notes: groups the "whole note" events at the same place
        wholes = [e for e in events if e[1].duration_type == "whole" and not e[1].is_rest]
        for i, a in enumerate(wholes):
            for b in wholes[i + 1:]:
                if a[2] and b[2] and abs(a[0] - b[0]) <= 0.6 * d and b in events and a in events:
                    a[2].extend(b[2])
                    events.remove(b)
        # pitches of the heads
        for x, ev, hs in events:
            for h in hs:
                h.pos = int(round(self.pos(h.cy, h.cx)))
        self._net_head_positions(events)
        # three heads in a column on three neighbouring positions: impossible (a second always moves one
        # head to the other side of the stem); the middle one is the staff line between the two heads of a
        # third
        for x, ev, hs in events:
            if len(hs) < 3:
                continue
            for h in sorted(hs, key=lambda h: h.pos):
                lo = [o for o in hs if o.pos == h.pos - 1 and abs(o.cx - h.cx) < 0.3 * d]
                hi = [o for o in hs if o.pos == h.pos + 1 and abs(o.cx - h.cx) < 0.3 * d]
                if lo and hi and len(hs) >= 3:
                    hs.remove(h)
        if self.staff.n_lines == 1:
            # one-line staff: a note attached to the line (above or below, depending on the engraving) is on
            # the line; above / below is only kept if both sides are used (two instruments on the same line)
            ps_ = [h.pos for _, _, hs in events for h in hs]
            if not (any(4 < q <= 6 for q in ps_) and any(2 <= q < 4 for q in ps_)):
                for _, _, hs in events:
                    for h in hs:
                        if 3 <= h.pos <= 5:
                            h.pos = 4
        self._double_tremolos(events, used)
        self._tremolo_bars(events, used)
        # ---- accidentals stuck to their head (tight engraving): separated then classified
        extra_acc = self._touching_accidentals(events)
        # slightly small accidental (cut by a staff line) stuck in front of a head
        for c in self.comps:
            if c.label not in ACCIDENTALS or self.is_symbol(c) or c.dist > P("symbol_accept"):
                continue
            if not (0.9 * d <= c.h <= 3.9 * d and 0.3 * d <= c.w <= 1.4 * d):
                continue
            if any(0 <= h.x0 - c.x1 <= 0.6 * d and c.y - 0.3 * d <= h.cy <= c.y1 + 0.3 * d
                   for _, ev, hs in events for h in hs):
                extra_acc.append(c)
        if extra_acc:
            syms = sorted(syms + extra_acc, key=lambda c: c.x)
        if _os_env("PS_DBGAT"):
            import os as _o
            _ax, _ay = [float(v) for v in _o.environ["PS_DBGAT"].split(",")]
            if True:
                for c in self.comps:
                    if abs(self.gx(c.cx) - _ax) < 3 * d and abs(self.gy(c.cy) - _ay) < 3 * d:
                        print("DBGAT sym", c.label, round(self.gx(c.cx)), round(self.gy(c.cy)), c.w, c.h,
                              "header_end", round(self.gx(header_end)), id(c) in used, flush=True)
            for h in self.heads:
                if abs(self.gx(h.cx) - _ax) < 3 * d and abs(self.gy(h.cy) - _ay) < 3 * d:
                    st_ = self.stems[h.stem] if h.stem is not None else None
                    print("DBGAT head", round(self.gx(h.cx)), round(self.gy(h.cy)), h.x1 - h.x0, h.y1 - h.y0, h.filled,
                          getattr(h, "_flatbowl", False), "pos", round(self.pos(h.cy, h.cx), 2), "stem", st_ and (round(self.gx(st_.x)), round(self.gy(st_.y0)),
                                                                         round(self.gy(st_.y1))), round(d, 1), flush=True)
        # ---- discarded flat belly (first taken for an open head): flat of the head following it at its
        # height, if no accidental was seen for it
        for fb in self.heads:
            if not getattr(fb, "_flatbowl", False):
                continue
            best = None
            for _, ev, hs in events:
                for h in hs:
                    dx = h.x0 - fb.x1
                    if -0.3 * d <= dx <= 1.0 * d and abs(h.cy - fb.cy) <= 0.6 * d:
                        if best is None or dx < best[0]:
                            best = (dx, h)
            if best is not None:
                h = best[1]
                near = any(c.label in ACCIDENTALS and 0 <= h.x0 - c.x1 <= 1.5 * d and c.y <= h.cy <= c.y1 + 0.3 * d
                           for c in syms)
                if h.accidental is None and not near:
                    h.accidental = "flat"
        # ---- key signature changes after a barline (cancelling naturals included)
        res.key_changes = self._key_changes(typed, syms, used, events, res.clef)
        if res.key_changes:
            # welded key-signature accidentals, taken for a rest: removed
            kept = getattr(self, "_key_comps", set())
            events[:] = [e for e in events if id(getattr(e[1], "_comp", None)) not in kept]
        # ---- accidentals
        for c in syms:
            if id(c) in used or c.label not in ACCIDENTALS or c.x < header_end - 0.1 * d:
                continue
            if c.label in ("flat", "double_flat"):
                apos = self.pos(c.y1 - 0.55 * d, c.cx)
            else:
                apos = self.pos(c.cy, c.cx)
            best, best_score, _best_hs = None, None, None
            for x, ev, hs in events:
                for h in hs:
                    dx = h.x0 - c.x1
                    if -0.4 * d <= dx <= 3.0 * d and abs(h.pos - apos) <= 1.2 and h.accidental is None:
                        score = dx + 2 * d * abs(h.pos - apos)
                        if best is None or score < best_score:
                            best, best_score, _best_hs = h, score, hs
            if best is not None:
                best.accidental = ACC_MUSICXML[c.label]
                used.add(id(c))
        self._net_accidentals(events, header_end)
        # ---- dots (augmentation or staccato)
        dot_x: dict[int, list[float]] = {}
        for c in syms:
            if id(c) in used or c.label != "dot":
                continue
            # staccato first: dot centred above or below a head (an augmentation dot is always to the right,
            # never on a head)
            stac = None
            for x, ev, hs in events:
                for h in hs:
                    if h.x0 - 0.15 * d <= c.cx <= h.x1 + 0.15 * d and 0.55 * d <= abs(h.cy - c.cy) <= 3.0 * d:
                        if stac is None or abs(h.cy - c.cy) < stac[1]:
                            stac = (ev, abs(h.cy - c.cy))
            if stac is not None:
                stac[0].staccato = True
                # the same dot may be the augmentation dot of the note on the left: hypothesis left to the
                # solver (it then removes the staccato)
                for x, ev, hs in events:
                    if ev is stac[0] or ev.is_rest or not hs or ev.dots:
                        continue
                    hx1 = max(h.x1 for h in hs)
                    if 0.1 * d <= c.cx - hx1 <= 1.4 * d and min(abs(h.cy - c.cy) for h in hs) <= 0.9 * d:
                        ev._dot_cand = True
                        ev._dot_stacc_owner = stac[0]
                        break
                used.add(id(c))
                continue
            dpos = self.pos(c.cy, c.cx)
            best, best_dx = None, None
            for x, ev, hs in events:
                if ev.is_rest:
                    right = (ev.bbox.x + ev.bbox.w - self.x_lo)
                    top, bot = ev.bbox.y - self.y_lo, ev.bbox.y + ev.bbox.h - self.y_lo
                    ok_v = top - 0.5 * d <= c.cy <= bot + 0.5 * d
                else:
                    right = max(h.x1 for h in hs)
                    ok_v = any(abs(h.pos - dpos) <= 1.3 for h in hs)
                dx = c.x - right
                if ok_v and -0.1 * d <= dx <= 1.8 * d:
                    if best is None or dx < best_dx:
                        best, best_dx = ev, dx
            if best is not None:
                xs_ = dot_x.setdefault(id(best), [])
                if all(abs(c.cx - x0) > 0.4 * d for x0 in xs_):
                    xs_.append(c.cx)
                    best.dots = min(2, len(xs_))
                used.add(id(c))
                continue
            # staccato: above or below a head
            for x, ev, hs in events:
                if hs and min(h.x0 for h in hs) - 0.2 * d <= c.cx <= max(h.x1 for h in hs) + 0.2 * d:
                    if min(abs(h.cy - c.cy) for h in hs) < 2.5 * d:
                        ev.staccato = True
                        used.add(id(c))
                        break
        # ---- dots left alone to the right of a note: possible augmentation dot, left to the rhythm solver
        # (it only adds it if the measure requires it)
        for c in self.comps:
            if id(c) in used:
                continue
            if self._double_dot(c):
                for x, ev, hs in events:
                    if ev.is_rest or not hs:
                        continue
                    hx1 = max(h.x1 for h in hs)
                    if 0.1 * d <= c.x - hx1 <= 1.2 * d and min(abs(h.cy - c.cy) for h in hs) <= 0.9 * d:
                        ev._dot_cand = True
                        ev._dot_cand2 = True
                        used.add(id(c))
                        break
                continue
            if not (0.15 * d <= c.w <= 0.65 * d and 0.15 * d <= c.h <= 0.65 * d):
                continue
            # a slightly thick dot on a scan is sometimes classified as a "rest block"
            if c.label not in ("dot", "other", "", "rest_block") and c.dist < P("symbol_accept"):
                continue
            for x, ev, hs in events:
                if ev.is_rest or not hs:
                    continue
                hx1 = max(h.x1 for h in hs)
                if 0.1 * d <= c.cx - hx1 <= 1.6 * d and min(abs(h.cy - c.cy) for h in hs) <= 0.9 * d:
                    ev._dot_cand = True
                    # second dot just to the right: possible double dot
                    if any(
                            o is not c and id(o) not in used and 0.15 * d <= o.w <= 0.65 * d and
                            0.15 * d <= o.h <= 0.65 * d and 0.3 * d <= o.cx - c.cx <= 0.9 * d and
                            abs(o.cy - c.cy) <= 0.2 * d for o in self.comps):
                        ev._dot_cand2 = True
                    break
        # ---- time signature changes in the middle of the staff
        mids = [c for c in syms if c.label.startswith("ts_") and id(c) not in used and c.x > header_end + d
                and 0.0 <= self.pos(c.cy, c.cx) <= 8.0]
        # "C" and "¢" in the middle of the staff, often broken into pieces on a scan (two arcs, the vertical
        # stroke separate)
        cs = sorted([c for c in self.comps if c.label in ("ts_common", "ts_cut", "ts_0")
                     and c.x > header_end + d and 3.0 <= self.pos(c.cy, c.cx) <= 5.0
                     and (id(c) not in used or c.label != "ts_0")], key=lambda c: c.x)
        while cs:
            grp = [cs.pop(0)]
            while cs and cs[0].x - grp[-1].x1 < 1.0 * d:
                grp.append(cs.pop(0))
            if len(grp) == 1 and grp[0].label == "ts_0":
                continue  # a lone "0": not a "C"
            gx0, gx1 = min(c.x for c in grp), max(c.x1 for c in grp)
            gy0, gy1 = min(c.y for c in grp), max(c.y1 for c in grp)
            if not 1.6 * d <= gy1 - gy0 <= 2.6 * d:
                continue
            bar = [v for v in self.comps if v not in grp and v.w <= 0.5 * d and v.h >= 2.4 * d
                   and gx0 - 0.1 * d <= v.cx <= gx1 + 0.3 * d and v.y < gy0 and v.y1 > gy1]
            cut = bool(bar) or any(c.label == "ts_cut" for c in grp)
            if self._not_a_time_change(grp, res, events):
                continue
            res.time_changes.append((self.gx(gx0), (2, 2) if cut else (4, 4)))
            used.update(id(c) for c in grp + bar)
            for v in bar:
                v.label = "other"
        mids = [c for c in mids if id(c) not in used]
        groups_ts: list[list[Comp]] = []
        for c in sorted(mids, key=lambda c: c.x):
            if groups_ts and c.x - max(g.x1 for g in groups_ts[-1]) < 1.0 * d:
                groups_ts[-1].append(c)
            else:
                groups_ts.append([c])
        for gts in groups_ts:
            t = self._time_from(gts)
            if t is not None and not self._not_a_time_change(gts, res, events):
                res.time_changes.append((self.gx(min(g.x for g in gts)), t))
                used.update(id(g) for g in gts)
        # ---- clef changes in the middle of the staff
        if _os_env("PS_DBGSYMS"):
            bx0, bx1, by0, by1 = (float(v) for v in _os_env("PS_DBGSYMS").split(","))
            for c in self.comps:
                gx_, gy_ = self.gx(c.cx), c.cy + self.y_lo
                if bx0 <= gx_ <= bx1 and by0 <= gy_ <= by1 or (_os_env("PS_DBGSYMSOV") and self.gx(c.x) <= bx1 and self.gx(c.x1) >= bx0
                                                              and c.y + self.y_lo <= by1 and c.y1 + self.y_lo >= by0):
                    print("SYM", c.label, int(self.gx(c.x)), int(c.y + self.y_lo), c.w, c.h, id(c) in used,
                          any(c.x <= h.cx <= c.x1 and c.y <= h.cy <= c.y1 for h in self.heads),
                          c in syms, flush=True)
        for c in syms:
            if id(c) in used or not c.label.startswith("clef") or c is clef_comp:
                continue
            if c.x > header_end and self._clef_placement_ok(c):
                if c.label not in ("clef_G", "clef_F", "clef_C"):
                    continue  # octave clef in the middle of the staff: very rare, often a chord
                if any(c.x <= h.cx <= c.x1 and c.y <= h.cy <= c.y1 for h in self.heads):
                    continue  # contains noteheads: a chord with its stem
                # just after the initial clef, before any note and without a time signature read: it is the
                # time signature (two digits welded on a scan), not a second clef
                if clef_comp is not None and res.time is None and c.x1 < first_event_x and \
                        not any(bx < c.x for bx, _ in self.barlines if bx > header_end + d) and \
                        not (c.label in ("clef_C", "clef_F") and c.h < 0.85 * clef_comp.h):
                    continue  # (a reduced change clef is not a time signature)
                res.clef_changes.append((self.gx(c.x), self._clef_from(c)))
                used.add(id(c))
        # clef (bass, C) in the middle of the staff, a piece of which was taken for a stemless head (whole
        # note): the clef wins, the whole note disappears
        for c in self.comps:
            if _os_env("PS_DBGSYMS") and c.label in ("clef_C", "clef_F"):
                print("CC", int(self.gx(c.x)), id(c) in used, any(c is s_ for s_ in syms), c is clef_comp, c.x <= header_end, c.h,
                      self._clef_placement_ok(c), round(c.dist, 2), flush=True)
            # (identity: comparing two components compares their images, ambiguous)
            if id(c) in used or c.label not in ("clef_F", "clef_C") or c is clef_comp \
                        or any(c is s_ for s_ in syms):
                continue
            if c.x <= header_end or c.h < 2.2 * d or not self._clef_placement_ok(c):
                continue
            inside = [h for h in self.heads if c.x <= h.cx <= c.x1 and c.y <= h.cy <= c.y1]

            def _stem_in_clef(h):
                # "stem" that is only one of the vertical strokes of the C clef
                st_ = self.stems[h.stem] if isinstance(h.stem, int) and 0 <= h.stem < len(self.stems) else None
                return st_ is not None and c.x - 0.2 * d <= st_.x <= c.x1 + 0.2 * d and \
                        st_.y0 >= c.y - 0.6 * d and st_.y1 <= c.y1 + 0.6 * d
            if _os_env("PS_DBGSYMS"):
                print("CLEFHEAD", int(self.gx(c.x)), c.label, len(inside), [(h.stem, _stem_in_clef(h)) for h in inside],
                      [(self.stems[h.stem].x, self.stems[h.stem].y0, self.stems[h.stem].y1, c.x, c.x1, c.y, c.y1)
                       for h in inside if isinstance(h.stem, int)], flush=True)
            if not inside or any(h.stem is not None and not _stem_in_clef(h) for h in inside):
                continue
            ids_ = {id(h) for h in inside}
            ghost = [t for t in events if t[2] and all(id(h) in ids_ for h in t[2])]
            if not ghost or any(t[1].duration_type not in ("whole", "half") for t in ghost):
                continue
            for t in ghost:
                events.remove(t)
            res.clef_changes.append((self.gx(c.x), self._clef_from(c)))
            used.add(id(c))
        # bass clef in the middle of the staff taken for a note (its round body read as a head, touching a
        # rest or a slur): shape and placement of an F clef — top on the top line, two dots on the right
        # between lines 4-5 and 3-4, no stem
        for c in self.comps:
            if id(c) in used or c.label not in ("note", "head_whole", "other") or c is clef_comp \
                        or c.x <= header_end:
                continue
            if _os_env("PS_DBGFR") and c.h > 2 * d:
                print("FR", int(self.gx(c.x)), c.label, round(c.w / d, 2), round(c.h / d, 2), self._has_long_vertical(c), flush=True)
            if not (2.4 * d <= c.h <= 4.0 * d and 1.7 * d <= c.w <= 2.8 * d) or self._has_long_vertical(c):
                continue
            xg_ = self.gx(c.cx)
            top_ = float(self.staff.top(xg_)) - self.y_lo
            if abs(c.y - top_) > 0.8 * d or self.clf is None:
                continue
            # shape of an F clef: round body at the top (on line 4), tail going down to the left (towards
            # line 1-2), nothing at the bottom right, the dots column on the right with ink around lines
            # 4-5 and 3-4
            m_ = c.mask > 0
            H_, W_ = m_.shape

            def _row(pos_):
                return int(round(float(self.staff.pos_to_y(pos_, xg_)) - self.y_lo - c.y))
            r2, r3, r4 = _row(2.5), _row(3.5), _row(6.5)
            if not (0 < r4 < r3 < r2 < H_):
                continue
            bl = m_[r2:, : W_ // 3].mean() if r2 < H_ else 0.0
            br = m_[r3:, W_ // 2:].mean()
            top_mid = m_[:r3, W_ // 3: 3 * W_ // 4].mean()
            dcol = m_[:, int(W_ * 0.8):]
            dy = np.nonzero(dcol.any(axis=1))[0]
            dpos = [self.pos(c.y + int(y_), xg_) for y_ in dy]
            # (the two dots reach from about position 7.4 down to 4.6: a dynamic "f" crossing the staff
            # stops short of that)
            ok_dots = bool(len(dpos)) and 4.0 <= min(dpos) <= 4.9 and 7.1 <= max(dpos) <= 8.0
            if _os_env("PS_DBGFR"):
                print("FR2", self.staff.index, int(self.gx(c.x)), int(c.y + self.y_lo), round(bl, 2), round(br, 2), round(top_mid, 2),
                      [round(p_, 1) for p_ in dpos[:1] + dpos[-1:]], ok_dots, flush=True)
            if not (bl >= 0.15 and br <= 0.05 and top_mid >= 0.4 and ok_dots):
                continue
            inside = [h for h in self.heads if c.x <= h.cx <= c.x1 and c.y <= h.cy <= c.y1]
            if any(h.stem is not None for h in inside):
                continue
            ids_ = {id(h) for h in inside}
            for t in [t for t in events if t[2] and all(id(h) in ids_ for h in t[2])]:
                events.remove(t)
            if _os_env("PS_DBGFR"):
                print("FRACC", self.page, self.staff.index, int(self.gx(c.x)), int(c.y + self.y_lo), flush=True)
            c.label = "clef_F"
            res.clef_changes.append((self.gx(c.x), self._clef_from(c)))
            used.add(id(c))
        # ---- triolets
        evx = sorted([(x, ev) for x, ev, _ in events], key=lambda t: t[0])
        for c in syms:
            if c.label != "tuplet_3" or id(c) in used:
                continue
            if any(abs(h.cx - c.cx) < 1.2 * d and abs(h.cy - c.cy) < 1.6 * d for h in self.heads):
                continue  # digit stuck to a head: fingering
            win = tuplet_window(evx, c.cx, 3, d)
            hs_of = {id(ev): hs_ for _, ev, hs_ in events}
            if win and not self._tuplet_digit_near(c, [hs_of.get(id(ev)) for ev in win]):
                win = None  # far from the notes ("f" of a dynamic read as "3"): not a triplet
                used.add(id(c))
                continue
            if win:
                for ev in win:
                    ev.tuplet = (3, 2)
                used.add(id(c))
                continue
            cand = sorted(events, key=lambda e: abs(e[0] - c.cx))[:3]
            if len(cand) == 3 and not self._tuplet_digit_near(c, [hs_ for _, _, hs_ in cand]):
                continue
            if len(cand) == 3 and max(abs(e[0] - c.cx) for e in cand) < 3.5 * d:
                for _, ev, _ in cand:
                    ev.tuplet = (3, 2)
        # ---- other tuplets (2, 4, 5, 6, 7, 9): small digit above or below a group, outside the staff. Only
        # proposed: the assembly applies them if the measure then adds up (a fingering or a number looks like
        # a digit)
        for c in self.comps:
            if id(c) in used or not c.label.startswith("ts_") or not c.label[3:].isdigit():
                continue
            nn = int(c.label[3:])
            if nn not in (2, 4, 5, 6, 7, 9) or c.dist > P("symbol_accept") + 3.0 or c.x <= header_end:
                continue
            if not (0.6 * d <= c.h <= 1.7 * d and c.w <= 1.4 * d):
                continue
            pp = self.pos(c.cy, c.cx)
            if -1.0 < pp < 9.0:
                continue
            if any(abs(h.cx - c.cx) < 1.0 * d and abs(h.cy - c.cy) < 1.4 * d for h in self.heads):
                continue
            win = tuplet_window(evx, c.cx, nn, d)
            if win:
                normal = TUPLET_NORMAL.get(nn, 2)
                for ev in win:
                    if not ev.tuplet:
                        ev._tuplet_cand = (nn, normal, id(c))
        # ---- building the notes (final pitch computed later with the clef)
        for x, ev, hs in events:
            for h in sorted(hs, key=lambda h: -h.cy):
                n = Note(pitch=Pitch("C", 4), accidental=h.accidental,
                         bbox=self.bbox(h.x0, h.y0, h.x1, h.y1))
                n.pitch = Pitch.from_diatonic(h.pos)  # raw position, converted by the assembler
                ev.notes.append(n)
                h.note = n
            if hs:
                x0 = min(h.x0 for h in hs)
                x1 = max(h.x1 for h in hs)
                y0 = min(h.y0 for h in hs)
                y1 = max(h.y1 for h in hs)
                ev.bbox = self.bbox(x0, y0, x1, y1)
            res.events.append((self.gx(x), ev))
        res.events.sort(key=lambda e: e[0])
        self._curves(events, header_end)
        self._glissandos(events)
        # numbers written above the staff (number of measures of a multi-measure rest); digits the size of a
        # time signature, just above the staff (a tempo, a fingering or a text are smaller or higher)
        digits = [c for c in self.comps if c.label.startswith("ts_") and c.label[3:].isdigit()
                  and id(c) not in used and c.dist < P("symbol_accept") + 2.0 and c.x > header_end
                  and 7.5 <= self.pos(c.cy, c.cx) <= (12.2)
                  and 1.4 * d <= c.h <= 2.8 * d]   # (higher: tempo "♩ = 148")
        for g in self._digit_groups(digits):
            try:
                n = int("".join(c.label[3:] for c in g))
            except ValueError:
                continue
            if 1 <= n <= 999:
                res.numbers_above.append((self.gx((g[0].x + g[-1].x1) / 2), n,
                                          float(self.pos(g[0].cy, g[0].cx))))
        span = getattr(self, "_ts_span", None)
        if span is not None:
            # false notes read on the digits of the time signature
            res.events = [(x, e) for x, e in res.events if not (span[0] - 0.4 * d <= x <= span[1] + 0.4 * d)]
        try:
            res.tentative = self._tentative_events(used, header_end, res.events)
        except Exception:  # noqa: BLE001 — optional hypotheses
            res.tentative = []
        return res

    REST_TYPES = {"rest_quarter": "quarter", "rest_8th": "eighth", "rest_16th": "16th"}

    def _tentative_events(self, used, header_end, placed) -> list:
        """Discarded but plausible readings, kept for the rhythm solver which only inserts them if
        they make a measure correct (a single possibility):
        - rests recognised with slightly too low a confidence or a borderline size;
        - stems left without a head with an ink spot at the end (badly seen head)."""
        d = self.d
        xs = [x for x, _ in placed]
        out = []
        acc = P("symbol_accept")
        for c in self.comps:
            t = self.REST_TYPES.get(c.label)
            if t is None or id(c) in used or c in self.symbols or c.x < header_end:
                continue
            if c.dist > acc + 2.5 or not (2.0 <= self.pos(c.cy, c.cx) <= 6.5):
                continue
            if not (0.4 * d <= c.w <= 1.6 * d and 0.9 * d <= c.h <= 3.8 * d):
                continue
            gx = self.gx(c.cx)
            if any(abs(gx - x) < 0.8 * d for x in xs):
                continue
            ev = Event(kind="rest", duration_type=t)
            ev.bbox = self.bbox(c.x, c.y, c.x1, c.y1)
            ev._tentative = "rest"
            out.append((gx, ev))
        H, W = self.struct.shape
        for s in self.stems:
            if s.heads or (s.y1 - s.y0) < 2.4 * d or (s.y1 - s.y0) > 4.6 * d or s.x < header_end:
                continue
            if any(abs(bx - s.x) < 0.5 * d for bx, _ in self.barlines):
                continue
            gx = self.gx(s.x)
            if any(abs(gx - x) < 0.6 * d for x in xs):
                continue
            best = None
            for end, side in ((s.y1, -1), (s.y0, 1)):  # bottom (up-stem, head on the left) / top
                y0, y1 = int(max(0, end - 0.7 * d)), int(min(H, end + 0.7 * d))
                x0, x1 = (int(max(0, s.x - 1.5 * d)), int(s.x - s.w / 2 - 1)) if side < 0 else \
                    (int(s.x + s.w / 2 + 1), int(min(W, s.x + 1.5 * d)))
                if x1 - x0 < 3 or y1 - y0 < 3:
                    continue
                sub = self.struct[y0:y1, x0:x1] > 0
                area = sub.sum()
                if area < 0.35 * d * d:
                    continue
                ys_, xs_ = np.nonzero(sub)
                if (xs_.max() - xs_.min()) > 1.6 * d or (ys_.max() - ys_.min()) > 1.3 * d:
                    continue  # beam, slur: not a head
                cy = y0 + ys_.mean()
                cx = x0 + xs_.mean()
                if best is None or area > best[0]:
                    best = (area, cx, cy, "up" if side < 0 else "down")
            if best is None:
                continue
            _, cx, cy, direction = best
            pos = int(round(self.pos(cy, cx)))
            if not (-6 <= pos <= 14):
                continue
            ev = Event(kind="note", duration_type=BEAM_TYPES.get(s.beams, "quarter") if s.beams else "quarter",
                       stem=direction)
            n = Note(pitch=Pitch.from_diatonic(pos), bbox=self.bbox(cx - 0.6 * d, cy - 0.5 * d, cx + 0.6 * d, cy + 0.5 * d))
            ev.notes.append(n)
            ev.bbox = n.bbox
            ev._tentative = "stem"
            out.append((gx, ev))
        return out

    def _slash_like(self, c: Comp) -> bool:
        """Thick oblique stroke rising to the right (body of the ⁒ sign)."""
        d = self.d
        if not (0.9 * d <= c.w <= 2.9 * d and 1.3 * d <= c.h <= 3.2 * d):
            return False
        if not 2.0 <= self.pos(c.cy, c.cx) <= 6.0:
            return False
        m = c.mask > 0
        ys, xs = np.nonzero(m)
        if len(xs) < 10:
            return False
        fill = len(xs) / float(c.w * c.h)
        if not 0.18 <= fill <= 0.75:
            return False
        xs_ = xs - xs.mean()
        ys_ = ys - ys.mean()
        cov = np.cov(np.vstack([xs_, ys_]))
        ev, vec = np.linalg.eigh(cov)
        if ev[0] <= 0 or ev[1] / ev[0] < 4.0:
            return False  # not elongated enough
        vx, vy = vec[:, 1]
        ang = np.degrees(np.arctan2(-vy, vx))  # y downwards: the axis is turned back upwards
        if ang < 0:
            ang += 180
        if not 35 <= ang <= 78:
            return False
        # thickness: a thick stroke (not a slur or a hairpin)
        thick = 4.0 * np.sqrt(ev[0])
        return thick >= 0.3 * d

    def _has_simile_dot(self, c: Comp) -> bool:
        d = self.d
        for p in self.comps:
            if p is c or not (0.2 * d <= p.w <= 0.75 * d and 0.2 * d <= p.h <= 0.75 * d):
                continue
            if c.x - 0.9 * d <= p.cx < c.cx - 0.2 * d and c.y - 0.5 * d <= p.cy < c.cy - 0.2 * d:
                return True
            if c.cx + 0.2 * d < p.cx <= c.x1 + 0.9 * d and c.cy + 0.2 * d < p.cy <= c.y1 + 0.5 * d:
                return True
        return False

    def _simile_marks(self, syms, used, header_end) -> list:
        """Measure repeat signs: [(x, 1 or 2)]. A thick oblique stroke with a dot at the top left
        and/or bottom right; two tight parallel strokes (centred on a barline) repeat the two
        previous measures."""
        d = self.d
        slashes = []
        for c in self.comps:  # also unrecognised shapes ("other"): scans
            if id(c) in used or c.x < header_end or c.label.startswith(("clef", "barline", "head")) \
                    or c.label in ("multirest",):
                continue
            if _os_env("PS_DBGSIM"):
                bx0, bx1, by0, by1 = (float(v) for v in _os_env("PS_DBGSIM").split(","))
                if bx0 <= self.gx(c.cx) <= bx1 and by0 <= c.cy + self.y_lo <= by1:
                    print("SIMC", c.label, int(self.gx(c.x)), int(c.y + self.y_lo), c.w, c.h, self._slash_like(c), flush=True)
            if self._slash_like(c):
                slashes.append(c)
        if not slashes:
            return []
        dots = [c for c in self.comps if c.w <= 0.75 * d and c.h <= 0.75 * d and c.w >= 0.2 * d
                and c.h >= 0.2 * d and abs(c.w - c.h) <= 0.3 * d]
        out = []
        slashes.sort(key=lambda c: c.x)
        i = 0
        while i < len(slashes):
            grp = [slashes[i]]
            while i + 1 < len(slashes) and slashes[i + 1].x - grp[-1].x1 < 0.9 * d and \
                    abs(slashes[i + 1].cy - grp[-1].cy) < 0.6 * d:
                i += 1
                grp.append(slashes[i])
            i += 1
            x0 = min(c.x for c in grp)
            x1 = max(c.x1 for c in grp)
            y0 = min(c.y for c in grp)
            y1 = max(c.y1 for c in grp)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            ul = [p for p in dots if p.cx < cx - 0.2 * d and p.cy < cy - 0.2 * d
                  and x0 - 0.9 * d <= p.cx and p.cy >= y0 - 0.5 * d and p.cx <= cx]
            lr = [p for p in dots if p.cx > cx + 0.2 * d and p.cy > cy + 0.2 * d
                  and p.cx <= x1 + 0.9 * d and p.cy <= y1 + 0.5 * d]
            if _os_env("PS_DBGSIM"):
                print("SIMG", int(self.gx(x0)), int(y0 + self.y_lo), len(grp), len(ul), len(lr),
                      any(x0 - 2.0 * d < h.cx < x1 + 2.0 * d for h in self.heads), flush=True)
            if not ul or not lr:
                # the sign has its two dots (top left, bottom right); one of them can be lost with a staff
                # line it sits on (scan): one dot is enough for a stroke centred on the middle line
                if not (ul or lr) or abs(self.pos(cy, cx) - 4.0) > 1.0:
                    continue
            # a note (even stemless) or a rest very close: not an isolated sign
            if any(x0 - 2.0 * d < h.cx < x1 + 2.0 * d for h in self.heads):
                continue
            dots_ = {id(p) for p in ul[:1] + lr[:1]}
            if any(o.label.startswith(("head", "rest")) and id(o) not in used and o not in grp
                   and id(o) not in dots_ and x0 - 1.5 * d < o.cx < x1 + 1.5 * d for o in syms):
                continue
            for c in grp + ul[:1] + lr[:1]:
                used.add(id(c))
            out.append((cx, 2 if len(grp) >= 2 else 1))
        return out

    def _double_tremolos(self, events, used) -> None:
        """Two-note tremolo: thick strokes between the stems of two neighbouring notes, without
        touching them (often taken for rests). The two notes keep their written value (two half
        notes) and together are worth a half note."""
        d = self.d
        notes = sorted([(x, ev, hs) for x, ev, hs in events if not ev.is_rest and hs and not ev.grace],
                       key=lambda t: t[0])
        if len(notes) < 2:
            return

        def stem_of(hs):
            st = hs[0].stem
            return self.stems[st] if st is not None and st < len(self.stems) else None

        def strokes(c):
            mk = c.mask > 0
            col = mk[:, mk.shape[1] // 2]
            runs, run, best = 0, 0, 0
            for v in list(col) + [False]:
                if v:
                    run += 1
                else:
                    if run >= max(2, 0.2 * d):
                        runs += 1
                        best = max(best, run)
                    run = 0
            if runs == 1:
                # strokes welded into a single block: thickness of one stroke ≈ 0.5 staff space
                runs = max(1, int(round((best + 0.25 * d) / (0.75 * d))))
            return runs
        rest_ev = {id(getattr(ev, "_comp", None)): (x, ev, hs) for x, ev, hs in events if ev.is_rest}
        drop = set()
        for (xa, ea, ha), (xb, eb, hb) in zip(notes, notes[1:]):
            if ea.tremolo_pair or eb.tremolo_pair:
                continue
            sa, sb = stem_of(ha), stem_of(hb)
            if sa is None or sb is None or sa.beams > 0 or sb.beams > 0 or sa.group >= 0 or sb.group >= 0:
                continue
            if not (0 < sb.x - sa.x <= 9 * d):
                continue
            ya, yb = min(sa.y0, sb.y0), max(sa.y1, sb.y1)
            cs = [c for c in self.comps
                  if sa.x + 0.05 * d < c.x and c.x1 < sb.x - 0.05 * d and c.w >= 0.8 * d
                  and 0.3 * d <= c.h <= 3.2 * d and ya <= c.cy <= yb
                  and (c.label.startswith("rest") or getattr(c, "_not_rest", False)
                       or c.label in ("beam", "multirest", "other"))
                  and (c.mask > 0).mean() >= 0.5]
            # the strokes occupy most of the gap between the stems
            if not cs or max(c.x1 for c in cs) - min(c.x for c in cs) < 0.45 * (sb.x - sa.x):
                continue
            # no head between the two stems
            if any(sa.x + 0.3 * d < h.cx < sb.x - 0.3 * d for _, ev, hs in notes for h in hs
                   if ev is not ea and ev is not eb):
                continue
            n = max(1, min(4, sum(strokes(c) for c in cs)))
            ea.tremolo_pair, eb.tremolo_pair = "start", "stop"
            ea.tremolo = eb.tremolo = n
            ea.tuplet = eb.tuplet = (2, 1)
            for c in cs:
                used.add(id(c))
                c._not_rest = False
                if id(c) in rest_ev:
                    drop.add(id(rest_ev[id(c)][1]))
            # rest read on the strokes (component merged otherwise): removed too
            for x_, ev_, _ in rest_ev.values():
                c2 = getattr(ev_, "_comp", None)
                if c2 is not None and sa.x < c2.cx < sb.x and ya - d <= c2.cy <= yb + d:
                    drop.add(id(ev_))
        if drop:
            events[:] = [t for t in events if id(t[1]) not in drop]

    def _tremolo_bars(self, events, used) -> None:
        """Detached tremolo strokes (LilyPond engraving, clean scans): stacked slanted
        parallelograms, above or below a whole note, or across the stem of a half / quarter note.
        Each stroke is a separate object; those aligned with the note are counted (same x, on the
        stem side or, for a whole note, on either side)."""
        d = self.d

        def bar_like(c):
            if (id(c) in used and not getattr(c, "_not_rest", False)) or c.label in ("barline",) \
                    or c.label.startswith("clef"):
                return False
            if not (0.8 * d <= c.w <= 2.3 * d and 0.4 * d <= c.h <= 1.3 * d):
                return False
            mk = c.mask > 0
            if not (0.4 <= mk.mean() <= 0.85):
                return False
            cols = np.nonzero(mk.any(axis=0))[0]
            if len(cols) < 4:
                return False
            q = max(1, len(cols) // 4)
            ytop = lambda cs: float(np.mean([np.argmax(mk[:, j]) for j in cs]))
            # rising to the right (the right edge higher than the left)
            return ytop(cols[:q]) - ytop(cols[-q:]) > 0.18 * d

        bars = [c for c in self.comps if bar_like(c)]
        if not bars:
            return
        taken = set()
        for x, ev, hs in events:
            if ev.is_rest or not hs:
                continue
            hx = float(np.mean([h.cx for h in hs]))
            hy0, hy1 = min(h.y0 for h in hs), max(h.y1 for h in hs)
            st = hs[0].stem
            s = self.stems[st] if st is not None and st < len(self.stems) else None
            if s is not None and (s.beams > 0 or s.group >= 0):
                continue  # eighths, sixteenths…: no tremolo with separate strokes here
            if s is not None:
                xc = s.x
                if s.direction == "up":
                    ya, yb = s.y0 - 0.3 * d, hy0 + 0.2 * d
                else:
                    ya, yb = hy1 - 0.2 * d, s.y1 + 0.3 * d
            else:
                xc = hx
                ya, yb = hy0 - 3.8 * d, hy1 + 3.8 * d
            mine = [c for c in bars if id(c) not in taken and c.x - 0.2 * d <= xc <= c.x1 + 0.2 * d
                    and ya <= c.cy <= yb]
            if s is None and mine:
                # whole note: one side only (above or below), tight strokes
                above = [c for c in mine if c.cy < hy0]
                below = [c for c in mine if c.cy > hy1]
                mine = above if len(above) >= len(below) else below
            if not mine:
                continue
            mine.sort(key=lambda c: c.cy)
            # regularly stacked strokes (gap < 1.2 staff spaces)
            ok = [mine[0]]
            for c in mine[1:]:
                if c.cy - ok[-1].cy <= 1.2 * d:
                    ok.append(c)
            n = min(4, len(ok))
            if n >= 1 and n > (ev.tremolo or 0):
                ev.tremolo = n
            for c in ok:
                taken.add(id(c))
                used.add(id(c))

    def _tremolo_strokes(self, m: np.ndarray) -> int:
        """Number of tremolo strokes (thick oblique strokes) in a mask."""
        d = self.d
        k = max(2, int(round(0.25 * d)))
        thick = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k + 2, k)))
        n, _, st, _ = cv2.connectedComponentsWithStats(thick, connectivity=8)
        return int(sum(1 for i in range(1, n) if st[i, 2] >= 0.8 * d))

    def _tremolo_glyph(self, c: Comp, events) -> bool:
        """Tremolo strokes taken for a short rest:
        - attached to a whole note (above or below): tremolo of the whole note;
        - welded to a stem and an open head (timpani roll on a half note): the note is created,
          with its tremolo."""
        d = self.d
        m = c.mask > 0
        # a stem: an almost full column over the whole height
        has_stem = m.mean(axis=0).max() >= 0.7
        # whole note (or stemless note) just above or below
        for x, ev, hs in events:
            if not hs or ev.is_rest or ev.duration_type not in ("whole", "breve"):
                continue
            hx0, hx1 = min(h.x0 for h in hs), max(h.x1 for h in hs)
            if c.x > hx1 + 0.3 * d or c.x1 < hx0 - 0.3 * d:
                continue
            hy0, hy1 = min(h.y0 for h in hs), max(h.y1 for h in hs)
            if c.y1 >= hy0 - 1.0 * d and c.y <= hy1 + 1.0 * d:  # touches the head or almost
                n = self._tremolo_strokes(m)
                if n >= 1:
                    ev.tremolo = max(ev.tremolo or 0, min(4, n))
                    if has_stem and ev.duration_type == "whole" and c.h >= 2.5 * d:
                        # the stem was welded to the strokes: it is a half note
                        ev.duration_type = "half"
                        ev.stem = "up" if c.cy < np.mean([h.cy for h in hs]) else "down"
                    return True
        # head welded to the end of the stem: the end is wide (a head), whereas the bottom of a short rest is
        # narrow
        if c.h < 3.2 * d or not has_stem:
            return False
        end = None
        for at_bottom in (True, False):
            k = int(round(0.9 * d))
            sl = m[-k:] if at_bottom else m[:k]
            cols = np.nonzero(sl.any(axis=0))[0]
            if len(cols) and cols[-1] - cols[0] + 1 >= 1.0 * d:
                end = (at_bottom, sl, cols)
                break
        if end is None:
            return False
        at_bottom, sl, cols = end
        filled = sl[:, cols[0]:cols[-1] + 1].mean() > 0.6
        k = sl.shape[0]
        cx = c.x + (cols[0] + cols[-1]) / 2.0
        cy = (c.y1 - k / 2.0) if at_bottom else (c.y + k / 2.0)
        head = Head(cx, cy, int(cx - 0.65 * d), int(cy - 0.5 * d), int(cx + 0.65 * d), int(cy + 0.5 * d), filled)
        head.pos = int(round(self.pos(head.cy, head.cx)))
        ev = Event(kind="note", duration_type="quarter" if filled else "half", stem="up" if at_bottom else "down")
        ev.tremolo = max(1, min(4, self._tremolo_strokes(m)))
        ev.bbox = self.bbox(c.x, c.y, c.x1, c.y1)
        events.append((cx, ev, [head]))
        events.sort(key=lambda e: e[0])
        return True

    def _stacked_flats(self, c: Comp, events) -> bool:
        """Two (or more) tight flats in front of a chord, welded into a single object and taken for a
        short rest: placed just to the left of the heads, at their height. The covered heads
        receive the flat."""
        d = self.d
        if c.h > 3.6 * d or c.w > 2.6 * d:
            return False
        for _, ev, hs in events:
            if not hs or ev.is_rest:
                continue
            x0 = min(h.x0 for h in hs)
            if not (-0.3 * d <= x0 - c.x1 <= 1.0 * d):
                continue
            covered = [h for h in hs if c.y - 0.3 * d <= h.cy <= c.y1 + 0.2 * d]
            if not covered:
                continue
            if self._count_verticals(c) < 2:
                return False
            for h in covered:
                if h.accidental is None:
                    h.accidental = "flat"
            return True
        return False

    def _shape_of(self, h, s=None) -> str:
        """Shape of a detected head: '' (oval) or 'diamond'."""
        from .noteheads import classify_head
        try:
            sh = classify_head(self.B, h.x0, h.y0, h.x1, h.y1, self.d, h.filled,
                               s.x if s is not None else None, s.w if s is not None else 0)
        except cv2.error:
            return ""
        h.shape = sh
        return sh

    def _touching_accidentals(self, events) -> list:
        """Sharp, flat or natural touching the head it alters: it is then part of the note's
        component and is not classified. To the left of each head, the ink belonging neither to
        the head nor to a stem is isolated and classified."""
        d = self.d
        if self.clf is None:
            return []
        S = self.struct
        H, W = S.shape
        out = []
        stem_cols = cv2.dilate(self.vopen, np.ones((1, 3), np.uint8)) if self.vopen is not None else None
        for _, ev, hs in events:
            if ev.is_rest or not hs:
                continue
            for h in hs:
                x1 = int(h.x0) - 1
                x0 = int(h.x0 - 1.5 * d)
                y0, y1 = int(h.cy - 2.3 * d), int(h.cy + 1.4 * d)
                if x0 < 0 or y0 < 0 or y1 > H or x1 - x0 < 3:
                    continue
                # the ink must touch the head (otherwise it is an isolated symbol, already classified)
                if not S[int(h.y0):int(h.y1), max(0, x1 - 1):x1 + 1].any():
                    continue
                sub = S[y0:y1, x0:x1].copy()
                for o in self.heads:  # other heads (chord, previous note)
                    sub[max(0, int(o.y0) - y0):max(0, int(o.y1) - y0), max(0, int(o.x0) - x0):max(0, int(o.x1) - x0)] = 0
                if stem_cols is not None:
                    st_ = stem_cols[y0:y1, x0:x1].astype(bool)
                    # a neighbouring (long) stem is not an accidental; the stroke of a flat is short (< 2.6
                    # staff spaces)
                    cols = st_.sum(axis=0)
                    long_ = cols > 2.6 * d
                    sub[:, long_] = 0
                n, lab, stt, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(sub), connectivity=8)
                best = None
                for i in range(1, n):
                    x, y, w, hh, a = stt[i]
                    if hh < 1.3 * d or w < 0.3 * d or w > 1.4 * d or hh > 3.9 * d:
                        continue
                    if best is None or a > best[4]:
                        best = (x, y, w, hh, a, i)
                if best is None:
                    continue
                x, y, w, hh, a, i = best
                mask = (lab[y:y + hh, x:x + w] == i).astype(np.uint8)
                c = Comp(x0 + x, y0 + y, w, hh, mask)
                self._classify([c])
                if c.label in ACCIDENTALS and c.dist <= P("symbol_accept") and self.plausible(c):
                    out.append(c)
        return out

    # ------------------------------------------------------- key signatures in the middle of the staff
    SHARP_POS = [8, 5, 9, 6, 3, 7, 4]   # treble clef: F, C, G, D, A, E, B
    FLAT_POS = [4, 7, 3, 6, 2, 5, 1]    # treble clef: B, E, A, D, G, C, F

    def _key_changes(self, bars, syms, used, events, clef):
        """Group of accidentals just after a barline, before the first note, placed like a key
        signature: new key signature (cancelling naturals, then sharps or flats). The retained
        symbols are marked "used"."""
        d = self.d
        out = []
        shift = 0
        if clef is not None and clef.sign in "GFC":
            shift = (clef.bottom_line_diatonic() - Clef("G", 2).bottom_line_diatonic()) % 7
            shift = shift - 7 if shift > 3 else shift
        heads_x = sorted(min(h.x0 for h in hs) for _, ev, hs in events if hs and not ev.is_rest)
        def real_rest(ev):
            c = getattr(ev, "_comp", None)
            return ev.is_rest and ev.bbox is not None and (c is None or c.label not in ("rest_32nd", "rest_16th"))
        rests_x = sorted(ev.bbox.x - self.x_lo for _, ev, hs in events if real_rest(ev))
        self._key_comps = set()
        for bx, _t in bars:
            nxt = [x for x in heads_x + rests_x if x > bx + 0.3 * d]
            limit = (min(nxt) - 0.25 * d) if nxt else bx + 9 * d
            cand = sorted([c for c in syms if id(c) not in used and c.label in ("sharp", "flat", "natural")
                           and bx < c.cx and c.x1 <= limit and c.x < bx + 9 * d], key=lambda c: c.x)
            if os.environ.get("PS_DBGKEYCH"):
                print("KEYCH bar", round(self.gx(bx)), _t, "limit", round(limit - bx, 1), "cand",
                      [(c.label, round(c.x - bx, 1), id(c) in used) for c in cand],
                      "near", [(c.label, round(c.x - bx, 1), id(c) in used) for c in syms
                               if bx < c.cx < bx + 9 * d], flush=True)
            if not cand or cand[0].x - bx > 2.8 * d:
                continue
            group = [cand[0]]
            for c in cand[1:]:
                if c.x - group[-1].x1 > 1.3 * d:
                    break
                group.append(c)
            kinds = {c.label for c in group if c.label != "natural"}
            # welded accidentals (taken for a rest or an unknown symbol) extending the group: counted from
            # their vertical strokes
            if len(kinds) == 1:
                kind = next(iter(kinds))
                for c in sorted(syms, key=lambda c: c.x):
                    if c in group or (id(c) in used and not c.label.startswith("rest")) or \
                            c.x < group[-1].x1 - 0.2 * d:
                        continue
                    if c.x - group[-1].x1 > 1.3 * d or c.x1 > limit + 0.3 * d:
                        break
                    if (c.label.startswith("rest") or c.label in ("other", "double_flat", "double_sharp")) \
                            and c.w <= 3.2 * d and 1.3 * d <= c.h <= 5.2 * d:
                        c._merged_acc = kind
                        group.append(c)
            if len(kinds) > 1:
                continue
            # a single sign very close to a note at its height: accidental
            if len(group) == 1 and nxt:
                c = group[0]
                first = min(nxt)
                cpos = self.pos(c.y1 - 0.55 * d, c.cx) if c.label == "flat" else self.pos(c.cy, c.cx)
                near = [h for _, ev, hs in events for h in hs
                        if abs(h.x0 - first) < 0.5 * d and abs(self.pos(h.cy, h.cx) - cpos) <= 1.2]
                if near and first - c.x1 < 2.2 * d:
                    continue
            accs = [c for c in group if c.label != "natural"]
            n = 0
            for c in accs:
                v = self._count_verticals(c)
                kind_c = getattr(c, "_merged_acc", None) or c.label
                n += max(1, v // 2) if kind_c == "sharp" else max(1, v)
            n = min(7, n)
            if accs:
                ref = self.SHARP_POS if "sharp" in kinds else self.FLAT_POS
                ok = tested = 0
                k = 0
                for c in accs:
                    if getattr(c, "_merged_acc", None):
                        v = self._count_verticals(c)
                        k += max(1, v // 2) if c._merged_acc == "sharp" else max(1, v)
                        continue  # welded signs: no individual position
                    cpos = self.pos(c.y1 - 0.55 * d, c.cx) if c.label == "flat" else self.pos(c.cy, c.cx)
                    tested += 1
                    if k < 7 and abs(cpos - (ref[k] - shift)) <= 1.3:
                        ok += 1
                    k += 1
                if os.environ.get("PS_DBGKEYCH"):
                    print("KEYCH pos", round(self.gx(bx)), "ok", ok, "tested", tested, "n", n, "shift", shift, flush=True)
                if tested == 0 or ok < 0.7 * tested:
                    for c in group:
                        if hasattr(c, "_merged_acc"):
                            del c._merged_acc
                    continue
                fifths = n if "sharp" in kinds else -n
            else:
                if len(group) < 1:
                    continue
                # cancelling naturals: inside the staff, in place of a key-signature sharp or flat (a natural
                # on a high note is not one)
                places = [p_ - shift for p_ in list(self.SHARP_POS) + list(self.FLAT_POS)]
                if not all(-1.5 <= self.pos(c.cy, c.cx) <= 9.5 and
                           min(abs(self.pos(c.cy, c.cx) - q) for q in places) <= 1.0 for c in group):
                    continue
                fifths = 0
            if os.environ.get("PS_DBGKEYCH"):
                print("KEYCH out", round(self.gx(bx)), fifths, flush=True)
            out.append((self.gx(group[0].x), fifths))
            used.update(id(c) for c in group)
            self._key_comps.update(id(c) for c in group)
        return out

    # ------------------------------------------------------- grace notes
    def _head_reference(self):
        """Ordinary size of a black head on this staff (width, height): median of the heads carried
        by a stem. None if too few notes."""
        ws, hs_ = [], []
        for s in self.stems:
            for i in s.heads:
                h = self.heads[i]
                if h.filled and not getattr(h, "stroke", False):
                    ws.append(h.x1 - h.x0)
                    hs_.append(h.y1 - h.y0)
        if len(ws) < 6:
            return None
        return float(np.median(ws)), float(np.median(hs_))

    def _double_dot(self, c) -> bool:
        """Two dots side by side joined into one component (double dot)."""
        d = self.d
        if not (0.7 * d <= c.w <= 1.5 * d and 0.2 * d <= c.h <= 0.65 * d):
            return False
        m = c.mask > 0
        cols = m.any(axis=0)
        runs = []
        k = 0
        while k < len(cols):
            if cols[k]:
                j = k
                while j < len(cols) and cols[j]:
                    j += 1
                runs.append((k, j))
                k = j
            else:
                k += 1
        if len(runs) != 2:
            return False
        ws = [b - a for a, b in runs]
        return all(0.15 * d <= w <= 0.65 * d for w in ws) and runs[1][0] - runs[0][1] >= 0.1 * d

    def _grace_from_rest(self, c):
        """Component taken for a quarter rest: flagged grace note, stem up, whose small filled head
        forms the bottom (a quarter rest ends with a thin hook). Returns the head (Head) or None."""
        d = self.d
        m = c.mask > 0
        h_, w_ = m.shape
        if h_ < 1.6 * d or w_ > 1.6 * d:
            return None
        # stem: a continuous and thin vertical stroke (the quarter rest only has oblique strokes)
        mi_ = m.astype(np.int8)
        run = np.zeros(w_, int)
        cur = np.zeros(w_, int)
        for r_ in mi_:
            cur = (cur + 1) * r_
            run = np.maximum(run, cur)
        sx = int(np.argmax(run))
        if run[sx] < 1.4 * d or int((run >= 1.0 * d).sum()) > max(2, 0.25 * d):
            return None
        # the stem stays thin over its height (the quarter rest is made of thick strokes)
        thin_rows, tot = 0, 0
        for r_ in range(int(0.15 * h_), h_ - int(round(0.75 * d))):
            row = m[r_]
            if not row[sx]:
                continue
            a_ = sx
            while a_ > 0 and row[a_ - 1]:
                a_ -= 1
            b_ = sx
            while b_ < w_ - 1 and row[b_ + 1]:
                b_ += 1
            tot += 1
            thin_rows += (b_ - a_ + 1) <= max(2, 0.3 * d)
        if tot == 0 or thin_rows < 0.7 * tot:
            return None
        # flag: ink to the right of the stem, at the top
        if not m[:int(0.6 * h_), min(w_ - 1, sx + 3):].any():
            return None
        # head: at the bottom, to the left of the stem (filled, wide enough)
        k = max(3, int(round(0.75 * d)))
        bot = m[h_ - k:, :sx + 2]
        cols = np.nonzero(bot.any(axis=0))[0]
        rows = np.nonzero(bot.any(axis=1))[0]
        if not len(cols) or not len(rows):
            return None
        bw = sx + 2 - int(cols.min())
        bh = rows.max() - rows.min() + 1
        fill = bot[rows.min():rows.max() + 1, cols.min():].mean()
        if not (0.45 * d <= bw <= 1.0 * d and bh >= 0.4 * d and fill >= 0.6):
            return None
        x0, x1 = c.x + int(cols.min()), c.x + sx + 2
        y0, y1 = c.y + h_ - k + int(rows.min()), c.y + h_ - k + int(rows.max()) + 1
        hd = Head((x0 + x1) / 2, (y0 + y1) / 2, x0, y0, x1, y1, True)
        hd.small = True
        return hd

    def _small_heads(self, hs, s, ref) -> bool:
        """Heads clearly smaller than normal (grace notes: about two thirds of the ordinary size) and
        short stem."""
        d = self.d
        if ref is None or ref[0] < 0.95 * d:
            ref = (1.15 * d, 1.0 * d)  # few notes, or reference itself small: usual size
        rw, rh = ref
        # heads of the 2nd pass (fine opening): measured slightly larger
        small = all((h.x1 - h.x0) < (0.92 if getattr(h, "small", False) else 0.8) * rw and
                    (h.y1 - h.y0) < (0.92 if getattr(h, "small", False) else 0.85) * rh for h in hs)
        return small and (s.y1 - s.y0) < 3.4 * d

    def _mark_graces(self, events) -> None:
        """Grace notes: candidates (reduced heads) closely followed by a normal-size note (otherwise:
        cue notes, kept as ordinary notes). An oblique stroke on the stem (read as a tremolo):
        slashed grace note."""
        d = self.d
        ref = self._head_reference() or (1.15 * d, 1.0 * d)
        # beamed grace notes: if one is recognised as small, its beam neighbours slightly smaller than normal
        # are too
        by_beam: dict = {}
        for x, ev, hs in events:
            if ev.beam_group and not ev.is_rest:
                by_beam.setdefault(ev.beam_group, []).append((x, ev, hs))
        for grp in by_beam.values():
            if any(getattr(ev, "_grace_cand", False) for _, ev, _ in grp) and len(grp) <= 6 and \
                    all(all((h.x1 - h.x0) < 0.92 * ref[0] and (h.y1 - h.y0) < 0.95 * ref[1] for h in hs)
                        for _, ev, hs in grp):
                for _, ev, _ in grp:
                    ev._grace_cand = True
        first_of_beam = {}
        for x, ev, _ in sorted(events, key=lambda t: t[0]):
            if ev.beam_group and ev.beam_group not in first_of_beam:
                first_of_beam[ev.beam_group] = ev
        mains = sorted(x for x, ev, _ in events if not getattr(ev, "_grace_cand", False) and not ev.is_rest)
        cands = sorted([(x, ev) for x, ev, _ in events if getattr(ev, "_grace_cand", False)], key=lambda t: t[0])
        # group of grace notes (beamed or neighbouring): judged on the last one
        groups: list[list] = []
        for x, ev in cands:
            if groups and (x - groups[-1][-1][0] < 2.2 * d or
                           (ev.beam_group and ev.beam_group == groups[-1][-1][1].beam_group)):
                groups[-1].append((x, ev))
            else:
                groups.append([(x, ev)])
        heads_of = {id(ev): hs for _, ev, hs in events}
        for g in groups:
            last = g[-1][0]
            nxt = next((m for m in mains if m > last), None)
            # far from the staff without ledger lines: note of a metronome mark, of a text
            floating = any(not self._ledger_ok(h.x0, h.x1, h.cy, margin=0.0, loose=True)
                           for _, ev in g for h in heads_of.get(id(ev), []))
            # followed by a note that is itself small ("Tutti" passage engraved small in a part): cue notes,
            # not an ornamental grace note
            nxt_small = nxt is not None and any(
                x == nxt and not ev2.is_rest and hs2 and all(getattr(h, "small", False) for h in hs2)
                for x, ev2, hs2 in events)
            if nxt is None or nxt - last > 4.5 * d or len(g) > 6 or floating or nxt_small:
                # not a grace note: cue notes if the heads are of ordinary size for the 1st pass, otherwise
                # (metronome note…) ignored
                for _, ev in g:
                    if nxt_small and not floating:
                        ev._cue = True
                    elif all(getattr(h, "small", False) for h in heads_of.get(id(ev), [])):
                        ev._drop = True
                    else:
                        ev._cue = True  # probable cue note (judged at the measure, full score)
                continue
            for k, (_, ev) in enumerate(g):
                ev.grace = True
                st_ = getattr(ev, "_stem", None)
                lead = not ev.beam_group or first_of_beam.get(ev.beam_group) is ev
                slash = bool(ev.tremolo) or (k == 0 and lead and st_ is not None and self._grace_slash(st_))
                ev.tremolo = 0
                if slash:
                    ev.grace_slash = True
                    if len(g) == 1 and ev.duration_type in ("16th", "32nd"):
                        ev.duration_type = "eighth"  # the oblique stroke counted as a flag
                if ev.duration_type in ("half", "whole"):
                    ev.duration_type = "quarter"

    def _grace_slash(self, s) -> bool:
        """Oblique stroke of a grace note: a stroke crossing the stem near its end and extending to
        the left (the flag is always on the right)."""
        d = self.d
        H, W = self.struct.shape
        if not hasattr(self, "_struct_lab"):
            self._struct_lab = cv2.connectedComponents(self.struct.astype(np.uint8), connectivity=8)[1]
        lab = self._struct_lab
        sx = int(round(s.x))
        if not (0 <= sx < W):
            return False
        hs = [self.heads[i] for i in s.heads]
        if s.direction == "up":
            ya, yb = s.y0, min(min(h.y0 for h in hs) - 0.15 * d, s.y0 + 1.8 * d)
        else:
            ya, yb = max(max(h.y1 for h in hs) + 0.15 * d, s.y1 - 1.8 * d), s.y1
        ya, yb = max(0, int(ya)), min(H, int(yb))
        if yb - ya < 2:
            return False
        ids = set(np.unique(lab[ya:yb, max(0, sx - 1):sx + 2]).tolist()) - {0}
        if not ids:
            return False
        for off in (0.3, 0.45):
            xl = int(round(sx - s.w / 2 - off * d))
            if xl < 0:
                continue
            col = lab[ya:yb, xl]
            if np.isin(col, list(ids)).any():
                return True
        return False

    # ------------------------------------------------------------ liaisons
    def _arc_candidates(self):
        """Thin curves (phrasing slurs or ties): the thick parts (heads, beams), the stems and the
        recognised symbols are removed from the image, the cuts due to the staff lines are
        re-joined, then the elongated strokes following a clearly bulging parabola are kept."""
        d = self.d
        R = self.R
        H, W = R.shape
        lt = max(1.0, self.staff.line_thickness)
        k = max(3, int(round(0.32 * d)))
        thick = cv2.morphologyEx(R, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        # thick middle of a slur (digital engraving: the curve thickens in the centre): long and thin, it
        # stays in the curve image. Heads (round) and beams (thicker) are erased.
        nt, lt_lab, st_t, _ = cv2.connectedComponentsWithStats(thick, connectivity=8)
        for j in range(1, nt):
            x_, y_, w_, h_, a_ = st_t[j]
            if w_ >= 1.2 * d and h_ <= 1.0 * d and a_ / float(w_) <= 0.38 * d:
                sub_ = thick[y_:y_ + h_, x_:x_ + w_]
                sub_[lt_lab[y_:y_ + h_, x_:x_ + w_] == j] = 0
        thin = R.copy()
        thin[cv2.dilate(thick, np.ones((3, 3), np.uint8)) > 0] = 0
        thin[cv2.dilate(self.vopen, np.ones((1, 3), np.uint8)) > 0] = 0
        for c in self.symbols:
            if c.label == "barline":
                # slur touching the barline (tie over the barline): a single component; the vertical stroke is
                # already erased (vertical opening), the curve remains
                continue
            if c.label != "other":
                sub = thin[c.y:c.y1, c.x:c.x1]
                sub[c.mask > 0] = 0
        for h in self.heads:
            thin[max(0, h.y0 - 1):h.y1 + 1, max(0, h.x0 - 1):h.x1 + 1] = 0
        thin = cv2.morphologyEx(thin, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(lt) + 3)))
        thin = cv2.morphologyEx(thin, cv2.MORPH_CLOSE,
                                cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(0.3 * d)), 1)))
        n, lab, stats, _ = cv2.connectedComponentsWithStats(thin, connectivity=8)
        # curve pieces (a slur may be cut by a line, a stem…)
        pieces = []
        for i in range(1, n):
            x, y, w, h, a = stats[i]
            if w < 0.15 * d or a < 0.1 * d:
                continue
            if h > 0.6 * w + 2.5 * d:
                continue  # vertical stroke: not a piece of slur
            m = (lab[y:y + h, x:x + w] == i)
            cnt = m.sum(axis=0)
            # thickness measured perpendicularly (a steep stroke looks thick per column)
            thick_ = a / max(1.0, np.hypot(w, h))
            if thick_ > 0.4 * d:
                continue
            ys_ = np.arange(h)[:, None]
            cols = np.nonzero(cnt)[0]
            cy = (m * ys_).sum(axis=0)[cols] / cnt[cols]
            pieces.append(dict(i=i, x=x, y=y, w=w, h=h, lx=x + cols[0], ly=y + cy[0], rx=x + cols[-1],
                               ry=y + cy[-1]))
        # re-joining: right end of one piece close to the left end of another
        parent = list(range(len(pieces)))

        def find(k):
            while parent[k] != k:
                parent[k] = parent[parent[k]]
                k = parent[k]
            return k
        order = sorted(range(len(pieces)), key=lambda k: pieces[k]["lx"])
        for ia, a_ in enumerate(order):
            A = pieces[a_]
            for b_ in order[ia + 1:]:
                B = pieces[b_]
                if B["lx"] > A["rx"] + 1.8 * d:
                    break
                if B["lx"] < A["rx"] - 0.3 * d:
                    continue
                gap = np.hypot(B["lx"] - A["rx"], B["ly"] - A["ry"])
                # junction on a head: two distinct consecutive slurs (G~G~G)
                jx, jy = (A["rx"] + B["lx"]) / 2, (A["ry"] + B["ly"]) / 2
                if any(h.x0 - 0.2 * d <= jx <= h.x1 + 0.2 * d and h.y0 - 0.45 * d <= jy <= h.y1 + 0.45 * d
                       for h in self.heads):
                    continue
                if gap <= 0.8 * d:
                    parent[find(b_)] = find(a_)
                elif gap <= 1.8 * d:
                    # cut along a staff line (curve almost tangent to the line)
                    xg = self.gx((A["rx"] + B["lx"]) / 2)
                    lines = [float(self.staff.pos_to_y(p_, xg)) - self.y_lo
                             for p_ in (-6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14)]
                    tol = lt + 3
                    if any(abs(A["ry"] - ly) <= tol and abs(B["ly"] - ly) <= tol for ly in lines):
                        parent[find(b_)] = find(a_)
        groups: dict[int, list[int]] = {}
        for k in range(len(pieces)):
            groups.setdefault(find(k), []).append(k)
        arcs = []
        for g in groups.values():
            ids = [pieces[k]["i"] for k in g]
            x = min(pieces[k]["x"] for k in g)
            y = min(pieces[k]["y"] for k in g)
            x1 = max(pieces[k]["x"] + pieces[k]["w"] for k in g)
            y1 = max(pieces[k]["y"] + pieces[k]["h"] for k in g)
            w, h = x1 - x, y1 - y
            if w < 1.0 * d or h > 0.45 * w + 2.5 * d:
                continue
            m = np.isin(lab[y:y1, x:x1], ids)
            if m.sum() < 0.3 * w:
                continue
            if np.median(m.sum(axis=0)[m.any(axis=0)]) > 0.4 * d:
                continue
            cols = m.any(axis=0)
            if cols.mean() < 0.7:
                continue
            cnt = m.sum(axis=0)
            dd = np.diff(np.pad(m.astype(np.int8), ((1, 1), (0, 0))), axis=0)
            runs = (dd == 1).sum(axis=0)
            if (runs[cols] > 1).mean() > 0.25:
                continue
            ys = np.arange(h)[:, None]
            cy = (m * ys).sum(axis=0)[cols] / cnt[cols]
            xs = np.nonzero(cols)[0]
            if len(xs) < 5:
                continue
            u = (xs - xs.mean()) / max(1.0, w)
            coef = np.polyfit(u, cy, 2)
            fit = np.polyval(coef, u)
            if np.abs(fit - cy).mean() > max(1.5, 0.15 * d):
                continue
            ul, ur = u[0], u[-1]
            yl, yr = np.polyval(coef, ul), np.polyval(coef, ur)
            ym = np.polyval(coef, (ul + ur) / 2)
            sag = (yl + yr) / 2 - ym  # > 0: curve bulging upwards
            if abs(sag) < max(0.15 * d, 0.03 * w) or abs(sag) > 0.6 * w:
                continue
            # real ends (and not those of the parabola)
            arcs.append(dict(x0=x + xs[0], y0=y + cy[0], x1=x + xs[-1], y1=y + cy[-1], over=sag > 0, w=w))
        return arcs

    def _glissandos(self, events) -> None:
        """Glissandos: thin straight (or wavy) oblique stroke starting just to the right of a head
        and arriving just to the left of the head of the next note."""
        d = self.d
        R = self.R
        notes = sorted([(x, ev, hs) for x, ev, hs in events if hs and not ev.is_rest and not ev.grace],
                       key=lambda t: t[0])
        if len(notes) < 2:
            return
        k = max(3, int(round(0.32 * d)))
        thick = cv2.morphologyEx(R, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
        thin = R.copy()
        thin[cv2.dilate(thick, np.ones((3, 3), np.uint8)) > 0] = 0
        thin[cv2.dilate(self.vopen, np.ones((1, 3), np.uint8)) > 0] = 0
        for c in self.symbols:
            if c.label != "other":
                sub = thin[c.y:c.y1, c.x:c.x1]
                sub[c.mask > 0] = 0
        lt = max(1.0, self.staff.line_thickness)
        thin = cv2.morphologyEx(thin, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, int(lt) + 3)))
        thin = cv2.morphologyEx(thin, cv2.MORPH_CLOSE,
                                cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(0.35 * d)), 1)))
        n, lab, stats, _ = cv2.connectedComponentsWithStats(thin, connectivity=8)
        for i in range(1, n):
            x, y, w, h, a = stats[i]
            if w < 0.6 * d or w > 12 * d or h < 0.3 * d:
                continue
            m = lab[y:y + h, x:x + w] == i
            cols = np.nonzero(m.any(axis=0))[0]
            if len(cols) < 0.75 * w:
                continue
            cnt = m.sum(axis=0)[cols]
            cy = (m * np.arange(h)[:, None]).sum(axis=0)[cols] / cnt
            if a / max(1.0, np.hypot(w, h)) > 0.45 * d:
                continue
            coef = np.polyfit(cols, cy, 1)
            resid = np.abs(np.polyval(coef, cols) - cy).mean()
            if resid > 0.3 * d or not (0.06 <= abs(coef[0]) <= 2.5):
                continue
            lx, ly = x + cols[0], y + np.polyval(coef, cols[0])
            rx, ry = x + cols[-1], y + np.polyval(coef, cols[-1])
            for j in range(len(notes) - 1):
                _, ea, ha = notes[j]
                _, eb, hb = notes[j + 1]
                ax1 = max(hh.x1 for hh in ha)
                bx0 = min(hh.x0 for hh in hb)
                if not (-0.4 * d <= lx - ax1 <= 1.2 * d and -0.4 * d <= bx0 - rx <= 1.2 * d):
                    continue
                if min(abs(hh.cy - ly) for hh in ha) > 0.9 * d or min(abs(hh.cy - ry) for hh in hb) > 0.9 * d:
                    continue
                ya = np.mean([hh.cy for hh in ha])
                yb = np.mean([hh.cy for hh in hb])
                if abs(ya - yb) < 0.4 * d or (yb < ya) != (ry < ly):
                    continue  # the stroke rises towards the higher note
                ea.gliss_start = 1
                eb.gliss_stop = 1
                break

    def _event_extent(self, hs):
        """Box (x0, x1, y0, y1) of a chord, stem included."""
        x0 = min(h.x0 for h in hs)
        x1 = max(h.x1 for h in hs)
        y0 = min(h.y0 for h in hs)
        y1 = max(h.y1 for h in hs)
        for h in hs:
            if h.stem is not None:
                s = self.stems[h.stem]
                y0, y1 = min(y0, s.y0), max(y1, s.y1)
                x0, x1 = min(x0, s.x), max(x1, s.x)
        return x0, x1, y0, y1

    def _curves(self, events, header_end):
        """Slurs: a slur between two *consecutive* notes of the same pitch is a tie, all the others
        are phrasing slurs. A curve leaving the staff (end or start of a system) is marked open
        and will be connected to the neighbouring system during assembly."""
        d = self.d
        notes = [(x, ev, hs) for x, ev, hs in events if hs and not ev.is_rest]
        if not notes:
            return
        order = sorted(events, key=lambda e: e[0])
        ext = {id(ev): self._event_extent(hs) for x, ev, hs in notes}

        def attach(ex, ey, side):
            """side = -1: left end (the note is at the place or slightly before);
            side = +1: right end (the note is at the place or slightly after).
            The end of the curve was shortened by erasing the heads."""
            best = None
            for x, ev, hs in notes:
                x0, x1, y0, y1 = ext[id(ev)]
                cx = (min(h.x0 for h in hs) + max(h.x1 for h in hs)) / 2
                delta = (cx - ex) * side  # > 0: the note is on the expected side
                if delta >= -0.4 * d:
                    dx = abs(delta)
                else:
                    dx = 2.5 * abs(delta)
                if dx > 2.0 * d:
                    continue
                dy = 0.0 if y0 <= ey <= y1 else min(abs(ey - y0), abs(ey - y1))
                if dy > 2.2 * d:
                    continue
                score = dx + 0.6 * dy
                if best is None or score < best[0]:
                    best = (score, ev, hs)
            return best

        x_end = self.staff.x1 - self.x_lo
        for arc in self._arc_candidates():
            a = attach(arc["x0"], arc["y0"], -1)
            b = attach(arc["x1"], arc["y1"], +1)
            if a and b and a[1] is b[1]:
                continue
            if a is None and b is None:
                continue
            if a is None:
                if arc["x0"] < header_end + 3 * d:
                    b[1].open_left = True  # slur coming from the previous system
                continue
            if b is None:
                if arc["x1"] > x_end - 3 * d:
                    a[1].open_right = True  # slur continued on the next system
                continue
            e1, hs1 = a[1], a[2]
            e2, hs2 = b[1], b[2]
            if order.index(next(o for o in order if o[1] is e2)) < order.index(next(o for o in order if o[1] is e1)):
                e1, e2, hs1, hs2 = e2, e1, hs2, hs1
            i1 = next(i for i, o in enumerate(order) if o[1] is e1)
            i2 = next(i for i, o in enumerate(order) if o[1] is e2)
            common = [(h1, h2) for h1 in hs1 for h2 in hs2 if h1.pos == h2.pos]
            if i2 == i1 + 1 and common:
                # tie: on the note(s) closest to the curve
                yc = (arc["y0"] + arc["y1"]) / 2
                h1, h2 = min(common, key=lambda p: abs((p[0].cy + p[1].cy) / 2 - yc))
                if h1.note is not None and h2.note is not None:
                    h1.note.tie_start = True
                    h2.note.tie_stop = True
                continue
            e1.slur_start += 1
            e2.slur_stop += 1

    def _digit_groups(self, digits: list) -> list:
        """Groups digits into numbers. Pieces overlapping horizontally (broken digit) are first
        re-joined and reclassified."""
        d = self.d
        digits = sorted(digits, key=lambda c: c.x)
        merged: list[Comp] = []
        for c in digits:
            if merged:
                p = merged[-1]
                ov = min(p.x1, c.x1) - max(p.x, c.x)
                if ov > 0.3 * min(p.w, c.w) and abs(p.cy - c.cy) < 1.2 * d:
                    x0, y0 = min(p.x, c.x), min(p.y, c.y)
                    x1, y1 = max(p.x1, c.x1), max(p.y1, c.y1)
                    m = np.zeros((y1 - y0, x1 - x0), np.uint8)
                    m[p.y - y0:p.y1 - y0, p.x - x0:p.x1 - x0] |= p.mask
                    m[c.y - y0:c.y1 - y0, c.x - x0:c.x1 - x0] |= c.mask
                    u = Comp(x0, y0, x1 - x0, y1 - y0, m)
                    self._classify([u])
                    u._parts = getattr(p, "_parts", [p]) + [c]
                    merged[-1] = u
                    continue
            merged.append(c)
        merged = [c for c in merged if c.label.startswith("ts_") and c.label[3:].isdigit()]
        # grouping by line (same height) then by horizontal proximity
        groups: list[list[Comp]] = []
        for c in sorted(merged, key=lambda c: c.x):
            for g in groups:
                last = g[-1]
                if abs(c.cy - last.cy) < 0.6 * d and -0.2 * d < c.x - last.x1 < 0.8 * d:
                    g.append(c)
                    break
            else:
                groups.append([c])
        return groups

    def _pixel_number(self, bar: Comp, used) -> int:
        """Number above the bar in the pixel font of an old music program (rest_numbers), 0 if there is none."""
        d = self.d
        x0, x1 = max(0, int(bar.cx - 3 * d)), min(self.B.shape[1], int(bar.cx + 3 * d) + 1)
        top = float(self.staff.top(self.gx(bar.cx))) - self.y_lo
        y0, y1 = max(0, int(top - 5.5 * d)), max(0, int(top - 0.3 * d))
        got = pixel_number(self.page_ink[y0:y1, x0:x1], bar.cx - x0, d)
        if got is None:
            return 0
        for x, y, w, h in got[1]:
            used.update(id(c) for c in self.comps if x0 + x - 2 <= c.cx <= x0 + x + w + 2
                        and y0 + y - 2 <= c.cy <= y0 + y + h + 2)
        return got[0]

    def _multirest_count(self, bar: Comp, syms, used) -> int:
        """Number written above (or below) a multi-measure rest bar."""
        d = self.d
        n = self._pixel_number(bar, used)
        if n:
            return n
        # the number is centred above the bar (a tempo "♩ = 66" written higher starts at the start of the
        # measure); a digit just above the centre counts even if it was already used elsewhere (also read as a
        # tuplet, time signature…)
        half = max(1.5 * d, 0.22 * (bar.x1 - bar.x))
        digits = [c for c in self.comps if c.label.startswith("ts_") and c.label[3:].isdigit()
                  and (id(c) not in used or (abs(c.cx - bar.cx) <= half and 7.5 <= self.pos(c.cy, c.cx) <= 11.5))
                  and bar.x - 0.5 * d <= c.cx <= bar.x1 + 0.5 * d
                  and (abs(c.cx - bar.cx) <= half + 1.5 * d)
                  and c.dist < P("symbol_accept") + 2.0
                  and (self.pos(c.cy, c.cx) >= (7.5)
                       or self.pos(c.cy, c.cx) <= -0.5)]
        if not digits:
            return 1
        # the group of digits closest to the centre of the bar
        groups = self._digit_groups(digits)
        if not groups:
            return 1
        # the number closest to the staff (above a tempo "♩ = 148", a rehearsal mark…); digit sitting on the
        # 1st line (tight engraving): position 7.5 to 8.5
        g = min(groups, key=lambda g: (round(abs(max(self.pos(g[0].cy, g[0].cx), 9.0) - 10) / 2)
                                       if self.pos(g[0].cy, g[0].cx) > 0 else
                                       round(abs(self.pos(g[0].cy, g[0].cx) + 2) / 2),
                                       abs((g[0].x + g[-1].x1) / 2 - bar.cx)))
        for c in g:
            used.update(id(x) for x in getattr(c, "_parts", [c]))
        labs = [c.label[3:] for c in g]
        labs = [_digit_shape_fix(c.mask, l) for c, l in zip(g, labs)]
        try:
            n = int("".join(labs))
        except ValueError:
            return 1
        return n if 1 <= n <= 999 else 1

    def _ledger_ok(self, x0, x1, cy, margin: float = 0.3, loose: bool = False) -> bool:
        """A head far from the staff must be connected to it by ledger lines (otherwise it is text:
        "o", "e"…). loose: a single line is enough (grace note: short lines, sometimes shared
        with the neighbouring note)."""
        if loose:
            p = self.pos(cy, (x0 + x1) / 2)
            if -1.5 <= p <= 9.5:
                return True
            if abs(p - 4) > 13:
                return False
            xm = self.gx((x0 + x1) / 2)
            need = list(range(10, int(p) + 1, 2)) if p > 9.5 else list(range(-2, int(p) - 1, -2))
            B = self.B
            H, W = B.shape
            for lp in need:
                y = int(round(float(self.staff.pos_to_y(lp, xm)) - self.y_lo))
                if 1 <= y < H - 1:
                    band = B[max(0, y - 2): y + 3, max(0, int(x0 - 0.1 * self.d)): min(W, int(x1 + 0.1 * self.d))]
                    if band.shape[1] and band.any(axis=0).mean() >= 0.5:
                        return True
            return False
        xm = self.gx((x0 + x1) / 2)
        p = self.pos(cy, (x0 + x1) / 2)
        if -1.5 <= p <= 9.5:
            return True
        pr_ = int(round(p))
        need = list(range(10, pr_ + 1, 2)) if p > 9.5 else list(range(-2, pr_ - 1, -2))
        if not need:
            return True
        B = self.B
        H, W = B.shape
        hx0, hx1 = x0, x1
        if x1 - x0 > 1.6 * self.d:
            # head welded to its ledger line (whole note): judged on the head alone
            cx_ = (x0 + x1) / 2
            x0, x1, margin = cx_ - 0.55 * self.d, cx_ + 0.55 * self.d, 0.0
        missing = []
        for lp in need:  # all ledger lines must be present
            y = int(round(float(self.staff.pos_to_y(lp, xm)) - self.y_lo))
            if y < 1 or y >= H - 1:
                return False
            band = B[max(0, y - 2): y + 3, max(0, int(x0 - margin * self.d)): min(W, int(x1 + margin * self.d))]
            if band.shape[1] == 0 or (band.any(axis=0).mean() < 0.85):
                missing.append(lp)
        if not missing:
            pass
        elif len(need) < 2 or len(missing) > 1 or missing[0] == need[-1]:
            return False
        # the line closest to the head extends beyond the head on both sides and stays thin: otherwise it is
        # the stroke of a letter ("B" of a rehearsal mark, "tr"…)
        y = int(round(float(self.staff.pos_to_y(need[-1], xm)) - self.y_lo))
        return self._ledger_overhang(hx0, hx1, cy, y)

    def _ledger_overhang(self, x0, x1, cy, y) -> bool:
        d = self.d
        B = self.B
        H, W = B.shape
        bw = max(2, int(round(0.2 * d)))
        rows = [r for r in range(max(0, int(cy - 0.55 * d)), min(H, int(cy + 0.55 * d) + 1)) if abs(r - y) > bw]
        xa, xb = max(0, int(x0)), min(W, int(x1) + 1)
        if not rows or xb <= xa:
            return True
        cols = np.nonzero(B[rows, xa:xb].any(axis=0))[0]
        if not len(cols):
            return True
        hx0, hx1 = xa + int(cols.min()), xa + int(cols.max())
        line = B[max(0, y - bw): min(H, y + bw + 1)].any(axis=0)
        off = max(bw + 1, int(round(0.3 * d)))
        top0, top1 = max(0, y - int(0.7 * d)), max(0, y - off)
        bot0, bot1 = min(H, y + off + 1), min(H, y + int(0.7 * d) + 1)

        def thin(c):
            return not B[top0:top1, c].any() and not B[bot0:bot1, c].any()

        best = 0
        for step, start in ((-1, hx0 - 1), (1, hx1 + 1)):
            n, c = 0, start
            while 0 <= c < W and line[c] and thin(c) and n < 2 * d:
                n += 1
                c += step
            best = max(best, n)
        return best >= 0.15 * d

    def _flags_read_as_half(self, s, h):
        """Isolated eighth (or sixteenth), stem down, whose flags were taken for an open head at the
        bottom of the stem (the real head, at the top, stuck to its accidental, missed). A half
        note with an up-stem has its head to the left of the stem; flags go to the right. Returns
        (head, flags, "down") or None."""
        d = self.d
        if _os_env("PS_DBGFLAG"):
            print("FLAG", int(self.gx(s.x)), s.y0 + self.y_lo, s.y1 + self.y_lo, int(self.gx(h.cx)), int(h.cy + self.y_lo),
                  s.direction, flush=True)
        if h.cy < (s.y0 + s.y1) / 2:
            return None
        R = self.R
        # black head at the top of the stem: the best window of a head (1.2 × 0.9 staff space)
        hw, hh = max(3, int(1.2 * d)), max(3, int(0.9 * d))
        best = (0.0, 0, 0)
        for yy in range(int(max(0, s.y0 - 0.8 * d)), int(min(R.shape[0] - hh, s.y0 + 0.4 * d)) + 1, 2):
            for xx in range(int(max(0, s.x - 1.4 * d)), int(min(R.shape[1] - hw, s.x + 0.3 * d)) + 1, 2):
                v = float((R[yy:yy + hh, xx:xx + hw] > 0).mean())
                if v > best[0]:
                    best = (v, xx, yy)
        if best[0] < 0.72:
            return None
        cx, cy = best[1] + hw / 2.0, best[2] + hh / 2.0
        # flags: separate dark strokes along a vertical to the right of the stem
        col = int(min(R.shape[1] - 1, max(0, h.cx)))
        seg = (R[int(max(0, cy + 0.8 * d)):int(min(R.shape[0], s.y1 + 1.2 * d)), col] > 0).astype(np.int8)
        runs = int(np.sum(np.diff(np.concatenate(([0], seg))) == 1))
        if _os_env("PS_DBGFLAG"):
            print("FLAG2", round(best[0], 2), runs, flush=True)
        if not 1 <= runs <= 3:
            return None
        hd = Head(cx, cy, int(cx - 0.65 * d), int(cy - 0.5 * d), int(cx + 0.65 * d), int(cy + 0.5 * d), True)
        hd.stem = h.stem
        h.used = True
        return hd, runs, "down"

    def _flat_chain(self, key_accs, xs: bool = False):
        """Flat strokes at regular intervals from the first key-signature flat."""
        d = self.d
        pts = self._header_strokes(key_accs[0].x - 0.2 * d, key_accs[0].x + 9 * d)
        chain = pts[:1]
        for xv in pts[1:]:
            if xv - chain[-1] > 1.45 * d or len(chain) >= 7:
                break
            chain.append(xv)
        return chain if xs else len(chain)

    def _header_strokes(self, x0: float, x1: float) -> list:
        """(Local) x values of the vertical strokes of at least 1.6 staff spaces between x0 and x1,
        within the height of the staff (key-signature flats)."""
        d = self.d
        st = self.staff
        x0_, x1_ = max(0, int(x0)), max(0, int(x1))
        if x1_ <= x0_:
            return []
        gxm = self.gx((x0_ + x1_) / 2)
        ya_ = max(0, int(st.top(gxm) - self.y_lo - 2.0 * d))
        yb_ = max(0, int(st.bottom(gxm) - self.y_lo + 1.0 * d))
        reg = self.R[ya_:yb_, x0_:x1_] > 0
        out = []
        prev = False
        for j in range(reg.shape[1]):
            col = reg[:, j].astype(np.int8)
            tall = False
            if col.any():
                dd_ = np.diff(np.concatenate(([0], col, [0])))
                ln_ = int((np.nonzero(dd_ == -1)[0] - np.nonzero(dd_ == 1)[0]).max())
                tall = 1.6 * d <= ln_ <= 3.0 * d  # flat stem (a note stem is longer)
            if tall and not prev:
                out.append(x0_ + j)
            prev = tall
        return out

    def _welded_sharps(self, clef_comp, syms):
        d = self.d
        ids = {id(c) for c in syms}
        for c in self.comps:
            if id(c) in ids or c.label.startswith("clef") or c.label in ("sharp", "barline"):
                continue
            if not (clef_comp.x1 - 0.3 * d <= c.x <= clef_comp.x1 + 2.5 * d and 0.8 * d <= c.w <= 5.5 * d
                    and 2.3 * d <= c.h <= 6.5 * d):
                continue
            m = c.mask > 0
            p_ = np.pad(m.T.astype(np.int16), ((0, 0), (1, 1)))
            dd = np.diff(p_, axis=1)
            r_, st_ = np.nonzero(dd == 1)
            _, en_ = np.nonzero(dd == -1)
            longest = np.zeros(c.w, int)
            np.maximum.at(longest, r_, en_ - st_)
            cols = longest >= 1.3 * d
            strokes, a = [], None
            for x, v in enumerate(list(cols) + [False]):
                if v and a is None:
                    a = x
                elif not v and a is not None:
                    strokes.append((a + x - 1) / 2.0)
                    a = None
            if len(strokes) < 2 or len(strokes) % 2 or len(strokes) > 14:
                continue
            gaps = np.diff(strokes)
            inner = gaps[0::2]
            # two strokes per sharp (gap ≈ 0.5 staff space), at the same height; from one sharp to the next,
            # the height changes (F♯ at the top, C♯ lower…)
            ycen = []
            for x_ in strokes:
                col_ = m[:, int(round(x_))]
                best, cur, end = 0, 0, 0
                for yy, v in enumerate(col_):
                    cur = cur + 1 if v else 0
                    if cur > best:
                        best, end = cur, yy
                ycen.append(end - best / 2.0)
            pairs = [(ycen[k] + ycen[k + 1]) / 2 for k in range(0, len(ycen), 2)]
            if any(o.label == "flat" and clef_comp.x1 - 0.3 * d <= o.x < c.x for o in syms):
                continue   # key signature in flats (a two-stroke natural is not a sharp)
            if not (0.2 * d <= inner.min() and inner.max() <= 0.85 * d
                    and all(abs(ycen[k] - ycen[k + 1]) <= (0.6 if len(strokes) > 2 else 0.45) * d
                            for k in range(0, len(ycen), 2))
                    and all(abs(b_ - a_) >= 0.6 * d for a_, b_ in zip(pairs, pairs[1:]))):
                continue
            # no real notehead in the component: its ink is made of strokes
            if any(c.x - 0.2 * d <= self.heads[h].cx <= c.x1 + 0.2 * d and c.y <= self.heads[h].cy <= c.y1
                   and not self.heads[h].filled for s in self.stems for h in s.heads):
                continue
            for s in self.stems:
                if s.heads and c.x - 0.2 * d <= s.x <= c.x1 + 0.2 * d and s.y0 >= c.y - 0.5 * d and s.y1 <= c.y1 + 0.5 * d:
                    for h in s.heads:
                        self.heads[h].stem = None
                        self.heads[h].used = True
                        self.heads[h].stroke = True
                    s.heads = []
            for h in self.heads:
                if h.stem is None and c.x <= h.cx <= c.x1 and c.y <= h.cy <= c.y1:
                    h.used = True
                    h.stroke = True
            c.label = "sharp"
            c._n_sharps = len(strokes) // 2
            syms = sorted(syms + [c], key=lambda o: o.x)
            if c not in self.symbols:
                self.symbols.append(c)
            break
        return syms

    def _count_verticals(self, c: Comp) -> int:
        """Number of vertical strokes (≥ 1.3 staff spaces) in a component."""
        m = c.mask.astype(np.int16)
        p = np.pad(m.T, ((0, 0), (1, 1)))
        dd = np.diff(p, axis=1)
        r, st = np.nonzero(dd == 1)
        _, en = np.nonzero(dd == -1)
        longest = np.zeros(c.w, int)
        np.maximum.at(longest, r, en - st)
        cols = longest >= 1.3 * self.d
        n, prev = 0, False
        for v in cols:
            if v and not prev:
                n += 1
            prev = v
        return n

    def _clef_from(self, c: Comp) -> Clef:
        if c.label == "clef_F":
            # the centre of the two dots of the bass clef is normally on the 4th line (pos 6)
            return Clef("F", 4)
        if c.label == "clef_C":
            p = self.pos(c.cy, c.cx)
            line = int(round(p / 2)) + 1
            return Clef("C", max(1, min(5, line)))
        if c.label == "clef_G8vb" and self._octave_mark(c):
            return Clef("G", 2, -1)
        return Clef("G", 2)

    def _octave_mark(self, c: Comp) -> bool:
        """Treble 8vb clef: the small "8" goes clearly below the clef (a slur attached to the clef
        sometimes makes it be taken for an 8vb clef)."""
        bot = float(self.staff.bottom(self.gx(c.cx))) - self.y_lo
        return c.y1 >= bot + 2.6 * self.d

    def _clef_placement_ok(self, c: Comp, check_dist: bool = True) -> bool:
        """Clef change in the middle of the staff: the clef occupies the staff like a clef (a dynamic
        "f", a chord with its flats, a text are not placed that way)."""
        d = self.d
        lim = P("symbol_accept") - 2.0
        if c.label == "clef_C" and 1.1 * d <= c.w <= 2.8 * d:
            # C clef in the middle of the staff (change clef, often drawn thinner than the model): its distance is
            # higher; a placement that fits a C clef exactly (reduced: centred on a line; full size: top and bottom
            # shifted by the same whole number of spaces) is a strong enough clue
            pc_ = self.pos(c.cy, c.cx)
            xg_ = self.gx(c.cx)
            ot_ = (c.y - (float(self.staff.top(xg_)) - self.y_lo)) / d
            ob_ = (c.y1 - (float(self.staff.bottom(xg_)) - self.y_lo)) / d
            if 2.2 * d <= c.h <= 3.6 * d:
                tight = abs(pc_ - 2 * round(pc_ / 2)) <= 0.35 and 2 <= round(pc_) <= 8
            else:
                tight = 3.6 * d < c.h <= 4.6 * d and abs(ot_ - ob_) <= 0.4 and abs(ot_) <= 2.3 \
                    and abs(abs(ot_) - round(abs(ot_))) <= 0.25
            if tight:
                lim = P("symbol_accept") - 1.0
        if check_dist and c.dist > lim:
            return False
        xg = self.gx(c.cx)
        top = float(self.staff.top(xg)) - self.y_lo
        bot = float(self.staff.bottom(xg)) - self.y_lo
        if c.label == "clef_F":
            if not (abs(c.y - top) <= 0.8 * d and 2.2 * d <= c.h <= 4.2 * d):
                return False
            if c.x < (self.staff.x0 - self.x_lo) + 5 * d:
                return True  # clef at the start of the staff: judged elsewhere
            # in the middle of the staff, a bass clef has its two dots on the right (detached, or two small
            # separate spots in the right part of the component)
            dots = [o for o in self.comps if o is not c and o.w < 0.7 * d and o.h < 0.7 * d
                    and -0.2 * d <= o.x - c.x1 <= 1.0 * d and 4.0 <= self.pos(o.cy, o.cx) <= 8.0]
            if dots:
                return True
            # the two dots welded (small change clef, tight digital rendering): a short, thin vertical stroke
            # on the right
            pair = [o for o in self.comps if o is not c and o.w < 0.6 * d and 0.75 * d <= o.h <= 1.5 * d
                    and -0.2 * d <= o.x - c.x1 <= 0.9 * d and 4.0 <= self.pos(o.cy, o.cx) <= 8.0
                    and np.count_nonzero(o.mask) < 0.85 * o.w * o.h]
            if pair:
                return True
            if c.w >= 1.7 * d:
                right = np.ascontiguousarray((c.mask[:, int(c.w * 0.72):] > 0).astype(np.uint8))
                n_, _, st_, _ = cv2.connectedComponentsWithStats(right, connectivity=8)
                blobs = [k for k in range(1, n_) if st_[k, cv2.CC_STAT_AREA] >= 0.04 * d * d
                         and st_[k, cv2.CC_STAT_HEIGHT] < 0.8 * d]
                return len(blobs) >= 2
            return False
        if c.label == "clef_C":
            # alto C clef: the clef covers the staff; tenor C clef, soprano, mezzo-soprano: shifted by one or
            # two staff spaces, top and bottom by the same amount
            off_t, off_b = c.y - top, c.y1 - bot
            if 2.2 * d <= c.h <= 3.6 * d and c.w <= 2.6 * d:
                # reduced C clef (change in the middle of the staff): centred on its line
                pc_ = self.pos(c.cy, c.cx)
                if abs(pc_ - 2 * round(pc_ / 2)) <= 0.45 and 2 <= round(pc_) <= 8:
                    return True
            return abs(off_t - off_b) <= 0.8 * d and abs(off_t) <= 2.3 * d and \
                (abs(off_t) <= 0.8 * d or abs(abs(off_t) / d - round(abs(off_t) / d)) <= 0.4)
        # treble clef (possibly reduced): extends beyond the staff at the top and bottom
        return c.y <= top - 0.2 * d and c.y1 >= bot + 0.5 * d and 4.6 * d <= c.h <= 9.5 * d

    def _stacked_time(self, x_min: float, x_max: float):
        """Time signature as two stacked digits (top: lines 3-5, bottom: lines 1-3) in [x_min, x_max]
        (local coordinates), read among digits only. Returns ((beats, unit), [components]) or
        None."""
        d = self.d
        clf = self.clf
        if clf is None:
            return None
        cands = [c for c in self.comps if c.x >= x_min and c.x1 <= x_max and 1.1 * d <= c.h <= 2.6 * d
                 and 0.6 * d <= c.w <= 2.2 * d and c.label not in ("barline", "clef_G", "clef_F", "clef_C")]
        tops = [c for c in cands if 4.6 <= self.pos(c.cy, c.cx) <= 7.4]
        bots = [c for c in cands if 0.6 <= self.pos(c.cy, c.cx) <= 3.4]
        for a in tops:
            for b in bots:
                ov = min(a.x1, b.x1) - max(a.x, b.x)
                if ov < 0.5 * min(a.w, b.w):
                    continue
                digits = []
                for k, c in enumerate((a, b)):
                    # digit cut by the erasing of the staff lines: re-joined
                    kk = int(round(self.staff.line_thickness)) + 3
                    sub_ = cv2.morphologyEx(np.pad(c.mask, ((kk, kk), (0, 0))), cv2.MORPH_CLOSE,
                                            np.ones((kk, 1), np.uint8))[kk:-kk]
                    dh = sub_.shape[0]
                    if sub_.shape[1] / dh < 0.55:
                        sub_ = (cv2.resize(sub_ * 255, (max(3, int(0.72 * dh)), dh), interpolation=cv2.INTER_LINEAR)
                                > 127).astype(np.uint8)
                    f = component_features(sub_, dh / 2.0, 8.0 if k == 0 else 4.0, 4.0 if k == 0 else 0.0)
                    dg = _digit_by_topology(clf, sub_, f)
                    if dg is None:
                        break
                    digits.append(dg)
                if len(digits) == 2 and digits[1] in (2, 4, 8, 16) and 1 <= digits[0] <= 16:
                    return (digits[0], digits[1]), [a, b]
        clef_seen = any(c.label in ("clef_G", "clef_F", "clef_C") and c.x1 <= x_min + 0.5 * d for c in self.comps)
        # digits of a narrow font touching on the 3rd line (scan): a single component four staff spaces
        # tall, cut in two on the middle line
        tall = [c for c in self.comps if c.x >= x_min and c.x1 <= x_max and 3.0 * d <= c.h <= 4.9 * d
                and 0.8 * d <= c.w <= 2.2 * d and c.x <= x_min + (7.0 if clef_seen else 12.0) * d
                and c.label not in ("clef_G", "clef_F", "clef_C")
                and (c.label != "note" or c.w >= 1.5 * d and c.dist >= 4.0)  # a stemmed note is narrower
                # a quarter rest (three staff spaces tall) is not a welded "3/4"
                and (not c.label.startswith("rest") or c.w >= 1.3 * d)
                and self.pos(c.y, c.cx) >= 7.0 and self.pos(c.y1, c.cx) <= 1.0]
        for c in tall:
            # row of the middle line (position 4) in the component's mask
            ys = [yy for yy in range(c.y, c.y1) if self.pos(yy, c.cx) <= 4.0]
            if not ys:
                continue
            cut = ys[0] - c.y
            digits = []
            for k, sub in enumerate((c.mask[:cut], c.mask[cut:])):
                rows = np.nonzero(sub.any(axis=1))[0]
                cols = np.nonzero(sub.any(axis=0))[0]
                if len(rows) < 0.8 * d or len(cols) == 0:
                    break
                sub = sub[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
                kk = int(round(self.staff.line_thickness)) + 3
                sub_ = cv2.morphologyEx(np.pad(sub, ((kk, kk), (0, 0))), cv2.MORPH_CLOSE,
                                        np.ones((kk, 1), np.uint8))[kk:-kk]
                dh = sub_.shape[0]
                if sub_.shape[1] / dh < 0.55:
                    sub_ = (cv2.resize(sub_ * 255, (max(3, int(0.72 * dh)), dh), interpolation=cv2.INTER_LINEAR)
                            > 127).astype(np.uint8)
                f = component_features(sub_, dh / 2.0, 8.0 if k == 0 else 4.0, 4.0 if k == 0 else 0.0)
                dg = _digit_by_topology(clf, sub_, f)
                if dg is None:
                    break
                digits.append(dg)
            if len(digits) == 2 and digits[1] in (2, 4, 8, 16) and 1 <= digits[0] <= 16:
                if _os_env("PS_DEBUG_TALLTS"):
                    print("TALLTS", self.page, int(self.gx(c.x)), int(self.gy(c.y)), c.w, c.h, round(d, 1),
                          digits, round((c.x - x_min) / d, 1), c.label)
                return (digits[0], digits[1]), [c]
        return None

    def _merge_broken_digit(self, row: list, other: list, upper: bool) -> list:
        if len(row) != 2 or len(other) != 1 or self.clf is None:
            return row
        a, b = row
        d = self.d
        gap = b.x - a.x1
        span = b.x1 - a.x
        ref = other[0].w
        if gap > 0.2 * d or span > 1.25 * ref or abs(a.y - b.y) > 0.3 * d or abs(a.y1 - b.y1) > 0.3 * d:
            return row
        y0, y1 = min(a.y, b.y), max(a.y1, b.y1)
        canvas = np.zeros((y1 - y0, span), np.uint8)
        for c in (a, b):
            h_, w_ = c.mask.shape
            canvas[c.y - y0:c.y - y0 + h_, c.x - a.x:c.x - a.x + w_] |= c.mask
        kk = int(round(self.staff.line_thickness)) + 3
        sub_ = cv2.morphologyEx(np.pad(canvas, ((kk, kk), (0, 0))), cv2.MORPH_CLOSE,
                                np.ones((kk, 1), np.uint8))[kk:-kk]
        dh = sub_.shape[0]
        f = component_features(sub_, dh / 2.0, 8.0 if upper else 4.0, 4.0 if upper else 0.0)
        dg = _digit_by_topology(self.clf, sub_, f)
        if dg is None:
            return row
        import copy
        m = copy.copy(b)
        m.label = f"ts_{dg}"
        m.x, m.w = a.x, span
        return [m]

    def _tuplet_digit_near(self, c, heads_lists) -> bool:
        """Tuplet digit: very close to the notes of the group (at the end of the stems, on the beam,
        or above the heads) — not several staff spaces further, where the dynamics are (an "f"
        read as "3"). heads_lists: heads of each note."""
        d = self.d
        hs = [h for hl in heads_lists for h in (hl or [])]
        if not hs:
            return True
        top = min(h.y0 for h in hs)
        bot = max(h.y1 for h in hs)
        # stems (and beams, at their end): the digit is placed at their end
        for h in hs:
            if getattr(h, "stem", None) is not None and 0 <= h.stem < len(self.stems):
                st = self.stems[h.stem]
                top, bot = min(top, st.y0), max(bot, st.y1)
        gap = top - c.y1 if c.y1 <= top else (c.y - bot if c.y >= bot else 0.0)
        if _os_env("PS_DBGTUP"):
            print("TUPNEAR", c.y, c.y1, round(top), round(bot), round(gap / d, 2), flush=True)
        return gap <= 1.4 * d

    def _union_digit(self, comps: list, upper: bool):
        """Digit formed by several pieces (digit broken by the scan, top and bottom or left and
        right): classified on the whole; None if illegible."""
        if self.clf is None or not comps:
            return None
        x0, x1 = min(c.x for c in comps), max(c.x1 for c in comps)
        y0, y1 = min(c.y for c in comps), max(c.y1 for c in comps)
        canvas = np.zeros((y1 - y0, x1 - x0), np.uint8)
        for c in comps:
            h_, w_ = c.mask.shape
            canvas[c.y - y0:c.y - y0 + h_, c.x - x0:c.x - x0 + w_] |= c.mask
        kk = int(round(self.staff.line_thickness)) + 3
        sub_ = cv2.morphologyEx(np.pad(canvas, ((kk, kk), (0, 0))), cv2.MORPH_CLOSE,
                                np.ones((kk, 1), np.uint8))[kk:-kk]
        if len(comps) > 1:
            # pieces side by side (loop of a "6" opened by the scan): small horizontal cuts are closed too
            kh = max(3, int(round(0.18 * self.d)))
            sub_ = cv2.morphologyEx(np.pad(sub_, ((0, 0), (kh, kh))), cv2.MORPH_CLOSE,
                                    np.ones((1, kh), np.uint8))[:, kh:-kh]
        f = component_features(sub_, sub_.shape[0] / 2.0, 8.0 if upper else 4.0, 4.0 if upper else 0.0)
        dg = _digit_by_topology(self.clf, sub_, f)
        if dg is None:
            return None
        import copy
        m = copy.copy(comps[-1])
        m.label = f"ts_{dg}"
        m.x, m.w, m.y, m.h = x0, x1 - x0, y0, y1 - y0
        return m

    def _broken_halves(self, digits: list):
        """Time signature with a broken digit ("3" in two pieces, one read as a head; "6" in two
        halves, one read as "C"): each half (top / bottom) made of a single digit is re-read on
        all its pieces, including the misclassified neighbouring pieces. Returns (top, bottom) or
        None."""
        d = self.d
        x0 = min(c.x for c in digits) - 0.3 * d
        x1 = max(c.x1 for c in digits) + 0.3 * d
        pool = list(digits)
        for c in self.comps:
            if any(c is p for p in pool) or c.label in ("barline", "multirest") or c.label.startswith("clef"):
                continue
            if any(p.x <= c.x and c.x1 <= p.x1 and p.y <= c.y and c.y1 <= p.y1
                                                   for p in digits):
                continue  # piece inside the box of a read digit (inside of the "6"): not a broken piece
            if c.x >= x0 and c.x1 <= x1 and c.h <= 2.4 * d and c.w <= 1.6 * d \
                    and -0.5 <= self.pos(c.cy, c.cx) <= 8.5:
                pool.append(c)
        halves = []
        changed = False
        for upper in (True, False):
            part = [c for c in pool if (self.pos(c.cy, c.cx) > 4) == upper]
            if not part:
                return None
            w = max(c.x1 for c in part) - min(c.x for c in part)
            h = max(c.y1 for c in part) - min(c.y for c in part)
            single_ok = len(part) == 1 and part[0].label.startswith("ts_") and part[0].label[3:].isdigit()
            if single_ok or w > 1.15 * h or h > 2.4 * d:
                halves.append(sorted(part, key=lambda c: c.x))
                continue
            m = self._union_digit(part, upper)
            if m is None:
                return None
            changed = changed or len(part) > 1 or not single_ok
            halves.append([m])
        return (halves[0], halves[1]) if changed else None

    def _not_a_time_change(self, group: list[Comp], res, events: list) -> bool:
        """Signs in the middle of the staff that look a little like a time signature: quarter rest broken in two by the scan
        ("9/2" from its upper half), natural before a note ("¢"). Only for signs the classifier is unsure of."""
        d = self.d
        if min(c.dist for c in group) < 5.5:
            return False
        x0, x1 = min(c.x for c in group), max(c.x1 for c in group)
        y0, y1 = min(c.y for c in group), max(c.y1 for c in group)
        if len(group) == 1 and (y1 - y0 < 1.7 * d or x1 - x0 < 1.2 * d):
            return True   # a single digit, or an arc much narrower than a "C"
        gx0 = self.gx(x0)
        start = max([x for x, _t in res.barlines if x < gx0 + 0.3 * d] + [res.header_end])
        if any(start < self.gx(x) < gx0 - 0.5 * d for x, _ev, _hs in events):
            return True   # in the middle of a measure
        # (a time signature is not stuck to the note that follows it)
        return x1 - x0 < 1.6 * d and any(
            not ev.is_rest and hs and -0.2 * d <= min(h.x0 for h in hs) - x1 <= 1.2 * d for _x, ev, hs in events)

    def _time_from(self, digits: list[Comp]) -> Optional[tuple[int, int]]:
        d = self.d
        for c in digits:
            # "C" / "¢": a sign centred on the staff (not half of a "6")
            if c.label in ("ts_common", "ts_cut") and c.h >= 1.5 * d and 3.0 <= self.pos(c.cy, c.cx) <= 5.0:
                return (4, 4) if c.label == "ts_common" else (2, 2)
        broken = self._broken_halves(digits)
        if broken is None:
            for c in digits:
                pass
            top = sorted([c for c in digits if self.pos(c.cy, c.cx) > 4], key=lambda c: c.x)
            bot = sorted([c for c in digits if self.pos(c.cy, c.cx) <= 4], key=lambda c: c.x)
        else:
            top, bot = broken
        # digit broken in two by the scan (a "3" read as "1" + "3"): two almost touching pieces whose whole
        # has the width of a single digit of the other line
        top = self._merge_broken_digit(top, bot, upper=True)
        bot = self._merge_broken_digit(bot, top, upper=False)
        try:
            num = int("".join(c.label[3:] for c in top))
            den = int("".join(c.label[3:] for c in bot))
        except ValueError:
            return None
        if den not in (1, 2, 4, 8, 16, 32) or not (1 <= num <= 32):
            return None
        return (num, den)

    def _block_rest_type(self, c: Comp) -> str:
        pt = self.pos(c.y, c.cx)
        pb = self.pos(c.y1, c.cx)
        def dist_line(p):
            return abs(p - 2 * round(p / 2))
        return "whole" if dist_line(pt) < dist_line(pb) else "half"

    def _barline_types(self, bars):
        """Groups nearby strokes (double, final, repeat barlines) into one barline."""
        d = self.d
        out = []
        i = 0
        while i < len(bars):
            group = [bars[i]]
            while i + 1 < len(bars) and bars[i + 1][0] - group[-1][0] < 1.3 * d:
                i += 1
                group.append(bars[i])
            i += 1
            xs = [x for x, _ in group]
            ws = [w for _, w in group]
            thin = min(ws)
            if len(group) == 1:
                # thick relative to the other barlines of the staff (an enlarged screenshot thickens all
                # barlines)
                ref = float(np.median([w_ for _, w_ in bars])) if len(bars) > 1 else 0.0
                t = "heavy" if ws[0] > 0.35 * d and (ref == 0.0 or ws[0] > 1.6 * ref) else "regular"
            elif len(group) == 2:
                if ws[1] > 1.8 * ws[0]:
                    t = "light-heavy"
                elif ws[0] > 1.8 * ws[1]:
                    t = "heavy-light"
                else:
                    t = "light-light"
            else:
                t = "light-heavy" if max(ws) > 1.8 * thin else "light-light"
            out.append((sum(xs) / len(xs), t))
        return out


def _run_through(line: np.ndarray, i: int) -> int:
    """Length of the ink run containing index i."""
    if i < 0 or i >= len(line) or not line[i]:
        return 0
    a = i
    while a > 0 and line[a - 1]:
        a -= 1
    b = i
    while b < len(line) - 1 and line[b + 1]:
        b += 1
    return b - a + 1


def _runs(col: np.ndarray, min_len: float, max_len: float) -> list:
    """Lengths of the ink runs of a column between min_len and max_len."""
    c = col.astype(np.int8)
    p = np.concatenate([[0], c, [0]])
    dd = np.diff(p)
    lens = np.nonzero(dd == -1)[0] - np.nonzero(dd == 1)[0]
    return [int(L) for L in lens if min_len <= L <= max_len]


def remove_frames(binary: np.ndarray, removed: np.ndarray, d: float):
    """Erases the frames of rehearsal marks (empty rectangles, often with rounded corners) over
    the whole page: their sides look like barlines or accidentals and their horizontal
    strokes like rests. Returns the frames."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(removed), connectivity=8)
    frames = []
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if not (1.2 * d <= w <= 8 * d and 1.2 * d <= h <= 3.5 * d) or a > 0.35 * w * h:
            continue
        m = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hier is None:
            continue
        holes = [cv2.contourArea(c) for c, hh in zip(cs, hier[0]) if hh[3] >= 0]
        if not holes or max(holes) < 0.55 * w * h:
            continue
        k = max(1, w // 10)
        if m[:, :k].mean() < 0.3 or m[:, -k:].mean() < 0.3:
            continue
        removed[y:y + h, x:x + w][m > 0] = 0
        binary[y:y + h, x:x + w][m > 0] = 0
        frames.append((x, y, w, h))
    return frames


def _digit_shape_fix(mask: np.ndarray, lab: str) -> str:
    """Common classifier confusions on the digits of an old engraving (number of a multi-measure
    rest): "8" read as "3" (two holes), "2" read as "7" (horizontal stroke at the bottom), and
    the reverse."""
    from .features import n_holes
    if mask is None or mask.size == 0:
        return lab
    m = (mask > 0).astype(np.uint8)
    h, w = m.shape
    holes = n_holes(m)
    if lab in ("3", "5", "6", "9", "0") and holes == 2:
        # two holes of similar size: an 8; an extra small hole (loop of a 6 or a 9 closed by the ink): the
        # read digit stays
        cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        areas = sorted(cv2.contourArea(c) for c, hh in zip(cs, hier[0]) if hh[3] >= 0) if hier is not None else []
        if len(areas) < 2 or areas[0] >= 0.65 * areas[-1] or lab in ("3", "0"):
            return "8"
        return lab
    if lab == "5" and holes == 1 and h >= 6:
        # bold "5" whose belly closes: the top bar, straight and full width, distinguishes it from a 6
        # (rounded top)
        nb = max(1, int(round(0.15 * h)))
        if m[:nb].any(axis=0).mean() >= 0.85:
            return "5"
    if lab == "8" and holes == 0:
        return "3"
    if lab in ("3", "5", "8") and holes == 1:
        cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        inner = [c for c, hh in zip(cs, hier[0]) if hh[3] >= 0] if hier is not None else []
        if inner:
            mo = cv2.moments(inner[0])
            if mo["m00"] > 0:
                cy = mo["m01"] / mo["m00"] / h
                if cy > 0.55:
                    return "6"
                if cy < 0.45:
                    return "9"
    if lab in ("7", "2") and holes == 0 and h >= 6:
        nb = max(1, int(round(0.18 * h)))
        bottom = m[h - nb:].any(axis=0).mean()
        if lab == "7" and bottom >= 0.6:
            return "2"
        if lab == "2" and bottom <= 0.35:
            return "7"
    return lab


def _digit_by_topology(clf, sub: np.ndarray, f: np.ndarray):
    """Digit of a giant time signature: the number and position of the holes (6, 8, 9, 0…)
    restrict the candidates, the classifier decides among them."""
    from .features import n_holes
    holes = n_holes(sub)
    # 0 holes: also "4" (old engraving: the inside of the 4 filled by the ink)
    allowed = {0: ["1", "2", "3", "4", "5", "7"], 2: ["8"]}.get(holes)
    if holes == 1:
        cs, hier = cv2.findContours(sub.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        inner = [c for c, hh in zip(cs, hier[0]) if hh[3] >= 0]
        cy = 0.5
        if inner:
            mo = cv2.moments(inner[0])
            if mo["m00"] > 0:
                cy = mo["m01"] / mo["m00"] / sub.shape[0]
        allowed = ["9"] if cy < 0.42 else ["6"] if cy > 0.58 else ["0", "4"]
    if allowed is None:
        return None
    if len(allowed) == 1:
        return int(allowed[0])
    idx = [i for i, l in enumerate(clf.labels) if l in {"ts_" + a for a in allowed}]
    sel = np.isin(clf.y, idx)
    if not sel.any():
        return None
    X = clf.X[sel]
    dist = np.sqrt(((X - f[None, :]) ** 2).sum(axis=1))
    k = np.argsort(dist)[:5]
    votes: dict = {}
    for j in k:
        lab_ = clf.labels[int(clf.y[sel][j])]
        votes[lab_] = votes.get(lab_, 0) + 1.0 / (dist[j] + 1e-3)
    return int(max(votes, key=votes.get)[3:])


def large_time_signatures(binary: np.ndarray, removed: np.ndarray, ps: PageStaves):
    """Giant time signatures (full scores: one time signature over several staves, between the
    lines). The digits are read with the classifier at their own scale, then erased from the
    image. Returns [(x0, x1, y0, y1, (beats, unit))]."""
    clf = active_classifier()
    d = ps.space
    if clf is None or not ps.staves:
        return []
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(removed), connectivity=8)
    out = []
    for i in range(1, n):
        x, y, w, h, a = stats[i]
        if h < 11 * d or w < 1.2 * d or h < 1.6 * w or w > 9 * d:
            continue
        m = (lab[y:y + h, x:x + w] == i).astype(np.uint8)
        fill = m.mean()
        if not (0.2 <= fill <= 0.75):
            continue
        if _through_vertical(binary, m, x, y, d):
            continue  # barline (with text welded to it) crossing the staves: not a time signature
        cx_ = x + w / 2
        x0s = [st.x0 for st in ps.staves if st.x0 - d <= cx_ <= st.x1 and
               float(st.top(cx_)) - 4 * d <= y + h and float(st.bottom(cx_)) + 4 * d >= y]
        if x0s and cx_ < min(x0s) + 3.0 * d:
            continue  # brace or bracket at the start of the system, not a time signature
        # two digits one above the other: cut at the narrowest row near the middle
        rows = m.sum(axis=1)
        lo, hi = int(0.4 * h), int(0.6 * h)
        cut = lo + int(np.argmin(rows[lo:hi]))
        digits = []
        widths = [np.count_nonzero(m[:cut].any(axis=0)), np.count_nonzero(m[cut:].any(axis=0))]
        if min(widths) < 0.6 * max(widths):
            continue
        for part in (m[:cut], m[cut:]):
            ys = np.nonzero(part.any(axis=1))[0]
            xs = np.nonzero(part.any(axis=0))[0]
            if len(ys) < 3 or len(xs) < 3:
                digits = []
                break
            sub = part[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
            dh = sub.shape[0]
            if not (0.12 <= sub.shape[1] / dh <= 1.1):
                digits = []
                break
            if sub.shape[1] / dh < 0.55:  # narrow digits (condensed font): widened
                sub = (cv2.resize(sub * 255, (max(3, int(0.72 * dh)), dh), interpolation=cv2.INTER_LINEAR) > 127)
                sub = sub.astype(np.uint8)
            f = component_features(sub, dh / 2.0, 8.0 if not digits else 4.0, 4.0 if not digits else 0.0)
            dg = _digit_by_topology(clf, sub, f)
            if dg is None:
                digits = []
                break
            digits.append(dg)
        if len(digits) != 2 or digits[1] not in (1, 2, 4, 8, 16, 32) or digits[0] == 0:
            continue
        out.append([x, x + w, y, y + h, (digits[0], digits[1])])
        removed[y:y + h, x:x + w][m > 0] = 0
        binary[y:y + h, x:x + w][m > 0] = 0
    # same x = same time signature (an isolated reading error is corrected by the vote)
    for t in out:
        same = [u[4] for u in out if abs(u[0] - t[0]) < 2 * d]
        t[4] = max(set(same), key=same.count)
    return [tuple(t) for t in out]


def _through_vertical(binary: np.ndarray, m: np.ndarray, x: int, y: int, d: float) -> bool:
    """A column of the component continues as a solid vertical stroke well beyond it, above and
    below (in the image with its staff lines): barline or system bracket crossing the staves, not
    a giant time signature, which stands alone between the lines."""
    H, W = binary.shape
    h = m.shape[0]
    for c in range(m.shape[1]):
        ys = np.nonzero(m[:, c])[0]
        if len(ys) < 0.3 * h:
            continue
        xx = x + c
        col = binary[:, max(0, xx - 2):min(W, xx + 3)].any(axis=1)   # slightly slanted stroke (scan)
        gap = max(2, int(0.3 * d))   # small breaks of a scanned stroke are bridged
        up = y + int(ys[0])
        while up > 0 and col[max(0, up - gap):up].any():
            up -= 1
        dn = y + int(ys[-1])
        while dn < H - 1 and col[dn + 1:dn + 1 + gap].any():
            dn += 1
        if (y + int(ys[0])) - up >= 2 * d and dn - (y + int(ys[-1])) >= 2 * d:
            return True
    return False


TUPLET_NORMAL = {2: 3, 3: 2, 4: 3, 5: 4, 6: 4, 7: 4, 9: 8, 10: 8, 11: 8, 12: 8, 13: 8, 15: 8}


def tuplet_window(evx, cx: float, n: int, d: float):
    """Notes covered by a tuplet digit centred at cx: sequence of consecutive events whose
    written duration is n times the smallest value (eighth-note triplet: 3 eighths, or quarter
    + eighth…), centred under the digit."""
    from ..model import TYPE_QUARTERS
    from fractions import Fraction
    if not evx:
        return None
    xs = [x for x, _ in evx]
    i0 = min(range(len(xs)), key=lambda i: abs(xs[i] - cx))
    best = None
    for a in range(max(0, i0 - 2 * n), i0 + 1):
        for b in range(i0, min(len(evx), a + 2 * n)):
            win = [ev for _, ev in evx[a:b + 1]]
            if any(ev.measure_rest or ev.grace for ev in win):
                continue
            durs = [TYPE_QUARTERS.get(ev.duration_type, Fraction(1)) * (2 - Fraction(1, 2 ** ev.dots)) for ev in win]
            base = min(TYPE_QUARTERS.get(ev.duration_type, Fraction(1)) for ev in win)
            if sum(durs) != n * base:
                continue
            mid = (evx[a][0] + evx[b][0]) / 2
            if abs(mid - cx) > 1.6 * d + 0.5 * (evx[b][0] - evx[a][0]) * 0.3:
                continue
            score = abs(mid - cx)
            if best is None or score < best[0]:
                best = (score, win)
    return best[1] if best else None


# SMuFL tuplet digits (tuplet0…9)
_TUP_DIGITS = {0xE880 + k: k for k in range(10)}


def text_tuplets(results, music_chars, space: float) -> int:
    """Digital PDF (SMuFL font): the tuplet digits are in the text layer. The tuplet is applied
    to the notes located under the digit."""
    chars = [c for c in (music_chars or []) if len(c.char) == 1 and ord(c.char) in _TUP_DIGITS]
    if not chars or not results:
        return 0
    d = space
    n = 0
    groups = []
    for c in sorted(chars, key=lambda c: (round(c.oy / d), c.ox)):
        if groups and abs(groups[-1][-1].oy - c.oy) < 0.5 * d and c.ox - groups[-1][-1].x1 < 0.3 * d:
            groups[-1].append(c)
        else:
            groups.append([c])
    for g in groups:
        num = int("".join(str(_TUP_DIGITS[ord(c.char)]) for c in g))
        if num < 2:
            continue
        cx = (g[0].x0 + g[-1].x1) / 2
        cy = g[0].oy
        # vertically closest staff, covering cx
        best = None
        for r in results:
            st = r.staff
            if not (st.x0 - d <= cx <= st.x1 + d):
                continue
            mid = (float(st.top(cx)) + float(st.bottom(cx))) / 2
            dist = abs(mid - cy)
            if best is None or dist < best[0]:
                best = (dist, r)
        if best is None or best[0] > 9 * d:
            continue
        r = best[1]
        evx = sorted([(x, e) for x, e in r.events if not e.measure_rest], key=lambda t: t[0])
        win = tuplet_window(evx, cx, num, d)
        if win:
            normal = TUPLET_NORMAL.get(num, 2)
            for e in win:
                e.tuplet = (num, normal)
            n += 1
    return n


def band_splits(removed: np.ndarray, staves) -> list[float]:
    """Boundary between two neighbouring staves: the least inked horizontal row between them (not
    the middle: in a tight engraving, the high notes of a staff go beyond the middle, with
    their ledger lines)."""
    out = []
    H, W = removed.shape
    for a, b in zip(staves, staves[1:]):
        x0, x1 = max(0, int(max(a.x0, b.x0))), min(W, int(min(a.x1, b.x1)))
        xm = (a.x0 + a.x1) / 2
        abot, btop = float(a.bottom(xm)), float(b.top(xm))
        mid = (abot + btop) / 2
        d = (a.space + b.space) / 2
        lo, hi = int(abot + 1.0 * d), int(btop - 1.0 * d)
        if x1 - x0 < 4 * d or hi - lo < 3 or lo < 0 or hi > H:
            out.append(mid)
            continue
        prof = removed[lo:hi, x0:x1].sum(axis=1).astype(float)
        k = max(0, min(int(0.25 * d), (len(prof) - 1) // 2))  # kernel shorter than the profile
        if k:
            prof = np.convolve(prof, np.ones(2 * k + 1) / (2 * k + 1), mode="same")
        # slight preference for the middle at equal ink
        ys = np.arange(lo, hi)
        cost = prof + 0.02 * (x1 - x0) * np.abs(ys - mid) / max(1.0, (hi - lo) / 2)
        out.append(float(ys[int(np.argmin(cost))]))
    return out


def assign_gap_components(removed: np.ndarray, staves, splits):
    """Assignment of the symbols located between two neighbouring staves: each connected
    component (head, ledger lines and stem together) goes to the staff it touches, otherwise
    to the closest one. In a tight full score, the high notes of a staff go, with their
    ledger lines, up to just under the staff above: a straight boundary cut them. Returns
    (labels, owner per label and per pair); a component touching both staves keeps the
    straight boundary (owner -1)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(np.ascontiguousarray(removed.astype(np.uint8)),
                                                         connectivity=8)
    owners = []
    dd = float(np.median([st.space for st in staves])) if staves else 16.0
    lg = (stats[:, 3] <= 0.35 * dd) & (stats[:, 2] >= 0.6 * dd) & (stats[:, 2] <= 2.2 * dd)
    lg[0] = False
    ledg_x0, ledg_y0 = stats[lg, 0], stats[lg, 1]
    ledg_x1, ledg_y1 = stats[lg, 0] + stats[lg, 2], stats[lg, 1] + stats[lg, 3]
    for k, (a, b) in enumerate(zip(staves, staves[1:])):
        xm = (a.x0 + a.x1) / 2
        abot, btop = float(a.bottom(xm)), float(b.top(xm))
        d = (a.space + b.space) / 2
        own = np.full(n, -2, np.int8)  # -2: outside the gap
        y0s, y1s = stats[:, 1], stats[:, 1] + stats[:, 3]
        inside = (y1s > abot + 0.2 * d) & (y0s < btop - 0.2 * d)
        inside[0] = False
        for i in np.nonzero(inside)[0]:
            y0, y1 = y0s[i], y1s[i]
            near_a = y0 <= abot + 0.3 * d
            near_b = y1 >= btop - 0.3 * d
            cy = (y0 + y1) / 2
            if near_a and near_b:
                # small sign filling a narrow gap (grace note between two staves): to the staff its centre is
                # closest to
                if stats[i, 3] < 3.5 * d and stats[i, 2] < 2.5 * d and abs(cy - (abot + btop) / 2) > 0.3 * d:
                    own[i] = 1 if cy > (abot + btop) / 2 else 0
                else:
                    own[i] = -1
            elif near_a:
                # grace note whose flag alone goes up to just under the staff above: it belongs to the staff
                # below if its centre is closer to it
                own[i] = 1 if (btop - y1 < 3.0 * d and btop - cy < cy - abot - 0.5 * d
                               and stats[i, 3] < 3.5 * d) else 0
            elif near_b:
                own[i] = 0 if (y0 - abot < 3.0 * d and cy - abot < btop - cy - 0.5 * d
                               and stats[i, 3] < 3.5 * d) else 1
            else:
                ga, gb = y0 - abot, btop - y1
                x0_, x1_ = stats[i, 0], stats[i, 0] + stats[i, 2]
                # a ledger line between the sign and a staff attaches it to that staff
                lb = np.any((ledg_y0 >= y1 - 0.3 * d) & (ledg_y0 < btop) & (ledg_x1 > x0_ - 0.3 * d)
                            & (ledg_x0 < x1_ + 0.3 * d))
                la = np.any((ledg_y1 <= y0 + 0.3 * d) & (ledg_y1 > abot) & (ledg_x1 > x0_ - 0.3 * d)
                            & (ledg_x0 < x1_ + 0.3 * d))
                if lb and not la:
                    own[i] = 1
                elif la and not lb:
                    own[i] = 0
                else:
                    own[i] = 0 if ga < gb - 0.2 * d else 1 if gb < ga - 0.2 * d else \
                        (0 if (y0 + y1) / 2 < splits[k] else 1)
        owners.append(own)
    return lab, owners


LOWRES_GRAY: list = [None]  # grey image of the current page, if low resolution


def synthetic_result(st: Staff, bars) -> StaffResult:
    """Staff of a system that is not re-read (systems corrected by hand: system unchanged, its
    measures are put back after the reading): one whole-measure rest per measure, at the place of
    the measures already read. bars: [[x, width, number of measures]] (several measures: multi-
    measure rest)."""
    r = StaffResult(staff=st)
    r._synthetic = True
    r.header_end = float(bars[0][0])
    r.barlines = [(float(x + w), "regular") for x, w, _n in bars[:-1]]
    for x, w, n in bars:
        e = Event(kind="rest", duration_type="whole", measure_rest=True)
        if n > 1:
            e.multi_rest = int(n)
        r.events.append((float(x + w / 2), e))
    return r


def read_page(binary: np.ndarray, removed: np.ndarray, ps: PageStaves, page_index: int,
              expected_keys: Optional[dict] = None, skip: Optional[dict] = None) -> list[StaffResult]:
    """skip: {staff index: bars} staves not read (synthetic_result)."""
    skip = skip or {}
    results = []
    binary = binary.copy()
    removed = removed.copy()
    remove_frames(binary, removed, ps.space)
    big_ts = large_time_signatures(binary, removed, ps)
    staves = ps.staves
    H = binary.shape[0]
    splits = band_splits(removed, staves)
    use_owners = len(staves) > 1
    if use_owners:
        lab_all, owners = assign_gap_components(removed, staves, splits)
    readers = []
    from ..page_progress import report as _prog
    for i, st in enumerate(staves):
        _prog(0.2 + 0.65 * i / max(1, len(staves)), f"symboles, portée {i + 1}/{len(staves)}")
        xm = (st.x0 + st.x1) / 2
        top, bot = float(st.top(xm)), float(st.bottom(xm))
        d = st.space
        mg = 6.0
        y_lo = int(max(0, top - mg * d))
        y_hi = int(min(H, bot + mg * d))
        if i > 0:
            y_lo = int(max(y_lo, splits[i - 1]))
            if use_owners:
                pb = float(staves[i - 1].bottom(xm))
                y_lo = int(max(0, min(y_lo, pb + 0.2 * d)))
        if i + 1 < len(staves):
            y_hi = int(min(y_hi, splits[i]))
            if use_owners:
                nt = float(staves[i + 1].top(xm))
                y_hi = int(min(H, max(y_hi, nt - 0.2 * d)))
        ek = (expected_keys or {}).get(i)
        if i in skip:
            results.append(synthetic_result(st, skip[i]))   # system not re-read
            continue
        if y_hi - y_lo < 5 * d or st.x1 - st.x0 < 8 * d:
            results.append(StaffResult(staff=st))  # staff truncated at the page edge
            continue
        reader = StaffReader(removed, binary, st, y_lo, y_hi, page_index, ek)
        if use_owners:
            # symbols of the gap assigned to the neighbouring staff: erased; those touching both staves keep
            # the straight boundary
            L = lab_all[y_lo:y_hi, reader.x_lo:reader.x_hi]
            yy = np.arange(y_lo, y_hi)[:, None]
            outside = np.zeros(L.shape, bool)
            if i > 0:
                own = owners[i - 1]
                o = own[L]
                outside |= (o == 0) | ((o == -1) & (yy < splits[i - 1]))
            if i + 1 < len(staves):
                own = owners[i]
                o = own[L]
                outside |= (o == 1) | ((o == -1) & (yy > splits[i]))
            # without a component (white or staff lines): straight boundary for image B
            band_out = np.zeros(L.shape, bool)
            if i > 0:
                band_out |= yy < splits[i - 1]
            if i + 1 < len(staves):
                band_out |= yy > splits[i]
            reader.R[outside] = 0
            reader.B = reader.B.copy()
            reader.B[outside | (band_out & (L == 0))] = 0
        reader.classify_components()
        reader.analyse_structure()
        readers.append((len(results), reader))
        results.append(None)
    # head templates learned on the page (publisher's font, scan thickness): doubtful heads retyped (filled /
    # open), missed half notes looked for
    tpl = page_head_templates([r for _, r in readers])
    for j, (k, reader) in enumerate(readers):
        _prog(0.85 + 0.06 * j / max(1, len(readers)), "rythme")
        if tpl is not None:
            reader.apply_page_templates(tpl)
        results[k] = reader.assemble()
    if big_ts:
        _apply_large_ts(results, big_ts, ps)
    _system_start_barlines(results, ps)
    if _os_env("PS_DBGBARS"):
        for r in results:
            print("BARS0", r.staff.system, int(r.staff.top(r.staff.x0)), int(r.staff.x0), int(r.header_end), [int(x) for x, _ in r.barlines])
    _system_barlines(results, ps)
    if _os_env("PS_DBGBARS"):
        for r in results:
            print("BARS1", r.staff.system, int(r.staff.top(r.staff.x0)), [int(x) for x, _ in r.barlines])
    for k, r in enumerate(results):
        if getattr(r, "_synthetic", False):
            # (barlines of the system not re-read: as they were, whatever the page-wide checks)
            results[k] = synthetic_result(r.staff, skip[k])
    for r in results:
        if r.staff.n_lines == 1 and r.clef is None:
            r.clef = Clef("percussion", 2)
    return results


TPL_W, TPL_H = 24, 20


def _head_crop(R: np.ndarray, h, d: float):
    """Normalised thumbnail (TPL_W × TPL_H) around a head: 1.5 × 1.2 staff space."""
    H, W = R.shape
    hw, hh = 0.75 * d, 0.6 * d
    x0, x1 = int(round(h.cx - hw)), int(round(h.cx + hw))
    y0, y1 = int(round(h.cy - hh)), int(round(h.cy + hh))
    if x0 < 0 or y0 < 0 or x1 > W or y1 > H or x1 - x0 < 6 or y1 - y0 < 5:
        return None
    c = R[y0:y1, x0:x1].astype(np.float32)
    return cv2.resize(c, (TPL_W, TPL_H), interpolation=cv2.INTER_AREA)


def page_head_templates(readers):
    """Average templates of filled and open heads learned on the page, from the safest heads
    (well-filled black heads, open heads with a closed ring), stem removed. None if there are
    not enough examples."""
    filled, hollow = [], []
    for r in readers:
        d = r.d
        for h in r.heads:
            if h.stem is None or getattr(h, "shape", "") or getattr(h, "small", False):
                continue
            c = _head_crop(r.R, h, d)
            if c is None:
                continue
            # the stem (full column on the edge) blurs the template: it is removed
            col = c.mean(axis=0)
            c = c.copy()
            c[:, col > 0.85] = 0
            mid = c[TPL_H // 2 - 2:TPL_H // 2 + 2, TPL_W // 2 - 3:TPL_W // 2 + 3].mean()
            if h.filled and mid > 0.9:
                filled.append(c)
            elif not h.filled and mid < 0.25:
                hollow.append(c)
    if len(filled) < 8 or len(hollow) < 3:
        return None
    return np.mean(filled, axis=0), np.mean(hollow, axis=0), len(filled), len(hollow)


def _tpl_corr(a, b) -> float:
    a = a - a.mean()
    b = b - b.mean()
    n = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum() / n) if n > 1e-6 else 0.0


def _system_start_barlines(results, ps: PageStaves) -> None:
    """Barlines impossible at the start of a line: the stroke opening the system (brace, bracket,
    to the left of the clef) and any vertical stroke read in the clef or the key signature
    (stem of an old-engraving flat). For the key signature, the rightmost header end of the
    staves of the system is authoritative: the key signatures are aligned there. Repeat
    barlines (start of a repeat after the key signature) are kept."""
    d = ps.space
    by_sys: dict = {}
    for r in results:
        by_sys.setdefault(r.staff.system, []).append(r)
    for rs in by_sys.values():
        # staff whose start was seen too far right (pale lines of a scan): its header end does not count (it
        # erased the first barlines of the whole system)
        x0m = float(np.median([r.staff.x0 for r in rs]))
        ok_ = [r for r in rs if r.staff.x0 <= x0m + 3 * d] or rs
        head = max((r.header_end or 0.0) for r in ok_)
        for r in rs:
            x0 = r.staff.x0
            r.barlines = [(x, t) for x, t in r.barlines
                          if t != "regular" or (x > x0 + 1.5 * d and (head == 0 or x > head - 0.5 * d))]
            if head:
                # thick line joining the staves at the start of the system, read as a heavy barline on a
                # staff without a clef (start of the staff seen too far left: brace)
                r.barlines = [(x, t) for x, t in r.barlines if t != "heavy" or x > head - 0.5 * d]


def _system_barlines(results, ps: PageStaves) -> None:
    """In a system of several staves (full score), barlines are common: a barline seen on most
    staves is added where it was missed, a barline isolated on a single staff is removed."""
    d = ps.space
    by_sys: dict = {}
    for r in results:
        by_sys.setdefault(r.staff.system, []).append(r)
    for rs in by_sys.values():
        n = len(rs)
        if n < 3:
            continue
        xs = sorted((x, k) for k, r in enumerate(rs) for x, _ in r.barlines)
        clusters: list[list] = []
        for x, k in xs:
            if clusters and x - clusters[-1][-1][0] <= 0.8 * d:
                clusters[-1].append((x, k))
            else:
                clusters.append([(x, k)])
        # "system" that is not one (separate part whose staves touch: ledger lines, slurs): its barlines
        # almost never align
        shared = sum(1 for cl in clusters if len({k for _, k in cl}) >= 2)
        if clusters and shared < 0.3 * len(clusters):
            continue
        for cl in clusters:
            staves_ = {k for _, k in cl}
            xm = float(np.median([x for x, _ in cl]))
            if len(staves_) >= max(2, 0.5 * n):
                for k, r in enumerate(rs):
                    if k in staves_ or not (r.staff.x0 + 2 * d < xm <= r.staff.x1 + 0.5 * d):
                        continue
                    if xm <= r.header_end:
                        continue
                    # no note on the added barline — except a "note" whose stem is the barline itself and
                    # whose "head" is a letter touching it outside the staff ("p" of a dynamic stuck to the
                    # barline, scan)
                    near = [(ex, e) for ex, e in r.events if abs(ex - xm) < 0.6 * d]
                    if near and len(staves_) >= 0.75 * n:
                        # barline seen on almost every staff: a "note" read exactly on it has the barline as
                        # its stem (accent, text letter touching it); the notes beside it stay
                        on_ = {id(e) for ex, e in near if abs(ex - xm) < 0.35 * d and not e.is_rest}
                        r.events = [it for it in r.events if id(it[1]) not in on_]
                        near = []
                    if near:
                        xs_ = (r.staff.x0 + r.staff.x1) / 2
                        top_, bot_ = float(r.staff.top(xs_)), float(r.staff.bottom(xs_))
                        fake = [(ex, e) for ex, e in near if not e.is_rest and e.bbox is not None
                                and (e.bbox.y > bot_ + 1.0 * d or e.bbox.y + e.bbox.h < top_ - 1.0 * d)
                                and abs(ex - xm) < 0.35 * d]
                        if len(fake) != len(near):
                            continue
                        fake_ids = {id(e) for _, e in fake}
                        r.events = [it for it in r.events if id(it[1]) not in fake_ids]
                    r.barlines.append((xm, "regular"))
                    r.barlines.sort(key=lambda b: b[0])
            elif (len(staves_) == 1 and n >= 4) or (n >= 8 and len(staves_) <= 0.25 * n):
                # barline seen on only one or a few staves of a large system: stem, repeat bracket… (real
                # barlines cross almost all staves)
                for k in staves_:
                    rs[k].barlines = [(x, t) for x, t in rs[k].barlines if abs(x - xm) > 0.8 * d or t != "regular"]


def _apply_large_ts(results, big_ts, ps: PageStaves) -> None:
    """A giant time signature applies to all staves of its system."""
    d = ps.space
    for x0, x1, y0, y1, ts in big_ts:
        sys_ids = {st.system for st in ps.staves
                   if float(st.top(x0)) - 6 * d <= (y0 + y1) / 2 <= float(st.bottom(x0)) + 30 * d
                   and st.x0 - d <= x0 <= st.x1}
        # the system one of whose staves covers the time signature
        hit = [st.system for st in ps.staves if st.x0 - d <= x0 <= st.x1
               and float(st.top(x0)) - 2 * d <= y1 and float(st.bottom(x0)) + 2 * d >= y0]
        if hit:
            sys_ids = {hit[0]}
        for r in results:
            if r.staff.system not in sys_ids:
                continue
            # pieces of the giant digit spilling onto the staff: false rests, false notes
            def _inside(e):
                b = e.bbox
                if b is None or b.w <= 0 or b.h <= 0:
                    return False
                ix = min(b.x + b.w, x1) - max(b.x, x0)
                iy = min(b.y + b.h, y1) - max(b.y, y0)
                return ix > 0 and iy > 0 and ix * iy >= 0.5 * b.w * b.h
            r.events = [(x, e) for x, e in r.events if not _inside(e)]
            first_x = min((x for x, _ in r.events), default=r.staff.x1)
            # a time signature in the middle of the line (staff of rests only, missed) is a time change, not
            # the header: the barlines before it are kept
            at_start = x0 <= r.staff.x0 + 15 * d
            if x1 <= first_x + 0.5 * d and at_start:
                if r.time is None or r.time != ts:
                    r.time = ts
                r.header_end = max(r.header_end, float(x1))
                r.time_changes = [(tx, t) for tx, t in r.time_changes if not (x0 - 2 * d <= tx <= x1 + 2 * d)]
            elif not any(abs(tx - x0) < 2 * d for tx, _ in r.time_changes):
                r.time_changes.append((float(x0), ts))
                r.time_changes.sort(key=lambda t: t[0])


# SMuFL time signature digits (timeSig0…9), common time (C) and alla breve
_TS_DIGITS = {0xE080 + k: k for k in range(10)}
_TS_COMMON, _TS_CUT = 0xE08A, 0xE08B


def text_time_signatures(results: list[StaffResult], music_chars, space: float) -> int:
    """Digital PDF engraved with a SMuFL font (recent Dorico, MuseScore, Finale…): the time
    signatures are characters of the text layer. They replace the image reading, less
    reliable (touching digits, unusual font), and the false notes read on the digits are
    removed. Returns the number of time signatures."""
    chars = [c for c in (music_chars or []) if len(c.char) == 1 and
             (ord(c.char) in _TS_DIGITS or ord(c.char) in (_TS_COMMON, _TS_CUT))]
    if not chars or not results:
        return 0
    d = space
    n = 0
    for res in results:
        st = res.staff
        groups: list[list] = []
        for c in sorted(chars, key=lambda c: c.ox):
            xm = (c.x0 + c.x1) / 2
            top, bot = float(st.top(xm)), float(st.bottom(xm))
            if not (top - 0.6 * d <= c.oy <= bot + 0.6 * d) or not (st.x0 - d <= xm <= st.x1 + d):
                continue
            if groups and c.ox - max(g.x1 for g in groups[-1]) < 0.4 * d:
                groups[-1].append(c)
            else:
                groups.append([c])
        for g in groups:
            x0, x1 = min(c.x0 for c in g), max(c.x1 for c in g)
            xm = (x0 + x1) / 2
            mid = (float(st.top(xm)) + float(st.bottom(xm))) / 2
            t = None
            if any(ord(c.char) == _TS_COMMON for c in g):
                t = (4, 4)
            elif any(ord(c.char) == _TS_CUT for c in g):
                t = (2, 2)
            else:
                rows = {}
                for c in g:
                    rows.setdefault(c.oy < mid, []).append(c)
                if True in rows and False in rows:
                    num = int("".join(str(_TS_DIGITS[ord(c.char)]) for c in sorted(rows[True], key=lambda c: c.ox)))
                    den = int("".join(str(_TS_DIGITS[ord(c.char)]) for c in sorted(rows[False], key=lambda c: c.ox)))
                    if 1 <= num <= 99 and den in (1, 2, 4, 8, 16, 32, 64):
                        t = (num, den)
            if t is None:
                continue
            n += 1
            # false notes / rests read on the digits
            res.events = [(x, e) for (x, e) in res.events
                          if not (x0 - 0.3 * d <= x <= x1 + 0.3 * d and not e.measure_rest)]
            first_ev = min((x for x, _ in res.events), default=st.x1)
            in_header = xm < first_ev and not any(bx < xm - 0.5 * d for bx, _ in res.barlines
                                                    if bx > st.x0 + 2 * d)
            if in_header:
                res.time = t
                res.header_end = max(res.header_end, x1)
                res.time_changes = [(x, tt) for (x, tt) in res.time_changes if abs(x - xm) > 2 * d]
            else:
                res.time_changes = [(x, tt) for (x, tt) in res.time_changes if abs(x - xm) > 2 * d]
                res.time_changes.append((x0, t))
                res.time_changes.sort(key=lambda p: p[0])
    return n


def column_time_signatures(results: list, removed: np.ndarray, gray, ps) -> int:
    """Time signature changes in the middle of a system whose two digits touch (heavy ink, tall
    font: "6/4" in one piece, read as a "1" or a sharp, and whose vertical stroke of the "4"
    passed for a barline). Located by their place — just after the same barline, on most
    staves of the system, a sign covering the whole height of the staff — then read digit by
    digit by the OCR (top half, bottom half), by vote over several staves. Returns the number
    of time signatures added."""
    from fractions import Fraction
    if not results or gray is None or gray.shape[:2] != removed.shape[:2]:
        return 0
    try:
        from .text import ocr_available, _ocr_engine
        if not ocr_available():
            return 0
        eng = _ocr_engine[0]
    except Exception:  # noqa: BLE001
        return 0
    H, W = removed.shape[:2]
    by_sys: dict = {}
    for r in results:
        if getattr(r.staff, "n_lines", 5) == 5:
            by_sys.setdefault(r.staff.system, []).append(r)
    added = 0
    for rs in by_sys.values():
        if len(rs) < 2:
            continue
        bars = sorted({float(x) for r in rs for x, _t in r.barlines})
        cols: list = []
        for bx in bars:
            if any(abs(bx - c) < 1.5 * ps.space for c in cols):
                continue
            cols.append(bx)
        for bx in cols:
            hits = []
            for r in rs:
                st = r.staff
                d = st.space
                if bx < st.x0 + 6 * d or bx > st.x1 - 3 * d:
                    continue
                top, bot = float(st.top(bx)), float(st.bottom(bx))
                ya, yb = int(max(0, top - 1.0 * d)), int(min(H, bot + 1.0 * d))
                xa, xb = int(max(0, bx - 0.6 * d)), int(min(W, bx + 3.2 * d))
                sub = np.ascontiguousarray(removed[ya:yb, xa:xb].astype(np.uint8))
                if sub.size == 0:
                    continue
                n, _lab, stats, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
                best = None
                for i in range(1, n):
                    x, y, w, h, a = stats[i]
                    gx0, gy0 = xa + x, ya + y
                    if not (3.2 * d <= h <= 4.8 * d and 0.8 * d <= w <= 2.6 * d):
                        continue
                    if gx0 < bx + 0.15 * d or gx0 > bx + 2.2 * d:
                        continue
                    if abs(gy0 - top) > 0.8 * d or abs(gy0 + h - bot) > 0.8 * d:
                        continue
                    fill = a / float(w * h)
                    if not 0.2 <= fill <= 0.7:
                        continue
                    best = (gx0, gy0, w, h)
                    break
                if best is not None:
                    hits.append((r, best))
            if len(hits) < max(2, int(np.ceil(0.6 * len(rs)))):
                continue
            # time signature already read on most staves (separate digits, read by the classifier): nothing to
            # do (welded signs are the exception)
            have = [r for r in rs if any(bx - 0.5 * r.staff.space <= tx <= bx + 3.5 * r.staff.space
                                         for tx, _t in r.time_changes)]
            if len(have) >= 0.5 * len(rs):
                if os.environ.get("PS_DBGCOLTS"):
                    print("COLTS déjà lu", int(bx), len(have), len(rs), flush=True)
                continue
            # reading of the digits, top half and bottom half separately, on three images: the grey (with the
            # lines), the grey with the lines repainted, the black and white without the lines (the OCR reads
            # "五" for a "6" crossed by lines, "A" for a "6" whose curves were eaten by the line erasing); vote
            # per half over the staves
            vt: list = [{}, {}]
            for r, (gx0, gy0, w, h) in hits[:12]:
                st = r.staff
                d = st.space
                mid = float(st.pos_to_y(4, gx0 + w / 2))
                pad = int(0.4 * d)
                xa_, xb_ = int(max(0, gx0 - pad)), int(min(W, gx0 + w + pad))
                for half, (y0_, y1_) in enumerate(((gy0 - pad, mid), (mid, gy0 + h + pad))):
                    ya_, yb_ = int(max(0, y0_)), int(min(H, y1_))
                    if yb_ - ya_ < 6 or xb_ - xa_ < 4:
                        continue
                    g_ = np.ascontiguousarray(gray[ya_:yb_, xa_:xb_])
                    lm = np.zeros(g_.shape, np.uint8)
                    lt_ = max(1, int(round(getattr(st, "line_thickness", 2))))
                    for ly in st.line_ys(gx0 + w / 2):
                        y_ = int(round(ly)) - ya_
                        lm[max(0, y_ - lt_):max(0, min(lm.shape[0], y_ + lt_ + 1)), :] = 255
                    variants = [g_]
                    try:
                        variants.append(cv2.inpaint(g_, lm, 3, cv2.INPAINT_TELEA))
                    except Exception:  # noqa: BLE001
                        pass
                    bw = removed[ya_:yb_, xa_:xb_]
                    k_ = max(3, int(round(0.45 * d)))
                    bw = cv2.morphologyEx((bw > 0).astype(np.uint8), cv2.MORPH_CLOSE, np.ones((k_, 1), np.uint8))
                    variants.append((255 - 255 * bw).astype(np.uint8))
                    for crop in variants:
                        f_ = 48.0 / crop.shape[0]
                        crop = cv2.resize(crop, None, fx=f_, fy=f_, interpolation=cv2.INTER_CUBIC)
                        crop = cv2.copyMakeBorder(crop, 8, 8, 16, 16, cv2.BORDER_CONSTANT, value=255)
                        try:
                            o = eng(crop, use_det=False, use_cls=False, use_rec=True)
                            t = ((getattr(o, "txts", None) or ("",))[0] or "").strip()
                        except Exception:  # noqa: BLE001
                            t = ""
                        t = t.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
                        if t.isdigit() and 1 <= int(t) <= 32:
                            vt[half][int(t)] = vt[half].get(int(t), 0) + 1
            votes = {}
            if vt[0] and vt[1]:
                d_ = max(vt[1].items(), key=lambda kv: kv[1])
                tops = sorted(vt[0].items(), key=lambda kv: -kv[1])
                ok_d = d_[1] >= 2 and d_[1] > 1.5 * max([c for k, c in vt[1].items() if k != d_[0]] or [0])
                if ok_d and tops[0][1] >= 2:
                    if len(tops) == 1 or tops[0][1] > 1.5 * tops[1][1]:
                        votes[(tops[0][0], d_[0])] = tops[0][1]
                    elif tops[1][1] >= 2:
                        # two readings of the top digit ("6" or "8"): the one confirmed by the duration of the
                        # following measures (read notes, voice 1)
                        def fits(num):
                            want = Fraction(4 * num, d_[0])
                            k = 0
                            for r in rs:
                                nxt = min([x for x, _t in r.barlines if x > bx + 2.5 * r.staff.space]
                                          or [r.staff.x1])
                                evs = [e for x, e in r.events if bx < x < nxt and not e.grace
                                       and (e.voice or 1) == 1 and not e.measure_rest]
                                if evs and sum((e.quarters() for e in evs), Fraction(0)) == want:
                                    k += 1
                            return k
                        f0, f1 = fits(tops[0][0]), fits(tops[1][0])
                        if f0 != f1:
                            pick = tops[0] if f0 > f1 else tops[1]
                            votes[(pick[0], d_[0])] = pick[1]
            if os.environ.get("PS_DBGCOLTS"):
                print("COLTS", int(bx), len(hits), len(rs), vt, votes, flush=True)
            if not votes:
                continue
            ts, nv = max(votes.items(), key=lambda kv: kv[1])
            if nv < 2 or ts[1] not in (1, 2, 4, 8, 16) or not 2 <= ts[0] <= 32:
                continue
            for r in rs:
                d = r.staff.space
                hit = next((b for rr, b in hits if rr is r), None)
                x0 = float(hit[0]) if hit else bx + 0.3 * d
                x1 = float(hit[0] + hit[2]) if hit else bx + 2.0 * d
                # vertical stroke of the "4" taken for a barline, false signs read on the digits
                r.barlines = [(x, t) for x, t in r.barlines if not (x0 - 0.1 * d <= x <= x1 + 0.3 * d)]
                if hit:
                    r.events = [(x, e) for x, e in r.events if not (x0 - 0.2 * d <= x <= x1 + 0.2 * d)]
                r.time_changes = [(tx, t) for tx, t in r.time_changes if not (bx - 0.5 * d <= tx <= x1 + 1.0 * d)]
                r.time_changes.append((x0, ts))
                r.time_changes.sort(key=lambda t: t[0])
            added += 1
    return added
