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


def test_silent_measures_are_not_counted():
    from types import SimpleNamespace as NS
    from partiscan.model import Event, Measure, Note, Part, Pitch, Score
    rest = lambda: Measure(events=[Event(kind="rest", duration_type="whole", measure_rest=True)])
    note = lambda: Measure(events=[Event(kind="note", duration_type="whole", notes=[Note(Pitch("C", 4))])])
    sc = Score(parts=[Part(id="P1", name="A", measures=[rest(), rest(), note(), note()]),
                      Part(id="P2", name="B", measures=[rest(), rest(), rest(), Measure()])])
    # a silent measure with an error is counted: there is something to report
    st = S.score_stats(sc, [NS(part_index=0, measure_index=0), NS(part_index=0, measure_index=2)])
    assert (st["measures"], st["counted"], st["bad"]) == (8, 3, 2)
    assert S.counted_of({"measures": 9}) == 9 and S.counted_of({"measures": 9, "counted": 4}) == 4
    from partiscan.gui.stats_dashboard import collect
    d = collect(sc, [])
    assert d["total"] == 2 and [r[1] for r in d["part_rows"]] == [2, 0]
