"""Checks of the error list while the score is being edited: after a change limited to a few measures, only those
measures are checked again; the results of the others are kept. The list is the same as after a check of the whole
score."""
from __future__ import annotations

REPEAT = 4   # a measure repeat sign looks at the measures just before it


class LiveChecks:
    def __init__(self):
        self.shape = None
        self.kept: dict = {}

    @staticmethod
    def _shape(score) -> tuple:
        return id(score), score.kind, tuple((p.id, len(p.measures)) for p in score.parts)

    def current(self, score) -> bool:
        """The last run was on this score."""
        return self.shape == self._shape(score)

    def run(self, score, columns=None) -> tuple:
        """(rhythm errors, points to check). columns: indices of the measures changed since the last run, the rest of
        the score being as it was; None: unknown, everything is checked."""
        from .model import attributes_memo
        from .score_checks import suspects
        from .timing import bad_timing
        from .tones import changes_memo
        shape = self._shape(score)
        if columns and shape == self.shape:
            self._forget(score, columns)
        else:
            self.kept = {}
        self.shape = None   # (a check that fails leaves nothing to reuse)
        with attributes_memo(), changes_memo():   # read only: clefs / key signatures computed once
            timing = bad_timing(score, self.kept.setdefault("timing", {}))
            try:
                found = suspects(score, self.kept)
            except Exception:  # noqa: BLE001
                found = []
        self.shape = shape
        return timing, found

    def _forget(self, score, columns) -> None:
        near = {mi + k for mi in columns for k in range(REPEAT + 1)}
        if 0 in columns:   # the last measure completes the pickup
            near |= {len(p.measures) - 1 for p in score.parts}
        for name, kept in self.kept.items():
            by_measure = name in ("timing", "repeated_accidentals")
            for mi in near:
                for key in [(pi, mi) for pi in range(len(score.parts))] if by_measure else [mi]:
                    kept.pop(key, None)
