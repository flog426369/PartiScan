"""British and American English (as in MuseScore)."""
from partiscan import i18n
from partiscan.i18n_en_gb import american, british


def _load(code):
    i18n.LANG[0] = "en"
    i18n.GB[0] = code == "en_GB"
    i18n._load(code)


def test_british_terms():
    _load("en_GB")
    try:
        assert i18n.tr("Noire") == "Crotchet"
        assert i18n.tr("Croche") == "Quaver"
        assert i18n.tr("Aller à la mesure") == "Go to bar"
        assert "colour" in i18n.tr("Couleur principale :").lower()
    finally:
        i18n.LANG[0] = "fr"
        i18n.GB[0] = False
        i18n._load("fr")


def test_american_terms():
    _load("en")
    try:
        assert i18n.tr("Noire") == "Quarter note"
        assert i18n.tr("Aller à la mesure") == "Go to measure"
    finally:
        i18n.LANG[0] = "fr"
        i18n._load("fr")


def test_variants_keep_tags_and_case():
    assert british("<span style='color:#888'>Measure 3</span>") == "<span style='color:#888'>Bar 3</span>"
    assert british("It's a pickup") == "It's an anacrusis"
    assert british("Quarter notes per minute") == "Crotchets per minute"
    assert american("the licence") == "the license"


def test_language_codes():
    assert i18n.resolve("en_gb") == "en_GB"
    assert i18n.resolve("EN") == "en"
    assert dict(i18n.LANGS)["en_GB"] == "English (UK)"
