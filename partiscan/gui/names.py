"""Names of the instruments to check (score_names), between the analysis of the pages, the reading and the "Names" tab
of Recognition mode.

Before the reading, the names come from the analysis of the pages (arrivals); afterwards, from the staves read. An
answer is used at once: preview, list of the instruments, and staves already in the score."""
from __future__ import annotations

from .. import score_names as SN


def page_rows(page) -> dict:
    """Names of the staves of a read page, laid out as an analysis (pre_assign.analyze_job)."""
    by = {}
    for k, st in enumerate(getattr(page, "staves", None) or []):
        by.setdefault(int(st.system), []).append(k)
    sts = getattr(page, "staves", None) or []
    boxes = []
    for st in sts:
        a, b = (st.lines[0], st.lines[-1]) if st.lines else (0.0, 0.0)
        sp = (b - a) / 4.0
        boxes.append((float(st.x0), a - sp, float(st.x1 - st.x0), b - a + 2 * sp, int(st.system)))
    return {"systems": [by[s] for s in sorted(by)], "labels": {k: st.label for k, st in enumerate(sts) if st.label},
            "boxes": boxes, "layer": (getattr(page, "quality", "") or "digital") == "digital"}


def infos(win) -> list:
    """[(page rank, names of its staves)]: pages read, or analysed so far."""
    from .arrivals import _pages
    from .pre_assign import _info_key
    pr, cache = win.project, win.__dict__.get("_pre_info") or {}
    out = []
    for k, p in _pages(win, pr):
        if p.read and p.staves:
            out.append((k, page_rows(p)))
        else:
            got = cache.get(_info_key(p))
            if isinstance(got, dict):
                out.append((k, got))
    return out


def survey(win) -> SN.Survey:
    """Names known so far, sorted. What the reading uses follows, and so do the pages already analysed."""
    pr = win.project
    if pr.score.kind == "part" or pr.is_parts():
        return SN.Survey()
    found = infos(win)
    sig = (id(pr), tuple((k, id(i) if "read" in i else tuple(sorted(i["labels"].items()))) for k, i in found),
           repr(pr.score.ui_state.get(SN.STORE)))
    memo = win.__dict__.get("_names_memo")
    if memo is not None and memo[0] == sig:
        return memo[1]
    s = SN.survey(found, SN.answers(pr.score))
    pr.names_suggested = {**s.cast, **SN.suggestions(s.doubts, {})}
    pr.names_doubtful = {k for d in s.doubts for k in d.keys}
    # (compared with the names the analyses follow: the answer is already in the score here)
    if win.__dict__.get("_names_applied") != (id(pr), pr.names_known()):
        win._names_applied = id(pr), pr.names_known()
        for info in (win.__dict__.get("_pre_info") or {}).values():
            if isinstance(info, dict):
                SN.apply_info(info, pr.names_known())
        _preview(win)
    win._names_memo = (sig, s)
    return s


def answer_of(win, doubt):
    """Answer of the user to the doubt, or None."""
    known = SN.answers(win.project.score)
    return next((known[k] for k in doubt.keys if k in known), None)


def parts_of(win) -> list:
    """Instruments of the score (layout.PartSpec), in its order: those read, or those of the list before the reading."""
    from ..layout import is_extra_staff, specs_from_score
    from .pre_assign import specs_of
    pr = win.project
    if pr.score.parts:
        specs = specs_from_score(pr.score)
    else:
        dlg = win._pre_read_dialog()
        specs = specs_of(dlg)[0] if dlg is not None else pr.specs or []
    out, seen = [], set()
    for sp in specs:
        if sp.full_name() in seen or is_extra_staff(sp.name) or win.editor.divisi_root(sp.name)[1] > 1:
            continue
        seen.add(sp.full_name())
        out.append(sp)
    return out


def unanswered(win) -> list:
    return [d for d in survey(win).doubts if answer_of(win, d) is None]


def progress(win) -> tuple:
    """(pages whose names are known, pages)."""
    from .arrivals import _pages
    return len(infos(win)), len(_pages(win, win.project))


def _preview(win):
    """Assignment shown before the reading: worked out again with the names."""
    pre = win._pre_read_dialog()
    if pre is None:
        return
    ov = getattr(win.structure_pane, "overview", None)
    if ov is not None and hasattr(ov, "_acache"):
        ov._acache.clear()
        if ov.isVisible():   # (hidden: worked out when it is shown, see show_view)
            ov._later()


def _show_again(win):
    """Page displayed before its reading: its instruments proposed again, unless some were set by hand."""
    pre = win._pre_read_dialog()
    if pre is not None and getattr(pre, "_pv_page", None) is not None and not getattr(pre, "_pv_dirty", False):
        pre._list_completed(pre._pv_page, getattr(pre, "_cur_sys", None))


def answer(win, asked: list) -> None:
    """Answers of the user: [(doubt, Choice or None to take the answer back)]. One undo step."""
    pr = win.project
    asked = [(d, c) for d, c in asked if d is not None]
    if not asked:
        return
    win._pre_group = None
    win.editor._snapshot("Noms des instruments", marks=True)
    for d, c in asked:
        SN.set_answer(pr.score, d.keys, c)
    pr.modified = True
    keys = {k for d, _c in asked for k in d.keys}
    if pr.score.parts and win.bg is None:
        _after(win, keys)
    else:
        survey(win)
        _follow_list(win, asked)
        _show_again(win)
    win._pre_group = None
    win._update_title()
    win._update_undo_state()
    refresh(win)


def _after(win, keys=None) -> int:
    """Staves already in the score: given to the instruments of the answers. Returns the number of staves moved."""
    from .. import names_apply
    pr = win.project
    known = SN.answers(pr.score)
    used = None if keys is not None else getattr(pr, "_names_used", None)
    n = names_apply.apply(win.editor, known, used, keys)
    win._sys_keys_memo = None
    for r in n.systems:
        win._remember_forced(r)
    for p in pr.pages:
        left = [w for w in p.confirm if not _settled(p, w, known)]
        if left != p.confirm:
            p.confirm = left
    if pr.specs and len(pr.specs) != len(pr.score.parts) or n.moved and pr.specs:
        from ..layout import specs_from_score
        pr.specs = specs_from_score(pr.score)
    if n.moved:
        pr._asm_carry = None
        win._refresh_or_panel()   # (the panel is not built again: its tab stays displayed)
        d = win.structure_pane.dialog
        if d is not None and hasattr(d, "parts_fn"):
            d._load()
        win.statusBar().showMessage(f"{n.moved} portée(s) réaffectée(s) d'après les noms validés." + (
            f" {len(n.left)} portée(s) à vérifier : l'instrument est déjà présent sur leur système." if n.left else ""),
            6000)
    win.page_states_later()
    return n.moved


def _settled(page, why: str, known) -> bool:
    """The reason to check the page is a name that has an answer now."""
    order = sorted({int(st.system) for st in page.staves})
    return any(st.label and SN.to_check(st.label, order.index(int(st.system))) == why
               and SN.answer_for(st.label, known) is not None for st in page.staves)


def after_reading(win) -> None:
    """Reading finished: the answers given meanwhile are applied to the pages read before them, and the names still in
    doubt on the pages just read are to be checked."""
    pr = win.project
    pr.__dict__.pop("_names_gate", None)
    if pr.score.kind != "score" or not pr.score.parts:
        return
    asked = bool(SN.answers(pr.score))
    if asked:
        win.editor._snapshot("Noms des instruments", marks=True)
    done = {i for i in win.__dict__.get("_bg_merged") or () if 0 <= i < len(pr.pages)}
    _same_places(win, done)
    # (the names of the whole score are known now: a doubt of the first pages can be settled)
    for i in done:
        page = pr.pages[i]
        page.confirm = [w for w in page.confirm if not w.startswith("Nom à vérifier : ")]
    for d in unanswered(win):
        for rk, s, i in d.places:
            page = pr.pages[rk]
            if rk in done and i < len(page.staves):
                why = SN.to_check(page.staves[i].label, s)
                if why not in page.confirm:
                    page.confirm = list(page.confirm) + [why]
    if asked and not _after(win) and win.editor.undo_stack:
        win.editor.undo_stack.pop()
        win._update_undo_state()


def _same_places(win, done) -> None:
    """The reading can give another form of a name than the analysis ("narle", "Horfo"): the answer already given for
    the same staff goes for this form too."""
    pr = win.project
    known = SN.answers(pr.score)
    if not known:
        return
    before = {k[0]: i for k, i in (win.__dict__.get("_pre_info") or {}).items() if isinstance(i, dict)}
    for d in unanswered(win):
        for rk, _s, i in d.places:
            info, page = before.get(rk), pr.pages[rk]
            if rk not in done or info is None or info["systems"] != page_rows(page)["systems"]:
                continue
            c = SN.answer_for((info.get("read") or info["labels"]).get(i, ""), known)
            if c is not None:
                SN.set_answer(pr.score, d.keys, c)
                break


def _follow_list(win, asked) -> None:
    """List of the instruments before the reading: an instrument that comes from a name answered since changes, those
    added from the following pages are looked for again."""
    from . import arrivals
    dlg = win._pre_read_dialog()
    if dlg is None or not hasattr(dlg, "add_arrivals"):
        return
    known = {k: c for d, c in asked if c is not None and c.kind != SN.NOT_A_NAME for k in d.keys}
    changed = False
    for ent in list(dlg.rows):
        card = ent[1]
        labels = [x for x in getattr(getattr(card, "spec", None), "labels", None) or [] if x]
        c = SN.answer_for(labels[0], known) if labels else None
        if c is not None and rename_card(dlg, card, labels[0], c):
            changed = True
    if changed:
        dlg._changed()
        dlg.flush()
    arrivals.again(win)


def rename_card(dlg, card, label: str, choice) -> bool:
    """The instrument of the list made from this name becomes the one of the answer."""
    from ..layout import role_spec, spec_from_label
    if choice.kind == SN.SINGER:
        sp = role_spec(SN.rewrite(label, choice))
    else:
        name = SN.rewrite(label, choice)
        sp = spec_from_label(name, name)
    old = card.specs()[0]
    if (old.instrument, old.number) == (sp.instrument, sp.number):
        return False
    c, d = sp.transposition()
    dlg._card_result(card, (sp.full_name(), c, d, sp.display_label, [], False), changed=False)
    now = card.specs()[0]
    new = now.full_name()
    if any(c_ is not card and c_.specs() and (c_.specs()[0].full_name(), c_.specs()[0].display_label) == (
            new, now.display_label) for _o, c_ in dlg.rows):
        dlg.drop_card(card)   # (already in the list: it was the same instrument under another name)
    if new != old.full_name():
        dlg.__dict__.setdefault("_renamed", {}).setdefault(old.full_name(), new)
    return True


def remember(win, doubt, on: bool) -> None:
    """The answer is kept for the other scores as well (or no longer)."""
    from .. import dictionaries as dic
    c = answer_of(win, doubt)
    if c is None or c.kind != SN.INSTRUMENT:
        return
    if on:
        dic.keep_label(doubt.shown, c.ins)
    else:
        dic.forget_label(doubt.shown, c.ins)


def refresh(win) -> None:
    """Tab, its badge and the previews after a change of the names."""
    pane = getattr(win, "structure_pane", None)
    if pane is None or not hasattr(pane, "names_changed"):
        return
    pane.names_changed()
    if pane.notice.isVisible() and pane.notice.__dict__.pop("asks_names", False):
        if unanswered(win):
            pane.notice.asks_names = True
        else:
            pane.notice.hide()   # (nothing left to answer)


def margin(win, doubt, most: int = 1100):
    """Margin of the page in front of one of the staves of the doubt, this staff framed (QImage), None if the page is
    not there."""
    from .arrivals import _pages
    from .names_zoom import framed, neighbours
    by = dict(infos(win))
    pages = dict(_pages(win, win.project))
    for rk, s, i in doubt.places:
        info, page = by.get(rk), pages.get(rk)
        if info is None or page is None or i >= len(info.get("boxes") or []):
            continue
        near = neighbours(info, s, i, {j for r2, s2, j in doubt.places if (r2, s2) == (rk, s)})
        cache = win.__dict__.setdefault("_names_margins", {})
        key = (getattr(page, "image_path", ""), rk, tuple(tuple(info["boxes"][j][:4]) for j in near))
        if key in cache:
            return cache[key]
        try:
            gray = win.project.load_page_gray(page)
        except Exception:  # noqa: BLE001 — page moved or deleted
            continue
        x, _y, _w, h = info["boxes"][i][:4]
        tops = [info["boxes"][j][1] for j in near]
        ends = [info["boxes"][j][1] + info["boxes"][j][3] for j in near]
        y0 = max(0, int(min(tops) - 0.6 * h))
        x1 = min(gray.shape[1], int(x + 1.5 * h))
        x0 = max(0, x1 - most, 0)
        cut = gray[y0:int(max(ends) + 0.6 * h), x0:x1]
        if not cut.size:
            continue
        # (blank part of the margin taken off)
        ink = (cut < 140).sum(axis=0) > 0
        first = int(ink.argmax()) if ink.any() else 0
        cut = cut[:, max(0, min(first - int(h / 3), cut.shape[1] - int(3 * h))):]
        cache[key] = framed(cut, [(a - y0, b - y0) for a, b in zip(tops, ends)])
        return cache[key]
    return None
