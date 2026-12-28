"""Names printed in front of the staves: doubtful ones, answers proper to the score, staves given afterwards."""
import copy
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import dictionaries as dic  # noqa: E402
from partiscan import names_apply, score_names as N  # noqa: E402
from partiscan.model import BBox, Clef, Event, Measure, Note, PageImage, Part, Pitch, Score, StaffInfo  # noqa: E402

BASE = ["Fl.", "Ob.", "Clar.", "Fag.", "Horn", "Pauke", "Harfe", "1. Viol.", "2. Viol.", "Viola", "Cello", "Bass"]


@pytest.fixture(autouse=True)
def _no_learned(monkeypatch):
    monkeypatch.setattr(dic, "_learned", {})


def info(names, layer=False):
    n = len(names)
    return {"systems": [list(range(n))], "labels": {k: x for k, x in enumerate(names) if x}, "clefs": {},
            "raw": {k: x for k, x in enumerate(names) if x}, "lines": [5] * n, "layer": layer,
            "boxes": [(0, 100 * k, 900, 40, 0) for k in range(n)]}


def survey(*pages, known=None, layer=False):
    return N.survey([(k, info(p, layer)) for k, p in enumerate(pages)], known)


def changed(at, name, base=BASE):
    out = list(base)
    out[at] = name
    return out


def one(s):
    assert len(s.doubts) == 1, [(d.shown, d.why) for d in s.doubts]
    return s.doubts[0]


def test_usual_names_ask_nothing():
    plain = BASE[:-1] + ["K.B."]
    s = survey(plain, plain, plain)
    assert not s.doubts and s.sure_staves == 36 and s.unnamed == 0
    assert dict(s.sure)["Violin"] == 6
    assert survey(["Fl.", "", "Clar."]).unnamed == 1


def test_bass_under_the_cellos_is_one_question():
    d = one(survey(BASE, changed(-1, "Bässe"), BASE))
    assert d.why == "context" and d.choices[0] == N.Choice(ins="Double Bass")
    assert set(d.shown) == {"Bass", "Bässe"} and len(d.places) == 3
    assert "Tuba" in [c.ins for c in d.choices]


@pytest.mark.parametrize("at, name, ins", [(6, "Horfo", "Harp"), (1, "Oh. I.", "Oboe"), (7, "1. Niot. unis.", "Violin")])
def test_misread_name_is_the_one_read_elsewhere(at, name, ins):
    plain = BASE[:-1] + ["K.B."]
    d = one(survey(plain, plain, plain, changed(at, name, plain)))
    assert (d.why, d.choices[0]) == ("misread", N.Choice(ins=ins)) and d.places == [(3, 0, at)]


def test_section_number_that_cannot_be():
    plain = BASE[:-1] + ["K.B."]
    d = one(survey(plain, changed(3, "Fag. 8.", plain)))
    assert d.why == "number" and d.choices[0] == N.Choice(ins="Bassoon", num=(3,))
    assert not survey(changed(3, "Fag. 1. 2.", plain), changed(4, "Horn 7. 8.", plain)).doubts


def test_staff_of_two_instruments():
    plain = BASE[:-1]
    d = one(survey(changed(-1, "Vcl. K.B.", plain)))
    assert d.why == "two" and d.choices[0] == N.Choice(ins="Cello", also="Double Bass")
    assert N.two_instruments("Alto Flute") == () and N.two_instruments("Petite flûte") == ()


def test_singer_above_the_strings():
    plain = BASE[:-1] + ["K.B."]
    pages = [plain[:7] + ["BRUNO"] + plain[7:]] * 2
    d = one(survey(*pages))
    assert d.why == "singer" and d.choices[0].kind == N.SINGER
    # digital page: the name of the character is right
    assert not survey(*[plain[:7] + ["Gonzalès"] + plain[7:]] * 2, layer=True).doubts


def test_text_and_numbers_are_not_names():
    plain = BASE[:-1] + ["K.B."]
    assert not survey(changed(8, "geth.", plain), changed(3, "in F 3.4.", plain), changed(1, "II.", plain)).doubts


def test_key_in_parentheses():
    for lb, ins in (("Hr. (C)", "Horn"), ("Hr. (F)(", "Horn"), ("Cl. (la)", "Clarinet")):
        assert dic.match_instrument(lb)[0]["name"] == ins
    assert dic.match_instrument("Clarinette (Si♭) 1")[1:] == ("Bb", [1])


def test_answer_is_kept_with_the_score_and_forgotten():
    sc = Score()
    N.set_answer(sc, ["bass"], N.Choice(ins="Tuba"))
    again = Score.from_dict(sc.to_dict()) if hasattr(Score, "from_dict") else copy.deepcopy(sc)
    assert N.answers(again) == {"bass": N.Choice(ins="Tuba")}
    N.set_answer(sc, ["bass"], None)
    assert N.answers(sc) == {} and N.STORE not in sc.ui_state


def test_rewrite_keeps_key_and_numbers():
    ob, none = N.Choice(ins="Oboe"), N.Choice(N.NOT_A_NAME)
    assert N.rewrite("Oh. II.", ob) == "Hautbois 2"
    assert N.rewrite("Fag. 8.", N.Choice(ins="Bassoon", num=(3,))) == "Basson 3"
    m = dic.match_instrument(N.rewrite("Crn in A 1.2.", N.Choice(ins="Cornet")))
    assert (m[0]["name"], m[1], m[2]) == ("Cornet", "A", [1, 2])
    assert N.rewrite("Tempo", none) == "" and N.rewrite("zu drei", none) == "zu drei"


def test_every_instrument_can_be_an_answer():
    for e in dic.load()["instruments"]:
        assert dic.match_instrument(N.rewrite("Zzz. 1.", N.Choice(ins=e["name"])))[0]["name"] == e["name"]


def test_answer_changes_the_preview_not_the_names_read():
    i = info(changed(-1, "Bass"))
    N.apply_info(i, {"bass": N.Choice(ins="Tuba")})
    assert i["labels"][11] == "Tuba" and i["read"][11] == "Bass"
    N.apply_info(i, {})
    assert i["labels"][11] == "Bass"
    i = info(BASE[:7] + ["BRUNO"] + BASE[7:])
    N.apply_info(i, {"bruno": N.Choice(N.SINGER)})
    assert i["singers"] == {7}


# ------------------------------------------------------------------ staves already in the score
def score(rows, parts, n_sys=2):
    """rows: for each system, [(part, name read)]."""
    ps = [Part(id=f"P{k}", name=dic.display_name(i), instrument=i) for k, i in enumerate(parts)]
    staves, page = [], PageImage(index=0, source="x")
    for s, row in enumerate(rows):
        where = {pi: (k, lb) for k, (pi, lb) in enumerate(row)}
        for k, (_pi, lb) in enumerate(row):
            y = 100 + s * 1000 + k * 100
            staves.append(StaffInfo(lines=[y + 10 * j for j in range(5)], x0=100, x1=900, system=s, label=lb))
        for pi, p in enumerate(ps):
            m = Measure(number=str(s + 1), new_system=s > 0, events=[Event(kind="rest", duration_type="whole",
                                                                         measure_rest=True)])
            if pi in where:
                k = where[pi][0]
                m.staff_index = len(staves) - len(row) + k
                m.bbox = BBox(page=0, x=100, y=100 + s * 1000 + k * 100, w=800, h=40)
                m.events = [Event(duration_type="whole", notes=[Note(pitch=Pitch("CDEFGAB"[pi], 4))])]
            if s == 0:
                m.clef, m.key, m.time = Clef("G", 2), 0, (4, 4)
            p.measures.append(m)
    page.staves = staves
    return Score(parts=ps, kind="score", pages=[page])


def editor(sc):
    from partiscan.editing import Editor
    return Editor(sc)


def where(sc, ins):
    return [[(p.measures[s].events[0].notes[0].pitch.step if p.measures[s].bbox is not None else None)
             for s in range(len(p.measures))] for p in sc.parts if p.instrument == ins]


def test_staff_given_to_the_instrument_of_the_answer():
    sc = score([[(0, "Fl."), (1, "Horfo")], [(0, "Fl."), (2, "Harfe")]], ["Flute", "Horn", "Harp"])
    d = names_apply.apply(editor(sc), {"horfo": N.Choice(ins="Harp")})
    assert d.moved == 1 and not d.left
    assert where(sc, "Harp") == [["D", "E"]]


def test_staff_already_followed_by_the_reading_is_left():
    sc = score([[(0, "Fl."), (1, "Horfo")]], ["Flute", "Horn", "Harp"])
    known = {"horfo": N.Choice(ins="Harp")}
    assert names_apply.apply(editor(sc), known, used=known).moved == 0


def test_part_made_from_the_name_changes_its_instrument():
    sc = score([[(0, "Fl."), (1, "Far.")], [(0, "Fl."), (1, "Far.")]], ["Flute", "Accordion"])
    d = names_apply.apply(editor(sc), {"far": N.Choice(ins="Bassoon")})
    assert d.moved >= 1 and [p.instrument for p in sc.parts] == ["Flute", "Bassoon"]


def test_unnamed_staff_that_has_the_place_is_exchanged():
    sc = score([[(0, "Fl."), (1, ""), (2, "Horfo")], [(1, "Harfe"), (2, "Vl.")]], ["Flute", "Harp", "Violin"])
    d = names_apply.apply(editor(sc), {"horfo": N.Choice(ins="Harp")})
    assert d.moved == 1 and where(sc, "Harp") == [["C", "D"]] or where(sc, "Harp")[0][0] == "E"


def test_instrument_absent_from_the_score_is_added_at_its_place():
    sc = score([[(0, "Fl."), (1, "Crn"), (2, "Vl.")], [(0, "Fl."), (1, "Cor"), (2, "Vl.")]], ["Flute", "Horn", "Violin"])
    names_apply.apply(editor(sc), {"crn": N.Choice(ins="Cornet")})
    assert [p.instrument for p in sc.parts] == ["Flute", "Horn", "Cornet", "Violin"]
    assert where(sc, "Cornet") == [["D", None]] and where(sc, "Horn") == [[None, "D"]]


def test_two_instruments_are_grouped_on_the_staff():
    sc = score([[(0, "Vcl. K.B.")], [(0, "Vcl."), (1, "K.B.")]], ["Cello", "Double Bass"])
    c = N.Choice(ins="Cello", also="Double Bass")
    names_apply.apply(editor(sc), {N.key_of("Vcl. K.B."): c})
    from partiscan.shared_staves import spans
    assert [(s.first, s.last, s.host, s.guests) for s in spans(sc)] == [(0, 0, 0, [1])]


def test_singer_gets_a_voice_of_its_own():
    sc = score([[(0, "Fl."), (1, "BRUNO"), (2, "Vl.")], [(0, "Fl."), (1, "Hp."), (2, "Vl.")]], ["Flute", "Harp", "Violin"])
    names_apply.apply(editor(sc), {"bruno": N.Choice(N.SINGER)})
    v = next(p for p in sc.parts if p.instrument == "Voice")
    assert v.display_label == "BRUNO" and where(sc, "Harp") == [[None, "D"]]


def test_name_changed_by_its_place_once_is_asked_there_only():
    """"Horn" read for "Engl. Horn" on one page: an answer must not turn all the horns into English horns."""
    plain = [*BASE[:4], "Horn 1.2.", *BASE[5:-1], "K.B."]
    odd = [*plain[:2], "Horn", *plain[2:]]
    d = one(survey(plain, plain, plain, odd))
    assert (d.why, d.keys, d.places) == ("context", [N.exact_key("Horn")], [(3, 0, 2)])
    assert d.choices[0].ins == "English Horn"
    assert N.answer_for("Horn 1.2.", {d.keys[0]: d.choices[0]}) is None
