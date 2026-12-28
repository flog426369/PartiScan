"""Corrections mode, right-click on the name of an instrument: the staff of this system goes at once to one of the
instruments that have no staff on it, among those just before and just after in the order of the score."""
from __future__ import annotations

from PySide6.QtWidgets import QMenu

NEAR = 12   # instruments listed on each side; the further ones are in a submenu


def add_choices(win, menu: QMenu, pi: int, system) -> None:
    """Entries of the menu for the staff of part pi on the system: free instruments above, the current one
    (ticked), free instruments below, in the order of the score."""
    parts = win.project.score.parts
    before, after = win.editor.free_neighbours(pi, *system)

    def entries(target, ks):
        for k in ks:
            win._act(target, parts[k].full_name(), lambda _=False, q=parts[k].id: apply(win, pi, q, system))

    if before[:-NEAR]:
        entries(menu.addMenu("Plus haut dans la partition"), before[:-NEAR])
    entries(menu, before[-NEAR:])
    current = win._act(menu, parts[pi].full_name(), lambda: None, checkable=True)
    current.setChecked(True)
    current.setEnabled(False)
    entries(menu, after[:NEAR])
    if after[NEAR:]:
        entries(menu.addMenu("Plus bas dans la partition"), after[NEAR:])
    if not before and not after:
        win._act(menu, "Aucun instrument libre juste avant ou après", lambda: None).setEnabled(False)


def apply(win, pi: int, target_id: str, system) -> bool:
    """The staff of part pi on the system goes to the part target_id, and so does the same staff of the following
    similar systems, as in the instruments window. One undo step."""
    from .. import dictionaries as dic
    from . import reading_guard as guard
    ed, pr = win.editor, win.project
    sc = pr.score
    to = next((k for k, q in enumerate(sc.parts) if q.id == target_id), None)
    if to is None or not (0 <= pi < len(sc.parts)) or to not in sum(ed.free_neighbours(pi, *system), []):
        return False   # (score changed while the menu was open)
    if win.bg is not None:
        win.statusBar().showMessage(guard.NAMES_LATER, 8000)
        return False
    win._panel_left()   # the undo step of the instruments window, if any, is closed
    key, page, rank = win._system_key(system), win._system_page(system), win._system_rank(system)
    old_staves = [sc.parts[k] for k in ed.system_staves(*system)]
    old, new = sc.parts[pi], sc.parts[to]
    ed._snapshot("Portée réaffectée", marks=True)
    batch, ed._batch = ed._batch, True
    try:
        read = ed.reassign_staff(pi, to, *system, record=False)
        win._sys_keys_memo = None
        win._remember_forced(system)
        followed = win._follow_substitutions(system, old_staves)
    finally:
        ed._batch = batch
    for q in (old, new):
        ed._finish(sc.parts.index(q), range(system[0], len(q.measures)))
    if ed.divisi_root(new.name)[1] == 1:
        for label, _k in read:
            dic.learn_label(label, new.instrument or new.name)
    if pr.specs and len(pr.specs) == len(sc.parts):
        for sp, q in zip(pr.specs, sc.parts):
            sp.labels = list(q.labels)
    win._drop_kept(key, page, rank)
    pr.modified = True
    ed.select_part(sc.parts.index(new))
    win.refresh()
    win._show_selection(False)
    win._update_title()
    win._update_undo_state()
    win.page_states_later()
    text = f"Portée réaffectée à « {new.full_name()} »."
    if followed:
        text = f"Portée réaffectée à « {new.full_name()} », ainsi que sur {followed} système(s) suivant(s) " \
               "semblable(s) (Ctrl+Z pour annuler)."
    win.statusBar().showMessage(text, 8000 if followed else 5000)
    return True
