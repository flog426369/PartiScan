"""Answers about the names of the instruments (score_names) given once the staves are already in the score: during the
reading or after it. The staves that bear those names go to the instrument chosen; the notes and the corrections
made since stay as they are."""
from __future__ import annotations

from dataclasses import dataclass, field

from . import dictionaries as dic
from . import score_names as SN
from . import shared_staves
from .tones import follow_piece, piece_keys


@dataclass
class Done:
    moved: int = 0                              # staves whose instrument changed
    systems: list = field(default_factory=list)  # the systems concerned (measures)
    left: list = field(default_factory=list)     # (system, name): staves that could not be given


def _specs(score) -> list:
    from .layout import specs_from_score
    return specs_from_score(score)


def _wanted(label: str, choice):
    """Instrument to give to the staff (layout.PartSpec), None if the answer does not name one."""
    from .layout import role_spec, spec_from_label
    if choice.kind == SN.SINGER:
        return role_spec(label)
    if choice.kind == SN.INSTRUMENT:
        name = SN.rewrite(label, choice)
        return spec_from_label(name, name)
    return None


def _targets(label: str, choice, score) -> list:
    from .layout import _role_targets, staff_targets
    if choice.kind == SN.SINGER:
        return _role_targets(label, _specs(score))
    return [t[0] for t in staff_targets(SN.rewrite(label, choice), _specs(score))]


def _identity(score, part, sp) -> None:
    keys = piece_keys(score)
    part.name, part.number, part.instrument = sp.name, sp.number, sp.instrument
    part.instrument_key, part.octave = sp.instrument_key, sp.octave
    part.transpose_chromatic, part.transpose_diatonic = sp.transposition()
    part.display_label = sp.display_label or part.display_label
    follow_piece(score, part, keys)


def _new_part(ed, sp, pi: int):
    """Part of the instrument, at its place in the usual order of a full score, beside the staff that asks for it."""
    parts = ed.score.parts
    at = pi + 1
    if sp.instrument and sp.instrument != "Voice":
        rank = dic.score_rank(sp.instrument)
        known = [(k, dic.score_rank(p.instrument)) for k, p in enumerate(parts) if p.instrument]
        at = max((k + 1 for k, r in known if r <= rank), default=0)
    while at < len(parts) and ed.divisi_root(parts[at].name)[1] > 1:
        at += 1
    part = ed.insert_part(at, sp.name, like=pi)
    _identity(ed.score, part, sp)
    part.labels = []
    return part


def _staves(ed, known) -> list:
    """[(system, part, name read, answer)] of the staves whose name has an answer."""
    out = []
    for r in ed.system_ranges():
        for pi in ed.system_staves(*r):
            lb = ed.staff_label(pi, *r)
            c = SN.answer_for(lb, known) if lb else None
            if c is not None and c.kind != SN.NOT_A_NAME:
                out.append((r, ed.score.parts[pi], lb, c))
    return out


def apply(ed, known: dict, used=None, only=None) -> Done:
    """known: answers {form: Choice}; used: those the reading already followed (their staves are not touched again);
    only: forms to deal with (all by default). One undo step for the caller to open (Editor._snapshot)."""
    sc, used, done = ed.score, used or {}, Done()
    todo = []
    for r, part, lb, c in _staves(ed, known):
        if only is not None and SN.key_of(lb) not in only and SN.exact_key(lb) not in only:
            continue
        if SN.answer_for(lb, used) == c and not c.also:
            continue
        todo.append((r, part, lb, c))
    before = {id(p) for p in sc.parts if any(m.bbox is not None for m in p.measures)}
    batch, ed._batch = ed._batch, True
    touched = {}
    try:
        for r, part, lb, c in todo:
            if part not in sc.parts:
                continue
            pi = sc.parts.index(part)
            tg = _targets(lb, c, sc)
            if pi in tg:
                _share(ed, c, pi, r)
                continue
            if tg:
                to = tg[0]
            elif _alone(ed, part, c, known):
                _identity(ed.score, part, _wanted(lb, c))   # the part was made from this name: it changes its instrument
                touched[id(part)] = part
                done.moved += 1
                done.systems.append(r)
                _share(ed, c, sc.parts.index(part), r)
                continue
            else:
                to = sc.parts.index(_new_part(ed, _wanted(lb, c), pi))
                pi = sc.parts.index(part)
            target = sc.parts[to]
            if not _give(ed, part, target, r):
                done.left.append((r, lb))
                continue
            for p in (part, target):
                touched[id(p)] = p
            done.moved += 1
            done.systems.append(r)
            _share(ed, c, sc.parts.index(target), r)
        for p in list(sc.parts):   # parts made from a misread name, without a staff now
            if id(p) in before and id(p) in touched and len(sc.parts) > 1 and not any(
                    m.bbox is not None for m in p.measures) and _from_name(p, known, sc):
                ed.delete_part(sc.parts.index(p))
                touched.pop(id(p), None)
    finally:
        ed._batch = batch
    for p in touched.values():
        ed._finish(sc.parts.index(p), range(len(p.measures)))
    return done


def _give(ed, part, target, r) -> bool:
    """The staff of the part on system r goes to the target. If the target has a staff there under another name or
    none, the two are exchanged."""
    sc = ed.score
    pi, to = sc.parts.index(part), sc.parts.index(target)
    if not ed.staff_visible(to, *r):
        ed.reassign_staff(pi, to, *r, record=False)
        return True
    if to in _targets_of_name(ed, to, r):
        return False   # (its own name says that it is that instrument)
    order = [sc.parts[k] for k in ed.system_staves(*r)]
    swap = {id(part): target, id(target): part}
    try:
        ed.set_system_instruments(*r, [(sc.parts.index(swap.get(id(p), p)), 1) for p in order], record=False)
    except ValueError:
        return False
    return True


def _targets_of_name(ed, pi: int, r) -> list:
    from .layout import staff_targets
    lb = ed.staff_label(pi, *r)
    return [t[0] for t in staff_targets(lb, _specs(ed.score))] if lb else []


def _alone(ed, part, choice, known) -> bool:
    """Every named staff of the part bears a name with this very answer."""
    if choice.num and part.instrument == choice.ins:
        return False
    names = [ed.staff_label(ed.score.parts.index(part), *r) for r in ed.system_ranges()
             if ed.staff_visible(ed.score.parts.index(part), *r)]
    names = [x for x in names if x]
    return bool(names) and all(SN.answer_for(x, known) == choice for x in names)


def _from_name(part, known, score) -> bool:
    """Part made by the reading from a name that has since received an answer (not one of the list set before it)."""
    first = {d.get("name", "") + d.get("number", "") for d in
             (getattr(score, "layout_choices", None) or {}).get("specs", []) or []}
    return part.name + part.number not in first and any(SN.answer_for(x, known) for x in part.labels or [])


def _share(ed, choice, host: int, r) -> None:
    """Staff shared by two instruments: the second one plays on the staff of the first."""
    if not choice.also:
        return
    sc = ed.score
    guest = next((k for k, p in enumerate(sc.parts) if p.instrument == choice.also
                  and not ed.staff_visible(k, *r)), None)
    if guest is None:
        from .layout import spec_from_label
        host_part = sc.parts[host]
        part = _new_part(ed, spec_from_label(dic.display_name(choice.also)), host)
        guest, host = sc.parts.index(part), sc.parts.index(host_part)
    if guest == host or shared_staves.span_of(sc, guest, *r) is not None:
        return
    try:
        shared_staves.group(sc, host, [guest], *r)
    except ValueError:
        pass   # (the second instrument has notes of its own there)
