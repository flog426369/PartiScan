"""0.51.83: OCR of abbreviated string names (old Boosey full score), violin 1 / violin 2 pairs, solo
quintet named apart from the orchestra quintet."""
from partiscan import dictionaries as D
from partiscan.layout import guess_layout


def _name(label):
    e, _k, nums = D.match_instrument(label)
    return (e["name"] if e else None), nums


def test_mangled_string_abbreviations():
    assert _name("Vino.Ⅱ") == ("Violin", [2])
    assert _name("V1ni.II") == ("Violin", [2])
    assert _name("VIni.U") == ("Violin", [2])
    assert _name("OTOS V1a.")[0] == "Viola"
    assert _name("ORCBV1e.")[0] == "Viola"
    assert _name("∇cl.")[0] == "Cello"
    assert _name("Vo.")[0] == "Cello"
    assert _name("Cb1.")[0] == "Double Bass"
    assert _name("Cbt.")[0] == "Double Bass"
    assert _name("Contrabasso")[0] == "Double Bass"
    assert _name("Ot. II") == ("Oboe", [2])
    assert _name("Fag. 11") == ("Bassoon", [2])
    # unchanged
    assert _name("Ob. 1") == ("Oboe", [1])
    assert _name("Contrabassi")[0] == "Double Bass"


def test_violin_pairs():
    out = D.violin_pairs(["Vloo.I", "OTOS V1no.I", "Vla.", "Vc."])
    assert _name(out[0])[1] == [1] and _name(out[1])[1] == [2] and out[2:] == ["", ""]
    assert D.violin_pairs(["Violini I", "Violini II", "Viole"]) == ["", "", ""]
    assert D.violin_pairs(["Vln. 1", "Vln. 2", "Vln. 3"]) == ["", "", ""]


def test_solo_quintet_named_apart():
    labs = ["Oboi", "Oboi", "Corni Fa", "Corni Fa II", "Violino I", "O10S Violino II", "OUTT Viola",
            "Violoncello", "Contrabasso", "Violini I", "HETRE Violini II", "Viole", "OUTTE Violoncelli",
            "Contrabassi"]
    lay = guess_layout([len(labs)], labs)
    names = [s.full_name() for s in lay.specs]
    assert len(set(names)) == len(names)
    assert [s.instrument for s in lay.specs[4:9]] == ["Violin", "Violin", "Viola", "Cello", "Double Bass"]
    assert all("solo" in n for n in names[4:9]) and not any("solo" in n for n in names[9:])
    assert lay.specs[2].number == "1" and lay.specs[3].number == "2"
