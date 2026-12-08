"""Page analysis and automatic calibration.

After a page is read, its rhythmic consistency is measured independently of the time
signature: in each system, the measures of the same column must have the same duration in
all parts, and most measures of the page have the dominant duration. A clearly
inconsistent page is read again with a few setting variants chosen from the analysis of
the engraving (staff space, line thickness, gap between staves, density); the most
consistent reading is kept."""
from __future__ import annotations

import os
from collections import Counter
from dataclasses import dataclass, field

from . import params

ENABLED = [False]  # disabled by default: measured gain negligible (see README)
BAD_RATIO = 0.15      # share of inconsistent measures that triggers the re-reading
MIN_BAD = 3
MAX_VARIANTS = 3


@dataclass
class PageAnalysis:
    space: float = 0.0          # interligne (pixels)
    line_ratio: float = 0.0     # line thickness / staff space
    gap: float = 0.0            # median gap between neighbouring staves (staff spaces)
    density: float = 0.0        # events per 10 staff spaces of staff
    notes: list = field(default_factory=list)

    def describe(self) -> str:
        return (f"interligne {self.space:.1f} px, traits {self.line_ratio:.2f}, écart entre portées "
                f"{self.gap:.1f} interlignes, densité {self.density:.1f}")


def analyse(pr) -> PageAnalysis:
    """Engraving measurements of a read page (PageRead)."""
    a = PageAnalysis()
    st = pr.staves.staves if pr.staves is not None else []
    if not st:
        return a
    d = float(pr.staves.space)
    a.space = d
    lt = getattr(pr.staves, "line_thickness", None) or getattr(st[0], "thickness", None) or 0.0
    a.line_ratio = float(lt) / d if d else 0.0
    gaps = []
    for s0, s1 in zip(st, st[1:]):
        xm = (s0.x0 + s0.x1) / 2
        g = (float(s1.top(xm)) - float(s0.bottom(xm))) / d
        if g > 0:
            gaps.append(g)
    a.gap = sorted(gaps)[len(gaps) // 2] if gaps else 0.0
    n_ev = sum(len(r.events) for r in pr.results)
    width = sum((s.x1 - s.x0) / d for s in st) or 1.0
    a.density = 10.0 * n_ev / width
    return a


def incoherence(score) -> tuple[int, int]:
    """(inconsistent measures, measures) of a read score, ignoring the time signature (which
    may be missing on an isolated page)."""
    from .timing import measure_quarters
    if not score.parts:
        return 0, 0
    n = max(len(p.measures) for p in score.parts)
    durs = Counter()
    cols = []
    for mi in range(n):
        col = []
        for p in score.parts:
            if mi < len(p.measures):
                m = p.measures[mi]
                if m.events and not all(e.measure_rest for e in m.events):
                    q = measure_quarters(m)
                    col.append(q)
                    durs[q] += 1
        cols.append(col)
    if not durs:
        return 0, 0
    main = durs.most_common(1)[0][0]
    bad = total = 0
    for mi, col in enumerate(cols):
        if not col:
            continue
        ref = Counter(col).most_common(1)[0][0]
        if mi > 0 and ref != main and Counter(col)[ref] < len(col):
            ref = main
        for q in col:
            total += 1
            if q != ref and not (mi == 0 and q < ref):  # anacrusis at the start of a page
                bad += 1
    return bad, total


def variants(a: PageAnalysis, is_pdf: bool, dpi: int) -> list[tuple[str, dict]]:
    """Re-readings to try according to the analysis: [(name, settings)], where the settings are
    {"dpi": resolution} and/or thresholds (params). Structural thresholds are expressed in
    staff spaces and vary little from one engraving to another; what changes the result of a
    tight engraving the most is the rendering resolution."""
    out = []
    if is_pdf and a.space:
        # same engraving at another scale: small signs (dots, tight accidentals, flags) split or join
        # differently
        tight = (a.gap and a.gap < 7.0) or a.space < 19.0
        finer = int(min(MAX_DPI, round(dpi * (21.0 if tight else a.space * 1.25) / a.space / 25) * 25))
        coarser = int(max(250, round(dpi * 0.8 / 25) * 25))
        for name, x in (("rendu plus fin", finer), ("rendu moins fin", coarser)):
            if abs(x - dpi) >= 50:
                out.append((name, {"dpi": x}))
    if a.line_ratio and a.line_ratio < 0.10:
        out.append(("traits fins", {"params": _shift(head_fill=-0.08, stem_min=-0.2)}))
    return out[:MAX_VARIANTS]


MAX_DPI = 600


def _shift(**kw) -> dict:
    x = params.active()
    for k, delta in kw.items():
        p = params.PARAMS[k]
        x[k] = min(p.hi, max(p.lo, params.P(k) + delta))
    return x


def needs_calibration(bad: int, total: int) -> bool:
    return ENABLED[0] and total > 0 and bad >= MIN_BAD and bad / total >= BAD_RATIO


def calibrate(pr, reread, judge, is_pdf: bool = False, dpi: int = 300) -> tuple[object, str, dict]:
    """pr: default reading; reread(settings) re-reads the page; judge(pr) -> (inconsistent,
    total[, notes out of range]). Returns (best reading, report, kept settings).

    A page with notes outside the instrument's range is read again even when automatic
    calibration is disabled: such a note comes from a reading error; the re-reading with the
    fewest (without more inconsistent measures) is kept, and the rules then correct what
    remains."""
    j = judge(pr)
    bad, total = j[0], j[1]
    rng = j[2] if len(j) > 2 else 0
    if not needs_calibration(bad, total) and not rng:
        return pr, "", {}
    a = analyse(pr)
    best, best_bad, best_name, best_v, best_rng = pr, bad, "", {}, rng
    saved = params.active()
    try:
        for name, v in variants(a, is_pdf, dpi):
            params.set_active(v.get("params", saved))
            try:
                cand = reread(v)
            except Exception:  # noqa: BLE001
                continue
            finally:
                params.set_active(saved)
            jc = judge(cand)
            b, t = jc[0], jc[1]
            r = jc[2] if len(jc) > 2 else 0
            if os.environ.get("PS_CALIB_DEBUG"):
                print(f"calibrage : {name} {v.get('dpi', '')} → {b}/{t}, tessiture {r} "
                      f"(base {bad}/{total}, {rng})", flush=True)
            better_rhythm = ENABLED[0] and t and b < best_bad and (best_bad - b) >= max(2, 0.15 * best_bad) \
                and r <= best_rng
            better_range = t and r < best_rng and b <= best_bad
            if better_rhythm or better_range:
                best, best_bad, best_name, best_v, best_rng = cand, b, name, v, r
    finally:
        params.set_active(saved)
    if best is pr:
        return pr, "", {}
    if best_rng < rng and best_bad >= bad:
        return best, f"relue avec d'autres réglages ({best_name}) : notes hors tessiture {rng} → {best_rng}", best_v
    return best, f"calibrage automatique ({best_name}) : {bad} → {best_bad} mesures incohérentes", best_v
