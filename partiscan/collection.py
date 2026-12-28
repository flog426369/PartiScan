"""Collection of cycles by Python: it goes through every object in memory, hundreds of thousands for a large full score,
and stopped the window for a fraction of a second during the edits. The objects of the open score are set apart; they
are still freed as soon as nothing refers to them."""
from __future__ import annotations

import gc


def new_score() -> None:
    """A project has just been opened: what the previous one left is collected, the new one set apart."""
    gc.unfreeze()
    gc.collect()
    gc.freeze()


def replaced_measures() -> None:
    """The whole score has just been given back by an undo: its new objects are set apart."""
    gc.freeze()


def all_objects() -> list:
    """Every object known to the collector, those set apart included."""
    gc.unfreeze()
    return gc.get_objects()
