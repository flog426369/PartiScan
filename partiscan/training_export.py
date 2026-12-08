"""Corrected scores set aside to train the symbol network.

"Export for training" saves a copy of the project (page images and corrected score) into
the training folder. Later, the tool tools/nn/correction_labels.py re-reads these pages,
compares the reading and the correction measure by measure, and derives examples for the
network from them — including the notes the reading had missed and the correction added.
"""
from __future__ import annotations

import os
import re
import time


def training_dir() -> str:
    base = os.path.join(os.path.expanduser("~"), "Documents")
    if not os.path.isdir(base):
        base = os.path.expanduser("~")
    return os.path.join(base, "PartiScan", "Entrainement")


def exported_count(folder: str | None = None) -> tuple[int, int]:
    """(scores, pages) already set aside."""
    folder = folder or training_dir()
    n = pages = 0
    try:
        import zipfile
        for f in os.listdir(folder):
            if f.endswith(".psproj"):
                n += 1
                try:
                    with zipfile.ZipFile(os.path.join(folder, f)) as z:
                        pages += sum(1 for x in z.namelist() if x.startswith("pages/") and not
                                     os.path.basename(x).startswith("restored_") and not x.endswith("/"))
                except (OSError, zipfile.BadZipFile):
                    pass
    except OSError:
        pass
    return n, pages


def export(project, folder: str | None = None) -> str:
    """Copy of the project into the training folder; returns its path. A score already
    exported (same source) is replaced by the new version."""
    from .stats import source_of
    folder = folder or training_dir()
    os.makedirs(folder, exist_ok=True)
    src = source_of(project.score)
    stem = re.sub(r"[^\w\-]+", "_", os.path.splitext(src)[0])[:60].strip("_") or "partition"
    for f in os.listdir(folder):
        if f.startswith(stem + "__") and f.endswith(".psproj"):
            try:
                os.remove(os.path.join(folder, f))
            except OSError:
                pass
    path = os.path.join(folder, f"{stem}__{time.strftime('%Y%m%d-%H%M')}.psproj")
    keep_path, keep_mod = project.path, project.modified
    try:
        project.save(path)
    finally:
        project.path, project.modified = keep_path, keep_mod  # the open project stays the same file
    return path
