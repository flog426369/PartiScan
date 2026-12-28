"""Full score before reading: quick analysis of each page (staves, names read in front of
the staves, clefs) and suggested assignment of the staves of each system to the
instruments of the full score — the same ordered assignment as the reading (dynamic
programming), on names, clefs and line counts only. Used by the overview and the page
preview in the instruments window, to check the structure before starting the reading.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

from ..page_state import image_size


def _info_key(page):
    return (page.index, page.image_file, image_size(page), tuple(page.crop or ()), str(page.adjust or {}),
            repr(getattr(page, "prep", None) or {}),
            tuple(map(tuple, getattr(page, "manual_staves", None) or [])),
            tuple(map(tuple, getattr(page, "removed_staves", None) or [])),
            tuple(map(tuple, getattr(page, "manual_systems", None) or [])))


def _staff_key(page):
    # (cache key of the staves of modes.staff_marks; the preparation of Source mode — automatic cropping
    # included — changes the image without changing its file name: markers of the former image refused)
    return (page.index, page.image_file, image_size(page), tuple(page.crop or ()), str(page.adjust or {}),
            repr(getattr(page, "prep", None) or {}))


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
    names, clefs, raw = {}, {}, {}
    text = False   # names from the text of a digital PDF (sure), not from an OCR
    if ps.staves:
        try:
            layer = text = bool(spans) and abs(angle) < 0.05
            if not spans or abs(angle) >= 0.05:
                # margin only, without an enlarged re-read: 2 to 3 times faster, same names
                spans, angle = ocr_spans(g, ps.staves, top=False, small=False), 0.0
            names = instrument_names(spans, ps.staves) if spans and abs(angle) < 0.05 else {}
            if layer:
                # doubtful PDF text layer (OCR layer from a sharing site): our own OCR
                from ..omr.text import check_layer_names
                names, _o = check_layer_names(names, ps.staves, g)
            if not layer:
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
            raw = dict(names)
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
            "lines": [int(getattr(st, "n_lines", 5) or 5) for st in ps.staves], "boxes": boxes, "layer": text,
            "raw": raw, "groups": {j: [tuple(g) for g in (getattr(ps, "groups", None) or {}).get(k) or []]
                                   for j, k in enumerate(k for k, x in enumerate(ps.systems) if x)}}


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


_REMOVED = 6   # rank of the ignored staves in _info_key
_SYSTEMS = 7   # rank of the systems set by hand


def _in_rects(box, rects) -> bool:
    x, y, w, h = (float(v) for v in box[:4])
    cx, cy = x + w / 2, y + h / 2
    return any(float(r[0]) <= cx <= float(r[2]) and float(r[1]) <= cy <= float(r[3]) for r in rects)


def derived_info(cache: dict, key) -> dict | None:
    """Analysis of a page whose staves were only ignored (or read again) since an analysis already done:
    the same, without the staves now ignored (staves whose middle falls in an ignored rectangle, as for the
    detection). The analysis used holds every staff to keep (its own ignored staves are all still
    ignored). None if there is none (complete analysis needed)."""
    want = [list(r) for r in key[_REMOVED]]
    found = []
    for k, v in cache.items():
        if hasattr(v, "done") or not isinstance(v, dict) or len(k) != len(key) or not v.get("boxes"):
            continue
        if any(a != b for j, (a, b) in enumerate(zip(k, key)) if j not in (_REMOVED, _SYSTEMS)):
            continue
        have = [list(r) for r in k[_REMOVED]]
        if any(r not in want for r in have):
            continue   # a staff read again that this analysis does not hold
        found.append((k[_SYSTEMS] == key[_SYSTEMS], len(have), have, v))
    # (the same systems first; the most ignored staves already taken out first)
    for same, _n, have, info in sorted(found, key=lambda e: (not e[0], -e[1])):
        der = _without(info, [r for r in want if r not in have])
        if same or _same_systems(der, key[_SYSTEMS]):
            return der
    return None


def _same_systems(info: dict, bands) -> bool:
    """The systems set by hand (bands [y0, y1], as stored after a first staff ignored: the systems of the
    detection written down) group the staves of the analysis as it does."""
    bands = [tuple(b) for b in bands or []]
    if not bands:
        return False
    boxes = info["boxes"]
    seen = {}
    for s_, sy in enumerate(info["systems"]):
        ids = set()
        for i in sy:
            x, y, w, h = (float(v) for v in boxes[i][:4])
            cy = y + h / 2
            ids.add(next((j for j, (a, b) in enumerate(bands) if a <= cy <= b), -1))
        if len(ids) != 1 or -1 in ids:
            return False
        j = ids.pop()
        if j in seen:
            return False
        seen[j] = s_
    return True


def _without(info: dict, extra) -> dict:
    """Analysis without the staves whose middle falls in one of the rectangles extra."""
    boxes = info["boxes"]
    keep = [i for i, b in enumerate(boxes) if not _in_rects(b, extra)]
    new_of = {i: n for n, i in enumerate(keep)}
    lines = info.get("lines") or []
    groups, n = {}, 0
    for j, sy in enumerate(info["systems"]):
        left = [i for i in sy if i in new_of]
        if left:
            # (braces between the staves kept)
            groups[n] = [(left.index(sy[g[0]]), left.index(sy[g[1]]), *g[2:])
                         for g in (info.get("groups") or {}).get(j) or [] if sy[g[0]] in new_of and sy[g[1]] in new_of]
            n += 1
    return {"systems": [[new_of[i] for i in sy if i in new_of] for sy in info["systems"]
                        if any(i in new_of for i in sy)],
            "labels": {new_of[i]: v for i, v in (info.get("labels") or {}).items() if i in new_of},
            "raw": {new_of[i]: v for i, v in (info.get("raw") or {}).items() if i in new_of},
            "read": {new_of[i]: v for i, v in (info.get("read") or info.get("raw") or {}).items() if i in new_of},
            "singers": {new_of[i] for i in info.get("singers") or () if i in new_of}, "groups": groups,
            "clefs": {new_of[i]: v for i, v in (info.get("clefs") or {}).items() if i in new_of},
            "lines": [lines[i] for i in keep if i < len(lines)], "layer": info.get("layer", False),
            "boxes": [boxes[i] for i in keep]}


def page_info(win, page, wait: bool = False, on_ready=None):
    """Analysis of the page: dict, or None if not done yet (started in the background if
    on_ready is given; wait=True: waited for, with an overlay)."""
    cache = win.__dict__.setdefault("_pre_info", {})
    key = _info_key(page)
    got = cache.get(key)
    if got is not None and not hasattr(got, "done"):
        return got
    if got is None:
        # staves only ignored or read again since an analysis of the page: derived from it at once (no new
        # detection nor OCR)
        der = derived_info(cache, key)
        if der is not None:
            _store(win, page, key, der)
            if on_ready is not None:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0, on_ready)
            return der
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
    from ..score_names import apply_info
    apply_info(res, win.project.names_known())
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


def names_of(info, s: int) -> tuple:
    """Names of the staves of system s completed as the reading does (engine.system_labels)."""
    from ..omr.engine import system_labels
    return system_labels(info.get("raw") or info.get("labels"), info["systems"][s], (info.get("groups") or {}).get(s))


def new_staves(info, sys_, specs, labels=None) -> set:
    """Staves of the system whose name designates nothing of the full score (as the reading does: they will be a
    new part): a chorus or a character that appears later ("Dragons T." / "Dragons B."), an instrument absent from
    the list, a wind section of its own ("Fl. 3."). They take no instrument of the list (a "T." of the Dragons is not
    the timpani). Scan: only the names of known instruments, read for sure."""
    from ..layout import is_extra_staff, staff_targets
    from ..omr.engine import _own_section
    from .. import dictionaries as dic
    labels = labels or info.get("labels") or {}
    raw = info.get("raw") or labels
    scan = not info.get("layer", True)
    have = {sp.instrument or dic.name_id(sp.name) for sp in specs}
    out, own, singers = set(), [], info.get("singers") or ()   # (singers: told by the user)
    for i in sys_:
        lb = labels.get(i)
        if not lb:
            continue
        tg = staff_targets(lb, specs)
        if not tg or all(is_extra_staff(specs[t[0]].name) for t in tg):
            sp = _own_section(lb, raw.get(i) or "", list(specs) + own)
            if sp is not None:
                own.append(sp)
                out.add(i)
                continue
        if tg:
            continue
        if i in singers:
            out.add(i)
            continue
        ins = dic.match_instrument(lb)[0]
        if scan and (ins is None or not dic.sure_name(lb, ins) or len(sys_) <= len(specs) <= 6):
            continue
        longest = max((sum(ch.isalpha() for ch in w) for w in lb.split()), default=0)
        if (ins is not None and ins["name"] not in have) or (ins is None and longest >= 4):
            out.add(i)
    doubtful = [i for i in out - set(singers)
                if not ((ins := dic.match_instrument(labels[i])[0]) and dic.exact_name(labels[i], ins))]
    if not scan and len(doubtful) >= max(2, 0.5 * len(sys_)):
        return set()   # most of the system unknown: misread names, not new parts
    return out


def assign_system(info, s: int, specs, prev_vis=None):
    """Suggested assignment of system s of the page: ({spec rank: staves}, [uncertain spec
    ranks], [visible specs in order], [spec of each staff or None], [(spec that has the staff, [specs that share it],
    one voice each)]). "Fl. I. II." in front of one staff, Flute 1 and Flute 2 in the list: one staff, for the first."""
    from ..layout import _role_targets
    from ..omr.engine import _plan_by_alignment
    from .. import dictionaries as dic
    sys_ = info["systems"][s]
    lines = info.get("lines") or []
    labels, lost = names_of(info, s)
    if not info.get("layer", True):
        # scan: mangled names ignored, as at the reading
        labels = {i: lb for i, lb in labels.items() if lb and (i in (info.get("singers") or ())
                                                               or dic.match_instrument(lb)[0] is not None
                                                               or _role_targets(lb, specs))}
    res = {}
    for i in sys_:
        nl = lines[i] if i < len(lines) else 5
        st = SimpleNamespace(n_lines=nl)
        c = (info["clefs"].get(i) or "")[:1]
        sign = "percussion" if nl == 1 else (c or None)
        res[i] = SimpleNamespace(clef=SimpleNamespace(sign=sign) if sign else None, key=None, staff=st)
    parts = [SimpleNamespace(measures=[]) for _ in specs]
    new = new_staves(info, sys_, specs, labels)
    try:
        plan, unsure = _plan_by_alignment(sys_, labels, specs, res, len(specs), parts, prev_vis, skip=new,
                                          groups=(info.get("groups") or {}).get(s),
                                          raw=info.get("raw") or info.get("labels"), lost=lost)
    except Exception:  # noqa: BLE001
        plan, unsure = None, []
    counts, per_staff = {}, []
    if not plan:
        return counts, [], [], [None] * len(sys_), []
    uns, there, shared = set(), set(), []
    for i in sys_:
        tg, anch = plan.get(i, ([], None))
        if isinstance(anch, tuple) and anch and anch[0] == "div":
            js = [anch[1]]
        else:
            js = [t[0] for t in tg]
        js = [j for j in js if 0 <= j < len(specs)]
        there.update(js)
        if js:
            counts[js[0]] = counts.get(js[0], 0) + 1
        if len(js) > 1:
            shared.append((js[0], js[1:], any(t[1] == "select" for t in tg)))
        per_staff.append(js[0] if js else None)
        if i in unsure:
            uns.update(js)
    return counts, sorted(uns), sorted(there), per_staff, shared
