"""Key signature read at its places (omr/key_signs.py): clef, order of the signs, same column on all the staves."""
import cv2
import numpy as np
import pytest

from partiscan.omr import key_signs as K


@pytest.fixture(scope="module")
def models():
    with np.load(K.__file__.replace(".py", ".npz")) as f:
        return f["X"], f["w"].astype(int), f["y"]


def _staff(models, fifths, clef, x=40, broken=False):
    """Strip of a staff without its lines, with this key signature."""
    X, w, y = models
    img = np.zeros((int((4 + 2 * K.UP) * K.S), int(K.WIDTH * K.S)), np.float32)
    k = int(np.flatnonzero(y == (0 if fifths > 0 else 1))[0])
    glyph = X[k][:, :w[k]].astype(np.float32) / 255
    for i in range(abs(fifths)):
        p = [q for q in K._places("sharp" if fifths > 0 else "flat", clef, i) if 0 <= q <= 9][0]
        cy, cx = int((K.UP + 4) * K.S - p * K.S / 2), x + int(i * 1.05 * K.S)
        img[cy - K.HALF:cy + K.HALF, cx - w[k] // 2:cx - w[k] // 2 + w[k]] += glyph
    img = np.clip(img, 0, 1)
    if broken:                    # the removal of the staff lines cuts the signs
        for line in range(5):
            r = int((K.UP + line) * K.S)
            img[r - 3:r + 3] = 0
    return cv2.GaussianBlur(img, (3, 3), 0)


@pytest.mark.parametrize("fifths", [-5, -2, -1, 1, 2, 4])
def test_signs_cut_by_the_staff_lines(models, fifths):
    clefs = ["G2", "F4", "C3", "C4"]
    got = K.read_system([_staff(models, fifths, c, broken=True) for c in clefs], clefs, 0.6 * K.S)
    assert [g[0] for g in got] == [fifths] * 4


def test_each_staff_has_its_own_and_none_is_not_a_doubt(models):
    ks = [2, 2, 4, 0, 1]
    got = K.read_system([_staff(models, k, "G2") for k in ks], ["G2"] * 5, 0.6 * K.S)
    assert [g[0] for g in got] == ks


def test_places_of_the_signs_tell_the_clef(models):
    clefs = ["G2", "C4", "C4", "F4"]
    got = K.read_system([_staff(models, 2, c) for c in clefs], ["G2", "C3", None, "F4"], 0.6 * K.S)
    assert [(g[0], g[3]) for g in got] == [(2, "G2"), (2, "C4"), (2, "C4"), (2, "F4")]


def test_other_ink_is_not_a_key_signature():
    strips = []
    for k in range(5):
        img = np.zeros((int((4 + 2 * K.UP) * K.S), int(K.WIDTH * K.S)), np.float32)
        cv2.ellipse(img, (45, 60 + 10 * k), (12, 9), 0, 0, 360, 1, -1)        # note
        cv2.rectangle(img, (55, 10 + 10 * k), (57, 60 + 10 * k), 1, -1)
        strips.append(img)
    assert not any(g[0] for g in K.read_system(strips, ["G2"] * 5, 0.6 * K.S))
