"""Draws the slurs detected on a staff. Usage: debug_curves.py f.pdf page staff_y output.png"""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from partiscan.omr.image import prepare, render_pdf_page  # noqa: E402
from partiscan.omr.recognize import StaffReader, remove_frames  # noqa: E402
from partiscan.omr.staves import detect_staves, remove_staff_lines  # noqa: E402

path, page, ytarget, out = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
g = render_pdf_page(path, page, 300)
g, b, _ = prepare(g)
ps = detect_staves(b)
r = remove_staff_lines(b, ps.staves)
remove_frames(b, r, ps.space)
i = min(range(len(ps.staves)), key=lambda k: abs(ps.staves[k].top((ps.staves[k].x0 + ps.staves[k].x1) / 2) - ytarget))
st = ps.staves[i]
xm = (st.x0 + st.x1) / 2
d = st.space
y_lo = int((ps.staves[i - 1].bottom(xm) + st.top(xm)) / 2) if i else int(max(0, st.top(xm) - 6 * d))
y_hi = int((st.bottom(xm) + ps.staves[i + 1].top(xm)) / 2) if i + 1 < len(ps.staves) else int(st.bottom(xm) + 6 * d)
rd = StaffReader(r, b, st, y_lo, y_hi, page)
rd.classify_components()
rd.analyse_structure()
arcs = rd._arc_candidates()
vis = cv2.cvtColor(((1 - rd.R) * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
vis = cv2.addWeighted(vis, 0.5, np.full_like(vis, 255), 0.5, 0)
for a in arcs:
    col = (0, 0, 255) if a["over"] else (255, 0, 0)
    cv2.line(vis, (int(a["x0"]), int(a["y0"])), (int(a["x1"]), int(a["y1"])), col, 2)
    cv2.circle(vis, (int(a["x0"]), int(a["y0"])), 5, (0, 160, 0), -1)
    cv2.circle(vis, (int(a["x1"]), int(a["y1"])), 5, (0, 160, 255), -1)
for h in rd.heads:
    cv2.rectangle(vis, (h.x0, h.y0), (h.x1, h.y1), (120, 120, 120), 1)
cv2.imwrite(out, vis)
print(len(arcs), "courbes")
