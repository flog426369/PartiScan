"""Diagnosis of missing notes: at which recognition stage are they lost?

Usage: python tools/diag_missing.py score.pdf reference.musicxml --pages 1-6

For each measure where the reading has fewer notes than the reference, we look at what the
staff reader had found at that spot:
- heads without a stem (head seen, but no stem attached → note rejected);
- heads discarded as a beam end / tremolo stroke ("stroke");
- stems without a head (stem seen, head not seen);
- chords in the reading where the reference has successive notes;
- none of these: the head was not seen at all (or the note was removed afterwards).
"""
from __future__ import annotations

import difflib
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["PS_NOPARALLEL"] = "1"  # the reader is instrumented in this process

from compare_score import match_parts, tok  # noqa: E402
import partiscan.omr.recognize as RC  # noqa: E402
from partiscan.musicxml_import import load_musicxml  # noqa: E402
from partiscan.project import Project  # noqa: E402

TRACE: list = []  # (page, x0, x1, y0, y1, infos)


def _patch():
    orig = RC.StaffReader.assemble

    def asm(self):
        heads = []
        for h in self.heads:
            heads.append((self.gx(h.cx), self.gy(h.cy), h.stem, bool(getattr(h, "stroke", False)), h.filled))
        stems = [(self.gx(s.x), self.gy(s.y0), self.gy(s.y1), len(s.heads)) for s in self.stems]
        xm = (self.staff.x0 + self.staff.x1) / 2
        TRACE.append((self.page, float(self.staff.top(xm)), float(self.staff.bottom(xm)), self.d, heads, stems))
        return orig(self)
    RC.StaffReader.assemble = asm


def main():
    pdf, ref = sys.argv[1], sys.argv[2]
    pages = None
    if "--pages" in sys.argv:
        a, b = sys.argv[sys.argv.index("--pages") + 1].split("-")
        pages = (int(a), int(b))
    _patch()
    gt = load_musicxml(ref)
    pr = Project()
    pr.import_file(pdf)
    sel = [p for p in pr.pages if pages is None or pages[0] <= p.index + 1 <= pages[1]]
    lay = pr.detect_layout(sel)
    pr.set_layout(lay.kind, lay.specs if lay.kind == "score" else None, lay.staves)
    pr.read_pages(sel)
    sc = pr.score
    pairs = match_parts(gt.parts, sc.parts)
    cat = Counter()
    total = 0
    examples = {}
    for i, rp in enumerate(sc.parts):
        if i not in pairs:
            continue
        gp = gt.parts[pairs[i]]
        n = len(rp.measures)
        am = [" ".join(tok(e) for e in m.events if not e.grace) for m in gp.measures[:n + 3]]
        bm = [" ".join(tok(e) for e in m.events if not e.grace) for m in rp.measures]
        pairs_m = []
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=am, b=bm, autojunk=False).get_opcodes():
            if op == "replace":
                pairs_m += list(zip(range(i1, i2), range(j1, j2)))
        for gi, mi in pairs_m:
            mr, mg = rp.measures[mi], gp.measures[gi]
            a = [tok(e) for e in mg.events if not e.grace and not e.is_rest]
            b = [tok(e) for e in mr.events if not e.grace and not e.is_rest]
            sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
            miss = 0
            for op, i1, i2, j1, j2 in sm.get_opcodes():
                if op == "delete":
                    miss += i2 - i1
                elif op == "replace" and (i2 - i1) > (j2 - j1):
                    miss += (i2 - i1) - (j2 - j1)
            if not miss or mr.bbox is None:
                continue
            total += miss
            bb = mr.bbox
            tr = [t for t in TRACE if t[0] == bb.page and t[1] - 6 * t[3] <= bb.y + bb.h / 2 <= t[2] + 6 * t[3]]
            tr = min(tr, key=lambda t: abs((t[1] + t[2]) / 2 - (bb.y + bb.h / 2))) if tr else None
            chords = sum(1 for e in mr.events if len(e.notes) >= 2) - sum(1 for e in mg.events if len(e.notes) >= 2)
            if tr is None:
                key = "portée introuvable"
            else:
                _, top, bot, d, heads, stems = tr
                inm = lambda x: bb.x <= x <= bb.x + bb.w  # noqa: E731
                orphan = [h for h in heads if inm(h[0]) and h[2] is None and not h[3] and h[4]]
                stroke = [h for h in heads if inm(h[0]) and h[3]]
                bare = [s for s in stems if inm(s[0]) and s[3] == 0 and s[2] - s[1] < 5.5 * d]
                if chords > 0:
                    key = "accord à la place de notes successives"
                elif orphan:
                    key = "tête vue sans hampe"
                elif stroke:
                    key = "tête écartée (bout de ligature / trémolo)"
                elif bare:
                    key = "hampe sans tête"
                else:
                    key = "tête non vue (ou note retirée ensuite)"
            cat[key] += miss
            examples.setdefault(key, []).append(f"{rp.full_name()} m{mr.number} p{bb.page + 1} x={bb.x} y={bb.y}")
    print(f"Notes manquantes : {total}")
    for k, v in cat.most_common():
        print(f"  {v:4d}  {k}")
        for ex in examples[k][:4]:
            print(f"          {ex}")


if __name__ == "__main__":
    main()
