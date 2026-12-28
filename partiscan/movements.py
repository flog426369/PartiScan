"""Changes of movement placed in the score (Notation ▸ Barlines and repeats ▸ Change of movement).

A change of movement is a marking (Direction of kind "movement", the value being the title of
the movement) at the start of the first measure of the movement, in the top part, with a double
barline before it. As soon as the score has one, the movements of the export (Score.sections)
come from these markings and can no longer be edited in Export mode; when the last one is
removed, the movements are emptied."""
from __future__ import annotations

from .model import Direction, Score

KIND = "movement"


def marks(score: Score) -> list[tuple[int, int, Direction]]:
    """Changes of movement: [(measure index, part index, marking)], in measure order (one per
    measure)."""
    out = {}
    for pi, p in enumerate(score.parts):
        for mi, m in enumerate(p.measures):
            for dr in m.directions:
                if dr.kind == KIND and mi not in out:
                    out[mi] = (mi, pi, dr)
    return [out[k] for k in sorted(out)]


def locked(score: Score) -> bool:
    """Movements defined in the score: not editable in Export mode."""
    return bool(marks(score))


def default_first_title(score: Score) -> str:
    return (score.title or "").strip() or "Mouvement 1"


def sections(score: Score) -> list[dict]:
    """Movements of the export according to the changes of movement of the score."""
    ms = marks(score)
    n = max((len(p.measures) for p in score.parts), default=0)
    if not ms or not n:
        return []
    starts = [(mi, dr.value.strip()) for mi, _, dr in ms if mi < n]
    if starts and starts[0][0] != 0:
        starts.insert(0, (0, default_first_title(score)))
    out = []
    for k, (a, title) in enumerate(starts):
        b = (starts[k + 1][0] - 1) if k + 1 < len(starts) else n - 1
        out.append({"title": title or f"Mouvement {k + 1}", "start": a, "end": max(a, b)})
    return out


def sync(score: Score) -> bool:
    """Movements of the export brought up to date with the score; True if they changed."""
    if not locked(score):
        return False
    new = sections(score)
    if new != score.sections:
        score.sections = new
        return True
    return False


def at(score: Score, mi: int):
    """Change of movement starting at measure mi: (part index, marking) or None."""
    return next(((pi, dr) for k, pi, dr in marks(score) if k == mi), None)


def set_mark(score: Score, mi: int, title: str, first_title: str | None = None) -> Direction:
    """Change of movement at the start of measure mi (title changed if there is already one). The
    first measure receives the start of the first movement if it has none (first_title)."""
    title = (title or "").strip()
    cur = at(score, mi)
    if cur is not None:
        cur[1].value = title or cur[1].value
        dr = cur[1]
    else:
        p0 = score.parts[0]
        dr = Direction(kind=KIND, value=title or f"Mouvement {len(marks(score)) + 1}", placement="above")
        p0.measures[mi].directions.insert(0, dr)
        if mi > 0:
            changed = False
            for p in score.parts:
                if mi - 1 < len(p.measures):
                    m = p.measures[mi - 1]
                    if m.barline_right == "regular" and not m.repeat_end:
                        m.barline_right = "light-light"
                        changed = True
            dr.prev_bar = "regular" if changed else ""
    if mi > 0 and at(score, 0) is None:
        d0 = Direction(kind=KIND, value=(first_title or "").strip() or default_first_title(score),
                       placement="above")
        score.parts[0].measures[0].directions.insert(0, d0)
    sync(score)
    return dr


def remove_mark(score: Score, dr: Direction) -> bool:
    """Change of movement removed: the barline before it goes back to what it was; the start of the
    first movement alone is removed too, and the movements of the export are emptied when none is
    left."""
    found = None
    for p in score.parts:
        for mi, m in enumerate(p.measures):
            if dr in m.directions:
                found = (mi, m)
                break
        if found:
            break
    if found is None:
        return False
    mi, m = found
    m.directions.remove(dr)
    if mi > 0 and dr.prev_bar:
        for p in score.parts:
            if mi - 1 < len(p.measures) and p.measures[mi - 1].barline_right == "light-light":
                p.measures[mi - 1].barline_right = dr.prev_bar
    rest = marks(score)
    if len(rest) == 1 and rest[0][0] == 0:
        score.parts[rest[0][1]].measures[0].directions.remove(rest[0][2])
        rest = []
    if not rest:
        score.sections = []
    else:
        sync(score)
    return True
