"""Minimal SoundFont (sine wave) generated for the playback tests: every General MIDI program
(bank 0) and the drum kit (bank 128) play the same looped sine wave."""
import math
import struct


def _chunk(cid: bytes, data: bytes) -> bytes:
    if len(data) % 2:
        data += b"\0"
    return cid + struct.pack("<I", len(data)) + data


def _list(kind: bytes, chunks: list) -> bytes:
    return _chunk(b"LIST", kind + b"".join(chunks))


def _name(s: str) -> bytes:
    return s.encode("ascii")[:19].ljust(20, b"\0")


def make_sf2(path: str, rate: int = 22050) -> str:
    n = rate // 10                     # 0.1 s of A4 (440 Hz): 44 whole periods, looped
    smp = [int(12000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)]
    smpl = struct.pack(f"<{n + 46}h", *(smp + [0] * 46))
    info = _list(b"INFO", [_chunk(b"ifil", struct.pack("<HH", 2, 1)), _chunk(b"isng", b"EMU8000\0"),
                           _chunk(b"INAM", b"Tiny\0\0")])
    sdta = _list(b"sdta", [_chunk(b"smpl", smpl)])
    presets = [(p, 0) for p in range(128)] + [(0, 128)]
    phdr = b"".join(_name(f"P{b}_{p}") + struct.pack("<HHHIII", p, b, i, 0, 0, 0)
                    for i, (p, b) in enumerate(presets))
    phdr += _name("EOP") + struct.pack("<HHHIII", 0, 0, len(presets), 0, 0, 0)
    pbag = b"".join(struct.pack("<HH", i, 0) for i in range(len(presets) + 1))
    pmod = b"\0" * 10
    pgen = b"".join(struct.pack("<HH", 41, 0) for _ in presets) + b"\0" * 4
    inst = _name("Sine") + struct.pack("<H", 0) + _name("EOI") + struct.pack("<H", 1)
    ibag = struct.pack("<HH", 0, 0) + struct.pack("<HH", 2, 0)
    imod = b"\0" * 10
    igen = struct.pack("<HH", 54, 1) + struct.pack("<HH", 53, 0) + b"\0" * 4
    shdr = _name("sine") + struct.pack("<IIIIIBbHH", 0, n, 0, n, rate, 69, 0, 0, 1)
    shdr += _name("EOS") + struct.pack("<IIIIIBbHH", 0, 0, 0, 0, 0, 0, 0, 0, 0)
    pdta = _list(b"pdta", [_chunk(b"phdr", phdr), _chunk(b"pbag", pbag), _chunk(b"pmod", pmod),
                           _chunk(b"pgen", pgen), _chunk(b"inst", inst), _chunk(b"ibag", ibag),
                           _chunk(b"imod", imod), _chunk(b"igen", igen), _chunk(b"shdr", shdr)])
    body = b"sfbk" + info + sdta + pdta
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)
    return path
