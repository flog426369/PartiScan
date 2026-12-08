"""MIDI export (type 1 standard file) and computation of the playback events."""
from __future__ import annotations

import struct
from fractions import Fraction

from .model import Score

PPQ = 480

PROGRAMS = [  # (keyword in the name, General MIDI program)
    ("piccolo", 72), ("flûte", 73), ("flute", 73), ("hautbois", 68), ("oboe", 68), ("cor anglais", 69),
    ("clarinette basse", 71), ("clarinette", 71), ("clarinet", 71), ("basson", 70), ("bassoon", 70),
    ("saxophone soprano", 64), ("sax soprano", 64), ("saxophone alto", 65), ("sax alto", 65),
    ("saxophone ténor", 66), ("sax ténor", 66), ("sax tenor", 66), ("baryton", 67), ("saxophone", 65),
    ("cor", 60), ("horn", 60), ("trompette", 56), ("trumpet", 56), ("cornet", 56), ("bugle", 56),
    ("trombone", 57), ("euphonium", 58), ("tuba", 58), ("contrebasse", 43), ("violoncelle", 42),
    ("cello", 42), ("alto", 41), ("viola", 41), ("violon", 40), ("violin", 40), ("piano", 0),
    ("harpe", 46), ("timbales", 47), ("xylophone", 13), ("vibraphone", 11), ("glockenspiel", 9),
    ("chœur", 52), ("choeur", 52), ("voix", 52), ("soprano", 52), ("ténor", 52), ("basse", 32),
]


def program_for(name: str) -> int:
    low = name.lower()
    for k, p in PROGRAMS:
        if k in low:
            return p
    return 0


def performance_events(score: Score, tempo_qpm: float = 100.0):
    """List of (time in quarter notes, part, MIDI pitch, duration in quarter notes, velocity)
    with ties merged, and the measure start times."""
    notes = []
    measure_starts = []
    if not score.parts:
        return notes, measure_starts
    n_measures = max(len(p.measures) for p in score.parts)
    t = Fraction(0)
    for mi in range(n_measures):
        measure_starts.append(t)
        length = Fraction(0)
        for pi, part in enumerate(score.parts):
            if mi >= len(part.measures):
                continue
            m = part.measures[mi]
            expected = score.expected_quarters(part, mi)
            for v in m.voices():
                tv = Fraction(0)
                for e in m.voice_events(v):
                    d = expected if e.measure_rest else e.quarters()
                    if not e.is_rest:
                        for n in e.notes:
                            notes.append([t + tv, pi, n.pitch.midi(), d, 80, n.tie_start, n.tie_stop, n.id])
                    tv += d
                length = max(length, tv)
            length = max(length, expected if not m.events else Fraction(0))
        if length == 0:
            length = score.expected_quarters(score.parts[0], mi)
        t += length
    # merge the ties
    notes.sort(key=lambda x: (x[1], x[2], x[0]))
    merged = []
    for nt in notes:
        if nt[6] and merged:
            prev = next((p for p in reversed(merged) if p[1] == nt[1] and p[2] == nt[2]
                         and p[0] + p[3] == nt[0] and p[5]), None)
            if prev is not None:
                prev[3] += nt[3]
                prev[5] = nt[5]
                continue
        merged.append(nt)
    merged.sort(key=lambda x: x[0])
    return ([(float(a[0]), a[1], a[2], float(a[3]), a[4], a[7]) for a in merged],
            [float(x) for x in measure_starts])


def _varlen(v: int) -> bytes:
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def export_midi(score: Score, path: str, tempo_qpm: float = 100.0) -> None:
    evs, _ = performance_events(score, tempo_qpm)
    tracks = []
    # tempo track
    mpq = int(60_000_000 / tempo_qpm)
    t0 = b"\x00\xff\x51\x03" + mpq.to_bytes(3, "big")
    if score.parts:
        _, _, (b, bt) = score.attributes_at(score.parts[0], 0)
        dd = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5}.get(bt, 2)
        t0 += b"\x00\xff\x58\x04" + bytes([b, dd, 24, 8])
    t0 += b"\x00\xff\x2f\x00"
    tracks.append(t0)
    for pi, part in enumerate(score.parts):
        ch = pi % 15
        if ch >= 9:
            ch += 1
        raw = []
        for (t, p, pitch, d, vel, _id) in evs:
            if p != pi:
                continue
            on = int(round(t * PPQ))
            off = int(round((t + d) * PPQ)) - 2
            raw.append((on, 1, bytes([0x90 | ch, pitch & 0x7F, vel])))
            raw.append((max(on + 1, off), 0, bytes([0x80 | ch, pitch & 0x7F, 0])))
        raw.sort(key=lambda x: (x[0], x[1]))
        name = part.name.encode("latin-1", "replace")[:120]
        data = b"\x00\xff\x03" + _varlen(len(name)) + name
        data += b"\x00" + bytes([0xC0 | ch, program_for(part.name)])
        last = 0
        for tick, _, msg in raw:
            data += _varlen(tick - last) + msg
            last = tick
        data += b"\x00\xff\x2f\x00"
        tracks.append(data)
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), PPQ))
        for tr in tracks:
            f.write(b"MTrk" + struct.pack(">I", len(tr)) + tr)
