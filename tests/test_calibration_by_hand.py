"""Automatic calibration of a page whose staves or systems were corrected by hand: never at another resolution
(the corrections are placed on the image, they would fall elsewhere)."""
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _is_pdf_given(monkeypatch, tmp_path, **marks):
    from partiscan import calibration as C
    from partiscan.model import PageImage
    from partiscan.project import Project
    src = tmp_path / "p.pdf"
    src.write_bytes(b"%PDF-")
    seen = []

    def calibrate(pr, _reread, _judge, is_pdf=False, dpi=300):
        seen.append(is_pdf)
        return pr, "", {}
    monkeypatch.setattr(C, "calibrate", calibrate)
    page = PageImage(index=0, source=str(src), source_page=0, image_file="p.png", dpi=300, width=10, height=10)
    for k, v in marks.items():
        setattr(page, k, v)
    p = Project()
    p._calibrate_page(SimpleNamespace(page=page), None, page, None, None, None, None, [])
    return seen


def test_resolution_kept_when_corrected_by_hand(monkeypatch, tmp_path):
    assert _is_pdf_given(monkeypatch, tmp_path) == [True]
    assert _is_pdf_given(monkeypatch, tmp_path, manual_staves=[[0, 0, 5, 5]]) == [False]
    assert _is_pdf_given(monkeypatch, tmp_path, manual_systems=[[0, 9]]) == [False]
