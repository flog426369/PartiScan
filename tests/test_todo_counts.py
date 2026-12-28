"""What is left to deal with: one count, the same in the Pages panel and in Export mode, in every language."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan import page_state as S  # noqa: E402


def _states(*keys):
    return {i: S.PageState(k) for i, k in enumerate(keys)}


def test_counts_by_state():
    st = _states(S.CLEAN, S.FIX, S.FIX, S.REREAD, S.NOMUSIC, S.USED, S.IMAGE)
    assert S.todo_counts(st) == [(S.REREAD, "1 page(s) à relire"), (S.IMAGE, "1 image(s) à vérifier"),
                                 (S.FIX, "2 page(s) à corriger")]
    assert S.todo_counts(_states(S.CLEAN, S.USED, S.NOMUSIC)) == []
    assert set(S.COUNTS) == set(S.TODO) == set(S.WHERE)


@pytest.mark.parametrize("lang", ["en", "de", "es"])
def test_counts_are_translated(lang):
    from partiscan import i18n
    i18n.LANG[0] = lang
    try:
        i18n._load(lang)
        for t in [*S.COUNTS.values(), "# page(s) à traiter", "Voir", "Exporter quand même"]:
            t = t.replace("#", "3")
            assert i18n.tr(t) != t, t
    finally:
        i18n.LANG[0] = "fr"
        i18n._load("fr")
