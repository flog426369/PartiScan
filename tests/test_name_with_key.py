"""Name of an instrument followed by its key, in the language of the interface."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from partiscan import i18n
from partiscan.layout import PartSpec


@pytest.mark.parametrize("lang, clarinet, horn", [
    ("fr", "Clarinette en La", "Cor en Mi 1.2"),
    ("en", "Clarinet in A", "Horn in E 1.2"),
])
def test_name_and_key_in_the_same_language(monkeypatch, lang, clarinet, horn):
    from partiscan.gui.system_instruments import _with_key
    if lang != "fr":
        i18n._load(lang)
    monkeypatch.setattr(i18n, "LANG", [lang])
    cl = PartSpec("Clarinette", instrument="Clarinet", instrument_key="A")
    co = PartSpec("Cor", number="1.2", instrument="Horn", instrument_key="E")
    assert _with_key(cl.full_name(), cl) == clarinet
    assert _with_key(co.full_name(), co) == horn
