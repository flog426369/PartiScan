"""Time signatures of a full score: vote of the staves of a column together with the
duration of the measures, forgotten time signature change deduced."""
from partiscan.model import Event, Measure, Part
from partiscan.omr.engine import _share_time_signatures


def _meas(quarters, time=None, new_system=False):
    evs = []
    left = quarters
    while left > 0:
        evs.append(Event(kind="rest", duration_type="quarter"))
        left -= 1
    m = Measure(events=evs)
    m.time, m.new_system = time, new_system
    return m


def _parts(reads, n_before=4, n_after=6, q_before=3, q_after=6):
    parts = []
    for r in reads:
        ms = [_meas(q_before, (3, 4) if i == 0 else None) for i in range(n_before)]
        ms += [_meas(q_after, r if i == 0 else None, new_system=i == 0) for i in range(n_after)]
        parts.append(Part(id=f"P{len(parts)}", measures=ms))
    return parts


def test_partial_reads_vote_with_rhythm():
    # 12/8 read on a single staff, "2/8" and "2/2" on two others: the measures last 6 quarter notes
    parts = _parts([(12, 8), (2, 8), (2, 2), None, None, None, None])
    _share_time_signatures(parts, raw=True)
    assert all(p.measures[4].time == (12, 8) for p in parts)


def test_isolated_misread_dropped():
    parts = _parts([(2, 2), None, None, None, None], q_after=3)
    _share_time_signatures(parts, raw=True)
    assert all(p.measures[4].time is None for p in parts)


def test_missed_change_inferred():
    parts = _parts([None] * 5, q_after=2)
    _share_time_signatures(parts, raw=True)
    assert parts[0].measures[4].time == (2, 4)
