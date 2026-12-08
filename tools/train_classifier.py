"""Trains the symbol classifier from the SMuFL glyphs shipped with Verovio (Leland,
Bravura, Leipzig, Gootville, Petaluma).

Each example is rendered on a synthetic staff, with variations (size, thickness,
rotation, noise), then goes through the same staff-line removal and the same descriptor
extraction as in recognition.

Usage: python tools/train_classifier.py [examples_per_class_and_font]
"""
from __future__ import annotations

import os
import random
import re
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.omr.classifier import MODEL_PATH, SymbolClassifier  # noqa: E402
from partiscan.omr.features import component_features  # noqa: E402
from partiscan.omr.staves import Staff, StaffLine, remove_staff_lines  # noqa: E402

FONTS = ["Leland", "Bravura", "Leipzig", "Gootville", "Petaluma"]

ACC_POS = list(range(-4, 13))
SPACE_POS = [-3, -1, 1, 3, 5, 7, 9, 11]
# class -> (SMuFL codes, possible positions, scale factors)
CLASSES = {
    "clef_G": (["E050"], [2], [1.0, 1.0, 0.8]),
    "clef_G8vb": (["E052"], [2], [1.0]),
    "clef_F": (["E062"], [6], [1.0, 1.0, 0.8]),
    "clef_C": (["E05C"], [4, 6, 2], [1.0, 0.8]),
    "sharp": (["E262"], ACC_POS, [1.0]),
    "flat": (["E260"], ACC_POS, [1.0]),
    "natural": (["E261"], ACC_POS, [1.0]),
    "double_sharp": (["E263"], ACC_POS, [1.0]),
    "double_flat": (["E264"], ACC_POS, [1.0]),
    "rest_block": (["E4E3", "E4E4"], [6, 4, 8, 2], [1.0]),
    "rest_quarter": (["E4E5"], [4, 4, 2, 6], [1.0]),
    "rest_8th": (["E4E6"], [4, 4, 2, 6], [1.0]),
    "rest_16th": (["E4E7"], [4, 4, 2, 6], [1.0]),
    "rest_32nd": (["E4E8"], [4, 2, 6], [1.0]),
    "ts_0": (["E080"], [6, 2], [1.0]),
    "ts_1": (["E081"], [6, 2], [1.0]),
    "ts_2": (["E082"], [6, 2], [1.0]),
    "ts_3": (["E083"], [6, 2], [1.0]),
    "ts_4": (["E084"], [6, 2], [1.0]),
    "ts_5": (["E085"], [6, 2], [1.0]),
    "ts_6": (["E086"], [6, 2], [1.0]),
    "ts_7": (["E087"], [6, 2], [1.0]),
    "ts_8": (["E088"], [6, 2], [1.0]),
    "ts_9": (["E089"], [6, 2], [1.0]),
    "ts_common": (["E08A"], [4], [1.0]),
    "ts_cut": (["E08B"], [4], [1.0]),
    "dot": (["E1E7"], SPACE_POS + [0, 2, 4, 6, 8, -2, 10], [1.0, 0.9, 1.15]),
    "tuplet_3": (["E883"], [-6, -4, 12, 14], [1.0, 1.2]),
    "head_whole": (["E0A2"], list(range(-4, 13)), [1.0]),
    "head_breve": (["E0A0"], list(range(-2, 11)), [1.0]),
    "whole_stack": ([], [], []),
    "note": ([], [], []),
    "barline": ([], [], []),
    "other": (["E520", "E521", "E522", "E523", "E524", "E525", "E4A0", "E4A1", "E4A4", "E4AC", "E4AD",
               "E4C0", "E4C1", "E566", "E567", "E56C", "E047", "E048", "E4CE", "E4D1", "E5E5", "E5E6",
               "E650", "E655", "E0A4", "E0A3"],
              [-8, -6, -4, 12, 14, 16, 4], [1.0, 0.8]),
}

_GLYPH_CACHE: dict = {}


def glyph_path(font: str, code: str):
    key = (font, code)
    if key not in _GLYPH_CACHE:
        import verovio
        p = os.path.join(os.path.dirname(verovio.__file__), "data", font, code + ".xml")
        if not os.path.exists(p):
            _GLYPH_CACHE[key] = None
        else:
            txt = open(p, encoding="utf-8").read()
            m = re.search(r'\sd="([^"]+)"', txt)
            _GLYPH_CACHE[key] = m.group(1) if m else None
    return _GLYPH_CACHE[key]


def _rasterize(svg: str, W: int, H: int) -> np.ndarray:
    import cairosvg
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=W, output_height=H)
    img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3].astype(np.float32) / 255
        gray = cv2.cvtColor(img[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
        img = (gray * alpha + 255 * (1 - alpha)).astype(np.uint8)
    elif img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


def render_sample(rng, d, lt, glyph_d=None, pos=4, scale=1.0, angle=0.0, extra_svg="", W=None, H=None):
    W = W or int(10 * d)
    H = H or int(20 * d)
    top = 8 * d
    lines = [top + i * d for i in range(5)]
    bottom = lines[-1]
    ox = 3.5 * d
    oy = bottom - pos * d / 2
    s = d / 250 * scale
    staff_svg = "".join(f'<rect x="0" y="{y - lt / 2:.2f}" width="{W}" height="{lt:.2f}" fill="black"/>' for y in lines)
    gl = ""
    if glyph_d:
        gl = (f'<g transform="translate({ox:.2f},{oy:.2f}) rotate({angle:.2f}) scale({s:.4f},{s:.4f})">'
              f'<path transform="scale(1,-1)" d="{glyph_d}"/></g>')
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
    bg = f'<rect width="{W}" height="{H}" fill="white"/>'
    full = _rasterize(head + bg + staff_svg + gl + extra_svg + "</svg>", W, H)
    only = _rasterize(head + bg + gl + extra_svg + "</svg>", W, H)
    return full, only, lines


def degrade(rng, img):
    img = img.astype(np.float32)
    if rng.random() < 0.4:
        img = cv2.GaussianBlur(img, (3, 3), rng.uniform(0.3, 1.0))
    if rng.random() < 0.4:
        img += rng.normal(0, rng.uniform(5, 25), img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def extract(rng, full, only, lines, lt, d):
    thr = rng.uniform(100, 180)
    b = (full < thr).astype(np.uint8)
    k = rng.random()
    if k < 0.25:
        b = cv2.dilate(b, np.ones((2, 2), np.uint8))
    elif k < 0.35 and d > 16:
        b = cv2.erode(b, np.ones((2, 2), np.uint8))
    g = (only < 128).astype(np.uint8)
    W = b.shape[1]
    staff = Staff([StaffLine(0, W - 1, 0.0, float(y), lt) for y in lines], 0, W - 1, lt)
    r = remove_staff_lines(b, [staff])
    n, lab, stats, _ = cv2.connectedComponentsWithStats(r, connectivity=8)
    if n <= 1:
        return None
    ov = np.bincount(lab[g > 0].ravel(), minlength=n)
    ov[0] = 0
    k = int(np.argmax(ov))
    if ov[k] == 0:
        return None
    x, y, w, h, _ = stats[k]
    mask = (lab[y: y + h, x: x + w] == k).astype(np.uint8)
    bottom = lines[-1]
    pos_top = (bottom - y) / (d / 2)
    pos_bot = (bottom - (y + h)) / (d / 2)
    return component_features(mask, d, pos_top, pos_bot), mask


def other_svg(rng, d, W, H):
    """Slur curves, hairpins, text: examples of the "other" class."""
    kind = rng.choice(["slur", "hairpin", "text", "line"])
    top = 8 * d
    if kind == "slur":
        x0, x1 = rng.uniform(0.5, 2) * d, rng.uniform(4, 9.5) * d
        y = top + rng.choice([-2.5, -1.5, 5.5, 6.5]) * d
        bend = rng.uniform(0.5, 1.5) * d * rng.choice([-1, 1])
        t = rng.uniform(0.12, 0.25) * d
        return (f'<path d="M{x0:.1f},{y:.1f} Q{(x0 + x1) / 2:.1f},{y + bend:.1f} {x1:.1f},{y:.1f}" '
                f'stroke="black" stroke-width="{t:.2f}" fill="none"/>')
    if kind == "hairpin":
        x0, x1 = rng.uniform(0.5, 2) * d, rng.uniform(5, 9.5) * d
        y = top + rng.uniform(6, 8) * d
        o = rng.uniform(0.4, 0.8) * d
        t = rng.uniform(0.08, 0.15) * d
        return (f'<path d="M{x1:.1f},{y - o:.1f} L{x0:.1f},{y:.1f} L{x1:.1f},{y + o:.1f}" stroke="black" '
                f'stroke-width="{t:.2f}" fill="none"/>')
    if kind == "line":
        x0, x1 = rng.uniform(0.5, 2) * d, rng.uniform(4, 9.5) * d
        y = top + rng.choice([-2, -3, 6, 7]) * d
        t = rng.uniform(0.08, 0.2) * d
        return f'<rect x="{x0:.1f}" y="{y:.1f}" width="{x1 - x0:.1f}" height="{t:.2f}" fill="black"/>'
    word = rng.choice(["Allegro", "rit.", "cresc.", "dolce", "a", "e", "o", "Moderato", "pizz.", "arco",
                       "rall.", "A", "B", "Tutti", "Solo", "1.", "2.", "mf", "sfz", "Andante", "simile"])
    fam = rng.choice(["DejaVu Serif", "FreeSerif", "Liberation Serif", "DejaVu Sans"])
    style = rng.choice(["normal", "italic"])
    weight = rng.choice(["normal", "bold"])
    size = rng.uniform(1.3, 2.4) * d
    y = top + rng.choice([-1.5, -2.5, 6.5, 7.5]) * d
    return (f'<text x="{rng.uniform(0.5, 3) * d:.1f}" y="{y:.1f}" font-family="{fam}" font-style="{style}" '
            f'font-weight="{weight}" font-size="{size:.1f}">{word}</text>')


def _glyph(font, code, x, y, s):
    gd = glyph_path(font, code)
    if gd is None:
        return ""
    return (f'<g transform="translate({x:.2f},{y:.2f}) scale({s:.4f},{s:.4f})">'
            f'<path transform="scale(1,-1)" d="{gd}"/></g>')


def note_svg(rng, font, d, lt):
    """Complete notes (head + stem + flags/beams): "note" class, so that the classifier does
    not confuse a note with an isolated symbol."""
    s = d / 250 * rng.uniform(0.95, 1.05)
    top = 8 * d
    bottom = top + 4 * d
    hw = 1.25 * d
    sw = max(1.0, d * rng.uniform(0.08, 0.14))
    kind = rng.choice(["single", "single", "chord", "beam", "beam"])
    n_heads = 2 if kind == "beam" else 1
    x = 2.5 * d
    parts = []
    up = rng.random() < 0.5
    filled = kind == "beam" or rng.random() < 0.75
    flags = 0 if kind == "beam" else (rng.choice([0, 0, 1, 2]) if filled else 0)
    beams = rng.choice([1, 1, 2])
    stem_len = rng.uniform(3.0, 3.8) * d
    tips = []
    for k in range(n_heads):
        pos = rng.randint(-3, 11)
        y = bottom - pos * d / 2
        hx = x + k * rng.uniform(2.5, 4.0) * d
        parts.append(_glyph(font, "E0A4" if filled else "E0A3", hx, y, s))
        heads_y = [y]
        if kind == "chord":
            y2 = y - rng.choice([2, 3, 4]) * d / 2
            parts.append(_glyph(font, "E0A4" if filled else "E0A3", hx, y2, s))
            heads_y.append(y2)
        for hy in heads_y:  # ledger lines
            p = round((bottom - hy) / (d / 2))
            for lp in range(-2, p - 1, -2) if p < -1 else range(10, p + 1, 2) if p > 9 else []:
                ly = bottom - lp * d / 2
                parts.append(f'<rect x="{hx - 0.3 * d:.1f}" y="{ly - lt / 2:.1f}" width="{hw + 0.6 * d:.1f}" '
                             f'height="{lt:.2f}"/>')
        if up:
            sx = hx + hw - sw
            y0, y1 = min(heads_y) - stem_len, max(heads_y)
            tips.append((sx, y0))
        else:
            sx = hx
            y0, y1 = min(heads_y), max(heads_y) + stem_len
            tips.append((sx, y1))
        parts.append(f'<rect x="{sx:.1f}" y="{y0:.1f}" width="{sw:.2f}" height="{y1 - y0:.1f}"/>')
        if flags:
            code = {(1, True): "E240", (1, False): "E241", (2, True): "E242", (2, False): "E243"}[(flags, up)]
            parts.append(_glyph(font, code, sx, tips[-1][1], s))
    if kind == "beam":
        (ax, ay), (bx, by) = tips
        bt = 0.5 * d
        ex = bx + sw
        for k in range(beams):
            off = k * 0.75 * d * (1 if up else -1)
            yy0 = ay + off - (0 if up else bt)
            yy1 = by + off - (0 if up else bt)
            parts.append(f'<path d="M{ax:.1f},{yy0:.1f} L{ex:.1f},{yy1:.1f} L{ex:.1f},{yy1 + bt:.1f} '
                         f'L{ax:.1f},{yy0 + bt:.1f} Z"/>')
    return "".join(parts)


def build(per=40, seed=7):
    rng = random.Random(seed)
    nrng = np.random.default_rng(seed)
    X, y = [], []
    labels = list(CLASSES.keys())
    for ci, (cls, (codes, positions, scales)) in enumerate(CLASSES.items()):
        count = 0
        for font in (FONTS if codes else []):
            for _ in range(per):
                code = rng.choice(codes)
                gd = glyph_path(font, code)
                if gd is None:
                    continue
                d = rng.uniform(11, 32)
                lt = max(1.0, d * rng.uniform(0.07, 0.15))
                pos = rng.choice(positions)
                sc = rng.choice(scales) * rng.uniform(0.94, 1.08)
                ang = rng.uniform(-2.5, 2.5)
                full, only, lines = render_sample(rng, d, lt, gd, pos, sc, ang)
                full = degrade(nrng, full)
                r = extract(rng, full, only, lines, lt, d)
                if r is None:
                    continue
                X.append(r[0])
                y.append(ci)
                count += 1
        if cls == "note":
            for font in FONTS:
                for _ in range(per * 3):
                    d = rng.uniform(11, 32)
                    lt = max(1.0, d * rng.uniform(0.07, 0.15))
                    W, H = int(14 * d), int(22 * d)
                    ex = note_svg(rng, font, d, lt)
                    full, only, lines = render_sample(rng, d, lt, None, extra_svg=ex, W=W, H=H)
                    full = degrade(nrng, full)
                    r = extract(rng, full, only, lines, lt, d)
                    if r is None:
                        continue
                    X.append(r[0])
                    y.append(ci)
                    count += 1
        if cls == "whole_stack":
            for font in FONTS:
                for _ in range(per):
                    d = rng.uniform(11, 32)
                    lt = max(1.0, d * rng.uniform(0.07, 0.15))
                    W, H = int(10 * d), int(22 * d)
                    s_ = d / 250 * rng.uniform(0.95, 1.05)
                    p0 = rng.randint(-2, 6)
                    n_h = rng.choice([2, 2, 3])
                    bottom = 8 * d + 4 * d
                    ex = "".join(_glyph(font, "E0A2", 3 * d, bottom - (p0 + 2 * k) * d / 2, s_) for k in range(n_h))
                    full, only, lines = render_sample(rng, d, lt, None, extra_svg=ex, W=W, H=H)
                    r = extract(rng, degrade(nrng, full), only, lines, lt, d)
                    if r is not None:
                        X.append(r[0])
                        y.append(ci)
                        count += 1
        if cls == "barline":
            for _ in range(per * 3):
                d = rng.uniform(11, 32)
                lt = max(1.0, d * rng.uniform(0.07, 0.15))
                W, H = int(10 * d), int(20 * d)
                top = 8 * d
                bw = d * rng.choice([rng.uniform(0.08, 0.16), rng.uniform(0.4, 0.55)])
                ext = rng.choice([0, 0, d * 3])
                ex = f'<rect x="{3 * d:.1f}" y="{top - lt / 2:.1f}" width="{bw:.2f}" height="{4 * d + lt + ext:.1f}"/>'
                full, only, lines = render_sample(rng, d, lt, None, extra_svg=ex, W=W, H=H)
                r = extract(rng, degrade(nrng, full), only, lines, lt, d)
                if r is not None:
                    X.append(r[0])
                    y.append(ci)
                    count += 1
        if cls == "other":
            for _ in range(per * 6):
                d = rng.uniform(11, 32)
                lt = max(1.0, d * rng.uniform(0.07, 0.15))
                W, H = int(10 * d), int(20 * d)
                ex = other_svg(rng, d, W, H)
                full, only, lines = render_sample(rng, d, lt, None, extra_svg=ex, W=W, H=H)
                full = degrade(nrng, full)
                r = extract(rng, full, only, lines, lt, d)
                if r is None:
                    continue
                X.append(r[0])
                y.append(ci)
                count += 1
        print(f"{cls:14s} {count}", flush=True)
    return np.array(X), np.array(y), labels


def main():
    per = int(sys.argv[1]) if len(sys.argv) > 1 else 40
    X, y, labels = build(per)
    # simple cross-validation
    rng = np.random.default_rng(0)
    idx = rng.permutation(len(X))
    cut = int(len(X) * 0.85)
    tr, te = idx[:cut], idx[cut:]
    clf = SymbolClassifier(X[tr], y[tr], labels)
    pred = clf.predict(X[te])
    acc = np.mean([p[0] == labels[t] for p, t in zip(pred, y[te])])
    print(f"Exactitude validation : {acc:.3f} sur {len(te)} exemples")
    conf: dict = {}
    for p, t in zip(pred, y[te]):
        if p[0] != labels[t]:
            conf[(labels[t], p[0])] = conf.get((labels[t], p[0]), 0) + 1
    for (a, b), c in sorted(conf.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {a} → {b} : {c}")
    SymbolClassifier(X, y, labels).save(MODEL_PATH)
    print("Modèle enregistré :", MODEL_PATH, X.shape)


if __name__ == "__main__":
    main()
