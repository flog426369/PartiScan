"""Time spent in the main reading stages (written to partiscan.log)."""
from __future__ import annotations

import time
from contextlib import contextmanager

_acc: dict = {}


@contextmanager
def phase(name: str):
    t = time.perf_counter()
    try:
        yield
    finally:
        _acc[name] = _acc.get(name, 0.0) + time.perf_counter() - t


def take() -> dict:
    """Times accumulated since the last call (and reset)."""
    out = dict(_acc)
    _acc.clear()
    return out


def describe(total: float, parts: dict) -> str:
    det = ", ".join(f"{k} {v:.1f}" for k, v in sorted(parts.items(), key=lambda kv: -kv[1]) if v >= 0.05)
    return f"{total:.1f} s" + (f" ({det})" if det else "")
