"""What can be changed while pages are being read (background_read).

A page being read or checked is locked: its measures come back from a copy and would overwrite what was changed
meanwhile. The others are free: the staves of a page already checked can be given to other instruments (Recognition mode), and the staves
and systems of a page still waiting can be corrected (its reading uses them). A change that applies to following
systems reaches the locked pages as soon as they are checked (follow_later, apply_follow). What concerns the list of the
instruments itself (name, merge, order, deletion) is noted, and done at the end of the reading (defer, run_deferred):
the pages already read but not inserted yet still have the former list."""
from __future__ import annotations

import copy
from contextlib import contextmanager, nullcontext

from ..i18n import tr

FOLLOW = "follow_later"   # score.ui_state: kept there so that undo and redo give it back with the score
NAMES_LATER = "Lecture en cours : les instruments se changent en mode Reconnaissance, ou ici à la fin de la lecture."
PAGE_BUSY = "Page en cours de lecture : ses portées pourront être modifiées dès qu'elle sera vérifiée."


# ------------------------------------------------------------------ pages and systems
def busy(win) -> set:
    """Pages being read or checked."""
    bg = getattr(win, "bg", None)
    return bg.busy() if bg is not None else set()


def free(win, r) -> bool:
    """System r can be changed: its page is neither being read, nor checked, nor about to be read again."""
    return getattr(win, "bg", None) is None or win._system_page(r) not in win._bg_locked()


def score_lock(win):
    """To be held while staves change instruments: the check of a batch starts with a copy of the score."""
    return getattr(getattr(win, "bg", None), "score_lock", None) or nullcontext()


def free_systems(win) -> list:
    """Systems of the score, without those of the pages being read."""
    ed = win.editor
    out = [r for r in ed.system_ranges() if ed.system_staves(*r)]
    if getattr(win, "bg", None) is None:
        return out
    locked = win._bg_locked()
    return [r for r in out if win._system_page(r) not in locked]


def view_of(win, page) -> str:
    """Recognition mode during a reading, for this page: "systems" (its instruments), "wait" (its staves and systems,
    used by its reading) or "watch" (progress only)."""
    pr = win.project
    if page is None or pr.score.kind != "score" or pr.is_part_page(page):
        return "watch"
    if page.index in win._bg_locked():
        return "watch" if page.index in busy(win) else "wait"
    if not page.read:
        return "wait"
    return "systems" if any(win._system_page(r) == page.index for r in free_systems(win)) else "watch"


# ------------------------------------------------------------------ staves and systems of a waiting page
@contextmanager
def structure_edit(win, page, label: str):
    """Change of the staves or systems of a page, one undo step. Gives False if its reading has just started; it
    cannot start before the end of the change."""
    bg = getattr(win, "bg", None)
    if bg is None:
        win._page_undo(label, [])
        yield True
        return
    with bg.edit(page.index) as ok:
        if ok:
            mark_undo(win, label, page)
        yield ok
        if ok:
            keep_edit(win, page)


def mark_undo(win, label: str, page=None):
    """Undo step of an operation on the marks of the pages. During a reading, the pages themselves cannot be given
    back: only their marks are kept."""
    if getattr(win, "bg", None) is None:
        win._page_undo(label, [])
        return
    win.editor._snapshot(label, marks=True)
    win.editor.undo_stack[-1][1].page = page.index if page is not None else None
    win._update_undo_state()


def keep_edit(win, page):
    """The reading stopped before this page gives it back as it was: with what was changed while it waited."""
    kept = (win.__dict__.get("_read_state") or {}).get(page.index)
    if kept is not None:
        kept.update({k: copy.deepcopy(getattr(page, k)) for k in ("manual_systems", "manual_staves", "removed_staves")
                     if hasattr(page, k)})


def undo_refused(win, redo: bool) -> str:
    """Why the next undo (or redo) has to wait for the end of the reading; "" if it can be done now."""
    from ..editing import MarkSnap, PageSnap
    ed = win.editor
    st = ed.redo_stack if redo else ed.undo_stack
    if getattr(win, "bg", None) is None or not st:
        return ""
    if isinstance(st[-1][1], PageSnap):
        return "Opération sur les pages : à annuler une fois la lecture terminée."
    if any(e is st[-1] for e in win.__dict__.get("_bg_steps") or ()):
        return "Des pages ont été lues depuis : à annuler une fois la lecture terminée."
    if isinstance(st[-1][1], MarkSnap) and st[-1][1].page in busy(win):
        return "Page en cours de lecture : à annuler une fois la lecture terminée."
    return ""


# ------------------------------------------------------------------ change of instrument on the following systems
def follow_later(win, r, old_g: list, subst: dict):
    """The change of instruments of system r also applies to the following pages: noted for those being read.
    old_g: former instruments of its staves; subst: {id(part): (former part, new part)}."""
    if getattr(win, "bg", None) is None:
        return
    pg = win._system_page(r)
    if not any(i > pg for i in win._bg_locked()):
        return
    ui = win.project.score.ui_state
    ui[FOLLOW] = list(ui.get(FOLLOW) or []) + [{
        "page": pg, "old": [[p.id for p in g] for g in old_g], "new": [[a.id, b.id] for a, b in subst.values()]}]


def apply_follow(win, idx) -> int:
    """Pages idx have just been checked: they take the changes of instruments noted meanwhile. Returns the number of
    systems changed."""
    sc, ed = win.project.score, win.editor
    done, first, touched = 0, None, {}
    for rule in sc.ui_state.get(FOLLOW) or []:
        by_id = {p.id: p for p in sc.parts}
        pairs = [(by_id.get(a), by_id.get(b)) for a, b in rule["new"]]
        if any(p is None for ab in pairs for p in ab):
            continue   # (instrument that no longer exists)
        old_g = [[by_id.get(i) for i in g] for g in rule["old"]]
        ranges = [rr for rr in ed.system_ranges() if ed.system_staves(*rr) and win._system_page(rr) in idx
                  and win._system_page(rr) > rule["page"]]
        n = win._follow_on(ranges, old_g, {id(a): (a, b) for a, b in pairs})
        if n:
            done += n
            first = min(r[0] for r in ranges) if first is None else min(first, *(r[0] for r in ranges))
            touched.update({p.id: p for ab in pairs for p in ab})
    for p in touched.values():
        ed._finish(sc.parts.index(p), range(first, len(p.measures)))
    if done:
        by_hand(win, touched, idx)   # (the next batch starts from the instruments of these pages)
    return done


def by_hand(win, ids, pages=()):
    """Instruments (identifiers) changed by the user during a reading: the pages read before that and not inserted
    yet do not give them back their former names read in front of the staves, and the next ones start from the score."""
    if getattr(win, "bg", None) is None:
        return
    pr = win.project
    pr.__dict__.setdefault("_by_hand", set()).update(ids)
    carry = getattr(pr, "_asm_carry", None)
    if carry is not None and any(i <= carry[0] for i in pages):
        pr._asm_carry = None


# ------------------------------------------------------------------ list of the instruments: at the end of the reading
def defer(win, key, label: str, fn, value=None) -> bool:
    """During a reading: operation fn noted for its end (the same key replaces the former one). False: no reading, the
    operation is to be done now. value: what pending(win, key) gives back."""
    if getattr(win, "bg", None) is None:
        return False
    ops = win.__dict__.setdefault("_after_reading", [])
    ops[:] = [o for o in ops if o["key"] != key]
    op = {"key": key, "label": label, "fn": fn, "value": value, "project": win.project}
    ops.append(op)

    def forget():
        ops[:] = [o for o in ops if o is not op]
        win.statusBar().showMessage("Annulé : " + label, 3000)
    win.toast.show_message(tr("À la fin de la lecture :") + " " + tr(label) + ".", 12000, action=("Annuler", forget))
    return True


def pending(win, key):
    """Value of the operation noted under this key (None: none)."""
    return next((o["value"] for o in win.__dict__.get("_after_reading") or [] if o["key"] == key
                 and o["project"] is win.project), None)


def run_deferred(win) -> int:
    """End of the reading: operations noted meanwhile, each one with its undo step."""
    import traceback
    ops, win._after_reading = win.__dict__.get("_after_reading") or [], []
    n = 0
    for op in ops:
        if op["project"] is not win.project:
            continue
        try:
            n += op["fn"]() is not False
        except Exception:  # noqa: BLE001 — the other ones are done
            traceback.print_exc()
    return n


def drop(win, key):
    """Operation noted under this key forgotten."""
    ops = win.__dict__.get("_after_reading") or []
    ops[:] = [o for o in ops if o["key"] != key]


def part_of(win, ident):
    return next((p for p in win.project.score.parts if p.id == ident), None)
