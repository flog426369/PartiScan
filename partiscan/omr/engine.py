"""Reading engine: chains preprocessing, staff detection, symbol recognition and the assembly
of the complete score."""
from __future__ import annotations

import os
import re

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Optional

import numpy as np

from ..model import (BBox, Clef, Event, Measure, PageImage, Part, Pitch, Score, StaffInfo, renumber,
                     respell_measure)
from ..system_align import same_measures
from ..timing import voice_quarters
from .image import prepare
from .recognize import StaffResult, read_page
from .staves import PageStaves, detect_staves, remove_staff_lines


@dataclass
class PageRead:
    page: PageImage
    gray: np.ndarray
    staves: PageStaves
    results: list[StaffResult]
    warnings: list[str] = field(default_factory=list)
    instrument_names: dict = field(default_factory=dict)
    metadata: tuple = ("", "", "", "")
    restored: Optional[np.ndarray] = None  # image restored by the network (0 = ink), to display


def _os_env(k):
    import os
    return os.environ.get(k)


def read_gray_page(gray: np.ndarray, page: PageImage, deskew: bool = True,
                   expected_keys: Optional[dict] = None, text_spans=None, music_chars=None,
                   expressions: bool = True) -> PageRead:
    from . import staves as _ST
    try:
        return _read_gray_page(gray, page, deskew, expected_keys, text_spans, music_chars, expressions)
    finally:
        _ST.FORCED[0] = []   # staves added by hand: this page only
        _ST.REMOVED[0] = []
        _ST.MANUAL_SYSTEMS[0] = []


def _read_gray_page(gray: np.ndarray, page: PageImage, deskew: bool = True,
                    expected_keys: Optional[dict] = None, text_spans=None, music_chars=None,
                    expressions: bool = True) -> PageRead:
    from ..page_progress import report as _prog
    prep_ = getattr(page, "prep", None) or {}
    if prep_:
        from ..source_prep import is_geometric
        if is_geometric(prep_):
            # image straightened, cropped or rescaled in Source mode: the PDF text layer no longer matches it
            # (texts read by character recognition)
            text_spans = None
            music_chars = None
    _prog(0.02, "préparation de l'image")
    digital = bool(music_chars) or (page.source.lower().endswith(".pdf") and _is_digital(page))
    # (scan: the binarisation of prepare() only serves the straightening; the search for pale lines, which
    # detects the staves, is done only once, further down, and only if the detection finds no staff)
    gray, binary, angle = prepare(gray, deskew, pale=False)
    _prog(0.06, "recherche des portées")
    from ..params import set_scan
    set_scan(not digital)
    if not digital:
        from .image import binarize_page
        binary = binarize_page(gray, False, pale=False)
    else:
        # engraving with very thin strokes: the hairlines of open noteheads and the stems, grey after
        # rendering, disappear at the ordinary threshold; grey pixels touching a solid stroke are kept
        from .image import binarize_hysteresis
        from .staves import line_metrics
        try:
            lt_, _sp = line_metrics(binary)
        except Exception:  # noqa: BLE001
            lt_ = 3.0
        if 0 < lt_ < 2.4:
            binary = binarize_hysteresis(gray, 0.6)
    from . import staves as _ST
    _ST.FORCED[0] = list(getattr(page, "manual_staves", None) or [])
    _ST.REMOVED[0] = list(getattr(page, "removed_staves", None) or [])
    _ST.MANUAL_SYSTEMS[0] = list(getattr(page, "manual_systems", None) or [])
    ps = detect_staves(binary)
    if not ps.staves:
        # no staff: pale lines (low resolution), threshold raised in steps
        from .image import binarize_page, keep_pale_staff_lines
        b_ = binarize_page(gray, False) if not digital else keep_pale_staff_lines(gray, binary)
        if b_ is not binary:
            binary = b_
            ps = detect_staves(binary)
    bin_raw = binary  # before restoration: the network fills the gap of an "="
    _prog(0.08, "qualité de l'image")
    warnings = list(ps.warnings)
    from . import restore as R
    restored_msg = "Image restaurée par le réseau de restauration."
    pmode_ = getattr(page, "restore_mode", "") or ""   # page choice (Source mode)
    if prep_:
        pmode_ = "never"   # image already prepared in Source mode (restoration included if chosen)

    def _want(q):
        if pmode_ == "never":
            return False
        if pmode_ == "always":
            return R.available() and q != "digital"
        return R.wanted(q)
    if not digital and not ps.staves and _want("poor"):
        # no staff found on a scan (lines too pale or too broken): the image restored by the network is used
        # as the base
        try:
            from .staves import line_metrics
            lt, sp = line_metrics(binary)
            b2 = (R.restore(gray, sp + min(lt, 0.2 * sp)) < 128).astype(np.uint8)
            ps2 = detect_staves(b2)
            if ps2.staves:
                binary, ps = b2, ps2
                warnings = list(ps.warnings) + [restored_msg]
                page.restored = True
        except Exception as ex:  # noqa: BLE001 — restoration must never block
            warnings.append(f"Restauration impossible ({type(ex).__name__} : {ex}).")
    if ps.staves:
        from .image import despeckle
        from ..quality import classify, measure
        if digital:
            page.quality, page.quality_metrics = "digital", {}
        else:
            page.quality_metrics = measure(gray, binary, ps.staves, ps.space)
            if page.source.lower().endswith(".pdf"):
                from ..quality import pdf_native_dpi
                page.quality_metrics["native_dpi"] = pdf_native_dpi(page.source, page.source_page)
            page.quality = "poor" if page.restored else classify(page.quality_metrics)
            nd_ = page.quality_metrics.get("native_dpi", 0) or 0
            lowres_net = R.lowres_available()
            if not page.restored and pmode_ != "never" and 0 < nd_ < 170 and lowres_net:
                # low resolution: the whole image rebuilt by the dedicated network
                try:
                    b2 = (R.restore(gray, ps.space, model=R.lowres_path() if lowres_net else None) < 128
                          ).astype(np.uint8)
                    ps2 = detect_staves(b2)
                    if len(ps2.staves) == len(ps.staves):
                        binary, ps = b2, ps2
                        warnings = list(ps.warnings) + [restored_msg]
                        page.restored = True
                except Exception as ex:  # noqa: BLE001
                    warnings.append(f"Restauration impossible ({type(ex).__name__} : {ex}).")
            if not page.restored and _want(page.quality):
                _prog(0.09, "restauration de l'image")
                # guided repair: gaps filled and spots removed according to the network
                try:
                    b2 = R.guided_binary(gray, binary, ps.space, ps.staves)
                    ps2 = detect_staves(b2)
                    if len(ps2.staves) == len(ps.staves):
                        binary, ps = b2, ps2
                        warnings = list(ps.warnings) + [restored_msg]
                        page.restored = True
                except Exception as ex:  # noqa: BLE001
                    warnings.append(f"Restauration impossible ({type(ex).__name__} : {ex}).")
        _prog(0.12, "nettoyage")
        binary = despeckle(binary, ps.space)
    names: dict = {}
    meta = ("", "", "", "")
    if abs(angle) >= 0.05:
        text_spans = music_chars = None  # straightened page: the text layer no longer matches
    ocr_used = False
    if not text_spans and ps.staves:
        # scan without a text layer, or digital PDF whose text is drawn (outlines, no characters): OCR of the
        # margin (instrument names) and of the top of the page
        ocr_used = True
        from .text import OCR_ENABLED, ocr_available, ocr_spans
        from ..perf import phase
        _prog(0.13, "lecture du texte (OCR)")
        with phase("OCR"):
            text_spans = ocr_spans(gray, ps.staves, top=(page.source_page or 0) == 0) or None
        if OCR_ENABLED[0] and not ocr_available():
            warnings.append("Lecture du texte (OCR) indisponible : module « rapidocr » non installé "
                            "(relancez lancer_partiscan.bat pour l'installer).")
    if text_spans and (not digital or ocr_used):
        # OCR layer of a scan: the OCR sometimes takes notes for text ("u-~" for a whole note on its ledger
        # lines); only real words are kept
        from .text import plausible_ocr_text
        from ..dictionaries import _ocr_fix
        x_left = min((st.x0 for st in ps.staves), default=0) + 2 if ps.staves else 0
        # name margin: abbreviation read with a digit for an "l" ("C1.", "V1.") judged once corrected;
        # elsewhere (in the music) the filter stays strict
        text_spans = [sp for sp in text_spans if plausible_ocr_text(sp.text)
                      or (sp.x1 <= x_left and (plausible_ocr_text(_ocr_fix(sp.text)) or _MARGIN_LETTERS.match(sp.text.strip())))]
    if text_spans and ps.staves:
        from .text import guess_metadata, instrument_names, mask_text
        names = instrument_names(text_spans, ps.staves)
        if not ocr_used:
            # doubtful PDF text layer (OCR layer of a sharing site): our OCR
            from .text import check_layer_names
            names, _o = check_layer_names(names, ps.staves, gray)
        # full score: last staves of a system without a name, in treble, treble, alto, bass, bass clefs → the
        # strings (clefs read on the image: the reading does not always give them)
        try:
            from ..project import Project as _P
            for sys_i in ps.systems:
                if len(sys_i) < 5:
                    continue
                labs = [names.get(i, "") for i in sys_i]
                if not any(labs):
                    # system without any name (following pages of a full score): continuity with the
                    # previous systems is enough
                    continue
                new = _P._strings_without_names(binary, ps, list(sys_i), labs)
                for i, lb in zip(sys_i, new):
                    if lb and not names.get(i):
                        names[i] = lb
        except Exception:  # noqa: BLE001
            pass
        xm = (ps.staves[0].x0 + ps.staves[0].x1) / 2
        meta = guess_metadata(text_spans, binary.shape[1], float(ps.staves[0].top(xm)))
        binary = mask_text(binary, text_spans, ps.staves)
    if ocr_used and ps.staves:
        # names written above the staves, at the start of the system (19th-century French editions: "Clar.",
        # "Bⁿˢ", "Vⁿˢ"), for systems without names in the margin
        try:
            bare = [sy for sy in ps.systems if not any(names.get(i) for i in sy)]
            if bare:
                from .text import ocr_above_names
                from ..perf import phase as _ph
                with _ph("OCR"):
                    above = ocr_above_names(gray, [ps.staves[i] for sy in bare for i in sy])
                for sy in bare:
                    got = {i: above[i] for i in sy if above.get(i)}
                    if not got:
                        continue
                    names.update(got)
                    if len(sy) >= 5:
                        from ..project import Project as _P
                        labs = [names.get(i, "") for i in sy]
                        for i, lb in zip(sy, _P._strings_without_names(binary, ps, list(sy), labs)):
                            if lb and not names.get(i):
                                names[i] = lb
        except Exception:  # noqa: BLE001 — never blocking
            pass
    if angle:
        warnings.append(f"Page redressée de {angle:.1f}°.")
    d = ps.space
    if ps.staves and d < 9:
        warnings.append("Résolution insuffisante : les portées sont trop petites (interligne "
                        f"{d:.0f} px). Utilisez au moins 300 dpi.")
    _prog(0.18, "retrait des lignes")
    removed = remove_staff_lines(binary, ps.staves)
    from ..perf import phase
    with phase("symboles"):
        from . import recognize as _RC
        nd = (page.quality_metrics or {}).get("native_dpi", 0) or 0
        lowres = (0 < nd < 170 or page.source.startswith("Capture")) and not digital
        _RC.LOWRES_GRAY[0] = gray if lowres and gray.shape == binary.shape else None
        try:
            results = read_page(binary, removed, ps, page.index, expected_keys,
                                skip=skipped_staves(page, ps)) if ps.staves else []
        finally:
            _RC.LOWRES_GRAY[0] = None
    if results and not digital:
        try:
            from . import column_time
            column_time.keep(page, results, column_time.superposed_time_signatures(results, removed, ps.space))
            column_time.single_time_signatures(results, removed)
            from .faint_bars import faint_barlines
            faint_barlines(results, removed)
        except Exception:  # noqa: BLE001 — never blocking
            pass
    if results:
        try:
            from .shared_bars import two_staff_barlines
            two_staff_barlines(results, binary)
        except Exception:  # noqa: BLE001 — never blocking
            pass
    if results and not digital:
        try:
            from .recognize import column_time_signatures
            column_time_signatures(results, removed, gray, ps)
        except Exception:  # noqa: BLE001 — never blocking
            pass
        try:
            # key signature looked for at its places, on all the staves of the system
            from . import key_signs
            with phase("armures"):
                key_signs.read_page_keys(results, removed, ps.space)
        except Exception:  # noqa: BLE001 — never blocking
            import traceback
            traceback.print_exc()
    _prog(0.91, "voltes, paroles")
    if music_chars and results:
        from .recognize import text_time_signatures, text_tuplets
        text_time_signatures(results, music_chars, ps.space)
        text_tuplets(results, music_chars, ps.space)
    if results:
        from .voltas import read_voltas
        try:
            read_voltas(binary, results, ps.space, text_spans)
        except Exception as ex:  # noqa: BLE001 — never blocking
            warnings.append(f"Voltes non lues ({type(ex).__name__} : {ex}).")
    if text_spans and results:
        from .lyrics import read_lyrics
        try:
            used = read_lyrics(text_spans, results, ps.space, binary)
            if used:
                text_spans = [sp for sp in text_spans if id(sp) not in used]
        except Exception as ex:  # noqa: BLE001 — never blocking
            warnings.append(f"Paroles non lues ({type(ex).__name__} : {ex}).")
    if expressions and results and (not digital or ocr_used) \
            and not any(ev.lyrics for r_ in results for _x, ev in r_.events):
        # scan (or drawn text): lyrics read by the OCR under each staff
        _prog(0.92, "paroles (OCR)")
        try:
            from .text import ocr_lyric_spans
            from .lyrics import read_lyrics
            with phase("OCR"):
                lsp = ocr_lyric_spans(gray, removed, ps.staves, results, d)
            if lsp:
                read_lyrics(lsp, results, ps.space, removed)
        except Exception as ex:  # noqa: BLE001 — never blocking
            warnings.append(f"Paroles non lues ({type(ex).__name__} : {ex}).")
    _prog(0.93, "indications écrites (OCR)")
    if expressions and results and not digital:
        # written indications of a scan (tempos, "cresc.", "Solo"…): targeted OCR
        from .text import ocr_direction_spans
        try:
            with phase("OCR"):
                extra = ocr_direction_spans(gray, removed, ps.staves, results, d)
            if extra:
                text_spans = list(text_spans or []) + extra
        except Exception as ex:  # noqa: BLE001
            warnings.append(f"Indications écrites non lues ({type(ex).__name__} : {ex}).")
    if results:
        from .tempo_eq import fix_tempo_equations
        try:
            fix_tempo_equations(results, bin_raw if bin_raw.shape == removed.shape else removed,
                                ps.staves, d, text_spans, gray)
        except Exception as ex:  # noqa: BLE001 — never blocking
            warnings.append(f"Tempos non vérifiés ({type(ex).__name__} : {ex}).")
    _prog(0.95, "nuances, articulations")
    if expressions and results:
        from .expressions import read_marks
        try:
            read_marks(removed, ps.staves, d, results, text_spans, music_chars)
        except Exception as ex:  # noqa: BLE001 — indications must never block reading
            warnings.append(f"Indications non lues ({type(ex).__name__} : {ex}).")
        if not digital:
            from . import tempo_text
            try:
                with phase("OCR"):
                    tempo_text.place(tempo_text.read(gray, removed, ps.staves, ps.systems, d, text_spans),
                                     results, ps.systems, d)
            except Exception as ex:  # noqa: BLE001
                warnings.append(f"Indications écrites non lues ({type(ex).__name__} : {ex}).")
    page.height, page.width = gray.shape
    page.staff_space = float(d)
    page.staves = []
    for si, sys_ in enumerate(ps.systems):
        for k, idx in enumerate(sys_):
            st = ps.staves[idx]
            xm = (st.x0 + st.x1) / 2
            page.staves.append(StaffInfo(lines=[float(v) for v in st.line_ys(xm)], x0=st.x0, x1=st.x1,
                                         system=si, part_index=k, label=(names or {}).get(idx, "") or ""))
    _prog(1.0, "end")
    page.read = True
    page.message = " ".join(warnings)
    restored_img = np.where(binary > 0, 0, 255).astype(np.uint8) if page.restored else None
    out = PageRead(page, gray, ps, results, warnings, names, meta, restored_img)
    # shapes of the clefs at the start of the staves (assembly vote), on the binary image already computed:
    # re-binarising it cost as much as reading the symbols
    out._clef_bin = bin_raw if bin_raw.shape == gray.shape else None
    try:
        precompute_clef_shapes(out)
    except Exception:  # noqa: BLE001
        pass
    out._clef_bin = None
    return out


def skipped_staves(page, ps) -> dict:
    """Systems corrected by hand: staves of the systems that did not change, not re-read (their
    measures are put back after the reading). page.skip_systems: [{"mids": middles of the staves,
    "bars": [[x, width, number]]}]. Returns {staff index: bars}."""
    plan = list(getattr(page, "skip_systems", None) or [])
    if not plan or not ps.staves:
        return {}
    d = float(ps.space or 20.0)
    out = {}
    used = set()
    for sys_ in ps.systems:
        mids = []
        for i in sys_:
            st = ps.staves[i]
            ys = [float(v) for v in st.line_ys((st.x0 + st.x1) / 2)]
            mids.append(sum(ys) / len(ys) if ys else 0.0)
        for j, ent in enumerate(plan):
            om = sorted(float(v) for v in ent.get("mids") or [])
            if j in used or len(om) != len(mids) or not ent.get("bars"):
                continue
            if all(abs(a - b) <= 1.5 * d for a, b in zip(om, sorted(mids))):
                used.add(j)
                for i in sys_:
                    out[i] = [list(b) for b in ent["bars"]]
                break
    return out


def _is_digital(page: PageImage) -> bool:
    import os
    from ..quality import pdf_page_is_digital
    return not page.turns % 4 and os.path.exists(page.source) and pdf_page_is_digital(page.source, page.source_page)


# ----------------------------------------------------------------- assemblage
def _assign_voices(m: Measure, staff_space: float) -> None:
    """Splits two voices when up/down stems coexist at the same place."""
    notes = [e for e in m.events if not e.is_rest and e.bbox and not e.grace]
    ups = [e for e in notes if e.stem == "up"]
    downs = [e for e in notes if e.stem == "down"]
    if not ups or not downs:
        return
    simult = 0
    for u in ups:
        for dn in downs:
            if abs((u.bbox.x + u.bbox.w / 2) - (dn.bbox.x + dn.bbox.w / 2)) < 0.8 * staff_space:
                simult += 1
    if simult < 2:
        return
    mid_y = np.mean([e.bbox.y + e.bbox.h / 2 for e in notes])
    for e in m.events:
        if e.is_rest:
            e.voice = 1 if (e.bbox and e.bbox.y + e.bbox.h / 2 < mid_y) else 2
        else:
            e.voice = 1 if e.stem == "up" else 2
    # grace notes: voice of the note they precede
    for i, e in enumerate(m.events):
        if e.grace:
            nxt = next((x for x in m.events[i + 1:] if not x.grace), None)
            e.voice = nxt.voice if nxt is not None else 1
    # if a voice has no notes, back to a single voice
    if not any(e.voice == 2 and not e.is_rest for e in m.events):
        for e in m.events:
            e.voice = 1


def _split_two_voices(m: Measure, expected) -> None:
    """Two sections on one staff (full score) whose notes do not fall together: if the single
    voice overflows, the events are distributed into two voices — stems up in voice 1, stems
    down in voice 2, stemless notes (whole notes) and rests where both voices add up
    (exhaustive search, few elements)."""
    if m.voices() != [1] or not m.bbox:
        return
    evs = [e for e in m.events if not e.grace]
    total = sum((e.quarters() for e in evs), Fraction(0))
    ups = [e for e in evs if not e.is_rest and e.stem == "up"]
    downs = [e for e in evs if not e.is_rest and e.stem == "down"]
    free = [e for e in evs if e.is_rest or not e.stem]
    if total <= expected or not (ups or downs) or (not ups or not downs) and not any(
            not e.is_rest for e in free):
        return
    if len(free) > 10:
        return
    mid = m.bbox.y + m.bbox.h / 2

    def q(e):
        return expected if e.measure_rest else e.quarters()

    q_up = sum((q(e) for e in ups), Fraction(0))
    q_dn = sum((q(e) for e in downs), Fraction(0))
    best = None
    from itertools import product
    # a whole rest may belong to a 3rd section that is silent (voice 3)
    opts = [(1, 2, 3) if e.is_rest and (e.measure_rest or e.duration_type == "whole") else (1, 2) for e in free]
    for choice in product(*opts):
        v1f = [e for e, c in zip(free, choice) if c == 1]
        v2f = [e for e, c in zip(free, choice) if c == 2]
        v3f = [e for e, c in zip(free, choice) if c == 3]
        if len(v3f) > 1:
            continue
        q1 = q_up + sum((q(e) for e in v1f), Fraction(0))
        q2 = q_dn + sum((q(e) for e in v2f), Fraction(0))
        if q1 > expected or q2 > expected or not (ups or v1f) or not (downs or v2f):
            continue
        err = abs(q1 - expected) + abs(q2 - expected)
        # tie-break: rest placed on the side of its voice (above: voice 1), then as few voices as possible
        side = 0
        for e in free:
            if e.is_rest and e.bbox and e not in v3f:
                cy = e.bbox.y + e.bbox.h / 2
                side += (cy >= mid) != (e in v2f)
        key = (err, len(v3f), side)
        if best is None or key < best[0]:
            best = (key, v2f, v3f)
    if best is None or best[0][0] >= abs(total - expected) or best[0][0] > 0 and best[2]:
        return
    for e in best[1] + downs:
        e.voice = 2
    for e in best[2]:
        e.voice = 3
        e.measure_rest = True


def _tacet_rests(m: Measure, expected) -> None:
    """Two sections on one staff, one playing, the other silent ("1st div., 2nd tacet"): a rest
    under (or over) the notes forms a second voice. Detected when the notes alone fill the
    measure and the rest would make it overflow."""
    if m.voices() != [1]:
        return
    evs = [e for e in m.events if not e.grace]
    notes = [e for e in evs if not e.is_rest]
    rests = [e for e in evs if e.is_rest]
    if not notes or not rests:
        return
    qn = sum((e.quarters() for e in notes), Fraction(0))
    if qn != expected:
        return
    rq = sum((expected if e.measure_rest else e.quarters() for e in rests), Fraction(0))
    if rq not in (expected,) and not all(e.duration_type == "whole" or e.measure_rest for e in rests):
        return
    for e in rests:
        e.voice = 2
        if e.duration_type == "whole" or rq == expected and len(rests) == 1:
            e.measure_rest = True


def _centered(e, m) -> bool:
    """Sign in the middle of its measure (between 30 and 70% of the width); without a frame: yes."""
    if e.bbox is None or m.bbox is None or m.bbox.w <= 0:
        return True
    c = (e.bbox.x + e.bbox.w / 2 - m.bbox.x) / m.bbox.w
    return 0.3 <= c <= 0.7


def _fix_rhythm(score: Score, part: Part, mi: int) -> None:
    """Simple rhythmic corrections ("rhythm adjustment"):
    - a lone rest in a measure becomes a whole-measure rest;
    - implicit triplets: groups of 3 beamed eighths when the measure overflows by exactly the
      expected amount."""
    m = part.measures[mi]
    expected = score.expected_quarters(part, mi)
    # breve (8 beats) impossible in a shorter measure: misread symbol; alone in its voice in a 4-beat measure,
    # it is a whole note (head widened by its ledger line)
    if expected == 4:
        for e in m.events:
            if e.duration_type == "breve" and not e.is_rest and not e.measure_rest and \
                    all(o is e or o.voice != e.voice or o.grace for o in m.events):
                e.duration_type = "whole"
    m.events = [e for e in m.events if not (e.duration_type == "breve" and not e.is_rest
                                             and expected < 8 and not e.measure_rest)]
    _split_two_voices(m, expected)
    _tacet_rests(m, expected)
    for v in m.voices():
        evs = m.voice_events(v)
        if len(evs) == 1 and evs[0].is_rest and evs[0].duration_type in ("whole", "half") \
                and expected != evs[0].quarters():
            if evs[0].duration_type == "whole" or expected == 2:
                evs[0].measure_rest = True
            elif expected > 2 and \
                    len([e for e in m.events if not e.grace]) == 1 and _centered(evs[0], m):
                # lone block in the middle of a 4- (or 6-) beat measure, read as a "half rest" (block sitting
                # on the line: ink, erased line): it is the whole-measure rest (baritone saxophone, flute:
                # dotted half rests flagged as wrong)
                evs[0].duration_type, evs[0].dots = "whole", 0
                evs[0].measure_rest = True
        q = voice_quarters(m, v)
        if q != expected:
            # tuplets proposed by the recognition (digit 5, 6…): applied if they make the measure correct
            cands: dict = {}
            for e in evs:
                tc = getattr(e, "_tuplet_cand", None)
                if tc and not e.tuplet:
                    cands.setdefault(tc[2], (tc[0], tc[1], []))[2].append(e)
            from itertools import combinations
            groups_ = list(cands.values())
            done_ = False
            for r_ in range(1, len(groups_) + 1):
                for combo in combinations(groups_, r_):
                    gain = sum(sum(e.quarters() for e in g) * (1 - Fraction(nrm, act)) for act, nrm, g in combo)
                    if q - gain == expected:
                        for act, nrm, g in combo:
                            for e in g:
                                e.tuplet = (act, nrm)
                        q = voice_quarters(m, v)
                        done_ = True
                        break
                if done_:
                    break
        if q - expected == Fraction(1, 2):
            # measure too long by an eighth: often the last eighth of a beamed group read as a quarter (badly
            # connected beam, old engraving). A quarter starting off the beat just after eighths is looked
            # for.
            pos = Fraction(0)
            cands = []
            prev = None
            for e in evs:
                if (not e.is_rest and e.duration_type == "quarter" and not e.dots and not e.tuplet
                        and prev is not None and prev.duration_type == "eighth" and prev.beam_group
                        and not e.beam_group and pos.denominator != 1):
                    cands.append(e)
                pos += e.quarters()
                prev = e
            if len(cands) == 1:
                cands[0].duration_type = "eighth"
                cands[0].beam_group = None
                q = voice_quarters(m, v)
        if q > expected:
            groups: dict[str, list[Event]] = {}
            for e in evs:
                if e.beam_group and not e.tuplet:
                    groups.setdefault(e.beam_group, []).append(e)
            triples = [g for g in groups.values() if len(g) == 3 and len({e.duration_type for e in g}) == 1
                       and not any(e.dots for e in g)]
            # implicit triplets: the whole measure is in groups of three; a group of 2 or 4 of the same value
            # next to it rather indicates a misread note
            types3 = {g[0].duration_type for g in triples}
            if any(len(g) in (2, 4) and g[0].duration_type in types3 for g in groups.values()):
                triples = []
            # implicit quintuplets, sextuplets, septuplets (digit not read): beamed group of 5, 6 or 7 equal
            # values
            others = [g for g in groups.values() if len(g) in (5, 6, 7) and len({e.duration_type for e in g}) == 1
                      and not any(e.dots for e in g)]
            cands_ = [(g, 3, 2) for g in triples] + [(g, len(g), TUPLET_NORMAL_.get(len(g), 4)) for g in others]
            # group that already fits the measure (6 eighths = half a 6/4 measure, 3 eighths = one beat of
            # 6/8): normal grouping, not a tuplet — the overflow comes from an extra note (accidental, sign
            # read as a note)
            def _natural(g):
                gq = sum((e.quarters() for e in g), Fraction(0))
                return gq > 0 and (expected / gq).denominator == 1
            cands_ = [c for c in cands_ if not _natural(c[0])]
            # only if the measure adds up: otherwise the overflow comes from another reading error and
            # invented tuplets would make it worse
            from itertools import combinations
            done = False
            for r in range(1, min(len(cands_), 6) + 1):
                for combo in combinations(cands_, r):
                    gain = sum(sum(e.quarters() for e in g) * (1 - Fraction(nrm, act)) for g, act, nrm in combo)
                    if q - gain == expected:
                        for g, act, nrm in combo:
                            for e in g:
                                e.tuplet = (act, nrm)
                        done = True
                        break
                if done:
                    break
            q = voice_quarters(m, v)
            if q > expected:
                # whole voice in triplets where only the first group carries its digit (two voices on one
                # staff: "3" written for a single voice, or omitted after the first): the remaining equal
                # values, by multiples of 3
                rest_ = [e for e in evs if not e.tuplet and not e.grace and not e.measure_rest]
                if rest_ and len(rest_) % 3 == 0 and len({e.duration_type for e in rest_}) == 1 \
                        and any(e.tuplet == (3, 2) for e in m.events) \
                        and not any(e.dots for e in rest_):
                    gain = sum((e.quarters() for e in rest_), Fraction(0)) / 3
                    if q - gain == expected:
                        for e in rest_:
                            e.tuplet = (3, 2)


TUPLET_NORMAL_ = {5: 4, 6: 4, 7: 4}


def _share_fermatas(score: Score) -> int:
    """Full score: a fermata applies to the whole orchestra. One read on a part is carried over,
    at the same time in the measure, to the other parts (note or rest covering that time,
    voice 1). Returns the number of additions."""
    n = 0
    if len(score.parts) < 2:
        return 0
    n_meas = max(len(p.measures) for p in score.parts)

    def timeline(m):
        t = Fraction(0)
        out = []
        for e in m.voice_events(1):
            if e.grace:
                continue
            q = e.quarters() if not e.measure_rest else Fraction(10 ** 6)
            out.append((t, t + q, e))
            t += q
        return out
    for mi in range(n_meas):
        onsets = set()
        for p in score.parts:
            if mi < len(p.measures):
                for t0, _, e in timeline(p.measures[mi]):
                    if e.fermata:
                        onsets.add(t0)
        for t in onsets:
            for p in score.parts:
                if mi >= len(p.measures):
                    continue
                for t0, t1, e in timeline(p.measures[mi]):
                    if t0 <= t < t1:
                        if not e.fermata:
                            e.fermata = True
                            n += 1
                        break
    return n


def _drop_cue_measures(score: Score) -> int:
    """Full score: measure whose notes are all small (cue notes, "Bs. Cl." written in the tuba
    part): the instrument is silent, whole-measure rest."""
    n = 0
    for part in score.parts:
        for m in part.measures:
            notes = [e for e in m.events if not e.is_rest and not e.grace]
            if notes and all(getattr(e, "_cue", False) for e in notes):
                r = Event(kind="rest", duration_type="whole", measure_rest=True)
                r.bbox = m.bbox
                m.events = [r]
                n += 1
    return n


def _clean_rest_measures(score: Score) -> int:
    """Full score: missed or duplicate whole-measure rests.
    - measure left empty (whole rest not seen, often welded to a line on a scan):
      whole-measure rest;
    - two whole-measure rests in the same voice: only one;
    - whole-measure rest and notes in the same voice, the notes filling the measure: the rest
      is removed (neighbouring rest or spot taken for a rest).
    Returns the number of measures modified."""
    n = 0
    for part in score.parts:
        for mi, m in enumerate(part.measures):
            exp = score.expected_quarters(part, mi)
            if m.repeat_bars or m.multi_rest:
                continue
            if not m.events:
                if any(len(p.measures) > mi and p.measures[mi].events for p in score.parts if p is not part):
                    r = Event(kind="rest", duration_type="whole", measure_rest=True)
                    r.bbox = m.bbox
                    m.events = [r]
                    n += 1
                continue
            changed = False
            for v in m.voices():
                evs = m.voice_events(v)
                mrs = [e for e in evs if e.measure_rest]
                others = [e for e in evs if not e.measure_rest and not e.grace]
                if len(mrs) > 1 and not others:
                    for e in mrs[1:]:
                        m.events.remove(e)
                    changed = True
                elif mrs and others:
                    q = sum((e.quarters() for e in others), Fraction(0))
                    if q == exp and any(not e.is_rest for e in others):
                        for e in mrs:
                            m.events.remove(e)
                        changed = True
            n += changed
    return n


def _infer_time_changes(score: Score) -> int:
    """Missed time signature change (illegible digit): when, from a measure on, almost all
    measures last the same value, different from the time signature in force (10 measures of
    2 beats under a 4/4…), the time signature is deduced from this duration. Separate part
    only (one staff). Returns the number of additions."""
    from fractions import Fraction
    if len(score.parts) != 1:
        return 0
    part = score.parts[0]
    ms = part.measures
    n = len(ms)
    added = 0

    def q(mi):
        m = ms[mi]
        if not m.events or any(e.measure_rest for e in m.events):
            return None
        return voice_quarters(m, 1)
    mi = 1
    while mi < n - 3:
        exp = score.expected_quarters(part, mi)
        qs = q(mi)
        if qs is None or qs == exp or ms[mi].time is not None or not (Fraction(1) <= qs <= 8) or \
                (qs * 2).denominator != 1:
            mi += 1
            continue
        # extent: up to the next written time signature
        end = next((k for k in range(mi + 1, n) if ms[k].time is not None), n)
        vals = [q(k) for k in range(mi, end)]
        vals = [v for v in vals if v is not None]
        same = sum(1 for v in vals if v == qs)
        run = 0
        for k in range(mi, min(end, mi + 3)):
            run += 1 if q(k) == qs else 0
        from collections import Counter
        mode = Counter(vals).most_common(1)[0][0] if vals else None
        if len(vals) >= 4 and run >= 2 and mode == qs and same >= 0.4 * len(vals) and \
                sum(1 for v in vals if v == exp) < 0.15 * len(vals):
            ts = (int(qs), 4) if qs.denominator == 1 else (int(qs * 2), 8)
            ms[mi].time = ts
            ms[mi]._time_deduced = True   # (from the durations only: 3/4 as well as 6/8)
            added += 1
            mi = end
            continue
        mi += 1
    return added


def _infer_time_changes_score(score: Score) -> list:
    """Full score: missed time signature change (digits after a double barline not read). From a measure on,
    the staves that play mostly last the same value, different from the time signature in force, over at
    least four measures, the old value almost absent: the time signature is deduced from this duration, at
    the first of these measures, in all parts. Returns the measures where a time signature was added."""
    from collections import Counter
    from fractions import Fraction
    if len(score.parts) < 2:
        return []
    parts = score.parts
    n = min(len(p.measures) for p in parts)
    ref = parts[0]

    def vals(mi):
        out = []
        for p in parts:
            m = p.measures[mi]
            if not m.events or any(e.measure_rest for e in m.events) or not any(not e.is_rest for e in m.events):
                continue
            out.append(voice_quarters(m, m.voices()[0]))
        return out
    added = []
    mi = 1
    while mi < n - 3:
        if any(p.measures[mi].time is not None for p in parts):
            mi += 1
            continue
        exp = score.expected_quarters(ref, mi)
        v0 = vals(mi)
        if len(v0) < 2 or v0.count(exp) > 0.3 * len(v0):
            mi += 1
            continue
        end = next((k for k in range(mi + 1, n) if any(p.measures[k].time is not None for p in parts)), n)
        # extent of the new value: as long as the old one stays rare
        k = mi
        pool = []
        while k < end:
            if k > mi and \
                    ref.measures[k - 1].barline_right in ("light-light", "light-heavy", "heavy", "heavy-light"):
                break   # double barline: a new section (often a new time signature) starts here
            v = vals(k)
            if v and v.count(exp) > 0.3 * len(v):
                break
            pool += v
            k += 1
        if k - mi < 4 or len(pool) < 8:
            mi += 1
            continue
        qs, cnt = Counter(pool).most_common(1)[0]
        if qs == exp or cnt < 0.35 * len(pool) or not (Fraction(1) <= qs <= 12) or (qs * 2).denominator != 1 \
                or pool.count(exp) > 0.1 * len(pool):
            mi += 1
            continue
        ts = (int(qs), 4) if qs.denominator == 1 else (int(qs * 2), 8)
        at = mi
        if mi > 1 and \
                any(p.measures[mi - 1].time == ts for p in parts):
            # the time signature read on some staves only, one measure earlier (just after the double barline):
            # that is where it starts, for all the parts
            at = mi - 1
        for p in parts:
            p.measures[at].time = ts
            if at < mi:
                p.measures[mi].time = None
        added.append(at)
        mi = k
    return added


def assemble(pages: list[PageRead], title: str = "", composer: str = "",
             part_names: Optional[list[str]] = None, defaults: bool = True,
             kind: str = "", specs=None, staves_per_system: int = 0, carry=None,
             short_names=(), singers=()) -> tuple[Score, list[str]]:
    """Assembles the read pages into a score. kind: "part" (separate part) or "score" (full
    score); specs: validated full-score parts (layout.PartSpec), assigned to the staves from
    their names. staves_per_system: separate part, number of staves of the instrument
    confirmed by the user (the staves of each page are grouped accordingly). short_names: instruments
    whose two-letter abbreviation comes back in the score (dictionaries.recurring_short_names). singers: names that
    the user said to be those of singers (layout.role_key)."""
    score = Score(title=title, composer=composer)
    score.kind = kind
    if pages and not (title or composer):
        score.title, score.subtitle, score.composer = pages[0].metadata[:3]
    regroup = staves_per_system if (staves_per_system > 0 and not specs and kind != "score") else 0
    if part_names is None and pages and pages[0].staves.systems and not specs:
        sys0 = pages[0].staves.systems[0]
        if regroup:
            sys0 = regroup_systems(pages[0].staves.systems, regroup)[0]
        nm = pages[0].instrument_names
        if any(i in nm for i in sys0):
            part_names = [nm.get(i, f"Portée {k + 1}") for k, i in enumerate(sys0)]
        elif len(sys0) == 1 and len(pages[0].metadata) > 3 and pages[0].metadata[3]:
            part_names = [pages[0].metadata[3]]  # separate part: name at the top left
    warnings: list[str] = []
    parts: list[Part] = []
    state: dict = {}
    if carry and specs:
        # continuation of a batch reading: staff assignment of the last read system (same number of staves:
        # same instruments), learned names, current clefs and key signatures; without this, the 1st page of a
        # batch restarted without any reference (e.g. viola and basso continuo taken for extra violin staves)
        import copy as _copy
        state.update(_copy.deepcopy(carry))
    if specs:
        from .. import dictionaries as _dic
        # two-letter names seen on several systems, here, on the pages read before or on the whole score (short_names):
        # sure enough to bring in a new instrument
        state["_short_names"] = set(state.get("_short_names") or ()) | set(short_names) | _dic.recurring_short_names(
            [(pr.instrument_names or {}).get(i, "") for i in sy] for pr in pages for sy in pr.staves.systems)
        state["_sung_names"] = set(state.get("_sung_names") or ()) | _sung_names(pages) | set(singers)
    # multi-measure rests: not in a full score, nor in a part over several staves (piano) where a number above
    # a rest would make only one of the staves skip measures
    allow_multi = kind != "score" and (staves_per_system < 2)
    specs = list(specs) if specs else None
    if specs:
        for k, sp in enumerate(specs):
            parts.append(Part(id=f"P{k + 1}", name=sp.name, number=sp.number))
    for pr in pages:
        score.pages.append(pr.page)
        if specs is not None:
            pr.page.uncertain_systems = []
            pr.page.checked_cells = []
            pr.page.confirm = []   # (this reading finds the reasons again)
        ps = pr.staves
        res_by_idx = {r.staff.index: r for r in pr.results}
        systems = regroup_systems(ps.systems, regroup) if regroup else ps.systems
        for si, sys_ in enumerate(systems):
            if specs is not None:
                _assemble_system_by_name(score, parts, specs, state, pr, si, sys_, res_by_idx, allow_multi,
                                         warnings)
                continue
            if len(sys_) > len(parts):
                for k in range(len(parts), len(sys_)):
                    name = part_names[k] if part_names and k < len(part_names) else f"Portée {k + 1}"
                    parts.append(Part(id=f"P{k + 1}", name=name))
                    if any(p.measures for p in parts[:k]):
                        # empty measures to align the new part
                        n = len(parts[0].measures)
                        for _ in range(n):
                            parts[k].measures.append(Measure())
            if len(sys_) < len(parts):
                warnings.append(f"Page {pr.page.index + 1}, système {si + 1} : {len(sys_)} portée(s) au lieu de "
                                f"{len(parts)}. Attribution de haut en bas.")
            sys_measures = []
            for k, idx in enumerate(sys_):
                r = res_by_idx.get(idx)
                if r is None:
                    continue
                st_ = state.setdefault(k, {"clef": None, "key": None, "time": None})
                ms = _staff_measures(score, parts[k], st_, r, pr, first_system=(si == 0),
                                     allow_multirest=allow_multi)
                sys_measures.append((k, ms))
            # alignment: same number of measures in each staff of the system
            if sys_measures:
                _align_measure_counts([ms for _, ms in sys_measures])
                _merge_lone_empty_measures([ms for _, ms in sys_measures])
                _split_missed_barlines([ms for _, ms in sys_measures])
                same_measures([ms for _, ms in sys_measures], _bar_length(state))
                counts = [len(ms) for _, ms in sys_measures]
                n = max(counts)
                if len(set(counts)) > 1:
                    warnings.append(f"Page {pr.page.index + 1}, système {si + 1} : nombre de mesures différent "
                                    f"selon les portées ({', '.join(map(str, counts))}).")
                for k, ms in sys_measures:
                    while len(ms) < n:
                        ms.append(Measure())
                    for j, m in enumerate(ms):
                        if j == 0:
                            m.new_system = True
                            m.new_page = si == 0 and pr.page.index > 0 and bool(parts[k].measures)
                        parts[k].measures.append(m)
                # missing staves in this system
                present = {k for k, _ in sys_measures}
                for k in range(len(parts)):
                    if k not in present:
                        for _ in range(n):
                            parts[k].measures.append(Measure())
    score.parts = parts
    score._carry = state
    if len(parts) > 1:
        # time signature misread on one staff (3/4 instead of 4/4): the majority wins before the rhythmic
        # corrections, which rely on the expected duration
        # (pages read after others: their first measure is judged like the following ones)
        known = [st["time"] for st in (carry or {}).values() if isinstance(st, dict) and st.get("time")]
        before = max(set(known), key=known.count) if known else (carry or {}).get("_time")
        _share_time_signatures(parts, raw=True, pages=[pr.page for pr in pages],
                               before=before if before and before[0] else None)
    _stabilise_keys(parts, together=(kind == "part" and len(parts) > 1))
    _link_open_curves(parts)
    if defaults:
        validate_time_changes(score)
    for part in parts:
        if len(parts) == 1:
            _join_split_measures(score, part)
        if part.measures and defaults:
            m0 = part.measures[0]
            m0.clef = m0.clef or Clef()
            m0.key = 0 if m0.key is None else m0.key
            if m0.time is None:
                score.time_missing = True  # initial time signature not read: provisional 4/4, to be confirmed
            m0.time = m0.time or (4, 4)
        for mi in range(len(part.measures)):
            m_ = part.measures[mi]
            if m_.repeat_bars and mi >= m_.repeat_bars and not any(not e.is_rest for e in m_.events):
                # measure repeat: content copied from the previous measure (or the two previous ones)
                from ..model import _fresh_copy
                m_.events = [_fresh_copy(e) for e in part.measures[mi - m_.repeat_bars].events]
            from .rhythm_solver import insert_tentative
            insert_tentative(score, part, mi)
            _fix_rhythm(score, part, mi)
            respell_measure(score, part, mi)
    if kind == "score":
        _drop_cue_measures(score)
        _clean_rest_measures(score)
        _share_fermatas(score)
    from .rhythm_solver import solve_score
    solve_score(score)
    if (kind or "part") == "part" and len(parts) == 1 and _infer_time_changes(score):
        warnings.append("Chiffrage déduit de la durée des mesures (chiffre illisible) : vérifiez-le.")
        for part in parts:
            for mi in range(len(part.measures)):
                _fix_rhythm(score, part, mi)
    elif kind == "score":
        got_ = _infer_time_changes_score(score)
        if got_:
            warnings.append("Chiffrage déduit de la durée des mesures (chiffre non lu) : mesure(s) "
                            + ", ".join(str(parts[0].measures[k].number) for k in got_) + " ; vérifiez-le.")
            for part in parts:
                for mi in range(len(part.measures)):
                    _fix_rhythm(score, part, mi)
    if specs:
        from ..layout import apply_specs, fix_concert_keys
        apply_specs(score, specs)
        _share_time_signatures(parts)
        if kind == "score":
            try:
                _tones_from_labels(score, pages)
            except Exception:  # noqa: BLE001 — never blocking
                pass
        fix_concert_keys(score)
        if kind == "score":
            from ..conductor_rules import apply_all
            apply_all(score)
    from ..conductor_rules import apply_general
    apply_general(score)
    from .voltas import apply_endings
    for part in parts:
        apply_endings(part)
    for part in parts:
        flags = [getattr(m, "_one_line", None) for m in part.measures]
        flags = [f for f in flags if f is not None]
        if flags and sum(flags) > len(flags) / 2:
            part.staff_lines = 1
        two = [getattr(m, "_two_lines", None) for m in part.measures]
        two = [f for f in two if f is not None]
        if two and sum(two) > len(two) / 2:
            part.staff_lines = 2
    from ..layout import fix_staff_lines
    fix_staff_lines(score)   # (a viola or a cello is never on one line)
    from .lyrics import fix_syllabic
    fix_syllabic(score)
    renumber(score)
    if len(parts) > 1:
        score.staff_groups = _staff_groups_from_pages(pages, regroup, len(parts), parts)
    if specs is not None:
        # instruments appearing during the score: placed at their place in the full score
        order = placement_order(parts)
        if order != list(range(len(parts))):
            parts[:] = [parts[k] for k in order]
            specs[:] = [specs[k] for k in order]
            moved = [p.full_name() for p in parts if hasattr(p, "_new_in")]
            warnings.append("Instrument(s) apparu(s) en cours de partition, rangé(s) à leur place : "
                            + ", ".join(moved) + ".")
        for p in parts:
            for a in ("_new_in", "_after", "_before"):
                if hasattr(p, a):
                    delattr(p, a)
        score._specs = specs
    return score, warnings


def _note_neighbours(parts, created, pr, si, sys_) -> None:
    """New part: parts of the staves surrounding it in the system where it appears (above:
    _after, below: _before), to place it at its place."""
    mp = getattr(pr, "_staff_part", None) or {}
    order = [mp.get((si, idx)) for idx in sys_]
    for pi in created:
        where = getattr(parts[pi], "_new_in", None)
        if where is None or where[1] not in sys_:
            continue
        k = sys_.index(where[1])
        above = next((order[j] for j in range(k - 1, -1, -1) if order[j] is not None and order[j] != pi), None)
        below = next((order[j] for j in range(k + 1, len(order)) if order[j] is not None and order[j] != pi),
                     None)
        parts[pi]._after = parts[above].id if above is not None else None
        parts[pi]._before = parts[below].id if below is not None else None
        parts[pi]._below_all = [parts[j].id for j in order[k + 1:] if j is not None and j != pi]


def placement_order(parts) -> list:
    """Final order of the parts: the parts appearing during the score (attribute _new_in) are
    placed just under the part of the staff above them in the system where they appear (or
    just above the one below if they open the system), instead of ending at the bottom of the
    full score. Several new parts under the same neighbour: in the usual order of a full score (the trumpets of
    page 3 above the timpani of page 2, both read under the horns), otherwise in their order of appearance."""
    from .. import dictionaries as dic

    def rank(p):
        root = extra_staff_root(p.name)[0]
        nm = dic.name_id(re.sub(r"[ \d.]+$", "", root))
        return dic.score_rank(nm) if dic.entry_of(nm) else None

    def under(q, p):
        """p goes under q, new part of the same neighbour."""
        a, b = rank(q), rank(p)
        return a is None or b is None or a <= b
    order = [k for k, p in enumerate(parts) if not hasattr(p, "_new_in")]
    for k, p in enumerate(parts):
        if not hasattr(p, "_new_in"):
            continue
        ids = [parts[j].id for j in order]
        after, before = getattr(p, "_after", None), getattr(p, "_before", None)
        if after in ids:
            pos = ids.index(after) + 1
            low = [ids.index(x) for x in getattr(p, "_below_all", ()) if x in ids and ids.index(x) >= pos]
            end = min(low) if low else pos
            while pos < (end if low else len(order)) and (
                    getattr(parts[order[pos]], "_after", object()) == after
                    and hasattr(parts[order[pos]], "_new_in") and under(parts[order[pos]], p)
                    # part hidden in this system, between the two neighbours: usual order of a full score (the horns
                    # that appear under the bass clarinet go under the hidden bassoons)
                    or pos < end and rank(p) is not None and any(
                        (rank(parts[j]) if rank(parts[j]) is not None else 1e9) <= rank(p) for j in order[pos:end])):
                pos += 1
        elif before in ids:
            pos = ids.index(before)
        else:
            pos = len(order)
        order.insert(pos, k)
    return order


def validate_key_changes(score: Score) -> list:
    """Key signature change of a single sign, without a double barline before it: almost always
    a missed (or extra) key signature sign at the start of a line. The previous key signature
    is kept. Returns the corrected (part, measure)."""
    out = []
    read = {}
    if getattr(score, "kind", "") == "score":
        from ..layout import _system_keys
        from ..model import attributes_memo
        from ..tones import changes_memo, concert_key_at
        # (printed at the start of a system on most of its staves: a real change)
        with attributes_memo(onsets=False), changes_memo():
            read = {i: k for i, k in _system_keys(score.parts).items()
                    if k is not None and concert_key_at(score, i) == k}
    for pi, p in enumerate(score.parts):
        key = None
        for i, m in enumerate(p.measures):
            if m.key is None:
                continue
            if key is None or i == 0:
                key = m.key
                continue
            if m.key == key:
                m.key = None  # repetition of the current key signature
                continue
            dbl = any(i - 1 < len(q.measures) and q.measures[i - 1].barline_right in ("light-light", "light-heavy")
                      for q in score.parts)
            if not dbl and i not in read and not m.tone and abs(m.key - key) == 1 and m.key * key >= 0:
                m.key = None
                out.append((pi, i))
                continue
            key = m.key
    return out


def unify_instrument_keys(score: Score) -> list:
    """Separate part over several staves (piano, harp, organ): all staves have the same key
    signature. Where they differ (key signature missed or misread on one staff), the key
    signature retained is that of the majority of the staves, then the most frequent in the
    score. Returns the (part, measure) whose key signature changed."""
    from collections import Counter
    if getattr(score, "kind", "") != "part" or len(score.parts) < 2:
        return []
    gs = [getattr(p, "group", "") for p in score.parts]
    if len(set(gs)) > 1:
        # several parts in sequence: each group of pages is a separate instrument
        import copy as _copy
        out = []
        for g in dict.fromkeys(gs):
            idx = [k for k, x in enumerate(gs) if x == g]
            if len(idx) < 2:
                continue
            sub = _copy.copy(score)
            sub.parts = [score.parts[k] for k in idx]
            out += [(idx[pi], mi) for pi, mi in unify_instrument_keys(sub)]
        return out
    parts = score.parts
    n = max(len(p.measures) for p in parts)
    eff = [[score.attributes_at(p, mi)[1] for mi in range(len(p.measures))] for p in parts]
    overall = Counter(k for row in eff for k in row)
    target = []
    for mi in range(n):
        ks = [row[mi] for row in eff if mi < len(row)]
        c = Counter(ks)
        target.append(max(c, key=lambda k: (c[k], overall[k], abs(k))))
    changed = []
    for pi, p in enumerate(parts):
        prev = None
        for mi, m in enumerate(p.measures):
            t = target[mi]
            if eff[pi][mi] != t:
                changed.append((pi, mi))
            want = t if (mi == 0 or t != prev) else None
            if mi == 0 or m.key is not None or want is not None:
                m.key = want if mi > 0 else t
            prev = t
    return changed


def validate_time_changes(score: Score) -> list:
    """Time signature change in the middle of a piece contradicted by the music: the following
    measures (up to the next change) have, in all parts, the duration of the old time
    signature much more often than that of the new one (time signature read on a broken flat,
    a fingering digit, "3/1"…). The change is removed. Returns the measure numbers (indices)
    of the removed changes."""
    from .column_time import printed
    if not score.parts:
        return []
    parts = score.parts
    n = max(len(p.measures) for p in parts)
    changes = sorted({i for p in parts for i, m in enumerate(p.measures) if i > 0 and m.time})
    removed = []

    def dur(m):
        vs: dict = {}
        for e in m.events:
            if not e.grace and not e.measure_rest:
                vs[e.voice] = vs.get(e.voice, 0) + e.quarters()
        return max(vs.values()) if vs else None
    for k, ci in enumerate(changes):
        end = changes[k + 1] if k + 1 < len(changes) else n
        new_t = next((p.measures[ci].time for p in parts if ci < len(p.measures) and p.measures[ci].time), None)
        if new_t is None:
            continue
        p0 = next(p for p in parts if ci < len(p.measures) and p.measures[ci].time)
        if not new_t[0] or not score.attributes_at(p0, ci - 1)[2][0]:
            continue   # free time signature, set by the user: neither it nor the one that ends it is doubtful
        old_q = score.expected_quarters(p0, ci - 1)
        new_q = Fraction(new_t[0] * 4, new_t[1])
        if old_q == new_q or printed(parts, score.pages, ci):
            continue
        fit_old = fit_new = 0
        for p in parts:
            for i in range(ci, min(end, len(p.measures))):
                q = dur(p.measures[i])
                if q is None:
                    continue
                fit_old += q == old_q
                fit_new += q == new_q
        # 3/4 → 3/2 (double or half of the old one): often a wrong reading whose measures were then "adjusted"
        # to the new time signature; then it is only required that the old one be at least as frequent
        double = new_q == 2 * old_q or old_q == 2 * new_q
        # the "new" duration was already as frequent before the change (merged voices, values doubled by the
        # reading): it is not a real change
        start = changes[k - 1] if k else 0
        start = max(start, ci - max(8, end - ci))
        nb = fb_new = 0
        for p in parts:
            for i in range(start, min(ci, len(p.measures))):
                q = dur(p.measures[i])
                if q is not None:
                    nb += 1
                    fb_new += q == new_q
        na = sum(1 for p in parts for i in range(ci, min(end, len(p.measures))) if dur(p.measures[i]) is not None)
        old_t = next((p0.measures[i].time for i in range(ci - 1, -1, -1) if p0.measures[i].time), None)
        # 3/4 re-read as 3/2 (bottom digit misread): HOMR then fits the rhythm to the read time signature, so
        # the new duration dominates afterwards; but measures with this duration already existed before
        # (impossible in the old time signature): wrong reading
        digit = bool(old_t) and old_t[0] == new_t[0] and double
        same_before = (nb >= 6 and na and fb_new / nb >= 0.15
                       and (digit or fit_new / na <= fb_new / nb + 0.25))
        # after the change, a large share of the measures is wrong and the old time signature would make
        # fewer: misread change ("8/2" for a restated 3/4)
        err_new, err_old = na - fit_new, na - fit_old
        more_err = (na >= 3 and err_new >= 0.5 * na and err_old < err_new)
        if more_err or same_before or fit_old >= 4 and (fit_old >= 2 * max(1, fit_new) or (double and fit_old >= fit_new)):
            for p in parts:
                if ci < len(p.measures):
                    p.measures[ci].time = None
            removed.append(ci)
    return removed


def _join_split_measures(score: Score, part: Part) -> int:
    """Measure split by a system break (no barline at the end of the staff, old engraving): the
    two pieces, each too short, form one measure."""
    ms = part.measures
    if ms and ms[0].time is None:
        ms[0].time = (4, 4)  # provisional: time signature set later
        restore_time = True
    else:
        restore_time = False
    n = 0
    k = 0
    while k + 1 < len(ms):
        a, b = ms[k], ms[k + 1]
        if not getattr(a, "_open_end", False) or not b.new_system or b.time is not None:
            k += 1
            continue
        exp = score.expected_quarters(part, k)

        def vq(m, v):
            return sum((e.quarters() for e in m.events if e.voice == v and not e.grace), Fraction(0))

        voices = sorted({e.voice for e in a.events + b.events if not e.grace})
        if not voices or vq(a, voices[0]) >= exp or vq(b, voices[0]) >= exp or \
                any(vq(a, v) + vq(b, v) != exp for v in voices if vq(a, v) and vq(b, v)):
            k += 1
            continue
        a.events.extend(b.events)
        a.directions.extend(b.directions)
        a.barline_right, a.repeat_end = b.barline_right, b.repeat_end
        a._open_end = getattr(b, "_open_end", False)
        if k + 2 < len(ms) and not ms[k + 2].new_system and not ms[k + 2].new_page:
            # the next system starts (roughly) at the following measure
            ms[k + 2].new_system = True
            ms[k + 2].new_page = b.new_page
            ms[k + 2].read_key = b.read_key
            ms[k + 2]._read_key = getattr(b, "_read_key", None)
        del ms[k + 1]
        n += 1
    if restore_time:
        ms[0].time = None
    return n


def _bar_length(state: dict):
    """Length, in quarter notes, of a measure in the time signature in force on most staves; None if unknown."""
    from collections import Counter
    times = Counter(tuple(st["time"]) for st in state.values()
                    if isinstance(st, dict) and st.get("time") and st["time"][0])
    if not times:
        return None
    beats, unit = times.most_common(1)[0][0]
    return Fraction(4 * beats, unit)


def _split_missed_barlines(lists: list) -> None:
    """Full score: a staff with fewer measures than the others (barline not seen): its measure
    spanning a barline of the other staves is cut at that barline (instead of an empty measure
    added at the end of the system). Modifies in place."""
    from collections import Counter
    from statistics import median
    lists = [ms for ms in lists if ms]
    if len(lists) < 3:
        return
    n0 = Counter(len(ms) for ms in lists).most_common(1)[0][0]
    ref = [ms for ms in lists if len(ms) == n0 and all(m.bbox is not None for m in ms)]
    if len(ref) < 2:
        return
    starts = [median(ms[j].bbox.x for ms in ref) for j in range(n0)]
    d = median(ms[0].bbox.h for ms in ref) / 8.0
    for ms in lists:
        if len(ms) >= n0 or any(m.bbox is None for m in ms):
            continue
        guard = 0
        while len(ms) < n0 and guard < n0:
            guard += 1
            done = False
            for j, m in enumerate(ms):
                x0, x1 = m.bbox.x, m.bbox.x + m.bbox.w
                inner = [b for b in starts if x0 + 1.5 * d < b < x1 - 1.5 * d]
                if not inner:
                    continue
                b = inner[0]
                left = [e for e in m.events if e.bbox is None or e.bbox.x + e.bbox.w / 2 < b]
                right = [e for e in m.events if e not in left]
                nm = Measure(events=right, barline_right=m.barline_right, repeat_end=m.repeat_end)
                nm.bbox = BBox(m.bbox.page, int(b), m.bbox.y, int(x1 - b), m.bbox.h)
                nm.staff_index = m.staff_index
                nm.directions = [dr for dr in m.directions if dr.event_id in {e.id for e in right}]
                m.directions = [dr for dr in m.directions if dr not in nm.directions]
                m.events = left
                m.barline_right, m.repeat_end = "regular", False
                m.bbox = BBox(m.bbox.page, x0, m.bbox.y, int(b - x0), m.bbox.h)
                ms.insert(j + 1, nm)
                done = True
                break
            if not done:
                break


def _align_measure_counts(lists: list) -> None:
    """Full score: the staves of a system have the same number of measures. A staff with more
    than most (stem or stroke taken for a barline, measure split in two by the rhythmic
    correction): the barlines farthest from the barlines of the other staves are removed
    (measures merged). Modifies the lists in place."""
    from collections import Counter
    from statistics import median
    lists = [ms for ms in lists if ms]
    if len(lists) < 3:
        return
    cnt = Counter(len(ms) for ms in lists)
    n0, k0 = cnt.most_common(1)[0]
    if k0 < 0.5 * len(lists) or all(len(ms) <= n0 for ms in lists):
        return
    ref = [ms for ms in lists if len(ms) == n0 and all(m.bbox is not None for m in ms)]
    if not ref:
        return
    bounds = [median(ms[j].bbox.x for ms in ref) for j in range(1, n0)]
    for ms in lists:
        if len(ms) <= n0 or any(m.bbox is None for m in ms):
            continue
        while len(ms) > n0:
            best = None
            for j in range(1, len(ms)):
                dist = min((abs(ms[j].bbox.x - x) for x in bounds), default=1e9)
                if best is None or dist > best[0]:
                    best = (dist, j)
            j = best[1]
            a, b = ms[j - 1], ms[j]
            a.events.extend(b.events)
            a.directions.extend(b.directions)
            x1 = max(a.bbox.x + a.bbox.w, b.bbox.x + b.bbox.w)
            a.bbox.w = x1 - a.bbox.x
            a.barline_right, a.repeat_end = b.barline_right, b.repeat_end
            if a.time is None:
                a.time = b.time
            del ms[j]


def _merge_lone_empty_measures(lists: list) -> None:
    """Staves of the same system that do not have the same number of measures (piano: chord stem
    or vertical stroke taken for a barline): a barline that no other staff has at the same
    place, and that isolates an empty measure, is removed (measures merged). Complements
    _align_measure_counts, which requires at least three staves."""
    lists = [ms for ms in lists if ms]
    if len(lists) < 2 or len({len(ms) for ms in lists}) == 1:
        return
    if any(m.bbox is None for ms in lists for m in ms):
        return

    def empty(m):
        return not any(not e.is_rest for e in m.events) and not any(e.measure_rest for e in m.events) \
            and len(m.events) <= 1

    from collections import Counter
    from ..timing import measure_quarters
    fewest = min(lists, key=len)
    qs = Counter(measure_quarters(m) for m in fewest if m.events)
    qs.pop(0, None)
    full = qs.most_common(1)[0][0] if qs else None  # most frequent measure duration of the system
    for k, ms in enumerate(lists):
        tol = max(6.0, 0.6 * ms[0].bbox.h / 4.0)
        omeas = [m for i, o in enumerate(lists) if i != k for m in o]
        others = [m.bbox.x for m in omeas]
        j = len(ms) - 1
        while j >= 1:
            a, b = ms[j - 1], ms[j]
            lone = all(abs(b.bbox.x - x) > tol for x in others)
            ok = empty(a) or empty(b)
            if lone and not ok:
                # same duration as the measure of the other staff starting at the same place; measure of the
                # other staff covering both pieces
                twin = [o for o in omeas if o.bbox.x <= a.bbox.x + tol and o.events
                        and o.bbox.x + o.bbox.w >= b.bbox.x + b.bbox.w - tol]
                qa, qb = measure_quarters(a), measure_quarters(b)
                ok = any(measure_quarters(o) == full or (qa + qb == measure_quarters(o) and qa < measure_quarters(o))
                         for o in twin)
            if _os_env("PS_DBGLONE"):
                print("LONE", k, a.bbox.x, b.bbox.x, lone, ok, len(ms), [len(o) for o in lists], full, file=__import__("sys").stderr)
            if lone and ok and len(ms) > min(len(o) for o in lists):
                a.events.extend(b.events)
                a.directions.extend(b.directions)
                x1 = max(a.bbox.x + a.bbox.w, b.bbox.x + b.bbox.w)
                a.bbox.w = x1 - a.bbox.x
                a.barline_right, a.repeat_end = b.barline_right, b.repeat_end
                if a.time is None:
                    a.time = b.time
                del ms[j]
            j -= 1


def _staff_groups_from_pages(pages, regroup: int, n_parts: int, parts) -> list:
    """Staff groups (brackets, braces, joined barlines): those of the most frequent complete
    system (all staves present), staff k → part k."""
    from collections import Counter
    from ..model import StaffGroup
    votes: Counter = Counter()
    for pr in pages:
        ps = pr.staves
        systems = regroup_systems(ps.systems, regroup) if regroup else ps.systems
        for si, sys_ in enumerate(systems):
            if len(sys_) != n_parts or regroup:
                continue
            g = tuple(getattr(ps, "groups", {}).get(si) or ())
            if g:
                votes[g] += 1
    if votes:
        best = votes.most_common(1)[0][0]
        return [StaffGroup(first=parts[a].id, last=parts[b].id, symbol=sym, barline=bool(bar))
                for a, b, sym, bar in best if 0 <= a <= b < n_parts]
    # no complete system (hidden staves, parts added along the way): groups of each system translated into
    # parts based on the assignment of the staves by their name; for each starting part, the most seen group
    # is kept
    found: Counter = Counter()
    for pr in pages:
        ps = pr.staves
        mp = getattr(pr, "_staff_part", None) or {}
        systems = regroup_systems(ps.systems, regroup) if regroup else ps.systems
        for si, sys_ in enumerate(systems):
            for a, b, sym, bar in (getattr(ps, "groups", {}).get(si) or ()):
                if not (0 <= a <= b < len(sys_)):
                    continue
                pa, pb = mp.get((si, sys_[a])), mp.get((si, sys_[b]))
                if pa is None or pb is None or pb < pa:
                    continue
                found[(pa, pb, sym, bool(bar))] += 1
    out = []
    for (pa, pb, sym, bar), n in found.most_common():
        # conflict (same start or end for another group of the same symbol, or overlap): the most frequent
        # wins
        clash = False
        for (qa, qb, qs, _) in out:
            same_sym = (sym == "brace") == (qs == "brace")
            if same_sym and (qa == pa or qb == pb):
                clash = True
            elif pa < qa <= pb < qb or qa < pa <= qb < pb:
                clash = True
        if not clash:
            out.append((pa, pb, sym, bar))
    out.sort()
    return [StaffGroup(first=parts[a].id, last=parts[b].id, symbol=sym, barline=bar)
            for a, b, sym, bar in out if 0 <= a <= b < n_parts]


def regroup_systems(systems: list[list[int]], n: int) -> list[list[int]]:
    """Groups the staves of a page into systems of n staves (number confirmed by the user): a
    detected system of the right size is kept as is; the other staves are taken in order,
    top to bottom."""
    if n <= 0:
        return systems
    out: list[list[int]] = []
    pending: list[int] = []
    for sys_ in systems:
        if len(sys_) == n and not pending:
            out.append(list(sys_))
            continue
        pending += list(sys_)
        while len(pending) >= n:
            out.append(pending[:n])
            pending = pending[n:]
    if pending:
        out.append(pending)
    return out


def _rest_measure() -> Measure:
    return Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])


def _clone_events(events, directions):
    """Copy of events with new identifiers (a staff feeding two parts)."""
    import copy as _copy
    from ..model import new_id
    out_e, ids = [], {}
    for e in events:
        c = _copy.deepcopy(e)
        old = e.id
        c.id = new_id("r")
        for n in c.notes:
            n.id = new_id("n")
        if c.beam_group:
            c.beam_group = c.beam_group + "c"
        ids[old] = c.id
        out_e.append(c)
    out_d = []
    for dr in directions:
        c = _copy.deepcopy(dr)
        c.id = new_id("d")
        c.event_id = ids.get(dr.event_id)
        out_d.append(c)
    return out_e, out_d


def _transform(m: Measure, mode: str, param: int, copy_needed: bool) -> Measure:
    if mode == "direct" and not copy_needed:
        return m
    if mode == "voice":
        for e in m.events:
            e.voice += param
        for dr in m.directions:
            dr.voice += param
        return m
    # selection of a voice in a staff grouping several sections
    voices = sorted({e.voice for e in m.events if not e.is_rest} or {1})
    evs = m.events
    if mode == "select" and len(voices) > 1:
        v = param if param in {e.voice for e in m.events} else voices[0]
        evs = [e for e in m.events if e.voice == v]
    new_e, new_d = _clone_events(evs, m.directions)
    if mode == "select" and len(voices) <= 1:
        # sections grouped as chords on a single stem ("A. Sax. 1.2"): the 1st section takes the top note, the
        # 2nd the bottom one
        for e in new_e:
            if len(e.notes) >= 2 and not e.is_rest:
                ns = sorted(e.notes, key=lambda n: n.pitch.midi() if hasattr(n.pitch, "midi") else 0)
                k = max(0, min(len(ns) - 1, len(ns) - param))
                e.notes = [ns[k]]
    for e in new_e:
        e.voice = 1
    for dr in new_d:
        dr.voice = 1
    out = Measure(events=new_e, clef=m.clef, key=m.key, time=m.time, barline_right=m.barline_right,
                  repeat_start=m.repeat_start, repeat_end=m.repeat_end, new_system=m.new_system,
                  new_page=m.new_page, bbox=m.bbox, staff_index=m.staff_index)
    out.directions = new_d
    if hasattr(m, "_read_key"):
        out._read_key = m._read_key
    out.read_key = getattr(m, "read_key", None)
    if not out.events:
        out.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
    return out


def _merge_into(base: Measure, other: Measure) -> None:
    base.events.extend(other.events)
    seen = {(dr.kind, dr.value, dr.event_id) for dr in base.directions}
    for dr in other.directions:
        if (dr.kind, dr.value, dr.event_id) not in seen:
            base.directions.append(dr)


def _tones_from_labels(score, pages) -> None:
    """Key of the instrument written in front of the staves ("2 Cors en mi b" on page 1, "2 Cors en
    sol" on page 7, "Clarinettes en la"): the part takes that key from the first measure of the
    system (change of crook or of instrument), whatever key the list of instruments gave it."""
    from .. import dictionaries as dic
    from .. import tones as T
    names = {}
    for pr in pages:
        try:
            names[pr.page.index] = pr.instrument_names or {}
        except AttributeError:
            continue
    for part in score.parts:
        if not part.instrument:
            continue
        first = next((k for k, m in enumerate(part.measures) if m.bbox is not None), None)
        for mi, m in enumerate(part.measures):
            b = m.bbox
            if b is None or not (mi == first or m.new_system or m.new_page):
                continue
            lab = names.get(b.page, {}).get(m.staff_index)
            if not lab:
                continue
            ins, ton, _ = dic.match_instrument(lab)
            if not ton or ins is None or ins.get("name") != part.instrument:
                continue
            octv = ins.get("variants", {}).get(ton, ins.get("octave", 0))
            if mi == first and not any(x.tone for x in part.measures[:mi + 1]):
                if (part.instrument_key or "C") != ton:
                    # starting key of the part
                    part.instrument_key, part.octave = ton, int(octv)
                    part.transpose_chromatic, part.transpose_diatonic = dic.transposition_of(ton, int(octv))
                continue
            cur = T.tone_at(part, mi)
            if cur.get("key") == ton:
                continue
            m.tone = T.ensure_tone(part, {"key": ton, "octave": int(octv)})
    # divisi staves ("Cors div. 2"): the keys of their instrument
    from ..layout import extra_staff_root, is_extra_staff
    by_name = {p.full_name(): p for p in score.parts}
    for part in score.parts:
        if not is_extra_staff(part.name):
            continue
        root = by_name.get(extra_staff_root(part.name)[0])
        if root is None or root.instrument != part.instrument:
            continue
        part.instrument_key, part.octave = root.instrument_key, root.octave
        part.transpose_chromatic, part.transpose_diatonic = root.transpose_chromatic, root.transpose_diatonic
        part.tones = [dict(t) for t in (root.tones or [])]
        for m, r in zip(part.measures, root.measures):
            m.tone = r.tone


def _forced_plan(page, si, sys_, specs, n_specs0):
    """System assignment if set before reading (PageImage.forced_systems) in the format of
    _plan_by_alignment, or None (absent, different number of staves, unknown part)."""
    ent = next((e for e in (getattr(page, "forced_systems", None) or []) if e and e[0] == si), None)
    if ent is None or len(ent[1]) != len(sys_):
        return None
    by_name, by_inst = {}, {}
    for j in range(min(n_specs0, len(specs))):
        by_name.setdefault(specs[j].full_name(), []).append(j)
        if getattr(specs[j], "was", ""):
            by_name.setdefault(specs[j].was, []).append(j)
        # part renamed after the assignment ("Mezzo-soprano" → "La Meunière"): found by its instrument
        sp_ = specs[j]
        if getattr(sp_, "instrument", "") and " div. " not in f" {sp_.name} ":
            by_inst.setdefault(f"{sp_.instrument} {sp_.number}".strip(), []).append(j)
        if getattr(sp_, "display_label", ""):
            by_inst.setdefault(sp_.display_label, []).append(j)   # shown name (opera character)
    plan, chain = {}, 0
    seen = {}   # same name on several staves ("Tenor", "Tenor": two soloists): one part each
    last = {}
    prev = -1
    for idx, nm in zip(sys_, ent[1]):
        extra = nm.startswith("+")
        key = nm[1:] if extra else nm
        js = by_name.get(key) or (by_inst.get(key))
        if not js:
            return None
        if extra:
            j = last.get(key, js[0])
        else:
            # the next part of this name after the previous staff's part (score order), otherwise the first
            # one not used yet
            used = seen.setdefault(key, set())
            free = [x for x in js if x not in used]
            j = next((x for x in free if x > prev), free[0] if free else js[-1])
            used.add(j)
            last[key] = j
            prev = j
        if extra:
            chain += 1
            plan[idx] = ([], ("div", j, chain))
        else:
            chain = 0
            plan[idx] = ([(j, "direct", 0)], True)
    return plan


def _to_confirm(page, why: str) -> None:
    """Reason to confirm the instruments of the page (page_state)."""
    cur = getattr(page, "confirm", None)
    if cur is not None and why not in cur:
        cur.append(why)


# in front of a staff: a voice of the choir, the violas ("S.", "T.", "A."), a section ("I", "II."), a choir ("Soldats T.")
_MARGIN_LETTERS = re.compile(r"^(?:[SATB]\.|I{1,3}\.?|IV\.?|[^\W\d_]{3,}\.? [SATB]\.?)$")
# "Hp.", "Ob", "Cé": two letters written as an abbreviation ("ON", "on": noteheads read by the OCR)
_SHORT_NAME = re.compile(r"^[A-ZÀ-Ý][a-zà-ÿ]\.?$")


def _n_lyrics(r) -> int:
    """Events of the staff with lyrics."""
    return sum(1 for _x, ev in (getattr(r, "events", None) or []) if getattr(ev, "lyrics", None))


def _is_string(label) -> bool:
    """Name of a violin, viola, cello or double bass, read for sure."""
    from .. import dictionaries as dic
    ins = dic.match_instrument(label)[0] if label else None
    return ins is not None and ins["name"] in ("Violin", "Viola", "Cello", "Double Bass") and dic.sure_name(label, ins)


def _sung_names(pages) -> set:
    """Names of a scan that are not those of an instrument, in front of sung staves: characters of an opera ("BRUNO",
    "FERN."), reduced (layout.role_key). Above the strings of its system, a staff with words under such a name is a
    singer; elsewhere, a name seen once needs more words under its staff."""
    from .. import dictionaries as dic
    from ..layout import role_key
    seen, words, above = {}, {}, set()
    for pr in pages:
        res = {r.staff.index: r for r in pr.results}
        for sy in pr.staves.systems:
            top = next((k for k, i in enumerate(sy) if _is_string((pr.instrument_names or {}).get(i))), 0)
            for k_, i in enumerate(sy):
                lb = (pr.instrument_names or {}).get(i, "") or ""
                key = role_key(lb)
                if sum(ch.isalpha() for ch in key) < 3:   # ("1er Buv." too)
                    continue
                ins = dic.match_instrument(lb)[0]
                if ins is not None and dic.sure_name(lb, ins):
                    continue
                seen[key] = seen.get(key, 0) + 1
                words[key] = max(words.get(key, 0), _n_lyrics(res.get(i)))
                if k_ < top and _n_lyrics(res.get(i)) >= 2:
                    above.add(key)
    out = above | {k for k, n in seen.items() if words[k] >= (2 if n >= 2 else 5)}
    # full names of characters just above or below the singers ("Rosalba 1e cousine" over "Sopranos"), words not read
    for pr in pages:
        for sy in pr.staves.systems:
            labs = [(pr.instrument_names or {}).get(i, "") or "" for i in sy]
            ents = [dic.match_instrument(lb)[0] if lb else None for lb in labs]
            for k, e in enumerate(ents):
                if e is None or e.get("family") != "voices" or not dic.sure_name(labs[k], e):
                    continue
                for step in (-1, 1):
                    j = k + step
                    while 0 <= j < len(sy) and ents[j] is None and max(
                            (len(w) for w in re.findall(r"[^\W\d_]+", labs[j])), default=0) >= 5:
                        out.add(role_key(labs[j]))
                        j += step
    return out


def _own_section(label: str, raw: str, specs):
    """Part of a wind section whose numbers no part of the score has yet ("Fl. 3." below "Flute 1.2", "Horn 3.4." below
    "Horn 1.2"), None otherwise."""
    from .. import dictionaries as dic
    from ..layout import spec_from_label
    if sum(ch.isalpha() for ch in label) < 2 or not dic.sure_name(
            label, dic.match_instrument(label)[0] or {}):
        return None
    sp = spec_from_label(label)
    if dic.family_of(sp.instrument) not in ("woodwinds", "brass") or not sp.players or max(sp.players) > 8:
        return None
    same = [x.players for x in specs if x.instrument == sp.instrument and not is_extra_staff(x.name)]
    if sp.players == [8] and not any(7 in pl for pl in same):
        sp.number = "3"   # ("3." misread: there is no seventh)
    if sum(ch.isalpha() for ch in raw) < 2 and same and min(sp.players) > max((max(pl) for pl in same if pl), default=0) + 1:
        return None   # (number alone, far from the others: "05." for "Ob.")
    if not same or not all(same) or any(set(pl) & set(sp.players) for pl in same):
        return None
    sp.name = next(x.name for x in specs if x.instrument == sp.instrument and not is_extra_staff(x.name))   # (its language)
    return sp


def _neighbours(sys_, k: int, labels: dict) -> tuple:
    """Names read above and below the k-th staff of the system ("" if not read, None at the edge)."""
    return (labels.get(sys_[k - 1]) or "" if k else None,
            labels.get(sys_[k + 1]) or "" if k + 1 < len(sys_) else None)


def system_labels(names, sys_, groups=None) -> tuple:
    """Names of the staves of a system, completed from one staff to the next (numbers alone, divided strings, violins):
    ({staff: name}, staves whose name was not read — see _plan_by_alignment). The same for the reading and for the
    preview before it. groups: braces and brackets of the system."""
    from .. import dictionaries as dic
    labels = dict(names or {})
    lost = {sys_[k]: (sys_[a], nms) for k, (a, nms) in dic.unread_name_runs([labels.get(i, "") or "" for i in sys_]).items()}
    # "geth." under a staff without a name either: its other half
    for k in range(1, len(sys_)):
        if not labels.get(sys_[k - 1]) and dic.shares_name_above(labels.get(sys_[k], "") or ""):
            lost.setdefault(sys_[k], (sys_[k - 1], ()))
    # "I.II" / "Horn in F III.IV" / "V.VI": lone numbers, name on the neighbouring staff
    for i, lb in zip(sys_, dic.complete_bare_numbers([labels.get(i, "") or "" for i in sys_])):
        if lb:
            labels[i] = lb
    # double bass / contrabassoon confused: based on the neighbouring staff
    for i, lb in zip(sys_, dic.neighbour_fix([labels.get(i, "") or "" for i in sys_])[0]):
        if lb:
            labels[i] = lb
    # strings divided over several staves, named once
    for i, lb in zip(sys_, dic.divided_strings([labels.get(i, "") or "" for i in sys_], groups)):
        if lb:
            labels[i] = lb
    # two violin staves: violin 1 then violin 2 (number lost or read twice)
    for i, lb in zip(sys_, dic.violin_pairs([labels.get(i, "") or "" for i in sys_])):
        if lb:
            labels[i] = lb
    return labels, lost


def _assemble_system_by_name(score, parts, specs, state, pr, si, sys_, res_by_idx, allow_multi, warnings):
    from ..layout import may_name_a_staff, role_key, role_spec, spec_from_label
    from .. import dictionaries as dic
    labels, lost = system_labels(pr.instrument_names, sys_, (getattr(pr.staves, "groups", {}) or {}).get(si))
    scan = (getattr(pr.page, "quality", "") or "") not in ("", "digital")
    sung = state.get("_sung_names") or ()
    if scan:
        # OCR text layer ("searchable" scan): names often mangled; only those designating a known instrument
        # are kept, the rest is assigned by position
        from ..layout import _role_targets
        # (opera character carried by a voice part of the score — "Florestin", "Meu." — kept as well: it follows
        # its part from page to page)
        kept_ = {i: lb for i, lb in labels.items() if lb and (
            role_key(lb) in sung or dic.match_instrument(lb)[0] is not None
            or (_role_targets(lb, specs)))}
        # character names not yet carried by a part ("1' Notaire" on its first page): not used to assign the staff,
        # but given to the voice part that receives it, so that "1er Not." finds it on the following pages
        role_names = {i: lb for i, lb in labels.items() if lb and i not in kept_}
        labels = kept_
    else:
        role_names = {}
    labelled = sum(1 for idx in sys_ if labels.get(idx))
    by_name = labelled >= max(1, 0.6 * len(sys_))
    contrib: dict[int, list] = {}
    counts = []
    prev_pi = -1
    used_direct: set = set()
    n_specs0 = len(specs)
    new_roles = set()   # staves of a character without a part yet
    sections = {}
    plan = _plan_by_name(sys_, labels, specs, res_by_idx, n_specs0) if by_name else {}
    forced = False   # instruments of the system set by hand before the reading
    if n_specs0 > 1:
        # unknown name on a digital page: new instrument, the old path creates it; name of an instrument
        # absent from the full score (digital page: any unknown name): new instrument, outside the alignment,
        # created further down and placed at its place
        from ..layout import staff_targets as _st
        have = {sp.instrument or dic.name_id(sp.name) for sp in specs}
        new_staves = set()
        sections = {}   # "Fl. 3." below "Fl. 1.2.": the third flute, not a divided section
        for k_, idx in enumerate(sys_):
            lb = labels.get(idx)
            if not lb or res_by_idx.get(idx) is None:
                continue
            tg_ = _st(lb, specs)
            if not tg_ or all(is_extra_staff(specs[t[0]].name) for t in tg_):
                own = _own_section(lb, (pr.instrument_names or {}).get(idx) or "", specs[:n_specs0] + list(sections.values()))
                if own is not None:
                    new_staves.add(idx)
                    sections[idx] = own
                    continue
            if tg_:
                continue
            if role_key(lb) in sung:
                new_staves.add(idx)
                new_roles.add(idx)
                continue
            ins = dic.match_instrument(lb)[0]
            if scan and (
                    sum(ch.isalpha() for ch in dic._ocr_fix(lb)) < 3
                    and not dic.short_name_in_place(lb, *_neighbours(sys_, k_, labels))
                    and dic.short_name_of(lb) not in state.get("_short_names", ())
                    or (ins is not None and not dic.sure_name(lb, ins))
                    or (len(sys_) <= n_specs0 <= 6)):
                # scan: very short name ("ON": noteheads read by the OCR in the margin), or small ensemble
                # whose system has no more staves than instruments: not a new instrument (a "Hautbois"
                # appearing in a string quartet shifted all the staves)
                if ins is not None and ins["name"] not in have and _SHORT_NAME.match(lb.strip()) \
                        and _forced_plan(pr.page, si, sys_, specs, n_specs0) is None:
                    _to_confirm(pr.page, f"Nom court à vérifier : {lb.strip()} (système {si + 1})")
                continue
            if (ins is not None and ins["name"] not in have) or (ins is None and not scan):
                new_staves.add(idx)
        if any(sp.name.startswith("Portée") and not sp.instrument for sp in specs[:n_specs0]):
            # instruments still without a name ("Staff 6"): these staves name them rather than creating new
            # ones, if they may be there
            new_staves = {i for i in new_staves - new_roles if (dic.match_instrument(labels[i])[0] or {}).get("name")
                          and not may_name_a_staff(dic.match_instrument(labels[i])[0]["name"], specs[:n_specs0])}
            for i in new_roles:
                role_names[i] = labels.pop(i)
            new_roles = set()
        if True:
            prev_vis = state.get("_align_prev")
            order = placement_order(parts[:n_specs0]) if any(hasattr(p, "_new_in") for p in parts) else None
            seen = state.setdefault("_label_parts", {})
            aplan, unsure = _plan_by_alignment(sys_, labels, specs, res_by_idx, n_specs0, parts, prev_vis,
                                               skip=new_staves, order=order,
                                               groups=(getattr(pr.staves, "groups", {}) or {}).get(si),
                                               raw=pr.instrument_names, lost=lost,
                                               seen=seen)
            fplan = _forced_plan(pr.page, si, sys_, specs, n_specs0)
            if fplan is not None:
                # assignment set before reading (instruments window): it takes precedence
                aplan, unsure, new_staves, sections = fplan, [], set(), {}
                forced = True
            if aplan is not None:
                for idx in new_staves:
                    aplan[idx] = ([], "new")
                plan, by_name = aplan, True
                state["_align_prev"] = [plan[i][0][0][0] for i in sys_ if i in plan and plan[i][0]
                                        and not isinstance(plan[i][1], tuple)]
                state["_align_new"] = len(new_staves)
                for i_, (tg_, _a) in aplan.items():
                    lb_ = labels.get(i_)
                    if lb_ and tg_ and len(tg_) == 1 and not is_extra_staff(specs[tg_[0][0]].name):
                        c_ = seen.setdefault(_label_hist_key(lb_), {})
                        c_[tg_[0][0]] = c_.get(tg_[0][0], 0) + 1
                if unsure:
                    unc = getattr(pr.page, "uncertain_systems", None)
                    if unc is not None and si not in unc:
                        unc.append(si)
                    warnings.append(f"Page {pr.page.index + 1}, système {si + 1} : attribution incertaine de "
                                    f"{len(unsure)} portée(s) aux instruments — à vérifier (clic droit sur le "
                                    f"nom ▸ Réaffecter).")
    created = []
    for k, idx in enumerate(sys_):
        r = res_by_idx.get(idx)
        if r is None:
            continue
        anchored = False
        if by_name:
            targets, anchored = plan.get(idx, ([], False))
            if not targets and isinstance(anchored, tuple) and anchored[0] == "div":
                # extra staff of a divided section: part "X div. 2" placed under X
                _, bpi, kk = anchored
                # under a staff that is already divisi ("Alto div. 2"): the next one is "Alto div. 3"
                root, off = extra_staff_root(specs[bpi].name)
                if off == 1:
                    root = specs[bpi].full_name()
                dmap = state.setdefault("_divisi", {})
                used_here = {t[0][0] for i2, t in plan.items() if t[0] and i2 != idx}
                nn = off + kk
                while True:
                    dname = extra_staff_name(root, nn, specs[bpi].instrument)
                    pi_d = dmap.get(dname)
                    if pi_d is None:
                        pi_d = next((j for j, sp_ in enumerate(specs) if sp_.name == dname), None)
                    if pi_d is None or pi_d not in used_here or nn > off + kk + 4:
                        break
                    nn += 1   # already taken by another staff of the system
                if pi_d is None:
                    import copy as _copy
                    sp = _copy.deepcopy(specs[bpi])
                    sp.name = dname
                    sp.number = ""
                    sp.labels = []
                    specs.append(sp)
                    n_prev = len(parts[0].measures) if parts else 0
                    from ..model import new_id
                    parts.append(Part(id=new_id("P"), name=sp.name, number=sp.number,
                                      measures=[_rest_measure() for _ in range(n_prev)]))
                    parts[-1]._new_in = (si, idx)
                    created.append(len(parts) - 1)
                    pi_d = dmap[dname] = len(parts) - 1
                    if not labels.get(idx) and not forced:
                        _to_confirm(pr.page, f"Portée en trop, sans nom lisible (système {si + 1})")
                targets, anchored = [(pi_d, "direct", 0)], False
            if not targets and labels.get(idx) and (anchored == "new" or not (scan and len(sys_) <= len(specs))):
                # unknown staff: new part
                sp = sections[idx] if idx in sections else role_spec(labels[idx]) if idx in new_roles else \
                    spec_from_label(labels[idx], f"Portée {len(specs) + 1}")
                if k and sp.instrument in MULTI_STAFF and created and labels.get(sys_[k - 1]) == labels[idx] \
                        and parts[created[-1]]._new_in == (si, sys_[k - 1]):
                    # harp, piano that appears: its second staff
                    sp.name, sp.number = extra_staff_name(specs[created[-1]].full_name(), 2, sp.instrument), ""
                specs.append(sp)
                n_prev = len(parts[0].measures) if parts else 0
                from ..model import new_id
                parts.append(Part(id=new_id("P"), name=sp.name, number=sp.number,
                                  measures=[_rest_measure() for _ in range(n_prev)]))
                parts[-1]._new_in = (si, idx)
                created.append(len(parts) - 1)
                targets = [(len(specs) - 1, "direct", 0)]
                anchored = True
                if idx not in sections:
                    _to_confirm(pr.page, f"Nouvel instrument : {sp.full_name()} {sp.display_label}".rstrip())
        else:
            targets = [(k, "direct", 0)] if k < len(parts) else []
        if not targets:
            warnings.append(f"Page {pr.page.index + 1} : portée « {labels.get(idx, idx)} » non attribuée.")
            _to_confirm(pr.page, f"Portée sans instrument (système {si + 1})")
            continue
        # staff → part (staff groups when the number of staves varies)
        pr.__dict__.setdefault("_staff_part", {})[(si, idx)] = targets[0][0]
        prev_pi = max(prev_pi, max(t[0] for t in targets))
        if targets[0][1] == "direct":
            used_direct.add(targets[0][0])
        key = (targets[0][0], targets[0][1], targets[0][2], len(targets))
        st_ = state.setdefault(key, {"clef": None, "key": None, "time": None})
        # the state is kept per assignment (part, mode, number of targets): a staff assigned another way on
        # the previous system kept the clef of an older page (carried from the previous batch), more recent
        # than nothing but older than the clef the part has just read. Organ left hand read in treble clef
        # for a whole line (bass clef read on the previous line of the same page, batch reading only)
        lc = _last_clef(parts[targets[0][0]])
        if lc is not None:
            st_["clef"] = lc
        try:
            _vote_start_clef(r, specs[targets[0][0]], st_.get("clef") or _last_clef(parts[targets[0][0]]), pr)
        except Exception:  # noqa: BLE001 — never blocking
            pass
        ms = _staff_measures(score, parts[targets[0][0]], st_, r, pr, first_system=(si == 0),
                             allow_multirest=allow_multi)
        counts.append(len(ms))
        for j, (pi, mode, param) in enumerate(targets):
            lab = labels.get(idx, "")
            # only learn a label from an assignment by name (or from a name unknown to the dictionary): an
            # assignment by position may be wrong and would pollute the recognition of the following pages
            learn = anchored or (lab and dic.match_instrument(lab)[0] is None)
            if lab and learn and lab not in specs[pi].labels:
                specs[pi].labels.append(lab)
            rn_ = role_names.get(idx) if not lab and mode == "direct" and len(targets) == 1 else None
            who_ = rn_ or lab
            if who_ and not specs[pi].instrument and mode == "direct" and role_key(who_) in sung:
                # part without an instrument (list made on the first page): a singer, called as in front of the staff
                sp_ = role_spec(who_)
                specs[pi].instrument = sp_.instrument
                if specs[pi].name.startswith("Portée"):
                    specs[pi].was = specs[pi].was or specs[pi].full_name()
                    specs[pi].name, specs[pi].number = sp_.name, ""
                    specs[pi].display_label = specs[pi].display_label or sp_.display_label
                    parts[pi].name, parts[pi].number = sp_.name, ""
            if rn_:
                from ..layout import _is_role, _voice_entries
                ins_v = _voice_entries().get(specs[pi].instrument or dic.name_id(specs[pi].name))
                if ins_v is not None and _is_role(rn_, ins_v) and not any(
                        _is_role(x, ins_v) for x in specs[pi].labels + [getattr(specs[pi], "display_label", "")] if x):
                    specs[pi].labels.append(" ".join(rn_.split()))
            if lab and specs[pi].name.startswith("Portée") and mode == "direct":
                # part without a readable name on the 1st page: named after a following page
                sp_ = spec_from_label(lab, specs[pi].name)
                rc = getattr(r, "clef", None)
                want = (sp_.clef or "G")
                want = "percussion" if want == "percussion" else want[0]
                if sp_.instrument and rc is not None and rc.sign != want \
                        and not (want == "C" or rc.sign == "C"):
                    # read name incompatible with the staff's clef ("Tuba" on a treble-clef staff): OCR error,
                    # the part is not renamed
                    sp_ = spec_from_label("", specs[pi].name)
                if sp_.instrument:
                    specs[pi].was = specs[pi].was or specs[pi].full_name()
                    specs[pi].name, specs[pi].number, specs[pi].instrument = sp_.name, sp_.number, sp_.instrument
                    parts[pi].name, parts[pi].number = sp_.name, sp_.number
            contrib.setdefault(pi, []).append((mode, param, ms, j > 0))
    if created:
        _note_neighbours(parts, created, pr, si, sys_)
    if not counts:
        return
    srcs = []
    for lst in contrib.values():
        for _, _, src, _ in lst:
            if all(src is not x for x in srcs):
                srcs.append(src)
    _align_measure_counts(srcs)
    _merge_lone_empty_measures(srcs)
    _split_missed_barlines(srcs)
    same_measures(srcs, _bar_length(state))
    counts = [len(x) for x in srcs]
    n = max(counts)
    if len(set(counts)) > 1:
        warnings.append(f"Page {pr.page.index + 1}, système {si + 1} : nombre de mesures différent "
                        f"selon les portées ({', '.join(map(str, counts))}).")
    for pi, part in enumerate(parts):
        lst = contrib.get(pi)
        if not lst:
            ms = [_rest_measure() for _ in range(n)]
        else:
            ms = None
            for mode, param, src, copy_needed in lst:
                src = src + [_rest_measure() for _ in range(n - len(src))]
                tr = [_transform(m, mode, param, copy_needed or len(lst) > 1 and mode == "select") for m in src]
                if ms is None:
                    ms = tr
                else:
                    for a, b in zip(ms, tr):
                        _merge_into(a, b)
        for j, m in enumerate(ms):
            if j == 0:
                m.new_system = True
                m.new_page = si == 0 and pr.page.index > 0 and bool(part.measures)
            part.measures.append(m)


# instruments that write in octave treble clef ("treble 8" below); elsewhere, the small "8" read under a
# treble clef is a spot, a dynamic or a fingering
OCTAVE_CLEF_OK = {"Guitar", "Tenor", "Voice", "Choir"}


def _last_clef(part):
    for m in reversed(part.measures):
        for e in reversed(m.events):
            if getattr(e, "clef", None) is not None:
                return e.clef   # clef change in the middle of the measure
        if m.clef is not None:
            return m.clef
    return None


def _spec_clef(spec):
    from ..model import Clef
    c = (getattr(spec, "clef", "") or "G").strip()
    if c == "percussion":
        return Clef("percussion", 2)
    sign = c[:1].upper()
    if sign not in "GFC":
        return None
    line = int(c[1]) if len(c) > 1 and c[1].isdigit() else {"G": 2, "F": 4, "C": 3}[sign]
    return Clef(sign, line)


def precompute_clef_shapes(pr) -> None:
    """Shapes of the clefs at the start of each staff (clef_guess), computed while the image is
    there: parallel reading does not send the image back to the assembly."""
    if pr.gray is None or getattr(pr, "_clef_shapes", None) is not None:
        return
    from .clef_guess import guess_clef
    b = _page_binary(pr)
    out = {}
    for st in pr.staves.staves:
        try:
            out[st.index] = guess_clef(b, st) or ""
        except Exception:  # noqa: BLE001
            out[st.index] = ""
    pr._clef_shapes = out
    pr._clef_bin = None


def _clef_shape(pr, st) -> str:
    shapes = getattr(pr, "_clef_shapes", None)
    if shapes is not None and st.index in shapes:
        return shapes[st.index]
    if pr.gray is None:
        return ""
    from .clef_guess import guess_clef
    return guess_clef(_page_binary(pr), st) or ""


def _page_binary(pr):
    b = getattr(pr, "_clef_bin", None)
    if b is None:
        from .image import binarize_page
        b = binarize_page(pr.gray, False)
        pr._clef_bin = b
    return b


def _vote_start_clef(r, spec, prev, pr) -> None:
    """Full score, known instrument: clef at the start of a staff chosen by a vote — the read
    clef, the shape of the first sign (clef_guess), the current clef of the part (a clef at
    the start of a line almost always repeats that of the previous line) and the usual clef
    of the instrument; a clef impossible for the instrument is discarded. The "8" of a treble
    clef is removed for instruments that do not use it. On an old scan, the
    cello's bass clef was read as treble and the 1st violin's as "treble 8": the whole staff
    was wrong by an octave (or more)."""
    from ..model import Clef
    ins = getattr(spec, "instrument", "") or ""
    if not ins:
        return
    rc = getattr(r, "clef", None)
    if rc is not None and rc.sign == "percussion":
        return
    if rc is not None and rc.octave_change and ins not in OCTAVE_CLEF_OK:
        rc = Clef(rc.sign, rc.line, 0)
        r.clef = rc
    never = IMPOSSIBLE_CLEFS.get(ins, set())
    default = _spec_clef(spec)
    dc = _dict_clef(spec)
    if dc == "percussion" and rc is None and not _os_env("PS_NOPERCCLEF"):
        # unpitched percussion (snare drum, toms…): percussion clef read as "nothing" (two vertical strokes);
        # the vote gave the treble clef of the neighbouring staff and the key signature of the piece: notes
        # shifted from one page to another ("transposed")
        r.clef = Clef("percussion", 2)
        return
    if dc:
        # usual clef from the dictionary: the clef of the part may have stayed "treble" by default (instrument
        # chosen in the instruments window); cello and double bass switched to treble clef (two octaves too
        # high)
        from types import SimpleNamespace as _NS
        default = _spec_clef(_NS(clef=dc))
    shape = ""
    try:
        shape = _clef_shape(pr, r.staff)
    except Exception:  # noqa: BLE001
        shape = ""
    score: dict = {}

    def add(c, w):
        if c is None or c.sign not in "GFC":
            return
        k = c.sign
        if k in never:
            return
        score[k] = score.get(k, 0.0) + w
    add(rc, 1.0)
    if shape:
        add(Clef(shape, {"G": 2, "F": 4, "C": 3}[shape]), 1.2)
    # (a real change at the start of a line is announced by a courtesy clef at the end of the previous line:
    # the current clef is then already the new one)
    add(prev, 1.5)
    add(default, 1.0)
    if not score:
        return
    best = max(score, key=lambda k: (score[k], k == (rc.sign if rc else "")))
    if rc is not None and rc.sign == best:
        return
    if rc is None and prev is not None and prev.sign == best:
        return   # no clef read, the current clef fits: nothing to write
    # clef line: the one read, otherwise the current one, otherwise that of the instrument
    for c in (rc, prev, default):
        if c is not None and c.sign == best:
            r.clef = Clef(best, c.line, 0)
            return
    r.clef = Clef(best, {"G": 2, "F": 4, "C": 3}[best], 0)


def _clef_key_of(part, spec):
    """Expected clef (sign) and key signature of a part: the last ones read, otherwise those of
    the instrument."""
    clef, key = None, None
    for m in reversed(part.measures):
        if clef is None and m.clef is not None:
            clef = m.clef.sign
        if key is None and m.key is not None:
            key = m.key
        if clef is not None and key is not None:
            break
    if clef is None and spec is not None:
        c = _dict_clef(spec) or (spec.clef or "G")
        clef = "percussion" if c == "percussion" else c[0]
    return clef, key


def _dict_clef(spec) -> str:
    """Usual clef of the part's instrument from the dictionary ("": unknown)."""
    ins = getattr(spec, "instrument", "") or ""
    if not ins:
        return ""
    if ins in MULTI_STAFF and is_grand_staff_extra(getattr(spec, "name", "") or ""):
        # lower staff of a keyboard (left hand, pedals) or of a harp: bass clef. The dictionary's clef
        # (treble) is that of the upper staff; with the clef carried from a treble passage at the end of the
        # previous page, it outvoted the bass clef read at the start of the line (organ left hand an octave
        # and a third too high for a whole line)
        return "F"
    try:
        from .. import dictionaries as _dic
        ent = next((x for x in _dic.load().get("instruments", []) if x.get("name") == ins), None)
        return (ent.get("clef") or "") if ent is not None else ""
    except Exception:  # noqa: BLE001
        return ""


from ..layout import MULTI_STAFF, extra_staff_name, extra_staff_root, is_extra_staff, is_grand_staff_extra  # noqa: E402

# instruments that divide over several staves (strings) or occupy several
DIVISI_SECTIONS = {"Violin", "Viola", "Cello", "Double Bass"} | MULTI_STAFF
# clefs never used by the instrument: a staff in this clef is not its own, whatever the last clef read for the
# part (which may come from an error)
IMPOSSIBLE_CLEFS = {"Violin": {"F", "C"}, "Viola": {"F"}, "Double Bass": {"C"}, "Piccolo": {"F", "C"},
                    "Flute": {"F", "C"}, "Oboe": {"F", "C"}, "Clarinet": {"F", "C"}, "Trumpet": {"F", "C"},
                    "Tuba": {"G", "C"}, "Contrabassoon": {"G", "C"}, "Timpani": {"G", "C"},
                    "Horn": {"C"}, "English Horn": {"F", "C"}, "Harp": {"C"}}


def _label_hist_key(label):
    from .. import dictionaries as dic
    _, _, nums = dic.parse_label(dic._ocr_fix(label or ""))
    return dic.label_key(label), tuple(nums)


def _plan_by_alignment(sys_, labels, specs, res_by_idx, n_specs0, parts, prev_vis, skip=(), order=None,
                       groups=None, raw=None, seen=None, lost=None):
    """Ordered assignment of the staves of a system to the parts of the full score (dynamic
    programming): the k-th visible staff goes to a part of increasing rank, the skipped parts
    are hidden on this system. Each staff/part pair is scored from the name read in front of
    the staff, the clef, the number of lines, the key signature and the continuity with the
    previous system. Returns (plan, uncertain): plan {idx: (targets, anchored)}; uncertain:
    staves for which another part would be almost as likely. skip: staves of a new instrument
    (outside the alignment); order: order of the parts in the full score (instruments that
    appeared along the way are at their place); lost: staves numbered from 1 whose name was not read
    (dictionaries.unread_name_runs)."""
    from ..layout import staff_targets, _spec_instruments
    from .. import dictionaries as dic
    idxs = [idx for idx in sys_ if res_by_idx.get(idx) is not None and idx not in skip]
    N, M = len(idxs), n_specs0
    if N == 0 or M == 0 or N > 2 * M:
        return None, []
    order = list(order) if order is not None and len(order) == M else list(range(M))
    pos_of = {j: p for p, j in enumerate(order)}
    sins = _spec_instruments(specs[:M])
    labels0 = labels
    labels = dict(labels)
    first_of = {}
    # brace (harp, piano, divided section): the name written in front of only one of the staves applies to all
    # those of the brace
    for g in groups or []:
        a, b, sign = g[0], g[1], g[2]
        if sign != "brace" or not (0 <= a < b < len(sys_)):
            continue
        members = sys_[a:b + 1]
        named = [labels[i] for i in members if labels.get(i) and dic.match_instrument(labels[i], sins)[0]]
        # a brace joins 2 staves (harp, piano, divided section), 3 for the organ; larger, it is a misread
        # grouping (violins + viola + cello): no rule
        big = len(members) > 3 or (len(members) == 3 and not any(
            (dic.match_instrument(x, sins)[0] or {}).get("name") in MULTI_STAFF for x in named))
        if len(set(named)) == 1 and not big:
            first_of.update({i: i == members[0] for i in members})
            for i in members:
                if not (labels.get(i) and dic.match_instrument(labels[i], sins)[0]):
                    labels[i] = named[0]
    # "1re" / "Harpe": name centred over two staves, split into two lines by the OCR
    for a_, b_ in zip(sys_, sys_[1:]):
        la, lb = (raw or labels).get(a_, "") or "", labels.get(b_, "") or ""
        if re.fullmatch(r"\s*[1-4I]\s*(?:re|er|e|ère|nd|nde|°)?\.?\s*", la, flags=re.I) and lb \
                and a_ not in (lost or {}) \
                and dic.match_instrument(lb, sins)[0] is not None \
                and not ((labels.get(a_) or la) != la and dic.match_instrument(labels[a_], sins)[0] is not None
                         and dic.match_instrument(labels[a_], sins)[0] == dic.match_instrument(lb, sins)[0]
                         and dic.match_instrument(lb, sins)[2][:1] > dic.match_instrument(labels[a_], sins)[2][:1]):
            # (not "I" completed as "Viol. I" over "Viol. II")
            labels[a_] = la.strip() + " " + lb
            first_of[a_], first_of[b_] = True, False
    # last staves of the system without a name, as many as the string parts ending the full score (Violon 1,
    # Violon 2, Alto, Violoncelle, Contrebasse): these are them; a read clef that does not suit them cancels
    # the rule
    tail = []
    for idx in reversed(sys_):
        if labels.get(idx) or res_by_idx.get(idx) is None:
            break
        tail.insert(0, idx)
    strings = []
    for j in reversed([order[p] for p in range(M)]):
        sp = specs[j]
        if is_extra_staff(sp.name):
            continue
        if (sp.instrument or "") not in ("Violin", "Viola", "Cello", "Double Bass") \
                and not (sp.instrument == "Basso Continuo" and not strings):   # (the bass line under the strings)
            break
        strings.insert(0, sp)
    trimmed = False
    if len(strings) >= 3:
        if len(tail) > len(strings):
            # system without any name ("Fl." misread above the flute): the last staves are the strings
            tail = tail[-len(strings):]
        elif 2 <= len(tail) < len(strings) and len(tail) < len(sys_):
            # named violins ("Vⁿˢ"), viola, cello and double bass without a name (some 19th-century
            # editions): the strings following the instrument named above
            before = sys_[len(sys_) - len(tail) - 1]
            ins_b = dic.match_instrument(labels.get(before, "") or "", sins)[0]
            nb = ins_b.get("name") if ins_b else ""
            ks = [k for k, sp in enumerate(strings) if (sp.instrument or "") == nb]
            if ks and len(strings) - 1 - ks[-1] == len(tail):
                strings = strings[ks[-1] + 1:]
                trimmed = True
    if len(tail) >= (2 if trimmed else 3) and len(tail) == len(strings):
        bad = 0
        for idx, sp in zip(tail, strings):
            c_ = getattr(res_by_idx.get(idx), "clef", None)
            sg = (c_.sign or "")[:1] if c_ is not None and c_.sign else ""
            if sg and sg in IMPOSSIBLE_CLEFS.get(sp.instrument, set()):
                bad += 1
        # a single misread clef (C read as F) while the previous system showed the same strings, in the
        # same order: the rule holds
        same_prev = prev_vis is not None and len(prev_vis) in (len(tail), len(sys_)) and \
                [specs[j].full_name() for j in prev_vis if j < len(specs)][-len(tail):] == [sp.full_name() for sp in strings]
        # (strings announced by the violins named just above: a misread clef is not enough to rule them
        # out)
        # (as many staves as instruments, none of them named: each staff has its own)
        whole = not any(labels.values()) and len(sys_) == sum(1 for sp in specs[:M] if not is_extra_staff(sp.name))
        ok = bad == 0 or (bad == 1 and (same_prev or trimmed or whole))
        if ok and not trimmed and not any(labels.values()) and not whole and not same_prev and any(
                sp.instrument == "Viola" and getattr(getattr(res_by_idx.get(i_), "clef", None), "sign", None) == "G"
                for i_, sp in zip(tail, strings)):
            # fewer staves than instruments and a treble clef in the place of the violas: a string staff may be the
            # absent one, the clefs of all the staves decide
            ok = False
        if ok:
            for idx, sp in zip(tail, strings):
                labels[idx] = sp.full_name()
    # "Vons" on two consecutive staves (name without a number, centred or repeated) and two numbered parts of
    # the instrument (Violon 1, Violon 2): one part per staff
    def _same(a, b):
        # same name once the OCR is corrected ("Vns." / "vils." / "Vns. 14")
        if a == b:
            return True
        if not a or not b:
            return False
        pa, pb = dic._parse_label(dic._ocr_fix(a)), dic._parse_label(dic._ocr_fix(b))
        return bool(pa[0]) and pa[0].lower() == pb[0].lower() and not pa[2] and not pb[2]
    k_ = 0
    while k_ < len(sys_):
        lab = labels.get(sys_[k_], "") or ""
        e_ = k_
        while e_ + 1 < len(sys_) and _same(labels.get(sys_[e_ + 1], "") or "", lab):
            e_ += 1
        n_ = e_ - k_ + 1
        # ("Viol. II." twice: the second violins divided, not violin 1 then violin 2)
        if n_ >= 2 and lab and not re.search(r"\d", dic._ocr_fix(lab)) and not dic.is_divisi(lab) \
                    and not dic._parse_label(dic._ocr_fix(lab))[2]:
            ins_ = dic.match_instrument(lab, sins)[0]
            if ins_ is not None:
                nums_ = sorted({int(sp.number) for sp in specs[:M]
                                if (sp.instrument or dic.name_id(sp.name)) == ins_["name"] and (sp.number or "").isdigit()
                                and not is_extra_staff(sp.name)})
                if len(nums_) == n_:
                    for i_, nb in enumerate(nums_):
                        labels[sys_[k_ + i_]] = f"{lab} {nb}"
                        first_of[sys_[k_ + i_]] = True
        k_ = e_ + 1
    # parts continuing the instrument of the previous part (divisi staves, 2nd staff of the harp): a written
    # name rather designates the first
    ins_of = [specs[j].instrument or specs[j].name for j in order]
    cont = [p > 0 and ins_of[p] == ins_of[p - 1] for p in range(M)]
    placeholder = [specs[j].name.startswith("Portée") and not specs[j].instrument for j in order]
    # the next part is already an extra staff of this one ("Alto" then "Alto div. 2")
    extra_next = [p + 1 < M and is_extra_staff(specs[order[p + 1]].name)
                  and extra_staff_root(specs[order[p + 1]].name)[0] in (specs[order[p]].full_name(),
                                                                     extra_staff_root(specs[order[p]].name)[0])
                  for p in range(M)]
    rank = [0] * M
    for p in range(1, M):
        rank[p] = rank[p - 1] + 1 if cont[p] else 0
    exp = [_clef_key_of(parts[j], specs[j]) if j < len(parts) else (None, None) for j in order]
    multi = [(specs[j].instrument or "") in MULTI_STAFF for j in order]
    never = [IMPOSSIBLE_CLEFS.get(specs[j].instrument or "", set()) for j in order]
    full_sys = N >= sum(1 for j in range(M) if not is_extra_staff(specs[j].name))
    # keyboard joined by a brace (2 or 3 staves) in a system that hides other instruments (choir with
    # organ, voice and piano): the staves of the brace are the keyboard's, in order; the clef alone took
    # them for the alto and the bass (organ separated by an empty tenor staff)
    kb_rank: dict = {}
    for g in groups or []:
        a_, b_, sign_ = g[0], g[1], g[2]
        if sign_ == "brace" and 0 <= a_ < b_ < len(sys_) and 2 <= b_ - a_ + 1 <= 3:
            for r_, i_ in enumerate(sys_[a_:b_ + 1]):
                kb_rank[i_] = r_
    # name centred on a brace that was not seen: the only two staves in a row without a name, treble then bass
    if not kb_rank and labels and 2 * len(labels) > len(sys_):
        un = [k_ for k_, i_ in enumerate(sys_) if not labels.get(i_) and i_ not in (lost or {})]
        for a_, b_ in zip(un, un[1:]):
            cl_ = [getattr(getattr(res_by_idx.get(sys_[k_]), "clef", None), "sign", None) for k_ in (a_, b_)]
            if b_ == a_ + 1 and cl_ == ["G", "F"] and a_ - 1 not in un and b_ + 1 not in un:
                kb_rank.update({sys_[a_]: 0, sys_[b_]: 1})
    from ..layout import is_grand_staff_extra as _gse
    kb_part = [(0 if multi[p] and not is_extra_staff(specs[order[p]].name) else
                (extra_staff_root(specs[order[p]].name)[1] - 1 if _gse(specs[order[p]].name) else None))
               for p in range(M)]
    has_kb = any(k is not None for k in kb_part)
    pv = [pos_of[j] for j in (prev_vis or []) if j in pos_of]
    same_n = prev_vis is not None and len(pv) == N
    prev_set = set(pv)
    _vfam = {i["name"] for i in dic.load().get("instruments", []) if i.get("family") == "voices"}
    is_voice = [(specs[order[j]].instrument or dic.name_id(specs[order[j]].name)) in _vfam for j in range(M)]

    # (parts already printed on a system)
    has_sung = [j < len(parts) and any(getattr(m, "bbox", None) is not None for m in parts[j].measures) for j in order]

    def _n_notes(r_):
        return sum(1 for _x, ev in (getattr(r_, "events", None) or []) if getattr(ev, "notes", None))
    # lyrics read on this system: a busy staff without lyrics is an instrument ("Vln I" unread, taken for the
    # mezzo-soprano)
    sys_sung = any(_n_lyrics(res_by_idx[i_]) >= 2 for i_ in idxs)
    # parts named on the neighbouring staves (score order positions): an unnamed staff just above "Vln II" is
    # rather the part just before it (Violin 1) than a voice
    near_tg = {}
    for i_ in idxs:
        lb_ = labels.get(i_, "") or ""
        if lb_:
            near_tg[i_] = {pos_of[t[0]] for t in staff_targets(lb_, specs[:M])
                           if t[0] in pos_of and not is_extra_staff(specs[t[0]].name)}
    _main = [p_ for p_ in range(M) if not is_extra_staff(specs[order[p_]].name)]
    prev_main = {b_: a_ for a_, b_ in zip(_main, _main[1:])}
    next_main = {a_: b_ for a_, b_ in zip(_main, _main[1:])}
    _common = [x in dic.COMMON_INSTRUMENTS and not is_extra_staff(specs[order[p_]].name) for p_, x in enumerate(ins_of)]
    for p_ in range(M):   # (a staff without a name under the flutes: the oboe rather than "Flute 3")
        if dic.family_of(ins_of[p_]) == "woodwinds" and ins_of[p_] in ins_of[:p_]:
            _common[p_] = False
    # above the oboes: the flutes as well as the piccolo, rarer, that the list has between them
    prev_common = {b_: max((a_ for a_ in _main if a_ < b_ and _common[a_]), default=None) for b_ in _main}
    # strings at the foot of the system: from the first staff named so, all the names below being strings (a staff without
    # a name among them is one of them). str_top: rank of that staff
    ins_fam = [dic.family_of(x) for x in ins_of]
    str_top = None
    for k_ in range(len(sys_) - 1, -1, -1):
        e_ = dic.match_instrument(labels[sys_[k_]])[0] if labels.get(sys_[k_]) else None
        if e_ is not None:
            if e_["name"] not in ("Violin", "Viola", "Cello", "Double Bass"):
                break
            str_top = k_
    opts = []   # per staff: [(lo, hi, targets, score, anchored)]
    for s, idx in enumerate(idxs):
        r = res_by_idx[idx]
        lab = labels.get(idx, "") or ""
        divlab = dic.is_divisi(lab)
        orig_lab = first_of.get(idx, labels0.get(idx, "") == lab and bool(lab))
        tg = staff_targets(lab, specs[:M]) if lab else []
        if tg and not divlab:
            # name without "div." ("Violoncelle"): the part itself, not its divisi staff ("Violoncelle div.
            # 2", created by a misread system) — otherwise the whole rest of the instrument went into the
            # divisi part
            tg = [t for t in tg if t[0] >= M or " div. " not in specs[t[0]].name] or tg
        # a divisi part ("Violon 1 div. 2") is never the exact target of a name
        tg_set = {pos_of[t[0]] for t in tg if t[0] in pos_of and not is_extra_staff(specs[t[0]].name)}
        _roots = {specs[t[0]].full_name() for t in tg if t[0] < M}
        extra_of_tg = {pos_of[j] for j in range(M) if j in pos_of and is_extra_staff(specs[j].name)
                       and extra_staff_root(specs[j].name)[0] in _roots}
        fam = set()
        named = numbered = False
        if lab:
            ins, _, nb_ = dic.match_instrument(lab, sins)
            if ins is not None:
                named = True
                numbered = divlab and bool(nb_) and bool(tg_set)   # "1. Viol. geth.": the first violins only
                fam = {pos_of[j] for j in range(M) if (specs[j].instrument or dic.name_id(specs[j].name)) == ins["name"]}
            elif tg:
                named = True
        rclef = getattr(r, "clef", None)
        csign = rclef.sign if rclef is not None else None
        lost_ = (lost or {}).get(idx)
        if csign is None and lost_ and lost_[1]:   # (clef not read: that of the other staves of the group)
            csign = next((c_.sign for i_ in idxs if (lost.get(i_) or (None,))[0] == lost_[0]
                          for c_ in [getattr(res_by_idx[i_], "clef", None)] if c_ is not None and c_.sign), None)
        hist = None
        if seen and lab:
            key = _label_hist_key(lab)
            cnt = seen.get(key)
            if cnt:
                hj = max(cnt, key=cnt.get)
                hist = pos_of.get(hj)
        rkey = getattr(r, "key", None)
        nl = getattr(r.staff, "n_lines", 5) or 5
        n_lyr = _n_lyrics(r)
        sung = n_lyr >= 2 and not (named and ins is not None and ins["name"] not in _vfam and dic.exact_name(lab, ins))
        unsung = sys_sung and n_lyr == 0 and _n_notes(r) >= 8
        nxt_tg = near_tg.get(idxs[s + 1], set()) if not lab and s + 1 < len(idxs) else set()
        prv_tg = near_tg.get(idxs[s - 1], set()) if not lab and s > 0 else set()
        among = str_top is not None and sys_.index(idx) > str_top and not lab
        near_ok = {prev_main.get(t_) for t_ in nxt_tg} | {next_main.get(t_) for t_ in prv_tg} \
            | {prev_common.get(t_) for t_ in nxt_tg}
        o = []
        for j in range(M):
            sc = 0.0
            if sung:
                # staff with lyrics: a singer, not an instrument ("Meu." taken for the cornet)
                sc += 1.0 if is_voice[j] else 0.0 if placeholder[j] else -5.0   # ("Staff 6", without a name: perhaps)
            elif unsung and is_voice[j]:
                sc -= 3.0
            elif not lab and is_voice[j] and not has_sung[j]:
                sc -= 4.0   # singer of a later page (list made from all pages), without a name nor lyrics here
            if lost_ and lost_[0] != idx and cont[j] and is_extra_staff(specs[order[j]].name):
                sc += 8.0
            if not lab and _common[j]:
                sc += 0.6   # (the flutes rather than the piccolo)
            if lost_ and lost_[0] == idx and ins_of[j] in lost_[1]:
                sc -= 8.0   # numbers starting again at 1: neither the instrument above nor the one below
            if among and ins_fam[j] and ins_fam[j] != "strings":
                sc -= 8.0   # no bassoon under the violins of a full score
            if j in near_ok:
                sc += 1.0   # the part next to the one named on the neighbouring staff
            if hist is not None and j == hist:
                sc += 6.0   # same name assigned to this part on the previous systems
            if named:
                if placeholder[j] and not fam:
                    sc += 1.0   # instrument still without a name ("Staff 6"): named by this page
                else:
                    # "C.B. Div.": one of the staves of the section, not necessarily the first
                    exact = j in tg_set and not (divlab and len(fam) > 1 and not numbered)
                    # extra staff of the named part ("Harp II" repeated in front of the 2nd staff of harp 2)
                    of_target = j in extra_of_tg
                    sc += 8.0 if exact else (7.0 if of_target else (
                        (0.0 if numbered else 4.0) if (j in fam or j in tg_set) else -6.0))
                if j in fam and not cont[j] and orig_lab and not dic.is_divisi(lab):
                    sc += 1.5
                if tg_set and j not in tg_set and not divlab and " div. " in specs[order[j]].name:
                    # "Violoncelle": the part itself rather than its divisi staff
                    sc -= 4.0
            elif dic.is_divisi(lab) and cont[j]:
                sc += 2.0   # "Div." alone: extra staff of a divided section
            sc -= 0.05 * rank[j]   # on a tie, the first free staff of the instrument
            ec, ek = exp[j]
            if csign and ec:
                if (csign == "percussion") != (ec == "percussion"):
                    sc -= 4.0
                elif multi[j]:
                    sc += 0.3 if csign == ec else -0.3   # harp, piano: treble or bass clef freely
                elif csign == ec:
                    sc += 1.5
                else:
                    sc -= 2.5
            if csign in never[j]:
                sc -= 6.0
            want = getattr(specs[order[j]], "lines", 0) or 0
            if want:
                sc += 3.0 if want == nl else -5.0
            elif nl != 5 and ec != "percussion":
                sc -= 3.0
            if rkey is not None and ek is not None and ec != "percussion":
                sc += 0.8 if rkey == ek else -0.8
            if same_n and pv[s] == j:
                sc += 2.0
            elif j in prev_set:
                sc += 0.5
            if has_kb and idx in kb_rank and not named:
                sc += 3.0 if kb_part[j] == kb_rank[idx] else (-1.5 if kb_part[j] is None else 0.0)
            if has_kb and not named:
                # exact tie between parts of the same clef (soprano or tenor for a lone treble staff above the
                # organ): the first one in the score
                sc -= 0.01 * j
            o.append((j, j, [(order[j], "direct", 0)], sc, named and j in tg_set))
            if s > 0 and not extra_next[j]:
                # (an extra staff already exists under this part: that is the one taken); extra staff of the
                # part of the staff above (divided section, "Velles Div." over 2 or 3 staves): same part, no
                # advance in the order
                dsc = -0.9 if (named or dic.is_divisi(lab)) else -1.5
                if named:
                    # the name designates another part of the instrument ("Harp II" under harp 1): not an
                    # extra staff of the one above
                    dsc += 6.0 if j in tg_set else (5.0 if j in fam and not tg_set else
                                                    (1.0 if j in fam else -6.0))
                elif dic.is_divisi(lab):
                    dsc += 4.0
                elif lost_ and lost_[0] != idx:
                    dsc += 8.0   # "4." under "1.2.": same instrument as above
                if csign and ec:
                    if (csign == "percussion") != (ec == "percussion"):
                        dsc -= 4.0
                    elif multi[j]:
                        dsc += 0.3 if csign == ec else -0.3
                    elif csign == ec:
                        dsc += 1.5
                    else:
                        dsc -= 2.5
                if csign in never[j]:
                    dsc -= 6.0
                if ec == "percussion" or (getattr(specs[order[j]], "lines", 0) or 0) in (1, 2):
                    dsc -= 3.0   # percussion: no divisi
                if (specs[order[j]].instrument or "") not in DIVISI_SECTIONS:
                    dsc -= 4.0   # winds: two staves = two sections, not a divisi
                if full_sys and not dic.is_divisi(lab):
                    # as many staves as instruments (complete system): each staff has its instrument, an extra
                    # staff of a section would force skipping one
                    dsc -= 3.0
                o.append((j, j, [], dsc, ("div", order[j])))
        if len(tg) > 1 and len(tg_set) == len(tg):
            lo, hi = min(tg_set), max(tg_set)
            # (as good as the best of them alone: "Fl. I. II." is both flutes, also when the clef and the key are read)
            alone = max((x[3] for x in o if x[0] == x[1] and x[0] in tg_set and not isinstance(x[4], tuple)), default=8.0)
            o.append((lo, hi, tg, max(8.0, alone) + 1.0 * (len(tg) - 1), True))
        opts.append(o)

    def isdiv(op):
        return isinstance(op[4], tuple)

    def link(prev, cur):
        """Staff cur can follow prev; penalty for the parts skipped between them."""
        if isdiv(cur):
            return (0.0 if prev[1] == cur[0] else None)
        return (-SKIP * (cur[0] - prev[1] - 1)) if prev[1] < cur[0] else None
    SKIP = 0.4
    NEG = -1e9
    # forward: F[s][k] = best score of staves 0..s, staff s taking option k
    F = [[NEG] * len(o) for o in opts]
    back = [[-1] * len(o) for o in opts]
    for k, op in enumerate(opts[0]):
        if not isdiv(op):
            F[0][k] = op[3] - SKIP * op[0]
    for s in range(1, N):
        for k, op in enumerate(opts[s]):
            sc = op[3]
            best, arg = NEG, -1
            for k2, op2 in enumerate(opts[s - 1]):
                pen = link(op2, op)
                if pen is not None and F[s - 1][k2] > NEG:
                    v = F[s - 1][k2] + pen
                    if v > best:
                        best, arg = v, k2
            if arg >= 0:
                F[s][k], back[s][k] = best + sc, arg
    # backward: B[s][k] = best score of staves s+1.. given option k at s
    B = [[NEG] * len(o) for o in opts]
    for k, op in enumerate(opts[-1]):
        B[-1][k] = -SKIP * (M - 1 - op[1])
    for s in range(N - 2, -1, -1):
        for k, op in enumerate(opts[s]):
            best = NEG
            for k2, op2 in enumerate(opts[s + 1]):
                pen = link(op, op2)
                if pen is not None and B[s + 1][k2] > NEG:
                    best = max(best, B[s + 1][k2] + op2[3] + pen)
            B[s][k] = best
    ends = [(F[-1][k] + B[-1][k], k) for k in range(len(opts[-1])) if F[-1][k] > NEG]
    if not ends:
        return None, []
    total, k = max(ends)
    choice = [0] * N
    for s in range(N - 1, -1, -1):
        choice[s] = k
        k = back[s][k]
    plan, unsure = {}, []
    chain = 0
    if _os_env("PS_DBGASSIGN"):
        print("ASSIGN", [(labels.get(i, ""), getattr(getattr(res_by_idx.get(i), "clef", None), "sign", None))
                         for i in idxs], [opts[s][choice[s]][:2] + (opts[s][choice[s]][4],) for s in range(N)],
              "prev", prev_vis, "order", order, [opts[s][choice[s]][2] for s in range(N)])
    for s, idx in enumerate(idxs):
        lo, hi, tg, _, anch = opts[s][choice[s]]
        if isinstance(anch, tuple):
            chain += 1
            anch = ("div", anch[1], chain)
        else:
            chain = 0
        plan[idx] = (tg, anch)
        # another instrument almost as likely (a confusion between staves of the same instrument — divisi,
        # harp — does not count)
        alt = max((F[s][k2] + B[s][k2] for k2 in range(len(opts[s]))
                   if k2 != choice[s] and F[s][k2] > NEG and B[s][k2] > NEG
                   and ins_of[opts[s][k2][0]] != ins_of[lo]), default=NEG)
        if total - alt < 1.0:
            unsure.append(idx)
    return plan, unsure


def _plan_by_name(sys_, labels, specs, res_by_idx, n_specs0):
    """Assignment of the staves of a system from their names. Staves whose name designates a
    part serve as anchors (longest increasing sequence in part order); the others
    (unreadable name, backward reference, part already served) are placed by position
    BETWEEN the anchors surrounding them, instead of consuming the next free part (which
    shifted the whole rest of the system)."""
    from ..layout import staff_targets
    idxs = [idx for idx in sys_ if res_by_idx.get(idx) is not None]
    tg = {idx: staff_targets(labels.get(idx, ""), specs) for idx in idxs}
    # anchors: longest strictly increasing sequence (disjoint [min, max] intervals)
    cand = [(i, min(t[0] for t in tg[idx]), max(t[0] for t in tg[idx]))
            for i, idx in enumerate(idxs) if tg[idx]]
    best, prev = [1] * len(cand), [-1] * len(cand)
    for a in range(len(cand)):
        for b in range(a):
            if cand[b][2] < cand[a][1] and best[b] + 1 > best[a]:
                best[a], prev[a] = best[b] + 1, b
    chain = []
    if cand:
        a = max(range(len(cand)), key=lambda j: (best[j], -j))
        while a >= 0:
            chain.append(cand[a])
            a = prev[a]
        chain.reverse()
    plan = {}
    used = set()
    for i, lo, hi in chain:
        plan[idxs[i]] = (tg[idxs[i]], True)
        used.update(t[0] for t in tg[idxs[i]])
    # gaps between anchors
    bounds = [(-1, -1, -1)] + chain + [(len(idxs), n_specs0, n_specs0)]
    for (ia, _, ha), (ib, lb, _) in zip(bounds, bounds[1:]):
        gap = list(range(ia + 1, ib))
        if not gap:
            continue
        free = [j for j in range(ha + 1, min(lb, n_specs0)) if j not in used]
        if not free:
            continue
        exact = len(free) == len(gap)
        for gi, i in enumerate(gap):
            idx = idxs[i]
            lab = labels.get(idx, "")
            remaining = len(gap) - gi
            j = _positional_target(specs, lab, (free[0] - 1) if free else ha, used,
                                   remaining, n_specs0, strict=bool(lab) and not tg[idx],
                                   limit=lb)
            if j is None and exact and free:
                j = free[0]
            if j is None:
                continue
            plan[idx] = ([(j, "direct", 0)], False)
            used.add(j)
            free = [x for x in free if x > j and x not in used]
    return plan


def _positional_target(specs, label, prev_pi, used, remaining_staves, n_specs0, strict=False, limit=None):
    """Part based on the staff order: the next unserved one after the previous. strict: label
    read but not recognised → only if the remaining staves are as many as the remaining parts
    (no hidden staff)."""
    from .. import dictionaries as dic
    free = [j for j in range(prev_pi + 1, n_specs0 if limit is None else min(limit, n_specs0))
            if j not in used]
    if not free:
        return None
    if label:
        ins, _, nums = dic.match_instrument(label)
        if ins is not None:
            same = [j for j in free if (specs[j].instrument or dic.name_id(specs[j].name)) == ins["name"]
                    and (not nums or not specs[j].players or set(specs[j].players) & set(nums))]
            if same:
                return same[0]
            if len(free) != remaining_staves:
                return None
    if strict and len(free) != remaining_staves:
        return None
    return free[0]


def _raw_dur(m):
    """Read duration of a measure (longest voice), before the rhythmic corrections; None: empty
    measure, whole-measure rest or measure repeat."""
    if m is None or not m.events or getattr(m, "repeat_bars", 0):
        return None
    vs: dict = {}
    for e in m.events:
        if e.grace:
            continue
        if e.measure_rest:
            return None
        vs[e.voice] = vs.get(e.voice, 0) + e.quarters()
    return max(vs.values()) if vs else None


def _ts_quarters(t) -> Fraction:
    return Fraction(t[0] * 4, t[1])


def _ts_partial(r, c) -> bool:
    """Incomplete reading r of time signature c: same unit and top digits contained in those of c
    ("2/8" or "1/8" for "12/8")."""
    return r != c and r[1] == c[1] and str(r[0]) in str(c[0]) and r[0] < c[0]


def _column_fit(parts, a: int, b: int, q) -> tuple:
    """(measures lasting q, measures counted) in columns [a, b[ of all staves."""
    fit, tot, _over = _column_fit3(parts, a, b, q)
    return fit, tot


def _column_fit3(parts, a: int, b: int, q) -> tuple:
    """(measures lasting q, measures counted, measures longer than q). A measure read too short
    (missed rest or note) says nothing; a measure too long contradicts q."""
    fit = tot = over = 0
    for p in parts:
        for i in range(a, min(b, len(p.measures))):
            d = _raw_dur(p.measures[i])
            if d is None:
                continue
            tot += 1
            fit += d == q
            over += d > q
    return fit, tot, over


def _ts_better(parts, a, b, c, ref, strict: bool = False) -> bool:
    """Time signature c fits the measures of columns [a, b[ clearly better than ref: more
    measures lasting c, and almost none longer than c."""
    fit_c, tot, over_c = _column_fit3(parts, a, b, _ts_quarters(c))
    fit_r, _t, over_r = _column_fit3(parts, a, b, _ts_quarters(ref))
    if _os_env("PS_DBGTS"):
        print("BETTER", a, c, ref, "fit_c", fit_c, "tot", tot, "over_c", over_c, "fit_r", fit_r, flush=True)
    return tot >= 4 and fit_c >= 3 and fit_c >= 2 * fit_r + 1 and over_c * (3 if strict else 1) <= fit_c \
        and fit_c - over_c >= 2 * max(0, fit_r - over_r) + 3 and (fit_c >= 0.35 * tot or fit_r <= 0.1 * tot)


def _ts_from_quarters(q, hint=None):
    """Time signature of a measure duration (in quarter notes); hint: partial readings (unit)."""
    if hint:
        for t in hint:
            if _ts_quarters(t) == q:
                return t
        den8 = any(t[1] == 8 for t in hint)
    else:
        den8 = False
    if (q * 2).denominator != 1 or q <= 0:
        return None
    if q.denominator == 1 and not (den8 and q in (3, 6, 9, 12) and q != 3) and not (den8 and q == 3):
        return (int(q), 4)
    return (int(q * 2), 8)


def _share_time_signatures(parts: list[Part], raw: bool = False, pages=(), before=None) -> None:
    """Full score: a time signature read on most staves applies to all. raw (before the rhythmic
    corrections): the readings of the same column vote together ("2/8" read on one staff
    confirms "12/8" read on another) with the duration of the following measures (a time
    signature read on few staves is kept if the measures confirm it); and a time signature
    change that no staff read is deduced from the measure durations when, after a system
    start or a double barline, almost all measures of all staves have the same other
    duration. pages: those of the measures; a time signature seen on the whole system (column_time) is taken as it is.
    before: time signature in force before the first measure, when it is known."""
    from .column_time import printed
    if len(parts) < 2:
        return
    n = max(len(p.measures) for p in parts)
    cur: dict = {id(p): before for p in parts} if before else {}
    first = -1 if before else 0   # measure whose time signature is taken whatever the number of staves
    cols = sorted({mi for p in parts for mi, m in enumerate(p.measures) if m.time})

    def next_col(mi):
        return next((c for c in cols if c > mi), n)
    for mi in range(n):
        ts = [p.measures[mi].time for p in parts if mi < len(p.measures) and p.measures[mi].time]
        if not ts:
            continue
        if (4, 4) in ts and (2, 2) in ts:
            # "C" and "¢" (same sign, the stroke seen or not on a scan): one reading, the majority one
            # (a "C" on a scan often seems crossed by a stem or a smudge: "¢" only when clearly in the majority)
            maj = (2, 2) if ts.count((2, 2)) >= 1.5 * ts.count((4, 4)) else (4, 4)
            ts = [maj if t in ((4, 4), (2, 2)) else t for t in ts]
        best = max(set(ts), key=ts.count)
        # staves printed in this system only: the instruments left out of it (rests added) do not vote
        n_vote = len(parts)
        n_vote = sum(1 for p in parts if mi < len(p.measures) and p.measures[mi].bbox is not None) or len(parts)
        enough = ts.count(best) >= max(2, 0.4 * n_vote) or mi == first
        prev = max(set(cur.values()), key=list(cur.values()).count) if cur else None
        sure = printed(parts, pages, mi)
        enough = enough or sure
        if raw and not sure and mi != first and prev is not None:
            end = min(next_col(mi), mi + 12)

            def support(c):
                return ts.count(c) + 0.5 * sum(1 for r in ts if _ts_partial(r, c))
            cands = sorted(set(ts), key=lambda c: (-support(c), -ts.count(c)))
            fit_prev, tot = _column_fit(parts, mi, end, _ts_quarters(prev))
            chosen = None
            for c in cands:
                if _ts_quarters(c) == _ts_quarters(prev):
                    if c == prev:
                        break
                    continue
                fit_c, _t = _column_fit(parts, mi, end, _ts_quarters(c))
                # enough measures, clearly more lasting the new time signature
                if _ts_better(parts, mi, end, c, prev) and fit_c >= 0.35 * tot \
                        and (support(c) >= 1.5 or fit_c >= 0.5 * tot):
                    chosen = c
                    break
            if chosen is not None:
                best, enough = chosen, True
            elif not enough or (best != prev and _column_fit(parts, mi, end, _ts_quarters(best))[0]
                                < _column_fit(parts, mi, end, _ts_quarters(prev))[0]
                                and ts.count(best) < 0.75 * n_vote):
                best, enough = prev, False
        if raw and not sure and (mi == first or prev is None) and len(set(ts)) > 1:
            # first time signature: a digit misread on most staves ("2/4" read as "9/4" in an old font);
            # another reading that the measure duration clearly confirms wins
            end = min(next_col(mi), mi + 12)
            fit_b, tot = _column_fit(parts, mi, end, _ts_quarters(best))
            if _os_env("PS_DBGTS"):
                for p_ in parts[:6]:
                    print("  M", [(_raw_dur(m), [(e.duration_type, e.dots, e.voice, e.is_rest) for e in m.events][:6])
                                  for m in p_.measures[mi:mi + 2]])
                print("TS0", mi, ts, best, fit_b, tot, {c: _column_fit(parts, mi, end, _ts_quarters(c)) for c in set(ts)})
            for c in sorted(set(ts) - {best}, key=lambda c: -ts.count(c)):
                if _ts_better(parts, mi, end, c, best, strict=True):
                    best, enough = c, True
                    break
        if not enough and mi != first:
            for p in parts:
                if mi < len(p.measures) and p.measures[mi].time and p.measures[mi].time != cur.get(id(p)):
                    p.measures[mi].time = None  # isolated time signature: reading error
            continue
        for p in parts:
            if mi < len(p.measures):
                p.measures[mi].time = best if cur.get(id(p)) != best or mi == 0 else None
                cur[id(p)] = best
    if raw:
        _infer_missed_time_changes(parts)


def _infer_missed_time_changes(parts: list[Part]) -> int:
    """Full score: time signature change that no staff read. After a system start or a double
    barline, the following measures (up to the next time signature, at most 12 columns)
    almost all have, in all staves, the same duration different from the time signature in
    force: this time signature is deduced. Returns the number of additions."""
    if len(parts) < 2:
        return 0
    from collections import Counter
    ref = parts[0]
    n = max(len(p.measures) for p in parts)
    added = 0
    if not any(p.measures and p.measures[0].time for p in parts):
        # no time signature read at the start (excerpt taken in the middle of a piece): deduced from the
        # measure duration if it is clear (otherwise provisional 4/4, asked later)
        end = next((c for c in range(1, n) if any(c < len(p.measures) and p.measures[c].time
                                                  for p in parts)), n)
        durs = [d for d in (_raw_dur(p.measures[i]) for p in parts for i in range(0, min(end, 12, len(p.measures))))
                if d is not None]
        if _os_env("PS_DBGTS"):
            print("TSINF0", end, sum(1 for d in durs if d > Counter(durs).most_common(1)[0][0]), Counter(durs).most_common(4), len(durs))
        if len(durs) >= 8:
            mc = Counter(durs).most_common(2)
            q, cnt = mc[0]
            second = mc[1][1] if len(mc) > 1 else 0
            ts = _ts_from_quarters(q)
            # (without a reading, the default 4/4 is only an assumption: it is enough that it almost never
            # fits)
            if ts is not None and cnt >= 0.45 * len(durs) and cnt >= 3 * second and Fraction(1, 2) <= q <= 12 \
                    and sum(1 for d in durs if d == 4) <= 0.15 * len(durs):
                for p in parts:
                    if p.measures:
                        p.measures[0].time = ts
                added += 1
    mi = 1
    while mi < n:
        times = [p.measures[mi].time for p in parts if mi < len(p.measures) and p.measures[mi].time]
        if times:
            mi += 1
            continue
        start = any(mi < len(p.measures) and p.measures[mi].new_system for p in parts) or any(
            mi - 1 < len(p.measures) and p.measures[mi - 1].barline_right in ("light-light", "light-heavy")
            or mi - 1 < len(p.measures) and getattr(p.measures[mi - 1], "repeat_end", False) for p in parts)
        if not start:
            mi += 1
            continue
        cur = None
        for i in range(mi - 1, -1, -1):
            if i < len(ref.measures) and ref.measures[i].time:
                cur = ref.measures[i].time
                break
        if cur is None:
            mi += 1
            continue
        end = next((c for c in range(mi + 1, n) if any(c < len(p.measures) and p.measures[c].time
                                                       for p in parts)), n)
        end = min(end, mi + 12)
        durs = [_raw_dur(p.measures[i]) for p in parts for i in range(mi, min(end, len(p.measures)))]
        durs = [d for d in durs if d is not None]
        if len(durs) < 6:
            mi += 1
            continue
        q, cnt = Counter(durs).most_common(1)[0]
        fit_cur = sum(1 for d in durs if d == _ts_quarters(cur))
        if sum(1 for d in durs if d > q) * 3 > cnt:
            mi += 1
            continue   # longer measures: q comes from missed notes or rests
        ts = _ts_from_quarters(q)
        # the dominant duration must clearly be so, and the current one almost absent; the previous measure
        # (end of the section) keeps the old duration
        prev_durs = [d for d in (_raw_dur(p.measures[mi - 1]) for p in parts if mi - 1 < len(p.measures))
                     if d is not None]
        if ts is None or q == _ts_quarters(cur) or cnt < 0.55 * len(durs) or fit_cur > 0.15 * len(durs) or \
                (prev_durs and sum(1 for d in prev_durs if d == q) > 0.5 * len(prev_durs)) or \
                not (Fraction(1, 2) <= q <= 12):
            mi += 1
            continue
        for p in parts:
            if mi < len(p.measures):
                p.measures[mi].time = ts
        added += 1
        mi = end
    return added


def _link_open_curves(parts: list[Part]) -> None:
    """Connects slurs cut by a system break: curve open to the right at the end of a system
    and/or open to the left at the start of the next. Same pitch → tie, otherwise phrasing
    slur."""
    for part in parts:
        seqs: dict[int, list[Event]] = {}
        for m in part.measures:
            for e in m.events:
                if not e.is_rest and e.notes:
                    seqs.setdefault(e.voice, []).append(e)
        for seq in seqs.values():
            for prev, cur in zip(seq, seq[1:]):
                r = getattr(prev, "open_right", False)
                l_ = getattr(cur, "open_left", False)
                if not (r or l_):
                    continue
                common = [(a, b) for a in prev.notes for b in cur.notes if a.pitch.diatonic() == b.pitch.diatonic()]
                if common and (r or l_):  # only one end seen: same pitch → tie
                    for a, b in common[:1]:
                        a.tie_start = True
                        b.tie_stop = True
                else:
                    prev.slur_start += 1
                    cur.slur_stop += 1
            for e in seq:
                for attr in ("open_left", "open_right"):
                    if hasattr(e, attr):
                        delattr(e, attr)


def _stabilise_keys(parts: list[Part], together: bool = False) -> None:
    """A key signature read differently on a single system is a reading error: a key signature
    change is only kept if it is confirmed by the next system (after a double barline) or by
    the next two (without a double barline). together: staves of the same instrument (piano);
    their readings vote together."""
    groups = [list(range(len(parts)))] if together else [[k] for k in range(len(parts))]
    for grp in groups:
        ref = parts[grp[0]]
        sys_idx = [mi for mi, m in enumerate(ref.measures) if m.new_system or mi == 0]
        if not sys_idx:
            continue
        votes = []
        for mi in sys_idx:
            v = [getattr(parts[k].measures[mi], "_read_key", parts[k].measures[mi].key)
                 for k in grp if mi < len(parts[k].measures)]
            votes.append([x for x in v if x is not None])

        def mode(v, prefer=None):
            if not v:
                return prefer
            best = max(v.count(x) for x in v)
            cands = [x for x in set(v) if v.count(x) == best]
            if prefer in cands:
                return prefer
            return max(cands, key=abs)

        allv = [x for v in votes for x in v]
        if not allv:
            continue
        cur = None
        for i, mi in enumerate(sys_idx):
            if cur is None:
                first = [x for v in votes[:3] for x in v] or allv
                k = mode(first)
                v0 = votes[i]
                end0 = sys_idx[1] if len(sys_idx) > 1 else len(ref.measures)
                if v0 and k is not None and \
                        max(v0.count(x) for x in v0) >= 0.7 * len(v0) and mode(v0) != k and \
                        any(parts[g].measures[j].key == k for g in grp for j in range(mi + 1, end0)
                            if j < len(parts[g].measures)):
                    # key signature read on the first system, then a change to the key of the next systems read in
                    # the middle of this one: the start keeps the key read there
                    k = mode(v0)
            else:
                k = mode(votes[i], prefer=cur)
                if k is None:
                    k = cur
                if k != cur:
                    dbl = mi > 0 and any(mi - 1 < len(parts[g].measures)
                                         and parts[g].measures[mi - 1].barline_right in ("light-light", "light-heavy")
                                         for g in grp)
                    need = 1 if dbl else 2
                    # confirming systems: those where the staff was read (full score: a staff hidden on the
                    # next systems neither confirms nor contradicts the change)
                    nxt = [v for v in votes[i + 1:] if v][:need]
                    if len(nxt) < need:
                        need = len(nxt)  # end of the score: what remains
                    # all staves agree, here and on the confirming systems
                    unanimous = all(x == k for x in votes[i]) and all(v and all(x == k for x in v) for v in nxt)
                    if (need and len(nxt) < need) or not unanimous:
                        k = cur  # unconfirmed change: ignored
            for g in grp:
                if mi < len(parts[g].measures):
                    parts[g].measures[mi].key = k if k != cur else None
            cur = k
        # changes in the middle of a system kept as they are


def _place_directions(m: Measure, dirs, evs, d: float) -> None:
    """Attaches each marking to the neighbouring event (dynamic: the closest; hairpin start,
    text: the first to the right; hairpin end: the note where it stops, or after the last
    note of the measure)."""
    seq = sorted([(x, e) for x, e in evs if not e.grace], key=lambda t: t[0])
    for x, dr in sorted(dirs, key=lambda t: t[0]):
        target, after = None, False
        if seq:
            if dr.kind == "dynamic":
                target = min(seq, key=lambda t: abs(t[0] - x))[1]
            elif dr.kind == "octave" and dr.value.startswith("stop"):
                left = [e for ex, e in seq if ex <= x]
                target, after = (left[-1], True) if left else (seq[0][1], False)
            else:
                tol = 0.7 * d if (dr.kind == "wedge" and dr.value == "stop") else 1.0 * d
                right = [e for ex, e in seq if ex >= x - tol]
                if right:
                    target = right[0]
                elif dr.kind == "wedge" and dr.value != "stop":
                    # hairpin starting under the last note (whole note held, the hairpin begins a little after
                    # its head): it starts on that note. Placed after it, it started at the end of the measure,
                    # where its end also is: no length, not drawn
                    target = seq[-1][1]
                else:
                    target, after = seq[-1][1], True
        if target is not None:
            dr.event_id, dr.after, dr.voice = target.id, after, target.voice
        box = getattr(dr, "_box", None)
        if box is not None:
            if m.bbox is not None:
                x0, y0, x1, y1 = box
                dr.bbox = BBox(m.bbox.page, int(x0), int(y0), max(1, int(x1 - x0)), max(1, int(y1 - y0)))
            del dr._box
        m.directions.append(dr)


def _median_width(bounds):
    w = sorted(bounds[i + 1] - bounds[i] for i in range(1, len(bounds) - 2))
    return w[len(w) // 2] if w else 0.0


def _fix_barlines(bars, r, start, staff, time, d):
    """Single-voice staff: missed barline (hidden by a slur) or extra one (stem, slur stroke
    taken for a barline), based on the rhythm.
    - two neighbouring measures too short whose sum makes a correct measure: the barline
      separating them is removed;
    - a measure lasting exactly two measures: cut where the first one fills up."""
    from fractions import Fraction
    if not time or r.time_changes or not bars:
        return bars
    exp = Fraction(4 * time[0], time[1])
    bounds = [start] + [x for x, _ in bars] + [staff.x1 + 1]

    def seg(a, b):
        evs = sorted([(x, e) for x, e in r.events if a <= x < b and not e.grace], key=lambda t: t[0])
        if any(e.measure_rest or e.multi_rest > 1 for _, e in evs):
            return None
        out = []
        for x, e in evs:
            if out and x - out[-1][0] < 0.3 * d:
                if e.quarters() != out[-1][1].quarters():
                    return None  # two voices with different rhythms: not judged
                continue  # chord written as two neighbouring heads
            out.append((x, e))
        return out

    # tiny measure between two "barlines" (stem or stroke taken for a barline right next to a real barline):
    # the right barline is removed
    tiny = set()
    for i in range(1, len(bounds) - 2):
        a, b = bounds[i], bounds[i + 1]
        n_ev = sum(1 for x, _ in r.events if a <= x < b)
        if b - a < 2.6 * d and n_ev <= 1 and i < len(bars) and bars[i][1] == "regular":
            tiny.add(i)
    if tiny:
        bars = [bb for j, bb in enumerate(bars) if j not in tiny]
        bounds = [start] + [x for x, _ in bars] + [staff.x1 + 1]
    segs = [seg(bounds[i], bounds[i + 1]) for i in range(len(bounds) - 1)]
    dur = [None if sg is None else sum((e.quarters() for _, e in sg), Fraction(0)) for sg in segs]
    drop, add = set(), []
    for i in range(1, len(segs) - 1):
        # barline i (between segs[i] and segs[i+1]): neither the first measure (anacrusis) nor the end of the
        # staff
        if i >= len(bars) or bars[i][1] != "regular":
            continue
        a_, b_ = dur[i], dur[i + 1]
        if a_ is None or b_ is None or not segs[i] or not segs[i + 1] or (i - 1) in drop:
            continue
        if i + 1 == len(segs) - 1:
            continue
        # the "barline" must touch a note (stem taken for a barline): two measures too short more often come
        # from missed notes
        bx = bars[i][0]
        near = min((abs(x - bx) for x, _ in segs[i] + segs[i + 1]), default=99 * d)
        merged_w = bounds[i + 2] - bounds[i]
        if a_ < exp and b_ < exp and a_ + b_ == exp and near < 0.6 * d and \
                merged_w <= 1.4 * max(1.0, _median_width(bounds)):
            drop.add(i)
    widths = sorted(bounds[i + 1] - bounds[i] for i in range(1, len(bounds) - 2)) or [0]
    med_w = widths[len(widths) // 2]
    for i, sg in enumerate(segs):
        if not sg or dur[i] != 2 * exp:
            continue
        # a measure containing two is clearly wider than the others (otherwise it is the assumed time
        # signature that is wrong)
        if len(widths) < 2 or bounds[i + 1] - bounds[i] < 1.5 * med_w:
            continue
        t = Fraction(0)
        for k, (x, e) in enumerate(sg[:-1]):
            t += e.quarters()
            if t == exp:
                nx = sg[k + 1][0]
                cut = (x + nx) / 2
                # each half must have room for a measure
                if cut - bounds[i] >= 3 * d and bounds[i + 1] - cut >= 3 * d:
                    add.append((cut, "regular"))
                break
    if os.environ.get("PS_BARFIX_DEBUG"):
        print("BARFIX", staff.index, "tiny", sorted(tiny), "drop", sorted(drop), "add", [round(x) for x, _ in add])
    if not drop and not add:
        return bars  # (tiny barlines already removed)
    out = [b for j, b in enumerate(bars) if j not in drop] + add
    return sorted(out, key=lambda t: t[0])


def _staff_measures(score: Score, part: Part, st_state: dict, r: StaffResult, pr: PageRead,
                    first_system: bool, allow_multirest: bool = True) -> list[Measure]:
    staff = r.staff
    d = staff.space
    changes = sorted(([(float(staff.x0), r.clef)] if r.clef else []) + list(r.clef_changes), key=lambda c: c[0])

    def clef_at(x, default):
        c = default
        for cx, cl in changes:
            if cx <= x:
                c = cl
        return c

    syn = getattr(r, "_synthetic", False)   # system not re-read: its measures as they were
    bars = [(x, t) for x, t in r.barlines if x > staff.x0 + 1.5 * d and x > r.header_end - 0.3 * d]
    start = max(r.header_end, staff.x0)
    if not syn:
        bars = _fix_barlines(bars, r, start, staff, r.time or st_state.get("time"), d)
    lead_repeat = False
    if bars and bars[0][1] in ("repeat-start", "heavy-light") and bars[0][0] - start < 6 * d \
            and not any(start - 0.5 * d <= x < bars[0][0] for x, _ in r.events) \
            and not any(start - 0.5 * d <= x < bars[0][0] for x, _ in
                        list(r.time_changes) + list(getattr(r, "key_changes", []))):
        # start repeat (or section barline) just after the clef and key of the system: it opens the first
        # measure, it does not close an empty one (before: empty measure reported as wrong at each start of a
        # repeated section)
        lead_repeat = bars[0][1] == "repeat-start"
        start = bars[0][0]
        bars = bars[1:]
    bounds = [start] + [x for x, _ in bars] + [staff.x1 + 1]
    types = [t for _, t in bars] + ["regular"]
    measures = []
    prev = st_state["clef"]
    shown_ = prev
    xm = (staff.x0 + staff.x1) / 2
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        evs = [(x, e) for x, e in r.events if a <= x < b]
        if i == len(bounds) - 2 and not evs and bars:
            break  # nothing after the last barline
        if i == len(bounds) - 2 and bars and not syn:
            # end of system: "courtesy" time or key signature after the last barline (double barline, then 9/8
            # announcing the next system) — not a measure
            cour = any(a - 0.5 * d <= tx < b for tx, _ in r.time_changes) or \
                any(a - 0.5 * d <= kx < b for kx, _ in getattr(r, "key_changes", []))
            if (b - a < 5.0 * d and cour) or (b - a < 3.5 * d and types[i - 1] in ("light-light", "light-heavy")
                                              and not any(not e.is_rest for _, e in evs)):
                break
            # courtesy key and time signatures together (change of key and of time on the next system): wider,
            # and the time signature is often not recognised (its digits read as a note). A sliver after the
            # last barline, much narrower than the other measures, with a key change, a double barline or at
            # most one "note": not a measure
            widths = [bounds[j + 1] - bounds[j] for j in range(len(bounds) - 2)]
            med = sorted(widths)[len(widths) // 2] if widths else 0.0
            kcs = any(a - 0.5 * d <= kx < b for kx, _ in getattr(r, "key_changes", []))
            if b - a < 8.0 * d and med and b - a < 0.4 * med \
                    and (cour or kcs or types[i - 1] in ("light-light", "light-heavy") or len(evs) <= 1):
                break
        m = Measure()
        top = float(staff.top(xm))
        m.bbox = BBox(pr.page.index, int(a), int(top - 2 * d), int(b - a), int(8 * d))
        m.staff_index = staff.index
        m._one_line = staff.n_lines == 1
        m._two_lines = staff.n_lines == 2
        t_right = types[i]
        m.barline_right = t_right if t_right in ("heavy", "light-heavy", "light-light", "heavy-light") \
            else "regular"
        if t_right in ("repeat-end", "repeat-both"):
            m.repeat_end = True
        if (i > 0 and types[i - 1] in ("repeat-start", "repeat-both")) or (i == 0 and lead_repeat):
            m.repeat_start = True
        first_x = evs[0][0] if evs else b
        start_clef = clef_at(first_x, prev)
        # (clef change after the last note of the previous measure, before the barline: "prev" already
        # includes it, it is the clef shown at the end of the previous measure that counts)
        ref_ = shown_
        if start_clef is not None and (ref_ is None or (start_clef.sign, start_clef.line, start_clef.octave_change)
                                       != (ref_.sign, ref_.line, ref_.octave_change)):
            m.clef = start_clef
        cur_ = m.clef or prev
        for x, e in evs:
            eff = clef_at(x, prev) or Clef()
            if m.events and eff is not None and cur_ is not None \
                    and (eff.sign, eff.line, eff.octave_change) != (cur_.sign, cur_.line, cur_.octave_change):
                # clef change in the middle of the measure: placed in front of this note
                e.clef = eff
            cur_ = eff
            for n in e.notes:
                pos = n.pitch.diatonic()
                n.pitch = Pitch.from_diatonic(eff.bottom_line_diatonic() + pos)
            m.events.append(e)
        tent = []
        for x, e in getattr(r, "tentative", []):
            if a <= x < b:
                eff = clef_at(x, prev) or Clef()
                for n in e.notes:
                    n.pitch = Pitch.from_diatonic(eff.bottom_line_diatonic() + n.pitch.diatonic())
                tent.append((x, e))
        m._tentative = tent
        # time signature written in this measure (before its first note) or just before the barline
        for tx, tsig in r.time_changes:
            if a - 0.5 * d <= tx < b and (not evs or tx < evs[0][0]):
                m.time = tsig
            elif measures and a - 2.5 * d <= tx < a:
                m.time = tsig
        for kx, kf in getattr(r, "key_changes", []):
            if a - 0.5 * d <= kx < b and (not evs or kx < evs[0][0]) and (i > 0 or kx > r.header_end + d):
                m.key = kf
        for vx0, vx1, vnum, vleft, vright in getattr(r, "voltas", []):
            if vleft and a <= vx0 + 0.5 * d < b:
                m.ending = vnum or "?"
            if a <= vx1 - 0.5 * d < b and (vleft or vx0 < a + 0.5 * d or i == 0):
                m.ending_end = "stop" if vright else "discontinue"
        for sx, sn in getattr(r, "simile_marks", []):
            if sn == 1 and a <= sx < b or sn == 2 and (abs(sx - a) < 1.5 * d and i > 0 or abs(sx - b) < 1.5 * d):
                if not any(not e.is_rest for e in m.events):
                    m.repeat_bars = sn
                    m.events = []
        _assign_voices(m, d)
        _place_directions(m, [(x, dr) for x, dr in r.directions if (a <= x < b) or (i == 0 and x < a)],
                          evs, d)
        measures.append(m)
        # measure without notes with a number above: N-measure rest, whatever the sign used ("H" bar, breve
        # rest, long rest, simple rest…)
        if allow_multirest and not m.repeat_bars and not any(not e.is_rest for e in m.events):
            nums = [(round(abs(p - 10) / 2), abs(x - (a + b) / 2), n) for x, n, p in r.numbers_above
                    if a <= x < b and abs(x - (a + b) / 2) < 0.3 * (b - a)]
            # an ordinary rest (whole, half…) topped by a number is not a multi-measure rest: an "H" bar or an
            # unrecognised sign (breve rest…) is required
            plain = [e for e in m.events if e.multi_rest <= 1]
            if nums and len(plain) <= 1:
                n = min(nums)[2]
                cur = max((e.multi_rest for e in m.events), default=0)
                if n > 1 and cur <= 1 and (not plain or n <= 4):
                    rest = Event(kind="rest", duration_type="whole", measure_rest=True)
                    rest.multi_rest = n
                    rest.bbox = m.events[0].bbox if m.events else m.bbox
                    m.events = [rest]
                elif n == 1 and not m.events:
                    m.events = [Event(kind="rest", duration_type="whole", measure_rest=True)]
        # breve / long rests (old engraving): 8 measures = two longs, 3 = a breve and a rest, etc. The number
        # written above wins if it is consistent with the blocks.
        blocks = [e for e in m.events if getattr(e, "_block", 0)]
        if blocks and all(e.is_rest for e in m.events):
            tot = sum(e._block for e in blocks) + sum(1 for e in m.events if not getattr(e, "_block", 0)
                                                     and e.duration_type == "whole")
            num = max((getattr(e, "_number", 0) for e in blocks), default=0)
            if num and tot <= num <= tot + 1:
                tot = num
            rest = blocks[0]
            rest.multi_rest = tot
            rest.duration_type, rest.measure_rest = "whole", True
            m.events = [rest]
        # multi-measure rest: expanded into N rest measures
        multi = max((e.multi_rest for e in m.events if e.is_rest), default=0)
        if multi > 1:
            rest = next(e for e in m.events if e.multi_rest == multi)
            m.events = [rest]
            m.multi_rest = multi
            for _ in range(multi - 1):
                extra = Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
                extra.bbox = m.bbox
                extra.staff_index = m.staff_index
                measures.append(extra)
            # the end barline belongs to the last measure of the rest
            measures[-1].barline_right, m.barline_right = m.barline_right, "regular"
        shown_ = cur_ if evs else (m.clef or shown_)
        prev = clef_at(b, prev)
    st_state["clef"] = prev
    if not measures:
        return measures
    if bars:
        # no barline at the end of the staff: the measure continues on the next system
        last = measures[-1]
        if last.bbox is not None and last.bbox.x + last.bbox.w >= staff.x1 - 0.5 * d and \
                staff.x1 - bars[-1][0] > 2.5 * d and any(not e.is_rest for e in last.events):
            last._open_end = True
    measures[0]._read_key = r.key  # key signature read on this system (stabilised later)
    measures[0].read_key = r.key
    if r.time is not None and r.time != st_state["time"]:
        measures[0].time = r.time
    for m in measures:
        if m.time is not None:
            if m.time == st_state["time"]:
                m.time = None
            else:
                st_state["time"] = m.time
    for m in measures:
        whole_rests = [e for e in m.events if e.is_rest and e.duration_type == "whole"]
        if len(m.events) == 1 and whole_rests:
            whole_rests[0].measure_rest = True
    return measures
