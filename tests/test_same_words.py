# SPDX-License-Identifier: AGPL-3.0-or-later
"""One wording everywhere: instrument names, keys of the shortcuts, dictionaries, numbers."""
import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from partiscan import dictionaries as dic
from partiscan.model import Part, Score
from partiscan.project import Project


def test_french_part_name():
    f = dic.french_part_name
    assert f("Oboe 1", "Oboe") == "Hautbois 1"
    assert f("Violin 2 div. 3", "Violin") == "Violon 2 div. 3"
    assert f("Harp portée 2", "Harp") == "Harpe portée 2"
    assert f("Flute 1.2") == "Flûte 1.2"
    assert f("Alto Flute 2") == "Flûte alto 2"
    assert f("Oboe d'amore", "Oboe") == "Oboe d'amore"        # a name typed by hand
    assert f("Viola", "Cello") == "Viola"
    assert f("Cor en Fa", "Horn") == "Cor en Fa"


def _project(*parts):
    pr = Project()
    pr.score = Score()
    pr.score.parts = [Part(name=n, number=k, instrument=i) for n, k, i in parts]
    return pr


def test_parts_of_an_earlier_project_become_french_everywhere():
    pr = _project(("Oboe", "1", "Oboe"), ("Oboe 1 div. 2", "", "Oboe"), ("Cor", "", "Horn"), ("Ma viole", "", "Viola"))
    pr.score.layout_choices = {"specs": [{"name": "Oboe", "number": "1", "instrument": "Oboe"},
                                         {"name": "Ma viole", "number": "", "instrument": "Viola"}]}

    class Page:
        forced_systems = [[["Oboe 1"], ["+Oboe 1 div. 2"], ["Cor"]]]
        grouped_systems = [[["Cor", ["Oboe 1"], [1, 2], 0.0]]]
    pr.score.pages = [Page()]
    pr._french_part_names()
    assert [p.full_name() for p in pr.score.parts] == ["Hautbois 1", "Hautbois 1 div. 2", "Cor", "Ma viole"]
    assert [d["name"] for d in pr.score.layout_choices["specs"]] == ["Hautbois", "Ma viole"]
    assert pr.score.pages[0].forced_systems == [[["Hautbois 1"], ["+Hautbois 1 div. 2"], ["Cor"]]]
    assert pr.score.pages[0].grouped_systems == [[["Cor", ["Hautbois 1"], [1, 2], 0.0]]]


def test_two_parts_never_get_the_same_name():
    pr = _project(("Violin", "1", "Violin"), ("Violon", "1", "Violin"))
    pr._french_part_names()
    assert [p.full_name() for p in pr.score.parts] == ["Violin 1", "Violon 1"]


def test_dictionaries_window_shows_words_and_saves_the_same_file():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.layout_dialogs import COLUMNS, DictionariesDialog
    dlg = DictionariesDialog()
    want = copy.deepcopy(dlg.data)
    got = dlg._collect()
    for cat, cols in COLUMNS.items():
        for a, b in zip(want[cat], got[cat], strict=True):
            keys = [k for k, _ in cols if k]
            assert (a == b) if not keys else all(a.get(k, b[k]) == b[k] or str(a.get(k)) == b[k] for k in keys), (a, b)
    t = dlg.tables["instruments"]
    texts = [t.item(r, 0).text() for r in range(t.rowCount())]
    assert "Hautbois" in texts and "Oboe" not in texts
    t = dlg.tables["tempos"]
    assert t.item(0, 1).text() == "Italien" and t.item(0, 2).text() == "Indication de tempo"
    # another value chosen in the list
    d = t.itemDelegateForColumn(2)
    cb = d.createEditor(t, None, t.model().index(0, 2))
    d.setEditorData(cb, t.model().index(0, 2))
    assert cb.currentData() == "relative"
    cb.setCurrentIndex(cb.findData("gradual"))
    d.setModelData(cb, t.model(), t.model().index(0, 2))
    assert t.item(0, 2).text() == "Changement graduel" and dlg._collect()["tempos"][0]["type"] == "gradual"
    assert t.item(0, 2).data(Qt.UserRole) == "gradual"
    app.processEvents()


def test_decimal_comma():
    from partiscan import i18n
    old = i18n.LANG[0]
    try:
        i18n.LANG[0] = "fr"
        assert i18n.decimal("85.1 %") == "85,1 %"
        i18n.LANG[0] = "en"
        assert i18n.decimal("85.1 %") == "85.1 %"
    finally:
        i18n.LANG[0] = old
