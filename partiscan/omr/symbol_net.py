"""Symbol segmentation network (experimental).

A small U-Net (tools/nn) gives, for each pixel of a staff strip, the category of the
symbol (black head, half-note head, whole note, stem, beam, rest…). The ONNX model is
optional: without it, reading works as before.
"""
from __future__ import annotations

import os
from typing import Optional

import numpy as np

BUILTIN_PATH = os.path.join(os.path.dirname(__file__), "symbols_net.onnx")
MODEL_PATH = os.environ.get("PS_NETFILE") or BUILTIN_PATH
CLASSES = ["background", "slur", "ledger_line", "barline", "clef", "stem", "beam", "flag", "dot",
           "accidental", "rest", "black_head", "half_head", "whole_head"]
D_NET = 10
ABOVE, BELOW = 4.0, 4.0
ENABLED = [True]
_session = [None, None]


def set_model(path: str | None) -> None:
    """Network chosen in the preferences (.onnx file); empty: built-in network. A file that
    cannot be found falls back to the built-in network."""
    global MODEL_PATH
    new = path if path and os.path.exists(path) else (os.environ.get("PS_NETFILE") or BUILTIN_PATH)
    if new != MODEL_PATH:
        MODEL_PATH = new
        _session[0] = _session[1] = None


def model_path() -> str:
    return MODEL_PATH


def available() -> bool:
    if not ENABLED[0] or os.environ.get("PS_NONET"):
        return False
    if _session[0] is None and _session[1] is None:
        try:
            if not os.path.exists(MODEL_PATH):
                raise FileNotFoundError(MODEL_PATH)
            from .. import accel
            nt = os.environ.get("PS_ORT_THREADS")
            nt = max(1, int(nt)) if nt else max(1, min(8, (os.cpu_count() or 2) // 2))
            # graphics card if possible (accel.py), otherwise CPU
            _session[0] = accel.session(MODEL_PATH, nt)
        except Exception as ex:  # noqa: BLE001
            _session[1] = ex
    return _session[0] is not None


def segment(binary_local: np.ndarray, top: float, bottom: float, d: float, keep=None) -> Optional[tuple]:
    """binary_local: binary image (1 = ink) of the area of a staff, lines included;
    top / bottom: local ordinates of the outer lines; d: staff space.
    Returns (probabilities (C, H, W) at the scale of the local image, y0) where y0 is the
    first line covered, or None."""
    if not available():
        return None
    import cv2
    H, W = binary_local.shape
    y0 = int(round(top - ABOVE * d))
    y1 = int(round(bottom + BELOW * d))
    pad_top = max(0, -y0)
    crop = binary_local[max(0, y0):min(H, y1)]
    if crop.size == 0:
        return None
    img = (1 - crop.astype(np.float32))  # 1 = papier
    if pad_top:
        img = np.vstack([np.ones((pad_top, W), np.float32), img])
    if img.shape[0] < y1 - y0:
        img = np.vstack([img, np.ones((y1 - y0 - img.shape[0], W), np.float32)])
    s = D_NET / d
    out_h = int(round((4 + ABOVE + BELOW) * D_NET))
    out_w = max(8, int(round(W * s)))
    small = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_AREA)
    from .. import accel
    sess = _session[0]
    gpu = accel.on_gpu(sess)
    # graphics card: widths rounded to 128 px (few different shapes, each prepared only once by DirectML);
    # CPU: multiple of 8 as before
    q = 128 if gpu else 8
    pw = (out_w + q - 1) // q * q
    ph = (out_h + 7) // 8 * 8
    x = np.ones((1, 1, ph, pw), np.float32)
    x[0, 0, :out_h, :out_w] = small
    from ..perf import phase
    try:
        with phase("réseau symboles"):
            logits = accel.run(sess, None, {"image": x})[0][0, :, :out_h, :out_w]
    except Exception as ex:  # noqa: BLE001
        if not gpu:
            raise
        # the graphics card refuses: CPU from now on
        accel.mark_failed(ex)
        _session[0] = _session[1] = None
        if not available():
            return None
        return segment(binary_local, top, bottom, d, keep)
    e = np.exp(logits - logits.max(axis=0, keepdims=True))
    prob = e / e.sum(axis=0, keepdims=True)
    # only the useful categories are rescaled to the page (costly)
    idx = range(len(prob)) if keep is None else [CLASSES.index(k) for k in keep]
    full = np.zeros((len(prob), y1 - y0, W), np.float32)
    for i in idx:
        full[i] = cv2.resize(prob[i], (W, y1 - y0), interpolation=cv2.INTER_LINEAR)
    return full, y0
