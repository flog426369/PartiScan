import os
from time import perf_counter

import numpy as np
import onnxruntime as ort

from partiscan.omr.homr.onnx_providers import (
    coreml_available,
    coreml_mlprogram_providers,
    gpu_providers,
)
from partiscan.omr.homr.simple_logging import eprint
from partiscan.omr.homr.transformer.configs import Config
from partiscan.omr.homr.type_definitions import NDArray


class Encoder:
    def __init__(self, config: Config) -> None:
        self.use_gpu = False
        if config.use_gpu_inference:
            try:
                providers, device = gpu_providers({"cudnn_conv_algo_search": "DEFAULT"})
                self.encoder = ort.InferenceSession(
                    config.filepaths.encoder_path_fp16,
                    providers=providers,
                )
                self.fp16 = True
                # CoreML binds IO on the CPU even though compute runs on the GPU/ANE.
                active = self.encoder.get_providers()
                if device == "cuda":
                    for active_provider in active:
                        if active_provider in {"CUDAExecutionProvider", "ROCMExecutionProvider"}:
                            self.use_gpu = True
                            break
                    if not self.use_gpu:
                        eprint(
                            "Onnxruntime is not using GPU and therefore falling back to CPU. "
                            "This is slow."
                        )

            except Exception as ex:
                eprint(ex)
                eprint("Going on without GPU support")
                self.encoder = ort.InferenceSession(config.filepaths.encoder_path_fp16)
                self.fp16 = True

        elif config.use_coreml_encoder and coreml_available():
            try:
                # CPUAndGPU skips the (slow) ANE specialization: it halves the
                # session creation time vs "ALL" and inference is even slightly
                # faster (measured on an M1).
                self.encoder = ort.InferenceSession(
                    config.filepaths.encoder_path_fp16,
                    providers=coreml_mlprogram_providers(
                        config.filepaths.encoder_path_fp16, compute_units="CPUAndGPU"
                    ),
                )
                self.fp16 = True
                # use_gpu stays False: CoreML binds IO on the CPU even though
                # the compute runs on the GPU/ANE.
            except Exception as ex:
                eprint(ex)
                eprint("Could not create the CoreML encoder session, using the CPU instead")
                self.encoder = ort.InferenceSession(config.filepaths.encoder_path)
                self.fp16 = False

        else:
            # PartiScan: graphics card through DirectML if possible (outputs read on the CPU), otherwise CPU
            # limited to config.cpu_threads threads
            from partiscan import accel
            self._config = config
            gpu = getattr(config, "allow_dml", False) and accel.gpu_wanted()
            self.encoder = _shared_gpu_session(config) if gpu else None
            if self.encoder is None:
                self.encoder = _cpu_session(config)
            self.fp16 = False

        self.io_binding = self.encoder.io_binding()
        self.device_id = 0

        self.input_name = self.encoder.get_inputs()[0].name
        self.output_name = self.encoder.get_outputs()[0].name

    def generate(self, x: NDArray) -> NDArray:
        if self.fp16:
            self.io_binding.bind_cpu_input("input", x.astype(np.float16))
        else:
            self.io_binding.bind_cpu_input("input", x.astype(np.float32))

        self.io_binding.bind_output("output", "cuda" if self.use_gpu else "cpu", self.device_id)
        from partiscan import accel
        t0 = perf_counter()
        if accel.on_gpu(self.encoder):
            # card busy with another reader: this line goes through the CPU (int8) instead of waiting its turn
            # (the card, one computation at a time, limited the throughput of all readers); PS_HOMR_GPUWAIT=1:
            # always wait for the card
            wait = bool(os.environ.get("PS_HOMR_GPUWAIT"))
            if not accel.GPU_LOCK.acquire(blocking=wait):
                cpu = self.__dict__.get("_cpu")
                if cpu is None:
                    cpu = self._cpu = _cpu_session(getattr(self, "_config", None) or Config())
                    self._cpu_name = cpu.get_inputs()[0].name
                out = cpu.run(None, {self._cpu_name: x.astype(np.float32)})[0]
                STATS["cpu"] += 1
                STATS["t"] += perf_counter() - t0
                return out
            try:
                try:
                    self.encoder.run_with_iobinding(self.io_binding)
                    out = self.io_binding.get_outputs()[0].numpy()
                finally:
                    accel.GPU_LOCK.release()
                STATS["gpu"] += 1
                STATS["t"] += perf_counter() - t0
                return out
            except Exception as ex:  # noqa: BLE001 — the graphics card refuses: processor from now on
                accel.mark_failed(ex)
                _SHARED.clear()
                self.encoder = _cpu_session(getattr(self, "_config", None) or Config())
                self.io_binding = self.encoder.io_binding()
                self.input_name = self.encoder.get_inputs()[0].name
                self.output_name = self.encoder.get_outputs()[0].name
                return self.generate(x)
        self.encoder.run_with_iobinding(self.io_binding)
        out = self.io_binding.get_outputs()[0].numpy()
        STATS["cpu"] += 1
        STATS["t"] += perf_counter() - t0
        return out


# PartiScan: HOMR encoder on the graphics card (DirectML). A single session, shared by the HOMR readers
# reading in parallel (computations on the card go one by one, common lock): the card frees the CPU for the
# decoder and the reading of the next pages. PS_HOMR_CPU=1: encoder on the CPU (int8), as before.
_SHARED: dict = {}
STATS = {"gpu": 0, "cpu": 0, "t": 0.0}


def reset_stats() -> None:
    STATS.update(gpu=0, cpu=0, t=0.0)


def _cpu_session(config):
    from partiscan import accel
    path = config.filepaths.encoder_path
    int8 = getattr(config.filepaths, "encoder_path_int8", "")
    if getattr(config, "encoder_int8", False) and int8 and os.path.exists(int8):
        path = int8
    return accel.session(path, getattr(config, "cpu_threads", None), gpu=False)


def _shared_gpu_session(config):
    """DirectML session of the encoder (original model: int8 gains nothing there), created
    once; None if the card refuses it."""
    from partiscan import accel
    with accel.GPU_LOCK:
        sess = _SHARED.get("s")
        if sess is not None:
            return sess
        try:
            sess = accel.session(config.filepaths.encoder_path, None, gpu=True)
        except Exception as ex:  # noqa: BLE001
            accel.mark_failed(ex)
            return None
        if not accel.on_gpu(sess):
            return None
        # trial on a white image: a card that fails at the first computation is discarded right away (and not
        # in the middle of the check)
        try:
            name = sess.get_inputs()[0].name
            sess.run(None, {name: np.zeros((1, 1, config.max_height, config.max_width), np.float32)})
        except Exception as ex:  # noqa: BLE001
            accel.mark_failed(ex)
            return None
        _SHARED["s"] = sess
        return sess
