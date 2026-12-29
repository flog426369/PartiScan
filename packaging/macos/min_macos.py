"""Oldest macOS on which PartiScan.app can start.

    python packaging/macos/min_macos.py <folder or .app> <version, e.g. 13.0>

Each library says from which macOS it works (Mach-O header). The build machine is recent and pip takes the
libraries made for it: this check stops the build when one of them needs a newer macOS than the one announced.

The Python bindings of Qt are only listed: they carry the version of the machine that built them (26.0 in
PySide6 6.12, which runs on macOS 15), not the one they need, given by the name of their wheel."""
from __future__ import annotations

import os
import struct
import sys

LC_VERSION_MIN_MACOSX, LC_BUILD_VERSION = 0x24, 0x32
BINDINGS = ("/PySide6/", "/shiboken6/")
CPU = {0x01000007: "x86_64", 0x0100000C: "arm64"}


def _slice(f, start: int):
    """(architecture, (major, minor)) of the 64-bit Mach-O that starts there, or None."""
    f.seek(start)
    head = f.read(32)
    if len(head) < 32 or head[:4] != b"\xcf\xfa\xed\xfe":
        return None
    cpu, ncmds, size = struct.unpack("<I", head[4:8])[0], *struct.unpack("<II", head[16:24])
    cmds, pos = f.read(size), 0
    for _ in range(ncmds):
        cmd, n = struct.unpack_from("<II", cmds, pos)
        if cmd in (LC_VERSION_MIN_MACOSX, LC_BUILD_VERSION):
            v = struct.unpack_from("<I", cmds, pos + (8 if cmd == LC_VERSION_MIN_MACOSX else 12))[0]
            return CPU.get(cpu, "?"), (v >> 16, (v >> 8) & 0xFF)
        pos += n
    return None


def minimum(path: str) -> list:
    """[(architecture, version)] of a file; [] when it is not a program or a library."""
    with open(path, "rb") as f:
        head = f.read(8)
        if head[:4] == b"\xca\xfe\xba\xbe":          # universal file: one part per architecture
            count = struct.unpack(">I", head[4:])[0]
            if count > 8:
                return []                            # (Java class, same first bytes)
            table = f.read(20 * count)
            starts = [struct.unpack_from(">I", table, 20 * i + 8)[0] for i in range(count)]
        else:
            starts = [0]
        return [s for s in (_slice(f, x) for x in starts) if s]


def too_recent(root: str, limit: tuple, arch: str) -> tuple:
    """(number of files checked, [(version, path)] of those that need a newer macOS)."""
    n, bad = 0, []
    for dp, _dns, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            for a, v in minimum(p):
                if a == arch:
                    n += 1
                    if v > limit:
                        bad.append((v, os.path.relpath(p, root)))
    return n, sorted(bad, reverse=True)


def is_binding(path: str) -> bool:
    p = "/" + path.replace(os.sep, "/")
    return ".abi3." in p.rsplit("/", 1)[-1] and any(b in p for b in BINDINGS)


def main() -> int:
    import platform
    root, limit = sys.argv[1], tuple(int(x) for x in sys.argv[2].split("."))
    n, bad = too_recent(root, limit, platform.machine())
    known = [b for b in bad if is_binding(b[1])]
    bad = [b for b in bad if not is_binding(b[1])]
    print(f"{len(known)} Qt bindings marked with a newer macOS (version of their build machine)")
    print(f"{n} programs and libraries checked, {len(bad)} need a macOS newer than {sys.argv[2]}")
    for v, p in bad:
        print(f"  macOS {v[0]}.{v[1]}  {p}")
    return 1 if bad or not n else 0


if __name__ == "__main__":
    sys.exit(main())
