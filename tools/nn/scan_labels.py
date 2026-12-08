"""Training data derived from real scans (e.g. IMSLP) and their MusicXML.

PartiScan reads the scan; each staff-measure whose read rhythm is that of a measure of the
reference (any part, or two parts merged into chords — sections grouped on one staff) is
taken as correct: its heads, stems, beams, flags, rests, accidentals, dots, clefs and
barlines found by PartiScan are used as labels. The rest of the page is ignored in
training (label 255).

Usage: python tools/nn/scan_labels.py scan.pdf mvt1.mxl+mvt2.mxl+… FIRST-LAST output_folder [--tranche 2]
  FIRST-LAST: pages of the movement in the PDF; the 1st measure of the first page is
  measure N+1 of the reference (0 by default, or searched with --decalage auto).
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from gen_data import ABOVE, BELOW, CLASSES  # noqa: E402

D_OUT = 10
IGN = 255
C = {k: i for i, k in enumerate(CLASSES)}


def rhythm_tokens(m):
    from compare_score import mtoks
    return tuple(x if (":" not in x or x.endswith(":R")) else x.split(":")[0] + ":" + str(x.count(",") + 1)
                 for x in mtoks(m))


def merge(a, b):
    if len(a) != len(b):
        return None
    out = []
    for x, y in zip(a, b):
        if x == y and (":" not in x or x.endswith(":R")):
            out.append(x)
            continue
        if ":" not in x or ":" not in y or x.endswith(":R") or y.endswith(":R"):
            return None
        dx, nx = x.split(":")
        dy, ny = y.split(":")
        if dx != dy:
            return None
        out.append(f"{dx}:{int(nx) + int(ny)}")
    return tuple(out)


def ref_sets(gt):
    n = max(len(p.measures) for p in gt.parts)
    sets = []
    for j in range(n):
        toks = [rhythm_tokens(p.measures[j]) for p in gt.parts if j < len(p.measures)]
        s = set(toks)
        for i in range(len(toks)):
            for k in range(i + 1, len(toks)):
                m = merge(toks[i], toks[k])
                if m:
                    s.add(m)
        sets.append(s)
    return sets


def verified(score, sets, offset):
    """{(page, id of the staff reader chosen later) …} → list (page, x0, x1, ycentre)."""
    out = []
    for p in score.parts:
        for j, m in enumerate(p.measures):
            if m.bbox is None or not m.events or offset + j >= len(sets):
                continue
            if rhythm_tokens(m) in sets[offset + j]:
                b = m.bbox
                out.append((b.page, b.x, b.x + b.w, b.y + b.h / 2))
    return out


def best_offset(score, sets):
    nm = max(len(p.measures) for p in score.parts)
    best = (-1, 0)
    for off in range(0, max(1, len(sets) - nm + 1)):
        n = 0
        for p in score.parts:
            for j, m in enumerate(p.measures[:16]):
                if off + j < len(sets) and m.events and not any(e.measure_rest for e in m.events) \
                        and rhythm_tokens(m) in sets[off + j]:
                    n += 1
        if n > best[0]:
            best = (n, off)
    return best[1]


def label_reader(r, cols):
    """Label map (shape of r.B): 255 outside the checked columns."""
    from partiscan.omr.recognize import ACCIDENTALS
    B = r.B > 0
    R = r.R > 0
    H, W = B.shape
    d = r.d
    L = np.full((H, W), IGN, np.uint8)
    mask = np.zeros(W, bool)
    for a, b in cols:
        mask[max(0, int(a - 0.6 * d)):min(W, int(b + 0.6 * d) + 1)] = True
    if not mask.any():
        return None
    lab = np.full((H, W), IGN, np.uint8)
    lab[~B] = C["background"]
    lab[B & ~R] = C["background"]  # staff lines (removed from R)

    def paint(y0, y1, x0, x1, cls, sel=None):
        y0, y1 = max(0, int(y0)), min(H, int(np.ceil(y1)))
        x0, x1 = max(0, int(x0)), min(W, int(np.ceil(x1)))
        if y1 <= y0 or x1 <= x0:
            return
        s = B[y0:y1, x0:x1] if sel is None else sel[y0:y1, x0:x1]
        lab[y0:y1, x0:x1][s] = cls

    # ledger lines: ink removed from R outside the lines, around the heads
    st = r.staff
    for c in r.comps:
        lb = c.label or ""
        cls = None
        if lb == "barline":
            cls = C["barline"]
        elif lb.startswith("clef"):
            cls = C["clef"]
        elif lb.startswith("rest") or lb == "multirest":
            cls = C["rest"]
        elif lb in ACCIDENTALS:
            cls = C["accidental"]
        elif lb == "dot":
            cls = C["dot"]
        if cls is None:
            continue
        sub = np.zeros((H, W), bool)
        y0, x0 = int(c.y), int(c.x)
        mh, mw = c.mask.shape
        sub[y0:y0 + mh, x0:x0 + mw] = c.mask > 0
        lab[sub & B] = cls
    for bx, bw in getattr(r, "barlines", []):
        xg = r.gx(bx)
        top = float(st.top(xg)) - r.y_lo
        bot = float(st.bottom(xg)) - r.y_lo
        paint(top - 0.2 * d, bot + 0.2 * d, bx - bw / 2 - 1, bx + bw / 2 + 2, C["barline"])
    stems = getattr(r, "stems", [])
    for s in stems:
        if not s.heads:
            continue
        hw = max(1.0, s.w / 2 + 0.5)
        paint(s.y0, s.y1 + 1, s.x - hw, s.x + hw + 1, C["stem"], R)
        fl = getattr(s, "_flag", 0)
        if fl and s.group < 0:
            if s.direction == "up":
                paint(s.y0, s.y0 + (1.2 + fl) * d, s.x + hw, s.x + 1.3 * d, C["flag"], R)
            else:
                paint(s.y1 - (1.2 + fl) * d, s.y1 + 1, s.x + hw, s.x + 1.3 * d, C["flag"], R)
    # beams: between two successive stems of the same group, near the ends
    groups: dict = {}
    for s in stems:
        if s.heads and s.group >= 0 and s.beams > 0:
            groups.setdefault(s.group, []).append(s)
    for g in groups.values():
        g.sort(key=lambda s: s.x)
        for a, b in zip(g, g[1:]):
            ya = a.y0 if a.direction == "up" else a.y1
            yb = b.y0 if b.direction == "up" else b.y1
            up = a.direction == "up"
            depth = (max(a.beams, b.beams) * 0.8 + 0.3) * d
            ylo = min(ya, yb) - (0.3 * d if up else depth)
            yhi = max(ya, yb) + (depth if up else 0.3 * d)
            x0, x1 = a.x + a.w / 2 + 1, b.x - b.w / 2
            sel = R & (lab == IGN)
            paint(ylo, yhi, x0, x1, C["beam"], sel)
    for h in getattr(r, "heads", []):
        if getattr(h, "small", False):
            continue
        if h.filled:
            cls = C["black_head"]
        elif h.stem is not None:
            cls = C["half_head"]
        else:
            cls = C["whole_head"]
        paint(h.y0, h.y1 + 1, h.x0, h.x1 + 1, cls, R)
        # ledger lines under / over the head outside the staff
        xg = r.gx(h.cx)
        top = float(st.top(xg)) - r.y_lo
        bot = float(st.bottom(xg)) - r.y_lo
        if h.cy < top - 0.6 * d or h.cy > bot + 0.6 * d:
            ya, yb = (h.cy - 0.6 * d, top - 0.3 * d) if h.cy < top else (bot + 0.3 * d, h.cy + 0.6 * d)
            sel = B & ~R & (lab != IGN)
            paint(ya, yb, h.x0 - 0.5 * d, h.x1 + 0.5 * d, C["ledger_line"], sel)
    # unexplained ink (slurs, texts, dynamics…): ignored
    L[:, mask] = lab[:, mask]
    return L


def strips(r, L):
    """Staff strip(s) in the gen_data format (D_OUT pixels per staff space)."""
    d = r.d
    xm = r.B.shape[1] / 2
    top = float(r.staff.top(r.gx(xm))) - r.y_lo
    y0 = int(round(top - ABOVE * d))
    h = int(round((4 + ABOVE + BELOW) * d))
    Hb, Wb = r.B.shape
    img = np.full((h, Wb), 255, np.uint8)
    lab = np.full((h, Wb), IGN, np.uint8)
    a, b = max(0, y0), min(Hb, y0 + h)
    if b <= a:
        return []
    img[a - y0:b - y0] = np.where(r.B[a:b] > 0, 0, 255)
    lab[a - y0:b - y0] = L[a:b]
    cols = (lab != IGN).any(axis=0)
    out = []
    xs = np.nonzero(cols)[0]
    if not len(xs):
        return out
    runs = np.split(xs, np.nonzero(np.diff(xs) > 2 * d)[0] + 1)
    s = D_OUT / d
    oh = int(round((4 + ABOVE + BELOW) * D_OUT))
    for run in runs:
        xa, xb = max(0, int(run[0] - 1.5 * d)), min(Wb, int(run[-1] + 1.5 * d))
        if (xb - xa) * s < 64:
            continue
        ow = int(round((xb - xa) * s))
        im = cv2.resize(img[:, xa:xb], (ow, oh), interpolation=cv2.INTER_AREA)
        lb = cv2.resize(lab[:, xa:xb], (ow, oh), interpolation=cv2.INTER_NEAREST)
        out.append((im, lb))
    return out


def run_chunk(pdf, pages, refs, out_dir, min_match=4, cont=None):
    from partiscan.omr import recognize as RC
    from partiscan.project import Project
    keep = []
    orig = RC.StaffReader.analyse_structure

    def hook(self, *a_, **k_):
        res = orig(self, *a_, **k_)
        keep.append(self)
        return res
    RC.StaffReader.analyse_structure = hook
    try:
        pr = Project()
        pr.import_file(pdf)
        sel = [p for p in pr.pages if p.index + 1 in pages]
        lay = pr.detect_layout(sel)
        pr.set_layout(lay.kind, lay.specs if lay.kind == "score" else None, lay.staves)
        list(pr.read_pages(sel))
        sc = pr.score
    finally:
        RC.StaffReader.analyse_structure = orig
    if not sc.parts:
        return 0, 0, None
    # movement (reference) and measure offset that best explain the reading
    best = None
    for name, sets in refs:
        off = best_offset(sc, sets)
        n = sum(1 for (_, _, _, _) in verified(sc, sets, off))
        if best is None or n > best[0]:
            best = (n, name, sets, off)
    # continuation of the piece: the movement and the measure where the previous slice stopped, unless the
    # reading clearly contradicts it (start of a new movement)
    if cont is not None:
        cname, coff = cont
        csets = dict(refs).get(cname)
        if csets is not None:
            names = [nm_ for nm_, _ in refs]
            nxt = names.index(cname) + 1
            # otherwise: start of the next movement (never a movement already passed)
            cands = [(cname, csets, coff)] + ([(refs[nxt][0], refs[nxt][1], 0)] if nxt < len(refs) else [])
            scored = [(sum(1 for _ in verified(sc, s_, o_)), nm_, s_, o_) for nm_, s_, o_ in cands if o_ < len(s_)]
            if scored:
                sc0 = scored[0]
                alt = max(scored[1:], default=None, key=lambda z: z[0])
                if alt is not None and alt[0] > 1.5 * sc0[0] + 4:
                    best = alt
                else:
                    best = sc0
    n, name, sets, off = best
    if n < min_match:
        return 0, 0, (name, off + max(len(p.measures) for p in sc.parts), None)
    ver = verified(sc, sets, off)
    base = os.path.splitext(os.path.basename(pdf))[0][:40]
    n_strips = n_meas = 0
    by_page: dict = {}
    for r in keep:
        by_page.setdefault(r.page, []).append(r)
    for pg, rs in by_page.items():
        arrays = {}
        for r in rs:
            yc0, yc1 = r.y_lo, r.y_lo + r.B.shape[0]
            top = float(r.staff.top(r.gx(r.B.shape[1] / 2)))
            cols = []
            for (p_, x0, x1, yc) in ver:
                if p_ != pg or not (yc0 <= yc <= yc1):
                    continue
                # the staff closest to the centre of the measure
                if min(abs(float(o.staff.top(o.gx(o.B.shape[1] / 2))) + 2 * o.d - yc) for o in rs) < \
                        abs(top + 2 * r.d - yc) - 1:
                    continue
                cols.append((x0 - r.x_lo, x1 - r.x_lo))
            if not cols:
                continue
            L = label_reader(r, cols)
            if L is None:
                continue
            n_meas += len(cols)
            for im, lb in strips(r, L):
                k = len(arrays) // 2
                arrays[f"img{k}"] = im
                arrays[f"lab{k}"] = lb
                n_strips += 1
        if arrays:
            np.savez_compressed(os.path.join(out_dir, f"{base}_p{pg + 1:03d}.npz"), font=np.array("scan"), **arrays)
    return n_meas, n_strips, (name, off + max(len(p.measures) for p in sc.parts), off)


def main():
    pdf, ref, rng_, out_dir = sys.argv[1:5]
    a, b = map(int, rng_.split("-"))
    step = int(sys.argv[sys.argv.index("--tranche") + 1]) if "--tranche" in sys.argv else 2
    os.environ.setdefault("PS_WORKERS", "1")
    from partiscan.musicxml_import import load_musicxml
    refs = [(f, ref_sets(load_musicxml(f))) for f in ref.split("+")]
    os.makedirs(out_dir, exist_ok=True)
    tot_m = tot_s = 0
    cont = (refs[0][0], 0) if a == 1 else None
    if "--reprise" in sys.argv:  # --reprise <movement no.> <measure>: alignment of the 1st slice
        k = sys.argv.index("--reprise")
        cont = (refs[int(sys.argv[k + 1]) - 1][0], int(sys.argv[k + 2]) - 1)
    for p0 in range(a, b + 1, step):
        pages = set(range(p0, min(b, p0 + step - 1) + 1))
        if all(os.path.exists(os.path.join(out_dir, f"{os.path.splitext(os.path.basename(pdf))[0][:40]}_p{p:03d}.npz"))
               for p in pages):
            continue
        try:
            nm, ns, which = run_chunk(pdf, pages, refs, out_dir, cont=cont)
        except Exception as ex:  # noqa: BLE001
            print(f"pages {min(pages)}-{max(pages)} : erreur {type(ex).__name__} {ex}", flush=True)
            cont = None
            continue
        tot_m += nm
        tot_s += ns
        cont = (which[0], which[1]) if which else None
        info = f"{os.path.basename(which[0])} mesure {which[2] + 1}" if which and which[2] is not None else "—"
        print(f"pages {min(pages)}-{max(pages)} : {info} ; {nm} portées-mesures, {ns} bandes", flush=True)
    print(f"terminé : {tot_m} portées-mesures vérifiées, {tot_s} bandes", flush=True)


if __name__ == "__main__":
    main()
