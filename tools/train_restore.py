"""Training of the scan restoration network (PyTorch, CPU) and ONNX export to
partiscan/omr/restore_model.onnx.

  python tools/train_restore.py pairs1.npz [pairs2.npz ...] [--minutes 60] [--resume]

The network is a small U-Net: degraded greyscale → ink probability of the clean page, at
the engine's working scale (staff space 14 to 24 px)."""
from __future__ import annotations

import os
import sys
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

OUT = os.path.join(os.path.dirname(__file__), "..", "partiscan", "omr", "restore_model.onnx")
CKPT = os.path.join(os.path.dirname(__file__), "restore_ckpt.pt")


def block(ci, co):
    return nn.Sequential(nn.Conv2d(ci, co, 3, padding=1, bias=False), nn.BatchNorm2d(co), nn.ReLU(inplace=True),
                         nn.Conv2d(co, co, 3, padding=1, bias=False), nn.BatchNorm2d(co), nn.ReLU(inplace=True))


class UNet(nn.Module):
    def __init__(self, ch=(16, 32, 48, 64)):
        super().__init__()
        self.enc = nn.ModuleList()
        ci = 1
        for c in ch:
            self.enc.append(block(ci, c))
            ci = c
        self.dec = nn.ModuleList()
        for i in range(len(ch) - 1, 0, -1):
            self.dec.append(block(ch[i] + ch[i - 1], ch[i - 1]))
        self.head = nn.Conv2d(ch[0], 1, 1)

    def forward(self, x):  # x: (N, 1, H, W) in [0, 1], 1 = white; H, W multiples of 8
        x = 1.0 - x
        skips = []
        for i, e in enumerate(self.enc):
            if i:
                x = F.max_pool2d(x, 2)
            x = e(x)
            skips.append(x)
        for d, s in zip(self.dec, reversed(skips[:-1])):
            x = F.interpolate(x, scale_factor=2.0, mode="nearest")
            x = d(torch.cat([x, s], 1))
        return self.head(x)  # logits


def load(paths):
    xs, ys = [], []
    for p in paths:
        z = np.load(p)
        xs.append(z["x"])
        ys.append(z["y"])
    return np.concatenate(xs), np.concatenate(ys)


def batch(X, Y, idx, rng, size=128, train=True):
    n = len(idx)
    bx = np.empty((n, 1, size, size), np.float32)
    by = np.empty((n, 1, size, size), np.float32)
    S = X.shape[1]
    for k, i in enumerate(idx):
        y0, x0 = (rng.integers(0, S - size + 1, 2) if train else ((S - size) // 2,) * 2)
        x = X[i, y0:y0 + size, x0:x0 + size].astype(np.float32) / 255.0
        if train:  # brightness / contrast
            a = rng.uniform(0.85, 1.15)
            x = np.clip(1 - (1 - x) * a + rng.uniform(-0.05, 0.05), 0, 1)
        bx[k, 0] = x
        by[k, 0] = Y[i, y0:y0 + size, x0:x0 + size]
    return torch.from_numpy(bx), torch.from_numpy(by)


def loss_fn(logit, y):
    # thin lines (staff lines, stems, barlines): increased weight
    thin = y * (1 - (-F.max_pool2d(-y, 3, 1, 1)))
    wt = 1.0 + 3.0 * thin
    bce = F.binary_cross_entropy_with_logits(logit, y, weight=wt)
    p = torch.sigmoid(logit)
    inter = (p * y).sum((2, 3))
    dice = 1 - (2 * inter + 1) / (p.sum((2, 3)) + y.sum((2, 3)) + 1)
    return bce + 0.5 * dice.mean()


def evaluate(model, X, Y, idx, rng):
    model.eval()
    tp = fp = fn = 0.0
    with torch.no_grad():
        for s in range(0, len(idx), 32):
            bx, by = batch(X, Y, idx[s:s + 32], rng, 192, train=False)
            p = (torch.sigmoid(model(bx)) > 0.5).float()
            tp += float((p * by).sum())
            fp += float((p * (1 - by)).sum())
            fn += float(((1 - p) * by).sum())
    model.train()
    return 2 * tp / max(1.0, 2 * tp + fp + fn)


def export(model):
    model.eval()
    dummy = torch.ones(1, 1, 256, 256)
    torch.onnx.export(model, dummy, OUT, input_names=["image"], output_names=["logits"], opset_version=17,
                      dynamic_axes={"image": {2: "h", 3: "w"}, "logits": {2: "h", 3: "w"}}, dynamo=False)
    print("exporté :", os.path.abspath(OUT), os.path.getsize(OUT) // 1024, "Ko")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    minutes = float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 60
    args = [a for a in args if not a.replace(".", "").isdigit()]
    torch.set_num_threads(os.cpu_count() or 2)
    torch.manual_seed(0)
    rng = np.random.default_rng(0)
    X, Y = load(args)
    n = len(X)
    perm = rng.permutation(n)
    val, tr = perm[:400], perm[400:]
    model = UNet()
    if "--resume" in sys.argv and os.path.exists(CKPT):
        model.load_state_dict(torch.load(CKPT))
    print("paires :", n, "paramètres :", sum(p.numel() for p in model.parameters()))
    opt = torch.optim.AdamW(model.parameters(), lr=2e-3, weight_decay=1e-4)
    t0 = time.time()
    budget = minutes * 60
    step, best = 0, 0.0
    run = 0.0
    while time.time() - t0 < budget:
        frac = (time.time() - t0) / budget
        for g in opt.param_groups:
            g["lr"] = 2e-3 * (0.03 + 0.97 * 0.5 * (1 + np.cos(np.pi * frac)))
        bx, by = batch(X, Y, rng.choice(tr, 16), rng)
        loss = loss_fn(model(bx), by)
        opt.zero_grad()
        loss.backward()
        opt.step()
        run = 0.98 * run + 0.02 * loss.item() if step else loss.item()
        step += 1
        if step % 300 == 0:
            f1 = evaluate(model, X, Y, val, rng)
            print(f"{(time.time() - t0) / 60:5.1f} min  pas {step}  perte {run:.4f}  F1 val {f1:.4f}", flush=True)
            if f1 > best:
                best = f1
                torch.save(model.state_dict(), CKPT)
    f1 = evaluate(model, X, Y, val, rng)
    if f1 > best:
        torch.save(model.state_dict(), CKPT)
    model.load_state_dict(torch.load(CKPT))
    print("meilleur F1 val :", max(best, f1))
    export(model)


if __name__ == "__main__":
    main()
