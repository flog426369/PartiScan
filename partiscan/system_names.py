"""Instruments of a system given to other systems by the names printed in front of the staves.

The systems of a full score rarely have the same number of staves: the place of a staff says nothing there, its
name does. A first page writes the names in full ("2 Ventilhörner in E."), the following ones abbreviate them
("Vh. in E.")."""
from __future__ import annotations

from functools import lru_cache

from . import dictionaries as dic
from .layout import extra_staff_root, role_key

_key = lru_cache(maxsize=4096)(role_key)   # (the same names come back on every system)


@lru_cache(maxsize=4096)
def _letters(label: str) -> str:
    """Letters of the name, without its key nor its numbers."""
    return "".join(ch for ch in dic.fold(dic.parse_label(dic._ocr_fix(label))[0]) if ch.isalpha())


def _name(label: str):
    """(instrument, letters of the name, numbers) of a label; None if it names no instrument."""
    ins, _tone, nums = dic.match_instrument(label or "")
    if ins is None:
        return None
    return ins["name"], _letters(label), list(nums)


def _short_for(a: str, b: str) -> bool:
    """One of the two is the other one abbreviated: its letters, in order, from the same first letter ("vh",
    "ventilhorner"; "klar", "klarinetten")."""
    a, b = sorted((a, b), key=len)
    if len(a) < 2 or a[0] != b[0]:
        return False
    it = iter(b)
    return all(ch in it for ch in a)


def same_name(a: str, b: str) -> bool:
    """Two labels for the same staff of the score."""
    if _key(a) and _key(a) == _key(b):
        return True
    na, nb = _name(a), _name(b)
    if na is None or nb is None or na[0] != nb[0] or not _short_for(na[1], nb[1]):
        return False
    # section or player number: the same, or two players announced on one side ("2 Klarinetten", "Klar.") of whom
    # one plays on the other ("Klar. I")
    few, many = sorted((na[2], nb[2]), key=len)
    return few == many or (len(many) > 1 and set(few) <= set(many))


def match_names(src: list, dst: list) -> list:
    """For each label of dst, the rank of the only label of src that names the same staff, or None (no name, or
    several possible). The same spelling comes first."""
    out = [None] * len(dst)
    for test in (lambda a, b: bool(_key(a)) and _key(a) == _key(b), same_name):
        free_s = [i for i in range(len(src)) if i not in out and src[i]]
        free_d = [j for j in range(len(dst)) if out[j] is None and dst[j]]
        pairs = [(i, j) for i in free_s for j in free_d if test(src[i], dst[j])]
        for i, j in pairs:
            if sum(1 for p in pairs if p[0] == i) == 1 and sum(1 for p in pairs if p[1] == j) == 1:
                out[j] = i
    return out


def plan(src_labels: list, src_parts: list, dst_labels: list, dst_parts: list, parts: list):
    """Instruments of a system once its staves named like those of another system have received their
    instruments: [(part, number of staves)] from top to bottom, or None when nothing changes or when two staves
    would claim the same instrument. The other staves keep theirs; one that had an instrument given to another
    staff becomes its next staff if it is written for the same instrument and just beside ("Wh." under "Vh.",
    both horns), otherwise the system is left as it is."""
    got = match_names(src_labels, dst_labels)
    new = [src_parts[i] if i is not None else cur for i, cur in zip(got, dst_parts)]
    if all(a is b for a, b in zip(new, dst_parts)):
        return None
    if len({id(p) for p in new}) == len(new):
        return [(p, 1) for p in new]
    roots, last = {}, {}   # extra staves ("Cor div. 2"): the instrument of that name just above in the score
    for p in parts:
        name, n = extra_staff_root(p.name)
        if n == 1:
            last[p.full_name()] = p
        roots[id(p)] = p if n == 1 else last.get(name, p)

    def root(p):
        return roots.get(id(p), p)
    out = []
    k = 0
    while k < len(new):
        r = root(new[k])
        j = k
        while j < len(new) and root(new[j]) is r:
            j += 1
        run = new[k:j]
        if len({id(p) for p in run}) == len(run):
            out += [(p, 1) for p in run]
        else:
            for m in range(k, j):
                nm = _name(dst_labels[m])
                if got[m] is None and (nm is None or nm[0] != (r.instrument or dic.name_id(r.name))):
                    return None
            out.append((r, len(run)))
        k = j
    return out if len({id(p) for p, _n in out}) == len(out) else None
