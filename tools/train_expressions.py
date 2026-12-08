"""Trains the classifier of the markings read on the image (scans): letters and dynamics
(p, m, f, s, z, r, pp, mf…), fermatas and trills (tr), against an "other" class (text,
notes, rests, accidentals, articulations, slurs…).

The glyphs come from Verovio's SMuFL fonts and from bold italic text fonts (dynamics
written as text in old editions).

Usage: python tools/train_expressions.py [examples_per_class]
"""
from __future__ import annotations

import os
import random
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from train_classifier import FONTS, _rasterize, glyph_path  # noqa: E402

from partiscan.omr.classifier import SymbolClassifier  # noqa: E402
from partiscan.omr.expressions import EXPR_MODEL_PATH, expression_features  # noqa: E402

DYN = {
    "dyn_p": ["E520"], "dyn_m": ["E521"], "dyn_f": ["E522"], "dyn_r": ["E523"], "dyn_s": ["E524"],
    "dyn_z": ["E525"], "dyn_ppp": ["E52A"], "dyn_pp": ["E52B"], "dyn_mp": ["E52C"], "dyn_mf": ["E52D"],
    "dyn_ff": ["E52F"], "dyn_fff": ["E530"], "dyn_fp": ["E534"], "dyn_fz": ["E535"], "dyn_sf": ["E536"],
    "dyn_sfp": ["E537"], "dyn_sfz": ["E539"], "dyn_sffz": ["E53B"],
}
TEXT_DYN = {"dyn_p": "p", "dyn_f": "f", "dyn_m": "m", "dyn_s": "s", "dyn_z": "z", "dyn_r": "r", "dyn_pp": "pp",
            "dyn_mf": "mf", "dyn_mp": "mp", "dyn_ff": "ff", "dyn_sf": "sf", "dyn_fp": "fp", "dyn_sfz": "sfz"}
FERMATA = {"fermata_above": ["E4C0", "E4C4", "E4C6"], "fermata_below": ["E4C1", "E4C5", "E4C7"]}
TRILL = {"trill": ["E566"], "short_trill": ["E56C"]}
# segno/coda signs, breath marks, octave lines (the "8" or "8va" at the start of the line)
SIGNS = {"segno": ["E047"], "coda": ["E048"], "breath": ["E4CE"], "caesura": ["E4D1"],
         "ottava": ["E510", "E511", "E512", "E51C"], "quindicesima": ["E514", "E515"]}
OTHER_GLYPHS = ["E0A4", "E0A3", "E0A2", "E4E5", "E4E6", "E4E7", "E4E3", "E260", "E261", "E262", "E4A0", "E4A1",
                "E4AC", "E4AD", "E4A4", "E050", "E062", "E05C", "E080", "E081", "E082", "E083", "E084", "E085",
                "E086", "E087", "E089", "E883", "E240", "E241", "E242", "E56D", "E567",
                "E650", "E655", "E5E5", "E5E6", "E1E7"]
TEXT_FONTS = ["DejaVu Serif", "FreeSerif", "Liberation Serif", "DejaVu Sans"]
WORDS = ["Allegro", "rit.", "cresc.", "dolce", "Moderato", "pizz.", "arco", "rall.", "Tutti", "Solo", "simile",
         "Andante", "Tempo", "espr.", "legato", "a tempo", "poco", "molto", "dim.", "sempre", "Lento", "Vif",
         "Modéré", "Animé", "unis.", "div.", "sord.", "1.", "2.", "3", "4", "12", "A", "B", "C", "x", "e", "o",
         "a", "n", "u", "i", "t", "l", "c", "h", "k", "g", "y", "d", "v", "w"]


def render(svg_body: str, W: int, H: int) -> np.ndarray:
    head = f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
    return _rasterize(head + f'<rect width="{W}" height="{H}" fill="white"/>' + svg_body + "</svg>", W, H)


def glyph_svg(font, code, x, y, s, ang=0.0):
    gd = glyph_path(font, code)
    if gd is None:
        return None
    return (f'<g transform="translate({x:.2f},{y:.2f}) rotate({ang:.2f}) scale({s:.4f},{s:.4f})">'
            f'<path transform="scale(1,-1)" d="{gd}"/></g>')


def largest(img, rng, d):
    thr = rng.uniform(100, 180)
    b = (img < thr).astype(np.uint8)
    k = rng.random()
    if k < 0.2:
        b = cv2.dilate(b, np.ones((2, 2), np.uint8))
    elif k < 0.3 and d > 16:
        b = cv2.erode(b, np.ones((2, 2), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(b, connectivity=8)
    if n <= 1:
        return None
    i = 1 + int(np.argmax(stats[1:, 4]))
    x, y, w, h, _ = stats[i]
    largest.share = stats[i, 4] / max(1, stats[1:, 4].sum())
    return (lab[y:y + h, x:x + w] == i).astype(np.uint8)


def degrade(rng, img):
    img = img.astype(np.float32)
    if rng.random() < 0.4:
        img = cv2.GaussianBlur(img, (3, 3), rng.uniform(0.3, 1.0))
    if rng.random() < 0.3:
        img += np.random.default_rng(rng.randint(0, 10 ** 6)).normal(0, rng.uniform(5, 20), img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def sample_glyph(rng, font, code, d, whole=False):
    W, H = int(8 * d), int(8 * d)
    s = d / 250 * rng.uniform(0.9, 1.12)
    sv = glyph_svg(font, code, 2 * d, 5 * d, s, rng.uniform(-2, 2))
    if sv is None:
        return None
    m = largest(degrade(rng, render(sv, W, H)), rng, d)
    if m is None or (whole and largest.share < 0.93):
        return None  # compound dynamic rendered as separate letters: each letter is read on its own
    return expression_features(m, d)


def sample_text(rng, text, d, bold_italic=True, whole=False):
    W, H = int(14 * d), int(6 * d)
    fam = rng.choice(TEXT_FONTS)
    size = rng.uniform(1.6, 2.6) * d
    st = "italic" if bold_italic or rng.random() < 0.5 else "normal"
    wt = "bold" if bold_italic or rng.random() < 0.5 else "normal"
    body = (f'<text x="{1.5 * d:.1f}" y="{4 * d:.1f}" font-family="{fam}" font-style="{st}" font-weight="{wt}" '
            f'font-size="{size:.1f}">{text}</text>')
    m = largest(degrade(rng, render(body, W, H)), rng, d)
    if m is None or (whole and largest.share < 0.93):
        return None
    return expression_features(m, d)


def build(per=60, seed=11):
    rng = random.Random(seed)
    X, y, labels = [], [], []

    def add(lbl, f):
        if f is None:
            return
        if lbl not in labels:
            labels.append(lbl)
        X.append(f)
        y.append(labels.index(lbl))

    for cls, codes in list(DYN.items()) + list(FERMATA.items()) + list(TRILL.items()) + list(SIGNS.items()):
        for font in FONTS:
            for _ in range(per):
                add(cls, sample_glyph(rng, font, rng.choice(codes), rng.uniform(11, 30),
                                      whole=(cls.startswith("dyn_") and len(cls) > 5) or cls in ("trill", "short_trill")))
        if cls in TEXT_DYN:
            for _ in range(per):
                add(cls, sample_text(rng, TEXT_DYN[cls], rng.uniform(11, 30), whole=True))
        if cls == "ottava":  # "8" as an italic digit (old editions)
            for _ in range(per):
                add(cls, sample_text(rng, "8", rng.uniform(11, 30), whole=True))
        if cls == "trill":  # "tr" in bold italic (old editions)
            for _ in range(per):
                add(cls, sample_text(rng, "tr", rng.uniform(11, 30), whole=True))
        print(cls, y.count(labels.index(cls)) if cls in labels else 0, flush=True)
    for _ in range(per * 25):
        d = rng.uniform(11, 30)
        if rng.random() < 0.55:
            add("other", sample_glyph(rng, rng.choice(FONTS), rng.choice(OTHER_GLYPHS), d))
        else:
            add("other", sample_text(rng, rng.choice(WORDS), d, bold_italic=False))
    print("other", y.count(labels.index("other")))
    return np.array(X), np.array(y), labels


def main():
    per = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    X, y, labels = build(per)
    rng = np.random.default_rng(0)
    idx = rng.permutation(len(X))
    cut = int(len(X) * 0.85)
    clf = SymbolClassifier(X[idx[:cut]], y[idx[:cut]], labels)
    pred = clf.predict(X[idx[cut:]])
    acc = np.mean([p[0] == labels[t] for p, t in zip(pred, y[idx[cut:]])])
    print(f"Exactitude validation : {acc:.3f}")
    conf: dict = {}
    for p, t in zip(pred, y[idx[cut:]]):
        if p[0] != labels[t]:
            conf[(labels[t], p[0])] = conf.get((labels[t], p[0]), 0) + 1
    for (a, b), c in sorted(conf.items(), key=lambda kv: -kv[1])[:15]:
        print(f"  {a} → {b} : {c}")
    SymbolClassifier(X, y, labels).save(EXPR_MODEL_PATH)
    print("Modèle :", EXPR_MODEL_PATH, X.shape)


if __name__ == "__main__":
    main()
