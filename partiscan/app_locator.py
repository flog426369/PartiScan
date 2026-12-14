"""Engraving software (Dorico, MuseScore, Sibelius) on macOS and Linux: where to look for the
program, how to start it with a file and what to show in the Preferences. Windows keeps its own
search (registry and Program Files, in the main window)."""
from __future__ import annotations

import glob
import os
import re
import shutil
import sys

# macOS: application bundles
_MAC = {"dorico": "Dorico*.app", "musescore": "MuseScore*.app", "sibelius": "Sibelius*.app"}
# Linux: commands, AppImages and Flatpak (only MuseScore exists for Linux)
_LINUX_CMDS = {"musescore": ("musescore4", "mscore4", "musescore", "mscore", "mscore4portable", "mscore3")}
_LINUX_IMAGES = {"musescore": "MuseScore*.AppImage"}
_FLATPAK = {"musescore": "org.musescore.MuseScore"}
FLATPAK_PREFIX = "flatpak:"


def platform() -> str:
    if sys.platform == "darwin":
        return "mac"
    if sys.platform.startswith("win"):
        return "windows"
    return "linux"


def _version(path: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", os.path.basename(path.rstrip("/")))]


def find(app: str, plat: str | None = None, home: str | None = None) -> str | None:
    """Program of the software on macOS (a .app bundle) or Linux (executable, AppImage or
    "flatpak:<id>"); the most recent version. None if not found (or on Windows)."""
    plat = plat or platform()
    home = home if home is not None else os.path.expanduser("~")
    found: list[str] = []
    if plat == "mac":
        pat = _MAC.get(app)
        if not pat:
            return None
        for root in ("/Applications", os.path.join(home, "Applications")):
            found += [f for f in glob.glob(os.path.join(root, pat)) if os.path.isdir(f)]
            found += [f for f in glob.glob(os.path.join(root, "*", pat)) if os.path.isdir(f)]   # e.g. Steinberg/
    elif plat == "linux":
        for cmd in _LINUX_CMDS.get(app, ()):
            p = shutil.which(cmd)
            if p:
                return p
        pat = _LINUX_IMAGES.get(app)
        if pat:
            for root in (os.path.join(home, "Applications"), os.path.join(home, "bin"),
                         os.path.join(home, ".local", "bin"), os.path.join(home, "Downloads"), "/opt"):
                found += [f for f in glob.glob(os.path.join(root, pat)) if os.path.isfile(f)]
        fid = _FLATPAK.get(app)
        if not found and fid and shutil.which("flatpak"):
            for root in ("/var/lib/flatpak/app", os.path.join(home, ".local", "share", "flatpak", "app")):
                if os.path.isdir(os.path.join(root, fid)):
                    return FLATPAK_PREFIX + fid
    if not found:
        return None
    return max(found, key=_version)


def exists(path: str) -> bool:
    """A program chosen in the Preferences still there (a macOS .app is a folder)."""
    if not path:
        return False
    if path.startswith(FLATPAK_PREFIX):
        return bool(shutil.which("flatpak"))
    return os.path.isfile(path) or (path.endswith(".app") and os.path.isdir(path))


def command(program: str, file: str, plat: str | None = None) -> tuple[str, list[str]]:
    """Program and arguments that open the file in the software."""
    plat = plat or platform()
    if program.startswith(FLATPAK_PREFIX):
        return "flatpak", ["run", program[len(FLATPAK_PREFIX):], file]
    if plat == "mac" and program.rstrip("/").endswith(".app"):
        return "open", ["-a", program, file]
    return program, [file]


def file_filter(plat: str | None = None) -> str:
    """Filter of the file dialog used to choose the program."""
    plat = plat or platform()
    if plat == "windows":
        return "Programmes (*.exe)"
    if plat == "mac":
        return "Applications (*.app)"
    return "Programmes (*)"


def start_dir(plat: str | None = None) -> str:
    plat = plat or platform()
    if plat == "windows":
        return os.environ.get("ProgramFiles", "")
    if plat == "mac":
        return "/Applications"
    return "/usr/bin"


def placeholder(app: str, plat: str | None = None) -> str:
    """Example shown in the empty field of the Preferences."""
    plat = plat or platform()
    if plat == "windows":
        hint = {"dorico": "Steinberg\\Dorico…", "musescore": "MuseScore 4\\bin…", "sibelius": "Avid\\Sibelius…"}[app]
        return f"recherche automatique (C:\\Program Files\\{hint})"
    if plat == "mac":
        hint = {"dorico": "Dorico 5.app", "musescore": "MuseScore 4.app", "sibelius": "Sibelius.app"}[app]
        return f"recherche automatique (/Applications/{hint})"
    if app == "musescore":
        return "recherche automatique (musescore, mscore, AppImage, Flatpak)"
    return "non disponible sous Linux"
