"""Restoration of low-quality scans by a small neural network.

The network (U-Net, a few hundred thousand parameters, file "restore_model.onnx") was
trained on pairs of a clean page / the same page degraded like a bad scan (low
resolution, JPEG, faint or broken lines, wavy lines, specks): it returns a sharp binary
image at the engine's working scale. It knows the shape of scores: it rejoins a faint
stem, a broken barline, a broken staff line.

Runs on the CPU through ONNX Runtime (optional module); without it, reading happens
without restoration.

Modes: "auto" ("poor" quality pages only), "always" (all scans), "never"."""
from __future__ import annotations

import os
from typing import Callable, Optional

import cv2
import numpy as np

MODEL_PATH = os.environ.get("PARTISCAN_RESTORE_MODEL") or os.path.join(os.path.dirname(__file__), "restore_model.onnx")
MODES = ["auto", "always", "never"]
MODE_LABELS = {"auto": "Scans de qualité « faible » seulement", "always": "Tous les scans",
               "never": "Jamais"}
TILE = 512
OVERLAP = 32
D_MIN, D_MAX, D_TARGET = 13.0, 25.0, 18.0

# network dedicated to low-resolution pages (screenshots, PDFs at 90-150 dpi): optional
LOWRES_PATH = os.environ.get("PARTISCAN_RESTORE_LOWRES") or os.path.join(os.path.dirname(__file__),
                                                                       "restore_lowres.onnx")

_mode = [os.environ.get("PARTISCAN_RESTORE", "auto")]
_session = [None]
_sessions: dict = {}


def set_mode(mode: str) -> None:
    _mode[0] = mode if mode in MODES else "auto"


def mode() -> str:
    return _mode[0]


def available() -> bool:
    if not os.path.exists(MODEL_PATH):
        return False
    try:
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def wanted(quality: str) -> bool:
    """Should the page be restored (according to the mode and the measured quality)?"""
    m = _mode[0]
    if m == "never" or quality == "digital" or not available():
        return False
    return m == "always" or quality == "poor"


_lowres_user = [""]  # low-resolution network chosen in the preferences ("": the shipped one, if it exists)


def set_lowres_model(path) -> None:
    _lowres_user[0] = str(path or "")


def lowres_path() -> str:
    p = _lowres_user[0]
    return p if p and os.path.exists(p) else LOWRES_PATH


def lowres_available() -> bool:
    if _lowres_user[0] == "off" or not os.path.exists(lowres_path()) or _mode[0] == "never":
        return False
    try:
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _get_session(path: str | None = None):
    """Network session (graphics card if possible, see accel.py). Parallel reading: each
    process limits itself to its share of the cores (PS_ORT_THREADS), otherwise 5 processes
    × 8 threads fight over 8 cores."""
    from .. import accel
    nt = os.environ.get("PS_ORT_THREADS")
    nt = int(nt) if nt else None
    if path and path != MODEL_PATH:
        if path not in _sessions:
            _sessions[path] = accel.session(path, nt, mem_arena=False, optimize=False)
        return _sessions[path]
    if _session[0] is None:
        _session[0] = accel.session(MODEL_PATH, nt, mem_arena=False)
    return _session[0]


def _cpu_fallback(model: str | None, ex: Exception):
    """The graphics card failed during the computation: sessions rebuilt on the CPU."""
    from .. import accel
    accel.mark_failed(ex)
    _session[0] = None
    _sessions.clear()
    return _get_session(model)


BATCH = int(os.environ.get("PS_RESTORE_BATCH", "8") or 8)


def ink_probability(gray: np.ndarray, progress: Optional[Callable[[float], None]] = None,
                    mask: Optional[np.ndarray] = None, model: str | None = None) -> np.ndarray:
    """Ink probability (float32, same size) by overlapping tiles.
    mask (same size, boolean): only the tiles that touch it go through the network;
    elsewhere, the image itself (ink = dark grey)."""
    sess = _get_session(model)
    h, w = gray.shape
    step = TILE - 2 * OVERLAP
    H = int(np.ceil(h / step)) * step + 2 * OVERLAP
    W = int(np.ceil(w / step)) * step + 2 * OVERLAP
    pad = np.full((H, W), 255, np.uint8)
    pad[OVERLAP:OVERLAP + h, OVERLAP:OVERLAP + w] = gray
    out = np.full((H, W), -20.0, np.float32)
    mpad = None
    if mask is not None:
        mpad = np.zeros((H, W), bool)
        mpad[OVERLAP:OVERLAP + h, OVERLAP:OVERLAP + w] = mask
        out[pad < 128] = 20.0
    ys = list(range(0, H - TILE + 1, step))
    xs = list(range(0, W - TILE + 1, step))
    n = len(ys) * len(xs)
    # useful tiles (neither white nor outside the mask), passed through the network in batches: one call per
    # batch instead of one per tile (much less overhead, especially on the graphics card)
    todo = []
    for y in ys:
        for x in xs:
            t = pad[y:y + TILE, x:x + TILE]
            if t.min() > 229 or (mpad is not None and not mpad[y + OVERLAP:y + TILE - OVERLAP,
                                                               x + OVERLAP:x + TILE - OVERLAP].any()):
                continue
            todo.append((y, x))
    skipped = n - len(todo)
    bs = max(1, BATCH)
    i = 0
    while i < len(todo):
        chunk = todo[i:i + bs]
        batch = np.stack([pad[y:y + TILE, x:x + TILE] for y, x in chunk]).astype(np.float32)[:, None] / 255.0
        try:
            from .. import accel
            logits = accel.run(sess, None, {"image": batch})[0]
        except Exception as ex:  # noqa: BLE001
            if bs > 1:
                # network exported for one tile at a time: batches abandoned
                bs = 1
                continue
            from .. import accel
            if accel.on_gpu(sess):
                sess = _cpu_fallback(model, ex)
                continue
            raise
        for (y, x), lg in zip(chunk, logits):
            out[y + OVERLAP:y + TILE - OVERLAP, x + OVERLAP:x + TILE - OVERLAP] = \
                lg[0, OVERLAP:TILE - OVERLAP, OVERLAP:TILE - OVERLAP]
        i += len(chunk)
        if progress:
            progress(min(1.0, (skipped + i) / max(1, n)))
    logit = out[OVERLAP:OVERLAP + h, OVERLAP:OVERLAP + w]
    return (1.0 / (1.0 + np.exp(-np.clip(logit, -30, 30)))).astype(np.float32)


def restore(gray: np.ndarray, space: float = 0.0,
            progress: Optional[Callable[[float], None]] = None, model: str | None = None) -> np.ndarray:
    """Restored image (uint8, 255 = background, 0 = ink), same size as the input.
    "space": measured staff space (px); the image is rescaled to the training scale if
    needed."""
    h, w = gray.shape
    s = 1.0
    if space and not (D_MIN <= space <= D_MAX):
        s = D_TARGET / space
    src = gray if s == 1.0 else cv2.resize(gray, (int(round(w * s)), int(round(h * s))),
                                          interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    from ..perf import phase
    with phase("restauration"):
        p = ink_probability(src, progress, model=model)
    if s != 1.0:
        p = cv2.resize(p, (w, h), interpolation=cv2.INTER_LINEAR)
    return np.where(p > 0.5, 0, 255).astype(np.uint8)


def guided_binary(gray: np.ndarray, binary: np.ndarray, space: float, staves=None,
                  progress: Optional[Callable[[float], None]] = None) -> np.ndarray:
    """Guided repair of the binary page image (1 = ink):
    - the ink proposed by the network is only added near ink already present (faint stem,
      broken line or barline): nothing is invented in empty areas;
    - the ink the network deems spurious (specks, grain) is removed."""
    h, w = gray.shape
    s = 1.0
    if space and not (D_MIN <= space <= D_MAX):
        s = D_TARGET / space
    src = gray if s == 1.0 else cv2.resize(gray, (int(round(w * s)), int(round(h * s))),
                                          interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    from ..perf import phase
    mask = None
    if staves and not os.environ.get("PS_RESTORE_FULL"):
        # only the staff strips (± 7 staff spaces) are read afterwards: the network does not run over the
        # margins, titles or large blank areas
        mask = np.zeros(src.shape, bool)
        d7 = 7 * (space or 16) * s
        for st in staves:
            xm = (st.x0 + st.x1) / 2
            y0 = int(max(0, (float(st.top(xm)) * s) - d7))
            y1 = int(min(src.shape[0], float(st.bottom(xm)) * s + d7))
            mask[y0:y1, :] = True
    with phase("restauration"):
        p = ink_probability(src, progress, mask)
    if s != 1.0:
        p = cv2.resize(p, (w, h), interpolation=cv2.INTER_LINEAR)
    net = (p > 0.5).astype(np.uint8)
    # candidates: gaps between two pieces of ink, never beyond the end of a line — vertical (stems, barlines),
    # small round gaps, and horizontal only on staff lines (the network must not draw lines between noteheads)
    L = max(3, int(round(0.8 * (space or 16)))) | 1
    near = binary.copy()
    near |= cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((L, 1), np.uint8))
    e = max(3, L // 3) | 1
    near |= cv2.morphologyEx(binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (e, e)))
    if staves:
        rows = np.zeros_like(binary)
        for st in staves:
            if getattr(st, "n_lines", 5) != 5:
                continue
            xs = np.arange(int(st.x0), int(st.x1) + 1, 8)
            th = max(1, int(round(getattr(st, "line_thickness", 2))))
            for ln in st.lines:
                pts = np.stack([xs, [ln.y(x) for x in xs]], 1).round().astype(np.int32)
                cv2.polylines(rows, [pts], False, 1, thickness=2 * th + 1)
        near |= cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((1, 2 * L + 1), np.uint8)) & rows
    keep = cv2.dilate((p > 0.3).astype(np.uint8), np.ones((3, 3), np.uint8))
    # closed holes the size of a white head (inside of a half note, a whole note): never filled — a half note
    # must not become a quarter note
    sp = space or 16
    inv = (1 - binary).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    small = np.zeros(n, bool)
    if n > 1:
        a = st[:, cv2.CC_STAT_AREA]
        ww, hh = st[:, cv2.CC_STAT_WIDTH], st[:, cv2.CC_STAT_HEIGHT]
        ratio = ww / np.maximum(hh, 1)
        small = ((a >= 0.05 * sp * sp) & (a <= 0.45 * sp * sp) & (ww >= 0.3 * sp) & (ww <= 1.0 * sp)
                 & (hh >= 0.15 * sp) & (hh <= 0.65 * sp) & (ratio >= 0.9) & (ratio <= 3.0)
                 & (a >= 0.45 * ww * hh))  # filled oval, not a slit between two lines
        small[0] = False
        # a real hole is clearly white on the scan; a light spot in the middle of a badly printed black head
        # stays greyish (the network is right to fill it)
        idx = np.nonzero(small)[0]
        if len(idx):
            paper = float(np.percentile(gray, 90))
            sums = np.bincount(lab.ravel(), weights=gray.ravel().astype(np.float64), minlength=n)
            mean = sums / np.maximum(a, 1)
            small &= mean >= paper - 30
    holes = small[lab].astype(np.uint8)
    if not os.environ.get("PS_HOLEPROT"):
        holes[:] = 0  # experimental: helps the brass, hinders the basses on a test score (disabled)
    keep = keep | _dot_keep(binary, sp)
    return ((binary & keep) | (net & near & (1 - holes))).astype(np.uint8)


def _dot_keep(binary: np.ndarray, sp: float) -> np.ndarray:
    """Small round dots just to the right of a head (augmentation dots): the network sometimes
    takes them for grain; they are kept."""
    out = np.zeros_like(binary)
    if os.environ.get("PS_NODOTKEEP"):
        return out
    n, lab, st, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if n <= 1:
        return out
    x, y, ww, hh, a = (st[:, i] for i in range(5))
    dot = ((a >= 0.03 * sp * sp) & (a <= 0.25 * sp * sp) & (ww >= 0.15 * sp) & (ww <= 0.55 * sp)
           & (hh >= 0.15 * sp) & (hh <= 0.55 * sp) & (a >= 0.5 * ww * hh))
    dot[0] = False
    idx = np.nonzero(dot)[0]
    if not len(idx):
        return out
    big = (a >= 0.5 * sp * sp)
    big[0] = False
    H, W = binary.shape
    keep_ids = []
    for i in idx:
        cy = y[i] + hh[i] // 2
        x1 = max(0, int(x[i] - 1.4 * sp)); x2 = int(x[i])
        y1 = max(0, int(cy - 0.35 * sp)); y2 = min(H, int(cy + 0.35 * sp) + 1)
        win = lab[y1:y2, x1:x2]
        if win.size and big[np.unique(win)].any():
            keep_ids.append(i)
    if keep_ids:
        out[np.isin(lab, keep_ids)] = 1
    return out
