"""Compares the reading of a PDF with a reference MusicXML (Dorico, Sibelius… export) and
lists the differences measure by measure, with their position on the page.

Usage: python tools/compare_xml.py score.pdf reference.musicxml [--images folder]
"""
from __future__ import annotations

import difflib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.musicxml_import import load_musicxml  # noqa: E402
from partiscan.project import Project  # noqa: E402
from partiscan.timing import bad_timing  # noqa: E402


def event_token(e) -> str:
    if e.measure_rest:
        return "MR"
    dur = f"{e.duration_type}{'.' * e.dots}{'(3)' if e.tuplet else ''}"
    if e.is_rest:
        return dur + ":R"
    return dur + ":" + ",".join(f"{n.pitch.step}{'#' * max(0, n.pitch.alter)}{'b' * max(0, -n.pitch.alter)}"
                                f"{n.pitch.octave}" for n in sorted(e.notes, key=lambda n: n.pitch.diatonic()))


def measure_tokens(part):
    return [" ".join(event_token(e) for e in m.events if not e.grace) for m in part.measures]


def main():
    pdf, ref = sys.argv[1], sys.argv[2]
    img_dir = sys.argv[sys.argv.index("--images") + 1] if "--images" in sys.argv else None
    gt = load_musicxml(ref)
    pr = Project()
    pr.import_file(pdf)
    pr.read_pages(pr.pages)
    sc = pr.score
    print(f"Référence : {len(gt.parts)} partie(s), {len(gt.parts[0].measures)} mesures")
    print(f"Lecture   : {len(sc.parts)} partie(s), {len(sc.parts[0].measures)} mesures, "
          f"{len(bad_timing(sc))} mesures au rythme incorrect")
    n_err = n_tot = 0
    for k, gp in enumerate(gt.parts[: len(sc.parts)]):
        a, b = measure_tokens(gp), measure_tokens(sc.parts[k])
        rm = sc.parts[k].measures
        ev_a = [t for m in a for t in m.split()]
        ev_b = [t for m in b for t in m.split()]
        sm = difflib.SequenceMatcher(a=ev_a, b=ev_b, autojunk=False)
        n_tot += len(ev_a)
        n_err += sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal")
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
            if op == "equal":
                continue
            for d in range(max(i2 - i1, j2 - j1)):
                ga = a[i1 + d] if i1 + d < i2 else "—"
                rb = b[j1 + d] if j1 + d < j2 else "—"
                loc = ""
                if j1 + d < j2 and rm[j1 + d].bbox:
                    bb = rm[j1 + d].bbox
                    loc = f"(page {bb.page + 1}, x={bb.x}, y={bb.y})"
                num = gp.measures[i1 + d].number if i1 + d < i2 else "?"
                print(f"\nMesure {num} {loc}\n  attendu : {ga}\n  lu      : {rb}")
                if img_dir and loc:
                    _crop(pr, rm[j1 + d].bbox, os.path.join(img_dir, f"m{num}.png"))
    print(f"\nÉvénements exacts : {1 - n_err / max(n_tot, 1):.1%} ({n_err} écarts sur {n_tot})")
    for k, gp in enumerate(gt.parts[: len(sc.parts)]):
        curve_report(gp, sc.parts[k])
        direction_report(gp, sc.parts[k])
    pr.close()


def _dir_key(dr):
    if dr.kind == "wedge":
        return ("soufflet", dr.value)
    if dr.kind == "dynamic":
        return ("nuance", dr.value)
    return ("texte", dr.value.lower().rstrip("."))


def direction_report(gp, rp):
    """Compares, measure by measure, dynamics, hairpins, texts and fermatas."""
    from collections import Counter
    stats: dict = {}
    errs = []
    for ma, mb in zip(gp.measures, rp.measures):
        ca = Counter(_dir_key(d) for d in ma.directions)
        cb = Counter(_dir_key(d) for d in mb.directions)
        ca.update(("point d'orgue", "") for e in ma.events if e.fermata)
        cb.update(("point d'orgue", "") for e in mb.events if e.fermata)
        for k in set(ca) | set(cb):
            st = stats.setdefault(k[0], [0, 0, 0])
            st[0] += min(ca[k], cb[k])
            st[1] += max(0, ca[k] - cb[k])
            st[2] += max(0, cb[k] - ca[k])
            if ca[k] != cb[k]:
                errs.append(f"m{ma.number} {k[0]} « {k[1]} » : attendu {ca[k]}, lu {cb[k]}")
    print("\nIndications (par mesure) :")
    for key, (ok, miss, extra) in sorted(stats.items()):
        print(f"  {key:16s} : {ok}/{ok + miss} trouvées, {extra} en trop")
    for e in errs[:40]:
        print("   ", e)


def curve_report(gp, rp):
    """Compares slurs and ties on the matched notes."""
    def flat(part):
        out = []
        for m in part.measures:
            for e in m.events:
                if not e.grace:
                    out.append((m.number, e))
        return out
    a, b = flat(gp), flat(rp)
    ta = [event_token(e) for _, e in a]
    tb = [event_token(e) for _, e in b]
    stats = {k: [0, 0, 0] for k in ("début de phrasé", "fin de phrasé", "prolongation")}  # ok, missing, extra
    errs = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=ta, b=tb, autojunk=False).get_opcodes():
        if op != "equal":
            continue
        for i, j in zip(range(i1, i2), range(j1, j2)):
            num, ea = a[i]
            _, eb = b[j]
            for key, va, vb in (("début de phrasé", ea.slur_start, eb.slur_start),
                                ("fin de phrasé", ea.slur_stop, eb.slur_stop),
                                ("prolongation", sum(n.tie_start for n in ea.notes),
                                 sum(n.tie_start for n in eb.notes))):
                stats[key][0] += min(va, vb)
                stats[key][1] += max(0, va - vb)
                stats[key][2] += max(0, vb - va)
                if va != vb:
                    errs.append(f"m{num} {event_token(ea)} : {key} attendu {va}, lu {vb}")
    print("\nLiaisons (sur les notes bien lues) :")
    for key, (ok, miss, extra) in stats.items():
        tot = ok + miss
        print(f"  {key:16s} : {ok}/{tot} trouvées, {extra} en trop")
    for e in errs[:40]:
        print("   ", e)


def _crop(pr, bb, path):
    from partiscan.omr.image import save_png
    os.makedirs(os.path.dirname(path), exist_ok=True)
    g = pr.load_page_gray(pr.pages[bb.page])
    y0, y1 = max(0, bb.y - bb.h // 2), min(g.shape[0], bb.y + bb.h + bb.h // 2)
    x0, x1 = max(0, bb.x - 20), min(g.shape[1], bb.x + bb.w + 20)
    save_png(path, g[y0:y1, x0:x1])


if __name__ == "__main__":
    main()
