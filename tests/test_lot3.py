"""Batch 3: full score on the systems of the original, page cropping, "HOMR only" trial."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from partiscan.model import BBox, Direction, Event, Measure, Note, PageImage, Part, Pitch, Score  # noqa: E402


def test_conductor_keeps_original_systems():
    from partiscan.gui.score_view import verovio_options
    sc = Score(parts=[Part(name="Fl."), Part(name="Cl.")])
    sc.kind = "score"
    o = verovio_options(sc, 1200, 40, True, one_line=True)
    assert o["breaks"] == "encoded"  # system breaks of the original: stacked systems


def test_crop_image_page(tmp_path):
    from partiscan.omr.image import save_png
    from partiscan.project import Project
    pr = Project()
    g = np.full((400, 300), 255, np.uint8)
    g[100:200, 50:250] = 0
    src = tmp_path / "p.png"
    save_png(str(src), g)
    pr.import_file(str(src))
    page = pr.pages[0]
    H, W = pr.load_page_gray(page).shape
    pr.crop_page(page, (0.1, 0.2, 0.9, 0.6))
    out = pr.load_page_gray(page)
    assert abs(out.shape[0] - 0.4 * H) <= 1 and abs(out.shape[1] - 0.8 * W) <= 1
    assert (page.height, page.width) == out.shape
    assert not page.read


def test_crop_pdf_page_and_text(tmp_path):
    import pymupdf
    from partiscan.omr.text import page_text_spans
    from partiscan.project import Project
    pdf = tmp_path / "t.pdf"
    doc = pymupdf.open()
    p = doc.new_page(width=600, height=800)
    p.insert_text((400, 500), "Trompette", fontsize=14)
    doc.save(str(pdf))
    full = page_text_spans(str(pdf), 0, 72)
    cut = page_text_spans(str(pdf), 0, 72, crop=[0.5, 0.5, 1.0, 1.0])
    f = [s for s in full if s.text == "Trompette"][0]
    c = [s for s in cut if s.text == "Trompette"][0]
    assert abs((f.x0 - c.x0) - 300) < 1 and abs((f.y0 - c.y0) - 400) < 1
    assert not page_text_spans(str(pdf), 0, 72, crop=[0, 0, 0.5, 0.5])  # hors cadre
    pr = Project()
    pr.import_file(str(pdf), split=False)
    page = pr.pages[0]
    pr.crop_page(page, (0.0, 0.0, 0.5, 1.0))
    assert page.crop == [0.0, 0.0, 0.5, 1.0]
    h, w = pr.load_page_gray(page).shape  # left half: 300 x 800 points
    assert abs(h / w - 800 / 300) < 0.02


def test_homr_only_replaces_every_measure(monkeypatch):
    from partiscan.omr import homr_reader as HR

    def ev(step):
        return Event(kind="note", duration_type="whole", notes=[Note(pitch=Pitch(step, 5, 0))])
    ms = []
    for k, step in enumerate("CDE"):
        m = Measure(events=[ev(step)])
        m.bbox = BBox(page=0, x=100 * k, y=10, w=90, h=40)
        ms.append(m)
    ms[1].directions = [Direction(kind="dynamic", value="p", event_id=ms[1].events[0].id)]
    sc = Score(parts=[Part(name="Flûte", measures=ms)], pages=[PageImage(index=0, source="x.png")])

    class _P:
        score = sc
        pages = sc.pages

        def load_page_gray(self, page):
            return np.full((100, 400), 255, np.uint8)
    monkeypatch.setattr(HR, "available", lambda force=False: True)
    monkeypatch.setattr(HR, "_read_line", lambda img: [Measure(events=[ev(s)]) for s in "GAB"])
    st = HR.reread_bad_measures(_P(), [0], everything=True)
    assert st["remplacees"] == 3
    assert [m.events[0].notes[0].pitch.step for m in ms] == list("GAB")
    assert ms[1].directions[0].event_id is None  # dynamic kept, at the start of the measure
    # different number of measures: the PartiScan line is kept
    monkeypatch.setattr(HR, "_read_line", lambda img: [Measure(events=[ev("F")])])
    st = HR.reread_bad_measures(_P(), [0], everything=True)
    assert st["non_alignees"] == 1 and [m.events[0].notes[0].pitch.step for m in ms] == list("GAB")


def test_grand_staff_split():
    """Grand staff (piano): upper and lower symbols separated, mixed chords split."""
    from partiscan.omr import homr_reader as HR
    from partiscan.omr.homr.transformer.vocabulary import EncodedSymbol as S
    syms = [S("clef_G2", position="upper"), S("chord"), S("clef_F4", position="lower"),
            S("note_4", "C5", position="upper"), S("chord"), S("note_4", "C3", position="lower"),
            S("note_4", "D5", position="upper"), S("chord"), S("note_4", "F5", position="upper"),
            S("rest_2", position="lower"), S("barline")]
    up = HR._split_staff(syms, False)
    lo = HR._split_staff(syms, True)
    assert [(s.rhythm, s.pitch) for s in up if s.rhythm != "chord"] == [
        ("clef_G2", "."), ("note_4", "C5"), ("note_4", "D5"), ("note_4", "F5"), ("barline", ".")]
    assert [s.rhythm for s in up].count("chord") == 1  # D5 + F5: chord kept
    assert [(s.rhythm, s.pitch, s.position) for s in lo if s.rhythm != "chord"] == [
        ("clef_F4", ".", "upper"), ("note_4", "C3", "upper"), ("rest_2", ".", "upper"), ("barline", ".", ".")]
    assert "chord" not in [s.rhythm for s in lo]
