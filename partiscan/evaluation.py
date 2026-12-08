"""Comparison of a reading with a reference score (exact MusicXML): accuracy of the events
(pitch + duration) and note-to-note matching."""
from __future__ import annotations

import difflib


def event_token(e) -> str:
    if e.measure_rest:
        return "MR"
    dur = f"{e.duration_type}{'.' * e.dots}{'(3)' if e.tuplet else ''}"
    if e.is_rest:
        return dur + ":R"
    return dur + ":" + ",".join(f"{n.pitch.step}{'#' * max(0, n.pitch.alter)}{'b' * max(0, -n.pitch.alter)}"
                                f"{n.pitch.octave}" for n in sorted(e.notes, key=lambda n: n.pitch.diatonic()))


def _flat(part):
    return [(m, e) for m in part.measures for e in m.events if not e.grace]


def _pairs(ref, score):
    """Matched parts: by name if possible, otherwise by order."""
    from .dictionaries import name_score, parse_label
    out = []
    used = set()
    for k, pr in enumerate(ref.parts):
        best, bs = None, 0.0
        for j, ps in enumerate(score.parts):
            if j in used:
                continue
            nm = ps.full_name() if hasattr(ps, "full_name") else ps.name
            s = name_score(parse_label(pr.name)[0], parse_label(nm)[0])
            if s > bs:
                best, bs = j, s
        if best is None and k < len(score.parts) and k not in used:
            best = k
        if best is not None:
            used.add(best)
            out.append((pr, score.parts[best]))
    return out


def compare_scores(ref, score) -> dict:
    tot = err = 0
    for pr, ps in _pairs(ref, score):
        a = [event_token(e) for _, e in _flat(pr)]
        b = [event_token(e) for _, e in _flat(ps)]
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
        tot += len(a)
        err += sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")
    missing = sum(len(_flat(p)) for p in ref.parts[len(score.parts):]) if len(score.parts) < len(ref.parts) else 0
    tot += missing
    err += missing
    return {"events": max(0.0, 1 - err / max(tot, 1)), "errors": err, "total": tot}


def aligned_events(ref, score):
    """(reference event, read event, reference measure, read measure) for the matched events
    (identical, or replaced one for one)."""
    for pr, ps in _pairs(ref, score):
        fa, fb = _flat(pr), _flat(ps)
        a = [event_token(e) for _, e in fa]
        b = [event_token(e) for _, e in fb]
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
            if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
                for i, j in zip(range(i1, i2), range(j1, j2)):
                    yield fa[i][1], fb[j][1], fa[i][0], fb[j][0]
