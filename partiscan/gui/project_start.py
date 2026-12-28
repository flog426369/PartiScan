"""What happens once pages are opened or pasted, according to the project type.

    screenshot, separate part   read at once, Corrections mode; no question
    full score                  Recognition mode; read on its own if there is nothing to check
    parts in sequence           Recognition mode, on the list of the parts
    full score + parts          the same: the parts have to be checked before the reading

A new project "One part" of the home screen is read even when the Preferences leave the reading to the user.
A part whose page shows several instruments, or a screenshot whose instruments are doubtful, stops in
Recognition mode."""
from __future__ import annotations


def automatic(win) -> bool:
    """Preferences: pages read on their own after the opening."""
    return str(win.settings.value("auto_recognize", "true")).lower() in ("true", "1")


def sure(lay) -> bool:
    """Full score detected without any doubt about its staves and instruments."""
    return bool(lay is not None and lay.kind == "score" and lay.specs and not getattr(lay, "doubts", None)
                and len(lay.specs) == len(getattr(lay, "boxes", None) or [])
                and all(sp.instrument or not sp.name.startswith("Portée") for sp in lay.specs))


def begin(win, capture: bool = False):
    """Pages opened or pasted, nothing read yet: on to the reading as far as possible without a question."""
    pr = win.project
    if not pr.pages or pr.score.parts or win.bg is not None:
        return
    win.wait_preps()   # (the detection uses the prepared images)
    if not pr.pages:
        return
    kind = win._ensure_kind()
    if win.project is not pr:
        return   # (another project opened during the detection)
    win.update_modes()
    lay = getattr(win, "_detected_layout", None)
    several = lay is not None and lay.kind == "score" and bool(lay.specs)
    if pr.is_parts() or pr.is_score_parts():
        win.set_mode("structure", force=True)
    elif kind == "score":
        if capture and sure(lay):
            _read_score(win, lay)
        else:
            _score(win, lay, capture)
    elif several:
        _ask_several(win)
    else:
        read_part(win)


def read_part(win):
    """Separate part: the proposal of PartiScan is taken (instrument, objects, staves per system: they can be
    changed afterwards in Recognition mode)."""
    pr = win.project
    lay = getattr(win, "_detected_layout", None)
    pr.set_layout("part", None, (lay.staves if lay is not None and lay.kind == "part" else 0) or 1)
    pr.score.project_type = "part"
    _read(win)


def _read_score(win, lay):
    pr = win.project
    pr.set_layout("score", lay.specs, 0)
    win._remember_detected(lay)
    pr.score.project_type = "score"
    _read(win)


def _read(win):
    from ..page_state import no_music
    todo = [p for p in win.project.pages if not p.read and not no_music(p)]
    if not todo:
        return
    win.read_pages(todo)
    if win.bg is not None or win.project.score.parts:
        win.update_modes()
        win.set_mode("edition", force=True)


def _score(win, lay, capture: bool):
    """Full score: Recognition mode, on the first page to deal with; read on its own later (names_ready) if
    there is none."""
    from ..page_state import CONFIRM, IMAGE
    pr = win.project
    states = win.page_states()
    first = next((i for i in sorted(states) if states[i].key in (CONFIRM, IMAGE)), None)
    if first is not None:
        win.show_page(pr.pages[first])
    win.set_mode("structure", force=True)
    win.__dict__["_auto_read"] = None
    if capture or first is not None or not sure(lay) or not automatic(win):
        return
    win.__dict__["_auto_read"] = (pr, len(win.editor.undo_stack))
    win.statusBar().showMessage("Rien à vérifier : la lecture commence dès que les noms de toutes les pages sont "
                                "analysés.", 8000)


def names_ready(win, new: bool):
    """Names of all pages analysed (arrivals); new: instruments to add were found. Without any, and if nothing
    was touched since the opening, the full score is read."""
    ent = win.__dict__.pop("_auto_read", None)
    if ent is None or new or ent[0] is not win.project or win.mode != "structure" or win.bg is not None \
            or len(win.editor.undo_stack) != ent[1]:
        return
    from ..page_state import CONFIRM, IMAGE
    dlg = win._pre_read_dialog()
    if dlg is None or getattr(dlg, "dirty", False) or getattr(dlg, "_pv_dirty", False) \
            or any(s.key in (CONFIRM, IMAGE) for s in win.page_states().values()):
        return
    win.structure_launch()


def _ask_several(win):
    """Project of one part, but several instruments on the page: a banner, nothing is read before the answer."""
    win.set_mode("structure", force=True)

    def score():
        win._apply_project_type("score")
        win._detected_layout = None
        begin(win)
    win.structure_pane.notice.show_notice(
        "Plusieurs instruments trouvés : traiter comme un conducteur ?",
        [("Oui, un conducteur", score), ("Non, une seule partie", lambda: read_part(win))])
