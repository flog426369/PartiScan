"""Builds the TinySoundFont library used for audio playback (partiscan/native, loaded by
partiscan/tsf.py).

    python tools/build_tsf.py            library for this computer (macOS, Linux: cc / clang)
    python tools/build_tsf.py --windows  Windows DLL cross-compiled with MinGW-w64 (x86_64-w64-mingw32-gcc)

The Windows DLL is kept in the repository (partiscan/native/win_amd64/tsf.dll): Windows users and the
MSIX build need no compiler. Without the library, playback uses the system MIDI synthesiser."""
import os
import platform
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "partiscan", "native", "src", "tsf_lib.c")


def target_dir(name: str) -> str:
    d = os.path.join(ROOT, "partiscan", "native", name)
    os.makedirs(d, exist_ok=True)
    return d


def main() -> int:
    flags = ["-O2", "-std=c99", "-w"]
    if "--windows" in sys.argv:
        out = os.path.join(target_dir("win_amd64"), "tsf.dll")
        cmd = ["x86_64-w64-mingw32-gcc", *flags, "-shared", "-static-libgcc", "-o", out, SRC,
               "-Wl,--no-insert-timestamp", "-s"]
    elif sys.platform == "darwin":
        out = os.path.join(target_dir("macos"), "libtsf.dylib")
        archs = ["-arch", "arm64", "-arch", "x86_64"] if "--universal" in sys.argv else []
        cmd = [os.environ.get("CC", "cc"), *flags, *archs, "-dynamiclib", "-fvisibility=hidden", "-o", out, SRC,
               "-mmacosx-version-min=11.0"]
    elif sys.platform == "win32":
        out = os.path.join(target_dir("win_amd64"), "tsf.dll")
        cmd = [os.environ.get("CC", "gcc"), *flags, "-shared", "-static-libgcc", "-o", out, SRC]
    else:
        out = os.path.join(target_dir(f"linux_{platform.machine()}"), "libtsf.so")
        cmd = [os.environ.get("CC", "cc"), *flags, "-shared", "-fPIC", "-fvisibility=hidden", "-o", out, SRC, "-lm"]
    print(" ".join(cmd))
    r = subprocess.call(cmd)
    if r == 0:
        print("->", out, os.path.getsize(out), "octets")
    return r


if __name__ == "__main__":
    sys.exit(main())
