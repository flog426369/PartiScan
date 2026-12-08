"""Training data for the symbol segmentation network (heads, stems, beams, rests,
accidentals…).

Random scores (tools/synth.py) engraved by Verovio in several fonts; the SVG names each
element (notehead, stem, beam…): each category is rendered alone, which gives the exact
pixel map without manual labelling. The image is degraded like a scan, then cut into
rescaled staff strips (staff space D_OUT pixels).

Usage: python tools/nn/gen_data.py output_folder number_of_pages [seed] [processes]
GEN_OLD=1: old engraving style (e.g. IMSLP scans) — bleeding ink with irregular edges, wavy
and broken lines, stained paper, show-through from the back of the page, Leipzig /
Gootville fonts preferred.
GEN_XML=folder[+folder…]: pages taken from real MusicXML files (.mxl, .xml) instead of
random scores — tightly engraved full scores (5 to 8 measures per system, small staves),
aged like an old engraving 7 times out of 10.
Output: one .npz file per page: images (uint8 strips) and labels (uint8).
"""
from __future__ import annotations

import io
import os
import random
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(HERE, ".."))

D_OUT = 10           # staff space of the produced strips (pixels)
ABOVE, BELOW = 4.0, 4.0  # margin above / below the staff (staff spaces)
FONTS = ["Leland", "Bravura", "Leipzig", "Gootville", "Petaluma"]

# categories (order = increasing priority when two overlap)
CLASSES = ["background", "slur", "ledger_line", "barline", "clef", "stem", "beam", "flag", "dot",
           "accidental", "rest", "black_head", "half_head", "whole_head"]
SELECTORS = {
    "slur": ".slur, .slur *, .tie, .tie *",
    "ledger_line": ".ledgerLines, .ledgerLines *",
    "barline": ".barLine, .barLine *",
    "clef": ".clef, .clef *",
    "stem": ".stem, .stem *",
    "beam": ".beam > polygon, .beam > path",
    "flag": ".flag, .flag *",
    "dot": ".dots, .dots *",
    "accidental": ".accid, .accid *, .keyAccid, .keyAccid *",
    "rest": ".rest, .rest *, .mRest, .mRest *, .multiRest > *",
    "black_head": ".nh-black, .nh-black *",
    "half_head": ".nh-half, .nh-half *",
    "whole_head": ".nh-whole, .nh-whole *",
}
HEAD_GLYPHS = {"E0A4": "nh-black", "E0A3": "nh-half", "E0A2": "nh-whole", "E0A0": "nh-whole", "E0A1": "nh-whole"}


def tag_noteheads(svg: str) -> str:
    """Adds an nh-* class to the heads according to their glyph (black, half, whole)."""
    def rep(m):
        block = m.group(0)
        g = re.search(r'href="#(E0A[0-4])', block)
        cls = HEAD_GLYPHS.get(g.group(1)) if g else None
        return block.replace('class="notehead"', f'class="notehead {cls}"', 1) if cls else block
    return re.sub(r'<g [^>]*class="notehead"[^>]*>\s*<use[^>]*>', rep, svg)


def render(svg: str, width: int, only: str | None = None) -> np.ndarray:
    import cairosvg
    from PIL import Image
    if only is not None:
        css = f"<style>svg{{visibility:hidden}} {only}{{visibility:visible}}</style>"
        svg = svg.replace("<defs>", css + "<defs>", 1)
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=width, background_color="white")
    return np.array(Image.open(io.BytesIO(png)).convert("L"))


def staff_lines(svg: str):
    """Ordinates (SVG units) of the 5 lines of each staff, with start/end abscissas."""
    out = []
    # the 5 lines are the first paths of the "staff" group (before the layers)
    for m in re.finditer(r'<g [^>]*class="staff"[^>]*>\s*((?:<path[^>]*/>\s*){5})', svg, re.S):
        ys, xs = [], []
        for p in re.finditer(r'<path d="M(-?[\d.]+) (-?[\d.]+) L(-?[\d.]+) (-?[\d.]+)"', m.group(1)):
            x0, y0, x1, y1 = map(float, p.groups())
            if abs(y0 - y1) < 0.5:
                ys.append(y0)
                xs += [x0, x1]
        if len(ys) >= 5:
            ys = sorted(ys)[:5]
            out.append((ys, min(xs), max(xs)))
    # Verovio draws the lines measure by measure: the pieces of the same staff (same ordinates) are merged
    merged: list = []
    for ys, x0, x1 in sorted(out, key=lambda t: t[0][0]):
        for i, (ys2, a0, a1) in enumerate(merged):
            if all(abs(p - q) < 3 for p, q in zip(ys, ys2)):
                merged[i] = (ys2, min(a0, x0), max(a1, x1))
                break
        else:
            merged.append((ys, x0, x1))
    return merged


def degrade(rng: random.Random, img: np.ndarray) -> np.ndarray:
    """Scan imperfections: blur, noise, faint or bleeding ink, thresholding, specks."""
    import cv2
    a = img.astype(np.float32)
    if rng.random() < 0.7:
        a = cv2.GaussianBlur(a, (0, 0), rng.uniform(0.3, 1.4))
    if rng.random() < 0.5:  # more or less heavy ink
        k = np.ones((2, 2), np.uint8)
        a = cv2.erode(a, k) if rng.random() < 0.5 else cv2.dilate(a, k)
    a = a * rng.uniform(0.85, 1.0) + rng.uniform(0, 40)  # contraste, papier gris
    a += np.random.default_rng(rng.randint(0, 10 ** 9)).normal(0, rng.uniform(2, 18), a.shape)
    if rng.random() < 0.35:  # black-and-white scan
        a = np.where(a < rng.uniform(110, 190), 0, 255).astype(np.float32)
    if rng.random() < 0.3:  # taches
        nr = np.random.default_rng(rng.randint(0, 10 ** 9))
        for _ in range(rng.randint(5, 60)):
            y, x = nr.integers(0, a.shape[0]), nr.integers(0, a.shape[1])
            cv2.circle(a, (int(x), int(y)), int(nr.integers(1, 3)), 0, -1)
    return np.clip(a, 0, 255).astype(np.uint8)


def old_style(rng: random.Random, img: np.ndarray, label: np.ndarray, d: float):
    """Scanned old engraving, applied to the clean image and to its label map: bleeding ink
    (irregular edges, enlarged heads), broken lines, wavy and slightly rotated page,
    show-through, stained paper."""
    import cv2
    h, w = img.shape
    nr = np.random.default_rng(rng.randint(0, 10 ** 9))
    ink = img < 128

    def field(scale):  # smooth low-frequency noise, centred, standard deviation ~1
        sh = (max(2, int(h / scale)), max(2, int(w / scale)))
        f = cv2.resize(nr.normal(0, 1, sh).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
        return f / (f.std() + 1e-6)

    # bleeding ink: blur then a threshold modulated by fine noise (irregular edges)
    sig = rng.uniform(0.15, 0.45) * d / 4
    soft = cv2.GaussianBlur(ink.astype(np.float32), (0, 0), max(0.6, sig))
    thr = rng.uniform(0.32, 0.5) + 0.12 * field(rng.uniform(1.0, 2.5))
    ink2 = soft > thr
    # broken lines (ink missing in places)
    if rng.random() < 0.45:
        holes = field(rng.uniform(0.8, 1.6)) > rng.uniform(2.6, 3.3)
        ink2 &= ~holes
    grown = ink2 & ~ink
    lab_d = label.copy()
    for _ in range(3):
        lab_d = np.maximum(lab_d, cv2.dilate(lab_d, np.ones((3, 3), np.uint8)))
    label = np.where(grown & (label == 0), lab_d, label)
    label[~ink2] = 0
    a = np.where(ink2, 0, 255).astype(np.float32)
    # wavy and slightly rotated page (same deformation for the labels)
    amp = rng.uniform(0.0, 0.35) * d
    dx = field(rng.uniform(25, 60) * d / 4) * amp * 0.5
    dy = field(rng.uniform(25, 60) * d / 4) * amp
    ang = np.deg2rad(rng.uniform(-0.5, 0.5))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    mx = (xx + dx + (yy - h / 2) * np.sin(ang)).astype(np.float32)
    my = (yy + dy - (xx - w / 2) * np.sin(ang)).astype(np.float32)
    a = cv2.remap(a, mx, my, cv2.INTER_LINEAR, borderValue=255)
    label = cv2.remap(label, mx, my, cv2.INTER_NEAREST, borderValue=0)
    # show-through: the flipped page, very faint
    if rng.random() < 0.4:
        back = cv2.flip(a, 1)
        back = cv2.GaussianBlur(back, (0, 0), rng.uniform(1.0, 2.5))
        a = np.minimum(a, 255 - (255 - back) * rng.uniform(0.08, 0.25))
    # paper: grey, irregular stains and yellowing
    paper = 255 - rng.uniform(15, 60) - np.abs(field(rng.uniform(80, 200))) * rng.uniform(5, 30)
    a = np.minimum(a, paper)
    a = np.where(a < 128, a + rng.uniform(0, 50), a)  # washed-out ink
    return np.clip(a, 0, 255).astype(np.uint8), label


def add_slurs(rng: random.Random, score) -> None:
    """Random slurs (2 to 6 notes) and ties (same pitch): the network must learn not to take
    them for beams."""
    for part in score.parts:
        notes = [e for m in part.measures for e in m.events if not e.is_rest and not e.grace and e.notes]
        i = 0
        while i < len(notes) - 2:
            if rng.random() < 0.25:
                j = min(len(notes) - 1, i + rng.randint(1, 5))
                notes[i].slur_start += 1
                notes[j].slur_stop += 1
                i = j + 1
            else:
                i += 1
        for a, b in zip(notes, notes[1:]):
            if rng.random() < 0.08 and len(a.notes) == len(b.notes) == 1:
                b.notes[0].pitch = a.notes[0].pitch.__class__(a.notes[0].pitch.step, a.notes[0].pitch.octave,
                                                              a.notes[0].pitch.alter)
                a.notes[0].tie_start = True
                b.notes[0].tie_stop = True


# files never to be used (XML not matching the reference score)
XML_EXCLUDE = ("dragon",)


def xml_files(folders: str) -> list:
    out = []
    for fo in folders.split("+"):
        for root, _, files in os.walk(fo):
            for f in files:
                if f.lower().endswith((".mxl", ".musicxml", ".xml")) and not any(k in f.lower() for k in XML_EXCLUDE):
                    out.append(os.path.join(root, f))
    return sorted(out)


def read_xml(path: str) -> str:
    """MusicXML text of a .mxl / .xml, cleaned for training engraving: no forced page breaks,
    no metronome mark (glyph missing from some fonts), no isolated annotation letters
    (OpenScore corpus)."""
    if path.lower().endswith(".mxl"):
        import zipfile
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.lower().endswith((".xml", ".musicxml")) and not n.startswith("META")]
            x = z.read(names[0]).decode("utf-8", "ignore")
    else:
        with open(path, encoding="utf-8", errors="ignore") as f:
            x = f.read()
    x = re.sub(r'\s(new-page|new-system)="yes"', "", x)
    x = re.sub(r"<metronome\b.*?</metronome>", "", x, flags=re.S)
    x = re.sub(r"<words[^>]*>\s*[a-z]\s*</words>", "<words></words>", x)
    return x


def make_page(seed: int):
    import cv2
    import verovio
    rng = random.Random(seed)
    xml_dirs = os.environ.get("GEN_XML")
    if xml_dirs:
        files = xml_files(xml_dirs)
        xml = read_xml(rng.choice(files))
        old = rng.random() < 0.7
        font = rng.choice(["Leipzig", "Leipzig", "Gootville", "Gootville", "Bravura", "Leland", "Petaluma"])
        opts = {"unit": rng.uniform(5.0, 7.0), "spacingLinear": rng.uniform(0.04, 0.15),
                "spacingNonLinear": rng.uniform(0.3, 0.5), "spacingStaff": rng.randint(10, 16),
                "pageMarginLeft": rng.randint(30, 80), "pageMarginRight": rng.randint(30, 80)}
    else:
        import synth
        from partiscan.musicxml_export import to_musicxml
        score = synth.random_score(rng, ornaments=rng.random() < 0.3)
        if rng.random() < 0.4:
            synth.add_extras(rng, score)
        add_slurs(rng, score)
        xml = to_musicxml(score, with_ids=True, layout=False)
        old = bool(os.environ.get("GEN_OLD"))
        font = rng.choice(["Leipzig", "Leipzig", "Gootville", "Gootville", "Bravura", "Leland"] if old else FONTS)
        opts = {"unit": rng.uniform(7.5, 10.5), "pageMarginLeft": 100, "pageMarginRight": 100,
                "spacingStaff": rng.randint(6, 14)}
    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "pageHeight": 2970, "font": font, "scale": 100,
                   "adjustPageHeight": True, "header": "none", "footer": "none", "breaks": "auto", **opts})
    tk.loadData(xml)
    page = rng.randint(1, max(1, tk.getPageCount()))
    svg = tag_noteheads(tk.renderToSVG(page))
    m = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg)
    vw = float(m.group(1)) if m else 2100.0
    staves = staff_lines(svg)
    if not staves:
        return None
    sp_svg = float(np.median([(ys[4] - ys[0]) / 4 for ys, _, _ in staves]))
    # rendered at a "scan" staff space (14 to 24 px), then reduced to D_OUT
    d_src = rng.uniform(14, 24)
    k = d_src / sp_svg  # pixels per SVG unit
    width = int(round(vw * k))
    clean = render(svg, width)
    H = clean.shape[0]
    label = np.zeros(clean.shape, np.uint8)
    for ci, cls in enumerate(CLASSES):
        if ci == 0:
            continue
        mask = render(svg, width, SELECTORS[cls]) < 128
        if mask.shape != label.shape:
            mask = cv2.resize(mask.astype(np.uint8), (label.shape[1], label.shape[0])) > 0
        label[mask] = ci
    if old:
        clean, label = old_style(rng, clean, label, d_src)
    img = degrade(rng, clean)
    s = D_OUT / d_src
    images, labels = [], []
    for ys, x0, x1 in staves:
        top, _bot = ys[0] * k, ys[4] * k
        y0 = int(round(top - ABOVE * d_src))
        y1 = y0 + int(round((4 + ABOVE + BELOW) * d_src))
        if y0 < 0 or y1 > H:
            continue
        xa, xb = max(0, int(x0 * k - 1.5 * d_src)), min(img.shape[1], int(x1 * k + 1.5 * d_src))
        ci_ = img[y0:y1, xa:xb]
        cl_ = label[y0:y1, xa:xb]
        out_h = int(round((4 + ABOVE + BELOW) * D_OUT))
        out_w = int(round(ci_.shape[1] * s))
        images.append(cv2.resize(ci_, (out_w, out_h), interpolation=cv2.INTER_AREA))
        labels.append(cv2.resize(cl_, (out_w, out_h), interpolation=cv2.INTER_NEAREST))
    return images, labels, font


def worker(args):
    out_dir, seed = args
    path = os.path.join(out_dir, f"page_{seed:06d}.npz")
    if os.path.exists(path):
        return 0
    try:
        r = make_page(seed)
    except Exception as ex:  # noqa: BLE001
        print("page", seed, "ignorée :", type(ex).__name__, ex, flush=True)
        return 0
    if not r or not r[0]:
        return 0
    images, labels, font = r
    arrays = {}
    for i, (im, lb) in enumerate(zip(images, labels)):
        arrays[f"img{i}"] = im
        arrays[f"lab{i}"] = lb
    np.savez_compressed(path, font=np.array(font), **arrays)
    return len(images)


def main():
    out_dir = sys.argv[1]
    n = int(sys.argv[2])
    seed0 = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    procs = int(sys.argv[4]) if len(sys.argv) > 4 else max(1, (os.cpu_count() or 2) - 1)
    os.makedirs(out_dir, exist_ok=True)
    jobs = [(out_dir, seed0 + i) for i in range(n)]
    total = 0
    if procs > 1:
        from multiprocessing import Pool
        with Pool(procs) as pool:
            for i, c in enumerate(pool.imap_unordered(worker, jobs)):
                total += c
                if (i + 1) % 20 == 0:
                    print(f"{i + 1}/{n} pages, {total} portées", flush=True)
    else:
        for i, j in enumerate(jobs):
            total += worker(j)
            if (i + 1) % 20 == 0:
                print(f"{i + 1}/{n} pages, {total} portées", flush=True)
    print("terminé :", total, "portées")


if __name__ == "__main__":
    main()
