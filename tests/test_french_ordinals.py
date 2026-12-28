"""French staff labels with ordinals mangled by the OCR."""
from partiscan import dictionaries as dic


def _m(label):
    e, ton, nums = dic.match_instrument(label)
    return (e or {}).get("name"), ton, nums


def test_mangled_french_ordinals():
    assert _m("lère Clarinette en la.") == ("Clarinet", "A", [1])
    assert _m('2m" Clarinette en la.') == ("Clarinet", "A", [2])
    assert _m("1r Basson.") == ("Bassoon", "", [1])
    assert _m("2me Basson.") == ("Bassoon", "", [2])
    assert _m("1ret 2me Cors chrom.en fa.") == ("Horn", "F", [1, 2])
    assert _m(':3me et 4m" Cors chrom.en fa.') == ("Horn", "F", [3, 4])
    assert _m("1ère et 2me Trompettes chrom.en fa.") == ("Trumpet", "F", [1, 2])
    assert _m("2 mes Violons.")[0] == "Violin"
    assert _m("2 mes Violons.")[2] == [2]


def test_ordinals_already_read_unchanged():
    assert _m("1ers Violons.") == ("Violin", "", [1])
    assert _m("1er et 2e Trombones") == ("Trombone", "", [1, 2])
    assert _m("3e Cor") == ("Horn", "", [3])
    assert _m("2 Cors en Fa") == ("Horn", "F", [1, 2])
    assert _m("2 Flûtes.") == ("Flute", "", [1, 2])


def test_tiny_margin_word_is_not_a_name():
    from partiscan.omr.text import TextSpan, instrument_names

    class St:
        def __init__(self, i, y):
            self.index, self.x0, self.x1, self.space, self.y = i, 500, 2000, 20, y

        def top(self, x):
            return self.y

        def bottom(self, x):
            return self.y + 80
    staves = [St(i, 200 + 150 * i) for i in range(5)]
    names = ["Flûte", "Hautbois", "Harpes", "Violons", "Altos"]
    spans = [TextSpan(n, 200, st.y + 10, 400, st.y + 66, 40, False, False) for n, st in zip(names, staves)]
    spans.append(TextSpan("pon..", 300, staves[3].y + 20, 380, staves[3].y + 47, 18, False, False))
    got = instrument_names(spans, staves)
    assert got[3] == "Violons"


def test_extra_staff_names_translated():
    from partiscan import i18n
    old = i18n.LANG[0]
    try:
        i18n.LANG[0] = "en"
        i18n._load("en")
        i18n._cache.clear()
        assert i18n.tr("Harpe portée 2") == "Harp staff 2"
        assert i18n.tr("Contrebasse div. 2") == "Double Bass div. 2"
    finally:
        i18n.LANG[0] = old
        i18n._cache.clear()
