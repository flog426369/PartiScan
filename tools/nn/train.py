"""Trains the U-Net on the strips produced by gen_data.py, then exports it to ONNX.

Usage: python tools/nn/train.py data_folder output.onnx [minutes] [base]
Automatically resumes from output.pt if it exists (training in several sessions).
"""
from __future__ import annotations

import glob
import os
import random
import sys
import time

import numpy as np
import torch
import torch.nn.functional as F

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from gen_data import CLASSES  # noqa: E402
from model import UNet  # noqa: E402

CROP_W = 256


def load(folder):
    strips = []
    for f in sorted(glob.glob(os.path.join(folder, "*.npz"))):
        z = np.load(f)
        for k in z.files:
            if k.startswith("img"):
                im, lb = z[k], z["lab" + k[3:]]
                if im.shape[1] >= 64:
                    strips.append((im, lb))
    return strips


def batch(strips, rng, n):
    H = strips[0][0].shape[0]
    Hp = (H + 7) // 8 * 8
    X = np.ones((n, 1, Hp, CROP_W), np.float32)
    Y = np.zeros((n, Hp, CROP_W), np.int64)
    for i in range(n):
        im, lb = strips[rng.randrange(len(strips))]
        w = im.shape[1]
        x0 = rng.randint(0, max(0, w - CROP_W))
        cw = min(CROP_W, w - x0)
        a = im[:, x0:x0 + cw].astype(np.float32) / 255.0
        if rng.random() < 0.5:  # contrast / brightness
            a = np.clip((a - 0.5) * rng.uniform(0.8, 1.2) + 0.5 + rng.uniform(-0.08, 0.08), 0, 1)
        X[i, 0, :H, :cw] = a
        Y[i, :H, :cw] = lb[:, x0:x0 + cw]
    return torch.from_numpy(X), torch.from_numpy(Y)


def class_weights(strips):
    cnt = np.zeros(len(CLASSES))
    for _, lb in strips[:2000]:
        cnt += np.bincount(lb.ravel(), minlength=len(CLASSES))
    freq = cnt / cnt.sum()
    w = 1.0 / np.sqrt(np.maximum(freq, 1e-5))
    w = w / w[0]
    return torch.tensor(np.minimum(w, 50.0), dtype=torch.float32)


def evaluate(model, strips, rng):
    model.eval()
    tp = np.zeros(len(CLASSES))
    fp = np.zeros(len(CLASSES))
    fn = np.zeros(len(CLASSES))
    with torch.no_grad():
        for _ in range(8):
            X, Y = batch(strips, rng, 16)
            P = model(X).argmax(1)
            for c in range(1, len(CLASSES)):
                tp[c] += ((P == c) & (Y == c)).sum().item()
                fp[c] += ((P == c) & (Y != c)).sum().item()
                fn[c] += ((P != c) & (Y == c)).sum().item()
    model.train()
    iou = tp / np.maximum(tp + fp + fn, 1)
    return {CLASSES[c]: round(float(iou[c]), 3) for c in range(1, len(CLASSES))}


def export_onnx(model, out):
    """ONNX export (variable width). Can be run on its own: python train.py --export ckpt.pt out.onnx"""
    model.eval()
    dummy = torch.ones(1, 1, 120, 256)
    torch.onnx.export(model, dummy, out, input_names=["image"], output_names=["logits"],
                      dynamic_axes={"image": {3: "largeur"}, "logits": {3: "largeur"}}, opset_version=18)


def main():
    if sys.argv[1] == "--export":
        st = torch.load(sys.argv[2], map_location="cpu")
        base = int(sys.argv[4]) if len(sys.argv) > 4 else 24
        model = UNet(len(CLASSES), base)
        model.load_state_dict(st["model"])
        export_onnx(model, sys.argv[3])
        import onnx
        mo = onnx.load(sys.argv[3], load_external_data=True)
        for item in (mo.graph, *mo.graph.node, *mo.graph.value_info):   # export traces: they hold the paths of this PC
            del item.metadata_props[:]
        onnx.save_model(mo, sys.argv[3], save_as_external_data=False)
        print("modèle exporté :", sys.argv[3])
        return
    folder, out = sys.argv[1], sys.argv[2]
    minutes = float(sys.argv[3]) if len(sys.argv) > 3 else 30
    base = int(sys.argv[4]) if len(sys.argv) > 4 else 16
    # physical cores (hyperthreading slows down the convolutions)
    torch.set_num_threads(int(os.environ.get("NN_THREADS", max(1, (os.cpu_count() or 2) // 2))))
    strips = load(folder)
    rng = random.Random(0)
    rng.shuffle(strips)
    n_val = max(8, len(strips) // 20)
    val, train = strips[:n_val], strips[n_val:]
    print(f"{len(train)} bandes d'entraînement, {len(val)} de validation", flush=True)
    model = UNet(len(CLASSES), base)
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    ckpt = os.path.splitext(out)[0] + ".pt"
    step = 0
    if os.path.exists(ckpt):
        st = torch.load(ckpt, map_location="cpu")
        model.load_state_dict(st["model"])
        opt.load_state_dict(st["opt"])
        step = st["step"]
        print("reprise à l'étape", step, flush=True)
    w = class_weights(train)
    t0 = time.time()
    last = t0
    model.train()
    while time.time() - t0 < minutes * 60:
        X, Y = batch(train, rng, 12)
        loss = F.cross_entropy(model(X), Y, weight=w)
        opt.zero_grad()
        loss.backward()
        opt.step()
        step += 1
        if time.time() - last > 60 or step % 500 == 0:
            last = time.time()
            print(f"étape {step} perte {loss.item():.3f} ({(time.time() - t0) / 60:.1f} min)", flush=True)
        if step % 2000 == 0:
            torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "step": step}, ckpt)
            print("IoU validation :", evaluate(model, val, random.Random(1)), flush=True)
    torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "step": step}, ckpt)
    print("IoU validation :", evaluate(model, val, random.Random(1)), flush=True)
    model.eval()
    export_onnx(model, out)
    try:  # a single file (no .onnx.data next to it)
        import onnx
        mo = onnx.load(out, load_external_data=True)
        onnx.save_model(mo, out, save_as_external_data=False)
        if os.path.exists(out + ".data"):
            os.remove(out + ".data")
    except Exception as ex:  # noqa: BLE001
        print("regroupement ONNX impossible :", ex)
    print("modèle exporté :", out, flush=True)


if __name__ == "__main__":
    main()
