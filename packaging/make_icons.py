"""Draws every icon file of PartiScan from the three SVG drawings of the root folder.

icon.svg is the full drawing (48 px and more); icon-32.svg and icon-16.svg are simplified
drawings, aligned on the pixels, for the title bar, the taskbar and the lists of files.

    python packaging/make_icons.py      (writes icon.ico and partiscan/gui/icon*.png)"""
from __future__ import annotations

import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
GUI_SIZES = (16, 20, 24, 32, 40, 48)     # beside icon.png (256 px)


def drawing(px: int) -> str:
    """SVG file to use for an icon of px pixels."""
    name = "icon-16.svg" if px <= 20 else "icon-32.svg" if px < 48 else "icon.svg"
    return os.path.join(ROOT, name)


def render(px: int) -> QImage:
    r = QSvgRenderer(drawing(px))
    if not r.isValid():
        raise SystemExit(f"{drawing(px)} could not be read")
    img = QImage(px, px, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    return img


def png(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(path: str) -> None:
    images = [(s, png(render(s))) for s in ICO_SIZES]
    pos = 6 + 16 * len(images)
    head = struct.pack("<HHH", 0, 1, len(images))
    for s, data in images:
        head += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), pos)
        pos += len(data)
    with open(path, "wb") as f:
        f.write(head + b"".join(d for _s, d in images))


def main() -> int:
    _app = QGuiApplication(sys.argv[:1])  # noqa: F841
    write_ico(os.path.join(ROOT, "icon.ico"))
    gui = os.path.join(ROOT, "partiscan", "gui")
    render(256).save(os.path.join(gui, "icon.png"))
    for s in GUI_SIZES:
        render(s).save(os.path.join(gui, f"icon_{s}.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
