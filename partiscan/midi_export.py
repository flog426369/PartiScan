"""MIDI export (type 1 standard file) of the performance of the score (see playback.py): repeats
unfolded, concert pitch, tempo map (tempo markings, rit., fermatas), dynamics (expression,
controller 11), articulations, ornaments, playing techniques (program changes) and the sound
settings of each part (program, volume, pan)."""
from __future__ import annotations

import struct

from .model import Score
from .playback import performance_events, perform, program_for, sound_of

__all__ = ["PPQ", "export_midi", "performance_events", "program_for"]   # (old interface kept)

PPQ = 480


def _varlen(v: int) -> bytes:
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    return bytes(reversed(out))


def _track(events) -> bytes:
    """events: [(tick, order, bytes)] → track data (with the end of track)."""
    data = b""
    last = 0
    for tick, _, msg in sorted(events, key=lambda e: (e[0], e[1])):
        data += _varlen(max(0, tick - last)) + msg
        last = max(last, tick)
    return data + b"\x00\xff\x2f\x00"


def _channel(pi: int, drum: bool) -> int:
    if drum:
        return 9
    ch = pi % 15
    return ch + 1 if ch >= 9 else ch


def export_midi(score: Score, path: str, tempo_qpm: float = 100.0) -> None:
    perf = perform(score, tempo_qpm)
    tracks = []
    # tempo track: tempo map (one change per segment), time signature of the first measure
    t0 = []
    last_mpq = None
    for q, rate in perf.tempo_segments:
        mpq = max(1, min(0xFFFFFF, int(round(rate * 1_000_000))))
        if mpq != last_mpq:
            t0.append((int(round(q * PPQ)), 0, b"\xff\x51\x03" + mpq.to_bytes(3, "big")))
            last_mpq = mpq
    if not t0:
        t0.append((0, 0, b"\xff\x51\x03" + int(60_000_000 / tempo_qpm).to_bytes(3, "big")))
    if score.parts:
        _, _, (b, bt) = score.attributes_at(score.parts[0], 0)
        b, bt = (b, bt) if b else (4, 4)   # (free time signature: none in a MIDI file)
        dd = {1: 0, 2: 1, 4: 2, 8: 3, 16: 4, 32: 5}.get(bt, 2)
        t0.append((0, 1, b"\xff\x58\x04" + bytes([b & 0x7F, dd, 24, 8])))
    tracks.append(_track(t0))
    for pi, part in enumerate(score.parts):
        drum = perf.drums[pi] if pi < len(perf.drums) else False
        ch = _channel(pi, drum)
        snd = sound_of(part)
        name = part.shown_name().encode("latin-1", "replace")[:120]
        evs = [(0, 0, b"\xff\x03" + _varlen(len(name)) + name)]
        if not drum:
            evs.append((0, 1, bytes([0xC0 | ch, perf.programs[pi] & 0x7F])))
        evs.append((0, 2, bytes([0xB0 | ch, 7, max(0, min(127, int(snd["volume"])))])))
        evs.append((0, 2, bytes([0xB0 | ch, 10, max(0, min(127, 64 + int(snd["pan"])))])))
        for c in perf.ctrls:
            if c.part != pi:
                continue
            tick = int(round(c.q * PPQ))
            if c.kind == "program" and not drum and c.t > 0:
                evs.append((tick, 1, bytes([0xC0 | ch, c.value & 0x7F])))
            elif c.kind == "cc" and c.num == 11:
                evs.append((tick, 2, bytes([0xB0 | ch, 11, max(0, min(127, c.value))])))
        for n in perf.notes:
            if n.part != pi:
                continue
            on = int(round(n.q * PPQ))
            off = max(on + 1, int(round((n.q + n.dq) * PPQ)) - 1)
            evs.append((on, 4, bytes([0x90 | ch, n.key & 0x7F, max(1, min(127, n.vel))])))
            evs.append((off, 3, bytes([0x80 | ch, n.key & 0x7F, 0])))
        tracks.append(_track(evs))
    with open(path, "wb") as f:
        f.write(b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), PPQ))
        for tr in tracks:
            f.write(b"MTrk" + struct.pack(">I", len(tr)) + tr)
