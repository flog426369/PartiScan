"""TinySoundFont through ctypes (library built from partiscan/native/src, see tools/build_tsf.py).

Same calls as the Synth class of the tinysoundfont package (the subset used by audio.Renderer), without
its compiled Python module: the library is a plain C library, so one build serves every Python
version (the package has no wheel for some of them, Python 3.13 on Windows for instance)."""
from __future__ import annotations

import ctypes
import os
import platform
import sys

_HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native")
_lib = None


def _candidates() -> list[str]:
    dirs = [_HERE]
    base = getattr(sys, "_MEIPASS", "")
    if base:
        dirs.append(os.path.join(base, "partiscan", "native"))
    if sys.platform == "win32":
        rel = [os.path.join("win_amd64", "tsf.dll")]
    elif sys.platform == "darwin":
        rel = [os.path.join("macos", "libtsf.dylib")]
    else:
        rel = [os.path.join(f"linux_{platform.machine()}", "libtsf.so")]
    return [os.path.join(d, r) for d in dirs for r in rel]


def load_library():
    """The library, or None (not built for this system)."""
    global _lib
    if _lib is not None:
        return _lib or None
    _lib = False
    for path in _candidates():
        if not os.path.isfile(path):
            continue
        try:
            lib = ctypes.CDLL(path)
        except OSError:
            continue
        P, I, F, C = ctypes.c_void_p, ctypes.c_int, ctypes.c_float, ctypes.c_char_p
        for name, res, args in (
                ("ps_load_memory", P, [ctypes.c_char_p, I]), ("ps_close", None, [P]),
                ("ps_set_output", None, [P, I, F]), ("ps_set_max_voices", I, [P, I]),
                ("ps_preset_name", C, [P, I, I]), ("ps_preset_index", I, [P, I, I]),
                ("ps_channel_preset", I, [P, I, I, I, I]), ("ps_note_on", I, [P, I, I, F]),
                ("ps_note_off", None, [P, I, I]), ("ps_control", I, [P, I, I, I]),
                ("ps_notes_off", None, [P]), ("ps_sounds_off", None, [P]),
                ("ps_render", None, [P, ctypes.POINTER(ctypes.c_float), I]), ("ps_active_voices", I, [P])):
            fn = getattr(lib, name)
            fn.restype = res
            fn.argtypes = args
        _lib = lib
        return lib
    return None


class SoundFontError(Exception):
    pass


class Synth:
    """One SoundFont, rendered in stereo float32 (interleaved)."""

    def __init__(self, gain: float = 0.0, samplerate: int = 44100):
        self.lib = load_library()
        if self.lib is None:
            raise SoundFontError("bibliothèque TinySoundFont absente")
        self.gain = gain
        self.samplerate = samplerate
        self.f = None

    def sfload(self, filename: str, gain: float = 0.0, max_voices: int = 256) -> int:
        with open(filename, "rb") as fh:          # (path with accents: read here, not by fopen)
            data = fh.read()
        f = self.lib.ps_load_memory(data, len(data))
        if not f:
            raise SoundFontError(f"banque de sons illisible : {os.path.basename(filename)}")
        self.f = f
        self.lib.ps_set_output(f, int(self.samplerate), float(self.gain + gain))
        self.lib.ps_set_max_voices(f, int(max_voices))
        return 0

    def program_select(self, chan: int, sfid: int, bank: int, preset: int, is_drums: bool = False):
        if not self.lib.ps_channel_preset(self.f, chan, bank, preset, 1 if is_drums else 0):
            raise SoundFontError(f"programme absent : {bank}:{preset}")

    def sfpreset_name(self, sfid: int, bank: int, preset: int):
        n = self.lib.ps_preset_name(self.f, bank, preset)
        return n.decode("latin-1", "replace") if n else None

    def noteon(self, chan: int, key: int, velocity: int):
        return self.lib.ps_note_on(self.f, chan, key, max(0.0, min(1.0, velocity / 127.0)))

    def noteoff(self, chan: int, key: int):
        self.lib.ps_note_off(self.f, chan, key)

    def control_change(self, chan: int, controller: int, value: int):
        self.lib.ps_control(self.f, chan, controller, value)

    def notes_off(self, chan=None):
        self.lib.ps_notes_off(self.f)

    def sounds_off(self, chan=None):
        self.lib.ps_sounds_off(self.f)

    def generate_simple(self, samples: int):
        buf = (ctypes.c_float * (samples * 2))()
        self.lib.ps_render(self.f, buf, samples)
        return memoryview(buf).cast("B")

    def close(self):
        if self.f:
            self.lib.ps_close(self.f)
            self.f = None

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass
