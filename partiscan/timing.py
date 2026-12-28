"""Rhythm check: detection of "wrong" measures (bad timing)."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache

from .model import Measure, Score, is_free


def voice_quarters(m: Measure, voice: int) -> Fraction:
    return sum((e.quarters() for e in m.voice_events(voice) if not e.measure_rest), Fraction(0))


def measure_quarters(m: Measure) -> Fraction:
    """Longest duration among the voices of the measure."""
    if not m.events:
        return Fraction(0)
    return max(voice_quarters(m, v) for v in m.voices())


@dataclass
class TimingIssue:
    part_index: int
    measure_index: int
    voice: int
    found: Fraction
    expected: Fraction

    def describe(self, score: Score) -> str:
        part = score.parts[self.part_index]
        m = part.measures[self.measure_index]
        diff = self.found - self.expected
        sens = "trop longue" if diff > 0 else "trop courte"
        return (f"{part.full_name() if hasattr(part, 'full_name') else part.name} — mesure {m.number}, voix {self.voice} : {sens} "
                f"({fmt_q(self.found)} au lieu de {fmt_q(self.expected)} noires)")


_VALUES = ((Fraction(4), "\U0001D15D"), (Fraction(3), "\U0001D15E."), (Fraction(2), "\U0001D15E"),
           (Fraction(3, 2), "\u2669."), (Fraction(1), "\u2669"), (Fraction(3, 4), "\u266A."), (Fraction(1, 2), "\u266A"),
           (Fraction(1, 4), "\U0001D161"), (Fraction(1, 8), "\U0001D162"))   # 𝅝 𝅗𝅥 ♩ ♪ 𝅘𝅥𝅯 𝅘𝅥𝅰


@lru_cache(maxsize=4096)
def value_symbols(q: Fraction) -> str:
    """Duration in quarter notes written with note symbols: 1 → "♩", 5/2 → "𝅗𝅥 ♪"; a rest that
    cannot be written that way (tuplets) is written as a fraction of a quarter note ("1/3 ♩")."""
    q0 = q = abs(Fraction(q))
    out = []
    for v, sym in _VALUES:
        while q >= v and len(out) < 4:
            out.append(sym)
            q -= v
    if q:
        return f"{fmt_q(q0)} ♩"
    return " ".join(out)


def fmt_q(q: Fraction) -> str:
    return str(q.numerator) if q.denominator == 1 else f"{q.numerator}/{q.denominator}"


def check_measure(score: Score, pi: int, mi: int) -> list[TimingIssue]:
    part = score.parts[pi]
    m = part.measures[mi]
    if len(m.events) == 1 and m.events[0].measure_rest:
        return []   # nothing to count
    expected = score.expected_quarters(part, mi)
    issues = []
    # measure repeat (⁒) with no note other than the copy of the repeated measure(s): any error is reported on
    # the original measure, not here
    n_rep = getattr(m, "repeat_bars", 0) or 0
    if n_rep and mi >= n_rep:
        def sig(mm):
            return [(e.voice, e.kind, e.duration_type, e.dots, e.measure_rest, e.grace,
                     tuple((nt.pitch.step, nt.pitch.octave, nt.pitch.alter) for nt in e.notes)) for e in mm.events]
        src = part.measures[mi - n_rep]
        if not m.events or sig(m) == sig(src) or (n_rep == 2 and sig(m) == sig(part.measures[mi - 1])):
            return []
    if not m.events:
        if m.bbox is None and not m.directions and m.clef is None and m.key is None and not m.time:
            # measure of a part with no staff on the page (projects read before 0.52.0 gave empty
            # measures, not rests, to an instrument absent from a batch of pages): nothing to show
            # in red on the page, so not an error
            return []
        return [TimingIssue(pi, mi, 1, Fraction(0), expected)]
    by_voice: dict = {}
    for e in m.events:
        by_voice.setdefault(e.voice, []).append(e)
    for v in sorted(by_voice):
        evs = by_voice[v]
        if any(e.measure_rest for e in evs):
            if len(evs) > 1:
                issues.append(TimingIssue(pi, mi, v, voice_quarters(m, v) + expected, expected))
            continue
        q = evs[0].quarters() if len(evs) == 1 else sum([e.quarters() for e in evs], Fraction(0))
        if q == expected:
            continue
        if is_free(score.attributes_at(part, mi)[2]):
            # free time signature: no expected length, but the voices (and the parts) last as long as one another
            issues.append(TimingIssue(pi, mi, v, q, expected))
            continue
        # anacrusis: a shorter first measure is accepted, as is the last measure if it completes the anacrusis
        if q < expected and mi == 0 and getattr(score, "pickup", None) is not False:
            continue
        if q < expected and mi == len(part.measures) - 1 and len(part.measures) > 1:
            first = measure_quarters(part.measures[0])
            if first < expected and first + q == expected:
                continue
        # a shorter secondary voice is not a serious error but it is reported
        issues.append(TimingIssue(pi, mi, v, q, expected))
    return issues


def bad_timing(score: Score, kept: dict | None = None) -> list[TimingIssue]:
    """kept: {(part, measure): issues} already found, used as they are and completed (live_checks)."""
    issues = []
    kept = {} if kept is None else kept
    for pi, part in enumerate(score.parts):
        for mi in range(len(part.measures)):
            found = kept.get((pi, mi))
            if found is None:
                found = kept[pi, mi] = check_measure(score, pi, mi)
            issues.extend(found)
    return issues
