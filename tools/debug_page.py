"""Annotated image of what the engine detects on a page.
Usage: python tools/debug_page.py file.pdf page output.png [y0 y1]"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.omr.image import binarize_page, prepare, render_pdf_page  # noqa: E402
from partiscan.quality import pdf_page_is_digital  # noqa: E402
from partiscan.omr.recognize import StaffReader  # noqa: E402
from partiscan.omr.staves import detect_staves, remove_staff_lines  # noqa: E402


def main():
    path, page, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    if path.lower().endswith(".pdf"):
        g = render_pdf_page(path, page, int(__import__("os").environ.get("DPI", "300")))
    else:
        from partiscan.omr.image import load_image
        g = load_image(path)
    if "--scan" in sys.argv:
        import random
        import zlib
        sys.argv.remove("--scan")
        from evaluate import scanify
        g = scanify(g, random.Random(zlib.crc32(os.path.basename(path).encode())))
    g, b, _ = prepare(g)
    digital = path.lower().endswith(".pdf") and pdf_page_is_digital(path, page) and "--scan" not in sys.argv
    if not digital:
        b = binarize_page(g, False)
    ps = detect_staves(b)
    r = remove_staff_lines(b, ps.staves)
    from partiscan.omr.recognize import remove_frames
    remove_frames(b, r, ps.space)
    vis = cv2.cvtColor(((1 - r) * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    vis = cv2.addWeighted(vis, 0.6, np.full_like(vis, 255), 0.4, 0)
    H = b.shape[0]
    from partiscan.omr.recognize import band_splits
    splits = band_splits(r, ps.staves)
    for i, st in enumerate(ps.staves):
        xm = (st.x0 + st.x1) / 2
        top, bot = float(st.top(xm)), float(st.bottom(xm))
        d = st.space
        y_lo = int(max(0, top - 6 * d))
        y_hi = int(min(H, bot + 6 * d))
        if i > 0:
            y_lo = int(max(y_lo, splits[i - 1]))
        if i + 1 < len(ps.staves):
            y_hi = int(min(y_hi, splits[i]))
        rd = StaffReader(r, b, st, y_lo, y_hi, page)
        rd.classify_components()
        rd.analyse_structure()
        res = rd.assemble()
        ox, oy = rd.x_lo, rd.y_lo
        for y in st.line_ys(xm):
            cv2.line(vis, (st.x0, int(y)), (st.x1, int(y)), (230, 200, 200), 1)
        for c in rd.comps:
            col = (0, 140, 0) if rd.is_symbol(c) else (180, 180, 180)
            cv2.rectangle(vis, (ox + c.x, oy + c.y), (ox + c.x1, oy + c.y1), col, 1)
            if c.label:
                cv2.putText(vis, f"{c.label[:9]} {c.dist:.1f}", (ox + c.x, oy + c.y1 + 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.32, col, 1)
        for h in rd.heads:
            col = (0, 0, 255) if h.filled else (255, 0, 0)
            if getattr(h, "small", False):
                col = (0, 165, 255) if h.stem is not None else (200, 200, 0)
                if h.stem is not None:
                    print("petite tête", ox + h.x0, oy + h.y0, h.x1 - h.x0, h.y1 - h.y0)
            cv2.rectangle(vis, (ox + h.x0, oy + h.y0), (ox + h.x1, oy + h.y1), col, 2)
        for s in rd.stems:
            col = (0, 160, 255) if s.heads else (200, 0, 200)
            cv2.line(vis, (ox + int(s.x), oy + s.y0), (ox + int(s.x), oy + s.y1), col, 2)
            if s.heads:
                cv2.putText(vis, str(s.beams), (ox + int(s.x) + 3, oy + (s.y0 if s.direction == 'up' else s.y1)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 100, 255), 1)
        for x, ev in res.events:
            if ev.grace and ev.bbox is not None:
                b_ = ev.bbox
                cv2.rectangle(vis, (b_.x - 3, b_.y - 3), (b_.x + b_.w + 3, b_.y + b_.h + 3),
                              (0, 200, 0) if not ev.grace_slash else (0, 120, 0), 3)
            if ev.notehead and ev.bbox is not None:
                b_ = ev.bbox
                cv2.putText(vis, ev.notehead[:2], (b_.x, b_.y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 0, 0), 1)
        for x, t in res.barlines:
            cv2.line(vis, (int(x), int(st.top(x)) - 12), (int(x), int(st.bottom(x)) + 12), (255, 0, 255), 3)
        cv2.line(vis, (int(res.header_end), int(top) - 20), (int(res.header_end), int(bot) + 20), (0, 200, 200), 2)
        cv2.putText(vis, f"clef={res.clef and res.clef.label()} key={res.key} time={res.time}",
                    (st.x0, int(top - 3 * d)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    if len(sys.argv) > 5:
        vis = vis[int(sys.argv[4]):int(sys.argv[5])]
    cv2.imwrite(out, vis)


if __name__ == "__main__":
    main()
