"""Second reading of wrong measures by the HOMR staff reader.

HOMR (https://github.com/liebharc/homr, AGPL-3.0) reads a whole staff like a sentence: a
"transformer" network looks at the image of the staff and writes the sequence of notes
(duration, pitch, accidental) taking into account what it has already written. It reads
a single-voice staff very well; it does not know how to organise a full score.

PartiScan therefore keeps its structure (systems, parts, measures) and only asks HOMR for
the staff lines that contain a measure whose rhythm does not add up. Each line is cut out
(neighbouring staves erased), read by HOMR, and its measures are matched with those of
PartiScan when their number is the same. A wrong measure is replaced by HOMR's if the
latter fills the measure exactly.

The dynamics, articulations and slurs read by PartiScan (attached to the measure) are
kept; the replaced notes lose their articulations.
"""
from __future__ import annotations

import copy
import os
import re
import tempfile
from fractions import Fraction
from typing import Callable, Optional

import numpy as np

from .. import cpu
from . import silent_tuplets, two_voices

HERE = os.path.dirname(os.path.abspath(__file__))
ENABLED = [True]
ONLY = [False]  # experiment: all measures read by HOMR (to compare the two readers)
# "HOMR seul" engine (separate parts only): every staff line is taken as HOMR reads it, notes,
# rests, clefs and measure cut included, without PartiScan's safeguards nor its musical rules.
# PartiScan only gives the staves, the measure frames on the original and the markings (dynamics,
# texts). On a full score, the engine works as HOMR/PS.
PURE = [False]
CANCEL = [None]  # function () -> bool: reading stopped by the user, the lines not started yet are given up
_inference = [None, None]  # (Staff2Score, erreur)


def set_enabled(on: bool) -> None:
    ENABLED[0] = bool(on)


def models_present() -> bool:
    d = os.path.join(HERE, "homr", "transformer")
    try:
        names = os.listdir(d)
    except OSError:
        return False
    return any(n.startswith("encoder_") and n.endswith(".onnx") for n in names) and \
        any(n.startswith("decoder_") and n.endswith(".onnx") for n in names)


def set_only(on: bool) -> None:
    ONLY[0] = bool(on)


def set_pure(on: bool) -> None:
    PURE[0] = bool(on)


def pure_for(score) -> bool:
    """"HOMR seul" applies to this score: engine chosen and separate part (not a full score, nor
    the parts of a full score + parts project, which only serve to check the full score)."""
    kind = str(getattr(score, "kind", "") or "")
    return bool(PURE[0] and ONLY[0] and (kind == "part" or (not kind and len(score.parts) == 1))
                and not getattr(score, "_no_pure", False))


def available(force: bool = False) -> bool:
    if (not ENABLED[0] and not force) or os.environ.get("PS_NOHOMR") or not models_present():
        return False
    if _inference[0] is None and _inference[1] is None:
        try:
            _inference[0] = _new_model()
            _free.put(_inference[0])
        except Exception as ex:  # noqa: BLE001 — lecteur facultatif
            _inference[1] = ex
    return _inference[0] is not None


# ---------------------------------------------------------------- parallel readers
# HOMR's decoder writes the notes one by one: a single reader does not use several cores well. Several readers
# (one per thread, each with few compute threads) read different lines at the same time; ONNX Runtime releases
# the Python lock during computation. Readers kept from one re-read to the next (loading: ~1 s).
import queue as _queue  # noqa: E402
import threading as _threading  # noqa: E402

_free: "_queue.Queue" = _queue.Queue()
GPU_HOMR = [False]   # Preferences: HOMR on the graphics card (experimental, may be unstable)


def set_gpu_homr(on: bool) -> None:
    """Changes where HOMR computes (graphics card / processor): readers already loaded are
    forgotten, the next ones follow the setting."""
    on = bool(on)
    if on == GPU_HOMR[0]:
        return
    GPU_HOMR[0] = on
    with _models_lock:
        while True:
            try:
                _free.get_nowait()
            except _queue.Empty:
                break
        _n_models[0] = 0
        _inference[0] = None
        _inference[1] = None
_n_models = [0]
_models_lock = _threading.Lock()


def homr_workers(n_lines: int = 10 ** 6) -> int:
    """Lines read at the same time (PS_HOMR_WORKERS to force)."""
    v = os.environ.get("PS_HOMR_WORKERS")
    if v:
        try:
            return max(1, min(n_lines, int(v)))
        except ValueError:
            pass
    cores = cpu.threads()
    if BOOST[0]:
        # no more pages to read at the same time (last batch): the reading cores serve the HOMR readers
        return max(1, min(n_lines, 8, cores // 2 if cores >= 8 else 1))
    # HOMR writes a line symbol by symbol (small successive computations, which only use part of a core): more
    # lines read at the same time, one thread each
    return max(1, min(n_lines, 6, (3 * cores) // 8 if cores >= 8 else 1))


BOOST = [False]   # last batch: no more reading in parallel with the check


def _threads_per_model():
    v = os.environ.get("PS_HOMR_THREADS")
    if v:
        try:
            return max(1, int(v))
        except ValueError:
            pass
    k = homr_workers()
    if k <= 1:
        return None   # single reader: ONNX Runtime setting, as before
    cores = cpu.threads()
    return max(1, (cores // 2) // k)   # physical cores shared between the readers


def _new_model():
    from .homr.transformer.configs import Config
    from .homr.transformer.staff2score import Staff2Score
    cfg = Config()
    cfg.use_gpu_inference = False
    cfg.cpu_threads = _threads_per_model()
    if GPU_HOMR[0]:
        # experiment (Preferences): HOMR encoder and decoder on the graphics card
        cfg.allow_dml = True
        cfg.dml_decoder = True
    m = Staff2Score(cfg)
    with _models_lock:
        _n_models[0] += 1
    return m


def _take_model(limit: int):
    """Free reader, or a new one if fewer than "limit" already exist."""
    try:
        return _free.get_nowait()
    except _queue.Empty:
        pass
    with _models_lock:
        create = _n_models[0] < limit
    if create:
        try:
            return _new_model()
        except Exception:  # noqa: BLE001 — out of memory…: wait for a reader
            pass
    return _free.get()


_LIMIT = [1]  # readers allowed during the current re-read


def _predict(canvas):
    """Symbol sequence read by a free reader (image in the reader's format)."""
    model = _take_model(_LIMIT[0])
    try:
        return model.predict(canvas)
    finally:
        _free.put(model)


def _stop_if_cancelled() -> None:
    c = CANCEL[0]
    if c is not None and c():
        from ..page_progress import Cancelled
        raise Cancelled()


def _run_job(job):
    """job: ("line", image of the line) → read measures; ("grand", image of two staves) → symbols."""
    _stop_if_cancelled()
    if job[0] == "grand":
        return _predict(_canvas(job[1]))
    return _read_line(job[1])


def _predict_all(jobs: dict, progress=None, msg="", on_done=None, page_of=None) -> dict:
    """jobs: {n: (kind, image)} → {n: read measures or None}; parallel readings.
    on_done(n): called for each line read (page-by-page progress)."""
    out: dict = {}
    if not jobs:
        return out
    k = homr_workers(len(jobs))
    _LIMIT[0] = k

    def _done(n):
        if on_done is not None:
            try:
                on_done(n)
            except Exception:  # noqa: BLE001
                pass
    if k <= 1:
        for i, (n, job) in enumerate(sorted(jobs.items())):
            if progress:
                progress(i, len(jobs), msg)
            try:
                out[n] = _run_job(job)
            except Exception:  # noqa: BLE001 — an unreadable line does not stop the reading
                out[n] = None
            _stop_if_cancelled()
            _done(n)
        return out
    from concurrent.futures import ThreadPoolExecutor, as_completed
    with ThreadPoolExecutor(max_workers=k, thread_name_prefix="homr") as ex:
        # lines submitted in page order: the 1st page progresses and finishes first, instead of all pages of
        # the batch progressing together, slowly
        futs = {ex.submit(_run_job, jobs[n]): n for n in _job_order(jobs, page_of)}
        done = 0
        if progress:
            progress(0, len(jobs), msg)
        for f in as_completed(futs):
            try:
                out[futs[f]] = f.result()
            except Exception:  # noqa: BLE001
                out[futs[f]] = None
            done += 1
            _done(futs[f])
            if progress:
                progress(done, len(jobs), msg)
    _stop_if_cancelled()
    return out


def _job_order(jobs: dict, page_of=None) -> list:
    """Reading order of the lines: by pages, two pages at a time (their lines alternating), so
    that two thumbnails progress together; PS_HOMRPAGES=n for n pages at a time (1: one page
    after the other)."""
    order = sorted(jobs)
    if not page_of:
        return order
    try:
        k = max(1, int(os.environ.get("PS_HOMRPAGES", "2")))
    except ValueError:
        k = 2
    if k == 1:
        return order
    pages: dict = {}
    for n in order:
        pages.setdefault(page_of.get(n), []).append(n)
    keys = sorted(pages, key=lambda p: (p is None, p if p is not None else 0))
    queue = [list(pages[p]) for p in keys]
    active = [queue.pop(0) for _ in range(min(k, len(queue)))]
    out = []
    while active:
        for lst in list(active):
            out.append(lst.pop(0))
            if not lst:
                # page served: the next one takes its place
                i = active.index(lst)
                if queue:
                    active[i] = queue.pop(0)
                else:
                    active.pop(i)
    return out


# ---------------------------------------------------------------- staff image
MAX_H, MAX_W = 256, 1280


PALE_INK = 68              # median grey of the ink from which a line is a pale scan
WHITE_PAPER = 250          # median grey of its paper: on a grainy one, more contrast breaks the thin lines
PALE_LEVELS = (110, 190)   # greys that become black and white on a pale scan
_PALE_LUT = np.clip((np.arange(256) - PALE_LEVELS[0]) * 255.0 / (PALE_LEVELS[1] - PALE_LEVELS[0]), 0, 255).astype(np.uint8)


def _is_pale(img: np.ndarray) -> bool:
    """Grey scan whose ink is not black: HOMR takes the grey heads of the quarter notes for half notes."""
    import cv2
    level, _ = cv2.threshold(img, 0, 255, cv2.THRESH_OTSU)
    ink = img[img <= level]
    if not ink.size or ink.size == img.size:
        return False
    return float(np.median(ink)) >= PALE_INK and float(np.median(img[img > level])) >= WHITE_PAPER


def _canvas(img: np.ndarray) -> np.ndarray:
    """Staff rescaled into the reader's frame (256 x 1280), aligned left; ink made black on a pale scan."""
    import cv2
    h, w = img.shape[:2]
    if h / w > MAX_H / MAX_W:
        nw, nh = int(w / h * MAX_H), MAX_H
    else:
        nw, nh = MAX_W, int(h / w * MAX_W)
    nw, nh = max(1, nw), max(1, nh)
    small = cv2.resize(img, (nw, nh))
    out = np.full((MAX_H, MAX_W), 255, np.uint8)
    y = (MAX_H - nh) // 2
    out[y:y + nh, :nw] = small
    return _PALE_LUT[out] if _is_pale(img) else out


def _line_crop(gray, ms, ext, pg, staff=None, space=None, margin=3.5):
    """Image of a staff line (measures ms: (pi, mi, bbox)), ink of the neighbouring staves
    erased beyond the middle of the space separating them. The line starts at the start of
    the staff: HOMR must see the clef and the key signature. space: staff space, when the frames
    hold two staves."""
    d = space or max(4.0, sum(b.h for _, _, b in ms) / len(ms) / 4.0)
    y = min(b.y for _, _, b in ms)
    h = max(b.y + b.h for _, _, b in ms) - y
    x0 = max(0, int(min(b.x for _, _, b in ms) - 3 * d))
    if staff is not None and getattr(staff, "x0", None) is not None:
        sp = (staff.lines[-1] - staff.lines[0]) / 4.0 if len(getattr(staff, "lines", [])) >= 2 else d
        x0 = max(0, min(x0, int(staff.x0 - 0.5 * sp)))
    x1 = min(gray.shape[1], int(max(b.x + b.w for _, _, b in ms) + d))
    y0 = max(0, int(y - margin * d))
    y1 = min(gray.shape[0], int(y + h + margin * d))
    cy = y + h / 2
    up = [e[1] for k, e in ext.items() if k[0] == pg and (e[0] + e[1]) / 2 < cy - h / 2 and e[1] < cy]
    dn = [e[0] for k, e in ext.items() if k[0] == pg and (e[0] + e[1]) / 2 > cy + h / 2 and e[0] > cy]
    c = gray[y0:y1, x0:x1].copy()
    if up:
        lim0 = (max(up) + y) / 2
        c[:max(0, int(lim0) - y0)] = 255
    if dn:
        lim1 = (min(dn) + y + h) / 2
        if lim1 < y1:
            c[max(0, int(lim1) - y0):] = 255
    return c


def _syms_to_measures(syms):
    """HOMR symbol sequence (one staff) -> measures (list of Measure), or None."""
    from ..musicxml_import import load_musicxml
    from .homr.music_xml_generator import XmlGeneratorArguments, generate_xml, xml_to_string
    if not syms:
        return None
    xml = xml_to_string(generate_xml(XmlGeneratorArguments(False, None, None), [syms], ""))
    fd, path = tempfile.mkstemp(suffix=".musicxml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(xml)
        sc = load_musicxml(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if not sc.parts:
        return None
    return [m for m in sc.parts[0].measures if m.events]


def _read_line(img: np.ndarray):
    """Measures read by HOMR on a line (list of Measure), or None."""
    from .homr.transformer.vocabulary import is_upper_or_has_no_position
    syms = [s for s in _predict(_canvas(img)) if is_upper_or_has_no_position(s.position)]
    measures = _syms_to_measures(syms)
    if measures:
        silent_tuplets.give_beams(measures, syms)
        two_voices.keep_symbols(measures, syms)
    return measures


# ---------------------------------------------------------------- positions on the page
def _onsets(events):
    from fractions import Fraction
    out = []
    t_by_voice: dict = {}
    for e in events:
        if e.grace:
            continue
        t = t_by_voice.get(e.voice, Fraction(0))
        out.append((t, e))
        t_by_voice[e.voice] = t + e.quarters()
    return out


def _give_positions(m, old_events, new_events) -> None:
    """The notes read by HOMR have no position on the page: each one takes that of the
    corresponding PartiScan note (alignment in measure order, based on pitch, note / rest
    nature and time), otherwise a position deduced from its placed neighbours, at the height
    of the note on the staff — so that the original (top area) follows the selection and the
    frames fall on the notes."""
    import copy as _copy
    from ..model import BBox
    mb = m.bbox
    d = (mb.h / 8.0) if mb is not None else 20.0   # measure frame: 8 staff spaces
    olds = sorted([(t, e) for t, e in _onsets(old_events) if e.bbox is not None],
                  key=lambda te: te[1].bbox.x + te[1].bbox.w / 2)
    news = _onsets(new_events)

    def top(e):
        return max((n.pitch.diatonic() for n in e.notes), default=None) if e.notes and not e.is_rest else None

    # clef read differently by the two readers (C clef taken for a treble clef…): constant pitch offset
    # between the two readings, the one that matches the most notes
    tops_new = [top(e) for _, e in news if top(e) is not None]
    tops_old = {top(e) for _, e in olds if top(e) is not None}
    shift = 0
    if tops_new and tops_old:
        def hits(sh):
            return sum(1 for v in tops_new if v - sh in tops_old)
        cands_ = {v - o for v in tops_new for o in tops_old if abs(v - o) <= 9}
        h0 = hits(0)
        best_ = max(cands_, key=lambda sh: (hits(sh), -abs(sh)), default=0)
        if best_ != 0 and hits(best_) >= max(2, 0.5 * len(tops_new)) and hits(best_) > h0 + 1:
            shift = best_

    def sim(tn, en, to, eo):
        if en.is_rest != eo.is_rest:
            return -1.0
        sc = 1.0
        if not en.is_rest:
            a, b = top(en), top(eo)
            if a is None or b is None:
                return -1.0
            dd = abs(a - shift - b)
            if dd and len(eo.notes) > 1:
                # chord of the PartiScan reading that gathered the notes of two voices (same stem
                # place): the note may be any of them
                dd = min(abs(a - shift - n_.pitch.diatonic()) for n_ in eo.notes)
            if dd == 0:
                sc += 2.0
            elif dd == 1:
                sc += 0.8
            elif dd == 7:
                sc += 0.6    # octave (clef misread on one side)
            else:
                return -1.0 if dd > 3 else 0.0
        # time and duration: PartiScan may have missed a note (times shifted afterwards); the same value
        # counts as much as the same time
        if tn == to:
            sc += 1.0
        elif abs(float(tn) - float(to)) <= 0.5:
            sc += 0.5
        if en.quarters() == eo.quarters():
            sc += 1.0
        return sc

    pos: dict = {}   # id(new event) → PartiScan event
    voices = sorted({e.voice for _, e in news})
    used: set = set()
    for v in voices:
        seq = [(t, e) for t, e in news if e.voice == v]
        cand = [(t, e) for t, e in olds if id(e) not in used]
        n, k = len(seq), len(cand)
        if not n or not k:
            continue
        # ordered alignment (both sequences go from left to right)
        F = [[0.0] * (k + 1) for _ in range(n + 1)]
        B = [[0] * (k + 1) for _ in range(n + 1)]
        for i in range(1, n + 1):
            for j in range(1, k + 1):
                best, how = F[i - 1][j], 1
                if F[i][j - 1] > best:
                    best, how = F[i][j - 1], 2
                s_ = sim(seq[i - 1][0], seq[i - 1][1], cand[j - 1][0], cand[j - 1][1])
                if s_ >= 1.8 and F[i - 1][j - 1] + s_ > best:
                    best, how = F[i - 1][j - 1] + s_, 3
                F[i][j], B[i][j] = best, how
        i, j = n, k
        while i > 0 and j > 0:
            how = B[i][j]
            if how == 3:
                pos[id(seq[i - 1][1])] = cand[j - 1][1]
                used.add(id(cand[j - 1][1]))
                i, j = i - 1, j - 1
            elif how == 1:
                i -= 1
            else:
                j -= 1
    # pitch → y, based on the placed notes (same clef in the measure)
    refs = []
    for _, e in news:
        src = pos.get(id(e))
        if src is None or e.is_rest or src.is_rest:
            continue
        for n_ in src.notes:
            if n_.bbox is not None:
                refs.append((n_.pitch.diatonic(), n_.bbox.y + n_.bbox.h / 2))
        if not any(n_.bbox is not None for n_ in src.notes) and top(src) is not None:
            refs.append((top(src), src.bbox.y + min(src.bbox.h, d) / 2))

    def y_of(diat):
        diat -= shift
        if refs:
            r = min(refs, key=lambda p: abs(p[0] - diat))
            return r[1] - (diat - r[0]) * d / 2
        return None
    for t, e in news:
        src = pos.get(id(e))
        if src is not None:
            e.bbox = _copy.copy(src.bbox)
            e._src = src   # (beams: those of the PartiScan note it stands for)
            for n_ in e.notes:
                twin = next((o for o in src.notes if o.bbox is not None
                             and o.pitch.diatonic() == n_.pitch.diatonic() - shift), None)
                if twin is None and len(e.notes) == 1 and len(src.notes) == 1:
                    twin = src.notes[0] if src.notes[0].bbox is not None else None
                if twin is not None:
                    n_.bbox = _copy.copy(twin.bbox)
            continue
        if mb is None:
            continue
        # x: between the placed neighbours of the same voice (based on time), otherwise between the PartiScan
        # notes, otherwise spread over the measure
        placed = sorted({(float(t2), pos[id(e2)].bbox.x + pos[id(e2)].bbox.w / 2)
                         for t2, e2 in news if id(e2) in pos and e2.voice == e.voice})
        if len(placed) < 2:
            placed = sorted({(float(t2), e2.bbox.x + e2.bbox.w / 2) for t2, e2 in olds})
        ft = float(t)
        tot = float(sum(x.quarters() for x in new_events if x.voice == e.voice and not x.grace)) or 4.0
        if len(placed) >= 2:
            lo = max([p for p in placed if p[0] <= ft], default=None)
            hi = min([p for p in placed if p[0] >= ft], default=None)
            if lo is None:
                lo = (0.0, mb.x + d)
            if hi is None:
                hi = (tot, mb.x + mb.w - d)
            x = lo[1] if hi[0] == lo[0] else lo[1] + (hi[1] - lo[1]) * (ft - lo[0]) / (hi[0] - lo[0])
        else:
            x = mb.x + d + (mb.w - 2 * d) * ft / tot
        x = min(max(x, mb.x + 0.5 * d), mb.x + mb.w - 0.5 * d)
        if e.is_rest:
            yc = mb.y + mb.h / 2
            e.bbox = BBox(mb.page, int(x - 0.6 * d), int(yc - 1.2 * d), max(1, int(1.2 * d)), int(2.4 * d))
            continue
        ys = [y_of(n_.pitch.diatonic()) for n_ in e.notes]
        if any(y is None for y in ys) or not ys:
            e.bbox = BBox(mb.page, int(x - 0.6 * d), int(mb.y), max(1, int(1.2 * d)), int(mb.h))
            continue
        for n_, y in zip(e.notes, ys):
            n_.bbox = BBox(mb.page, int(x - 0.6 * d), int(y - 0.5 * d), max(1, int(1.2 * d)), max(1, int(d)))
        y0, y1 = min(ys) - 0.5 * d, max(ys) + 0.5 * d
        e.bbox = BBox(mb.page, int(x - 0.6 * d), int(y0), max(1, int(1.2 * d)), max(1, int(y1 - y0)))


def _give_lyrics(m, old_events, new_events) -> None:
    """HOMR does not read lyrics: each syllable read by PartiScan goes to the closest HOMR note on
    the page (same x, within one staff space), if it is free."""
    d = (m.bbox.h / 8.0) if m.bbox is not None else 20.0
    news = [e for e in new_events if not e.is_rest and not e.grace and e.bbox is not None]
    taken = set()
    for o in old_events:
        if not o.lyrics or o.bbox is None:
            continue
        ox = o.bbox.x + o.bbox.w / 2
        best = min((e for e in news if id(e) not in taken), default=None,
                   key=lambda e: abs(e.bbox.x + e.bbox.w / 2 - ox))
        if best is None or abs(best.bbox.x + best.bbox.w / 2 - ox) > 1.0 * d:
            continue
        if not best.lyrics:
            best.lyrics = list(o.lyrics)
        taken.add(id(best))


# ---------------------------------------------------------------- ligatures
def beam_window(time, dtype) -> "Fraction":
    """Duration (in quarter notes) of a default beam group: compound time (6/8, 9/8…) → dotted
    quarter; eighths in 2/2, 4/4 → half; otherwise → quarter."""
    from fractions import Fraction
    b, t = time if time else (4, 4)
    if t == 8 and b % 3 == 0 and b > 3:
        return Fraction(3, 2)
    if t == 4 and b % 3 == 0 and b > 3 and dtype == "eighth":
        return Fraction(3)  # 6/4, 9/4: eighths per dotted half
    if dtype == "eighth" and (b, t) in ((2, 2), (4, 4), (4, 2)):
        return Fraction(2)
    return Fraction(1)


def give_beams(score, part, mi, old_events, new_events) -> int:
    """HOMR gives no beams: the re-read notes take those PartiScan read on the page (note at the
    same time in the measure); failing that, grouping by beat (quarter, half for eighths in
    2/2 and 4/4, dotted quarter in 6/8…). Returns the number of groups formed."""
    from ..model import TYPE_BEAMS, new_id

    def beamable(e):
        return not e.grace and not e.is_rest and not e.measure_rest and e.duration_type in TYPE_BEAMS
    olds = _onsets(old_events)
    news = _onsets(new_events)
    groups: dict = {}
    # 1) beams read by PartiScan
    old_has = any(o.beam_group for _, o in olds)
    for t, e in news:
        if not beamable(e):
            continue
        src = getattr(e, "_src", None)
        if src is None or src.is_rest or not any(src is o for _, o in olds):
            # (the times of the PartiScan reading are wrong when its voices are not separated yet: the
            # note matched by position, pitch and order is preferred)
            same = [o for to, o in olds if to == t and not o.is_rest]
            src = min(same, key=lambda o: o.voice != e.voice) if same else None
        if src is not None and src.beam_group:
            groups.setdefault((src.beam_group, e.voice), []).append(e)
    if os.environ.get("PS_DBGGIVEBEAMS"):
        print("GIVEBEAMS", part.name, mi, [(str(t), e.voice, [str(n_.pitch) for n_ in e.notes][:2],
                                            e.bbox.x if e.bbox else None,
                                            getattr(getattr(e, "_src", None), "beam_group", "-")) for t, e in news],
              [(str(t), o.voice, [str(n_.pitch) for n_ in o.notes][:3], o.bbox.x if o.bbox else None, o.beam_group)
               for t, o in olds], flush=True)
    n = 0
    for (_, v), evs in groups.items():
        if len(evs) >= 2:
            gid = new_id("b")
            for e in evs:
                e.beam_group = gid
            n += 1
    if old_has and beams_contiguous(new_events):
        return n
    # different re-read rhythm: carried-over groups scattered → grouping by beat
    for _, e in news:
        if not e.grace:
            e.beam_group = None
    n = 0
    # 2) grouping by beat (neither PartiScan nor HOMR read a beam)
    _, _, time = score.attributes_at(part, mi)
    # voice by voice: the notes of another voice (2nd voice in quarters…) do not break the groups
    by_voice = []
    for v in sorted({e.voice for _, e in news}):
        by_voice += [(t, e) for t, e in news if e.voice == v] + [(None, None)]
    # single window (that of the eighths: the half note in 2/2 and 4/4); a group containing sixteenths (or
    # shorter) is then re-cut at the beat (8. 16 | 8 8), otherwise the window varied from one note to the next
    # and broke the groups
    runs = []
    run, run_win = [], None
    for t, e in by_voice + [(None, None)]:
        if e is not None and beamable(e) and not e.beam_group:
            w = Fraction_one() if e.tuplet else beam_window(time, "eighth")
            win = (e.voice, int(t // w))
            end_win = int((t + e.quarters() - Fraction_eps()) // w)
            if run and win == run_win and end_win == win[1]:
                run.append((t, e))
                continue
            if len(run) >= 2:
                runs.append(run)
            run, run_win = ([(t, e)], win) if end_win == win[1] else ([], None)
            continue
        if len(run) >= 2:
            runs.append(run)
        run, run_win = [], None
    short = {"16th", "32nd", "64th", "128th"}
    for run in runs:
        parts_ = [run]
        if any(e.duration_type in short for _, e in run) and not any(e.tuplet for _, e in run):
            w = beam_window(time, "16th")
            parts_, cur, cw = [], [], None
            for t, e in run:
                k = int(t // w)
                if cur and k != cw:
                    parts_.append(cur)
                    cur = []
                cur.append((t, e))
                cw = k
            parts_.append(cur)
        for grp in parts_:
            if len(grp) >= 2:
                gid = new_id("b")
                for _, x in grp:
                    x.beam_group = gid
                n += 1
    return n


def beams_contiguous(events) -> bool:
    """Each beam covers notes that follow one another in its voice (a beam is a continuous
    stroke: no unbeamed note or note of another beam in the middle)."""
    by_voice: dict = {}
    for e in events:
        if not e.grace:
            by_voice.setdefault(e.voice, []).append(e)
    for seq in by_voice.values():
        seen, cur = set(), None
        for e in seq:
            g = e.beam_group
            if g != cur:
                if g is not None and g in seen:
                    return False
                if cur is not None:
                    seen.add(cur)
                cur = g
    return True


def repair_beams(score) -> int:
    """Measures with scattered beams (projects read before 0.38.8): regrouped by beat. Returns
    the number of measures repaired."""
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            if m.events and any(e.beam_group for e in m.events) and not beams_contiguous(m.events):
                if all(
                        re.match(r"^g\d+_\d+_\d+$", e.beam_group) for e in m.events if e.beam_group):
                    # beams of the image reading (stems joined by the same stroke): right by construction;
                    # they only look scattered because the voices of the staff are not separated yet
                    continue
                # only the voices whose beams are scattered (a voice read right keeps its beams)
                bad = {v for v in {e.voice for e in m.events}
                       if not beams_contiguous([e for e in m.events if e.voice == v])}
                if os.environ.get("PS_DBGBEAMREPAIR"):
                    print("BEAMREPAIR", part.name, m.number, bad, [(e.voice, e.beam_group, e.duration_type, e.is_rest)
                                                                 for e in m.events], flush=True)
                if not bad:
                    bad = {e.voice for e in m.events}
                for e in m.events:
                    if not e.grace and e.voice in bad:
                        e.beam_group = None
                give_beams(score, part, mi, [], m.events)
                n += 1
    return n


def beam_graces(m) -> int:
    """Consecutive grace notes (ornaments) in a voice, eighths or shorter, without a beam: a
    common beam (group of appoggiaturas, written turn…)."""
    from ..model import TYPE_BEAMS, new_id
    n = 0
    for v in m.voices():
        run = []
        for e in m.voice_events(v) + [None]:
            if e is not None and e.grace and not e.is_rest and e.duration_type in TYPE_BEAMS:
                run.append(e)
                continue
            if len(run) >= 2 and not any(x.beam_group for x in run):
                gid = new_id("b")
                for x in run:
                    x.beam_group = gid
                n += 1
            run = []
    return n


def Fraction_one():
    from fractions import Fraction
    return Fraction(1)


def Fraction_eps():
    from fractions import Fraction
    return Fraction(1, 10000)


# ---------------------------------------------------------------- accidentals
ALTERS = not os.environ.get("PS_NOHOMRALT")
# accidentals re-read by HOMR on ALL lines (even without a wrong measure): much slower (mixed mode: each line
# went through HOMR); by default, only on the lines already re-read for a wrong measure
ALTERS_ALL = bool(os.environ.get("PS_HOMRALTALL"))


def _complete_voices(score, part, mi, events) -> None:
    """Two voices, one of them ending before the measure: hidden rests up to the end, provided that
    the other voice fills the measure exactly."""
    from ..model import Event
    from ..musicxml_export import _exact_plain
    voices = sorted({e.voice for e in events})
    if len(voices) != 2 or any(e.measure_rest for e in events):
        return
    expected = score.expected_quarters(part, mi)
    tot = {v: sum((e.quarters() for e in events if e.voice == v and not e.grace), Fraction(0)) for v in voices}
    if expected not in tot.values():
        return
    for v in voices:
        if tot[v] < expected:
            for t, d in (_exact_plain(expected - tot[v]) or []):
                events.append(Event(kind="rest", voice=v, duration_type=t, dots=d, hidden=True))


def _grand_pairs(project, lines, todo) -> dict:
    """{line of todo: line of the staff below} for the keyboards and harps whose two staves are read, with the
    same measures (the two staves are then also read in one image, see grand_staff)."""
    from .grand_staff import staff_pairs

    def system_of(pg, si):
        try:
            return project.pages[pg].staves[si].system
        except (IndexError, AttributeError):
            return None
    at = {k: n for n, (k, _ms, _bad) in enumerate(todo)}
    out = {}
    for up, low in staff_pairs(project.score, lines, system_of):
        if up in at and low in at and [mi for _, mi, _ in todo[at[up]][1]] == [mi for _, mi, _ in todo[at[low]][1]]:
            out[at[up]] = at[low]
    return out


def _grand_jobs(gray, ms, below, ext, pg, staff):
    """Reading of two staves in one image: two jobs (the same staves at two sizes: HOMR does not make the same
    mistakes in both), and for each measure whether a stem or a beam joins the staves. ms: line of the upper staff; below: line of the lower staff (its key, its measures, …)."""
    from ..model import BBox
    from .grand_staff import joined_staves
    key, ms2 = below[0], below[1]
    space = max(4.0, sum(b.h for _, _, b in ms + ms2) / len(ms + ms2) / 4.0)
    both, joined = [], []
    for (pi, mi, b), (_pi, _mi, c) in zip(ms, ms2):
        x0, x1 = min(b.x, c.x), max(b.x + b.w, c.x + c.w)
        both.append((pi, mi, BBox(b.page, x0, b.y, x1 - x0, c.y + c.h - b.y)))
        joined.append(joined_staves(gray, b, c))
    others = {k: v for k, v in ext.items() if k != key}
    return [("grand", _line_crop(gray, both, others, pg, staff, space, m)) for m in (5, 3.5)], joined


def _two_staves(score, todo, n, n2, read, joined):
    """Reading of the lines n and n2 (staves of a keyboard or a harp) in one image: the lists of measures and the
    marks of grand_staff.two_lines, or None."""
    from .grand_staff import Seen, two_lines
    syms = read.get(n + 0.5)
    if not syms or not joined:
        return None
    lines = [todo[n][1], todo[n2][1]]
    alone = [read.get(k) for k in (n, n2)]
    if not all(hm and len(hm) == len(joined) for hm in alone):
        alone = None

    def chords(m):
        return [e for e in m.events if not e.is_rest and not e.grace]
    seen = []
    for k, (pi, mi, b) in enumerate(lines[0]):
        own = [chords(score.parts[ms[k][0]].measures[ms[k][1]]) for ms in lines]
        places = tuple(sorted(e.bbox.x + e.bbox.w / 2 for e in evs) for evs in own) \
            if all(e.bbox is not None for evs in own for e in evs) else None
        seen.append(Seen(score.expected_quarters(score.parts[pi], mi), joined[k],
                         tuple(len(chords(hm[k])) for hm in alone) if alone else None, places, b.h / 8.0,
                         bool(alone) and any(e.is_rest for hm in alone for e in hm[k].events)))
    return two_lines(syms, seen)


def _read_grand(score, todo, n, n2, read, joined, readings) -> dict:
    """Lines n and n2 (staves of a keyboard or a harp): {line: (measures, numbers of those taken from the readings
    of the two staves in one image, whether only these may be taken)}. These readings are taken where their times are
    exact, for the measures where the two hands share a beam, and for those where the staff read alone has a wrong
    length."""
    # (HOMR leaves clefs out more often than it makes them up: the reading with the most clefs comes first)
    readings = sorted((g for g in readings if g is not None),
                      key=lambda g: -sum(m.clef is not None for side in g[:2] for m in side))
    if not readings:
        return {}
    count = len(todo[n][1])
    # clefs in force: a reading of the two staves that misses a change of clef, seen by the staff read alone, comes last
    clefs = {id(two): _homr_clefs(score, todo[line][1], two)
             for side, line in ((0, n), (1, n2)) for two in [read.get(line)] + [g[side] for g in readings]
             if two and len(two) == count}

    def same_clefs(g, k):
        return sum(clefs[id(g[side])][k] == clefs[id(read[line])][k]
                   for side, line in ((0, n), (1, n2)) if id(read.get(line)) in clefs)

    def extra(g, k):        # shared beam: of two readings as sure, the one without a stray rest or a hand counted twice
        return sum(not e.hidden for side in g[:2] for e in side[k].events) if joined[k] else 0
    best = [max(readings, key=lambda g: (g[2][k], -extra(g, k), same_clefs(g, k))) for k in range(count)]
    out = {}
    for side, line in ((0, n), (1, n2)):
        ms, hm = todo[line][1], read.get(line)
        if not hm or len(hm) != count:
            # staff read alone cut into other measures (a hand that hardly plays): its sure measures are those of
            # the two staves, the others stay PartiScan's
            take = {k: g[side] for k, g in enumerate(best) if g[2][k]}
            if take:
                out[line] = (_mixed_line(score, ms, readings[0][side], take), set(take), True)
            continue
        for k in range(count):
            for g in readings:
                if _agreed_clef(score, ms, hm, g[side], k):
                    break
        take = {k: g[side] for k, g in enumerate(best) if g[2][k] and (
            joined[k] or not _homr_measure_ok(hm[k], score.expected_quarters(score.parts[ms[k][0]], ms[k][1])))}
        if take:
            out[line] = (_mixed_line(score, ms, hm, take), set(take), False)
    return out


def _agreed_clef(score, ms, hm, two, start: int = 0) -> int:
    """Clef printed before measure number start of the line, that the staff read alone and the two staves read together
    both see, while PartiScan keeps the one before (the staves of a keyboard change clef often): it is taken,
    and the notes PartiScan read under the other clef keep their written place. Returns 1 if it was changed."""
    c, c2 = hm[start].clef, two[start].clef
    pi, mi, _ = ms[start]
    part = score.parts[pi]
    old = score.attributes_at(part, mi)[0]
    if c is None or c2 is None or c != c2 or c == old or c.sign not in "GFC" or old.sign not in "GFC" or \
            (start and part.measures[mi].clef is not None):
        return 0
    after = score.attributes_at(part, ms[-1][1] + 1)[0] if ms[-1][1] + 1 < len(part.measures) else None
    for k, (_pi, j, _b) in enumerate(ms[start:]):
        m = part.measures[j]
        if k and m.clef is not None:
            break                       # change of clef read by PartiScan: right from here on
        to_written_place(m.events, old, c)
        if any(getattr(e, "clef", None) is not None for e in m.events):
            break
    part.measures[mi].clef = copy.deepcopy(c)
    if after is not None:
        m = part.measures[ms[-1][1] + 1]
        if m.clef is None and score.attributes_at(part, ms[-1][1] + 1)[0] != after:
            m.clef = after
    return 1


def _heads_place(old_events, new_events) -> int:
    """Chords of a hand that crosses to the other staff: HOMR sometimes gives them far from their place, between the
    two staves. When PartiScan sees the same chords (same number, same number of notes), those that HOMR puts more
    than a third away take the pitches of the heads. Both readings are under the same clef. Returns the number of
    chords moved."""
    olds = sorted((e for e in old_events if not e.is_rest and not e.grace),
                  key=lambda e: e.bbox.x + e.bbox.w / 2 if e.bbox is not None else 0)
    news = [e for e in new_events if not e.is_rest and not e.grace]
    if len(olds) != len(news) or len({e.voice for e in news}) > 1 or any(e.bbox is None for e in olds):
        return 0

    def heads(e):
        return sorted(e.notes, key=lambda nt: nt.pitch.diatonic())

    def places(e):          # (a head seen twice counts once)
        return list({nt.pitch.diatonic(): nt for nt in heads(e)}.values())
    n = 0
    for a, b in zip(olds, news):
        pairs = list(zip(places(a), heads(b)))
        if len(places(a)) != len(b.notes) or min(abs(x.pitch.diatonic() - y.pitch.diatonic()) for x, y in pairs) <= 2:
            continue
        for x, y in pairs:
            y.pitch, y.accidental = copy.deepcopy(x.pitch), x.accidental
        n += 1
    return n


def _middle(events):
    """Mean height of the notes, None without notes."""
    d = [nt.pitch.diatonic() for e in events for nt in e.notes]
    return sum(d) / len(d) if d else None


def _mixed_line(score, ms, hm, take: dict) -> list:
    """Line of the staff read alone (hm), with the measures of take ({number: line that gives it}) from the readings
    of the two staves. When the two readings do not have the same clef, these notes keep their written place under
    the clef of hm."""
    clefs = _homr_clefs(score, ms, hm)
    out = []
    last = None        # clef at the end of the measure before, when it changes inside a measure taken
    for k, m in enumerate(hm):
        m = copy.copy(m)
        if last is not None and m.clef is None and clefs[k] != last:
            m.clef = clefs[k]
        last = None
        if k in take:
            m.events = copy.deepcopy(take[k][k].events)
            other = _homr_clefs(score, ms, take[k])[k]
            if other != clefs[k]:
                # (HOMR writes the pitches of the clef it sees, even when it leaves the clef itself out: they are
                # right then, near those of the staff read alone)
                was, alone = _middle(m.events), _middle(hm[k].events)
                moved = copy.deepcopy(m.events)
                to_written_place(moved, other, clefs[k])
                if was is None or alone is None or abs(_middle(moved) - alone) < abs(was - alone):
                    m.events = moved
            last = next((e.clef for e in reversed(m.events) if getattr(e, "clef", None) is not None), None)
            if last is None and k + 1 < len(hm) and clefs[k + 1] != clefs[k] and hm[k + 1].clef is None:
                last = clefs[k]        # change of clef inside the measure of hm, that the other reading does not have
        out.append(m)
    return out


def _silent_line(score, ms) -> bool:
    """All measures of the line are whole-measure rests."""
    for pi, mi, _ in ms:
        evs = score.parts[pi].measures[mi].events
        if not evs or not any(e.measure_rest for e in evs):
            return False
    return True


def _adopt_alterations(score, pi, mi, hm) -> int:
    """Measure with a correct rhythm read the same way by HOMR (same durations, same notes at
    the same height on the staff): HOMR, which reads each note in its context (key
    signature, accidentals and naturals of the measure), gives the accidentals."""
    from ..model import respell_measure
    part = score.parts[pi]
    m = part.measures[mi]
    a = [e for e in m.events if not e.grace]
    b = [e for e in hm.events if not e.grace]
    sig = lambda evs: [(e.duration_type, e.dots, e.is_rest, len(e.notes)) for e in evs]  # noqa: E731
    if not a or sig(a) != sig(b):
        return 0
    pairs = []
    for x, y in zip(a, b):
        nx = sorted(x.notes, key=lambda n: n.pitch.diatonic())
        ny = sorted(y.notes, key=lambda n: n.pitch.diatonic())
        if [n.pitch.diatonic() for n in nx] != [n.pitch.diatonic() for n in ny]:
            return 0
        pairs += list(zip(nx, ny))
    n = sum(1 for nx, ny in pairs if nx.pitch.alter != ny.pitch.alter)
    if not n:
        return 0
    from ..model import infer_accidentals
    for nx, ny in pairs:
        if nx.pitch.alter != ny.pitch.alter:
            nx.pitch = ny.pitch
            nx.accidental = None
    infer_accidentals(score, part, mi)
    respell_measure(score, part, mi)
    return n


# ---------------------------------------------------------------- passe
def _is_separate_part(score) -> bool:
    """Separate part (not a full score): kind "part", or a single part when the kind is unknown."""
    kind = str(getattr(score, "kind", "") or "")
    return kind == "part" or (not kind and len(score.parts) == 1)


def _take_homr_system_time(score, todo, read, jobs) -> int:
    """Full score: time signature at the start of a system read differently by PartiScan and by HOMR (2/4 stuck to
    the key signature, not read: 4/4 supposed, and the measures were cut and filled for 4/4). HOMR reads each staff
    of the system: when most of the read staves give the same time signature, and most of their measures fill it
    while almost none fills PartiScan's, it is taken for all the parts of the system (before the measures are
    compared, so that HOMR's measures of the right length are taken). Returns the number of systems changed."""
    from fractions import Fraction
    from .column_time import printed
    if _is_separate_part(score) or not score.parts:
        return 0
    groups: dict = {}
    for n, ((pg, _si), ms, _bad) in enumerate(todo):
        if n not in jobs or jobs[n][0] != "line" or not ms:
            continue
        hm = read.get(n)
        if not hm:
            continue
        groups.setdefault((pg, ms[0][1]), []).append((ms, hm))
    changed = 0
    for (_pg, mi), items in sorted(groups.items()):
        if len(items) < 2:
            continue
        votes: dict = {}
        for ms, hm in items:
            ht = hm[0].time
            if ht:
                try:
                    key = (int(ht[0]), int(ht[1]))
                except (TypeError, ValueError):
                    continue
                votes[key] = votes.get(key, 0) + 1
        if not votes:
            continue
        ht, nv = max(votes.items(), key=lambda kv: kv[1])
        if nv < max(2, 0.6 * len(items)):
            continue
        try:
            qh = Fraction(4 * ht[0], ht[1])
        except ZeroDivisionError:
            continue
        pi0 = items[0][0][0][0]
        if mi >= len(score.parts[pi0].measures) or printed(score.parts, score.pages, mi):
            continue
        qp = score.expected_quarters(score.parts[pi0], mi)
        cur = score.attributes_at(score.parts[pi0], mi)[2]
        if not qh or qh == qp or tuple(cur) == ht:
            continue
        fit_h = fit_p = tot = 0
        for _ms, hm in items:
            for h in hm:
                if any(e.measure_rest for e in h.events) or not h.events:
                    continue
                tot += 1
                fit_h += _homr_measure_ok(h, qh)
                fit_p += _homr_measure_ok(h, qp)
        if tot < 3 or fit_h < 0.6 * tot or fit_p > 0.1 * tot:
            continue
        for part in score.parts:
            if mi < len(part.measures):
                part.measures[mi].time = ht
        if mi == 0 and getattr(score, "time_missing", False):
            score.time_missing = False
        changed += 1
    return changed


def _match_line_clef(score, ms, hm) -> int:
    """Clef read differently by HOMR (old C clef taken for a bass or treble clef, bass
    clef "seen" in the middle of a violin line): a clef the instrument never uses is a HOMR
    error. The pitches that depend on it are realigned on PartiScan's current clef (same
    position on the staff) and the clef is removed. A clef possible for the instrument is
    authoritative for what follows. Returns 1 if the line was realigned."""
    from ..model import Pitch
    try:
        from ..conductor_rules import CLEFS, SKIP_NAMES, _clef_code, _entry
    except Exception:  # noqa: BLE001
        return 0
    if not ms or not hm:
        return 0
    pi, mi, _ = ms[0]
    part = score.parts[pi]
    e = _entry(part)
    allowed = CLEFS.get(e["name"]) if e else None
    if not allowed and e:
        # single-clef instrument (violin, flute, trumpet…): that of the dictionary
        c = (e.get("clef") or "G").strip()
        allowed = {{"G": "G2", "F": "F4", "C": "C3"}.get(c, c)} if c != "percussion" else None
    keyboard = bool(e) and e["name"] in SKIP_NAMES
    if keyboard:
        allowed = {"G2", "F4"}      # staves of a keyboard or a harp: either clef on both, with many changes
    pclef = score.attributes_at(part, mi)[0]
    hc0 = hm[0].clef
    if pclef.sign == "percussion" and hc0 is not None and hc0.sign in "GFC" and \
            (not e or (e.get("clef") or "").strip() != "percussion"):
        # PartiScan reads a percussion clef (on a scan, a bass or treble clef taken for the two bars) on the staff of
        # an instrument that is not a percussion: the clef HOMR sees at the start of the line is taken, with its
        # pitches (before: HOMR's notes were brought back to their place in treble clef, a twelfth too high
        # under a bass clef)
        part.measures[mi].clef = copy.deepcopy(hc0)
        return 1
    if pclef.sign == "percussion":
        # percussion staff: HOMR guesses a clef there (bass, treble…) and its pitches change from one line to
        # the next; they are brought back to the position of the heads on the staff (read as in treble clef,
        # as PartiScan does), and the percussion clef is kept
        from ..model import Clef as _Clef
        g2 = _Clef("G", 2)
        hcl = g2
        changed = 0
        for k, m in enumerate(hm):
            if m.clef is not None and m.clef.sign in "GFC":
                hcl = m.clef
            m.clef = pclef if (k == 0 and hm[0].clef is not None) else None
            cur = g2.bottom_line_diatonic() - hcl.bottom_line_diatonic()
            if cur:
                changed = 1
                for ev in m.events:
                    for nt in ev.notes:
                        nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic() + cur, 0)
            for ev in m.events:
                for nt in ev.notes:
                    if nt.pitch.alter:
                        nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic(), 0)
                        changed = 1
        return changed
    if not allowed:
        return 0
    if pclef.sign not in "GFC" or _clef_code(pclef) not in allowed:
        return 0
    target = pclef      # clef in force (PartiScan's, or a possible clef read by HOMR)
    cur = 0             # offset to apply to HOMR's pitches
    changed = 0
    hcl = hm[0].clef if hm[0].clef is not None and hm[0].clef.sign in "GFC" else pclef  # HOMR's clef
    for k, m in enumerate(hm):
        c = m.clef
        if c is not None and c.sign in "GFC":
            hcl = c
            spurious = False
            if k > 0 and k < len(ms) and _clef_code(c) != _clef_code(target) and not keyboard:
                # clef change in the middle of a line that PartiScan did not see: often a HOMR error (e.g. a
                # cello measure read in treble clef)
                ppi, pmi, _ = ms[k]
                spurious = score.parts[ppi].measures[pmi].clef is None and \
                    _clef_code(score.attributes_at(score.parts[ppi], pmi)[0]) != _clef_code(c)
            elif k == 0 and mi > 0 and _clef_code(c) != _clef_code(pclef) \
                    and (not _is_separate_part(score)):
                # clef at the start of a line: PartiScan (after its vote) keeps the clef of the previous line;
                # HOMR reads another one without an announced change: HOMR error (full score). In a separate
                # part, the clef HOMR sees at the start of the line is taken: PartiScan misreads it on a scan
                # (bass clef taken for a treble clef: all the notes of the line a twelfth too high)
                spurious = _clef_code(score.attributes_at(part, mi - 1)[0]) == _clef_code(pclef)
            if _clef_code(c) in allowed and not spurious:
                target, cur = c, 0
            else:
                cur = target.bottom_line_diatonic() - c.bottom_line_diatonic()
                m.clef = target if k == 0 else None
                changed = 1
        elif 0 < k < len(ms):
            # clef change read by PartiScan (in the middle of the previous measure, or at the start of the
            # measure) that HOMR did not see: its pitches are realigned from this measure on
            ppi, pmi, _ = ms[k]
            ps = score.attributes_at(score.parts[ppi], pmi)[0]
            if keyboard and ps == score.attributes_at(score.parts[ppi], ms[k - 1][1])[0]:
                pass        # no change for PartiScan, that missed the one HOMR read before
            elif ps.sign in "GFC" and _clef_code(ps) != _clef_code(target) and _clef_code(ps) in allowed:
                target = ps
                cur = ps.bottom_line_diatonic() - hcl.bottom_line_diatonic()
                m.clef = ps
                changed = 1
        for ev in m.events:
            c = getattr(ev, "clef", None)
            if c is not None and c.sign in "GFC":
                # change of clef in the middle of the measure, read by HOMR: its following pitches are computed
                # with it, not with the clef of the start of the measure (before: a cello line whose start clef
                # was realigned shifted the notes after the bass clef too)
                hcl = c
                if _clef_code(c) in allowed:
                    # (a clef the instrument uses: taken, as the small clefs PartiScan misses)
                    target, cur = c, 0
                else:
                    cur = target.bottom_line_diatonic() - c.bottom_line_diatonic()
                    ev.clef = None
                    changed = 1
            if not cur:
                continue
            for nt in ev.notes:
                nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic() + cur, nt.pitch.alter)
    if hm[0].clef is None and changed:
        hm[0].clef = pclef
    return changed


def _homr_clefs(score, ms, hm) -> list:
    """Clef in force at the start of each measure of a line, as HOMR read it (clefs of its measures
    and changes in the middle of a measure); before the first one, PartiScan's."""
    pi, mi, _ = ms[0]
    cur = score.attributes_at(score.parts[pi], mi)[0]
    out = []
    for m in hm:
        if m.clef is not None:
            cur = m.clef
        out.append(cur)
        for e in m.events:
            if getattr(e, "clef", None) is not None:
                cur = e.clef
    return out


def to_written_place(events, homr_clef, ps_clef, drop_clefs: bool = False) -> int:
    """HOMR measure adopted under PartiScan's clef: HOMR computed its pitches with the clef it saw;
    if PartiScan does not have that clef, the notes keep their written place on the staff under
    PartiScan's clef (placing the missing clef then gives the right pitches, instead of notes far
    from the staff that are hard to correct). Up to the first change of clef in the measure, which
    is adopted with the measure; drop_clefs: the changes of clef of the measure are not adopted
    either (the following measures stay PartiScan's), the notes after them keep their written place
    too. Returns the number of notes moved."""
    from fractions import Fraction
    from ..model import Pitch
    if homr_clef is None or ps_clef is None or homr_clef.sign not in "GFC" or ps_clef.sign not in "GFC":
        return 0
    at, starts = {}, []
    for e in events:
        t = at.get(e.voice, Fraction(0))
        starts.append((t, e))
        at[e.voice] = t + (e.quarters() or 0)
    changes = sorted((t, e.clef) for t, e in starts if getattr(e, "clef", None) is not None) \
        if drop_clefs else []
    cut = None if drop_clefs else min((t for t, e in starts if getattr(e, "clef", None) is not None), default=None)
    n = 0
    for t, e in starts:
        if cut is not None and t >= cut:
            continue
        hc = homr_clef
        for tc, c in changes:
            if tc <= t and c.sign in "GFC":
                hc = c
        shift = ps_clef.bottom_line_diatonic() - hc.bottom_line_diatonic()
        if not shift:
            continue
        for nt in e.notes:
            nt.pitch = Pitch.from_diatonic(nt.pitch.diatonic() + shift, nt.pitch.alter)
            n += 1
    if drop_clefs:
        for e in events:
            if getattr(e, "clef", None) is not None:
                e.clef = None
    return n


def _clef_shift(old_events, new_events) -> bool:
    """Same sequence of values and all notes shifted by the same non-zero diatonic interval (at
    least three notes): reading in another clef."""
    def sig(evs):
        return [(e.duration_type, e.dots, e.is_rest, len(e.notes)) for e in evs if not e.grace]
    o = [e for e in old_events if not e.grace]
    n = [e for e in new_events if not e.grace]
    if sig(o) != sig(n):
        return False
    shifts = {b.pitch.diatonic() - a.pitch.diatonic()
              for x, y in zip(o, n) if not x.is_rest for a, b in zip(x.notes, y.notes)}
    cnt = sum(len(x.notes) for x in o if not x.is_rest)
    return cnt >= 3 and len(shifts) == 1 and 0 not in shifts


def only_summary(st) -> str:
    """Reading summary of the HOMR/PS and "HOMR seul" engines."""
    if st.get("pur"):
        out = (f"HOMR seul : {st['remplacees']} mesure(s) lue(s) par HOMR sans les règles de PartiScan ; "
               f"{st['non_alignees']} ligne(s) où HOMR trouve un autre nombre de mesures que PartiScan "
               "(découpage de HOMR repris).")
        return out + split_remark(st)
    out = (f"HOMR : {st['remplacees']} mesure(s) lue(s) par HOMR sur {st['mesures_fausses']} ; "
           f"{st['non_alignees']} ligne(s) gardée(s) de PartiScan (HOMR n'y trouve pas le même nombre de "
           "mesures).")
    if st.get("pur_ignore"):
        out = ("« HOMR seul » ne s'applique qu'aux parties séparées : ce conducteur est lu en HOMR/PS. " + out)
    return out + split_remark(st)


def split_remark(st) -> str:
    """Remark on the systems cut differently by the two readers (reading summary)."""
    out = ""
    if st.get("systemes_redecoupes"):
        out += (f" {st['systemes_redecoupes']} système(s) redécoupé(s) en mesures comme HOMR (barres manquées "
                "par PartiScan).")
    if st.get("systemes_a_verifier"):
        out += (f" {st['systemes_a_verifier']} système(s) à vérifier : HOMR y trouve d'autres barres de mesure, "
                "mais pas sur toutes les portées ou pas avec les bonnes durées.")
    return out


def _homr_measure_ok(m, expected) -> bool:
    """HOMR measure with the right length: each voice fills the measure exactly."""
    from fractions import Fraction
    tot: dict = {}
    for e in m.events:
        if e.grace:
            continue
        if e.measure_rest:
            tot[e.voice] = expected
            continue
        tot[e.voice] = tot.get(e.voice, Fraction(0)) + (e.quarters() or 0)
    return bool(tot) and all(v == expected for v in tot.values())


def _ps_absurd(score, pi, mi, events=None) -> bool:
    """PartiScan's measure, even when it fills the measure, cannot be right: a note more than four
    ledger lines away from the staff, or an incomplete tuplet group (triplet marks lost on some notes).
    HOMR/PS does not keep such a measure in preference to HOMR's."""
    part = score.parts[pi]
    m = part.measures[mi]
    evs = [e for e in (m.events if events is None else events) if not e.grace and not e.cue]
    try:
        clef = score.attributes_at(part, mi)[0]
        bottom = clef.bottom_line_diatonic()
    except Exception:  # noqa: BLE001
        bottom = None
    cur = None
    for e in evs:
        if getattr(e, "clef", None) is not None:
            try:
                cur = e.clef.bottom_line_diatonic()
            except Exception:  # noqa: BLE001
                cur = None
        b = cur if cur is not None else bottom
        if b is None or e.is_rest:
            continue
        for n in e.notes:
            try:
                d = n.pitch.diatonic() - b
            except Exception:  # noqa: BLE001
                continue
            if d < -8 or d > 16:
                return True
    voices: dict = {}
    for e in evs:
        if e.tuplet and not e.measure_rest:
            voices.setdefault((e.voice, tuple(e.tuplet)), []).append(e)
    for (_v, (_a, n)), tes in voices.items():
        try:
            unit = min(Fraction(e.quarters()) * Fraction(_a, n) for e in tes)  # smallest written value
            tot = sum(Fraction(e.quarters()) for e in tes)
            if unit and (tot / (unit * n)).denominator != 1:
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def _take_homr_time(score, ms, hm) -> int:
    """Separate part: time signature at the start of a line read differently by PartiScan and by HOMR (scan: 6/8
    read 3/8). HOMR's is taken when most of HOMR's measures on the line fill it, and none fills PartiScan's: PartiScan
    then cut the line into measures of the wrong length. Returns 1 if the time signature was changed."""
    from fractions import Fraction
    if not ms or not hm or not _is_separate_part(score):
        return 0
    pi, mi, _ = ms[0]
    measures = score.parts[pi].measures
    b0, prev = measures[mi].bbox, measures[mi - 1] if mi else None
    if prev is not None and prev.multi_rest > 1 and prev.bbox is not None and b0 is not None and \
            (prev.bbox.page, prev.staff_index, prev.bbox.x) == (b0.page, measures[mi].staff_index, b0.x):
        mi -= 1       # line that starts with a rest of several measures: the time signature is on its first one
    m0 = measures[mi]
    ht = hm[0].time
    if m0.time is None or not ht or tuple(ht) == tuple(m0.time):
        return 0
    try:
        qh = Fraction(4 * int(ht[0]), int(ht[1]))
    except (TypeError, ValueError, ZeroDivisionError):
        return 0
    qp = score.expected_quarters(score.parts[pi], mi)
    if not qh or qh == qp:
        return 0
    hm = [h for h in hm if not any(e.measure_rest for e in h.events)]    # (such a rest fills any time signature)
    fit_h = sum(1 for h in hm if _homr_measure_ok(h, qh))
    fit_p = sum(1 for h in hm if _homr_measure_ok(h, qp))
    if fit_h >= max(2, 0.6 * len(hm)) and fit_p == 0:
        m0.time = (int(ht[0]), int(ht[1]))
        return 1
    return 0


def _mark_silent_triplets(score, ms, hm, shared=(), pure: bool = False) -> int:
    """Triplets printed without their number, on a line of HOMR aligned with that of PartiScan (silent_tuplets). A
    measure whose rhythm PartiScan read right without any triplet is left alone: HOMR's excess is then a misread value.
    shared: measures taken from the reading of two staves, already sure. Returns the number of triplets."""
    from ..timing import check_measure
    n = 0
    for k, (pi, mi, _) in enumerate(ms):
        if k in shared:
            continue
        part = score.parts[pi]
        own = part.measures[mi].events
        if not pure and own and not any(e.tuplet for e in own) and not check_measure(score, pi, mi):
            continue
        n += silent_tuplets.mark(hm[k], score.expected_quarters(part, mi), score.attributes_at(part, mi)[2])
    return n


def _mend_two_voices(score, ms, hm, shared=()) -> int:
    """Measures in two voices where HOMR gives a value that cannot be right (two_voices), on a line of HOMR aligned with
    that of PartiScan. shared: measures taken from the reading of two staves, already sure. Returns their number."""
    n = 0
    for k, (pi, mi, _) in enumerate(ms):
        expected = score.expected_quarters(score.parts[pi], mi)
        # (a voice that only ends early is completed later, see _complete_voices)
        if k not in shared and not two_voices.fits(hm[k], expected):
            n += two_voices.mend(hm[k], expected, _syms_to_measures)
    return n


def _is_padding(m) -> bool:
    """Empty measure added at the assembly (no place on the page, nothing in it)."""
    return (m.bbox is None and not m.events and not m.directions and not m.new_system and not m.clef
            and not m.key and not m.time)


def _without_rest_blocks(score, ms, hm):
    """Line containing a rest of several measures (one printed measure, a number above it), that PartiScan has
    expanded into N measures: that rest is taken out on both sides, so that only the other measures are compared.
    HOMR often misreads the number, and PartiScan's is kept. Returns (ms, hm); hm is None when the rest cannot be
    placed in HOMR's reading (PartiScan's line is then kept)."""
    if not ms or not hm:
        return ms, hm
    measures = score.parts[ms[0][0]].measures
    ps = []       # printed measures of PartiScan: an entry of ms, or None for a rest of several measures
    inside: dict = {}    # measure that expands such a rest -> first measure of this rest
    for mi in range(max(0, ms[0][1] - 1), ms[-1][1] + 1):
        if measures[mi].multi_rest > 1 and mi not in inside:
            inside.update(dict.fromkeys(range(mi + 1, mi + measures[mi].multi_rest), mi))
    kept = []
    prev = None
    for t in ms:
        if t[1] in inside:
            if inside[t[1]] != prev:
                ps.append(None)
            prev = inside[t[1]]
        else:
            ps.append(t)
            kept.append(t)
    if len(kept) == len(ms):
        return ms, hm
    # printed measures of HOMR: lists of measures (several for a rest of several measures)
    printed = []
    k = 0
    while k < len(hm):
        n = max(1, hm[k].multi_rest)
        printed.append(hm[k:k + n])
        k += n
    first = hm[0]
    if len(printed) == len(ps):
        left = [g for g, t in zip(printed, ps) if t is not None]
    else:
        # barline missed by one of the two: only a rest at the start or at the end of the line is sure
        a, b = 0, len(ps)
        while a < b and ps[a] is None and printed and len(printed[0]) > 1:
            a += 1
            printed = printed[1:]
        while b > a and ps[b - 1] is None and printed and len(printed[-1]) > 1:
            b -= 1
            printed = printed[:-1]
        if any(t is None for t in ps[a:b]):
            return kept, None
        left = printed
    out = [m for g in left for m in g]
    if out and out[0] is not first and out[0].clef is None:
        out[0].clef = first.clef     # clef of the start of the line, needed to place HOMR's notes
    return kept, out


def _take_homr_measures(project, lines, split_lines, st, pure: bool = False, lenient=None) -> int:
    """HOMR alone: a system where PartiScan cut the measures differently from HOMR (missed or extra
    barline) takes HOMR's measures, only if every staff of the system has a HOMR reading with the
    same number of measures, each of the right length (otherwise the staves would no longer be
    aligned, or false measures would be made). Markings, repeats and positions on the original are
    carried over. Otherwise the system is counted as to be checked. Returns the number of systems
    taken. pure ("HOMR seul"): HOMR's measures are taken even if some have a wrong length, and
    even if HOMR finds fewer measures than PartiScan (the staves of a system must still agree)."""
    from ..model import BBox, Measure, renumber, respell_measure
    score = project.score

    def system_of(pg, si):
        try:
            return project.pages[pg].staves[si].system
        except (IndexError, AttributeError):
            return None

    groups: dict = {}
    for (pg, si) in lines:
        groups.setdefault((pg, system_of(pg, si)), []).append((pg, si))
    todo = []
    for key, keys in groups.items():
        if not any(k in split_lines for k in keys):
            continue
        ok = all(k in split_lines for k in keys)
        if ok:
            first = [split_lines[k] for k in keys]
            spans = [[mi for _, mi, _ in ms] for ms, _ in first]
            ns = {len(hm) for _, hm in first}
            # every staff of the system: same first measure (start of the system), contiguous measures; the
            # staves may have been cut differently from one another by PartiScan (each one takes HOMR's)
            ok = len(ns) == 1 and all(sp[0] == spans[0][0] and sp == list(range(sp[0], sp[-1] + 1))
                                      for sp in spans)
        if ok and not pure:
            for k_, (ms, hm) in zip(keys, first):
                pi, mi0, _ = ms[0]
                expected = score.expected_quarters(score.parts[pi], mi0)
                wrong = sum(1 for h in hm if not _homr_measure_ok(h, expected))
                # HOMR/PS: a line where PartiScan's reading has wrong measures takes HOMR's cut if HOMR has no more
                # wrong measures (otherwise every HOMR measure must have the right length)
                if wrong and not (lenient and k_ in lenient and wrong <= lenient[k_]):
                    ok = False
                    break
        if not ok:
            st["systemes_a_verifier"] = st.get("systemes_a_verifier", 0) + 1
            continue
        todo.append((spans[0][0], [split_lines[k] for k in keys]))
    done = 0
    for a, items in sorted(todo, key=lambda t: -t[0]):   # from the end: indices before stay valid
        # empty measures added at the reading to give the staves of the system the same number of measures
        # (staff with fewer measures): no longer needed once every staff takes HOMR's count
        longest = max(ms[-1][1] - ms[0][1] + 1 for ms, _ in items)
        for ms, hm in items:
            part_ = score.parts[ms[0][0]]
            j = ms[-1][1] + 1
            for _ in range(longest - (ms[-1][1] - ms[0][1] + 1)):
                if j < len(part_.measures) and _is_padding(part_.measures[j]):
                    # (background reading: the score takes the copy's measures back, it must drop these too)
                    score.__dict__.setdefault("_homr_dropped", set()).add(part_.measures[j].id)
                    del part_.measures[j]
                else:
                    break
        for ms, hm in items:
            pi = ms[0][0]
            b = ms[-1][1]
            part = score.parts[pi]
            olds = part.measures[a:b + 1]
            x0 = min(m.bbox.x for m in olds if m.bbox is not None) if any(m.bbox for m in olds) else None
            x1 = max(m.bbox.x + m.bbox.w for m in olds if m.bbox is not None) if x0 is not None else None
            ref = next((m.bbox for m in olds if m.bbox is not None), None)
            try:
                hcl = _homr_clefs(score, ms, hm)
            except Exception:  # noqa: BLE001
                hcl = [None] * len(hm)
            ps0 = score.attributes_at(part, a)[0]
            # frames on the original: PartiScan's barlines are kept (it misses barlines, it does not invent
            # them); an old measure lasting n measures is cut into n equal parts
            exp_q = score.expected_quarters(part, a) or 1
            frames = []
            cover = []
            for m in olds:
                q: dict = {}
                for e in m.events:
                    if not e.grace:
                        q[e.voice] = q.get(e.voice, 0) + (exp_q if e.measure_rest else (e.quarters() or 0))
                cover.append(max(1, int(round(max(q.values(), default=exp_q) / exp_q))))
            if sum(cover) != len(hm) and all(m.bbox is not None for m in olds) and len(olds) <= len(hm):
                # durations read wrong: the widest measures are the ones that hold several
                cover = [1] * len(olds)
                while sum(cover) < len(hm):
                    j = max(range(len(olds)), key=lambda i: olds[i].bbox.w / cover[i])
                    cover[j] += 1
            if sum(cover) == len(hm) and all(m.bbox is not None for m in olds):
                for m, c in zip(olds, cover):
                    for j in range(c):
                        frames.append((m.bbox.x + m.bbox.w * j / c, m.bbox.w / c))
            elif x0 is not None:
                frames = [(x0 + (x1 - x0) * k / len(hm), (x1 - x0) / len(hm)) for k in range(len(hm))]
            news = []
            for k, h in enumerate(hm):
                nm = Measure()
                nm.events = copy.deepcopy(h.events)
                nm.staff_index = olds[0].staff_index
                if k == 0:
                    nm.clef, nm.key, nm.time = olds[0].clef, olds[0].key, olds[0].time
                    nm.new_system, nm.new_page = olds[0].new_system, olds[0].new_page
                    nm.repeat_start, nm.ending = olds[0].repeat_start, olds[0].ending
                    if hcl[0] is not None and hcl[0].sign in "GFC" and ps0.sign in "GFC" and hcl[0] != ps0:
                        nm.clef = hcl[0]
                elif h.clef is not None:
                    nm.clef = h.clef
                if k == len(hm) - 1:
                    nm.repeat_end, nm.barline_right = olds[-1].repeat_end, olds[-1].barline_right
                    nm.ending_end = olds[-1].ending_end
                if frames and ref is not None:
                    fx, fw = frames[k]
                    nm.bbox = BBox(page=ref.page, x=int(fx), y=ref.y, w=max(1, int(fw)), h=ref.h)
                news.append(nm)
            # positions of the notes and markings: by place on the original
            old_events = [e for m in olds for e in m.events]
            for nm in news:
                if nm.bbox is None:
                    continue
                inside = [e for e in old_events if e.bbox is not None and
                          nm.bbox.x <= e.bbox.x + e.bbox.w / 2 < nm.bbox.x + nm.bbox.w]
                try:
                    _give_positions(nm, inside, nm.events)
                except Exception:  # noqa: BLE001
                    pass
            for m in olds:
                for d in m.directions:
                    x = None
                    ev = next((e for e in m.events if e.id == d.event_id), None) if d.event_id else None
                    if ev is not None and ev.bbox is not None:
                        x = ev.bbox.x
                    elif m.bbox is not None:
                        x = m.bbox.x
                    tgt = news[0]
                    for nm in news:
                        if nm.bbox is not None and x is not None and nm.bbox.x <= x:
                            tgt = nm
                    d.event_id = None
                    if x is not None:
                        cands = [e for e in tgt.events if e.bbox is not None and not e.grace]
                        if cands:
                            d.event_id = min(cands, key=lambda e: abs(e.bbox.x - x)).id
                    tgt.directions.append(d)
            # identifiers: the first new measure of each old one keeps its identifier, the others say after
            # which measure they come (background reading: the copy's measures are taken back by identifier)
            if len(news) < len(olds):
                # (HOMR seul: fewer measures than PartiScan) the first ones keep the identifiers
                for nm, m in zip(news, olds):
                    nm.id = m.id
                score.__dict__.setdefault("_homr_removed", set()).update(m.id for m in olds[len(news):])
                cov = []
            else:
                cov = cover if (sum(cover) == len(news) and len(cover) == len(olds)) else \
                    [1] * (len(olds) - 1) + [len(news) - len(olds) + 1]
            k = 0
            for m, c in zip(olds, cov):
                news[k].id = m.id
                for j in range(1, c):
                    news[k + j]._homr_after = news[k + j - 1].id
                k += c
            part.measures[a:b + 1] = news
            for k in range(a, a + len(news)):
                try:
                    respell_measure(score, part, k)
                except Exception:  # noqa: BLE001
                    pass
        done += 1
    if done:
        renumber(score)
        st["systemes_redecoupes"] = st.get("systemes_redecoupes", 0) + done
    return done


def _enc_note(ei) -> str:
    """HOMR encoder: where it computed and its average time per line (log)."""
    try:
        st = ei.STATS
        n = st["gpu"] + st["cpu"]
        if not n:
            return ""
        where = "carte graphique" if st["gpu"] and not st["cpu"] else (
            "processeur" if not st["gpu"] else f"carte graphique {st['gpu']}, processeur {st['cpu']}")
        return f" ; encodeur sur {where}, {1000 * st['t'] / n:.0f} ms par ligne"
    except Exception:  # noqa: BLE001
        return ""


def reread_bad_measures(project, page_indices=None,
                        progress: Optional[Callable[[int, int, str], None]] = None,
                        everything: bool = False) -> dict:
    """Re-reads with HOMR the staff lines that have a wrong measure (given pages, or all);
    returns statistics. everything ("HOMR only" experiment): all lines are read by HOMR and
    all their measures replaced, correct or not; PartiScan only keeps the structure (systems,
    parts, measures), and its own measures on the lines where HOMR does not find the same
    number of measures."""
    st = {"lignes": 0, "mesures_fausses": 0, "remplacees": 0, "non_alignees": 0, "alterations": 0}
    if not available(force=everything):
        return st
    from ..octave_lines import at_written_place
    pages = None if page_indices is None else set(page_indices)
    # HOMR ignores the octave lines: it gives the notes where they are printed. Compared with, and put in the
    # place of, notes already raised by an octave line, they made the passage lose its octave
    with at_written_place(project.score, pages):
        return _reread_lines(project, pages, progress, everything, st)


def _reread_lines(project, pages, progress, everything: bool, st: dict) -> dict:
    """Reading and choice of the measures of reread_bad_measures (notes at their written place)."""
    from ..model import respell_measure
    from ..timing import check_measure
    score = project.score
    lines: dict = {}
    for pi, part in enumerate(score.parts):
        if part.staff_lines == 1:
            continue  # one-line percussion
        for mi, m in enumerate(part.measures):
            b = m.bbox
            if b is None or m.multi_rest or (pages is not None and b.page not in pages):
                continue
            lines.setdefault((b.page, m.staff_index), []).append((pi, mi, b))
    ext = {k: (min(b.y for _, _, b in v), max(b.y + b.h for _, _, b in v)) for k, v in lines.items()}
    full_mode = getattr(score, "kind", "") == "part"
    pure = bool(everything and pure_for(score))
    if PURE[0] and everything and not pure:
        st["pur_ignore"] = 1   # "HOMR seul" chosen, but a full score: read as HOMR/PS
    if pure:
        st["pur"] = 1
    todo = []
    for k, ms in sorted(lines.items()):
        ms.sort(key=lambda t: t[2].x)
        if everything:
            bad = [(pi, mi) for pi, mi, _ in ms]
        else:
            bad = [(pi, mi) for pi, mi, _ in ms
                   if score.parts[pi].measures[mi].events and check_measure(score, pi, mi)
                   and not any(e.measure_rest for e in score.parts[pi].measures[mi].events)]
        if _silent_line(score, ms) and not pure:
            # line where all measures are whole-measure rests (full score: silent instrument): HOMR would
            # replace nothing, line not re-read
            st["silencieuses"] = st.get("silencieuses", 0) + 1
            continue
        if bad or full_mode or (ALTERS and ALTERS_ALL):
            todo.append((k, ms, bad))
    msg = ("Lecture des portées par HOMR (essai)…" if everything else
           "Vérification des mesures fausses pour améliorer la reconnaissance…")
    # 1) images of the lines (page by page); 2) readings by HOMR, several lines at the same time; 3) measures
    # taken in order, as before
    import time as _time
    t0 = _time.perf_counter()
    try:
        from .homr.transformer import encoder_inference as _EI
        _EI.reset_stats()
    except Exception:  # noqa: BLE001
        _EI = None
    jobs: dict = {}
    joined: dict = {}        # first staff of a pair -> for each measure, whether a stem or a beam joins the staves
    again: dict = {}         # the same two staves in another image, read only if a measure is not sure
    pairs = _grand_pairs(project, lines, todo) if everything and not pure else {}
    grays: dict = {}
    for n, ((pg, _si), ms, bad) in enumerate(todo):
        _stop_if_cancelled()
        if pg not in grays:
            grays.clear()
            try:
                grays[pg] = project.load_page_gray(project.pages[pg])
            except Exception:  # noqa: BLE001
                continue
        try:
            staff = None
            try:
                sts = project.pages[pg].staves or []
                staff = sts[_si] if 0 <= _si < len(sts) else None
            except Exception:  # noqa: BLE001
                staff = None
            jobs[n] = ("line", _line_crop(grays[pg], ms, ext, pg, staff))
            if n in pairs:
                # keyboard, harp: the two staves are also read in one image (rhythm shared by the two hands)
                (jobs[n + 0.5], again[n]), joined[n] = _grand_jobs(grays[pg], ms, todo[pairs[n]], ext, pg, staff)
        except Exception:  # noqa: BLE001 — an unreadable line does not stop the reading
            jobs[n] = ("none", None)
    grays.clear()
    t1 = _time.perf_counter()
    # page-by-page progress (gauge of each thumbnail): lines read out of the lines of the page
    per_page = getattr(progress, "per_page", None)
    on_done = None
    if per_page is not None:
        live = {n for n, j in jobs.items() if j[0] != "none"}
        tot_pg: dict = {}
        for n in live:
            pg_ = todo[int(n)][0][0]
            tot_pg[pg_] = tot_pg.get(pg_, 0) + 1
        got_pg: dict = {}
        for pg_ in {k_[0] for k_, _ms, _b in todo} | set(pages or []):
            if pg_ not in tot_pg:
                try:
                    per_page(pg_, 1, 1)   # nothing to read on this page
                except Exception:  # noqa: BLE001
                    pass
            else:
                try:
                    per_page(pg_, 0, tot_pg[pg_])
                except Exception:  # noqa: BLE001
                    pass

        def on_done(n):
            pg_ = todo[int(n)][0][0]
            got_pg[pg_] = got_pg.get(pg_, 0) + 1
            per_page(pg_, got_pg[pg_], tot_pg.get(pg_, 1))
    read = _predict_all({n: j for n, j in jobs.items() if j[0] != "none"}, progress, msg, on_done=on_done,
                        page_of={n: todo[int(n)][0][0] for n in jobs})
    t2 = _time.perf_counter()
    if everything and not pure:
        try:
            n_sys = _take_homr_system_time(score, todo, read, jobs)
        except Exception:  # noqa: BLE001
            n_sys = 0
        if n_sys:
            st["chiffrages"] = st.get("chiffrages", 0) + n_sys
            # the wrong measures of the lines are measured again with the new time signature
            todo = [(k, ms, [(pi, mi) for pi, mi, _ in ms]) for k, ms, _b in todo]
    grand: dict = {}         # lines of a keyboard or a harp -> measures taken from the reading of the two staves
    try:
        first = {n: _two_staves(score, todo, n, n2, read, joined.get(n)) for n, n2 in pairs.items()}
        # not sure everywhere the hands share a beam: the two staves are read once more, at another size
        retry = {n + 0.5: again[n] for n in pairs if n in again and any(joined[n]) and (
            first[n] is None or any(j and mark < 3 for j, mark in zip(joined[n], first[n][2])))}
        read2 = {**read, **_predict_all(retry, None, msg, page_of={k: todo[int(k)][0][0] for k in retry})}
        for n, n2 in pairs.items():
            second = _two_staves(score, todo, n, n2, read2, joined[n]) if n + 0.5 in retry else None
            grand.update(_read_grand(score, todo, n, n2, read, joined.get(n), [first[n], second]))
    except Exception as ex:  # noqa: BLE001 — each staff keeps its own reading
        if type(ex).__name__ == "Cancelled":
            raise
    split_lines: dict = {}   # HOMR alone: lines where HOMR finds another number of measures
    lenient: dict = {}       # HOMR/PS: lines where PartiScan has wrong measures (their number)
    for n, ((pg, _si), ms, bad) in enumerate(todo):
        if n not in jobs:
            continue  # unreadable page
        hm = read.get(n)
        st["lignes"] += 1
        if everything and hm:
            st["chiffrages"] = st.get("chiffrages", 0) + _take_homr_time(score, ms, hm)
        shared: set = set()      # measures taken from the reading of the two staves of a keyboard or a harp
        if n in grand:
            hm, shared, alone = grand[n]
            if alone:
                bad = [(pi, mi) for k, (pi, mi, _) in enumerate(ms) if k in shared and (pi, mi) in bad]
            st["deux_portees"] = st.get("deux_portees", 0) + len(shared)
        ms, hm = _without_rest_blocks(score, ms, hm)
        if not ms:
            continue  # nothing but a rest of several measures
        kept = {(pi, mi) for pi, mi, _ in ms}
        bad = [t for t in bad if t in kept]
        if not hm or len(hm) != len(ms):
            if everything:
                st["non_alignees"] += 1
                st["mesures_fausses"] += len(bad)
                if hm and (len(hm) > len(ms) or pure):
                    # HOMR finds more measures (barline missed by PartiScan, which does not invent any): see below
                    split_lines[(pg, _si)] = (ms, hm)
                if hm and not pure:
                    # HOMR/PS: PartiScan's line has wrong measures (length, or absurd notes): HOMR's cut is
                    # taken if it has fewer wrong measures (_take_homr_measures)
                    ps_bad = sum(1 for pi_, mi_, _ in ms if score.parts[pi_].measures[mi_].events and (
                        check_measure(score, pi_, mi_) or _ps_absurd(score, pi_, mi_)))
                    if ps_bad:
                        split_lines[(pg, _si)] = (ms, hm)
                        lenient[(pg, _si)] = ps_bad
            continue
        st["deux_voix"] = st.get("deux_voix", 0) + _mend_two_voices(score, ms, hm, shared)
        st["triolets"] = st.get("triolets", 0) + _mark_silent_triplets(score, ms, hm, shared, pure)
        idx = {(pi, mi): k for k, (pi, mi, _) in enumerate(ms)}
        if not pure:
            st["cles_ligne"] = st.get("cles_ligne", 0) + _match_line_clef(score, ms, hm)
        try:
            hclefs = _homr_clefs(score, ms, hm)
        except Exception:  # noqa: BLE001
            hclefs = [None] * len(hm)
        # clef in force after the line, before HOMR: a clef taken from HOMR must not run into the next line,
        # whose notes were read with the clef printed at its start
        lp_, lm_, _ = ms[-1]
        after_ = None
        if lm_ + 1 < len(score.parts[lp_].measures):
            after_ = score.attributes_at(score.parts[lp_], lm_ + 1)[0]
        if full_mode and not everything:
            # separate part: HOMR reads an isolated staff better; its measure is taken wherever it fills the
            # measure exactly
            bad = [(pi, mi) for pi, mi, _ in ms
                   if score.parts[pi].measures[mi].events
                   and not any(e.measure_rest for e in score.parts[pi].measures[mi].events)]
        elif ALTERS:
            for k, (pi, mi, _) in enumerate(ms):
                if (pi, mi) not in bad:
                    st["alterations"] += _adopt_alterations(score, pi, mi, hm[k])
        for pi, mi in bad:
            st["mesures_fausses"] += 1
            part = score.parts[pi]
            m = part.measures[mi]
            new = copy.deepcopy(hm[idx[(pi, mi)]].events)
            if not new:
                continue
            old_events = list(m.events)
            if not pure:
                if len({e.voice for e in new}) > 1 and not any(e.is_rest for e in old_events) and \
                        idx[(pi, mi)] not in shared:
                    # two voices, no rest seen by PartiScan: those written by HOMR only fill a voice
                    for e in new:
                        if e.is_rest:
                            e.hidden = True
                if check_measure(score, pi, mi):
                    _complete_voices(score, part, mi, new)   # (a correct PartiScan measure stays)
            if any(getattr(e, "clef", None) is not None for e in old_events) and not pure and (not everything):
                # clef change in the middle of the measure, read by PartiScan: HOMR, which misses it, would
                # read the end of the measure in the old clef
                st["cles"] = st.get("cles", 0) + 1
                continue
            if everything:
                # HOMR reads (whole-measure) rests poorly: PartiScan's stay; a HOMR measure with a wrong
                # rhythm does not replace a correct PartiScan measure
                if any(e.measure_rest for e in old_events) and not pure and idx[(pi, mi)] not in shared:
                    continue
                old_ok = not check_measure(score, pi, mi)
                m.events = new
                if old_ok and check_measure(score, pi, mi) and not pure and not _ps_absurd(score, pi, mi, old_events):
                    m.events = old_events
                    continue
                if old_ok and _clef_shift(old_events, new) and not pure and \
                        (not everything):
                    # (HOMR alone: its reading is taken, with the clefs it saw — small clef at the end of a
                    # measure, now kept: PartiScan placed it at the start of the measure, notes shifted)
                    # same rhythm, all notes shifted by the same interval: HOMR did not see a clef change
                    # (small clef at the end of a measure, C clef) that PartiScan read; its pitches stay
                    m.events = old_events
                    st["cles"] = st.get("cles", 0) + 1
                    continue
            else:
                if any(e.measure_rest for e in new):
                    continue
                old = m.events
                m.events = new
                if check_measure(score, pi, mi):
                    m.events = old
                    continue
            try:
                hc_ = hclefs[idx[(pi, mi)]]
                ps_ = score.attributes_at(part, mi)[0]
                if everything and hc_ is not None and hc_.sign in "GFC" and ps_.sign in "GFC" and \
                        hc_ != ps_:
                    # HOMR alone: the change of clef it saw (often a small clef at the end of the previous
                    # measure, that PartiScan missed) is taken with its notes; the pitches are those of the
                    # original
                    m.clef = hc_
                    st["cles_reprises"] = st.get("cles_reprises", 0) + 1
                else:
                    # pitches computed by HOMR with a clef PartiScan does not have: written place kept
                    st["place_ecrite"] = st.get("place_ecrite", 0) + to_written_place(
                        m.events, hc_, ps_, drop_clefs=not everything)
                    if idx[(pi, mi)] in shared and not any(getattr(e, "clef", None) is not None
                                                           for e in old_events + new):
                        _heads_place(old_events, new)
            except Exception:  # noqa: BLE001
                pass
            try:
                _give_positions(m, old_events, new)
            except Exception:  # noqa: BLE001 — positions approximatives seulement
                pass
            try:
                _give_lyrics(m, old_events, new)
            except Exception:  # noqa: BLE001
                pass
            try:
                give_beams(score, part, mi, old_events, new)
                beam_graces(m)
            except Exception:  # noqa: BLE001
                pass
            for e in new:
                e._homr = True
            # markings attached to the replaced notes: on the new note at the same place (that of the marking
            # read under the note, otherwise that of its former note), at the start of the measure failing that
            ids = {e.id for e in new}
            old_x = {e.id: e.bbox.x + e.bbox.w / 2 for e in old_events if e.bbox is not None}
            cands = [e for e in new if e.bbox is not None and not e.grace]
            sp_ = (m.bbox.h / 4.0) if m.bbox is not None and m.bbox.h else 30.0
            for d in m.directions:
                if d.event_id and d.event_id in ids:
                    continue
                x = None
                if d.kind in ("dynamic", "dyntext") and d.bbox is not None and not d.after:
                    x = d.bbox.x + d.bbox.w / 2
                elif d.event_id in old_x:
                    x = old_x[d.event_id]
                d.event_id = None
                if x is None or not cands:
                    continue
                e = min(cands, key=lambda e: abs(e.bbox.x + e.bbox.w / 2 - x))
                if abs(e.bbox.x + e.bbox.w / 2 - x) <= 3 * sp_:
                    d.event_id, d.voice = e.id, e.voice
            respell_measure(score, part, mi)
            st["remplacees"] += 1
        if after_ is not None:
            m_next = score.parts[lp_].measures[lm_ + 1]
            if m_next.clef is None and score.attributes_at(score.parts[lp_], lm_ + 1)[0] != after_:
                m_next.clef = after_
    if split_lines and not os.environ.get("PS_NOHOMRSPLIT"):
        try:
            _take_homr_measures(project, lines, split_lines, st, pure=pure, lenient=lenient)
        except Exception:  # noqa: BLE001 — the reading stays as it is
            import traceback
            traceback.print_exc()
    if progress:
        progress(len(todo), len(todo), "Vérification des mesures fausses pour améliorer la reconnaissance…")
    try:
        from ..crashlog import log as _log
        t3 = _time.perf_counter()
        _log(f"HOMR : {t3 - t0:.1f} s pour {len(jobs)} ligne(s) lue(s) sur {len(lines)} "
             f"({st.get('silencieuses', 0)} silencieuse(s) sautée(s)) ; images {t1 - t0:.1f} s, "
             f"lecture {t2 - t1:.1f} s ({homr_workers(max(1, len(jobs)))} en parallèle, "
             f"{_threads_per_model() or 'auto'} fil(s) chacune), reprise {t3 - t2:.1f} s"
             + (" [HOMR seul, sans PartiScan]" if pure else " [mode HOMR/PS]" if everything else "")
             + _enc_note(_EI)
             + (f" ; systèmes redécoupés comme HOMR : {st['systemes_redecoupes']}"
                if st.get("systemes_redecoupes") else "")
             + (f" ; systèmes à vérifier (découpage différent) : {st['systemes_a_verifier']}"
                if st.get("systemes_a_verifier") else ""))
    except Exception:  # noqa: BLE001
        pass
    return st
