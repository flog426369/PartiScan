"""Builds the int8-quantised HOMR encoder (partiscan/omr/homr/transformer/encoder_*_int8.onnx).

The decoder shipped with HOMR is already quantised; the encoder (fp32) takes about half
of the reading time of a line on the CPU. Dynamic quantisation of the matrix products
(MatMul), per-channel int8 weights: encoder ~2× faster, reading of a line ~20 % faster.

    python tools/quantize_homr.py        (requires the "onnx" package)
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def main() -> None:
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from partiscan.omr.homr.transformer.configs import FilePaths
    fp = FilePaths()
    quantize_dynamic(fp.encoder_path, fp.encoder_path_int8, weight_type=QuantType.QInt8,
                     op_types_to_quantize=["MatMul"], per_channel=True)
    print(f"{fp.encoder_path_int8} : {os.path.getsize(fp.encoder_path_int8) / 1e6:.0f} Mo")


if __name__ == "__main__":
    main()
