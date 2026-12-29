"""Choice of the hardware that runs the networks (ONNX Runtime).

On Windows, the "onnxruntime-directml" package runs the networks on the graphics card
(Intel, AMD or NVIDIA) through DirectML. Without this package, or if the card refuses a
network, everything stays on the CPU, as before.

Setting: "Use the graphics card" preference (GPU_ON); PS_NOGPU=1 forbids it.
The parallel reading processes receive the setting at startup.
"""
from __future__ import annotations

import os
import threading

GPU_ON = [True]       # user preference
_failed = [False]     # the card refused a network: CPU for the rest of the session
DML = "DmlExecutionProvider"


# DirectML does not accept simultaneous computations coming from several threads of the same process (crash in
# onnxruntime, AMD card, 0.38.67: HOMR readers in parallel): session creation and computations on the card,
# one at a time
GPU_LOCK = threading.RLock()


def set_gpu(on: bool) -> None:
    GPU_ON[0] = bool(on)


def dml_present() -> bool:
    """DirectML installed (onnxruntime-directml package)?"""
    try:
        import onnxruntime as ort
        return DML in ort.get_available_providers()
    except Exception:  # noqa: BLE001
        return False


def gpu_wanted() -> bool:
    return GPU_ON[0] and not _failed[0] and not os.environ.get("PS_NOGPU") and dml_present()


def mark_failed(ex: Exception | None = None) -> None:
    """The graphics card failed on a network: back to the CPU (once)."""
    if _failed[0]:
        return
    _failed[0] = True
    try:
        from .crashlog import log
        log(f"carte graphique (DirectML) abandonnée : {type(ex).__name__ if ex else ''} {ex or ''}".strip())
    except Exception:  # noqa: BLE001
        pass


def describe() -> str:
    """Hardware actually used (log, "About" window)."""
    if gpu_wanted():
        return "carte graphique (DirectML)"
    if GPU_ON[0] and not dml_present() and os.name == "nt":
        return "processeur (DirectML non installé)"
    return "processeur"


def session(path: str, threads: int | None = None, gpu: bool = True, mem_arena: bool = True,
            optimize: bool = True):
    """ONNX Runtime session: graphics card if possible, otherwise CPU.
    threads: number of CPU threads (None: ONNX Runtime's choice)."""
    import onnxruntime as ort

    def opts(dml: bool):
        so = ort.SessionOptions()
        if optimize:
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        if not mem_arena:
            so.enable_cpu_mem_arena = False
        if threads:
            so.intra_op_num_threads = max(1, int(threads))
            so.inter_op_num_threads = 1
        if dml:
            # DirectML requirements
            so.enable_mem_pattern = False
            so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        return so

    if gpu and gpu_wanted():
        try:
            with GPU_LOCK:
                return ort.InferenceSession(path, opts(True), providers=[DML, "CPUExecutionProvider"])
        except Exception as ex:  # noqa: BLE001
            mark_failed(ex)
    return ort.InferenceSession(path, opts(False), providers=["CPUExecutionProvider"])


def on_gpu(sess) -> bool:
    try:
        return DML in sess.get_providers()
    except Exception:  # noqa: BLE001
        return False


def run(sess, outputs, feeds):
    """sess.run, a single computation at a time on the graphics card."""
    if on_gpu(sess):
        with GPU_LOCK:
            return sess.run(outputs, feeds)
    return sess.run(outputs, feeds)
