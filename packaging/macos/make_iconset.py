"""Draws the icon at every size of a macOS iconset (then: iconutil -c icns PartiScan.iconset).

    python packaging/macos/make_iconset.py <output folder PartiScan.iconset>"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from PySide6.QtGui import QGuiApplication  # noqa: E402

from make_icons import render  # noqa: E402


def main() -> int:
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    _app = QGuiApplication(sys.argv[:1])  # noqa: F841
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            px = size * scale
            name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
            render(px).save(os.path.join(out, name))
    print("iconset:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
