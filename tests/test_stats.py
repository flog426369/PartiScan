from partiscan import stats as S


def test_history_and_aggregate(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    recs = [dict(source="a.pdf", kind="part", style="ancienne", quality="bon", pages=2, measures=100, bad=10,
                 notes=0, seconds=10),
            dict(source="b.pdf", kind="part", style="ancienne", quality="bon", pages=1, measures=50, bad=0,
                 notes=0, seconds=4),
            dict(source="c.pdf", kind="score", style="moderne", quality="numérique", pages=3, measures=300,
                 bad=30, notes=0, seconds=30)]
    S._save(recs)
    assert len(S.load_history()) == 3
    agg = dict(S.aggregate(S.load_history()))
    a = agg[("part", "ancienne", "bon")]
    assert a["scores"] == 2 and a["measures"] == 150 and a["bad"] == 10
    assert round(S.rate(a["bad"], a["measures"]), 1) == 93.3
    assert [k for k, _ in S.aggregate(recs, ("kind",))] == [("score",), ("part",)]
    S.clear_history()
    assert S.load_history() == []
