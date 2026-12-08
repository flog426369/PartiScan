""""HOMR seul" engine: only for separate parts."""
from partiscan.model import Part, Score
from partiscan.omr import homr_reader as HR


def _score(kind, n):
    s = Score()
    s.kind = kind
    s.parts = [Part() for _ in range(n)]
    return s


def test_pure_only_for_parts():
    old = (HR.ONLY[0], HR.PURE[0])
    try:
        HR.set_only(True)
        HR.set_pure(True)
        assert HR.pure_for(_score("part", 2))
        assert HR.pure_for(_score("", 1))
        assert not HR.pure_for(_score("score", 10))
        assert not HR.pure_for(_score("", 3))
        aux = _score("part", 1)
        aux._no_pure = True
        assert not HR.pure_for(aux)
        HR.set_pure(False)
        assert not HR.pure_for(_score("part", 1))
    finally:
        HR.set_only(old[0])
        HR.set_pure(old[1])


def test_summary_mentions_full_score_fallback():
    st = {"remplacees": 3, "mesures_fausses": 5, "non_alignees": 0, "pur_ignore": 1}
    assert "parties séparées" in HR.only_summary(st)
    st = {"remplacees": 3, "mesures_fausses": 5, "non_alignees": 1, "pur": 1}
    assert HR.only_summary(st).startswith("HOMR seul")
