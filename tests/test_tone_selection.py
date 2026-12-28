"""Change of key of an instrument ("in F" above the staff): selected, edited and deleted."""
import json

import pytest

from test_playback_view import run, view  # noqa: F401
from test_tones import _keys, _score


def _with_change(text=False):
    from partiscan.editing import Editor
    s = _score()
    ed = Editor(s)
    ed.select(s.parts[2].measures[2].id)
    if text:
        ed.select(s.parts[2].measures[2].events[0].element_ids()[0])
        assert ed.add_text("text", "solo")
        ed.select(s.parts[2].measures[2].id)
    assert ed.set_tone("F", 0)
    return s, ed


def test_delete_the_change():
    s, ed = _with_change()
    hn = s.parts[2]
    assert not ed.select_mark("tone", hn.measures[1].id)
    assert ed.select_mark("tone", hn.measures[2].id) and ed.selection_valid()
    assert ed.remove_mark()
    assert hn.measures[2].tone == "" and _keys(s, hn) == [-3] * 4
    assert hn.measures[3].events[0].notes[0].pitch.alter == 0
    assert ed.selected_mark() is None and ed.selection_valid()
    ed.undo()
    assert ed.score.parts[2].measures[2].tone == "F:0"


def test_edit_the_change_keeps_it_selected():
    s, ed = _with_change()
    hn = s.parts[2]
    ed.select_mark("tone", hn.measures[2].id)
    assert ed.set_tone("D", -1)
    assert hn.measures[2].tone == "D:-1" and ed.selected_mark()[:3] == ("tone", 2, 2)
    assert _keys(s, hn) == [-3, -3, -1, -1]
    assert ed.set_tone("E", -1)                       # key in force before: no change left
    assert hn.measures[2].tone == "" and ed.selected_mark() is None and ed.selection_valid()


def test_key_signature_of_the_change():
    s, ed = _with_change()
    # the other instruments have no change there
    ed.select_attribute("key", 0, 3)
    assert ed.selected_attribute()[2] == 0
    ed.select_attribute("key", 2, 3)
    assert ed.selected_attribute() == ("key", 2, 2)
    assert ed.remove_attribute_change()
    assert s.parts[2].measures[2].tone == "" and _keys(s, s.parts[2]) == [-3] * 4


def test_deleted_key_change_of_the_piece_at_the_same_measure():
    s, ed = _with_change()
    ed.select(s.parts[0].measures[2].id)
    ed.set_key(2)
    assert _keys(s, s.parts[2]) == [-3, -3, 3, 3]
    ed.select_attribute("key", 0, 2)
    assert ed.remove_attribute_change()
    assert s.parts[2].measures[2].tone == "F:0"
    assert _keys(s, s.parts[0]) == [1] * 4 and _keys(s, s.parts[2]) == [-3, -3, 2, 2]


def test_shown_when_the_excerpt_starts_at_the_change():
    from partiscan.musicxml_export import to_musicxml
    s, _ = _with_change()
    assert to_musicxml(s, measures=range(2, 4)).count("<words>in Fa</words>") == 1
    assert to_musicxml(s).count("<words>in Fa</words>") == 1


@pytest.fixture
def win():
    pytest.importorskip("PySide6.QtWebEngineWidgets")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication([])
    from partiscan.gui.main_window import MainWindow
    w = MainWindow()
    w.mode = "edition"
    yield w
    w.project.modified = False
    w.close()
    app.processEvents()


def test_click_on_the_indication(win, view, monkeypatch):  # noqa: F811
    """Real engraving: a click on "in Fa", then on the text of the same measure."""
    verovio = pytest.importorskip("verovio")
    from partiscan.gui import dialogs
    from partiscan.musicxml_export import to_musicxml
    s, ed0 = _with_change(text=True)
    win.project.score = win.editor.score = s
    tk = verovio.toolkit()
    tk.setOptions({"svgAdditionalAttribute": ["staff@n", "dir@staff"], "svgViewBox": True, "header": "none",
                   "footer": "none"})
    tk.loadData(to_musicxml(s))
    run(view, f"setScore([{json.dumps(tk.renderToSVG(1))}], {json.dumps([m.id for m in s.parts[0].measures])}, null); 1")
    sent = []
    view.command.connect(lambda c, a: sent.append((c, a)))

    def click(text, kind="mousedown"):
        sent.clear()
        run(view, "(() => { const g = Array.from(document.querySelectorAll('g.dir')).find(g => g.textContent.trim() === '%s');"
                  "const r = g.getBoundingClientRect(); (g.querySelector('tspan') || g).dispatchEvent(new MouseEvent('%s',"
                  "{bubbles: true, button: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2})); return 1; })()"
            % (text, kind))
        run(view, "1")
        cmd = next(x for x in sent if x[0].startswith("dir"))
        win.score_view.window_start = 0
        win._on_score_command(*cmd)
    click("in Fa")
    assert win.editor.selected_mark()[:3] == ("tone", 2, 2)
    click("solo")
    assert win.editor.selected_direction()[2].value == "solo"
    # the indication is highlighted
    view.window_start = 0
    view.set_selection_info({"dir": {"mi": 2, "si": 2, "cls": "dir", "k": 0}})
    assert run(view, "document.querySelector('g.dir.sel').textContent.trim()") == "in Fa"
    # double-click: the dialog starts from the key of the change
    asked = []
    monkeypatch.setattr(dialogs, "ask_tone", lambda *a: asked.append(a[-1]) or ("D", -1, None))
    click("in Fa", "dblclick")
    assert asked[0]["key"] == "F" and s.parts[2].measures[2].tone == "D:-1"
    assert win.editor.selected_mark()[0] == "tone"
    win.delete_selection()
    assert s.parts[2].measures[2].tone == "" and win.editor.selected_mark() is None
    assert [d.value for d in s.parts[2].measures[2].directions] == ["solo"]
