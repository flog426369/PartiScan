"""Staves ignored (or read again) on a page analysed before reading: analysis derived at once, without a
new detection."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.gui.pre_assign import derived_info  # noqa: E402


def _key(removed):
    return (1, "p.png", (), "{}", "{}", (), tuple(tuple(r) for r in removed), ((0, 900),))


INFO = {"systems": [[0, 1, 2], [3, 4]], "labels": {0: "Fl.", 1: "Trp", 2: "Hn", 3: "Vl", 4: "Vc"},
        "clefs": {0: "G", 3: "G", 4: "F"}, "lines": [5, 5, 1, 5, 5],
        "boxes": [(100, 90, 600, 60, 0), (100, 170, 600, 60, 0), (20, 250, 60, 60, 0), (100, 490, 600, 60, 1),
                  (100, 570, 600, 60, 1)]}


def test_ignored_staff_removed_without_detection():
    cache = {_key([]): INFO}
    der = derived_info(cache, _key([[10, 260, 90, 300]]))      # the small staff in the margin ignored
    assert der["systems"] == [[0, 1], [2, 3]] and len(der["boxes"]) == 4
    assert der["labels"] == {0: "Fl.", 1: "Trp", 2: "Vl", 3: "Vc"} and der["clefs"] == {0: "G", 2: "G", 3: "F"}
    assert der["lines"] == [5, 5, 5, 5]
    # a whole system ignored: it disappears
    der = derived_info(cache, _key([[90, 480, 710, 560], [90, 560, 710, 640]]))
    assert der["systems"] == [[0, 1, 2]]


def test_staff_read_again_needs_an_analysis_holding_it():
    cache = {_key([[10, 260, 90, 300]]): dict(INFO, boxes=INFO["boxes"][:2] + INFO["boxes"][3:])}
    assert derived_info(cache, _key([])) is None             # not held: complete analysis
    cache[_key([])] = INFO
    assert derived_info(cache, _key([[10, 260, 90, 300]])) is not None
    other = (1, "p.png", (), "{}", "{}", (), (), ((0, 150), (151, 900)))
    assert derived_info({_key([]): INFO}, other) is None     # systems changed: complete analysis


def test_first_ignored_staff_writes_the_systems_down():
    """First staff ignored on a page with the systems of the detection: the systems are written down
    (manual_systems) at the same time; the analysis already done is still used if they group the staves
    as it does (first "Ignore" of a page without a new detection)."""
    auto = (1, "p.png", (), "{}", "{}", (), (), ())
    cache = {auto: INFO}
    same = (1, "p.png", (), "{}", "{}", (), ((10, 260, 90, 300),), ((50, 400), (401, 700)))
    der = derived_info(cache, same)
    assert der is not None and der["systems"] == [[0, 1], [2, 3]]
    other = (1, "p.png", (), "{}", "{}", (), ((10, 260, 90, 300),), ((50, 150), (151, 700)))
    assert derived_info(cache, other) is None             # other systems: complete analysis
