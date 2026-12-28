"""Full score named on its first page only: a viola clef misread as a bass clef does not move the strings by one staff,
"Basso" under the cellos is the double basses, and a staff whose lines rise and fall is found."""
import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan.layout import spec_from_label, staff_targets  # noqa: E402
from partiscan.model import Clef, Part  # noqa: E402
from partiscan.omr import engine  # noqa: E402
from partiscan.omr.staves import Staff, StaffLine, _recover_gap_staves  # noqa: E402

FIRST = ["Oboi.", "Fagotti.", "Corni in D.", "Violino I.", "Violino II.", "Viola.", "Violoncello.", "Basso."]


def _plan(labels, clefs, prev):
    specs = [spec_from_label(x, x) for x in labels]
    parts = [Part(id=f"P{k}", name=s.name) for k, s in enumerate(specs)]
    res = {k: types.SimpleNamespace(clef=Clef(c, 2) if c else None, key=None, events=[], staff=types.SimpleNamespace(n_lines=5))
           for k, c in enumerate(clefs)}
    plan, _u = engine._plan_by_alignment(list(range(len(clefs))), {}, specs, res, len(specs), parts, prev)
    return [plan[k][0][0][0] if plan[k][0] else None for k in range(len(clefs))]


def test_viola_clef_read_as_bass_clef():
    names = dic.neighbour_fix(FIRST)[0]
    clefs = ["G", "F", "G", "G", "G", "F", "F", "F"]
    for labels in (names, FIRST):   # (list of an older version: "Basso" as a basso continuo)
        for prev in (None, list(range(8))):
            assert _plan(labels, clefs, prev) == list(range(8))


def test_a_string_staff_really_absent():
    """Seven staves out of eight: without the violas when both last staves are in bass clef."""
    assert _plan(dic.neighbour_fix(FIRST)[0], ["G", "F", "G", "G", "G", "F", "F"], list(range(8))) == [0, 1, 2, 3, 4, 6, 7]


def test_basso_under_the_cellos():
    def names(labels):
        return [(dic.match_instrument(lb)[0] or {}).get("name", "") for lb in dic.neighbour_fix(labels)[0]]
    assert names(FIRST)[-1] == "Double Bass"
    assert names(["Violino I.", "Violino II.", "Viola.", "Basso."])[-1] == "Basso Continuo"
    assert names(["Oboe.", "Violoncello.", "Continuo."])[-1] == "Basso Continuo"
    # score read by an older version: the double basses stay with its basso continuo
    old = [spec_from_label(x, x) for x in FIRST]
    assert old[-1].instrument == "Basso Continuo" and staff_targets("Contrebasse", old) == [(7, "direct", 0)]


def _page(wave):
    d, w = 14, 2400
    img, staves = np.zeros((900, w), np.uint8), []
    xs = np.arange(100, w - 100)
    for t in (100, 250, 400, 550, 700):
        up = wave * np.sin(xs / 380) if t == 400 else 0 * xs
        for k in range(5):
            ys = np.round(t + k * d + up).astype(int)
            img[ys, xs] = img[ys + 1, xs] = img[ys + 2, xs] = 1
        if t != 400:
            staves.append(Staff([StaffLine(100, w - 100, 0.0, t + k * d + 1, 3) for k in range(5)], 100, w - 100, 3))
    return img, staves, d


def test_staff_whose_lines_rise_and_fall():
    for wave in (0, 12):
        img, staves, d = _page(wave)
        got = _recover_gap_staves(img, staves, d, 3)
        assert len(got) == 1 and abs(got[0].lines[2].ymid() - 429) < d
    img, staves, d = _page(12)
    img[380:480] = 0
    img[430:433, 100:2300] = 1   # a single line: no staff
    assert _recover_gap_staves(img, staves, d, 3) == []
