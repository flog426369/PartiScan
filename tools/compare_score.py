"""Compares the reading of a full score with a reference MusicXML, part by part (matched by
instrument name), and classifies the differences.

Usage: python tools/compare_score.py score.pdf reference.musicxml [--pages 1-8] [--sans-perc] [--fusion]
[--calibrage] [-v]
"""
from __future__ import annotations

import difflib
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan.musicxml_import import load_musicxml  # noqa: E402
from partiscan.project import Project  # noqa: E402
from partiscan.timing import bad_timing  # noqa: E402


def tok(e) -> str:
    if e.measure_rest or (e.is_rest and e.duration_type == "whole" and not e.dots):
        return "MR"
    dur = f"{e.duration_type}{'.' * e.dots}{'t' if e.tuplet else ''}"
    if e.is_rest:
        return dur + ":R"
    return dur + ":" + ",".join(f"{n.pitch.step}{n.pitch.alter:+d}{n.pitch.octave}"
                                for n in sorted(e.notes, key=lambda n: n.pitch.diatonic()))


def mtoks(m, keep=None) -> list[str]:
    """Tokens of a measure, voice after voice (the MusicXML reference stores voice 2 after
    voice 1). A measure made only of rests that fill it (two half rests for a whole-measure
    rest, e.g.) counts as a whole-measure rest."""
    allev = sorted([e for e in m.events if not e.grace], key=lambda e: e.voice or 1)
    evs = [e for e in allev if keep is None or keep(m, e)]
    # two sections on one staff with the same rhythm: written as two voices or as chords, it is the same music
    # → chord tokens in both cases (rhythm compared with the rests of each voice)
    vs = sorted({e.voice or 1 for e in allev})
    if len(vs) > 1:
        seqs = [[e for e in allev if (e.voice or 1) == v] for v in vs]
        rh = [[(e.duration_type, e.dots, bool(e.tuplet)) for e in s] for s in seqs]
        if all(r == rh[0] for r in rh[1:]):
            out = []
            for grp in zip(*seqs):
                if all(e.is_rest for e in grp):
                    out.append(tok(grp[0]))
                    continue
                ps = sorted({(n.pitch.diatonic(), n.pitch.alter, n.pitch.step, n.pitch.octave)
                             for e in grp if not e.is_rest for n in e.notes})
                e0 = next(e for e in grp if not e.is_rest)
                out.append(f"{e0.duration_type}{'.' * e0.dots}{'t' if e0.tuplet else ''}:" +
                           ",".join(f"{s}{a:+d}{o}" for _, a, s, o in ps))
            return out
    if len(evs) > 1 and all(e.is_rest for e in evs) and len({e.voice for e in evs}) == 1:
        return ["MR"]
    if "--silences-groupes" not in sys.argv:
        return [tok(e) for e in evs]
    # consecutive rests of a voice counted together (quarter rest = two eighth rests)
    out, run, rv = [], None, None
    for e in evs:
        if e.is_rest and not e.measure_rest and (run is None or rv == (e.voice or 1)):
            run = (run or 0) + e.quarters()
            rv = e.voice or 1
            continue
        if run is not None:
            out.append(f"R{run}")
            run = None
        if e.is_rest and not e.measure_rest:
            run, rv = e.quarters(), e.voice or 1
            continue
        out.append(tok(e))
    if run is not None:
        out.append(f"R{run}")
    return out


class _Tok:
    """Event seen with another duration (realised appoggiatura)."""
    def __init__(self, e, q):
        from partiscan.omr.rhythm_solver import ORDER, _q
        self.notes, self.is_rest, self.tuplet = e.notes, e.is_rest, None
        self.measure_rest, self.multi_rest, self.grace = False, 0, False
        self.duration_type, self.dots = "64th", 0
        for t_ in ORDER:
            for dt in (0, 1):
                if _q(t_, dt, None) == q:
                    self.duration_type, self.dots = t_, dt
                    break
            else:
                continue
            break
        self._q = q

    def quarters(self):
        return self._q


def _q_of(dtype, dots):
    from partiscan.omr.rhythm_solver import ORDER, _q
    return _q(dtype, dots, None) if dtype in ORDER else None


def fused(m) -> list[str]:
    """Tokens of a measure per attack time, all voices together: two voices written as chords
    or separately give the same result."""
    from fractions import Fraction
    import os
    realize = bool(os.environ.get("PS_CMP_APPOG"))
    by_t: dict = {}
    for v in m.voices():
        t = Fraction(0)
        pend = None
        for e in m.voice_events(v):
            if e.grace:
                # appoggiatura written out in full in some references: the grace note takes its written value
                # on the following note (comparison only)
                pend = e if (realize and not e.grace_slash and not e.is_rest) else None
                continue
            if pend is not None:
                gq = _q_of(pend.duration_type, pend.dots)
                if gq and gq >= e.quarters():
                    gq = e.quarters() / 2  # grace note written as long: half of the note
                if gq and gq < e.quarters():
                    by_t.setdefault(t, []).append(_Tok(pend, gq))
                    t += gq
                    by_t.setdefault(t, []).append(_Tok(e, e.quarters() - gq))
                    t += e.quarters() - gq
                    pend = None
                    continue
                pend = None
            trem = int(getattr(e, "tremolo", 0) or 0)
            if trem and not e.is_rest and not getattr(e, "tremolo_pair", "") and "--tremolos-bruts" not in sys.argv:
                # measured tremolo (slashed half note): written as repeated notes in the reference
                from fractions import Fraction as _F
                unit = _F(1, 2 ** (trem - 1)) / 1 * _F(1, 2)  # 1 stroke: eighths
                n_ = e.quarters() / unit
                if n_.denominator == 1 and 1 < n_ <= 32:
                    for _ in range(int(n_)):
                        by_t.setdefault(t, []).append(_Tok(e, unit))
                        t += unit
                    continue
            by_t.setdefault(t, []).append(e)
            t += e.quarters()
    out = []
    detail = "--silences-groupes" not in sys.argv
    run = None
    for t in sorted(by_t):
        evs = by_t[t]
        notes = [e for e in evs if not e.is_rest]
        if not notes and not detail and not any(e.measure_rest for e in evs):
            # consecutive rests counted together (quarter rest = two eighth rests)
            run = (run or 0) + min(e.quarters() for e in evs)
            continue
        if run is not None:
            out.append(f"{run}q:R")
            run = None
        if notes:
            dur = min(notes, key=lambda e: e.quarters())
            pitches = sorted({(n.pitch.diatonic(), n.pitch.alter) for e in notes for n in e.notes})
            d_ = f"{dur.duration_type}{'.' * dur.dots}{'t' if dur.tuplet else ''}"
            from partiscan.model import Pitch
            out.append(d_ + ":" + ",".join(f"{Pitch.from_diatonic(dd).step}{al:+d}{dd // 7}" for dd, al in pitches))
        else:
            out.append(tok(evs[0]))
    if run is not None:
        out.append(f"{run}q:R")
    return out


def kinds(a: str, b: str) -> str:
    """Nature of a difference between two tokens."""
    if a == "—":
        return "en trop"
    if b == "—":
        return "manquant"
    if ":" not in a or ":" not in b:
        return "pause de mesure"
    da, pa = a.split(":", 1)
    db, pb = b.split(":", 1)
    if da != db and pa == pb:
        return "durée"
    if da == db and pa != pb:
        if pa.count(",") != pb.count(","):
            return "accord"
        import re
        strip = lambda t: re.sub(r"[+-]\d(?=\d)", "", t)  # noqa: E731 — without the accidental
        if strip(pa) == strip(pb):
            return "altération"
        return "hauteur"
    return "durée+hauteur"


def part_key(name: str):
    entry, ton, nums = dic.match_instrument(name or "")
    return (entry["nom"] if entry else (name or "").lower()), tuple(nums or ())


def merge_divided_parts(ref, read):
    """Reference where two sections each have their own part ("Cor 1", "Cor 2") while the read
    full score writes them on a single staff ("Cor 1.2"): the parts of the reference are
    merged into one, the second section in voice 2 (then 3…), to compare staff to staff.
    Returns the new list of parts of the reference."""
    import copy
    ref = list(ref)
    for rp in read:
        inst, nums = part_key(rp.full_name())
        if len(nums) < 2:
            continue
        idx = [j for j, gp in enumerate(ref) if part_key(gp.full_name())[0] == inst
               and len(part_key(gp.full_name())[1]) == 1 and part_key(gp.full_name())[1][0] in nums]
        if len(idx) < 2:
            continue
        idx.sort(key=lambda j: part_key(ref[j].full_name())[1][0])
        base = copy.deepcopy(ref[idx[0]])
        base.name = rp.full_name()
        for k, j in enumerate(idx[1:], start=1):
            other = ref[j]
            for mi, m in enumerate(base.measures):
                if mi >= len(other.measures):
                    break
                top = max([e.voice or 1 for e in m.events] or [1])
                for e in other.measures[mi].events:
                    e2 = copy.deepcopy(e)
                    e2.voice = (e.voice or 1) + top
                    m.events.append(e2)
        ref = [base if j == idx[0] else gp for j, gp in enumerate(ref) if j not in idx[1:]]
    return ref


def match_parts(ref, read):
    """Reading ↔ reference matching: instrument name and content (pitches and rhythms of the
    first measures), best of both; --ordre: names then order."""
    def sig(p):
        return [t for m in p.measures[:40] for t in mtoks(m) if t != "MR"]
    use_content = "--ordre" not in sys.argv
    sr = [sig(p) for p in read] if use_content else None
    sf = [sig(p) for p in ref] if use_content else None
    cands = []
    for i, rp in enumerate(read):
        ki = part_key(rp.full_name())
        for j, gp in enumerate(ref):
            kj = part_key(gp.full_name())
            name = (2 if ki[0] == kj[0] else 0) + (1 if ki[1] and ki[1] == kj[1] else 0)
            c = 0.0
            if use_content and sr[i] and sf[j]:
                c = difflib.SequenceMatcher(None, sr[i], sf[j], autojunk=False).ratio()
            cands.append((name * 0.5 + (4.0 * c if use_content else 0) - abs(i - j) * 0.01, name, c, i, j))
    cands.sort(reverse=True)
    out, used = {}, set()
    for sc_, name, c, i, j in cands:
        if i in out or j in used:
            continue
        if name >= 1.5 or c >= 0.3:
            out[i] = j
            used.add(j)
    free = [j for j in range(len(ref)) if j not in used]
    for i in range(len(read)):
        if i not in out and free:
            out[i] = free.pop(0)
    return out


def _onsets(m):
    """{time: [note events]} of all voices (time in quarter notes)."""
    from fractions import Fraction
    out = {}
    for v in sorted({e.voice or 1 for e in m.events}):
        t_ = Fraction(0)
        for e in m.events:
            if (e.voice or 1) != v or e.grace:
                continue
            if not e.is_rest:
                out.setdefault(t_, []).append(e)
            t_ += e.quarters()
    return out


def tremolo_check(a_ms, b_ms, cnt):
    """Reference tremolos found again (same measure, same time, same number of strokes)."""
    for ma, mb in zip(a_ms, b_ms):
        A, B = _onsets(ma), _onsets(mb)
        for t_, ev in A.items():
            g = max((e.tremolo or 0) for e in ev)
            r = max([(e.tremolo or 0) for e in B.get(t_, [])] or [0])
            if g:
                cnt["attendus"] += 1
                cnt["justes"] += r == g
                cnt["barres fausses"] += bool(r) and r != g
            elif r:
                cnt["en trop"] += 1


def main():
    pdf, ref_path = sys.argv[1], sys.argv[2]
    verbose = "-v" in sys.argv
    pages = None
    if "--pages" in sys.argv:
        a, b = sys.argv[sys.argv.index("--pages") + 1].split("-")
        pages = (int(a), int(b))
    gt = load_musicxml(ref_path)
    if os.environ.get("TARGET_SPACE"):
        import partiscan.project as P_
        P_.TARGET_SPACE = float(os.environ["TARGET_SPACE"])
    if "--calibrage" in sys.argv:
        from partiscan import calibration
        calibration.ENABLED[0] = True
    t0 = time.time()
    if pdf.lower().endswith((".musicxml", ".xml", ".mxl")):  # output of another program (comparison)
        class _X:
            score = load_musicxml(pdf)
        pr, sel = _X(), []
    elif pdf.lower().endswith(".psproj"):  # project already read: no re-reading
        pr = Project.open(pdf)
        sel = list(pr.pages)
    else:
        pr = Project()
        if os.path.isdir(pdf):  # image folder (one per page, in name order)
            for f in sorted(os.listdir(pdf)):
                pr.import_file(os.path.join(pdf, f))
        else:
            pr.import_file(pdf)
        sel = [p for p in pr.pages if pages is None or pages[0] <= p.index + 1 <= pages[1]]
        lay = pr.detect_layout(sel)
        pr.set_layout(lay.kind, lay.specs if lay.kind == "score" else None, lay.staves)
        if "--progressif" in sys.argv:
            # like the background recognition: 1st page alone, then in batches
            from partiscan import parallel_read as PR_
            rest, first = list(sel), True
            while rest:
                n_ = 1 if first else max(1, PR_.n_workers(len(rest)))
                lot, rest, first = rest[:n_], rest[n_:], False
                if os.environ.get("PS_LOTS_ANCIEN"):
                    pr.read_pages(lot)
                    continue
                ns, idx, _w = pr.read_batch(lot)
                if ns is not None:
                    pr.merge_batch(ns, idx)
                    ck, _w2 = pr.homr_batch(idx)
                    pr.apply_homr(ck, idx)
        else:
            for w in pr.read_pages(sel):
                if "calibrage" in w:
                    print("  " + w)
        if "--save" in sys.argv:
            pr.save(sys.argv[sys.argv.index("--save") + 1])
    sc = pr.score
    dt = time.time() - t0
    print(f"Lecture : {len(sel)} pages en {dt:.0f} s ; {len(sc.parts)} parties (référence {len(gt.parts)}), "
          f"{len(sc.parts[0].measures) if sc.parts else 0} mesures ; {len(bad_timing(sc))} mesures fausses")
    if len(sc.parts) > 1:
        def _gs(s_):
            ix = {p.id: k for k, p in enumerate(s_.parts)}
            return [(ix[a], ix[b], g.symbol[:3], "|" if g.barline else "") for a, b, g in
                    ((g.first, g.last, g) for g in s_.staff_groups) if a in ix and b in ix]
        print(f"Groupes : {_gs(sc)} ; référence {_gs(gt)}")
    if "--pupitres" in sys.argv:
        n_before = len(gt.parts)
        gt.parts = merge_divided_parts(gt.parts, sc.parts)
        if len(gt.parts) != n_before:
            print(f"Référence : pupitres divisés fondus en voix ({n_before} → {len(gt.parts)} parties)")
    pairs = match_parts(gt.parts, sc.parts)
    # excerpt taken from the middle of the score: measure offset that best aligns the reading with the
    # reference (identical measures, all parts together)
    off = 0
    if ((pages is not None and pages[0] > 1) or "--decalage" in sys.argv) and "--sans-decalage" not in sys.argv:
        def mstr(m):
            return " ".join(tok(e) for e in m.events if not e.grace)
        n_ = len(sc.parts[0].measures) if sc.parts else 0
        lmax = max((len(g.measures) for g in gt.parts), default=0)
        read_ = {i: [mstr(m) for m in rp.measures] for i, rp in enumerate(sc.parts) if i in pairs}
        refs_ = {i: [mstr(m) for m in gt.parts[pairs[i]].measures] for i in read_}
        best = (-1, 0)
        for o in range(0, max(1, lmax - n_ + 1)):
            sc_ = 0
            for i, rr in read_.items():
                gg = refs_[i]
                sc_ += sum(1 for j, x in enumerate(rr) if o + j < len(gg) and gg[o + j] == x and "MR" not in x)
            if sc_ > best[0]:
                best = (sc_, o)
        off = best[1]
        print(f"Décalage : la lecture commence à la mesure {off + 1} de la référence")
    tot_err = tot = 0
    from collections import Counter
    kinds_all = Counter()
    trem = Counter()
    for i, rp in enumerate(sc.parts):
        gp = gt.parts[pairs[i]] if i in pairs else None
        e_ = part_key(rp.full_name())[0]
        if "--sans-perc" in sys.argv and (any(e_ == ins["nom"] for ins in dic.load()["instruments"]
                                              if ins.get("famille") == "Percussions")):
            continue
        if gp is None:
            print(f"  {rp.full_name():28s} : pas de partie de référence")
            continue
        n = len(rp.measures)
        a_ms = gp.measures[off:off + n]
        def keep(m, e):
            # rests of a 2nd voice (tacet section): often missing from the reference
            return not e.grace and not (e.is_rest and e.voice > 1)
        if "--fusion" in sys.argv:
            a = [t for m in a_ms for t in fused(m)]
            b = [t for m in rp.measures for t in fused(m)]
        else:
            a = [x for m in a_ms for x in mtoks(m, keep)]
            b = [x for m in rp.measures for x in mtoks(m, keep)]
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
        err = 0
        kc = Counter()
        for op, i1, i2, j1, j2 in sm.get_opcodes():
            if op == "equal":
                continue
            for k in range(max(i2 - i1, j2 - j1)):
                x = a[i1 + k] if i1 + k < i2 else "—"
                y = b[j1 + k] if j1 + k < j2 else "—"
                kc[kinds(x, y)] += 1
                err += 1
        # the reference is truncated to the read length (+3): missing measures at the end do not count
        tot += len(a)
        tot_err += err
        kinds_all.update(kc)
        tremolo_check(a_ms, rp.measures, trem)
        bt = len({t.measure_index for t in bad_timing(sc) if t.part_index == i})
        print(f"  {rp.full_name()[:28]:28s} ↔ {gp.full_name()[:24]:24s} mesures {n:3d}/{len(gp.measures):3d} "
              f"exact {1 - err / max(len(a), 1):6.1%}  fausses {bt:3d}  {dict(kc.most_common(3))}")
        if verbose and (not os.environ.get("PART") or os.environ["PART"] in rp.full_name()):
            am = [" ".join(mtoks(m, keep)) for m in a_ms]
            bm = [" ".join(mtoks(m, keep)) for m in rp.measures]
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=am, b=bm, autojunk=False).get_opcodes():
                if op == "equal":
                    continue
                for k in range(max(i2 - i1, j2 - j1)):
                    x = am[i1 + k] if i1 + k < i2 else "—"
                    y = bm[j1 + k] if j1 + k < j2 else "—"
                    m_ = rp.measures[j1 + k] if j1 + k < j2 else None
                    loc = f"p{m_.bbox.page + 1} x={m_.bbox.x} y={m_.bbox.y}" if m_ is not None and m_.bbox else ""
                    print(f"      m{a_ms[i1 + k].number if i1 + k < i2 else '?'} {loc}\n        attendu {x}\n        lu      {y}")
    print(f"Événements exacts : {1 - tot_err / max(tot, 1):.1%} ({tot_err} écarts sur {tot}) ; types : "
          f"{dict(kinds_all.most_common())}")
    if trem["attendus"] or trem["en trop"]:
        print(f"Trémolos : {trem['justes']}/{trem['attendus']} justes ; nombre de barres faux "
              f"{trem['barres fausses']} ; en trop {trem['en trop']}")
    pr.close()


if __name__ == "__main__":
    main()
