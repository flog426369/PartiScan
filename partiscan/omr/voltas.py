"""Volta brackets (1st, 2nd ending…) above the staves.

A bracket is a thin, perfectly straight horizontal line above the staff, with a short
vertical line going down on the left (start) and, if closed, on the right. The number
("1.", "2.", "1, 2.") is read from the text layer of digital PDFs; otherwise, the volta
that follows a repeat barline is the 2nd, the others the 1st."""
from __future__ import annotations

import re

import cv2
import numpy as np

_NUM_RX = re.compile(r"^\s*(\d+)(?:\s*[.,]\s*(\d+))*\s*\.?\s*$")


def _vertical_run(binary: np.ndarray, x: int, y: int, d: float, down: bool = True) -> float:
    """Longest vertical line starting from the horizontal line at (x, y), in staff spaces."""
    H, W = binary.shape
    best = 0
    for xx in range(max(0, x - int(0.3 * d)), min(W, x + int(0.3 * d) + 1)):
        run, gap = 0, 0
        yy = y
        while 0 <= yy < H and run < 5 * d:
            if binary[yy, xx]:
                run += 1
                gap = 0
            else:
                gap += 1
                if gap > 1 and run > 0:
                    break
                if run == 0 and abs(yy - y) > 0.4 * d:
                    break
            yy += 1 if down else -1
        best = max(best, run)
    return best / d


def _number_near(text_spans, x0: float, y: float, d: float):
    for sp in text_spans or []:
        if x0 - 0.3 * d <= sp.x0 <= x0 + 3.5 * d and y - 0.3 * d <= (sp.y0 + sp.y1) / 2 <= y + 3.0 * d:
            if _NUM_RX.match(sp.text):
                nums = re.findall(r"\d+", sp.text)
                return ", ".join(nums)
    return ""


def read_voltas(binary: np.ndarray, results, space: float, text_spans=None) -> int:
    """Adds the "voltas" list to each StaffResult:
    [(x0, x1, number or '', left hook, right hook)]."""
    d = float(space)
    H, W = binary.shape
    n = 0
    tops = []
    for r in results:
        st = r.staff
        xm = (st.x0 + st.x1) / 2
        tops.append((float(st.top(xm)), float(st.bottom(xm))))
    for i, r in enumerate(results):
        r.voltas = []
        st = r.staff
        top, _ = tops[i]
        y_hi = int(top - 0.8 * d)
        y_lo = int(max(0, top - 7 * d))
        if i > 0:
            y_lo = int(max(y_lo, tops[i - 1][1] + 1.5 * d))
        if y_hi - y_lo < 2 * d:
            continue
        x_lo, x_hi = max(0, int(st.x0 - d)), min(W, int(st.x1 + d))
        band = np.ascontiguousarray(binary[y_lo:y_hi, x_lo:x_hi].astype(np.uint8))
        k = max(8, int(2.5 * d))
        opened = cv2.morphologyEx(band, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1)))
        cnt, lab, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
        for c in range(1, cnt):
            x, y, w, h, _ = stats[c]
            lt = float(getattr(st, "line_thickness", 0) or 0.12 * d)
            if w < 4.0 * d or h > 0.6 * d:
                continue
            colw = (lab[y:y + h, x:x + w] == c).sum(axis=0)
            if float(np.median(colw)) > max(3.0, 0.3 * d, 2.2 * lt):
                continue  # a beam is thicker
            gx0, gx1 = x + x_lo, x + w - 1 + x_lo
            gy = int(round(y + h / 2)) + y_lo
            # straight: same height at both ends (a flattened slur is curved)
            rows = np.nonzero(lab[:, x:x + w] == c)
            if len(rows[0]) == 0:
                continue
            left_rows = rows[0][rows[1] < max(2, w // 8)]
            right_rows = rows[0][rows[1] > w - max(2, w // 8)]
            if len(left_rows) and len(right_rows) and abs(left_rows.mean() - right_rows.mean()) > 0.25 * d:
                continue
            # nothing touches the line from above (stems above a beam)
            yt = int(gy - h / 2 - 1)
            above = binary[max(0, yt - int(0.5 * d)):max(0, yt), gx0 + int(0.5 * d):gx1 - int(0.5 * d)]
            cov = above.any(axis=0) if above.size else np.zeros(1, bool)
            if cov.mean() > 0.3 or (cov.mean() > 0.04 and (np.diff(cov.astype(np.int8)) == 1).sum() >= 2):
                continue
            # nothing stuck below either (2nd line of a double beam)
            yb_ = int(gy + h / 2 + 1)
            below = binary[yb_:min(H, yb_ + int(0.4 * d)), gx0 + int(1.5 * d):gx1 - int(0.5 * d)]
            if below.size and below.any(axis=0).mean() > 0.3:
                continue
            lh = _vertical_run(binary, gx0, gy, d)
            rh = _vertical_run(binary, gx1, gy, d)
            left, right = 1.0 <= lh <= 4.5, 1.0 <= rh <= 4.5
            # frame (rehearsal mark, boxed text): the bottom is closed
            if left and right:
                # frame (rehearsal number, instruction): a horizontal line closes the bottom
                ya, yb = int(gy + 0.6 * d), int(gy + max(lh, rh) * d + 0.4 * d)
                if w >= 8 * d:
                    yb = min(yb, int(top - 0.4 * d))  # long volta just above the staff: not its top line
                inner = binary[max(0, ya):min(H, yb), gx0 + int(0.3 * d):gx1 - int(0.3 * d) + 1]
                if inner.size and (inner.mean(axis=1) > 0.6).any():
                    continue
            # the hook does not go down into the staff
            if left and gy + lh * d > top + 0.3 * d:
                continue
            if not left and gx0 > st.x0 + 3 * d:
                continue  # no left hook: only the continuation of a volta at the start of a system
            num = _number_near(text_spans, gx0, gy, d) if left else ""
            if num and max(int(v) for v in num.split(", ")) > 8:
                continue  # rehearsal number, not a volta
            r.voltas.append((float(gx0), float(gx1), num, left, right))
            n += 1
        r.voltas.sort()
    return n


def apply_endings(part) -> None:
    """After assembly: missing numbers (1 before the repeat, 2 after) and a volta left open at
    the end of a system extended to the repeat barline."""
    ms = part.measures
    # missing numbers
    for mi, m in enumerate(ms):
        if m.ending == "?":
            prev_repeat = mi > 0 and ms[mi - 1].repeat_end
            m.ending = "2" if prev_repeat else "1"
    # open volta: up to the following repeat (before the next volta)
    for mi, m in enumerate(ms):
        if not m.ending:
            continue
        end = next((k for k in range(mi, len(ms)) if ms[k].ending_end), None)
        if end is None:
            end = mi
            ms[end].ending_end = "discontinue"
        if ms[end].ending_end == "discontinue" and not ms[end].repeat_end:
            for k in range(end + 1, len(ms)):
                if ms[k].ending:
                    break
                if ms[k].repeat_end:
                    ms[end].ending_end = ""
                    ms[k].ending_end = "stop"
                    break
