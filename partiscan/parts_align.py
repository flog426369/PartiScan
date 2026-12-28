"""Parts in sequence merged into a full score: realignment of the parts on common landmarks.

Each part is read separately; a missed or extra measure (multi-measure rest misread,
barline seen on a stem) shifts everything that follows relative to the other parts. Yet
the parts share landmarks that fall at the same measure in all of them: start of a
movement or a section (indented first system, time signature, key signature, tempo,
double or final barline just before, new page).

The landmarks of each part are matched against those of the others (dynamic programming,
based on their nature and the length of the sections they delimit); a landmark found in
all parts splits the piece into sections. In each section, the parts that read fewer
measures than the longest one receive rest measures (id "mpad…") just before the last
measure of the section: the following sections start aligned again, and the gap is
reported in the Errors area where it was filled.
"""
from __future__ import annotations

from statistics import median

PAD_PREFIX = "mpad"


def is_align_pad(m) -> bool:
    """Rest measure added for the alignment (and left as is)."""
    return str(getattr(m, "id", "")).startswith(PAD_PREFIX) and m.bbox is None and len(m.events) == 1 \
        and m.events[0].measure_rest and not m.directions and not m.time and m.key is None and m.clef is None


def _page_medians(score) -> dict:
    out = {}
    for pg in score.pages:
        sts = getattr(pg, "staves", None) or []
        if sts:
            out[pg.index] = (median(s.x0 for s in sts), float(getattr(pg, "staff_space", 0) or 20.0))
    return out


def anchors(score, part, med=None) -> list:
    """Landmarks of a part: [(measure, score, (time signature, key signature, tempo))]."""
    if med is None:
        med = _page_medians(score)
    out = []
    ms = part.measures
    cur_time, cur_key = None, None
    for i, m in enumerate(ms):
        if i == 0:
            cur_time, cur_key = m.time, m.key
            continue
        sc_ = 0.0
        tm = m.time if (m.time is not None and m.time != cur_time) else None
        ky = m.key if (m.key is not None and m.key != cur_key) else None
        if m.time is not None:
            cur_time = m.time
        if m.key is not None:
            cur_key = m.key
        tempo = any(d.kind == "tempo" for d in m.directions)
        prev = ms[i - 1]
        end = prev.barline_right in ("light-heavy", "light-light") or prev.repeat_end
        indent = False
        b = m.bbox
        if b is not None and (m.new_system or m.new_page) and b.page in med:
            pg = score.pages[b.page] if b.page < len(score.pages) else None
            sts = getattr(pg, "staves", None) or []
            if 0 <= m.staff_index < len(sts):
                x0m, sp = med[b.page]
                indent = (sts[m.staff_index].x0 - x0m) / sp > 2.0
        sc_ = 3.0 * indent + 1.5 * (tm is not None) + 1.5 * (ky is not None) + 1.5 * tempo + 1.0 * end \
            + 0.5 * bool(m.new_page)
        if sc_ >= 2.5 and (indent or end or m.new_page):
            out.append((i, sc_, (tm, ky, tempo)))
    return out


def _match(a, b) -> float:
    s = min(a[1], b[1])
    fa, fb = a[2], b[2]
    if fa[0] is not None and fb[0] is not None:
        s += 1.0 if fa[0] == fb[0] else -0.5
    if fa[1] is not None and fb[1] is not None:
        s += 1.0 if fa[1] == fb[1] else -0.5
    return s


def _pair(R, Q) -> dict:
    """Landmarks of R matched against those of Q: {index in R: index in Q}."""
    nR, nQ = len(R), len(Q)
    NEG = -1e9
    # best[(i, j)]: best score of a sequence of matches ending with (i, j)
    best, back = {}, {}
    for i in range(nR):
        for j in range(nQ):
            v_best, arg = NEG, None
            cands = [(None, None)] + [(i2, j2) for (i2, j2) in best if i2 < i and j2 < j]
            for i2, j2 in cands:
                r0 = R[i2][0] if i2 is not None else 0
                q0 = Q[j2][0] if j2 is not None else 0
                lr, lq = R[i][0] - r0, Q[j][0] - q0
                if lr <= 0 or lq <= 0:
                    continue
                tol = max(6, 0.08 * max(lr, lq))
                if abs(lr - lq) > tol:
                    continue
                base = best[(i2, j2)] if i2 is not None else 0.0
                v = base + _match(R[i], Q[j]) - 0.15 * abs(lr - lq)
                if v > v_best:
                    v_best, arg = v, (i2, j2)
            if arg is not None:
                best[(i, j)], back[(i, j)] = v_best, arg
    if not best:
        return {}
    cur = max(best, key=best.get)
    out = {}
    while cur is not None and cur[0] is not None:
        out[cur[0]] = cur[1]
        cur = back.get(cur)
        if cur == (None, None):
            break
    return out


def common_anchors(score, parts) -> list:
    """Landmarks found in all parts: [[measure in each part]], in order."""
    med = _page_medians(score)
    A = [anchors(score, p, med) for p in parts]
    if any(not a for a in A):
        return []
    best = None
    for r, R in enumerate(A):
        pairs = [None if q == r else _pair(R, A[q]) for q in range(len(parts))]
        rows = []
        for i in range(len(R)):
            row = []
            for q in range(len(parts)):
                if q == r:
                    row.append(R[i][0])
                elif i in pairs[q]:
                    row.append(A[q][pairs[q][i]][0])
                else:
                    row = None
                    break
            if row is not None:
                rows.append((row, R[i][1]))
        key = (len(rows), sum(s for _, s in rows))
        if best is None or key > best[0]:
            best = (key, [row for row, _ in rows])
    rows = best[1] if best else []
    # strictly increasing in each part
    out = []
    for row in rows:
        if not out or all(x > y for x, y in zip(row, out[-1])):
            out.append(row)
    return out


def _cls(m) -> str:
    """Silent measure (rests, empty) or played."""
    return "N" if any(not e.is_rest for e in m.events) else "R"


def _gap_positions(short, long_) -> list:
    """Where to place the measures a section (short) is missing compared to the longest one
    (long_): alignment of the two sequences (played / silent); an added measure preferably
    goes opposite a silent measure of the longest one (multi-measure rest read too long,
    empty measure). Returns the indices (in short) before which to insert a measure, as late
    as possible on a tie."""
    n, m = len(short), len(long_)
    g = m - n
    if g <= 0:
        return []
    a = [_cls(x) for x in short]
    b = [_cls(x) for x in long_]
    INF = 10 ** 9
    # D[i][k]: cost of aligning the first i measures of short with the first i + k of long_
    D = [[INF] * (g + 1) for _ in range(n + 1)]
    D[0][0] = 0
    for k in range(1, g + 1):
        D[0][k] = D[0][k - 1] + (1 if b[k - 1] == "N" else 0)
    for i in range(1, n + 1):
        for k in range(0, g + 1):
            j = i + k
            best = D[i - 1][k] + (0 if a[i - 1] == b[j - 1] else 1)
            if k > 0:
                best = min(best, D[i][k - 1] + (1 if b[j - 1] == "N" else 0))
            D[i][k] = best
    # backtrack from the end: on a tie, the added measure (as late as possible)
    out = []
    i, k = n, g
    while i > 0 or k > 0:
        j = i + k
        if k > 0 and D[i][k] == D[i][k - 1] + (1 if b[j - 1] == "N" else 0):
            out.append(i)
            k -= 1
        else:
            i -= 1
    return out


MOVEMENT = 5.0   # landmark that opens a movement: indented system, and at least two of time, key and tempo changed


def last_movement(score, parts, real_len) -> tuple:
    """(Start of the last movement in each part, ranks of the parts that do not play it), when some parts do not play
    it (tacet): these end where it starts. ([], empty set) if there is none, or if in doubt. Without this landmark,
    the measures they do not have were spread all over what they play."""
    med = _page_medians(score)
    starts = []
    for p in parts:
        a = [i for i, sc_, _k in anchors(score, p, med) if sc_ >= MOVEMENT]
        starts.append(a[-1] if a else None)
    seen = [i for i in starts if i is not None]
    if len(seen) < 2 or len(seen) == len(parts):
        return [], set()
    first, last = min(seen), max(seen)
    if last - first > max(4, 0.06 * last) or max(real_len) - last < 8:
        return [], set()
    ends = [n for n, i in zip(real_len, starts) if i is None]
    if sum(abs(n - last) <= max(4, 0.06 * last) for n in ends) < 0.5 * len(ends):
        return [], set()       # (these parts go on: the start of the movement was not seen in them)
    return ([i if i is not None else min(n, last) for n, i in zip(real_len, starts)],
            {k for k, i in enumerate(starts) if i is None})


def align(score, parts, real_len) -> list:
    """Rest measures inserted to align the parts on their common landmarks (and on their end).
    real_len: number of measures of each part (without the trailing rests).
    Returns [(part, position, count)]; the parts are modified."""
    from .model import Event, Measure, new_id
    if len(parts) < 2:
        return []
    rows = common_anchors(score, parts)
    ended: set = set()       # parts that do not play the last movement: nothing to line up after its start
    if not rows and all(n > 0 for n in real_len):
        row, ended = last_movement(score, parts, real_len)
        rows = [row] if row else []
    if all(n > 0 for n in real_len):
        rows = rows + [list(real_len)]   # the end of the piece is a common landmark
    if not rows:
        return []
    plan = []
    prev = [0] * len(parts)
    for r, row in enumerate(rows):
        lens = [row[k] - prev[k] for k in range(len(parts))]
        T = max(lens)
        ref = lens.index(T)
        long_ = parts[ref].measures[prev[ref]:row[ref]]
        for k, L in enumerate(lens):
            if L >= T or L <= 0 or (r and k in ended):
                continue
            short = parts[k].measures[prev[k]:row[k]]
            # the last measure of the section (final barline, final chord) stays opposite the one of the
            # longest part
            gaps = _gap_positions(short[:-1], long_[:-1])
            for gi in gaps:
                plan.append((k, prev[k] + gi))
        prev = row
    done = []
    for k, pos in sorted(plan, key=lambda t: -t[1]):
        parts[k].measures.insert(pos, Measure(id=new_id(PAD_PREFIX),
                                              events=[Event(kind="rest", duration_type="whole",
                                                            measure_rest=True)]))
        done.append((k, pos, 1))
    return done
