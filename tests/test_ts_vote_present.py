"""0.51.83: a time signature change read on most staves of a system is kept even when many
instruments of the full score are absent from that system (their rests do not vote)."""
from partiscan.model import BBox, Event, Measure, Note, Part, Pitch
from partiscan.omr.engine import _share_time_signatures


def _m(q, present=True, time=None):
    m = Measure(number="", time=time)
    if present:
        m.bbox = BBox(page=0, x=0, y=0, w=10, h=10)
        typ = {2: "half", 4: "whole", 3: "half"}[q]
        m.events.append(Event(kind="note", duration_type=typ, dots=1 if q == 3 else 0,
                              notes=[Note(pitch=Pitch("C", 5))]))
    return m


def test_change_kept_with_absent_parts():
    parts = []
    for k in range(16):
        present = k < 8
        read = k < 4          # 2/4 read on 4 of the 8 printed staves
        ms = [_m(4, present, (4, 4) if True else None)] + [_m(4, present) for _ in range(3)] + \
             [_m(2, present, (2, 4) if read else None)] + [_m(2, present) for _ in range(3)]
        if not present:
            for m in ms:
                m.time = (4, 4) if m is ms[0] else None
        parts.append(Part(name=f"P{k}", measures=ms))
    _share_time_signatures(parts, raw=False)
    assert all(p.measures[4].time == (2, 4) for p in parts)
