"""Instruments that arrive along the pages: found before the reading, page to confirm at the reading."""
import os
import sys
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
pytest.importorskip("PySide6.QtWidgets")

from partiscan.layout import PartSpec, spec_from_label  # noqa: E402
from partiscan.model import PageImage, Part, Score  # noqa: E402

NAMES = ["Flûte", "Hautbois", "Clarinette", "Basson", "Cor", "Trompette", "Violon", "Violoncelle"]


def _info(names, layer=True):
    n = len(names)
    return {"systems": [list(range(n))], "labels": {k: x for k, x in enumerate(names) if x}, "clefs": {},
            "lines": [5] * n, "boxes": [(0, 100 * k, 900, 40, 0) for k in range(n)], "layer": layer}


def _find(*pages):
    from partiscan.gui.arrivals import find
    specs = [spec_from_label(x, x) for x in NAMES]
    return [(a["spec"].full_name(), a["page"], a["after"]) for a in find(list(enumerate(pages)), specs, range(len(specs)))]


def test_constant_instruments_ask_nothing():
    assert _find(_info(NAMES), _info(NAMES[:5]), _info(["", "", "Violon", ""])) == []


def test_new_instruments_once_at_their_place():
    more = NAMES[:6] + ["Harpe"] + NAMES[6:]
    assert _find(_info(NAMES), _info(more), _info(more)) == [("Harpe", 1, 5)]
    assert _find(_info(NAMES), _info(["Célesta"] + NAMES), _info(more)) == [("Célesta", 1, -1), ("Harpe", 2, 5)]


def test_scan_refuses_what_the_reading_refuses():
    odd = NAMES[:6] + ["Hp."] + NAMES[6:]
    assert _find(_info(odd, layer=False)) == []
    assert _find(_info(NAMES[:6] + ["Zorglubine"] + NAMES[6:], layer=False)) == []
    # characters of an opera, abbreviated: neither a guitar nor a drum set
    assert _find(_info(NAMES[:6] + ["Gua.", "Ber."] + NAMES[6:], layer=False)) == []


def test_basses_of_a_chorus_are_voices():
    more = NAMES[:6] + ["Sopranos", "Ténors", "Basses"] + NAMES[6:]
    assert [n for n, _p, _a in _find(_info(more, layer=False))] == ["Soprano", "Ténor", "Basse (voix)"]


def _assemble(labels, quality="", specs=NAMES, sung=()):
    """Reasons to confirm of a page of one system read with these names."""
    from partiscan.omr import engine as E
    page = PageImage(3, "x.pdf", 0, "p.png", 2000, 3000)
    page.quality = quality
    n = len(labels)
    res = {k: types.SimpleNamespace(clef=None, key=None, staff=types.SimpleNamespace(n_lines=5, index=k)) for k in range(n)}
    pr = types.SimpleNamespace(page=page, instrument_names={k: v for k, v in enumerate(labels) if v},
                               staves=types.SimpleNamespace(groups={}))
    sp = [spec_from_label(x, x) for x in specs]
    parts = [Part(id=f"P{k}", name=s.name) for k, s in enumerate(sp)]
    old = E._staff_measures
    E._staff_measures = lambda *a, **k: []
    try:
        E._assemble_system_by_name(Score(), parts, sp, {"_sung_names": set(sung)}, pr, 0, list(range(n)), res, False, [])
    except (ValueError, AttributeError, IndexError):
        pass   # (no measure: the end of the assembly has nothing to align)
    finally:
        E._staff_measures = old
    return page.confirm, [s.full_name() for s in sp]


def test_reading_new_name_to_confirm():
    why, names = _assemble(NAMES[:6] + ["Harpe"] + NAMES[6:])
    assert why == ["Nouvel instrument : Harpe"] and "Harpe" in names
    assert _assemble(NAMES)[0] == []


def test_reading_short_name_of_a_scan_to_confirm():
    why, names = _assemble(NAMES[:6] + ["Hp."] + NAMES[6:], quality="scan")
    assert "Nom court à vérifier : Hp. (système 1)" in why and "Harpe" not in names
    why, _n = _assemble(NAMES[:6] + ["ON"] + NAMES[6:], quality="scan", specs=[x for x in NAMES if x != "Hautbois"])
    assert not any("Nom court" in w for w in why)


def test_singer_above_the_strings():
    """Name absent from the dictionary, words under the staff, above the strings: a singer."""
    from partiscan.omr.engine import _sung_names

    def sung(*staves):
        ev = types.SimpleNamespace(lyrics=["la"], notes=[1])
        return _sung_names([types.SimpleNamespace(
            instrument_names={k: n for k, (n, _w) in enumerate(staves)},
            results=[types.SimpleNamespace(staff=types.SimpleNamespace(index=k), events=[(0, ev)] * w)
                     for k, (_n, w) in enumerate(staves)],
            staves=types.SimpleNamespace(systems=[list(range(len(staves)))]))])
    assert sung(("Fag.", 3), ("Zorglub", 2), ("Violine I", 0), ("Cello", 0)) == {"zorglub"}
    assert sung(("Zorglub", 0), ("Violine I", 0)) == set()      # no words
    assert sung(("Violine I", 0), ("Zorglub", 2)) == set()      # under the violins: seen once, too few words
    for quality in ("scan", ""):
        why, names = _assemble(NAMES[:6] + ["Zorglub"] + NAMES[6:], quality, sung=["zorglub"])
        assert why == ["Nouvel instrument : Voix Zorglub"] and names[-1] == "Voix"
        # list made on the first page, where that staff has no name: it takes it
        names = _assemble(NAMES[:6] + ["Zorglub"] + NAMES[6:], quality, NAMES[:6] + ["Portée 7"] + NAMES[6:], ["zorglub"])[1]
        assert names == NAMES[:6] + ["Voix"] + NAMES[6:]


def test_reading_double_bass_under_the_cellos():
    names = ["Flûte", "Hautbois", "Clarinette", "Basson", "Cor", "Violon 1", "Violon 2", "Alto", "Vc."]
    why, got = _assemble(names + ["Cb."], quality="scan", specs=names)
    assert why == ["Nouvel instrument : Contrebasse"] and "Contrebasse" in got


def test_pages_already_read_with_the_name():
    from partiscan.project import Project
    pr = Project()
    try:
        for k in range(4):
            p = PageImage(k, "x.pdf", k, "p.png", 2000, 3000)
            p.read = k != 3
            p.staves = [types.SimpleNamespace(label="Violon"), types.SimpleNamespace(label="Harp" if k in (1, 3) else "")]
            pr.score.pages.append(p)
        pr.score.parts = [Part(id="A", name="Violon"), Part(id="B", name="Harpe")]
        pr.confirm_named(["Harpe"], (0,))
        assert [p.confirm for p in pr.pages] == [[], ["Nouvel instrument : Harpe"], [], []]
    finally:
        pr.score.pages.clear()


def test_renamed_instrument_followed_on_the_pages():
    from partiscan.gui.main_window import MainWindow
    p = PageImage(0, "x.pdf", 0, "p.png", 2000, 3000)
    p.forced_systems = [[0, ["Flûte", "Alto", "+Alto"]]]
    win = types.SimpleNamespace(project=types.SimpleNamespace(score=Score(), pages=[p], modified=False),
                                _pre_step=lambda *a: None, _update_title=lambda: None)
    MainWindow.store_first_instruments(win, 0, 3, [PartSpec("Alto solo")], [], None, {"Alto": "Alto solo"})
    assert p.forced_systems == [[0, ["Flûte", "Alto solo", "+Alto solo"]]]
    assert win.project.score.__dict__["_first_instruments"]["specs"][0].name == "Alto solo"
