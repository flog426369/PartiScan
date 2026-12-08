"""End-to-end test of the engine on a synthetic score (requires cairosvg)."""
import os
import random
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

cairosvg = pytest.importorskip("cairosvg")


def test_read_synthetic_score():
    from evaluate import edit_distance, tokens
    from synth import random_score, render_pdf
    from partiscan.project import Project
    rng = random.Random(42)
    gt = random_score(rng, n_parts=1, n_measures=16)
    d = tempfile.mkdtemp()
    pdf = os.path.join(d, "t.pdf")
    render_pdf(gt, pdf, font="Leland", unit=9)
    pr = Project()
    pr.import_file(pdf)
    pr.read_pages(pr.pages)
    sc = pr.score
    assert len(sc.parts) == 1
    assert len(sc.parts[0].measures) == 16
    a, b = tokens(gt.parts[0]), tokens(sc.parts[0])
    assert 1 - edit_distance(a, b) / len(a) > 0.9
    pr.close()
