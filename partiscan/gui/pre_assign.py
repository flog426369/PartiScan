"""Full score before reading: quick analysis of each page (staves, names read in front of
the staves, clefs) and suggested assignment of the staves of each system to the
instruments of the full score — the same ordered assignment as the reading (dynamic
programming), on names, clefs and line counts only. Used by the overview and the page
preview in the instruments window, to check the structure before starting the reading.
"""
from __future__ import annotations

import os
from types import SimpleNamespace


def _info_key(page):
    return (page.index, page.image_file, tuple(page.crop or ()), str(page.adjust or {}),
            repr(getattr(page, "prep", None) or {}),
            tuple(map(tuple, getattr(page, "manual_staves", None) or [])),
            tuple(map(tuple, getattr(page, "removed_staves", None) or [])),
            tuple(map(tuple, getattr(page, "manual_systems", None) or [])))


def _staff_key(page):
    # (cache key of the staves of modes.staff_marks)
    return (page.index, page.image_file, tuple(page.crop or ()), str(page.adjust or {}))


def analyze_job(gray, manual, removed, spans, systems=None) -> dict:
    """Staves, names (margin, quick OCR) and clefs of a page image — in an analysis process (or
    a thread, failing that). spans: text of the digital PDF, otherwise None (OCR)."""
    from ..omr import staves as _ST
    from ..omr.image import prepare_with_staves
    from ..omr.text import instrument_names, ocr_spans
    from .. import dictionaries as dic
    _ST.FORCED[0] = list(manual or [])
    _ST.REMOVED[0] = list(removed or [])
    _ST.MANUAL_SYSTEMS[0] = list(systems or [])
    try:
        g, binary, angle, ps = prepare_with_staves(gray, True)
    finally:
        _ST.FORCED[0] = []
        _ST.REMOVED[0] = []
        _ST.MANUAL_SYSTEMS[0] = []
    boxes = []
    for st in ps.staves:
        xm = (st.x0 + st.x1) / 2
        top, bot = float(st.top(xm)), float(st.bottom(xm))
        sp = (bot - top) / 4.0
        boxes.append((float(st.x0), top - sp, float(st.x1 - st.x0), bot - top + 2 * sp, int(st.system)))
    names, clefs = {}, {}
    if ps.staves:
        try:
            layer = bool(spans) and abs(angle) < 0.05
            if not spans or abs(angle) >= 0.05:
                # margin only, without an enlarged re-read: 2 to 3 times faster, same names
                spans, angle = ocr_spans(g, ps.staves, top=False, small=False), 0.0
            names = instrument_names(spans, ps.staves) if spans and abs(angle) < 0.05 else {}
            if layer:
                # doubtful PDF text layer (OCR layer from a sharing site): our own OCR
                from ..omr.text import check_layer_names
                names, _o = check_layer_names(names, ps.staves, g)
            if not layer and not os.environ.get("PS_NOABOVENAMES"):
                # names written above the staves (19th-century French editions)
                bare = [sy for sy in ps.systems if not any(names.get(i) for i in sy)]
                if bare:
                    from ..omr.text import ocr_above_names
                    above = ocr_above_names(g, [ps.staves[i] for sy in bare for i in sy])
                    names.update({i: v for i, v in above.items() if v})
                    from ..project import Project as _P
                    for sy in bare:
                        labs = [names.get(i, "") for i in sy]
                        if len(sy) >= 5 and any(labs):
                            for i, lb in zip(sy, _P._strings_without_names(binary, ps, list(sy), labs)):
                                if lb and not names.get(i):
                                    names[i] = lb
            for sys_ in ps.systems:
                for i, lb in zip(sys_, dic.complete_bare_numbers([names.get(i, "") for i in sys_])):
                    if lb:
                        names[i] = lb
        except Exception:  # noqa: BLE001 — without names: assignment from the clefs only
            names = {}
        try:
            from ..omr.clef_guess import guess_clefs
            clefs = guess_clefs(binary, ps, list(range(len(ps.staves))))
        except Exception:  # noqa: BLE001
            clefs = {}
    return {"systems": [list(x) for x in ps.systems if x], "labels": names, "clefs": clefs,
            "lines": [int(getattr(st, "n_lines", 5) or 5) for st in ps.staves], "boxes": boxes}


def page_info_job(win, page) -> dict:
    """Analysis of a page (thread): image loaded here, computation in an analysis process."""
    from ..project import _geom
    from ..omr.text import page_text_spans
    pr = win.project
    gray = pr.load_page_gray(page)
    spans = None
    try:
        if page.source.lower().endswith(".pdf") and os.path.exists(page.source) and not _geom(page):
            spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None) or None
    except Exception:  # noqa: BLE001
        spans = None
    args = (gray, list(getattr(page, "manual_staves", None) or []),
            list(getattr(page, "removed_staves", None) or []), spans,
            list(getattr(page, "manual_systems", None) or []))
    ex = None
    try:
        ex = win.analysis_procs()
    except Exception:  # noqa: BLE001
        ex = None
    if ex is not None:
        try:
            return ex.submit(analyze_job, *args).result()
        except BaseException:  # noqa: BLE001 — processes refused, stopped or cancelled: in this thread
            pass
    return analyze_job(*args)


def _threads(win):
    from concurrent.futures import ThreadPoolExecutor
    ex = win.__dict__.get("_analysis_threads")
    if ex is None:
        n = 2
        try:
            pe = win.analysis_procs()
            n = getattr(pe, "_ps_n", 2) if pe is not None else 2
        except Exception:  # noqa: BLE001
            pass
        ex = win._analysis_threads = ThreadPoolExecutor(max_workers=n, thread_name_prefix="analyse")
    return ex


EMPTY = {"systems": [], "labels": {}, "clefs": {}, "lines": [], "boxes": []}


def page_info(win, page, wait: bool = False, on_ready=None):
    """Analysis of the page: dict, or None if not done yet (started in the background if
    on_ready is given; wait=True: waited for, with an overlay)."""
    cache = win.__dict__.setdefault("_pre_info", {})
    key = _info_key(page)
    got = cache.get(key)
    if got is not None and not hasattr(got, "done"):
        return got
    if got is None and (wait or on_ready is not None):
        got = cache[key] = _threads(win).submit(page_info_job, win, page)
        _poll(win, page, key, got, on_ready)
    if wait and got is not None:
        txt = f"Analyse de la page {page.index + 1} (portées, noms des instruments)…"
        try:
            res = win.run_waiting(got.result, txt)
        except BaseException:  # noqa: BLE001
            res = dict(EMPTY)
        _store(win, page, key, res)
        return res
    return None


def _poll(win, page, key, fut, on_ready):
    from PySide6.QtCore import QTimer
    cache = win.__dict__.setdefault("_pre_info", {})
    skey = _staff_key(page)   # (page image when the analysis was started)

    def poll():
        if not fut.done():
            QTimer.singleShot(200, poll)
            return
        if cache.get(key) is fut:
            try:
                _store(win, page, key, fut.result(), skey)
            except BaseException:  # noqa: BLE001 — (cancelled: CancelledError is not an Exception)
                _store(win, page, key, dict(EMPTY), skey)
        if pending(win) == 0:
            QTimer.singleShot(20000, lambda: pending(win) == 0 and _stop(win))
        if on_ready is not None:
            try:
                on_ready()
            except RuntimeError:   # window destroyed in the meantime
                pass
    QTimer.singleShot(200, poll)


def _stop(win):
    """Analysis finished a while ago: processes released (memory)."""
    try:
        win.analysis_procs_stop()
    except Exception:  # noqa: BLE001
        pass


def _store(win, page, key, res, skey=None):
    win.__dict__.setdefault("_pre_info", {})[key] = res
    # staves located: also for the page display (modes.staff_marks)
    if skey is None or skey == _staff_key(page):   # (page prepared in the meantime: markers out of date)
        win.__dict__.setdefault("_staff_boxes", {})[skey or _staff_key(page)] = list(res.get("boxes") or [])


def pending(win) -> int:
    return sum(1 for v in win.__dict__.get("_pre_info", {}).values() if hasattr(v, "done"))


def specs_of(dlg):
    """Parts of the full score according to the instruments panel: (specs, instrument of each
    spec — card rank)."""
    saved = getattr(dlg, "_model_saved", None)
    if saved is not None:
        # preview of another page: parts of the full score = settings of the template page
        cur = [c.count() for _o, c in dlg.rows]
        try:
            for (_o, c), n in zip(dlg.rows, [saved[0].get(id(c), 0) for _o, c in dlg.rows]):
                c.blockSignals(True)
                try:
                    c.set_count(n)
                finally:
                    c.blockSignals(False)
            return _specs_of(dlg)
        finally:
            for (_o, c), n in zip(dlg.rows, cur):
                c.blockSignals(True)
                try:
                    c.set_count(n)
                finally:
                    c.blockSignals(False)
    return _specs_of(dlg)


def _specs_of(dlg):
    specs, card_of = [], []
    for r, (_o, c) in enumerate(dlg.rows):
        try:
            sps = c.specs()
        except Exception:  # noqa: BLE001
            sps = []
        if not sps and hasattr(c, "spec"):
            sps = [c.spec]
        for sp in sps:
            specs.append(sp)
            card_of.append(r)
    return specs, card_of


def assign_system(info, s: int, specs, prev_vis=None):
    """Suggested assignment of system s of the page: ({spec rank: staves}, [uncertain spec
    ranks], [visible specs in order], [spec of each staff or None])."""
    from ..omr.engine import _plan_by_alignment
    sys_ = info["systems"][s]
    lines = info.get("lines") or []
    res = {}
    for i in sys_:
        nl = lines[i] if i < len(lines) else 5
        st = SimpleNamespace(n_lines=nl)
        c = (info["clefs"].get(i) or "")[:1]
        sign = "percussion" if nl == 1 else (c or None)
        res[i] = SimpleNamespace(clef=SimpleNamespace(sign=sign) if sign else None, key=None, staff=st)
    parts = [SimpleNamespace(measures=[]) for _ in specs]
    try:
        plan, unsure = _plan_by_alignment(sys_, dict(info["labels"]), specs, res, len(specs), parts,
                                          prev_vis)
    except Exception:  # noqa: BLE001
        plan, unsure = None, []
    counts, per_staff = {}, []
    if not plan:
        return counts, [], [], [None] * len(sys_)
    uns = set()
    for i in sys_:
        tg, anch = plan.get(i, ([], None))
        if isinstance(anch, tuple) and anch and anch[0] == "div":
            js = [anch[1]]
        else:
            js = [t[0] for t in tg]
        for j in js:
            if 0 <= j < len(specs):
                counts[j] = counts.get(j, 0) + 1
        per_staff.append(js[0] if js else None)
        if i in unsure:
            uns.update(js)
    return counts, sorted(uns), sorted(counts), per_staff
