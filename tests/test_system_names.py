"""Copy of the instruments of a system by the names of the staves (the staves vary from one system to
the next, "2 Ventilhörner in E." is then written "Vh. in E.")."""
from partiscan import dictionaries as dic
from partiscan.model import Part
from partiscan.system_names import match_names, plan, same_name

CL, CL2, H1, H2, FG, OB, VA = PARTS = [
    Part(id=str(k), name=n, instrument=i) for k, (n, i) in enumerate([
        ("Clarinette", "Clarinet"), ("Clarinette div. 2", "Clarinet"), ("Cor", "Horn"), ("Cor div. 2", "Horn"),
        ("Basson", "Bassoon"), ("Hautbois", "Oboe"), ("Alto", "Viola")])]
SRC = ["2 Klarinetten in A.", "2 Ventilhörner in E.", "2 Fagotte."]


def _plan(labels, now, src=SRC, to=(CL, H1, FG)):
    got = plan(src, list(to), labels, list(now), PARTS)
    return got and [(p.name, n) for p, n in got]


def test_horns_of_german_scores():
    for lb in ("2 Ventilhörner in E.", "Vh. in E.", "Wh. in E.", "2 Waldhörner in E.", "Wh.I in E."):
        assert dic.match_instrument(lb)[0]["name"] == "Horn", lb
    assert dic.match_instrument("Vib.")[0]["name"] == "Vibraphone"
    assert dic.match_instrument("Viol.II.")[2] == [2]


def test_same_name_in_full_or_abbreviated():
    assert same_name("2 Ventilhörner in E.", "Vh. in E.") and same_name("Klar. in A.", "2 Klarinetten in A.")
    assert not same_name("2 Ventilhörner in E.", "Wh. in E.")      # the other horns
    assert not same_name("Viol. I", "Viol. II") and not same_name("Viol. II.", "Viol.")
    assert not same_name("Fl.", "Fag.") and not same_name("", "")


def test_only_the_certain_names():
    assert match_names(SRC, ["Fl.", "Klar. in A.", "Vh. in E.", "Wh. in E.", "Fag."]) == [None, 0, 1, None, 2]
    assert match_names(["Viol."], ["Viol.", "Viol."]) == [None, None]   # which one?


def test_other_number_of_staves():
    labs = ["Hob.", "Klar. in A.", "Vh. in E.", "Fag.", "Br."]
    assert _plan(labs, [OB, CL, CL2, FG, VA]) == [("Hautbois", 1), ("Clarinette", 1), ("Cor", 1), ("Basson", 1),
                                                 ("Alto", 1)]
    assert _plan(labs, [OB, CL, H1, FG, VA]) is None               # already right


def test_staff_beside_becomes_the_next_one():
    labs = ["Klar. in A.", "Vh. in E.", "Wh. in E.", "Fag."]
    assert _plan(labs, [CL, CL2, H1, FG]) == [("Clarinette", 1), ("Cor", 2), ("Basson", 1)]


def test_system_left_as_it_is_when_an_instrument_would_be_taken_twice():
    # the horn is on a staff that is not one of horns, or has no name
    assert _plan(["Klar. in A.", "Vh. in E.", "Hob.", "Fag."], [CL, CL2, H1, FG]) is None
    assert _plan(["Klar. in A.", "Vh. in E.", "", "Fag."], [CL, CL2, H1, FG]) is None
    assert _plan(["Wh. in E.", "Klar. in A.", "Vh. in E.", "Fag."], [H1, CL, CL2, FG]) is None
