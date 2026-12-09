"""Draws icon.svg at every size of a macOS iconset (then: iconutil -c icns PartiScan.iconset).

    python packaging/macos/make_iconset.py <output folder PartiScan.iconset>"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def main() -> int:
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    _app = QGuiApplication(sys.argv[:1])  # noqa: F841
    r = QSvgRenderer(os.path.join(ROOT, "icon.svg"))
    if not r.isValid():
        raise SystemExit("icon.svg could not be read")
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            px = size * scale
            img = QImage(px, px, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            r.render(p)
            p.end()
            name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
            img.save(os.path.join(out, name))
    print("iconset:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
