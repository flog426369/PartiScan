import os
from time import perf_counter

import numpy as np


from partiscan.omr.homr.simple_logging import eprint
from partiscan.omr.homr.transformer.configs import Config
from partiscan.omr.homr.transformer.decoder_inference import get_decoder
from partiscan.omr.homr.transformer.encoder_inference import Encoder
from partiscan.omr.homr.transformer.vocabulary import BEAMS, EncodedSymbol, split_slur_and_beam
from partiscan.omr.homr.type_definitions import NDArray


class Staff2Score:
    """
    Inference class for Tromr. Use predict() for prediction
    """

    def __init__(self, config: Config) -> None:
        self.config = config
        self.encoder = Encoder(self.config)
        self.decoder = get_decoder(self.config)

        if not os.path.exists(self.config.filepaths.rhythmtokenizer):
            raise RuntimeError(
                "Failed to find tokenizer config" + self.config.filepaths.rhythmtokenizer
            )  # noqa: E501

    def predict(self, image: NDArray) -> list[EncodedSymbol]:
        """
        Inference an image (NDArray) using Tromr.
        """
        x = _transform(image=image)

        t0 = perf_counter()

        # Create special tokens
        start_token = np.array([[1]], dtype=np.int64)
        nonote_token = np.array([[0]], dtype=np.int64)

        # Generate context with encoder. The encoder and decoder may run in
        # different precisions (e.g. the CoreML encoder is fp16 while the
        # decoder stays on the fp32 CPU model), so cast the context to the
        # dtype the decoder expects before handing it over.
        context = self.encoder.generate(x)
        context_dtype = np.float16 if self.decoder.fp16 else np.float32
        if context.dtype != context_dtype:
            context = context.astype(context_dtype)

        # Make a prediction using decoder
        out = self.decoder.generate(
            start_token,
            nonote_token,
            seq_len=self.config.max_seq_len,
            eos_token=self.config.eos_token,
            context=context,
        )

        eprint(f"Inference Time Tromr: {perf_counter()-t0}")

        return for_partiscan(out)


def for_partiscan(symbols: list[EncodedSymbol]) -> list[EncodedSymbol]:
    """PartiScan: HOMR 1.0.0 writes signs that the MusicXML generator kept here does not know. The octave lines
    are left out (PartiScan reads them itself, and the pitches are the written ones), an octave clef becomes the plain
    clef, and the beam, which shares the branch of the slurs, goes to its own attribute (beam)."""
    out: list[EncodedSymbol] = []
    drop_chord = False
    for symbol in symbols:
        if symbol.rhythm.startswith("octaveShift"):
            if out and out[-1].rhythm == "chord":
                out.pop()
            else:
                drop_chord = True
            continue
        if drop_chord and symbol.rhythm == "chord":
            drop_chord = False
            continue
        drop_chord = False
        if symbol.rhythm.startswith("clef") and symbol.rhythm.endswith(("_8va", "_8vb")):
            symbol.rhythm = symbol.rhythm.rsplit("_", 1)[0]
        symbol.slur, beam = split_slur_and_beam(symbol.slur)
        symbol.beam = beam if beam in BEAMS else ""
        out.append(symbol)
    return out


class ConvertToArray:
    def __init__(self) -> None:
        self.mean = np.array([0.7931]).reshape(1, 1, 1)
        self.std = np.array([0.1738]).reshape(1, 1, 1)

    def normalize(self, array: NDArray) -> NDArray:
        return (array - self.mean) / self.std

    def __call__(self, image: NDArray) -> NDArray:
        arr = np.array(image) / 255
        arr = arr[np.newaxis, np.newaxis, :, :]
        return self.normalize(arr).astype(np.float32)


_transform = ConvertToArray()


def test_transformer_on_image(path_to_img: str) -> None:
    """
    Tests the transformer on an image and prints the results.
    Args:
        path_to_img(str): Path to the image to test
    """

    model = Staff2Score(Config())
    from PIL import Image
    image = Image.open(path_to_img)
    out = model.predict(np.array(image))
    eprint(out)


if __name__ == "__main__":
    import sys

    test_transformer_on_image(sys.argv[1])
