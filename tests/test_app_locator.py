"""Engraving software found and started on macOS and Linux."""
import os

from partiscan import app_locator as A


def test_mac_bundle_most_recent(tmp_path):
    apps = tmp_path / "Applications"
    for name in ("MuseScore 3.app", "MuseScore 4.app", "Dorico 5.app"):
        (apps / name).mkdir(parents=True)
    (apps / "Steinberg").mkdir()
    (apps / "Steinberg" / "Dorico 6.app").mkdir()
    # (the user's own Applications folder: /Applications is also searched, absent here)
    assert A.find("musescore", "mac", home=str(tmp_path)).endswith("MuseScore 4.app")
    assert A.find("dorico", "mac", home=str(tmp_path)).endswith("Dorico 6.app")
    assert A.command(str(apps / "MuseScore 4.app"), "/tmp/x.musicxml", "mac") == \
        ("open", ["-a", str(apps / "MuseScore 4.app"), "/tmp/x.musicxml"])
    assert A.exists(str(apps / "MuseScore 4.app"))


def test_linux_appimage_and_flatpak(tmp_path, monkeypatch):
    monkeypatch.setattr(A.shutil, "which", lambda c: None)
    img = tmp_path / "Applications" / "MuseScore-Studio-4.5.2.AppImage"
    img.parent.mkdir()
    img.write_bytes(b"")
    assert A.find("musescore", "linux", home=str(tmp_path)) == str(img)
    assert A.find("dorico", "linux", home=str(tmp_path)) is None
    assert A.command(str(img), "a.musicxml", "linux") == (str(img), ["a.musicxml"])
    assert A.command("flatpak:org.musescore.MuseScore", "a.musicxml", "linux") == \
        ("flatpak", ["run", "org.musescore.MuseScore", "a.musicxml"])


def test_linux_command_first(tmp_path, monkeypatch):
    monkeypatch.setattr(A.shutil, "which", lambda c: "/usr/bin/mscore" if c == "mscore" else None)
    assert A.find("musescore", "linux", home=str(tmp_path)) == "/usr/bin/mscore"


def test_dialog_texts():
    assert A.file_filter("windows") == "Programmes (*.exe)"
    assert A.file_filter("mac") == "Applications (*.app)"
    assert "Program Files" in A.placeholder("dorico", "windows")
    assert "/Applications" in A.placeholder("sibelius", "mac")
    assert A.placeholder("dorico", "linux") == "non disponible sous Linux"
