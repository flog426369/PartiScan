"""Training data derived from scores corrected in PartiScan.

Input: folder of .psproj projects set aside by "Export for training" (page images +
corrected score). For each page, the tool re-reads the image and compares measure by
measure (corrected measures keep their position on the image):

- measure read exactly like the correction: heads, stems, beams… found by the reading are
  used as labels (like tools/nn/scan_labels.py);
- corrected measure: each note of the correction is searched for on the image — pitch →
  staff line, time in the measure → horizontal position (from the well-read notes of the
  measure) — and the head found is labelled with the right note value (quarter, half,
  whole). These are the cases the reading misses: the useful examples.

Measures whose rhythm is still wrong in the correction are ignored.

Usage: python tools/nn/correction_labels.py psproj_folder output_folder
"""
from __future__ import annotations

import copy
import glob
import os
import sys
from fractions import Fraction

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from scan_labels import C, IGN, label_reader, strips  # noqa: E402


def onsets(m):
    """[(time, diatonic step, duration, note, event)] per voice (time in quarter notes)."""
    out = []
    for v in sorted({e.voice or 1 for e in m.events}):
        t = Fraction(0)
        for e in m.events:
            if (e.voice or 1) != v or e.grace:
                continue
            if not e.is_rest:
                for n in e.notes:
                    out.append((t, n.pitch.diatonic(), e.duration_type, n, e))
            t += e.quarters()
    return out


def head_class(dur):
    return C["whole_head"] if dur in ("whole", "breve") else C["half_head"] if dur == "half" else C["black_head"]


def overlap(a, b):
    """Horizontal overlap of two measure boxes (same page, same staff)."""
    if a is None or b is None or a.page != b.page or abs((a.y + a.h / 2) - (b.y + b.h / 2)) > max(a.h, b.h) / 2:
        return 0.0
    lo, hi = max(a.x, b.x), min(a.x + a.w, b.x + b.w)
    return max(0.0, hi - lo) / max(1.0, min(a.w, b.w))


def find_head(r, xg, yg, filled, win):
    """Most plausible head near (xg, yg) (page coordinates): local box or None."""
    d = r.d
    B = r.B > 0
    R = r.R > 0
    H, W = B.shape
    xc, yc = xg - r.x_lo, yg - r.y_lo
    hw, hh = 0.62 * d, 0.45 * d
    yy, xx = np.mgrid[-int(hh):int(hh) + 1, -int(hw):int(hw) + 1]
    ell = (xx / hw) ** 2 + (yy / hh) ** 2 <= 1.0
    inner = (xx / (hw * 0.55)) ** 2 + (yy / (hh * 0.45)) ** 2 <= 1.0
    ring = ell & ~inner
    best = None
    for dy in (-1, 0, 1):
        for x in range(int(xc - win), int(xc + win) + 1):
            y = int(round(yc)) + dy
            y0, x0 = y - int(hh), x - int(hw)
            if y0 < 0 or x0 < 0 or y0 + ell.shape[0] > H or x0 + ell.shape[1] > W:
                continue
            sub = R[y0:y0 + ell.shape[0], x0:x0 + ell.shape[1]] | B[y0:y0 + ell.shape[0], x0:x0 + ell.shape[1]]
            if filled:
                s = sub[ell].mean()
            else:
                s = sub[ring].mean() - 0.8 * R[y0:y0 + ell.shape[0], x0:x0 + ell.shape[1]][inner].mean()
            s -= 0.15 * abs(x - xc) / max(win, 1)
            if best is None or s > best[0]:
                best = (s, x, y)
    if best is None:
        return None
    s, x, y = best
    if (filled and s < 0.72) or (not filled and s < 0.45):
        return None
    return (x - hw, y - hh, x + hw, y + hh)


def process(path, out_dir):
    from partiscan.omr import recognize as RC
    from partiscan.project import Project
    from partiscan.timing import bad_timing
    pr = Project.open(path)
    gt = copy.deepcopy(pr.score)
    bad = {(i.part_index, i.measure_index) for i in bad_timing(gt)}
    keep = []
    orig = RC.StaffReader.analyse_structure

    def hook(self, *a, **k):
        res = orig(self, *a, **k)
        keep.append(self)
        return res
    specs = pr.current_specs()
    pr.set_layout(gt.kind or "part", specs if gt.kind == "score" else None, gt.staves_per_system)
    from scan_labels import rhythm_tokens
    from compare_score import mtoks
    base = os.path.splitext(os.path.basename(path))[0][:50]
    n_ok = n_fix = n_heads = n_strips = 0
    for page in list(gt.pages):
        keep.clear()
        RC.StaffReader.analyse_structure = hook
        try:
            pr.read_pages([page])
        finally:
            RC.StaffReader.analyse_structure = orig
        res = label_page(pr.score, gt, bad, keep, page.index, mtoks, rhythm_tokens)
        n_ok += res[0]
        n_fix += res[1]
        n_heads += res[2]
        items = res[3]
        keep.clear()
        if items:
            arrays = {}
            for k, (im, lb) in enumerate(items):
                arrays[f"img{k}"] = im
                arrays[f"lab{k}"] = lb
            n_strips += len(items)
            np.savez_compressed(os.path.join(out_dir, f"{base}_p{page.index + 1:03d}.npz"),
                                font=np.array("correction"), **arrays)
    pr.close()
    return n_ok, n_fix, n_heads, n_strips


def label_page(sc, gt, bad, keep, page_index, mtoks, rhythm_tokens):
    def reader_for(b):
        best = None
        for r in keep:
            if r.page != b.page:
                continue
            top = float(r.staff.top(b.x + b.w / 2))
            dist = abs(top + 2 * r.d - (b.y + b.h / 2))
            if best is None or dist < best[0]:
                best = (dist, r)
        return best[1] if best and best[0] < 3 * best[1].d else None

    # read measures matching each corrected measure (same position on the image)
    read_ms = [(m, m.bbox) for p in sc.parts for m in p.measures if m.bbox is not None and m.bbox.page == page_index]
    per_reader: dict = {}
    n_ok = n_fix = n_heads = 0
    for pi, part in enumerate(gt.parts):
        clef = None
        for mi, cm in enumerate(part.measures):
            clef = cm.clef or clef
            if cm.bbox is None or cm.bbox.page != page_index or (pi, mi) in bad or not cm.events:
                continue
            cand = max(read_ms, key=lambda z: overlap(cm.bbox, z[1]), default=None)
            if cand is None or overlap(cm.bbox, cand[1]) < 0.6:
                continue
            rm = cand[0]
            r = reader_for(cm.bbox)
            if r is None:
                continue
            slot = per_reader.setdefault(id(r), (r, [], []))
            if tuple(mtoks(rm)) == tuple(mtoks(cm)) and rhythm_tokens(rm) == rhythm_tokens(cm):
                slot[1].append((cm.bbox.x - r.x_lo, cm.bbox.x + cm.bbox.w - r.x_lo))
                n_ok += 1
                continue
            if clef is None:
                continue
            # corrected measure: search each note on the image
            got = onsets(rm)
            want = onsets(cm)
            anchors = []
            for t, dia, dur, n, e in want:
                for t2, dia2, _, n2, _ in got:
                    if t2 == t and dia2 == dia and n2.bbox is not None:
                        anchors.append((float(t), n2.bbox.x + n2.bbox.w / 2))
                        break
            exp = float(sum((e.quarters() for e in cm.events if (e.voice or 1) == 1 and not e.grace), Fraction(0)))
            d = r.d
            pts = sorted(set(anchors))
            if not any(a[0] == 0 for a in pts):
                pts = [(0.0, cm.bbox.x + 1.3 * d)] + pts
            pts.append((max(exp, pts[-1][0] + 0.01), cm.bbox.x + cm.bbox.w - 0.6 * d))
            ts, xs = zip(*pts)
            fixed = False
            for t, dia, dur, n, e in want:
                if getattr(e, "cue", False) or getattr(n, "small", False):
                    continue
                xg = float(np.interp(float(t), ts, xs))
                pos = dia - clef.bottom_line_diatonic()
                yg = float(r.staff.pos_to_y(pos, xg))
                exact = any(a[0] == float(t) for a in anchors)
                win = 0.5 * d if exact else max(1.0 * d, min(2.5 * d, 0.35 * (cm.bbox.w / max(1, len(want)))))
                box = find_head(r, xg, yg, dur not in ("half", "whole", "breve"), win)
                if box is None:
                    if os.environ.get("PS_DBGCORR"):
                        print("MANQUE", r.page, round(xg), round(yg), dur, n.pitch.step + str(n.pitch.octave),
                              round(win / d, 1), len(anchors), flush=True)
                    continue
                slot[2].append((box, head_class(dur)))
                if os.environ.get("PS_DBGCORR"):
                    print("TETE", r.page, round(r.gx((box[0] + box[2]) / 2)), round(r.gy((box[1] + box[3]) / 2)),
                          round(xg), round(yg), dur, n.pitch.step + str(n.pitch.octave), "exact" if exact else "", flush=True)
                n_heads += 1
                fixed = True
            n_fix += fixed
    items = []
    for r, cols, heads in per_reader.values():
        if not cols and not heads:
            continue
        L = label_reader(r, cols) if cols else None
        if L is None:
            L = np.full(r.B.shape, IGN, np.uint8)
        B = r.B > 0
        R = r.R > 0
        d = r.d
        for (x0, y0, x1, y1), cls in heads:
            a0, a1 = max(0, int(y0 - 0.2 * d)), min(L.shape[0], int(y1 + 0.2 * d) + 1)
            b0, b1 = max(0, int(x0 - 0.2 * d)), min(L.shape[1], int(x1 + 0.2 * d) + 1)
            reg = L[a0:a1, b0:b1]
            bb, rr = B[a0:a1, b0:b1], R[a0:a1, b0:b1]
            reg[~bb | (bb & ~rr)] = C["background"]
            reg[rr] = IGN  # ink around it: stem, accidental… unknown
            yy, xx = np.mgrid[a0:a1, b0:b1]
            cx, cy, hw, hh = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
            ell = ((xx - cx) / hw) ** 2 + ((yy - cy) / hh) ** 2 <= 1.05
            reg[ell & bb] = cls
        items.extend(strips(r, L))
    return n_ok, n_fix, n_heads, items


def main():
    src, out_dir = sys.argv[1], sys.argv[2]
    os.environ.setdefault("PS_WORKERS", "1")
    os.environ.setdefault("PS_NOPARALLEL", "1")
    os.makedirs(out_dir, exist_ok=True)
    files = sorted(glob.glob(os.path.join(src, "*.psproj")))
    if not files:
        print(f"aucun projet dans {src}", flush=True)
        return
    tot = [0, 0, 0, 0]
    for f in files:
        try:
            res = process(f, out_dir)
        except Exception as ex:  # noqa: BLE001
            print(f"{os.path.basename(f)} : erreur {type(ex).__name__} : {ex}", flush=True)
            continue
        tot = [a + b for a, b in zip(tot, res)]
        print(f"{os.path.basename(f)} : {res[0]} mesures justes, {res[1]} mesures corrigées "
              f"({res[2]} têtes retrouvées), {res[3]} bandes", flush=True)
    print(f"terminé : {tot[0]} mesures justes, {tot[1]} corrigées, {tot[2]} têtes retrouvées, {tot[3]} bandes",
          flush=True)


if __name__ == "__main__":
    main()
