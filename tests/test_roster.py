"""Names of the staves of a scan: violins only partly named, new instruments refused or accepted, names of all
the pages used by the reading."""
import os
import sys
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan.layout import spec_from_label, staff_targets  # noqa: E402


def _short(labels):
    """(instrument, first number) of each staff once the names are completed."""
    out = []
    for lb in dic.complete_bare_numbers(labels):
        ins, _t, nums = dic.match_instrument(lb) if lb else (None, "", [])
        out.append((ins["name"] if ins else "") + (str(nums[0]) if nums else ""))
    return out


@pytest.mark.parametrize("label, name", [
    ("V1ol.II.", "Violin"), ("V₁ol", "Violin"), ("ViolL (get.)", "Violin"), ("Kiar. in A.", "Clarinet"),
    ("k1.F1.", "Piccolo"), ("k1.Fl.", "Piccolo"), ("Fug.", "Bassoon"), ("Vc1. K.B.", "Cello"), ("Tbr.", "Tambourine"),
    ("Vtie", "Viola"), ("Ai pa", "Harp"), ("Klar. in A.", "Clarinet"), ("Viol.", "Violin"), ("Fl.", "Flute")])
def test_misread_names(label, name):
    assert dic.match_instrument(label)[0]["name"] == name


def test_violins_named_by_a_number_only():
    assert _short(["Fag.", "", "II.", "Br.", "Vcl."]) == ["Bassoon", "Violin1", "Violin2", "Viola", "Cello"]
    assert _short(["Pk.", "1.", "V1ol. II.", "Br."]) == ["Timpani", "Violin1", "Violin2", "Viola"]
    assert _short(["Arpa", "", "", "V-le", "Vc."])[1:3] == ["Violin1", "Violin2"]
    assert _short(["Fag.", "", "Viol.", "Br.", "Vcl."])[1:3] == ["Violin1", "Violin2"]
    assert _short(["Fag.", "", "Viol. II.", "Br."]) == ["Bassoon", "Violin1", "Violin2", "Viola"]
    # the second horn just above the violas; first violins already named higher
    assert _short(["Hr. I", "II", "Br."])[1] == "Horn2"
    assert _short(["Viol. I", "Fl.", "", "Viol. II"])[2] == ""


def test_divided_violins_named_in_the_middle_of_their_staves():
    one, two = ["Violin1"] * 4, ["Violin2"] * 4
    assert _short(["Fag.", "", "Viol.I.", "Viol.I.", "", "", "Viol.II.", "Viol.II.", ""]) == ["Bassoon"] + one + two
    assert _short(["Klar.", "", "", "Viol.I.", "Viol.I.", "", "", "Viol.II.", "Viol.II.", ""]) == ["Clarinet", ""] + one + two
    assert _short(["", "Viol.I.", "Viol.I.", "", "", "V1ol.II.", "", "", "Br."]) == one + two + ["Viola"]
    # not a centred name: left as it is
    assert _short(["Fag.", "Viol.I.", "", "Viol.II.", ""]) == ["Bassoon", "Violin1", "", "Violin2", ""]
    assert _short(["Viol.I.", "(get.)", "Viol.II.", "Br."]) == ["Violin1", "Violin1", "Violin2", "Viola"]


def test_exact_name_of_an_absent_instrument():
    specs = [spec_from_label(x, x) for x in ("Bassoon", "Trombone", "Violin")]
    assert staff_targets("Trp. in E.", specs) == []   # a trumpet, not the trombone
    assert staff_targets("Fl.", specs + [spec_from_label("kl.Fl.")]) == []   # a flute, not the piccolo
    assert staff_targets("Vh. in E.", specs + [spec_from_label("Vcl.")]) == []
    assert staff_targets("F1.", [spec_from_label(x) for x in ("Hob.", "Fag.", "Cor")]) == []   # ("F": not the bassoon)
    assert staff_targets("Trom.", specs) == [(1, "direct", 0)]
    assert staff_targets("Trp. in E.", specs + [spec_from_label("Trp.", "Trp.")])[0][0] == 3


def test_name_safe_enough_for_a_new_instrument():
    def sure(lb):
        return dic.sure_name(lb, dic.match_instrument(lb)[0])
    assert all(sure(x) for x in ("Harfe", "Trgl.", "2 Klarinetten in A.", "Petite Flûte (joue aussi la Fl. 2)", "Fl."))
    assert not any(sure(x) for x in ("bes e.", "Gua.", "Ber."))


def test_short_names_seen_on_several_systems():
    assert dic.recurring_short_names([["Fl.", "Pk."], ["F1.", "ON"], ["ON", "Ab."]]) == {"Flute"}
    # twice on one system: one sight only
    assert dic.recurring_short_names([["Pk.", "Pk."], ["", ""]]) == set()


def _read(labels, specs, short=()):
    from partiscan.model import PageImage, Part, Score
    from partiscan.omr import engine as E
    page = PageImage(3, "x.pdf", 0, "p.png", 2000, 3000)
    page.quality = "scan"
    n = len(labels)
    res = {k: types.SimpleNamespace(clef=None, key=None, staff=types.SimpleNamespace(n_lines=5, index=k)) for k in range(n)}
    pr = types.SimpleNamespace(page=page, instrument_names={k: v for k, v in enumerate(labels) if v},
                               staves=types.SimpleNamespace(groups={}))
    sp = [spec_from_label(x, x) for x in specs]
    parts = [Part(id=f"P{k}", name=s.name) for k, s in enumerate(sp)]
    old = E._staff_measures
    E._staff_measures = lambda *a, **k: []
    try:
        E._assemble_system_by_name(Score(), parts, sp, {"_short_names": set(short)}, pr, 0, list(range(n)), res, False, [])
    except (ValueError, AttributeError, IndexError):
        pass   # (no measure: the end of the assembly has nothing to align)
    finally:
        E._staff_measures = old
    return [s.instrument for s in sp]


def test_reading_takes_a_recurring_short_name():
    names = ["Hautbois", "Clarinette", "Basson", "Cor", "Violon", "Alto", "Violoncelle"]
    odd = names[:4] + ["Pk."] + names[4:5] + ["Hp."] + names[5:]
    assert "Harp" not in _read(odd, names)
    assert "Harp" in _read(odd, names, {"Harp"})
    assert "Baritone Saxophone" not in _read(names[:4] + ["bes e."] + names[4:], names)


def test_first_reading_completes_the_list(monkeypatch):
    """Reading launched before the names are analysed: instruments of all pages added, once; none if they were taken out."""
    pytest.importorskip("PySide6.QtWidgets")
    from partiscan.gui import arrivals as A
    from partiscan.gui import pre_assign as PA
    from partiscan.model import PageImage, Score
    names = ["Flûte", "Hautbois", "Clarinette", "Basson", "Cor", "Violon", "Alto", "Violoncelle"]

    def info(labs):
        return {"systems": [list(range(len(labs)))], "labels": dict(enumerate(labs)), "clefs": {}, "layer": False,
                "lines": [5] * len(labs), "boxes": [(0, 100 * k, 900, 40, 0) for k in range(len(labs))]}
    pages = [PageImage(k, "x.pdf", k, f"p{k}.png", 2000, 3000) for k in range(3)]
    more = names[:5] + ["Hp."] + names[5:]
    monkeypatch.setattr(PA, "specs_of", lambda dlg: ([spec_from_label(x, x) for x in names], list(range(len(names)))))

    def win(asked):
        sc = Score()
        if asked:
            sc.ui_state["arrivals_asked"] = asked
        pr = types.SimpleNamespace(score=sc, pages=pages, is_part_page=lambda p: False, is_parts=lambda: False,
                                   names_known=dict)
        got = []
        dlg = types.SimpleNamespace(add_arrivals=got.extend, flush=lambda: True, _page=0)
        pane = types.SimpleNamespace(dialog=dlg, notice=types.SimpleNamespace(hide=lambda: None))
        w = types.SimpleNamespace(project=pr, bg=None, structure_pane=pane, _pre_read_dialog=lambda: dlg, _pre_info={
            PA._info_key(p): info(more if p.index else names) for p in pages})
        A.settle(w)
        return [a["spec"].instrument for a in got], pr
    for state in (None, "shown"):
        got, pr = win(state)
        assert got == ["Harp"] and pr.short_names == {"Harp"} and not A.pending(pr)
    assert win("no")[0] == []   # taken out


def _staff(words):
    ev = types.SimpleNamespace(lyrics=["la"], notes=[1])
    return [(0, ev)] * words


def test_characters_in_front_of_sung_staves():
    from partiscan.layout import _role_targets, role_spec
    from partiscan.omr.engine import _sung_names

    def page(*staves):
        return types.SimpleNamespace(
            instrument_names={k: n for k, (n, _w) in enumerate(staves)},
            results=[types.SimpleNamespace(staff=types.SimpleNamespace(index=k), events=_staff(w)) for k, (_n, w) in enumerate(staves)],
            staves=types.SimpleNamespace(systems=[list(range(len(staves)))]))
    got = _sung_names([page(("BRUNO", 5), ("Fag.", 9), ("bes e.", 0), ("xyz", 3)), page(("BRUNO", 0), ("LUC.", 8), ("1er Buv.", 9))])
    assert got == {"bruno", "luc", "1buv"}   # neither a bassoon with stray words, nor a text seen once
    sp = role_spec("FERN.")
    assert (sp.instrument, sp.display_label) == ("Voice", "FERN")
    assert _role_targets("FERN.", [spec_from_label("Flûte"), sp]) == [1]


def test_new_parts_of_the_same_neighbour_in_score_order():
    from partiscan.model import Part
    from partiscan.omr.engine import placement_order
    parts = [Part(id=str(k), name=n) for k, n in enumerate(["Cor", "Violon", "Timbales", "Cor div. 2", "Trompette"])]
    for p in parts[2:]:
        p._new_in, p._after, p._before = (0, 1), "0", "1"
    assert [parts[k].name for k in placement_order(parts)] == ["Cor", "Cor div. 2", "Trompette", "Timbales", "Violon"]


def test_arrivals_in_score_order_and_on_the_other_systems_of_the_first_page():
    pytest.importorskip("PySide6.QtWidgets")
    from partiscan.gui import arrivals as A
    from partiscan.gui import pre_assign as PA

    def info(*systems):
        labels, sy = {}, []
        for names in systems:
            sy.append(list(range(len(labels), len(labels) + len(names))))
            labels.update(dict(zip(sy[-1], names)))
        n = len(labels)
        return {"systems": sy, "labels": labels, "clefs": {}, "layer": False, "lines": [5] * n, "boxes": []}
    base = ["Hob.", "Klar. in A.", "Fag.", "Viol. I", "Viol. II", "Br.", "Vcl.", "K.B."]
    tutti = ["F1.", "Hob.", "Klar. in A.", "Vh. in E.", "Fag.", "Trp.I.II.", "Btb.", "Pk."] + base[3:]
    infos = [(0, info(["Klar. in A.", "Vh. in E.", "Fag.", "Br.", "Vcl."], base)), (1, info(["kl.Fl."] + tutti)), (2, info(tutti))]
    real, PA.specs_of = PA.specs_of, lambda dlg: ([spec_from_label(x, x) for x in base], list(range(len(base))))
    try:
        got = A._new(types.SimpleNamespace(_page=0), infos)
    finally:
        PA.specs_of = real
    assert [(a["spec"].instrument, a["page"], a["after"]) for a in got] == [
        ("Piccolo", 1, -1), ("Flute", 1, -1), ("Horn", 0, 1), ("Trumpet", 1, 2), ("Tuba", 1, 2), ("Timpani", 1, 2)]


def test_full_names_of_characters_above_the_singers():
    from partiscan.omr.engine import _sung_names
    names = ["Triangle", "Rosalba 1e cousine", "2º Buveur", "Sopranos", "Ténors", "Violons I", "DPaien"]
    pr = types.SimpleNamespace(instrument_names=dict(enumerate(names)), results=[],
                               staves=types.SimpleNamespace(systems=[list(range(len(names)))]))
    assert _sung_names([pr]) == {"rosalba1cousine", "2buveur"}
