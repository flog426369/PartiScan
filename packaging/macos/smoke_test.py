"""Smoke test of a built PartiScan (macOS .app, or the folder built by PyInstaller elsewhere).

    python packaging/macos/smoke_test.py <path to the PartiScan executable>

1. Engraves a short C major scale with Verovio and renders it to a 300 dpi PNG (Qt SVG renderer).
2. Runs the built executable without interface: PartiScan page.png -o out.musicxml
3. Checks that the MusicXML holds notes.
Runs with the Python environment used for the build (verovio and PySide6 installed)."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

SCALE = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list>
<part id="P1">{measures}</part></score-partwise>"""


def _measures() -> str:
    steps = ["C", "D", "E", "F", "G", "A", "B", "C"] * 2
    out = []
    for m in range(4):
        notes = "".join(
            f"<note><pitch><step>{s}</step><octave>{5 if (m * 4 + i) % 8 == 7 else 4}</octave></pitch>"
            f"<duration>1</duration><type>quarter</type></note>"
            for i, s in enumerate(steps[m * 4:m * 4 + 4]))
        attrs = ("<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats>"
                 "<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"
                 if m == 0 else "")
        out.append(f'<measure number="{m + 1}">{attrs}{notes}</measure>')
    return "".join(out)


def make_page(png: str) -> None:
    import re

    import verovio
    from PySide6.QtCore import QByteArray, QRectF, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    tk = verovio.toolkit()
    tk.setOptions({"pageWidth": 2100, "pageHeight": 2970, "scale": 60, "footer": "none", "header": "none"})
    tk.loadData(SCALE.format(measures=_measures()))
    svg = tk.renderToSVG(1)
    # Qt's SVG renderer skips nested <svg> elements: give the inner viewBox to the outer one
    view = re.search(r'<svg class="definition-scale"[^>]*viewBox="([^"]+)"[^>]*>', svg)
    svg = svg.replace(view.group(0), "<g>").replace("</svg>\n</svg>", "</g>\n</svg>")
    svg = re.sub(r"</svg>\s*</svg>\s*$", "</g></svg>", svg)
    svg = svg.replace('overflow="visible"', f'viewBox="{view.group(1)}"', 1)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])  # noqa: F841
    r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    img = QImage(2480, 3508, QImage.Format_RGB32)       # A4 at 300 dpi
    img.fill(Qt.white)
    p = QPainter(img)
    r.render(p, QRectF(0, 0, img.width(), img.height()))
    p.end()
    if not img.save(png):
        raise SystemExit("could not write " + png)


def main() -> int:
    exe = os.path.abspath(sys.argv[1])
    with tempfile.TemporaryDirectory() as d:
        png = os.path.join(d, "page.png")
        out = os.path.join(d, "out.musicxml")
        make_page(png)
        res = subprocess.run([exe, png, "-o", out], capture_output=True, text=True, timeout=900)
        print(res.stdout[-3000:])
        print(res.stderr[-3000:], file=sys.stderr)
        if res.returncode != 0 or not os.path.exists(out):
            print(f"FAILED: exit code {res.returncode}, no MusicXML", file=sys.stderr)
            return 1
        notes = [n for n in ET.parse(out).iter() if n.tag.endswith("note")]
        pitched = [n for n in notes if n.find("pitch") is not None]
        print(f"MusicXML: {len(notes)} notes, {len(pitched)} with a pitch")
        if len(pitched) < 8:
            print("FAILED: too few notes recognised", file=sys.stderr)
            return 1
    print("Smoke test OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
