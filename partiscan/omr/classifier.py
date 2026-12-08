"""Classifier of isolated symbols (k nearest neighbours on SMuFL glyphs from several
fonts). The model is a plain .npz file."""
from __future__ import annotations

import os
from functools import lru_cache

import numpy as np

MODEL_PATH = os.path.join(os.path.dirname(__file__), "symbols_model.npz")


class SymbolClassifier:
    def __init__(self, X: np.ndarray, y: np.ndarray, labels: list[str], k: int = 5, w: np.ndarray | None = None):
        self.X = X.astype(np.float32)
        self.y = y.astype(np.int32)
        self.labels = list(labels)
        self.k = k
        self.w = np.ones(len(self.y), np.float32) if w is None else w.astype(np.float32)
        self._sq = (self.X ** 2).sum(axis=1)

    @staticmethod
    def load(path: str = MODEL_PATH) -> "SymbolClassifier":
        d = np.load(path, allow_pickle=False)
        return SymbolClassifier(d["X"], d["y"], [str(s) for s in d["labels"]], int(d["k"]))

    def save(self, path: str = MODEL_PATH) -> None:
        np.savez_compressed(path, X=self.X.astype(np.float16), y=self.y, labels=np.array(self.labels),
                            k=np.array(self.k))

    def predict(self, feats: np.ndarray):
        """Returns [(label, confidence, distance)] for each row of feats."""
        if len(feats) == 0:
            return []
        F = np.atleast_2d(feats).astype(np.float32)
        out = []
        for i in range(0, len(F), 256):
            f = F[i: i + 256]
            d2 = (f ** 2).sum(axis=1)[:, None] + self._sq[None, :] - 2 * f @ self.X.T
            d2 = np.maximum(d2, 0)
            idx = np.argpartition(d2, self.k, axis=1)[:, : self.k]
            for r in range(len(f)):
                nn = idx[r][np.argsort(d2[r, idx[r]])]
                dist = np.sqrt(d2[r, nn])
                w = self.w[nn] / (dist + 1e-3)
                votes: dict[int, float] = {}
                for c, ww in zip(self.y[nn], w):
                    votes[int(c)] = votes.get(int(c), 0.0) + float(ww)
                best = max(votes, key=votes.get)
                conf = votes[best] / sum(votes.values())
                out.append((self.labels[best], conf, float(dist[0])))
        return out


@lru_cache(maxsize=1)
def default_classifier() -> SymbolClassifier | None:
    if not os.path.exists(MODEL_PATH):
        return None
    return SymbolClassifier.load(MODEL_PATH)


def active_classifier() -> SymbolClassifier | None:
    """Base model + examples learned for the active profile (if any)."""
    from ..learning import composed_classifier
    return composed_classifier("symbols", default_classifier())
