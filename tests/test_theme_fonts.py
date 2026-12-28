"""Type scale: the interface uses only the sizes named in theme.FONT_SIZES."""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.theme import FONT_SIZES  # noqa: E402

GUI = os.path.join(os.path.dirname(__file__), "..", "partiscan", "gui")
# HTML report and SVG of the score: sizes of their own
EXEMPT = {"stats_dashboard.py", "score_view.py"}


def test_font_sizes_on_scale():
    allowed = set(FONT_SIZES.values())
    bad = []
    for p in glob.glob(os.path.join(GUI, "*.py")):
        if os.path.basename(p) in EXEMPT:
            continue
        s = open(p, encoding="utf-8").read()
        for m in re.finditer(r"font-size:\s*(\d+)(px|pt)", s):
            if m.group(2) == "pt" or int(m.group(1)) not in allowed:
                bad.append(f"{os.path.basename(p)}: {m.group(0)}")
    assert not bad, bad
