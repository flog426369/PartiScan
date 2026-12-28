"""Rests of several measures: the same wide bar whatever their number of measures."""
import re

import pytest

from partiscan.gui.score_view import verovio_options
from partiscan.model import Score

XML = """<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>A</part-name>
</score-part></part-list><part id="P1">%s</part></score-partwise>"""


def _measures(n):
    out = ""
    for k in range(n):
        attrs = "" if k else (f"<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
                              f"<clef><sign>G</sign><line>2</line></clef><measure-style><multiple-rest>{n}</multiple-rest>"
                              "</measure-style></attributes>")
        out += f'<measure number="{k + 1}">{attrs}<note><rest measure="yes"/><duration>4</duration></note></measure>'
    return XML % out


@pytest.mark.parametrize("one_line", [False, True])
def test_same_bar_for_every_number(one_line):
    verovio = pytest.importorskip("verovio")
    shapes = set()
    for n in (2, 3, 4, 5, 12):
        tk = verovio.toolkit()
        opts = verovio_options(Score(), 900, 40, one_line, one_line)
        assert opts["multiRestStyle"] == "block"
        tk.setOptions(opts)
        assert tk.loadData(_measures(n))
        g = re.search(r'<g[^>]*class="multiRest[^"]*".*?</g>', tk.renderToSVG(1), re.S).group(0)
        shapes.add(tuple(re.findall(r"<(path|rect|polygon|use)\b", g))[:3])
    assert len(shapes) == 1 and shapes != {()}, shapes
