"""Time signature changed by the user after the reading: the measures of the pages already read and
checked by HOMR were measured with the old time signature (PartiScan filled them for it, HOMR's
measures of the right length were refused). The wrong measures that the user has not corrected are
checked again by HOMR with the new time signature, if the user agrees (question asked each time).

The time signatures in force are noted after each refresh (time_map); an edit compares them with the
current ones (check_edit) before the refresh that follows it."""
from __future__ import annotations

import threading

from ..model import is_free


def time_map(score) -> dict:
    """Time signature in force at each measure of the first part (by measure identifier)."""
    out: dict = {}
    if not score.parts:
        return out
    t = (4, 4)
    for m in score.parts[0].measures:
        if m.time is not None:
            t = tuple(m.time)
        out[m.id] = (t, m.bbox.page if m.bbox is not None else None)
    return out


def note_base(win) -> None:
    """Called at the end of each refresh: the current time signatures become the reference."""
    try:
        win._time_base = (win.project, time_map(win.project.score))
    except Exception:  # noqa: BLE001
        win._time_base = None


def check_edit(win) -> None:
    """After an edit (before the refresh): pages whose time signature changed → re-check planned."""
    base = getattr(win, "_time_base", None)
    if not base or base[0] is not win.project:
        return
    try:
        cur = time_map(win.project.score)
    except Exception:  # noqa: BLE001
        return
    pages = set()
    for mid, (t, pg) in cur.items():
        old = base[1].get(mid)
        if old is not None and old[0] != t and pg is not None and not is_free(t):   # (free: any length is right)
            pages.add(pg)
    pr = win.project
    pages = {i for i in pages if 0 <= i < len(pr.pages) and pr.pages[i].read}
    win._time_base = (pr, cur)
    if pages:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(300, lambda: recheck(win, sorted(pages)))


def _tokens(m) -> list:
    from ..evaluation import event_token
    return [event_token(e) for e in m.events]


def _read_copy(page) -> dict:
    """Measures of the page as the reading gave them (id → measure); empty if unknown."""
    import base64
    import pickle
    import zlib
    data = getattr(page, "read_copy", "") or ""
    if not data:
        return {}
    try:
        cp = pickle.loads(zlib.decompress(base64.b64decode(data)))
    except Exception:  # noqa: BLE001
        return {}
    return {m.id: m for ms in cp.values() for m in ms}


def candidates(project, pages) -> set:
    """Measures of these pages wrong for their time signature and as the reading gave them (notes not
    corrected by the user): (part index, measure index)."""
    from ..model import attributes_memo
    from ..timing import check_measure
    score = project.score
    pages = set(pages)
    copies = {i: _read_copy(project.pages[i]) for i in pages}
    out = set()
    with attributes_memo():   # read only: time signatures in force computed once per part
        for pi, part in enumerate(score.parts):
            for mi, m in enumerate(part.measures):
                if m.bbox is None or m.bbox.page not in pages or not check_measure(score, pi, mi):
                    continue
                o = copies.get(m.bbox.page, {}).get(m.id)
                if o is not None and _tokens(o) == _tokens(m):
                    out.add((pi, mi))
    return out


def apply(project, checked, todo: set, before=None) -> int:
    """Takes the re-read measures (same identifier) for the measures of todo that changed and are now
    right; before() is called once before the first one (undo). Returns the number of measures taken."""
    from ..timing import check_measure
    score = project.score
    by_id = {m.id: m for p in checked.parts for m in p.measures}
    take = []
    for pi, mi in sorted(todo):
        m = score.parts[pi].measures[mi]
        new = by_id.get(m.id)
        if new is None or _tokens(new) == _tokens(m):
            continue
        score.parts[pi].measures[mi] = new
        ok = not check_measure(score, pi, mi)
        score.parts[pi].measures[mi] = m
        if ok:
            take.append((pi, mi, new))
    if take and before is not None:
        before()
    for pi, mi, new in take:
        score.parts[pi].measures[mi] = new
    return len(take)


def _where(pages) -> str:
    return f"page {pages[0] + 1}" if len(pages) == 1 else f"pages {pages[0] + 1} à {pages[-1] + 1}"


def _ask(win, n: int, pages) -> bool:
    """The re-check by HOMR is optional: the user is asked first."""
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(win)
    box.setWindowTitle("Changement de chiffrage")
    box.setIcon(QMessageBox.Question)
    box.setText(f"Chiffrage modifié : {n} mesure(s) ne correspondent plus au nouveau chiffrage ({_where(pages)}).")
    box.setInformativeText("Relancer la vérification de ces mesures par HOMR ? Les mesures que vous avez "
                           "corrigées ne sont pas touchées (Ctrl+Z pour revenir en arrière).")
    yes = box.addButton("Vérifier les mesures", QMessageBox.AcceptRole)
    box.addButton("Pas maintenant", QMessageBox.RejectRole)
    box.setDefaultButton(yes)
    box.exec()
    if box.clickedButton() is yes:
        return True
    win.statusBar().showMessage("Chiffrage modifié : vérification des mesures par HOMR non lancée.", 6000)
    return False


def recheck(win, pages, tries: int = 50) -> None:
    """Re-check by HOMR of the wrong measures of these pages (new time signature)."""
    from ..omr import homr_reader as HR
    pr = win.project
    if not pages or not HR.available():
        return
    if getattr(win, "_checks_pending", False) and tries:
        # list of the errors not up to date yet: first (the question would open on a frozen window)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(60, lambda: win.project is pr and recheck(win, pages, tries - 1))
        return
    if getattr(win, "bg", None) is not None or getattr(win, "worker", None) is not None:
        # reading in progress: done at its end (pages still to read are checked with the new time signature)
        win._time_recheck_later = set(getattr(win, "_time_recheck_later", set()) or set()) | set(pages)
        return
    todo = candidates(pr, pages)
    if not todo:
        return
    if not _ask(win, len(todo), pages):
        return
    proxy = pr.homr_prepare()
    res: dict = {}

    def job():
        try:
            res["st"] = HR.reread_bad_measures(proxy, sorted({proxy.score.parts[pi].measures[mi].bbox.page
                                                               for pi, mi in todo}))
        except Exception as ex:  # noqa: BLE001
            res["err"] = ex
        finally:
            res["done"] = True

    threading.Thread(target=job, name="homr-chiffrage", daemon=True).start()
    from .busy import wait_for
    wait_for(win, lambda: "done" in res,
             f"Chiffrage modifié : vérification par HOMR de {len(todo)} mesure(s) fausse(s)…")
    if "err" in res or pr is not win.project:
        return
    def before():
        try:
            win.editor._snapshot("Vérification HOMR après changement de chiffrage")
        except Exception:  # noqa: BLE001
            pass
    n = apply(pr, proxy.score, todo, before)
    if n:
        pr.modified = True
        win.refresh()
        try:
            win._update_title()
        except Exception:  # noqa: BLE001
            pass
    where = _where(pages)
    win.statusBar().showMessage(
        f"Chiffrage modifié : {n} mesure(s) corrigée(s) par HOMR sur {len(todo)} mesure(s) fausse(s) ({where}).",
        8000)


def after_reading(win) -> None:
    """End of a reading: re-checks postponed during it."""
    later = sorted(getattr(win, "_time_recheck_later", set()) or set())
    win._time_recheck_later = set()
    if later:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(500, lambda: recheck(win, later))
