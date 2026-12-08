"""Evaluates the OMR engine on synthetic scores (PDF + JSON ground truth).

Usage: python tools/evaluate.py synth_folder [-v]
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.model import PageImage, Score  # noqa: E402
from partiscan.omr.engine import assemble, read_gray_page  # noqa: E402
from partiscan.omr.image import pdf_page_count, render_pdf_page  # noqa: E402
from partiscan.timing import bad_timing  # noqa: E402


def tokens(part, with_pitch=True, with_dur=True, boxes=None):
    out = []
    for m in part.measures:
        for e in m.events:
            if e.grace:
                continue  # grace notes: evaluated separately (_extras)
            if e.measure_rest:
                out.append("MR")
                if boxes is not None:
                    boxes.append(e.bbox)
                continue
            t = []
            if with_dur:
                t.append(f"{e.duration_type}{'.' * e.dots}{'t' if e.tuplet else ''}")
            if e.is_rest:
                t.append("R")
            elif with_pitch:
                t.append(",".join(f"{n.pitch.step}{n.pitch.alter:+d}{n.pitch.octave}"
                                  for n in sorted(e.notes, key=lambda n: n.pitch.diatonic())))
            else:
                t.append(f"N{len(e.notes)}")
            out.append("|".join(t))
            if boxes is not None:
                boxes.append(e.bbox)
        out.append("/")
        if boxes is not None:
            boxes.append(None)  # barline
    return out


def _ornaments(gp, rp, orn):
    """Trills and tremolos on the aligned notes (same pitch and same duration)."""
    import difflib
    ga = [e for m in gp.measures for e in m.events if not e.is_rest]
    ra = [e for m in rp.measures for e in m.events if not e.is_rest]

    def key(e):
        return (e.duration_type, tuple(sorted((n.pitch.step, n.pitch.octave) for n in e.notes)))
    sm = difflib.SequenceMatcher(a=[key(e) for e in ga], b=[key(e) for e in ra], autojunk=False)
    for blk in sm.get_matching_blocks():
        for i in range(blk.size):
            g, r = ga[blk.a + i], ra[blk.b + i]
            for k, gv, rv in (("trill", g.trill, r.trill), ("short_trill", g.short_trill, r.short_trill),
                              ("tremolo", g.tremolo, r.tremolo)):
                orn[k][0] += int(bool(gv) and gv == rv)
                orn[k][1] += int(bool(gv))
                orn[k][2] += int(bool(rv))


def _extras(gp, rp, ext):
    """Grace notes, special noteheads, glissandos and lyrics, on the aligned notes."""
    import difflib

    def mains(part):
        out = []
        for m in part.measures:
            graces = []
            for e in m.events:
                if e.grace:
                    graces.append(e)
                    continue
                if not e.is_rest:
                    out.append((e, graces))
                graces = []
        return out
    ga, ra = mains(gp), mains(rp)

    def key(e):
        return tuple(sorted((n.pitch.step, n.pitch.octave) for n in e.notes))
    sm = difflib.SequenceMatcher(a=[key(e) for e, _ in ga], b=[key(e) for e, _ in ra], autojunk=False)
    matched_g, matched_r = set(), set()
    for blk in sm.get_matching_blocks():
        for i in range(blk.size):
            (g, gg), (r, rg) = ga[blk.a + i], ra[blk.b + i]
            matched_g.add(blk.a + i)
            matched_r.add(blk.b + i)
            gk = sorted(n.pitch.diatonic() for x in gg for n in x.notes)
            rk = sorted(n.pitch.diatonic() for x in rg for n in x.notes)
            ok = sum((__import__("collections").Counter(gk) & __import__("collections").Counter(rk)).values())
            ext["grace"][0] += ok
            ext["grace"][1] += len(gk)
            ext["grace"][2] += len(rk)
            if gg and rg and len(gg) == len(rg):
                ext["grace_slash"][0] += sum(int(a.grace_slash == b.grace_slash) for a, b in zip(gg, rg))
                ext["grace_slash"][1] += len(gg)
                ext["grace_slash"][2] += len(rg)
            ext["head"][0] += int(bool(g.notehead) and g.notehead == r.notehead)
            ext["head"][1] += int(bool(g.notehead))
            ext["head"][2] += int(bool(r.notehead))
            ext["gliss"][0] += int(bool(g.gliss_start) and bool(r.gliss_start))
            ext["gliss"][1] += int(bool(g.gliss_start))
            ext["gliss"][2] += int(bool(r.gliss_start))
            gl = {ly.verse: ly for ly in g.lyrics}
            rl = {ly.verse: ly for ly in r.lyrics}
            for v, ly in gl.items():
                o = rl.get(v)
                ext["lyric"][0] += int(o is not None and o.text == ly.text)
                ext["lyric_syl"][0] += int(o is not None and o.text == ly.text and o.syllabic == ly.syllabic)
            ext["lyric"][1] += len(gl)
            ext["lyric"][2] += len(rl)
            ext["lyric_syl"][1] += len(gl)
            ext["lyric_syl"][2] += len(rl)
    for i, (g, gg) in enumerate(ga):
        if i not in matched_g:
            ext["grace"][1] += sum(len(x.notes) for x in gg)
            ext["head"][1] += int(bool(g.notehead))
            ext["gliss"][1] += int(bool(g.gliss_start))
            ext["lyric"][1] += len(g.lyrics)
            ext["lyric_syl"][1] += len(g.lyrics)
    for i, (r, rg) in enumerate(ra):
        if i not in matched_r:
            ext["grace"][2] += sum(len(x.notes) for x in rg)
            ext["head"][2] += int(bool(r.notehead))
            ext["gliss"][2] += int(bool(r.gliss_start))
            ext["lyric"][2] += len(r.lyrics)
            ext["lyric_syl"][2] += len(r.lyrics)


def edit_distance(a, b):
    n, m = len(a), len(b)
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        cur = [i] + [0] * m
        for j in range(1, m + 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
        prev = cur
    return prev[m]


def scanify(g, rng):
    """Simulates a scan: rotation, blur, noise, contrast, JPEG compression."""
    import cv2
    import numpy as np
    h, w = g.shape
    ang = rng.uniform(-1.5, 1.5)
    m = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    g = cv2.warpAffine(g, m, (w, h), borderValue=255)
    g = cv2.GaussianBlur(g, (3, 3), rng.uniform(0.4, 1.1)).astype(np.float32)
    g = 40 + g * rng.uniform(0.7, 0.85)
    g += np.random.default_rng(rng.randint(0, 999)).normal(0, rng.uniform(4, 12), g.shape)
    g = np.clip(g, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(60, 85)])
    return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)


SCAN = False


def read_pdf(path):
    import random
    import zlib
    rng = random.Random(zlib.crc32(os.path.basename(path).encode()))
    pages = []
    for i in range(pdf_page_count(path)):
        g = render_pdf_page(path, i, 300)
        if SCAN:
            g = scanify(g, rng)
        from partiscan.omr.text import page_text_spans
        spans = None if SCAN else page_text_spans(path, i, 300)
        pages.append(read_gray_page(g, PageImage(index=i, source=path, source_page=i), text_spans=spans))
    return assemble(pages)


def main():
    folder = sys.argv[1]
    verbose = "-v" in sys.argv
    global SCAN
    SCAN = "--scan" in sys.argv
    files = sorted(glob.glob(os.path.join(folder, "*.pdf")))
    tot = {"full": [0, 0], "pitch": [0, 0], "dur": [0, 0], "bars": [0, 0]}
    orn = {"trill": [0, 0, 0], "short_trill": [0, 0, 0], "tremolo": [0, 0, 0]}  # correct, expected, proposed
    ext = {k: [0, 0, 0] for k in ("grace", "grace_slash", "head", "gliss", "lyric", "lyric_syl", "repeat")}
    t0 = time.time()
    for f in files:
        gt = Score.from_dict(json.load(open(f[:-4] + ".json", encoding="utf-8")))
        sc, warns = read_pdf(f)
        line = [os.path.basename(f), f"parties {len(sc.parts)}/{len(gt.parts)}"]
        for k, gp in enumerate(gt.parts):
            if k >= len(sc.parts):
                continue
            rp = sc.parts[k]
            for key, kw in (("full", {}), ("pitch", {"with_dur": False}), ("dur", {"with_pitch": False})):
                a, b = tokens(gp, **kw), tokens(rp, **kw)
                ed = edit_distance(a, b)
                tot[key][0] += ed
                tot[key][1] += len(a)
            _ornaments(gp, rp, orn)
            _extras(gp, rp, ext)
            if len(gp.measures) == len(rp.measures):
                for ma, mb in zip(gp.measures, rp.measures):
                    ext["repeat"][0] += int(bool(ma.repeat_bars) and ma.repeat_bars == mb.repeat_bars)
                    ext["repeat"][1] += int(bool(ma.repeat_bars))
                    ext["repeat"][2] += int(bool(mb.repeat_bars))
            tot["bars"][0] += abs(len(gp.measures) - len(rp.measures))
            tot["bars"][1] += len(gp.measures)
            line.append(f"m {len(rp.measures)}/{len(gp.measures)}")
        bt = bad_timing(sc)
        line.append(f"bad timing {len(bt)}")
        print("  ".join(line))
        if verbose:
            for k, gp in enumerate(gt.parts[: len(sc.parts)]):
                bx = []
                a, b = tokens(gp), tokens(sc.parts[k], boxes=bx)
                import difflib
                for op in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
                    if op[0] != "equal":
                        where = [f"p{x.page}:{x.x},{x.y}" for x in bx[op[3]:op[4]] if x is not None][:2]
                        print("   ", op[0], a[op[1]:op[2]], "->", b[op[3]:op[4]], " ".join(where))
            for w in warns:
                print("   !", w)
    for k, (e, n) in tot.items():
        print(f"{k:6s} exactitude {1 - e / max(n, 1):.3f}  ({e} erreurs / {n})")
    for k, (ok, exp, got) in list(orn.items()) + list(ext.items()):
        if exp or got:
            print(f"{k:8s} rappel {ok / max(exp, 1):.3f}  précision {ok / max(got, 1):.3f}  ({ok} justes, "
                  f"{exp} attendus, {got} trouvés)")
    print(f"{(time.time() - t0) / max(len(files), 1):.2f} s par fichier")


if __name__ == "__main__":
    main()
