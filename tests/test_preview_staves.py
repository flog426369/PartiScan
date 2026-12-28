"""Preview of a page before the reading: staves proposed as the reading assigns them, those without an instrument in
the list left in red at their place."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")

from partiscan.layout import guess_layout  # noqa: E402

FIRST = ["1. 2. Flöte", "Piccolo", "1. Oboe", "Engl. Horn", "1. Clarinette in B", "2.Clarinette in B",
         "Bassclarinette in B", "1.2. Fagott", "1. Violine", "2. Violine", "Viola", "Violoncelle", "zu drei",
         "gleichen Theilen", "Contrabässe", "zu drei", "gleichen Theilen"]
PAGE3 = ["Fl. 1.2.", "1.0bf", "EngQ Horn", "1.Clar in B", "Basscl. in B", "Trp. 1.2.", "Trp. Sin B", "2.VIol.", "",
         "Celli", "", "", "Bässe", ""]


def _info(labs):
    names = {k: x for k, x in enumerate(labs) if x}
    return {"systems": [list(range(len(labs)))], "labels": names, "raw": names, "clefs": {}, "groups": {},
            "lines": [5] * len(labs), "boxes": [(0, 100 * k, 900, 40, 0) for k in range(len(labs))], "layer": False}


def _names(info, specs):
    from partiscan.gui.pre_assign import assign_system
    return [None if k is None else specs[k].full_name().split(" div")[0] for k in assign_system(info, 0, specs)[3]]


WANT = ["Flûte 1.2", "Hautbois 1", "Cor anglais", "Clarinette 1", "Clarinette basse", None, None, "Violon 2",
        "Violoncelle", "Violoncelle", "Violoncelle", "Contrebasse", "Contrebasse", "Contrebasse"]


def test_unknown_instrument_shifts_nothing_then_joins_the_list():
    from partiscan.gui.arrivals import find
    specs = list(guess_layout([len(FIRST)], FIRST, "").specs)
    page = _info(PAGE3)
    assert _names(page, specs) == WANT
    later = _info([x.replace("Trp. 1.2.", "Trp. in F 1.2.") for x in PAGE3])
    new = find([(0, _info(FIRST)), (2, page), (3, later)], specs, range(len(specs)))
    assert [(a["spec"].full_name(), a["spec"].instrument_key, a["after"]) for a in new] == \
        [("Trompette 1.2", "F", 7), ("Trompette 3", "Bb", 7)]
    full = specs[:8] + [a["spec"] for a in new] + specs[8:]
    assert _names(page, full) == WANT[:5] + ["Trompette 1.2", "Trompette 3"] + WANT[7:]


def test_free_staves_stay_at_their_place():
    from partiscan.gui.system_instruments import place_owners
    assert place_owners([0, 1, 4], [0, 1, None, 4]) == [0, 1, None, 4]
    assert place_owners([1, 4], [0, 1, 2, 4]) == [None, 1, None, 4]
    assert place_owners([0, 1, 2, 4], [0, 1, None, 4]) == [0, 1, 2, 4]
    assert place_owners([0, 0, 4], [0, 1, None, 4]).count(None) == 1


def test_braces_follow_the_ignored_staves():
    from partiscan.gui.pre_assign import _without
    info = dict(_info(["Fl.", "Hrf.", "", "Vl."]), groups={0: [(1, 2, "brace"), (0, 3, "bracket")]})
    der = _without(info, [[0, 0, 900, 40]])
    assert der["groups"] == {0: [(0, 1, "brace")]} and der["raw"] == {0: "Hrf.", 2: "Vl."}


def test_one_staff_for_two_instruments_of_the_list():
    """Two staves of flutes on page 1, then "Fl. I. II." in front of a single one. The staves below
    kept their instruments one step too low (violin 1 given to the bassoons)."""
    from partiscan.gui.pre_assign import assign_system
    first = ["Flauto I.", "Flauto II. (Fl. piccolo)", "Oboi I. II.", "Clarinetti I. II. A", "Fagotti I. II.",
             "Corni I. II. E", "Corni III. IV. C", "Violini I.", "Violini II.", "Viole", "Violoncelli", "Contrabassi"]
    specs = list(guess_layout([len(first)], first, "").specs)
    assert [(s.full_name(), s.instrument_key) for s in specs[3:7]] == [
        ("Clarinette 1.2", "A"), ("Basson 1.2", "C"), ("Cor 1.2", "E"), ("Cor 3.4", "C")]
    for flutes in ("Fl. I.II.", "F1.I.II.", "Fl.I.II."):
        for clef in ("", "G"):
            info = _info([flutes, "Ob. I. II.", "Fag. I.II.", "Viol. I.", "Viol. II.", "Vle", "Vcl.", "Cb."])
            if clef:
                info["clefs"] = dict(enumerate("GGFGGCFF"))
            counts, _u, there, per, shared = assign_system(info, 0, specs)
            assert per == [0, 2, 4, 7, 8, 9, 10, 11] and sum(counts.values()) == len(per)
            assert shared == [(0, [1], True)] and 1 in there
    assert _names(_info(["Cor. III. IV. C", "Viol. I.", "Viol. II."]), specs) == ["Cor 3.4", "Violon 1", "Violon 2"]


def test_roman_numbers_then_the_key_alone():
    from partiscan import dictionaries as dic
    for lb, want in (("Cor. I. II. E", ("Horn", "E", [1, 2])), ("Cor. III.IV. C", ("Horn", "C", [3, 4])),
                     ("Cl.I.II. A", ("Clarinet", "A", [1, 2])), ("Trbe I. II.E", ("Trumpet", "E", [1, 2])),
                     ("Corni I. II.", ("Horn", "", [1, 2])), ("Corni in F III.IV", ("Horn", "F", [3, 4])),
                     ("Timp. A, E, H", ("Timpani", "", []))):
        ins, key, nums = dic.match_instrument(lb)
        assert (ins["name"], key, list(nums)) == want, lb
