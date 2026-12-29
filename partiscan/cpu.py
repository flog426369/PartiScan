"""Processor threads used to share out the reading (pages and lines read at the same time).

The sharing rules count two threads per core, as on a PC: half of the threads = the cores. A Mac
whose processor has a single thread per core (several Intel Core i5, Apple silicon) was therefore
counted as having half of its cores, and half of the processor stayed unused."""
from __future__ import annotations

import os
import subprocess
import sys

_mac: list = []


def _sysctl(name: str) -> int:
    try:
        r = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=5)
        return int(r.stdout.strip() or 0)
    except Exception:  # noqa: BLE001 — unknown key (perflevel0 on Intel)
        return 0


def _mac_threads() -> int:
    if not _mac:
        # Apple silicon: performance cores only, the efficiency cores are left to the system
        cores = _sysctl("hw.perflevel0.physicalcpu") or _sysctl("hw.physicalcpu")
        _mac.append(2 * cores)
    return _mac[0]


def threads() -> int:
    """Number of threads of the processor, counted as two per core."""
    n = os.cpu_count() or 2
    return max(n, _mac_threads()) if sys.platform == "darwin" else n
