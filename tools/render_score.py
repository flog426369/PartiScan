"""Renders the result of a reading (PDF/images or MusicXML) to PNG with Verovio, with the
same options as the editor.

Usage: python tools/render_score.py input.pdf output_prefix [--pages 1-3] [--width 1400] [--auto]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def main():
    src, out = sys.argv[1], sys.argv[2]
    width = int(sys.argv[sys.argv.index("--width") + 1]) if "--width" in sys.argv else 1400
    from partiscan.gui.score_view import verovio_options
    from partiscan.musicxml_export import to_musicxml
    if src.lower().endswith((".xml", ".musicxml")):
        from partiscan.musicxml_import import load_musicxml
        score = load_musicxml(src)
    else:
        from partiscan.project import Project
        pr = Project()
        pr.import_file(src)
        pages = pr.pages
        if "--pages" in sys.argv:
            a, b = sys.argv[sys.argv.index("--pages") + 1].split("-")
            pages = pages[int(a) - 1:int(b)]
        pr.read_pages(pages)
        score = pr.score
    import cairosvg
    import verovio
    verovio.enableLog(False)
    tk = verovio.toolkit()
    original = "--auto" not in sys.argv
    if "--score" in sys.argv:
        score.kind = "score"
    opts = verovio_options(score, width, 40, original)
    tk.setOptions(opts)
    tk.loadData(to_musicxml(score, with_ids=True, layout=opts["breaks"] == "encoded"))
    for i in range(min(3, tk.getPageCount())):
        cairosvg.svg2png(bytestring=tk.renderToSVG(i + 1).encode(), write_to=f"{out}_{i + 1}.png",
                         background_color="white")
        print(f"{out}_{i + 1}.png")


if __name__ == "__main__":
    main()
