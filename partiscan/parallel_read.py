"""Reading several pages in parallel (separate processes).

Each page is read independently (image, staves, symbols, text): this is the long part, and
it is mostly Python, hence limited to one core per process. Score assembly is still done
afterwards, in page order, by the main process. Global settings (learned profile, OCR,
restoration…) are passed to each process at startup.
"""
from __future__ import annotations

import os
import time

MIN_PAGES = 2
USER_MAX = [None]  # "pages read in parallel" preference (1 to 6), None: automatic


def default_workers() -> int:
    cores = os.cpu_count() or 2
    return max(1, min(6, cores // 2 - 1 if cores >= 6 else 1))


def n_workers(n_pages: int) -> int:
    if USER_MAX[0]:
        return max(1, min(n_pages, int(USER_MAX[0])))
    v = os.environ.get("PARTISCAN_WORKERS")
    if v:
        try:
            return max(1, min(n_pages, int(v)))
        except ValueError:
            pass
    cores = os.cpu_count() or 2
    # physical cores, keeping some margin for the interface; memory: 100 to 300 MB per page
    return max(1, min(n_pages, 6, cores // 2 - 1 if cores >= 6 else 1))


def settings_snapshot(profile_key, single_line: bool) -> dict:
    from .omr import restore as R
    from .omr import text as T
    from .omr import symbol_net as SN
    return {"profile": profile_key, "single_line": bool(single_line), "restore": R._mode[0],
            "ocr": T.OCR_ENABLED[0], "dir_ocr": T.DIRECTIONS_OCR[0], "net": SN.ENABLED[0],
            "netfile": SN.model_path(), "lowres": R._lowres_user[0], "gpu": _gpu_on()}


def _gpu_on() -> bool:
    from . import accel
    return bool(accel.GPU_ON[0])


def _init(cfg: dict, queue=None) -> None:
    """Initialisation of a reading process (once)."""
    os.environ.setdefault("OMP_NUM_THREADS", "2")
    if cfg.get("threads"):
        os.environ["PS_ORT_THREADS"] = str(cfg["threads"])  # networks: share of the cores per process
    if not os.environ.get("PS_NOTHREADCAP"):
        # each reading process limits itself to its share of the cores: OpenCV, matrix computations and OCR
        # each took all the cores, in each of the processes (5 processes × 16 threads on a 16-thread CPU: the
        # busy pages of the first batch took 30 to 50 s instead of 10 to 25)
        nt = str(max(1, int(cfg.get("threads") or 1)))
        for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
            os.environ[k] = nt
        try:
            import cv2
            cv2.setNumThreads(int(nt))
        except Exception:  # noqa: BLE001
            pass
    if queue is not None:
        from . import page_progress as PP
        PP.HOOK[0] = lambda idx, f, st: queue.put_nowait((idx, f, st))
    from .learning import use_profile
    from .omr import restore as R
    from .omr import staves as S
    from .omr import symbol_net as SN
    from .omr import text as T
    from . import accel
    accel.set_gpu(cfg.get("gpu", True))
    R._mode[0] = cfg["restore"]
    R.set_lowres_model(cfg.get("lowres", ""))
    T.OCR_ENABLED[0] = cfg["ocr"]
    T.DIRECTIONS_OCR[0] = cfg["dir_ocr"]
    SN.ENABLED[0] = cfg["net"]
    SN.set_model(cfg.get("netfile"))
    S.FORCE_SINGLE[0] = cfg["single_line"]
    ctx = use_profile(cfg["profile"])
    ctx.__enter__()  # active profile for the whole life of the process
    globals()["_ctx"] = ctx


class _CheckContext:
    """What the re-read of a page needs from the project (instruments, kind of score), in a
    reading process: the out-of-range check and its re-read are done there, in parallel, instead
    of one page after the other in the interface's process (80 s per page, during which the
    other pages, already read, waited at "waiting for HOMR")."""

    def __init__(self, ctx: dict, img_path: str):
        from types import SimpleNamespace
        self._specs = ctx.get("specs")
        self.score = SimpleNamespace(kind=ctx.get("kind", ""), staves_per_system=ctx.get("spp", 0))
        self._img = img_path

    def current_specs(self):
        return self._specs

    def page_image_path(self, page, render=True):
        return self._img


def _check_in_process(pr, gray, page, img_path, ctx, spans, mchars):
    """Out-of-range notes (or calibration): page re-read with other settings, here."""
    from . import calibration as C
    from .project import Project
    from .omr.engine import assemble, read_gray_page
    C.ENABLED[0] = bool(ctx.get("calib"))
    pc = _CheckContext(ctx, img_path)
    if not (C.ENABLED[0] or Project._range_problem(pc, pr)):
        return pr
    msgs: list = []
    from . import page_progress as PP
    h = PP.HOOK[0]
    if h is not None:   # the gauge does not start again from zero: last stretch of the page
        PP.HOOK[0] = lambda i, f, st: h(i, 0.95 + 0.04 * f, "relecture (notes hors tessiture)")
    PP._last[0] = -1.0
    try:
        best = Project._calibrate_page(pc, pr, gray, page, spans, mchars, read_gray_page, assemble, msgs)
    finally:
        PP.HOOK[0] = h
    best.warnings = list(best.warnings or []) + [m.split(" : ", 1)[-1].rstrip(".") for m in msgs]
    if hasattr(best, "_calib_gray"):
        best._calib_gray = None
    return best


def _read_one(task):
    """task: (page, image path[, check context]). Returns (index, PageRead without image, log
    text, error message)."""
    page, img_path = task[0], task[1]
    ctx = task[2] if len(task) > 2 else None
    from . import perf
    from .omr.engine import read_gray_page
    from .omr.image import load_image, save_png
    from .omr.text import page_music_chars, page_text_spans
    from . import page_progress as PP
    PP.start(page.index)
    t0 = time.perf_counter()
    perf.take()
    try:
        from .project import ensure_page_file
        ensure_page_file(page, img_path)
        gray = load_image(img_path)
        spans = mchars = None
        if page.source.lower().endswith(".pdf") and os.path.exists(page.source):
            spans = page_text_spans(page.source, page.source_page, page.dpi, page.crop or None)
            mchars = page_music_chars(page.source, page.source_page, page.dpi, page.crop or None)
        pr = read_gray_page(gray, page, text_spans=spans, music_chars=mchars)
        if pr.gray is not gray:
            save_png(img_path, pr.gray)  # deskewed image
        if ctx is not None:
            g_ = pr.gray if pr.gray is not None else gray
            try:
                with perf.phase("contrôle"):
                    pr = _check_in_process(pr, g_, page, img_path, ctx, spans, mchars)
                pr._checked_here = True
            except Exception:  # noqa: BLE001 — the check is redone in the main process
                import traceback
                traceback.print_exc()
        try:
            # shapes of the clefs at the start of the staves, for the assembly vote (which no longer has the
            # image): without them, the cello's bass clef read as "G" won
            from .omr.engine import precompute_clef_shapes
            precompute_clef_shapes(pr)
        except Exception:  # noqa: BLE001
            pass
        pr.gray = None  # useless for the assembly: avoid sending it back
        if pr.restored is not None:  # restored image: saved here, not sent back
            d, f = os.path.split(img_path)
            save_png(os.path.join(d, "restored_" + f), pr.restored)
            pr.restored = None
        dt_, ph_ = time.perf_counter() - t0, perf.take()
        page.read_seconds = round(dt_, 1)
        page.read_phases = {k: round(float(v), 2) for k, v in ph_.items() if v >= 0.05}
        log = f"lecture page {page.index + 1} : {perf.describe(dt_, ph_)}"
        return page.index, pr, log, None
    except Exception as ex:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        return page.index, None, "", f"{type(ex).__name__} : {ex}"


_POOL: dict = {"ex": None, "key": None, "q": None, "n": 0}


def shutdown_pool() -> None:
    """Stops the reading processes kept between two batches (end of recognition, program
    exit)."""
    ex = _POOL.get("ex")
    _POOL.update(ex=None, key=None, q=None, n=0)
    if ex is not None:
        try:
            ex.shutdown(wait=False, cancel_futures=True)
        except Exception:  # noqa: BLE001
            pass


def _pool(cfg, workers, want_queue):
    """Reading processes, kept from one batch to the next: each new batch used to restart 5
    processes (Python startup, loading of the networks and OCR, graphics card), i.e. 15 s to
    2 min before reading the first page of the batch. Same settings and enough processes: the
    previous batch's ones are reused."""
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor
    key = (repr(sorted((k, v) for k, v in cfg.items() if k != "threads")), bool(want_queue))
    ex = _POOL.get("ex")
    if ex is not None and _POOL["key"] == key and _POOL["n"] >= workers and not getattr(ex, "_broken", False) \
            and not os.environ.get("PS_NOPOOLKEEP"):
        return ex, _POOL["q"]
    shutdown_pool()
    ctx = mp.get_context("spawn")  # identical on Windows and Linux
    qu = ctx.Queue() if want_queue else None
    ex = ProcessPoolExecutor(max_workers=workers, mp_context=ctx, initializer=_init, initargs=(cfg, qu))
    _POOL.update(ex=ex, key=key, q=qu, n=workers)
    return ex, qu


try:
    import atexit as _atexit
    _atexit.register(shutdown_pool)
except Exception:  # noqa: BLE001
    pass


def read_parallel(tasks, cfg, workers, progress=None, cancelled=None, page_progress=None, on_result=None):
    """tasks: [(page, path)] in order. Returns {index: (PageRead|None, log, error)}.
    page_progress(index, fraction, stage): progress of each page being read."""
    import queue as _q
    from concurrent.futures import FIRST_COMPLETED, wait
    out = {}
    cfg = dict(cfg)
    cfg.setdefault("threads", max(1, round(max(1, (os.cpu_count() or 2) // 2) / max(1, workers))))
    ex, qu = _pool(cfg, workers, bool(page_progress))
    while qu is not None:   # messages left over from a previous batch
        try:
            qu.get_nowait()
        except (_q.Empty, OSError, EOFError):
            break

    def drain():
        while qu is not None:
            try:
                idx, f, st = qu.get_nowait()
            except (_q.Empty, OSError, EOFError):
                return
            try:
                page_progress(idx, f, st)
            except Exception:  # noqa: BLE001
                pass

    stopped = False
    keep = not os.environ.get("PS_NOPOOLKEEP")
    try:
        futs = [ex.submit(_read_one, t) for t in tasks]
        pending = set(futs)
        done = 0
        while pending:
            done_, pending = wait(pending, timeout=0.25, return_when=FIRST_COMPLETED)
            drain()
            for f in done_:
                if f.cancelled():
                    continue
                idx, pr, log, err = f.result()
                out[idx] = (pr, log, err)
                done += 1
                if on_result is not None:
                    # page delivered as soon as it is read (1st page: correctable while the others continue in
                    # their processes)
                    try:
                        on_result(idx, out[idx])
                    except Exception:  # noqa: BLE001
                        pass
                if page_progress:
                    page_progress(idx, 1.0, "end")
                if progress:
                    progress(done, len(tasks), f"Pages lues : {done} / {len(tasks)}…")
            if cancelled and cancelled():
                # cancellation: the pages in progress are abandoned right away
                stopped = True
                for p in list(getattr(ex, "_processes", {}).values()):
                    try:
                        p.terminate()
                    except Exception:  # noqa: BLE001
                        pass
                break
    except Exception:
        stopped = True   # process lost (broken pool): it will be recreated at the next batch
        raise
    finally:
        if stopped or not keep:
            if _POOL.get("ex") is ex:
                _POOL.update(ex=None, key=None, q=None, n=0)
            try:
                ex.shutdown(wait=not stopped, cancel_futures=True)
            except Exception:  # noqa: BLE001
                pass
    return out
