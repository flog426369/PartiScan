"""Application icon: a drawing of its own at every small size, in the window and in icon.ico."""
import os
import struct

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SMALL = {16, 20, 24, 32, 40, 48}


def test_window_icon_has_small_drawings():
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])  # noqa: F841
    from partiscan.gui.main_window import _app_icon
    sizes = set(_app_icon().availableSizes())
    assert {QSize(s, s) for s in SMALL | {256}} <= sizes


def test_ico_sizes():
    with open(os.path.join(ROOT, "icon.ico"), "rb") as f:
        data = f.read()
    n = struct.unpack_from("<HHH", data)[2]
    sizes = set()
    for i in range(n):
        w, _h, _c, _r, _p, _b, size, pos = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        sizes.add(w or 256)
        assert data[pos:pos + 8] == b"\x89PNG\r\n\x1a\n" and pos + size <= len(data)
    assert SMALL | {64, 128, 256} <= sizes
