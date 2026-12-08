"""Translated version: instrument names shown in the chosen language, mode menus chosen from
their French title (0.51.49)."""
from partiscan import dictionaries as dic
from partiscan import i18n
from partiscan.i18n_instruments import NAMES, translate


def test_every_dictionary_instrument_is_translated():
    names = {dic.display_name(i["name"]) for i in dic.load().get("instruments", [])}
    assert names <= set(NAMES)


def test_translated_names():
    assert translate("Clarinette en Si♭ 1.2", "en") == "Clarinet in B♭ 1.2"
    assert translate("Clarinette en Si♭ 1.2", "de") == "Klarinette in B 1.2"
    assert translate("Cor en Fa 3", "es") == "Trompa en Fa 3"
    assert translate("Alto", "en") == "Viola"
    assert translate("Violon II", "de") == "Violine II"
    assert translate("Flûte 1  · nouveau", "en") == "Flute 1  · new"


def test_other_texts_unchanged():
    for t in ("Fl. 1", "Altos", "Flûte et hautbois", "Cor anglais solo", ""):
        assert translate(t, "en") is None
    assert translate("Flûte", "fr") is None


def test_through_the_catalogue():
    old = i18n.LANG[0]
    try:
        i18n._load("en")
        i18n.LANG[0] = "en"
        i18n._cache.clear()
        assert i18n._translate("Trompette en Ré 1") == "Trumpet in D 1"
    finally:
        i18n._load(old)
        i18n.LANG[0] = old
        i18n._cache.clear()


def test_mode_menus_chosen_by_french_title():
    import inspect
    from partiscan.gui import main_window
    src = inspect.getsource(main_window.MainWindow._apply_mode_menus)
    assert "_atext(top)" in src   # translated title: the menu stayed hidden


def test_export_musicxml_names_in_chosen_language():
    import re
    from partiscan import musicxml_export as mx
    from partiscan.model import Event, Measure, Part, Score
    sc = Score(parts=[Part(name="Clarinette en Si♭", number="1",
                           measures=[Measure(events=[Event(kind="rest", duration_type="whole")])]),
                      Part(name="Mon instrument", measures=[Measure(events=[Event(kind="rest", duration_type="whole")])])])
    try:
        for lang, expected in (("fr", ["Clarinette en Si♭ 1", "Mon instrument"]),
                              ("en", ["Clarinet in B♭ 1", "Mon instrument"]),
                              ("de", ["Klarinette in B 1", "Mon instrument"])):
            mx.set_names_language(lang)
            assert re.findall(r"<part-name>(.*?)</part-name>", mx.export_xml(sc)) == expected
            # display in PartiScan: always the project name
            assert "Clarinette en Si♭ 1" in mx.to_musicxml(sc, with_ids=True)
        assert sc.parts[0].name == "Clarinette en Si♭"   # project unchanged
    finally:
        mx.set_names_language("fr")
