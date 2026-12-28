"""Pages without music: found for sure only, taken out of the pages, put back at their place."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
cv2 = pytest.importorskip("cv2")

from partiscan import page_state as PS  # noqa: E402
from partiscan import source_prep as SP  # noqa: E402
from partiscan.model import BBox, Measure, PageImage, Part  # noqa: E402
from partiscan.project import Project  # noqa: E402


def _cover():
    g = np.full((1900, 1400), 255, np.uint8)
    cv2.putText(g, "SYMPHONIE", (250, 600), cv2.FONT_HERSHEY_DUPLEX, 4, 0, 8, cv2.LINE_AA)
    cv2.putText(g, "en trois mouvements", (350, 800), cv2.FONT_HERSHEY_DUPLEX, 1.6, 0, 3, cv2.LINE_AA)
    return g


def _music():
    g = np.full((1900, 1400), 255, np.uint8)
    for s in range(8):
        for k in range(5):
            y = 200 + s * 200 + k * 14
            g[y:y + 2, 120:1300] = 0
    return g


def test_cover_yes_music_never():
    assert SP.without_music(_cover())
    assert not SP.without_music(_music())


def test_few_words_on_grey_paper():
    # notice of the publisher in small print, grey scan: less than 0.5 % of ink
    g = np.full((2250, 1540), 219, np.uint8)
    for k, line in enumerate(("Toute reproduction interdite.", "S'adresser aux editeurs.")):
        cv2.putText(g, line, (420, 1000 + 60 * k), cv2.FONT_HERSHEY_DUPLEX, 0.9, 40, 1, cv2.LINE_AA)
    g = cv2.GaussianBlur(g, (0, 0), 0.8)
    assert (g < 150).mean() < 0.005 and SP.without_music(g)
    # the same amount of ink, on pale staves
    m = _music()
    pale = np.where(m < 255, 195, 219).astype(np.uint8)
    cv2.putText(pale, "Andante", (420, 100), cv2.FONT_HERSHEY_DUPLEX, 0.9, 40, 2, cv2.LINE_AA)
    assert not SP.without_music(cv2.GaussianBlur(pale, (0, 0), 0.8))


def test_poor_scan_is_never_without_music():
    blur = cv2.GaussianBlur(_cover(), (0, 0), 6)
    assert not SP.without_music(blur)
    faint = (cv2.GaussianBlur(_music(), (0, 0), 3) * 0.3 + 170).astype(np.uint8)
    assert not SP.without_music(faint)


def test_staves_of_a_page_being_prepared():
    assert SP.search_music(_cover(), {"auto": []}, True, "") == "none"
    assert SP.search_music(_cover(), {"auto": []}, True, "", keep=True) == ""
    assert SP.search_music(_music(), {"auto": []}, True, "") == "yes"
    prep = {"auto": ["restore"], "restore": "light"}
    assert SP.search_music(_cover(), prep, False, "poor") == "none" and prep == {"auto": []}


def _project(kinds):
    pr = Project()
    for k, m in enumerate(kinds):
        pr.score.pages.append(PageImage(k, "score.pdf", k, f"p{k}.png", music=m))
    return pr


def _src(pr):
    return [p.source_page for p in pr.pages]


def test_removed_renumbered_and_put_back():
    pr = _project(["none", "none", "yes", "yes", "none", "yes", "none"])
    pr.pages[3].read = True
    pr.score.parts = [Part(id="P1", name="A", measures=[Measure(number=1, bbox=BBox(3, 0, 0, 1, 1))])]
    pr.score.layout_choices = {"page": 3}
    pr.score.__dict__["_first_instruments"] = {"page": 2}
    gone = pr.pages_without_music(list(pr.pages))
    assert [p.source_page for p in gone] == [0, 1, 4, 6]
    assert pr.set_aside(gone) == 4
    assert _src(pr) == [2, 3, 5] and [p.index for p in pr.pages] == [0, 1, 2]
    assert pr.score.parts[0].measures[0].bbox.page == 1
    assert pr.score.layout_choices["page"] == 1 and pr.score.__dict__["_first_instruments"]["page"] == 0
    # one by one, in any order
    pr.put_back([gone[1]])
    assert _src(pr) == [1, 2, 3, 5]
    pr.put_back([gone[0]])
    assert _src(pr) == [0, 1, 2, 3, 5]
    pr.put_back(list(pr.score.set_aside))
    assert _src(pr) == [0, 1, 2, 3, 4, 5, 6] and not pr.score.set_aside
    assert pr.score.parts[0].measures[0].bbox.page == 3
    assert pr.pages_without_music(list(pr.pages)) == []   # put back: never removed again


def test_nothing_removed_without_any_staff():
    pr = _project(["none", "none", ""])
    assert pr.pages_without_music(list(pr.pages)) == []


def test_start_of_a_part_goes_to_the_next_page():
    pr = _project(["yes", "none", "yes"])
    p = pr.pages[1]
    p.part_start, p.part_name = True, "Violon"
    pr.set_aside([p])
    assert pr.pages[1].part_start and pr.pages[1].part_name == "Violon"


def test_saved_undone_and_state(tmp_path):
    from partiscan.editing import Editor
    pr = _project(["none", "yes"])
    for p in pr.pages:
        cv2.imwrite(os.path.join(pr.workdir, p.image_file), _music())
    assert PS.page_state(pr.pages[0]).key == PS.NOMUSIC and PS.page_state(pr.pages[1]).key == PS.READY
    pr.pages[0].manual_staves = [[0, 0, 10, 10]]
    assert PS.page_state(pr.pages[0]).key == PS.READY
    pr.pages[0].manual_staves = []
    ed = Editor(pr.score)
    ed.workdir = pr.workdir
    ed._snapshot("note")
    ed.snapshot_pages("retirées")
    pr.set_aside([pr.pages[0]])
    pr.save(str(tmp_path / "a.psproj"))
    q = Project.open(str(tmp_path / "a.psproj"))
    assert _src(q) == [1] and [p.source_page for p in q.score.set_aside] == [0]
    assert os.path.exists(q.page_image_path(q.score.set_aside[0], render=False))
    ed.undo()
    assert _src(pr) == [0, 1] and not pr.score.set_aside
    ed.redo()
    assert _src(pr) == [1] and len(pr.score.set_aside) == 1
    ed._snapshot("note")
    ed.undo()                # an undo of the notes leaves the pages alone
    assert len(pr.score.set_aside) == 1


def test_list_of_numbers():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from partiscan.gui.main_window import MainWindow
    assert MainWindow._num_list([1, 2, 3, 36]) == "1–3, 36" and MainWindow._num_list([1, 2, 5]) == "1, 2, 5"
