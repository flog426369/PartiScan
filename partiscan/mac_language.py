"""Preferred languages of the user on macOS (System Settings ▸ General ▸ Language & Region).

Qt answers with the language macOS gives to the application, which can be English on a Mac set to
another language: the user's own list is read here, with the choice made for PartiScan alone
(System Settings ▸ Applications) when there is one."""
from __future__ import annotations

import ctypes
import sys

_UTF8 = 0x08000100


def preferred_languages() -> list:
    """["fr-FR", "en-US"…] in the order of the user; [] elsewhere, or when macOS does not answer."""
    if sys.platform != "darwin":
        return []
    try:
        return _read()
    except Exception:  # noqa: BLE001 — Qt's answer is used then
        return []


def _read() -> list:
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ref, num = ctypes.c_void_p, ctypes.c_long

    def fn(name, res, *args):
        f = getattr(cf, name)
        f.restype, f.argtypes = res, args
        return f
    new = fn("CFStringCreateWithCString", ref, ref, ctypes.c_char_p, ctypes.c_uint32)
    text = fn("CFStringGetCString", ctypes.c_bool, ref, ctypes.c_char_p, num, ctypes.c_uint32)
    type_of = fn("CFGetTypeID", ctypes.c_ulong, ref)
    array_t, string_t = fn("CFArrayGetTypeID", ctypes.c_ulong)(), fn("CFStringGetTypeID", ctypes.c_ulong)()
    count, item = fn("CFArrayGetCount", num, ref), fn("CFArrayGetValueAtIndex", ref, ref, num)
    release = fn("CFRelease", None, ref)
    key = new(None, b"AppleLanguages", _UTF8)
    app = ref.in_dll(cf, "kCFPreferencesCurrentApplication")
    arr = fn("CFPreferencesCopyAppValue", ref, ref, ref)(key, app)
    release(key)
    if not arr:
        return []
    out = []
    if type_of(arr) == array_t:
        for i in range(count(arr)):
            s = item(arr, i)
            buf = ctypes.create_string_buffer(128)
            if s and type_of(s) == string_t and text(s, buf, 128, _UTF8):
                out.append(buf.value.decode("utf-8"))
    release(arr)
    return out
