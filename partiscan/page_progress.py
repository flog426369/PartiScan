"""Reading progress of a page (for the "one per page" gauges).

The reading calls report(fraction, stage); depending on the context, the progress goes to
the interface's reading thread (page-by-page reading) or to the main process (parallel
reading, through a queue).
"""
from __future__ import annotations

HOOK = [None]   # function (page index, fraction 0..1, stage)
CANCEL = [None]  # function () -> bool: reading cancelled by the user


class Cancelled(Exception):
    """Reading interrupted (Cancel button)."""
CUR = [None]    # index of the current page in this process
_last = [-1.0]
_stage = [""]


def start(index) -> None:
    CUR[0] = index
    _last[0] = -1.0
    report(0.0, "start")


def report(frac: float, stage: str = "") -> None:
    c = CANCEL[0]
    if c is not None and c():
        raise Cancelled()
    h = HOOK[0]
    if h is None or CUR[0] is None:
        return
    frac = max(0.0, min(1.0, float(frac)))
    if frac < 1.0 and frac - _last[0] < 0.02 and stage == _stage[0]:
        return  # no more than one message per 2 % within the same stage
    _last[0], _stage[0] = frac, stage
    try:
        h(CUR[0], frac, stage)
    except Exception:  # noqa: BLE001 — never blocking
        pass
