"""Training pairs for the scan restoration network.

Clean pages (engraved vector PDFs) are scaled to the engine's working scale (staff space
14 to 24 px); each crop is degraded like a bad scan: low resolution, JPEG, faint or broken
lines, wavy lines, specks, then enlarged again the way reading a scanned PDF does. The
network learns to recover the ink of the clean crop (same geometry).

  python tools/restore_data.py output.npz count file1.pdf [file2.pdf ...]
"""
from __future__ import annotations

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.omr.image import render_pdf_page  # noqa: E402
from partiscan.omr.staves import line_metrics  # noqa: E402

CROP = 192
MARGIN = 48


def _smooth_field(rng, shape, scale, lo, hi):
    """Smooth random field in [lo, hi] (grain size ≈ scale px)."""
    h, w = shape
    sh, sw = max(2, int(h / scale) + 2), max(2, int(w / scale) + 2)
    f = rng.random((sh, sw)).astype(np.float32)
    f = cv2.resize(f, (w, h), interpolation=cv2.INTER_CUBIC)
    f = (f - f.min()) / max(1e-6, f.max() - f.min())
    return lo + (hi - lo) * f


def warp(imgs, rng, d):
    """Gentle waviness (wavy staff lines, warped paper), applied identically to all images."""
    h, w = imgs[0].shape
    amp = rng.uniform(0.0, 0.18) * d
    if amp < 0.3:
        return imgs
    dy = (_smooth_field(rng, (h, w), rng.uniform(4, 14) * d, -1, 1) * amp).astype(np.float32)
    dx = (_smooth_field(rng, (h, w), rng.uniform(6, 16) * d, -1, 1) * amp * 0.4).astype(np.float32)
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    return [cv2.remap(im, gx + dx, gy + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) for im in imgs]


def degrade(clean, rng, d):
    """clean: clean greyscale (255 = background) at the working scale."""
    h, w = clean.shape
    g = degrade_low(clean, rng, d)
    # progressive enlargement (like reading a scanned PDF)
    while g.shape[1] * 2 <= w:
        g = cv2.resize(g, (g.shape[1] * 2, g.shape[0] * 2), interpolation=cv2.INTER_CUBIC)
    return cv2.resize(g, (w, h), interpolation=cv2.INTER_CUBIC)


def degrade_low(clean, rng, d, lowd=None, bitonal=None):
    """Degraded low-resolution image (staff space lowd)."""
    h, w = clean.shape
    ink = 1.0 - clean.astype(np.float32) / 255.0
    severity = rng.random()
    if lowd is None:
        if severity < 0.08:  # a few almost clean crops: invent nothing
            lowd = rng.uniform(10, 16)
        else:
            lowd = rng.uniform(5.0, 11.0)
    f = lowd / d
    # line weight (thin or thick engraving)
    r = rng.random()
    if r < 0.25:
        ink = cv2.erode(ink, np.ones((2, 2), np.uint8))
    elif r < 0.4:
        ink = cv2.dilate(ink, np.ones((2, 2), np.uint8))
    # uneven ink and faint / broken lines
    ink *= _smooth_field(rng, (h, w), rng.uniform(2, 8) * d, rng.uniform(0.45, 0.9), 1.0)
    if rng.random() < 0.8:
        holes = _smooth_field(rng, (h, w), rng.uniform(0.15, 0.5) * d, 0, 1)
        thr = rng.uniform(0.0, 0.22)
        ink *= np.where(holes < thr, rng.uniform(0.1, 0.6), 1.0).astype(np.float32)
    # optical blur then low resolution
    sig = rng.uniform(0.2, 0.7) / f
    ink = cv2.GaussianBlur(ink, (0, 0), sig)
    lw, lh = max(8, int(round(w * f))), max(8, int(round(h * f)))
    low = cv2.resize(ink, (lw, lh), interpolation=cv2.INTER_AREA)
    if bitonal is None:
        bitonal = rng.random() < 0.45
    if bitonal:  # bitonal scan (fax, black-and-white scanning)
        low = (low > rng.uniform(0.15, 0.45)).astype(np.float32)
        g = 255.0 - low * rng.uniform(200, 255)
    else:
        bg = rng.uniform(190, 252)
        inkl = rng.uniform(0, 90)
        g = bg - low * (bg - inkl)
        g = g * _smooth_field(rng, (lh, lw), rng.uniform(20, 60), rng.uniform(0.9, 1.0), 1.0)
        g += rng.normal(0, rng.uniform(1, 9), g.shape)
    # taches
    if rng.random() < 0.6:
        n = int(rng.uniform(0, 0.0015) * lw * lh)
        ys, xs = rng.integers(0, lh, n), rng.integers(0, lw, n)
        g[ys, xs] = rng.uniform(0, 120, n)
    g = np.clip(g, 0, 255).astype(np.uint8)
    q = int(rng.uniform(20, 92))
    ok, buf = cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, q])
    return cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)


def page_interline(gray):
    _, b = cv2.threshold(gray, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    lt, sp = line_metrics(b.astype(np.uint8))
    return float(lt + sp)


def pairs_from_page(gray300, rng, n):
    d300 = page_interline(gray300)
    if not (14 < d300 < 80):
        return []
    out = []
    big = CROP + 2 * MARGIN
    for _ in range(n):
        d = rng.uniform(14, 24)
        s = d / d300
        H, W = gray300.shape
        # crop taken from the page at 300 dpi then scaled
        bw, bh = int(big / s) + 2, int(big / s) + 2
        if bw >= W or bh >= H:
            continue
        for _try in range(12):
            x0, y0 = int(rng.integers(0, W - bw)), int(rng.integers(0, H - bh))
            src = gray300[y0:y0 + bh, x0:x0 + bw]
            if np.mean(src < 128) > 0.04:
                break
        else:
            continue
        clean = cv2.resize(src, (big, big), interpolation=cv2.INTER_AREA)
        # target: ink coverage (thin anti-aliased lines, grey after downscaling, count as ink: staff lines,
        # stems)
        cover = cv2.resize((src < 200).astype(np.float32), (big, big), interpolation=cv2.INTER_AREA)
        clean, cover = warp([clean, cover], rng, d)
        deg = degrade(clean, rng, d)
        c = slice(MARGIN, MARGIN + CROP)
        out.append((deg[c, c], (cover[c, c] > 0.3).astype(np.uint8)))
    return out


def degrade_pdf(src, dst, lowd, bitonal, seed):
    """Simulated scanned PDF (low-resolution image pages) from a clean PDF, to measure the
    restoration against an exact reference."""
    import pymupdf
    rng = np.random.default_rng(seed)
    out = pymupdf.open()
    with pymupdf.open(src) as doc:
        for i, pg in enumerate(doc):
            g = render_pdf_page(src, i, 300)
            d = page_interline(g)
            g = cv2.resize(g, None, fx=16 / d, fy=16 / d, interpolation=cv2.INTER_AREA)
            (g,) = warp([g], rng, 16)
            low = degrade_low(g, rng, 16, lowd, bitonal)
            np_ = out.new_page(width=pg.rect.width, height=pg.rect.height)
            ok, buf = cv2.imencode(".png", low)
            np_.insert_image(np_.rect, stream=buf.tobytes())
    out.save(dst)


def main():
    if sys.argv[1] == "--pdf":
        degrade_pdf(sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5] == "1", int(sys.argv[6]))
        return
    out, total, pdfs = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    import pymupdf
    rng = np.random.default_rng(int(os.environ.get("SEED", "1")))
    pages = []
    for p in pdfs:
        with pymupdf.open(p) as doc:
            pages += [(p, i) for i in range(len(doc))]
    per = max(1, int(np.ceil(total / len(pages))))
    X, Y = [], []
    for k, (p, i) in enumerate(pages):
        try:
            g = render_pdf_page(p, i, 300)
            d300 = page_interline(g)
            if 6 < d300 < 24:  # small staves (full score): finer rendering
                g = render_pdf_page(p, i, int(min(900, 300 * 26 / d300)))
        except Exception as ex:  # noqa: BLE001
            print("ignoré", p, i, ex)
            continue
        for a, b in pairs_from_page(g, rng, per):
            X.append(a)
            Y.append(b)
        if k % 20 == 0:
            print(k, "/", len(pages), len(X), flush=True)
    X, Y = np.array(X[:total], np.uint8), np.array(Y[:total], np.uint8)
    np.savez_compressed(out, x=X, y=Y)
    print("paires :", len(X))


if __name__ == "__main__":
    main()
