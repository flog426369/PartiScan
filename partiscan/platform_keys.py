"""Keyboard shortcuts that depend on the operating system (shown in the interface)."""
from __future__ import annotations

import sys


def screenshot_keys(platform: str | None = None) -> list:
    """Keys of the system screenshot of a zone copied to the clipboard (French names, translated by
    the interface): Windows Snipping Tool, macOS, GNOME / KDE (Print Screen)."""
    platform = platform or sys.platform
    if platform == "darwin":
        return ["Ctrl", "Maj", "Cmd", "4"]
    if platform.startswith("win"):
        return ["Win", "Maj", "S"]
    return ["Impr. écran"]


def screenshot_text(platform: str | None = None) -> str:
    """The same keys as one text: "Win+Maj+S"."""
    return "+".join(screenshot_keys(platform))


_TOOL = {"darwin": " (la zone est copiée dans le presse-papiers)", "linux": " (outil de capture du système)"}


def _os_key(platform: str | None) -> str:
    platform = platform or sys.platform
    if platform.startswith("win"):
        return "win"
    return "darwin" if platform == "darwin" else "linux"


def for_os(text: str, platform: str | None = None) -> str:
    """A French interface text written for Windows ("Win+Maj+S (outil Capture d'écran de Windows)",
    "Ctrl+Maj+V") adapted to the system: same text on Windows, macOS or Linux keys elsewhere (the
    variants are in the translation catalogue)."""
    osk = _os_key(platform)
    if osk == "win":
        return text
    keys = screenshot_text(osk)
    text = text.replace("Win+Maj+S (outil Capture d'écran de Windows)", keys + _TOOL[osk])
    text = text.replace("Win+Maj+S", keys)
    if osk == "darwin":
        text = text.replace("Ctrl+Maj+V", "Cmd+Maj+V")
    return text
