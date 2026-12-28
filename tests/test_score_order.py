"""Full score whose names are abbreviated, numbered in front ("1.2.Fl.") and printed once for divided strings (first
editions): each staff to its instrument, in the usual order of a full score."""
import os
import sys
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan.layout import guess_layout, may_name_a_staff, spec_from_label  # noqa: E402
from partiscan.model import Part  # noqa: E402
from partiscan.omr import engine  # noqa: E402


def _names(labels):
    return [(dic.match_instrument(lb)[0] or {}).get("name", "") if lb else "" for lb in labels]


@pytest.mark.parametrize("label, name, nums", [
    ("1.Fl.", "Flute", [1]), ("1. F1.", "Flute", [1]), ("1.2. FI.", "Flute", [1, 2]), ("1.2.0b.", "Oboe", [1, 2]),
    ("1.2,Clar. in B", "Clarinet", [1, 2]), ("1.Cl. in B", "Clarinet", [1]), ("Ctar. in B 2.", "Clarinet", [2]),
    ("1. Trmp.", "Trumpet", [1]), ("TA 1.2.", "Trumpet", [1, 2]), ("TA inF 1.2.", "Trumpet", [1, 2]),
     ("2.Violl", "Violin", [2]), ("1Viol.", "Violin", [1]),
    ("Violen", "Viola", []), ("Violine", "Violin", []), ("Cell1 geth.", "Cello", []), ("Contra- fag.", "Contrabassoon", []),
    ("Horn ln F 8.4.", "Horn", [3, 4]), ("Tamb. 1", "Tambourine", [1])])
def test_names_of_a_german_scan(label, name, nums):
    ins, _t, got = dic.match_instrument(label)
    assert ins is not None and ins["name"] == name and got == nums


def test_strings_divided_and_named_once():
    three = ["Cello"] * 3 + ["Double Bass"] * 3
    first = dic.neighbour_fix(["Viola", "Violoncelle", "zu drei", "gleichen Theilen", "Contrabässe", "zu drei",
                               "gleichen Theilen"])[0]
    assert _names(dic.divided_strings(first)) == ["Viola"] + three
    middle = dic.neighbour_fix(["Pauke", "", "Celli", "", "", "Bässe", ""])[0]
    assert _names(dic.divided_strings(middle)) == ["Timpani"] + three
    # inner brace seen: it decides
    assert _names(dic.divided_strings(["Viola", "", "Celli", "Cb."], [(1, 2, "brace", True)])) == [
        "Viola", "Cello", "Cello", "Double Bass"]
    # nothing certain: unchanged (violas without a name; unnamed staff under the cellos)
    for labels in (["Viol. II", "", "Vc.", "Cb."], ["Viola", "Vc.", ""], ["Viola", "", "Cello", "Cb."]):
        assert dic.divided_strings(labels) == labels


def test_no_basso_continuo_nor_tuba_among_the_strings():
    lay = guess_layout([9], ["1. Violine", "2. Violine", "Viola", "Violoncelle", "zu drei", "gleichen Theilen",
                             "Contrabässe", "zu drei", "gleichen Theilen"])
    assert [s.instrument for s in lay.specs] == ["Violin"] * 2 + ["Viola"] + ["Cello"] * 3 + ["Double Bass"] * 3
    assert _names(dic.neighbour_fix(["Viola", "Cello", "Bass"])[0])[2] == "Double Bass"
    assert _names(dic.neighbour_fix(["Trombone", "Bass", "Timpani"])[0])[1] == "Tuba"
    assert _names(dic.neighbour_fix(["1. Oboe", "Horn", "1. Clar."])[0])[1] == "English Horn"
    assert _names(dic.neighbour_fix(["Clar.", "Horn", "Fag."])[0])[1] == "Horn"


def test_numbers_whose_name_was_not_read():
    labels = ["1. Clar.", "1.2.", "3.4.", "1.Trp.", "1.Viol."]
    assert set(dic.unread_name_runs(labels)) == {1, 2}
    assert dic.complete_bare_numbers(labels)[1:3] == ["1.2.", "3.4."]
    assert not dic.unread_name_runs(["Horn 1.2.", "3.4.", "1.Trp."])   # the horns go on
    assert dic.match_instrument(dic.complete_bare_numbers(["Horn 1.3.", "in F 2.4.", "Tuba"])[1])[0]["name"] == "Horn"


def test_two_first_violins_divided():
    assert [dic.match_instrument(x)[2] for x in ["1.Viol. geth."] * 2] == [[1], [1]]
    assert dic.violin_pairs(["1.Viol. geth.", "1.Viol. geth."]) == ["", ""]


def test_unnamed_last_staves_are_not_the_trumpets():
    specs = [spec_from_label(x) for x in ("Fl.", "Viola", "Contrabass")] + [spec_from_label("", "Portée 4")]
    assert not may_name_a_staff("Trumpet", specs)
    assert may_name_a_staff("Oboe", specs[:1] + [spec_from_label("", "Portée 2")] + specs[1:3])


def _part(name, k):
    return Part(id=f"P{k}", name=name)


def test_new_instrument_at_its_usual_place_between_its_neighbours():
    # horns read under the bass clarinet, bassoons hidden; trumpets below them
    parts = [_part(n, k) for k, n in enumerate(["Clarinette basse", "Basson", "Violon 1", "Cor", "Harpe"])]
    pr = types.SimpleNamespace(_staff_part={(0, 0): 0, (0, 1): 3, (0, 2): 4, (0, 3): 2})
    for pi, idx in ((3, 1), (4, 2)):
        parts[pi]._new_in = (0, idx)
    engine._note_neighbours(parts, [3, 4], pr, 0, [0, 1, 2, 3])
    assert [parts[k].name for k in engine.placement_order(parts)] == [
        "Clarinette basse", "Basson", "Cor", "Harpe", "Violon 1"]


def test_unnamed_staff_among_the_strings_is_not_a_bassoon():
    specs = [spec_from_label(x) for x in ("Clar.", "Fag.", "Viol. I", "Viola", "Vcl.", "Kb.")]
    staff = types.SimpleNamespace(n_lines=5)
    res = {i: types.SimpleNamespace(clef=types.SimpleNamespace(sign=c), key=None, staff=staff)
           for i, c in enumerate("GGFF")}
    parts = [types.SimpleNamespace(measures=[]) for _ in specs]
    plan, _u = engine._plan_by_alignment([0, 1, 2, 3], {0: "Clar.", 1: "Viol. I", 3: "Kb."}, specs, res, len(specs),
                                         parts, None)
    assert plan[2][0][0][0] == 4


def test_a_wind_section_of_its_own_keeps_its_number():
    specs = [spec_from_label(x) for x in ("Fl. 1.2.", "Horn 1.2.", "Fag. 1.2.", "Viol. I")]

    def own(label, raw=None):
        sp = engine._own_section(label, label if raw is None else raw, specs)
        return sp.full_name() if sp is not None else None
    assert own("Fl. 3.") == spec_from_label("Fl. 3").full_name() == "Flûte 3"
    assert own("Horn in F 5.6.") == spec_from_label("Horn 5.6").full_name()
    assert own("Fag. 8.") == spec_from_label("Fag. 3").full_name()   # misread: there is no seventh bassoon
    # already in the score, strings, no number, number alone far from the others
    assert own("Fl. 2.") is None and own("Viol. 2.") is None and own("Fl.") is None and own("Fl. 5", raw="05.") is None
    specs[0].name = "Flute"
    assert own("Fl. 3.") == "Flute 3"   # named as the other flutes, in the language of the list
