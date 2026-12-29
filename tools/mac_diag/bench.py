"""Temporary: times the networks, CPU and CoreML."""
import glob, os, sys, time
import numpy as np, onnxruntime as ort
print(ort.__version__, ort.get_available_providers(), os.cpu_count())
T = "partiscan/omr/homr/transformer/"
enc = [f for f in glob.glob(T + "encoder*.onnx")]
nets = [(f, None) for f in enc] + [("partiscan/omr/symbols_net.onnx", None), ("partiscan/omr/restore_model.onnx", None)]
def feed(s):
    i = s.get_inputs()[0]; d = [x if isinstance(x, int) else None for x in i.shape]
    if "encoder" in f:
        from partiscan.omr.homr.transformer.configs import Config
        c = Config(); d = [1, 1, c.max_height, c.max_width]
    d = [x or (1 if k < 2 else 512) for k, x in enumerate(d)]
    return {i.name: np.random.rand(*d).astype(np.float32)}
sys.path.insert(0, os.getcwd())
for f, _ in nets:
    for name, prov, th in [("cpu1", None, 1), ("cpu2", None, 2), ("cpu auto", None, 0),
                       ("coreml NN", {"ModelFormat": "NeuralNetwork", "MLComputeUnits": "ALL"}, 0),
                       ("coreml MLP", {"ModelFormat": "MLProgram", "MLComputeUnits": "CPUAndGPU"}, 0)]:
        try:
            so = ort.SessionOptions(); so.intra_op_num_threads = th
            t = time.perf_counter()
            s = ort.InferenceSession(f, so, providers=([("CoreMLExecutionProvider", prov)] if prov else []) + ["CPUExecutionProvider"])
            t1 = time.perf_counter(); x = feed(s); s.run(None, x); t2 = time.perf_counter()
            for _ in range(3): s.run(None, x)
            print(f"{os.path.basename(f)[-30:]:32} {name:10} load {t1-t:6.2f} first {t2-t1:6.2f} run {(time.perf_counter()-t2)/3:6.3f} in {[v.shape for v in x.values()]}", flush=True)
        except Exception as ex:
            print(os.path.basename(f)[-30:], name, "ERR", str(ex)[:300], flush=True)
