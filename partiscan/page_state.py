"""State of a page: one single state per page, computed from the page (no interface here).

The states follow one another in this order; a page has the first one whose condition is true:

    reading, queued   the page is in the reading queue
    reread            page read, then its image, its staves or its systems were changed
    image             page not read, poor scan whose image has not been accepted
    confirm           staff assignment or instrument to confirm
    ready             page not read, nothing to confirm
    fix               page read, with measures reported
    clean             page read, nothing left to confirm or to correct

Three more states are out of this sequence: "analysis" (staves being looked for, page not read),
"used" (page of a separate part, read to correct the full score: never corrected itself) and "nomusic"
(cover, preface…: neither to read nor to correct, counted nowhere).

Texts are written in French and translated when displayed (i18n), as everywhere else.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

READING, QUEUED, ANALYSIS = "reading", "queued", "analysis"
REREAD, IMAGE, CONFIRM, READY, FIX, CLEAN, USED = "reread", "image", "confirm", "ready", "fix", "clean", "used"
NOMUSIC = "nomusic"

# order of the summary of the Score panel
ORDER = (READING, QUEUED, ANALYSIS, REREAD, IMAGE, CONFIRM, READY, FIX, CLEAN, USED, NOMUSIC)
# states that wait for the user (the next page to deal with is looked for among them)
TODO = (REREAD, IMAGE, CONFIRM, READY, FIX)

LABELS = {
    READING: "En lecture",
    QUEUED: "En attente",
    ANALYSIS: "Analyse en cours",
    REREAD: "À relire",
    IMAGE: "Image à vérifier",
    CONFIRM: "Portées à vérifier",
    READY: "À lire",
    FIX: "À corriger",
    CLEAN: "Rien à signaler",
    USED: "Lue (sert au conducteur)",
    NOMUSIC: "Sans musique",
}

# same, where there is little room (rows and cards of the Score panel)
SHORT = {**LABELS, USED: "Lue"}

VERIFIED = [-1, "*"]   # PageImage.checked_cells: whole page checked


@dataclass
class PageState:
    key: str
    count: int = 0                               # measures reported ("fix")
    reasons: list = field(default_factory=list)  # one sentence each
    weak: bool = False                           # poor scan (small sign, whatever the state)
    more: tuple = ()                             # what else is left to do: ((state, count, (reasons…)), …)

    @property
    def label(self) -> str:
        return LABELS[self.key]

    def todo(self) -> list:
        """[(state, count)] of everything left to do on the page, the state of the page first."""
        return ([(self.key, self.count)] if self.key in TODO else []) + [(k, n) for k, n, _why in self.more]

    def has(self, keys) -> bool:
        """One of these states is that of the page, or something else left to do on it."""
        return self.key in keys or any(k in keys for k, _n, _why in self.more)


# ------------------------------------------------------------------ structure of the page
def image_size(page) -> tuple:
    """Resolution and size of the page image. The automatic calibration of a reading can keep the page rendered
    at another resolution under the same file name: whatever was located on the former image is out of date."""
    return tuple(getattr(page, k, 0) or 0 for k in ("dpi", "width", "height"))


def structure(page) -> dict:
    """Staves and systems set by hand on the page, as plain lists."""
    def rects(name):
        return sorted([int(round(float(v))) for v in r] for r in (getattr(page, name, None) or []))
    return {"added": rects("manual_staves"), "removed": rects("removed_staves"), "systems": rects("manual_systems")}


def restored_staves(page) -> list:
    """Staves [x0, y0, x1, y1] that the reading of the page left out (deleted by hand) and that were put
    back since: they are read at the next reading."""
    old = getattr(page, "read_struct", None)
    if not getattr(page, "read", False) or not old:
        return []
    now = structure(page)["removed"]
    return [list(r) for r in old.get("removed", []) if list(r) not in now]


def _read_mids(page) -> list:
    """[(system, middle)] of the staves read on the page."""
    out = []
    for st in getattr(page, "staves", None) or []:
        ys = [float(v) for v in getattr(st, "lines", None) or []]
        if ys:
            out.append((int(st.system), sum(ys) / len(ys)))
    return out


def structure_changes(page) -> list:
    """Reasons why the structure of a read page no longer matches its reading ([] if it does): what
    was set by hand now, compared with what the reading used (PageImage.read_struct). Changing the
    systems then putting them back as they were asks for nothing."""
    if not getattr(page, "read", False):
        return []
    old = getattr(page, "read_struct", None)
    if not old:
        return []
    new = structure(page)
    seen = getattr(page, "reread", None)
    if seen and seen.get("struct") == new:
        # this very structure was compared with the full detection when it was made (Page tab): exact answer
        n = int(seen.get("n", 0) or 0)
        return {"staves": [f"{n} portée(s) ajoutée(s)"], "systems": ["Systèmes modifiés"]}.get(seen.get("kind"), [])
    if new == {k: [list(r) for r in old.get(k, [])] for k in new}:
        return []
    out = []
    mids = _read_mids(page)
    space = float(getattr(page, "staff_space", 0) or 0) or 10.0

    def diff(key):
        a, b = new[key], [list(r) for r in old.get(key, [])]
        return [r for r in a if r not in b], [r for r in b if r not in a]

    def has_staff(r):
        return any(r[1] <= m <= r[3] for _s, m in mids)
    more, less = diff("added")
    n_add = sum(1 for r in more if not has_staff(r))
    n_rem = sum(1 for r in less if has_staff(r))
    more, less = diff("removed")
    n_rem += sum(1 for r in more if has_staff(r))
    n_add += sum(1 for r in less if not has_staff(r))
    if n_add:
        out.append(f"{n_add} portée(s) ajoutée(s)")
    if n_rem:
        out.append(f"{n_rem} portée(s) supprimée(s)")
    if new["systems"] != [list(r) for r in old.get("systems", [])] and _systems_differ(new, old, mids, space):
        out.append("Systèmes modifiés")
    return out


def _systems_differ(new: dict, old: dict, mids: list, space: float) -> bool:
    """Do the systems set by hand group the read staves otherwise than the reading did, or cover a part
    of the page that the reading left aside?"""
    bands = new["systems"]
    if not bands:
        return bool(old.get("systems"))
    gone = new["removed"]
    left = [(s, m) for s, m in mids if not any(r[1] <= m <= r[3] for r in gone)]
    now = {}
    for s, m in left:
        k = next((i for i, (a, b) in enumerate(bands) if a <= m <= b), -1)
        if k < 0:
            return True                      # a read staff no longer belongs to a system
        now.setdefault(k, set()).add(s)
    if any(len(v) > 1 for v in now.values()):
        return True                          # two systems merged
    if len(now) != len({s for s, _m in left}):
        return True                          # one system cut in two
    if len(now) < len(bands):
        return True                          # system drawn where the reading had none
    was = [list(r) for r in old.get("systems", [])]
    if was:
        # systems already set by hand at the reading: enlarged over staves left aside then?
        for a, b in bands:
            hit = [r for r in was if r[0] <= b and r[1] >= a]
            if hit and (min(r[0] for r in hit) - a > 4 * space or b - max(r[1] for r in hit) > 4 * space):
                return True
    return False


# ------------------------------------------------------------------ measures declared correct
def measure_print(m) -> str:
    """Fingerprint of the musical content of a measure: neither its place on the page nor its
    identifiers (a page removed or moved must not make a declared measure doubtful again)."""
    def note(n):
        return (n.pitch.step, n.pitch.octave, n.pitch.alter, n.accidental, n.tie_start, n.tie_stop)

    def clef(c):
        return (c.sign, c.line, getattr(c, "octave_change", 0)) if c is not None else None
    data = (clef(m.clef), m.key, getattr(m, "read_key", None), tuple(m.time) if m.time else None, m.tone,
            [(e.voice, e.kind, e.duration_type, e.dots, e.grace, e.measure_rest, tuple(e.tuplet) if e.tuplet else None,
              clef(getattr(e, "clef", None)), sorted((note(n) for n in e.notes), key=repr)) for e in m.events])
    return hashlib.md5(repr(data).encode("utf-8")).hexdigest()[:12]


# errors about the length of the measure: they cannot be declared correct
TIMED_KINDS = ("rhythm", "time_signature", "length")


def declare_ok(score, m, kinds) -> list:
    """The errors of these kinds reported on measure m are not errors. Returns the kinds stored (those
    about the length of the measure are refused)."""
    kinds = [k for k in dict.fromkeys(kinds) if k and k not in TIMED_KINDS]
    if kinds:
        ent = score.measures_ok.get(m.id)
        sig = measure_print(m)
        old = list(ent[1]) if ent and ent[0] == sig else []
        score.measures_ok[m.id] = [sig, old + [k for k in kinds if k not in old]]
    return kinds


def is_ok(score, m, kind: str) -> bool:
    """Error of this kind declared correct on the measure, which has not changed since."""
    ent = (getattr(score, "measures_ok", None) or {}).get(m.id)
    return bool(ent) and kind in ent[1] and ent[0] == measure_print(m)


# ------------------------------------------------------------------ state
def verified(page) -> bool:
    return VERIFIED in [list(c) for c in (getattr(page, "checked_cells", None) or [])]


def confirm_reasons(page) -> list:
    """What the user has to confirm on the page: stored reasons, then uncertain systems."""
    out = [str(r) for r in (getattr(page, "confirm", None) or [])]
    unsure = sorted(int(s) for s in (getattr(page, "uncertain_systems", None) or []))
    if len(unsure) == 1:
        out.append(f"Instruments à vérifier (système {unsure[0] + 1})")
    elif unsure:
        out.append("Instruments à vérifier (systèmes " + ", ".join(str(s + 1) for s in unsure) + ")")
    return out


def reread_reasons(page) -> list:
    # (a page turned after its reading is no longer marked as read, but its measures are still in the score)
    out = []
    if getattr(page, "source_dirty", False):
        out = ["Page passée à une autre partie" if getattr(page, "regrouped", False) else
               "Image retouchée après la lecture"]
    if getattr(page, "read", False) and (getattr(page, "reread", None) or {}).get("unchecked"):
        out.append("Lecture arrêtée avant la vérification des mesures")
    return out + structure_changes(page)


def no_music(page) -> bool:
    """Page without music kept among the pages: not read with the others (unless a staff is drawn on it)."""
    return getattr(page, "music", "") == "none" and not getattr(page, "read", False) \
        and not getattr(page, "manual_staves", None)


def is_weak(page) -> bool:
    """Poor scan: judged by the preparation of the image, then by the reading."""
    if getattr(page, "read", False):
        return (getattr(page, "quality", "") or "") == "poor"
    return (getattr(page, "prep_quality", "") or getattr(page, "quality", "") or "") == "poor"


def _all_todo(page, issues: int, single_part: bool, part_page: bool) -> list:
    """[(state, count, reasons)] of everything left to do on the page (not being read), in the order of
    the states: the first one is the state of the page."""
    read = bool(getattr(page, "read", False))
    out = []
    why = reread_reasons(page)
    if why:
        out.append((REREAD, 0, tuple(why)))
    if not read and is_weak(page) and not getattr(page, "image_ok", False):
        out.append((IMAGE, 0, ("Scan de faible qualité",)))
    why = [] if single_part else confirm_reasons(page)
    if why:
        out.append((CONFIRM, 0, tuple(why)))
    if read and not part_page and issues > 0:
        out.append((FIX, int(issues), ()))
    return out


def page_state(page, issues: int = 0, *, reading: bool = False, queued: bool = False, analysis: bool = False,
               single_part: bool = False, part_page: bool = False) -> PageState:
    """State of the page. issues: measures reported on it; single_part: project of one part (no
    instrument to confirm); part_page: separate part of a "full score + parts" project."""
    weak = is_weak(page)
    read = bool(getattr(page, "read", False))
    if reading:
        return PageState(READING, weak=weak)
    if queued:
        return PageState(QUEUED, weak=weak)
    todo = _all_todo(page, issues, single_part, part_page)
    if not (todo and todo[0][0] == REREAD):
        if no_music(page):
            return PageState(NOMUSIC)
        if not read and analysis:
            return PageState(ANALYSIS, weak=weak)
    if todo:
        key, n, why = todo[0]
        return PageState(key, count=n, reasons=list(why), weak=weak, more=tuple(todo[1:]))
    if not read:
        return PageState(READY, weak=weak)
    return PageState(USED if part_page else CLEAN, weak=weak)


def project_states(project, issues=None, *, reading=(), queued=(), analysis=()) -> dict:
    """{page index: PageState} of the whole project; issues: {page index: measures reported}."""
    sc = project.score
    kind = getattr(sc, "project_type", "") or getattr(sc, "kind", "") or ""
    single = kind == "part"
    issues = issues or {}
    return {p.index: page_state(p, issues.get(p.index, 0), reading=p.index in reading, queued=p.index in queued,
                                analysis=p.index in analysis, single_part=single,
                                part_page=project.is_part_page(p)) for p in project.pages}


def next_page(states: dict, current: int, keys=TODO, *, step: int = 1, more: bool = False):
    """Index of the next page (after the current one, then from the start) in one of these states, or
    None. step -1: previous page; more: also the pages where this is only one of the things left to do."""
    order = sorted(states, reverse=step < 0)
    after = [i for i in order if (i - current) * step > 0] + [i for i in order if (i - current) * step <= 0]
    return next((i for i in after if (states[i].has(keys) if more else states[i].key in keys)), None)


# number of pages in each state where something is left to do, as written everywhere (Score panel, Export mode)
COUNTS = {REREAD: "# page(s) à relire", IMAGE: "# image(s) à vérifier", CONFIRM: "# page(s) aux portées à vérifier",
          READY: "# page(s) à lire", FIX: "# page(s) à corriger"}
# same, below another count
COUNTS_SHORT = {REREAD: "# à relire", IMAGE: "# à vérifier", CONFIRM: "# aux portées à vérifier", READY: "# à lire",
                FIX: "# à corriger"}


def todo_counts(states: dict) -> list:
    """[(state, "6 page(s) à corriger")] of the states where something is left to do."""
    n = todo_numbers(states)
    return [(k, COUNTS[k].replace("#", str(n[k]))) for k in TODO if n.get(k)]


def todo_numbers(states: dict) -> dict:
    """{state: number of pages where this is left to do}: a page with two things left counts for both."""
    n: dict = {}
    for st in states.values():
        for k, _c in st.todo():
            n[k] = n.get(k, 0) + 1
    return n


def todo_pages(states: dict) -> int:
    """Pages with something left to do, each counted once."""
    return sum(1 for st in states.values() if st.key in TODO)


# ------------------------------------------------------------------ Score panel: what matters in each mode
# the mode where what is left is dealt with, when the displayed mode has nothing left
NUMBER = {"source": 1, "structure": 2, "edition": 3}


@dataclass
class Card:
    """What the Score panel says in a mode: a title, a second line, and what its arrows look for."""
    title: str = ""
    sub: str = ""
    keys: tuple = ()          # states of the pages gone through by the arrows (() : no arrows)
    measures: bool = False    # Corrections: the arrows go through the measures, the title opens their list


def mode_card(mode: str, states: dict, *, measures: int = 0, right=None, filter_name: str = "",
              hidden: int = 0) -> Card | None:
    """The card of the Score panel, from the state of the pages (None: nothing left to do).
    measures: measures to correct shown in Corrections mode; right: percentage of measures with nothing to report;
    filter_name: type of errors chosen in the list of the errors ("" : all);
    hidden: number of types of errors that are not shown, when some measures have such errors."""
    n = todo_numbers(states)
    left = todo_pages(states)
    if mode == "edition" and (measures or filter_name or hidden):
        sub = (f"Filtre : {filter_name}" if filter_name else f"{hidden} type(s) masqué(s)" if hidden else
               f"{right} % sans rien à signaler" if right is not None else "")
        return Card(f"{measures} erreur(s)", sub, (FIX,) if measures or filter_name else (), True)
    if not left:
        return None
    if mode == "export":
        return Card(f"{left} page(s) à traiter", "avant l'export")
    read = any(st.key in (CLEAN, USED, FIX, REREAD) or st.has((FIX,)) for st in states.values())
    if not read and n.get(IMAGE, 0) + n.get(CONFIRM, 0) + n.get(READY, 0) == left and mode != "source" \
            and n.get(READY):
        # before the first reading
        more = n.get(CONFIRM, 0)
        return Card(f"{left} page(s) à lire",
                    f"dont {more} aux portées à vérifier" if more else "", (CONFIRM,) if more else ())
    seq = {"source": (IMAGE, REREAD), "structure": (CONFIRM, REREAD, IMAGE, READY)}.get(mode, ())
    here = [k for k in seq if n.get(k)]
    if here:
        sub = COUNTS_SHORT[here[1]].replace("#", str(n[here[1]])) if len(here) > 1 else ""
        return Card(COUNTS[here[0]].replace("#", str(n[here[0]])), sub, (here[0],))
    # nothing left in this mode: what remains, and where
    key = next(k for k in TODO if n.get(k))
    return Card(COUNTS[key].replace("#", str(n[key])), f"en mode {NUMBER[WHERE[key][0]]}", (key,))


# ------------------------------------------------------------------ next action (blue button)
# mode(s) where each state is dealt with, the first one being where the blue button leads
WHERE = {REREAD: ("structure", "source"), IMAGE: ("source", "structure"), CONFIRM: ("structure",),
         READY: ("structure",), FIX: ("edition",)}
ACTIONS = {REREAD: "reread", IMAGE: "image", CONFIRM: "confirm", READY: "read", FIX: "issue"}
# what cannot be done while pages are being read (a page to confirm has been read and checked: it is free)
LOCKED = (REREAD, IMAGE)


def next_action(mode: str, states: dict, current: int, *, busy: bool = False, has_score: bool = True,
                selection: int = 0) -> tuple:
    """What the blue button does: (action, argument). One action at a time, from the state of the page:

        ("image" | "confirm" | "read" | "reread" | "issue", None)   deal with the page, in this mode
        ("selection", n)    read the n selected pages
        ("mode", name)      the page is dealt with in another mode: go there, nothing else
        ("page", index)     nothing (possible) on this page: next page to deal with
        ("wait", None)      pages being read, nothing else to do meanwhile
        ("none", None)      nothing to do

    busy: pages are being read; selection: number of pages selected (several)."""
    if mode not in ("source", "structure", "edition") or not states:
        return "none", None
    if mode == "structure" and selection > 1 and not busy:
        return "selection", selection
    st = states.get(current)
    key = st.key if st is not None else ""
    if key in WHERE and not (busy and key in LOCKED):
        if mode in WHERE[key]:
            return ACTIONS[key], None
        return "mode", WHERE[key][0]
    i = next_page(states, current, tuple(k for k in TODO if not (busy and k in LOCKED)))
    if i is not None and i != current:
        return "page", i
    if busy:
        return "wait", None
    return ("mode", "export") if has_score else ("none", None)


def not_ready(states: dict, indexes) -> tuple:
    """Among pages about to be read: (pages to confirm, pages whose image has not been accepted)."""
    idx = sorted(indexes)
    return ([i for i in idx if i in states and states[i].key == CONFIRM],
            [i for i in idx if i in states and states[i].key == IMAGE])
