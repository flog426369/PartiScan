"""Instrument names written at 90° in the margin, along a brace."""
import types

import cv2
import numpy as np
import pytest

from partiscan.omr import text as T

D = 16.0


def _staves(n, x0=330.0, pitch=140):
    out = []
    for k in range(n):
        top = 100.0 + k * pitch
        out.append(types.SimpleNamespace(index=k, system=0, x0=x0, x1=900.0, space=D, n_lines=5,
                                         top=lambda x, t=top: t, bottom=lambda x, t=top: t + 4 * D))
    return out


def _write(img, lines, x, y, size=0.75, step=34):
    for k, t in enumerate(lines):
        cv2.putText(img, t, (x, y + k * step), cv2.FONT_HERSHEY_DUPLEX, size, 0, 2, cv2.LINE_AA)


def _page(n=5, turned=(), upright=(), turn=cv2.ROTATE_90_COUNTERCLOCKWISE):
    img = np.full((160 + 140 * n, 1000), 255, np.uint8)
    for lines, middle in turned:
        block = np.full((110, 900), 255, np.uint8)
        _write(block, lines, 10, 30)
        block = cv2.rotate(block[:, :np.flatnonzero((block < 128).any(axis=0))[-1] + 10], turn)
        y0 = middle - block.shape[0] // 2
        img[y0:y0 + block.shape[0], 150:260] = block
    for lines, y in upright:
        _write(img, lines, 150, y)
    return img


@pytest.fixture(autouse=True)
def _ocr():
    if not T.ocr_available():
        pytest.skip("OCR not installed")
    T._ocr_cache.clear()


@pytest.mark.parametrize("turn", [cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE])
def test_name_turned_along_the_brace_goes_to_the_middle_staves(turn):
    sts = _staves(5)
    img = _page(5, [(["Viol. II.", "in 4 gleich stark besetzten"], 342)], [(["Viola"], 700)], turn)
    names = T.instrument_names(T.ocr_spans(img, sts, top=False, small=False), sts)
    assert names[4].startswith("Viola")
    # upright name in the middle of the brace: its two middle staves, and no scrap elsewhere
    assert names[1] == names[2] and names[1].replace(" ", "").rstrip(".") == "Viol.II"
    assert not names.get(0) and not names.get(3)


def test_horizontal_names_are_not_turned():
    stack = [(["Horn", "in F", "2.4."], 115 + 140 * k) for k in range(4)]
    img = _page(4, upright=stack)
    assert T._vertical_blocks(img[:, :320], D) == []


def test_turned_word_without_an_instrument_leaves_the_names():
    sts = _staves(3)
    img = _page(3, [(["Theilweise zusammen"], 272)])
    _write(img, ["Oboe"], 262, 140, 0.6)
    _write(img, ["Viola"], 262, 280, 0.6)
    names = T.instrument_names(T.ocr_spans(img, sts, top=False, small=False), sts)
    assert not any("heil" in v for v in names.values())


def test_second_violins_divided_stay_second_violins():
    from partiscan.layout import spec_from_label
    from partiscan.omr import engine
    specs = [spec_from_label(x) for x in ("Fag.", "Viol. I", "Viol. II", "Br.")]
    labels = dict(enumerate(["Viol.I.", "Viol.I.", "Viol.II.", "Viol.II.", "Br."]))
    res = {i: types.SimpleNamespace(clef=types.SimpleNamespace(sign=c), key=None,
                                    staff=types.SimpleNamespace(n_lines=5)) for i, c in enumerate("GGGGC")}
    parts = [types.SimpleNamespace(measures=[]) for _ in specs]
    plan, _u = engine._plan_by_alignment(list(range(5)), labels, specs, res, len(specs), parts, None)
    assert [a[1] if isinstance(a, tuple) else t[0][0] for t, a in (plan[i] for i in range(5))] == [1, 1, 2, 2, 3]
