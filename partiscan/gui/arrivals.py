"""Instruments that arrive along the pages (full score, before its first reading).

The names of all pages are analysed in the background, as many pages at a time as there are analysis processes (a page
asked for by the user never waits behind the whole score). The instruments absent from the list are added to it, once,
and a banner of Recognition mode names them, with a button to take them out. A reading launched before the end of this
analysis starts at once: the notes are read meanwhile, and the staves given to the instruments once the names are
known (settle, NamesGate)."""
from __future__ import annotations

import threading
import time

AHEAD = 6   # pages analysed at the same time, at most (one per analysis process)
AHEAD_READING = 2   # the same while pages are read
PATIENCE = 90   # seconds a reading waits for the names of the other pages


class NamesGate:
    """Reading launched before the names of all pages are known: its first pages read wait here before their staves
    are given to the instruments (thread of the reading), PATIENCE seconds at most after the launch."""

    def __init__(self, done=None):
        self.done = done          # interface thread, names known: completes the list
        self.late = False         # the reading went on without the missing names
        self._open = threading.Event()
        self._lock = threading.Lock()
        self._end = time.monotonic() + PATIENCE

    def wait(self) -> None:
        if self._open.wait(max(0.0, self._end - time.monotonic())):
            return
        with self._lock:
            self.late = not self._open.is_set()

    def ready(self) -> None:
        """Names known (interface thread)."""
        with self._lock:
            if not self.late and not self._open.is_set() and self.done is not None:
                self.done()
            self._open.set()

    def open(self) -> None:
        self._open.set()


def find(infos, specs, owners) -> list:
    """Instruments of the pages absent from the list. infos: [(page rank, analysis)] in order; specs: parts
    of the list; owners: rank of the card of each spec. Returns [{"spec", "page", "after"}] in the order of the
    list; after: rank of the card they come under (-1: first); "system": system where they are found."""
    specs, owners, found = _follow(infos, specs, owners)
    return [{"spec": sp, "page": found[id(sp)][0], "system": found[id(sp)][1], "after": ow}
            for sp, ow in zip(specs, owners) if id(sp) in found]


def completed(infos, specs) -> list:
    """The list of parts with the instruments of the pages that it lacks, at their place."""
    from ..layout import is_extra_staff
    owners = []
    for k, sp in enumerate(specs):
        owners.append(owners[-1] if k and is_extra_staff(sp.name) else k)
    return _follow(infos, specs, owners)[0]


def _follow(infos, specs, owners) -> tuple:
    """(parts of the list and those found, rank of the card of each, {id of a part found: (page, system)})."""
    from .. import dictionaries as dic
    from ..layout import role_spec, spec_from_label
    from ..omr.engine import _neighbours, _own_section
    from .pre_assign import assign_system, names_of, new_staves
    specs, owners = list(specs), list(owners)
    n0 = len(specs)
    found = {}   # id(spec) → (page rank, system)
    often = short_names(infos)
    for rk, info in infos:
        for j, sy in enumerate(info.get("systems") or []):
            labels = names_of(info, j)[0]
            new = new_staves(info, sy, specs, labels)
            if not new:
                continue
            per = None
            for i in [i for i in sy if i in new]:
                lb = labels[i]
                singer = i in (info.get("singers") or ())
                ins = dic.match_instrument(lb)[0]
                short = sum(ch.isalpha() for ch in dic._ocr_fix(lb)) < 3 and not dic.short_name_in_place(
                    lb, *_neighbours(sy, sy.index(i), labels)) and dic.short_name_of(lb) not in often
                if not singer and not info.get("layer") and (ins is None or short or not dic.sure_name(lb, ins) or len(sy) <= n0 <= 6):
                    continue   # scan: the same names as those the reading refuses for a new instrument
                sp = role_spec(lb) if singer else _own_section(lb, (info.get("raw") or labels).get(i) or "", specs) or spec_from_label(lb, lb)
                if any(s.full_name() == sp.full_name() and s.display_label == sp.display_label for s in specs):
                    continue
                if per is None:
                    who = assign_system(info, j, specs)[3]
                    per = {i_: specs[k] for i_, k in zip(sy, who) if k is not None}
                # under the instrument of the staff above
                above = next((per[i_] for i_ in reversed(sy[:sy.index(i)]) if i_ in per), None)
                at = next((k for k, s in enumerate(specs) if s is above), -1) + 1
                # next instrument of the list shown lower in this system: the new one stays above it
                low = next((k for i_ in sy[sy.index(i) + 1:] if i_ in per
                            for k, s in enumerate(specs) if s is per[i_] and k >= at), None)
                while at < len(specs) and at != low and at and owners[at] == owners[at - 1] and id(specs[at]) not in found:
                    at += 1   # (extra staves of the instrument above)
                while at < len(specs) and at != low and id(specs[at]) in found and specs[at].instrument and sp.instrument \
                        and dic.score_rank(specs[at].instrument) <= dic.score_rank(sp.instrument):
                    at += 1   # (instruments found before at the same place: usual order of a full score)
                # instruments hidden in this system, down to the next one it shows: usual order too
                if sp.instrument and low is not None:
                    r_ = dic.score_rank(sp.instrument)
                    at = max([k + 1 for k in range(at, low) if specs[k].instrument
                              and dic.score_rank(specs[k].instrument) <= r_], default=at)
                at = _among_sections(specs, sp, at)
                specs.insert(at, sp)
                owners.insert(at, owners[at - 1] if at else -1)
                per[i] = sp
                found[id(sp)] = (rk, j)
    _keys([sp for sp in specs if id(sp) in found], infos)
    _singers_together(infos, specs, owners, found)
    return specs, owners, found


def _among_sections(specs, sp, at: int) -> int:
    """Rank of a wind section among the others of its instrument: "Cors 1 2" found after "Cors 3 4" goes above them."""
    from .. import dictionaries as dic
    from ..layout import is_extra_staff
    if not sp.players or dic.family_of(sp.instrument) not in ("woodwinds", "brass"):
        return at
    same = [k for k, x in enumerate(specs) if x.instrument == sp.instrument and x.players and not is_extra_staff(x.name)]
    above = [k for k in same if max(specs[k].players) < min(sp.players)]
    below = [k for k in same if min(specs[k].players) > max(sp.players)]
    if below and at > min(below):
        return min(below)
    if above and at <= max(above):
        at = max(above) + 1
        while at < len(specs) and is_extra_staff(specs[at].name):
            at += 1
    return at


def _singers_together(infos, specs, owners, found) -> None:
    """Singers found along the pages: together just above the strings, in the order in which the systems print them (a
    page without the winds told nothing about their place)."""
    from collections import Counter
    from .. import dictionaries as dic
    from ..layout import is_extra_staff, staff_targets
    from .pre_assign import names_of
    voices = [k for k, sp in enumerate(specs) if dic.family_of(sp.instrument) == "voices"]
    strings = [k for k, sp in enumerate(specs) if dic.family_of(sp.instrument) == "strings" and not is_extra_staff(sp.name)
               and sp.instrument in ("Violin", "Viola", "Cello", "Double Bass")]
    base = [k for k in voices if id(specs[k]) not in found]
    if not strings or len(base) == len(voices) or base and base != list(range(base[0], base[-1] + 1)):
        return
    over = Counter()   # (a, b): systems with a above b
    for _rk, info in infos:
        for j, sy in enumerate(info.get("systems") or []):
            labels = names_of(info, j)[0]
            row = []
            for i in sy:
                tg = staff_targets(labels[i], specs) if labels.get(i) else []
                if len(tg) == 1 and tg[0][0] in voices and tg[0][0] not in row:
                    row.append(tg[0][0])
            over.update((a, b) for x, a in enumerate(row) for b in row[x + 1:])
    block = list(base)
    for k in voices:
        if k in base:
            continue
        # (as many pairs in the right order as possible; otherwise a character above the choir, or the lowest place)
        gain = [sum(over[o, k] - over[k, o] for o in block[:p]) + sum(over[k, o] - over[o, k] for o in block[p:])
                for p in range(len(block) + 1)]
        solo = specs[k].instrument == "Voice"
        block.insert(max(range(len(gain)), key=lambda p: (
            gain[p], -sum(solo and specs[o].instrument != "Voice" for o in block[:p]), p)), k)
    first = base[0] if base else None
    kept = [k for k in range(len(specs)) if k not in voices]
    at = next(p for p, k in enumerate(kept) if k == strings[0])
    if first is not None:
        at = sum(1 for k in kept if k < first)
    order = kept[:at] + block + kept[at:]
    new = [specs[k] for k in order]
    own = []
    for k in order:
        own.append(owners[k] if id(specs[k]) not in found else own[-1] if own else -1)
    specs[:], owners[:] = new, own


def singers_of_list(infos, page: int, specs) -> dict:
    """Singers of the system that the list was made from, shown there without a name ("Portée 6") or as an unknown
    instrument, because only the names of the other pages tell who they are: {rank in the list: name}."""
    info = next((info for rk, info in infos if rk == page), None)
    systems = (info or {}).get("systems") or []
    sy = max(systems, key=len) if systems else []
    if len(sy) != len(specs):
        return {}
    names = info.get("raw") or info.get("labels") or {}
    return {k: names[i] for k, i in enumerate(sy) if i in (info.get("singers") or ()) and names.get(i)
            and not specs[k].instrument}


def _name_singers(win, dlg, infos):
    from .names import rename_card
    from .pre_assign import specs_of
    from ..score_names import SINGER, Choice
    specs, owners = specs_of(dlg)
    cards = [(dlg.rows[owners[k]][1], name) for k, name in singers_of_list(infos, dlg._page, specs).items()]
    if [rename_card(dlg, card, name, Choice(SINGER)) for card, name in cards]:
        dlg._changed()
        dlg.flush()


def pending(pr) -> bool:
    """List not completed yet. The list set before the reading is not kept in the project file: it is completed again
    when the project is opened again, unless the instruments added were taken out."""
    return pr.score.ui_state.get("arrivals_asked") != "no" and not getattr(pr, "_arrivals_done", False)


def _keys(specs, infos):
    """Key of the instruments found under a name printed or read without it ("Trp. 1.2." then "Trp. in F 1.2."): the
    one most often read on the other systems."""
    from collections import Counter
    from .. import dictionaries as dic
    from ..layout import spec_from_label, staff_targets
    from .pre_assign import names_of
    todo = {k: Counter() for k, sp in enumerate(specs) if not dic.match_instrument(sp.labels[0] if sp.labels else "")[1]}
    if not todo:
        return
    like = {}
    for _rk, info in infos:
        for j in range(len(info.get("systems") or [])):
            for lb in names_of(info, j)[0].values():
                ins, key, _n = dic.match_instrument(lb) if lb else (None, "", [])
                tg = staff_targets(lb, specs) if ins is not None and key else []
                if len(tg) == 1 and tg[0][0] in todo:
                    todo[tg[0][0]][key] += 1
                    like[tg[0][0], key] = lb
    for k, keys in todo.items():
        if keys:
            sp = spec_from_label(like[k, keys.most_common(1)[0][0]])
            specs[k].instrument_key, specs[k].octave = sp.instrument_key, sp.octave


def short_names(infos) -> set:
    """Instruments whose two-letter abbreviation comes back in the score ("Fl.", "Pk.")."""
    from .. import dictionaries as dic
    return dic.recurring_short_names([(info.get("labels") or {}).get(i, "") for i in sy]
                                     for _rk, info in infos for sy in info.get("systems") or [])


def settle(win) -> list:
    """Reading about to start: the names found several times are given to it, and the instruments of the banner left
    without an answer are added to the list. Names still missing: the reading starts without them (NamesGate).
    Returns the instruments added."""
    from . import names
    from .busy import wait_for
    from .pre_assign import _info_key, page_info
    pr = win.project
    dlg = win.structure_pane.dialog
    if dlg is None or not hasattr(dlg, "add_arrivals") or win.bg is not None or pr.score.parts:
        return []
    cache = win.__dict__.setdefault("_pre_info", {})
    pages = _pages(win, pr)
    todo = pending(pr)
    keys = [_info_key(p) for _k, p in pages]
    if todo:
        for _k, p in pages:
            page_info(win, p, on_ready=lambda: None)

    def left():
        return sum(1 for k in keys if hasattr(cache.get(k), "done"))
    gate = todo and left()
    if todo and left() and not gate:
        wait_for(win, lambda: not left(), "Noms des instruments de toutes les pages…",
                 lambda: (len(keys) - left(), len(keys)), timeout=PATIENCE)
        for k in keys:   # (too long: the reading does without them)
            if hasattr(cache.get(k), "done"):
                cache.pop(k).cancel()
    if win.project is not pr or win.structure_pane.dialog is not dlg:
        return []
    names.survey(win)
    infos = [(rk, cache[k]) for (rk, _p), k in zip(pages, keys) if isinstance(cache.get(k), dict)]
    pr.short_names = short_names(infos)
    if gate:
        pr._names_gate = NamesGate(lambda: _complete_reading(win, pr))
        win.__dict__["_arrivals_on"] = None
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: watch(win))
        return []
    if not todo:
        return []
    _name_singers(win, dlg, infos)
    new = _new(dlg, infos)
    pr._arrivals_done = True
    win.structure_pane.notice.hide()
    if new:
        _add(win, dlg, new)
    return new


def _complete_reading(win, pr):
    """Names of all pages known while the notes of the first ones are read: list of the reading completed."""
    from . import names
    names.survey(win)
    infos = names.infos(win)
    pr.short_names = short_names(infos)
    pr._arrivals_done = True
    if pr.specs and not pr.score.parts:
        from ..layout import role_spec
        first = int((pr.score.layout_choices or {}).get("page", -1))
        who = singers_of_list(infos, first, pr.specs)
        pr.specs = [role_spec(who[k]) if k in who else sp for k, sp in enumerate(pr.specs)]
        pr.specs = completed(infos, pr.specs)
    names.refresh(win)


def again(win):
    """A name has received an answer: the instruments added from the following pages are looked for again."""
    from . import names
    pr, dlg = win.project, win._pre_read_dialog()
    if dlg is None or not getattr(pr, "_arrivals_done", False) or pr.score.ui_state.get("arrivals_asked") == "no":
        return
    mine = [sp for sp in pr.__dict__.get("_arrivals_specs") or [] if any(getattr(r[1], "spec", None) is sp
                                                                        for r in dlg.rows)]
    new = _new(dlg, names.infos(win), without=mine)

    def sig(specs):
        return [(sp.full_name(), sp.instrument_key, sp.display_label) for sp in specs]
    if sig(a["spec"] for a in new) == sig(mine):
        return
    if mine:
        dlg.drop_arrivals(mine)
    new = _new(dlg, names.infos(win))
    pr._arrivals_specs = [a["spec"] for a in new]
    if new:
        dlg.add_arrivals(new)
    dlg.flush()


def _reading_waits(win, pr) -> bool:
    gate = getattr(pr, "_names_gate", None)
    return gate is not None and not gate.late and not gate._open.is_set()


def watch(win):
    """Analyses the pages not analysed yet, then completes the list."""
    from PySide6.QtCore import QTimer
    from .pre_assign import page_info
    pr = win.project
    dlg = win._pre_read_dialog()
    if not _reading_waits(win, pr) and (dlg is None or not hasattr(dlg, "add_arrivals") or win.bg is not None
                                        or pr.score.parts or getattr(pr, "_arrivals_done", False)):
        win.__dict__["_arrivals_on"] = None
        return
    if win.__dict__.get("_arrivals_on") is pr:
        return   # already at work
    win.__dict__["_arrivals_on"] = pr
    if win.__dict__.get("_prep_busy"):
        # images still being prepared: their staves would have to be located again
        win.__dict__["_arrivals_on"] = None
        QTimer.singleShot(1000, lambda: watch(win))
        return
    _next(win, pr, page_info)


def _pages(win, pr):
    from ..page_state import no_music
    return [(k, p) for k, p in enumerate(pr.pages) if not pr.is_part_page(p) and not no_music(p)]


def _next(win, pr, page_info):
    from . import names
    from .pre_assign import _info_key
    waits = _reading_waits(win, pr)
    if win.project is not pr or not waits and (win.bg is not None or pr.score.parts):
        win.__dict__["_arrivals_on"] = None
        return
    cache = win.__dict__.setdefault("_pre_info", {})
    busy, todo, infos = 0, [], []
    for k, p in _pages(win, pr):
        got = cache.get(_info_key(p))
        if got is None:
            todo.append(p)
        elif hasattr(got, "done"):
            busy += 1
        else:
            infos.append((k, got))
    ahead = _ahead(win, waits)
    names.refresh(win)   # (table of the names: it fills up with the pages)
    for p in todo[:max(0, ahead - busy)]:
        page_info(win, p, on_ready=lambda: _next(win, pr, page_info))
    if not todo and not busy:
        win.__dict__["_arrivals_on"] = None
        names.survey(win)
        if waits:
            pr._names_gate.ready()
        else:
            _complete(win, infos)
    elif not todo or busy >= ahead:
        # pages analysed for someone else (page displayed, overview): looked at again later
        from PySide6.QtCore import QTimer
        if not win.__dict__.get("_arrivals_wait"):
            win.__dict__["_arrivals_wait"] = True
            QTimer.singleShot(700, lambda: (win.__dict__.pop("_arrivals_wait", None), _next(win, pr, page_info)))


def _ahead(win, reading: bool) -> int:
    """Pages analysed at the same time: one per process, so that a page asked for does not wait for several others."""
    try:
        pool = win.analysis_procs()
    except Exception:  # noqa: BLE001
        pool = None
    n = getattr(pool, "_ps_n", 2) if pool is not None else 2
    return max(1, min(AHEAD_READING if reading else AHEAD, n))


def _shown(spec) -> str:
    """Name in the language of the instruments, as in the list."""
    from .. import dictionaries as dic
    from ..i18n import LANG, tr
    from ..i18n_instruments import translate
    nm = dic.display_name(spec.instrument) if spec.instrument else spec.name
    if LANG[0] != "fr":
        nm = translate(nm, LANG[0]) or tr(nm)   # (the instrument, not the shape: "Triangle")
    return f"{nm} {spec.number}".strip()


def _complete(win, infos):
    from ..i18n import tr
    dlg = win._pre_read_dialog()
    if dlg is None or not hasattr(dlg, "add_arrivals"):
        return   # (done when Recognition mode is shown again: the analyses are kept)
    pr = win.project
    from . import names
    ask = len(names.unanswered(win))
    if pending(pr):
        _name_singers(win, dlg, infos)
    new = _new(dlg, infos) if pending(pr) else []
    from .project_start import names_ready
    pr._arrivals_done = True
    names_ready(win, bool(new) or bool(ask))
    if win.bg is not None:
        return   # (nothing to check: the reading has started)
    see = [("Voir les noms", lambda: win.structure_pane.show_view("names"))] if ask else []
    asking = tr(f"{ask} nom(s) d'instrument à vérifier.") if ask else ""
    if not new:
        if ask:
            win.structure_pane.notice.show_notice(asking, see)
            win.structure_pane.notice.asks_names = True
        return
    # added at once, as the reading would do: without them the staves of the other pages have no instrument
    specs = [a["spec"] for a in new]
    pr._arrivals_specs = list(specs)
    _add(win, dlg, new)

    def undo():
        nonlocal specs
        specs = pr.__dict__.get("_arrivals_specs") or specs
        pr.score.ui_state["arrivals_asked"] = "no"
        d = win._pre_read_dialog()
        if d is not None and hasattr(d, "drop_arrivals"):
            d.flush()
            win._pre_group = None
            d.drop_arrivals(specs)
            d.flush()
            win._pre_group = None
    win.structure_pane.notice.show_notice(
        " ".join(x for x in (tr("Ajoutés à la liste des instruments :"), listing(new) + ".", asking) if x),
        see + [("Retirer", undo), ("OK", lambda: None)])


def listing(new) -> str:
    """"Harp, from page 7 ; Triangle, from page 9"."""
    from ..i18n import tr
    return " ; ".join(f"{_shown(a['spec'])}, " + tr(f"à partir de la page {a['page'] + 1}")
                      for a in sorted(new, key=lambda a: a["page"]))


def _new(dlg, infos, without=()) -> list:
    """Instruments to offer (the staves of the system the list comes from, the largest of the first page of music, are
    set in the list). without: parts of the list left out of it (added before)."""
    from .pre_assign import specs_of
    specs, owners = specs_of(dlg)
    gone = {r for r, ent in enumerate(dlg.rows if without else ()) if any(getattr(ent[1], "spec", None) is sp for sp in without)}
    if gone:
        kept = [(s, o) for s, o in zip(specs, owners) if o not in gone]
        specs, owners = [s for s, _o in kept], [o for _s, o in kept]
    first = next((info.get("systems") or [] for rk, info in infos if rk == dlg._page), [])
    own = max(range(len(first)), key=lambda j: len(first[j])) if first else None
    return [a for a in find(infos, specs, owners) if (a["page"], a["system"]) > (dlg._page, -1)
            and (a["page"], a["system"]) != (dlg._page, own)]


def _add(win, dlg, new):
    dlg.flush()
    win._pre_group = None   # (an undo step of its own)
    dlg.add_arrivals(new)
    dlg.flush()
    win._pre_group = None
