"""Singers of an opera: the same name from page to page, in full then shortened, and the choir told from the
instruments with the same abbreviation."""
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")

from partiscan import cast as C  # noqa: E402
from partiscan import score_names as SN  # noqa: E402
from partiscan.layout import guess_layout  # noqa: E402

LOW = ["Violons I", "Violons II", "Altos", "Violoncelles", "Contrebasses"]
SHORT = ["Vln I", "Vln II", "Alt.", "Vlc", "Cb"]
PAGES = [
    ["Flûte 1", "1 Basson", "2 Cors en sol", *LOW],
    ["Flûte 1", "1 Basson", "2 Cors en sol", "Timbales", "La Perlanette", "Rosalba 1re cousine", "Tibulcio", "1' Buveur",
     "2º Buveur", "Le Grand-Bailli", "Sopranos", "Ténors", "Basses", *LOW],
    ["Fl. 1", "Per.", *SHORT],
    ["Fl. 1", "Cors (sol)", "Per.", "Tib.", "G.-B.", *SHORT],
    ["Fl. 1", "Bn", "Ros.", "1er Buv.", "2°Buv.", "S.", "T.", "B.", *SHORT],
    ["Fl. 1", "Ros,", "Tlb.", "1“ Buv,", "2eBuv.", "G.-B.", *SHORT],
]


def _info(labs, layer=False):
    names = {k: x for k, x in enumerate(labs) if x}
    return {"systems": [list(range(len(labs)))], "labels": names, "raw": names, "clefs": {}, "groups": {},
            "lines": [5] * len(labs), "boxes": [(0, 100 * k, 900, 40, 0) for k in range(len(labs))], "layer": layer}


def _read(pages, layer=False):
    """Parts of the staves of each page, as the interface gives them before the reading."""
    from partiscan.gui.arrivals import completed
    from partiscan.gui.pre_assign import assign_system
    infos = [(k, _info(p, layer)) for k, p in enumerate(pages)]
    s = SN.survey(infos)
    known = {**s.cast, **SN.suggestions(s.doubts, {})}
    for _k, info in infos:
        SN.apply_info(info, known)
    specs = completed(infos, list(guess_layout([len(pages[0])], pages[0], "").specs))
    out = []
    for _k, info in infos:
        out.append([None if j is None else specs[j].display_label or specs[j].full_name()
                    for j in assign_system(info, 0, specs)[3]])
    return out, s


@pytest.mark.parametrize("layer", [False, True])
def test_a_character_keeps_its_part_on_every_page(layer):
    got, s = _read(PAGES, layer)
    for page, parts in zip(PAGES, got):
        assert parts[-5:] == ["Violon 1", "Violon 2", "Alto", "Violoncelle", "Contrebasse"], page
    assert got[1][4:13] == ["La Perlanette", "Rosalba 1re cousine", "Tibulcio", "1' Buveur", "2º Buveur", "Le Grand-Bailli",
                            "Soprano", "Ténor", "Basse (voix)"]
    assert got[2][1] == "La Perlanette"
    assert got[3][1:5] == ["Cor 1.2", "La Perlanette", "Tibulcio", "Le Grand-Bailli"]
    assert got[4][2:8] == ["Rosalba 1re cousine", "1' Buveur", "2º Buveur", "Soprano", "Ténor", "Basse (voix)"]
    assert got[5][1:6] == ["Rosalba 1re cousine", "Tibulcio", "1' Buveur", "2º Buveur", "Le Grand-Bailli"]
    assert not s.doubts


def test_half_choirs_and_violas():
    low = ["Viol. I", "Viol. II", "A.", "Vcl.", "Cb."]
    pages = [["Flûtes", "Bassons", "Timbales", *LOW],
             ["Fl.", "Soldats T.", "Soldats B.", *low],
             ["Fl.", "Timb.", "Nérina", "Soldats T.", "Soldats B.", *low],
             ["Fl.", "Nérina", "T.", "B.", "I", "II", "A.", "Vcl.", "Cb."]]
    got, _s = _read(pages)
    assert got[2][2:5] == ["Nérina", "Soldats T", "Soldats B"]
    assert got[3][1:4] == ["Nérina", "Soldats T", "Soldats B"]
    assert all(p[-5:] == ["Violon 1", "Violon 2", "Alto", "Violoncelle", "Contrebasse"] for p in got)


def test_no_singer_among_the_percussion():
    """Without a voice in the score, an unknown name in front of the percussion is left to the user."""
    pages = [["Flûte", "Timbales", "Darboukka", "Crécelle", *LOW], ["Fl.", "Darb.", "Créc.", *SHORT]] * 3
    assert SN.survey([(k, _info(p)) for k, p in enumerate(pages)]).cast == {}


def test_the_percussion_named_in_full_stays_the_percussion():
    pages = [p + [] for p in PAGES]
    pages[1] = pages[1][:4] + ["Percussion"] + pages[1][4:]
    s = SN.survey([(k, _info(p)) for k, p in enumerate(pages)])
    assert SN.exact_key("Per.") not in s.cast and s.cast[SN.exact_key("Tib.")].name == "Tibulcio"


def test_an_answer_of_the_user_comes_first():
    known = {SN.key_of("Tib."): SN.Choice(ins="Tambourine")}
    s = SN.survey([(k, _info(p)) for k, p in enumerate(PAGES)], known)
    assert SN.exact_key("Tib.") not in s.cast


def test_abbreviations():
    assert C.fits("G.-B.", "Le Grand-Bailli") and C.fits("1er Buv.", "1' Buveur") == 4
    assert not C.fits("2e Buv.", "1' Buveur") and not C.fits("Ros.", "Tibulcio")


def test_choir_named_by_its_group():
    """Tenors and basses of a choir: "T." glued to the name of the group, then the name of the group alone."""
    low = ["Viol. I", "Viol. II", "A.", "Vcl.", "Cb."]
    pages = [["Flûtes", "Bassons", "Timbales", "Nérina", "Sopranos", "Ténors", "Basses", *LOW],
             ["Fl.", "Nérina", "T. Amis d’", "B.", *low],
             ["Fl.", "Timb.", "Nérina", "Amis d’", "", *low],
             ["Fl.", "T. Amis d’", "B.", *low]]
    got, _s = _read(pages)
    assert got[1][1:4] == ["Nérina", "Ténor", "Basse (voix)"]
    assert got[2][2:5] == ["Nérina", "Ténor", "Basse (voix)"]
    assert got[3][1:3] == ["Ténor", "Basse (voix)"]


def test_instruments_found_later_take_their_place():
    """Horns 1 2 after horns 3 4, and the characters of the other pages together above the strings."""
    low = ["Viol. I", "Viol. II", "Altos", "Vcl.", "Cb."]
    pages = [["Flûtes", "Cors 3 4", "Timbales", "Nérina", "Soprano", *low],
             ["Fl.", "Cors 1 2", "Cors 3 4", "Nérina", "Fulgence", *low],
             ["Fl.", "Ombeline", "Nérina", "Fulgence", *low]]
    from partiscan.gui.arrivals import completed, singers_of_list
    from partiscan.layout import role_spec
    infos = [(k, _info(p)) for k, p in enumerate(pages)]
    s = SN.survey(infos)
    for _k, info in infos:
        SN.apply_info(info, s.cast)
    specs = list(guess_layout([10], pages[0], "").specs)
    who = singers_of_list(infos, 0, specs)
    assert who == {3: "Nérina"}
    names = [sp.display_label or sp.full_name()
             for sp in completed(infos, [role_spec(who[k]) if k in who else sp for k, sp in enumerate(specs)])]
    assert names[1:3] == ["Cor 1.2", "Cor 3.4"]
    assert names[3:9] == ["Timbales", "Ombeline", "Nérina", "Fulgence", "Soprano", "Violon 1"]


def test_violins_missing_from_the_first_page():
    pages = [["Flûtes 1", "Flûtes 2", "Harpe", "Altos", "Violoncelles"],
             ["Fl. 1", "Fl. 2", "Hb. 1 2", "Viol. I", "Viol. II", "A.", "Vcl.", "Cb."]] * 2
    got, _s = _read(pages, True)
    assert got[1][2:] == ["Hautbois 1.2", "Violon 1", "Violon 2", "Alto", "Violoncelle", "Contrebasse"]
    assert got[0][3:] == ["Alto", "Violoncelle"]


def test_winds_missing_from_the_first_page():
    """A short extract: only one character, unknown to the dictionary, and winds whose abbreviations look like the
    strings of the first page."""
    pages = [["Flûtes 1", "Flûtes 2", "Harpe", "Altos", "Violoncelles"],
             ["Fl. 1", "Fl. 2", "Hb. 1 2", "Harpe", "Nérina", "Viol. I", "Viol. II", "A.", "Vcl.", "Cb."],
             ["Fl. 1", "Bs. 1 2", "Cors 3 4", "Harpe", "Nérina", "Viol. I", "Viol. II", "A.", "Vcl.", "Cb."]]
    got, _s = _read(pages, True)
    low = ["Harpe", "Nérina", "Violon 1", "Violon 2", "Alto", "Violoncelle", "Contrebasse"]
    assert got[1] == ["Flûte 1", "Flûte 2", "Hautbois 1.2", *low]
    assert got[2] == ["Flûte 1", "Basson 1.2", "Cor 3.4", *low]


def test_letters_in_the_margin_are_names():
    from partiscan.omr.engine import _MARGIN_LETTERS
    assert all(_MARGIN_LETTERS.match(x) for x in ("S.", "T.", "A.", "I", "II.", "Soldats T."))
    assert not any(_MARGIN_LETTERS.match(x) for x in ("o.", "|", "x", "1", "T"))


def test_two_strokes_between_full_systems():
    """"//" in the margin: two systems, even when the strokes are small; one stroke alone says nothing."""
    import cv2
    import numpy as np
    from partiscan.omr.staves import Staff, StaffLine, _system_separator
    d = 16

    def page(strokes):
        img = np.zeros((500, 1200), np.uint8)
        for y in strokes:
            cv2.line(img, (110, y + 16), (133, y), 1, 7)
        return img.astype(bool)
    a, b = (Staff([StaffLine(200, 1100, 0.0, y + k * d, 2) for k in range(5)], 200, 1100, 2) for y in (60, 380))
    assert _system_separator(page([220, 241]), a, b)
    assert not _system_separator(page([220]), a, b)


def test_pages_never_displayed_keep_their_resolution(tmp_path):
    """The image of a PDF page is as large as what the project file says, whatever was displayed before saving."""
    pymupdf = pytest.importorskip("pymupdf")
    from partiscan.omr.image import load_image
    from partiscan.project import Project
    doc = pymupdf.open()
    for _k in range(3):
        pg = doc.new_page(width=595, height=842)
        for y in range(60, 780, 24):
            for j in range(5):
                pg.draw_line((60, y + 2.5 * j), (550, y + 2.5 * j), width=0.3)
    doc.save(str(tmp_path / "s.pdf"))
    pr = Project()
    pr.import_file(str(tmp_path / "s.pdf"))
    pr.save(str(tmp_path / "s.psproj"))
    pr.close()
    pr = Project.open(str(tmp_path / "s.psproj"))
    page = pr.pages[2]
    size = load_image(os.path.join(pr.workdir, page.image_file)).shape[:2]
    assert size == (page.height, page.width)
    # file saved by an earlier version
    dpi = page.dpi
    page.dpi, page.width, page.height = dpi // 2, page.width // 2, page.height // 2
    pr._true_resolutions()
    assert (page.height, page.width) == size and abs(page.dpi - dpi) <= 1
    pr.close()
