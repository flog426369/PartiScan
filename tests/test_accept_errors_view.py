"""Errors accepted on the recognised score: line between the notes whose accidentals differ, ✓ under the mouse."""
import json

from test_playback_view import run, view  # noqa: F401


def _staff(n, y, notes):
    """Staff of a measure: five lines 180 apart, notes (id, x, y)."""
    lines = "".join(f'<path d="M100 {y + 180 * k} L3000 {y + 180 * k}" stroke="black"/>' for k in range(5))
    heads = "".join(f'<g class="note" id="{i}"><g class="notehead"><rect x="{x}" y="{ny}" width="200" height="180"/></g></g>'
                    for i, x, ny in notes)
    return f'<g class="staff" data-n="{n}">{lines}<g class="layer">{heads}</g></g>'


PAGE = ('<svg width="800" height="600" viewBox="0 0 8000 6000"><g class="page-margin"><g class="system"><g class="measure" id="m1">'
        + _staff(1, 500, [("a1", 1000, 500), ("a2", 2000, 700)]) + _staff(2, 2200, [("b1", 1000, 2300)])
        + _staff(3, 3900, [("c1", 1000, 4100), ("c2", 2000, 5200)]) + '</g></g></g></svg>')
LINKS = [{"key": "k1", "ids": ["a1", "c1"]}, {"key": "k2", "ids": ["a2", "c2"]}]


def _hover(view, i):  # noqa: F811
    """Mouse over an element: the ✓ shown, [key or measure,staff]."""
    return json.loads(run(view, "(() => { const g = document.getElementById('%s'), r = g.getBoundingClientRect();"
        "g.dispatchEvent(new MouseEvent('mousemove', {bubbles: true, clientX: r.left + 1, clientY: r.top + 1}));"
        "return JSON.stringify(Array.from(document.querySelectorAll('g.okbtn')).map("
        "b => b.dataset.key || b.dataset.mi + ',' + b.dataset.si).sort()); })()" % i))


def _show(view, bad, links):  # noqa: F811
    run(view, f"HOT = null; setScore([{json.dumps(PAGE)}], ['m1'], null); 1")
    view.window_start = 0
    view.set_bad(bad, links)


def test_line_between_the_notes_and_buttons_under_the_mouse(view):  # noqa: F811
    _show(view, [(0, 0, "alt", [], ["a1", "a2"], False), (0, 2, "alt", [], ["c1", "c2"], False)], LINKS)
    assert run(view, "document.querySelectorAll('g.acclink path').length") == 2
    d = run(view, "document.querySelector('g.acclink path').getAttribute('d')")
    assert d.startswith("M") and d.count("L") == 1
    assert _hover(view, "b1") == []                 # a staff in between, not concerned
    assert _hover(view, "a1") == ["k1", "k2"] and _hover(view, "c2") == ["k1", "k2"]
    # under the low note, not on it
    assert run(view, "document.querySelector('g.okbtn[data-key=k2] rect').getBBox().y >= 5380")
    assert _hover(view, "b1") == []


def test_other_errors_accepted_under_the_mouse_too(view):  # noqa: F811
    _show(view, [(0, 1, "oth", [], [], True), (0, 0, "", [], [], False)], [])
    assert _hover(view, "a1") == []                 # wrong rhythm: never accepted
    assert _hover(view, "b1") == ["0,1"]


def test_click_on_the_button(view):  # noqa: F811
    _show(view, [(0, 0, "alt", [], ["a1"], True)], LINKS[:1])
    sent = []
    view.command.connect(lambda c, a: sent.append((c, a)))
    assert _hover(view, "a1") == ["0,0", "k1"]
    for sel in ("[data-key]", "[data-mi]"):
        run(view, f"document.querySelector('g.okbtn{sel} rect').dispatchEvent("
                  "new MouseEvent('mousedown', {bubbles: true, button: 0})); 1")
    run(view, "1")
    assert [s for s in sent if s[0].endswith("ok")] == [("accidentalsok", "k1"), ("measureok", "0,0")]
