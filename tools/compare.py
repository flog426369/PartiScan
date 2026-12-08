"""Reads a real score and produces an image: original | engraved result.
Usage: python tools/compare.py input output.png"""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from partiscan.musicxml_export import to_musicxml  # noqa: E402
from partiscan.project import Project  # noqa: E402
from partiscan.timing import bad_timing  # noqa: E402


def render(score, width=1400):
    import cairosvg
    import verovio
    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "adjustPageHeight": True, "breaks": "encoded", "footer": "none",
                   "scale": 40})
    tk.loadData(to_musicxml(score))
    ims = []
    for i in range(tk.getPageCount()):
        png = cairosvg.svg2png(bytestring=tk.renderToSVG(i + 1).encode(), output_width=width)
        im = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
        a = im[:, :, 3:4] / 255.0
        ims.append((im[:, :, :3] * a + 255 * (1 - a)).astype(np.uint8))
    return np.vstack(ims) if ims else np.full((100, width, 3), 255, np.uint8)


def main():
    src, out = sys.argv[1], sys.argv[2]
    pr = Project()
    pr.import_file(src)
    w = pr.read_pages(pr.pages)
    sc = pr.score
    print(src, "→", len(sc.parts), "portées,", len(sc.parts[0].measures) if sc.parts else 0, "mesures,",
          len(bad_timing(sc)), "mesures fausses")
    for x in w:
        print("  !", x)
    orig = cv2.cvtColor(pr.load_page_gray(pr.pages[0]), cv2.COLOR_GRAY2BGR)
    W = 1400
    orig = cv2.resize(orig, (W, int(orig.shape[0] * W / orig.shape[1])), interpolation=cv2.INTER_AREA)
    res = render(sc, W)
    h = max(orig.shape[0], res.shape[0])
    pad = lambda im: np.vstack([im, np.full((h - im.shape[0], W, 3), 255, np.uint8)])  # noqa: E731
    cv2.imwrite(out, np.hstack([pad(orig), np.full((h, 10, 3), 120, np.uint8), pad(res)]))
    pr.close()


if __name__ == "__main__":
    main()
