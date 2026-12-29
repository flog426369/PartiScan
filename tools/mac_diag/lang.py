"""Temporary: what macOS and Qt say about the languages."""
import ctypes, ctypes.util, os, subprocess
def sh(*a):
    r = subprocess.run(a, capture_output=True, text=True); return " ".join((r.stdout + r.stderr).split())
print("HOME", os.environ.get("HOME"), "LANG", os.environ.get("LANG"), os.environ.get("LC_ALL"))
print("defaults", sh("defaults", "read", "-g", "AppleLanguages"), sh("defaults", "read", "-g", "AppleLocale"))
cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
P = ctypes.c_void_p
def fn(n, r, *a):
    f = getattr(cf, n); f.restype = r; f.argtypes = a; return f
def show(ref):
    d = fn("CFCopyDescription", P, P)(ref); b = ctypes.create_string_buffer(2000)
    fn("CFStringGetCString", ctypes.c_bool, P, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32)(d, b, 2000, 0x08000100)
    return " ".join(b.value.decode().split())
print("preferred", show(fn("CFLocaleCopyPreferredLanguages", P)()))
print("current", show(fn("CFLocaleGetIdentifier", P, P)(fn("CFLocaleCopyCurrent", P)())))
from PySide6.QtCore import QLocale, qVersion
l = QLocale.system(); print("Qt", qVersion(), l.name(), l.uiLanguages())
import sys; sys.path.insert(0, os.getcwd())
from partiscan import i18n, mac_language, cpu; print("Qt fixed:", mac_language.preferred_languages(), i18n.system_language(), "threads", cpu.threads())
